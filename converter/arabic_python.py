"""محوّل Python بالعربية — نموذج أولي (v0).

يحوّل كوداً مكتوباً بكلمات عربية ورموز Python الأصلية إلى كود Python
حقيقي قابل للتشغيل والتصدير، بتحليل الرموز (tokens) لا بالاستبدال
النصي: النصوص والتعليقات وأسماء المتغيرات لا تُمسّ.

القرارات المعتمدة (المراحل 1-3، 2026-12-19):
- المعمارية أ: كلمات عربية + رموز Python كما هي.
- طبقة قراءة عربية تعليمية غير قابلة للتنفيذ (explain).
- لا معنى يعتمد على حركة أو شدة؛ صيغة رسمية واحدة لكل مفهوم،
  مع تصحيح ذكي للهمزات والحركات في الكلمات الرسمية فقط.
- الأرقام العربية الأصلية 0123456789 حصراً.
- بلا_عمل بدل فارغ، تسلسل_ثابت بدل صف، تقريب بدل قرب
  (الصيغ القديمة مقبولة مع تنبيه، لا صيغة رسمية).

هذا نموذج أولي للمحرّك فقط: لا محرر ولا واجهة بعد.
"""

from __future__ import annotations

import argparse
import difflib
import io
import re
import os
import subprocess
import tempfile
import sys
import tokenize
from dataclasses import dataclass, field

__version__ = "0.1.0"

# ---------------------------------------------------------------- القاموس

# 28 كلمة مفتاحية صلبة: الصيغة الرسمية -> Python
KEYWORDS: dict[str, str] = {
    "إذا": "if",
    "وإلا": "else",
    "لكل": "for",
    "طالما": "while",
    "اخرج": "break",
    "تابع": "continue",
    "بلا_عمل": "pass",
    "دالة": "def",
    "أرجع": "return",
    "صنف": "class",
    "استورد": "import",
    "من": "from",
    "باسم": "as",
    "مع": "with",
    "احذف": "del",
    "حاول": "try",
    "عند": "except",
    "أخيرا": "finally",
    "ارفع": "raise",
    "صحيح": "True",
    "خطأ": "False",
    "لاشيء": "None",
    "و": "and",
    "أو": "or",
    "ليس": "not",
    "في": "in",
    "هو": "is",
}
# «وإلا إذا» هي الكلمة الثامنة والعشرون، مركّبة من رمزين (elif).

# معاملات مركّبة من كلمتين
COMPOUND: dict[tuple[str, str], tuple[str, str]] = {
    ("وإلا", "إذا"): ("elif", "وإلا إذا"),
    ("ليس", "في"): ("not in", "ليس في"),
    ("هو", "ليس"): ("is not", "هو ليس"),
}

# 20 اسماً مدمجاً: لا تُحجز حجزاً صلباً؛ إن سمّى التلميذ متغيراً بها
# توقّف ترجمتها من موضع التسمية فصاعداً.
BUILTINS: dict[str, str] = {
    "اطبع": "print",
    "أدخل": "input",
    "عدد_صحيح": "int",
    "عشري": "float",
    "نص": "str",
    "منطقي": "bool",
    "نوع": "type",
    "مجال": "range",
    "طول": "len",
    "قائمة": "list",
    "قاموس": "dict",
    "مجموعة": "set",
    "تسلسل_ثابت": "tuple",
    "مجموع": "sum",
    "أكبر": "max",
    "أصغر": "min",
    "مطلق": "abs",
    "تقريب": "round",
    "رتب": "sorted",
    "رقم_العناصر": "enumerate",
}

# صيغ ملغاة في المرحلة الثالثة: مقبولة مع تنبيه تعليمي
DEPRECATED: dict[str, tuple[str, str]] = {
    "فارغ": ("pass", "بلا_عمل"),
    "صف": ("tuple", "تسلسل_ثابت"),
    "قرب": ("round", "تقريب"),
}

# ------------------------------------------------------- التطبيع والتصحيح

