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
import hashlib
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

__version__ = "2.12.8"
COLORS = {"أسود":30,"أحمر":31,"أخضر":32,"أصفر":33,"أزرق":34,"بنفسجي":35,"سماوي":36,"أبيض":37,"رمادي":90,"وردي":95,"برتقالي":33,"بني":33}
COLOR_FORMS = {"بالأسود":"أسود","بالأحمر":"أحمر","بالأخضر":"أخضر","بالأصفر":"أصفر","بالأزرق":"أزرق","بالبنفسجي":"بنفسجي","بالسماوي":"سماوي","بالأبيض":"أبيض","بالرمادي":"رمادي","بالوردي":"وردي","بالبرتقالي":"برتقالي","بالبني":"بني"}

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


def _base_normalize(word: str) -> str:
    return _DIACRITICS.sub("", word).translate(_HAMZA)


# العربية لغة متغيرة: نفس الجملة تُكتب بطرق كثيرة والمستعمل يختار
# أسهلها. كل مرادف (مصدر/صيغة أخرى/دارجة خفيفة) يُوحَّد داخلياً
# إلى الصيغة الرسمية، والنص الأصلي يبقى كما كتبه المستعمل.
SYNONYMS = {
    _base_normalize(k): _base_normalize(v) for k, v in {
        "استدعاء": "استدعِ", "طباعة": "اطبع", "جعل": "اجعل",
        "وضع": "ضع", "إن": "إذا", "كل": "لكل", "إرجاع": "أرجع",
        "حفظ": "احفظ", "إرسال": "أرسل", "استخراج": "استخرج",
        "قراءة": "اقرأ", "كتابة": "اكتب", "زيادة": "زد",
        "حذف": "احذف", "إنشاء": "أنشئ", "جلب": "اجلب",
        "إضافة": "أضف", "ترتيب": "رتب", "عكس": "اعكس",
        "انتظار": "انتظر", "تكرار": "كرر", "تحويل": "حوّل",
        "تقسيم": "قسّم", "استبدال": "استبدل", "تخزين": "خزّن",
        "نقصان": "نقص", "خروج": "اخرج", "متابعة": "تابع",
        "أود": "أريد", "يوجد": "وجد", "توجد": "وجد",
        "طبع": "اطبع",
        "زاد": "زد",
        "كتب": "اكتب",
        "قرأ": "اقرأ",
        "أنشأ": "أنشئ",
        "أضاف": "أضف",
        "رتّب": "رتب",
        "رجع": "أرجع",
        "خرج": "اخرج",
        "سأل": "اسأل",
        "خزّنَ": "خزّن",
        "استوردَ": "استورد",
        "حسب": "احسب",
        "يطبع": "اطبع",
        "يضع": "ضع",
        "يجعل": "اجعل",
        "يرسل": "أرسل",
        "يحفظ": "احفظ",
        "يحذف": "احذف",
        "يزيد": "زد",
        "ينقص": "نقص",
        "يكتب": "اكتب",
        "يقرأ": "اقرأ",
        "يستخرج": "استخرج",
        "ينشئ": "أنشئ",
        "يجلب": "اجلب",
        "يضيف": "أضف",
        "يرتب": "رتب",
        "يعكس": "اعكس",
        "ينتظر": "انتظر",
        "يكرر": "كرر",
        "يرجع": "أرجع",
        "يخرج": "اخرج",
        "يتابع": "تابع",
        "يستدعي": "استدعِ",
        "ينادي": "ناد",
        "يسأل": "اسأل",
        "يخزن": "خزّن",
        "يستورد": "استورد",
        "يستعمل": "استعمل",
        "يحسب": "احسب",
        "يحوّل": "حوّل",
        "يقسّم": "قسّم",
        "يستبدل": "استبدل",
        "يجمع": "اجمع",
        "يحلّل": "حلّل",
        "لو": "إذا",
        "الذي": "حيث",
        "التي": "حيث",
        "نطبع": "اطبع",
        "نضع": "ضع",
        "نجعل": "اجعل",
        "نرسل": "أرسل",
        "نحفظ": "احفظ",
        "نحذف": "احذف",
        "نزيد": "زد",
        "نكتب": "اكتب",
        "نقرأ": "اقرأ",
        "نستخرج": "استخرج",
        "ننشئ": "أنشئ",
        "نجلب": "اجلب",
        "نضيف": "أضف",
        "نرتب": "رتب",
        "نعكس": "اعكس",
        "ننتظر": "انتظر",
        "نكرر": "كرر",
        "نرجع": "أرجع",
        "نخرج": "اخرج",
        "نتابع": "تابع",
        "نستدعي": "استدعِ",
        "ننادي": "ناد",
        "نسأل": "اسأل",
        "نخزن": "خزّن",
        "نستورد": "استورد",
        "نستعمل": "استعمل",
        "نحسب": "احسب",
    }.items()
}


def normalize(word: str) -> str:
    """صيغة مقارنة الكلمات الرسمية: بلا حركات، والهمزات موحّدة،
    والمرادفات موحّدة إلى صيغتها الرسمية."""
    base = _base_normalize(word)
    if "_" in base:
        return "_".join(
            SYNONYMS.get(_base_normalize(p), p)
            for p in word.split("_"))
    return SYNONYMS.get(base, base)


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
    "المقابس_الحية", "الربط", "الواجهة", "الصورة", "الصوت",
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
    ("حساب ضريبة المبلغ بنسبة", 2),
    ("حساب الخصم من السعر بنسبة", 2),
    ("تنسيق المبلغ بالعملة", 2),
    ("حساب معدل النقط", 1),
    ("تقدير المعدل", 1),
    ("فحص نجاح المعدل", 1),
    ("إزالة التشكيل من النص", 1),
    ("عدّ كلمات الجملة", 1),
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
    ("حساب متوسط الأعداد", 1),
    ("حساب وسيط الأعداد", 1),
    ("حساب انحراف الأعداد", 1),
    ("حساب ارتباط القائمتين", 2),
    ("حساب انحدار القائمتين", 2),
    ("حساب تنبؤ الانحدار", 2),
    ("قراءة جدول من نص", 1),
    ("قراءة جدول من ملف", 1),
    ("تحويل النص إلى عدد", 1),
    ("استخراج عمود من الجدول", 2),
    ("استخراج عمود عددي من الجدول", 2),
    ("حساب مجموع عمود في الجدول", 2),
    ("تصفية الجدول حسب العمود", 3),
    ("تجميع الجدول حسب العمود", 2),
    ("ترتيب الجدول حسب العمود", 2),
    ("تحقق من البريد", 1),
    ("تحقق من الرابط", 1),
    ("تحقق من الهاتف المغربي", 1),
    ("تحقق من الرقم", 1),
    ("تنظيف النص", 1),
    ("تجميع النقاط في مجموعات", 2),
    ("تصنيف أقرب جار", 2),
    ("تصنيف بأقرب الجيران", 3),
    ("إنشاء شبكة عصبية", 0),
    ("تدريب الشبكة على الأمثلة", 3),
    ("تنبؤ الشبكة بالمدخل", 2),
    ("تصنيف الشبكة للمدخل", 2),
    ("تدريب المدرك على الأمثلة", 2),
    ("تنبؤ المدرك بالمدخل", 2),
    ("إنشاء رسم أعمدة", 3),
    ("إنشاء رسم خط", 3),
    ("إنشاء قاعدة تلغرام", 1),
    ("استخراج رد تلغرام", 1),
    ("حساب مؤشر كتلة الجسم", 2),
    ("تصنيف مؤشر كتلة الجسم", 1),
    ("حساب حاجة الجسم اليومية من الماء", 1),
    ("حساب أقصى نبض للقلب", 1),
    ("حساب منطقة نبض القلب المستهدفة", 1),
    ("حساب مجموع بند الفاتورة", 2),
    ("حساب المجموع الفرعي للفاتورة", 1),
    ("حساب مبلغ ضريبة الفاتورة", 2),
    ("حساب مبلغ خصم الفاتورة", 2),
    ("حساب مجموع الفاتورة الكلي", 3),
    ("إنشاء ملخص الفاتورة", 3),
    ("حساب المسافة بين نقطتين", 4),
    ("حساب نقطة المنتصف بين نقطتين", 4),
    ("تحديد الاتجاه التقريبي بين نقطتين", 4),
    ("تحويل الدرجات إلى راديان", 1),
    ("تحويل الراديان إلى درجات", 1),
    ("حساب مساحة المستطيل", 2),
    ("حساب محيط المستطيل", 2),
    ("حساب مساحة المثلث", 2),
    ("حساب مساحة الدائرة", 1),
    ("حساب محيط الدائرة", 1),
    ("حساب حجم المكعب", 1),
    ("إضافة أشهر إلى التاريخ", 2),
    ("تقريب المبلغ إلى منزلتين", 1),
    ("تقسيم المبلغ إلى حصص", 2),
    ("حساب كلفة الرحلة", 2),
    ("حساب كلفة الوقود", 3),
    ("حساب وقت الوصول", 2),
    ("تحويل الكيلومترات إلى أميال", 1),
    ("حساب نقاط الفوز", 2),
    ("حساب فارق الأهداف", 2),
    ("حساب سرعة الجري", 2),
    ("تصنيف نتيجة المباراة", 2),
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
                tok.line, f"«{tok.text}» لا يصلح اسمَ وسيط بعد «تأخذ».")
        params.append(normalize(name) if "_" in name else name)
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
    _joined = "_".join(_strip_tanwin(t.text) for t in phrase_tokens)
    name = normalize(_joined) if "_" in _joined else _joined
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
                len(params), True, None)
    return (tuple(t.norm for t in phrase_tokens),
            tuple(False for _ in phrase_tokens), name, len(params), False,
            None)


