"""اختبارات الصياغة العربية الكاملة."""

import unittest

from arabic_full import convert_full, run_full
from arabic_python import ArabicSyntaxError


class TestFullArabic(unittest.TestCase):
    def test_assignment_and_print(self):
        r = run_full("ضع 18 في العمر\nاطبع «العمر» ثم العمر\n")
        self.assertEqual(r.stdout, "العمر 18\n")

    def test_if_elif_else_end_marker(self):
        src = (
            "ضع 17 في العمر\n"
            "إذا العمر أكبر من أو يساوي 18 إذن\n"
            "اطبع «راشد»\n"
            "وإلا إذا العمر أكبر من أو يساوي 12 إذن\n"
            "اطبع «مراهق»\n"
            "وإلا\n"
            "اطبع «طفل»\n"
            "نهاية الشرط\n"
        )
        self.assertEqual(run_full(src).stdout, "مراهق\n")

    def test_for_range_inclusive(self):
        src = "لكل رقم من 1 إلى 3\nاطبع رقم\nنهاية التكرار\n"
        self.assertEqual(run_full(src).stdout, "1\n2\n3\n")

    def test_repeat_and_augment(self):
        src = (
            "ضع 0 في العداد\n"
            "كرر 3 مرات\n"
            "زد العداد بمقدار 2\n"
            "نهاية التكرار\n"
            "اطبع العداد\n"
        )
        self.assertEqual(run_full(src).stdout, "6\n")

    def test_while_break_continue(self):
        src = (
            "ضع 0 في س\n"
            "طالما صحيح\n"
            "زد س بمقدار 1\n"
            "إذا س يساوي 2 إذن\n"
            "تابع\n"
            "نهاية الشرط\n"
            "إذا س أكبر من 3 إذن\n"
            "اخرج من الحلقة\n"
            "نهاية الشرط\n"
            "اطبع س\n"
            "نهاية التكرار\n"
        )
        self.assertEqual(run_full(src).stdout, "1\n3\n")

    def test_list_builtins_and_index_one_based(self):
        src = (
            "ضع قائمة فيها 14 ثم 9 ثم 17 في النقط\n"
            "اطبع طول النقط ثم مجموع النقط\n"
            "اطبع أكبر قيمة في النقط ثم أصغر قيمة في النقط\n"
            "اطبع العنصر 1 من النقط\n"
        )
        self.assertEqual(run_full(src).stdout, "3 40\n17 9\n14\n")

    def test_arithmetic_words_precedence(self):
        src = "اطبع 2 زائد 3 مضروب في 4\nاطبع 10 ناقص 6 مقسوم على 2\n"
        self.assertEqual(run_full(src).stdout, "14\n7.0\n")

    def test_logic_words(self):
        src = (
            "ضع صحيح في حاضر\n"
            "إذا حاضر و ليس خطأ إذن\n"
            "اطبع «نعم»\n"
            "نهاية الشرط\n"
        )
        self.assertEqual(run_full(src).stdout, "نعم\n")

    def test_function_definition_and_call(self):
        src = (
            "دالة مربع تأخذ العدد\n"
            "أرجع العدد مضروب في العدد\n"
            "نهاية الدالة\n"
            "اطبع مربع عند 9\n"
        )
        self.assertEqual(run_full(src).stdout, "81\n")

    def test_input_text_and_number(self):
        src = (
            "اسأل «ما اسمك؟» وضع الجواب في الاسم\n"
            "اسأل عن عدد «كم عمرك؟» وضع الجواب في العمر\n"
            "اطبع الاسم ثم العمر زائد 1\n"
        )
        r = run_full(src, stdin_text="سارة\n17\n")
        self.assertIn("سارة 18", r.stdout)

    def test_example_grades(self):
        with open("examples/example_full.arpy", encoding="utf-8") as fh:
            r = run_full(fh.read())
        self.assertEqual(r.returncode, 0, r.arabic_error)
        self.assertIn("المعدل العام 12.0", r.stdout)
        self.assertIn("التقدير مقبول", r.stdout)

    def test_missing_end_marker_arabic_error(self):
        with self.assertRaises(ArabicSyntaxError) as ctx:
            convert_full("إذا صحيح إذن\nاطبع «نعم»\n")
        self.assertIn("نهاية الشرط", ctx.exception.message)

    def test_hindi_digits_accepted_as_123(self):
        self.assertEqual(run_full("اطبع ١٢٣\n").stdout, "123\n")

    def test_runtime_error_arabic_line(self):
        r = run_full("ضع 10 في س\nاطبع س مقسوم على 0\n")
        self.assertIn("السطر 2", r.arabic_error)
        self.assertIn("القسمة على صفر", r.arabic_error)

    def test_card_dict_read_and_update(self):
        src = (
            "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في التلميذ\n"
            "اطبع الاسم من التلميذ ثم العمر من التلميذ\n"
            "ضع 16 في العمر من التلميذ\n"
            "اطبع العمر من التلميذ\n"
        )
        self.assertEqual(run_full(src).stdout, "يوسف 15\n16\n")

    def test_random_and_math(self):
        src = (
            "ضع عدد عشوائي من 5 إلى 5 في س\n"
            "اطبع س ثم الجذر التربيعي من 81 ثم 2 أس 10\n"
            "ضع قائمة فيها «أ» في الحروف\n"
            "اطبع اختر عنصر عشوائي من الحروف\n"
        )
        self.assertEqual(run_full(src).stdout, "5 9.0 1024\nأ\n")

    def test_random_bounds_not_silent_or_generic(self):
        # نفس رسائل الأصلي والمفسّر: المعكوس والكسري والمنطقي
        # وغير العدد أخطاء عربية محددة تسمّي القيمة، لا تمرّ
        # صامتة ولا برسالة Python عامة.
        cases = (
            ("ضع عدد عشوائي من 5 إلى 1 في س\nاطبع س\n",
             "الحد الأدنى للعدد العشوائي أكبر من الحد الأعلى: "
             "كتبت من 5 إلى 1. اكتب الأصغر أولاً."),
            ("ضع عدد عشوائي من 1.5 إلى 5 في س\nاطبع س\n",
             "حدّا العدد العشوائي يجب أن يكونا عددين بلا كسر، "
             "لكن الذي أعطيته 1.5، وفيه كسر."),
            ("ضع عدد عشوائي من صحيح إلى 5 في س\nاطبع س\n",
             "حدّا العدد العشوائي يجب أن يكونا عددين، "
             "لكن الذي أعطيته قيمة منطقية."),
            ("ضع عدد عشوائي من «أ» إلى 5 في س\nاطبع س\n",
             "حدّا العدد العشوائي يجب أن يكونا عددين، "
             "لكن الذي أعطيته نص."),
        )
        for src, message in cases:
            with self.subTest(src=src):
                r = run_full(src)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(message, r.arabic_error or "")
        # العدد التام بصيغة عشرية يعمل كما في الأصلي والمفسّر
        ok = run_full("ضع عدد عشوائي من 5.0 إلى 5.0 في س\nاطبع س\n")
        self.assertEqual(ok.stdout, "5\n")

    def test_try_except(self):
        src = (
            "حاول\n"
            "اطبع 10 مقسوم على 0\n"
            "وإذا وقع خطأ\n"
            "اطبع «وقع خطأ»\n"
            "نهاية المحاولة\n"
            "اطبع «كملنا»\n"
        )
        self.assertEqual(run_full(src).stdout, "وقع خطأ\nكملنا\n")

    def test_class_fields_and_new_object(self):
        src = (
            "صنف لاعب\n"
            "عنده الاسم ثم النقط\n"
            "نهاية الصنف\n"
            "ضع لاعب جديد الاسم «يوسف» ثم النقط 0 في البطل\n"
            "ضع 50 في النقط من البطل\n"
            "اطبع الاسم من البطل ثم النقط من البطل\n"
        )
        self.assertEqual(run_full(src).stdout, "يوسف 50\n")

    def test_class_method_list_and_text_ops(self):
        with open("examples/example_v4.rumh", encoding="utf-8") as fh:
            r = run_full(fh.read())
        self.assertEqual(r.stdout, "50\n[2, 3, 4]\nRUMH\nفيه um\n")

    def test_page_file_and_library(self):
        src = (
            "ضع صفحة عنوانها «موقعي» فيها عنوان كبير «مرحباً» ثم فقرة «نص» في الصفحة\n"
            "احفظ الصفحة في ملف «/tmp/rumh-test.html»\n"
            "اطبع محتوى ملف «/tmp/rumh-test.html» يحتوي «مرحباً»\n"
            "استعمل مكتبة الرياضيات\n"
            "اطبع sqrt من الرياضيات عند 144\n"
        )
        self.assertEqual(run_full(src).stdout, "True\n12.0\n")

    def test_json_and_storage(self):
        src = (
            "ضع بطاقة فيها الاسم «يوسف» ثم النقط 50 في اللاعب\n"
            "اطبع حوّل اللاعب إلى نص\n"
            "خزّن «نقط-اختبار» بقيمة النقط من اللاعب\n"
            "اطبع قيمة مخزنة «نقط-اختبار»\n"
        )
        self.assertEqual(
            run_full(src).stdout,
            '{"الاسم": "يوسف", "النقط": 50}\n50\n',
        )

    def test_inheritance_and_text_list_ops(self):
        with open("examples/example_v7.rumh", encoding="utf-8") as fh:
            r = run_full(fh.read())
        lines = r.stdout.splitlines()
        self.assertEqual(lines[:3], ["15 الأسود", "يوسف - سارة - أحمد", "مرحباً رُمح"])

    def test_no_symbols_needed(self):
        src = "ضع 5 في س\nإذا س أكبر من 3 إذن\nاطبع «كبير»\nنهاية الشرط\n"
        code = convert_full(src).python_code
        self.assertIn("if (س > 3):", code)

    def test_arabic_comma(self):
        # فاصلة عربية: تعداداً في قائمة وطباعة، وفاصلة قبل أمر
        src = ("ضع قائمة فيها 1، 2، 3 في الأرقام\n"
               "اطبع الأرقام\n"
               "اطبع «أ»، «ب»\n"
               "ضع 5 في العدد، اطبع العدد\n")
        self.assertEqual(run_full(src).stdout, "[1, 2, 3]\nأ ب\n5\n")


if __name__ == "__main__":
    unittest.main()