_DIACRITICS = re.compile(r"[ً-ٰٟـ]")  # حركات وشدة وتطويل
_HAMZA = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و", "ئ": "ي"})


def normalize(word: str) -> str:
    """صيغة المقارنة: بلا حركات ولا تطويل، والهمزات موحّدة.

    تُستعمل لمطابقة الكلمات الرسمية فقط، لا لتغيير متغيرات التلميذ.
    """
    return _DIACRITICS.sub("", word).translate(_HAMZA)


def _normalized_map(table: dict[str, str]) -> dict[str, tuple[str, str]]:
    """مفتاح مطبّع -> (الصيغة الرسمية، مقابل Python)."""
    return {normalize(k): (k, v) for k, v in table.items()}


_KEYWORDS_N = _normalized_map(KEYWORDS)
_BUILTINS_N = _normalized_map(BUILTINS)
_DEPRECATED_N = {
    normalize(k): (k, v[0], v[1]) for k, v in DEPRECATED.items()
}
_COMPOUND_N = {
    (normalize(a), normalize(b)): v for (a, b), v in COMPOUND.items()
}

_HINDI_DIGITS = re.compile(r"[٠-٩]")
_BIDI_CONTROLS = re.compile(r"[‪-‮⁦-⁩﻿]")
_ARABIC_PUNCT = {"،": ",", "؛": ";"}
_ASSIGN_OPS = {"=", "+=", "-=", "*=", "/=", "//=", "%=", ":="}
# كلمات إن جاء بعدها اسم مدمج فهو اسم جديد لا الدالة المدمجة
_NAMING_PREV = {"لكل", "دالة", "صنف", "باسم", "for", "def", "class", "as"}


class ArabicSyntaxError(Exception):
    """خطأ صياغة برسالة عربية وموضع في الكود العربي الأصلي."""

    def __init__(self, line: int, message: str, source_line: str = ""):
        self.line = line
        self.message = message
        self.source_line = source_line
        super().__init__(f"السطر {line}: {message}")


@dataclass
class Mapping:
    """ربط موضع في الكود العربي بموضعه في كود Python (Source Map)."""

    line: int
    arabic_column: int
    python_column: int
    arabic: str
    python: str


@dataclass
class ConversionResult:
    python_code: str
    source_map: list[Mapping] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- التحويل


def _tokenize(source: str) -> list[tokenize.TokenInfo]:
    try:
        return list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError) as exc:
        line = getattr(exc, "lineno", None) or 1
        lines = source.splitlines()
        raise ArabicSyntaxError(
            line,
            "الكود غير مكتمل أو المسافات البادئة غير متسقة. "
            "راجع الأقواس والمسافات في أول السطر.",
            lines[line - 1] if 0 < line <= len(lines) else "",
        ) from exc


_HINDI_TO_ASCII = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _preprocess_arabic_literals(source: str) -> str:
    """«نص» -> "نص"، و١٢٣٫٥ -> 123.5، و١٬٢٥٠ -> 1250.

    خارج النصوص والتعليقات فقط؛ داخلها لا يُمسّ شيء. ويُجرَّد
    التشكيل والتطويل وتُحوَّل الأرقام العربية الهندية إلى
    0123456789 قبل التحليل اللفظي، فلا يتوقف قبول «إذَا» و«١٢٣»
    على اختلاف محلل Python بين الإصدارات (رجوع Instinct: المحوّل
    90/93 عنده بينما 93/93 محلياً على Python 3.12).
    """
    out = []
    i, n = 0, len(source)
    while i < n:
        c = source[i]
        if c == "#":
            j = source.find("\n", i)
            j = n if j < 0 else j
            out.append(source[i:j]); i = j; continue
        if c in "\"'":
            q = c * 3 if source.startswith(c * 3, i) else c
            j = i + len(q)
            while j < n:
                if source[j] == "\\":
                    j += 2; continue
                if source.startswith(q, j):
                    j += len(q); break
                j += 1
            out.append(source[i:j]); i = j; continue
        if c == "«":
            j = source.find("»", i + 1)
            if j < 0:
                out.append(c); i += 1; continue
            out.append(repr(source[i + 1:j])); i = j + 1; continue
        if c in "٫٬" and out and i + 1 < n \
                and (out[-1][-1].isdigit() or out[-1][-1] in "٠١٢٣٤٥٦٧٨٩") \
                and (source[i + 1].isdigit()
                     or source[i + 1] in "٠١٢٣٤٥٦٧٨٩"):
            out.append("." if c == "٫" else ""); i += 1; continue
        if _DIACRITICS.match(c):
            i += 1; continue  # حركة/شدة/تطويل خارج النص: لا معنى لها
        out.append(c.translate(_HINDI_TO_ASCII)); i += 1
    return "".join(out)


