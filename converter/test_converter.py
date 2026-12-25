"""اختبارات قبول النموذج الأولي لمحوّل Python بالعربية."""

import io
import unittest
from contextlib import redirect_stdout

from arabic_python import ArabicSyntaxError, convert, explain, run_source


def run_arabic(source: str) -> str:
    code = convert(source).python_code
    out = io.StringIO()
    with redirect_stdout(out):
        exec(compile(code, "<test>", "exec"), {})
    return out.getvalue()


class TestKeywords(unittest.TestCase):
    def test_if_elif_else(self):
        src = (
            "العمر = 17\n"
            "إذا العمر >= 18:\n"
            "    اطبع(\"راشد\")\n"
            "وإلا إذا العمر >= 12:\n"
            "    اطبع(\"مراهق\")\n"
            "وإلا:\n"
            "    اطبع(\"طفل\")\n"
        )
        self.assertEqual(run_arabic(src), "مراهق\n")
        self.assertIn("elif", convert(src).python_code)

    def test_for_range_enumerate(self):
        src = (
            "لكل رقم، اسم في رقم_العناصر([\"أحمد\"، \"سارة\"]):\n"
            "    اطبع(رقم، اسم)\n"
        )
        self.assertEqual(run_arabic(src), "0 أحمد\n1 سارة\n")

    def test_while_break_continue(self):
        src = (
            "س = 0\n"
            "طالما صحيح:\n"
            "    س = س + 1\n"
            "    إذا س == 2:\n"
            "        تابع\n"
            "    إذا س > 3:\n"
            "        اخرج\n"
            "    اطبع(س)\n"
        )
        self.assertEqual(run_arabic(src), "1\n3\n")

    def test_def_return(self):
        src = (
            "دالة مربع(س):\n"
            "    أرجع س * س\n"
            "اطبع(مربع(9))\n"
        )
        self.assertEqual(run_arabic(src), "81\n")

    def test_class(self):
        src = (
            "صنف تلميذ:\n"
            "    دالة __init__(self، الاسم):\n"
            "        self.الاسم = الاسم\n"
            "ت = تلميذ(\"يوسف\")\n"
            "اطبع(ت.الاسم)\n"
        )
        self.assertEqual(run_arabic(src), "يوسف\n")

    def test_try_except_finally(self):
        src = (
            "حاول:\n"
            "    س = عدد_صحيح(\"ليس رقماً\")\n"
            "عند ValueError:\n"
            "    اطبع(\"خطأ في الرقم\")\n"
            "أخيرا:\n"
            "    اطبع(\"انتهى\")\n"
        )
        self.assertEqual(run_arabic(src), "خطأ في الرقم\nانتهى\n")

    def test_with_as_import_from(self):
        src = (
            "من math استورد sqrt باسم جذر\n"
            "اطبع(جذر(16))\n"
            "استورد io\n"
            "مع io.StringIO(\"سلام\") باسم ملف:\n"
            "    اطبع(ملف.read())\n"
        )
        self.assertEqual(run_arabic(src), "4.0\nسلام\n")

    def test_logic_and_compound_operators(self):
        src = (
            "س = لاشيء\n"
            "اطبع(س هو لاشيء، س هو ليس صحيح)\n"
            "اطبع(3 في [1، 2، 3]، 4 ليس في [1، 2])\n"
            "اطبع(صحيح و ليس خطأ أو خطأ)\n"
        )
        self.assertEqual(
            run_arabic(src), "True True\nTrue True\nTrue\n"
        )

    def test_del_raise_pass(self):
        src = (
            "ق = [1، 2، 3]\n"
            "احذف ق[0]\n"
            "اطبع(ق)\n"
            "حاول:\n"
            "    ارفع ValueError(\"رسالة\")\n"
            "عند ValueError:\n"
            "    بلا_عمل\n"
            "اطبع(\"تم\")\n"
        )
        self.assertEqual(run_arabic(src), "[2, 3]\nتم\n")