_STDLIB_PATTERN_OBJS = [
    (tuple(normalize(w) for w in phrase.split()),
     tuple(False for _ in phrase.split()),
     "_".join(SYNONYMS.get(_base_normalize(w), w) for w in phrase.split()), count, False, None)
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
    def __init__(self, value, line=1, raw=""):
        self.value = value
        self.line = line
        self.raw = raw


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class DebugQuit(Exception):
    """يرفعها خطّاف المصحّح (debug_hook) لإيقاف البرنامج من نقطة
    توقف بأمر «اخرج»؛ تمرّ عبر التنفيذ بلا تحويل إلى خطأ رُمح."""


# ---------------------------------------------------------------- الرموز
def _unescape(text):
    """رموز خاصة في النصوص: سطر جديد وجدولة وشرطة مائلة."""
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append({"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "«": "«", "»": "»", '"': '"'}.get(nxt, nxt))
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


_TEMPLATE_RE = re.compile(r"(?<!\{)\{([^\s{}0-9][^{}]*?)\}(?!\})")


def _template_parts(value):
    """قالب {الاسم} داخل نص: أجزاء نصية وأسماء متغيرات، أو None
    إن لم يوجد قالب صالح. {{ و}} قوسان حرفيان عند وجود قالب؛
    {} و{1} يبقيان حرفيين (نصوص «نسّق»)."""
    def _valid(name):
        words = name.strip().split()
        if not words or any(not w or w[0].isdigit() for w in words):
            return False
        if len(words) == 1:
            return True
        # إضافة: عمر التلميذ، اسم أخ التلميذة — أولها نكرة وآخرها معرّف
        return (not words[0].startswith("ال")
                and (words[-1].startswith("ال") or words[-1] == "نفسه")
                and all(not w.startswith("ال") for w in words[:-1]))
    if not any(_valid(m.group(1)) for m in _TEMPLATE_RE.finditer(value)):
        return None
    parts, buf, i = [], [], 0
    while i < len(value):
        if value.startswith("{{", i):
            buf.append("{"); i += 2; continue
        if value.startswith("}}", i):
            buf.append("}"); i += 2; continue
        m = _TEMPLATE_RE.match(value, i)
        if m and _valid(m.group(1)):
            if buf:
                parts.append("".join(buf)); buf = []
            parts.append(("var", m.group(1).strip())); i = m.end(); continue
        buf.append(value[i]); i += 1
    if buf:
        parts.append("".join(buf))
    return parts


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
        if text in ("؛", "؟"):
            continue  # ترقيم داخل الجملة يُتسامح فيه خارج النصوص
        if text == "،":
            tokens.append(Token("،", "،", number))
            continue
        if text.startswith('"'):
            raise RumhSyntaxError(
                number,
                "النصوص في رُمح بين « و»، لا بين علامتي اقتباس "
                "إنجليزيتين. اكتب: اطبع «مرحبا».",
                raw.strip())
        # النقطة تبقى رمزاً: قد تكون خاتمة جملة (وضع الجمل في Parser)
        if _HINDI.search(text) and not text.startswith(("«", '"')):
            text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
        # ،؛؟ ملتصقة بكلمة (الكمبيوتر،) تُفصل عنها وتُهمل
        if not text.startswith(("«", '"')) and any(
                ch in text for ch in "،؛؟"):
            for part in re.split(r"([،؛؟])", text):
                if part == "،":
                    tokens.append(Token("،", "،", number))
                elif part and part not in "؛؟":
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
    for key in ("name", "method"):
        if isinstance(args.get(key), str) and "_" in args[key]:
            args[key] = normalize(args[key])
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
        self.no_and = False  # اطبع أ و ب: الواو فاصلة قيم لا عطف منطقي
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
            hint = ("كل تعليمة في سطرها، وفي أسلوب الرسالة "
                    "كل جملة تنتهي بنقطة.")
            if self.line.raw.count("«") > self.line.raw.count("»"):
                hint = "ربما نسيتَ إغلاق النص بـ«»."
            raise self.error(
                f"لم أفهم بقية السطر: «{rest}». {hint}")

    def n(self, kind, **args):
        return node(kind, self.line, **args)

    # القواعد، من الأضعف ربطاً إلى الأقوى
    def parse(self):
        return self.parse_or()

    def parse_before_prep(self, prep):
        """قيمة قبل حرف جرّ يفصلها عن هدفها: «احذف المحذوفة من
        المهام». التعبير العادي يقرأ «المحذوفة من المهام» معلومة
        من بطاقة، فإذا لم يتبقَّ حرف الجرّ بعد التحليل أعدنا
        التحليل بمنع قراءة «من» معلومة. أما «احذف الاسم من
        التلميذ من الأسماء» فتبقى معلومة لأن «من» ثانية تتبقى."""
        start = self.pos
        value = self.parse_additive()
        tok = self.peek()
        if tok is not None and tok.norm == normalize(prep):
            return value
        self.pos = start
        self.no_field += 1
        try:
            return self.parse_additive()
        finally:
            self.no_field -= 1

    def parse_or(self):
        left = self.parse_and()
        while self.accept("أو"):
            left = self.n("or", left=left, right=self.parse_and())
        return left

    def parse_and(self):
        left = self.parse_not()
        while not self.no_and and self.accept("و"):
            left = self.n("and", left=left, right=self.parse_not())
        return left

    def parse_not(self):
        if self.accept("ليس"):
            return self.n("not", value=self.parse_not())
        # نفي عربي مركّب (2.9.0): لم يكن/لن يكون/لا يكون/ما كان
        # + شرط، ولم/لن/لا/ما + وجد حقل، ولم/لن + مضارع معروف.
        tok = self.peek()
        if tok is not None and tok.norm in {
                normalize(w) for w in "لم لن لا ما".split()}:
            nxt = self.peek(1)
            if (nxt is not None and nxt.norm == normalize("وجد")
                    and self.peek(2) is not None
                    and self.peek(2).norm == normalize("حقل")):
                self.pos += 1
                return self.n("not", value=self.parse_not())
            if nxt is not None and nxt.norm in {
                    normalize(w) for w in
                    "يكن يكون تكن تكون كان كانت".split()}:
                self.pos += 2
                return self.n("not", value=self.parse_not())
            if (tok.norm in {normalize("لم"), normalize("لن")}
                    and nxt is not None
                    and nxt.norm in _STATEMENT_STARTERS
                    and nxt.text[:1] in "يتنأ"):
                # لم يطبع الاسم (داخل شرط): نفي نداء/فعل معروف
                self.pos += 1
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
        best_score = None
        for pat in patterns:
            words = pat[0]
            got = [self.tokens[self.pos + i].norm
                   if self.pos + i < len(self.tokens) else None
                   for i in range(len(words))]
            if got != list(words):
                continue
            # عبارة مستوردة باسم تسبق العارية نفسها إذا تبعتها
            # «من الوحدة»: استدعِ العبارة من مساعد عند...
            alias = pat[5] if len(pat) > 5 else None
            followed = 0
            if alias:
                j = self.pos + len(words)
                if (j + 1 < len(self.tokens)
                        and self.tokens[j].norm == normalize("من")
                        and self.tokens[j + 1].text == alias):
                    followed = 1
            score = (followed, len(words))
            if best is None or score > best_score:
                best, best_score = pat, score
        return best

    def _try_verb_pattern(self, pat):
        """عبارة فعلية عارية: حوّل بطاقتي إلى نص. يعيد عقدة أو None
        مع إرجاع الموضع عند عدم المطابقة."""
        words, slots, name, _count, _verb = pat[:5]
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
            alias = pat[5] if len(pat) > 5 else None
            saved = self.pos
            self.pos += len(pat[0])
            if alias:
                # عبارة من ملف مستورد باسم: استدعِ العبارة من الوحدة عند...
                if not (self.accept("من")
                        and self.peek() is not None
                        and self.peek().text == alias):
                    self.pos = saved
                    return None
                self.pos += 1
                return self.n("method_call", method=pat[2], obj=alias,
                              args=self._phrase_args(pat[3]))
            return self.n("call", name=pat[2],
                          args=self._phrase_args(pat[3]))
        verb = [p for p in self.patterns if p[4]]
        for pat in sorted(verb, key=lambda p: -len(p[0])):
            alias = pat[5] if len(pat) > 5 else None
            node_ = self._try_verb_pattern(pat)
            if node_ is not None:
                if alias:
                    if not (self.accept("من")
                            and self.peek() is not None
                            and self.peek().text == alias):
                        continue
                    self.pos += 1
                    return self.n("method_call", method=pat[2],
                                  obj=alias, args=node_.args["args"])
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

    def _bare_noun(self, tok):
        return (tok is not None and not tok.is_string
                and not tok.is_number and not tok.text.startswith("ال")
                and tok.norm not in RESERVED
                and tok.norm not in self._ARG_STOPS)

    def _idafa_chain(self, first):
        """سلسلة إضافة بعد الاسم الأول: أسماء نكرة متتابعة تنتهي
        بمعرّف بأل أو نفسه. اسم أخ التلميذة = اسم (أخ التلميذة).
        يعيد عقدة field متداخلة أو None دون استهلاك."""
        if first.startswith("ال"):
            return None
        verb_starts = {p[0][0] for p in self.patterns if p[4]}
        if normalize(first) in verb_starts:
            return None
        fields = [first]
        i = self.pos
        while True:
            tok = self.tokens[i] if i < len(self.tokens) else None
            if _is_definite(tok) or (tok is not None
                                     and tok.norm == normalize("نفسه")):
                after = self.tokens[i + 1] if i + 1 < len(self.tokens) else None
                if after is not None and after.norm == normalize("عند"):
                    return None
                self.pos = i + 1
                obj = tok.text
                node_ = None
                for field_name in reversed(fields):
                    node_ = self.n("field", field=field_name, obj=obj)
                    obj = node_
                return node_
            if not self._bare_noun(tok):
                return None
            # نكرة وسيطة: لا بد أن تتبعها نكرة أخرى أو معرّف
            nxt = self.tokens[i + 1] if i + 1 < len(self.tokens) else None
            if not (_is_definite(nxt) or self._bare_noun(nxt)
                    or (nxt is not None
                        and nxt.norm == normalize("نفسه"))):
                return None
            fields.append(tok.text)
            i += 1
            if len(fields) > 6:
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
            value = _unescape(tok.text[1:-1])
            parts = _template_parts(value)
            if parts is None:
                return self.n("literal", value=value)
            # قالب {الاسم}: يتفكك إلى وصل «زائد» فتعمل كل الطبقات
            expr = None
            for part in parts:
                if isinstance(part, tuple):
                    words = part[1].split()
                    if len(words) == 1:
                        piece = self.n("name", name=words[0])
                    else:
                        piece = words[-1]
                        for field_name in reversed(words[:-1]):
                            piece = self.n("field", field=field_name,
                                           obj=piece)
                else:
                    piece = self.n("literal", value=part)
                expr = piece if expr is None else self.n(
                    "binop", op="+", left=expr, right=piece)
            if isinstance(parts[0], tuple):
                expr = self.n("binop", op="+",
                              left=self.n("literal", value=""), right=expr)
            return expr
        if tok.text == "(":
            self.pos += 1
            inner = self.parse()
            if not self.accept(")"):
                raise self.error("لم يُغلق القوس.")
            return inner
        _num_words = {"صفر": 0, "واحد": 1, "اثنان": 2, "اثنين": 2,
                      "ثلاثة": 3, "أربعة": 4, "خمسة": 5, "ستة": 6,
                      "سبعة": 7, "ثمانية": 8, "تسعة": 9, "عشرة": 10,
                      "ثلاث": 3, "أربع": 4, "خمس": 5, "ست": 6, "سبع": 7,
                      "ثماني": 8, "تسع": 9, "عشر": 10,
                      "مئة": 100, "ألف": 1000}
        if (tok.norm in {normalize(w) for w in _num_words}
                and not (self.pos + 1 < len(self.tokens)
                         and self.tokens[self.pos + 1].norm
                         == normalize("عند"))):
            self.pos += 1
            value = next(v for k, v in _num_words.items()
                         if normalize(k) == tok.norm)
            return self.n("literal", value=value)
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
        if self.accept("وجد", "حقل"):
            field = self.expect_name("اسم الحقل بعد «وجد حقل»")
            self.expect("في", hint="اكتب: إذا وجد حقل الرسالة في التحديث.")
            return self.n("has_field", field=field,
                          obj=self.expect_name("اسم البطاقة"))
        if self.accept("نص", "يتكون", "من"):
            parts = [self.n("literal", value=""), self.parse_additive()]
            while self.accept("ثم"):
                parts.append(self.parse_additive())
            out = parts[0]
            for part in parts[1:]:
                out = self.n("binop", op="+", left=out, right=part)
            return out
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
        if self.accept("صف", "فيه"):
            # صف داخل قائمة: عناصر تفصلها «و» حتى لا تلتبس بـ«ثم»
            # الفاصلة بين الصفوف: قائمة فيها صف فيه 1 و2 ثم صف فيه 3 و4
            items = [self.parse_additive()]
            while self.accept("و"):
                items.append(self.parse_additive())
            return self.n("list", items=items)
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
        if (tok.norm == normalize("مفاتيح")
                and self._can_start_arg(self.peek(1))):
            # مفاتيح البطاقة: قائمة مفاتيحها بترتيب الإدخال.
            # بلا وسيط بعدها تبقى «مفاتيح» اسم متغير عادياً.
            self.pos += 1
            return self.n("keys", value=self.parse_atom())
        if (tok.norm == normalize("أخطئ")
                and not any(pat[0] and pat[0][0] == tok.norm
                            for pat in self.patterns)):
            self.pos += 1
            self.accept("عند")
            return self.n("builtin", name="raise",
                          value=self.parse_factor())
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
        # إضافة وسلاسلها: عمر التلميذ، اسم أخ التلميذة، عمر ابن الجار
        chain = self._idafa_chain(name)
        if chain is not None:
            return chain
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
        ("تحسب", "احسب"), ("تجعل", "اجعل"), ("تستخرج", "استخرج"),
        ("تنشئ", "أنشئ"), ("تقرأ", "اقرأ"), ("تكتب", "اكتب"),
        ("تجلب", "اجلب"), ("تطلب", "اطلب"),
    ]
}
_STATEMENT_STARTERS = {normalize(w) for w in (
    "اطبع ضع زد نقص اسأل أرجع أضف احذف رتب اعكس احفظ خزّن استورد "
    "استعمل انتظر أرسل استدعِ ناد كرر اخرج تابع أعط أنهِ احسب خذ "
    "حلّل إذا لكل طالما حاول أريد أرجو اطبعه اطبعها ضعه ضعها اجعل استخرج أنشئ اطلب اقرأ "
    "احسبه احسبها خذه خذها أضفه أضفها").split()}
_CONNECTORS = [
    tuple(normalize(w) for w in phrase.split())
    for phrase in ("بعد ذلك", "قبل ذلك", "في البداية", "من فضلك",
                   "أولاً", "ثم", "أخيراً", "وبعدها", "عندئذ",
                   "حينئذ", "الآن", "بعدها",
                   "بالإضافة إلى ذلك", "من جهة أخرى",
                   "بعبارة أخرى", "في الحقيقة", "بصراحة")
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



# اسم الفاعل بعد ضمير منفصل (2.9.0): هو طابع الاسم = اطبع الاسم.
# وحده بلا ضمير يلتبس باسم شخص/متغير فلا يُقبل أمراً.
_ACTIVE_PARTICIPLE = {
    normalize(k): v for k, v in [
        ("طابع", "اطبع"), ("واضع", "ضع"), ("جاعل", "اجعل"),
        ("حافظ", "احفظ"),
        ("مرسل", "أرسل"), ("مستخرج", "استخرج"), ("منشئ", "أنشئ"),
        ("جالب", "اجلب"), ("مضيف", "أضف"), ("حاذف", "احذف"),
        ("مرتب", "رتب"), ("عاكس", "اعكس"), ("منتظر", "انتظر"),
        ("مكرر", "كرر"), ("راجع", "أرجع"), ("خارج", "اخرج"),
        ("متابع", "تابع"), ("مستدع", "استدعِ"), ("مناد", "ناد"),
        ("سائل", "اسأل"), ("مخزن", "خزّن"), ("مستورد", "استورد"),
        ("مستعمل", "استعمل"), ("حاسب", "احسب"), ("محول", "حوّل"),
        ("جامع", "اجمع"),
        ("زائد", None),
    ] if v
}
_FRONTED_VERBS = {normalize(w) for w in
                  "اطبع رتب اعكس زد نقص أضف احذف احفظ أرسل".split()}
_FRONTED_STOPS = {normalize(w) for w in (
    "ثم و أو يساوي أكبر أصغر مختلف في من إلى عند زائد ناقص إذن "
    "يحتوي لا ليس بمقدار بقيمة حيث فيها على").split()}


def _fronted_object(tokens):
    """تقديم المفعول به (2.9.0) حيث لا التباس: الاسم اطبع.
    اسم التلميذ اطبع. القائمة رتب. العداد زد بمقدار 1.
    القيمة أضف إلى القائمة. يعيد الرموز بترتيب الفعل أولاً."""
    if len(tokens) < 2:
        return tokens
    if tokens[0].norm in _STATEMENT_STARTERS or tokens[0].norm in {
            normalize(w) for w in
            "إذا دالة صنف نهاية وإلا عندما خادم طابق حاول لكل كرر طالما".split()}:
        return tokens
    for i in range(1, min(4, len(tokens))):
        verb = tokens[i]
        if verb.norm not in _FRONTED_VERBS or verb.is_string:
            continue
        obj, rest = tokens[:i], tokens[i + 1:]
        if any(t.norm in _FRONTED_STOPS and not t.is_string
               for t in obj):
            return tokens
        if any(t.norm in _STATEMENT_STARTERS and not t.is_string
               for t in obj):
            return tokens
        v = verb.norm
        ok = False
        if v == normalize("اطبع"):
            ok = not rest or rest[0].norm == normalize("ثم")
        elif v in {normalize("رتب"), normalize("اعكس")}:
            ok = not rest and len(obj) == 1
        elif v in {normalize("زد"), normalize("نقص")}:
            ok = (len(obj) == 1 and rest
                  and rest[0].norm == normalize("بمقدار"))
        elif v == normalize("أضف"):
            ok = bool(rest) and rest[0].norm == normalize("إلى")
        elif v == normalize("احذف"):
            ok = bool(rest) and rest[0].norm == normalize("من")
        elif v == normalize("احفظ"):
            ok = (len(rest) > 1 and rest[0].norm == normalize("في")
                  and rest[1].norm == normalize("ملف"))
        elif v == normalize("أرسل"):
            ok = bool(rest) and rest[0].norm == normalize("إلى")
        if ok:
            return [verb] + obj + rest
        return tokens
    return tokens


_MASDAR_IMP = {
    normalize(k): v for k, v in {
        "إنشاء": "أنشئ", "طباعة": "اطبع", "حساب": "اطبع",
        "فتح": "افتح", "حفظ": "احفظ", "إرسال": "أرسل",
        "قراءة": "اقرأ", "كتابة": "اكتب", "جمع": "اطبع",
        "ترتيب": "رتب", "إضافة": "أضف", "حذف": "احذف",
        "استدعاء": "استدعِ", "تعريف": "عرّف", "إغلاق": "أغلق",
        "انتظار": "انتظر", "تحويل": "حوّل", "تقسيم": "قسّم",
        "استخراج": "استخرج", "جلب": "اجلب", "تخزين": "خزّن",
    }.items()}


def _grammar_2_11(tokens):
    """قواعد 2.11.0: ما دام، بين، نصف/ضعف/ربع، أول/آخر
    القائمة، عدد عناصر القائمة — جمل عربية بلا ترتيب أجنبي."""
    if not tokens:
        return tokens
    line = tokens[0].line
    mk = lambda w: Token(w, normalize(w), line)  # noqa: E731
    norms = [t.norm for t in tokens]
    # ما دام الشرط = طالما الشرط
    if (len(tokens) >= 3 and norms[0] == normalize("ما")
            and norms[1] == normalize("دام")):
        return [mk("طالما")] + tokens[2:]
    # إذا العمر بين 10 و 20 ف... (و20 ملتصقة أيضاً)
    for i in range(1, len(tokens) - 3):
        if norms[i] != normalize("بين"):
            continue
        subject = tokens[i - 1]
        low = tokens[i + 1]
        rest = tokens[i + 2:]
        if rest and rest[0].norm == normalize("و") and len(rest) >= 2:
            high, tail = rest[1], rest[2:]
        elif rest and rest[0].text.startswith("و") \
                and len(rest[0].text) > 1:
            high = Token(rest[0].text[1:], normalize(rest[0].text[1:]),
                         line)
            tail = rest[1:]
        else:
            continue
        return (tokens[:i - 1] + [subject, mk("أكبر"), mk("من"),
                                  mk("أو"), mk("يساوي"), low,
                                  mk("و"), subject, mk("أصغر"),
                                  mk("من"), mk("أو"), mk("يساوي"),
                                  high] + tail)
    if norms and norms[0] == normalize("دالة"):
        return tokens
    out = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        # مدى عناصر القائمة = أكبر قيمة ناقص أصغر قيمة (2.12.8)
        if (t.norm == normalize("مدى") and nxt is not None
                and nxt.norm == normalize("عناصر")
                and i + 2 < len(tokens)):
            val = tokens[i + 2]
            out += [Token("(", "(", line), mk("أكبر"), mk("قيمة"),
                    mk("في"), val, mk("ناقص"), mk("أصغر"),
                    mk("قيمة"), mk("في"), val, Token(")", ")", line)]
            i += 3
            continue
        # مجموع عناصر القائمة = مجموع القائمة (2.12.7)
        if (t.norm == normalize("مجموع") and nxt is not None
                and nxt.norm == normalize("عناصر")
                and i + 2 < len(tokens)):
            out.append(mk("مجموع"))
            i += 2
            continue
        # متوسط عناصر القائمة / متوسط القائمة (2.12.7)
        if (t.norm == normalize("متوسط") and nxt is not None
                and nxt.norm not in {normalize(w) for w in
                                     "عند تأخذ".split()}
                and (i == 0 or tokens[i - 1].norm not in
                     {normalize(w) for w in
                      "استدعِ استدعاء دالة".split()})):
            j = i + 1
            if tokens[j].norm == normalize("عناصر"):
                j += 1
            # لا تكسر عبارة دالة: حساب متوسط الأعداد الأعداد
            if (j < len(tokens) and (j > i + 1 or j + 1 >= len(tokens)
                    or tokens[j + 1].norm in
                    {normalize(w) for w in "ثم . )".split()})):
                val = tokens[j]
                out += [Token("(", "(", line), mk("مجموع"), val,
                        mk("مقسوم"), mk("على"), mk("طول"), val,
                        Token(")", ")", line)]
                i = j + 1
                continue
        # عدد عناصر القائمة = طول القائمة
        if (t.norm == normalize("عدد") and nxt is not None
                and nxt.norm == normalize("عناصر")
                and i + 2 < len(tokens)):
            out.append(mk("طول"))
            i += 2
            continue
        # أول القائمة / آخر القائمة (لا أول كلمة في النص)
        if (t.norm in {normalize("أول"), normalize("آخر")}
                and nxt is not None and not nxt.is_string
                and not nxt.is_number
                and nxt.text.startswith("ال")
                and nxt.norm != normalize("الكلمة")):
            if t.norm == normalize("أول"):
                out += [mk("العنصر"), Token("1", "1", line), mk("من"),
                        nxt]
            else:
                out += [mk("العنصر"), mk("طول"), nxt, mk("من"), nxt]
            i += 2
            continue
        # نصف العدد / ضعف العدد / ربع العدد
        if (t.norm in {normalize(w) for w in "نصف ضعف ربع".split()}
                and nxt is not None
                and nxt.norm not in {normalize(w) for w in
                                     "عند تأخذ من في".split()}
                and (i == 0 or tokens[i - 1].norm not in
                     {normalize(w) for w in "استدعِ استدعاء دالة".split()})
                and (nxt.is_number or nxt.norm not in _STATEMENT_STARTERS)):
            op, num = {"نصف": ("مقسوم", "2"), "ربع": ("مقسوم", "4"),
                       "ضعف": ("مضروب", "2")}[
                           {normalize(w): w
                            for w in "نصف ضعف ربع".split()}[t.norm]]
            out += [Token("(", "(", line), nxt, mk(op),
                    mk("على" if op == "مقسوم" else "في"),
                    Token(num, num, line), Token(")", ")", line)]
            i += 2
            continue
        out.append(t)
        i += 1
    return out


def _grammar_2_12(tokens):
    """قواعد 2.12.0: عندما شرطاً، صفات عددية (زوجي/فردي/موجب/
    سالب/فارغ)، ثلث/مربع/مكعب، عدد حروف، أول/آخر حرف."""
    if not tokens:
        return tokens
    line = tokens[0].line
    mk = lambda w: Token(w, normalize(w), line)  # noqa: E731
    num = lambda n: Token(str(n), str(n), line)  # noqa: E731
    norms = [t.norm for t in tokens]
    # عندما شرطاً فقط مع فاء نتيجة أو صفة/مقارنة؛ عندما النمط
    # إذن داخل المطابقة تبقى كما هي
    if (norms[0] == normalize("عندما") and len(tokens) >= 3
            and (any(t.text.startswith("ف") and len(t.text) > 1
                     and normalize(t.text[1:]) in _STATEMENT_STARTERS
                     for t in tokens[1:])
                 or any(n in {normalize(w) for w in
                              "زوجي فردي موجب سالب صفر فارغ فارغة أكبر أصغر يساوي مختلف يحتوي بين".split()}
                        for n in norms[1:]))):
        tokens = [mk("إذا")] + tokens[1:]
        norms = [t.norm for t in tokens]
    if norms and norms[0] == normalize("دالة"):
        return tokens
    out, i = [], 0
    while i < len(tokens):
        t, nxt = tokens[i], tokens[i + 1] if i + 1 < len(tokens) else None
        # عدد حروف النص = طول النص
        if (t.norm == normalize("عدد") and nxt is not None
                and nxt.norm == normalize("حروف")
                and i + 2 < len(tokens)):
            out.append(mk("طول")); i += 2; continue
        # أكبر/أصغر عنصر من القائمة = أكبر/أصغر قيمة في القائمة (2.12.4)
        if (t.norm in {normalize("أكبر"), normalize("أصغر")}
                and nxt is not None and nxt.norm == normalize("عنصر")
                and i + 3 < len(tokens)
                and tokens[i + 2].norm == normalize("من")):
            out += [t, mk("قيمة"), mk("في"), tokens[i + 3]]
            i += 4; continue
        # أول/آخر حرف من النص، وأول/آخر عنصر من القائمة (2.12.2)
        if (t.norm in {normalize(w) for w in
                       "أول ثاني ثالث رابع خامس سادس سابع ثامن تاسع عاشر آخر".split()}
                and nxt is not None and nxt.norm in
                {normalize("حرف"), normalize("عنصر")}
                and i + 3 < len(tokens)
                and tokens[i + 2].norm == normalize("من")):
            subj = tokens[i + 3]
            _ord = {normalize(w): k + 1 for k, w in enumerate(
                "أول ثاني ثالث رابع خامس سادس سابع ثامن تاسع عاشر".split())}
            if t.norm in _ord:
                out += [mk("العنصر"), num(_ord[t.norm]), mk("من"), subj]
            else:
                out += [mk("العنصر"), mk("طول"), subj, mk("من"), subj]
            i += 4; continue
        # ثلث العدد / مربع العدد / مكعب العدد
        if (t.norm in {normalize(w) for w in
                       "ثلث مربع مكعب خمس سدس سبع ثمن تسع عشر".split()}
                and nxt is not None and not nxt.is_string
                and (nxt.is_number or nxt.text.startswith("ال")
                     or t.norm in {normalize(w) for w in
                                   "ثلث مربع مكعب".split()})
                and nxt.norm not in _STATEMENT_STARTERS
                and nxt.norm != normalize("عند")
                and (i == 0 or tokens[i - 1].norm not in
                     {normalize(w) for w in
                      "استدعِ دالة حساب تصنيف".split()})):
            _frac = {"ثلث": 3, "خمس": 5, "سدس": 6, "سبع": 7,
                     "ثمن": 8, "تسع": 9, "عشر": 10}
            if t.norm in {normalize(w) for w in _frac}:
                den = next(v for k, v in _frac.items()
                           if normalize(k) == t.norm)
                out += [Token("(", "(", line), nxt, mk("مقسوم"),
                        mk("على"), num(den), Token(")", ")", line)]
            elif t.norm == normalize("مربع"):
                out += [Token("(", "(", line), nxt, mk("مضروب"),
                        mk("في"), nxt, Token(")", ")", line)]
            else:
                out += [Token("(", "(", line), nxt, mk("مضروب"),
                        mk("في"), nxt, mk("مضروب"), mk("في"), nxt,
                        Token(")", ")", line)]
            i += 2; continue
        # العمر على الأقل 18 / على الأكثر 60 (2.12.4)
        if (nxt is not None and nxt.norm == normalize("على")
                and i + 3 < len(tokens)
                and tokens[i + 2].norm in {normalize("الأقل"),
                                           normalize("الأكثر")}
                and not t.is_string and not t.is_number
                and t.norm not in _STATEMENT_STARTERS):
            cmp_words = (["أكبر", "من", "أو", "يساوي"]
                         if tokens[i + 2].norm == normalize("الأقل")
                         else ["أصغر", "من", "أو", "يساوي"])
            out += [Token("(", "(", line), t] + [mk(w) for w in cmp_words] \
                + [tokens[i + 3], Token(")", ")", line)]
            i += 4; continue
        # العدد يقبل القسمة على 3 (2.12.5)
        if (nxt is not None and nxt.norm == normalize("يقبل")
                and i + 4 < len(tokens)
                and tokens[i + 2].norm == normalize("القسمة")
                and tokens[i + 3].norm == normalize("على")
                and not t.is_string and not t.is_number
                and t.norm not in _STATEMENT_STARTERS):
            out += [Token("(", "(", line), t, mk("باقي"), mk("قسمة"),
                    tokens[i + 4], mk("يساوي"), num(0),
                    Token(")", ")", line)]
            i += 5; continue
        # صفة بعد اسم: العدد زوجي/فردي/موجب/سالب/صفر، القائمة فارغة
        if (nxt is not None and not t.is_string
                and nxt.norm in {normalize(w) for w in
                                 "زوجي فردي موجب سالب صفر فارغ فارغة ممتلئ ممتلئة".split()}
                and t.norm not in _STATEMENT_STARTERS
                and t.norm not in {normalize(w) for w in
                                   "إذا و أو ليس ليست هل طالما قائمة بطاقة".split()}
                and (i == 0 or tokens[i - 1].norm in
                     {normalize(w) for w in
                      "إذا و أو هل طالما اطبع اجعل أرجع".split()}
                     or tokens[i - 1].text in ("(", "،"))):
            pred = nxt.norm
            if pred == normalize("زوجي"):
                expr = [t, mk("باقي"), mk("قسمة"), num(2),
                        mk("يساوي"), num(0)]
            elif pred == normalize("فردي"):
                expr = [t, mk("باقي"), mk("قسمة"), num(2),
                        mk("مختلف"), mk("عن"), num(0)]
            elif pred == normalize("موجب"):
                expr = [t, mk("أكبر"), mk("من"), num(0)]
            elif pred == normalize("سالب"):
                expr = [t, mk("أصغر"), mk("من"), num(0)]
            elif pred == normalize("صفر"):
                expr = [t, mk("يساوي"), num(0)]
            elif pred in {normalize("ممتلئ"), normalize("ممتلئة")}:
                expr = [mk("طول"), t, mk("أكبر"), mk("من"), num(0)]
            else:
                expr = [mk("طول"), t, mk("يساوي"), num(0)]
            out += [Token("(", "(", line)] + expr + [Token(")", ")", line)]
            i += 2; continue
        out.append(t); i += 1
    return out


def _grammar_2_10(tokens):
    """قواعد عربية أوسع (2.10.0): تصريح أولاً، كان/إنّ، نداء،
    إشارة، لو/لولا، تعجب، قم بـ+مصدر، فواصل ، ونقطتان وشرطات."""
    tokens = _grammar_2_11(_grammar_2_12(tokens))
    if not tokens:
        return tokens
    line = tokens[0].line
    mk = lambda w: Token(w, normalize(w), line)  # noqa: E731
    norms = [t.norm for t in tokens]
    words = [t.text for t in tokens]
    # أضف متغير باسم X / أنشئ قائمة باسم X / عرّف بطاقة باسم X
    if (len(tokens) >= 4 and norms[0] in {
            normalize(w) for w in "أضف أنشئ عرّف عرف".split()}
            and norms[1] in {normalize(w) for w in
                             "متغير متغيراً متغيرا قائمة بطاقة نص عدد"
                             .split()}
            and norms[2] in {normalize(w) for w in
                             "باسم اسمه اسمها".split()}
            and not (words[0] == "أنشئ" and words[1] == "بطاقة")):
        kind = words[1]
        default = {"قائمة": [mk("قائمة"), mk("فارغة")],
                   "بطاقة": [mk("بطاقة"), mk("فارغة")],
                   "نص": [Token("«»", normalize("«»"), line)],
                   "عدد": [Token("0", "0", line)]}.get(
                       kind, [mk("لاشيء")])
        return [mk("اجعل"), tokens[3]] + default
    # قم بإنشاء/بطباعة/بحساب...
    if len(tokens) >= 2 and norms[0] == normalize("قم"):
        src = words[1]
        masdar = src[1:] if src.startswith("ب") else src
        if normalize(masdar) in _MASDAR_IMP:
            return [mk(_MASDAR_IMP[normalize(masdar)])] + tokens[2:]
        if src == "ب" and len(tokens) >= 3 and \
                norms[2] in _MASDAR_IMP:
            return [mk(_MASDAR_IMP[norms[2]])] + tokens[3:]
    # اجعل القاعدة تستدعي إنشاء قاعدة تلغرام بالرمز
    if (len(tokens) >= 4 and norms[0] == normalize("اجعل")
            and words[2] in "تستدعي يستدعي تستدع يستدع".split()
            and norms[3] in _MASDAR_IMP):
        return tokens[:2] + [mk(_MASDAR_IMP[norms[3]])] + tokens[4:]
    # يا صديقي، اطبع... / يا كمبيوتر اطبع...
    if norms[0] == normalize("يا") and len(tokens) >= 2:
        rest = tokens[2:]
        if rest and rest[0].text == "،":
            rest = rest[1:]
        return _grammar_2_10(rest)
    # هذا/هذه + جملة اسمية
    if norms[0] in {normalize(w) for w in
                    "هذا هذه ذلك تلك".split()} and len(tokens) >= 3:
        return _grammar_2_10(tokens[1:])
    # لكن/بل في أول الجملة رابط
    if norms[0] in {normalize(w) for w in "لكن بل".split()}:
        return _grammar_2_10(tokens[1:])
    # لو = إذا، لولا = إذا ليس
    if words[0] == "لو":
        return [mk("إذا")] + tokens[1:]
    if norms[0] == normalize("لولا"):
        return [mk("إذا"), mk("ليس")] + tokens[1:]
    # ما أجمل الاسم! تعجب = اطبع الاسم
    if (len(tokens) >= 3 and norms[0] == normalize("ما")
            and norms[1] in {normalize(w) for w in
                             "أجمل أروع أحسن أفضل".split()}):
        rest = [t for t in tokens[2:] if t.text != "!"]
        return [mk("اطبع")] + rest
    # كان/أصبح/صار/ظل + الاسم القيمة (جملة اسمية)
    if (len(tokens) >= 3 and norms[0] in {normalize(w) for w in
            "كان كانت أصبح أصبحت صار صارت ظل ظلت بات أمسى".split()}
            and norms[1] not in _STATEMENT_STARTERS):
        return [mk("اجعل")] + tokens[1:]
    # إنّ الاسم القيمة (توكيد) بلا مقارنة
    if (len(tokens) >= 3 and words[0].startswith("إن")
            and norms[1] not in {normalize(w) for w in
                                 "لم لن لا ما".split()}
            and not any(n in {normalize(w) for w in
                              "أكبر أصغر يساوي مختلف يحتوي".split()}
                        for n in norms)
            and norms[1] not in _STATEMENT_STARTERS):
        return [mk("اجعل")] + tokens[1:]
    # النقط هي: 12-14-28-60 / النقط هي: 12، 14 / الاسم هو: قيمة
    for i, t in enumerate(tokens):
        if t.text == ":" and i >= 1:
            head = tokens[:i]
            vals = tokens[i + 1:]
            if head and head[-1].norm in {normalize("هو"),
                                          normalize("هي")}:
                head = head[:-1]
            if not head or not vals:
                break
            parts, cur = [], []
            for v in vals:
                if v.text in ("-", "،"):
                    if cur:
                        parts.append(cur)
                    cur = []
                else:
                    cur.append(v)
            if cur:
                parts.append(cur)
            if len(parts) > 1 and all(len(x) == 1 for x in parts):
                out = [mk("اجعل")] + head + [mk("قائمة"), mk("فيها")]
                for j, x in enumerate(parts):
                    if j:
                        out.append(mk("ثم"))
                    out += x
                return out
            return [mk("اجعل")] + head + vals
    # اطبع الأرقام إلا 3 = قائمة مصفاة
    if (len(tokens) >= 4 and norms[0] == normalize("اطبع")
            and normalize("إلا") in norms):
        i = norms.index(normalize("إلا"))
        if i == 2:
            return ([mk("اطبع"), mk("قائمة"), mk("من"), mk("كل"),
                     mk("عنصر"), mk("في"), tokens[1], mk("حيث"),
                     mk("عنصر"), mk("مختلف"), mk("عن")]
                    + tokens[i + 1:] + [mk("فيها"), mk("عنصر")])
    # اطبع الاسم اليوم/لأجل التعلم: ظرف وحال ومفعول لأجله يُجرَّد
    if norms[0] == normalize("اطبع") and len(tokens) >= 3:
        if (len(tokens) == 3
                and norms[1] != normalize("الوقت")
                and norms[-1] in {normalize(w) for w in
                         "اليوم غداً غدا الآن هنا هناك صباحاً مساءً "
                         "مسروراً كاملةً سريعاً بهدوء".split()}):
            return tokens[:-1]
        for i in range(2, len(tokens) - 1):
            if norms[i] == normalize("لأجل") or (
                    norms[i] == normalize("من")
                    and norms[i + 1] == normalize("أجل")):
                return tokens[:i]
    # فواصل ،: ثم في التعداد، وتُحذف قبل و/أمر وفي الطرفين
    if any(t.text == "،" for t in tokens):
        out = []
        for i, t in enumerate(tokens):
            if t.text != "،":
                out.append(t)
                continue
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            if nxt is None or i == 0:
                continue
            if nxt.norm == normalize("و") or \
                    nxt.norm in _STATEMENT_STARTERS or \
                    nxt.norm in {normalize(w) for w in
                                 "وتحفظه وتحفظها وتحفظ".split()} or \
                    (nxt.text.startswith("و")
                     and normalize(nxt.text[1:]) in _SECOND_PERSON):
                continue
            out.append(mk("ثم"))
        return out
    return tokens


def _letter_tokens(tokens):
    """تحية وختام وروابط بداية الجملة وأريد أن وفاء النتيجة، تُجرَّد
    من أول السطر قبل التحليل. يعيد [] لسطر يُتخطى كله."""
    tokens = _grammar_2_10(tokens)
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
                                  (normalize("أرجو"), normalize("أن")))):
            verb_tok = tokens[2]
            rest = tokens[3:]
            if rest and rest[0].norm == normalize("لي"):
                rest = rest[1:]
            if verb_tok.norm in {normalize(w) for w in
                                 "تحسب تجمع أحسب أجمع".split()}:
                # أريد أن تحسب لي مجموع النقط = اطبع مجموع النقط
                # ...، وتحفظه في المجموع = اجعل المجموع مجموع النقط
                save_at = None
                for i, t in enumerate(rest):
                    if t.norm in {normalize(w) for w in
                                  "تحفظه تحفظها وتحفظه وتحفظها"
                                  .split()}:
                        save_at = i
                        break
                if save_at is not None:
                    tail = [t for t in rest[save_at + 1:]
                            if t.text != "،"]
                    if (len(tail) >= 2
                            and tail[0].norm == normalize("في")):
                        expr = [t for t in rest[:save_at]
                                if t.text != "،"]
                        tokens = ([Token("اجعل", normalize("اجعل"),
                                          tokens[0].line), tail[1]]
                                  + expr)
                        continue
                tokens = [Token("اطبع", normalize("اطبع"),
                                tokens[0].line)] + rest
                continue
            if verb_tok.norm in {normalize(w) for w in
                                 "تعد تعدّ ترحب".split()}:
                break  # تعالجها parse_statement كقصد خاص
            if norms[2] in _SECOND_PERSON:
                imp = _SECOND_PERSON[norms[2]]
                tokens = [Token(imp, normalize(imp), tokens[0].line)] \
                    + rest
                continue
            if verb_tok.text[:1] == "أ" and normalize(
                    "ت" + verb_tok.text[1:]) in _SECOND_PERSON:
                imp = _SECOND_PERSON[normalize("ت" + verb_tok.text[1:])]
                tokens = [Token(imp, normalize(imp), tokens[0].line)] \
                    + rest
                continue
            if len(tokens) > 3:
                # قصد معلن بجملة عربية طبيعية: أريد أن تراجع
                # الدرس. الجمل التالية تفي به؛ لا تنفيذ هنا.
                return []
            break
        if (len(tokens) > 2
                and norms[:2] in ((normalize("أريد"), normalize("أن")),
                                  (normalize("أرجو"), normalize("أن")))
                and norms[2] in _STATEMENT_STARTERS):
            tokens = tokens[2:]
            continue
        if (len(tokens) > 2 and norms[0] in {
                normalize(w) for w in "هو هي أنا نحن أنت".split()}
                and norms[1] in _ACTIVE_PARTICIPLE):
            imp = _ACTIVE_PARTICIPLE[norms[1]]
            tokens = [Token(imp, normalize(imp), tokens[0].line)] \
                + tokens[2:]
            continue
        if (len(tokens) > 1 and norms[0] in {
                normalize(w) for w in "هو هي أنا نحن أنت".split()}
                and norms[1] in _STATEMENT_STARTERS):
            tokens = tokens[1:]
            continue
        # نفي الجملة الفعلية (2.9.0): لا تطبع/لم يطبع/لن يطبع/
        # ما طبع = لا تُنفَّذ الجملة. تُغلَّف بشرط خطأ.
        if len(tokens) > 2 and norms[0] in {
                normalize(w) for w in "لا لم لن ما".split()}:
            verb = None
            if norms[1] in _SECOND_PERSON:
                verb = _SECOND_PERSON[norms[1]]
            elif norms[1] in _STATEMENT_STARTERS \
                    and tokens[1].text[:1] in "يتنأ":
                verb = tokens[1].norm
            elif norms[0] == normalize("ما") \
                    and norms[1] in _STATEMENT_STARTERS:
                verb = tokens[1].norm
            if verb:
                line_no = tokens[0].line
                tokens = [Token("إذا", normalize("إذا"), line_no),
                          Token("خطأ", normalize("خطأ"), line_no),
                          Token("ف" + verb, normalize("ف" + verb),
                                line_no)] + tokens[2:]
                break
        first = tokens[0]
        if (len(first.text) > 1 and first.text.startswith("ف")
                and not first.is_string
                and normalize(first.text[1:]) in _STATEMENT_STARTERS):
            rest = first.text[1:]
            tokens = [Token(rest, normalize(rest), first.line)] \
                + tokens[1:]
            continue
        break
    # حرف الجر الملتصق الآمن (2.9.0): للقائمة = إلى القائمة.
    # بالـ لا تُفصل: معناها (بـ/في/مع) ملتبس في هذا الموضع.
    if len(tokens) > 2 and tuple(t.norm for t in tokens[-2:]) in (
            (normalize("من"), normalize("فضلك")),
            (normalize("لو"), normalize("سمحت"))):
        tokens = tokens[:-2]
    if (len(tokens) > 2 and tokens[0].norm in _STATEMENT_STARTERS
            and tokens[1].norm == normalize("لي")):
        tokens = tokens[:1] + tokens[2:]
    if tokens and tokens[0].norm == normalize("هل"):
        tokens = [Token("إذا", normalize("إذا"), tokens[0].line)] \
            + tokens[1:]
    if (len(tokens) > 2 and tokens[0].norm == normalize("إذا")
            and tokens[1].norm in {normalize(w) for w in
                                   "كان كانت".split()}):
        tokens = tokens[:1] + tokens[2:]
    split_tokens = []
    for t in tokens:
        if (not t.is_string and not t.is_number
                and t.text.startswith("لل") and len(t.text) > 3):
            split_tokens.append(
                Token("إلى", normalize("إلى"), t.line))
            name = "ا" + t.text[1:]
            split_tokens.append(Token(name, normalize(name), t.line))
        elif (not t.is_string and not t.is_number and split_tokens
              and t.text.startswith("وال") and len(t.text) > 4
              and split_tokens[-1].norm not in _STATEMENT_STARTERS):
            # اطبع الاسم والعمر: واو العطف الملتصقة بالمعرّف
            split_tokens.append(Token("و", normalize("و"), t.line))
            name = t.text[1:]
            split_tokens.append(Token(name, normalize(name), t.line))
        else:
            split_tokens.append(t)
    return _fronted_object(split_tokens)