def convert(source: str, *, check_syntax: bool = True) -> ConversionResult:
    """حوّل الكود العربي إلى Python، مع خريطة مواضع وتنبيهات تصحيح."""
    source = _preprocess_arabic_literals(source)
    tokens = _tokenize(source)
    lines = source.splitlines(keepends=True)
    if not lines:
        lines = [""]
    # تعديلات كل سطر: (بداية، نهاية، نص جديد، أصل)
    edits: dict[int, list[tuple[int, int, str, str]]] = {}
    warnings: list[str] = []
    shadowed: set[str] = set()  # أسماء مدمجة صارت متغيرات التلميذ

    def add_edit(tok: tokenize.TokenInfo, end_col: int, new: str, orig: str):
        edits.setdefault(tok.start[0], []).append(
            (tok.start[1], end_col, new, orig)
        )

    def significant(idx: int, step: int) -> tokenize.TokenInfo | None:
        j = idx + step
        while 0 <= j < len(tokens):
            t = tokens[j]
            if t.type not in (
                tokenize.NL,
                tokenize.COMMENT,
                tokenize.INDENT,
                tokenize.DEDENT,
                tokenize.NEWLINE,
            ):
                return t
            j += step
        return None

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok.type == tokenize.STRING and re.match(
                r"(?i)[f][r]?['\"]", tok.string):
            # Python قبل 3.12: f-string رمز STRING واحد؛
            # نترجم التعبيرات داخل {} فقط ونبقي النص الحرفي
            def _tr_expr(m):
                inner = m.group(1)
                inner = inner.replace("،", ",").replace("؛", ";")
                def _w(wm):
                    w = wm.group(0)
                    n = normalize(w)
                    if n in _KEYWORDS_N:
                        return _KEYWORDS_N[n][1]
                    if n in _BUILTINS_N:
                        return _BUILTINS_N[n][1]
                    return w.translate(str.maketrans(
                        "٠١٢٣٤٥٦٧٨٩", "0123456789"))
                inner = re.sub(r"[^\s(){}\[\],:;=+\-*/%<>!&|^~.]+",
                               _w, inner)
                return "{" + inner + "}"
            new_text = re.sub(r"\{([^{}]*)\}", _tr_expr, tok.string)
            if new_text != tok.string:
                add_edit(tok, tok.end[1], new_text, tok.string)
            continue
        if tok.type in (tokenize.STRING, tokenize.COMMENT) or (
            hasattr(tokenize, "FSTRING_MIDDLE")
            and tok.type == tokenize.FSTRING_MIDDLE
        ):
            continue  # النصوص والتعليقات لا تُمسّ أبداً

        if _BIDI_CONTROLS.search(tok.string):
            raise ArabicSyntaxError(
                tok.start[0],
                "يوجد محرف اتجاه خفي في الكود. احذفه واكتب السطر من جديد.",
                lines[tok.start[0] - 1].rstrip("\n"),
            )
        if tok.string in _ARABIC_PUNCT:
            # Python 3.10: الفاصلة العربية المنفردة ERRORTOKEN
            add_edit(tok, tok.end[1], _ARABIC_PUNCT[tok.string],
                     tok.string)
            continue
        if tok.type != tokenize.NAME:
            continue
        if _HINDI_DIGITS.search(tok.string):
            add_edit(tok, tok.end[1],
                     tok.string.translate(str.maketrans(
                         "٠١٢٣٤٥٦٧٨٩", "0123456789")),
                     tok.string)
            continue

        # الفاصلة والفاصلة المنقوطة العربية تلتصق بالاسم السابق أحياناً
        word = tok.string
        punct = ""
        while word and word[-1] in _ARABIC_PUNCT:
            punct = _ARABIC_PUNCT[word[-1]] + punct
            word = word[:-1]
        if not word:  # رمز ترقيم عربي وحده: ، أو ؛
            add_edit(tok, tok.end[1], punct, tok.string)
            continue

        prev = significant(i - 1, -1)
        if prev is not None and prev.type == tokenize.OP and prev.string == ".":
            if punct:  # خاصية متبوعة بفاصلة عربية: ترجم الفاصلة فقط
                add_edit(
                    tok, tok.end[1], word + punct, tok.string
                )
            continue  # أسماء الخصائص والطرق تبقى كما هي

        norm = normalize(word)

        if norm == "الا":  # إلا وحدها ليست كلمة رسمية
            raise ArabicSyntaxError(
                tok.start[0],
                "«إلا» وحدها لا تكفي. اكتب «وإلا» للفرع الأخير، "
                "أو «وإلا إذا» لشرط جديد.",
                lines[tok.start[0] - 1].rstrip("\n"),
            )

        # معاملات مركّبة: وإلا إذا / ليس في / هو ليس
        nxt = significant(i - 1, +1)
        if (
            nxt is not None
            and nxt.type == tokenize.NAME
            and nxt.start[0] == tok.start[0]
            and not punct
        ):
            pair = (norm, normalize(nxt.string.rstrip("،؛")))
            if pair in _COMPOUND_N and not any(
                c in nxt.string for c in _ARABIC_PUNCT
            ):
                py, official = _COMPOUND_N[pair]
                add_edit(tok, nxt.end[1], py, f"{word} {nxt.string}")
                if f"{word} {nxt.string}" != official:
                    warnings.append(
                        f"السطر {tok.start[0]}: صحّحنا "
                        f"«{word} {nxt.string}» إلى «{official}»."
                    )
                i = tokens.index(nxt) + 1
                continue

        if norm in _KEYWORDS_N:
            official, py = _KEYWORDS_N[norm]
            add_edit(tok, tok.end[1], py + punct, tok.string)
            if word != official:
                warnings.append(
                    f"السطر {tok.start[0]}: صحّحنا «{word}» إلى «{official}»."
                )
            continue

        if norm in _DEPRECATED_N:
            official_old, py, official_new = _DEPRECATED_N[norm]
            add_edit(tok, tok.end[1], py + punct, tok.string)
            warnings.append(
                f"السطر {tok.start[0]}: «{official_old}» صيغة قديمة؛ "
                f"الصيغة الرسمية الآن «{official_new}»."
            )
            continue

        if norm in _BUILTINS_N:
            official, py = _BUILTINS_N[norm]
            # هدف إسناد في أول تعليمة فقط، لا وسيطاً مسمّى داخل استدعاء
            raw_prev = tokens[i - 2] if i >= 2 else None
            stmt_start = raw_prev is None or raw_prev.type in (
                tokenize.NEWLINE,
                tokenize.INDENT,
                tokenize.DEDENT,
                tokenize.NL,
            ) or (
                raw_prev.type == tokenize.OP
                and raw_prev.string in {";", ":"}
            )
            naming = (
                prev is not None
                and prev.type == tokenize.NAME
                and normalize(prev.string) in _NAMING_PREV
            )
            is_target = (
                stmt_start
                and nxt is not None
                and nxt.type == tokenize.OP
                and nxt.string in _ASSIGN_OPS
            ) or naming
            if is_target:
                # اسم طريقة داخل صنف يبقى كما هو، لكنه لا يحجب
                # الدالة المدمجة خارج الصنف
                indented_def = (
                    naming
                    and normalize(prev.string)
                    in {"دالة", "صنف", "def", "class"}
                    and prev.start[1] > 0
                )
                if not indented_def:
                    shadowed.add(norm)
                if punct:
                    add_edit(tok, tok.end[1], word + punct, tok.string)
                continue
            if norm in shadowed:
                if punct:
                    add_edit(tok, tok.end[1], word + punct, tok.string)
                continue
            add_edit(tok, tok.end[1], py + punct, tok.string)
            if word != official:
                warnings.append(
                    f"السطر {tok.start[0]}: صحّحنا «{word}» إلى «{official}»."
                )
            continue

        if punct:  # اسم متغير عادي متبوع بفاصلة عربية
            add_edit(tok, tok.end[1], word + punct, tok.string)

    # تطبيق التعديلات سطراً سطراً وبناء خريطة المواضع
    out_lines = list(lines)
    source_map: list[Mapping] = []
    for lineno, line_edits in edits.items():
        line_edits.sort(key=lambda e: e[0])
        text = out_lines[lineno - 1]
        shift = 0
        for start, end, new, orig in line_edits:
            source_map.append(
                Mapping(lineno, start, start + shift, orig, new)
            )
            shift += len(new) - (end - start)
        for start, end, new, _orig in reversed(line_edits):
            text = text[:start] + new + text[end:]
        out_lines[lineno - 1] = text

    python_code = "".join(out_lines)
    if check_syntax:
        try:
            compile(python_code, "<arabic-python>", "exec")
        except SyntaxError as exc:
            line = exc.lineno or 1
            src_lines = source.splitlines()
            raise ArabicSyntaxError(
                line,
                "خطأ في صياغة الكود. راجع هذا السطر: الأقواس، "
                "النقطتين «:» في آخر سطر الشرط أو الحلقة أو الدالة، "
                "والمسافات البادئة.",
                src_lines[line - 1] if 0 < line <= len(src_lines) else "",
            ) from exc
    source_map.sort(key=lambda m: (m.line, m.arabic_column))
    return ConversionResult(python_code, source_map, warnings)