class TestBuiltins(unittest.TestCase):
    def test_all_twenty(self):
        src = (
            "ق = [3، 1، 2]\n"
            "اطبع(طول(ق)، مجموع(ق)، أكبر(ق)، أصغر(ق))\n"
            "اطبع(رتب(ق)، مطلق(-5)، تقريب(2.6))\n"
            "اطبع(عدد_صحيح(\"7\")، عشري(\"1.5\")، نص(9)، منطقي(1))\n"
            "اطبع(نوع(ق).__name__)\n"
            "اطبع(قائمة(مجال(3)))\n"
            "اطبع(تسلسل_ثابت([1، 2]))\n"
            "اطبع(مجموعة([1، 1، 2]))\n"
            "قاموس_تجريبي = قاموس(أ=1)\n"
            "اطبع(قاموس_تجريبي)\n"
        )
        out = run_arabic(src)
        self.assertIn("3 6 3 1", out)
        self.assertIn("[1, 2, 3] 5 3", out)
        self.assertIn("7 1.5 9 True", out)
        self.assertIn("(1, 2)", out)

    def test_input_builtin_translated(self):
        self.assertIn("input(", convert("الاسم = أدخل(\"اسمك؟ \")\n").python_code)

    def test_builtin_shadowed_by_assignment(self):
        src = "نص = \"مرحبا\"\nاطبع(نص)\n"
        code = convert(src).python_code
        self.assertIn("نص = ", code)
        self.assertEqual(run_arabic(src), "مرحبا\n")

    def test_kwarg_named_like_builtin_not_shadowed(self):
        src = (
            "دالة عرض(نص):\n"
            "    أرجع نص\n"
            "اطبع(عرض(نص=\"سلام\"))\n"
            "اطبع(نص(42))\n"
        )
        self.assertEqual(run_arabic(src), "سلام\n42\n")


class TestProtection(unittest.TestCase):
    def test_strings_and_comments_untouched(self):
        src = (
            "# إذا كتبت اطبع في تعليق لا تتغير\n"
            "رسالة = \"إذا اطبع ، ؛\"\n"
            "اطبع(رسالة)\n"
        )
        code = convert(src).python_code
        self.assertIn("# إذا كتبت اطبع في تعليق لا تتغير", code)
        self.assertIn('"إذا اطبع ، ؛"', code)
        self.assertEqual(run_arabic(src), "إذا اطبع ، ؛\n")

    def test_fstring_expression_translated_literal_kept(self):
        src = "س = 5\nاطبع(f\"إذا كان س أكبر: {أكبر(س، 3)}\")\n"
        self.assertEqual(run_arabic(src), "إذا كان س أكبر: 5\n")

    def test_attribute_names_untouched(self):
        src = (
            "صنف أداة:\n"
            "    دالة اطبع(self):\n"
            "        أرجع \"خاصية\"\n"
            "أ = أداة()\n"
            "اطبع(أ.اطبع())\n"
        )
        self.assertEqual(run_arabic(src), "خاصية\n")

    def test_variable_containing_keyword_untouched(self):
        src = "إذا_تحقق = صحيح\nاطبع(إذا_تحقق)\n"
        self.assertEqual(run_arabic(src), "True\n")

    def test_mixed_english(self):
        src = "if صحيح:\n    print(\"مختلط\")\n"
        self.assertEqual(run_arabic(src), "مختلط\n")


class TestCorrection(unittest.TestCase):
    def test_hamza_variants(self):
        src = "اذا 1 == 1:\n    اطبع(\"نعم\")\nوالا:\n    اطبع(\"لا\")\n"
        result = convert(src)
        self.assertEqual(run_arabic(src), "نعم\n")
        self.assertTrue(result.warnings)

    def test_diacritics_do_not_change_meaning(self):
        src = "إذَا س == لاشيء:\n    اطبع(\"فارغ\")\nس = لاشيء\n"
        # س غير معرّفة قبل الشرط: نتحقق من الترجمة لا التنفيذ
        code = convert(
            "س = لاشيء\nإذَا س هو لاشيء:\n    اطبع(\"فارغ\")\n"
        ).python_code
        self.assertIn("if", code)

    def test_arabic_comma_and_semicolon(self):
        src = "اطبع(1، 2)؛ اطبع(3)\n"
        self.assertEqual(run_arabic(src), "1 2\n3\n")

    def test_deprecated_aliases_warn(self):
        result = convert("إذا صحيح:\n    فارغ\nاطبع(صف([1])، قرب(1.6))\n")
        self.assertIn("pass", result.python_code)
        self.assertIn("tuple", result.python_code)
        self.assertIn("round", result.python_code)
        self.assertEqual(len(result.warnings), 3)

    def test_hindi_digits_accepted_as_123(self):
        # 2.12.6: «١٢٣» تُقبل وتُحوّل إلى 123 (رجوع Instinct)
        self.assertEqual(run_arabic("اطبع(١٢٣)\n"), "123\n")

    def test_tashkeel_guillemets_and_arabic_decimal(self):
        # رجوع Instinct: إذَا + «نعم» + ١٢٣٫٥ في المحوّل نفسه
        src = "إذَا صحيح:\n    اطبع(«نعم»)\nاطبع(١٢٣٫٥)\nاطبع(١٬٢٥٠)\n"
        self.assertEqual(run_arabic(src), "نعم\n123.5\n1250\n")
        # داخل نص عادي لا يُمسّ شيء
        self.assertEqual(run_arabic('اطبع("«يبقى»")\n'), "«يبقى»\n")

    def test_standalone_illa_rejected_with_hint(self):
        with self.assertRaises(ArabicSyntaxError) as ctx:
            convert("إذا خطأ:\n    بلا_عمل\nإلا:\n    بلا_عمل\n")
        self.assertIn("وإلا", ctx.exception.message)

    def test_syntax_error_maps_to_arabic_line(self):
        with self.assertRaises(ArabicSyntaxError) as ctx:
            convert("س = 1\nإذا س == 1\n    اطبع(س)\n")
        self.assertEqual(ctx.exception.line, 2)
        self.assertIn("إذا", ctx.exception.source_line)


