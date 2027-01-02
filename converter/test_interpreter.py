"""اختبارات مفسّر رُمح المباشر — بلا توليد أو تنفيذ كود Python."""

import os
import re
import subprocess
import sys
import tempfile
import unittest

from rumh_interpreter import Parser, RumhSyntaxError, parse_rumh, run_rumh

HERE = os.path.dirname(os.path.abspath(__file__))


def run(src, stdin=None):
    result = run_rumh(src, stdin_text=stdin)
    assert result.error is None, result.error.format() if result.error else ""
    return result.stdout


def example(name):
    with open(os.path.join(HERE, "examples", name), encoding="utf-8") as fh:
        return fh.read()


class TestNoCodeGeneration(unittest.TestCase):
    def test_interpreter_source_has_no_generated_code_execution(self):
        with open(os.path.join(HERE, "rumh_interpreter.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        # subprocess مسموح فقط لتنفيذ «ناتج أمر» الذي يطلبه البرنامج
        # نفسه (subprocess.run)، لا لتنفيذ كود مولّد من مصدر رُمح.
        for forbidden in (r"(?<![\w.])exec\s*\(", r"(?<![\w.])eval\s*\(",
                          r"(?<![\w.])compile\s*\(",
                          r"subprocess\.(?!run\b|PIPE\b|STDOUT\b)",
                          r"os\.system", r"__import__"):
            self.assertIsNone(
                re.search(forbidden, source),
                f"المفسّر يجب ألا يستعمل {forbidden}",
            )

    def test_parser_builds_rumh_ast(self):
        program = parse_rumh("ضع 5 في س\nاطبع س\n")
        self.assertEqual([n.kind for n in program], ["assign", "print"])
        self.assertIsInstance(Parser("اطبع 1\n"), Parser)


class TestExamples(unittest.TestCase):
    def test_example_full(self):
        out = run(example("example_full.arpy"))
        self.assertIn("المعدل العام 12.0", out)
        self.assertIn("التقدير مقبول", out)
        self.assertIn("ناجح 14", out)

    def test_example_v3(self):
        out = run(example("example_v3.rumh"))
        self.assertEqual(
            out,
            "يوسف 15\nالسري بين 1 و100\nلا يمكن القسمة على صفر\n"
            "يوسف 50\n9.0 1024\n",
        )

    def test_example_v4(self):
        self.assertEqual(
            run(example("example_v4.rumh")),
            "50\n[2, 3, 4]\nRUMH\nفيه um\n",
        )

    def test_example_v7(self):
        lines = run(example("example_v7.rumh")).splitlines()
        # السطر الأخير تاريخ اليوم، يتغير كل يوم
        self.assertEqual(
            lines[:3],
            ["15 الأسود", "يوسف - سارة - أحمد", "مرحباً رُمح"],
        )
        self.assertRegex(lines[3], r"^\d{4}-\d{2}-\d{2}$")


class TestCore(unittest.TestCase):
    def test_assign_print_arithmetic(self):
        self.assertEqual(
            run("ضع 18 في العمر\nاطبع «العمر» ثم العمر زائد 2 مضروب في 3\n"),
            "العمر 24\n",
        )

    def test_if_elif_else(self):
        src = (
            "ضع 17 في العمر\n"
            "إذا العمر أكبر من أو يساوي 18 إذن\nاطبع «راشد»\n"
            "وإلا إذا العمر أكبر من أو يساوي 12 إذن\nاطبع «مراهق»\n"
            "وإلا\nاطبع «طفل»\nنهاية الشرط\n"
        )
        self.assertEqual(run(src), "مراهق\n")

    def test_loops_break_continue_augment(self):
        src = (
            "ضع 0 في س\nطالما صحيح\nزد س بمقدار 1\n"
            "إذا س يساوي 2 إذن\nتابع\nنهاية الشرط\n"
            "إذا س أكبر من 3 إذن\nاخرج من الحلقة\nنهاية الشرط\n"
            "اطبع س\nنهاية التكرار\n"
            "لكل رقم من 1 إلى 3\nاطبع رقم\nنهاية التكرار\n"
            "كرر 2 مرات\nنقص س بمقدار 1\nنهاية التكرار\nاطبع س\n"
        )
        self.assertEqual(run(src), "1\n3\n1\n2\n3\n2\n")

    def test_augment_class_field(self):
        # زد النقط من نفسه بمقدار ... داخل أسلوب، ومن الكائن خارجه،
        # وسلسلة الإضافة: زد عمر التلميذ بمقدار ...
        src = (
            "صنف لاعب.\nعنده الاسم ثم النقط.\n"
            "دالة العب تأخذ الزيادة.\n"
            "زد النقط من نفسه بمقدار الزيادة.\n"
            "أرجع النقط من نفسه.\nنهاية الدالة.\nنهاية الصنف.\n"
            "أضف متغير باسم البطل.\n"
            "البطل هو لاعب جديد الاسم «يوسف» ثم النقط 10.\n"
            "اطبع العب من البطل عند 5.\n"
            "زد النقط من البطل بمقدار 1.\nاطبع النقط من البطل.\n"
            "نقص النقط من البطل بمقدار 2.\nاطبع النقط من البطل.\n"
        )
        self.assertEqual(run(src), "15\n16\n14\n")
        src2 = (
            "أنشئ بطاقة باسم التلميذ.\nالاسم بقيمة «يوسف».\nالعمر بقيمة 15.\n"
            "نهاية البطاقة.\n"
            "زد عمر التلميذ بمقدار 1.\nاطبع العمر من التلميذ.\n"
        )
        self.assertEqual(run(src2), "16\n")

    def test_sdl_error_text_is_arabic_with_labelled_detail(self):
        from rumh_interpreter import _sdl_error_text

        class FakeLib:
            @staticmethod
            def SDL_GetError():
                return b"ALSA: Couldn't open audio device"

        text = _sdl_error_text(
            FakeLib, "تعذّر فتح جهاز الصوت.",
            "تأكد أن جهازاً صوتياً موصولاً بهذا الجهاز ثم أعد المحاولة.")
        self.assertTrue(text.startswith("تعذّر فتح جهاز الصوت. تأكد"))
        self.assertIn("(التفاصيل التقنية: ALSA:", text)

    def test_for_each_list_builtins_index(self):
        src = (
            "ضع قائمة فيها 14 ثم 9 ثم 17 في النقط\n"
            "اطبع طول النقط ثم مجموع النقط\n"
            "اطبع أكبر قيمة في النقط ثم أصغر قيمة في النقط\n"
            "اطبع العنصر 1 من النقط\n"
            "ضع قائمة فارغة في خالية\nاطبع طول خالية\n"
        )
        self.assertEqual(run(src), "3 40\n17 9\n14\n0\n")

    def test_logic_and_comparisons(self):
        src = (
            "ضع صحيح في حاضر\n"
            "إذا حاضر و ليس خطأ إذن\nاطبع «نعم»\nنهاية الشرط\n"
            "إذا 5 في قائمة فيها 5 ثم 6 إذن\nاطبع «موجود»\nنهاية الشرط\n"
            "اطبع 3 مختلف عن 4 ثم «rumh» يحتوي «um»\n"
            "اطبع صحيح ثم خطأ ثم لاشيء\n"
        )
        self.assertEqual(run(src), "نعم\nموجود\nصحيح صحيح\nصحيح خطأ لاشيء\n")

    def test_function_recursion_and_closure(self):
        src = (
            "دالة عاملي تأخذ العدد\n"
            "إذا العدد أصغر من أو يساوي 1 إذن\nأرجع 1\nنهاية الشرط\n"
            "أرجع العدد مضروب في عاملي عند العدد ناقص 1\n"
            "نهاية الدالة\n"
            "اطبع عاملي عند 5\n"
            "دالة جمع تأخذ أ ثم ب\nأرجع أ زائد ب\nنهاية الدالة\n"
            "اطبع جمع عند 3 و 4\n"
        )
        self.assertEqual(run(src), "120\n7\n")

    def test_ask_text_and_number(self):
        src = (
            "اسأل «ما اسمك؟» وضع الجواب في الاسم\n"
            "اسأل عن عدد «كم عمرك؟» وضع الجواب في العمر\n"
            "اطبع الاسم ثم العمر زائد 1\n"
        )
        self.assertIn("سارة 18", run(src, stdin="سارة\n17\n"))

    def test_card_random_math_try(self):
        src = (
            "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في التلميذ\n"
            "ضع 16 في العمر من التلميذ\n"
            "اطبع الاسم من التلميذ ثم العمر من التلميذ\n"
            "ضع عدد عشوائي من 5 إلى 5 في س\n"
            "اطبع س ثم الجذر التربيعي من 81 ثم 2 أس 10\n"
            "ضع قائمة فيها «أ» في الحروف\n"
            "اطبع اختر عنصر عشوائي من الحروف\n"
            "حاول\nاطبع 10 مقسوم على 0\n"
            "وإذا وقع خطأ\nاطبع «وقع خطأ»\nنهاية المحاولة\n"
        )
        self.assertEqual(
            run(src), "يوسف 16\n5 9.0 1024\nأ\nوقع خطأ\n")

    def test_class_method_inheritance(self):
        src = (
            "صنف لاعب\nعنده الاسم ثم النقط\n"
            "دالة العب تأخذ الزيادة\n"
            "ضع النقط من نفسه زائد الزيادة في النقط من نفسه\n"
            "أرجع النقط من نفسه\nنهاية الدالة\nنهاية الصنف\n"
            "صنف قائد يرث من لاعب\nعنده الفريق\nنهاية الصنف\n"
            "ضع قائد جديد الاسم «يوسف» ثم النقط 10 ثم الفريق «الأسود» في البطل\n"
            "اطبع العب من البطل عند 5 ثم الفريق من البطل\n"
        )
        self.assertEqual(run(src), "15 الأسود\n")

    def test_list_and_text_ops(self):
        src = (
            "ضع قائمة فيها 3 ثم 1 ثم 2 في الأعداد\n"
            "أضف 4 إلى الأعداد\nاحذف 1 من الأعداد\nرتب الأعداد\n"
            "اطبع الأعداد\nاعكس الأعداد\nاطبع الأعداد\n"
            "ضع «rumh» في الاسم\n"
            "اطبع الاسم بحروف كبيرة ثم الاسم بحروف صغيرة\n"
            "ضع قسّم «أ,ب,ج» على «,» في الحروف\n"
            "اطبع اجمع الحروف بـ«-»\n"
            "اطبع استبدل «يوسف» بـ«رُمح» في «مرحباً يوسف»\n"
            "ضع 0 ناقص 5 في سالب\nاطبع تقريب 3.6 ثم مطلق سالب\n"
        )
        self.assertEqual(
            run(src),
            "[2, 3, 4]\n[4, 3, 2]\nRUMH rumh\nأ-ب-ج\nمرحباً رُمح\n4 5\n",
        )

    def test_comments_and_hamza_flexibility(self):
        src = "ملاحظة: تعليق\n# تعليق آخر\nاذا صحيح اذن\nاطبع «نعم»\nنهاية الشرط\n"
        self.assertEqual(run(src), "نعم\n")


class TestErrors(unittest.TestCase):
    def test_syntax_error_arabic_line(self):
        # نهاية الكتلة الأخيرة تُستنتج من نهاية الملف (2.9.0)،
        # والنهاية الخاطئة تبقى خطأ عربياً برقم سطر
        self.assertEqual(run("إذا صحيح إذن\nاطبع «نعم»\n"), "نعم\n")
        result = run_rumh("إذا صحيح إذن\nاطبع «نعم»\nنهاية التكرار\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("نهاية", result.error.message)
        self.assertEqual(result.error.line, 3)
        self.assertEqual(run("اطبع ١٢٣\n"), "123\n")

    def test_runtime_errors_arabic_line(self):
        result = run_rumh("ضع 10 في س\nاطبع س مقسوم على 0\n")
        self.assertIn("القسمة على صفر", result.error.message)
        self.assertEqual(result.error.line, 2)
        result = run_rumh("اطبع مجهول\n")
        self.assertIn("لا أعرف الاسم", result.error.message)
        result = run_rumh(
            "ضع قائمة فيها 1 في س\nاطبع العنصر 5 من س\n")
        self.assertIn("طلبت العنصر 5 من قائمة طولها 1",
                      result.error.message)

    def test_common_mistakes_snapshot(self):
        # لقطة أخطاء شائعة: كل رسالة عربية برقم سطر وتلميح إصلاح،
        # وبلا تسرب رسائل المضيف الإنجليزية
        cases = [
            ("نهاية شرط خاطئة", "إذا صحيح إذن\nاطبع 1\nنهاية التكرار\n", 3,
             "نهاية التكرار"),
            ("متغير غير معرف", "اطبع المجهول\n", 1,
             "أضف متغيراً باسم"),
            ("قسمة على صفر", "اطبع 1 مقسوم على 0\n", 1,
             "لا يمكن القسمة على صفر"),
            ("عنصر خارج قائمة",
             "ضع قائمة فيها 1 في ق\nاطبع العنصر 5 من ق\n", 2,
             "طلبت العنصر 5 من قائمة طولها 1"),
            ("نداء دالة مجهولة", "ناد مجهولة عند 1\n", 1,
             "لا أعرف الاسم"),
            ("وسائط ناقصة",
             "دالة ضعف تأخذ س\nأرجع س\nنهاية الدالة\nاطبع ضعف عند\n",
             4, "تستقبل وسيطاً واحداً"),
            ("نص غير مغلق", "اطبع «مرحبا\n", 1, "إغلاق النص"),
            ("نقطة مفقودة",
             "إلى الكمبيوتر.\nاطبع 1\nوشكراً.\n", 2,
             "كل جملة تنتهي بنقطة"),
            ("نهاية دالة خاطئة", "دالة ف تأخذ س\nأرجع س\nنهاية الشرط\n", 3,
             "نهاية الشرط"),
            ("احذف غير موجود",
             "ضع قائمة فيها 1 في ق\nاحذف 9 من ق\n", 2,
             "تأكد منها قبل الحذف"),
            ("أضف لغير قائمة", "ضع 5 في ق\nأضف 1 إلى ق\n", 2,
             "«أضف» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها عدد"),
            ("مقارنة نص بعدد", "اطبع «أ» أكبر من 1\n", 1,
             "قارن عدداً بعدد أو نصاً بنص"),
            ("ملف غير موجود",
             "اطبع محتوى ملف «لا-يوجد-أبدا.txt»\n", 1,
             "الملف غير موجود"),
            ("استيراد مفقود", "استورد ملف «لا-يوجد.rumh»\n", 1,
             "تأكد من الاسم والمسار"),
            ("مكتبة مجهولة", "استعمل مكتبة الوهم\n", 1,
             "غير معروفة"),
            ("دالة مكتبة مجهولة",
             "استعمل مكتبة الرياضيات\nاطبع وهم من الرياضيات عند 1\n",
             2, "لا توجد «وهم»"),
            ("تكرار بنهاية خاطئة", "كرر 3 مرات\nاطبع 1\nنهاية الشرط\n", 3,
             "نهاية الشرط"),
            ("أرجع خارج دالة", "أرجع 5\n", 1,
             "«أرجع» تعمل فقط داخل دالة"),
            ("معلومة غير موجودة",
             "ضع بطاقة فيها الاسم «ي» في ت\nاطبع العمر من ت\n", 2,
             "غير موجودة في البطاقة"),
            ("رقم عنصر صفر",
             "ضع قائمة فيها 1 في ق\nاطبع العنصر 0 من ق\n", 2,
             "يبدأ من 1"),
        ]
        self.assertEqual(len(cases), 20)
        for name, src, line, needle in cases:
            with self.subTest(name):
                result = run_rumh(src)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIsNotNone(result.error)
                self.assertEqual(result.error.line, line)
                self.assertIn(needle, result.error.message)
                self.assertNotRegex(
                    result.error.message,
                    r"[A-Za-z]{4,}.*(not|between|instance)")

    def test_step_limit_stops_infinite_loop(self):
        result = run_rumh(
            "طالما صحيح\nاطبع 1\nنهاية التكرار\n", max_steps=50)
        self.assertEqual(result.returncode, 1)
        self.assertIn("تكرار لا ينتهي", result.error.message)


class TestModules(unittest.TestCase):
    def test_import_relative_stdlib_and_cycle(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "helpers.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("دالة ضعف تأخذ العدد\n"
                         "أرجع العدد مضروب في 2\nنهاية الدالة\n")
            result = run_rumh(
                "استورد ملف «helpers.rumh»\n"
                "استورد ملف «حساب»\n"
                "اطبع ضعف عند 21 ثم استدعِ حساب عاملي العدد 5\n",
                base_dir=tmp)
            self.assertEqual(result.stdout, "42 120\n")
            with open(os.path.join(tmp, "a.rumh"), "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «b.rumh»\n")
            with open(os.path.join(tmp, "b.rumh"), "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «a.rumh»\n")
            result = run_rumh("استورد ملف «a.rumh»\n", base_dir=tmp)
            self.assertEqual(result.returncode, 1)
            self.assertIn("استيراد دائري", result.error.message)


class TestCli(unittest.TestCase):
    def test_cli_runs_file_and_help(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "rumh_interpreter.py"),
             os.path.join(HERE, "examples", "example_v4.rumh")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("RUMH", proc.stdout)
        help_proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "rumh_interpreter.py"),
             "--help"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        self.assertEqual(help_proc.returncode, 0)
        self.assertIn("رُمح", help_proc.stdout)

class TestServerNamespaceStdlib(unittest.TestCase):
    def test_namespace_collision(self):
        result = run_rumh(
            "استورد ملف «نصوص» باسم نصوص\n"
            "دالة عكس_النص تأخذ النص\nأرجع «لي»\nنهاية الدالة\n"
            "اطبع عكس_النص عند «abc» ثم عكس_النص من نصوص عند «abc»\n")
        self.assertEqual(result.stdout, "لي cba\n")

    def test_stdlib_files_and_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "note.txt")
            result = run_rumh(
                "استورد ملف «ملفات» باسم ملفات\n"
                "استورد ملف «وقت» باسم وقت\n"
                f"كتابة_النص_في_ملف من ملفات عند «{path}» و «سلام»\n"
                f"اطبع قراءة_محتوى_ملف من ملفات عند «{path}»\n"
                "اطبع معرفة_تاريخ_اليوم من وقت عند\n")
            lines = result.stdout.splitlines()
            self.assertEqual(lines[0], "سلام")
            self.assertRegex(lines[1], r"^\d{4}-\d{2}-\d{2}$")

    def test_http_server_interpreter(self):
        import socket
        import threading
        import urllib.request
        import urllib.error
        from rumh_interpreter import Interpreter
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        interp = Interpreter(output_fn=lambda t: None)
        src = (
            f"خادم على المنفذ {port}\n"
            "عند طلب «/» أرجع صفحة عنوانها «موقعي» فيها "
            "عنوان كبير «مرحباً»\n"
            "عند طلب «/api» أرجع حوّل بطاقة فيها الحالة «يعمل» إلى نص\n"
            "وإلا أرجع «غير موجود»\n"
            "نهاية الخادم\n")
        thread = threading.Thread(target=interp.run, args=(src,),
                                  daemon=True)
        thread.start()
        try:
            import time as _t
            deadline = _t.time() + 10
            home = None
            while _t.time() < deadline:
                try:
                    with urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/", timeout=2) as resp:
                        home = resp.read().decode()
                    break
                except OSError:
                    _t.sleep(0.1)
            self.assertIsNotNone(home)
            self.assertIn("مرحباً", home)
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api", timeout=2) as resp:
                self.assertIn("يعمل", resp.read().decode())
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/nope", timeout=2)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            interp._server.shutdown()
            interp._server.server_close()

    def test_server_post_param_query_parity(self):
        import socket, threading, time as _t
        import urllib.parse, urllib.request
        from rumh_interpreter import Interpreter
        sock = socket.socket(); sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]; sock.close()
        interp = Interpreter(output_fn=lambda t: None)
        src = (f"خادم على المنفذ {port}\n"
               "عند طلب «/مستخدم/:الاسم» أرجع «مرحباً » زائد الاسم\n"
               "عند طلب «/صدى» أرجع الجسم\n"
               "عند طلب «/بحث» أرجع الكلمة من الاستعلام\n"
               "وإلا أرجع «غير موجود»\nنهاية الخادم\n")
        threading.Thread(target=interp.run, args=(src,), daemon=True).start()
        try:
            def get(path, data=None):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}" + path, data=data)
                return urllib.request.urlopen(req, timeout=2).read().decode()
            deadline = _t.time() + 10
            while True:
                try:
                    self.assertEqual(
                        get(urllib.parse.quote("/مستخدم/سارة")), "مرحباً سارة")
                    break
                except OSError:
                    if _t.time() > deadline: raise
                    _t.sleep(0.1)
            self.assertEqual(get(urllib.parse.quote("/صدى"), "جسم".encode()), "جسم")
            q = urllib.parse.urlencode({"الكلمة": "قوي"})
            self.assertEqual(get(urllib.parse.quote("/بحث") + "?" + q), "قوي")
        finally:
            interp._server.shutdown(); interp._server.server_close()

    def test_dynamic_field_args_escapes_case(self):
        from rumh_interpreter import Interpreter
        out = []
        interp = Interpreter(output_fn=out.append,
                             program_args=["سلام"])
        interp.run(
            "ضع بطاقة فيها العمر 18 في الشخص\n"
            "ضع «العمر» في المفتاح\n"
            "اطبع قيمة المفتاح من الشخص\n"
            "اطبع العنصر 1 من وسائط_البرنامج\n"
            "ضع «café» في النص\nاطبع النص بحروف كبيرة\n"
            "اطبع «أ\\nب»\n")
        self.assertEqual("".join(out), "18\nسلام\nCAFÉ\nأ\nب\n")

    def test_template_and_synonyms_three_ways(self):
        from rumh_interpreter import Interpreter
        ways = [
            "إلى الكمبيوتر.\nاجعل الاسم «يوسف».\nاجعل العمر 15.\n"
            "إذا العمر أكبر من 10 إذن.\nاطبع «مرحبا {الاسم}».\n"
            "لكل رقم من 1 إلى 3.\nاطبع رقم.\nنهاية التكرار.\n"
            "نهاية الشرط.\nوشكراً.\n",
            "إلى الكمبيوتر.\nجعل الاسم «يوسف».\nجعل العمر 15.\n"
            "إن العمر أكبر من 10 إذن.\nطباعة «مرحبا {الاسم}».\n"
            "كل رقم من 1 إلى 3.\nطباعة رقم.\nنهاية التكرار.\n"
            "نهاية الشرط.\nوشكراً.\n",
            "إلى الكمبيوتر.\nأود أن تجعل الاسم «يوسف».\n"
            "وضع 15 في العمر.\n"
            "لو العمر أكبر من 10 فطباعة «مرحبا {الاسم}».\n"
            "كل رقم من 1 إلى 3.\nهو يطبع رقم.\nنهاية التكرار.\n"
            "وشكراً.\n",
        ]
        outputs = []
        for src in ways:
            out = []
            Interpreter(output_fn=out.append).run(src)
            outputs.append("".join(out))
        self.assertEqual(outputs[0], "مرحبا يوسف\n1\n2\n3\n")
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[0], outputs[2])
        out = []
        Interpreter(output_fn=out.append).run(
            "اجعل الاسم «سارة»\nاطبع «{الاسم} {{قوس}} {} {1}»\n")
        self.assertEqual("".join(out), "سارة {قوس} {} {1}\n")