# --------------------------------------------------------- طبقة القراءة

_READING_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^وإلا إذا (.+):$"), "وإلا، إذا تحقق الشرط ({0}) نفّذ ما تحتها."),
    (re.compile(r"^إذا (.+):$"), "إذا تحقق الشرط ({0}) نفّذ الأسطر المزاحة تحتها."),
    (re.compile(r"^وإلا:$"), "وإلا (في الحالات الباقية) نفّذ ما تحتها."),
    (re.compile(r"^لكل (.+?) في (.+):$"), "كرّر: خذ كل عنصر من ({1}) وضعه في «{0}» ثم نفّذ ما تحتها."),
    (re.compile(r"^طالما (.+):$"), "طالما الشرط ({0}) صحيح، كرّر تنفيذ ما تحتها."),
    (re.compile(r"^دالة (\w+)\((.*)\):$"), "عرّف دالة اسمها «{0}» تستقبل ({1})."),
    (re.compile(r"^أرجع (.+)$"), "أعد قيمة ({0}) إلى من استدعى الدالة."),
    (re.compile(r"^اطبع\((.*)\)$"), "اعرض على الشاشة: {0}."),
    (re.compile(r"^حاول:$"), "حاول تنفيذ ما تحتها، وإن وقع خطأ انتقل إلى «عند»."),
    (re.compile(r"^عند (.+):$"), "عند وقوع خطأ من نوع ({0}) نفّذ ما تحتها."),
    (re.compile(r"^أخيرا:$"), "وفي الأخير، مهما حدث، نفّذ ما تحتها."),
    (re.compile(r"^اخرج$"), "اخرج من الحلقة فوراً."),
    (re.compile(r"^تابع$"), "تخطَّ هذه الدورة وانتقل إلى العنصر الموالي."),
    (re.compile(r"^بلا_عمل$"), "لا تفعل شيئاً هنا (مكان محجوز مؤقتاً)."),
    (re.compile(r"^استورد (.+)$"), "استورد مكتبة ({0}) لتستعمل أدواتها."),
    (
        re.compile(r"^([\w\u0600-\u06FF]+) = (.+)$"),
        "خزّن قيمة ({1}) في المتغير «{0}». علامة = هنا تخزين، لا مقارنة.",
    ),
]