class TestSourceMapAndReading(unittest.TestCase):
    def test_source_map_lines_preserved(self):
        src = "س = 1\nإذا س == 1:\n    اطبع(س)\n"
        result = convert(src)
        self.assertEqual(
            len(result.python_code.splitlines()), len(src.splitlines())
        )
        pairs = {(m.arabic, m.python) for m in result.source_map}
        self.assertIn(("إذا", "if"), pairs)
        self.assertIn(("اطبع", "print"), pairs)

    def test_explain_reading_layer(self):
        src = "العمر = 18\nإذا العمر >= 18:\n    اطبع(\"راشد\")\n"
        reading = explain(src)
        self.assertTrue(any("تخزين" in line for line in reading))
        self.assertTrue(any("إذا تحقق الشرط" in line for line in reading))
        self.assertTrue(any("اعرض على الشاشة" in line for line in reading))


class TestRuntimeErrors(unittest.TestCase):
    def test_success_stdout(self):
        result = run_source("اطبع(\"سلام\")\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "سلام\n")
        self.assertIsNone(result.arabic_error)

    def test_zero_division_arabic_with_line(self):
        result = run_source("س = 10\nاطبع(س / 0)\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("السطر 2", result.arabic_error)
        self.assertIn("القسمة على صفر", result.arabic_error)
        self.assertIn("ZeroDivisionError", result.arabic_error)

    def test_name_error_suggests_builtin(self):
        result = run_source("اطبع(المجموع)\n")
        self.assertIn("غير معرّف", result.arabic_error)
        self.assertIn("مجموع", result.arabic_error)

    def test_value_error_int(self):
        result = run_source("س = عدد_صحيح(\"أحمد\")\n")
        self.assertIn("لا تتحول إلى عدد صحيح", result.arabic_error)

    def test_type_error_mixed(self):
        result = run_source("اطبع(\"العمر: \" + 18)\n")
        self.assertIn("وصل نص", result.arabic_error)

    def test_index_error(self):
        result = run_source("ق = [1، 2]\nاطبع(ق[5])\n")
        self.assertIn("خارج حدود القائمة", result.arabic_error)
        self.assertIn("السطر 2", result.arabic_error)

    def test_key_error(self):
        result = run_source("ق = {\"أ\": 1}\nاطبع(ق[\"ب\"])\n")
        self.assertIn("غير موجود في القاموس", result.arabic_error)

    def test_missing_argument(self):
        result = run_source(
            "دالة سلام(الاسم):\n    أرجع الاسم\nاطبع(سلام())\n"
        )
        self.assertIn("نسيتَ إعطاء قيمة", result.arabic_error)

    def test_timeout_arabic(self):
        result = run_source("طالما صحيح:\n    بلا_عمل\n", timeout=1)
        self.assertTrue(result.timed_out)
        self.assertIn("حلقة لا تنتهي", result.arabic_error)

    def test_input_via_stdin(self):
        result = run_source(
            "الاسم = أدخل()\nاطبع(الاسم)\n", stdin_text="سارة\n"
        )
        self.assertEqual(result.stdout, "سارة\n")


if __name__ == "__main__":
    unittest.main()
