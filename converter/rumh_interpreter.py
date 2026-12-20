"""مفسّر لغة رُمح RUMH — تنفيذ مباشر بلا تحويل إلى لغة أخرى.

هذا مفسّر شجري (tree-walking interpreter) حقيقي:
- يقطّع مصدر رُمح إلى رموز (tokens).
- يحلّله إلى شجرة صياغة مجردة (AST) خاصة برُمح.
- يمشي على الشجرة وينفّذ كل عقدة بنفسه.

Python هنا مضيف تشغيل فقط (host runtime): لا يُولَّد أي كود Python
من مصدر رُمح، ولا يُنفَّذ أي نص مولّد. القيم والأصناف والدوال
والبيئات كلها كائنات رُمح يديرها هذا المفسّر.

الاستعمال:
    python3 rumh_interpreter.py file.rumh
    python3 rumh_interpreter.py --help
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import random
import subprocess
import re
import socket
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

__version__ = "1.6.0"

# ---------------------------------------------------------------- التطبيع
_DIACRITICS = re.compile(r"[ً-ٰٟـ]")
_HAMZA = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و", "ئ": "ي"})
_HINDI = re.compile(r"[٠-٩]")
_TOKEN_RE = re.compile(
    r"«(?:\\.|[^»\\])*»"
    r"|\"[^\"]*\""
    r"|\d+(?:\.\d+)?"
    r"|[A-Za-z_؀-ۿ][\w؀-ۿً-ٰٟـ]*"
    r"|>=|<=|==|!=|."
)


def normalize(word: str) -> str:
    """صيغة مقارنة الكلمات الرسمية: بلا حركات، والهمزات موحّدة."""
    return _DIACRITICS.sub("", word).translate(_HAMZA)


RESERVED = {
    normalize(w)
    for w in (
        "ضع في زد نقص بمقدار اطبع اسأل وضع الجواب عن عدد إذا إذن وإلا "
        "كرر مرات مرة لكل من إلى طالما دالة تأخذ أرجع اخرج تابع ناد عند أنهِ برمز "
        "نهاية الشرط التكرار الدالة صحيح خطأ لاشيء و أو ليس زائد ناقص "
        "مضروب مقسوم على باقي قسمة يساوي أكبر أصغر مختلف قائمة فيها "
        "فارغة طول مجموع تقريب مطلق العنصر قيمة ثم ملاحظة بطاقة عنده "
        "صنف جديد حاول المحاولة وقع عشوائي الجذر التربيعي اختر أس أضف "
        "احذف رتب يحتوي بحروف كبيرة صغيرة احفظ ملف محتوى اجلب صفحة خزّن "
        "مخزنة بقيمة حوّل يرث قسّم اجمع استبدل اعكس أرسل اليوم عنوانها "
        "عنوان كبير فقرة زر استعمل مكتبة انتظر ثواني الآن الوقت لا استورد باسم خادم المنفذ طلب الخادم "
        "طابق عندما المطابقة أي حيث مولدة أعط مزخرفة استدعِ"
    ).split()
}

# أسماء محجوزة في سياق واحد لكنها صالحة أسماءَ متغيرات/وسائط في
# سياق آخر: بطاقةً/قائمةً/قيمةً/عدداً/ملفاً وسائط، وجسم الدالة
# يرجع إليها عارية (حوّل بطاقة إلى نص، مجموع قائمة، قيمة مفتاح
# من بطاقة). البنى الحرفية (بطاقة فيها، قائمة فيها/فارغة/من كل،
# قيمة المفتاح من البطاقة، عدد عشوائي) تُفحص قبل الاسم العاري.
ALLOWED_NAMES = {normalize(w) for w in "بطاقة قائمة قيمة عدد ملف".split()}

# مكتبات الجملة الفعلية: حلّل النص من البيانات، sqrt 144 من الرياضيات
LIBRARY_NAMES = {
    "الرياضيات", "العشوائي", "الوقت", "النظام", "الشبكة", "التشفير",
    "التاريخ", "البيانات", "القاعدة", "الأنماط", "المقابس",
    "المقابس_الحية", "الربط",
}

# أنماط مكتبة رُمح القياسية بصيغة المصدر/الإضافة، لنداء استدعِ/ناد
# من كود المستعمل دون فحص مسبق لملفات المكتبة: (العبارة، عدد الوسائط).
# الاسم الداخلي هو كلمات العبارة مربوطة بـ_ كما في التعريف نفسه.
STDLIB_PATTERNS = [
    ("تحويل البطاقة إلى نص", 1),
    ("قراءة النص في البطاقة", 1),
    ("أخذ قيمة المفتاح من البطاقة أو البديل", 3),
    ("التأكد من الشرط وإلا الرسالة", 2),
    ("مقارنة الفعلي بالمتوقع وإلا الرسالة", 3),
    ("تلخيص الاختبار", 0),
    ("حساب عاملي العدد", 1),
    ("فحص أولية العدد", 1),
    ("إيجاد القاسم المشترك بين عددين", 2),
    ("حساب فيبوناتشي العدد", 1),
    ("حساب متوسط القائمة", 1),
    ("عدّ مرات القيمة في القائمة", 2),
    ("إزالة المكرر من القائمة", 1),
    ("عكس ترتيب القائمة", 1),
    ("عكس النص", 1),
    ("تكرار النص", 2),
    ("عدّ كلمات النص", 1),
    ("فحص بداية النص", 2),
    ("كتابة النص في ملف", 2),
    ("قراءة محتوى ملف", 1),
    ("إضافة النص إلى ملف", 2),
    ("جلب نص الرابط", 1),
    ("إرسال النص إلى الرابط", 2),
    ("جلب بطاقة الرابط", 1),
    ("جلب الرابط برؤوس", 2),
    ("جلب الرد الكامل برؤوس", 2),
    ("تسجيل النداء", 1),
    ("قياس الوقت", 1),
    ("معرفة الوقت الآن", 0),
    ("معرفة تاريخ اليوم", 0),
    ("الانتظار ثواني", 1),
]


def _strip_tanwin(text: str) -> str:
    """بطاقةً ← بطاقة، نصاً ← نص، أولاً ← أول، فعلياً ← فعلي."""
    if "ً" in text:  # تنوين فتح: احذف الحركات وألف التنوين الأخيرة
        bare = _DIACRITICS.sub("", text)
        return bare[:-1] if bare.endswith("ا") and len(bare) > 1 else bare
    return _DIACRITICS.sub("", text) if any(
        ch in text for ch in "ٌٍ") else text


def _is_definite(tok) -> bool:
    """كلمة معرّفة بأل صالحة موضعَ وسيط في عبارة فعلية أو مضافاً إليه."""
    return (tok is not None and not tok.is_string and not tok.is_number
            and tok.norm.startswith("ال") and len(tok.norm) > 2
            and tok.norm not in RESERVED)


def _parse_param_tokens(tokens):
    """وسائط بعد «تأخذ»: تفصلها ثم أو و أو و ملتصقة، والتنوين يُجرَّد.
    «تأخذ لا شيء» تعني صفر وسائط."""
    norms = [t.norm for t in tokens]
    if norms in ([normalize("لا"), normalize("شيء")], [normalize("لاشيء")]):
        return []
    params = []
    after_param = False  # و ملتصقة لا تُجرَّد إلا بعد وسيط بلا فاصل صريح
    for tok in tokens:
        if tok.norm in (normalize("ثم"), normalize("و")):
            after_param = False
            continue
        text = tok.text
        if after_param and text.startswith("و") and len(text) > 1:
            text = text[1:]
        name = _strip_tanwin(text)
        if (tok.is_string or tok.is_number or not name
                or (normalize(name) in RESERVED
                    and normalize(name) not in ALLOWED_NAMES)):
            raise RumhSyntaxError(
                tok.line, f"«{tok.text}» ما صالحاش اسم وسيط بعد «تأخذ».")
        params.append(name)
        after_param = True
    return params


def _analyze_def(phrase_tokens, param_tokens):
    """تعريف دالة بعبارة كاملة. يعيد (الاسم الداخلي، الوسائط، الاسم
    المختصر). مع «تأخذ» العبارة اسم حرفي (مصدر/إضافة)؛ بلا «تأخذ»
    وعبارة متعددة: عبارة فعلية، الكلمات المعرّفة بعد الأولى مواضع
    وسائط وباقي الكلمات حرفية (حوّل البطاقة إلى نص)."""
    if param_tokens is not None:
        params = _parse_param_tokens(param_tokens)
    elif len(phrase_tokens) > 1:
        params = [t.text for t in phrase_tokens[1:] if _is_definite(t)]
    else:
        params = []
    name = "_".join(_strip_tanwin(t.text) for t in phrase_tokens)
    alias = (_strip_tanwin(phrase_tokens[0].text)
             if len(phrase_tokens) > 1 else None)
    if alias == name:
        alias = None
    return name, params, alias


def _pattern_of(phrase_tokens, param_tokens):
    """نمط نداء من تعريف: (كلمات مطبّعة، مواضع وسائط، الاسم الداخلي،
    عدد الوسائط، عبارة فعلية؟)."""
    name, params, _alias = _analyze_def(phrase_tokens, param_tokens)
    if param_tokens is None and len(phrase_tokens) > 1:
        slots = tuple(i > 0 and _is_definite(t)
                      for i, t in enumerate(phrase_tokens))
        return (tuple(t.norm for t in phrase_tokens), slots, name,
                len(params), True)
    return (tuple(t.norm for t in phrase_tokens),
            tuple(False for _ in phrase_tokens), name, len(params), False)


_STDLIB_PATTERN_OBJS = [
    (tuple(normalize(w) for w in phrase.split()),
     tuple(False for _ in phrase.split()),
     "_".join(phrase.split()), count, False)
    for phrase, count in STDLIB_PATTERNS
]


# ---------------------------------------------------------------- الأخطاء
class RumhError(Exception):
    """خطأ رُمح برسالة عربية ورقم سطر المصدر."""

    def __init__(self, line: int, message: str, source_line: str = ""):
        self.line = line
        self.message = message
        self.source_line = source_line
        super().__init__(f"السطر {line}: {message}")

    def format(self) -> str:
        text = f"خطأ في السطر {self.line}: {self.message}"
        if self.source_line:
            text += f"\n  {self.source_line}"
        return text


class RumhSyntaxError(RumhError):
    pass


class RumhRuntimeError(RumhError):
    pass


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


# ---------------------------------------------------------------- الرموز
def _unescape(text):
    """رموز خاصة في النصوص: سطر جديد وجدولة وشرطة مائلة."""
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append({"n": "\n", "t": "\t", "\\": "\\", "«": "«", "»": "»", '"': '"'}.get(nxt, nxt))
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


@dataclass
class Token:
    text: str
    norm: str
    line: int

    @property
    def is_string(self) -> bool:
        return self.text[:1] in ("«", '"')

    @property
    def is_number(self) -> bool:
        return self.text[:1].isdigit()


@dataclass
class LogicalLine:
    number: int
    raw: str
    tokens: list

    def head(self, *words: str) -> bool:
        norms = [t.norm for t in self.tokens]
        return norms[: len(words)] == [normalize(w) for w in words]


def _tokenize_line(number: int, raw: str) -> list:
    tokens = []
    for m in _TOKEN_RE.finditer(raw):
        text = m.group(0)
        if text.isspace():
            continue
        if text in ("،", "؛", "؟"):
            continue  # ترقيم داخل الجملة يُتسامح فيه خارج النصوص
        # النقطة تبقى رمزاً: قد تكون خاتمة جملة (وضع الجمل في Parser)
        if _HINDI.search(text) and not text.startswith(("«", '"')):
            raise RumhSyntaxError(
                number, "الأرقام في هذه اللغة هي 0123456789 فقط.", raw.strip()
            )
        # ،؛؟ ملتصقة بكلمة (الكمبيوتر،) تُفصل عنها وتُهمل
        if not text.startswith(("«", '"')) and any(
                ch in text for ch in "،؛؟"):
            for part in re.split(r"[،؛؟]", text):
                if part:
                    tokens.append(Token(part, normalize(part), number))
            continue
        tokens.append(Token(text, normalize(text), number))
    return tokens


# ---------------------------------------------------------------- الشجرة
@dataclass
class Node:
    kind: str
    line: int
    raw: str
    args: dict = field(default_factory=dict)


def node(kind, line_obj, **args):
    if isinstance(line_obj, LogicalLine):
        return Node(kind, line_obj.number, line_obj.raw.strip(), args)
    return Node(kind, line_obj.line, "", args)


# ---------------------------------------------------------------- محلّل التعبيرات
class ExprParser:
    """يحلّل تعبيراً عربياً بالكلمات إلى عقد AST، لا إلى نص."""

    def __init__(self, line: LogicalLine, tokens=None, allow_in=True,
                 patterns=None):
        self.line = line
        self.tokens = tokens if tokens is not None else line.tokens
        self.pos = 0
        self.allow_in = allow_in
        self.no_field = 0
        self.no_lib_field = 0  # داخل وسائط جملة مكتبة: من+مكتبة ليست معلومة
        self.patterns = patterns or []

    def peek(self, ahead=0):
        i = self.pos + ahead
        return self.tokens[i] if i < len(self.tokens) else None

    def error(self, message):
        return RumhSyntaxError(self.line.number, message, self.line.raw.strip())

    def accept(self, *words):
        norms = [normalize(w) for w in words]
        got = [
            self.tokens[self.pos + i].norm
            if self.pos + i < len(self.tokens)
            else None
            for i in range(len(norms))
        ]
        if got == norms:
            self.pos += len(norms)
            return True
        return False

    def expect(self, *words, hint=""):
        if not self.accept(*words):
            raise self.error(hint or f"كنت أنتظر «{' '.join(words)}» هنا.")

    def expect_name(self, what="اسم"):
        tok = self.peek()
        if (tok is None or tok.is_string or tok.is_number
                or (tok.norm in RESERVED
                    and tok.norm not in ALLOWED_NAMES)):
            raise self.error(f"كنت أنتظر {what} هنا.")
        self.pos += 1
        return tok.text

    def expect_string(self, hint):
        tok = self.peek()
        if tok is None or not tok.is_string:
            raise self.error(hint)
        self.pos += 1
        return _unescape(tok.text[1:-1])

    def at_end(self):
        return self.pos >= len(self.tokens)

    def ensure_end(self):
        if not self.at_end():
            rest = " ".join(t.text for t in self.tokens[self.pos:])
            raise self.error(f"ما فهمتش بقية السطر: «{rest}».")

    def n(self, kind, **args):
        return node(kind, self.line, **args)

    # القواعد، من الأضعف ربطاً إلى الأقوى
    def parse(self):
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while self.accept("أو"):
            left = self.n("or", left=left, right=self.parse_and())
        return left

    def parse_and(self):
        left = self.parse_not()
        while self.accept("و"):
            left = self.n("and", left=left, right=self.parse_not())
        return left

    def parse_not(self):
        if self.accept("ليس"):
            return self.n("not", value=self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self):
        left = self.parse_additive()
        ops = [
            (("أكبر", "من", "أو", "يساوي"), ">="),
            (("أصغر", "من", "أو", "يساوي"), "<="),
            (("لا", "يساوي"), "!="),
            (("مختلف", "عن"), "!="),
            (("أكبر", "من"), ">"),
            (("أصغر", "من"), "<"),
            (("يساوي",), "=="),
            (("ليس", "في"), "not in"),
            (("يحتوي",), "contains"),
        ]
        for words, op in ops:
            if self.accept(*words):
                return self.n("compare", op=op, left=left,
                              right=self.parse_additive())
        tok = self.peek()
        if tok is not None and tok.text in (">=", "<=", "==", "!=", ">", "<"):
            self.pos += 1
            return self.n("compare", op=tok.text, left=left,
                          right=self.parse_additive())
        if self.allow_in and self.accept("في"):
            return self.n("compare", op="in", left=left,
                          right=self.parse_additive())
        return left

    def parse_additive(self):
        left = self.parse_term()
        while True:
            if self.accept("زائد") or self.accept("+"):
                left = self.n("binop", op="+", left=left, right=self.parse_term())
            elif self.accept("ناقص") or self.accept("-"):
                left = self.n("binop", op="-", left=left, right=self.parse_term())
            else:
                return left

    def parse_term(self):
        left = self.parse_factor()
        while True:
            if self.accept("مضروب", "في") or self.accept("*"):
                left = self.n("binop", op="*", left=left, right=self.parse_factor())
            elif self.accept("مقسوم", "على") or self.accept("/"):
                left = self.n("binop", op="/", left=left, right=self.parse_factor())
            elif self.accept("باقي", "قسمة") or self.accept("%"):
                left = self.n("binop", op="%", left=left, right=self.parse_factor())
            else:
                return left

    def parse_factor(self):
        if self.accept("ناقص") or self.accept("-"):
            return self.n("neg", value=self.parse_factor())
        base = self.parse_atom()
        if self.accept("أس"):
            return self.n("binop", op="**", left=base, right=self.parse_factor())
        return base

    def _call_args(self):
        tok = self.peek()
        if tok is None or tok.norm == normalize("ثم"):
            return []
        args = [self.parse_additive()]
        while self.accept("و"):
            args.append(self.parse_additive())
        return args

    # -- نداءات العبارات الكاملة وجمل المكتبات (1.6.0)
    def _phrase_args(self, count):
        """وسائط بعد عبارة استدعِ/ناد: عند <وسيط> و <وسيط>، أو عارية
        بعدد وسائط التعريف مفصولة بـو."""
        if self.accept("عند"):
            if count == 0:
                return []
            args = [self.parse_additive()]
            while len(args) < count and (self.accept("و")
                                         or self.accept("ثم")):
                args.append(self.parse_additive())
            return args
        args = []
        for i in range(count):
            if i:
                self.accept("و")
            args.append(self.parse_additive())
        return args

    def _match_literal_phrase(self, patterns):
        """عبارة حرفية كاملة عند الموضع الحالي (الأطول أولاً)."""
        best = None
        for pat in patterns:
            words = pat[0]
            got = [self.tokens[self.pos + i].norm
                   if self.pos + i < len(self.tokens) else None
                   for i in range(len(words))]
            if got == list(words) and (best is None
                                       or len(words) > len(best[0])):
                best = pat
        return best

    def _try_verb_pattern(self, pat):
        """عبارة فعلية عارية: حوّل بطاقتي إلى نص. يعيد عقدة أو None
        مع إرجاع الموضع عند عدم المطابقة."""
        words, slots, name, _count, _verb = pat
        tok = self.peek()
        if tok is None or tok.norm != words[0]:
            return None
        saved = self.pos
        self.pos += 1
        args = []
        try:
            for word, is_slot in zip(words[1:], slots[1:]):
                if is_slot:
                    args.append(self.parse_additive())
                elif not self.accept(word):
                    self.pos = saved
                    return None
        except RumhSyntaxError:
            self.pos = saved
            return None
        return self.n("call", name=name, args=args)

    def _try_phrase_call(self, include_stdlib=True):
        """بعد استدعِ/ناد: عبارة معرفة في نفس المصدر أو من أنماط
        المكتبة القياسية، ثم الوسائط. None عند عدم المطابقة."""
        patterns = list(self.patterns)
        if include_stdlib:
            patterns += _STDLIB_PATTERN_OBJS
        pat = self._match_literal_phrase(patterns)
        if pat is not None:
            self.pos += len(pat[0])
            return self.n("call", name=pat[2],
                          args=self._phrase_args(pat[3]))
        verb = [p for p in self.patterns if p[4]]
        for pat in sorted(verb, key=lambda p: -len(p[0])):
            node_ = self._try_verb_pattern(pat)
            if node_ is not None:
                return node_
        return None

    _ARG_STOPS = {normalize(w) for w in (
        "ثم و أو إلى في من عند إذن يساوي أكبر أصغر مختلف لا يحتوي "
        "زائد مضروب مقسوم باقي أس بحروف جديد مرات مرة نهاية وإلا "
        "حيث فيها على بـ بقيمة بمقدار").split()}

    def _can_start_arg(self, tok):
        if tok is None:
            return False
        if tok.is_number or tok.is_string:
            return True
        if tok.text in ("(", "-"):
            return True
        return tok.norm not in self._ARG_STOPS and tok.text not in (
            ")", ">", "<", ">=", "<=", "==", "!=")

    def _try_library_sentence(self):
        """<أسلوب> <وسيط> (و <وسيط>)* من <مكتبة>:
        حلّل النص من البيانات، طابق النص و النمط من الأنماط."""
        tok = self.peek()
        if (tok is None or tok.is_string or tok.is_number
                or tok.norm in {normalize(w) for w in (
                    "قيمة العنصر محتوى نتيجة سرد ناتج ابدأ قائمة بطاقة "
                    "إذا كرر لكل طالما دالة حاول صنف خادم عندما وإلا "
                    "نهاية ضع اطبع اسأل أرجع اخرج تابع أعط أنهِ زد نقص "
                    "ناد استدعِ صحيح خطأ لاشيء ليس").split()}
                or not self._can_start_arg(self.peek(1))):
            return None
        saved = self.pos
        method = tok.text
        self.pos += 1
        try:
            self.no_lib_field += 1
            try:
                args = [self.parse_additive()]
                while self.accept("و"):
                    args.append(self.parse_additive())
            finally:
                self.no_lib_field -= 1
            if self.accept("من"):
                lib = self.peek()
                if lib is not None and lib.text in LIBRARY_NAMES:
                    self.pos += 1
                    return self.n("method_call", method=method,
                                  obj=lib.text, args=args)
        except RumhSyntaxError:
            pass
        self.pos = saved
        return None

    def parse_atom(self):
        tok = self.peek()
        if tok is None:
            raise self.error("السطر ناقص: كنت أنتظر قيمة هنا.")
        if tok.is_number:
            self.pos += 1
            value = float(tok.text) if "." in tok.text else int(tok.text)
            return self.n("literal", value=value)
        if tok.is_string:
            self.pos += 1
            return self.n("literal", value=_unescape(tok.text[1:-1]))
        if tok.text == "(":
            self.pos += 1
            inner = self.parse()
            if not self.accept(")"):
                raise self.error("القوس ما تسدّش.")
            return inner
        if self.accept("صحيح"):
            return self.n("literal", value=True)
        if self.accept("خطأ"):
            return self.n("literal", value=False)
        if self.accept("لاشيء"):
            return self.n("literal", value=None)
        if tok.norm == normalize("استدعِ"):
            self.pos += 1
            call = self._try_phrase_call()
            if call is not None:
                return call
            name = self.expect_name("عبارة الدالة بعد «استدعِ»")
            args = self._call_args() if self.accept("عند") else []
            return self.n("call", name=name, args=args)
        # عبارة فعلية معرفة في نفس المصدر تسبق المدمجات والإضافة:
        # حوّل بطاقتي إلى نص، خذ قيمة_المفتاح أو «مجهول»
        verb = [p for p in self.patterns if p[4]]
        for pat in sorted(verb, key=lambda p: -len(p[0])):
            call = self._try_verb_pattern(pat)
            if call is not None:
                return call
        # احسب مجموع أرقامي: أمر حساب تعبير ما لم تعرّف عبارة احسب
        if (tok.norm == normalize("احسب")
                and self._can_start_arg(self.peek(1))):
            self.pos += 1
            return self.parse_additive()
        if tok.norm in {normalize(w) for w in
                        "احسبه احسبها خذه خذها إياه إياها".split()}:
            self.pos += 1
            return self.n("name", name="آخر_قيمة")
        lib_call = self._try_library_sentence()
        if lib_call is not None:
            return lib_call
        # حلّل النص عارية = تحليل JSON من البيانات، ما لم تكن معرفة
        # دالة مستخدم (العبارة أعلاه) أو نداء عند/من مكتبة صريحاً
        nxt = self.peek(1)
        if (tok.norm in (normalize("حلّل"), normalize("حلل"))
                and nxt is not None
                and nxt.norm not in (normalize("من"), normalize("عند"))
                and self._can_start_arg(nxt)):
            self.pos += 1
            return self.n("method_call", method="حلّل", obj="البيانات",
                          args=[self.parse_additive()])
        if self.accept("قائمة", "فارغة"):
            return self.n("list", items=[])
        if self.accept("قائمة", "من", "كل"):
            var = self.expect_name("اسم العنصر بعد «قائمة من كل»")
            self.expect("في", hint="اكتب: قائمة من كل رقم في الأرقام حيث الشرط فيها القيمة.")
            source = self.parse_additive()
            cond = None
            if self.accept("حيث"):
                cond = self.parse()
            self.expect("فيها",
                        hint="اكتب: قائمة من كل رقم في الأرقام فيها رقم مضروب في 2.")
            return self.n("comprehension", name=var, source=source,
                          cond=cond, value=self.parse_additive())
        if self.accept("قائمة", "فيها"):
            items = [self.parse_additive()]
            while self.accept("ثم"):
                items.append(self.parse_additive())
            return self.n("list", items=items)
        if self.accept("بطاقة", "فارغة"):
            return self.n("card", pairs=[])
        if self.accept("بطاقة", "فيها"):
            pairs = []
            while True:
                key = self.expect_name("اسم المعلومة في البطاقة")
                pairs.append((key, self.parse_additive()))
                if not self.accept("ثم"):
                    break
            return self.n("card", pairs=pairs)
        if self.accept("أكبر", "قيمة", "في"):
            return self.n("builtin", name="max", value=self.parse_factor())
        if self.accept("أصغر", "قيمة", "في"):
            return self.n("builtin", name="min", value=self.parse_factor())
        if self.accept("طول"):
            return self.n("builtin", name="len", value=self.parse_factor())
        if self.accept("مجموع"):
            return self.n("builtin", name="sum", value=self.parse_factor())
        if self.accept("تقريب"):
            return self.n("builtin", name="round", value=self.parse_factor())
        if self.accept("مطلق"):
            return self.n("builtin", name="abs", value=self.parse_factor())
        if self.accept("اليوم"):
            return self.n("today")
        if self.accept("الوقت", "الآن"):
            return self.n("now")
        if self.accept("عدد", "عشوائي", "من"):
            low = self.parse_additive()
            self.expect("إلى", hint="اكتب: عدد عشوائي من 1 إلى 100.")
            return self.n("randint", low=low, high=self.parse_additive())
        if self.accept("اختر", "عنصر", "عشوائي", "من"):
            return self.n("choice", value=self.parse_atom())
        if self.accept("الجذر", "التربيعي"):
            if not (self.accept("من") or self.accept("ل")):
                raise self.error("اكتب: الجذر التربيعي من 81.")
            return self.n("sqrt", value=self.parse_factor())
        if self.accept("قسّم"):
            value = self.parse_additive()
            self.expect("على", hint="اكتب: قسّم النص على «,».")
            return self.n("split", value=value, sep=self.parse_additive())
        if self.accept("اجمع"):
            value = self.parse_additive()
            self.expect("بـ", hint="اكتب: اجمع القائمة بـ«-».")
            return self.n("join", value=value, sep=self.parse_additive())
        if self.accept("استبدل"):
            old = self.parse_additive()
            self.expect("بـ", hint="اكتب: استبدل «أ» بـ«ب» في النص.")
            new = self.parse_additive()
            self.expect("في", hint="اكتب: استبدل «أ» بـ«ب» في النص.")
            return self.n("replace", old=old, new=new,
                          value=self.parse_additive())
        if self.accept("قيمة", "مخزنة"):
            key = self.expect_string("اكتب المفتاح بين « »: قيمة مخزنة «النقط».")
            return self.n("stored", key=key)
        if self.accept("حوّل"):
            value = self.parse_additive()
            self.expect("إلى", "نص", hint="اكتب: حوّل البطاقة إلى نص.")
            return self.n("to_json", value=value)
        if self.accept("محتوى", "ملف"):
            return self.n("read_file", path=self.parse_atom())
        if self.accept("اجلب", "من"):
            return self.n("fetch", url=self.parse_additive())
        if self.accept("ابدأ", "مهمة"):
            fname = self.expect_name("اسم الدالة بعد «ابدأ مهمة»")
            args = self._call_args() if self.accept("عند") else []
            return self.n("task_start", name=fname, args=args)
        if self.accept("نتيجة", "مهمة"):
            return self.n("task_result", value=self.parse_atom())
        if self.accept("سرد", "مجلد"):
            return self.n("list_dir", path=self.parse_atom())
        if self.accept("ناتج", "أمر"):
            return self.n("run_command", command=self.parse_additive())
        if self.accept("صفحة"):
            self.expect("عنوانها",
                        hint="اكتب: صفحة عنوانها «موقعي» فيها عنوان كبير «مرحباً».")
            title = self.expect_string("اكتب عنوان الصفحة بين « ».")
            self.expect("فيها",
                        hint="اكتب: صفحة عنوانها «موقعي» فيها عنوان كبير «مرحباً».")
            parts = []
            while True:
                if self.accept("عنوان", "كبير"):
                    tag = "h1"
                elif self.accept("فقرة"):
                    tag = "p"
                elif self.accept("زر"):
                    tag = "button"
                else:
                    raise self.error("في الصفحة اكتب: عنوان كبير، فقرة، أو زر.")
                parts.append((tag, self.parse_additive()))
                if not self.accept("ثم"):
                    break
            return self.n("page", title=title, parts=parts)
        if self.accept("العنصر"):
            self.accept("رقم")
            self.no_field += 1
            try:
                index = self.parse_atom()
            finally:
                self.no_field -= 1
            self.expect("من", hint="اكتب: العنصر 1 من اسم القائمة.")
            return self.n("index", index=index, container=self.parse_atom())
        if self.accept("خزّن", "من") or self.accept("عدد", "من"):
            method = self.tokens[self.pos - 2].text
            obj = self.expect_name("اسم المكتبة")
            self.expect("عند", hint="اكتب: خزّن من القاعدة عند «المفتاح» و القيمة.")
            return self.n("method_call", method=method, obj=obj,
                          args=self._call_args())
        if self.accept("قيمة", "من"):
            obj = self.expect_name("اسم المكتبة")
            self.expect("عند", hint="اكتب: قيمة من القاعدة عند «المفتاح».")
            return self.n("method_call", method="قيمة", obj=obj,
                          args=self._call_args())
        # قيمة عارية متغير (وسيط قيمةً) ما لم تتبعها قيمة مفتاح:
        # قيمة مفتاح من بطاقة ديناميكية، وقيمة وحدها/قبل عامل اسم
        if (tok.norm == normalize("قيمة")
                and self._can_start_arg(self.peek(1))):
            self.pos += 1
            self.no_field += 1
            try:
                key = self.parse_additive()
            finally:
                self.no_field -= 1
            self.expect("من", hint="اكتب: قيمة المفتاح من البطاقة.")
            obj = self.expect_name("اسم البطاقة أو الشيء")
            return self.n("dynamic_field", key=key, obj=obj)
        # «نسّق» تنسيق نص: نسّق «الاسم {}» عند الاسم و العمر.
        # لا تُحجز الكلمة: نسّق عند... نداء دالة مستخدم، ونسّق من
        # التاريخ دالة مكتبة، فلا تكون تنسيقاً إلا بلا عند/من بعدها.
        nxt = self.peek(1)
        if (tok.norm in (normalize("نسّق"), normalize("نسق"))
                and not (nxt is not None and nxt.norm in (
                    normalize("عند"), normalize("من")))):
            self.pos += 1
            fmt = self.parse_additive()
            args = self._call_args() if self.accept("عند") else []
            return self.n("format", fmt=fmt, args=args)
        # «التالي من المولد»: قيمة المولد التالية أو لاشيء عند النهاية
        if (tok.norm == normalize("التالي") and nxt is not None
                and nxt.norm == normalize("من")):
            self.pos += 2
            return self.n("gen_next", value=self.parse_atom())
        # «طابق» كلمة المطابقة، لكنها أيضاً دالة مكتبة الأنماط:
        # طابق من الأنماط عند النص و النمط
        nxt = self.peek(1)
        if (tok.norm == normalize("طابق") and nxt is not None
                and nxt.norm == normalize("من")):
            self.pos += 1
            name = "طابق"
        else:
            name = self.expect_name("قيمة أو اسم متغير")
        if self.accept("جديد"):
            fields = []
            while True:
                key = self.expect_name("اسم المعلومة")
                fields.append((key, self.parse_additive()))
                if not self.accept("ثم"):
                    break
            return self.n("new", class_name=name, fields=fields)
        if self.accept("عند"):
            return self.n("call", name=name, args=self._call_args())
        if self.accept("بحروف", "كبيرة"):
            return self.n("upper", name=name)
        if self.accept("بحروف", "صغيرة"):
            return self.n("lower", name=name)
        if not self.no_field and self.peek() is not None \
                and self.peek().norm == normalize("من"):
            obj_tok = self.peek(1)
            after = self.peek(2)
            # داخل وسائط جملة مكتبة، «من البيانات» خاتمة الجملة لا
            # معلومة، ما لم تتبعها عند (نداء مكتبة صريح متداخل)
            lib_tail = (self.no_lib_field and obj_tok is not None
                        and obj_tok.text in LIBRARY_NAMES
                        and not (after is not None
                                 and after.norm == normalize("عند")))
            if not lib_tail:
                self.pos += 1
                obj = self.expect_name("اسم البطاقة أو الشيء")
                if self.accept("عند"):
                    return self.n("method_call", method=name, obj=obj,
                                  args=self._call_args())
                return self.n("field", field=name, obj=obj)
        # إضافة: عمر التلميذ، اسم البطاقة، لغة الكتاب
        obj_tok = self.peek()
        after = self.peek(1)
        verb_starts = {p[0][0] for p in self.patterns if p[4]}
        if ((_is_definite(obj_tok)
                or (obj_tok is not None
                    and obj_tok.norm == normalize("نفسه")))
                and not name.startswith("ال")
                and normalize(name) not in verb_starts
                and not (after is not None
                         and after.norm == normalize("عند"))):
            self.pos += 1
            return self.n("field", field=name, obj=obj_tok.text)
        return self.n("name", name=name)


# ---------------------------------------------------------------- أسلوب الرسالة
# أريد أن تطبع ← اطبع، أرجو أن تضع ← ضع...
_SECOND_PERSON = {
    normalize(k): v for k, v in [
        ("تطبع", "اطبع"), ("تضع", "ضع"), ("تزيد", "زد"),
        ("تنقص", "نقص"), ("تسأل", "اسأل"), ("ترجع", "أرجع"),
        ("تضيف", "أضف"), ("تحذف", "احذف"), ("ترتب", "رتب"),
        ("تعكس", "اعكس"), ("تحفظ", "احفظ"), ("تخزن", "خزّن"),
        ("تستورد", "استورد"), ("تستعمل", "استعمل"),
        ("تنتظر", "انتظر"), ("ترسل", "أرسل"), ("تستدعي", "استدعِ"),
        ("تنادي", "ناد"), ("تكرر", "كرر"), ("تخرج", "اخرج"),
        ("تتابع", "تابع"), ("تعطي", "أعط"), ("تنهي", "أنهِ"),
        ("تحسب", "احسب"),
    ]
}
_STATEMENT_STARTERS = {normalize(w) for w in (
    "اطبع ضع زد نقص اسأل أرجع أضف احذف رتب اعكس احفظ خزّن استورد "
    "استعمل انتظر أرسل استدعِ ناد كرر اخرج تابع أعط أنهِ احسب خذ "
    "حلّل إذا لكل طالما حاول أريد أرجو اطبعه اطبعها ضعه ضعها "
    "احسبه احسبها خذه خذها أضفه أضفها").split()}
_CONNECTORS = [
    tuple(normalize(w) for w in phrase.split())
    for phrase in ("بعد ذلك", "في البداية", "من فضلك", "أولاً", "ثم",
                   "أخيراً", "وبعدها")
]
_SALUTATIONS = [
    tuple(normalize(w) for w in phrase.split())
    for phrase in ("إلى الكمبيوتر", "إلى الحاسوب", "أيها الكمبيوتر",
                   "أيها الحاسوب")
]
_CLOSINGS = {
    tuple(normalize(w) for w in phrase.split())
    for phrase in ("وشكراً", "شكراً", "انتهت الرسالة", "مع السلامة")
}


def _letter_tokens(tokens):
    """تحية وختام وروابط بداية الجملة وأريد أن وفاء النتيجة، تُجرَّد
    من أول السطر قبل التحليل. يعيد [] لسطر يُتخطى كله."""
    while tokens:
        norms = tuple(t.norm for t in tokens)
        if norms in _CLOSINGS:
            return []
        stripped = False
        for phrase in _SALUTATIONS + _CONNECTORS:
            if norms[:len(phrase)] == phrase:
                tokens = tokens[len(phrase):]
                stripped = True
                break
        if stripped:
            continue
        if (len(tokens) > 2
                and norms[:2] in ((normalize("أريد"), normalize("أن")),
                                  (normalize("أرجو"), normalize("أن")))
                and norms[2] in _SECOND_PERSON):
            imp = _SECOND_PERSON[norms[2]]
            tokens = [Token(imp, normalize(imp), tokens[0].line)] \
                + tokens[3:]
            continue
        first = tokens[0]
        if (len(first.text) > 1 and first.text.startswith("ف")
                and not first.is_string
                and normalize(first.text[1:]) in _STATEMENT_STARTERS):
            rest = first.text[1:]
            tokens = [Token(rest, normalize(rest), first.line)] \
                + tokens[1:]
            continue
        break
    return tokens


# ---------------------------------------------------------------- محلّل التعليمات
class Parser:
    """يحوّل أسطر رُمح إلى قائمة تعليمات AST متداخلة بالكتل."""

    def __init__(self, source: str):
        self.raw_lines = source.splitlines()
        tokenized = []
        for i, raw in enumerate(self.raw_lines, start=1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            tokens = _tokenize_line(i, raw)
            if tokens and tokens[0].norm == normalize("ملاحظة"):
                continue
            if tokens:
                tokenized.append((i, raw, tokens))
        self.lines = []
        # وضع الجمل: نقطة قائمة بذاتها خارج النصوص والأعداد العشرية
        # خاتمةُ جملة كالفاصلة المنقوطة، والجملة قد تمتد أسطراً
        # والأسطر الجديدة مسافات. فاتحات الكتل وخاتماتها جمل وحدها
        # (إذا ... إذن. / نهاية الشرط.). بلا نقاط: التحليل بالأسطر.
        if any(t.text == "." for _i, _r, toks in tokenized for t in toks):
            chunk = []
            chunks = []
            for _i, _raw, toks in tokenized:
                for tok in toks:
                    if tok.text == ".":
                        chunks.append(chunk)
                        chunk = []
                    else:
                        chunk.append(tok)
            chunks.append(chunk)
            for chunk in chunks:
                tokens = _letter_tokens(chunk)
                if tokens:
                    raw = " ".join(t.text for t in chunk)
                    self.lines.append(
                        LogicalLine(chunk[0].line, raw, tokens))
        else:
            for i, raw, toks in tokenized:
                tokens = _letter_tokens(toks)
                if tokens:
                    self.lines.append(LogicalLine(i, raw, tokens))
        self.pos = 0
        self.patterns = self._prescan()

    def _prescan(self):
        """أنماط عبارات الدوال المعرفة في نفس المصدر، لندائها جملةً
        قبل بلوغ تعريفها. أساليب الأصناف تبقى بالاسم الواحد فتُتخطى."""
        patterns = []
        class_depth = 0
        for line in self.lines:
            if line.head("صنف"):
                class_depth += 1
                continue
            if line.head("نهاية", "الصنف"):
                class_depth = max(0, class_depth - 1)
                continue
            if class_depth or not line.head("دالة"):
                continue
            rest = line.tokens[1:]
            if rest and rest[0].norm == normalize("مولدة"):
                continue
            split = next((i for i, t in enumerate(rest)
                          if t.norm == normalize("تأخذ")), None)
            phrase = rest if split is None else rest[:split]
            params = None if split is None else rest[split + 1:]
            if not phrase:
                continue
            try:
                pattern = _pattern_of(phrase, params)
            except RumhSyntaxError:
                continue  # parse_function سيرفع الخطأ الصحيح لاحقاً
            patterns = [p for p in patterns if p[2] != pattern[2]]
            patterns.append(pattern)
        return patterns

    def _expr(self, line, tokens=None):
        return ExprParser(line, tokens=tokens, patterns=self.patterns)

    def current(self):
        return self.lines[self.pos] if self.pos < len(self.lines) else None

    def error(self, line, message):
        return RumhSyntaxError(line.number, message, line.raw.strip())

    def parse_program(self):
        body = self.parse_block(stops=())
        line = self.current()
        if line is not None:
            raise self.error(
                line, "هاد السطر ما عندوش كتلة مفتوحة قبلو. راجع «نهاية» و«وإلا»."
            )
        return body

    def parse_block(self, stops):
        body = []
        while True:
            line = self.current()
            if line is None or any(line.head(*s) for s in stops):
                return body
            body.append(self.parse_statement())

    def expect_end(self, kind, opener):
        line = self.current()
        if line is None or not line.head("نهاية", kind):
            raise self.error(opener, f"نسيتي «نهاية {kind}» باش تسدّ هاد الكتلة.")
        self.pos += 1

    def _try_library_statement(self, line):
        p = self._expr(line)
        call = p._try_library_sentence()
        if call is not None and p.at_end():
            self.pos += 1
            return node("expr_stmt", line, value=call)
        return None

    def _assign_target(self, p, line, value):
        """هدف ضع/ضعه بعد «في»: متغير، أو معلومة من شيء، أو إضافة
        (ضع 16 في عمر التلميذ)."""
        n = lambda kind, **a: node(kind, line, **a)  # noqa: E731
        name = p.expect_name("اسم المتغير")
        if p.accept("من"):
            obj = p.expect_name("اسم البطاقة أو الشيء")
            p.ensure_end()
            return n("set_field", field=name, obj=obj, value=value)
        obj_tok = p.peek()
        after = p.peek(1)
        if ((_is_definite(obj_tok)
                or (obj_tok is not None
                    and obj_tok.norm == normalize("نفسه")))
                and not name.startswith("ال")
                and not (after is not None
                         and after.norm == normalize("عند"))):
            p.pos += 1
            p.ensure_end()
            return n("set_field", field=name, obj=obj_tok.text,
                     value=value)
        p.ensure_end()
        return n("assign", name=name, value=value)

    def parse_statement(self):
        line = self.current()
        if line.head("إذا"):
            return self.parse_if()
        if line.head("كرر") or line.head("لكل") or line.head("طالما"):
            return self.parse_loop()
        if line.head("دالة") or line.head("مزخرفة"):
            return self.parse_function()
        if line.head("حاول"):
            return self.parse_try()
        if line.head("صنف"):
            return self.parse_class()
        if line.head("خادم"):
            return self.parse_server()
        if line.head("طابق"):
            # طابق النص و النمط من الأنماط جملة مكتبة، ما لم تتبعها
            # حالات عندما (مطابقة)
            nxt = self.lines[self.pos + 1] \
                if self.pos + 1 < len(self.lines) else None
            if nxt is None or not nxt.head("عندما"):
                stmt = self._try_library_statement(line)
                if stmt is not None:
                    return stmt
            return self.parse_match()
        if line.head("أرسل") or line.head("خزّن") \
                or line.head("احذف") or line.head("أضف"):
            stmt = self._try_library_statement(line)
            if stmt is not None:
                return stmt
        if line.head("وإلا") or line.head("نهاية") or line.head("عندما"):
            raise self.error(
                line, "هاد السطر ما عندوش كتلة مفتوحة قبلو. راجع «نهاية» و«وإلا»."
            )
        self.pos += 1
        p = self._expr(line)
        n = lambda kind, **a: node(kind, line, **a)  # noqa: E731
        if p.accept("ضعه") or p.accept("ضعها"):
            if p.accept("فيها"):
                p.ensure_end()
                return n("append_last")
            value = n("name", name="آخر_قيمة")
            p.expect("في", hint="اكتب: ضعه في اسم المتغير، أو ضعه فيها.")
            return self._assign_target(p, line, value)
        if p.accept("ضع"):
            p.allow_in = False
            value = p.parse()
            p.expect("في", hint="اكتب: ضع القيمة في اسم المتغير.")
            return self._assign_target(p, line, value)
        if p.accept("زد") or p.accept("نقص"):
            delta_sign = 1 if line.tokens[0].norm == normalize("زد") else -1
            name = p.expect_name("اسم المتغير")
            p.expect("بمقدار", hint="اكتب: زد العداد بمقدار 1.")
            value = p.parse()
            p.ensure_end()
            return n("augment", name=name, sign=delta_sign, value=value)
        if p.accept("اطبعه") or p.accept("اطبعها"):
            values = [n("name", name="آخر_قيمة")]
            while p.accept("ثم"):
                values.append(p.parse())
            p.ensure_end()
            return n("print", values=values)
        if p.accept("اطبع"):
            values = [p.parse()]
            while p.accept("ثم"):
                values.append(p.parse())
            p.ensure_end()
            return n("print", values=values)
        if p.accept("اسأل"):
            numeric = p.accept("عن", "عدد")
            prompt = p.expect_string(
                "اكتب السؤال بين « »: اسأل «ما اسمك؟» وضع الجواب في الاسم."
            )
            p.expect("وضع", "الجواب", "في",
                     hint="اكتب: وضع الجواب في اسم المتغير.")
            name = p.expect_name("اسم المتغير")
            p.ensure_end()
            return n("ask", prompt=prompt, name=name, numeric=numeric)
        if p.accept("أعط"):
            value = p.parse()
            p.ensure_end()
            return n("yield", value=value)
        if p.accept("أرجع"):
            value = None if p.at_end() else p.parse()
            p.ensure_end()
            return n("return", value=value)
        if p.accept("اخرج"):
            p.accept("من", "الحلقة")
            p.ensure_end()
            return n("break")
        if p.accept("تابع"):
            p.ensure_end()
            return n("continue")
        if p.accept("أنهِ"):
            code = None
            if p.accept("برمز"):
                code = p.parse()
            p.ensure_end()
            return n("exit", value=code)
        if p.accept("ناد"):
            call = p._try_phrase_call()
            if call is not None:
                p.ensure_end()
                return n("expr_stmt", value=call)
            name = p.expect_name("اسم الدالة")
            args = []
            if p.accept("عند"):
                args.append(p.parse_additive())
                while p.accept("ثم") or p.accept("و"):
                    args.append(p.parse_additive())
            p.ensure_end()
            return n("expr_stmt", value=n("call", name=name, args=args))
        if p.accept("أضفه") or p.accept("أضفها"):
            value = n("name", name="آخر_قيمة")
            p.expect("إلى", hint="اكتب: أضفه إلى اسم القائمة.")
            if p.accept("ملف"):
                path = self._path_expr(p, line)
                p.ensure_end()
                return n("append_file", value=value, path=path)
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            return n("list_append", name=name, value=value)
        if p.accept("أضف"):
            value = p.parse_additive()
            p.expect("إلى", hint="اكتب: أضف القيمة إلى القائمة.")
            if p.accept("ملف"):
                path = self._path_expr(p, line)
                p.ensure_end()
                return n("append_file", value=value, path=path)
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            return n("list_append", name=name, value=value)
        if p.accept("احذف"):
            value = p.parse_additive()
            p.expect("من", hint="اكتب: احذف القيمة من القائمة.")
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            return n("list_remove", name=name, value=value)
        if p.accept("رتب"):
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            return n("list_sort", name=name)
        if p.accept("اعكس"):
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            return n("list_reverse", name=name)
        if p.accept("احفظ"):
            value = p.parse_additive()
            p.expect("في", "ملف", hint="اكتب: احفظ النص في ملف «index.html».")
            path = self._path_expr(p, line)
            p.ensure_end()
            return n("save_file", value=value, path=path)
        if p.accept("خزّن"):
            key = p.expect_string("اكتب المفتاح بين « »: خزّن «النقط» بقيمة 50.")
            p.expect("بقيمة", hint="اكتب: خزّن «النقط» بقيمة 50.")
            value = p.parse()
            p.ensure_end()
            return n("store", key=key, value=value)
        if p.accept("استورد") or p.accept("استعمل", "ملف"):
            p.accept("ملف")
            path = p.expect_string(
                "اكتب اسم الملف بين « »: استورد ملف «helpers.rumh».")
            alias = None
            if p.accept("باسم"):
                alias = p.expect_name("اسم الوحدة")
            p.ensure_end()
            return n("import_file", path=path, alias=alias)
        if p.accept("استعمل", "مكتبة"):
            name = p.expect_name("اسم المكتبة")
            p.ensure_end()
            return n("use_library", name=name)
        if p.accept("انتظر"):
            secs = p.parse_additive()
            p.accept("ثواني") or p.accept("ثانية")
            p.ensure_end()
            return n("sleep", value=secs)
        if p.accept("أرسل"):
            value = p.parse_additive()
            p.expect("إلى", hint="اكتب: أرسل النص إلى «https://example.com».")
            url = p.parse_additive()
            p.ensure_end()
            return n("send", value=value, url=url)
        value = p.parse()
        p.ensure_end()
        return n("expr_stmt", value=value)

    def _path_expr(self, p, line):
        tok = p.peek()
        if tok is not None and tok.is_string:
            p.pos += 1
            return node("literal", line, value=_unescape(tok.text[1:-1]))
        return p.parse_additive()

    def parse_server(self):
        line = self.current()
        p = self._expr(line)
        p.expect("خادم", "على", "المنفذ")
        port = p.parse_additive()
        p.ensure_end()
        self.pos += 1
        routes, fallback = [], None
        while True:
            nxt = self.current()
            if nxt is None:
                raise self.error(line, "نسيتي «نهاية الخادم» باش تسدّ هاد الكتلة.")
            if nxt.head("نهاية", "الخادم"):
                break
            rp = self._expr(nxt)
            if nxt.head("عند", "طلب"):
                rp.expect("عند", "طلب")
                path = rp.expect_string(
                    "اكتب المسار بين « »: عند طلب «/» أرجع صفحة...")
                rp.expect("أرجع", hint="اكتب: عند طلب «/» أرجع القيمة.")
                routes.append((path, rp.parse()))
                rp.ensure_end()
            elif nxt.head("وإلا"):
                rp.expect("وإلا")
                rp.expect("أرجع", hint="اكتب: وإلا أرجع «ما تلقاش».")
                fallback = rp.parse()
                rp.ensure_end()
            else:
                raise self.error(
                    nxt, "داخل الخادم اكتب: عند طلب «/» أرجع القيمة.")
            self.pos += 1
        self.expect_end("الخادم", line)
        return node("server", line, port=port, routes=routes,
                    fallback=fallback)

    def _split_consequence(self, tokens, start):
        """إذا <شرط> ف<تعليمة> في سطر واحد: يقسم عند فاء النتيجة
        (ملتصقة بأمر أو وحدها) أو إذن متبوعة بتعليمة."""
        for i in range(start + 1, len(tokens)):
            tok = tokens[i]
            if tok.is_string or tok.is_number:
                continue
            if tok.norm == normalize("ف") and i + 1 < len(tokens):
                return tokens[start:i], tokens[i + 1:]
            if tok.norm == normalize("إذن") and i + 1 < len(tokens):
                return tokens[start:i], tokens[i + 1:]
            if (len(tok.text) > 1 and tok.text.startswith("ف")
                    and normalize(tok.text[1:]) in _STATEMENT_STARTERS):
                return tokens[start:i], tokens[i:]
        return None

    def _single_statement(self, line, stmt_tokens):
        synthetic = LogicalLine(line.number, line.raw,
                                _letter_tokens(list(stmt_tokens)))
        self.lines.insert(self.pos, synthetic)
        return self.parse_statement()

    def parse_if(self):
        opener = self.current()
        branches = []
        line = opener
        first = True
        need_end = False
        while True:
            if not first and line.head("وإلا") \
                    and not line.head("وإلا", "إذا"):
                rest = line.tokens[1:]
                if rest and (rest[0].norm == normalize("ف")
                             or (len(rest[0].text) > 1
                                 and rest[0].text.startswith("ف")
                                 and normalize(rest[0].text[1:])
                                 in _STATEMENT_STARTERS)):
                    stmt = rest[1:] if rest[0].norm == normalize("ف") \
                        else rest
                    self.pos += 1
                    branches.append(
                        (None, [self._single_statement(line, stmt)]))
                else:
                    p = self._expr(line)
                    p.expect("وإلا")
                    p.ensure_end()
                    self.pos += 1
                    body = self.parse_block(
                        stops=(("نهاية", "الشرط"),))
                    branches.append((None, body))
                    need_end = True
                break
            start = 1 if first else 2
            split = self._split_consequence(line.tokens, start)
            if split is not None:
                cond_tokens, stmt_tokens = split
                p = self._expr(line, tokens=cond_tokens)
                cond = p.parse()
                p.ensure_end()
                self.pos += 1
                body = [self._single_statement(line, stmt_tokens)]
            else:
                p = self._expr(line)
                p.pos = start
                cond = p.parse()
                p.accept("إذن")
                p.ensure_end()
                self.pos += 1
                body = self.parse_block(
                    stops=(("وإلا",), ("نهاية", "الشرط")))
                need_end = True
            branches.append((cond, body))
            first = False
            nxt = self.current()
            if nxt is not None and nxt.head("وإلا"):
                line = nxt
                continue
            break
        if need_end:
            self.expect_end("الشرط", opener)
        elif self.current() is not None \
                and self.current().head("نهاية", "الشرط"):
            self.pos += 1  # خاتمة اختيارية بعد صيغة السطر الواحد
        return node("if", opener, branches=branches)

    def parse_loop(self):
        line = self.current()
        p = self._expr(line)
        if p.accept("كرر"):
            count = p.parse()
            if not (p.accept("مرات") or p.accept("مرة")):
                raise p.error("اكتب: كرر 5 مرات.")
            p.ensure_end()
            stmt = node("repeat", line, count=count)
        elif p.accept("لكل"):
            name = p.expect_name("اسم العنصر")
            if p.accept("من"):
                start = p.parse_additive()
                p.expect("إلى", hint="اكتب: لكل رقم من 1 إلى 5.")
                end = p.parse_additive()
                p.ensure_end()
                stmt = node("for_range", line, name=name, start=start, end=end)
            else:
                p.expect("في",
                         hint="اكتب: لكل عنصر في القائمة، أو لكل رقم من 1 إلى 5.")
                iterable = p.parse()
                p.ensure_end()
                stmt = node("for_each", line, name=name, iterable=iterable)
        else:
            p.expect("طالما")
            cond = p.parse()
            p.accept("إذن")
            p.ensure_end()
            stmt = node("while", line, cond=cond)
        self.pos += 1
        stmt.args["body"] = self.parse_block(stops=(("نهاية", "التكرار"),))
        self.expect_end("التكرار", line)
        return stmt

    def parse_function(self):
        # مزخرفات اختيارية قبل التعريف، سطر لكل واحدة:
        #   مزخرفة بـقياس
        #   دالة احسب تأخذ س
        # قياس تستقبل الدالة الأصلية وترجع مغلفة تحل محلها.
        decorators = []
        while self.current() is not None and self.current().head("مزخرفة"):
            dline = self.current()
            dp = self._expr(dline)
            dp.expect("مزخرفة")
            tok = dp.peek()
            if tok is None:
                raise self.error(
                    dline, "اكتب: مزخرفة بـاسم_الدالة_المغلفة.")
            dp.pos += 1
            name = tok.text
            if name.startswith("بـ"):
                name = name[2:]
            elif name.startswith("ب") and len(name) > 1:
                name = name[1:]
            if not name or normalize(name) in {
                    normalize(w) for w in
                    "إذا نهاية وإلا عندما دالة تأخذ ثم و".split()}:
                raise self.error(
                    dline, "اكتب: مزخرفة بـاسم_الدالة_المغلفة.")
            dp.ensure_end()
            decorators.append(name)
            self.pos += 1
        line = self.current()
        if line is None or not line.head("دالة"):
            raise self.error(
                line or dline,
                "«مزخرفة» خاصها تجي قبل تعريف «دالة» مباشرة.")
        p = self._expr(line)
        p.expect("دالة")
        generator = p.accept("مولدة")
        rest = line.tokens[p.pos:]
        split = next((i for i, t in enumerate(rest)
                      if t.norm == normalize("تأخذ")), None)
        phrase = rest if split is None else rest[:split]
        param_tokens = None if split is None else rest[split + 1:]
        if (not phrase or any(t.is_string or t.is_number for t in phrase)
                or phrase[0].norm in {normalize(w) for w in
                                      "إذا نهاية وإلا عندما ثم و".split()}):
            raise self.error(
                line, "اكتب: دالة اسم أو عبارة كاملة، مثل: "
                "دالة قراءة النص في البطاقة تأخذ بطاقةً.")
        if param_tokens is not None and not param_tokens:
            raise self.error(
                line, "بعد «تأخذ» اكتب الوسائط أو «لا شيء».")
        try:
            name, params, alias = _analyze_def(phrase, param_tokens)
        except RumhSyntaxError as exc:
            raise self.error(line, exc.message) from exc
        self.pos += 1
        body = self.parse_block(stops=(("نهاية", "الدالة"),))
        self.expect_end("الدالة", line)
        return node("function_def", line, name=name, params=params,
                    body=body, generator=generator,
                    decorators=decorators, alias=alias)

    def parse_try(self):
        line = self.current()
        self.pos += 1
        body = self.parse_block(stops=(("وإذا",), ("إذا", "وقع")))
        nxt = self.current()
        if nxt is None or not (
            nxt.head("وإذا", "وقع", "خطأ") or nxt.head("إذا", "وقع", "خطأ")
        ):
            raise self.error(line, "نسيتي «وإذا وقع خطأ» بعد «حاول».")
        self.pos += 1
        handler = self.parse_block(stops=(("نهاية", "المحاولة"),))
        self.expect_end("المحاولة", line)
        return node("try", line, body=body, handler=handler)

    def _parse_pattern(self, p):
        """نمط: قيمة حرفية/سالبة، اسم يربط، أي، قائمة فيها أنماط
        بـ«ثم»، أو بطاقة فيها معلومة نمط بـ«ثم»."""
        tok = p.peek()
        if tok is None:
            raise p.error("كنت أنتظر نمطاً بعد «عندما».")
        if p.accept("أي"):
            return ("any",)
        if p.accept("قائمة", "فيها"):
            items = [self._parse_pattern(p)]
            while p.accept("ثم"):
                items.append(self._parse_pattern(p))
            return ("list", items)
        if p.accept("بطاقة", "فيها"):
            pairs = []
            while True:
                key = p.expect_name("اسم المعلومة في نمط البطاقة")
                pairs.append((key, self._parse_pattern(p)))
                if not p.accept("ثم"):
                    break
            return ("card", pairs)
        if (tok.is_number or tok.is_string
                or tok.norm in (normalize("صحيح"), normalize("خطأ"),
                                normalize("لاشيء"), normalize("ناقص"))
                or tok.text == "-"):
            return ("lit", p.parse_factor())
        return ("bind", p.expect_name("اسم يربط القيمة في النمط"))

    def parse_match(self):
        opener = self.current()
        p = self._expr(opener)
        p.expect("طابق")
        subject = p.parse()
        p.ensure_end()
        self.pos += 1
        cases = []
        seen_else = False
        while True:
            line = self.current()
            if line is None:
                raise self.error(
                    opener, "نسيتي «نهاية المطابقة» باش تسدّ هاد الكتلة.")
            if line.head("نهاية", "المطابقة"):
                if not cases:
                    raise self.error(
                        opener, "المطابقة خاصها حالة «عندما» واحدة على الأقل.")
                self.pos += 1
                break
            if seen_else:
                raise self.error(
                    line, "«وإلا» خاصها تكون آخر حالة في المطابقة.")
            if line.head("عندما"):
                cp = self._expr(line)
                cp.expect("عندما")
                pattern = self._parse_pattern(cp)
                cp.expect("إذن", hint="اكتب: عندما النمط إذن.")
                cp.ensure_end()
            elif line.head("وإلا"):
                cp = self._expr(line)
                cp.expect("وإلا")
                cp.ensure_end()
                pattern = ("any",)
                seen_else = True
            else:
                raise self.error(
                    line, "داخل المطابقة اكتب «عندما النمط إذن» أو «وإلا».")
            self.pos += 1
            body = self.parse_block(
                stops=(("عندما",), ("وإلا",), ("نهاية", "المطابقة")))
            cases.append((pattern, body))
        return node("match", opener, subject=subject, cases=cases)

    def parse_class(self):
        line = self.current()
        p = self._expr(line)
        p.expect("صنف")
        name = p.expect_name("اسم الصنف")
        parent = None
        if p.accept("يرث", "من"):
            parent = p.expect_name("اسم الصنف الأب")
        p.ensure_end()
        self.pos += 1
        fields, methods = [], []
        while True:
            nxt = self.current()
            if nxt is None:
                raise self.error(line, "نسيتي «نهاية الصنف» باش تسدّ هاد الكتلة.")
            if nxt.head("نهاية", "الصنف"):
                break
            if nxt.head("دالة") or nxt.head("مزخرفة"):
                methods.append(self.parse_function())
                continue
            if not nxt.head("عنده"):
                raise self.error(nxt, "داخل الصنف اكتب: عنده الاسم ثم النقط.")
            fp = self._expr(nxt)
            fp.expect("عنده")
            fields.append(fp.expect_name("اسم المعلومة"))
            while fp.accept("ثم"):
                fields.append(fp.expect_name("اسم المعلومة"))
            fp.ensure_end()
            self.pos += 1
        self.expect_end("الصنف", line)
        return node("class_def", line, name=name, parent=parent,
                    fields=fields, methods=methods)


# ---------------------------------------------------------------- قيم رُمح
class Env:
    """بيئة أسماء متسلسلة: نطاق الدالة يرى ما حوله."""

    def __init__(self, parent=None):
        self.vars = {}
        self.parent = parent

    def get(self, name, nd):
        env = self
        while env is not None:
            if name in env.vars:
                return env.vars[name]
            env = env.parent
        raise RumhRuntimeError(
            nd.line,
            f"ما عرفتش الاسم «{name}». عرّفو بـ«ضع» قبل ما تستعملو.",
            nd.raw,
        )

    def set(self, name, value):
        env = self
        while env is not None:
            if name in env.vars:
                env.vars[name] = value
                return
            env = env.parent
        self.vars[name] = value

    def define(self, name, value):
        self.vars[name] = value


@dataclass
class RumhFunction:
    name: str
    params: list
    body: list
    closure: Env
    line: int = 0
    generator: bool = False


class RumhGenerator:
    """مولد كسول: عملية فرعية (fork) تنفذ جسم الدالة المولدة وتتوقف
    عند كل «أعط» منتظرة طلب «التالي» عبر أنبوبين، كما في الأصلي.
    الجسم لا يبدأ قبل أول طلب؛ القيم تُمرَّر JSON."""

    def __init__(self, pid, rfd, wfd):
        self.pid = pid
        self.rfd = rfd
        self.wfd = wfd
        self.done = False


@dataclass
class RumhClass:
    name: str
    fields: list
    methods: dict
    parent: object = None


@dataclass
class RumhModule:
    name: str
    env: Env


@dataclass
class RumhObject:
    klass: RumhClass
    fields: dict

    def find_method(self, name):
        klass = self.klass
        while klass is not None:
            if name in klass.methods:
                return klass.methods[name]
            klass = klass.parent
        return None


_GEN_DONE = object()


class RumhTask:
    """مهمة متوازية: عملية فرعية (fork) تنفذ دالة وترجع نتيجتها
    عبر أنبوب JSON، كما في الأصلي تماماً. تعديلات المهمة على
    المتغيرات لا ترجع للأب؛ النتيجة فقط."""

    def __init__(self, pid, fd):
        self.pid = pid
        self.fd = fd
        self.result = None
        self.has_result = False
        self.err = None


def format_value(value) -> str:
    """عرض القيمة كما يراها التلميذ في «اطبع»."""
    if value is True:
        return "صحيح"
    if value is False:
        return "خطأ"
    if value is None:
        return "لاشيء"
    if isinstance(value, list):
        return "[" + ", ".join(_format_inner(v) for v in value) + "]"
    if isinstance(value, dict):
        inner = ", ".join(
            f"{k!r}: {_format_inner(v)}" for k, v in value.items()
        )
        return "{" + inner + "}"
    if isinstance(value, RumhObject):
        inner = "، ".join(
            f"{k}={_format_inner(v)}" for k, v in value.fields.items()
        )
        return f"{value.klass.name}({inner})"
    if isinstance(value, RumhModule):
        return f"وحدة {value.name}"
    if isinstance(value, RumhClass):
        return f"صنف {value.name}"
    if isinstance(value, RumhFunction):
        return f"دالة {value.name}"
    if isinstance(value, RumhGenerator):
        return "مولد"
    if isinstance(value, RumhTask):
        return "مهمة"
    return str(value)


def _format_inner(value) -> str:
    if isinstance(value, str):
        return repr(value)
    return format_value(value)


def truthy(value) -> bool:
    return bool(value)


_LIBRARIES = {}


def _load_libraries():
    if _LIBRARIES:
        return _LIBRARIES
    import hashlib
    import os

    _LIBRARIES.update({
        "الرياضيات": math,
        "العشوائي": random,
        "الوقت": time,
        "النظام": os,
        "الشبكة": urllib.request,
        "التشفير": hashlib,
        "التاريخ": datetime,
        "البيانات": json,
        "القاعدة": sqlite3,
        "الأنماط": re,
        "المقابس": socket,
        "الربط": "ffi",
        "المقابس_الحية": "websocket",
    })
    return _LIBRARIES


# ---------------------------------------------------------------- المنفّذ
def _match_route(pattern, path):
    """مطابقة مسار بمعاملات «/مستخدم/:الاسم»؛ تعيد بطاقة المعاملات أو None."""
    from urllib.parse import unquote
    if pattern == path:
        return {}
    pseg = [x for x in pattern.split("/") if x]
    qseg = [x for x in path.split("/") if x]
    if len(pseg) != len(qseg):
        return None
    params = {}
    for pat, got in zip(pseg, qseg):
        if pat.startswith(":") and len(pat) > 1:
            params[pat[1:]] = unquote(got)
        elif pat != unquote(got):
            return None
    return params

class Interpreter:
    """يمشي على شجرة رُمح وينفّذها عقدة عقدة."""

    def __init__(self, input_fn=None, output_fn=None, max_steps=1_000_000,
                 base_dir=None, program_args=None):
        self.globals = Env()
        self.globals.define("وسائط_البرنامج", list(program_args or []))
        self.globals.define("آخر_قيمة", None)
        self.globals.define("آخر_اسم", None)
        self.input_fn = input_fn
        self.output_fn = output_fn if output_fn is not None else (
            lambda text: print(text, end="")
        )
        self.max_steps = max_steps
        self.steps = 0
        self._db = None
        self.base_dir = os.path.abspath(base_dir) if base_dir else os.getcwd()
        self._imported = {}
        self._import_stack = []
        self._sockets = {}
        self._socket_seq = 0
        self._gen_rfd = None  # في عملية ابن المولد فقط
        self._gen_wfd = None

    # -- تشغيل
    def run(self, source: str):
        program = Parser(source).parse_program()
        try:
            self.exec_block(program, self.globals)
        except _Return:
            pass
        except (_Break, _Continue):
            raise RumhRuntimeError(
                1, "«اخرج» و«تابع» يخدمو غير داخل تكرار."
            )
        return self.globals

    def _tick(self, nd):
        self.steps += 1
        if self.steps > self.max_steps:
            raise RumhRuntimeError(
                nd.line,
                "توقف البرنامج: خطوات كثيرة بزاف، ربما تكرار لا ينتهي. "
                "راجع شرط «طالما».",
                nd.raw,
            )

    def _runtime(self, nd, exc):
        """حوّل خطأ المضيف إلى رسالة عربية برقم السطر."""
        if isinstance(exc, RumhError):
            return exc
        if isinstance(exc, ZeroDivisionError):
            msg = "ما يمكنش تقسم على صفر."
        elif isinstance(exc, IndexError):
            msg = "العنصر اللي طلبتي ما كاينش في القائمة. راجع الرقم."
        elif isinstance(exc, KeyError):
            msg = f"المعلومة {exc} ما كايناش في البطاقة."
        elif isinstance(exc, FileNotFoundError):
            msg = f"الملف ما تلقاش: {exc.filename or exc}."
        elif isinstance(exc, ValueError):
            msg = f"قيمة ما صالحاش هنا: {exc}."
        elif isinstance(exc, TypeError):
            msg = f"خلطت بين أنواع ما كتتوافقش: {exc}."
        else:
            msg = f"وقع خطأ: {exc}."
        return RumhRuntimeError(nd.line, msg, nd.raw)

    # -- تعليمات
    def exec_block(self, body, env):
        for stmt in body:
            self.exec_stmt(stmt, env)

    def exec_stmt(self, nd, env):
        self._tick(nd)
        kind, a = nd.kind, nd.args
        try:
            if kind == "assign":
                value = self.evaluate(a["value"], env)
                env.set(a["name"], value)
                self._remember(env, value, a["name"])
            elif kind == "append_last":
                name = env.get("آخر_اسم", nd)
                if not isinstance(name, str) or not name:
                    raise RumhRuntimeError(
                        nd.line,
                        "«ضعه فيها» خاصها قائمة عيّنتها قبل بـ«ضع».",
                        nd.raw)
                target = env.get(name, nd)
                if not isinstance(target, list):
                    raise RumhRuntimeError(
                        nd.line,
                        f"«{name}» ماشي قائمة باش نضيف فيها.",
                        nd.raw)
                target.append(env.get("آخر_قيمة", nd))
            elif kind == "set_field":
                value = self.evaluate(a["value"], env)
                obj = env.get(a["obj"], nd)
                self._set_field(nd, obj, a["field"], value)
            elif kind == "augment":
                current = env.get(a["name"], nd)
                delta = self.evaluate(a["value"], env)
                env.set(a["name"], current + a["sign"] * delta)
            elif kind == "print":
                values = [self.evaluate(v, env) for v in a["values"]]
                self.output_fn(
                    " ".join(format_value(v) for v in values) + "\n"
                )
            elif kind == "ask":
                answer = self._ask(nd, a["prompt"])
                if a["numeric"]:
                    try:
                        answer = int(answer)
                    except (TypeError, ValueError):
                        raise RumhRuntimeError(
                            nd.line,
                            f"الجواب «{answer}» ماشي عدد صحيح.",
                            nd.raw,
                        )
                env.set(a["name"], answer)
                self._remember(env, answer, a["name"])
            elif kind == "if":
                for cond, body in a["branches"]:
                    if cond is None or truthy(self.evaluate(cond, env)):
                        self.exec_block(body, env)
                        break
            elif kind == "repeat":
                count = int(self.evaluate(a["count"], env))
                for _ in range(count):
                    self._tick(nd)
                    try:
                        self.exec_block(a["body"], env)
                    except _Continue:
                        continue
                    except _Break:
                        break
            elif kind == "for_range":
                start = self.evaluate(a["start"], env)
                end = self.evaluate(a["end"], env)
                step = 1 if end >= start else -1
                value = start
                while (value <= end) if step > 0 else (value >= end):
                    self._tick(nd)
                    env.set(a["name"], value)
                    try:
                        self.exec_block(a["body"], env)
                    except _Continue:
                        pass
                    except _Break:
                        break
                    value += step
            elif kind == "for_each":
                iterable = self.evaluate(a["iterable"], env)
                for item in self._iterate_items(nd, iterable):
                    self._tick(nd)
                    env.set(a["name"], item)
                    try:
                        self.exec_block(a["body"], env)
                    except _Continue:
                        continue
                    except _Break:
                        break
            elif kind == "while":
                while truthy(self.evaluate(a["cond"], env)):
                    self._tick(nd)
                    try:
                        self.exec_block(a["body"], env)
                    except _Continue:
                        continue
                    except _Break:
                        break
            elif kind == "function_def":
                fn = RumhFunction(
                    a["name"], a["params"], a["body"], env, nd.line,
                    a.get("generator", False))
                # الأقرب للتعريف يُطبَّق أولاً، والأعلى يغلّف الكل
                for dec_name in reversed(a.get("decorators") or []):
                    dec = env.get(dec_name, nd)
                    fn = self._call(nd, dec, [fn], dec_name)
                    if not isinstance(fn, RumhFunction):
                        raise RumhRuntimeError(
                            nd.line,
                            f"المزخرفة «{dec_name}» خاصها ترجع دالة مغلفة.",
                            nd.raw)
                env.define(a["name"], fn)
                alias = a.get("alias")
                if alias and alias not in env.vars:
                    env.define(alias, fn)
            elif kind == "yield":
                self._yield(nd, self.evaluate(a["value"], env))
            elif kind == "class_def":
                env.define(a["name"], self._make_class(nd, env))
            elif kind == "match":
                subject = self.evaluate(a["subject"], env)
                for pattern, body in a["cases"]:
                    binds = {}
                    if self._match_pattern(pattern, subject, env, binds):
                        for name, value in binds.items():
                            env.set(name, value)
                        self.exec_block(body, env)
                        break
            elif kind == "try":
                try:
                    self.exec_block(a["body"], env)
                except RumhRuntimeError:
                    self.exec_block(a["handler"], env)
            elif kind == "return":
                value = (self.evaluate(a["value"], env)
                         if a["value"] is not None else None)
                raise _Return(value)
            elif kind == "break":
                raise _Break()
            elif kind == "continue":
                raise _Continue()
            elif kind == "exit":
                code = (self.evaluate(a["value"], env)
                        if a["value"] is not None else 0)
                raise SystemExit(int(code))
            elif kind == "expr_stmt":
                self._remember(
                    env, self.evaluate(a["value"], env))
            elif kind in ("list_append", "list_remove", "list_sort",
                          "list_reverse"):
                target = env.get(a["name"], nd)
                if not isinstance(target, list):
                    raise RumhRuntimeError(
                        nd.line, f"«{a['name']}» ماشي قائمة.", nd.raw)
                if kind == "list_append":
                    target.append(self.evaluate(a["value"], env))
                elif kind == "list_remove":
                    target.remove(self.evaluate(a["value"], env))
                elif kind == "list_sort":
                    target.sort()
                else:
                    target.reverse()
            elif kind == "save_file":
                value = self.evaluate(a["value"], env)
                text = value if isinstance(value, str) else format_value(value)
                with open(self._path_value(a["path"], env), "w",
                          encoding="utf-8") as fh:
                    fh.write(text)
            elif kind == "append_file":
                value = self.evaluate(a["value"], env)
                with open(self._path_value(a["path"], env), "a",
                          encoding="utf-8") as fh:
                    fh.write(value if isinstance(value, str)
                             else format_value(value))
            elif kind == "store":
                value = self.evaluate(a["value"], env)
                db = self._database()
                db.execute(
                    "CREATE TABLE IF NOT EXISTS rumh "
                    "(k TEXT PRIMARY KEY, v TEXT)")
                db.execute(
                    "INSERT OR REPLACE INTO rumh VALUES (?, ?)",
                    (a["key"], value if isinstance(value, str)
                     else format_value(value)))
                db.commit()
            elif kind == "import_file":
                self._import_file(nd, env)
            elif kind == "server":
                self._serve(nd, env)
            elif kind == "use_library":
                libs = _load_libraries()
                if a["name"] not in libs:
                    raise RumhRuntimeError(
                        nd.line,
                        f"المكتبة «{a['name']}» ما معروفةش. المكتبات: "
                        + "، ".join(libs) + ".",
                        nd.raw,
                    )
                env.define(a["name"], libs[a["name"]])
            elif kind == "sleep":
                time.sleep(float(self.evaluate(a["value"], env)))
            elif kind == "send":
                data = str(self.evaluate(a["value"], env)).encode("utf-8")
                url = self.evaluate(a["url"], env)
                request = urllib.request.Request(url, data=data)
                urllib.request.urlopen(request, timeout=10).read()
            else:  # pragma: no cover
                raise RumhRuntimeError(nd.line, f"تعليمة مجهولة: {kind}", nd.raw)
        except (_Return, _Break, _Continue, RumhError):
            raise
        except Exception as exc:
            raise self._runtime(nd, exc) from exc

    def _match_pattern(self, pattern, value, env, binds):
        kind = pattern[0]
        if kind == "any":
            return True
        if kind == "bind":
            binds[pattern[1]] = value
            return True
        if kind == "lit":
            return self.evaluate(pattern[1], env) == value
        if kind == "list":
            if not isinstance(value, list) or len(value) != len(pattern[1]):
                return False
            inner = {}
            for sub, item in zip(pattern[1], value):
                if not self._match_pattern(sub, item, env, inner):
                    return False
            binds.update(inner)
            return True
        if kind == "card":
            if not isinstance(value, (dict, RumhObject)):
                return False
            fields = (value if isinstance(value, dict)
                      else value.fields)
            inner = {}
            for key, sub in pattern[1]:
                if key not in fields or not self._match_pattern(
                        sub, fields[key], env, inner):
                    return False
            binds.update(inner)
            return True
        return False

    def _resolve_import(self, nd, path):
        candidates = []
        bases = [self.base_dir, os.getcwd()]
        env_std = os.environ.get("RUMH_STDLIB")
        if env_std:
            bases.append(env_std)
        here = os.path.dirname(os.path.abspath(__file__))
        bases += [os.path.join(here, "stdlib"),
                  os.path.join(here, "..", "native", "stdlib"),
                  os.path.join(here, "..", "stdlib")]
        names = [path] if path.endswith(".rumh") else [path, path + ".rumh"]
        stem = os.path.splitext(os.path.basename(path))[0]
        bases += [os.path.join(b, ".rumh-packages", stem)
                  for b in (self.base_dir, os.getcwd()) if b]
        bases += [os.path.join(b, ".rumh-packages")
                  for b in (self.base_dir, os.getcwd()) if b]
        for base in bases:
            for name in names:
                cand = os.path.normpath(os.path.join(base, name))
                candidates.append(cand)
                if os.path.isfile(cand):
                    return cand
        raise RumhRuntimeError(
            nd.line,
            f"الملف المستورد «{path}» ما تلقاش. تأكد من الاسم والمسار.",
            nd.raw)

    def _path_value(self, path, env):
        if isinstance(path, Node):
            return str(self.evaluate(path, env))
        return path

    def _serve(self, nd, env):
        """خادم HTTP: طلب واحد في كل مرة، مسارات بأسماء عربية."""
        import http.server

        port = int(self.evaluate(nd.args["port"], env))
        routes = list(nd.args["routes"])
        fallback = nd.args["fallback"]
        interp = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _handle(self):
                from urllib.parse import parse_qsl, unquote, urlsplit
                split = urlsplit(self.path)
                path = unquote(split.path)
                length = int(self.headers.get("Content-Length") or 0)
                body_bytes = self.rfile.read(length) if length else b""
                env.define("المسار", path)
                env.define("الطريقة", self.command)
                env.define("الجسم", body_bytes.decode("utf-8", "replace"))
                env.define("الاستعلام",
                           dict(parse_qsl(split.query, keep_blank_values=True)))
                expr, status = fallback, 404
                for pattern, candidate in routes:
                    params = _match_route(pattern, path)
                    if params is not None:
                        for key, value in params.items():
                            env.define(key, value)
                        expr, status = candidate, 200
                        break
                if expr is None:
                    body, ctype = "ما تلقاش", "text/plain; charset=utf-8"
                else:
                    try:
                        value = interp.evaluate(expr, env)
                        body = (value if isinstance(value, str)
                                else format_value(value))
                    except RumhError as exc:
                        status, body = 500, exc.format()
                    stripped = body.lstrip()
                    if stripped.startswith(("<!DOCTYPE", "<html")):
                        ctype = "text/html; charset=utf-8"
                    elif stripped.startswith(("{", "[")):
                        ctype = "application/json; charset=utf-8"
                    else:
                        ctype = "text/plain; charset=utf-8"
                data = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = _handle
            do_POST = _handle

        try:
            server = http.server.HTTPServer(("", port), Handler)
        except OSError as exc:
            raise RumhRuntimeError(
                nd.line,
                f"ما قدرش الخادم يفتح المنفذ {port}: {exc}. "
                "ربما المنفذ مستعمل.",
                nd.raw)
        self._server = server
        self.output_fn(f"الخادم خدام على المنفذ {port}\n")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()

    def _import_file(self, nd, env):
        resolved = self._resolve_import(nd, nd.args["path"])
        real = os.path.realpath(resolved)
        alias = nd.args.get("alias")
        if real in self._import_stack:
            chain = " ← ".join(os.path.basename(x)
                                for x in self._import_stack + [real])
            raise RumhRuntimeError(
                nd.line, f"استيراد دائري: {chain}.", nd.raw)
        module_env = self._imported.get(real)
        if module_env is None:
            try:
                with open(resolved, encoding="utf-8") as fh:
                    source = fh.read()
            except OSError as exc:
                raise RumhRuntimeError(
                    nd.line, f"ما قدرتش نقرا الملف المستورد: {exc}.", nd.raw)
            program = Parser(source).parse_program()
            module_env = Env(parent=self.globals)
            self._imported[real] = module_env
            self._import_stack.append(real)
            saved = self.base_dir
            self.base_dir = os.path.dirname(resolved)
            try:
                self.exec_block(program, module_env)
            finally:
                self.base_dir = saved
                self._import_stack.pop()
        if alias:
            env.define(alias, RumhModule(alias, module_env))
        else:
            for name, value in module_env.vars.items():
                env.define(name, value)

    def _ask(self, nd, prompt):
        if self.input_fn is not None:
            self.output_fn(prompt)
            try:
                return self.input_fn()
            except StopIteration:
                raise RumhRuntimeError(
                    nd.line, "سالات الأجوبة وما بقى حتى جواب.", nd.raw)
        try:
            return input(prompt)
        except EOFError:
            raise RumhRuntimeError(
                nd.line, "سالات الأجوبة وما بقى حتى جواب.", nd.raw)

    def _iterate(self, nd, value):
        if isinstance(value, (list, str)):
            return list(value)
        if isinstance(value, dict):
            return list(value.keys())
        raise RumhRuntimeError(
            nd.line, "هاد القيمة ما يمكنش نتكررو عليها بـ«لكل».", nd.raw)

    def _iterate_items(self, nd, value):
        """عناصر «لكل»/قائمة مولدة: المولد يُستهلك كسولاً قيمة قيمة،
        ويُغلق عند الخروج المبكر أو النهاية."""
        if isinstance(value, RumhGenerator):
            try:
                while True:
                    item = self._gen_next(nd, value)
                    if item is _GEN_DONE:
                        break
                    yield item
            finally:
                self._gen_close(value)
            return
        yield from self._iterate(nd, value)

    # -- مولدات كسولة (fork + أنبوبان، نفس بروتوكول الأصلي)
    def _yield(self, nd, value):
        if self._gen_wfd is None:
            raise RumhRuntimeError(
                nd.line, "«أعط» تخدم غير داخل دالة مولدة.", nd.raw)
        payload = json.dumps(self._task_jsonable(nd, value),
                             ensure_ascii=False).encode("utf-8")
        sys.stdout.flush()
        sys.stderr.flush()
        os.write(self._gen_wfd, b"O %d\n" % len(payload) + payload)
        req = os.read(self._gen_rfd, 1)
        if req != b"N":
            os._exit(0)

    def _gen_start(self, nd, fn, args, name):
        if not hasattr(os, "fork"):
            raise RumhRuntimeError(
                nd.line, "المولدات خاصها نظاماً فيه fork.", nd.raw)
        down_r, down_w = os.pipe()
        up_r, up_w = os.pipe()
        sys.stdout.flush()
        sys.stderr.flush()
        sys.stdout.flush()
        pid = os.fork()
        if pid == 0:  # الابن: ينتظر أول طلب قبل تنفيذ الجسم
            try:
                os.close(down_w)
                os.close(up_r)
                self._gen_rfd, self._gen_wfd = down_r, up_w
                if os.read(down_r, 1) != b"N":
                    os._exit(0)
                try:
                    self._call(nd, fn, args, name, _in_generator=True)
                    payload = b"D 0\n"
                except RumhError as exc:
                    msg = f"{exc.message} (في السطر {exc.line})"
                    data = msg.encode("utf-8")
                    payload = b"E %d\n" % len(data) + data
                except Exception as exc:  # noqa: BLE001
                    data = str(exc).encode("utf-8")
                    payload = b"E %d\n" % len(data) + data
                sys.stdout.flush()
                sys.stderr.flush()
                os.write(up_w, payload)
            finally:
                os._exit(0)
        os.close(down_r)
        os.close(up_w)
        return RumhGenerator(pid, up_r, down_w)

    def _gen_close(self, gen):
        if gen.done:
            return
        gen.done = True
        try:
            os.write(gen.wfd, b"Q")
        except OSError:
            pass
        for fd in (gen.wfd, gen.rfd):
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.waitpid(gen.pid, 0)
        except OSError:
            pass

    def _gen_next(self, nd, gen):
        if not isinstance(gen, RumhGenerator):
            raise RumhRuntimeError(
                nd.line,
                "«التالي» و«لكل» على مولد خاصهم مولداً من دالة مولدة.",
                nd.raw)
        if gen.done:
            return _GEN_DONE
        sys.stdout.flush()
        try:
            os.write(gen.wfd, b"N")
        except OSError:
            self._gen_close(gen)
            return _GEN_DONE
        head = b""
        while not head.endswith(b"\n"):
            chunk = os.read(gen.rfd, 1)
            if not chunk:
                break
            head += chunk
        if not head:
            self._gen_close(gen)
            return _GEN_DONE
        kind = head[:1]
        length = int(head[1:].strip() or 0)
        payload = b""
        while len(payload) < length:
            chunk = os.read(gen.rfd, length - len(payload))
            if not chunk:
                break
            payload += chunk
        if kind == b"D":
            gen.done = True
            for fd in (gen.wfd, gen.rfd):
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                os.waitpid(gen.pid, 0)
            except OSError:
                pass
            return _GEN_DONE
        if kind == b"E":
            msg = payload.decode("utf-8", "replace")
            gen.done = True
            for fd in (gen.wfd, gen.rfd):
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                os.waitpid(gen.pid, 0)
            except OSError:
                pass
            raise RumhRuntimeError(
                nd.line, f"المولد وقع فيه خطأ: {msg}", nd.raw)
        return json.loads(payload.decode("utf-8"))

    def _format_text(self, nd, fmt, args):
        """نسّق: {} بالترتيب، {1} برقم الوسيط، {{ و}} قوسان حرفيان."""
        out, seq, i = [], 0, 0
        while i < len(fmt):
            ch = fmt[i]
            if ch == "{" and fmt[i + 1:i + 2] == "{":
                out.append("{")
                i += 2
            elif ch == "}" and fmt[i + 1:i + 2] == "}":
                out.append("}")
                i += 2
            elif ch == "{":
                j = fmt.find("}", i)
                inner = fmt[i + 1:j] if j >= 0 else None
                if inner == "":
                    idx, seq = seq, seq + 1
                elif inner is not None and inner.isdigit():
                    idx = int(inner) - 1
                else:
                    raise RumhRuntimeError(
                        nd.line,
                        "قوس في نص التنسيق ما تسدّش: اكتب {} أو {1}، "
                        "و{{ لقوس حرفي.", nd.raw)
                if idx < 0 or idx >= len(args):
                    raise RumhRuntimeError(
                        nd.line,
                        "وسائط «نسّق» ما كافياش لمواضع {} في النص.",
                        nd.raw)
                out.append(format_value(args[idx]))
                i = j + 1
            elif ch == "}":
                raise RumhRuntimeError(
                    nd.line,
                    "قوس إغلاق وحيد في نص التنسيق: اكتب }} لقوس حرفي.",
                    nd.raw)
            else:
                out.append(ch)
                i += 1
        return "".join(out)

    def _database(self):
        if self._db is None:
            self._db = sqlite3.connect("rumh.db")
        return self._db

    def _make_class(self, nd, env):
        a = nd.args
        parent = None
        fields = []
        if a["parent"]:
            parent = env.get(a["parent"], nd)
            if not isinstance(parent, RumhClass):
                raise RumhRuntimeError(
                    nd.line, f"«{a['parent']}» ماشي صنف.", nd.raw)
            fields = list(parent.fields)
        for f in a["fields"]:
            if f not in fields:
                fields.append(f)
        methods = {}
        for m in a["methods"]:
            fn = RumhFunction(
                m.args["name"], ["نفسه"] + m.args["params"],
                m.args["body"], env, m.line,
                m.args.get("generator", False))
            for dec_name in reversed(m.args.get("decorators") or []):
                dec = env.get(dec_name, m)
                fn = self._call(m, dec, [fn], dec_name)
                if not isinstance(fn, RumhFunction):
                    raise RumhRuntimeError(
                        m.line,
                        f"المزخرفة «{dec_name}» خاصها ترجع دالة مغلفة.",
                        m.raw)
            methods[m.args["name"]] = fn
            alias = m.args.get("alias")
            if alias and alias not in methods:
                methods[alias] = fn
        return RumhClass(a["name"], fields, methods, parent)

    def _obj_value(self, nd, env, name):
        """شيء معلومة/أسلوب: متغير معرف، أو مكتبة معروفة باسمها
        في الجملة نفسها بلا حاجة إلى «استعمل مكتبة» قبلها."""
        cur = env
        while cur is not None:
            if name in cur.vars:
                return cur.vars[name]
            cur = cur.parent
        libs = _load_libraries()
        if name in libs:
            return libs[name]
        return env.get(name, nd)

    def _remember(self, env, value, name=None):
        """ضمير آخر قيمة: ضع/اسأل/تعليمة تعبير تحدّث آخر_قيمة،
        وتعيين قائمة يحدّث آخر_اسم لـ«ضعه فيها»."""
        env.set("آخر_قيمة", value)
        if name is not None and isinstance(value, list):
            env.set("آخر_اسم", name)

    @staticmethod
    def _field_key(mapping, field_name):
        """مفتاح المعلومة: كما هو، ثم بأل، ثم بلا أل، حتى تجد
        «عمر التلميذ» مفتاح «العمر» و«لغة الكتاب» مفتاح «لغة»."""
        candidates = [field_name]
        if field_name.startswith("ال") and len(field_name) > 2:
            candidates.append(field_name[2:])
        else:
            candidates.append("ال" + field_name)
        for key in candidates:
            if key in mapping:
                return key
        return None

    def _set_field(self, nd, obj, field_name, value):
        if isinstance(obj, dict):
            obj[self._field_key(obj, field_name) or field_name] = value
        elif isinstance(obj, RumhObject):
            key = self._field_key(obj.fields, field_name) or field_name
            obj.fields[key] = value
        else:
            raise RumhRuntimeError(
                nd.line, "هاد الشي ما عندوش معلومات تتبدل بـ«من».", nd.raw)

    def _get_field(self, nd, obj, field_name):
        if isinstance(obj, RumhModule):
            key = self._field_key(obj.env.vars, field_name)
            if key is not None:
                return obj.env.vars[key]
            raise RumhRuntimeError(
                nd.line,
                f"الوحدة «{obj.name}» ما عندهاش «{field_name}».", nd.raw)
        if isinstance(obj, dict):
            key = self._field_key(obj, field_name)
            if key is None:
                raise RumhRuntimeError(
                    nd.line,
                    f"المعلومة «{field_name}» ما كايناش في البطاقة.", nd.raw)
            return obj[key]
        if isinstance(obj, RumhObject):
            key = self._field_key(obj.fields, field_name)
            if key is not None:
                return obj.fields[key]
            raise RumhRuntimeError(
                nd.line,
                f"«{obj.klass.name}» ما عندوش معلومة «{field_name}».",
                nd.raw)
        # مكتبة مضيفة: sqrt من الرياضيات
        try:
            return getattr(obj, field_name)
        except AttributeError:
            raise RumhRuntimeError(
                nd.line, f"ما كايناش «{field_name}» هنا.", nd.raw)


    # -- تعبيرات
    def evaluate(self, nd, env):
        kind, a = nd.kind, nd.args
        try:
            if kind == "literal":
                return a["value"]
            if kind == "name":
                return env.get(a["name"], nd)
            if kind == "list":
                return [self.evaluate(i, env) for i in a["items"]]
            if kind == "comprehension":
                source = self.evaluate(a["source"], env)
                existed = a["name"] in env.vars
                saved = env.vars.get(a["name"])
                result = []
                try:
                    for item in self._iterate_items(nd, source):
                        env.vars[a["name"]] = item
                        if a["cond"] is not None and not truthy(
                                self.evaluate(a["cond"], env)):
                            continue
                        result.append(self.evaluate(a["value"], env))
                finally:
                    if existed:
                        env.vars[a["name"]] = saved
                    else:
                        env.vars.pop(a["name"], None)
                return result
            if kind == "format":
                fmt = self.evaluate(a["fmt"], env)
                args = [self.evaluate(x, env) for x in a["args"]]
                return self._format_text(nd, str(fmt), args)
            if kind == "gen_next":
                gen = self.evaluate(a["value"], env)
                item = self._gen_next(nd, gen)
                return None if item is _GEN_DONE else item
            if kind == "card":
                return {k: self.evaluate(v, env) for k, v in a["pairs"]}
            if kind == "binop":
                left = self.evaluate(a["left"], env)
                right = self.evaluate(a["right"], env)
                op = a["op"]
                if op == "+":
                    return left + right
                if op == "-":
                    return left - right
                if op == "*":
                    return left * right
                if op == "/":
                    return left / right
                if op == "%":
                    return left % right
                return left ** right
            if kind == "neg":
                return -self.evaluate(a["value"], env)
            if kind == "not":
                return not truthy(self.evaluate(a["value"], env))
            if kind == "and":
                left = self.evaluate(a["left"], env)
                return self.evaluate(a["right"], env) if truthy(left) else left
            if kind == "or":
                left = self.evaluate(a["left"], env)
                return left if truthy(left) else self.evaluate(a["right"], env)
            if kind == "compare":
                left = self.evaluate(a["left"], env)
                right = self.evaluate(a["right"], env)
                op = a["op"]
                if op == "==":
                    return left == right
                if op == "!=":
                    return left != right
                if op == ">":
                    return left > right
                if op == "<":
                    return left < right
                if op == ">=":
                    return left >= right
                if op == "<=":
                    return left <= right
                if op == "in":
                    return left in right
                if op == "not in":
                    return left not in right
                return right in left  # يحتوي
            if kind == "builtin":
                value = self.evaluate(a["value"], env)
                fn = {"len": len, "sum": sum, "max": max,
                      "min": min, "round": round, "abs": abs}[a["name"]]
                return fn(value)
            if kind == "index":
                container = self.evaluate(a["container"], env)
                index = int(self.evaluate(a["index"], env))
                if index < 1:
                    raise RumhRuntimeError(
                        nd.line,
                        "الترقيم في رُمح كيبدا من 1: العنصر 1 هو الأول.",
                        nd.raw)
                return container[index - 1]
            if kind == "field":
                if a["obj"] == "التاريخ" and a["field"] in (
                        "وقت_الآن", "تاريخ_اليوم"):
                    return self._library_call(nd, "التاريخ",
                                              a["field"], [])
                return self._get_field(
                    nd, self._obj_value(nd, env, a["obj"]), a["field"])
            if kind == "dynamic_field":
                key = self.evaluate(a["key"], env)
                return self._get_field(
                    nd, self._obj_value(nd, env, a["obj"]), str(key))
            if kind == "upper":
                return str(env.get(a["name"], nd)).upper()
            if kind == "lower":
                return str(env.get(a["name"], nd)).lower()
            if kind == "randint":
                low = int(self.evaluate(a["low"], env))
                high = int(self.evaluate(a["high"], env))
                return random.randint(low, high)
            if kind == "choice":
                return random.choice(self.evaluate(a["value"], env))
            if kind == "sqrt":
                return math.sqrt(self.evaluate(a["value"], env))
            if kind == "split":
                return str(self.evaluate(a["value"], env)).split(
                    self.evaluate(a["sep"], env))
            if kind == "join":
                sep = str(self.evaluate(a["sep"], env))
                return sep.join(
                    format_value(v)
                    for v in self.evaluate(a["value"], env))
            if kind == "replace":
                return str(self.evaluate(a["value"], env)).replace(
                    str(self.evaluate(a["old"], env)),
                    str(self.evaluate(a["new"], env)))
            if kind == "today":
                return datetime.date.today().isoformat()
            if kind == "now":
                return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if kind == "stored":
                db = self._database()
                db.execute(
                    "CREATE TABLE IF NOT EXISTS rumh "
                    "(k TEXT PRIMARY KEY, v TEXT)")
                row = db.execute(
                    "SELECT v FROM rumh WHERE k = ?", (a["key"],)
                ).fetchone()
                return row[0] if row else None
            if kind == "to_json":
                return json.dumps(
                    self._jsonable(self.evaluate(a["value"], env)),
                    ensure_ascii=False)
            if kind == "read_file":
                with open(self._path_value(a["path"], env),
                          encoding="utf-8") as fh:
                    return fh.read()
            if kind == "list_dir":
                path = str(self.evaluate(a["path"], env)) or "."
                return sorted(os.listdir(path))
            if kind == "run_command":
                command = str(self.evaluate(a["command"], env))
                proc = subprocess.run(
                    command, shell=True, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True)
                return {"النص": proc.stdout,
                        "الرمز": proc.returncode}
            if kind == "fetch":
                url = self.evaluate(a["url"], env)
                with urllib.request.urlopen(url, timeout=10) as resp:
                    return resp.read().decode("utf-8", "replace")
            if kind == "page":
                parts = "".join(
                    f"<{tag}>{format_value(self.evaluate(v, env))}</{tag}>"
                    for tag, v in a["parts"])
                return (
                    '<!DOCTYPE html><html lang="ar" dir="rtl"><head>'
                    f'<meta charset="utf-8"><title>{a["title"]}</title>'
                    f"</head><body>{parts}</body></html>")
            if kind == "new":
                klass = env.get(a["class_name"], nd)
                if not isinstance(klass, RumhClass):
                    raise RumhRuntimeError(
                        nd.line, f"«{a['class_name']}» ماشي صنف.", nd.raw)
                fields = {f: None for f in klass.fields}
                for key, value_node in a["fields"]:
                    real = self._field_key(fields, key)
                    if real is None:
                        raise RumhRuntimeError(
                            nd.line,
                            f"الصنف «{klass.name}» ما عندوش معلومة «{key}».",
                            nd.raw)
                    fields[real] = self.evaluate(value_node, env)
                return RumhObject(klass, fields)
            if kind == "call":
                fn = env.get(a["name"], nd)
                args = [self.evaluate(x, env) for x in a["args"]]
                return self._call(nd, fn, args, a["name"])
            if kind == "task_start":
                fn = env.get(a["name"], nd)
                args = [self.evaluate(x, env) for x in a["args"]]
                return self._task_start(nd, fn, args, a["name"])
            if kind == "task_result":
                task = self.evaluate(a["value"], env)
                return self._task_result(nd, task)
            if kind == "method_call":
                if a["obj"] == "الأنماط" and a["method"] in (
                        "طابق", "ابحث", "استبدل_بنمط", "قسّم_بنمط",
                        "قسم_بنمط"):
                    # نفس معنى الأصلي POSIX ERE قدر الإمكان؛ الفرق:
                    # Python يقبل \d و\w يونيكود، والأصلي لا — استعمل
                    # [0-9] و[[:digit:]] لبرنامج يخدم في الطبقتين.
                    args = [str(self.evaluate(x, env)) for x in a["args"]]
                    try:
                        if a["method"] == "طابق":
                            return re.search(args[1], args[0]) is not None
                        if a["method"] == "ابحث":
                            hit = re.search(args[1], args[0])
                            return hit.group(0) if hit else None
                        if a["method"] == "استبدل_بنمط":
                            def expand(hit, repl=args[2]):
                                out, i = [], 0
                                while i < len(repl):
                                    ch = repl[i]
                                    if ch == "&":
                                        out.append(hit.group(0))
                                    elif (ch == "\\" and i + 1 < len(repl)
                                          and repl[i + 1] in "123456789"):
                                        out.append(hit.group(
                                            int(repl[i + 1])) or "")
                                        i += 1
                                    elif ch == "\\" and i + 1 < len(repl):
                                        i += 1
                                        out.append(repl[i])
                                    else:
                                        out.append(ch)
                                    i += 1
                                return "".join(out)
                            return re.sub(args[1], expand, args[0])
                        return re.split(args[1], args[0])
                    except re.error as exc:
                        raise RumhRuntimeError(
                            nd.line,
                            f"النمط «{args[1]}» ما صحيحش: {exc}",
                            nd.raw) from exc
                if a["obj"] == "النظام" and a["method"] in (
                        "متغير", "سرد", "شغّل", "شغل"):
                    args = [self.evaluate(x, env) for x in a["args"]]
                    if a["method"] == "متغير":
                        return os.environ.get(str(args[0]))
                    if a["method"] == "سرد":
                        return sorted(os.listdir(str(args[0]) or "."))
                    proc = subprocess.run(
                        str(args[0]), shell=True, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True)
                    return {"النص": proc.stdout,
                            "الرمز": proc.returncode}
                if a["obj"] == "العشوائي" and a["method"] == "عدد":
                    args = [self.evaluate(x, env) for x in a["args"]]
                    return random.randint(int(args[0]), int(args[1]))
                if a["obj"] == "القاعدة" and a["method"] in (
                        "قيمة", "خزّن"):
                    args = [self.evaluate(x, env) for x in a["args"]]
                    db = self._database()
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS rumh "
                        "(k TEXT PRIMARY KEY, v TEXT)")
                    if a["method"] == "قيمة":
                        row = db.execute(
                            "SELECT v FROM rumh WHERE k = ?",
                            (str(args[0]),)).fetchone()
                        return row[0] if row else None
                    db.execute(
                        "INSERT OR REPLACE INTO rumh VALUES (?, ?)",
                        (str(args[0]), format_value(args[1])
                         if not isinstance(args[1], str) else args[1]))
                    db.commit()
                    return None
                if a["obj"] in ("التاريخ", "المقابس", "المقابس_الحية", "الربط", "الشبكة") or (
                        a["obj"] == "القاعدة" and a["method"] in (
                            "افتح", "نفّذ", "نفذ", "استعلم",
                            "أغلق", "اغلق")) or (
                        a["obj"] == "البيانات" and a["method"] in (
                            "اقرأ_جدول", "اقرا_جدول", "نص_جدول",
                            "حلّل_XML", "حلل_XML", "نص_XML")):
                    args = [self.evaluate(x, env) for x in a["args"]]
                    return self._library_call(nd, a["obj"],
                                              a["method"], args)
                obj = self._obj_value(nd, env, a["obj"])
                args = [self.evaluate(x, env) for x in a["args"]]
                if isinstance(obj, RumhObject):
                    method = obj.find_method(a["method"])
                    if method is None:
                        raise RumhRuntimeError(
                            nd.line,
                            f"الصنف «{obj.klass.name}» ما عندوش دالة "
                            f"«{a['method']}».",
                            nd.raw)
                    return self._call(nd, method, [obj] + args, a["method"])
                aliases = {"حلّل": "loads", "حلل": "loads", "نص": "dumps",
                           "اجلب": "urlopen", "بصمة": "sha256"}
                method = aliases.get(a["method"], a["method"])
                fn = self._get_field(nd, obj, method)
                result = self._call(nd, fn, args, a["method"])
                if a["method"] in ("بصمة", "sha256") and hasattr(result, "hexdigest"):
                    return result.hexdigest()
                return result
        except RumhError:
            raise
        except Exception as exc:
            raise self._runtime(nd, exc) from exc
        raise RumhRuntimeError(nd.line, f"تعبير مجهول: {kind}", nd.raw)


    # -- مكتبات التاريخ والجداول والمقابس (نفس معنى الأصلي)
    def _parse_date(self, nd, value):
        text = str(value).strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.datetime.strptime(text, fmt), fmt.endswith("%S")
            except ValueError:
                continue
        raise RumhRuntimeError(
            nd.line,
            "التاريخ خاصو يكون بحال 2026-12-19 أو 2026-12-19 13:05:09.",
            nd.raw)

    def _http_headers(self, nd, headers):
        """رؤوس طلب: قائمة «الاسم: القيمة» أو بطاقة. بلا حقن أسطر."""
        pairs = []
        if headers is None:
            return pairs
        if isinstance(headers, list):
            for item in headers:
                text = str(item)
                if "\r" in text or "\n" in text or ":" not in text:
                    raise RumhRuntimeError(
                        nd.line,
                        "كل رأس خاصو يكون بحال «الاسم: القيمة» "
                        "بلا سطر جديد.", nd.raw)
                name, value = text.split(":", 1)
                pairs.append((name.strip(), value.strip()))
        elif isinstance(headers, dict):
            for name, value in headers.items():
                name, value = str(name), str(value)
                if ("\r" in name or "\n" in name or ":" in name
                        or "\r" in value or "\n" in value):
                    raise RumhRuntimeError(
                        nd.line, "اسم الرأس أو قيمته فيه حرف ممنوع.",
                        nd.raw)
                pairs.append((name, value))
        else:
            raise RumhRuntimeError(
                nd.line, "الرؤوس خاصها قائمة نصوص أو بطاقة.", nd.raw)
        return pairs

    def _http_request(self, nd, url, data, headers, full):
        pairs = self._http_headers(nd, headers)
        request = urllib.request.Request(
            str(url),
            data=data.encode("utf-8") if data is not None else None,
            # urllib يرمّز الرؤوس latin-1؛ نمرر بايتات UTF-8 كما في الأصلي
            headers={name: value.encode("utf-8").decode("latin-1")
                     for name, value in pairs})
        request.add_header("User-Agent", "RUMH/1.4")
        try:
            with urllib.request.urlopen(request, timeout=10) as resp:
                status = resp.status
                resp_headers = [f"{k}: {v}" for k, v in resp.headers.items()]
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            status = exc.code
            resp_headers = [f"{k}: {v}" for k, v in exc.headers.items()]
            body = exc.read().decode("utf-8", "replace")
        except Exception as exc:
            raise RumhRuntimeError(
                nd.line,
                "ما قدرتش نتصل بالرابط. تأكد من الرابط والاتصال.",
                nd.raw) from exc
        if full:
            return {"الحالة": status, "النص": body, "الرؤوس": resp_headers}
        if status >= 400:
            raise RumhRuntimeError(
                nd.line, f"الخادم رجّع خطأ {status}.", nd.raw)
        return body

    def _library_call(self, nd, lib, method, args):
        if lib == "الشبكة":
            if method == "اجلب" and len(args) == 1:
                return self._http_request(nd, args[0], None, None, False)
            if method in ("اجلب_برؤوس", "اجلب_برؤوس") and len(args) == 2:
                return self._http_request(nd, args[0], None, args[1], False)
            if method == "اجلب_كامل" and len(args) in (1, 2):
                return self._http_request(
                    nd, args[0], None, args[1] if len(args) == 2 else None,
                    True)
            if method in ("أرسل_برؤوس", "ارسل_برؤوس") and len(args) == 3:
                return self._http_request(
                    nd, args[0], str(args[1]), args[2], False)
            if method == "أرسل_كامل" and len(args) in (2, 3):
                return self._http_request(
                    nd, args[0], str(args[1]),
                    args[2] if len(args) == 3 else None, True)
        if lib == "القاعدة":
            if not hasattr(self, "_db_handles"):
                self._db_handles = {}
                self._db_seq = 0
            if method == "افتح" and len(args) == 1:
                try:
                    conn = sqlite3.connect(str(args[0]))
                except Exception as exc:
                    raise RumhRuntimeError(
                        nd.line,
                        "ما قدرتش نفتح قاعدة البيانات. تأكد من المسار.",
                        nd.raw) from exc
                self._db_seq += 1
                self._db_handles[self._db_seq] = conn
                return self._db_seq
            if method in ("قيمة", "خزّن"):
                pass  # التخزين البسيط يبقى في موضعه أسفل
            else:
                conn = (self._db_handles.get(int(args[0]))
                        if args and isinstance(args[0], (int, float))
                        else None)
                if conn is None:
                    raise RumhRuntimeError(
                        nd.line, "هاد مقبض القاعدة ما مفتوحش أو تسدّ.",
                        nd.raw)
                if method in ("أغلق", "اغلق"):
                    self._db_handles.pop(int(args[0]), None)
                    conn.close()
                    return None
                if method in ("نفّذ", "نفذ", "استعلم") and len(args) >= 2:
                    sql = str(args[1])
                    params = []
                    for value in args[2:]:
                        if isinstance(value, bool):
                            params.append(int(value))
                        elif value is None or isinstance(
                                value, (int, float, str)):
                            params.append(value)
                        else:
                            params.append(format_value(value))
                    try:
                        if method == "استعلم":
                            cur = conn.execute(sql, params)
                            names = [d[0] for d in cur.description or []]
                            return [dict(zip(names, row))
                                    for row in cur.fetchall()]
                        if params:
                            cur = conn.execute(sql, params)
                        else:
                            cur = conn.executescript(sql)
                        conn.commit()
                        return cur.rowcount if cur.rowcount >= 0 else 0
                    except Exception as exc:
                        raise RumhRuntimeError(
                            nd.line, f"خطأ في القاعدة: {exc}",
                            nd.raw) from exc
        if lib == "التاريخ":
            if method in ("وقت_الآن", "الآن") and not args:
                return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if method in ("تاريخ_اليوم", "اليوم") and not args:
                return datetime.date.today().isoformat()
            if method in ("سنة", "شهر", "يوم", "ساعة", "دقيقة", "ثانية"):
                moment, _ = self._parse_date(nd, args[0])
                return {"سنة": moment.year, "شهر": moment.month,
                        "يوم": moment.day, "ساعة": moment.hour,
                        "دقيقة": moment.minute,
                        "ثانية": moment.second}[method]
            if method in ("فرق_أيام", "فرق"):
                first, _ = self._parse_date(nd, args[0])
                second, _ = self._parse_date(nd, args[1])
                return (first.date() - second.date()).days
            if method in ("أضف_أيام", "اضف_أيام"):
                moment, has_time = self._parse_date(nd, args[0])
                moment += datetime.timedelta(days=int(args[1]))
                return moment.strftime(
                    "%Y-%m-%d %H:%M:%S" if has_time else "%Y-%m-%d")
            if method in ("تنسيق", "نسّق", "نسق"):
                moment, _ = self._parse_date(nd, args[0])
                return moment.strftime(str(args[1]))
            if method in ("يوم_الأسبوع", "يوم_الاسبوع"):
                moment, _ = self._parse_date(nd, args[0])
                names = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس",
                         "الجمعة", "السبت", "الأحد"]
                return names[moment.weekday()]
        if lib == "البيانات":
            import csv
            import io
            if method in ("اقرأ_جدول", "اقرا_جدول"):
                text = str(args[0]).lstrip("\ufeff")
                rows = [row for row in csv.reader(io.StringIO(text))
                        if row and any(cell != "" for cell in row)]
                if not rows:
                    return []
                header = rows[0]
                return [{header[j]: (row[j] if j < len(row) else "")
                         for j in range(len(header))}
                        for row in rows[1:]]
            if method == "نص_جدول":
                cards = args[0]
                if not isinstance(cards, list) or not all(
                        isinstance(c, dict) for c in cards):
                    raise RumhRuntimeError(
                        nd.line, "نص_جدول خاصو قائمة بطاقات.", nd.raw)
                if not cards:
                    return ""
                headers = []
                for card in cards:
                    for key in card:
                        if key not in headers:
                            headers.append(key)
                out = io.StringIO()
                writer = csv.writer(out, lineterminator="\n")
                writer.writerow(headers)
                for card in cards:
                    writer.writerow([
                        format_value(card[h]) if h in card else ""
                        for h in headers])
                return out.getvalue()
        if lib == "البيانات" and method in (
                "حلّل_XML", "حلل_XML", "نص_XML"):
            import xml.etree.ElementTree as ET
            if method == "نص_XML":
                def build(card):
                    if not isinstance(card, dict) or not card.get("الوسم"):
                        raise RumhRuntimeError(
                            nd.line, "نص_XML خاصو بطاقة فيها الوسم.",
                            nd.raw)
                    el = ET.Element(str(card["الوسم"]))
                    attrs = card.get("الخصائص") or {}
                    if isinstance(attrs, dict):
                        for k, v in attrs.items():
                            el.set(str(k), format_value(v)
                                   if not isinstance(v, str) else v)
                    text = card.get("النص")
                    if text:
                        el.text = str(text)
                    for child in card.get("الأبناء") or []:
                        el.append(build(child))
                    return el
                def write(el):
                    def esc(text, attr=False):
                        text = (text.replace("&", "&amp;")
                                .replace("<", "&lt;")
                                .replace(">", "&gt;"))
                        return text.replace('"', "&quot;") if attr else text
                    attrs = "".join(
                        f' {k}="{esc(v, True)}"'
                        for k, v in el.attrib.items())
                    inner = esc(el.text or "") + "".join(
                        write(c) for c in el)
                    if not inner:
                        return f"<{el.tag}{attrs}/>"
                    return f"<{el.tag}{attrs}>{inner}</{el.tag}>"
                return write(build(args[0]))
            def convert(el):
                return {
                    "الوسم": el.tag,
                    "الخصائص": dict(el.attrib),
                    "النص": ((el.text or "") + "".join(
                        c.tail or "" for c in el)).strip(),
                    "الأبناء": [convert(c) for c in el],
                }
            try:
                root = ET.fromstring(str(args[0]).lstrip("\ufeff"))
            except ET.ParseError as exc:
                raise RumhRuntimeError(
                    nd.line, f"XML ما صحيحش: {exc}", nd.raw) from exc
            return convert(root)
        if lib == "المقابس":
            def register(sock):
                sock.settimeout(10)
                self._socket_seq += 1
                self._sockets[self._socket_seq] = sock
                return self._socket_seq
            def lookup(handle):
                sock = self._sockets.get(int(handle))
                if sock is None:
                    raise RumhRuntimeError(
                        nd.line, "هاد المقبس ما مفتوحش أو تسدّ.", nd.raw)
                return sock
            try:
                if method in ("افتح", "اتصل"):
                    return register(socket.create_connection(
                        (str(args[0]), int(args[1])), timeout=10))
                if method == "استمع":
                    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    srv.setsockopt(socket.SOL_SOCKET,
                                   socket.SO_REUSEADDR, 1)
                    srv.bind(("", int(args[0])))
                    srv.listen(16)
                    srv.settimeout(None)
                    self._socket_seq += 1
                    self._sockets[self._socket_seq] = srv
                    return self._socket_seq
                if method == "اقبل":
                    conn, _addr = lookup(args[0]).accept()
                    return register(conn)
                if method in ("ابعث", "أرسل", "ارسل"):
                    data = str(args[1]).encode("utf-8")
                    lookup(args[0]).sendall(data)
                    return len(data)
                if method == "استقبل":
                    limit = int(args[1]) if len(args) > 1 else 4096
                    return lookup(args[0]).recv(max(1, limit)).decode(
                        "utf-8", "replace")
                if method in ("أغلق", "اغلق"):
                    sock = self._sockets.pop(int(args[0]), None)
                    if sock is not None:
                        sock.close()
                    return None
            except RumhError:
                raise
            except Exception as exc:
                raise RumhRuntimeError(
                    nd.line, f"خطأ في المقبس: {exc}", nd.raw) from exc
        if lib == "المقابس_الحية":
            # عميل WebSocket ws://: مصافحة بتحقق القبول، إطارات
            # نصية مقنّعة، تجميع شظايا، ping/pong. wss غير مدعوم.
            import base64
            import hashlib
            import os as _os
            import struct
            from urllib.parse import urlparse
            if not hasattr(self, "_ws_conns"):
                self._ws_conns = {}
                self._ws_seq = 0
            def ws_lookup(handle):
                conn = self._ws_conns.get(int(handle))
                if conn is None:
                    raise RumhRuntimeError(
                        nd.line,
                        "هاد اتصال المقبس الحي ما مفتوحش أو تسدّ.",
                        nd.raw)
                return conn
            def ws_read(conn, n):
                sock, buf = conn
                while len(buf) < n:
                    chunk = sock.recv(4096)
                    if not chunk:
                        return None
                    buf += chunk
                conn[1] = buf[n:]
                return buf[:n]
            def ws_send_frame(conn, opcode, payload):
                mask = _os.urandom(4)
                head = bytes([0x80 | opcode])
                ln = len(payload)
                if ln < 126:
                    head += bytes([0x80 | ln])
                elif ln <= 65535:
                    head += bytes([0x80 | 126]) + struct.pack(">H", ln)
                else:
                    head += bytes([0x80 | 127]) + struct.pack(">Q", ln)
                masked = bytes(b ^ mask[i % 4]
                               for i, b in enumerate(payload))
                conn[0].sendall(head + mask + masked)
            try:
                if method in ("اتصل", "افتح"):
                    url = str(args[0])
                    if url.startswith("wss://"):
                        raise RumhRuntimeError(
                            nd.line,
                            "المقابس الحية المشفرة wss:// ما مدعوماش "
                            "بعد: استعمل ws://.", nd.raw)
                    parsed = urlparse(url)
                    if parsed.scheme != "ws" or not parsed.hostname:
                        raise RumhRuntimeError(
                            nd.line,
                            "رابط المقبس الحي خاصو يبدأ بـws:// بحال "
                            "ws://127.0.0.1:9000/مسار.", nd.raw)
                    port = parsed.port or 80
                    path = parsed.path or "/"
                    if parsed.query:
                        path += "?" + parsed.query
                    sock = socket.create_connection(
                        (parsed.hostname, port), timeout=10)
                    sock.settimeout(10)
                    key = base64.b64encode(_os.urandom(16)).decode()
                    request = (
                        f"GET {path} HTTP/1.1\r\n"
                        f"Host: {parsed.hostname}:{port}\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\n"
                        "Sec-WebSocket-Version: 13\r\n\r\n")
                    sock.sendall(request.encode())
                    buf = b""
                    while b"\r\n\r\n" not in buf:
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                    head, _, rest = buf.partition(b"\r\n\r\n")
                    accept = base64.b64encode(hashlib.sha1(
                        (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
                        .encode()).digest()).decode()
                    if b" 101" not in head.split(b"\r\n")[0] or \
                            accept.encode() not in head:
                        sock.close()
                        raise RumhRuntimeError(
                            nd.line,
                            "المصافحة مع خادم المقبس الحي فشلات: "
                            "تأكد أنه خادم WebSocket.", nd.raw)
                    self._ws_seq += 1
                    self._ws_conns[self._ws_seq] = [sock, rest]
                    return self._ws_seq
                if method in ("ابعث", "أرسل", "ارسل"):
                    data = str(args[1]).encode("utf-8")
                    ws_send_frame(ws_lookup(args[0]), 1, data)
                    return len(data)
                if method == "استقبل":
                    conn = ws_lookup(args[0])
                    message = b""
                    while True:
                        head = ws_read(conn, 2)
                        if head is None:
                            return ""
                        fin = head[0] & 0x80
                        opcode = head[0] & 0x0F
                        masked = head[1] & 0x80
                        plen = head[1] & 0x7F
                        if plen == 126:
                            plen = struct.unpack(
                                ">H", ws_read(conn, 2))[0]
                        elif plen == 127:
                            plen = struct.unpack(
                                ">Q", ws_read(conn, 8))[0]
                        if plen > 16 * 1024 * 1024:
                            raise RumhRuntimeError(
                                nd.line,
                                "رسالة المقبس الحي كبيرة بزاف "
                                "(الحد 16MB).", nd.raw)
                        mask = ws_read(conn, 4) if masked else None
                        payload = ws_read(conn, plen) if plen else b""
                        if payload is None:
                            return ""
                        if mask:
                            payload = bytes(
                                b ^ mask[i % 4]
                                for i, b in enumerate(payload))
                        if opcode == 9:
                            ws_send_frame(conn, 10, payload)
                            continue
                        if opcode == 10:
                            continue
                        if opcode == 8:
                            ws_send_frame(conn, 8, b"")
                            return ""
                        if opcode in (0, 1, 2):
                            message += payload
                            if fin:
                                return message.decode(
                                    "utf-8", "replace")
                            continue
                        raise RumhRuntimeError(
                            nd.line,
                            "إطار مقبس حي غير معروف من الخادم.",
                            nd.raw)
                if method in ("أغلق", "اغلق"):
                    conn = self._ws_conns.pop(int(args[0]), None)
                    if conn is not None:
                        try:
                            ws_send_frame(conn, 8, b"")
                        except Exception:
                            pass
                        conn[0].close()
                    return None
            except RumhError:
                raise
            except Exception as exc:
                raise RumhRuntimeError(
                    nd.line, f"خطأ في المقبس الحي: {exc}",
                    nd.raw) from exc
        if lib == "الربط":
            # توقيعات محدودة كما في الأصلي: عشري/صحيح حتى 4 وسائط،
            # نصي وسيط نصي واحد يرجع صحيحاً. بلا مؤشرات ولا بنى.
            import ctypes
            if not hasattr(self, "_ffi_libs"):
                self._ffi_libs = {}
                self._ffi_seq = 0
            if method == "افتح":
                try:
                    handle = ctypes.CDLL(str(args[0]))
                except OSError as exc:
                    raise RumhRuntimeError(
                        nd.line,
                        f"ما قدرتش نفتح المكتبة «{args[0]}»: {exc}",
                        nd.raw) from exc
                self._ffi_seq += 1
                self._ffi_libs[self._ffi_seq] = handle
                return self._ffi_seq
            handle = self._ffi_libs.get(int(args[0])) if args else None
            if handle is None:
                raise RumhRuntimeError(
                    nd.line, "هاد مقبض المكتبة ما مفتوحش أو تسدّ.", nd.raw)
            if method in ("أغلق", "اغلق"):
                self._ffi_libs.pop(int(args[0]), None)
                return None
            name = str(args[1])
            try:
                fn = getattr(handle, name)
            except AttributeError as exc:
                raise RumhRuntimeError(
                    nd.line,
                    f"ما لقيتش الدالة «{name}» في المكتبة.", nd.raw) from exc
            rest = args[2:]
            if method == "ناد_عشري":
                if len(rest) > 4:
                    raise RumhRuntimeError(
                        nd.line, "ناد_عشري كيستقبل حتى 4 وسائط عشرية.",
                        nd.raw)
                fn.restype = ctypes.c_double
                fn.argtypes = [ctypes.c_double] * len(rest)
                return fn(*[float(x) for x in rest])
            if method == "ناد_صحيح":
                if len(rest) > 4:
                    raise RumhRuntimeError(
                        nd.line, "ناد_صحيح كيستقبل حتى 4 وسائط صحيحة.",
                        nd.raw)
                fn.restype = ctypes.c_longlong
                fn.argtypes = [ctypes.c_longlong] * len(rest)
                return fn(*[int(x) for x in rest])
            if method == "ناد_نصي":
                fn.restype = ctypes.c_longlong
                fn.argtypes = [ctypes.c_char_p]
                return fn(str(rest[0]).encode("utf-8"))
        raise RumhRuntimeError(
            nd.line,
            f"الدالة «{method}» من مكتبة «{lib}» ما مدعوماش بعد.",
            nd.raw)

    def _task_start(self, nd, fn, args, name):
        if not hasattr(os, "fork"):
            raise RumhRuntimeError(
                nd.line, "المهام خاصها نظاماً فيه fork.", nd.raw)
        read_fd, write_fd = os.pipe()
        sys.stdout.flush()
        sys.stderr.flush()
        sys.stdout.flush()
        pid = os.fork()
        if pid == 0:  # الابن
            try:
                os.close(read_fd)
                try:
                    result = self._call(nd, fn, args, name)
                    payload = "O" + json.dumps(
                        self._task_jsonable(nd, result),
                        ensure_ascii=False)
                except RumhError as exc:
                    payload = f"E{exc.message} (في السطر {exc.line})"
                except Exception as exc:  # noqa: BLE001
                    payload = f"E{exc}"
                sys.stdout.flush()
                sys.stderr.flush()
                os.write(write_fd, payload.encode("utf-8"))
            finally:
                os._exit(0)
        os.close(write_fd)
        return RumhTask(pid, read_fd)

    def _task_jsonable(self, nd, value):
        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        if isinstance(value, list):
            return [self._task_jsonable(nd, v) for v in value]
        if isinstance(value, dict):
            return {k: self._task_jsonable(nd, v)
                    for k, v in value.items()}
        raise RumhRuntimeError(
            nd.line,
            "نتيجة المهمة خاصها تكون عدداً أو نصاً أو قائمة أو بطاقة، "
            "ماشي شيء من صنف أو دالة.", nd.raw)

    def _task_result(self, nd, task):
        if not isinstance(task, RumhTask):
            raise RumhRuntimeError(
                nd.line,
                "نتيجة مهمة خاصها مهمة بدات بـ«ابدأ مهمة».", nd.raw)
        if task.has_result:
            return task.result
        if task.err:
            raise RumhRuntimeError(nd.line, task.err, nd.raw)
        chunks = []
        while True:
            chunk = os.read(task.fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        os.close(task.fd)
        _, status = os.waitpid(task.pid, 0)
        payload = b"".join(chunks).decode("utf-8", "replace")
        if not payload or payload[0] == "E":
            if len(payload) > 1:
                task.err = f"المهمة وقع فيها خطأ: {payload[1:]}"
            else:
                code = os.waitstatus_to_exitcode(status)
                task.err = f"المهمة سالات بلا نتيجة (رمز الخروج {code})."
            raise RumhRuntimeError(nd.line, task.err, nd.raw)
        task.result = json.loads(payload[1:])
        task.has_result = True
        return task.result

    def _jsonable(self, value):
        if isinstance(value, RumhObject):
            return {k: self._jsonable(v) for k, v in value.fields.items()}
        if isinstance(value, dict):
            return {k: self._jsonable(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._jsonable(v) for v in value]
        return value

    def _call(self, nd, fn, args, name, _in_generator=False):
        if isinstance(fn, RumhFunction):
            if len(args) != len(fn.params):
                raise RumhRuntimeError(
                    nd.line,
                    f"الدالة «{name}» كتستقبل {len(fn.params)} وسائط، "
                    f"ونتا عطيتيها {len(args)}.",
                    nd.raw)
            if fn.generator and not _in_generator:
                return self._gen_start(nd, fn, args, name)
            local = Env(parent=fn.closure)
            for param, value in zip(fn.params, args):
                local.define(param, value)
            try:
                self.exec_block(fn.body, local)
            except _Return as ret:
                return ret.value
            except (_Break, _Continue):
                raise RumhRuntimeError(
                    nd.line, "«اخرج» و«تابع» يخدمو غير داخل تكرار.", nd.raw)
            return None
        if callable(fn):  # دالة مكتبة مضيفة، مثل sqrt من الرياضيات
            try:
                return fn(*args)
            except Exception as exc:
                raise self._runtime(nd, exc) from exc
        raise RumhRuntimeError(
            nd.line, f"«{name}» ماشي دالة باش تنادي عليها بـ«عند».", nd.raw)


@dataclass
class RumhResult:
    stdout: str
    error: object = None  # RumhError أو None
    returncode: int = 0


def run_rumh(source: str, stdin_text: str = None,
             max_steps: int = 1_000_000, base_dir: str = None) -> RumhResult:
    """شغّل مصدر رُمح واجمع المخرجات؛ مفيد للاختبارات والتضمين."""
    out = []
    answers = iter(stdin_text.splitlines()) if stdin_text is not None else None
    interp = Interpreter(
        input_fn=(lambda: next(answers)) if answers is not None else None,
        output_fn=out.append,
        max_steps=max_steps,
        base_dir=base_dir,
    )
    try:
        interp.run(source)
    except RumhError as exc:
        return RumhResult("".join(out), exc, 1)
    return RumhResult("".join(out), None, 0)


def parse_rumh(source: str):
    """حلّل المصدر إلى شجرة رُمح دون تنفيذ (للفحص والتعليم)."""
    return Parser(source).parse_program()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="rumh",
        description="مفسّر لغة رُمح RUMH — ينفّذ الكود العربي مباشرة.",
    )
    parser.add_argument("input", nargs="?",
                        help="ملف كود رُمح (.rumh)، أو - للإدخال من الطرفية")
    parser.add_argument("--max-steps", type=int, default=1_000_000,
                        help="حد الخطوات ضد التكرار الذي لا ينتهي")
    parser.add_argument("program_args", nargs="*",
                        help="وسائط تمرَّر للبرنامج في «وسائط_البرنامج»")
    parser.add_argument("--version", action="version",
                        version=f"رُمح RUMH {__version__}")
    args = parser.parse_args(argv)
    if not args.input:
        parser.print_help()
        return 2
    try:
        source = (sys.stdin.read() if args.input == "-"
                  else open(args.input, encoding="utf-8").read())
    except OSError as exc:
        print(f"ما قدرتش نقرا الملف: {exc}", file=sys.stderr)
        return 1
    interp = Interpreter(
        max_steps=args.max_steps,
        base_dir=(os.path.dirname(os.path.abspath(args.input))
                  if args.input != "-" else None),
        program_args=args.program_args)
    try:
        interp.run(source)
    except RumhError as exc:
        print(exc.format(), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("توقف البرنامج.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
