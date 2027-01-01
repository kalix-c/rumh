"""الصياغة العربية الكاملة — نموذج أولي v2.

قرار صاحب المشروع في 2026-12-19 بعد تجربة المحرر الهجين:
عربية كاملة بالكلمات، بلا رموز تقريباً، من اتجاه العربية وبنمط
كتابتها، وأبسط. هذه الصياغة تحل محل صياغة رموز Python في التجربة،
والمحوّل القديم (arabic_python.py) يبقى مرجعاً ومصدر شرح الأخطاء.

مبادئ:
- كل سطر تعليمة واحدة تُقرأ كجملة عربية.
- لا أقواس ولا فواصل ولا نقطتان: الكلمات تقوم مقامها
  (إذن، ثم، نهاية الشرط، نهاية التكرار، نهاية الدالة).
- المسافة البادئة للعين فقط؛ الكتل تُغلق بكلمات النهاية.
- الأرقام 0123456789 حصراً، والنصوص بين « ».
- لا معنى يعتمد على حركة؛ الهمزات تُصحَّح في الكلمات الرسمية.
- الناتج Python حقيقي، وأسطر الناتج تطابق أسطر المصدر
  لتبقى رسائل الخطأ العربية دقيقة الموضع.
"""

from __future__ import annotations

import argparse
import re
import os
import subprocess
import tempfile
import sys
from dataclasses import dataclass

from arabic_python import (
    ArabicSyntaxError,
    ConversionResult,
    RunResult,
    format_arabic_error,
    normalize,
)

__version__ = "0.2.0"

_TOKEN_RE = re.compile(
    r"«[^»]*»"  # نص عربي
    r"|\"[^\"]*\""  # نص بعلامتي تنصيص
    r"|[0-9٠-٩]+(?:٬[0-9٠-٩]+)*(?:[٫.][0-9٠-٩]+)?"  # رقم
    r"|[A-Za-z_\u0600-\u06FF][\w\u0600-\u06FFً-ٰٟـ]*"  # كلمة
    r"|>=|<=|==|!=|."  # رمز متبقٍّ
)
_HINDI = re.compile(r"[٠-٩]")

RESERVED = {
    normalize(w)
    for w in (
        "ضع في زد نقص بمقدار اطبع اسأل وضع الجواب عن عدد إذا إذن وإلا "
        "كرر مرات مرة لكل من إلى طالما دالة تأخذ أرجع اخرج تابع ناد عند "
        "نهاية الشرط التكرار الدالة صحيح خطأ لاشيء و أو ليس زائد ناقص "
        "مضروب مقسوم على باقي قسمة يساوي أكبر أصغر مختلف قائمة فيها "
        "فارغة طول مجموع تقريب مطلق العنصر قيمة ثم ملاحظة بطاقة عنده "
        "صنف جديد حاول المحاولة وقع عشوائي الجذر التربيعي اختر أس أضف احذف رتب يحتوي بحروف كبيرة صغيرة احفظ ملف محتوى اجلب صفحة خزّن مخزنة بقيمة حوّل يرث قسّم اجمع استبدل اعكس أرسل اليوم عنوانها عنوان كبير فقرة زر استعمل مكتبة انتظر ثواني الآن الوقت"
    ).split()
}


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
    tokens: list[Token]

    def head(self, *words: str) -> bool:
        norms = [t.norm for t in self.tokens]
        return norms[: len(words)] == [normalize(w) for w in words]


def _tokenize_line(number: int, raw: str) -> list[Token]:
    tokens = []
    for m in _TOKEN_RE.finditer(raw):
        text = m.group(0)
        if text.isspace():
            continue
        if _HINDI.search(text) and not text.startswith(("«", '"')):
            text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩","0123456789"))
        if text[:1].isdigit() and ("٫" in text or "٬" in text):
            text = text.replace("٬", "").replace("٫", ".")
        tokens.append(Token(text, normalize(text), number))
    out = []
    for i, tok in enumerate(tokens):
        if tok.text == "،":
            if i + 1 < len(tokens):
                out.append(Token("ثم", normalize("ثم"), number))
            continue
        out.append(tok)
    return out


