"""اختبارات Windows الحقيقية: تُشغَّل في CI على windows-latest.

تُتخطى على غير Windows. تبني برامج رُمح ملفات .exe بمترجم
MinGW-w64 من PATH وتشغّلها: أول برنامج، التعبيرات النمطية،
المهمة المؤجلة، المولد، ملف باسم عربي، أمر نظام.
"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "converter"))

FIRST = """إلى الكمبيوتر.

أضف متغير باسم المجموع.

أضف متغير باسم النقط.

النقط هي: 14-9-17.

أريد أن تحسب لي مجموع النقط، وتحفظه في المجموع.

ثم اطبع «المجموع هو {المجموع}».

وشكراً.
"""

FEATURES = """استعمل مكتبة الأنماط
اطبع طابق من الأنماط عند «يوسف123» و «[0-9]+»
اطبع ابحث من الأنماط عند «العمر 15 سنة» و «[0-9]+»
ضع 1 في العداد
دالة عدّ تأخذ مهمل
زد العداد بمقدار 10
أرجع العداد
نهاية الدالة
ضع ابدأ مهمة عدّ عند 0 في المهمة
اطبع نتيجة مهمة المهمة
اطبع العداد
دالة مولدة أعداد تأخذ الحد
ضع 1 في الحالي
طالما الحالي أصغر من أو يساوي الحد
أعط الحالي
زد الحالي بمقدار 1
نهاية التكرار
نهاية الدالة
لكل عنصر في أعداد عند 3
اطبع عنصر
نهاية التكرار
احفظ «سلام ويندوز» في ملف «ملف_عربي.txt»
اطبع محتوى ملف «ملف_عربي.txt»
ضع شغّل من النظام عند «echo rumh-win» في الناتج
اطبع الرمز من الناتج
"""

EXPECTED_FEATURES = "صحيح\n15\n11\n1\n1\n2\n3\nسلام ويندوز\n0\n"


@unittest.skipUnless(os.name == "nt", "Windows فقط")
class TestWindows(unittest.TestCase):
    def build_and_run(self, source, name="برنامج"):
        from rumhc import Compiler
        with tempfile.TemporaryDirectory() as tmp:
            c_code = Compiler().compile(source, base_dir=tmp)
            c_path = os.path.join(tmp, "prog.c")
            exe = os.path.join(tmp, name + ".exe")
            with open(c_path, "w", encoding="utf-8") as fh:
                fh.write(c_code)
            cc = os.environ.get("CC", "gcc")
            build = subprocess.run(
                [cc, "-O0", "-std=gnu11", "-o", exe, c_path,
                 "-lws2_32", "-lshell32"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=300)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run(
                [exe], capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                cwd=tmp, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            return run.stdout

    def test_first_program(self):
        self.assertEqual(self.build_and_run(FIRST, "سلام"),
                         "المجموع هو 40\n")

    def test_features(self):
        self.assertEqual(self.build_and_run(FEATURES),
                         EXPECTED_FEATURES)

    def test_rumh_command(self):
        rumh = os.path.join(HERE, "rumh.py")
        out = subprocess.run(
            [sys.executable, rumh, "version"], capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("2.14.0", out.stdout)
        doc = subprocess.run(
            [sys.executable, rumh, "doctor"], capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=120)
        self.assertIn("Windows", doc.stdout)


if __name__ == "__main__":
    unittest.main()