def explain(source: str) -> list[str]:
    """طبقة قراءة عربية تعليمية: شرح سطر بسطر، غير قابلة للتنفيذ."""
    reading: list[str] = []
    for raw in source.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = "  " * ((len(raw) - len(raw.lstrip())) // 4)
        for pattern, template in _READING_RULES:
            m = pattern.match(stripped)
            if m:
                reading.append(indent + template.format(*m.groups()))
                break
        else:
            reading.append(f"{indent}نفّذ: {stripped}")
    return reading


# ------------------------------------------- أخطاء وقت التشغيل بالعربية

_TYPE_AR = {
    "int": "عدد صحيح",
    "float": "عدد عشري",
    "str": "نص",
    "bool": "قيمة منطقية",
    "list": "قائمة",
    "dict": "قاموس",
    "set": "مجموعة",
    "tuple": "تسلسل ثابت",
    "NoneType": "لاشيء",
}
_BUILTIN_BY_PYTHON = {v: k for k, v in BUILTINS.items()}


def explain_runtime_error(exc_type: str, message: str) -> str:
    """اشرح خطأ Python الشائع بعربية بسيطة مع تلميح إصلاح."""
    msg = message.strip()
    if exc_type == "ZeroDivisionError":
        return (
            "لا يمكن القسمة على صفر. تأكد أن المقسوم عليه "
            "ليس صفراً قبل القسمة، مثلاً بشرط «إذا»."
        )
    if exc_type == "NameError":
        m = re.search(r"name '([^']+)' is not defined", msg)
        name = m.group(1) if m else "؟"
        hint = ""
        if name in _BUILTIN_BY_PYTHON:
            hint = f" هل قصدت «{_BUILTIN_BY_PYTHON[name]}»؟"
        else:
            close = difflib.get_close_matches(
                name, list(KEYWORDS) + list(BUILTINS), n=1, cutoff=0.6
            )
            if close:
                hint = f" هل قصدت «{close[0]}»؟"
        return (
            f"الاسم «{name}» غير معرّف: إما لم تعطه أي قيمة قبل "
            f"هذا السطر، أو أخطأت في كتابته.{hint}"
        )
    if exc_type == "ValueError":
        m = re.search(r"invalid literal for int\(\)[^:]*: (.+)", msg)
        if m:
            return (
                f"القيمة {m.group(1)} لا تتحول إلى عدد صحيح. "
                "«عدد_صحيح» يقبل أرقاماً فقط مثل \"42\"، بلا حروف."
            )
        m = re.search(r"could not convert string to float: (.+)", msg)
        if m:
            return (
                f"القيمة {m.group(1)} لا تتحول إلى عدد عشري. "
                "راجع النص الذي أعطيته لـ«عشري»."
            )
        return f"القيمة لا تصلح لهذه العملية: {msg}"
    if exc_type == "TypeError":
        m = re.search(
            r"unsupported operand type\(s\) for (\S+): '(\w+)' and '(\w+)'",
            msg,
        )
        if m:
            op, a, b = m.groups()
            return (
                f"لا يمكن استعمال «{op}» بين {_TYPE_AR.get(a, a)} و"
                f"{_TYPE_AR.get(b, b)}. حوّل إحداهما أولاً، مثلاً "
                "بـ«نص(...)» أو «عدد_صحيح(...)»."
            )
        m = re.search(r"can only concatenate str \(not \"(\w+)\"\) to str", msg)
        if m:
            return (
                "تحاول وصل نص بقيمة ليست نصاً بـ«+». حوّل القيمة "
                "إلى نص بـ«نص(...)» أو استعمل نصاً منسقاً f\"...\"."
            )
        m = re.search(r"'(\w+)' object is not callable", msg)
        if m:
            return (
                f"هذه القيمة {_TYPE_AR.get(m.group(1), m.group(1))}، "
                "ليست دالة، فلا يمكن نداؤها بالأقواس (). هل سمّيتَ "
                "متغيراً بنفس اسم دالة؟"
            )
        m = re.search(r"missing \d+ required positional argument: '([^']+)'", msg)
        if m:
            return f"نسيتَ إعطاء قيمة للوسيط «{m.group(1)}» عند نداء الدالة."
        m = re.search(r"takes (\d+) positional arguments? but (\d+) were given", msg)
        if m:
            return (
                f"الدالة تستقبل {m.group(1)} وسائط، وأنت أعطيتها "
                f"{m.group(2)}. راجع عدد القيم بين القوسين."
            )
        m = re.search(r"object of type '(\w+)' has no len\(\)", msg)
        if m:
            return (
                f"«طول» يعمل على النصوص والقوائم والقواميس فقط، "
                f"لا على {_TYPE_AR.get(m.group(1), m.group(1))}."
            )
        return f"خلطتَ بين أنواع لا تتوافق: {msg}"
    if exc_type == "IndexError":
        return (
            "طلبت عنصراً برقم خارج حدود القائمة أو النص. أول عنصر "
            "رقمه 0، وآخر عنصر رقمه «طول القائمة ناقص 1»."
        )
    if exc_type == "KeyError":
        return (
            f"المفتاح {msg} غير موجود في القاموس. تأكد من كتابته، "
            "أو تحقق قبل بـ«في»."
        )
    if exc_type == "AttributeError":
        m = re.search(r"'(\w+)' object has no attribute '([^']+)'", msg)
        if m:
            return (
                f"هذا {_TYPE_AR.get(m.group(1), m.group(1))} ليس له "
                f"خاصية أو طريقة اسمها «{m.group(2)}». راجع الإملاء."
            )
        return f"خاصية غير موجودة: {msg}"
    if exc_type == "ModuleNotFoundError":
        m = re.search(r"No module named '([^']+)'", msg)
        name = m.group(1) if m else msg
        return f"المكتبة «{name}» غير موجودة. راجع اسمها في سطر «استورد»."
    if exc_type == "ImportError":
        return f"لم نستطع استيراد هذا الاسم من المكتبة: {msg}"
    if exc_type == "FileNotFoundError":
        return "الملف الذي طلبته غير موجود في هذا المكان. راجع الاسم والمسار."
    if exc_type == "EOFError":
        return "البرنامج طلب إدخالاً بـ«أدخل» ولم تصله أي قيمة."
    if exc_type == "RecursionError":
        return (
            "الدالة تنادي نفسها بلا توقف. تحتاج إلى شرط توقف "
            "يصله البرنامج فعلاً."
        )
    if exc_type == "KeyboardInterrupt":
        return "توقف البرنامج يدوياً."
    return f"وقع خطأ من نوع {exc_type}: {msg}"


@dataclass
class RunResult:
    stdout: str
    stderr: str
    returncode: int
    arabic_error: str | None = None
    timed_out: bool = False


def _parse_traceback(stderr: str) -> tuple[int | None, str, str] | None:
    """استخرج (رقم السطر، نوع الخطأ، رسالته) من تتبع Python."""
    if "Traceback (most recent call last):" not in stderr:
        return None
    lines = [ln.rstrip() for ln in stderr.splitlines() if ln.strip()]
    if not lines:
        return None
    m = re.match(r"([\w.]+)(?:: (.*))?$", lines[-1])
    if not m:
        return None
    exc_type = m.group(1).rsplit(".", 1)[-1]
    message = m.group(2) or ""
    line_no = None
    for ln in lines:
        fm = re.search(r'File "[^"]+", line (\d+)', ln)
        if fm:
            line_no = int(fm.group(1))
    return line_no, exc_type, message


def format_arabic_error(
    source: str, stderr: str
) -> str | None:
    """حوّل تتبع خطأ Python إلى رسالة عربية بسطر الكود الأصلي."""
    parsed = _parse_traceback(stderr)
    if parsed is None:
        return None
    line_no, exc_type, message = parsed
    explanation = explain_runtime_error(exc_type, message)
    parts = []
    if line_no:
        src_lines = source.splitlines()
        parts.append(f"خطأ في السطر {line_no}: {explanation}")
        if 0 < line_no <= len(src_lines):
            parts.append(f"  {src_lines[line_no - 1].strip()}")
    else:
        parts.append(f"خطأ: {explanation}")
    parts.append(f"رسالة Python الأصلية: {exc_type}: {message}")
    return "\n".join(parts)


def run_source(
    source: str,
    *,
    timeout: float = 10.0,
    stdin_text: str | None = None,
) -> RunResult:
    """حوّل وشغّل الكود العربي، واشرح أي خطأ بالعربية."""
    result = convert(source)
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
                f"توقف البرنامج بعد {timeout} ثوانٍ: ربما حلقة لا تنتهي. "
                "راجع شرط «طالما»."
            ),
            timed_out=True,
        )
    arabic_error = (
        format_arabic_error(source, proc.stderr)
        if proc.returncode != 0
        else None
    )
    return RunResult(proc.stdout, proc.stderr, proc.returncode, arabic_error)