class ExprParser:
    """محلّل تعبيرات عربية بالكلمات، يولّد كود Python مقوّساً بالكامل."""

    def __init__(self, tokens: list[Token], raw: str, *, allow_in: bool = True):
        self.tokens = tokens
        self.raw = raw
        self.pos = 0
        self.allow_in = allow_in

    def peek(self, ahead: int = 0) -> Token | None:
        i = self.pos + ahead
        return self.tokens[i] if i < len(self.tokens) else None

    def error(self, message: str) -> ArabicSyntaxError:
        line = self.tokens[0].line if self.tokens else 1
        return ArabicSyntaxError(line, message, self.raw.strip())

    def accept(self, *words: str) -> bool:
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

    def expect(self, *words: str, hint: str = "") -> None:
        if not self.accept(*words):
            wanted = " ".join(words)
            raise self.error(hint or f"كنت أنتظر «{wanted}» هنا.")

    def expect_name(self, what: str = "اسم") -> str:
        tok = self.peek()
        if tok is None or tok.is_string or tok.is_number or tok.norm in RESERVED:
            raise self.error(f"كنت أنتظر {what} هنا.")
        self.pos += 1
        return tok.text

    def at_end(self) -> bool:
        return self.pos >= len(self.tokens)

    def ensure_end(self) -> None:
        if not self.at_end():
            rest = " ".join(t.text for t in self.tokens[self.pos :])
            raise self.error(f"لم أفهم بقية السطر: «{rest}».")

    # ---------------------------------------------------------- القواعد
    def parse(self) -> str:
        return self.parse_or()

    def parse_or(self) -> str:
        left = self.parse_and()
        while self.accept("أو"):
            left = f"({left} or {self.parse_and()})"
        return left

    def parse_and(self) -> str:
        left = self.parse_not()
        while self.accept("و"):
            left = f"({left} and {self.parse_not()})"
        return left

    def parse_not(self) -> str:
        if self.accept("ليس"):
            return f"(not {self.parse_not()})"
        return self.parse_comparison()

    def parse_comparison(self) -> str:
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
        for words, py in ops:
            if self.accept(*words):
                right = self.parse_additive()
                if py == "contains":
                    return f"({right} in {left})"
                return f"({left} {py} {right})"
        tok = self.peek()
        if tok is not None and tok.text in (">=", "<=", "==", "!=", ">", "<"):
            self.pos += 1
            return f"({left} {tok.text} {self.parse_additive()})"
        if self.allow_in and self.accept("في"):
            return f"({left} in {self.parse_additive()})"
        return left

    def parse_additive(self) -> str:
        left = self.parse_term()
        while True:
            if self.accept("زائد") or self.accept("+"):
                left = f"({left} + {self.parse_term()})"
            elif self.accept("ناقص") or self.accept("-"):
                left = f"({left} - {self.parse_term()})"
            else:
                return left

    def parse_term(self) -> str:
        left = self.parse_factor()
        while True:
            if self.accept("مضروب", "في") or self.accept("*"):
                left = f"({left} * {self.parse_factor()})"
            elif self.accept("مقسوم", "على") or self.accept("/"):
                left = f"({left} / {self.parse_factor()})"
            elif self.accept("باقي", "قسمة") or self.accept("%"):
                left = f"({left} % {self.parse_factor()})"
            else:
                return left

    def parse_factor(self) -> str:
        if self.accept("ناقص") or self.accept("-"):
            return f"(-{self.parse_factor()})"
        base = self.parse_atom()
        if self.accept("أس"):
            return f"({base} ** {self.parse_factor()})"
        return base

    def parse_atom(self) -> str:
        tok = self.peek()
        if tok is None:
            raise self.error("السطر ناقص: كنت أنتظر قيمة هنا.")
        if tok.is_number:
            self.pos += 1
            return tok.text
        if tok.is_string:
            self.pos += 1
            inner = tok.text[1:-1]
            return repr(inner)
        if tok.text == "(":
            self.pos += 1
            inner = self.parse()
            if not self.accept(")"):
                raise self.error("القوس لم يُغلق.")
            return f"({inner})"
        if self.accept("صحيح"):
            return "True"
        if self.accept("خطأ"):
            return "False"
        if self.accept("لاشيء"):
            return "None"
        if self.accept("قائمة", "فارغة"):
            return "[]"
        if self.accept("صف", "فيه"):
            items = [self.parse_additive()]
            while self.accept("و"):
                items.append(self.parse_additive())
            return "[" + ", ".join(items) + "]"
        if self.accept("قائمة", "فيها"):
            items = [self.parse_additive()]
            while self.accept("ثم"):
                items.append(self.parse_additive())
            return "[" + ", ".join(items) + "]"
        if self.accept("أكبر", "قيمة", "في"):
            return f"max({self.parse_atom()})"
        if self.accept("أصغر", "قيمة", "في"):
            return f"min({self.parse_atom()})"
        if self.accept("طول"):
            return f"len({self.parse_atom()})"
        if self.accept("مجموع"):
            return f"sum({self.parse_atom()})"
        if self.accept("تقريب"):
            return f"round({self.parse_atom()})"
        if self.accept("مطلق"):
            return f"abs({self.parse_atom()})"
        if self.accept("اليوم"):
            return "__import__('datetime').date.today().isoformat()"
        if self.accept("قسّم"):
            value = self.parse_additive()
            self.expect("على", hint="اكتب: قسّم النص على «,».")
            sep = self.parse_additive()
            return f"str({value}).split({sep})"
        if self.accept("اجمع"):
            value = self.parse_additive()
            self.expect("بـ", hint="اكتب: اجمع القائمة بـ«-».")
            sep = self.parse_additive()
            return f"str({sep}).join(str(_x) for _x in {value})"
        if self.accept("استبدل"):
            old = self.parse_additive()
            self.expect("بـ", hint="اكتب: استبدل «أ» بـ«ب» في النص.")
            new = self.parse_additive()
            self.expect("في", hint="اكتب: استبدل «أ» بـ«ب» في النص.")
            value = self.parse_additive()
            return f"str({value}).replace({old}, {new})"
        if self.accept("قيمة", "مخزنة"):
            tok = self.peek()
            if tok is None or not tok.is_string:
                raise self.error("اكتب المفتاح بين « »: قيمة مخزنة «النقط».")
            self.pos += 1
            return (
                "(lambda _c: (_c.execute('CREATE TABLE IF NOT EXISTS rumh (k TEXT PRIMARY KEY, v TEXT)'),"
                f" (_c.execute('SELECT v FROM rumh WHERE k=?', ({tok.text[1:-1]!r},)).fetchone() or [None])[0])[1])"
                "(__import__('sqlite3').connect('rumh.db'))"
            )
        if self.accept("حوّل"):
            value = self.parse_additive()
            self.expect("إلى", "نص", hint="اكتب: حوّل البطاقة إلى نص.")
            return f"__import__('json').dumps({value}, ensure_ascii=False)"
        if self.accept("محتوى", "ملف"):
            tok = self.peek()
            if tok is None or not tok.is_string:
                raise self.error("اكتب اسم الملف بين « »: محتوى ملف «notes.txt».")
            self.pos += 1
            return f"open({tok.text[1:-1]!r}, encoding='utf-8').read()"
        if self.accept("اجلب", "من"):
            url = self.parse_additive()
            return (
                "__import__('urllib.request', fromlist=['request'])"
                f".urlopen({url}, timeout=10).read().decode('utf-8', 'replace')"
            )
        if self.accept("الوقت", "الآن"):
            return "__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')"
        if self.accept("صفحة"):
            self.expect("عنوانها", hint="اكتب: صفحة عنوانها «موقعي» فيها عنوان كبير «مرحباً».")
            tok = self.peek()
            if tok is None or not tok.is_string:
                raise self.error("اكتب عنوان الصفحة بين « ».")
            self.pos += 1
            title = tok.text[1:-1]
            self.expect("فيها", hint="اكتب: صفحة عنوانها «موقعي» فيها عنوان كبير «مرحباً».")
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
                parts.append(f"'<{tag}>' + str({self.parse_additive()}) + '</{tag}>'")
                if not self.accept("ثم"):
                    break
            body = " + ".join(parts)
            return (
                f"('<!DOCTYPE html><html lang=\"ar\" dir=\"rtl\"><head>"
                f"<meta charset=\"utf-8\"><title>{title}</title></head><body>'"
                f" + {body} + '</body></html>')"
            )
        if self.accept("بطاقة", "فيها"):
            pairs = []
            while True:
                key = self.expect_name("اسم المعلومة في البطاقة")
                pairs.append(f"{key!r}: {self.parse_additive()}")
                if not self.accept("ثم"):
                    break
            return "{" + ", ".join(pairs) + "}"
        if self.accept("عدد", "عشوائي", "من"):
            low = self.parse_additive()
            self.expect("إلى", hint="اكتب: عدد عشوائي من 1 إلى 100.")
            high = self.parse_additive()
            # نفس فحص الأصلي والمفسّر ورسائلهما: المنطقي كان
            # يمرّ 1 صامتاً هنا، والكسري والمعكوس وغير العدد
            # برسالة Python عامة. التعبير المولّد يفحص الحدّين
            # قبل randint ويسمّي القيمة الخاطئة بالعربية.
            return (
                "(lambda _lo, _hi, _t=lambda _v: "
                "'لا شيء' if _v is None else "
                "'قيمة منطقية' if isinstance(_v, bool) else "
                "'عدد' if isinstance(_v, (int, float)) else "
                "'نص' if isinstance(_v, str) else "
                "'قائمة' if isinstance(_v, list) else "
                "'بطاقة' if isinstance(_v, dict) else 'شيء من صنف': "
                "(_ for _ in ()).throw(ValueError("
                "f'حدّا العدد العشوائي يجب أن يكونا عددين، لكن الذي "
                "أعطيته {_t(_lo if isinstance(_lo, bool) or not "
                "isinstance(_lo, (int, float)) else _hi)}.')) "
                "if isinstance(_lo, bool) or not isinstance(_lo, (int, float)) "
                "or isinstance(_hi, bool) or not isinstance(_hi, (int, float)) "
                "else (_ for _ in ()).throw(ValueError("
                "f'حدّا العدد العشوائي يجب أن يكونا عددين بلا كسر، لكن "
                "الذي أعطيته {(_lo if _lo != int(_lo) else _hi):g}، "
                "وفيه كسر.')) "
                "if _lo != int(_lo) or _hi != int(_hi) "
                "else (_ for _ in ()).throw(ValueError("
                "f'الحد الأدنى للعدد العشوائي أكبر من الحد الأعلى: "
                "كتبت من {int(_lo)} إلى {int(_hi)}. اكتب الأصغر أولاً.')) "
                "if _hi < _lo "
                "else __import__('random').randint(int(_lo), int(_hi)))"
                f"({low}, {high})"
            )
        if self.accept("اختر", "عنصر", "عشوائي", "من"):
            return f"__import__('random').choice({self.parse_atom()})"
        if self.accept("الجذر", "التربيعي"):
            if not (self.accept("من") or self.accept("ل")):
                raise self.error("اكتب: الجذر التربيعي من 81.")
            return f"__import__('math').sqrt({self.parse_atom()})"
        if self.accept("العنصر"):
            self.accept("رقم")
            index = self.parse_additive()
            self.expect("من", hint="اكتب: العنصر 1 من اسم القائمة.")
            container = self.parse_atom()
            return f"{container}[({index}) - 1]"
        name = self.expect_name("قيمة أو اسم متغير")
        if self.accept("جديد"):
            fields = []
            while True:
                key = self.expect_name("اسم المعلومة")
                fields.append(f"{key}={self.parse_additive()}")
                if not self.accept("ثم"):
                    break
            return f"{name}({', '.join(fields)})"
        if self.accept("عند"):
            args = [self.parse_additive()]
            while self.accept("و"):
                args.append(self.parse_additive())
            return f"{name}({', '.join(args)})"
        if self.accept("بحروف", "كبيرة"):
            return f"str({name}).upper()"
        if self.accept("بحروف", "صغيرة"):
            return f"str({name}).lower()"
        if self.accept("من"):
            obj = self.expect_name("اسم البطاقة أو الشيء")
            if self.accept("عند"):
                args = [self.parse_additive()]
                while self.accept("و"):
                    args.append(self.parse_additive())
                return f"getattr({obj}, {name!r})({', '.join(args)})"
            return (
                f"({obj}[{name!r}] if isinstance({obj}, dict) "
                f"else getattr({obj}, {name!r}))"
            )
        return name