# ---------------------------------------------------------------- محلّل التعليمات
class Parser:
    """يحوّل أسطر رُمح إلى قائمة تعليمات AST متداخلة بالكتل."""

    def __init__(self, source: str, pattern_loader=None):
        self.raw_lines = source.splitlines()
        tokenized = []
        for i, raw in enumerate(self.raw_lines, start=1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("ملاحظة:") or stripped == "ملاحظة":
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
        if any(t.text in (".", "!") for _i, _r, toks in tokenized for t in toks):
            chunk = []
            chunks = []
            for _i, _raw, toks in tokenized:
                for tok in toks:
                    if tok.text in (".", "!"):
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
        self.pattern_loader = pattern_loader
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
        # عبارات الملفات المستوردة: استدعِ يعرفها في المستورِد،
        # عارية أو من الوحدة عند الاستيراد باسم
        if self.pattern_loader is not None:
            for line in self.lines:
                if not (line.head("استورد")
                        or line.head("استعمل", "ملف")):
                    continue
                toks = line.tokens
                path = next((_unescape(t.text[1:-1]) for t in toks
                             if t.is_string), None)
                if path is None:
                    continue
                alias = None
                for j, t in enumerate(toks):
                    if t.norm == normalize("باسم") and j + 1 < len(toks):
                        alias = toks[j + 1].text
                try:
                    imported = self.pattern_loader(path, alias, line)
                except RumhError:
                    continue  # خطأ الاستيراد يظهر عند تنفيذه/ترجمته
                for pat in imported:
                    patterns = [p for p in patterns
                                if not (p[2] == pat[2]
                                        and (p[5] if len(p) > 5 else None)
                                        == (pat[5] if len(pat) > 5
                                            else None))]
                    patterns.append(pat)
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
                line, "هذا السطر ليست له كتلة مفتوحة قبله: «" + line.raw.strip() + "». راجع «نهاية الشرط/التكرار/الدالة» و«وإلا»."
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
        if line is None:
            return  # نهاية الكتلة تُستنتج من نهاية الملف (2.9.0)
        if not line.head("نهاية", kind):
            raise self.error(opener, f"نسيتَ «نهاية {kind}» لإغلاق هذه الكتلة.")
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
        if p.accept("عند"):
            # ضع القيمة في البطاقة عند المفتاح: مفتاح ديناميكي
            key = p.parse()
            p.ensure_end()
            return n("set_dynamic", obj=name, key=key, value=value)
        if p.accept("من"):
            obj = p.expect_name("اسم البطاقة أو الشيء")
            p.ensure_end()
            return n("set_field", field=name, obj=obj, value=value)
        chain = p._idafa_chain(name)
        if chain is not None:
            p.ensure_end()
            return n("set_field", field=chain.args["field"],
                     obj=chain.args["obj"], value=value)
        p.ensure_end()
        return n("assign", name=name, value=value)


    def _parse_card_block(self, line):
        p = self._expr(line)
        p.expect("أنشئ", "بطاقة", "باسم",
                 hint="اكتب: أنشئ بطاقة باسم الحمولة.")
        name = p.expect_name("اسم البطاقة")
        p.ensure_end()
        self.pos += 1
        pairs = []
        while True:
            nxt = self.current()
            if nxt is None:
                raise self.error(line, "نسيتَ «نهاية البطاقة».")
            if nxt.head("نهاية", "البطاقة"):
                self.pos += 1
                break
            fp = self._expr(nxt)
            field = fp.expect_name("اسم الحقل")
            fp.expect("بقيمة", hint="اكتب: الحقل بقيمة القيمة.")
            pairs.append((field, fp.parse()))
            fp.ensure_end()
            self.pos += 1
        return node("assign", line, name=name,
                    value=node("card", line, pairs=pairs))

    def _parse_telegram_request(self, line):
        p = self._expr(line)
        p.expect("اطلب", "من", "تلغرام", "التحديثات", "الجديدة",
                 hint="اكتب: اطلب من تلغرام التحديثات الجديدة.")
        p.ensure_end()
        self.pos += 1
        base = timeout = offset = target = None
        while True:
            nxt = self.current()
            if nxt is None:
                raise self.error(line, "نسيتَ «نهاية الطلب».")
            if nxt.head("نهاية", "الطلب"):
                self.pos += 1
                break
            bp = self._expr(nxt)
            if nxt.head("بداية", "الطلب"):
                bp.expect("بداية", "الطلب", "من")
                base = bp.parse()
            elif nxt.head("مهلة", "الانتظار"):
                bp.expect("مهلة", "الانتظار")
                timeout = bp.parse()
            elif nxt.head("بداية", "الإزاحة"):
                bp.expect("بداية", "الإزاحة", "من")
                offset = bp.parse()
            elif nxt.head("احفظ", "النتيجة"):
                bp.expect("احفظ", "النتيجة", "في")
                target = bp.expect_name("اسم النتيجة")
            else:
                raise self.error(nxt, "داخل الطلب اكتب: بداية الطلب من، مهلة الانتظار، بداية الإزاحة من، احفظ النتيجة في.")
            bp.ensure_end()
            self.pos += 1
        if base is None or target is None:
            raise self.error(line, "طلب تلغرام يحتاج «بداية الطلب من» و«احفظ النتيجة في».")
        n = lambda kind, **a: node(kind, line, **a)  # noqa: E731
        url = n("binop", op="+", left=base,
                right=n("literal", value="/getUpdates?timeout="))
        url = n("binop", op="+", left=url,
                right=timeout or n("literal", value=20))
        if offset is not None:
            url = n("binop", op="+", left=url,
                    right=n("literal", value="&offset="))
            url = n("binop", op="+", left=url, right=offset)
        fetched = n("fetch", url=url)
        parsed = n("method_call", method="حلّل", obj="البيانات",
                   args=[fetched])
        return n("assign", name=target, value=parsed)

    def parse_statement(self):
        line = self.current()
        if line.head("نقطة", "توقف"):
            # نقطة توقف للمصحّح (rumh debug): بلا خطّاف تصحيح لا تفعل
            # شيئاً وقت التنفيذ بالمفسّر؛ المترجم الأصلي لا يدعمها بعد.
            if len(line.tokens) != 2:
                raise self.error(
                    line, "اكتب «نقطة توقف» وحدها في سطرها.")
            self.pos += 1
            return node("breakpoint", line)
        if (len(line.tokens) > 3
                and line.tokens[0].norm in {
                    normalize(w) for w in "أريد أود أرجو".split()}
                and line.tokens[1].norm == normalize("أن")
                and line.tokens[2].norm in {
                    normalize(w) for w in "تعد تعدّ ترحب".split()}):
            self.pos += 1
            p = self._expr(line)
            p.pos = 3
            p.accept("لي")
            n = lambda kind, **a: node(kind, line, **a)  # noqa: E731
            if line.tokens[2].norm in {normalize("تعد"),
                                       normalize("تعدّ")}:
                p.expect("من", hint="اكتب: أريد أن تعد لي من 1 إلى 5.")
                start = p.parse_additive()
                p.expect("إلى", hint="اكتب: أريد أن تعد لي من 1 إلى 5.")
                end = p.parse_additive()
                p.ensure_end()
                return n("for_range", name="رقم", start=start, end=end,
                         body=[n("print",
                                 values=[n("name", name="رقم")])])
            # ترحب بـX: مرحباً + اسم التلميذ/قيمة الاسم
            tok = p.peek()
            if tok is None:
                raise self.error(line, "اكتب: أريد أن ترحب بالتلميذ.")
            p.pos += 1
            target = tok.text
            if target.startswith("بـ"):
                target = target[2:]
            elif target.startswith("ب") and len(target) > 1:
                target = target[1:]
            p.ensure_end()
            greeting = n("binop", op="+",
                         left=n("literal", value="مرحباً "),
                         right=n("field", field="الاسم", obj=target))
            return n("print", values=[greeting])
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
        if line.head("أنشئ", "بطاقة"):
            return self._parse_card_block(line)
        if line.head("اطلب", "من", "تلغرام"):
            return self._parse_telegram_request(line)
        if line.head("أرسل") or line.head("خزّن") \
                or line.head("احذف") or line.head("أضف"):
            stmt = self._try_library_statement(line)
            if stmt is not None:
                return stmt
        if line.head("وإلا") or line.head("نهاية") or line.head("عندما"):
            raise self.error(
                line, "هذا السطر ليست له كتلة مفتوحة قبله: «" + line.raw.strip() + "». راجع «نهاية الشرط/التكرار/الدالة» و«وإلا»."
            )
        self.pos += 1
        p = self._expr(line)
        n = lambda kind, **a: node(kind, line, **a)  # noqa: E731
        if p.accept("اجعل", "لون", "النص") or p.accept("لون", "النص"):
            cname = p.expect_name("اسم اللون")
            p.ensure_end()
            return n("setcolor", color=COLORS.get(cname, 0))
        if p.accept("اجعل"):
            name = p.expect_name("الهدف بعد «اجعل»")
            chain = p._idafa_chain(name)
            if chain is None:
                p.accept("هو") or p.accept("هي")
            value = p.parse()
            p.ensure_end()
            if chain is not None:
                return n("set_field", field=chain.args["field"],
                         obj=chain.args["obj"], value=value)
            return n("assign", name=name, value=value)
        if p.accept("استخرج"):
            field = p.expect_name("اسم الحقل بعد «استخرج»")
            p.expect("من", hint="اكتب: استخرج الحقل من البطاقة.")
            obj = p.expect_name("اسم البطاقة")
            alias = field
            if p.accept("باسم"):
                alias = p.expect_name("الاسم الجديد")
            p.ensure_end()
            return n("assign", name=alias,
                     value=n("field", field=field, obj=obj))
        if p.accept("اجلب", "محتوى"):
            url = p.parse_before_prep("واحفظ")
            p.expect("واحفظ", "الناتج", "في",
                     hint="اكتب: اجلب محتوى الرابط واحفظ الناتج في الاسم.")
            name = p.expect_name("اسم الناتج")
            p.ensure_end()
            return n("assign", name=name, value=n("fetch", url=url))
        if p.accept("اقرأ"):
            value = p.parse_before_prep("بصيغة")
            p.expect("بصيغة", "جيسون", "واحفظ", "البيانات", "في",
                     hint="اكتب: اقرأ النص بصيغة جيسون واحفظ البيانات في الاسم.")
            name = p.expect_name("اسم البيانات")
            p.ensure_end()
            return n("assign", name=name,
                     value=n("method_call", method="حلّل",
                             obj="البيانات", args=[value]))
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
            p.accept("بمقدار")  # زد العداد 1 جملة أبسط (2.9.0)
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
            p.no_and = True
            values = [p.parse()]
            while p.accept("ثم") or p.accept("و"):
                values.append(p.parse())
            color = 0
            if not p.at_end():
                w = p.peek().text if p.peek() else ""
                if w in COLOR_FORMS:
                    p.pos += 1; color = COLORS[COLOR_FORMS[w]]
                elif p.accept("بلون"):
                    color = COLORS.get(p.expect_name("اسم اللون"), 0)
            p.ensure_end()
            return n("print", values=values, color=color)
        if p.accept("اسأل"):
            numeric = p.accept("عن", "عدد")
            prompt = p.expect_string(
                "اكتب السؤال بين « »: اسأل «ما اسمك؟» وضع الجواب في الاسم."
            )
            if not p.accept("وضع", "الجواب", "في"):
                p.expect("في", hint="اكتب: اسأل «ما اسمك؟» في الاسم، "
                                    "أو وضع الجواب في اسم المتغير.")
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
            value = p.parse_before_prep("إلى")
            p.expect("إلى", hint="اكتب: أضف القيمة إلى القائمة.")
            if p.accept("ملف"):
                path = self._path_expr(p, line)
                p.ensure_end()
                return n("append_file", value=value, path=path)
            name = p.expect_name("اسم القائمة")
            p.ensure_end()
            return n("list_append", name=name, value=value)
        if p.accept("احذف"):
            value = p.parse_before_prep("من")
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
            value = p.parse_before_prep("في")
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
        if line.head("أرسل"):
            saved = p.pos
            try:
                p.accept("أرسل")
                value = p.parse_before_prep("إلى")
                p.expect("إلى")
                target = p.parse_before_prep("عبر")
                if p.accept("عبر", "تلغرام", "من"):
                    base = p.parse()
                    p.ensure_end()
                    card = n("card", pairs=[("chat_id", target),
                                            ("text", value)])
                    url = n("binop", op="+", left=base,
                            right=n("literal", value="/sendMessage"))
                    return n("send", value=n("to_json", value=card),
                             url=url)
                p.pos = saved
                p.accept("أرسل")
                value = p.parse_before_prep("إلى")
                p.expect("إلى")
                url = p.parse_before_prep("بصيغة")
                if p.accept("بصيغة", "جيسون"):
                    p.ensure_end()
                    return n("send", value=n("to_json", value=value),
                             url=url)
                p.pos = saved
            except RumhSyntaxError:
                p.pos = saved
        if p.accept("أرسل"):
            value = p.parse_before_prep("إلى")
            p.expect("إلى", hint="اكتب: أرسل النص إلى «https://example.com».")
            url = p.parse_additive()
            p.ensure_end()
            return n("send", value=value, url=url)
        # جملة اسمية طبيعية (2.9.0): الاسم هو «يوسف» / عمر
        # التلميذ هو 16 — بلا حذف كلمة مفتاحية، ترتيب عربي واضح.
        if len(line.tokens) > 2 and line.tokens[1].norm in {
                normalize("هو"), normalize("هي")} \
                and line.tokens[0].norm not in _STATEMENT_STARTERS:
            name = p.expect_name("اسم المتغير")
            p.pos += 1  # هو/هي
            value = p.parse()
            p.ensure_end()
            return n("assign", name=name, value=value)
        if len(line.tokens) > 3 and line.tokens[2].norm in {
                normalize("هو"), normalize("هي")} \
                and line.tokens[0].norm not in _STATEMENT_STARTERS:
            name = p.expect_name("اسم الحقل")
            chain = p._idafa_chain(name)
            if chain is not None and p.accept("هو") or chain is not None and p.accept("هي"):
                value = p.parse()
                p.ensure_end()
                return n("set_field", field=chain.args["field"],
                         obj=chain.args["obj"], value=value)
            p.pos = 0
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
        p.expect("خادم")
        # خادم آمن على المنفذ 8443 بشهادة «شهادة.pem» ومفتاح «مفتاح.pem»
        secure = p.accept("آمن")
        p.expect("على", "المنفذ",
                 hint="اكتب: خادم على المنفذ 8000، أو خادم آمن على "
                      "المنفذ 8443 بشهادة «شهادة.pem» ومفتاح «مفتاح.pem».")
        port = p.parse_additive()
        cert = key = None
        if secure:
            p.expect("بشهادة",
                     hint="الخادم الآمن يحتاج شهادة ومفتاح: خادم آمن على "
                          "المنفذ 8443 بشهادة «شهادة.pem» "
                          "ومفتاح «مفتاح.pem».")
            cert = p.parse_additive()
            p.expect("ومفتاح",
                     hint="الخادم الآمن يحتاج مفتاحاً بعد الشهادة: "
                          "بشهادة «شهادة.pem» ومفتاح «مفتاح.pem».")
            key = p.parse_additive()
        p.ensure_end()
        self.pos += 1
        routes, fallback = [], None
        while True:
            nxt = self.current()
            if nxt is None:
                raise self.error(line, "نسيتَ «نهاية الخادم» لإغلاق هذه الكتلة.")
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
                rp.expect("أرجع", hint="اكتب: وإلا أرجع «غير موجود».")
                fallback = rp.parse()
                rp.ensure_end()
            else:
                raise self.error(
                    nxt, "داخل الخادم اكتب: عند طلب «/» أرجع القيمة.")
            self.pos += 1
        self.expect_end("الخادم", line)
        return node("server", line, port=port, routes=routes,
                    fallback=fallback, secure=secure, cert=cert, key=key)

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
                "«مزخرفة» يجب أن تأتي قبل تعريف «دالة» مباشرة.")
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
            raise self.error(line, "نسيتَ «وإذا وقع خطأ» بعد «حاول».")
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
                    opener, "نسيتَ «نهاية المطابقة» لإغلاق هذه الكتلة.")
            if line.head("نهاية", "المطابقة"):
                if not cases:
                    raise self.error(
                        opener, "المطابقة تحتاج حالة «عندما» واحدة على الأقل.")
                self.pos += 1
                break
            if seen_else:
                raise self.error(
                    line, "«وإلا» يجب أن تكون آخر حالة في المطابقة.")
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
                raise self.error(line, "نسيتَ «نهاية الصنف» لإغلاق هذه الكتلة.")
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
            f"لا أعرف الاسم «{name}». أضف متغيراً باسم «{name}» أولاً، أو عرّفه بـ«اجعل {name} ...» قبل أن تستعمله.",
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
        "الواجهة": "gui",
        "الصورة": "image",
        "الصوت": "audio",
    })
    return _LIBRARIES