class TestMultiWordNames(unittest.TestCase):
    def test_declared_phrase_variable(self):
        out = run(
            "إلى الكمبيوتر.\n"
            "أضف متغير باسم العدد الأول.\n"
            "أضف متغير باسم العدد الثاني.\n"
            "العدد الأول هو 12.\n"
            "العدد الثاني هو 5.\n"
            "اطبع العدد الأول زائد العدد الثاني.\n"
            "وشكراً.\n")
        self.assertEqual(out, "17\n")

    def test_builtin_phrase_alias(self):
        out = run("اطبع طول وسائط البرنامج\n")
        self.assertEqual(out, "0\n")

    def test_phrase_name_in_template_and_declaration_value(self):
        # 2.14.0: {العدد الأول} و{العمر القادم} داخل القالب،
        # والتصريح بقيمة لا يُبتلع بصمت
        out = run(
            "إلى الكمبيوتر.\n"
            "أضف متغير باسم العدد الأول بقيمة 12.\n"
            "أضف متغير باسم العمر القادم.\n"
            "العمر القادم هو العدد الأول زائد 4.\n"
            "اطبع «العدد الأول هو {العدد الأول}».\n"
            "اطبع «العمر القادم هو {العمر القادم}».\n"
            "وشكراً.\n")
        self.assertEqual(
            out, "العدد الأول هو 12\nالعمر القادم هو 16\n")

    def test_template_expression_is_clear_error_not_literal(self):
        # 2.14.0: {العمر زائد 1} خطأ عربي واضح، لا طباعة حرفية صامتة
        for src in ("اجعل العمر 15\nاطبع «{العمر زائد 1}»\n",
                    "اجعل العمر 15\nاطبع «{العمر + 1}»\n"):
            result = run_rumh(src)
            self.assertIsNotNone(result.error)
            self.assertIn("لا يحسب تعبيراً", result.error.format())

    def test_field_assignment_natural_forms(self):
        # 2.14.0: النقط من نفسه هي... واجعل العمر من التلميذ...
        out = run(
            "إلى الكمبيوتر.\n"
            "صنف لاعب.\n"
            "عنده الاسم ثم النقط.\n"
            "دالة العب تأخذ الزيادة.\n"
            "النقط من نفسه هي النقط من نفسه زائد الزيادة.\n"
            "أرجع النقط من نفسه.\n"
            "نهاية الدالة.\n"
            "نهاية الصنف.\n"
            "أضف متغير باسم البطل.\n"
            "البطل هو لاعب جديد الاسم «يوسف» ثم النقط 10.\n"
            "اطبع العب من البطل عند 5.\n"
            "اجعل النقط من البطل 20.\n"
            "اطبع «النقط الآن {النقط من البطل}».\n"
            "وشكراً.\n")
        self.assertEqual(out, "15\nالنقط الآن 20\n")

    def test_library_phrase_names(self):
        # أسماء دوال المكتبات عبارات بمسافة في سياق النداء:
        # «استبدل بنمط من الأنماط عند ...» والشرطة للتوافق فقط
        out = run(
            "إلى الكمبيوتر.\n"
            "اطبع استبدل بنمط من الأنماط عند «a1b22c»"
            " و «[0-9]+» و «#».\n"
            "اطبع قسّم بنمط من الأنماط عند «يوسف، سارة»"
            " و «، +».\n"
            "أضف متغير باسم النص.\n"
            "أضف متغير باسم الصفوف.\n"
            "النص هي «الاسم,المدينة\\nيوسف,الرباط\\n».\n"
            "الصفوف هي اقرأ جدول من البيانات عند النص.\n"
            "اطبع الصفوف.\n"
            "اطبع نص جدول من البيانات عند الصفوف.\n"
            "أضف متغير باسم الوثيقة.\n"
            "الوثيقة هي حلّل XML من البيانات"
            " عند «<جذر><اسم>رُمح</اسم></جذر>».\n"
            "اطبع نص XML من البيانات عند الوثيقة.\n"
            "اطبع فرق أيام من التاريخ"
            " عند «2027-01-01» و «2026-12-19».\n"
            "اطبع أضف أيام من التاريخ عند «2026-12-19» و 20.\n"
            "اطبع يوم الأسبوع من التاريخ عند «2026-12-27».\n"
            "وشكراً.\n")
        self.assertEqual(
            out,
            "a#b#c\n['يوسف', 'سارة']\n"
            "[{'الاسم': 'يوسف', 'المدينة': 'الرباط'}]\n"
            "الاسم,المدينة\nيوسف,الرباط\n\n"
            "<جذر><اسم>رُمح</اسم></جذر>\n13\n2027-01-08\nالأحد\n")

    def test_library_phrase_guard_and_underscore_compat(self):
        # العبارة العادية المصرح بها لا تُبتلع، والشرطة السفلية
        # القديمة تبقى تعمل للتوافق
        out = run(
            "أضف متغير باسم يوم الأسبوع.\n"
            "يوم الأسبوع هي «الأحد».\n"
            "اطبع يوم الأسبوع.\n"
            "اطبع استبدل_بنمط من الأنماط عند «a1b»"
            " و «[0-9]» و «#».\n")
        self.assertEqual(out, "الأحد\na#b\n")

    def test_phrase_not_merged_inside_string(self):
        out = run(
            "أضف متغير باسم العدد الأول.\n"
            "العدد الأول هو 3.\n"
            "اطبع «العدد الأول».\n"
            "اطبع العدد الأول.\n")
        self.assertEqual(out, "العدد الأول\n3\n")


if __name__ == "__main__":
    unittest.main()