class FullParser:
    def __init__(self, source: str):
        self.source = source
        self.raw_lines = source.splitlines()
        self.lines: list[LogicalLine] = []
        for i, raw in enumerate(self.raw_lines, start=1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            # فاصلة عربية قبل أمر جديد تفصل جملتين في سطر واحد
            parts = [raw]
            for starter in ("اطبع", "ضع", "زد", "نقص", "أضف",
                            "احذف", "رتب", "اعكس"):
                split_parts = []
                for part in parts:
                    idx = part.find("، " + starter + " ")
                    if idx > 0 and part[:idx].count("«") == part[:idx].count("»"):
                        split_parts.append(part[:idx])
                        split_parts.append(part[idx + 2:])
                    else:
                        split_parts.append(part)
                parts = split_parts
            for part in parts:
                tokens = _tokenize_line(i, part)
                if tokens and tokens[0].norm == normalize("ملاحظة"):
                    continue
                if tokens:
                    self.lines.append(LogicalLine(i, raw, tokens))
        self.pos = 0
        self.class_fields: dict[str, list[str]] = {}
        self.out: list[str] = [""] * len(self.raw_lines)

    def current(self) -> LogicalLine | None:
        return self.lines[self.pos] if self.pos < len(self.lines) else None

    def emit(self, line: LogicalLine, indent: int, code: str) -> None:
        prev = self.out[line.number - 1]
        new = "    " * indent + code
        self.out[line.number - 1] = (prev + "; " + code) if prev.strip() else new

    def error(self, line: LogicalLine, message: str) -> ArabicSyntaxError:
        return ArabicSyntaxError(line.number, message, line.raw.strip())

    def convert(self) -> ConversionResult:
        self.parse_block(0, stops=())
        code = "\n".join(self.out) + ("\n" if self.out else "")
        try:
            compile(code, "<arabic-full>", "exec")
        except SyntaxError as exc:
            line = exc.lineno or 1
            src = self.raw_lines[line - 1] if 0 < line <= len(self.raw_lines) else ""
            raise ArabicSyntaxError(
                line, "خطأ في صياغة هذا السطر. راجع الكلمات وترتيبها.", src.strip()
            ) from exc
        return ConversionResult(code)

    def parse_block(self, indent: int, stops: tuple[tuple[str, ...], ...]) -> int:
        """حلّل تعليمات حتى كلمة إيقاف؛ أعد عدد التعليمات."""
        count = 0
        while True:
            line = self.current()
            if line is None:
                return count
            if any(line.head(*stop) for stop in stops):
                return count
            self.parse_statement(indent)
            count += 1

    def expect_end(self, kind: str, opener: LogicalLine) -> None:
        line = self.current()
        if line is None or not line.head("نهاية", kind):
            raise self.error(
                opener,
                f"نسيتَ «نهاية {kind}» لإغلاق هذه الكتلة.",
            )
        rest = [t.text for t in line.tokens[2:]
                if t.text not in (".", "،", "؛", "؟", "!")]
        if rest:
            raise self.error(
                line, "لم أفهم بقية السطر: «" + " ".join(rest) + "».")
        self.emit(line, 0, f"# نهاية {kind}")
        self.pos += 1

    def parse_statement(self, indent: int) -> None:
        line = self.current()
        assert line is not None
        toks = line.tokens

        if line.head("إذا"):
            self.parse_if(indent)
            return
        if line.head("كرر") or line.head("لكل") or line.head("طالما"):
            self.parse_loop(indent)
            return
        if line.head("دالة"):
            self.parse_function(indent)
            return
        if line.head("حاول"):
            self.parse_try(indent)
            return
        if line.head("صنف"):
            self.parse_class(indent)
            return
        if line.head("وإلا") or line.head("نهاية"):
            raise self.error(
                line, "هذا السطر ليس له كتلة مفتوحة قبله. راجع «نهاية» و«وإلا»."
            )

        self.pos += 1
        p = ExprParser(toks, line.raw)
        if p.accept("ضع"):
            p.allow_in = False
            value = p.parse()
            p.expect("في", hint="اكتب: ضع القيمة في اسم المتغير.")
            name = p.expect_name("اسم المتغير")
            if p.accept("من"):
                obj = p.expect_name("اسم البطاقة أو الشيء")
                p.ensure_end()
                self.emit(
                    line,
                    indent,
                    f"({obj}.__setitem__({name!r}, {value}) "
                    f"if isinstance({obj}, dict) "
                    f"else setattr({obj}, {name!r}, {value}))",
                )
            else:
                p.ensure_end()
                self.emit(line, indent, f"{name} = {value}")
        elif p.accept("زد"):
            name = p.expect_name("اسم المتغير")
            p.expect("بمقدار", hint="اكتب: زد العداد بمقدار 1.")
            self.emit(line, indent, f"{name} += {p.parse()}")
            p.ensure_end()
        elif p.accept("نقص"):
            name = p.expect_name("اسم المتغير")
            p.expect("بمقدار", hint="اكتب: نقص العداد بمقدار 1.")
            self.emit(line, indent, f"{name} -= {p.parse()}")
            p.ensure_end()
        elif p.accept("خزّن"):
            tok = p.peek()
            if tok is None or not tok.is_string:
                raise p.error("اكتب المفتاح بين « »: خزّن «النقط» بقيمة 50.")
            p.pos += 1
            p.expect("بقيمة", hint="اكتب: خزّن «النقط» بقيمة 50.")
            value = p.parse()
            p.ensure_end()
            self.emit(
                line, indent,
                "(lambda _c: (_c.execute('CREATE TABLE IF NOT EXISTS rumh (k TEXT PRIMARY KEY, v TEXT)'),"
                f" _c.execute('INSERT OR REPLACE INTO rumh VALUES (?,?)', ({tok.text[1:-1]!r}, str({value}))),"
                " _c.commit())[2])(__import__('sqlite3').connect('rumh.db'))",
            )
        elif p.accept("احفظ"):
            value = p.parse_additive()
            p.expect("في", "ملف", hint="اكتب: احفظ النص في ملف «index.html».")
            tok = p.peek()
            if tok is None or not tok.is_string:
                raise p.error("اكتب اسم الملف بين « ».")
            p.pos += 1
            p.ensure_end()
            self.emit(
                line, indent,
                f"open({tok.text[1:-1]!r}, 'w', encoding='utf-8').write(str({value}))",
            )
        elif p.accept("استعمل", "مكتبة"):
            libs = {"الرياضيات": "math", "العشوائي": "random", "الوقت": "time",
                    "النظام": "os", "الشبكة": "urllib.request",
                    "التشفير": "hashlib", "التاريخ": "datetime",
                    "البيانات": "json", "القاعدة": "sqlite3"}
            name = p.expect_name("اسم المكتبة")
            p.ensure_end()
            module = libs.get(name, name)
            self.emit(line, indent, f"import {module} as {name}")
        elif p.accept("انتظر"):
            secs = p.parse_additive()
            p.accept("ثواني") or p.accept("ثانية")
            p.ensure_end()
            self.emit(line, indent, f"__import__('time').sleep({secs})")
        elif p.accept("اعكس"):
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            self.emit(line, indent, f"{name}.reverse()")
        elif p.accept("أرسل"):
            value = p.parse_additive()
            p.expect("إلى", hint="اكتب: أرسل النص إلى «https://example.com».")
            url = p.parse_additive()
            p.ensure_end()
            self.emit(
                line, indent,
                "__import__('urllib.request', fromlist=['request']).urlopen("
                f"__import__('urllib.request', fromlist=['request']).Request({url}, "
                f"data=str({value}).encode('utf-8')), timeout=10).read()",
            )
        elif p.accept("أضف"):
            value = p.parse_additive()
            p.expect("إلى", hint="اكتب: أضف القيمة إلى القائمة.")
            if p.accept("ملف"):
                tok = p.peek()
                if tok is None or not tok.is_string:
                    raise p.error("اكتب اسم الملف بين « ».")
                p.pos += 1
                p.ensure_end()
                self.emit(
                    line, indent,
                    f"open({tok.text[1:-1]!r}, 'a', encoding='utf-8').write(str({value}))",
                )
            else:
                name = p.expect_name("اسم القائمة")
                p.ensure_end()
                self.emit(line, indent, f"{name}.append({value})")
        elif p.accept("احذف"):
            value = p.parse_additive()
            p.expect("من", hint="اكتب: احذف القيمة من القائمة.")
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            self.emit(line, indent, f"{name}.remove({value})")
        elif p.accept("رتب"):
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            self.emit(line, indent, f"{name}.sort()")
        elif p.accept("اطبع"):
            values = [p.parse()]
            while p.accept("ثم"):
                values.append(p.parse())
            p.ensure_end()
            self.emit(line, indent, f"print({', '.join(values)})")
        elif p.accept("اسأل"):
            numeric = p.accept("عن", "عدد")
            tok = p.peek()
            if tok is None or not tok.is_string:
                raise p.error("اكتب السؤال بين « »: اسأل «ما اسمك؟» وضع الجواب في الاسم.")
            p.pos += 1
            prompt = repr(tok.text[1:-1])
            p.expect("وضع", "الجواب", "في", hint="اكتب: وضع الجواب في اسم المتغير.")
            name = p.expect_name("اسم المتغير")
            p.ensure_end()
            expr = f"int(input({prompt}))" if numeric else f"input({prompt})"
            self.emit(line, indent, f"{name} = {expr}")
        elif p.accept("أرجع"):
            if p.at_end():
                self.emit(line, indent, "return")
            else:
                value = p.parse()
                p.ensure_end()
                self.emit(line, indent, f"return {value}")
        elif p.accept("اخرج"):
            p.accept("من", "الحلقة")
            p.ensure_end()
            self.emit(line, indent, "break")
        elif p.accept("تابع"):
            p.ensure_end()
            self.emit(line, indent, "continue")
        elif p.accept("ناد"):
            name = p.expect_name("اسم الدالة")
            args = []
            if p.accept("عند"):
                args.append(p.parse_additive())
                while p.accept("ثم"):
                    args.append(p.parse_additive())
            p.ensure_end()
            self.emit(line, indent, f"{name}({', '.join(args)})")
        else:
            # نداء دالة مباشر: مربع عند 5
            value = p.parse()
            p.ensure_end()
            self.emit(line, indent, value)

    def parse_if(self, indent: int) -> None:
        line = self.current()
        assert line is not None
        first = True
        while True:
            p = ExprParser(line.tokens, line.raw)
            if first:
                p.expect("إذا")
                keyword = "if"
            elif line.head("وإلا", "إذا"):
                p.expect("وإلا", "إذا")
                keyword = "elif"
            else:
                p.expect("وإلا")
                p.ensure_end()
                self.emit(line, indent, "else:")
                self.pos += 1
                body = self.parse_block(
                    indent + 1, stops=(("نهاية", "الشرط"),)
                )
                if body == 0:
                    self.emit(line, indent, "else: pass")
                break
            cond = p.parse()
            p.accept("إذن")
            p.ensure_end()
            self.emit(line, indent, f"{keyword} {cond}:")
            self.pos += 1
            body = self.parse_block(
                indent + 1,
                stops=(("وإلا",), ("نهاية", "الشرط")),
            )
            if body == 0:
                self.emit(line, indent, f"{keyword} {cond}: pass")
            first = False
            nxt = self.current()
            if nxt is not None and nxt.head("وإلا"):
                line = nxt
                continue
            break
        self.expect_end("الشرط", line)

    def parse_loop(self, indent: int) -> None:
        line = self.current()
        assert line is not None
        p = ExprParser(line.tokens, line.raw)
        if p.accept("كرر"):
            count = p.parse()
            if not (p.accept("مرات") or p.accept("مرة")):
                raise p.error("اكتب: كرر 5 مرات.")
            p.ensure_end()
            header = f"for _ in range(int({count})):"
        elif p.accept("لكل"):
            name = p.expect_name("اسم العنصر")
            if p.accept("من"):
                start = p.parse_additive()
                p.expect("إلى", hint="اكتب: لكل رقم من 1 إلى 5.")
                end = p.parse_additive()
                p.ensure_end()
                header = f"for {name} in range({start}, ({end}) + 1):"
            else:
                p.expect("في", hint="اكتب: لكل عنصر في القائمة، أو لكل رقم من 1 إلى 5.")
                iterable = p.parse()
                p.ensure_end()
                header = f"for {name} in {iterable}:"
        else:
            p.expect("طالما")
            cond = p.parse()
            p.accept("إذن")
            p.ensure_end()
            header = f"while {cond}:"
        self.emit(line, indent, header)
        self.pos += 1
        body = self.parse_block(indent + 1, stops=(("نهاية", "التكرار"),))
        if body == 0:
            self.emit(line, indent, header + " pass")
        self.expect_end("التكرار", line)

    def parse_function(self, indent: int, prefix: str = "", self_param: bool = False) -> None:
        line = self.current()
        assert line is not None
        p = ExprParser(line.tokens, line.raw)
        p.expect("دالة")
        name = p.expect_name("اسم الدالة")
        params: list[str] = ["نفسه"] if self_param else []
        if p.accept("تأخذ"):
            params.append(p.expect_name("اسم الوسيط"))
            while p.accept("ثم"):
                params.append(p.expect_name("اسم الوسيط"))
        p.ensure_end()
        header = f"def {prefix}{name}({', '.join(params)}):"
        self.emit(line, indent, header)
        self.pos += 1
        body = self.parse_block(indent + 1, stops=(("نهاية", "الدالة"),))
        if body == 0:
            self.emit(line, indent, header + " pass")
        self.expect_end("الدالة", line)


    def parse_try(self, indent: int) -> None:
        line = self.current()
        assert line is not None
        self.emit(line, indent, "try:")
        self.pos += 1
        body = self.parse_block(
            indent + 1, stops=(("وإذا",), ("إذا", "وقع"))
        )
        if body == 0:
            self.emit(line, indent, "try: pass")
        nxt = self.current()
        if nxt is None or not (
            nxt.head("وإذا", "وقع", "خطأ") or nxt.head("إذا", "وقع", "خطأ")
        ):
            raise self.error(
                line, "نسيتَ «وإذا وقع خطأ» بعد «حاول»."
            )
        self.emit(nxt, indent, "except Exception:")
        self.pos += 1
        handler = self.parse_block(
            indent + 1, stops=(("نهاية", "المحاولة"),)
        )
        if handler == 0:
            self.emit(nxt, indent, "except Exception: pass")
        self.expect_end("المحاولة", line)

    def parse_class(self, indent: int) -> None:
        line = self.current()
        assert line is not None
        p = ExprParser(line.tokens, line.raw)
        p.expect("صنف")
        name = p.expect_name("اسم الصنف")
        parent = None
        if p.accept("يرث", "من"):
            parent = p.expect_name("اسم الصنف الأب")
        p.ensure_end()
        self.pos += 1
        fields: list[str] = list(self.class_fields.get(parent, [])) if parent else []
        methods: list[str] = []
        while True:
            nxt = self.current()
            if nxt is None:
                raise self.error(line, "نسيتَ «نهاية الصنف» لإغلاق هذه الكتلة.")
            if nxt.head("نهاية", "الصنف"):
                break
            if nxt.head("دالة"):
                dp = ExprParser(nxt.tokens, nxt.raw)
                dp.expect("دالة")
                methods.append(dp.expect_name("اسم الدالة"))
                self.parse_function(indent, prefix=f"_{name}_", self_param=True)
                continue
            if not nxt.head("عنده"):
                raise self.error(
                    nxt, "داخل الصنف اكتب: عنده الاسم ثم النقط."
                )
            fp = ExprParser(nxt.tokens, nxt.raw)
            fp.expect("عنده")
            for _f in [fp.expect_name("اسم المعلومة")]:
                if _f not in fields:
                    fields.append(_f)
            while fp.accept("ثم"):
                _f = fp.expect_name("اسم المعلومة")
                if _f not in fields:
                    fields.append(_f)
            fp.ensure_end()
            self.emit(nxt, indent, "# عنده " + " ثم ".join(fields))
            self.pos += 1
        params = ", ".join(f"{f}=None" for f in fields)
        setters = ", ".join(
            f"setattr(self, {f!r}, {f})" for f in fields
        ) or "None"
        self.emit(
            line,
            indent,
            f"{name} = type({name!r}, ({parent + ', ' if parent else ''}), "
            f"{{'__init__': lambda self{', ' + params if params else ''}: "
            f"([{setters}], None)[1]"
            + "".join(
                f", {m!r}: (lambda self, *a, _f='_{name}_{m}': globals()[_f](self, *a))"
                for m in methods
            )
            + "})",
        )
        self.class_fields[name] = fields
        self.expect_end("الصنف", line)


def convert_full(source: str) -> ConversionResult:
    return FullParser(source).convert()


def run_full(
    source: str, *, timeout: float = 10.0, stdin_text: str | None = None
) -> RunResult:
    result = convert_full(source)
    _tmp_code = tempfile.NamedTemporaryFile(
        "w", suffix=".py", encoding="utf-8", delete=False)
    _tmp_code.write(result.python_code); _tmp_code.close()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", _tmp_code.name],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            input=stdin_text,
            timeout=timeout,
            env=dict(os.environ, PYTHONUTF8="1",
                     PYTHONIOENCODING="utf-8"),
        )
    except subprocess.TimeoutExpired as exc:
        return RunResult(
            stdout=exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
            stderr=exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or ""),
            returncode=124,
            arabic_error=(
                f"توقف البرنامج بعد {timeout} ثوانٍ: ربما تكرار لا ينتهي. "
                "راجع شرط «طالما»."
            ),
            timed_out=True,
        )
    arabic_error = (
        format_arabic_error(source, proc.stderr) if proc.returncode != 0 else None
    )
    return RunResult(proc.stdout, proc.stderr, proc.returncode, arabic_error)


def _force_utf8():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    parser = argparse.ArgumentParser(description="الصياغة العربية الكاملة (نموذج أولي)")
    parser.add_argument("input", help="ملف الكود العربي، أو - للإدخال")
    parser.add_argument("--show-python", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args(argv)
    source = (
        sys.stdin.read()
        if args.input == "-"
        else open(args.input, encoding="utf-8").read()
    )
    try:
        result = convert_full(source)
    except ArabicSyntaxError as exc:
        print(f"خطأ في السطر {exc.line}: {exc.message}", file=sys.stderr)
        if exc.source_line:
            print(f"  {exc.source_line}", file=sys.stderr)
        return 1
    if args.show_python or not args.run:
        print(result.python_code, end="")
    if args.run:
        run = run_full(source, timeout=args.timeout)
        print(run.stdout, end="")
        if run.arabic_error:
            print(run.arabic_error, file=sys.stderr)
        return run.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