class _RumhLibError(Exception):
    """خطأ مكتبة وسائط برسالة عربية؛ يحوّله الإرسال إلى RumhRuntimeError
    برقم سطر المصدر (نفس نمط أخطاء القاعدة والمقابس)."""


_MEDIA_DIACRITICS = None  # يُبنى عند أول استعمال (re مستورد أصلاً في الملف)


def _media_norm(word):
    """نفس normalize() في المفسّر: بلا حركات/شدة، والهمزات موحّدة.
    مكرّرة هنا حتى يبقى هذا الجزء مكتفياً بذاته عند اللصق."""
    global _MEDIA_DIACRITICS
    if _MEDIA_DIACRITICS is None:
        import re as _re
        _MEDIA_DIACRITICS = _re.compile(r"[ً-ٰٟـ]")
    hamza = {"أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و", "ئ": "ي"}
    return "".join(hamza.get(ch, ch)
                   for ch in _MEDIA_DIACRITICS.sub("", str(word)))


# ألوان عربية جاهزة (المفتاح مطبّع: أسود ← اسود) أو «#rrggbb» أو [r, g, b]
_MEDIA_COLORS = {
    "اسود": (0, 0, 0), "ابيض": (255, 255, 255), "احمر": (255, 0, 0),
    "اخضر": (0, 200, 0), "ازرق": (0, 0, 255), "اصفر": (255, 255, 0),
    "رمادي": (128, 128, 128), "برتقالي": (255, 128, 0),
    "بنفسجي": (128, 0, 255), "وردي": (255, 105, 180),
    "بني": (139, 69, 19), "سماوي": (0, 191, 255),
}


def _media_color(value):
    """لون رُمح ← (r, g, b): اسم عربي، أو #rgb/#rrggbb، أو قائمة [r,g,b]."""
    if isinstance(value, (list, tuple)) and len(value) == 3:
        try:
            return tuple(max(0, min(255, int(c))) for c in value)
        except (TypeError, ValueError):
            pass
    text = str(value).strip()
    named = _MEDIA_COLORS.get(_media_norm(text))
    if named is not None:
        return named
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        if len(digits) == 6:
            try:
                return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                pass
    raise _RumhLibError(
        f"اللون «{value}» غير معروف. الألوان: أسود، أبيض، أحمر، أخضر، "
        "أزرق، أصفر، رمادي، برتقالي، بنفسجي، وردي، بني، سماوي، "
        "أو صيغة #rrggbb مثل #ff8800.")