# ------------------------------------------------------------------- CLI


def _force_utf8():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    parser = argparse.ArgumentParser(
        description="محوّل Python بالعربية (نموذج أولي)"
    )
    parser.add_argument("input", help="ملف الكود العربي، أو - للقراءة من الإدخال")
    parser.add_argument("-o", "--output", help="اكتب كود Python في هذا الملف")
    parser.add_argument(
        "--show-python", action="store_true", help="اعرض كود Python الناتج"
    )
    parser.add_argument(
        "--explain", action="store_true", help="اعرض طبقة القراءة العربية"
    )
    parser.add_argument("--run", action="store_true", help="شغّل البرنامج")
    parser.add_argument(
        "--traceback",
        action="store_true",
        help="اعرض تتبع خطأ Python الكامل مع الشرح العربي",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="أقصى مدة تشغيل بالثواني عند --run (الافتراضي 10)",
    )
    args = parser.parse_args(argv)

    if args.input == "-":
        source = sys.stdin.read()
    else:
        with open(args.input, encoding="utf-8") as fh:
            source = fh.read()

    try:
        result = convert(source)
    except ArabicSyntaxError as exc:
        print(f"خطأ في السطر {exc.line}: {exc.message}", file=sys.stderr)
        if exc.source_line:
            print(f"  {exc.source_line}", file=sys.stderr)
        return 1

    for warning in result.warnings:
        print(f"تنبيه: {warning}", file=sys.stderr)

    if args.explain:
        print("\n".join(explain(source)))
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(result.python_code)
    if args.show_python or not (args.output or args.run or args.explain):
        print(result.python_code, end="" if result.python_code.endswith("\n") else "\n")
    if args.run:
        _tmp_code = tempfile.NamedTemporaryFile(
            "w", suffix=".py", encoding="utf-8", delete=False)
        _tmp_code.write(result.python_code); _tmp_code.close()
        try:
            proc = subprocess.run(
                [sys.executable, "-I", _tmp_code.name],
                stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
                timeout=args.timeout,
                env=dict(os.environ, PYTHONUTF8="1",
                         PYTHONIOENCODING="utf-8"),
            )
        except subprocess.TimeoutExpired:
            print(
                f"توقف البرنامج بعد {args.timeout} ثوانٍ: "
                "ربما حلقة لا تنتهي. راجع شرط «طالما».",
                file=sys.stderr,
            )
            return 124
        if proc.returncode != 0:
            arabic_error = format_arabic_error(source, proc.stderr)
            if arabic_error:
                prefix = proc.stderr.split(
                    "Traceback (most recent call last):"
                )[0]
                if prefix.strip():
                    print(prefix, end="", file=sys.stderr)
                print(arabic_error, file=sys.stderr)
                if args.traceback:
                    print(proc.stderr, end="", file=sys.stderr)
            else:
                print(proc.stderr, end="", file=sys.stderr)
        elif proc.stderr:
            print(proc.stderr, end="", file=sys.stderr)
        return proc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