def _media_int(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _RumhLibError(f"{what} يجب أن يكون عدداً، لا «{value}».")
    return int(value)


def _media_need(args, count, usage):
    if len(args) != count:
        raise _RumhLibError(
            f"هذه الدالة تستقبل {count} وسائط وأنت أعطيتها {len(args)}. "
            f"اكتب مثل: {usage}")


# ------------------------------------------------------- تشكيل العربية
# أشكال عرض (معزول، أخير، أول، وسط) + لا-ألف + ترتيب بصري
# مبسّط للمقاطع العربية/اللاتينية. حدّ: ليس UAX#9 كاملاً.
_AR_FORMS = {0x0621:(0xFE80,0,0,0), 0x0622:(0xFE81,0xFE82,0,0), 0x0623:(0xFE83,0xFE84,0,0), 0x0624:(0xFE85,0xFE86,0,0), 0x0625:(0xFE87,0xFE88,0,0), 0x0626:(0xFE89,0xFE8A,0xFE8B,0xFE8C), 0x0627:(0xFE8D,0xFE8E,0,0), 0x0628:(0xFE8F,0xFE90,0xFE91,0xFE92), 0x0629:(0xFE93,0xFE94,0,0), 0x062A:(0xFE95,0xFE96,0xFE97,0xFE98), 0x062B:(0xFE99,0xFE9A,0xFE9B,0xFE9C), 0x062C:(0xFE9D,0xFE9E,0xFE9F,0xFEA0), 0x062D:(0xFEA1,0xFEA2,0xFEA3,0xFEA4), 0x062E:(0xFEA5,0xFEA6,0xFEA7,0xFEA8), 0x062F:(0xFEA9,0xFEAA,0,0), 0x0630:(0xFEAB,0xFEAC,0,0), 0x0631:(0xFEAD,0xFEAE,0,0), 0x0632:(0xFEAF,0xFEB0,0,0), 0x0633:(0xFEB1,0xFEB2,0xFEB3,0xFEB4), 0x0634:(0xFEB5,0xFEB6,0xFEB7,0xFEB8), 0x0635:(0xFEB9,0xFEBA,0xFEBB,0xFEBC), 0x0636:(0xFEBD,0xFEBE,0xFEBF,0xFEC0), 0x0637:(0xFEC1,0xFEC2,0xFEC3,0xFEC4), 0x0638:(0xFEC5,0xFEC6,0xFEC7,0xFEC8), 0x0639:(0xFEC9,0xFECA,0xFECB,0xFECC), 0x063A:(0xFECD,0xFECE,0xFECF,0xFED0), 0x0641:(0xFED1,0xFED2,0xFED3,0xFED4), 0x0642:(0xFED5,0xFED6,0xFED7,0xFED8), 0x0643:(0xFED9,0xFEDA,0xFEDB,0xFEDC), 0x0644:(0xFEDD,0xFEDE,0xFEDF,0xFEE0), 0x0645:(0xFEE1,0xFEE2,0xFEE3,0xFEE4), 0x0646:(0xFEE5,0xFEE6,0xFEE7,0xFEE8), 0x0647:(0xFEE9,0xFEEA,0xFEEB,0xFEEC), 0x0648:(0xFEED,0xFEEE,0,0), 0x0649:(0xFEEF,0xFEF0,0,0), 0x064A:(0xFEF1,0xFEF2,0xFEF3,0xFEF4), 0x067E:(0xFB56,0xFB57,0xFB58,0xFB59), 0x0686:(0xFB7A,0xFB7B,0xFB7C,0xFB7D), 0x06A4:(0xFB6A,0xFB6B,0xFB6C,0xFB6D), 0x06A9:(0xFB8E,0xFB8F,0xFB90,0xFB91), 0x06AF:(0xFB92,0xFB93,0xFB94,0xFB95), 0x06CC:(0xFBFC,0xFBFD,0xFBFE,0xFBFF)}


def _ar_mark(cp):
    return (0x64B <= cp <= 0x65F or cp == 0x670
            or 0x6D6 <= cp <= 0x6DC or 0x6DF <= cp <= 0x6E4
            or cp in (0x6E7, 0x6E8) or 0x6EA <= cp <= 0x6ED)


def _ar_can_back(cp):
    if cp in (0x640, 0x200D):
        return True
    forms = _AR_FORMS.get(cp)
    return bool(forms and forms[1])


def _ar_can_fwd(cp):
    if cp in (0x640, 0x200D):
        return True
    forms = _AR_FORMS.get(cp)
    return bool(forms and forms[2])


def _shape_rtl_run(cps):
    """مقطع عربي منطقي ← وحدات بصرية معكوسة (حرف + حركاته)."""
    units = []
    for i, cp in enumerate(cps):
        if cp in (0x200C, 0x200D):
            continue
        if _ar_mark(cp) and units:
            units[-1].append(cp)
            continue
        join_prev = False
        for j in range(i - 1, -1, -1):
            if _ar_mark(cps[j]):
                continue
            if cps[j] != 0x200C:
                join_prev = _ar_can_fwd(cps[j]) and _ar_can_back(cp)
            break
        next_i = None
        for j in range(i + 1, len(cps)):
            if _ar_mark(cps[j]):
                continue
            if cps[j] != 0x200C:
                next_i = j
            break
        join_next = (next_i is not None and _ar_can_fwd(cp)
                     and _ar_can_back(cps[next_i]))
        if cp == 0x644 and next_i is not None \
                and cps[next_i] in (0x627, 0x622, 0x623, 0x625):
            lig = {0x627: (0xFEFB, 0xFEFC), 0x622: (0xFEF5, 0xFEF6),
                   0x623: (0xFEF7, 0xFEF8),
                   0x625: (0xFEF9, 0xFEFA)}[cps[next_i]][join_prev]
            units.append([lig])  # حركات ما بينهما تلتصق لاحقاً
            cps[next_i] = -1  # الألف ابتُلعت في الرباط
            continue
        if cp == -1:
            continue
        forms = _AR_FORMS.get(cp)
        if forms:
            form = 3 if join_prev and join_next else \
                1 if join_prev else 2 if join_next else 0
            shaped = forms[form] or forms[0] or cp
        else:
            shaped = cp
        units.append([shaped])
    return [cp for unit in reversed(units) for cp in unit]


def _shape_visual(text):
    """نص منطقي ← نص بصري جاهز للرسم من اليسار لليمين."""
    cps = [ord(ch) for ch in str(text)]

    def classify(cp):
        if (0x600 <= cp <= 0x6FF and not 0x660 <= cp <= 0x669
                and not 0x6F0 <= cp <= 0x6F9) \
                or 0x750 <= cp <= 0x77F or 0x8A0 <= cp <= 0x8FF \
                or 0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFF:
            return 1
        if cp < 0x600 and chr(cp).isalnum() or cp >= 0xC0 \
                and not 0x600 <= cp <= 0x8FF \
                or 0x660 <= cp <= 0x669 or 0x6F0 <= cp <= 0x6F9:
            return 2
        return 0

    cls = [classify(cp) for cp in cps]
    base = next((c for c in cls if c), 2)
    for i in range(len(cps)):
        if not cls[i]:
            prev = next((cls[j] for j in range(i - 1, -1, -1)
                         if cls[j]), 0)
            nxt = next((cls[j] for j in range(i + 1, len(cps))
                        if cls[j]), 0)
            cls[i] = prev if prev and prev == nxt else base
    runs = []
    for i in range(len(cps)):
        if i == 0 or cls[i] != cls[i - 1]:
            runs.append([cls[i], i, i + 1])
        else:
            runs[-1][2] = i + 1
    if base == 1:
        runs.reverse()
    out = []
    for kind, a, b in runs:
        if kind == 1:
            out.extend(_shape_rtl_run(cps[a:b]))
        else:
            out.extend(cps[a:b])
    return "".join(chr(cp) for cp in out)


# ---------------------------------------------------------------- الواجهة
# SDL2 بـctypes مباشرة (بلا pygame). النوافذ مقبضات صحيحة كما في القاعدة.

def _sdl_load(state):
    """حمّل SDL2 وهيّئه مرة واحدة؛ خطأ عربي واضح إن غابت المكتبة."""
    if state.get("sdl_ready"):
        return state["sdl"]
    import ctypes
    import ctypes.util
    lib = state.get("sdl")
    if lib is None:
        candidates = ["libSDL2-2.0.so.0", "libSDL2.so",
                      ctypes.util.find_library("SDL2")]
        for name in candidates:
            if not name:
                continue
            try:
                lib = ctypes.CDLL(name)
                break
            except OSError:
                continue
        if lib is None:
            raise _RumhLibError(
                "مكتبة SDL2 لم نجدها، وهي لازمة لمكتبة الواجهة. "
                "ثبّتها مثل: sudo apt install libsdl2-2.0-0 "
                "ثم عاود المحاولة.")
        lib.SDL_CreateWindow.restype = ctypes.c_void_p
        lib.SDL_CreateRenderer.restype = ctypes.c_void_p
        lib.SDL_GetError.restype = ctypes.c_char_p
        lib.SDL_GetKeyName.restype = ctypes.c_char_p
        lib.SDL_GetKeyName.argtypes = [ctypes.c_int]
        state["sdl"] = lib
    if lib.SDL_Init(0x00000020) != 0:  # SDL_INIT_VIDEO
        raise _RumhLibError(
            "لم أستطع تهيئة SDL2: "
            + (lib.SDL_GetError() or b"").decode("utf-8", "replace"))
    state["sdl_ready"] = True
    return lib


def _gui_window(state, handle):
    if isinstance(handle, bool) or not isinstance(handle, (int, float)):
        raise _RumhLibError("مقبض النافذة يجب أن يكون العدد الذي أعاده افتح.")
    win = state.get("windows", {}).get(int(handle))
    if win is None:
        raise _RumhLibError("هذا مقبض النافذة غير مفتوح أو أُغلق.")
    return win  # (window, renderer)


def _gui_set_color(state, renderer, color):
    r, g, b = _media_color(color)
    state["sdl"].SDL_SetRenderDrawColor(renderer, r, g, b, 255)


def _gui_text(state, renderer, text, x, y, color):
    """ارسم نصاً بـFreeType إن وُجد مع خط عربي، وإلا مربعات بديلة.

    النص يُشكَّل عربياً (أشكال عرض ووصل ولا-ألف) ويُرتَّب بصرياً
    بترتيب مبسّط للمقاطع، ثم يُرسم من اليسار لليمين. الحجم ثابت
    24 بكسل. إن غاب FreeType أو الخط تُرسم مربعات مفرّغة بعدد
    الحروف مكان النص (لا خطأ)."""
    import ctypes
    sdl = state["sdl"]
    _gui_set_color(state, renderer, color)
    face = _freetype_face(state)
    if face is None:
        for i, ch in enumerate(text):
            if ch == " ":
                continue
            rect = (ctypes.c_int * 4)(x + i * 12, y, 10, 16)
            sdl.SDL_RenderDrawRect(renderer, rect)
        return
    ft = state["ft"]
    size = 24
    ft.FT_Set_Pixel_Sizes(face, 0, size)
    order = _shape_visual(text)
    pen_x = x
    points = []
    for ch in order:
        if ft.FT_Load_Char(face, ord(ch), 4) != 0:  # FT_LOAD_RENDER
            pen_x += size // 2
            continue
        # إزاحات بنى FreeType المستقرة على 64 بت (مُتحقق منها تجريبياً):
        # face->glyph عند 152، وداخل glyph: advance عند 128،
        # bitmap عند 152 (rows/width/pitch/buffer)، left/top عند 192/196.
        glyph = ctypes.c_void_p.from_address(face + 152).value
        advance = ctypes.c_long.from_address(glyph + 128).value >> 6
        rows = ctypes.c_uint.from_address(glyph + 152).value
        width = ctypes.c_uint.from_address(glyph + 156).value
        pitch = ctypes.c_int.from_address(glyph + 160).value
        buf = ctypes.c_void_p.from_address(glyph + 168).value
        left = ctypes.c_int.from_address(glyph + 192).value
        top = ctypes.c_int.from_address(glyph + 196).value
        if buf and 0 < rows <= 200 and 0 < width <= 200:
            data = ctypes.string_at(buf, abs(pitch) * rows)
            base_y = y + size - top  # y أعلى النص، والخط القاعدي أسفله
            for row in range(rows):
                line = data[row * abs(pitch):row * abs(pitch) + width]
                for col, alpha in enumerate(line):
                    if alpha > 90:
                        points.append((pen_x + left + col, base_y + row))
        pen_x += advance if advance > 0 else size // 2
    if points:
        arr = (ctypes.c_int * (2 * len(points)))(
            *[v for pt in points for v in pt])
        sdl.SDL_RenderDrawPoints(renderer, arr, len(points))


def _freetype_face(state):
    """وجه FreeType بخط عربي إن أمكن، وإلا None (مربعات بديلة)."""
    if "ft_face" in state:
        return state["ft_face"]
    import ctypes
    import ctypes.util
    import glob
    import os
    state["ft_face"] = None
    lib = None
    for name in ("libfreetype.so.6", ctypes.util.find_library("freetype")):
        if not name:
            continue
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    if lib is None:
        return None
    fonts = []
    if os.environ.get("RUMH_FONT"):
        fonts.append(os.environ["RUMH_FONT"])
    for pattern in (
            "/usr/share/fonts/**/NotoNaskhArabic-Regular.ttf",
            "/usr/share/fonts/**/NotoSansArabic-Regular.ttf",
            "/usr/share/fonts/**/*Arabic*Regular*.ttf",
            "/usr/share/fonts/**/DejaVuSans.ttf",
            "/usr/share/fonts/**/LiberationSans-Regular.ttf"):
        fonts.extend(sorted(glob.glob(pattern, recursive=True)))
    ft_lib = ctypes.c_void_p()
    if lib.FT_Init_FreeType(ctypes.byref(ft_lib)) != 0:
        return None
    for path in fonts:
        face = ctypes.c_void_p()
        if lib.FT_New_Face(ft_lib, path.encode("utf-8"), 0,
                           ctypes.byref(face)) == 0 and face.value:
            state["ft"] = lib
            state["ft_lib"] = ft_lib  # إبقاء المراجع حيّة
            state["ft_face"] = face.value
            return state["ft_face"]
    return None


def _gui_call(state, method, args):
    import ctypes
    import time as _time
    m = _media_norm(method)
    if m in ("انتظر", "توقف", "نام"):
        _media_need(args, 1, "توقف من الواجهة عند 500")
        ms = max(0, min(3_600_000, _media_int(args[0], "مدة الانتظار")))
        if state.get("sdl_ready"):
            state["sdl"].SDL_Delay(ms)
        else:  # الانتظار وحده لا يفرض تحميل SDL
            _time.sleep(ms / 1000.0)
        return None
    if m == "شكل":  # شكّل/شكل: تشكيل وترتيب بصري بلا نافذة
        _media_need(args, 1, "شكّل من الواجهة عند «مرحبا»")
        return _shape_visual(str(args[0]))
    sdl = _sdl_load(state)
    if m == "افتح":
        _media_need(args, 3, "افتح من الواجهة عند «عنواني» و 640 و 480")
        width = _media_int(args[1], "عرض النافذة")
        height = _media_int(args[2], "ارتفاع النافذة")
        if not (1 <= width <= 10000 and 1 <= height <= 10000):
            raise _RumhLibError("عرض النافذة وارتفاعها يجب أن يكونوا بين 1 و10000.")
        centered = 0x2FFF0000  # SDL_WINDOWPOS_CENTERED
        window = sdl.SDL_CreateWindow(
            str(args[0]).encode("utf-8"), centered, centered,
            width, height, 4)  # SDL_WINDOW_SHOWN
        if not window:
            raise _RumhLibError(
                "لم أستطع نفتح النافذة: "
                + (sdl.SDL_GetError() or b"").decode("utf-8", "replace"))
        renderer = (sdl.SDL_CreateRenderer(window, -1, 6)  # مسرّع + vsync
                    or sdl.SDL_CreateRenderer(window, -1, 0))
        if not renderer:
            sdl.SDL_DestroyWindow(window)
            raise _RumhLibError(
                "لم أستطع نصاوب عارض النافذة: "
                + (sdl.SDL_GetError() or b"").decode("utf-8", "replace"))
        state.setdefault("windows", {})
        state["win_seq"] = state.get("win_seq", 0) + 1
        state["windows"][state["win_seq"]] = (window, renderer)
        return state["win_seq"]
    if m == "امسح":
        _media_need(args, 2, "امسح من الواجهة عند النافذة و «أسود»")
        _window, renderer = _gui_window(state, args[0])
        _gui_set_color(state, renderer, args[1])
        sdl.SDL_RenderClear(renderer)
        return None
    if m in ("ارسم_مستطيل", "رسم_مستطيل"):
        _media_need(args, 6, "ارسم_مستطيل من الواجهة عند النافذة و 10 و 10 و 100 و 50 و «أحمر»")
        _window, renderer = _gui_window(state, args[0])
        _gui_set_color(state, renderer, args[5])
        rect = (ctypes.c_int * 4)(
            _media_int(args[1], "موضع س"), _media_int(args[2], "موضع ص"),
            _media_int(args[3], "العرض"), _media_int(args[4], "الارتفاع"))
        sdl.SDL_RenderFillRect(renderer, rect)
        return None
    if m in ("ارسم_خط", "رسم_خط"):
        _media_need(args, 6, "ارسم_خط من الواجهة عند النافذة و 0 و 0 و 100 و 100 و «أبيض»")
        _window, renderer = _gui_window(state, args[0])
        _gui_set_color(state, renderer, args[5])
        sdl.SDL_RenderDrawLine(
            renderer, _media_int(args[1], "س1"), _media_int(args[2], "ص1"),
            _media_int(args[3], "س2"), _media_int(args[4], "ص2"))
        return None
    if m in ("ارسم_نص", "رسم_نص"):
        _media_need(args, 5, "ارسم_نص من الواجهة عند النافذة و «مرحبا» و 20 و 20 و «أصفر»")
        _window, renderer = _gui_window(state, args[0])
        _gui_text(state, renderer, str(args[1]),
                  _media_int(args[2], "موضع س"),
                  _media_int(args[3], "موضع ص"), args[4])
        return None
    if m == "اعرض":
        _media_need(args, 1, "اعرض من الواجهة عند النافذة")
        _window, renderer = _gui_window(state, args[0])
        sdl.SDL_RenderPresent(renderer)
        return None
    if m == "حدث":
        _media_need(args, 1, "حدث من الواجهة عند النافذة")
        _gui_window(state, args[0])  # تحقق من المقبض فقط؛ الطابور عام
        event = ctypes.create_string_buffer(56)  # sizeof(SDL_Event)
        for _ in range(128):  # تجاهل الأحداث غير المعروفة
            if not sdl.SDL_PollEvent(event):
                return "لاشيء"
            kind = ctypes.c_uint32.from_buffer(event, 0).value
            if kind == 0x100:  # SDL_QUIT
                return "إغلاق"
            if kind == 0x200 and event.raw[12] == 14:  # إغلاق النافذة
                return "إغلاق"
            if kind == 0x300:  # SDL_KEYDOWN: keysym.sym عند 20
                sym = ctypes.c_int32.from_buffer(event, 20).value
                name = (sdl.SDL_GetKeyName(sym) or b"").decode(
                    "utf-8", "replace")
                if not name and 32 <= sym < 127:
                    name = chr(sym)
                return f"مفتاح:{name}"
            if kind == 0x401:  # SDL_MOUSEBUTTONDOWN: x/y عند 20/24
                return "نقر:{}:{}".format(
                    ctypes.c_int32.from_buffer(event, 20).value,
                    ctypes.c_int32.from_buffer(event, 24).value)
            if kind == 0x400:  # SDL_MOUSEMOTION: x/y عند 20/24
                return "حركة:{}:{}".format(
                    ctypes.c_int32.from_buffer(event, 20).value,
                    ctypes.c_int32.from_buffer(event, 24).value)
        return "لاشيء"
    if m == "اغلق":  # أغلق/اغلق بعد التطبيع
        _media_need(args, 1, "أغلق من الواجهة عند النافذة")
        window, renderer = _gui_window(state, args[0])
        del state["windows"][int(args[0])]
        sdl.SDL_DestroyRenderer(renderer)
        sdl.SDL_DestroyWindow(window)
        if not state["windows"]:
            sdl.SDL_Quit()
            state["sdl_ready"] = False
        return None
    raise _RumhLibError(
        f"الدالة «{method}» من مكتبة «الواجهة» غير مدعومة بعد. "
        "المتوفر: افتح، امسح، ارسم_مستطيل، ارسم_خط، ارسم_نص، "
        "شكّل، اعرض، حدث، أغلق، انتظر.")


# ---------------------------------------------------------------- الصورة
# صورة = بطاقة {العرض، الارتفاع، النقاط: [[r,g,b], ...]} صفاً صفاً.
# القراءة: PPM (P6/P3، وP5/P2 رمادي) وBMP 24/32 وPNG وJPEG.
# الكتابة: .ppm (P6) أو .bmp (24 بت) أو .png حسب الامتداد.

def _image_check(image):
    """تحقق من بطاقة صورة وأعد (العرض، الارتفاع، النقاط) منقّاة."""
    if not isinstance(image, dict):
        raise _RumhLibError(
            "الصورة يجب أن تكون بطاقة فيها العرض والارتفاع والنقاط، "
            "مثل التي تعيدها اقرأ أو أنشئ من الصورة.")
    def pick(*keys):
        for key in keys:
            if key in image:
                return image[key]
        return None
    width = pick("العرض", "عرض")
    height = pick("الارتفاع", "ارتفاع")
    pixels = pick("النقاط", "نقاط")
    if width is None or height is None or pixels is None:
        raise _RumhLibError(
            "بطاقة الصورة تحتاج إلى معلومة: العرض والارتفاع والنقاط.")
    width = _media_int(width, "عرض الصورة")
    height = _media_int(height, "ارتفاع الصورة")
    if not (1 <= width <= 10000 and 1 <= height <= 10000) \
            or width * height > 40_000_000:
        raise _RumhLibError("أبعاد الصورة يجب أن تكون بين 1 و10000، وبحد أقصى 40 مليون نقطة.")
    if not isinstance(pixels, list) or len(pixels) != width * height:
        raise _RumhLibError(
            f"نقاط الصورة يجب أن يكونوا {width * height} نقطة "
            f"(العرض × الارتفاع)، ولقيت "
            f"{len(pixels) if isinstance(pixels, list) else 'شيئاً آخر'}.")
    clean = []
    for px in pixels:
        if not isinstance(px, (list, tuple)) or len(px) != 3:
            raise _RumhLibError("كل نقطة في الصورة يجب أن تكون قائمة [r, g, b].")
        try:
            clean.append([max(0, min(255, int(c))) for c in px])
        except (TypeError, ValueError):
            raise _RumhLibError("قيم نقطة الصورة يجب أن يكونوا أعداداً بين 0 و255.")
    return width, height, clean


def _image_dict(width, height, pixels):
    return {"العرض": width, "الارتفاع": height, "النقاط": pixels}


def _image_read_ppm(data, path):
    tokens = []
    pos = 0
    while len(tokens) < 4:  # النوع، العرض، الارتفاع، أقصى قيمة
        while pos < len(data) and data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":  # تعليق حتى آخر السطر
            while pos < len(data) and data[pos:pos + 1] not in b"\r\n":
                pos += 1
            continue
        start = pos
        while pos < len(data) and not data[pos:pos + 1].isspace():
            pos += 1
        if start == pos:
            break
        tokens.append(data[start:pos])
    if len(tokens) < 4:
        raise _RumhLibError(f"ملف الصورة «{path}» غير كامل (ترويسة PPM ناقصة).")
    magic = tokens[0].decode("ascii", "replace")
    try:
        width, height, maxval = (int(tokens[1]), int(tokens[2]),
                                 int(tokens[3]))
    except ValueError:
        raise _RumhLibError(f"ترويسة الصورة «{path}» غير صحيحة.")
    if not (1 <= width <= 10000 and 1 <= height <= 10000) \
            or width * height > 40_000_000 or not (1 <= maxval <= 65535):
        raise _RumhLibError(f"أبعاد الصورة «{path}» أو أقصى قيمتها غير صالحة.")
    channels = 1 if magic in ("P5", "P2") else 3
    count = width * height * channels
    if magic in ("P6", "P5"):  # ثنائي: بايت واحد فاصل بعد أقصى قيمة
        pos += 1
        raw = data[pos:]
        if maxval > 255:
            if len(raw) < count * 2:
                raise _RumhLibError(f"بيانات الصورة «{path}» ناقصة.")
            values = [((raw[i] << 8) | raw[i + 1]) * 255 // maxval
                      for i in range(0, count * 2, 2)]
        else:
            if len(raw) < count:
                raise _RumhLibError(f"بيانات الصورة «{path}» ناقصة.")
            values = [v * 255 // maxval for v in raw[:count]]
    elif magic in ("P3", "P2"):  # نصي
        try:
            nums = [int(t) for t in data[pos:].split()[:count]]
        except ValueError:
            raise _RumhLibError(f"بيانات الصورة «{path}» فيها قيمة ليست عدداً.")
        if len(nums) < count:
            raise _RumhLibError(f"بيانات الصورة «{path}» ناقصة.")
        values = [max(0, min(255, v * 255 // maxval)) for v in nums]
    else:
        raise _RumhLibError(
            f"نوع الصورة «{magic}» غير مدعوم: أقرأ PPM ‏(P6/P3) وBMP.")
    if channels == 1:
        pixels = [[v, v, v] for v in values]
    else:
        pixels = [values[i:i + 3] for i in range(0, count, 3)]
    return _image_dict(width, height, pixels)


def _image_read_bmp(data, path):
    import struct
    if len(data) < 54:
        raise _RumhLibError(f"ملف الصورة «{path}» غير كامل (BMP قصير جداً).")
    offset = struct.unpack_from("<I", data, 10)[0]
    width = struct.unpack_from("<i", data, 18)[0]
    raw_height = struct.unpack_from("<i", data, 22)[0]
    bpp = struct.unpack_from("<H", data, 28)[0]
    compression = struct.unpack_from("<I", data, 30)[0]
    height = abs(raw_height)
    if bpp not in (24, 32) or compression != 0:
        raise _RumhLibError(
            "أقرأ فقط BMP غير مضغوط بـ24 أو 32 بت لكل نقطة.")
    if not (1 <= width <= 10000 and 1 <= height <= 10000) \
            or width * height > 40_000_000:
        raise _RumhLibError(f"أبعاد الصورة «{path}» غير صالحة.")
    step = bpp // 8
    stride = ((width * step + 3) // 4) * 4  # صفوف BMP مكمّلة لـ4 بايتات
    if offset + stride * height > len(data):
        raise _RumhLibError(f"بيانات الصورة «{path}» ناقصة.")
    pixels = [None] * (width * height)
    for row in range(height):
        src_row = row if raw_height < 0 else height - 1 - row
        base = offset + src_row * stride
        for col in range(width):
            i = base + col * step  # BMP يخزّن BGR(A)
            pixels[row * width + col] = [data[i + 2], data[i + 1], data[i]]
    return _image_dict(width, height, pixels)


def _image_read_png(data, path):
    """PNG: أنواع لون 0/2/3/4/6، عمق 8/16 و1/2/4 للرمادي
    واللوحة، فلاتر الصفوف الخمسة، شفافية على أبيض.
    حدّ: لا تشابك Adam7."""
    import struct
    import zlib
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise _RumhLibError(f"الملف «{path}» ليس PNG صالحاً (التوقيع خاطئ).")
    pos = 8
    ihdr = None
    palette = []
    idat = bytearray()
    while pos + 12 <= len(data):
        clen = struct.unpack_from(">I", data, pos)[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + clen]
        if len(chunk) < clen:
            raise _RumhLibError(f"ملف PNG «{path}» مقطوع: قطعة ناقصة.")
        if ctype == b"IHDR" and clen >= 13:
            ihdr = struct.unpack(">IIBBBBB", chunk[:13])
        elif ctype == b"PLTE":
            palette = [list(chunk[i:i + 3])
                       for i in range(0, min(clen, 768) - 2, 3)]
        elif ctype == b"IDAT":
            idat += chunk
        elif ctype == b"IEND":
            break
        pos += 12 + clen
    if ihdr is None or not idat:
        raise _RumhLibError(f"ملف PNG «{path}» ينقصه الترويسة أو البيانات.")
    width, height, depth, color, _comp, _filt, interlace = ihdr
    if not (1 <= width <= 10000 and 1 <= height <= 10000) \
            or width * height > 40_000_000:
        raise _RumhLibError(f"أبعاد الصورة «{path}» غير صالحة.")
    if interlace:
        raise _RumhLibError(
            "PNG المتشابك (Adam7) غير مدعوم بعد: احفظه بلا تشابك.")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
    depth_ok = channels is not None and (
        depth in (1, 2, 4, 8, 16) if color in (0, 3)
        else depth in (8, 16))
    if not depth_ok:
        raise _RumhLibError("نوع لون أو عمق PNG هذا غير مدعوم.")
    if color == 3 and not palette:
        raise _RumhLibError("PNG باللوحة ينقصه اللوحة (PLTE).")
    row_bytes = (width * channels * depth + 7) // 8
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error:
        raise _RumhLibError(
            f"بيانات PNG «{path}» المضغوطة لم تُفكّ: الملف فاسد؟")
    if len(raw) < (row_bytes + 1) * height:
        raise _RumhLibError(f"بيانات الصورة «{path}» ناقصة.")
    bpp = max(1, (channels * depth + 7) // 8)
    rows = []
    prev = bytearray(row_bytes)
    for y in range(height):
        start = y * (row_bytes + 1)
        filt = raw[start]
        cur = bytearray(raw[start + 1:start + 1 + row_bytes])
        if filt > 4:
            raise _RumhLibError("فلتر صف PNG غير معروف.")
        for i in range(row_bytes):
            a = cur[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if filt == 1:
                cur[i] = (cur[i] + a) & 255
            elif filt == 2:
                cur[i] = (cur[i] + b) & 255
            elif filt == 3:
                cur[i] = (cur[i] + (a + b) // 2) & 255
            elif filt == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else \
                    b if pb <= pc else c
                cur[i] = (cur[i] + pred) & 255
        rows.append(cur)
        prev = cur
    pixels = []
    for row in rows:
        for x in range(width):
            if depth == 16:
                comp = [row[(x * channels + k) * 2]
                        for k in range(channels)]
            elif depth == 8:
                comp = list(row[x * channels:(x + 1) * channels])
            else:
                bit = x * depth
                value = (row[bit // 8] >> (8 - depth - bit % 8)) \
                    & ((1 << depth) - 1)
                comp = [value if color == 3
                        else value * 255 // ((1 << depth) - 1)]
            if color == 3:
                if comp[0] >= len(palette):
                    raise _RumhLibError("مؤشر لون PNG خارج اللوحة.")
                pixels.append(list(palette[comp[0]]))
            elif color == 0:
                pixels.append([comp[0]] * 3)
            elif color == 4:
                alpha = comp[1]
                gray = (comp[0] * alpha + 255 * (255 - alpha)) // 255
                pixels.append([gray] * 3)
            elif color == 6:
                alpha = comp[3]
                pixels.append([(comp[k] * alpha
                                + 255 * (255 - alpha)) // 255
                               for k in range(3)])
            else:
                pixels.append(comp[:3])
    return _image_dict(width, height, pixels)


def _image_write_png(width, height, pixels):
    """PNG ‏RGB بعمق 8، فلتر صفر، ضغط zlib."""
    import struct
    import zlib

    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))

    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for px in pixels[y * width:(y + 1) * width]:
            raw += bytes(px)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))



def _image_read_jpeg(data, path):
    """JPEG في المفسر عبر Pillow (تستعمل libjpeg نفسها تحتها،
    فالنقاط تطابق الأصلي). بلا Pillow خطأ عربي صريح: الأصلي
    يقرأ JPEG بـlibjpeg مباشرة بلا أي اعتماد Python."""
    try:
        from PIL import Image
    except ImportError:
        raise _RumhLibError(
            "قراءة JPEG في المفسر تحتاج مكتبة Pillow، وهي غير "
            "مثبتاش هنا. الملف التنفيذي الأصلي يقرأ JPEG بـlibjpeg "
            "مباشرة، أو حوّل الصورة PNG/PPM.")
    import io
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.mode == "CMYK":
                raise _RumhLibError(
                    "JPEG بـCMYK (4 مكونات) غير مدعوم بعد: "
                    "حوّله إلى RGB أولاً.")
            rgb = img.convert("RGB")
            width, height = rgb.size
            pixels = [list(px) for px in rgb.getdata()]
    except _RumhLibError:
        raise
    except Exception:
        raise _RumhLibError(
            f"الملف «{path}» ما شي JPEG صالح أو مقطوع: "
            "لم أستطع نفكّو.")
    if not (1 <= width <= 10000 and 1 <= height <= 10000) \
            or width * height > 40_000_000:
        raise _RumhLibError(
            "أبعاد الصورة يجب أن تكون بين 1 و10000، "
            "وبحد أقصى 40 مليون نقطة.")
    return _image_dict(width, height, pixels)

def _image_call(method, args):
    m = _media_norm(method)
    if m == "اقرا":  # اقرأ/اقرا بعد التطبيع
        _media_need(args, 1, "اقرأ من الصورة عند «صورة.ppm»")
        path = str(args[0])
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            raise _RumhLibError(
                f"لم أستطع قراءة الصورة «{path}»: تأكد أن الملف موجود.")
        if data[:2] == b"BM":
            return _image_read_bmp(data, path)
        if data[:4] == b"\x89PNG":
            return _image_read_png(data, path)
        if data[:2] == b"\xff\xd8":
            return _image_read_jpeg(data, path)
        if data[:1] == b"P":
            return _image_read_ppm(data, path)
        raise _RumhLibError(
            f"الملف «{path}» ليس صورة PPM أو BMP أو PNG أو JPEG معروفة.")
    if m == "اكتب":
        _media_need(args, 2, "اكتب من الصورة عند الصورة و «خارج.ppm»")
        width, height, pixels = _image_check(args[0])
        path = str(args[1])
        lower = path.lower()
        try:
            if lower.endswith(".ppm"):
                body = bytes(c for px in pixels for c in px)
                with open(path, "wb") as fh:
                    fh.write(f"P6\n{width} {height}\n255\n".encode("ascii"))
                    fh.write(body)
            elif lower.endswith(".png"):
                with open(path, "wb") as fh:
                    fh.write(_image_write_png(width, height, pixels))
            elif lower.endswith(".bmp"):
                import struct
                stride = ((width * 3 + 3) // 4) * 4
                pad = b"\x00" * (stride - width * 3)
                rows = []
                for row in range(height - 1, -1, -1):  # BMP من الأسفل
                    line = bytearray()
                    for r, g, b in pixels[row * width:(row + 1) * width]:
                        line += bytes((b, g, r))
                    rows.append(bytes(line) + pad)
                body = b"".join(rows)
                header = struct.pack(
                    "<2sIHHI", b"BM", 54 + len(body), 0, 0, 54)
                dib = struct.pack(
                    "<IiiHHIIiiII", 40, width, height, 1, 24, 0,
                    len(body), 2835, 2835, 0, 0)
                with open(path, "wb") as fh:
                    fh.write(header + dib + body)
            else:
                raise _RumhLibError(
                    "امتداد الصورة يجب أن يكون .ppm أو .bmp أو .png مثل «خارج.png».")
        except OSError:
            raise _RumhLibError(
                f"لم أستطع نكتب الصورة «{path}»: تأكد من المسار والصلاحيات.")
        return None
    if m == "انشي":  # أنشئ/انشئ بعد التطبيع (ئ ← ي)
        _media_need(args, 3, "أنشئ من الصورة عند 100 و 80 و «أزرق»")
        width = _media_int(args[0], "عرض الصورة")
        height = _media_int(args[1], "ارتفاع الصورة")
        if not (1 <= width <= 10000 and 1 <= height <= 10000) \
                or width * height > 40_000_000:
            raise _RumhLibError("أبعاد الصورة يجب أن تكون بين 1 و10000، وبحد أقصى 40 مليون نقطة.")
        color = list(_media_color(args[2]))
        return _image_dict(width, height,
                           [list(color) for _ in range(width * height)])
    if m == "رمد":  # رمّد/رمد بعد التطبيع
        _media_need(args, 1, "رمّد من الصورة عند الصورة")
        width, height, pixels = _image_check(args[0])
        gray = []
        for r, g, b in pixels:
            v = round(0.299 * r + 0.587 * g + 0.114 * b)
            gray.append([v, v, v])
        return _image_dict(width, height, gray)
    if m == "صغر":  # صغّر/صغر؛ يخدم لأي حجم (تصغيراً أو تكبيراً)
        _media_need(args, 3, "صغّر من الصورة عند الصورة و 50 و 50")
        width, height, pixels = _image_check(args[0])
        new_w = _media_int(args[1], "العرض الجديد")
        new_h = _media_int(args[2], "الارتفاع الجديد")
        if not (1 <= new_w <= 10000 and 1 <= new_h <= 10000) \
                or new_w * new_h > 40_000_000:
            raise _RumhLibError("أبعاد الصورة الجديدة يجب أن تكون بين 1 و10000، وبحد أقصى 40 مليون نقطة.")
        out = []
        for y in range(new_h):
            src_y = y * height // new_h  # أقرب جار
            for x in range(new_w):
                out.append(list(pixels[src_y * width + x * width // new_w]))
        return _image_dict(new_w, new_h, out)
    raise _RumhLibError(
        f"الدالة «{method}» من مكتبة «الصورة» غير مدعومة بعد. "
        "المتوفر: اقرأ، اكتب، أنشئ، رمّد، صغّر.")


# ---------------------------------------------------------------- الصوت
# نغمة: WAV ‏16 بت أحادي القناة 44100 هرتز، جيبية بخفوت في الطرفين.
# معلومات: بطاقة {التردد، القنوات، المدة بالثواني، العينات}.

def _sdl_audio_load(state):
    """حمّل SDL2 وهيّئ الصوت فقط (بلا فيديو) مرة واحدة."""
    import ctypes
    import ctypes.util
    lib = state.get("sdl")
    if lib is None:
        for name in ("libSDL2-2.0.so.0", "libSDL2.so",
                     ctypes.util.find_library("SDL2")):
            if not name:
                continue
            try:
                lib = ctypes.CDLL(name)
                break
            except OSError:
                continue
        if lib is None:
            raise _RumhLibError(
                "مكتبة SDL2 لم نجدها، وهي لازمة لتشغيل الصوت. "
                "ثبّتها مثل: sudo apt install libsdl2-2.0-0 "
                "ثم عاود المحاولة.")
        lib.SDL_CreateWindow.restype = ctypes.c_void_p
        lib.SDL_CreateRenderer.restype = ctypes.c_void_p
        lib.SDL_GetError.restype = ctypes.c_char_p
        lib.SDL_GetKeyName.restype = ctypes.c_char_p
        lib.SDL_GetKeyName.argtypes = [ctypes.c_int]
        state["sdl"] = lib
    if not state.get("sdl_audio_ready"):
        if lib.SDL_InitSubSystem(0x00000010) != 0:  # SDL_INIT_AUDIO
            raise _RumhLibError(
                "لم أستطع نهيّئ صوت SDL2: "
                + (lib.SDL_GetError() or b"").decode("utf-8", "replace"))
        state["sdl_audio_ready"] = True
    return lib


def _audio_play_s16(state, samples, channels, rate):
    """شغّل عينات S16 متداخلة عبر طابور SDL وانتظر نهايتها."""
    import ctypes
    import struct
    import time as _time
    sdl = _sdl_audio_load(state)
    spec = struct.pack("<iHBBHHIQQ", rate, 0x8010, channels, 0,
                       4096, 0, 0, 0, 0)  # S16SYS
    sdl.SDL_OpenAudioDevice.restype = ctypes.c_uint
    device = sdl.SDL_OpenAudioDevice(None, 0, spec, None, 0)
    if not device:
        raise _RumhLibError(
            "لم أستطع نفتح جهاز الصوت: "
            + (sdl.SDL_GetError() or b"").decode("utf-8", "replace"))
    try:
        if sdl.SDL_QueueAudio(device, samples, len(samples)) != 0:
            raise _RumhLibError("لم أستطع ندفع الصوت لطابور SDL.")
        sdl.SDL_PauseAudioDevice(device, 0)
        frames = len(samples) // (2 * channels)
        deadline = _time.time() + frames / rate + 10
        while sdl.SDL_GetQueuedAudioSize(device) > 0 \
                and _time.time() < deadline:
            _time.sleep(0.01)
    finally:
        sdl.SDL_CloseAudioDevice(device)
    return len(samples) // (2 * channels)


def _audio_call(state, method, args):
    import math as _math
    import struct
    import wave
    m = _media_norm(method)
    if m == "نغمة":
        _media_need(args, 3, "نغمة من الصوت عند «نغمة.wav» و 440 و 1")
        path = str(args[0])
        try:
            freq = float(args[1])
            seconds = float(args[2])
        except (TypeError, ValueError):
            raise _RumhLibError("تردد النغمة ومدتها يجب أن يكونوا عددين.")
        if not (1 <= freq <= 20000):
            raise _RumhLibError("تردد النغمة يجب أن يكون بين 1 و20000 هرتز.")
        if not (0 < seconds <= 600):
            raise _RumhLibError("مدة النغمة يجب أن تكون بين 0 و600 ثانية.")
        rate = 44100
        total = int(round(seconds * rate))
        fade = min(int(0.01 * rate), total // 2)  # خفوت 10 مللي ثانية
        frames = bytearray()
        for i in range(total):
            gain = 1.0
            if fade and i < fade:
                gain = i / fade
            elif fade and i >= total - fade:
                gain = (total - 1 - i) / fade
            sample = int(0.8 * 32767 * gain
                         * _math.sin(2 * _math.pi * freq * i / rate))
            frames += struct.pack("<h", sample)
        try:
            with wave.open(path, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(rate)
                wav.writeframes(bytes(frames))
        except (OSError, wave.Error):
            raise _RumhLibError(
                f"لم أستطع نكتب الصوت «{path}»: تأكد من المسار والصلاحيات.")
        return total
    if m == "معلومات":
        _media_need(args, 1, "معلومات من الصوت عند «نغمة.wav»")
        path = str(args[0])
        try:
            with wave.open(path, "rb") as wav:
                rate = wav.getframerate()
                channels = wav.getnchannels()
                total = wav.getnframes()
        except (OSError, wave.Error, EOFError):
            raise _RumhLibError(
                f"لم أستطع قراءة الصوت «{path}»: تأكد أنه ملف WAV موجود.")
        return {"التردد": rate, "القنوات": channels,
                "المدة": total / rate if rate else 0.0,
                "العينات": total}
    if m == "شغل":  # شغّل/شغل ملف WAV
        _media_need(args, 1, "شغّل من الصوت عند «نغمة.wav»")
        path = str(args[0])
        try:
            with wave.open(path, "rb") as wav:
                channels = wav.getnchannels()
                width = wav.getsampwidth()
                rate = wav.getframerate()
                frames = wav.readframes(wav.getnframes())
        except (OSError, wave.Error, EOFError):
            raise _RumhLibError(
                f"لم أستطع قراءة الصوت «{path}»: تأكد أنه ملف WAV موجود.")
        if channels not in (1, 2) or width not in (1, 2, 3, 4):
            raise _RumhLibError(
                "تشغيل WAV يدعم PCM بقناة أو قناتين فقط.")
        if width == 2:
            samples = frames
        else:
            out = bytearray()
            for i in range(0, len(frames) - width + 1, width):
                if width == 1:
                    value = (frames[i] - 128) * 256
                elif width == 3:
                    value = int.from_bytes(
                        frames[i:i + 3], "little", signed=True) >> 8
                else:
                    value = int.from_bytes(
                        frames[i:i + 4], "little", signed=True) >> 16
                out += struct.pack("<h", max(-32768, min(32767, value)))
            samples = bytes(out)
        return _audio_play_s16(state, samples, channels, rate)
    if m == "شغل_نغمة":  # شغّل_نغمة/شغل_نغمة تردد ومدة
        _media_need(args, 2, "شغّل_نغمة من الصوت عند 440 و 0.25")
        try:
            freq = float(args[0])
            seconds = float(args[1])
        except (TypeError, ValueError):
            raise _RumhLibError("تردد النغمة ومدتها يجب أن يكونوا عددين.")
        if not (1 <= freq <= 20000):
            raise _RumhLibError("تردد النغمة يجب أن يكون بين 1 و20000 هرتز.")
        if not (0 < seconds <= 600):
            raise _RumhLibError("مدة النغمة يجب أن تكون بين 0 و600 ثانية.")
        rate = 44100
        total = int(round(seconds * rate))
        fade = min(int(0.01 * rate), total // 2)
        frames = bytearray()
        for i in range(total):
            gain = 1.0
            if fade and i < fade:
                gain = i / fade
            elif fade and i >= total - fade:
                gain = (total - 1 - i) / fade
            sample = int(0.8 * 32767 * gain
                         * _math.sin(2 * _math.pi * freq * i / rate))
            frames += struct.pack("<h", sample)
        return _audio_play_s16(state, bytes(frames), 1, rate)
    raise _RumhLibError(
        f"الدالة «{method}» من مكتبة «الصوت» غير مدعومة بعد. "
        "المتوفر: نغمة، معلومات، شغّل، شغّل_نغمة.")


def _rumh_media_call(lib, method, args, state):
    """نقطة دخول المكتبات الثلاث؛ state قاموس حالة لكل مفسّر."""
    if lib == "الواجهة":
        return _gui_call(state, method, args)
    if lib == "الصورة":
        return _image_call(method, args)
    if lib == "الصوت":
        return _audio_call(state, method, args)
    raise _RumhLibError(f"المكتبة «{lib}» غير مدعومة هنا.")


def _rumh_media_dispatch(interp, nd, lib, method, args):
    """يحوّل _RumhLibError إلى RumhRuntimeError بسطر المصدر."""
    state = interp.__dict__.setdefault("_media_state", {})
    try:
        return _rumh_media_call(lib, method, args, state)
    except _RumhLibError as exc:
        error_type = globals().get("RumhRuntimeError")
        if error_type is not None:
            raise error_type(nd.line, str(exc), nd.raw) from exc
        raise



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
                 base_dir=None, program_args=None, debug_hook=None):
        # خطّاف المصحّح: None (الافتراضي) = بلا أي تغيير في السلوك.
        # إن وُجد يُنادى قبل تنفيذ كل تعليمة بـ(interp, node, env)،
        # وله أن يوقف التنفيذ برفع DebugQuit. debug_source مسار
        # الملف الجاري تنفيذه (يحدّثه الاستيراد) لتمييز الأسطر.
        self.debug_hook = debug_hook
        self.debug_source = None
        self.globals = Env()
        self.globals.define("وسائط_البرنامج", list(program_args or []))
        self.globals.define("آخر_قيمة", None)
        self.globals.define("آخر_اسم", None)
        self.input_fn = input_fn
        self.default_color = 0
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

    def _pattern_loader(self, base_dir, seen=None):
        """محمّل أنماط عبارات الملفات المستوردة لمحلّل المستورِد."""
        seen = set() if seen is None else seen

        def loader(path, alias, line):
            fake = Node("import_file", line.number, line.raw,
                        {"path": path, "alias": alias})
            saved = self.base_dir
            self.base_dir = base_dir
            try:
                resolved = self._resolve_import(fake, path)
            finally:
                self.base_dir = saved
            real = os.path.realpath(resolved)
            key = (real, alias or "")
            if key in seen:
                return []
            seen.add(key)
            with open(resolved, encoding="utf-8") as fh:
                source = fh.read()
            sub = Parser(source, pattern_loader=self._pattern_loader(
                os.path.dirname(resolved), seen))
            out = []
            for pat in sub.patterns:
                pat_alias = pat[5] if len(pat) > 5 else None
                if alias and pat_alias is None:
                    out.append(pat[:5] + (alias,))
                elif not alias:
                    out.append(pat)
                # عبارات باسم داخل المستورَد لا تظهر في فضاء الوحدة
            return out

        return loader

    # -- تشغيل
    def run(self, source: str):
        program = Parser(
            source,
            pattern_loader=self._pattern_loader(self.base_dir),
        ).parse_program()
        try:
            self.exec_block(program, self.globals)
        except _Return as ret:
            raise RumhRuntimeError(
                ret.line,
                "«أرجع» تعمل فقط داخل دالة. إذا أردت إيقاف "
                "البرنامج اكتب «أنهِ».",
                ret.raw)
        except (_Break, _Continue):
            raise RumhRuntimeError(
                1, "«اخرج» و«تابع» يعملان فقط داخل تكرار."
            )
        return self.globals

    def _tick(self, nd):
        self.steps += 1
        if self.steps > self.max_steps:
            raise RumhRuntimeError(
                nd.line,
                "توقف البرنامج: خطوات كثيرة جداً، ربما تكرار لا ينتهي. "
                "راجع شرط «طالما».",
                nd.raw,
            )

    def _runtime(self, nd, exc):
        """حوّل خطأ المضيف إلى رسالة عربية برقم السطر."""
        if isinstance(exc, RumhError):
            return exc
        if isinstance(exc, ZeroDivisionError):
            msg = "لا يمكن القسمة على صفر."
        elif isinstance(exc, IndexError):
            msg = "العنصر الذي طلبته غير موجود في القائمة. راجع الرقم."
        elif isinstance(exc, KeyError):
            msg = f"المعلومة {exc} غير موجودة في البطاقة."
        elif isinstance(exc, FileNotFoundError):
            msg = f"الملف غير موجود: {exc.filename or exc}."
        elif isinstance(exc, ValueError):
            msg = "قيمة لا تصلح هنا. راجع القيمة التي أعطيتها."
        elif isinstance(exc, TypeError):
            msg = "خلطت بين أنواع لا تتوافق. راجع أنواع القيم."
        else:
            msg = "وقع خطأ غير متوقع. راجع هذا السطر."
        return RumhRuntimeError(nd.line, msg, nd.raw)

    # -- تعليمات
    def exec_block(self, body, env):
        for stmt in body:
            self.exec_stmt(stmt, env)

    def exec_stmt(self, nd, env):
        self._tick(nd)
        if self.debug_hook is not None:
            self.debug_hook(self, nd, env)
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
                        "«ضعه فيها» تحتاج قائمة عيّنتها من قبل بـ«ضع».",
                        nd.raw)
                target = env.get(name, nd)
                if not isinstance(target, list):
                    raise RumhRuntimeError(
                        nd.line,
                        f"«{name}» ليست قائمة لأضيف فيها.",
                        nd.raw)
                target.append(env.get("آخر_قيمة", nd))
            elif kind == "set_dynamic":
                value = self.evaluate(a["value"], env)
                key = self.evaluate(a["key"], env)
                obj = env.get(a["obj"], nd)
                self._set_field(nd, obj, str(key), value)
                self._remember(env, value)
            elif kind == "set_field":
                value = self.evaluate(a["value"], env)
                obj = (self.evaluate(a["obj"], env)
                       if isinstance(a["obj"], Node)
                       else env.get(a["obj"], nd))
                self._set_field(nd, obj, a["field"], value)
            elif kind == "augment":
                current = env.get(a["name"], nd)
                delta = self.evaluate(a["value"], env)
                env.set(a["name"], current + a["sign"] * delta)
            elif kind == "setcolor":
                self.default_color = a.get("color", 0)
            elif kind == "print":
                values = [self.evaluate(v, env) for v in a["values"]]
                text = " ".join(format_value(v) for v in values)
                code = a.get("color", 0) or self.default_color
                if code and os.environ.get("NO_COLOR") is None and (
                        os.environ.get("RUMH_COLOR") == "1"
                        or sys.stdout.isatty()):
                    text = f"\033[{code}m{text}\033[0m"
                self.output_fn(text + "\n")
            elif kind == "ask":
                answer = self._ask(nd, a["prompt"])
                if a["numeric"]:
                    try:
                        answer = int(answer)
                    except (TypeError, ValueError):
                        raise RumhRuntimeError(
                            nd.line,
                            f"الجواب «{answer}» ليس عدداً صحيحاً.",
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
                            f"المزخرفة «{dec_name}» يجب أن ترجع دالة مغلفة.",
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
                raise _Return(value, nd.line, nd.raw)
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
                if kind == "list_remove" and isinstance(
                        target, (dict, RumhObject)):
                    # احذف المفتاح من البطاقة: حذف معلومة بمفتاح ديناميكي
                    key = str(self.evaluate(a["value"], env))
                    fields = (target if isinstance(target, dict)
                              else target.fields)
                    found = self._field_key(fields, key)
                    if found is None:
                        raise RumhRuntimeError(
                            nd.line,
                            f"المعلومة «{key}» غير موجودة في البطاقة. "
                            "تأكد منها قبل الحذف.", nd.raw)
                    del fields[found]
                elif not isinstance(target, list):
                    raise RumhRuntimeError(
                        nd.line, f"«{a['name']}» ليست قائمة.", nd.raw)
                elif kind == "list_append":
                    target.append(self.evaluate(a["value"], env))
                elif kind == "list_remove":
                    value = self.evaluate(a["value"], env)
                    if value not in target:
                        raise RumhRuntimeError(
                            nd.line,
                            "القيمة غير موجودة في القائمة. "
                            "تأكد منها قبل الحذف.",
                            nd.raw)
                    target.remove(value)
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
            elif kind == "breakpoint":
                pass  # التوقف حدث في خطّاف المصحّح قبل التنفيذ
            elif kind == "import_file":
                self._import_file(nd, env)
            elif kind == "server":
                self._serve(nd, env)
            elif kind == "use_library":
                libs = _load_libraries()
                if a["name"] not in libs:
                    raise RumhRuntimeError(
                        nd.line,
                        f"المكتبة «{a['name']}» غير معروفة. المكتبات: "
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
        except (_Return, _Break, _Continue, RumhError, DebugQuit):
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
                # أسماء عربية في locale غير UTF-8: جرّب بايتات UTF-8
                cand_b = cand.encode("utf-8", "surrogateescape")
                if os.path.isfile(cand_b):
                    return os.fsdecode(cand_b)
        raise RumhRuntimeError(
            nd.line,
            f"الملف المستورد «{path}» غير موجود. تأكد من الاسم والمسار.",
            nd.raw)

    def _path_value(self, path, env):
        if isinstance(path, Node):
            return str(self.evaluate(path, env))
        return path

    def _serve(self, nd, env):
        """خادم HTTP/HTTPS: طلب واحد في كل مرة، مسارات بأسماء عربية."""
        import http.server

        port = int(self.evaluate(nd.args["port"], env))
        secure = bool(nd.args.get("secure"))
        ssl_context = None
        if secure:
            import ssl
            cert = str(self.evaluate(nd.args["cert"], env))
            key = str(self.evaluate(nd.args["key"], env))
            if not os.path.isfile(cert):
                raise RumhRuntimeError(
                    nd.line,
                    f"ملف شهادة الخادم الآمن «{cert}» غير موجود. "
                    "تأكد من المسار، أو اصنع شهادة ومفتاحاً أولاً.",
                    nd.raw)
            if not os.path.isfile(key):
                raise RumhRuntimeError(
                    nd.line,
                    f"ملف مفتاح الخادم الآمن «{key}» غير موجود. "
                    "تأكد من المسار، أو اصنع شهادة ومفتاحاً أولاً.",
                    nd.raw)
            ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
            try:
                ssl_context.load_cert_chain(certfile=cert, keyfile=key)
            except (ssl.SSLError, OSError, ValueError) as exc:
                raise RumhRuntimeError(
                    nd.line,
                    "شهادة الخادم الآمن أو مفتاحه غير صالحة، أو "
                    f"المفتاح لا يطابق الشهادة: {exc}. تأكد أنهما "
                    "ملفا PEM صحيحان ومتطابقان.",
                    nd.raw)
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
                    body, ctype = "غير موجود", "text/plain; charset=utf-8"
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
                f"لم يستطع الخادم فتح المنفذ {port}: {exc}. "
                "ربما المنفذ مستعمل.",
                nd.raw)
        if ssl_context is not None:
            server.socket = ssl_context.wrap_socket(
                server.socket, server_side=True)
        self._server = server
        self.output_fn(
            f"الخادم {'الآمن ' if secure else ''}يعمل على المنفذ {port}\n")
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
                    nd.line, f"لم أستطع قراءة الملف المستورد: {exc}.", nd.raw)
            program = Parser(
                source,
                pattern_loader=self._pattern_loader(
                    os.path.dirname(resolved)),
            ).parse_program()
            module_env = Env(parent=self.globals)
            self._imported[real] = module_env
            self._import_stack.append(real)
            saved = self.base_dir
            saved_source = self.debug_source
            self.base_dir = os.path.dirname(resolved)
            self.debug_source = real
            try:
                self.exec_block(program, module_env)
            finally:
                self.base_dir = saved
                self.debug_source = saved_source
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
            nd.line, "هذه القيمة لا يمكن التكرار عليها بـ«لكل».", nd.raw)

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
                nd.line, "المولدات تحتاج نظاماً فيه fork.", nd.raw)
        down_r, down_w = os.pipe()
        up_r, up_w = os.pipe()
        sys.stdout.flush()
        sys.stderr.flush()
        sys.stdout.flush()
        pid = os.fork()
        if pid == 0:  # الابن: ينتظر أول طلب قبل تنفيذ الجسم
            self.debug_hook = None  # لا تصحيح داخل ابن المولد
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
                "«التالي» و«لكل» على مولد يحتاجان مولداً من دالة مولدة.",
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
                        "قوس في نص التنسيق لم يُغلق: اكتب {} أو {1}، "
                        "و{{ لقوس حرفي.", nd.raw)
                if idx < 0 or idx >= len(args):
                    raise RumhRuntimeError(
                        nd.line,
                        "وسائط «نسّق» لا تكفي لمواضع {} في النص.",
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
                    nd.line, f"«{a['parent']}» ليس صنفاً.", nd.raw)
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
                        f"المزخرفة «{dec_name}» يجب أن ترجع دالة مغلفة.",
                        m.raw)
            methods[m.args["name"]] = fn
            alias = m.args.get("alias")
            if alias and alias not in methods:
                methods[alias] = fn
        return RumhClass(a["name"], fields, methods, parent)

    def _obj_value(self, nd, env, name):
        """شيء معلومة/أسلوب: متغير معرف، أو مكتبة معروفة باسمها
        في الجملة نفسها بلا حاجة إلى «استعمل مكتبة» قبلها."""
        names = [name]
        if name.startswith("ال") and len(name) > 2:
            names.append(name[2:])
        else:
            names.append("ال" + name)
        for candidate in names:
            cur = env
            while cur is not None:
                if candidate in cur.vars:
                    return cur.vars[candidate]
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
        candidates = [field_name, normalize(field_name)]
        if field_name.startswith("ال") and len(field_name) > 2:
            candidates.append(field_name[2:])
        else:
            candidates.append("ال" + field_name)
        aliases = {"النتيجة": "result", "نتيجة": "result",
                   "رقم_التحديث": "update_id",
                   "الرسالة": "message", "رسالة": "message",
                   "النص": "text", "نص": "text",
                   "المحادثة": "chat", "محادثة": "chat",
                   "الرقم": "id", "رقم": "id",
                   "رقم_المحادثة": "chat_id",
                   "الحالة": "ok", "الوصف": "description"}
        if field_name in aliases:
            candidates.append(aliases[field_name])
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
                nd.line, "هذا الشيء ليست له معلومات تُبدَّل بـ«من».", nd.raw)

    def _get_field(self, nd, obj, field_name):
        if isinstance(obj, RumhModule):
            key = self._field_key(obj.env.vars, field_name)
            if key is not None:
                return obj.env.vars[key]
            raise RumhRuntimeError(
                nd.line,
                f"الوحدة «{obj.name}» ليس عندها «{field_name}».", nd.raw)
        if isinstance(obj, dict):
            key = self._field_key(obj, field_name)
            if key is None:
                raise RumhRuntimeError(
                    nd.line,
                    f"المعلومة «{field_name}» غير موجودة في البطاقة.", nd.raw)
            return obj[key]
        if isinstance(obj, RumhObject):
            key = self._field_key(obj.fields, field_name)
            if key is not None:
                return obj.fields[key]
            raise RumhRuntimeError(
                nd.line,
                f"«{obj.klass.name}» ليست له معلومة «{field_name}».",
                nd.raw)
        # مكتبة مضيفة: sqrt من الرياضيات
        try:
            return getattr(obj, field_name)
        except AttributeError:
            raise RumhRuntimeError(
                nd.line, f"لا توجد «{field_name}» هنا.", nd.raw)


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
            if kind == "keys":
                obj = self.evaluate(a["value"], env)
                if isinstance(obj, dict):
                    return list(obj.keys())
                if isinstance(obj, RumhObject):
                    return list(obj.fields.keys())
                raise RumhRuntimeError(
                    nd.line, "«مفاتيح» تحتاج بطاقة.", nd.raw)
            if kind == "binop":
                left = self.evaluate(a["left"], env)
                right = self.evaluate(a["right"], env)
                op = a["op"]
                if op == "+" and (isinstance(left, str)
                                  or isinstance(right, str)):
                    return format_value(left) + format_value(right)
                if op == "+" and isinstance(left, list) and isinstance(right, list):
                    return left + right
                if not (isinstance(left, (int, float))
                        and not isinstance(left, bool)
                        and isinstance(right, (int, float))
                        and not isinstance(right, bool)):
                    raise RumhRuntimeError(
                        nd.line,
                        "العملية تحتاج أعداداً. إذا أردت وصل نصاً "
                        "استعمل «زائد» مع نص في أحد الطرفين.",
                        nd.raw)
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
                if op in (">", "<", ">=", "<=") and (
                        isinstance(left, str) != isinstance(right, str)
                        or isinstance(left, (list, dict))
                        or isinstance(right, (list, dict))):
                    raise RumhRuntimeError(
                        nd.line,
                        "لا يمكن مقارنة هذه الأنواع. قارن عدداً بعدد "
                        "أو نصاً بنص.",
                        nd.raw)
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
                if a["name"] == "raise":
                    raise RumhRuntimeError(
                        nd.line, format_value(value), nd.raw)
                fn = {"len": len, "sum": sum, "max": max,
                      "min": min, "round": round, "abs": abs}[a["name"]]
                return fn(value)
            if kind == "index":
                container = self.evaluate(a["container"], env)
                index = int(self.evaluate(a["index"], env))
                if index < 1:
                    raise RumhRuntimeError(
                        nd.line,
                        "الترقيم في رُمح يبدأ من 1: العنصر 1 هو الأول.",
                        nd.raw)
                return container[index - 1]
            if kind == "has_field":
                obj = self._obj_value(nd, env, a["obj"])
                if isinstance(obj, dict):
                    return self._field_key(obj, a["field"]) is not None
                if isinstance(obj, RumhObject):
                    return self._field_key(obj.fields, a["field"]) is not None
                return False
            if kind == "field":
                if a["obj"] == "التاريخ" and a["field"] in (
                        "وقت_الآن", "تاريخ_اليوم"):
                    return self._library_call(nd, "التاريخ",
                                              a["field"], [])
                obj = (self.evaluate(a["obj"], env)
                       if isinstance(a["obj"], Node)
                       else self._obj_value(nd, env, a["obj"]))
                return self._get_field(nd, obj, a["field"])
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
                # قسّم 1000 على 3 قسمة عددية، وقسّم النص على
                # «-» تقسيم نص؛ الخلط خطأ عربي واضح لا صامت
                value = self.evaluate(a["value"], env)
                sep = self.evaluate(a["sep"], env)
                if (isinstance(value, (int, float))
                        and not isinstance(value, bool)
                        and isinstance(sep, (int, float))
                        and not isinstance(sep, bool)):
                    if sep == 0:
                        raise RumhRuntimeError(
                            nd.line, "لا يمكن القسمة على صفر.", nd.raw)
                    return value / sep
                if isinstance(value, str) and isinstance(sep, str):
                    if sep == "":
                        raise RumhRuntimeError(
                            nd.line,
                            "الفاصل لا يمكن أن يكون فارغاً.", nd.raw)
                    return value.split(sep)
                raise RumhRuntimeError(
                    nd.line,
                    "«قسّم ... على ...» تحتاج عددين للقسم"
                    "ة أو نصين للتقسيم.", nd.raw)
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
                _path = self._path_value(a["path"], env)
                try:
                    with open(str(_path).encode(
                            "utf-8", "surrogateescape"),
                            encoding="utf-8") as fh:
                        return fh.read()
                except FileNotFoundError:
                    raise RumhRuntimeError(
                        nd.line,
                        f"الملف غير موجود: «{_path}». تأكد من الاسم والمسار.",
                        nd.raw) from None
                except OSError as exc:
                    raise RumhRuntimeError(
                        nd.line,
                        f"لم أستطع قراءة الملف «{_path}»: {exc.strerror or exc}.",
                        nd.raw) from None
            if kind == "list_dir":
                path = str(self.evaluate(a["path"], env)) or "."
                return sorted(n.decode("utf-8", "replace") for n in os.listdir(str(path).encode("utf-8", "surrogateescape")))
            if kind == "run_command":
                command = str(self.evaluate(a["command"], env))
                proc = subprocess.run(
                    command, shell=True, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
                return {"النص": proc.stdout,
                        "الرمز": proc.returncode}
            if kind == "fetch":
                url = self._check_url(nd, self.evaluate(a["url"], env))
                with urllib.request.urlopen(url, timeout=10) as resp:
                    return resp.read().decode("utf-8", "replace")
            if kind == "page":
                def esc(t):
                    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
                            .replace(">", "&gt;").replace('"', "&quot;"))
                parts = "".join(
                    f"<{tag}>{esc(format_value(self.evaluate(v, env)))}</{tag}>"
                    for tag, v in a["parts"])
                return (
                    '<!DOCTYPE html><html lang="ar" dir="rtl"><head>'
                    f'<meta charset="utf-8"><title>{esc(a["title"])}</title>'
                    f"</head><body>{parts}</body></html>")
            if kind == "new":
                klass = env.get(a["class_name"], nd)
                if not isinstance(klass, RumhClass):
                    raise RumhRuntimeError(
                        nd.line, f"«{a['class_name']}» ليس صنفاً.", nd.raw)
                fields = {f: None for f in klass.fields}
                for key, value_node in a["fields"]:
                    real = self._field_key(fields, key)
                    if real is None:
                        raise RumhRuntimeError(
                            nd.line,
                            f"الصنف «{klass.name}» ليست له معلومة «{key}».",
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
            if kind == "method_call" and a["obj"] == "البيانات" \
                    and a["method"] == "حلّل":
                return json.loads(str(self.evaluate(a["args"][0], env)))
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
                            f"النمط «{args[1]}» غير صحيح: {exc}",
                            nd.raw) from exc
                if a["obj"] == "النظام" and a["method"] in (
                        "متغير", "سرد", "شغّل", "شغل"):
                    args = [self.evaluate(x, env) for x in a["args"]]
                    if a["method"] == "متغير":
                        return os.environ.get(str(args[0]))
                    if a["method"] == "سرد":
                        return sorted(n.decode("utf-8", "replace") for n in os.listdir((str(args[0]) or ".").encode("utf-8", "surrogateescape")))
                    proc = subprocess.run(
                        str(args[0]), shell=True, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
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
                if a["obj"] in ("التاريخ", "المقابس", "المقابس_الحية", "الربط", "الشبكة", "الواجهة", "الصورة", "الصوت") or (
                        a["obj"] == "القاعدة" and a["method"] in (
                            "افتح", "نفّذ", "نفذ", "استعلم",
                            "أغلق", "اغلق")) or (
                        a["obj"] == "البيانات" and a["method"] in (
                            "اقرأ_جدول", "اقرا_جدول", "نص_جدول",
                            "حلّل_XML", "حلل_XML", "نص_XML")):
                    args = [self.evaluate(x, env) for x in a["args"]]
                    return self._library_call(nd, a["obj"],
                                              a["method"], args)
                if a["obj"] == "التشفير" and a["method"] in (
                        "sha256", "بصمة"):
                    args = [self.evaluate(x, env) for x in a["args"]]
                    return hashlib.sha256(
                        str(args[0]).encode("utf-8")).hexdigest()
                obj = self._obj_value(nd, env, a["obj"])
                args = [self.evaluate(x, env) for x in a["args"]]
                if isinstance(obj, RumhObject):
                    method = obj.find_method(a["method"])
                    if method is None:
                        raise RumhRuntimeError(
                            nd.line,
                            f"الصنف «{obj.klass.name}» ليست له دالة "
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
        except (RumhError, DebugQuit):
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
            "التاريخ يجب أن يكون مثل 2026-12-19 أو 2026-12-19 13:05:09.",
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
                        "كل رأس يجب أن يكون مثل «الاسم: القيمة» "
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
                nd.line, "الرؤوس تحتاج قائمة نصوص أو بطاقة.", nd.raw)
        return pairs

    def _check_url(self, nd, url):
        if any(ord(c) <= 32 or ord(c) == 127 for c in str(url)):
            raise RumhRuntimeError(
                nd.line, "الرابط فيه مسافة أو سطر جديد. رمّزه قبل الطلب.",
                nd.raw)
        return url

    def _http_request(self, nd, url, data, headers, full):
        url = self._check_url(nd, url)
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
                "لم أستطع نتصل بالرابط. تأكد من الرابط والاتصال.",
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
                        "لم أستطع نفتح قاعدة البيانات. تأكد من المسار.",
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
                        nd.line, "هذا مقبض القاعدة غير مفتوح أو أُغلق.",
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
                        nd.line, "نص_جدول يحتاج قائمة بطاقات.", nd.raw)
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
                            nd.line, "نص_XML يحتاج بطاقة فيها الوسم.",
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
                    nd.line, f"XML غير صحيح: {exc}", nd.raw) from exc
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
                        nd.line, "هذا المقبس غير مفتوح أو أُغلق.", nd.raw)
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
            # عميل WebSocket ws:// وwss:// (TLS بتحقق افتراضي،
            # وبطاقة خيارات «التحقق» خطأ لشهادة ذاتية محلية):
            # مصافحة بتحقق القبول، إطارات مقنّعة، ping/pong.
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
                        "هذا اتصال المقبس الحي غير مفتوح أو أُغلق.",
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
                    url = str(self._check_url(nd, args[0]))
                    parsed = urlparse(url)
                    if parsed.scheme not in ("ws", "wss") \
                            or not parsed.hostname:
                        raise RumhRuntimeError(
                            nd.line,
                            "رابط المقبس الحي يجب أن يبدأ بـws:// أو "
                            "wss:// مثل ws://127.0.0.1:9000/مسار.",
                            nd.raw)
                    port = parsed.port or (443 if parsed.scheme == "wss"
                                           else 80)
                    path = parsed.path or "/"
                    if parsed.query:
                        path += "?" + parsed.query
                    sock = socket.create_connection(
                        (parsed.hostname, port), timeout=10)
                    sock.settimeout(10)
                    if parsed.scheme == "wss":
                        import ssl as _ssl
                        options = args[1] if len(args) > 1 else None
                        verify = True
                        if isinstance(options, dict):
                            verify = truthy(options.get(
                                "التحقق", options.get("التحقق", True)))
                        if verify:
                            ctx = _ssl.create_default_context()
                        else:
                            ctx = _ssl._create_unverified_context()
                        try:
                            sock = ctx.wrap_socket(
                                sock, server_hostname=parsed.hostname)
                        except Exception as exc:
                            sock.close()
                            raise RumhRuntimeError(
                                nd.line,
                                "فشلت مصافحة TLS أو تحقق الشهادة: "
                                "تأكد من الخادم، أو عطّل «التحقق» "
                                f"لشهادة ذاتية محلية. ({exc})",
                                nd.raw) from exc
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
                            "المصافحة مع خادم المقبس الحي فشلت: "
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
                                "رسالة المقبس الحي كبيرة جداً "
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
                        f"لم أستطع نفتح المكتبة «{args[0]}»: {exc}",
                        nd.raw) from exc
                self._ffi_seq += 1
                self._ffi_libs[self._ffi_seq] = handle
                return self._ffi_seq
            handle = self._ffi_libs.get(int(args[0])) if args else None
            if handle is None:
                raise RumhRuntimeError(
                    nd.line, "هذا مقبض المكتبة غير مفتوح أو أُغلق.", nd.raw)
            if method in ("أغلق", "اغلق"):
                self._ffi_libs.pop(int(args[0]), None)
                return None
            name = str(args[1])
            try:
                fn = getattr(handle, name)
            except AttributeError as exc:
                raise RumhRuntimeError(
                    nd.line,
                    f"لم أجد الدالة «{name}» في المكتبة.", nd.raw) from exc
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
        if lib in ("الواجهة", "الصورة", "الصوت"):
            return _rumh_media_dispatch(self, nd, lib, method, args)
        raise RumhRuntimeError(
            nd.line,
            f"الدالة «{method}» من مكتبة «{lib}» غير مدعومة بعد.",
            nd.raw)

    def _task_start(self, nd, fn, args, name):
        if not hasattr(os, "fork"):
            raise RumhRuntimeError(
                nd.line, "المهام تحتاج نظاماً فيه fork.", nd.raw)
        read_fd, write_fd = os.pipe()
        sys.stdout.flush()
        sys.stderr.flush()
        sys.stdout.flush()
        pid = os.fork()
        if pid == 0:  # الابن
            self.debug_hook = None  # لا تصحيح داخل ابن المهمة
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
            "نتيجة المهمة تحتاج تكون عدداً أو نصاً أو قائمة أو بطاقة، "
            "ليس شيء من صنف أو دالة.", nd.raw)

    def _task_result(self, nd, task):
        if not isinstance(task, RumhTask):
            raise RumhRuntimeError(
                nd.line,
                "نتيجة مهمة تحتاج مهمة بدات بـ«ابدأ مهمة».", nd.raw)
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
                    f"وأنت أعطيتها {len(args)}.",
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
                    nd.line, "«اخرج» و«تابع» يعملان فقط داخل تكرار.", nd.raw)
            return None
        if callable(fn):  # دالة مكتبة مضيفة، مثل sqrt من الرياضيات
            try:
                return fn(*args)
            except Exception as exc:
                raise self._runtime(nd, exc) from exc
        raise RumhRuntimeError(
            nd.line, f"«{name}» ليست دالة لتنادي عليها بـ«عند».", nd.raw)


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


def parse_rumh(source: str, pattern_loader=None):
    """حلّل المصدر إلى شجرة رُمح دون تنفيذ (للفحص والتعليم)."""
    return Parser(source, pattern_loader=pattern_loader).parse_program()


def make_pattern_loader(resolve_fn):
    """محمّل أنماط عام: resolve_fn(path, alias, line, base_dir)
    يعيد مسار الملف المستورد. يستعمله rumhc بنفس دلالات المفسر."""
    def factory(base_dir, seen=None):
        seen = set() if seen is None else seen

        def loader(path, alias, line):
            resolved = resolve_fn(path, alias, line, base_dir)
            real = os.path.realpath(resolved)
            key = (real, alias or "")
            if key in seen:
                return []
            seen.add(key)
            with open(resolved, encoding="utf-8") as fh:
                source = fh.read()
            sub = Parser(source, pattern_loader=factory(
                os.path.dirname(resolved), seen))
            out = []
            for pat in sub.patterns:
                pat_alias = pat[5] if len(pat) > 5 else None
                if alias and pat_alias is None:
                    out.append(pat[:5] + (alias,))
                elif not alias:
                    out.append(pat)
            return out

        return loader

    return factory


def _force_utf8():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None) -> int:
    _force_utf8()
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
        print(f"لم أستطع قراءة الملف: {exc}", file=sys.stderr)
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
