"""اختبارات المترجم الأصلي: رُمح -> ملف تنفيذي بلا Python وقت التشغيل."""
import http.server
import socket
import urllib.request
import urllib.error
import os
import subprocess
import threading
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(HERE, "..", "converter", "examples")


def compile_and_run(source=None, example=None, stdin="", cwd=None, env=None,
                    timeout=None):
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "prog.rumh")
        if example:
            src = os.path.join(EXAMPLES, example)
        else:
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(source)
        exe = os.path.join(tmp, "prog")
        build = subprocess.run(
            [sys.executable, os.path.join(HERE, "rumhc.py"), src, "-o", exe],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert build.returncode == 0, build.stderr
        # بيئة فارغة إلا محرك SDL الوهمي حتى تعمل أمثلة الواجهة
        # بلا شاشة في الاختبارات وCI
        run = subprocess.run(
            [exe], input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env if env is not None else
            {"SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"},
            cwd=cwd or tmp, timeout=timeout)
        return run


class TestNative(unittest.TestCase):
    def test_grades_example(self):
        r = compile_and_run(example="example_full.arpy")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("المعدل العام 12.0", r.stdout)
        self.assertIn("التقدير مقبول", r.stdout)

    def test_v3_card_try_class(self):
        r = compile_and_run(example="example_v3.rumh")
        self.assertEqual(
            r.stdout,
            "يوسف 15\nالسري بين 1 و100\nلا يمكن القسمة على صفر\n"
            "يوسف 50\n9.0 1024\n")

    def test_v4_method_list_text(self):
        r = compile_and_run(example="example_v4.rumh")
        self.assertEqual(r.stdout, "50\n[2, 3, 4]\nRUMH\nفيه um\n")

    def test_v7_inheritance(self):
        r = compile_and_run(example="example_v7.rumh")
        lines = r.stdout.splitlines()
        self.assertEqual(lines[:3],
                         ["15 الأسود", "يوسف - سارة - أحمد", "مرحباً رُمح"])

    def test_recursion_and_loops(self):
        src = (
            "دالة عاملي تأخذ العدد\n"
            "إذا العدد أصغر من أو يساوي 1 إذن\n"
            "أرجع 1\n"
            "نهاية الشرط\n"
            "أرجع العدد مضروب في عاملي عند العدد ناقص 1\n"
            "نهاية الدالة\n"
            "اطبع عاملي عند 10\n"
            "ضع 0 في المجموع\n"
            "لكل رقم من 1 إلى 100\n"
            "زد المجموع بمقدار رقم\n"
            "نهاية التكرار\n"
            "اطبع المجموع\n"
        )
        r = compile_and_run(source=src)
        self.assertEqual(r.stdout, "3628800\n5050\n")

    def test_ask_input(self):
        src = ("اسأل «ما اسمك؟» وضع الجواب في الاسم\n"
               "اسأل عن عدد «كم عمرك؟» وضع الجواب في العمر\n"
               "اطبع الاسم ثم العمر زائد 1\n")
        r = compile_and_run(source=src, stdin="سارة\n17\n")
        self.assertIn("سارة 18", r.stdout)

    def test_arabic_runtime_error_line(self):
        r = compile_and_run(source="ضع 10 في س\nاطبع س مقسوم على 0\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("السطر 2", r.stderr)
        self.assertIn("القسمة على صفر", r.stderr)


    def test_index_out_of_range_error_details(self):
        # خطأ العنصر خارج الحدود يقول الرقم المطلوب والطول،
        # والقائمة الفارغة تُسمّى فارغة، في الأصلي والمفسّر معاً
        cases = [
            ("أضف قائمة باسم النقط.\nالنقط هي: 12-14-28.\n"
             "اطبع العنصر 10 من النقط.\n",
             ("العنصر 10", "طولها 3")),
            ("أضف قائمة باسم النقط.\nالنقط هي قائمة فارغة.\n"
             "اطبع أول عنصر من النقط.\n",
             ("القائمة فارغة",)),
            ("اطبع العنصر 10 من «سارة».\n",
             ("العنصر 10", "طوله 4")),
        ]
        for source, needles in cases:
            r = compile_and_run(source=source)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            for needle in needles:
                self.assertIn(needle, r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            for needle in needles:
                self.assertIn(needle, r.stderr)

    def test_missing_card_field_error_details(self):
        # خطأ المعلومة المفقودة يسمّيها ويذكر الموجود في البطاقة
        # فعلاً، والبطاقة الفارغة تُسمّى فارغة، في الأصلي والمفسّر
        cases = [
            ("أنشئ بطاقة باسم الطالب.\n"
             "    الاسم بقيمة «سارة».\n"
             "    النقطة بقيمة 16.\n"
             "نهاية البطاقة.\n"
             "اطبع العمر من الطالب.\n",
             ("المعلومة «العمر» غير موجودة", "الموجود فيها: الاسم")),
            ("ضع بطاقة فارغة في الطالب.\n"
             "اطبع العمر من الطالب.\n",
             ("المعلومة «العمر» غير موجودة", "البطاقة فارغة")),
        ]
        for source, needles in cases:
            r = compile_and_run(source=source)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            for needle in needles:
                self.assertIn(needle, r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            for needle in needles:
                self.assertIn(needle, r.stderr)

    def test_undefined_name_error_suggests_close_name(self):
        # خطأ الاسم غير المعرّف موحّد بين الأصلي والمفسّر،
        # ويقترح أقرب اسم معرّف عند خطأ إملائي قريب، ويوجّه
        # إلى التصريح أولاً؛ والاسم البعيد بلا اقتراح
        cases = [
            ("ضع 40 في المجموع.\n"
             "اطبع المجموعع.\n",
             ("لا أعرف الاسم «المجموعع»",
              "هل تقصد «المجموع»؟", "أضف متغيراً"), True),
            ("ضع 40 في المجموع.\n"
             "اطبع الزقزقة.\n",
             ("لا أعرف الاسم «الزقزقة»", "أضف متغيراً"), False),
        ]
        for source, needles, suggests in cases:
            outputs = []
            r = compile_and_run(source=source)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            for stderr in outputs:
                for needle in needles:
                    self.assertIn(needle, stderr)
                if not suggests:
                    self.assertNotIn("هل تقصد", stderr)

    def test_wrong_arg_count_error_details(self):
        # خطأ عدد الوسائط يقول المتوقع والمرسل بصيغة عربية
        # صحيحة العدد (وسيطاً واحداً/وسيطين/لا شيء)، موحداً
        # بين الأصلي والمفسّر، ومنه دالة داخل بطاقة
        cases = [
            ("دالة ضعف تأخذ س\nأرجع س\nنهاية الدالة\n"
             "اطبع ضعف عند 1 و 2\n",
             ("الدالة «ضعف» تستقبل وسيطاً واحداً",
              "وقد أعطيتها وسيطين")),
            ("دالة جمع تأخذ الأول و الثاني\nأرجع الأول\n"
             "نهاية الدالة\nاطبع جمع عند\n",
             ("الدالة «جمع» تستقبل وسيطين",
              "وقد أعطيتها لا شيء")),
            ("دالة ضعف تأخذ س\nأرجع س\nنهاية الدالة\n"
             "ضع بطاقة فيها الحساب ضعف في الأداة\n"
             "اطبع الحساب من الأداة عند 1 و 2\n",
             ("الدالة «الحساب» تستقبل وسيطاً واحداً",
              "وقد أعطيتها وسيطين")),
        ]
        for source, needles in cases:
            outputs = []
            r = compile_and_run(source=source)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            for stderr in outputs:
                for needle in needles:
                    self.assertIn(needle, stderr)
                self.assertNotIn("عدد الوسائط غير صحيح", stderr)

    def test_type_error_names_given_type(self):
        # خطأ النوع يقول للمبتدئ ماذا أعطى فعلاً (نص/عدد/قائمة)
        # لا المطلوب وحده، موحداً بين الأصلي والمفسّر، وبلا
        # رسالة عامة «خلطت بين أنواع» من خطأ المضيف
        cases = [
            ("اطبع «سارة» مضروب في 2\n",
             ("العملية تحتاج إلى أعداد", "أحد طرفيها نص")),
            ("إذا 5 أكبر من «سارة» إذن\nاطبع 1\nنهاية الشرط\n",
             ("لا يمكن مقارنة «عدد» بـ«نص»",)),
            ("اطبع طول 5\n",
             ("«طول» يحتاج إلى نص أو قائمة أو بطاقة",
              "القيمة التي أعطيتها عدد")),
            ("ضع قائمة فيها «أ» ثم «ب» في الحروف\n"
             "اطبع مجموع الحروف\n",
             ("«مجموع» يحتاج إلى أعداد", "أحد عناصرها نص")),
            ("اطبع العنصر «الأول» من «سارة»\n",
             ("رقم العنصر يجب أن يكون عدداً", "الذي أعطيته نص")),
            ("لكل عدد في 5\nاطبع عدد\nنهاية التكرار\n",
             ("«لكل» تحتاج إلى قائمة أو نص أو بطاقة",
              "القيمة التي أعطيتها عدد")),
        ]
        for source, needles in cases:
            outputs = []
            r = compile_and_run(source=source)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            for stderr in outputs:
                for needle in needles:
                    self.assertIn(needle, stderr)
                self.assertNotIn("خلطت بين أنواع", stderr)

    def test_sqrt_error_names_value_and_type(self):
        # جذر عدد سالب أو غير عدد: رسالة محددة تسمّي القيمة
        # أو النوع المعطى، موحدة بين الأصلي والمفسّر، وبلا
        # رسالتي المضيف العامتين «قيمة لا تصلح هنا» و«خلطت
        # بين أنواع» اللتين كانتا تصلان المبتدئ من المفسّر
        cases = [
            ("اطبع الجذر التربيعي لـ -4\n",
             ("«الجذر التربيعي» يحتاج إلى عدد غير سالب",
              "الذي أعطيته -4، وهو سالب")),
            ("اطبع الجذر التربيعي لـ «سارة»\n",
             ("«الجذر التربيعي» يحتاج إلى عدد غير سالب",
              "القيمة التي أعطيتها نص")),
            ("اطبع الجذر التربيعي لـ صحيح\n",
             ("«الجذر التربيعي» يحتاج إلى عدد غير سالب",
              "القيمة التي أعطيتها قيمة منطقية")),
        ]
        for source, needles in cases:
            outputs = []
            r = compile_and_run(source=source)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            for stderr in outputs:
                for needle in needles:
                    self.assertIn(needle, stderr)
                self.assertNotIn("قيمة لا تصلح هنا", stderr)
                self.assertNotIn("خلطت بين أنواع", stderr)

    def test_loop_bounds_must_be_numbers_no_hang(self):
        # حدّا «لكل س من … إلى …» غير العددين كانا يعلّقان
        # الأصلي: as_double يقرأ مؤشر النص/القائمة عدداً
        # ضخماً فلا تنتهي الحلقة، والمفسّر يعطي رسالة عامة،
        # والقيمة المنطقية تمرّ صامتة 1. الآن خطأ عربي محدد
        # يسمّي الحد ونوع ما أُعطي، موحداً بين الطبقتين.
        # مهلة التشغيل صريحة حتى يفشل الاختبار بدل أن
        # يعلّق المجموعة إن رجع التعليق
        cases = [
            ("لكل س من «أ» إلى 5\nاطبع س\nنهاية التكرار\n",
             ("حدّا التكرار يحتاجان إلى عددين",
              "حد البداية الذي أعطيته نص")),
            ("لكل س من 1 إلى «خمسة»\nاطبع س\nنهاية التكرار\n",
             ("حدّا التكرار يحتاجان إلى عددين",
              "حد النهاية الذي أعطيته نص")),
            ("ضع قائمة فيها 1 ثم 2 في الأعداد\n"
             "لكل س من الأعداد إلى 5\nاطبع س\nنهاية التكرار\n",
             ("حدّا التكرار يحتاجان إلى عددين",
              "حد البداية الذي أعطيته قائمة")),
            ("لكل س من صحيح إلى 3\nاطبع س\nنهاية التكرار\n",
             ("حدّا التكرار يحتاجان إلى عددين",
              "حد البداية الذي أعطيته قيمة منطقية")),
            ("لكل س من 1 إلى صحيح\nاطبع س\nنهاية التكرار\n",
             ("حدّا التكرار يحتاجان إلى عددين",
              "حد النهاية الذي أعطيته قيمة منطقية")),
        ]
        for source, needles in cases:
            outputs = []
            try:
                r = compile_and_run(source=source, timeout=10)
            except subprocess.TimeoutExpired:
                self.fail("علّق الأصلي على حد تكرار غير عددي: "
                          + source.splitlines()[0])
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                try:
                    r = subprocess.run(
                        [sys.executable,
                         os.path.join(HERE, "..", "converter",
                                      "rumh_interpreter.py"), src],
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                        timeout=10)
                except subprocess.TimeoutExpired:
                    self.fail("علّق المفسّر على حد تكرار غير عددي: "
                              + source.splitlines()[0])
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            for stderr in outputs:
                for needle in needles:
                    self.assertIn(needle, stderr)
                self.assertNotIn("خلطت بين أنواع", stderr)

    def test_repeat_count_and_sleep_must_be_numbers_no_hang(self):
        # عائلة أخيرة من سبب حدّي التكرار نفسه: عدد يُمرَّر
        # بلا فحص نوع. «كرر … مرات» بعدد نصي أو قائمة كان
        # يعلّق الأصلي (as_double يقرأ المؤشر عدداً ضخماً)
        # ويعطي المفسّر رسالة مضيف عامة، و«انتظر … ثواني»
        # بغير عدد كان يُتجاهل صامتاً في الأصلي وبرسالة
        # عامة في المفسّر، والقيمة المنطقية تمرّ 1 في
        # العائلتين والطبقتين. الآن خطأ عربي محدد موحّد
        # يسمّي نوع ما أُعطي، ومهلة صريحة لكل تشغيل حتى
        # يفشل الاختبار بدل أن يعلّق المجموعة إن رجع التعليق
        cases = [
            ("كرر «ثلاث» مرات\nاطبع «أ»\nنهاية التكرار\n",
             ("عدد مرات التكرار يجب أن يكون عدداً",
              "الذي أعطيته نص")),
            ("ضع قائمة فيها 1 ثم 2 في الأعداد\n"
             "كرر الأعداد مرات\nاطبع «أ»\nنهاية التكرار\n",
             ("عدد مرات التكرار يجب أن يكون عدداً",
              "الذي أعطيته قائمة")),
            ("كرر صحيح مرات\nاطبع «أ»\nنهاية التكرار\n",
             ("عدد مرات التكرار يجب أن يكون عدداً",
              "الذي أعطيته قيمة منطقية")),
            ("انتظر «أ» ثواني\nاطبع «انتهى»\n",
             ("مدة الانتظار يجب أن تكون عدداً من الثواني",
              "الذي أعطيته نص")),
            ("ضع قائمة فيها 1 في الأعداد\n"
             "انتظر الأعداد ثواني\nاطبع «انتهى»\n",
             ("مدة الانتظار يجب أن تكون عدداً من الثواني",
              "الذي أعطيته قائمة")),
            ("انتظر صحيح ثواني\nاطبع «انتهى»\n",
             ("مدة الانتظار يجب أن تكون عدداً من الثواني",
              "الذي أعطيته قيمة منطقية")),
        ]
        for source, needles in cases:
            outputs = []
            try:
                r = compile_and_run(source=source, timeout=10)
            except subprocess.TimeoutExpired:
                self.fail("علّق الأصلي على عدد غير عددي: "
                          + source.splitlines()[0])
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                try:
                    r = subprocess.run(
                        [sys.executable,
                         os.path.join(HERE, "..", "converter",
                                      "rumh_interpreter.py"), src],
                        capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                        timeout=10)
                except subprocess.TimeoutExpired:
                    self.fail("علّق المفسّر على عدد غير عددي: "
                              + source.splitlines()[0])
            self.assertNotEqual(r.returncode, 0, r.stdout)
            outputs.append(r.stderr)
            for stderr in outputs:
                for needle in needles:
                    self.assertIn(needle, stderr)
                self.assertNotIn("قيمة لا تصلح هنا", stderr)
                self.assertNotIn("خلطت بين أنواع", stderr)
        # العدد الصحيح ما زال يعمل في العائلتين والطبقتين،
        # والانتظار قصير (0.1 ثانية) فلا يطيل الاختبار
        valid = ("كرر 3 مرات\nاطبع «أ»\nنهاية التكرار\n"
                 "انتظر 0.1 ثواني\nاطبع «انتهى»\n")
        r = compile_and_run(source=valid, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "أ\nأ\nأ\nانتهى\n")
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "prog.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(valid)
            r = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), src],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "أ\nأ\nأ\nانتهى\n")

    def test_negative_sleep_is_arabic_error_not_silent(self):
        # الانتظار السالب كان يُتجاهل صامتاً في الأصلي
        # (ينتهي فوراً بنجاح) ويعطي رسالة مضيف عامة في
        # المفسّر. الآن خطأ عربي محدد موحّد يسمّي القيمة،
        # على نمط رسالة الجذر، والصفر يبقى مقبولاً
        source = "انتظر -1 ثواني\nاطبع «انتهى»\n"
        outputs = []
        r = compile_and_run(source=source, timeout=10)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        outputs.append(r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "prog.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(source)
            r = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), src],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        outputs.append(r.stderr)
        for stderr in outputs:
            self.assertIn("مدة الانتظار يجب أن تكون عدداً غير سالب",
                          stderr)
            self.assertIn("الذي أعطيته -1", stderr)
            self.assertNotIn("قيمة لا تصلح هنا", stderr)
        valid = "انتظر 0 ثواني\nاطبع «انتهى»\n"
        r = compile_and_run(source=valid, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "انتهى\n")

    def test_repeat_count_negative_or_fractional_not_silent(self):
        # عدد مرات تكرار سالب كان يمرّ صفر مرات صامتاً في
        # الأصلي والمفسّر، فيظن المبتدئ أن الحلقة اشتغلت.
        # الآن خطأ عربي محدد موحّد يسمّي القيمة على نمط
        # رسالتي الجذر والانتظار السالب، والصفر يبقى مقبولاً
        source = "كرر -3 مرات\nاطبع «أ»\nنهاية التكرار\nاطبع «انتهى»\n"
        outputs = []
        r = compile_and_run(source=source, timeout=10)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        outputs.append(r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "prog.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(source)
            r = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), src],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        outputs.append(r.stderr)
        for stderr in outputs:
            self.assertIn("عدد مرات التكرار يجب أن يكون عدداً غير سالب",
                          stderr)
            self.assertIn("الذي أعطيته -3", stderr)
            self.assertNotIn("قيمة لا تصلح هنا", stderr)
        valid = "كرر 0 مرات\nاطبع «أ»\nنهاية التكرار\nاطبع «انتهى»\n"
        r = compile_and_run(source=valid, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "انتهى\n")
        # والكسري كان يُقتطع صامتاً (2.5 تصير مرتين)
        frac = "كرر 2.5 مرات\nاطبع «أ»\nنهاية التكرار\n"
        r = compile_and_run(source=frac, timeout=10)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("عدد مرات التكرار يجب أن يكون عدداً بلا كسر",
                      r.stderr)
        self.assertIn("الذي أعطيته 2.5", r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "prog.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(frac)
            r = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), src],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("عدد مرات التكرار يجب أن يكون عدداً بلا كسر",
                      r.stderr)
        self.assertIn("الذي أعطيته 2.5", r.stderr)
        # والعدد التام بصيغة عشرية (ناتج قسمة مثلاً) يعمل
        whole = "كرر 6 / 2 مرات\nاطبع «أ»\nنهاية التكرار\n"
        r = compile_and_run(source=whole, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "أ\nأ\nأ\n")

    def test_fractional_index_and_randint_bounds_not_silent(self):
        # رقم عنصر كسري كان يُقتطع صامتاً (1.9 تصير 1) في
        # الأصلي والمفسّر، والقيمة المنطقية تمرّ 1 في الأصلي
        # وحده، وحدّا العشوائي الكسريان يُقتطعان، والمعكوسان
        # يبدّلهما الأصلي صامتاً ويعطي المفسّر رسالة عامة.
        # الآن خطأ عربي محدد موحّد يسمّي القيمة في الطبقتين،
        # والعدد التام بصيغة عشرية يبقى يعمل.
        cases = [
            ("ضع قائمة فيها 10 ثم 20 في ق\n"
             "اطبع العنصر 1.9 من ق\n",
             "رقم العنصر يجب أن يكون عدداً بلا كسر",
             "الذي أعطيته 1.9"),
            ("ضع قائمة فيها 10 ثم 20 في ق\n"
             "اطبع العنصر صحيح من ق\n",
             "رقم العنصر يجب أن يكون عدداً",
             "قيمة منطقية"),
            ("اطبع عدد عشوائي من 1.9 إلى 3\n",
             "حدّا العدد العشوائي يجب أن يكونا عددين بلا كسر",
             "الذي أعطيته 1.9"),
            ("اطبع عدد عشوائي من 5 إلى 1\n",
             "الحد الأدنى للعدد العشوائي أكبر من الحد الأعلى",
             "من 5 إلى 1"),
            ("اطبع عدد عشوائي من صحيح إلى 3\n",
             "حدّا العدد العشوائي يجب أن يكونا عددين",
             "قيمة منطقية"),
        ]
        for source, phrase, value in cases:
            outputs = []
            r = compile_and_run(source=source, timeout=10)
            self.assertNotEqual(r.returncode, 0, (source, r.stdout))
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10)
            self.assertNotEqual(r.returncode, 0, (source, r.stdout))
            outputs.append(r.stderr)
            for stderr in outputs:
                self.assertIn(phrase, stderr, source)
                self.assertIn(value, stderr, source)
                self.assertNotIn("قيمة لا تصلح هنا", stderr, source)
        valid = ("ضع قائمة فيها 10 ثم 20 في ق\n"
                 "ضع 4 / 2 في ن\n"
                 "اطبع العنصر ن من ق\n"
                 "اطبع عدد عشوائي من 6 / 2 إلى 3\n")
        r = compile_and_run(source=valid, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "20\n3\n")

    def test_exit_code_not_silent_or_generic(self):
        # رمز خروج كسري كان يُقتطع صامتاً (2.5 تصير 2)
        # والمنطقي يمرّ 1 في الأصلي والمفسّر، والنصي يعطي
        # رسالة عامة في المفسّر ويقرأ مؤشره عدداً في الأصلي.
        # الآن خطأ عربي محدد موحّد يسمّي القيمة في الطبقتين،
        # والعدد التام بصيغة عشرية يبقى يعمل برمزه نفسه.
        cases = [
            ("أنهِ برمز 2.5\n",
             "رمز الخروج يجب أن يكون عدداً بلا كسر",
             "الذي أعطيته 2.5"),
            ("أنهِ برمز صحيح\n",
             "رمز الخروج يجب أن يكون عدداً",
             "قيمة منطقية"),
            ("أنهِ برمز «أ»\n",
             "رمز الخروج يجب أن يكون عدداً",
             "الذي أعطيته نص"),
        ]
        for source, phrase, value in cases:
            outputs = []
            r = compile_and_run(source=source, timeout=10)
            self.assertNotEqual(r.returncode, 0, (source, r.stdout))
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10)
            self.assertNotEqual(r.returncode, 0, (source, r.stdout))
            outputs.append(r.stderr)
            for stderr in outputs:
                self.assertIn(phrase, stderr, source)
                self.assertIn(value, stderr, source)
                self.assertNotIn("قيمة لا تصلح هنا", stderr, source)
        valid = "اطبع «قبل»\nأنهِ برمز 6 / 2\nاطبع «بعد»\n"
        r = compile_and_run(source=valid, timeout=10)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertEqual(r.stdout, "قبل\n")
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "prog.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(valid)
            r = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), src],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertEqual(r.stdout, "قبل\n")

    def test_boolean_is_not_a_number_in_arithmetic(self):
        # القيمة المنطقية كانت تمرّ عدداً (صحيح = 1) صامتاً
        # في الأصلي وحده: حساباً وتقريباً ومطلقاً ومجموعاً
        # وناقصاً، بينما يرفضها المفسّر برسالة عربية محددة.
        # الآن الطبقتان ترفضانها بنفس الرسالة، والحساب
        # العادي يبقى كما هو.
        cases = [
            ("اطبع صحيح زائد 1\n", "العملية تحتاج إلى أعداد"),
            ("اطبع تقريب صحيح\n", "«تقريب» يحتاج إلى عدد"),
            ("اطبع مطلق صحيح\n", "«مطلق» يحتاج إلى عدد"),
            ("اطبع مجموع قائمة فيها صحيح ثم 2\n",
             "«مجموع» يحتاج إلى أعداد"),
            ("اطبع ناقص صحيح\n", "«ناقص» يحتاج إلى عدد"),
        ]
        for source, phrase in cases:
            outputs = []
            r = compile_and_run(source=source, timeout=10)
            self.assertNotEqual(r.returncode, 0, (source, r.stdout))
            outputs.append(r.stderr)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                r = subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10)
            self.assertNotEqual(r.returncode, 0, (source, r.stdout))
            outputs.append(r.stderr)
            for stderr in outputs:
                self.assertIn(phrase, stderr, source)
                self.assertIn("قيمة منطقية", stderr, source)
        valid = ("اطبع 1 زائد 2 ثم تقريب 2.6 ثم مطلق ناقص 3 "
                 "ثم مجموع قائمة فيها 1 ثم 2\n")
        r = compile_and_run(source=valid, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "3 3 3 3\n")

    def test_boolean_is_not_a_number_in_comparison(self):
        # المنطقي كان يساوي 1 ويقارَن بعدد صامتاً في الطبقتين
        # (صحيح يساوي 1، وصحيح أكبر من 0، وصحيح في قائمة
        # فيها 1)، خلافاً لرفضه في الحساب. الآن المساواة
        # بلا تطابق نوع تعطي خطأً منطقياً كما مع النص،
        # والترتيب خطأ عربي محدد، ومساواة المنطقي بنفسه تبقى.
        equal_cases = [
            ("اطبع صحيح يساوي 1\n", "خطأ\n"),
            ("اطبع خطأ يساوي 0\n", "خطأ\n"),
            ("اطبع صحيح لا يساوي 1\n", "صحيح\n"),
            ("اطبع صحيح في قائمة فيها 1 ثم 2\n", "خطأ\n"),
            ("اطبع صحيح يساوي صحيح ثم 1 يساوي 1\n",
             "صحيح صحيح\n"),
        ]
        order_cases = [
            "اطبع صحيح أكبر من 0\n",
            "اطبع صحيح أكبر من خطأ\n",
        ]
        def run_both(source):
            outs = []
            r = compile_and_run(source=source, timeout=10)
            outs.append(r)
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        for source, expected in equal_cases:
            for r in run_both(source):
                self.assertEqual(r.returncode, 0, (source, r.stderr))
                self.assertEqual(r.stdout, expected, source)
        for source in order_cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn("لا يمكن مقارنة", r.stderr, source)
                self.assertIn("قيمة منطقية", r.stderr, source)

    def test_sort_and_min_max_do_not_compare_booleans(self):
        # الترتيب كان يمرّ صامتاً على المنطقي والمختلط في
        # الأصلي (المقارنة ترجع صفراً فيبقى الترتيب كما هو)،
        # والمفسّر يعامل صحيح عدداً في الأكبر والأصغر والترتيب،
        # خلافاً لرفض مقارنة الترتيب نفسها. الآن خطأ عربي
        # محدد واحد في الطبقتين، وترتيب الأعداد والنصوص يبقى.
        cases = [
            "اطبع أصغر عنصر من قائمة فيها صحيح ثم 2\n",
            "اطبع أكبر عنصر من قائمة فيها صحيح ثم خطأ\n",
            "ضع قائمة فيها صحيح ثم 1 في ق\nرتب ق\nاطبع ق\n",
            "ضع قائمة فيها «ب» ثم 1 في ق\nرتب ق\nاطبع ق\n",
        ]
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        for source in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn("لا يمكن مقارنة", r.stderr, source)
        valid = ("ضع قائمة فيها 3 ثم 1 ثم 2 في ق\nرتب ق\n"
                 "اطبع ق\n"
                 "اطبع أصغر عنصر من ق ثم أكبر عنصر من ق\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "[1, 2, 3]\n1 3\n")

    def test_last_of_empty_says_empty_not_numbering(self):
        # «آخر عنصر» من قائمة فارغة كان يقول «الترقيم يبدأ
        # من 1» لأن الرقم المحسوب صفر، وهو مضلل: المشكلة
        # الفراغ لا الترقيم، كما يقول «أول عنصر» أصلاً.
        cases = [
            ("ضع قائمة فارغة في ق\nاطبع آخر عنصر من ق\n",
             "القائمة فارغة"),
            ("اطبع آخر حرف من «»\n", "النص فارغ"),
        ]
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        # العنصر 0 من قائمة غير فارغة يبقى خطأ ترقيم،
        # وآخر عنصر من غير فارغة يعمل كما كان
        zero = "ضع قائمة فيها 10 ثم 20 في ق\nاطبع العنصر 0 من ق\n"
        for r in run_both(zero):
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("يبدأ من 1", r.stderr)
        valid = ("ضع قائمة فيها 10 ثم 20 في ق\n"
                 "اطبع آخر عنصر من ق ثم آخر حرف من «سارة»\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "20 ة\n")

    def test_average_of_empty_says_empty_not_division(self):
        # «متوسط» قائمة فارغة كان يقول «لا يمكن القسمة على
        # صفر» لأنه يُفكّ إلى مجموع مقسوم على طول، وهو مضلل:
        # المشكلة الفراغ لا القسمة، ومتوسط غير القائمة كان
        # يسمّي «مجموع» لا «متوسط».
        cases = [
            ("ضع قائمة فارغة في ق\nاطبع متوسط ق\n",
             "القائمة فارغة، فلا متوسط"),
            ("ضع قائمة فارغة في ق\nاطبع متوسط عناصر ق\n",
             "القائمة فارغة، فلا متوسط"),
            ("اطبع متوسط 5\n", "«متوسط» يحتاج إلى قائمة أعداد"),
        ]
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "prog.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع قائمة فيها 10 ثم 20 ثم 30 في ق\n"
                 "اطبع متوسط ق ثم متوسط عناصر ق\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "20.0 20.0\n")

    def test_round_half_away_from_zero_all_layers(self):
        # «تقريب» عند النصف تماماً كان يختلف بين الطبقات:
        # الأصلي llround فيعطي 2.5←3 و0.5←1، والمفسّر
        # round بايثون (نصف إلى الزوجي) فيعطي 2 و0. التقريب
        # المدرسي المألوف: النصف يبتعد عن الصفر في الكل.
        src = ("ضع 0.5 في أ\nضع 2.5 في ب\nضع 0 ناقص 2.5 في ج\n"
               "ضع 2.4 في د\nضع 2.6 في هـ\n"
               "اطبع تقريب أ ثم تقريب ب ثم تقريب ج "
               "ثم تقريب د ثم تقريب هـ\n")
        outs = [compile_and_run(source=src, timeout=10)]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "prog.rumh")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src)
            outs.append(subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), path],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10))
        for r in outs:
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "1 3 -3 2 3\n")

    def test_float_printing_same_all_layers(self):
        # طباعة الكسر كانت تختلف بين الطبقات: الأصلي %.10g
        # فيطبع 0.3 و0.3333333333، والمفسّر str بايثون فيطبع
        # 0.30000000000000004 و0.3333333333333333. البرنامج
        # نفسه يجب أن يطبع الناتج نفسه، وبصورة يقرأها مبتدئ.
        src = ("اطبع 0.1 زائد 0.2\n"
               "اطبع 1 مقسوم على 3\n"
               "اطبع 10 مقسوم على 3\n"
               "اطبع 4 مقسوم على 2\n"
               "ضع قائمة فيها 0.1 زائد 0.2 ثم 1.5 في ق\n"
               "اطبع ق\n"
               "ضع 1 مقسوم على 3 في ثلث\n"
               "اطبع «الثلث هو {ثلث}»\n")
        expected = ("0.3\n0.3333333333\n3.333333333\n2.0\n"
                    "[0.3, 1.5]\nالثلث هو 0.3333333333\n")
        outs = [compile_and_run(source=src, timeout=10)]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "prog.rumh")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src)
            outs.append(subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), path],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10))
        for r in outs:
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, expected)

    def test_power_domain_and_overflow_all_layers(self):
        # «أس» كان يطبع ناتجاً صامتاً خاطئاً ويختلف بين
        # الطبقات: سالب لأس كسري يعطي -nan في الأصلي وعدداً
        # مركباً بصيغة بايثون في المفسّر، وصفر لأس سالب يعطي
        # inf في الأصلي وخطأ قسمة في المفسّر، والأس الضخم
        # inf في الأصلي وعدداً صحيحاً عملاقاً في المفسّر.
        # الآن أخطاء عربية محددة واحدة، والأس الكبير الصالح
        # يطبع بالصورة نفسها في الطبقتين.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("ضع 0 ناقص 8 في أ\nاطبع أ أس 0.5\n",
             "لا يمكن رفع عدد سالب إلى أس كسري"),
            ("اطبع 0 أس (0 ناقص 1)\n", "لا يمكن القسمة على صفر"),
            ("اطبع 10 أس 400\n", "ناتج الأس أكبر من أن يُحفظ"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع 0 ناقص 2 في أ\n"
                 "اطبع أ أس 3 ثم أ أس 2 ثم 2 أس 10 ثم 2 أس 100\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "-8 4 1024 1.2676506e+30\n")

    def test_membership_type_errors_all_layers(self):
        # البحث بـ«في» كان يرجع «خطأ» صامتاً في الأصلي عند
        # خلط الأنواع (1 في «123»، و1 في 123) وخطأً عاماً
        # «خلطت بين أنواع» في المفسّر، فيظن المبتدئ أن القيمة
        # غير موجودة وهي مشكلة نوع. الآن خطأ عربي محدد واحد
        # في الطبقتين، والبحث الصالح كما كان، ومنه «1» في
        # قائمة أعداد يرجع خطأ لأنه بحث صالح لا خلط أنواع.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("اطبع 1 في «123»\n", "البحث داخل نص يحتاج إلى نص"),
            ("اطبع 1 ليس في «123»\n", "البحث داخل نص يحتاج إلى نص"),
            ("اطبع «123» يحتوي 1\n", "البحث داخل نص يحتاج إلى نص"),
            ("اطبع 1 في 123\n",
             "البحث بـ«في» يحتاج إلى قائمة أو نص أو بطاقة"),
            ("ضع بطاقة فيها الاسم «يوسف» في ب\nاطبع 1 في ب\n",
             "البحث في بطاقة يحتاج إلى اسم معلومة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع قائمة فيها 1 ثم 2 في ق\n"
                 "ضع بطاقة فيها الاسم «يوسف» في ب\n"
                 "اطبع «1» في «123» ثم 1 في ق ثم «1» في ق "
                 "ثم «الاسم» في ب ثم «العمر» في ب\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "صحيح صحيح خطأ صحيح خطأ\n")

    def test_choice_empty_and_type_errors_all_layers(self):
        # «اختر عنصر عشوائي» من فارغ أو غير قائمة/نص كان
        # يضلل في المفسّر: الفارغ يقول «راجع الرقم» كأن
        # الرقم خطأ، والعدد/المنطقي «خلطت بين أنواع» عامة،
        # والبطاقة «المعلومة 0 غير موجودة». الأصلي يسمّي
        # الفراغ أو النوع، فصار المفسّر مثله، والصالح كما كان.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("ضع قائمة فارغة في ق\n"
             "اطبع اختر عنصر عشوائي من ق\n", "القائمة فارغة"),
            ("اطبع اختر عنصر عشوائي من «»\n", "النص فارغ"),
            ("اطبع اختر عنصر عشوائي من 5\n",
             "«اختر» تحتاج إلى قائمة أو نص، لكن القيمة "
             "التي أعطيتها عدد"),
            ("اطبع اختر عنصر عشوائي من صحيح\n",
             "التي أعطيتها قيمة منطقية"),
            ("ضع بطاقة فيها الاسم «يوسف» في ب\n"
             "اطبع اختر عنصر عشوائي من ب\n",
             "التي أعطيتها بطاقة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع قائمة فيها 7 في ق\n"
                 "اطبع اختر عنصر عشوائي من ق ثم "
                 "اختر عنصر عشوائي من «أ»\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "7 أ\n")

    def test_list_mutation_type_errors_all_layers(self):
        # «أضف/احذف/رتب/اعكس» على غير قائمة كان يقول في
        # المفسّر ««ن» ليست قائمة» بلا نوع، بينما الأصلي
        # يسمّي الفعل والنوع الذي أعطيته. صار المفسّر مثله،
        # والصالح كما كان، ومنه حذف معلومة من بطاقة.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("ضع 5 في ن\nأضف 1 إلى ن\n",
             "«أضف» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها عدد"),
            ("ضع «أب» في ن\nرتب ن\n",
             "«رتب» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها نص"),
            ("ضع 5 في ن\nاعكس ن\n",
             "«اعكس» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها عدد"),
            ("ضع صحيح في ن\nاحذف 1 من ن\n",
             "«احذف» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها قيمة منطقية"),
            ("ضع بطاقة فيها الاسم «يوسف» في ب\nأضف 1 إلى ب\n",
             "«أضف» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها بطاقة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع قائمة فيها 2 ثم 1 في ق\n"
                 "أضف 3 إلى ق\nرتب ق\nاعكس ق\nاحذف 3 من ق\n"
                 "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في ب\n"
                 "ضع «العمر» في المفتاح\nاحذف المفتاح من ب\n"
                 "اطبع ق ثم طول ب\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "[2, 1] 1\n")

    def test_join_and_replace_empty_all_layers(self):
        # «اجمع» على غير قائمة كان في المفسّر يجمع حروف
        # النص ومفاتيح البطاقة صامتاً ويقول للعدد «خلطت
        # بين أنواع»، بينما الأصلي يسمّي النوع. و«استبدل»
        # بقديم فارغ كان في المفسّر يُدخل الجديد بين كل
        # حرفين، بينما الأصلي يبقي النص كما هو.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("ضع 5 في ن\nاطبع اجمع ن بـ«-»\n",
             "«اجمع» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها عدد"),
            ("ضع «أب» في ن\nاطبع اجمع ن بـ«-»\n",
             "«اجمع» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها نص"),
            ("ضع صحيح في ن\nاطبع اجمع ن بـ«-»\n",
             "«اجمع» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها قيمة منطقية"),
            ("ضع بطاقة فيها الاسم «يوسف» في ب\n"
             "اطبع اجمع ب بـ«-»\n",
             "«اجمع» تحتاج إلى قائمة، لكن القيمة التي "
             "أعطيتها بطاقة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع قائمة فيها «أ» ثم «ب» في ق\n"
                 "اطبع اجمع ق بـ«-»\n"
                 "اطبع استبدل «» بـ«-» في «أب»\n"
                 "اطبع استبدل «ب» بـ«ج» في «أب»\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "أ-ب\nأب\nأج\n")

    def test_replace_non_text_args_all_layers(self):
        # «استبدل» بقديم أو نص غير نصي كان يحوّله إلى نص
        # صامتاً ويعيد النص كما هو بلا خطأ في الطبقتين،
        # فيظن المبتدئ أن الاستبدال تم. كل طرف غير نصي
        # يُسمّى باسمه ونوعه.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("اطبع استبدل 5 بـ«ج» في «أب»\n",
             "القديم في «استبدل» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها عدد"),
            ("اطبع استبدل صحيح بـ«ج» في «أب»\n",
             "القديم في «استبدل» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها قيمة منطقية"),
            ("ضع 5 في ن\nاطبع استبدل «ب» بـ«ج» في ن\n",
             "النص في «استبدل» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها عدد"),
            ("ضع قائمة فيها 1 في ق\n"
             "اطبع استبدل ق بـ«ج» في «أب»\n",
             "القديم في «استبدل» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها قائمة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("اطبع استبدل «ب» بـ«ج» في «أب»\n"
                 "اطبع استبدل «» بـ«-» في «أب»\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "أج\nأب\n")

    def test_case_conversion_non_text_all_layers(self):
        # «بحروف كبيرة/صغيرة» على غير نص كانت تحوّله إلى
        # نص صامتاً (وفي المفسّر تسرّب true بالإنجليزية).
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("ضع 5 في ن\nاطبع ن بحروف كبيرة\n",
             "«بحروف كبيرة» تحتاج إلى نص، لكن القيمة التي "
             "أعطيتها عدد"),
            ("ضع صحيح في ن\nاطبع ن بحروف صغيرة\n",
             "«بحروف صغيرة» تحتاج إلى نص، لكن القيمة التي "
             "أعطيتها قيمة منطقية"),
            ("ضع قائمة فيها 1 في ق\nاطبع ق بحروف كبيرة\n",
             "«بحروف كبيرة» تحتاج إلى نص، لكن القيمة التي "
             "أعطيتها قائمة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع «Ab» في الاسم\n"
                 "اطبع الاسم بحروف كبيرة\n"
                 "اطبع الاسم بحروف صغيرة\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "AB\nab\n")

    def test_regex_non_text_args_all_layers(self):
        # دوال الأنماط كانت تحوّل غير النص إلى نص صامتاً:
        # طابق عند 123 و«[0-9]+» يجيب صحيح كأن العدد نص،
        # ونمط عددي يطابق أرقامه. كل طرف يُسمّى باسمه ونوعه.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        head = "استعمل مكتبة الأنماط\n"
        cases = [
            (head + "اطبع طابق من الأنماط عند 123 و «[0-9]+»\n",
             "النص في «طابق» يحتاج إلى نص، لكن القيمة التي "
             "أعطيتها عدد"),
            (head + "اطبع طابق من الأنماط عند «أ123» و 123\n",
             "النمط في «طابق» يحتاج إلى نص، لكن القيمة التي "
             "أعطيتها عدد"),
            (head + "اطبع ابحث من الأنماط عند صحيح و «.?»\n",
             "النص في «ابحث» يحتاج إلى نص، لكن القيمة التي "
             "أعطيتها قيمة منطقية"),
            (head + "اطبع استبدل_بنمط من الأنماط عند «a1» و "
             "«[0-9]» و 5\n",
             "البديل في «استبدل بنمط» يحتاج إلى نص، لكن "
             "القيمة التي أعطيتها عدد"),
            (head + "ضع قائمة فيها 1 في ق\n"
             "اطبع قسّم_بنمط من الأنماط عند ق و «,»\n",
             "النص في «قسّم بنمط» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها قائمة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = (head + "اطبع طابق من الأنماط عند «أ1» و "
                 "«[0-9]»\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "صحيح\n")

    def test_join_non_text_separator_all_layers(self):
        # فاصل «اجمع» غير النصي كان يتحول إلى نص صامتاً
        # (بـ5 يفصل بخمسة)، وفي المفسّر صحيح تصير true
        # بالإنجليزية. عناصر القائمة تبقى تُعرض كما تُطبع.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        cases = [
            ("ضع قائمة فيها «أ» ثم «ب» في ق\n"
             "ضع 5 في الفاصل\nاطبع اجمع ق بـ الفاصل\n",
             "الفاصل في «اجمع» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها عدد"),
            ("ضع قائمة فيها «أ» ثم «ب» في ق\n"
             "ضع صحيح في الفاصل\nاطبع اجمع ق بـ الفاصل\n",
             "الفاصل في «اجمع» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها قيمة منطقية"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع قائمة فيها 1 ثم 2 في ق\n"
                 "اطبع اجمع ق بـ«-»\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "1-2\n")

    def test_file_path_non_text_all_layers(self):
        # مسار الملف غير النصي كان يتحول إلى نص صامتاً:
        # «محتوى ملف» بعدد 5 يبحث عن ملف اسمه «5» فيقول
        # غير موجود بدل أن يسمّي خطأ النوع، وحفظ بصحيح
        # يصنع ملفاً اسمه true في المفسّر. المسار نص كما
        # في المرجع، وغيره خطأ يسمّي النوع المعطى.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10, cwd=tmp))
            return outs
        cases = [
            ("ضع 5 في ن\nاطبع محتوى ملف ن\n",
             "مسار الملف يحتاج إلى نص، لكن القيمة التي "
             "أعطيتها عدد"),
            ("ضع صحيح في ن\nاحفظ «أ» في ملف ن\n",
             "مسار الملف يحتاج إلى نص، لكن القيمة التي "
             "أعطيتها قيمة منطقية"),
            ("ضع قائمة فيها 1 في ق\nأضف «ب» إلى ملف ق\n",
             "مسار الملف يحتاج إلى نص، لكن القيمة التي "
             "أعطيتها قائمة"),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
        valid = ("ضع «رسالة.txt» في المسار\n"
                 "احفظ «أ» في ملف المسار\n"
                 "أضف «ب» إلى ملف المسار\n"
                 "اطبع محتوى ملف المسار\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "أب\n")

    def test_list_dir_and_command_non_text_all_layers(self):
        # «سرد مجلد» و«ناتج أمر» بغير نص كانا يحوّلانه
        # صامتاً: سرد بعدد يبحث عن مجلد اسمه «5»، وفي
        # المفسّر خطأ المجلد المفقود يسرّب b'...' بالإنجليزية.
        # المسار والأمر نصان، والمجلد المفقود رسالته عربية
        # واحدة في الطبقتين.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10, cwd=tmp))
            return outs
        cases = [
            ("ضع 5 في ن\nاطبع سرد مجلد ن\n",
             "مسار المجلد في «سرد مجلد» يحتاج إلى نص، لكن "
             "القيمة التي أعطيتها عدد"),
            ("ضع صحيح في ن\nضع ناتج أمر ن في النتيجة\n",
             "الأمر في «ناتج أمر» يحتاج إلى نص، لكن القيمة "
             "التي أعطيتها قيمة منطقية"),
            ("اطبع سرد مجلد «لا-يوجد-xyz»\n",
             "تعذّر فتح المجلد «لا-يوجد-xyz». تأكد من المسار."),
        ]
        for source, needle in cases:
            for r in run_both(source):
                self.assertNotEqual(r.returncode, 0, (source, r.stdout))
                self.assertIn(needle, r.stderr, source)
                self.assertNotIn("b'", r.stderr, source)
        valid = ("ضع سرد مجلد «.» في الملفات\n"
                 "اطبع طول الملفات أكبر من أو يساوي 0\n"
                 "ضع ناتج أمر «echo مرحبا» في النتيجة\n"
                 "اطبع النص من النتيجة\n"
                 "اطبع الرمز من النتيجة\n")
        for r in run_both(valid):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "صحيح\nمرحبا\n\n0\n")

    def test_print_to_error_output_all_layers(self):
        # «اطبع ... في مخرج الخطأ» يذهب إلى stderr لا stdout،
        # حتى لا تقرأ الأدوات والسكربتات رسالة خطأ على أنها
        # ناتج ناجح. الطباعة العادية تبقى في stdout.
        def run_both(source):
            outs = [compile_and_run(source=source, timeout=10)]
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "prog.rumh")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                outs.append(subprocess.run(
                    [sys.executable,
                     os.path.join(HERE, "..", "converter",
                                  "rumh_interpreter.py"), path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=10))
            return outs
        src = ("اطبع «ناتج عادي»\n"
               "اطبع «تنبيه للمستخدم» في مخرج الخطأ\n"
               "اطبع «أ» ثم «ب» في مخرج الخطأ\n")
        for r in run_both(src):
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout, "ناتج عادي\n")
            self.assertEqual(r.stderr, "تنبيه للمستخدم\nأ ب\n")

    def test_closure_counter_factory(self):
        src = (
            "دالة صانع تأخذ البداية\n"
            "ضع البداية في العداد\n"
            "دالة تقدّم تأخذ الخطوة\n"
            "زد العداد بمقدار الخطوة\n"
            "أرجع العداد\n"
            "نهاية الدالة\n"
            "أرجع تقدّم\n"
            "نهاية الدالة\n"
            "ضع صانع عند 10 في الأول\n"
            "ضع صانع عند 100 في الثاني\n"
            "اطبع الأول عند 1\n"
            "اطبع الأول عند 5\n"
            "اطبع الثاني عند 1\n"
        )
        r = compile_and_run(source=src)
        self.assertEqual(r.stdout, "11\n16\n101\n")

    def test_sha256_and_json_library(self):
        src = (
            "استعمل مكتبة التشفير\n"
            "اطبع sha256 من التشفير عند «abc»\n"
            "استعمل مكتبة البيانات\n"
            "ضع حلّل من البيانات عند «{\"الاسم\": \"يوسف\", \"النقط\": 50}» في البطاقة\n"
            "اطبع الاسم من البطاقة ثم النقط من البطاقة\n"
            "استعمل مكتبة التاريخ\n"
            "اطبع سنة من التاريخ عند «2026-12-19»\n"
        )
        r = compile_and_run(source=src)
        self.assertEqual(
            r.stdout,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\n"
            "يوسف 50\n2026\n")

    def test_storage_persists_across_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = "خزّن «نقط-يوسف» بقيمة 50\nاطبع قيمة مخزنة «نقط-يوسف»\n"
            r1 = compile_and_run(source=src, cwd=tmp)
            self.assertEqual(r1.stdout, "50\n")
            r2 = compile_and_run(
                source="اطبع قيمة مخزنة «نقط-يوسف»\n"
                       "اطبع قيمة مخزنة «غير-موجود»\n", cwd=tmp)
            self.assertEqual(r2.stdout, "50\nلاشيء\n")

    def test_storage_kv_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"RUMH_NO_SQLITE": "1"}
            r1 = compile_and_run(
                source="خزّن «مفتاح» بقيمة «قيمة\tبتبويب»\n",
                cwd=tmp, env=env)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertTrue(os.path.exists(os.path.join(tmp, "rumh.kv")))
            r2 = compile_and_run(
                source="اطبع قيمة مخزنة «مفتاح»\n", cwd=tmp, env=env)
            self.assertEqual(r2.stdout, "قيمة\tبتبويب\n")

    def test_network_local_server(self):
        received = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/hello":
                    body = "مرحباً من الخادم".encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", "/hello")
                    self.end_headers()
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                received["body"] = self.rfile.read(n).decode()
                body = b"ok"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            src = (
                f"اطبع اجلب من «http://127.0.0.1:{port}/hello»\n"
                f"اطبع اجلب من «http://127.0.0.1:{port}/redir»\n"
                f"أرسل «سلام بوت» إلى «http://127.0.0.1:{port}/echo»\n"
                "حاول\n"
                f"اطبع اجلب من «http://127.0.0.1:{port}/missing»\n"
                "وإذا وقع خطأ\n"
                "اطبع «وقع خطأ»\n"
                "نهاية المحاولة\n"
            )
            r = compile_and_run(source=src)
            # نفس البرنامج بلا libcurl: مقابس HTTP مباشرة + تحويلات
            received.clear()
            r2 = compile_and_run(source=src, env={"RUMH_NO_CURL": "1"})
            self.assertEqual(r2.stdout, r.stdout)
            self.assertEqual(received.get("body"), "سلام بوت")
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            r.stdout, "مرحباً من الخادم\nمرحباً من الخادم\nوقع خطأ\n")
        self.assertEqual(received.get("body"), "سلام بوت")

    def test_unsupported_library_rejected_in_arabic(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "p.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("استعمل مكتبة الشبكة\n"
                         "اطبع افتح من الشبكة عند «x»\n")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), src,
                 "-o", os.path.join(tmp, "p")],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertNotEqual(build.returncode, 0)
            self.assertIn("غير مدعومة", build.stderr)

    def test_modules_relative_once_and_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "sub"))
            with open(os.path.join(tmp, "sub", "helpers.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("دالة ضعف تأخذ العدد\n"
                         "أرجع العدد مضروب في 2\nنهاية الدالة\n")
            src = os.path.join(tmp, "main.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «sub/helpers.rumh»\n"
                         "استورد ملف «sub/helpers.rumh»\n"
                         "اطبع ضعف عند 21\n")
            exe = os.path.join(tmp, "main")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), src,
                 "-o", exe], capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={}, cwd=tmp)
            self.assertEqual(run.stdout, "42\n")
            with open(os.path.join(tmp, "a.rumh"), "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «b.rumh»\n")
            with open(os.path.join(tmp, "b.rumh"), "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «a.rumh»\n")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 os.path.join(tmp, "a.rumh"), "-o", os.path.join(tmp, "a")],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertNotEqual(build.returncode, 0)
            self.assertIn("استيراد دائري", build.stderr)

    def test_stdlib_written_in_rumh(self):
        src = (
            "استورد ملف «نصوص»\nاستورد ملف «قوائم»\n"
            "استورد ملف «حساب»\n"
            "اطبع استدعِ عكس النص «رُمح» ثم استدعِ عدّ كلمات النص «اكتب بالعربية»\n"
            "ضع قائمة فيها 10 ثم 20 ثم 20 في الأعداد\n"
            "اطبع استدعِ حساب متوسط القائمة الأعداد ثم استدعِ إزالة المكرر من القائمة الأعداد\n"
            "اطبع استدعِ حساب عاملي العدد 5 ثم استدعِ فحص أولية العدد 7 ثم استدعِ حساب فيبوناتشي العدد 10\n")
        r = compile_and_run(source=src)
        self.assertEqual(
            r.stdout,
            "حمُر 2\n16.66666667 [10, 20]\n120 صحيح 55\n")

    def test_rumh_cli_build_run_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "p.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("اطبع «سلام من رُمح»\n")
            exe = os.path.join(tmp, "p")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", src, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={}, cwd=tmp)
            self.assertEqual(run.stdout, "سلام من رُمح\n")
            run2 = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "run", src],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp)
            self.assertEqual(run2.stdout, "سلام من رُمح\n")
            ver = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "version"],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertIn("رُمح RUMH", ver.stdout)

    def test_rumh_run_program_cache(self):
        # rumh run يخزّن الملف التنفيذي بمفتاح محتوى: التشغيل
        # الثاني بلا تغيير يشغّل المخزّن نفسه (نفس الملف بلا
        # إعادة كتابة)، وتعديل المصدر أو وحدة مستوردة نسبياً
        # يبطل المخبأ، وخطأ الصياغة لا يُخزَّن أبداً،
        # وRUMH_NO_CACHE=1 يعطّل المخبأ.
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            cache = os.path.join(tmp, "cache")
            run_cache = os.path.join(cache, "run")
            env = dict(os.environ, RUMH_CACHE=cache)

            def rumh_run(src, extra_env=None, args=()):
                e = dict(env, **(extra_env or {}))
                return subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "run", src] + list(args),
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", env=e, cwd=tmp, timeout=300)

            def cached_files():
                if not os.path.isdir(run_cache):
                    return []
                return sorted(os.listdir(run_cache))

            src = os.path.join(tmp, "p.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("اطبع «الأول» ثم وسائط_البرنامج\n")
            r1 = rumh_run(src, args=["أ"])
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertEqual(r1.stdout, "الأول ['أ']\n")
            files1 = cached_files()
            self.assertEqual(len(files1), 1, files1)
            cached_path = os.path.join(run_cache, files1[0])
            with open(cached_path, "rb") as fh:
                digest1 = hashlib.sha256(fh.read()).hexdigest()
            mtime1 = os.stat(cached_path).st_mtime_ns
            # تشغيل ثانٍ: إصابة مخبأ (نفس الملف، بلا إعادة كتابة)
            # والوسائط تمرّ كما هي
            r2 = rumh_run(src, args=["ب"])
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(r2.stdout, "الأول ['ب']\n")
            self.assertEqual(cached_files(), files1)
            self.assertEqual(os.stat(cached_path).st_mtime_ns, mtime1)
            with open(cached_path, "rb") as fh:
                self.assertEqual(
                    hashlib.sha256(fh.read()).hexdigest(), digest1)
            # تعديل المصدر يبطل المخبأ ويعطي ناتجاً جديداً
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("اطبع «الثاني»\n")
            r3 = rumh_run(src)
            self.assertEqual(r3.stdout, "الثاني\n", r3.stderr)
            self.assertEqual(len(cached_files()), 2)
            # تعديل وحدة مستوردة نسبياً يبطل المخبأ
            os.mkdir(os.path.join(tmp, "sub"))
            helper = os.path.join(tmp, "sub", "helpers.rumh")
            with open(helper, "w", encoding="utf-8") as fh:
                fh.write("دالة ضعف تأخذ العدد\n"
                         "أرجع العدد مضروب في 2\nنهاية الدالة\n")
            main = os.path.join(tmp, "main.rumh")
            with open(main, "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «sub/helpers.rumh»\n"
                         "اطبع ضعف عند 21\n")
            r4 = rumh_run(main)
            self.assertEqual(r4.stdout, "42\n", r4.stderr)
            with open(helper, "w", encoding="utf-8") as fh:
                fh.write("دالة ضعف تأخذ العدد\n"
                         "أرجع العدد مضروب في 3\nنهاية الدالة\n")
            r5 = rumh_run(main)
            self.assertEqual(r5.stdout, "63\n", r5.stderr)
            # خطأ صياغة: رسالة عربية، ولا شيء يُخزَّن
            before = cached_files()
            bad = os.path.join(tmp, "bad.rumh")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("اطبع \"سلام\"\n")
            r6 = rumh_run(bad)
            self.assertNotEqual(r6.returncode, 0)
            self.assertIn("خطأ في السطر 1", r6.stderr)
            self.assertEqual(cached_files(), before)
            # RUMH_NO_CACHE=1: بناء مؤقت بلا تخزين
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("اطبع «بلا مخبأ»\n")
            r7 = rumh_run(src, extra_env={"RUMH_NO_CACHE": "1"})
            self.assertEqual(r7.stdout, "بلا مخبأ\n", r7.stderr)
            self.assertEqual(cached_files(), before)

    def test_bot_example_compiles_and_needs_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "bot")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 os.path.join(HERE, "examples", "bot-native.rumh"),
                 "-o", exe], capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={}, cwd=tmp, timeout=10)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("RUMH_BOT_TOKEN", run.stdout)

    def test_binary_has_no_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "p.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("اطبع «سلام»\n")
            exe = os.path.join(tmp, "p")
            subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), src,
                 "-o", exe], check=True, capture_output=True)
            ldd = subprocess.run(["ldd", exe], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace").stdout.lower()
            self.assertNotIn("python", ldd)

    def test_http_server_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()
            src = os.path.join(tmp, "web.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(
                    f"خادم على المنفذ {port}\n"
                    "عند طلب «/» أرجع صفحة عنوانها «موقعي» فيها "
                    "عنوان كبير «مرحباً من رُمح»\n"
                    "عند طلب «/api» أرجع حوّل بطاقة فيها الحالة «يعمل» "
                    "إلى نص\n"
                    "وإلا أرجع «غير موجود»\n"
                    "نهاية الخادم\n")
            exe = os.path.join(tmp, "web")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), src,
                 "-o", exe], capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            proc = subprocess.Popen([exe], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env={}, cwd=tmp)
            try:
                import time as _t
                deadline = _t.time() + 10
                home = None
                while _t.time() < deadline:
                    try:
                        with urllib.request.urlopen(
                                f"http://127.0.0.1:{port}/",
                                timeout=2) as resp:
                            home = resp.read().decode()
                            ctype = resp.headers.get_content_type()
                        break
                    except OSError:
                        _t.sleep(0.1)
                self.assertIsNotNone(home)
                self.assertEqual(ctype, "text/html")
                self.assertIn("مرحباً من رُمح", home)
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/api", timeout=2) as resp:
                    self.assertEqual(resp.headers.get_content_type(),
                                     "application/json")
                    self.assertIn("يعمل", resp.read().decode())
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/nope", timeout=2)
                self.assertEqual(ctx.exception.code, 404)
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_module_namespace_collision_and_stdlib_files_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "note.txt").replace("\\", "/")
            src = (
                "استورد ملف «نصوص» باسم نصوص\n"
                "استورد ملف «ملفات» باسم ملفات\n"
                "استورد ملف «وقت» باسم وقت\n"
                "دالة عكس_النص تأخذ النص\nأرجع «لي»\nنهاية الدالة\n"
                "اطبع عكس_النص عند «abc» ثم "
                "عكس_النص من نصوص عند «abc»\n"
                f"كتابة_النص_في_ملف من ملفات عند «{path}» و «سلام»\n"
                f"اطبع قراءة_محتوى_ملف من ملفات عند «{path}»\n"
                "اطبع معرفة_تاريخ_اليوم من وقت عند\n")
            r = compile_and_run(source=src)
            lines = r.stdout.splitlines()
            self.assertEqual(lines[:2], ["لي cba", "سلام"])
            self.assertRegex(lines[2], r"^\d{4}-\d{2}-\d{2}$")

    def test_repl_piped(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "rumh.py"), "repl"],
            input=("ضع 5 في العدد\nالعدد مضروب في 3\n"
                   "إذا العدد أكبر من 3 إذن\nاطبع «كبير»\n"
                   "نهاية الشرط\nاطبع العدد\nاخرج\n"),
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("رُمح>", proc.stdout)
        self.assertIn("15", proc.stdout)
        self.assertIn("كبير", proc.stdout)
        self.assertIn("\n5\n", proc.stdout.replace("رُمح> ", "\n"))

    def test_server_post_param_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = socket.socket(); sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]; sock.close()
            src = os.path.join(tmp, "web.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(
                    f"خادم على المنفذ {port}\n"
                    "عند طلب «/مستخدم/:الاسم» أرجع «مرحباً » زائد الاسم\n"
                    "عند طلب «/صدى» أرجع الجسم\n"
                    "عند طلب «/بحث» أرجع الكلمة من الاستعلام\n"
                    "وإلا أرجع «غير موجود»\nنهاية الخادم\n")
            exe = os.path.join(tmp, "web")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), src, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            proc = subprocess.Popen([exe], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env={}, cwd=tmp)
            try:
                import time as _t, urllib.parse
                def get(path, data=None):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}" + path, data=data)
                    return urllib.request.urlopen(req, timeout=2).read().decode()
                deadline = _t.time() + 10
                while True:
                    try:
                        self.assertEqual(
                            get(urllib.parse.quote("/مستخدم/يوسف")), "مرحباً يوسف")
                        break
                    except OSError:
                        if _t.time() > deadline: raise
                        _t.sleep(0.1)
                self.assertEqual(get(urllib.parse.quote("/صدى"), "بيانات الجسم".encode()), "بيانات الجسم")
                q = urllib.parse.urlencode({"الكلمة": "رُمح قوي"})
                self.assertEqual(get(urllib.parse.quote("/بحث") + "?" + q), "رُمح قوي")
            finally:
                proc.terminate(); proc.wait(timeout=5)

    def test_unicode_case_and_args_and_dynamic_field(self):
        src = ("ضع «café Œuvre αβγ привет Straße» في النص\n"
               "اطبع النص بحروف كبيرة\n"
               "ضع «CAFÉ ŒUVRE ΑΒΓ ПРИВЕТ» في النص2\n"
               "اطبع النص2 بحروف صغيرة\n"
               "ضع بطاقة فيها العمر 18 في الشخص\n"
               "ضع «العمر» في المفتاح\n"
               "اطبع قيمة المفتاح من الشخص\n"
               "اطبع العنصر 1 من وسائط_البرنامج\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "p.rumh")
            open(path, "w", encoding="utf-8").write(src)
            exe = os.path.join(tmp, "p")
            subprocess.run([sys.executable, os.path.join(HERE, "rumhc.py"),
                            path, "-o", exe], check=True,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
            r = subprocess.run([exe, "سلام"], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", env={})
        self.assertEqual(r.stdout,
                         "CAFÉ ŒUVRE ΑΒΓ ПРИВЕТ STRASSE\n"
                         "café œuvre αβγ привет\n18\nسلام\n")

    def test_large_card_delete_readd_order(self):
        # بطاقة تتجاوز عتبة فهرس التجزئة في runtime (24): بحث
        # وحذف وبحث غائب وإعادة إضافة في النهاية وترتيب مفاتيح
        src = ("ضع بطاقة فارغة في البطاقة\n"
               "لكل رقم من 1 إلى 60\n"
               "ضع «حقل» زائد رقم في المفتاح\n"
               "ضع رقم زائد رقم في القيمة\n"
               "ضع القيمة في البطاقة عند المفتاح\n"
               "نهاية التكرار\n"
               "اطبع قيمة «حقل1» من البطاقة ثم قيمة «حقل60» من البطاقة"
               " ثم طول مفاتيح البطاقة\n"
               "احذف «حقل30» من البطاقة\n"
               "حاول\n"
               "اطبع قيمة «حقل30» من البطاقة\n"
               "وإذا وقع خطأ\n"
               "اطبع «غائب»\n"
               "نهاية المحاولة\n"
               "ضع 999 في البطاقة عند «حقل30»\n"
               "اطبع قيمة «حقل30» من البطاقة ثم طول مفاتيح البطاقة\n"
               "اطبع العنصر 60 من مفاتيح البطاقة\n"
               "اطبع العنصر 1 من مفاتيح البطاقة\n")
        r = compile_and_run(source=src)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "2 120 60\nغائب\n999 60\nحقل30\nحقل1\n")

    def test_selfhost_lexer_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = os.path.join(tmp, "sample.rumh")
            open(sample, "w", encoding="utf-8").write(
                "ملاحظة: مثال\nضع 18 في العمر\nاطبع «راشد» ثم 1.5\n")
            exe = os.path.join(tmp, "lexer")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 os.path.join(HERE, "selfhost", "محلل.rumh"), "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            r = subprocess.run([exe, sample], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", env={})
        self.assertEqual(r.stdout.splitlines(), [
            "تعليق:ملاحظة: مثال", "كلمة:ضع", "عدد:18", "كلمة:في",
            "كلمة:العمر", "كلمة:اطبع", "نص:«راشد»", "كلمة:ثم", "عدد:1.5"])

    def test_stdlib_network_and_data(self):
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                body = '{"الحالة": "يعمل"}'.encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers(); self.wfile.write(body)
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers(); self.wfile.write("ok".encode())
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            src = ("استورد ملف «شبكة» باسم شبكة\n"
                   "استورد ملف «معطيات» باسم بيانات\n"
                   f"ضع جلب_بطاقة_الرابط من شبكة عند «http://127.0.0.1:{port}/» في الرد\n"
                   "اطبع الحالة من الرد\n"
                   f"اطبع إرسال_النص_إلى_الرابط من شبكة عند «http://127.0.0.1:{port}/» و «سلام»\n"
                   "ضع بطاقة فيها النقط 50 في اللاعب\n"
                   "اطبع أخذ_قيمة_المفتاح_من_البطاقة_أو_البديل من بيانات عند اللاعب و «العمر» و 18\n")
            r = compile_and_run(source=src)
        finally:
            server.shutdown(); server.server_close()
        self.assertEqual(r.stdout, "يعمل\nصحيح\n18\n")

    def test_selfhost_parser_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = os.path.join(tmp, "sample.rumh")
            open(sample, "w", encoding="utf-8").write(
                "ضع 18 في العمر\n"
                "إذا العمر أكبر من أو يساوي 18 إذن\n"
                "اطبع «راشد» ثم العمر زائد 1\n"
                "وإلا\nاطبع «قاصر»\nنهاية الشرط\n"
                "دالة مربع تأخذ العدد\n"
                "أرجع العدد مضروب في العدد\nنهاية الدالة\n"
                "اطبع مربع عند 9\n"
                "صنف قائد يرث من لاعب\nعنده الفريق\nنهاية الصنف\n")
            exe = os.path.join(tmp, "parser")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 os.path.join(HERE, "selfhost", "قواعد.rumh"), "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            r = subprocess.run([exe, sample], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", env={})
            self.assertEqual(r.returncode, 0, r.stderr)
            for frag in ["ضع: العمر", "شرط: إذا",
                         "عملية: أكبر من أو يساوي", "وإلا: وإلا",
                         "دالة: مربع", "نداء: مربع",
                         "صنف: قائد يرث من لاعب", "معلومة: الفريق"]:
                self.assertIn(frag, r.stdout)
            # يحلل مصدره نفسه: كل دواله موجودة وبلا عقد تعبير شاردة
            own = os.path.join(HERE, "selfhost", "شجرة.rumh")
            r2 = subprocess.run([exe, own], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", env={}, timeout=300)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertGreaterEqual(r2.stdout.count("\n  دالة:"), 20)
            self.assertNotIn("تعبير: تعبير", r2.stdout)
            self.assertIn("دالة: تعليمة", r2.stdout)
            self.assertIn("دالة: كتلة", r2.stdout)

    def test_selfhost_evaluator_native(self):
        # منفّذ مكتوب برُمح يبني أصلياً ويشغّل برامج رُمح: رُمح تشغّل رُمح
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "munfidh")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 os.path.join(HERE, "selfhost", "منفذ.rumh"), "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            def run_guest(path, stdin=""):
                return subprocess.run([exe, path], input=stdin,
                                      capture_output=True, text=True, encoding="utf-8", errors="replace",
                                      env={}, cwd=tmp, timeout=60)
            r = run_guest(os.path.join(EXAMPLES, "example_full.arpy"))
            self.assertIn("المعدل العام 12.0", r.stdout)
            self.assertIn("التقدير مقبول", r.stdout)
            r = run_guest(os.path.join(EXAMPLES, "example_v3.rumh"))
            self.assertEqual(
                r.stdout,
                "يوسف 15\nالسري بين 1 و100\nلا يمكن القسمة على صفر\n"
                "يوسف 50\n9.0 1024\n")
            r = run_guest(os.path.join(EXAMPLES, "example_v4.rumh"))
            self.assertEqual(r.stdout, "50\n[2, 3, 4]\nRUMH\nفيه um\n")
            fact = os.path.join(tmp, "fact.rumh")
            open(fact, "w", encoding="utf-8").write(
                "دالة عاملي تأخذ العدد\n"
                "إذا العدد أصغر من أو يساوي 1 إذن\nأرجع 1\nنهاية الشرط\n"
                "أرجع العدد مضروب في عاملي عند العدد ناقص 1\n"
                "نهاية الدالة\nاطبع عاملي عند 10\n"
                "حاول\nاطبع 1 مقسوم على 0\n"
                "وإذا وقع خطأ\nاطبع «التقطنا الخطأ»\nنهاية المحاولة\n")
            r = run_guest(fact)
            self.assertEqual(r.stdout, "3628800\nالتقطنا الخطأ\n")
            helper = os.path.join(tmp, "مساعد.rumh")
            open(helper, "w", encoding="utf-8").write(
                "دالة مربع تأخذ العدد\n"
                "أرجع العدد مضروب في العدد\nنهاية الدالة\n")
            main = os.path.join(tmp, "main.rumh")
            open(main, "w", encoding="utf-8").write(
                "استورد ملف «مساعد.rumh»\nاطبع مربع عند 12\n")
            r = run_guest(main)
            self.assertEqual(r.stdout, "144\n")

    def test_gc_long_loop(self):
        # جمع القمامة (Boehm عبر dlopen إن وُجدت) يبقي الذاكرة محدودة
        src = ("ضع 0 في المجموع\n"
               "لكل رقم من 1 إلى 300000\n"
               "ضع قائمة فيها رقم ثم «نص» ثم رقم مضروب في 2 "
               "في القائمة_المؤقتة\n"
               "ضع المجموع زائد العنصر 1 من القائمة_المؤقتة في المجموع\n"
               "نهاية التكرار\nاطبع المجموع\n")
        r = compile_and_run(source=src)
        self.assertEqual(r.stdout, "45000150000\n")
        r2 = compile_and_run(source=src, env={"RUMH_NO_GC": "1"})
        self.assertEqual(r2.stdout, "45000150000\n")

    def test_server_parallel_requests(self):
        import time as _t
        with tempfile.TemporaryDirectory() as tmp:
            sock = socket.socket(); sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]; sock.close()
            src = os.path.join(tmp, "web.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(
                    "دالة بطيئة تأخذ مهمل\nانتظر 1 ثواني\n"
                    "أرجع «تمام»\nنهاية الدالة\n"
                    f"خادم على المنفذ {port}\n"
                    "عند طلب «/بطيء» أرجع بطيئة عند 0\n"
                    "وإلا أرجع «غير موجود»\nنهاية الخادم\n")
            exe = os.path.join(tmp, "web")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), src, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            proc = subprocess.Popen([exe], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env={}, cwd=tmp)
            try:
                import urllib.parse
                url = f"http://127.0.0.1:{port}" + urllib.parse.quote("/بطيء")
                deadline = _t.time() + 10
                while True:
                    try:
                        urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/x", timeout=2).read()
                        break
                    except urllib.error.HTTPError:
                        break
                    except OSError:
                        if _t.time() > deadline: raise
                        _t.sleep(0.1)
                results = []
                def fetch():
                    results.append(urllib.request.urlopen(
                        url, timeout=10).read().decode())
                threads = [threading.Thread(target=fetch) for _ in range(4)]
                start = _t.time()
                for th in threads: th.start()
                for th in threads: th.join()
                elapsed = _t.time() - start
                self.assertEqual(sorted(results), ["تمام"] * 4)
                # تسلسلياً كانت ستأخذ ~4 ثوانٍ
                self.assertLess(elapsed, 2.5)
            finally:
                proc.terminate(); proc.wait(timeout=5)

    def test_selfhost_compiler_native(self):
        # مترجم مكتوب برُمح: يُبنى أصلياً بـrumhc ثم يترجم برامج رُمح إلى C
        # يُبنى بـcc ويشتغل أصلياً — رُمح تترجم رُمح، بلا Python بعد الإقلاع
        with tempfile.TemporaryDirectory() as tmp:
            mutarjim = os.path.join(tmp, "mutarjim")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 os.path.join(HERE, "selfhost", "مترجم.rumh"),
                 "-o", mutarjim],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            runtime = os.path.join(HERE, "rumh_runtime.h")

            def rumh_compile_and_run(src_path, stdin=""):
                c_path = os.path.join(tmp, "out.c")
                exe = os.path.join(tmp, "out")
                gen = subprocess.run(
                    [mutarjim, src_path, c_path, runtime],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp,
                    timeout=120)
                self.assertEqual(gen.returncode, 0, gen.stderr)
                self.assertIn("C مولّد بمترجم رُمح نفسه", gen.stdout)
                cc = subprocess.run(
                    ["cc", "-O2", "-std=gnu11", "-o", exe, c_path,
                     "-lm", "-ldl"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
                self.assertEqual(cc.returncode, 0, cc.stderr)
                return subprocess.run(
                    [exe], input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                    env={}, cwd=tmp, timeout=60)

            r = rumh_compile_and_run(
                os.path.join(EXAMPLES, "example_full.arpy"))
            self.assertIn("المعدل العام 12.0", r.stdout)
            self.assertIn("التقدير مقبول", r.stdout)
            fact = os.path.join(tmp, "fact.rumh")
            open(fact, "w", encoding="utf-8").write(
                "دالة عاملي تأخذ العدد\n"
                "إذا العدد أصغر من أو يساوي 1 إذن\nأرجع 1\nنهاية الشرط\n"
                "أرجع العدد مضروب في عاملي عند العدد ناقص 1\n"
                "نهاية الدالة\nاطبع عاملي عند 10\n"
                "ضع قائمة فيها 14 ثم 10 ثم 18 في النقط\n"
                "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في التلميذ\n"
                "اطبع الاسم من التلميذ ثم مجموع النقط\n"
                "حاول\nاطبع 1 مقسوم على 0\n"
                "وإذا وقع خطأ\nاطبع «التقطنا الخطأ»\nنهاية المحاولة\n")
            r = rumh_compile_and_run(fact)
            self.assertEqual(r.stdout, "3628800\nيوسف 42\nالتقطنا الخطأ\n")
            r = rumh_compile_and_run(
                os.path.join(EXAMPLES, "example_v7.rumh"))
            lines = r.stdout.splitlines()
            self.assertEqual(
                lines[:3],
                ["15 الأسود", "يوسف - سارة - أحمد", "مرحباً رُمح"])

    def test_selfhost_compiler_bootstrap_fixpoint(self):
        # إقلاع كامل: مترجم رُمح يترجم نفسه إلى C، والنسخة المولّدة تترجم
        # نفسها ثانية فيخرج C نفسه حرفياً (نقطة ثبات) وتترجم برامج أخرى
        with tempfile.TemporaryDirectory() as tmp:
            stage1 = os.path.join(tmp, "mutarjim")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 os.path.join(HERE, "selfhost", "مترجم.rumh"),
                 "-o", stage1],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            runtime = os.path.join(HERE, "rumh_runtime.h")
            compiler_src = os.path.join(HERE, "selfhost", "مترجم.rumh")
            stage2_c = os.path.join(tmp, "mutarjim2.c")
            gen = subprocess.run(
                [stage1, compiler_src, stage2_c, runtime],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp, timeout=300)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            stage2 = os.path.join(tmp, "mutarjim2")
            cc = subprocess.run(
                ["cc", "-O2", "-std=gnu11", "-o", stage2, stage2_c,
                 "-lm", "-ldl"],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(cc.returncode, 0, cc.stderr)
            fact = os.path.join(tmp, "fact.rumh")
            open(fact, "w", encoding="utf-8").write(
                "دالة عاملي تأخذ العدد\n"
                "إذا العدد أصغر من أو يساوي 1 إذن\nأرجع 1\nنهاية الشرط\n"
                "أرجع العدد مضروب في عاملي عند العدد ناقص 1\n"
                "نهاية الدالة\nاطبع عاملي عند 10\n")
            fact_c = os.path.join(tmp, "fact.c")
            gen = subprocess.run(
                [stage2, fact, fact_c, runtime],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp, timeout=300)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            fact_exe = os.path.join(tmp, "fact")
            cc = subprocess.run(
                ["cc", "-O2", "-std=gnu11", "-o", fact_exe, fact_c,
                 "-lm", "-ldl"],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(cc.returncode, 0, cc.stderr)
            r = subprocess.run(
                [fact_exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                env={}, cwd=tmp, timeout=60)
            self.assertEqual(r.stdout, "3628800\n")
            stage3_c = os.path.join(tmp, "mutarjim3.c")
            gen = subprocess.run(
                [stage2, compiler_src, stage3_c, runtime],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp, timeout=300)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            self.assertEqual(
                open(stage2_c, "rb").read(),
                open(stage3_c, "rb").read(),
                "stage2 C != stage3 C: bootstrap fixpoint broken")

    def test_lessons_examples_run_native(self):
        # كل مثال rumh في docs/دروس.md يُترجم أصلياً ويشتغل
        import re
        lessons = os.path.join(HERE, "..", "docs", "دروس.md")
        text = open(lessons, encoding="utf-8").read()
        pairs = re.findall(
            r"```rumh\n(.*?)```\s*الناتج المتوقع:([^\n]*)\n\s*"
            r"```text\n(.*?)```", text, re.S)
        blocks = re.findall(r"```rumh\n(.*?)```", text, re.S)
        self.assertGreaterEqual(len(blocks), 12)
        # كل مثال درس له ناتج متوقع مكتوب تحته (2.9.0)
        self.assertEqual(len(pairs), len(blocks))
        for i, (block, note, expected) in enumerate(pairs):
            with self.subTest(lesson_block=i):
                r = compile_and_run(
                    source=block, stdin="سارة\n15\n")
                self.assertEqual(
                    r.returncode, 0,
                    f"block {i}: {r.stderr}\n{block}")
                self.assertTrue(r.stdout.strip(), f"block {i} no output")
                if not note.strip():
                    self.assertEqual(
                        r.stdout, expected,
                        f"block {i} expected output drifted")

    def test_reference_examples_run_native(self):
        # كل مثال rumh في docs/مرجع.md يُترجم أصلياً ويشتغل،
        # حتى لا يتعفن المرجع عن اللغة
        import re
        ref = os.path.join(HERE, "..", "docs", "مرجع.md")
        text = open(ref, encoding="utf-8").read()
        blocks = re.findall(r"```rumh\n(.*?)```", text, re.S)
        self.assertGreaterEqual(len(blocks), 30)
        for i, block in enumerate(blocks):
            with self.subTest(reference_block=i):
                r = compile_and_run(
                    source=block, stdin="سارة\n15\n")
                self.assertEqual(
                    r.returncode, 0,
                    f"block {i}: {r.stderr}\n{block}")

    def test_beginner_guide_examples_run_native(self):
        # كل مثال rumh في docs/للمبتدئ.md يُترجم أصلياً ويشتغل
        # ويطابق الناتج المكتوب تحته، حتى لا ينكسر أول ما
        # يجرّبه المبتدئ دون أن يفشل اختبار
        import re
        guide = os.path.join(HERE, "..", "docs", "للمبتدئ.md")
        with open(guide, encoding="utf-8") as fh:
            text = fh.read()
        blocks = list(re.finditer(r"```rumh\n(.*?)```", text, re.S))
        self.assertGreaterEqual(len(blocks), 6)
        for i, match in enumerate(blocks):
            end = (blocks[i + 1].start()
                   if i + 1 < len(blocks) else len(text))
            after = text[match.end():end]
            text_block = re.search(
                r"الناتج:\s*\n\s*```text\n(.*?)```", after, re.S)
            inline = re.search(r"الناتج: `([^`\n]+)`", after)
            with self.subTest(beginner_block=i):
                # كل مثال له ناتج متوقع مكتوب تحته
                self.assertTrue(
                    text_block or inline,
                    f"block {i} has no documented expected output")
                expected = (text_block.group(1) if text_block
                            else inline.group(1) + "\n")
                r = compile_and_run(source=match.group(1))
                self.assertEqual(
                    r.returncode, 0,
                    f"block {i}: {r.stderr}\n{match.group(1)}")
                self.assertEqual(
                    r.stdout, expected,
                    f"block {i} expected output drifted")

    def test_readme_examples_run_native(self):
        # مثالا README (الافتتاحي وأول برنامج) يُترجمان أصلياً
        # ويطابقان الناتج المتوقع المكتوب، حتى لا ينكسر أول ما
        # يراه الزائر دون أن يفشل اختبار
        import re
        readme = os.path.join(HERE, "..", "README.md")
        with open(readme, encoding="utf-8") as fh:
            text = fh.read()
        blocks = list(re.finditer(r"```rumh\n(.*?)```", text, re.S))
        self.assertGreaterEqual(len(blocks), 2)
        for i, match in enumerate(blocks):
            end = (blocks[i + 1].start()
                   if i + 1 < len(blocks) else len(text))
            after = text[match.end():end]
            expected = re.search(
                r"الناتج المتوقع[^\n]*\n\s*```text\n(.*?)```",
                after, re.S)
            with self.subTest(readme_block=i):
                self.assertTrue(
                    expected,
                    f"block {i} has no documented expected output")
                r = compile_and_run(source=match.group(1))
                self.assertEqual(
                    r.returncode, 0,
                    f"block {i}: {r.stderr}\n{match.group(1)}")
                self.assertEqual(
                    r.stdout, expected.group(1),
                    f"block {i} expected output drifted")

    def test_style_and_message_doc_examples_run_native(self):
        # أمثلة docs/أسلوب.md وdocs/رسالة.md في كتل rumh
        # برامج كاملة قائمة بنفسها: تُترجم أصلياً وتشتغل
        # بلا خطأ، والجزء الناقص (تلغرام بشبكة ورمز) ليس
        # في كتلة rumh بل جزء موثق صراحة
        import re
        for doc, minimum in (("أسلوب.md", 4), ("رسالة.md", 3)):
            path = os.path.join(HERE, "..", "docs", doc)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            blocks = re.findall(r"```rumh\n(.*?)```", text, re.S)
            self.assertGreaterEqual(len(blocks), minimum, doc)
            for i, block in enumerate(blocks):
                with self.subTest(doc=doc, block=i):
                    r = compile_and_run(source=block)
                    self.assertEqual(
                        r.returncode, 0,
                        f"{doc} block {i}: {r.stderr}\n{block}")

    def _build_mutarjim(self, tmp):
        mutarjim = os.path.join(tmp, "mutarjim")
        build = subprocess.run(
            [sys.executable, os.path.join(HERE, "rumhc.py"),
             os.path.join(HERE, "selfhost", "مترجم.rumh"),
             "-o", mutarjim],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(build.returncode, 0, build.stderr)
        return mutarjim

    def _selfhost_compile(self, mutarjim, tmp, name, source):
        src = os.path.join(tmp, name + ".rumh")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(source)
        c_path = os.path.join(tmp, name + ".c")
        exe = os.path.join(tmp, name)
        env = dict(os.environ)
        env["RUMH_STDLIB"] = os.path.join(HERE, "stdlib")
        gen = subprocess.run(
            [mutarjim, src, c_path, os.path.join(HERE, "rumh_runtime.h")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp, timeout=120)
        self.assertEqual(gen.returncode, 0, gen.stderr)
        self.assertNotIn("خطأ ترجمة", gen.stdout)
        cc = subprocess.run(
            ["cc", "-O2", "-std=gnu11", "-o", exe, c_path, "-lm", "-ldl"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(cc.returncode, 0, cc.stderr)
        return exe

    def test_selfhost_exact_line_page_named_import(self):
        # أرقام أسطر دقيقة من عقد الشجرة + صفحة HTML + استورد باسم
        # بلا تصادم — كلها بمترجم رُمح الذاتي
        with tempfile.TemporaryDirectory() as tmp:
            mutarjim = self._build_mutarjim(tmp)
            exe = self._selfhost_compile(
                mutarjim, tmp, "err",
                "ملاحظة: برنامج خطأ\nضع 10 في العدد\nاطبع «البداية»\n"
                "\nاطبع العدد مقسوم على 0\n")
            r = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={}, cwd=tmp)
            self.assertEqual(r.returncode, 1)
            self.assertIn("خطأ في السطر 5", r.stderr)
            self.assertIn("القسمة على صفر", r.stderr)
            # خطأ رأس التكرار يشير إلى سطر الرأس لا سطر
            # «نهاية التكرار»: عقدة الكتلة تُبنى بعد قراءة
            # الجسم فكان سطرها سطر الإغلاق عند المترجم الذاتي
            for name, source, needle in (
                ("repeatline",
                 "اطبع «البداية»\nكرر «ثلاث» مرات\n"
                 "اطبع «أ»\nنهاية التكرار\n",
                 "عدد مرات التكرار يجب أن يكون عدداً"),
                ("rangeline",
                 "اطبع «البداية»\nلكل س من «أ» إلى 3\n"
                 "اطبع س\nنهاية التكرار\n",
                 "حدّا التكرار يحتاجان إلى عددين"),
            ):
                exe = self._selfhost_compile(mutarjim, tmp, name, source)
                r = subprocess.run([exe], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace",
                                   env={}, cwd=tmp, timeout=10)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("خطأ في السطر 2", r.stderr)
                self.assertIn(needle, r.stderr)
            exe = self._selfhost_compile(
                mutarjim, tmp, "page",
                "ضع صفحة عنوانها «موقعي» فيها عنوان كبير «مرحباً» "
                "ثم فقرة «نص الصفحة» ثم زر «اضغط» في الصفحة\n"
                "اطبع الصفحة\n")
            r = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={}, cwd=tmp)
            self.assertIn("<title>موقعي</title>", r.stdout)
            self.assertIn("<h1>مرحباً</h1>", r.stdout)
            self.assertIn("<button>اضغط</button>", r.stdout)
            exe = self._selfhost_compile(
                mutarjim, tmp, "collision",
                "استورد ملف «نصوص» باسم نصوص\n"
                "دالة عكس_النص تأخذ النص\nأرجع «لي»\nنهاية الدالة\n"
                "اطبع عكس_النص عند «abc» ثم "
                "عكس_النص من نصوص عند «abc»\n")
            r = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={}, cwd=tmp)
            self.assertEqual(r.stdout, "لي cba\n")

    def test_selfhost_web_server_curl(self):
        # خادم ويب مترجم بمترجم رُمح الذاتي يعمل فعلياً
        import time as _t
        with tempfile.TemporaryDirectory() as tmp:
            mutarjim = self._build_mutarjim(tmp)
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()
            exe = self._selfhost_compile(
                mutarjim, tmp, "web",
                f"خادم على المنفذ {port}\n"
                "عند طلب «/» أرجع صفحة عنوانها «موقعي» فيها "
                "عنوان كبير «مرحباً من رُمح» ثم فقرة «خادم ذاتي»\n"
                "عند طلب «/api» أرجع حوّل بطاقة فيها الحالة «يعمل» "
                "إلى نص\n"
                "وإلا أرجع «غير موجود»\nنهاية الخادم\n")
            proc = subprocess.Popen([exe], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env={}, cwd=tmp)
            try:
                body = None
                for _ in range(50):
                    try:
                        with urllib.request.urlopen(
                                f"http://127.0.0.1:{port}/",
                                timeout=2) as resp:
                            body = resp.read().decode("utf-8")
                        break
                    except Exception:
                        _t.sleep(0.1)
                self.assertIsNotNone(body, "selfhost server did not start")
                self.assertIn("مرحباً من رُمح", body)
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/api", timeout=2) as resp:
                    self.assertIn("يعمل", resp.read().decode("utf-8"))
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/nope", timeout=2)
                self.assertEqual(ctx.exception.code, 404)
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_rumh_build_uses_selfhost_by_default(self):
        # rumh build يبني المترجم الذاتي مرة ويخزنه ثم يترجم به؛
        # وعند تعذر الكاش يرجع لـrumhc برسالة واضحة
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "prog.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «نصوص» باسم نصوص\n"
                         "اطبع عكس_النص من نصوص عند «abc»\n")
            cache = os.path.join(tmp, "cache")
            env = dict(os.environ, RUMH_CACHE=cache)
            exe = os.path.join(tmp, "prog")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", src, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0, build.stderr)
            self.assertNotIn("أرجع إلى rumhc", build.stderr)
            cached = [f for f in os.listdir(cache)
                      if f.startswith("mutarjim-")]
            self.assertEqual(len(cached), 1)
            r = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={}, cwd=tmp)
            self.assertEqual(r.stdout, "cba\n")
            # تشغيل ثانٍ يستعمل الكاش
            build2 = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "run", src],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build2.stdout, "cba\n")
            # كاش مستحيل: رجوع واضح لـrumhc ونجاح البناء
            env_bad = dict(os.environ, RUMH_CACHE="/proc/rumh-cache")
            exe2 = os.path.join(tmp, "prog2")
            build3 = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", src, "-o", exe2],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env_bad, cwd=tmp,
                timeout=300)
            self.assertEqual(build3.returncode, 0, build3.stderr)
            self.assertIn("أرجع إلى rumhc", build3.stderr)
            r = subprocess.run([exe2], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={}, cwd=tmp)
            self.assertEqual(r.stdout, "cba\n")

    def test_selfhost_two_imports_small_stack(self):
        # استيرادان (وحساب وحده) بالمترجم الذاتي تحت حد مكدس صغير:
        # كان المترجم ينهار بإشارة ويخرج rumh بصمت rc=1
        cases = [
            "استورد ملف «جدول»\nاستورد ملف «نصوص»\nاطبع «سلام»\n",
            "استورد ملف «نصوص»\nاستورد ملف «جدول»\nاطبع «سلام»\n",
            "استورد ملف «حساب»\nاطبع «سلام»\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for i, source in enumerate(cases):
                src = os.path.join(tmp, f"p{i}.rumh")
                exe = os.path.join(tmp, f"p{i}")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                cmd = (f"ulimit -s 1024; exec {sys.executable} "
                       f"{os.path.join(HERE, 'rumh.py')} build {src} "
                       f"--selfhost -o {exe}")
                build = subprocess.run(
                    ["bash", "-c", cmd], capture_output=True, text=True,
                    encoding="utf-8", errors="replace", cwd=tmp,
                    timeout=600)
                self.assertEqual(build.returncode, 0,
                                 build.stdout + build.stderr)
                r = subprocess.run([exe], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace",
                                   cwd=tmp, timeout=60)
                self.assertEqual(r.stdout, "سلام\n")

    def test_selfhost_failure_never_silent(self):
        # فشل المترجم الذاتي بلا مخرجات أو بإشارة: خطأ عربي دائماً
        sys.path.insert(0, HERE)
        import rumh as rumh_cli
        orig = rumh_cli._selfhost_compiler
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "p.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write("اطبع «سلام»\n")
                rumh_cli._selfhost_compiler = lambda: "/bin/false"
                self.assertFalse(rumh_cli._build_selfhost(
                    src, os.path.join(tmp, "x.c")))
                self.assertIn("خطأ", rumh_cli._build_selfhost.last_error)
                segv = os.path.join(tmp, "segv.sh")
                with open(segv, "w", encoding="utf-8") as fh:
                    fh.write("#!/bin/sh\nkill -SEGV $$\n")
                os.chmod(segv, 0o755)
                rumh_cli._selfhost_compiler = lambda: segv
                self.assertFalse(rumh_cli._build_selfhost(
                    src, os.path.join(tmp, "x.c")))
                self.assertIn("إشارة", rumh_cli._build_selfhost.last_error)
        finally:
            rumh_cli._selfhost_compiler = orig

    def test_selfhost_strict_syntax_rejected(self):
        # صياغة صارمة: برامج مكسورة تُرفض بعربية ورقم سطر وخروج غير صفري
        # نهاية الكتلة الأخيرة تُستنتج من نهاية الملف (2.9.0)،
        # فالمكسور هنا نهاية خاطئة لا نهاية مفقودة أخيرة
        broken = [
            ("إذا صحيح إذن\nاطبع «نعم»\nنهاية التكرار\n", "نهاية"),
            ("لكل رقم من 1 إلى 3\nاطبع رقم\nنهاية الشرط\n", "نهاية"),
            ("دالة حساب تأخذ س\nأرجع س\nنهاية الشرط\n", "نهاية"),
            ("صنف لاعب\nعنده الاسم\nنهاية الشرط\n", "نهاية"),
            ("حاول\nاطبع 1\nوإذا وقع خطأ\nاطبع 2\nنهاية الشرط\n",
             "نهاية"),
            ("خادم على المنفذ 8000\nعند طلب «/» أرجع «سلام»\n"
             "نهاية الشرط\n", "نهاية"),
            ("إذا صحيح\nاطبع «نعم»\nنهاية الشرط\n", "إذن"),
            ("ضع 5 العمر\n", "في"),
            ("اطبع 1 زائد\n", "قيمة"),
            ("نهاية الشرط\n", "كتلة مفتوحة"),
            ("ضع 5 في العمر زائد\nاطبع العمر\n", "رموز زائدة"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            mutarjim = self._build_mutarjim(tmp)
            for i, (source, needle) in enumerate(broken):
                src = os.path.join(tmp, f"broken{i}.rumh")
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(source)
                gen = subprocess.run(
                    [mutarjim, src, os.path.join(tmp, f"broken{i}.c")],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=60)
                self.assertNotEqual(gen.returncode, 0, source)
                # خطأ الترجمة على مخرج الخطأ لا الناتج العادي
                self.assertEqual(gen.stdout, "", source)
                self.assertIn("خطأ في السطر", gen.stderr, source)
                self.assertIn(needle, gen.stderr, source)
            # برنامج سليم ما زال يترجم ويشتغل
            exe = self._selfhost_compile(
                mutarjim, tmp, "good",
                "ضع 5 في العمر\nإذا العمر أكبر من 3 إذن\n"
                "اطبع «كبير»\nنهاية الشرط\n")
            r = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={}, cwd=tmp)
            self.assertEqual(r.stdout, "كبير\n")
            # أنهِ برمز يخرج بالرمز نفسه
            exe = self._selfhost_compile(
                mutarjim, tmp, "exitcode", "اطبع «قبل»\nأنهِ برمز 3\n")
            r = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={}, cwd=tmp)
            self.assertEqual(r.returncode, 3)
            self.assertEqual(r.stdout, "قبل\n")

    def test_formatter_rumh_idempotent(self):
        # منسّق برُمح: إزاحة منتظمة، ثابت عند التكرار، ومصدره المنسّق يعمل
        messy = ("ضع 5 في العمر\nإذا العمر أكبر من 3 إذن\n"
                 "اطبع «كبير»\n        وإلا\n            اطبع «صغير»\n"
                 "    نهاية الشرط\nلكل رقم من 1 إلى 2\nاطبع رقم\n"
                 "نهاية التكرار\n")
        expected = ("ضع 5 في العمر\nإذا العمر أكبر من 3 إذن\n"
                    "    اطبع «كبير»\nوإلا\n    اطبع «صغير»\n"
                    "نهاية الشرط\nلكل رقم من 1 إلى 2\n    اطبع رقم\n"
                    "نهاية التكرار\n")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            src = os.path.join(tmp, "messy.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(messy)
            for _ in range(2):
                fmt = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "format", src],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                    timeout=300)
                self.assertEqual(fmt.returncode, 0, fmt.stderr)
                with open(src, encoding="utf-8") as fh:
                    self.assertEqual(fh.read(), expected)
            # مصدر المنسّق نفسه بعد تنسيقه يترجم ويشتغل
            with open(os.path.join(HERE, "selfhost", "منسق.rumh"),
                      encoding="utf-8") as fh:
                own = fh.read()
            own_path = os.path.join(tmp, "منسق.rumh")
            with open(own_path, "w", encoding="utf-8") as fh:
                fh.write(own)
            fmt = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "format", own_path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(fmt.returncode, 0, fmt.stderr)
            exe = os.path.join(tmp, "munassiq")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 own_path, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(build.returncode, 0, build.stderr)
            out = subprocess.run([exe, src], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp)
            self.assertEqual(out.stdout, expected + "\n")

    def test_linter_rumh_warnings(self):
        # مدقّق برُمح: غير مستعمل، غير قابل للوصول، تظليل — بلا تشغيل
        source = ("ضع 5 في مستعمل\nضع 9 في مهجور\n"
                  "دالة حساب تأخذ مستعمل\nأرجع مستعمل زائد 1\n"
                  "اطبع «ما يوصلش»\nنهاية الدالة\n"
                  "اطبع حساب عند مستعمل\n")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            src = os.path.join(tmp, "lint.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(source)
            chk = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", src],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(chk.returncode, 1, chk.stdout + chk.stderr)
            self.assertIn("تحذير في السطر 2", chk.stdout)
            self.assertIn("مهجور", chk.stdout)
            self.assertIn("تحذير في السطر 5", chk.stdout)
            self.assertIn("لن تُنفَّذ", chk.stdout)
            self.assertIn("تحذير في السطر 3", chk.stdout)
            self.assertIn("يظلّل", chk.stdout)
            clean = os.path.join(tmp, "clean.rumh")
            with open(clean, "w", encoding="utf-8") as fh:
                fh.write("ضع 5 في العمر\nاطبع العمر\n")
            chk = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", clean],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
            self.assertIn("لا يوجد أي تحذير", chk.stdout)
            broken = os.path.join(tmp, "broken.rumh")
            with open(broken, "w", encoding="utf-8") as fh:
                fh.write("إذا صحيح إذن\nاطبع 1\nنهاية التكرار\n")
            chk = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", broken],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(chk.returncode, 2)
            self.assertIn("نهاية", chk.stderr)
            # اسأل: اسم الجواب تعريف عادي، لا خطأ داخلي من المدقق
            ask = os.path.join(tmp, "ask.rumh")
            with open(ask, "w", encoding="utf-8") as fh:
                fh.write("اسأل «ما اسمك؟» وضع الجواب في الاسم\n"
                         "اطبع الاسم\n")
            chk = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", ask],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
            self.assertIn("لا يوجد أي تحذير", chk.stdout)
            with open(ask, "w", encoding="utf-8") as fh:
                fh.write("اسأل عن عدد «كم عمرك؟» وضع الجواب في العمر\n"
                         "اطبع «مرحباً»\n")
            chk = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", ask],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(chk.returncode, 1, chk.stdout + chk.stderr)
            self.assertIn("العمر", chk.stdout)
            self.assertIn("غير مستعمل", chk.stdout)
            # غير معرّف: اسم مستعمل بلا تعريف في الملف يحذّر بسطره
            undef = os.path.join(tmp, "undef.rumh")
            with open(undef, "w", encoding="utf-8") as fh:
                fh.write("ضع 5 في العمر\nاطبع العمر زائد المجموع\n")
            chk = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", undef],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(chk.returncode, 1, chk.stdout + chk.stderr)
            self.assertIn("تحذير في السطر 2", chk.stdout)
            self.assertIn("المجموع", chk.stdout)
            self.assertIn("غير معرّف", chk.stdout)
            # وسيط الدالة ووسائط البرنامج أسماء معروفة: لا تحذير
            known = os.path.join(tmp, "known.rumh")
            with open(known, "w", encoding="utf-8") as fh:
                fh.write("دالة ضعف تأخذ العدد\nأرجع العدد في 2\n"
                         "نهاية الدالة\nاطبع ضعف عند 3\n"
                         "اطبع طول وسائط_البرنامج\n")
            chk = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", known],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
            self.assertIn("لا يوجد أي تحذير", chk.stdout)



    def test_rumh_test_runner(self):
        # rumh test: اكتشاف اختبار_*.rumh، تقرير عربي، رموز خروج
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            tests_dir = os.path.join(tmp, "اختبارات")
            os.makedirs(tests_dir)
            with open(os.path.join(tests_dir, "اختبار_ناجح.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("استورد ملف «اختبار»\n"
                         "ضع تأكد عند (2 زائد 2 يساوي 4) و «الجمع» "
                         "في مهمل\nضع ملخص_الاختبار عند 0 في مهمل\n")
            run = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "test", tests_dir],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("✓ اختبار_ناجح.rumh", run.stdout)
            self.assertIn("1 ناجح، 0 فاشل", run.stdout)
            with open(os.path.join(tests_dir, "اختبار_فاشل.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("استورد ملف «اختبار»\n"
                         "ضع تأكد عند (2 زائد 2 يساوي 5) و «الجمع خاطئ» "
                         "في مهمل\n")
            run = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "test", tests_dir],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
            self.assertIn("✗ اختبار_فاشل.rumh", run.stdout)
            self.assertIn("فشل التأكيد: الجمع خاطئ", run.stdout)
            self.assertIn("1 ناجح، 1 فاشل", run.stdout)
            empty = os.path.join(tmp, "فارغ")
            os.makedirs(empty)
            run = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "test", empty],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
            self.assertIn("لم أجد أي اختبار", run.stdout)

    def test_package_install_and_import(self):
        # rumh package: تثبيت محلي + اعتماد محلي + استيراد من الحزم
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            dep = os.path.join(tmp, "src", "أساس")
            pkg = os.path.join(tmp, "src", "فوق")
            proj = os.path.join(tmp, "proj")
            for d in (dep, pkg, proj):
                os.makedirs(d)
            with open(os.path.join(dep, "حزمة.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("ضع «أساس» في اسم_الحزمة\n"
                         "ضع «0.1.0» في إصدار_الحزمة\n"
                         "ضع قائمة فارغة في الاعتماديات\n")
            with open(os.path.join(dep, "أساس.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("دالة واحد تأخذ مهمل\nأرجع 1\nنهاية الدالة\n")
            with open(os.path.join(pkg, "حزمة.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("ضع «فوق» في اسم_الحزمة\n"
                         "ضع «2.0.0» في إصدار_الحزمة\n"
                         "ضع قائمة فيها «../أساس» في الاعتماديات\n")
            with open(os.path.join(pkg, "فوق.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("استورد ملف «أساس»\n"
                         "دالة جوج تأخذ مهمل\n"
                         "أرجع (واحد عند 0) زائد 1\nنهاية الدالة\n")
            rumh = [sys.executable, os.path.join(HERE, "rumh.py")]
            inst = subprocess.run(rumh + ["package", "install", pkg],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                                  cwd=proj, timeout=120)
            self.assertEqual(inst.returncode, 0, inst.stdout + inst.stderr)
            self.assertIn("«فوق» 2.0.0", inst.stdout)
            self.assertIn("«أساس» 0.1.0", inst.stdout)
            self.assertTrue(os.path.isfile(os.path.join(
                proj, ".rumh-packages", "فوق", "فوق.rumh")))
            lst = subprocess.run(rumh + ["package", "list"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                                 cwd=proj, timeout=60)
            self.assertIn("فوق 2.0.0", lst.stdout)
            self.assertIn("أساس 0.1.0", lst.stdout)
            main = os.path.join(proj, "رئيسي.rumh")
            with open(main, "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «فوق»\nاطبع جوج عند 0\n")
            run = subprocess.run(rumh + ["run", main],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                                 cwd=proj, timeout=300)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout.strip(), "2")
            rem = subprocess.run(rumh + ["package", "remove", "فوق"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                                 cwd=proj, timeout=60)
            self.assertEqual(rem.returncode, 0, rem.stdout + rem.stderr)
            self.assertFalse(os.path.exists(
                os.path.join(proj, ".rumh-packages", "فوق")))

    def test_constant_folding_selfhost(self):
        # طيّ الثوابت في مترجم رُمح: v_int(6*7) بدل نداء rumh_binop
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            src = os.path.join(tmp, "ثوابت.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("اطبع 6 مضروب في 7 زائد 8\n"
                         "إذا 3 أصغر من 5 إذن\nاطبع «صغير»\nنهاية الشرط\n")
            c_path = os.path.join(tmp, "out.c")
            exe = os.path.join(tmp, "prog")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 src, "-o", exe, "--emit-c", c_path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            with open(c_path, encoding="utf-8") as fh:
                c_code = fh.read()
            self.assertIn("v_int(6*7)", c_code)
            self.assertIn("v_bool(3<5)", c_code)
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={}, timeout=60)
            self.assertEqual(run.stdout, "50\nصغير\n")


    def test_system_list_dir_and_run_command_all_layers(self):
        # سرد مجلد + ناتج أمر + سرد/شغّل من النظام: الطبقات الأربع
        src = (
            "استعمل مكتبة النظام\n"
            "ضع سرد مجلد «بيانات» في الملفات\n"
            "اطبع طول الملفات\n"
            "اطبع العنصر 1 من الملفات\n"
            "ضع ناتج أمر «echo مرحبا» في النتيجة\n"
            "اطبع النص من النتيجة\n"
            "اطبع الرمز من النتيجة\n"
            "ضع ناتج أمر «exit 3» في الفاشل\n"
            "اطبع الرمز من الفاشل\n"
            "ضع سرد من النظام عند «بيانات» في ملفات_النظام\n"
            "اطبع طول ملفات_النظام\n"
            "ضع شغّل من النظام عند «echo من النظام» في نتيجة_النظام\n"
            "اطبع النص من نتيجة_النظام\n"
            "اطبع الرمز من نتيجة_النظام\n"
            "ضع شغل من النظام عند «true» في نتيجة_شغل\n"
            "اطبع الرمز من نتيجة_شغل\n"
        )
        expected = "2\nأ.txt\nمرحبا\n\n0\n3\n2\nمن النظام\n\n0\n0\n"
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "بيانات")
            os.makedirs(data)
            for name in ("أ.txt", "ب.txt"):
                with open(os.path.join(data, name), "w") as fh:
                    fh.write("x")
            prog = os.path.join(tmp, "نظام.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            # المفسر
            run = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), prog],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected)
            # rumhc + المترجم الذاتي
            for flag in ("--rumhc", "--selfhost"):
                exe = os.path.join(tmp, "prog" + flag)
                build = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "build", prog, "-o", exe, flag],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                    timeout=300)
                self.assertEqual(build.returncode, 0,
                                 build.stdout + build.stderr)
                run = subprocess.run([exe], capture_output=True,
                                     text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=60)
                self.assertEqual(run.returncode, 0,
                                 run.stdout + run.stderr)
                self.assertEqual(run.stdout, expected, flag)
            # المنفّذ الذاتي
            munafidh = os.path.join(tmp, "munafidh")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 os.path.join(HERE, "selfhost", "منفذ.rumh"),
                 "-o", munafidh, "--rumhc"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            run = subprocess.run([munafidh, prog], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected)

    def test_env_overflow_redefinition_and_closures(self):
        # حارس دلالات بعد تحسين البيئات: فائض الأسماء، إعادة تعريف
        # دالة، إغلاقات مستقلة، وبطاقة بمفاتيح ديناميكية
        src = (
            "دالة حساب تأخذ أ ثم ب ثم ج ثم د\n"
            "ضع أ زائد ب في مجموع_أول\n"
            "ضع ج زائد د في مجموع_ثان\n"
            "ضع مجموع_أول مضروب في مجموع_ثان في الناتج\n"
            "أرجع الناتج زائد أ\n"
            "نهاية الدالة\n"
            "اطبع حساب عند 1 و 2 و 3 و 4\n"
            "دالة جواب تأخذ مهمل\nأرجع 1\nنهاية الدالة\n"
            "اطبع جواب عند 0\n"
            "دالة جواب تأخذ مهمل\nأرجع 2\nنهاية الدالة\n"
            "اطبع جواب عند 0\n"
            "دالة صانع_عداد تأخذ البداية\n"
            "دالة زد_عداد تأخذ مهمل\n"
            "زد البداية بمقدار 1\n"
            "أرجع البداية\n"
            "نهاية الدالة\n"
            "أرجع زد_عداد\n"
            "نهاية الدالة\n"
            "ضع صانع_عداد عند 10 في عداد_أ\n"
            "ضع صانع_عداد عند 100 في عداد_ب\n"
            "اطبع عداد_أ عند 0\n"
            "اطبع عداد_أ عند 0\n"
            "اطبع عداد_ب عند 0\n"
            "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في التلميذ\n"
            "ضع «العمر» في المفتاح\n"
            "اطبع قيمة المفتاح من التلميذ\n"
        )
        r = compile_and_run(source=src)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "22\n1\n2\n11\n12\n101\n15\n")



    def test_slot_locals_semantics_both_compilers(self):
        # محليات بمؤشرات ثابتة في rumhc ومترجم رُمح الذاتي معاً:
        # وسائط ومحليات وحلقة رئيسية بمؤشر، ودلالات محفوظة —
        # عدّاد عام يُعدَّل من دالة، إغلاق، إعادة تعريف، إسناد
        # في فرع، قائمة محلية، اسأل محلي، وأسلوب يقرأ/يعدّل اسم
        # المنادي ديناميكياً (دلالة الأصلي)
        src = (
            "دالة فيب تأخذ العدد\n"
            "إذا العدد أصغر من 2 إذن\nأرجع العدد\nنهاية الشرط\n"
            "أرجع (فيب عند العدد ناقص 1) زائد (فيب عند العدد ناقص 2)\n"
            "نهاية الدالة\n"
            "اطبع فيب عند 15\n"
            "ضع 0 في المجموع\n"
            "لكل رقم من 1 إلى 100\nزد المجموع بمقدار رقم\nنهاية التكرار\n"
            "اطبع المجموع\n"
            "ضع 0 في العداد_العام\n"
            "دالة زِد_عام تأخذ مهمل\n"
            "زد العداد_العام بمقدار 1\nأرجع العداد_العام\nنهاية الدالة\n"
            "اطبع زِد_عام عند 0\nاطبع زِد_عام عند 0\nاطبع العداد_العام\n"
            "دالة صانع تأخذ البداية\nضع البداية في العداد\n"
            "دالة تقدّم تأخذ الخطوة\nزد العداد بمقدار الخطوة\n"
            "أرجع العداد\nنهاية الدالة\nأرجع تقدّم\nنهاية الدالة\n"
            "ضع صانع عند 10 في الأول\n"
            "اطبع الأول عند 1\nاطبع الأول عند 5\n"
            "دالة جواب تأخذ مهمل\nأرجع 1\nنهاية الدالة\n"
            "اطبع جواب عند 0\n"
            "دالة جواب تأخذ مهمل\nأرجع 2\nنهاية الدالة\n"
            "اطبع جواب عند 0\n"
            "دالة قرّر تأخذ العلم\n"
            "إذا العلم إذن\nضع «نعم» في الجواب_المحلي\n"
            "وإلا\nضع «لا» في الجواب_المحلي\nنهاية الشرط\n"
            "أرجع الجواب_المحلي\nنهاية الدالة\n"
            "اطبع قرّر عند صحيح ثم قرّر عند خطأ\n"
            "دالة جهّز تأخذ مهمل\n"
            "ضع قائمة فيها 3 ثم 1 ثم 2 في الأرقام_المحلية\n"
            "رتب الأرقام_المحلية\nأضف 4 إلى الأرقام_المحلية\n"
            "أرجع مجموع الأرقام_المحلية\nنهاية الدالة\n"
            "اطبع جهّز عند 0\n"
            "صنف عداد\nعنده القيمة\n"
            "دالة زد_من_الخارج تأخذ مهمل\n"
            "زد الزيادة بمقدار القيمة من نفسه\nأرجع الزيادة\n"
            "نهاية الدالة\nنهاية الصنف\n"
            "ضع عداد جديد القيمة 5 في العداد\n"
            "دالة شغّل تأخذ مهمل\nضع 10 في الزيادة\n"
            "ضع زد_من_الخارج من العداد عند 0 في الناتج\n"
            "اطبع الناتج ثم الزيادة\nنهاية الدالة\n"
            "ضع شغّل عند 0 في المهمل\n"
            "دالة اسأل_عمر تأخذ مهمل\n"
            "اسأل عن عدد «العمر؟» وضع الجواب في العمر_المحلي\n"
            "أرجع العمر_المحلي زائد 1\nنهاية الدالة\n"
            "اطبع اسأل_عمر عند 0\n"
        )
        expected = ("610\n5050\n1\n2\n2\n11\n16\n1\n2\nنعم لا\n"
                    "10\n15 15\nالعمر؟18\n")
        r = compile_and_run(source=src, stdin="17\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, expected, "rumhc")
        with tempfile.TemporaryDirectory() as tmp:
            mutarjim = self._build_mutarjim(tmp)
            exe = self._selfhost_compile(mutarjim, tmp, "slots", src)
            with open(os.path.join(tmp, "slots.c"), encoding="utf-8") as fh:
                c_code = fh.read()
            self.assertIn("_slot_", c_code)
            run = subprocess.run([exe], input="17\n",
                                 capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={}, cwd=tmp, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout, expected, "selfhost")

    def test_regex_library_all_layers(self):
        # مكتبة الأنماط: طابق/ابحث/استبدل_بنمط/قسّم_بنمط في
        # الطبقات الأربع (مفسر، rumhc، مترجم ذاتي، منفّذ ذاتي)
        src = (
            "استعمل مكتبة الأنماط\n"
            "اطبع طابق من الأنماط عند «يوسف123» و «[0-9]+»\n"
            "اطبع طابق من الأنماط عند «يوسف» و «[0-9]+»\n"
            "اطبع ابحث من الأنماط عند «العمر 15 سنة» و «[0-9]+»\n"
            "اطبع ابحث من الأنماط عند «بلا أرقام» و «[0-9]+»\n"
            "اطبع ابحث من الأنماط عند «مرحباً» و «.»\n"
            "اطبع استبدل_بنمط من الأنماط عند «a1b22c» و «[0-9]+» و «#»\n"
            "اطبع استبدل_بنمط من الأنماط عند «abc123» و "
            "«([a-z]+)([0-9]+)» و «\\\\2-\\\\1-&»\n"
            "اطبع قسّم_بنمط من الأنماط عند «يوسف، سارة؛ أحمد» و "
            "«[،؛] +»\n"
            "حاول\n"
            "اطبع طابق من الأنماط عند «نص» و «[»\n"
            "وإذا وقع خطأ\n"
            "اطبع «النمط مرفوض»\n"
            "نهاية المحاولة\n"
        )
        expected = ("صحيح\nخطأ\n15\nلاشيء\nم\na#b#c\n"
                    "123-abc-abc123\n['يوسف', 'سارة', 'أحمد']\n"
                    "النمط مرفوض\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "أنماط.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            run = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), prog],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected, "interpreter")
            for flag in ("--rumhc", "--selfhost"):
                exe = os.path.join(tmp, "prog" + flag)
                build = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "build", prog, "-o", exe, flag],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                    timeout=300)
                self.assertEqual(build.returncode, 0,
                                 build.stdout + build.stderr)
                run = subprocess.run([exe], capture_output=True,
                                     text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp,
                                     timeout=60)
                self.assertEqual(run.returncode, 0,
                                 run.stdout + run.stderr)
                self.assertEqual(run.stdout, expected, flag)
            munafidh = os.path.join(tmp, "munafidh")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 os.path.join(HERE, "selfhost", "منفذ.rumh"),
                 "-o", munafidh, "--rumhc"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            run = subprocess.run([munafidh, prog], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected, "evaluator")

    def test_rope_string_concat_semantics(self):
        # حبل نصي: وصل متكرر خطي، والدلالات كما كانت (لا تعديل
        # للنسخ المشتركة، مساواة/احتواء/طول/عنصر/بطاقة تعمل)
        src = (
            "ضع «» في النص\n"
            "لكل رقم من 1 إلى 5000\n"
            "ضع النص زائد «رُمح» في النص\n"
            "نهاية التكرار\n"
            "اطبع طول النص\n"
            "ضع النص في نسخة\n"
            "ضع النص زائد «!» في النص\n"
            "اطبع طول نسخة\n"
            "اطبع طول النص\n"
            "اطبع نسخة يساوي نسخة\n"
            "اطبع النص يحتوي «رُمح»\n"
            "اطبع العنصر 1 من النص\n"
            "ضع بطاقة فيها الاسم نسخة في البطاقة\n"
            "اطبع طول الاسم من البطاقة\n"
            "اطبع حوّل بطاقة فيها الاسم «يوسف» إلى نص\n"
        )
        expected = ("20000\n20000\n20001\nصحيح\nصحيح\nر\n"
                    "20000\n{\"الاسم\": \"يوسف\"}\n")
        r = compile_and_run(source=src)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, expected)

    def test_rope_long_concat_completes(self):
        # 200000 وصلة: قبل الحبل كانت تربيعية وغير عملية
        src = (
            "ضع «» في النص\n"
            "لكل رقم من 1 إلى 200000\n"
            "ضع النص زائد «رُمح» في النص\n"
            "نهاية التكرار\n"
            "اطبع طول النص\n"
        )
        import time
        start = time.monotonic()
        r = compile_and_run(source=src)
        elapsed = time.monotonic() - start
        self.assertEqual(r.stdout, "800000\n")
        self.assertLess(elapsed, 60)

    def test_tasks_parallel_isolation_error_all_layers(self):
        # مهام متوازية بعمليات فرعية: توازٍ فعلي، عزل حالة،
        # خطأ المهمة يُلتقط بـ«حاول». المنفّذ الذاتي كسول (نفس
        # النتائج بلا توازٍ) فلا يُقاس وقته.
        src = (
            "ضع 1 في العداد\n"
            "دالة بطيئة تأخذ الرقم\n"
            "انتظر 1\n"
            "أرجع الرقم مضروب في 2\n"
            "نهاية الدالة\n"
            "دالة عدّ تأخذ مهمل\n"
            "زد العداد بمقدار 10\n"
            "أرجع العداد\n"
            "نهاية الدالة\n"
            "دالة خاطئة تأخذ مهمل\n"
            "أرجع 1 مقسوم على 0\n"
            "نهاية الدالة\n"
            "ضع ابدأ مهمة بطيئة عند 21 في الأولى\n"
            "ضع ابدأ مهمة بطيئة عند 10 في الثانية\n"
            "اطبع نتيجة مهمة الأولى ثم نتيجة مهمة الثانية\n"
            "اطبع نتيجة مهمة الأولى\n"
            "ضع ابدأ مهمة عدّ عند 0 في الثالثة\n"
            "اطبع نتيجة مهمة الثالثة\n"
            "اطبع العداد\n"
            "حاول\n"
            "ضع ابدأ مهمة خاطئة عند 0 في السيئة\n"
            "اطبع نتيجة مهمة السيئة\n"
            "وإذا وقع خطأ\n"
            "اطبع «التقط خطأ المهمة»\n"
            "نهاية المحاولة\n"
            "حاول\n"
            "اطبع نتيجة مهمة 5\n"
            "وإذا وقع خطأ\n"
            "اطبع «ليس مهمة»\n"
            "نهاية المحاولة\n"
        )
        expected = "42 20\n42\n11\n1\nالتقط خطأ المهمة\nليس مهمة\n"
        import time
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مهام.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            start = time.monotonic()
            run = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), prog],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected, "interpreter")
            self.assertLess(time.monotonic() - start, 1.9,
                            "interpreter tasks not parallel")
            for flag in ("--rumhc", "--selfhost"):
                exe = os.path.join(tmp, "prog" + flag)
                build = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "build", prog, "-o", exe, flag],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                    timeout=300)
                self.assertEqual(build.returncode, 0,
                                 build.stdout + build.stderr)
                start = time.monotonic()
                run = subprocess.run([exe], capture_output=True,
                                     text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp,
                                     timeout=60)
                elapsed = time.monotonic() - start
                self.assertEqual(run.returncode, 0,
                                 run.stdout + run.stderr)
                self.assertEqual(run.stdout, expected, flag)
                self.assertLess(elapsed, 1.9, flag + " not parallel")
            munafidh = os.path.join(tmp, "munafidh")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 os.path.join(HERE, "selfhost", "منفذ.rumh"),
                 "-o", munafidh, "--rumhc"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            run = subprocess.run([munafidh, prog], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected, "evaluator")

    def test_release_tarball_install_and_run(self):
        # make release ينتج rumh-2.14.0.tar.gz؛ استخراج وتثبيت في
        # PREFIX مؤقت وبناء مثال بالمثبّت نفسه (مترجم ذاتي افتراضياً)
        with tempfile.TemporaryDirectory() as tmp:
            dist = os.path.join(tmp, "dist")
            make = subprocess.run(
                ["make", "-C", HERE, "release", f"DIST={dist}"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(make.returncode, 0,
                             make.stdout + make.stderr)
            tarball = os.path.join(dist, "rumh-2.14.0.tar.gz")
            self.assertTrue(os.path.isfile(tarball))
            extract = os.path.join(tmp, "extract")
            os.makedirs(extract)
            untar = subprocess.run(
                ["tar", "--no-same-owner", "-xzf", tarball, "-C", extract],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            self.assertEqual(untar.returncode, 0, untar.stderr)
            self.assertTrue(os.access(
                os.path.join(extract, "rumh-2.14.0", "install.sh"),
                os.X_OK), "install.sh in tarball must be executable")
            prefix = os.path.join(tmp, "prefix")
            install = subprocess.run(
                [os.path.join(extract, "rumh-2.14.0", "install.sh"),
                 "--prefix", prefix],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            self.assertEqual(install.returncode, 0,
                             install.stdout + install.stderr)
            rumh = os.path.join(prefix, "bin", "rumh")
            version = subprocess.run([rumh, "version"],
                                     capture_output=True, text=True, encoding="utf-8", errors="replace",
                                     timeout=60)
            self.assertEqual(version.stdout.strip(), "رُمح RUMH 2.14.0")
            src = os.path.join(tmp, "hello.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("دالة مربع تأخذ العدد\n"
                         "أرجع العدد مضروب في العدد\nنهاية الدالة\n"
                         "اطبع «مربع 9 هو» ثم مربع عند 9\n")
            exe = os.path.join(tmp, "hello")
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            build = subprocess.run(
                [rumh, "build", src, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={}, cwd=tmp, timeout=60)
            self.assertEqual(run.stdout, "مربع 9 هو 81\n")

    def test_static_build_runs(self):
        # بناء ثابت: لا ينهار مع محاولة فتح libgc (تُتخطى في الثابت)
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "صغير.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("ضع 0 في المجموع\n"
                         "لكل رقم من 1 إلى 1000\n"
                         "زد المجموع بمقدار رقم\n"
                         "نهاية التكرار\n"
                         "اطبع المجموع\n")
            exe = os.path.join(tmp, "prog")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 src, "-o", exe, "--rumhc", "--static"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env={}, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, "500500\n")



    def _run_all_layers(self, tmp, prog, expected, env_extra=None):
        """نفس البرنامج في المفسر والمترجمين والمنفّذ الذاتي."""
        # كاش المترجم الذاتي مشترك بمفتاح بصمة مصادره، فلا عزل
        # لكل اختبار: العزل كان يعيد بناءه في كل اختبار طبقات.
        env = dict(os.environ)
        run = subprocess.run(
            [sys.executable,
             os.path.join(HERE, "..", "converter", "rumh_interpreter.py"),
             prog],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp,
            env=dict(os.environ, **(env_extra or {})), timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(run.stdout, expected, "interpreter")
        for flag in ("--rumhc", "--selfhost"):
            exe = os.path.join(tmp, "prog" + flag)
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", prog, "-o", exe, flag],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env=dict(env_extra or {}), cwd=tmp,
                                 timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected, flag)
        # المنفّذ الذاتي نفسه في كل اختبار؛ يُبنى مرة ويُخزَّن بمفتاح
        # بصمة مصادره حتى لا تعيد المجموعة بناءه في كل اختبار طبقات.
        import hashlib
        digest = hashlib.sha256()
        # شجرة.rumh مستوردة في المنفّذ وruntime مضمّنة في بنائه:
        # غيابهما عن البصمة أبقى منفّذاً قديماً يرفض «مبلغاً» و«هو»
        # رغم إصلاح المصدر (تراجع كاش موثق عند Instinct).
        for rel in (os.path.join("selfhost", "منفذ.rumh"),
                    os.path.join("selfhost", "شجرة.rumh"),
                    "rumhc.py", "rumh.py", "rumh_runtime.h",
                    os.path.join("..", "converter", "rumh_interpreter.py")):
            with open(os.path.join(HERE, rel), "rb") as fh:
                digest.update(fh.read())
        cache_dir = os.path.join(os.path.expanduser("~"), ".cache",
                                 "rumh", "test-munafidh")
        os.makedirs(cache_dir, exist_ok=True)
        munafidh = os.path.join(cache_dir, digest.hexdigest()[:16])
        if not os.access(munafidh, os.X_OK):
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 os.path.join(HERE, "selfhost", "منفذ.rumh"),
                 "-o", munafidh + ".tmp", "--rumhc", "-O1"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp, timeout=600)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            os.replace(munafidh + ".tmp", munafidh)
        run = subprocess.run(
            [munafidh, prog], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp,
            env={**os.environ,
                 "RUMH_STDLIB": os.path.join(HERE, "stdlib"),
                 **(env_extra or {})},
            timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(run.stdout, expected, "evaluator")

    def test_split_amount_zero_and_negative(self):
        # رجوع Instinct: تقسيم الحصص بمبلغ صفري/سالب ورسالة خطئه
        src = ("استورد ملف «نقود».\n"
               "اطبع استدعِ تقسيم المبلغ إلى حصص عند 0 و 3.\n"
               "حاول.\n"
               "اطبع استدعِ تقسيم المبلغ إلى حصص عند (0 ناقص 5) و 2.\n"
               "وإذا وقع خطأ.\n"
               "اطبع «خطأ واضح».\n"
               "نهاية المحاولة.\n"
               "حاول.\n"
               "اطبع استدعِ تقسيم المبلغ إلى حصص عند 10 و 0.\n"
               "وإذا وقع خطأ.\n"
               "اطبع «خطأ واضح».\n"
               "نهاية المحاولة.\n")
        expected = "[0.0, 0.0, 0.0]\nخطأ واضح\nخطأ واضح\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "حصص.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            # المنفّذ الذاتي داخل الاختبار: كان مستثنى لتراجع كاش
            # «اسم غير معرّف: مبلغ» وبصمة الكاش صارت تشمل شجرة.
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_selfhost_parser_huwa_anhi_diacritic_string(self):
        # تباين محلل ذاتي عند Instinct: «الاسم هو» رموز زائدة،
        # «أنهِ» اسم غير معرّف، وضمة «رُمح» تسقط من النص الحرفي.
        src = ("الاسم هو «يوسف».\n"
               "العدد هو 15.\n"
               "اطبع «سلام من رُمح».\n"
               "اطبع الاسم.\n"
               "اطبع العدد.\n"
               "أنهِ.\n"
               "اطبع «بعد».\n")
        expected = "سلام من رُمح\nيوسف\n15\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "تباين.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_arabic_decimal_comma_all_layers(self):
        # الفاصلة العشرية العربية ٫ وفاصلة الآلاف ٬ في الجمل:
        # كانت تعمل في المحوّل وحده وتفشل في المفسر وrumhc وselfhost.
        src = "اطبع ١٢٣٫٥.\nاطبع ١٬٢٥٠٫٥.\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "عشرية.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, "123.5\n1250.5\n")

    def test_end_line_trailing_anhi_rejected(self):
        # «نهاية الشرط أنهِ...» كانت تُتجاهل في المفسر وrumhc
        # وتُرفض في selfhost؛ الآن تُرفض في الكل بخطأ عربي.
        src = ("إذا صحيح إذن\nاطبع «قبل».\n"
               "نهاية الشرط أنهِ برمز 3.\nاطبع «بعد».\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ذيل.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            interp = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), prog],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=120)
            self.assertNotEqual(interp.returncode, 0)
            self.assertIn("لم أفهم بقية السطر", interp.stderr)
            for flag in ("--rumhc", "--selfhost"):
                build = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "build", prog, "-o", os.path.join(tmp, "x"), flag],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=300)
                self.assertNotEqual(build.returncode, 0, flag)

    def test_dates_library_all_layers(self):
        src = (
            "استعمل مكتبة التاريخ\n"
            "اطبع سنة من التاريخ عند «2026-12-19 13:05:09» ثم "
            "شهر من التاريخ عند «2026-12-19» ثم "
            "يوم من التاريخ عند «2026-12-19» ثم "
            "ساعة من التاريخ عند «2026-12-19 13:05:09» ثم "
            "دقيقة من التاريخ عند «2026-12-19 13:05:09» ثم "
            "ثانية من التاريخ عند «2026-12-19 13:05:09»\n"
            "اطبع فرق_أيام من التاريخ عند «2027-01-01» و "
            "«2026-12-19»\n"
            "اطبع فرق_أيام من التاريخ عند «2026-12-19» و "
            "«2027-01-01»\n"
            "اطبع أضف_أيام من التاريخ عند «2026-12-19» و 20\n"
            "اطبع أضف_أيام من التاريخ عند «2026-12-19 13:05:09» و "
            "0 ناقص 19\n"
            "اطبع تنسيق من التاريخ عند «2026-12-19» و «%d/%m/%Y»\n"
            "اطبع يوم_الأسبوع من التاريخ عند «2026-12-19»\n"
            "ضع وقت_الآن من التاريخ في اللحظة\n"
            "اطبع طول اللحظة\n"
            "ضع تاريخ_اليوم من التاريخ في اليوم_نصي\n"
            "اطبع طول اليوم_نصي\n"
            "حاول\n"
            "اطبع سنة من التاريخ عند «2026-02-30»\n"
            "وإذا وقع خطأ\n"
            "اطبع «تاريخ مرفوض»\n"
            "نهاية المحاولة\n"
        )
        expected = ("2026 12 19 13 5 9\n13\n-13\n2027-01-08\n"
                    "2026-11-30 13:05:09\n19/12/2026\nالسبت\n"
                    "19\n10\nتاريخ مرفوض\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "تواريخ.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_csv_tables_all_layers(self):
        # جداول CSV: ترويسات عربية، اقتباس بفواصل واقتباس مضاعف
        # وسطر داخل حقل، ذهاب وإياب نص_جدول/اقرأ_جدول
        src = (
            "استعمل مكتبة البيانات\n"
            "ضع اقرأ_جدول من البيانات عند «الاسم,المدينة,تعليق\\n"
            "يوسف,الدار البيضاء,\"قال \"\"مرحبا\"\", ثم مشى\"\\n"
            "سارة,الرباط,\"سطر\\nثانٍ\"\\n» في الصفوف\n"
            "اطبع طول الصفوف\n"
            "لكل صف في الصفوف\n"
            "اطبع الاسم من صف ثم المدينة من صف ثم تعليق من صف\n"
            "نهاية التكرار\n"
            "ضع نص_جدول من البيانات عند الصفوف في النص\n"
            "اطبع النص\n"
            "ضع اقرأ_جدول من البيانات عند النص في مرة_أخرى\n"
            "ضع العنصر 1 من مرة_أخرى في الأول\n"
            "اطبع تعليق من الأول\n"
            "اطبع طول اقرأ_جدول من البيانات عند «»\n"
        )
        expected = (
            "2\n"
            "يوسف الدار البيضاء قال \"مرحبا\", ثم مشى\n"
            "سارة الرباط سطر\nثانٍ\n"
            "الاسم,المدينة,تعليق\n"
            "يوسف,الدار البيضاء,\"قال \"\"مرحبا\"\", ثم مشى\"\n"
            "سارة,الرباط,\"سطر\nثانٍ\"\n"
            "\n"
            "قال \"مرحبا\", ثم مشى\n"
            "0\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "جداول.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_sockets_echo_client_and_server(self):
        # مقابس TCP: زبون رُمح ضد خادم صدى محلي في الطبقات
        # الأربع، وخادم رُمح (استمع/اقبل) ضد زبون Python
        echo = socket.socket()
        echo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        echo.bind(("127.0.0.1", 0))
        echo.listen(8)
        port = echo.getsockname()[1]

        def serve_echo():
            for _ in range(4):
                conn, _addr = echo.accept()
                data = conn.recv(4096)
                conn.sendall("رد: ".encode("utf-8") + data)
                conn.close()
            echo.close()

        thread = threading.Thread(target=serve_echo, daemon=True)
        thread.start()
        client = (
            "استعمل مكتبة المقابس\n"
            f"ضع افتح من المقابس عند «127.0.0.1» و {port} في الاتصال\n"
            "ضع ابعث من المقابس عند الاتصال و «مرحبا رُمح» في المبعوث\n"
            "اطبع استقبل من المقابس عند الاتصال و 4096\n"
            "ضع أغلق من المقابس عند الاتصال في المهمل\n"
            "اطبع «ساليت»\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "زبون.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(client)
            self._run_all_layers(tmp, prog, "رد: مرحبا رُمح\nساليت\n")
        thread.join(timeout=30)
        self.assertFalse(thread.is_alive())

        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        server_port = probe.getsockname()[1]
        probe.close()
        server = (
            "استعمل مكتبة المقابس\n"
            f"ضع استمع من المقابس عند {server_port} في الخادم\n"
            "ضع اقبل من المقابس عند الخادم في الزبون\n"
            "ضع استقبل من المقابس عند الزبون و 4096 في الرسالة\n"
            "ضع ابعث من المقابس عند الزبون و «صدى: » زائد الرسالة "
            "في المبعوث\n"
            "ضع أغلق من المقابس عند الزبون في المهمل\n"
            "ضع أغلق من المقابس عند الخادم في المهمل\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "خادم.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(server)
            exe = os.path.join(tmp, "server")
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "build",
                 prog, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            proc = subprocess.Popen([exe], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env={}, cwd=tmp)
            try:
                reply = None
                for _ in range(50):
                    try:
                        with socket.create_connection(
                                ("127.0.0.1", server_port),
                                timeout=2) as conn:
                            conn.sendall("سلام".encode("utf-8"))
                            reply = conn.recv(4096).decode("utf-8")
                        break
                    except OSError:
                        import time
                        time.sleep(0.2)
                self.assertEqual(reply, "صدى: سلام")
                proc.wait(timeout=30)
                self.assertEqual(proc.returncode, 0)
            finally:
                if proc.poll() is None:
                    proc.kill()


    def test_websocket_client_all_layers(self):
        # عميل WebSocket: مصافحة بتحقق القبول، إطار مقنّع، ping
        # من الخادم يُردّ بـpong، ورسالة مشظاة تُجمَع — الطبقات الأربع
        import base64
        import hashlib
        import struct
        echo = socket.socket()
        echo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        echo.bind(("127.0.0.1", 0))
        echo.listen(8)
        port = echo.getsockname()[1]

        def serve_ws():
            for _ in range(4):
                conn, _addr = echo.accept()
                conn.settimeout(30)
                buf = b""
                while b"\r\n\r\n" not in buf:
                    buf += conn.recv(4096)
                head, _sep, buf = buf.partition(b"\r\n\r\n")
                key = [line.split(b":", 1)[1].strip()
                       for line in head.split(b"\r\n")
                       if line.lower().startswith(b"sec-websocket-key")][0]
                accept = base64.b64encode(hashlib.sha1(
                    key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
                ).digest())
                conn.sendall(
                    b"HTTP/1.1 101 Switching Protocols\r\n"
                    b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                    b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")

                def read(n):
                    nonlocal buf
                    while len(buf) < n:
                        data = conn.recv(4096)
                        if not data:
                            return None
                        buf += data
                    out, buf = buf[:n], buf[n:]
                    return out

                while True:
                    head2 = read(2)
                    if head2 is None:
                        break
                    opcode = head2[0] & 0x0F
                    masked = head2[1] & 0x80
                    plen = head2[1] & 0x7F
                    if plen == 126:
                        plen = struct.unpack(">H", read(2))[0]
                    elif plen == 127:
                        plen = struct.unpack(">Q", read(8))[0]
                    mask = read(4) if masked else None
                    payload = read(plen) if plen else b""
                    if mask:
                        payload = bytes(b ^ mask[i % 4]
                                        for i, b in enumerate(payload))
                    if opcode == 8:
                        conn.sendall(bytes([0x88, 0]))
                        break
                    if opcode == 10:
                        continue  # pong رداً على ping الخادم
                    if opcode in (1, 2):
                        conn.sendall(bytes([0x89, 2]) + b"hi")  # ping
                        data = "رد: ".encode("utf-8") + payload
                        half = len(data) // 2
                        conn.sendall(bytes([0x01, half]) + data[:half])
                        conn.sendall(bytes([0x80, len(data) - half])
                                     + data[half:])
                conn.close()
            echo.close()

        thread = threading.Thread(target=serve_ws, daemon=True)
        thread.start()
        client = (
            "استعمل مكتبة المقابس_الحية\n"
            f"ضع اتصل من المقابس_الحية عند «ws://127.0.0.1:{port}/صدى» "
            "في الاتصال\n"
            "ضع ابعث من المقابس_الحية عند الاتصال و «مرحبا رُمح» "
            "في المبعوث\n"
            "اطبع استقبل من المقابس_الحية عند الاتصال\n"
            "ضع أغلق من المقابس_الحية عند الاتصال في المهمل\n"
            "حاول\n"
            "ضع اتصل من المقابس_الحية عند «wss://127.0.0.1/» في المشفر\n"
            "اطبع «لا يجب أن يطبع»\n"
            "وإذا وقع خطأ\n"
            "اطبع «wss مرفوض»\n"
            "نهاية المحاولة\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "حي.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(client)
            self._run_all_layers(tmp, prog, "رد: مرحبا رُمح\nwss مرفوض\n")
        thread.join(timeout=30)
        self.assertFalse(thread.is_alive())

    def test_xml_all_layers(self):
        # XML: تحليل لبطاقات (وسم/خصائص/نص/أبناء)، كيانات،
        # ذهاب وإياب نص_XML، وخطأ إغلاق غير مطابق يلتقطه حاول
        src = (
            "استعمل مكتبة البيانات\n"
            "ضع حلّل_XML من البيانات عند «<?xml version=\\\"1.0\\\"?>"
            "<مكتبة><كتاب لغة=\\\"عربية\\\">"
            "<عنوان>رُمح &amp; العربية</عنوان><صفحات>120</صفحات>"
            "</كتاب><كتاب><عنوان>ثانٍ</عنوان><فارغ/></كتاب>"
            "</مكتبة>» في الوثيقة\n"
            "اطبع الوسم من الوثيقة\n"
            "ضع الأبناء من الوثيقة في أبناء_الوثيقة\n"
            "اطبع طول أبناء_الوثيقة\n"
            "ضع العنصر 1 من أبناء_الوثيقة في الأول\n"
            "ضع الخصائص من الأول في خصائص_الأول\n"
            "اطبع لغة من خصائص_الأول\n"
            "ضع الأبناء من الأول في أبناء_الأول\n"
            "ضع العنصر 1 من أبناء_الأول في العنوان\n"
            "اطبع النص من العنوان\n"
            "اطبع نص_XML من البيانات عند الوثيقة\n"
            "ضع بطاقة فيها الوسم «سلام» ثم النص «أهلا <رُمح>» "
            "في بطاقة_يدوية\n"
            "اطبع نص_XML من البيانات عند بطاقة_يدوية\n"
            "حاول\n"
            "ضع حلّل_XML من البيانات عند «<أ><ب></أ>» في الخاطئ\n"
            "اطبع «لا يجب أن يطبع»\n"
            "وإذا وقع خطأ\n"
            "اطبع «XML خاطئ تلتقط»\n"
            "نهاية المحاولة\n"
        )
        expected = (
            "مكتبة\n2\nعربية\nرُمح & العربية\n"
            "<مكتبة><كتاب لغة=\"عربية\">"
            "<عنوان>رُمح &amp; العربية</عنوان><صفحات>120</صفحات>"
            "</كتاب><كتاب><عنوان>ثانٍ</عنوان><فارغ/></كتاب>"
            "</مكتبة>\n"
            "<سلام>أهلا &lt;رُمح&gt;</سلام>\n"
            "XML خاطئ تلتقط\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "وثيقة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_gui_image_audio_all_layers(self):
        # واجهة SDL (dummy) وصورة PPM/BMP وصوت WAV في الطبقات
        # الأربع بمخرجات متطابقة؛ الرسم نفسه تحقق منه ببكسلات
        # في تطوير القسم، وهنا نتحقق من السلوك الظاهر للبرنامج
        src = 'استعمل مكتبة الواجهة\nاستعمل مكتبة الصورة\nاستعمل مكتبة الصوت\nضع افتح من الواجهة عند «رُمح» و 320 و 240 في النافذة\nضع امسح من الواجهة عند النافذة و «أسود» في مهمل\nضع ارسم_مستطيل من الواجهة عند النافذة و 10 و 10 و 100 و 50 و «أحمر» في مهمل\nضع ارسم_خط من الواجهة عند النافذة و 0 و 200 و 320 و 200 و «أبيض» في مهمل\nضع ارسم_نص من الواجهة عند النافذة و «مرحبا» و 20 و 100 و «أصفر» في مهمل\nضع اعرض من الواجهة عند النافذة في مهمل\nاطبع حدث من الواجهة عند النافذة\nضع توقف من الواجهة عند 10 في مهمل\nضع أغلق من الواجهة عند النافذة في مهمل\nضع أنشئ من الصورة عند 4 و 3 و «أحمر» في الصورة_أ\nاطبع العرض من الصورة_أ ثم الارتفاع من الصورة_أ ثم طول النقاط من الصورة_أ\nضع اكتب من الصورة عند الصورة_أ و «صورة.ppm» في مهمل\nضع اقرأ من الصورة عند «صورة.ppm» في المقروءة\nضع العنصر 1 من النقاط من المقروءة في النقطة\nاطبع العنصر 1 من النقطة ثم العنصر 2 من النقطة ثم العنصر 3 من النقطة\nضع رمّد من الصورة عند المقروءة في الرمادية\nضع العنصر 1 من النقاط من الرمادية في نقطة_رمادية\nاطبع العنصر 1 من نقطة_رمادية\nضع صغّر من الصورة عند المقروءة و 2 و 2 في الصغيرة\nاطبع العرض من الصغيرة ثم الارتفاع من الصغيرة\nضع اكتب من الصورة عند المقروءة و «صورة.bmp» في مهمل\nضع اقرأ من الصورة عند «صورة.bmp» في من_بي_ام_بي\nاطبع العرض من من_بي_ام_بي ثم الارتفاع من من_بي_ام_بي\nضع نغمة من الصوت عند «نغمة.wav» و 440 و 0.25 في العينات\nاطبع العينات\nضع معلومات من الصوت عند «نغمة.wav» في المعلومات\nاطبع التردد من المعلومات ثم القنوات من المعلومات ثم العينات من المعلومات\n'
        expected = 'لاشيء\n4 3 12\n255 0 0\n76\n2 2\n4 3\n11025\n44100 1 11025\n'
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "وسائط.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"SDL_VIDEODRIVER": "dummy",
                           "SDL_AUDIODRIVER": "dummy"})
            # الملفات التي كتبها البرنامج موجودة فعلاً
            for name in ("صورة.ppm", "صورة.bmp", "نغمة.wav"):
                self.assertTrue(os.path.getsize(
                    os.path.join(tmp, name)) > 0, name)

    def test_shaping_png_audio_play_all_layers(self):
        # تشكيل عربي (وصل ولا-ألف وترتيب بصري) وPNG بفلاتر
        # الصفوف الخمسة وRGBA ولوحة، وتشغيل صوت فعلي (dummy)
        # في الطبقات الأربع بمخرجات متطابقة
        import struct
        import zlib

        def chunk(kind, body):
            return (struct.pack(">I", len(body)) + kind + body
                    + struct.pack(">I",
                                  zlib.crc32(kind + body) & 0xFFFFFFFF))

        def png(width, height, depth, color, raw, palette=None):
            out = b"\x89PNG\r\n\x1a\n" + chunk(
                b"IHDR",
                struct.pack(">IIBBBBB", width, height, depth, color,
                            0, 0, 0))
            if palette:
                out += chunk(b"PLTE", palette)
            return out + chunk(b"IDAT", zlib.compress(raw)) \
                + chunk(b"IEND", b"")

        # RGB ‏4x5: كل صف بفلتر مختلف 0..4
        pixels = [[(x * 40 + y * 7) % 256, (x * 3 + y * 50) % 256,
                   (200 - x * 30 - y * 11) % 256]
                  for y in range(5) for x in range(4)]
        rows = [bytes(c for px in pixels[y * 4:(y + 1) * 4] for c in px)
                for y in range(5)]
        raw = bytearray()
        for y, row in enumerate(rows):
            prev = rows[y - 1] if y else bytes(len(row))
            filt = bytearray()
            for i, value in enumerate(row):
                a = row[i - 3] if i >= 3 else 0
                b = prev[i]
                c = prev[i - 3] if i >= 3 else 0
                if y == 0:
                    pred = 0
                elif y == 1:
                    pred = a
                elif y == 2:
                    pred = b
                elif y == 3:
                    pred = (a + b) // 2
                else:
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pred = a if pa <= pb and pa <= pc else \
                        b if pb <= pc else c
                filt.append((value - pred) & 255)
            raw.append(y)
            raw += filt
        filtered = png(4, 5, 8, 2, bytes(raw))
        # RGBA ‏2x1: أحمر معتم وأزرق نصف شفاف على أبيض
        rgba = png(2, 1, 8, 6, b"\x00" + bytes(
            [255, 0, 0, 255, 0, 0, 255, 128]))
        # لوحة ‏3x1 بعمق 2 بت: مؤشرات 0،1،2
        palette_png = png(3, 1, 2, 3, b"\x00" + bytes([0b00011000]),
                          palette=bytes([10, 20, 30, 40, 50, 60,
                                         70, 80, 90, 0, 0, 0]))
        total = sum(sum(px) for px in pixels)
        src = (
            "استعمل مكتبة الواجهة\n"
            "استعمل مكتبة الصورة\n"
            "استعمل مكتبة الصوت\n"
            "اطبع شكّل من الواجهة عند «مرحبا»\n"
            "اطبع شكّل من الواجهة عند «سلام»\n"
            "اطبع شكّل من الواجهة عند «مرحبا RUMH»\n"
            "ضع اقرأ من الصورة عند «مصفاة.png» في المصفاة\n"
            "اطبع العرض من المصفاة ثم الارتفاع من المصفاة\n"
            "ضع 0 في المجموع\n"
            "لكل نقطة في النقاط من المصفاة\n"
            "زد المجموع بمقدار العنصر 1 من نقطة زائد العنصر 2 من نقطة زائد العنصر 3 من نقطة\n"
            "نهاية التكرار\n"
            "اطبع المجموع\n"
            "ضع اكتب من الصورة عند المصفاة و «خارج.png» في مهمل\n"
            "ضع اقرأ من الصورة عند «خارج.png» في الراجعة\n"
            "ضع العنصر 20 من النقاط من الراجعة في الأخيرة\n"
            "اطبع العنصر 1 من الأخيرة ثم العنصر 2 من الأخيرة ثم العنصر 3 من الأخيرة\n"
            "ضع اقرأ من الصورة عند «شفافة.png» في الشفافة\n"
            "ضع العنصر 2 من النقاط من الشفافة في النقطة\n"
            "اطبع العنصر 1 من النقطة ثم العنصر 2 من النقطة ثم العنصر 3 من النقطة\n"
            "ضع اقرأ من الصورة عند «لوحة.png» في اللوحة\n"
            "ضع العنصر 3 من النقاط من اللوحة في النقطة\n"
            "اطبع العنصر 1 من النقطة ثم العنصر 2 من النقطة ثم العنصر 3 من النقطة\n"
            "ضع نغمة من الصوت عند «نغمة.wav» و 440 و 0.1 في مهمل\n"
            "اطبع شغّل من الصوت عند «نغمة.wav»\n"
            "اطبع شغّل_نغمة من الصوت عند 660 و 0.05\n"
            "ضع افتح من الواجهة عند «رُمح» و 320 و 240 في النافذة\n"
            "ضع امسح من الواجهة عند النافذة و «أسود» في مهمل\n"
            "ضع ارسم_نص من الواجهة عند النافذة و «مرحبا بالعالم» و 20 و 100 و «أصفر» في مهمل\n"
            "ضع اعرض من الواجهة عند النافذة في مهمل\n"
            "اطبع حدث من الواجهة عند النافذة\n"
            "ضع أغلق من الواجهة عند النافذة في مهمل\n"
        )
        last = pixels[-1]
        expected = (
            "ﺎﺒﺣﺮﻣ\n"
            "ﻡﻼﺳ\n"
            "RUMH ﺎﺒﺣﺮﻣ\n"
            "4 5\n"
            f"{total}\n"
            f"{last[0]} {last[1]} {last[2]}\n"
            "127 127 255\n"
            "70 80 90\n"
            "4410\n"
            "2205\n"
            "لاشيء\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in (("مصفاة.png", filtered),
                               ("شفافة.png", rgba),
                               ("لوحة.png", palette_png)):
                with open(os.path.join(tmp, name), "wb") as fh:
                    fh.write(data)
            prog = os.path.join(tmp, "وسائط23.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"SDL_VIDEODRIVER": "dummy",
                           "SDL_AUDIODRIVER": "dummy"})
            with open(os.path.join(tmp, "خارج.png"), "rb") as fh:
                self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")

    def test_jpeg_stats_table_all_layers(self):
        # JPEG ملون ورمادي (libjpeg في الأصلي، Pillow في المفسر)
        # وإحصاء وجدول بيانات برُمح، بمخرجات متطابقة في الطبقات
        # الأربع. ملفا JPEG مضمّنان base64 حتى لا يحتاج الاختبار
        # PIL لتوليدهما: ملون 8x6 بلون (200,30,60) ورمادي 5x4
        # بقيمة 128، بجودة 95.
        import base64
        src = (
            "استعمل مكتبة الصورة\n"
            "استورد ملف «إحصاء»\n"
            "استورد ملف «جدول»\n"
            "ضع اقرأ من الصورة عند «ملونة.jpg» في الصورة\n"
            "اطبع العرض من الصورة ثم الارتفاع من الصورة\n"
            "ضع العنصر 1 من النقاط من الصورة في النقطة\n"
            "اطبع العنصر 1 من النقطة ثم العنصر 2 من النقطة ثم العنصر 3 من النقطة\n"
            "ضع اقرأ من الصورة عند «رمادية.jpg» في الرمادية\n"
            "اطبع العرض من الرمادية ثم الارتفاع من الرمادية\n"
            "ضع العنصر 1 من النقاط من الرمادية في النقطة\n"
            "اطبع العنصر 1 من النقطة ثم العنصر 2 من النقطة ثم العنصر 3 من النقطة\n"
            "حاول\n"
            "ضع اقرأ من الصورة عند «فاسدة.jpg» في مهمل\n"
            "اطبع «لا يجب»\n"
            "وإذا وقع خطأ\n"
            "اطبع «JPEG فاسد يلتقط»\n"
            "نهاية المحاولة\n"
            "ضع قائمة فيها 2 ثم 4 ثم 4 ثم 4 ثم 5 ثم 5 ثم 7 ثم 9 في الأعداد\n"
            "اطبع تقريب استدعِ حساب متوسط الأعداد الأعداد ثم استدعِ حساب وسيط الأعداد الأعداد ثم تقريب استدعِ حساب انحراف الأعداد الأعداد\n"
            "حاول\n"
            "اطبع استدعِ حساب متوسط الأعداد قائمة فارغة\n"
            "وإذا وقع خطأ\n"
            "اطبع «متوسط فارغ يلتقط»\n"
            "نهاية المحاولة\n"
            "ضع قائمة فيها 1 ثم 2 ثم 3 ثم 4 في سينات\n"
            "ضع قائمة فيها 2 ثم 4 ثم 6 ثم 8 في صادات\n"
            "اطبع تقريب استدعِ حساب ارتباط القائمتين سينات و صادات\n"
            "ضع قائمة فيها 1 ثم 2 ثم 3 في سينات\n"
            "ضع قائمة فيها 3 ثم 5 ثم 7 في صادات\n"
            "ضع استدعِ حساب انحدار القائمتين سينات و صادات في النموذج\n"
            "اطبع تقريب الميل من النموذج ثم تقريب التقاطع من النموذج ثم تقريب استدعِ حساب تنبؤ الانحدار النموذج و 10\n"
            "ضع استدعِ قراءة جدول من ملف «نقط.csv» في الجدول\n"
            "اطبع طول الجدول\n"
            "اطبع استدعِ استخراج عمود من الجدول الجدول و «الاسم»\n"
            "اطبع استدعِ استخراج عمود عددي من الجدول الجدول و «النقطة»\n"
            "اطبع استدعِ حساب مجموع عمود في الجدول الجدول و «النقطة»\n"
            "ضع استدعِ تصفية الجدول حسب العمود الجدول و «المدينة» و «الرباط» في الرباطيون\n"
            "اطبع طول الرباطيون ثم استدعِ حساب مجموع عمود في الجدول الرباطيون و «النقطة»\n"
            "ضع استدعِ تجميع الجدول حسب العمود الجدول و «المدينة» في المجموعات\n"
            "لكل مجموعة في المجموعات\n"
            "اطبع المجموعة من مجموعة ثم العدد من مجموعة ثم استدعِ حساب مجموع عمود في الجدول الصفوف من مجموعة و «النقطة»\n"
            "نهاية التكرار\n"
            "ضع استدعِ ترتيب الجدول حسب العمود الجدول و «النقطة» في المرتب\n"
            "اطبع استدعِ استخراج عمود من الجدول المرتب و «النقطة»\n"
            "اطبع استدعِ تحويل النص إلى عدد «-12.5»\n"
            "حاول\n"
            "اطبع استدعِ تحويل النص إلى عدد «abc»\n"
            "وإذا وقع خطأ\n"
            "اطبع «abc خطأ يلتقط»\n"
            "نهاية المحاولة\n"
        )
        expected = (
            "8 6\n200 30 59\n5 4\n128 128 128\n"
            "JPEG فاسد يلتقط\n5 4.5 2\nمتوسط فارغ يلتقط\n"
            "1\n2 1 21\n4\n"
            "['يوسف', 'سارة', 'عمر', 'ليلى']\n[10, 9, 7, 20]\n46\n"
            "2 17\nالرباط 2 17\nالدار البيضاء 2 29\n"
            "['7', '9', '10', '20']\n-12.5\nabc خطأ يلتقط\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            for name, b64 in (("ملونة.jpg", "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAIBAQEBAQIBAQECAgICAgQDAgICAgUEBAMEBgUGBgYFBgYGBwkIBgcJBwYGCAsICQoKCgoKBggLDAsKDAkKCgr/2wBDAQICAgICAgUDAwUKBwYHCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgr/wAARCAAGAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD5Pooor4c/1MP/2Q=="),
                              ("رمادية.jpg", "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAIBAQEBAQIBAQECAgICAgQDAgICAgUEBAMEBgUGBgYFBgYGBwkIBgcJBwYGCAsICQoKCgoKBggLDAsKDAkKCgr/wAALCAAEAAUBAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/ACv/2Q==")):
                with open(os.path.join(tmp, name), "wb") as fh:
                    fh.write(base64.b64decode(b64))
            with open(os.path.join(tmp, "فاسدة.jpg"), "wb") as fh:
                fh.write(b"\xff\xd8garbagegarbage")
            with open(os.path.join(tmp, "نقط.csv"), "w",
                      encoding="utf-8") as fh:
                fh.write("الاسم,المدينة,النقطة\nيوسف,الرباط,10\n"
                         "سارة,الدار البيضاء,9\nعمر,الرباط,7\n"
                         "ليلى,الدار البيضاء,20\n")
            prog = os.path.join(tmp, "بيانات24.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_dynamic_keys_validation_ml_all_layers(self):
        # مفاتيح بطاقة ديناميكية (كتابة/قراءة/حذف/مفاتيح) بأسلوب
        # الرسالة، ومكتبتا تحقق وتعلم آلي برُمح، في الطبقات الأربع
        src = (
            'إلى الكمبيوتر.\n'
            'ضع بطاقة فارغة في التلميذ.\n'
            'ضع «الاسم» في المفتاح.\n'
            'من فضلك ضع «يوسف» في التلميذ عند المفتاح.\n'
            'ثم ضع 15 في التلميذ عند «العمر».\n'
            'اطبع قيمة المفتاح من التلميذ ثم قيمة «العمر» من التلميذ.\n'
            'اطبع مفاتيح التلميذ ثم طول مفاتيح التلميذ.\n'
            'ضع «سارة» في التلميذ عند المفتاح.\n'
            'اطبع الاسم من التلميذ ثم مفاتيح التلميذ.\n'
            'احذف المفتاح من التلميذ.\n'
            'اطبع مفاتيح التلميذ.\n'
            'حاول.\n'
            'احذف «المدينة» من التلميذ.\n'
            'اطبع «لا يجب».\n'
            'وإذا وقع خطأ.\n'
            'اطبع «حذف مفقود يلتقط».\n'
            'نهاية المحاولة.\n'
            'وشكراً.\n'
        )
        expected = "يوسف 15\n['الاسم', 'العمر'] 2\nسارة ['الاسم', 'العمر']\n['العمر']\nحذف مفقود يلتقط\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ديناميكي.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)
        src = (
            'استورد ملف «تحقق»\n'
            'اطبع استدعِ تحقق من البريد «youssef.ben-ali+test@example.co.ma» ثم استدعِ تحقق من البريد «youssef@example» ثم استدعِ تحقق من البريد «youssef@@example.com» ثم استدعِ تحقق من البريد «.youssef@example.com» ثم استدعِ تحقق من البريد «youssef@exam ple.com»\n'
            'اطبع استدعِ تحقق من الرابط «https://www.example.com:8443/path?q=1» ثم استدعِ تحقق من الرابط «http://localhost:8000/» ثم استدعِ تحقق من الرابط «ftp://example.com» ثم استدعِ تحقق من الرابط «https://example» ثم استدعِ تحقق من الرابط «https://example.com:abc»\n'
            'اطبع استدعِ تحقق من الهاتف المغربي «0612345678» ثم استدعِ تحقق من الهاتف المغربي «+212 612-345-678» ثم استدعِ تحقق من الهاتف المغربي «00212712345678» ثم استدعِ تحقق من الهاتف المغربي «0512345678» ثم استدعِ تحقق من الهاتف المغربي «0812345678» ثم استدعِ تحقق من الهاتف المغربي «061234567»\n'
            'اطبع استدعِ تحقق من الرقم «-12.5» ثم استدعِ تحقق من الرقم «42» ثم استدعِ تحقق من الرقم «12.5.3» ثم استدعِ تحقق من الرقم «abc» ثم استدعِ تحقق من الرقم «-» ثم استدعِ تحقق من الرقم «12.»\n'
            'اطبع استدعِ تنظيف النص «  مرحبا   بالعالم  \\n  من رُمح  »\n'
            'استورد ملف «تعلم_آلي»\n'
            'ضع قائمة فارغة في النقاط\n'
            'ضع قائمة فيها 0 ثم 0 في نقطة\n'
            'أضف نقطة إلى النقاط\n'
            'ضع قائمة فيها 0 ثم 2 في نقطة\n'
            'أضف نقطة إلى النقاط\n'
            'ضع قائمة فيها 10 ثم 10 في نقطة\n'
            'أضف نقطة إلى النقاط\n'
            'ضع قائمة فيها 10 ثم 12 في نقطة\n'
            'أضف نقطة إلى النقاط\n'
            'ضع استدعِ تجميع النقاط في مجموعات النقاط و 2 في النتيجة\n'
            'لكل مجموعة في المجموعات من النتيجة\n'
            'اطبع طول مجموعة ثم مجموعة\n'
            'نهاية التكرار\n'
            'اطبع المراكز من النتيجة ثم التكرارات من النتيجة\n'
            'ضع قائمة فارغة في الأمثلة\n'
            'ضع قائمة فيها 0 ثم 0 في نقطة_مثال\n'
            'ضع بطاقة فيها النقطة نقطة_مثال ثم التصنيف «قريب» في مثال\n'
            'أضف مثال إلى الأمثلة\n'
            'ضع قائمة فيها 0 ثم 3 في نقطة_مثال\n'
            'ضع بطاقة فيها النقطة نقطة_مثال ثم التصنيف «قريب» في مثال\n'
            'أضف مثال إلى الأمثلة\n'
            'ضع قائمة فيها 10 ثم 10 في نقطة_مثال\n'
            'ضع بطاقة فيها النقطة نقطة_مثال ثم التصنيف «بعيد» في مثال\n'
            'أضف مثال إلى الأمثلة\n'
            'ضع قائمة فيها 10 ثم 13 في نقطة_مثال\n'
            'ضع بطاقة فيها النقطة نقطة_مثال ثم التصنيف «بعيد» في مثال\n'
            'أضف مثال إلى الأمثلة\n'
            'ضع قائمة فيها 1 ثم 10 في نقطة_مثال\n'
            'ضع بطاقة فيها النقطة نقطة_مثال ثم التصنيف «بعيد» في مثال\n'
            'أضف مثال إلى الأمثلة\n'
            'اطبع استدعِ تصنيف أقرب جار الأمثلة و قائمة فيها 1 ثم 1\n'
            'اطبع استدعِ تصنيف بأقرب الجيران الأمثلة و قائمة فيها 1 ثم 1 و 3\n'
            'اطبع استدعِ تصنيف بأقرب الجيران الأمثلة و قائمة فيها 9 ثم 11 و 3\n'
            'حاول\n'
            'اطبع استدعِ تجميع النقاط في مجموعات النقاط و 9\n'
            'وإذا وقع خطأ\n'
            'اطبع «عدد مجموعات خاطئ يلتقط»\n'
            'نهاية المحاولة\n'
        )
        expected = 'صحيح خطأ خطأ خطأ خطأ\nصحيح صحيح خطأ خطأ خطأ\nصحيح صحيح صحيح صحيح خطأ خطأ\nصحيح صحيح خطأ خطأ خطأ خطأ\nمرحبا بالعالم من رُمح\n2 [[0, 0], [0, 2]]\n2 [[10, 10], [10, 12]]\n[[0.0, 1.0], [10.0, 11.0]] 3\nقريب\nقريب\nبعيد\nعدد مجموعات خاطئ يلتقط\n'
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "تحقق_وتعلم.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_nested_rows_neural_chart_all_layers(self):
        # صفوف متداخلة بلا أقواس، كتابة بسلسلة إضافة، شبكة
        # عصبية تتعلم XOR ومدرك AND، ورسم SVG مهروب النص
        src = (
            'إلى الكمبيوتر.\n'
            'ضع قائمة فيها صف فيه 1 و 2 ثم صف فيه 3 و 4 في المصفوفة.\n'
            'اطبع المصفوفة ثم العنصر 2 من العنصر 2 من المصفوفة.\n'
            'ضع بطاقة فيها الاسم «سارة» ثم الأخ بطاقة فيها الاسم «عمر» ثم العمر 12 في التلميذة.\n'
            'ضع 13 في عمر أخ التلميذة.\n'
            'اطبع اسم أخ التلميذة ثم عمر أخ التلميذة.\n'
            'وشكراً.\n'
        )
        expected = "[[1, 2], [3, 4]] 4\nعمر 13\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "صفوف.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)
        src = (
            'استورد ملف «شبكة_عصبية»\n'
            'ضع قائمة فيها (بطاقة فيها المدخل صف فيه 0 و 0 ثم الهدف 0) ثم (بطاقة فيها المدخل صف فيه 0 و 1 ثم الهدف 1) ثم (بطاقة فيها المدخل صف فيه 1 و 0 ثم الهدف 1) ثم (بطاقة فيها المدخل صف فيه 1 و 1 ثم الهدف 0) في أمثلة_خور\n'
            'ضع استدعِ تدريب الشبكة على الأمثلة استدعِ إنشاء شبكة عصبية و أمثلة_خور و 500 في الشبكة\n'
            'لكل مثال في أمثلة_خور\n'
            'اطبع استدعِ تصنيف الشبكة للمدخل الشبكة و المدخل من مثال\n'
            'نهاية التكرار\n'
            'ضع قائمة فيها (بطاقة فيها المدخل صف فيه 0 و 0 ثم الهدف 0) ثم (بطاقة فيها المدخل صف فيه 0 و 1 ثم الهدف 0) ثم (بطاقة فيها المدخل صف فيه 1 و 0 ثم الهدف 0) ثم (بطاقة فيها المدخل صف فيه 1 و 1 ثم الهدف 1) في أمثلة_و\n'
            'ضع استدعِ تدريب المدرك على الأمثلة أمثلة_و و 10 في المدرك\n'
            'اطبع أوزان من المدرك ثم انحياز من المدرك ثم استدعِ تنبؤ المدرك بالمدخل المدرك و صف فيه 1 و 1 ثم استدعِ تنبؤ المدرك بالمدخل المدرك و صف فيه 1 و 0\n'
            'استورد ملف «رسم_بياني»\n'
            'ضع استدعِ إنشاء رسم أعمدة «نقط <التلاميذ> & الأقسام» و قائمة فيها 10 ثم 20 ثم 15 و قائمة فيها «الأول» ثم «الثاني» ثم «الثالث» في الأعمدة\n'
            'اطبع الأعمدة يحتوي «&lt;التلاميذ&gt; &amp;» ثم الأعمدة يحتوي «<rect x="70"» ثم الأعمدة يحتوي «height="260"»\n'
            'ضع استدعِ إنشاء رسم خط «التقدم» و قائمة فيها 1 ثم 3 ثم 2 و قائمة فيها «أ» ثم «ب» ثم «ج» في الخط\n'
            'اطبع الخط يحتوي «<polyline points="150,253 330,80 510,167 "»\n'
        )
        expected = "0\n1\n1\n0\n[2, 1] -2 1 0\nصحيح صحيح صحيح\nصحيح\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "شبكة_ورسم.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_bouncing_balls_game_example(self):
        # مثال اللعبة يُبنى أصلياً ويشتغل بلا شاشة حتى النهاية
        game = os.path.join(HERE, "examples", "لعبة_كرات.rumh")
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "game")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 game, "-o", exe],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run(
                [exe], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                env={"SDL_VIDEODRIVER": "dummy",
                     "SDL_AUDIODRIVER": "dummy"}, cwd=tmp)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout, "انتهت اللعبة 180\n")

    def test_image_audio_errors_caught(self):
        # أخطاء الصورة/الصوت عربية وتلتقطها «حاول» في المفسر والأصلي
        src = (
            "استعمل مكتبة الصورة\n"
            "استعمل مكتبة الصوت\n"
            "حاول\n"
            "ضع اقرأ من الصورة عند «لا-يوجد.ppm» في مهمل\n"
            "اطبع «لا يجب»\n"
            "وإذا وقع خطأ\n"
            "اطبع «صورة مفقودة تلتقط»\n"
            "نهاية المحاولة\n"
            "حاول\n"
            "ضع معلومات من الصوت عند «لا-يوجد.wav» في مهمل\n"
            "اطبع «لا يجب»\n"
            "وإذا وقع خطأ\n"
            "اطبع «صوت مفقود يلتقط»\n"
            "نهاية المحاولة\n"
        )
        expected = "صورة مفقودة تلتقط\nصوت مفقود يلتقط\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "أخطاء.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_repl_history_help_paste(self):
        # REPL: :مساعدة، لصق عدة أسطر (كتلة كاملة)، وسجل محفوظ
        with tempfile.TemporaryDirectory() as tmp:
            history = os.path.join(tmp, "history")
            proc = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"), "repl"],
                input=(":مساعدة\nضع 7 في العدد\n"
                       "إذا العدد أكبر من 3 إذن\nاطبع «كبير»\n"
                       "نهاية الشرط\nالعدد زائد 1\nاخرج\n"),
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                env=dict(os.environ, RUMH_HISTORY=history))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("أوامر الوضع التفاعلي", proc.stdout)
            self.assertIn("كبير", proc.stdout)
            self.assertIn("8", proc.stdout)
            with open(history, encoding="utf-8") as fh:
                saved = fh.read()
            self.assertIn("ضع 7 في العدد", saved)
            self.assertIn("نهاية الشرط", saved)

    def test_arabic_sentence_order_all_layers(self):
        # ترتيب الجملة العربية: عبارات مصدر وفعلية، تنوين ووسائط
        # بـ«و»، إضافة، نداء مكتبة بجملة، والصيغة القديمة تبقى
        src = (
            "دالة قراءة النص في البطاقة تأخذ نصاً\n"
            "استعمل مكتبة البيانات\n"
            "أرجع حلّل نص\n"
            "نهاية الدالة\n"
            "دالة خذ القيمة أو البديل\n"
            "أرجع القيمة\n"
            "نهاية الدالة\n"
            "دالة جمع الأعداد تأخذ أولاً وثانياً\n"
            "أرجع أول زائد ثاني\n"
            "نهاية الدالة\n"
            "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في التلميذ\n"
            "اطبع اسم التلميذ ثم عمر التلميذ\n"
            "ضع 16 في عمر التلميذ\n"
            "اطبع عمر التلميذ\n"
            "اطبع خذ «مرحباً» أو «مجهول»\n"
            "اطبع استدعِ جمع الأعداد 20 و 22\n"
            "ضع استدعِ قراءة النص في البطاقة «{\"الحالة\": \"يعمل\"}» في الرد\n"
            "اطبع حالة الرد\n"
            "استعمل مكتبة الرياضيات\n"
            "اطبع sqrt 144 من الرياضيات\n"
            "اطبع sqrt من الرياضيات عند 81\n"
        )
        expected = "يوسف 15\n16\nمرحباً\n42\nيعمل\n12.0\n9.0\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "جملة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_letter_dot_style_all_layers(self):
        # رسالة للكمبيوتر: تحية وخاتمة وروابط وأدب وضمير وفاء
        # جزاء ونقطة فاصلة للجمل الممتدة على أسطر
        src = (
            "إلى الكمبيوتر.\n"
            "استورد ملف «معطيات».\n"
            "أولاً ضع قائمة فيها 14 ثم 10 ثم 18 في النقط.\n"
            "ثم ضع مجموع النقط في المجموع.\n"
            "اطبعه.\n"
            "بعد ذلك ضع المجموع مقسوم على طول النقط في المعدل.\n"
            "من فضلك اطبع «المعدل» ثم المعدل.\n"
            "إذا المعدل أكبر من أو يساوي 10 فاطبع «التقدير ناجح».\n"
            "أريد أن تضع بطاقة فيها المعدل المعدل\n"
            "ثم التقدير «ناجح» في النتيجة.\n"
            "أخيراً احفظ استدعِ تحويل البطاقة إلى نص النتيجة "
            "في ملف «النتيجة.txt».\n"
            "اطبع استدعِ أخذ قيمة المفتاح من البطاقة أو البديل "
            "النتيجة و «الاسم» و «بلا اسم».\n"
            "وشكراً.\n"
        )
        expected = ("42\nالمعدل 14.0\n"
                    "التقدير ناجح\nبلا اسم\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "رسالة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_verb_variable_before_preposition_all_layers(self):
        # «احذف المحذوفة من المهام»: قيمة متغير قبل «من» لا تُقرأ
        # معلومة من بطاقة، بينما «احذف الاسم من التلميذ من الأسماء»
        # و«احذف عمر التلميذ من الأعمار» تبقيان معلومة وإضافة
        src = (
            "إلى الكمبيوتر.\n"
            "أولاً ضع قائمة فيها «أ» ثم «ب» ثم «ج» في المهام.\n"
            "ضع «ب» في المحذوفة.\n"
            "ثم احذف المحذوفة من المهام.\n"
            "اطبع المهام.\n"
            "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في التلميذ.\n"
            "ضع قائمة فيها «يوسف» ثم «سارة» في الأسماء.\n"
            "احذف الاسم من التلميذ من الأسماء.\n"
            "اطبع الأسماء.\n"
            "ضع قائمة فيها 15 ثم 20 في الأعمار.\n"
            "احذف عمر التلميذ من الأعمار.\n"
            "اطبع الأعمار.\n"
            "ضع «د» في القيمة.\n"
            "أضف القيمة إلى المهام.\n"
            "اطبع المهام.\n"
            "احفظ القيمة في ملف «قيمة.txt».\n"
            "اطبع محتوى ملف «قيمة.txt».\n"
            "وشكراً.\n"
        )
        expected = ("['أ', 'ج']\n['سارة']\n[20]\n"
                    "['أ', 'ج', 'د']\nد\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "حذف.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_imported_phrase_names_all_layers(self):
        # عبارات دوال من ملف مستورد: عارية وباسم، مصدر وفعلية،
        # بأسلوب الرسالة — استدعِ يعرفها في المستورِد
        helper = (
            "دالة قراءة النص في البطاقة تأخذ نصاً\n"
            "أرجع حلّل نص\n"
            "نهاية الدالة\n"
            "دالة حساب مربع العدد تأخذ عدداً\n"
            "أرجع عدد مضروب في عدد\n"
            "نهاية الدالة\n"
            "دالة حوّل العدد إلى ضعف تأخذ عدداً\n"
            "أرجع عدد مضروب في 2\n"
            "نهاية الدالة\n"
        )
        src = (
            "إلى الكمبيوتر.\n"
            "استورد ملف «مساعد.rumh».\n"
            "ضع استدعِ قراءة النص في البطاقة عند "
            "«{\"الاسم\": \"يوسف\", \"العمر\": 15}» في التلميذ.\n"
            "اطبع اسم التلميذ ثم عمر التلميذ.\n"
            "اطبع استدعِ حساب مربع العدد عند 9.\n"
            "استورد ملف «مساعد.rumh» باسم مساعد.\n"
            "اطبع استدعِ حساب مربع العدد من مساعد عند 7.\n"
            "اطبع استدعِ حوّل العدد إلى ضعف من مساعد عند 21.\n"
            "وشكراً.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "مساعد.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write(helper)
            prog = os.path.join(tmp, "رئيسي.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, "يوسف 15\n81\n49\n42\n")

    def test_idafa_chains_all_layers(self):
        # سلاسل إضافة: اسم أخ التلميذة، عمر ابن الجار — قراءة
        # وتعديلاً في بطاقات متداخلة وأشياء أصناف، بأسلوب الرسالة
        src = (
            "إلى الكمبيوتر.\n"
            "أولاً ضع بطاقة فيها الاسم «سارة» ثم الأخ بطاقة فيها "
            "الاسم «عمر» ثم العمر 12 في التلميذة.\n"
            "اطبع اسم أخ التلميذة ثم عمر أخ التلميذة.\n"
            "ثم ضع 13 في عمر أخ التلميذة.\n"
            "اطبع عمر أخ التلميذة.\n"
            "ضع بطاقة فيها الابن بطاقة فيها العمر 9 في الجار.\n"
            "اطبع عمر ابن الجار.\n"
            "صنف شخص.\n"
            "عنده الاسم ثم الأخ.\n"
            "نهاية الصنف.\n"
            "ضع شخص جديد الاسم «ليلى» ثم الأخ شخص جديد "
            "الاسم «سامي» ثم الأخ لاشيء في البنت.\n"
            "اطبع اسم أخ البنت.\n"
            "ضع «رامي» في اسم أخ البنت.\n"
            "اطبع اسم أخ البنت.\n"
            "وشكراً.\n"
        )
        expected = "عمر 12\n13\n9\nسامي\nرامي\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "إضافة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_wss_tls_all_layers(self):
        # wss:// بشهادة ذاتية محلية: التحقق الافتراضي يرفضها،
        # وبطاقة «التحقق خطأ» تتصل وتصدى — الطبقات الأربع
        import base64
        import hashlib
        import shutil
        import ssl
        import struct
        if not shutil.which("openssl"):
            self.skipTest("openssl غير موجود لتوليد شهادة ذاتية")
        with tempfile.TemporaryDirectory() as tmp:
            cert = os.path.join(tmp, "cert.pem")
            key = os.path.join(tmp, "key.pem")
            gen = subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048",
                 "-keyout", key, "-out", cert, "-days", "2", "-nodes",
                 "-subj", "/CN=127.0.0.1", "-addext",
                 "subjectAltName=IP:127.0.0.1"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            echo = socket.socket()
            echo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            echo.bind(("127.0.0.1", 0))
            echo.listen(16)
            port = echo.getsockname()[1]
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)

            def serve_wss():
                served = 0
                while served < 4:
                    conn, _addr = echo.accept()
                    conn.settimeout(30)
                    try:
                        conn = ctx.wrap_socket(conn, server_side=True)
                    except Exception:
                        conn.close()
                        continue  # تحقق افتراضي رفض الشهادة الذاتية
                    buf = b""
                    while b"\r\n\r\n" not in buf:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                    head, _sep, buf = buf.partition(b"\r\n\r\n")
                    ws_key = [line.split(b":", 1)[1].strip()
                              for line in head.split(b"\r\n")
                              if line.lower().startswith(
                                  b"sec-websocket-key")][0]
                    accept = base64.b64encode(hashlib.sha1(
                        ws_key
                        + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
                    ).digest())
                    conn.sendall(
                        b"HTTP/1.1 101 Switching Protocols\r\n"
                        b"Upgrade: websocket\r\n"
                        b"Connection: Upgrade\r\n"
                        b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
                    while len(buf) < 2:
                        buf += conn.recv(4096)
                    plen = buf[1] & 0x7F
                    buf = buf[2:]
                    while len(buf) < 4 + plen:
                        buf += conn.recv(4096)
                    mask, payload = buf[:4], buf[4:4 + plen]
                    msg = bytes(b ^ mask[i % 4]
                                for i, b in enumerate(payload))
                    reply = "صدى: ".encode("utf-8") + msg
                    conn.sendall(bytes([0x81, len(reply)]) + reply)
                    conn.close()
                    served += 1
                echo.close()

            thread = threading.Thread(target=serve_wss, daemon=True)
            thread.start()
            client = (
                "استعمل مكتبة المقابس_الحية\n"
                "حاول\n"
                f"ضع اتصل من المقابس_الحية عند "
                f"«wss://127.0.0.1:{port}/صدى» في المشفر\n"
                "اطبع «لا يجب أن يطبع»\n"
                "وإذا وقع خطأ\n"
                "اطبع «رفض الشهادة الذاتية»\n"
                "نهاية المحاولة\n"
                f"ضع اتصل من المقابس_الحية عند "
                f"«wss://127.0.0.1:{port}/صدى» و "
                "بطاقة فيها التحقق خطأ في الاتصال\n"
                "ضع ابعث من المقابس_الحية عند الاتصال و «مرحبا رُمح» "
                "في المبعوث\n"
                "اطبع استقبل من المقابس_الحية عند الاتصال\n"
                "ضع أغلق من المقابس_الحية عند الاتصال في المهمل\n"
            )
            prog = os.path.join(tmp, "مشفر.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(client)
            self._run_all_layers(
                tmp, prog, "رفض الشهادة الذاتية\nصدى: مرحبا رُمح\n")
            thread.join(timeout=30)
            self.assertFalse(thread.is_alive())

    def test_negative_literals_all_layers(self):
        # أعداد سالبة بـ«-» وبـ«ناقص» في كل موضع: وسائط بعد «و»،
        # قوائم، بطاقات، مقارنات، أس، مدمجات، لكل من إلى
        src = (
            "دالة زيد تأخذ أ ثم ب\n"
            "أرجع أ زائد ب\n"
            "نهاية الدالة\n"
            "اطبع زيد عند 10 و -3\n"
            "اطبع زيد عند -5 و ناقص 2\n"
            "ضع قائمة فيها -1 ثم -2.5 ثم ناقص 3 في ق\n"
            "اطبع العنصر 1 من ق ثم العنصر 2 من ق ثم العنصر 3 من ق\n"
            "ضع بطاقة فيها الحرارة -7 ثم الريح ناقص 1.5 في ط\n"
            "اطبع الحرارة من ط ثم الريح من ط\n"
            "إذا -5 أصغر من -1 إذن\n"
            "اطبع «سالب»\n"
            "نهاية الشرط\n"
            "اطبع -4 أس 2 ثم 5 ناقص -3 ثم ناقص 5 زائد 2\n"
            "اطبع مطلق -9 ثم تقريب -2.6\n"
            "لكل ع من -2 إلى 1\n"
            "اطبع ع\n"
            "نهاية التكرار\n"
            "اطبع عدد عشوائي من -5 إلى -5\n"
            "ضع 10 في العداد\n"
            "زد العداد بمقدار -3\n"
            "اطبع العداد\n"
        )
        expected = ("7\n-7\n-1 -2.5 -3\n-7 -1.5\nسالب\n-16 8 -3\n"
                    "9 -3\n-2\n-1\n0\n1\n-5\n7\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "سالب.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_pattern_matching_all_layers(self):
        # مطابقة: حرفي، ربط، أي، قائمة متداخلة، بطاقة، وإلا،
        # بلا مطابقة، داخل دالة، وربط يحدّث متغيراً موجوداً
        src = (
            "دالة صِف تأخذ القيمة\n"
            "طابق القيمة\n"
            "عندما 0 إذن\n"
            "أرجع «صفر»\n"
            "عندما -1 إذن\n"
            "أرجع «سالب واحد»\n"
            "عندما «مرحبا» إذن\n"
            "أرجع «تحية»\n"
            "عندما قائمة فيها الأول ثم قائمة فيها الثاني ثم 3 إذن\n"
            "أرجع الأول زائد الثاني\n"
            "عندما بطاقة فيها الاسم الاسم_المقروء ثم العمر 15 إذن\n"
            "أرجع الاسم_المقروء\n"
            "عندما صحيح إذن\n"
            "أرجع «منطقي»\n"
            "وإلا\n"
            "أرجع «شيء آخر»\n"
            "نهاية المطابقة\n"
            "نهاية الدالة\n"
            "اطبع صِف عند 0 ثم صِف عند -1 ثم صِف عند «مرحبا»\n"
            "اطبع صِف عند قائمة فيها 10 ثم قائمة فيها 20 ثم 3\n"
            "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في تلميذ\n"
            "اطبع صِف عند تلميذ\n"
            "اطبع صِف عند صحيح ثم صِف عند 99\n"
            "ضع 1 في العدد\n"
            "طابق 42\n"
            "عندما العدد إذن\n"
            "اطبع العدد\n"
            "نهاية المطابقة\n"
            "اطبع العدد\n"
            "طابق 7\n"
            "عندما 1 إذن\n"
            "اطبع «واحد»\n"
            "عندما 2 إذن\n"
            "اطبع «اثنان»\n"
            "نهاية المطابقة\n"
            "اطبع «ساليت»\n"
        )
        expected = ("صفر سالب واحد تحية\n30\nيوسف\nمنطقي شيء آخر\n"
                    "42\n42\nساليت\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مطابقة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)
        # صياغة مكسورة تُرفض برسالة عربية ورقم سطر
        broken = [
            "طابق 1\nعندما 1 إذن\nاطبع 1\nنهاية الشرط\n",
            "طابق 1\nعندما 1\nاطبع 1\nنهاية المطابقة\n",
            "طابق 1\nوإلا\nاطبع 1\nعندما 1 إذن\nاطبع 2\n"
            "نهاية المطابقة\n",
            "طابق 1\nنهاية المطابقة\n",
            "عندما 1 إذن\nاطبع 1\n",
            "طابق 1\nاطبع 1\nنهاية المطابقة\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            for i, bad in enumerate(broken):
                prog = os.path.join(tmp, f"مكسور{i}.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(bad)
                build = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "build", prog, "-o", os.path.join(tmp, "x"),
                     "--selfhost"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                    timeout=300)
                self.assertNotEqual(build.returncode, 0, bad)
                self.assertIn("خطأ في السطر",
                              build.stdout + build.stderr, bad)

    def test_ffi_library_all_layers(self):
        # ربط C: sqrt/pow/hypot عشرية، abs صحيحة، strlen نصية،
        # وأخطاء عربية تلتقطها حاول (مكتبة/دالة مفقودة، بعد إغلاق)
        src = (
            "استعمل مكتبة الربط\n"
            "ضع افتح من الربط عند «libm.so.6» في م\n"
            "اطبع ناد_عشري من الربط عند م و «sqrt» و 144\n"
            "اطبع ناد_عشري من الربط عند م و «pow» و 2 و 10\n"
            "اطبع ناد_عشري من الربط عند م و «hypot» و 3 و 4\n"
            "ضع افتح من الربط عند «libc.so.6» في ج\n"
            "اطبع ناد_صحيح من الربط عند ج و «abs» و -7\n"
            "اطبع ناد_نصي من الربط عند ج و «strlen» و «مرحبا»\n"
            "حاول\n"
            "ضع افتح من الربط عند «libma_kaynach.so» في مهمل\n"
            "وإذا وقع خطأ\n"
            "اطبع «مكتبة مرفوضة»\n"
            "نهاية المحاولة\n"
            "حاول\n"
            "اطبع ناد_عشري من الربط عند م و «dalla_ma_kaynach» و 1\n"
            "وإذا وقع خطأ\n"
            "اطبع «دالة مرفوضة»\n"
            "نهاية المحاولة\n"
            "ضع أغلق من الربط عند م في المهمل\n"
            "حاول\n"
            "اطبع ناد_عشري من الربط عند م و «sqrt» و 4\n"
            "وإذا وقع خطأ\n"
            "اطبع «مغلقة»\n"
            "نهاية المحاولة\n"
        )
        expected = ("12.0\n1024.0\n5.0\n7\n10\nمكتبة مرفوضة\n"
                    "دالة مرفوضة\nمغلقة\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ربط.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_comprehension_and_format_all_layers(self):
        # قائمة مولدة بشرط وبلا شرط ومن نص وبطاقة، بلا تلوث المتغير
        # الخارجي؛ نسّق بـ{} و{2} و{{}} وأخطاء ملتقطة
        src = (
            "ضع قائمة فيها 1 ثم 3 ثم 4 ثم 2 في الأرقام\n"
            "ضع قائمة من كل رقم في الأرقام حيث رقم أكبر من 2 فيها "
            "رقم مضروب في 2 في المضاعفات\n"
            "اطبع المضاعفات\n"
            "ضع 99 في رقم\n"
            "ضع قائمة من كل رقم في الأرقام فيها رقم زائد 1 في المزيد\n"
            "اطبع المزيد ثم رقم\n"
            "ضع قائمة من كل حرف في «أب» فيها حرف زائد «!» في الحروف\n"
            "اطبع العنصر 1 من الحروف ثم العنصر 2 من الحروف\n"
            "ضع بطاقة فيها الاسم «يوسف» ثم العمر 15 في التلميذ\n"
            "ضع قائمة من كل مفتاح في التلميذ فيها مفتاح في المفاتيح\n"
            "اطبع العنصر 1 من المفاتيح ثم العنصر 2 من المفاتيح\n"
            "اطبع نسّق «الاسم {} والعمر {2} و{{قوس}}» عند «يوسف» و 15\n"
            "اطبع نسق «{2} ثم {1} ثم {}» عند «أ» و «ب»\n"
            "حاول\n"
            "اطبع نسّق «{} {}» عند «واحد»\n"
            "وإذا وقع خطأ\n"
            "اطبع «وسائط ناقصة»\n"
            "نهاية المحاولة\n"
            "حاول\n"
            "اطبع نسّق «قوس {» عند 1\n"
            "وإذا وقع خطأ\n"
            "اطبع «قوس مفتوح»\n"
            "نهاية المحاولة\n"
        )
        expected = ("[6, 8]\n[2, 4, 5, 3] 99\nأ! ب!\n"
                    "الاسم العمر\nالاسم يوسف والعمر 15 و{قوس}\n"
                    "ب ثم أ ثم أ\nوسائط ناقصة\nقوس مفتوح\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مولدة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_generators_all_layers(self):
        # دالة مولدة وأعط ولكل والتالي بعد النهاية وأسلوب مولد وخطأ
        # جسم ملتقط وأعط خارج مولدة وقائمة مولدة من مولد
        src = (
            "دالة مولدة أعداد تأخذ الحد\n"
            "ضع 1 في الحالي\n"
            "طالما الحالي أصغر من أو يساوي الحد\n"
            "أعط الحالي\n"
            "زد الحالي بمقدار 1\n"
            "نهاية التكرار\n"
            "نهاية الدالة\n"
            "لكل عنصر في أعداد عند 3\n"
            "اطبع عنصر\n"
            "نهاية التكرار\n"
            "ضع أعداد عند 2 في المولد\n"
            "اطبع التالي من المولد ثم التالي من المولد ثم "
            "التالي من المولد ثم التالي من المولد\n"
            "ضع قائمة من كل عنصر في أعداد عند 4 حيث عنصر باقي قسمة 2 "
            "يساوي 0 فيها عنصر مضروب في 10 في العشرات\n"
            "اطبع العشرات\n"
            "صنف عداد\n"
            "عنده البداية\n"
            "دالة مولدة أرقام\n"
            "ضع البداية من نفسه في الحالي\n"
            "كرر 3 مرات\n"
            "أعط الحالي\n"
            "زد الحالي بمقدار 10\n"
            "نهاية التكرار\n"
            "نهاية الدالة\n"
            "نهاية الصنف\n"
            "ضع عداد جديد البداية 5 في العداد\n"
            "لكل عنصر في أرقام من العداد عند\n"
            "اطبع عنصر\n"
            "نهاية التكرار\n"
            "دالة مولدة تنفجر تأخذ مهمل\n"
            "أعط 1\n"
            "اطبع العنصر 5 من قائمة فيها 1\n"
            "نهاية الدالة\n"
            "حاول\n"
            "ضع تنفجر عند 0 في المنفجر\n"
            "ضع التالي من المنفجر في المهمل\n"
            "اطبع التالي من المنفجر\n"
            "وإذا وقع خطأ\n"
            "اطبع «وقع خطأ الجسم»\n"
            "نهاية المحاولة\n"
            "حاول\n"
            "أعط 1\n"
            "وإذا وقع خطأ\n"
            "اطبع «أعط برا»\n"
            "نهاية المحاولة\n"
        )
        expected = ("1\n2\n3\n1 2 لاشيء لاشيء\n[20, 40]\n"
                    "5\n15\n25\nوقع خطأ الجسم\nأعط برا\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مولدات.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_generators_lazy_native_layers(self):
        # الكسل الحقيقي في المفسر والمترجمين: الجسم لا يعمل قبل أول
        # طلب، ومولد لا نهائي مع اخرج مبكر يسالي. المنفّذ الذاتي
        # يجمع فوراً فما يدخلش هنا (حد موثق)
        src = (
            "دالة مولدة مولد_أبدي تأخذ مهمل\n"
            "اطبع «بدأ الجسم»\n"
            "ضع 1 في الحالي\n"
            "طالما صحيح\n"
            "أعط الحالي\n"
            "زد الحالي بمقدار 1\n"
            "نهاية التكرار\n"
            "نهاية الدالة\n"
            "ضع مولد_أبدي عند 0 في المولد\n"
            "اطبع «قبل الطلب»\n"
            "اطبع التالي من المولد\n"
            "لكل عنصر في مولد_أبدي عند 0\n"
            "اطبع عنصر\n"
            "إذا عنصر أكبر من أو يساوي 3 إذن\n"
            "اخرج\n"
            "نهاية الشرط\n"
            "نهاية التكرار\n"
            "اطبع «ساليت»\n"
        )
        expected = ("قبل الطلب\nبدأ الجسم\n1\nبدأ الجسم\n"
                    "1\n2\n3\nساليت\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "كسول.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            run = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), prog],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(run.stdout, expected, "interpreter")
            for flag in ("--rumhc", "--selfhost"):
                exe = os.path.join(tmp, "prog" + flag)
                build = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py"),
                     "build", prog, "-o", exe, flag],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                    timeout=300)
                self.assertEqual(build.returncode, 0,
                                 build.stdout + build.stderr)
                run = subprocess.run([exe], capture_output=True,
                                     text=True, encoding="utf-8", errors="replace", env={}, cwd=tmp,
                                     timeout=60)
                self.assertEqual(run.returncode, 0,
                                 run.stdout + run.stderr)
                self.assertEqual(run.stdout, expected, flag)

    def test_sqlite_library_all_layers(self):
        # قاعدة SQLite: إنشاء/إدخال/استعلام/تحديث/حذف بوسائط
        # مربوطة ? — نص الحقن يبقى قيمة، والأنواع محفوظة
        src = (
            "استعمل مكتبة القاعدة\n"
            "ضع افتح من القاعدة عند «اختبار.db» في ق\n"
            "ضع نفّذ من القاعدة عند ق و "
            "«CREATE TABLE IF NOT EXISTS تلاميذ (الاسم TEXT, العمر INTEGER, "
            "المعدل REAL, ملاحظة_خاصة TEXT)» في مهمل\n"
            "ضع نفّذ من القاعدة عند ق و «DELETE FROM تلاميذ» "
            "في مهمل\n"
            "اطبع نفّذ من القاعدة عند ق و "
            "«INSERT INTO تلاميذ VALUES (?, ?, ?, ?)» و «يوسف» و 15 "
            "و 12.5 و لاشيء\n"
            "اطبع نفّذ من القاعدة عند ق و "
            "«INSERT INTO تلاميذ VALUES (?, ?, ?, ?)» و "
            "«سارة; DROP TABLE تلاميذ» و 16 و 14 و «ممتازة»\n"
            "ضع استعلم من القاعدة عند ق و "
            "«SELECT الاسم, العمر, المعدل, ملاحظة_خاصة FROM تلاميذ "
            "WHERE العمر > ? ORDER BY العمر» و 0 في الصفوف\n"
            "لكل صف في الصفوف\n"
            "اطبع الاسم من صف ثم العمر من صف ثم المعدل من صف ثم "
            "ملاحظة_خاصة من صف\n"
            "نهاية التكرار\n"
            "اطبع نفّذ من القاعدة عند ق و "
            "«UPDATE تلاميذ SET العمر = ? WHERE الاسم = ?» و 17 "
            "و «يوسف»\n"
            "اطبع نفّذ من القاعدة عند ق و "
            "«DELETE FROM تلاميذ WHERE الاسم = ?» و "
            "«سارة; DROP TABLE تلاميذ»\n"
            "ضع استعلم من القاعدة عند ق و "
            "«SELECT COUNT(*) AS العدد FROM تلاميذ» في العد\n"
            "ضع العنصر 1 من العد في صف_العد\n"
            "اطبع العدد من صف_العد\n"
            "حاول\n"
            "ضع نفّذ من القاعدة عند ق و «INSERT INTO غير_موجود "
            "VALUES (1)» في مهمل\n"
            "وإذا وقع خطأ\n"
            "اطبع «خطأ قاعدة ملتقط»\n"
            "نهاية المحاولة\n"
            "ضع أغلق من القاعدة عند ق في مهمل\n"
            "حاول\n"
            "ضع استعلم من القاعدة عند ق و «SELECT 1» في مهمل\n"
            "وإذا وقع خطأ\n"
            "اطبع «مغلقة»\n"
            "نهاية المحاولة\n"
        )
        expected = ("1\n1\nيوسف 15 12.5 لاشيء\n"
                    "سارة; DROP TABLE تلاميذ 16 14.0 ممتازة\n"
                    "1\n1\n1\nخطأ قاعدة ملتقط\nمغلقة\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "قاعدة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_decorators_all_layers(self):
        # مزخرفة بـاسم قبل دالة وأسلوب، وتكديس مزخرفتين،
        # ومكتبة مزخرفات القياسية (تسجيل)
        src = (
            "استورد ملف «مزخرفات»\n"
            "دالة تتبع تأخذ الأصلية\n"
            "دالة مغلفة تأخذ س\n"
            "اطبع «قبل»\n"
            "ضع الأصلية عند س في النتيجة\n"
            "اطبع «بعد»\n"
            "أرجع النتيجة\n"
            "نهاية الدالة\n"
            "أرجع مغلفة\n"
            "نهاية الدالة\n"
            "مزخرفة بـتتبع\n"
            "مزخرفة بـتسجيل\n"
            "دالة ضعف تأخذ س\n"
            "أرجع س مضروب في 2\n"
            "نهاية الدالة\n"
            "اطبع ضعف عند 21\n"
            "دالة تتبع_أسلوب تأخذ الأصلية\n"
            "دالة مغلفة تأخذ نفسه ثم س\n"
            "اطبع «أسلوب قبل»\n"
            "ضع الأصلية عند نفسه و س في النتيجة\n"
            "أرجع النتيجة\n"
            "نهاية الدالة\n"
            "أرجع مغلفة\n"
            "نهاية الدالة\n"
            "صنف عداد\n"
            "عنده القيمة\n"
            "مزخرفة بـتتبع_أسلوب\n"
            "دالة زد_قيمة تأخذ س\n"
            "أرجع القيمة من نفسه زائد س\n"
            "نهاية الدالة\n"
            "نهاية الصنف\n"
            "ضع عداد جديد القيمة 10 في العداد\n"
            "اطبع زد_قيمة من العداد عند 5\n"
        )
        expected = ("قبل\nبدء النداء\nنهاية النداء\nبعد\n42\n"
                    "أسلوب قبل\n15\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مزخرفة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)
        # مزخرفة بلا دالة بعدها تُرفض في المترجم الذاتي
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مكسورة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write("مزخرفة بـتسجيل\nاطبع 1\n")
            env = dict(os.environ, RUMH_CACHE=os.path.join(tmp, "cache"))
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", prog, "-o", os.path.join(tmp, "x"),
                 "--selfhost"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=tmp,
                timeout=300)
            self.assertNotEqual(build.returncode, 0)
            self.assertIn("مزخرفة", build.stdout + build.stderr)

    def test_http_headers_and_full_all_layers(self):
        # رؤوس طلب (Authorization/Cookie/X-*) ورد كامل
        # (الحالة/النص/الرؤوس مع Set-Cookie) ضد خادم محلي،
        # وحقن رأس بسطر جديد مرفوض
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                body = ("auth=" + self.headers.get("Authorization", "-")
                        + " cookie=" + self.headers.get("Cookie", "-")
                        + " x=" + self.headers.get("X-Rumh", "-")
                        ).encode("utf-8")
                self.send_response(200)
                self.send_header("Set-Cookie", "session=abc123; Path=/")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                data = self.rfile.read(n).decode("utf-8")
                body = ("post:" + data + ":auth="
                        + self.headers.get("Authorization", "-")
                        ).encode("utf-8")
                self.send_response(201)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever,
                                  daemon=True)
        thread.start()
        try:
            src = (
                "استعمل مكتبة الشبكة\n"
                "ضع قائمة فيها «Authorization: Bearer token123» ثم "
                "«Cookie: session=xyz» ثم «X-Rumh: 1.4» في الرؤوس\n"
                f"اطبع اجلب_برؤوس من الشبكة عند "
                f"«http://127.0.0.1:{port}/» و الرؤوس\n"
                f"ضع اجلب_كامل من الشبكة عند "
                f"«http://127.0.0.1:{port}/» و الرؤوس في الرد\n"
                "اطبع الحالة من الرد\n"
                "لكل رأس في الرؤوس من الرد\n"
                "إذا رأس يحتوي «Set-Cookie» إذن\n"
                "اطبع رأس\n"
                "نهاية الشرط\n"
                "نهاية التكرار\n"
                f"اطبع أرسل_برؤوس من الشبكة عند "
                f"«http://127.0.0.1:{port}/echo» و «مرحبا» و الرؤوس\n"
                f"ضع أرسل_كامل من الشبكة عند "
                f"«http://127.0.0.1:{port}/echo» و «سلام» و الرؤوس "
                "في رد_الإرسال\n"
                "اطبع الحالة من رد_الإرسال ثم النص من رد_الإرسال\n"
                "حاول\n"
                f"اطبع اجلب_برؤوس من الشبكة عند "
                f"«http://127.0.0.1:{port}/» و قائمة فيها "
                "«X-Bad: a\\nInjected: b»\n"
                "وإذا وقع خطأ\n"
                "اطبع «حقن مرفوض»\n"
                "نهاية المحاولة\n"
            )
            expected = ("auth=Bearer token123 cookie=session=xyz "
                        "x=1.4\n200\nSet-Cookie: session=abc123; "
                        "Path=/\npost:مرحبا:auth=Bearer token123\n"
                        "201 post:سلام:auth=Bearer token123\n"
                        "حقن مرفوض\n")
            with tempfile.TemporaryDirectory() as tmp:
                prog = os.path.join(tmp, "رؤوس.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                self._run_all_layers(tmp, prog, expected)
        finally:
            server.shutdown()
            server.server_close()


    def test_style_2_6_all_layers_mock_telegram(self):
        # أسلوب 2.6.0: اجعل/استخرج/أنشئ بطاقة/نص يتكون/وجد حقل/تلغرام وهمي
        import http.server
        import json
        import threading
        received = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass
            def _json(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def do_GET(self):
                if self.path.startswith("/getUpdates"):
                    received.append(("GET", self.path, ""))
                    self._json({"ok": True, "result": [
                        {"update_id": 7, "message": {
                            "text": "سلام",
                            "chat": {"id": 99}}}]})
                else:
                    received.append(("GET", self.path, ""))
                    self._json({"ok": True, "result": []})
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n).decode()
                received.append(("POST", self.path, body))
                self._json({"ok": True})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        src = ("إلى الكمبيوتر.\n"
               "استورد ملف «تلغرام».\n"
               "اجعل الاسم «يوسف».\n"
               "أنشئ بطاقة باسم التلميذ.\n"
               "الاسم بقيمة الاسم.\n"
               "العمر بقيمة 15.\n"
               "نهاية البطاقة.\n"
               "استخرج الاسم من التلميذ باسم اسم_التلميذ.\n"
               "اطبع نص يتكون من اسم_التلميذ ثم « » ثم عمر التلميذ.\n"
               "اجعل القاعدة «" + base + "».\n"
               "اطلب من تلغرام التحديثات الجديدة.\n"
               "بداية الطلب من القاعدة.\n"
               "مهلة الانتظار 5.\n"
               "بداية الإزاحة من 7.\n"
               "احفظ النتيجة في الرد.\n"
               "نهاية الطلب.\n"
               "استخرج النتيجة من الرد.\n"
               "لكل تحديث في النتيجة.\n"
               "إذا وجد حقل الرسالة في التحديث إذن.\n"
               "استخرج الرسالة من التحديث.\n"
               "استخرج النص من الرسالة.\n"
               "استخرج المحادثة من الرسالة.\n"
               "استخرج الرقم من المحادثة باسم رقم_المحادثة.\n"
               "اطبع النص ثم رقم_المحادثة.\n"
               "اجعل الرد_النصي استدعِ استخراج رد تلغرام النص.\n"
               "أرسل الرد_النصي إلى رقم_المحادثة عبر تلغرام من القاعدة.\n"
               "نهاية الشرط.\n"
               "نهاية التكرار.\n"
               "وشكراً.\n")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                prog = os.path.join(tmp, "أسلوب.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                self._run_all_layers(
                    tmp, prog, "يوسف 15\nسلام 99\n")
            posts = [b for m, pth, b in received if m == "POST"]
            self.assertTrue(posts and all(
                json.loads(b) == {"chat_id": 99, "text": "قلت: سلام"}
                for b in posts), received)
            gets = [pth for m, pth, b in received if m == "GET"]
            self.assertTrue(all(
                g.startswith("/getUpdates?timeout=5&offset=7")
                for g in gets), received)
        finally:
            server.shutdown()


    def test_template_synonyms_2_8_all_layers(self):
        # 2.8.0: قالب {الاسم} ونفس البرنامج بثلاث صياغات عربية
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
        with tempfile.TemporaryDirectory() as tmp:
            for i, src in enumerate(ways):
                prog = os.path.join(tmp, f"صياغة{i}.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                self._run_all_layers(
                    tmp, prog, "مرحبا يوسف\n1\n2\n3\n")

    def test_farigh_variable_name_all_layers(self):
        # «فارغ» اسم متغير صالح: كان يصطدم بمفتاح البطاقة الفارغة
        # الوهمي في فهرس أنماط المترجم الذاتي فينهار بخطأ داخلي
        src = ("أضف متغير باسم فارغ.\n"
               "أضف متغير باسم المجموع.\n"
               "فارغ هي 7.\n"
               "المجموع هي فارغ زائد 3.\n"
               "اطبع «المجموع هو {المجموع} وفارغ هو {فارغ}».\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "فارغ.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, "المجموع هو 10 وفارغ هو 7\n")

    def test_negation_fronted_2_9_all_layers(self):
        # 2.9.0: نفي لم/لن/لا/ما، تقديم المفعول، اسم فاعل بعد
        # ضمير، لام ملتصقة — نفس البرنامج بثلاث صياغات
        expected = ("يوسف\nسارة\nصغير\nلا رسالة\nيوسف\n"
                    "[1, 2, 3]\n15\n[1, 2, 3, 5, 6]\n")
        ways = [
            "إلى الكمبيوتر.\nاجعل الاسم «يوسف».\nاجعل العمر 15.\n"
            "ضع بطاقة فيها الاسم «سارة» في التلميذ.\n"
            "ضع بطاقة فارغة في التحديث.\n"
            "اطبع الاسم.\nاطبع اسم التلميذ.\n"
            "إذا ليس العمر أكبر من 18 فاطبع «صغير».\n"
            "إذا ليس وجد حقل الرسالة في التحديث فاطبع «لا رسالة».\n"
            "اطبع الاسم.\n"
            "ضع قائمة فيها 3 ثم 1 ثم 2 في الأرقام.\nرتب الأرقام.\n"
            "اطبع الأرقام.\nاجعل العداد 10.\nزد العداد بمقدار 5.\n"
            "اطبع العداد.\nأضف 5 إلى الأرقام.\nأضف 6 إلى الأرقام.\n"
            "اطبع الأرقام.\nوشكراً.\n",
            "إلى الكمبيوتر.\nاجعل الاسم «يوسف».\nاجعل العمر 15.\n"
            "ضع بطاقة فيها الاسم «سارة» في التلميذ.\n"
            "ضع بطاقة فارغة في التحديث.\n"
            "الاسم اطبع.\nاسم التلميذ اطبع.\n"
            "إذا لم يكن العمر أكبر من 18 فاطبع «صغير».\n"
            "إذا لا يوجد حقل الرسالة في التحديث فاطبع «لا رسالة».\n"
            "لا تطبع «محظور».\nهو طابع الاسم.\n"
            "ضع قائمة فيها 3 ثم 1 ثم 2 في الأرقام.\nالأرقام رتب.\n"
            "الأرقام اطبع.\nاجعل العداد 10.\nالعداد زد بمقدار 5.\n"
            "العداد اطبع.\n5 أضف إلى الأرقام.\n6 أضف للأرقام.\n"
            "الأرقام اطبع.\nوشكراً.\n",
            "إلى الكمبيوتر.\nجعل الاسم «يوسف».\nجعل العمر 15.\n"
            "وضع بطاقة فيها الاسم «سارة» في التلميذ.\n"
            "وضع بطاقة فارغة في التحديث.\n"
            "طباعة الاسم.\nاسم التلميذ طباعة.\n"
            "إن لن يكون العمر أكبر من 18 فطباعة «صغير».\n"
            "إن ما وجد حقل الرسالة في التحديث فطباعة «لا رسالة».\n"
            "لم يطبع «محظور».\nما طبع «محظور».\nأنا طابع الاسم.\n"
            "وضع قائمة فيها 3 ثم 1 ثم 2 في الأرقام.\nالأرقام رتب.\n"
            "الأرقام طباعة.\nجعل العداد 10.\nالعداد زد بمقدار 5.\n"
            "العداد طباعة.\n5 أضف للأرقام.\n6 أضف إلى الأرقام.\n"
            "الأرقام طباعة.\nوشكراً.\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for i, src in enumerate(ways):
                prog = os.path.join(tmp, f"نفي{i}.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                self._run_all_layers(tmp, prog, expected)

    def test_simplest_sentence_2_9_all_layers(self):
        # أبسط صورة: جملة عربية طبيعية بلا حذف كلمات مفتاحية
        expected = "يوسف 15\nكبير\nصغير\n1\nسلام\nسلام\nسلام\nنهاية مستنتجة\n"
        ways = [
            "إلى الكمبيوتر.\nاجعل الاسم «يوسف».\nاجعل العمر 15.\n"
            "اطبع الاسم ثم العمر.\n"
            "إذا العمر أكبر من 10 فاطبع «كبير».\n"
            "إذا العمر أصغر من 18 فاطبع «صغير».\n"
            "اجعل العداد 0.\nزد العداد بمقدار 1.\nاطبع العداد.\n"
            "كرر 3 مرات.\nاطبع «سلام».\nنهاية التكرار.\n"
            "إذا العمر أكبر من 10 إذن.\nاطبع «نهاية مستنتجة».\n"
            "نهاية الشرط.\nوشكراً.\n",
            "الاسم هو «يوسف».\nالعمر هو 15.\n"
            "اطبع الاسم والعمر.\n"
            "هل العمر أكبر من 10 فاطبع «كبير».\n"
            "إن كان العمر أصغر من 18 فاطبع «صغير».\n"
            "العداد هو 0.\nزد العداد 1.\nاطبع العداد.\n"
            "كرر ثلاث مرات.\nاطبع «سلام».\nنهاية التكرار.\n"
            "إذا العمر أكبر من 10 إذن.\nاطبع «نهاية مستنتجة».\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for i, src in enumerate(ways):
                prog = os.path.join(tmp, f"أبسط{i}.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                self._run_all_layers(tmp, prog, expected)

    def test_intent_sentences_2_9_all_layers(self):
        # اختبار رؤية المالك: إنشاء عربي يأمر الكمبيوتر
        expected = "36\nمرحباً يوسف\n1\n2\n3\n4\n5\nسلام\n"
        ways = [
            "إلى الكمبيوتر.\n"
            "النقط هي قائمة فيها 10 ثم 12 ثم 14.\n"
            "أريد أن تحسب لي مجموع النقط.\n"
            "ضع بطاقة فيها الاسم «يوسف» في التلميذ.\n"
            "أريد أن ترحب بالتلميذ.\n"
            "أريد أن تعد لي من 1 إلى 5.\n"
            "أريد أن تراجع الدرس معي.\n"
            "اطبع «سلام» من فضلك.\nوشكراً.\n",
            "اجعل النقط قائمة فيها 10 ثم 12 ثم 14.\n"
            "اطبع مجموع النقط.\n"
            "اجعل التلميذ بطاقة فيها الاسم «يوسف».\n"
            "اطبع «مرحباً » زائد اسم التلميذ.\n"
            "لكل رقم من 1 إلى 5.\nاطبع رقم.\nنهاية التكرار.\n"
            "اطبع «سلام».\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for i, src in enumerate(ways):
                prog = os.path.join(tmp, f"قصد{i}.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                self._run_all_layers(tmp, prog, expected)

    def test_owner_model_2_10_all_layers(self):
        # برنامج المالك حرفياً هو النموذج
        src = ("أضف متغير باسم المجموع.\n"
               "أضف متغير باسم النقط.\n"
               "النقط هي: 12-14-28-60.\n"
               "أريد أن تحسب لي مجموع النقط، وتحفظه في المجموع.\n"
               "ثم اطبع «المجموع هو {المجموع}».\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "نموذج.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, "المجموع هو 114\n")

    def test_grammar_2_10_all_layers(self):
        src = ("يا صديقي، الاسم هو «يوسف».\n"
               "كان العمر 15.\nأصبح العمر 16.\n"
               "إنّ المدينة «الرباط».\n"
               "هذه النقط هي: 1، 2، 3، 4.\n"
               "قم بطباعة الاسم.\n"
               "لو العمر أكبر من 10 فاطبع «كبير».\n"
               "لولا العمر أصغر من 10 فاطبع «ليس صغيراً».\n"
               "اطبع النقط إلا 2.\n"
               "اطبع الاسم اليوم.\n"
               "اطبع المدينة لأجل التعلم.\n"
               "ما أجمل الاسم!\n"
               "لكن اطبع العمر.\n")
        expected = ("يوسف\nكبير\nليس صغيراً\n[1, 3, 4]\n"
                    "يوسف\nالرباط\nيوسف\n16\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "قواعد.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_libraries_2_10_all_layers(self):
        src = ("استورد ملف «نقود».\nاستورد ملف «تعليم».\n"
               "استورد ملف «عربية».\n"
               "النقط هي: 12-14-28-16.\n"
               "المعدل هو استدعاء حساب معدل النقط عند النقط.\n"
               "اطبع المعدل.\n"
               "اطبع استدعاء تقدير المعدل عند المعدل.\n"
               "اطبع استدعاء حساب الخصم من السعر بنسبة عند 200 و 25.\n"
               "اطبع استدعاء تنسيق المبلغ بالعملة عند 150 و «درهم».\n"
               "اطبع استدعاء إزالة التشكيل من النص عند «مَرْحَباً».\n"
               "اطبع استدعاء عدّ كلمات الجملة عند «العربية لغة جميلة».\n")
        expected = "17.5\nممتاز\n150.0\n150 درهم\nمرحبا\n3\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مكتبات.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected,
                                 env_extra={"RUMH_STDLIB": os.path.join(
                                     HERE, "stdlib")})

    def test_grammar_qassam_2_11_all_layers(self):
        # 2.11.0: ما دام/بين/نصف/ضعف/ربع/أول/آخر/عدد عناصر،
        # وقسّم عددين قسمة لا تقسيم نصي صامت (ملاحظة Instinct)
        src = ("أضف متغير باسم العداد.\nالعداد هو 0.\n"
               "ما دام العداد أصغر من 3 إذن.\n"
               "زد العداد بمقدار 1.\nنهاية التكرار.\n"
               "اطبع العداد.\nاجعل العمر 15.\n"
               "إذا العمر بين 10 و20 فاطبع «في العمر المناسب».\n"
               "إذا العمر بين 20 و 30 فاطبع «لا يظهر».\n"
               "اطبع نصف العمر.\nاطبع ضعف العمر.\n"
               "اطبع ربع 100.\nالنقط هي: 12-14-28-60.\n"
               "اطبع أول النقط.\nاطبع آخر النقط.\n"
               "اطبع عدد عناصر النقط.\n"
               "اطبع قسّم 999 على 3.\n"
               "اطبع قسّم «أ-ب-ج» على «-».\n"
               "حاول.\nاطبع قسّم «أ» على 3.\n"
               "وإذا وقع خطأ.\nاطبع «خطأ واضح».\n"
               "نهاية المحاولة.\n")
        expected = ("3\nفي العمر المناسب\n7.5\n30\n25.0\n"
                    "12\n60\n4\n333.0\n['أ', 'ب', 'ج']\n"
                    "خطأ واضح\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "قواعد211.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_libraries_2_11_all_layers(self):
        # مكتبات 2.11.0 برُمح: تقويم/تنقية/ألعاب/وسائط/ألوان/
        # وحدات + توسعة أمان/ملفات/تعليم، نفس الناتج كل الطبقات
        src = 'استورد ملف «تقويم».\nاستورد ملف «تنقية».\nاستورد ملف «ألعاب».\nاستورد ملف «وسائط».\nاستورد ملف «ألوان».\nاستورد ملف «وحدات».\nاستورد ملف «أمان».\nاستورد ملف «ملفات».\nاستورد ملف «تعليم».\nاطبع استدعِ فحص السنة الكبيسة عند 2028.\nاطبع استدعِ اسم الشهر العربي عند 12.\nاطبع استدعِ عدد أيام الشهر عند 2 و 2028.\nاطبع استدعِ تنسيق التاريخ بالعربية عند «2026-12-19».\nاطبع استدعِ حساب العمر من تاريخين عند «2010-06-15» و «2026-12-20».\nاطبع استدعِ إزالة المسافات الزائدة عند «  مرحبا   بالعالم  ».\nاطبع استدعِ إزالة علامات الترقيم عند «مرحبا، بالعالم!».\nاطبع استدعِ عدّ جمل النص عند «سلام. كيف حالك؟ بخير!».\nاطبع استدعِ أول كلمة في النص عند «العربية لغة جميلة».\nاطبع استدعِ آخر كلمة في النص عند «العربية لغة جميلة».\nاطبع استدعِ عكس كلمات الجملة عند «العربية لغة جميلة».\nاطبع استدعِ استخراج الأرقام من النص عند «عندي 3 كتب و12 قلماً».\nاطبع استدعِ مقارنة التخمين بالسر عند 5 و 9.\nاجعل اللوحة قائمة فيها «س» ثم «س» ثم «س» ثم «» ثم «ص» ثم «» ثم «ص» ثم «» ثم «».\nاطبع استدعِ فحص فوز اللوحة عند اللوحة و «س».\nاطبع استدعِ عدّ الخانات الفارغة عند اللوحة.\nاطبع استدعِ عرض مدة الوقت عند 125.\nاطبع استدعِ تحويل المدة إلى ثواني عند «2:05».\nاطبع استدعِ عرض حجم الملف عند 2048.\nاطبع استدعِ إيجاد ارتفاع الصورة عند 1920 و 1080 و 640.\nاجعل اللون استدعِ مكونات اللون السداسي عند «#b91c1c».\nاطبع الأحمر من اللون ثم الأخضر من اللون ثم الأزرق من اللون.\nاطبع استدعِ فحص اللون الفاتح عند «#ffffff».\nاجعل المخلوط استدعِ خلط لونين عند «#000000» و «#ffffff».\nاطبع الأحمر من المخلوط.\nاطبع استدعِ تحويل مسافة الكيلومتر إلى متر عند 3.\nاطبع استدعِ تحويل حرارة المحلول إلى فهرنهايت عند 100.\nاطبع استدعِ فحص قوة كلمة السر عند «Abc12345!xyz».\nاطبع استدعِ إخفاء البريد عند «youssef@example.com».\nاطبع استدعِ إخفاء الرقم عند «0612345678».\nاطبع استدعِ امتداد الملف من المسار عند «دروس/سلام.rumh».\nاطبع استدعِ اسم الملف من المسار عند «دروس/سلام.rumh».\nاطبع استدعِ مجلد الملف من المسار عند «دروس/سلام.rumh».\nاطبع استدعِ عدّ أسطر النص عند «أول\\nثانٍ\\nثالث».\nاطبع استدعِ فحص الملف النصي عند «سلام.rumh».\nالنقط هي: 12-8-16-10.\nاطبع استدعِ أعلى نقطة عند النقط.\nاطبع استدعِ أدنى نقطة عند النقط.\nاطبع استدعِ عدّ الناجحين عند النقط.\nاطبع استدعِ حساب نسبة النجاح عند النقط.\nاطبع استدعِ فرز تنازلي عند النقط.\nاطبع استدعِ ملاحظة عن المعدل عند 17.\n'
        expected = "صحيح\nديسمبر\n29\n19 ديسمبر 2026\n16\nمرحبا بالعالم\nمرحبا بالعالم\n3\nالعربية\nجميلة\nجميلة لغة العربية\n['3', '12']\nالسر أكبر\nصحيح\n4\n2:05\n125\n2 كيلوبايت\n360\n185 28 28\nصحيح\n128\n3000\n212.0\nقوية\ny***@example.com\n****5678\nrumh\nسلام.rumh\nدروس\n3\nصحيح\n16\n8\n3\n75.0\n[16, 12, 10, 8]\nعمل ممتاز، واصل\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مكتبات211.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})

    def test_instinct_fixes_2_11_all_layers(self):
        # فحص Instinct لنسخة 2.10.0: sha256، أخطئ، حالات
        # نقود/تقويم الحدية خطأ واضح لا نتيجة صامتة خاطئة
        src = ("استعمل مكتبة التشفير.\n"
               "اطبع sha256 من التشفير عند «abc».\n"
               "استورد ملف «نقود».\nاستورد ملف «تقويم».\n"
               "حاول.\n"
               "اطبع استدعِ حساب الخصم من السعر بنسبة عند 200 و 150.\n"
               "وإذا وقع خطأ.\nاطبع «خصم مرفوض».\nنهاية المحاولة.\n"
               "حاول.\n"
               "اطبع استدعِ تنسيق التاريخ بالعربية عند «2026-13-40».\n"
               "وإذا وقع خطأ.\nاطبع «تاريخ مرفوض».\nنهاية المحاولة.\n"
               "حاول.\nأخطئ عند «خطأ مقصود».\n"
               "وإذا وقع خطأ.\nاطبع «أخطئ يعمل».\nنهاية المحاولة.\n")
        expected = ("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\n"
                    "خصم مرفوض\nتاريخ مرفوض\nأخطئ يعمل\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "فحص.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})
            # rumh check: اطبعه استعمال حقيقي، لا تحذير كاذب
            chk = os.path.join(tmp, "ضمير.rumh")
            with open(chk, "w", encoding="utf-8") as fh:
                fh.write("اجعل الاسم «يوسف».\nاطبعه.\n")
            run = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "check", chk],
                capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                env=dict(os.environ,
                         RUMH_CACHE=os.path.join(tmp, "cache2")),
                cwd=tmp, timeout=300)
            self.assertEqual(run.returncode, 0,
                             run.stdout + run.stderr)
            self.assertNotIn("غير مستعمل", run.stdout)

    def test_grammar_libraries_2_12_all_layers(self):
        # 2.12.0: عندما/صفات/ثلث/مربع/مكعب/حروف + صحة/فاتورة/خرائط
        src = ("استورد ملف «صحة».\nاستورد ملف «فاتورة».\n"
               "استورد ملف «خرائط».\n"
               "أضف متغير باسم العدد.\nالعدد هو 12.\n"
               "عندما العدد زوجي فاطبع «زوجي».\n"
               "إذا العدد موجب فاطبع «موجب».\n"
               "إذا العدد فردي فاطبع «لا يظهر».\n"
               "اطبع ثلث العدد.\nاطبع مربع العدد.\n"
               "اطبع مكعب 2.\nالاسم هو «يوسف».\n"
               "اطبع عدد حروف الاسم.\n"
               "اطبع أول حرف من الاسم.\n"
               "اطبع آخر حرف من الاسم.\n"
               "أضف قائمة باسم الأسماء.\n"
               "إذا الأسماء فارغة فاطبع «فارغة».\n"
               "بالإضافة إلى ذلك، اطبع «تم».\n"
               "اطبع استدعِ تصنيف مؤشر كتلة الجسم عند 23.\n"
               "اطبع استدعِ حساب مجموع الفاتورة الكلي عند 100 و 15 و 10.\n"
               "اطبع استدعِ حساب المسافة بين نقطتين عند 0 و 0 و 3 و 4.\n"
               "اطبع استدعِ تحديد الاتجاه التقريبي بين نقطتين عند 0 و 0 و 3 و 4.\n")
        expected = ("زوجي\nموجب\n4.0\n144\n8\n4\nي\nف\n"
                    "فارغة\nتم\nوزن طبيعي\n103.5\n5.0\n"
                    "شمال شرقي\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "قواعد212.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})

    def test_template_idafa_geometry_2_12_1_all_layers(self):
        # 2.12.1: قالب {عمر التلميذ} + كسور خمس/عشر + هندسة
        src = ("استورد ملف «هندسة».\nاستورد ملف «تقويم».\n"
               "استورد ملف «نقود».\nاستورد ملف «جدول».\n"
               "أنشئ بطاقة باسم التلميذ.\n"
               "الاسم بقيمة «يوسف».\nالعمر بقيمة 15.\n"
               "نهاية البطاقة.\n"
               "اطبع «{اسم التلميذ} عمره {عمر التلميذ} سنة».\n"
               "اطبع خمس 20.\nاطبع عشر 50.\n"
               "اطبع استدعِ حساب مساحة المستطيل عند 5 و 3.\n"
               "اطبع استدعِ حساب محيط المستطيل عند 5 و 3.\n"
               "اطبع استدعِ حساب حجم المكعب عند 3.\n"
               "اطبع استدعِ إضافة أشهر إلى التاريخ عند «2026-01-31» و 1.\n"
               "اطبع استدعِ تقريب المبلغ إلى منزلتين عند 2.675.\n"
               "اطبع استدعِ تقسيم المبلغ إلى حصص عند 10 و 3.\n"
               "اطبع استدعِ تحويل النص إلى عدد عند «1,250.75».\n")
        expected = ("يوسف عمره 15 سنة\n4.0\n5.0\n15\n16\n27\n"
                    "2026-02-28\n2.68\n[3.34, 3.33, 3.33]\n1250.75\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "قالب2121.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})

    def test_gaps_2_14_all_layers(self):
        # 2.14.0: اسم عبارة في القالب، تصريح بقيمة، إسناد حقل
        # بالصورة الطبيعية داخل صنف وخارجه — في الطبقات الأربع
        src = ("إلى الكمبيوتر.\n"
               "أضف متغير باسم العدد الأول بقيمة 12.\n"
               "أضف متغير باسم العمر القادم.\n"
               "العمر القادم هو العدد الأول زائد 4.\n"
               "اطبع «العمر القادم هو {العمر القادم}».\n"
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
        expected = "العمر القادم هو 16\n15\nالنقط الآن 20\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "فجوات214.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(tmp, prog, expected)

    def test_template_expression_error_2_14(self):
        # 2.14.0: قالب فيه تعبير خطأ عربي واضح في المفسر
        # والمترجم الذاتي، لا طباعة حرفية بلا خطأ
        src = ("إلى الكمبيوتر.\nاجعل العمر 15.\n"
               "اطبع «العمر القادم {العمر زائد 1}».\nوشكراً.\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "قالب214.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            run = subprocess.run(
                [sys.executable,
                 os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"), prog],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", cwd=tmp, timeout=120)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("لا يحسب تعبيراً", run.stdout + run.stderr)
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", prog, "-o", os.path.join(tmp, "prog"),
                 "--selfhost"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", cwd=tmp, timeout=300)
            self.assertNotEqual(build.returncode, 0)
            self.assertIn("لا يحسب تعبيراً",
                          build.stdout + build.stderr)

    def test_physics_kitchen_element_2_12_2_all_layers(self):
        # 2.12.2: فيزياء + مطبخ + أول/آخر عنصر من القائمة
        src = ("استورد ملف «فيزياء».\nاستورد ملف «مطبخ».\n"
               "اطبع استدعِ حساب السرعة عند 100 و 20.\n"
               "اطبع استدعِ حساب الطاقة الحركية عند 2 و 3.\n"
               "اطبع استدعِ تحويل السرعة إلى كيلومتر في الساعة عند 10.\n"
               "اطبع استدعِ تحويل الأكواب إلى ملليلترات عند 2.\n"
               "اطبع استدعِ حساب مقدار الوصفة عند 200 و 6 و 4.\n"
               "اطبع استدعِ تحويل حرارة الفرن إلى فهرنهايت عند 180.\n"
               "النقط هي: 12-14-28-60.\n"
               "اطبع أول عنصر من النقط.\n"
               "اطبع آخر عنصر من النقط.\n")
        expected = "5.0\n9.0\n36.0\n480\n300.0\n356.0\n12\n60\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "فيزياء2122.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})

    def test_travel_sport_element_2_12_3_all_layers(self):
        # 2.12.4: سفر + رياضة + أكبر/أصغر عنصر من القائمة
        src = ("استورد ملف «سفر».\nاستورد ملف «رياضة».\n"
               "اطبع استدعِ حساب كلفة الرحلة عند 300 و 3.\n"
               "اطبع استدعِ حساب كلفة الوقود عند 200 و 6 و 15.\n"
               "اطبع استدعِ حساب وقت الوصول عند 240 و 80.\n"
               "اطبع استدعِ حساب نقاط الفوز عند 3 و 1.\n"
               "اطبع استدعِ حساب فارق الأهداف عند 12 و 5.\n"
               "اطبع استدعِ تصنيف نتيجة المباراة عند 2 و 1.\n"
               "النقط هي: 12-14-28-60.\n"
               "اطبع أكبر عنصر من النقط.\n"
               "اطبع أصغر عنصر من النقط.\n")
        expected = "900\n180.0\n3.0\n10\n7\nفوز\n60\n12\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "سفر2123.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})

    def test_economy_weather_grammar_2_12_4_all_layers(self):
        # 2.12.4: اقتصاد + طقس + على الأقل/على الأكثر + صفر
        src = ("استورد ملف «اقتصاد».\nاستورد ملف «طقس».\n"
               "اطبع استدعِ حساب الربح عند 120 و 100.\n"
               "اطبع استدعِ حساب نسبة الربح عند 120 و 100.\n"
               "اطبع استدعِ حساب الفائدة البسيطة عند 1000 و 5 و 2.\n"
               "اطبع استدعِ تصنيف حرارة اليوم عند 20.\n"
               "اطبع استدعِ تصنيف سرعة الرياح عند 50.\n"
               "أضف متغير باسم العمر.\nاجعل العمر 18.\n"
               "إذا العمر على الأقل 18 فاطبع «راشد».\n"
               "إذا العمر على الأكثر 60 فاطبع «في السن».\n"
               "أضف متغير باسم العدد.\nاجعل العدد 0.\n"
               "إذا العدد صفر فاطبع «صفر تماماً».\n")
        expected = "20\n20.0\n100.0\nمعتدل\nقوية\nراشد\nفي السن\nصفر تماماً\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "اقتصاد2124.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})

    def test_garden_environment_grammar_2_12_5_all_layers(self):
        # 2.12.5: زراعة + بيئة + ممتلئة + يقبل القسمة على
        src = ("استورد ملف «زراعة».\nاستورد ملف «بيئة».\n"
               "اطبع استدعِ حساب مساحة الحقل عند 10 و 5.\n"
               "اطبع استدعِ حساب عدد البذور عند 50 و 4.\n"
               "اطبع استدعِ حساب ماء الري عند 50 و 2.\n"
               "اطبع استدعِ تصنيف رطوبة التربة عند 50.\n"
               "اطبع استدعِ حساب توفير الماء عند 100 و 75.\n"
               "اطبع استدعِ حساب نسبة التوفير عند 100 و 75.\n"
               "اطبع استدعِ تصنيف جودة الهواء عند 40.\n"
               "اطبع استدعِ حساب بصمة الرحلة عند 100 و 200.\n"
               "النقط هي: 12-14-28-60.\n"
               "إذا النقط ممتلئة فاطبع «فيها نقط».\n"
               "أضف متغير باسم العدد.\nاجعل العدد 12.\n"
               "إذا العدد يقبل القسمة على 3 فاطبع «يقبل».\n"
               "استورد ملف «جدول».\n"
               "اطبع استدعِ تحويل النص إلى عدد عند «1,25».\n"
               "اطبع استدعِ تحويل النص إلى عدد عند «1,250.75».\n"
               "اطبع استدعِ تحويل النص إلى عدد عند «١٢٣».\n"
               "حاول.\n"
               "اطبع استدعِ تحويل النص إلى عدد عند «abc».\n"
               "وإذا وقع خطأ.\n"
               "اطبع «خطأ واضح».\n"
               "نهاية المحاولة.\n")
        expected = "50\n200\n100\nمناسبة\n25\n25.0\nجيدة\n20.0\nفيها نقط\nيقبل\n1.25\n1250.75\n123\nخطأ واضح\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "حديقة2125.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(
                    HERE, "stdlib")})

    def test_colors_chemistry_astronomy_2_12_6_all_layers(self):
        # 2.12.6: طباعة ملونة + كيمياء + فلك + ثاني عنصر
        src = ("استورد ملف «كيمياء».\nاستورد ملف «فلك».\n"
               "اطبع استدعِ حساب عدد المولات عند 36 و 18.\n"
               "اطبع استدعِ تصنيف حموضة المحلول عند 7.\n"
               "اطبع استدعِ تصنيف شكل القمر عند 15.\n"
               "النقط هي: 12-14-28-60.\n"
               "اطبع ثاني عنصر من النقط.\n"
               "اطبع ١٢٣.\n"
               "اطبع «أحمر» بالأحمر.\n"
               "اجعل لون النص أخضر.\n"
               "اطبع «أخضر».\n"
               "اجعل لون النص عادي.\n"
               "اطبع «عادي».\n")
        expected = ("2.0\nمتعادل\nبدر\n14\n123\n"
                    "\033[31mأحمر\033[0m\n"
                    "\033[32mأخضر\033[0m\nعادي\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ألوان2126.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib"),
                           "RUMH_COLOR": "1"})

    def test_music_geography_2_12_7_all_layers(self):
        src = ("استورد ملف «موسيقى».\nاستورد ملف «جغرافيا».\n"
               "اطبع استدعِ حساب زمن النغمة عند 120.\n"
               "اطبع استدعِ تصنيف سرعة الإيقاع عند 90.\n"
               "اطبع استدعِ تصنيف جهة الرياح عند 90.\n"
               "النقط هي: 10-20-30.\n"
               "اطبع مجموع عناصر النقط.\n"
               "اطبع متوسط عناصر النقط.\n"
               "اطبع متوسط النقط.\n")
        expected = "0.5\nمتوسط\nشرق\n60\n20.0\n20.0\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "موسيقى2127.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_food_population_2_12_8_all_layers(self):
        src = ("استورد ملف «غذاء».\nاستورد ملف «سكان».\n"
               "اطبع استدعِ حساب سعرات البروتين عند 20.\n"
               "اطبع استدعِ تصنيف نسبة السكر عند 30.\n"
               "اطبع استدعِ حساب نسبة السكان عند 250 و 1000.\n"
               "اطبع استدعِ تصنيف حجم المدينة عند 50000.\n"
               "النقط هي: 10-30-20.\n"
               "اطبع مدى عناصر النقط.\n")
        expected = "80\nمتوسط\n25.0\nبلدة\n20\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "غذاء2128.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge_2_13_all_layers(self):
        src = ("استورد ملف «مخزون».\nاستورد ملف «حجز».\n"
               "استورد ملف «كتب».\nاستورد ملف «صيدلية».\n"
               "استورد ملف «نقل».\nاستورد ملف «عقار».\n"
               "استورد ملف «بنك».\nاستورد ملف «تأمين».\n"
               "اطبع استدعِ حساب قيمة المخزون عند 20 و 15.\n"
               "اطبع استدعِ حساب كلفة الحجز عند 3 و 400.\n"
               "اطبع استدعِ حساب غرامة التأخير عند 5.\n"
               "اطبع استدعِ حساب علاج المريض عند 3 و 10.\n"
               "اطبع استدعِ حساب أجرة النقل عند 50 و 2.\n"
               "اطبع استدعِ حساب كراء السنة عند 2000.\n"
               "اطبع استدعِ حساب فائدة الإيداع عند 1000 و 5.\n"
               "اطبع استدعِ حساب التعويض بعد التحمل عند 5000 و 1000.\n"
               "اطبع نسبة 15 من 20.\n"
               "اطبع فرق بين 10 و4.\n"
               "اطبع جذر 81.\n")
        expected = "300\n1200\n10\n30\n100\n24000\n50.0\n4000\n75.0\n6\n9.0\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم213.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge2_2_13_all_layers(self):
        src = ("استورد ملف «مدرسة».\nاستورد ملف «مطعم».\n"
               "استورد ملف «طاقة».\nاستورد ملف «إعدادات».\n"
               "اطبع استدعِ حساب نسبة حضور تلاميذ المدرسة عند 540 و 600.\n"
               "اطبع استدعِ حساب نصيب كل شخص في فاتورة المطعم عند 240 و 4.\n"
               "اطبع استدعِ حساب كلفة استهلاك الكهرباء عند 6 و 1.5.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اطبع استدعِ وصف الإعدادات عند ضبطي.\n"
               "أطبع «متكلم».\nتطبع «مخاطب».\n"
               "اطبع باقي قسمة 10 على 3.\n"
               "اطبع حاصل ضرب 4 في 5.\n")
        expected = "90.0\n60.0\n9.0\nالعربية\nمتكلم\nمخاطب\n1\n20\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم2.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge3_2_13_all_layers(self):
        src = ("استورد ملف «عمارة».\nاستورد ملف «كهرباء».\n"
               "استورد ملف «برمجة».\nاستورد ملف «إنترنت».\n"
               "استورد ملف «تجارة».\nاستورد ملف «سياحة».\n"
               "استورد ملف «حيوانات».\nاستورد ملف «نباتات».\n"
               "استورد ملف «جيولوجيا».\nاستورد ملف «ترجمة».\n"
               "استورد ملف «صوتيات».\nاستورد ملف «طباعة».\n"
               "استورد ملف «فضاء».\nاستورد ملف «أمن_معلومات».\n"
               "استورد ملف «إلكترونيات».\n"
               "اطبع استدعِ حساب مساحة الغرفة عند 4 و 5.\n"
               "اطبع استدعِ حساب قدرة الجهاز عند 220 و 2.\n"
               "اطبع استدعِ حساب نسبة إنجاز البرنامج عند 15 و 20.\n"
               "اطبع استدعِ حساب زمن تحميل الملف عند 100 و 10.\n"
               "اطبع استدعِ حساب هامش الربح التجاري عند 150 و 100.\n"
               "اطبع استدعِ حساب كلفة الرحلة السياحية عند 5 و 600.\n"
               "اطبع استدعِ تصنيف حجم الحيوان عند 10.\n"
               "اطبع استدعِ تصنيف طول النبات عند 80.\n"
               "اطبع استدعِ تصنيف قوة الزلزال عند 5.\n"
               "اطبع استدعِ حساب كلفة ترجمة النص عند 2500 و 2.\n"
               "اطبع استدعِ تصنيف جودة الصوت عند 128.\n"
               "اطبع استدعِ حساب عدد أوراق الطباعة عند 100 و 200.\n"
               "اطبع استدعِ حساب وزن الجسم على القمر عند 100.\n"
               "اطبع استدعِ تصنيف مستوى الحماية عند 90.\n"
               "اطبع استدعِ حساب مقاومة الدائرة عند 12 و 2.\n")
        expected = ("20\n440\n75.0\n10.0\n50\n3000\nمتوسط\nمتوسط\n"
                    "متوسط\n5000\nمتوسطة\n20000\n16.0\nقوي\n6.0\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم3.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge4_2_13_all_layers(self):
        src = ("استورد ملف «خياطة».\nاستورد ملف «دهان».\n"
               "استورد ملف «محطات».\nاستورد ملف «مجوهرات».\n"
               "استورد ملف «مسابح».\nاستورد ملف «عطور».\n"
               "اطبع استدعِ حساب كلفة خياطة الثوب عند 4 و 50.\n"
               "اطبع استدعِ حساب كلفة دهان الغرفة عند 3 و 400.\n"
               "اطبع استدعِ حساب أجرة تذاكر القطار عند 4 و 25.\n"
               "اطبع استدعِ حساب قيمة خاتم الذهب عند 5 و 600.\n"
               "اطبع استدعِ حساب لترات ماء المسبح عند 10 و 1000.\n"
               "اطبع استدعِ تصنيف تركيز العطر عند 20.\n"
               "أضف متغير باسم العداد.\nاجعل العداد 1.\n"
               "زيدا العداد بمقدار 2.\nاطبع العداد.\n")
        expected = "200\n1200\n100\n3000\n10000\nمتوسط\n3\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم4.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge5_2_13_all_layers(self):
        src = ("استورد ملف «زهور».\nاستورد ملف «ديكور».\n"
               "استورد ملف «أبواب».\nاستورد ملف «حمامات».\n"
               "اطبع استدعِ حساب كلفة باقة الورد عند 5 و 40.\n"
               "اطبع استدعِ حساب كلفة ديكور الصالون عند 2 و 1500.\n"
               "اطبع استدعِ حساب كلفة باب الخشب عند 4 و 800.\n"
               "اطبع استدعِ تصنيف مساحة حمام الشقة عند 8.\n"
               "استورد ملف «إعدادات».\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط مستوى الصوت عند ضبطي و 70.\n"
               "اطبع استدعِ حساب مستوى صوت الإعدادات عند ضبطي.\n")
        expected = "200\n3000\n3200\nصغير\n70\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم5.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge6_2_13_all_layers(self):
        src = ("استورد ملف «مستشفيات».\nاستورد ملف «سباحة».\n"
               "اطبع استدعِ حساب الأسرة الشاغرة عند 100 و 70.\n"
               "اطبع استدعِ حساب أمتار السباحة عند 20 و 25.\n"
               "يطبعن «هن يطبعن».\n")
        expected = "30\n500\nهن يطبعن\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم6.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge7_2_13_all_layers(self):
        # نداء عارٍ لعبارة مكتبة لم يكن لها نمط (قطارات) + مكتبات
        # موجة 228 + إعدادات قراءة/حفظ + أمر مؤنث ومستقبل
        src = ("استورد ملف «قطارات».\nاستورد ملف «معادن».\n"
               "استورد ملف «حواسيب».\nاستورد ملف «إعدادات».\n"
               "اطبع استدعِ حساب أجرة ركاب القطار عند 50 و 20.\n"
               "اطبع استدعِ حساب كثافة المعدن عند 100 و 20.\n"
               "اطبع استدعِ حساب كلفة حواسيب المكتب عند 10 و 3000.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط سرعة القراءة عند ضبطي و 5.\n"
               "اطبع استدعِ حساب سرعة قراءة الإعدادات عند ضبطي.\n"
               "اجعل ضبطي استدعِ تفعيل الحفظ التلقائي عند ضبطي.\n"
               "اطبع استدعِ فحص الحفظ التلقائي عند ضبطي.\n"
               "اطبعن «أنتن تطبعن».\n"
               "سأطبع «سأطبع غداً».\n"
               "سنطبع «سنطبع معاً».\n")
        expected = ("1000\n5.0\n30000\n5\nصحيح\n"
                    "أنتن تطبعن\nسأطبع غداً\nسنطبع معاً\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم7.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge8_2_13_all_layers(self):
        # استيراد تلقائي عند النداء العاري بلا أي «استورد ملف»
        # + مكتبات موجة 252 + إعدادات محاولات/إشعارات
        # + تصريفات مستقبل الجمع وماضي جمع المؤنث
        src = ("اطبع استدعِ حساب أجرة ركاب القطار عند 50 و 20.\n"
               "اطبع استدعِ حساب كلفة علب الحلويات عند 20 و 30.\n"
               "اطبع استدعِ حساب أجرة ركاب المترو عند 1000 و 5.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط عدد المحاولات عند ضبطي و 3.\n"
               "اطبع استدعِ حساب عدد محاولات الإعدادات عند ضبطي.\n"
               "اجعل ضبطي استدعِ تفعيل الإشعارات عند ضبطي.\n"
               "اطبع استدعِ فحص الإشعارات عند ضبطي.\n"
               "سيطبعون «هم سيطبعون».\n"
               "سيطبعن «هن سيطبعن».\n"
               "طبعن «هن طبعن».\n")
        expected = ("1000\n600\n5000\n3\nصحيح\n"
                    "هم سيطبعون\nهن سيطبعن\nهن طبعن\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم8.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge9_2_13_all_layers(self):
        # موجة 300 مكتبة: نداء عارٍ + إعدادات مهلة/صامت + مثنى مستقبل/ماضٍ
        src = ("اطبع استدعِ حساب كلفة وحدات خضار عند 20 و 15.\n"
               "اطبع استدعِ حساب كلفة وحدات ذكاء اصطناعي عند 3 و 100.\n"
               "اطبع استدعِ تصنيف مستوى برمجيات عند 60.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط مهلة الانتظار عند ضبطي و 30.\n"
               "اطبع استدعِ حساب مهلة انتظار الإعدادات عند ضبطي.\n"
               "اجعل ضبطي استدعِ تفعيل الوضع الصامت عند ضبطي.\n"
               "اطبع استدعِ فحص الوضع الصامت عند ضبطي.\n"
               "سيطبعان «هما سيطبعان».\n"
               "طبعا «هما طبعا».\n")
        expected = ("300\n300\nمرتفع\n30\nصحيح\n"
                    "هما سيطبعان\nهما طبعا\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم9.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge10_2_13_all_layers(self):
        # موجة العمق: دوال أساسية عميقة بالنداء العاري + إعدادات سمة/اهتزاز
        # + تصريفات مستقبل جمع المؤنث، في الطبقات الأربع
        src = ("اطبع استدعِ حساب المضاعف المشترك الأصغر بين عددين عند 4 و 6.\n"
               "اطبع استدعِ حساب قوة العدد بالأس عند 2 و 10.\n"
               "اطبع استدعِ عدّ مرات الحرف في النص عند «بابا» و «ب».\n"
               "اجعل أعدادي قائمة فيها 1 ثم 2 ثم 3 ثم 4.\n"
               "اطبع استدعِ جمع عناصر القائمة عند أعدادي.\n"
               "اطبع استدعِ تحويل الأرقام الهندية إلى أرقام عربية عند «١٢٣».\n"
               "اطبع استدعِ عدد أيام السنة عند 2028.\n"
               "اطبع استدعِ حساب الباقي من الدفع عند 100 و 73.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط سمة الإعدادات عند ضبطي و «داكنة».\n"
               "اطبع استدعِ حساب سمة الإعدادات عند ضبطي.\n"
               "سأطبعن «هن سأطبعن».\n")
        expected = ("12.0\n1024\n2\n10\n123\n366\n27\n"
                    "داكنة\nهن سأطبعن\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم10.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge11_2_13_all_layers(self):
        # موجة عمق ثانية: 38 دالة في 12 مكتبة + شفافية/تركيز + طبعنا
        src = ("اطبع استدعِ حساب مجموع مربعات الأعداد حتى العدد عند 4.\n"
               "اطبع استدعِ عكس كلمات النص عند «أول ثاني ثالث».\n"
               "اجعل أعدادي قائمة فيها 5 ثم 2 ثم 8 ثم 3.\n"
               "اطبع استدعِ إيجاد أصغر عنصر في القائمة عند أعدادي.\n"
               "اطبع استدعِ حساب حاصل ضرب عناصر القائمة عند أعدادي.\n"
               "اطبع استدعِ تحويل الأرقام العربية إلى أرقام هندية عند «456».\n"
               "اطبع استدعِ حساب حجم متوازي المستطيلات عند 2 و 3 و 4.\n"
               "اطبع استدعِ تحويل حرارة المحلول إلى فهرنهايت عند 100.\n"
               "اطبع استدعِ تصنيف النقطة عند 17.\n"
               "اطبع استدعِ حساب نسبة ربح البيع عند 50 و 200.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط شفافية الإعدادات عند ضبطي و 80.\n"
               "اطبع استدعِ حساب شفافية الإعدادات عند ضبطي.\n"
               "اجعل ضبطي استدعِ تفعيل وضع التركيز عند ضبطي.\n"
               "اطبع استدعِ فحص وضع التركيز عند ضبطي.\n"
               "طبعنا «نحن طبعنا».\n")
        expected = ("30.0\nثالث ثاني أول\n2\n240\n٤٥٦\n24\n212.0\n"
                    "ممتازة\n25.0\n80\nصحيح\nنحن طبعنا\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم11.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge12_2_13_all_layers(self):
        # موجة عمق ثالثة: 41 دالة في 12 مكتبة + سطوع/قراءة + لنطبع
        src = ("اطبع استدعِ حساب مجموع مكعبات الأعداد حتى العدد عند 3.\n"
               "اطبع استدعِ فحص انقسام العدد على عدد عند 20 و 5.\n"
               "اطبع استدعِ عدّ الأرقام في النص عند «غرفة 12».\n"
               "اجعل أعدادي قائمة فيها 5 ثم 0 ناقص 2 ثم 8 ثم 0.\n"
               "اطبع استدعِ حساب مجموع الأعداد الموجبة عند أعدادي.\n"
               "اطبع استدعِ تحويل الألف المقصورة إلى ياء في النص عند «على».\n"
               "اطبع استدعِ حساب مساحة المعين عند 6 و 8.\n"
               "اطبع استدعِ حساب الشغل الميكانيكي عند 10 و 5.\n"
               "اطبع استدعِ حساب نسبة المذاب في المحلول عند 10 و 200.\n"
               "اطبع استدعِ تصنيف المعدل العام عند 15.\n"
               "اطبع استدعِ حساب ثمن البيع النهائي عند 100 و 10 و 20.\n"
               "اطبع استدعِ اسم فصل الشهر عند 7.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط سطوع الإعدادات عند ضبطي و 70.\n"
               "اطبع استدعِ حساب سطوع الإعدادات عند ضبطي.\n"
               "اجعل ضبطي استدعِ تفعيل وضع القراءة عند ضبطي.\n"
               "اطبع استدعِ فحص وضع القراءة عند ضبطي.\n"
               "لنطبع «هيا نطبع».\n")
        expected = ("36.0\nصحيح\n2\n13\nعلي\n24.0\n50\n5.0\n"
                    "جيد جداً\n108.0\nالصيف\n70\nصحيح\nهيا نطبع\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم12.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge13_2_13_all_layers(self):
        # موجة عمق رابعة: 41 دالة في 13 مكتبة + أيقونات/طيران + طبعتما
        src = ("اطبع استدعِ حساب مجموع الأعداد الزوجية حتى العدد عند 10.\n"
               "اطبع استدعِ حساب مجموع الأعداد الفردية حتى العدد عند 10.\n"
               "اطبع استدعِ استخراج آخر كلمة من النص عند «أول ثاني ثالث».\n"
               "اجعل أعدادي قائمة فيها 5 ثم 2 ثم 8 ثم 3.\n"
               "اطبع استدعِ عدّ الأعداد الزوجية في القائمة عند أعدادي.\n"
               "اطبع استدعِ تحويل التاء المربوطة إلى هاء في النص عند «مدرسة».\n"
               "اطبع استدعِ حساب مساحة شبه المنحرف عند 4 و 6 و 5.\n"
               "اطبع استدعِ حساب طاقة الجسم الحركية عند 2 و 3.\n"
               "اطبع استدعِ تحويل الحرارة من مئوية إلى كلفن عند 25.\n"
               "اجعل النقط قائمة فيها 12 ثم 8 ثم 15 ثم 10.\n"
               "اطبع استدعِ عدّ النقط الناجحة في الفصل عند النقط.\n"
               "اطبع استدعِ حساب ثمن الشراء بالجملة عند 100 و 2 و 10.\n"
               "اطبع استدعِ اسم شهر السنة عند 7.\n"
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n"
               "اجعل ضبطي استدعِ ضبط حجم أيقونات الإعدادات عند ضبطي و 60.\n"
               "اطبع استدعِ حساب حجم أيقونات الإعدادات عند ضبطي.\n"
               "اجعل ضبطي استدعِ تفعيل وضع الطيران عند ضبطي.\n"
               "اطبع استدعِ فحص وضع الطيران عند ضبطي.\n"
               "طبعتما «أنتما طبعتما».\n")
        expected = ("30\n25\nثالث\n2\nمدرسه\n25.0\n9.0\n298.15\n"
                    "3\n180.0\nيوليو\n60\nصحيح\nأنتما طبعتما\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم13.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge14_2_13_all_layers(self):
        # موجة عمق خامسة: 41 دالة في 13 مكتبة + مؤشر/عدم إزعاج + طبعتا
        src = ("اطبع استدعِ حساب مجموع الأعداد الأولية حتى العدد عند 10.\n" +
               "اطبع استدعِ حساب مربع فرق عددين عند 7 و 3.\n" +
               "اطبع استدعِ فحص كمال العدد عند 28.\n" +
               "اطبع استدعِ استخراج الكلمة الوسطى من النص عند «أول ثاني ثالث».\n" +
               "اطبع استدعِ حذف علامات الترقيم من النص عند «سلام، أهلا!».\n" +
               "اجعل أعدادي قائمة فيها 5 ثم 2 ثم 8 ثم 3.\n" +
               "اطبع استدعِ حساب مجموع العناصر الأكبر من قيمة عند أعدادي و 4.\n" +
               "اطبع استدعِ عدّ العناصر الأصغر من قيمة عند أعدادي و 4.\n" +
               "اطبع استدعِ حساب متوسط العناصر الموجبة عند أعدادي.\n" +
               "اطبع استدعِ عدّ الكلمات العربية في الجملة عند «العربية لغة جميلة».\n" +
               "اطبع استدعِ إزالة علامات الترقيم من الجملة عند «أهلا، وسهلا!».\n" +
               "اطبع استدعِ فحص بداية الجملة بكلمة عند «العربية لغة» و «العربية».\n" +
               "اطبع استدعِ حساب مساحة متوازي الأضلاع عند 6 و 4.\n" +
               "اطبع استدعِ حساب قطر الدائرة عند 5.\n" +
               "اطبع استدعِ حساب طاقة وضع الجسم عند 2 و 5.\n" +
               "اطبع استدعِ حساب تردد الموجة عند 340 و 2.\n" +
               "اطبع استدعِ حساب طول الموجة عند 340 و 170.\n" +
               "اطبع استدعِ حساب كتلة المذيب في المحلول عند 100 و 20.\n" +
               "اطبع استدعِ تحويل الحرارة من فهرنهايت إلى مئوية عند 212.\n" +
               "اطبع استدعِ حساب نسبة كتلة المذاب في المحلول عند 20 و 100.\n" +
               "اطبع استدعِ عدّ الأعداد الأكبر من المتوسط عند أعدادي.\n" +
               "اطبع استدعِ حساب مجموع الأعداد الفردية عند أعدادي.\n" +
               "اطبع استدعِ حساب نسبة الأعداد الزوجية عند أعدادي.\n" +
               "اجعل النقط قائمة فيها 12 ثم 6 ثم 18 ثم 10.\n" +
               "اطبع استدعِ عدّ النقط الضعيفة في الفصل عند النقط.\n" +
               "اطبع استدعِ حساب مجموع نقط الفصل عند النقط.\n" +
               "اطبع استدعِ حساب نسبة النقط الممتازة عند النقط.\n" +
               "اطبع استدعِ حساب مبلغ الخصم من الثمن عند 200 و 10.\n" +
               "اطبع استدعِ حساب أجرة العمل بالساعات عند 50 و 8.\n" +
               "اطبع استدعِ حساب كلفة الاشتراك في السنة عند 30.\n" +
               "اطبع استدعِ تحويل دقائق الوقت إلى ساعات عند 180.\n" +
               "اطبع استدعِ تحويل الثواني إلى ساعات عند 7200.\n" +
               "اطبع استدعِ تحويل الساعات إلى أيام عند 48.\n" +
               "اطبع استدعِ فحص يوم عطلة الأسبوع عند 7.\n" +
               "اطبع استدعِ حساب عدد أيام الفصل الدراسي عند 12.\n" +
               "اطبع استدعِ حساب عدد الأسابيع الكاملة في الأيام عند 20.\n" +
               "اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n" +
               "اجعل ضبطي استدعِ ضبط حجم مؤشر الإعدادات عند ضبطي و 40.\n" +
               "اطبع استدعِ حساب حجم مؤشر الإعدادات عند ضبطي.\n" +
               "اجعل ضبطي استدعِ تفعيل وضع عدم الإزعاج عند ضبطي.\n" +
               "اطبع استدعِ فحص وضع عدم الإزعاج عند ضبطي.\n" +
               "اطبع استدعِ عدّ سطور النص عند «سطر أول\\nسطر ثاني».\n" +
               "طبعتا «هما طبعتا».\n")
        expected = "15\n16\nصحيح\nثاني\nسلام أهلا\n13\n2\n4.5\n3\nأهلا وسهلا\nصحيح\n24\n10\n98.0\n170.0\n2.0\n80\n100.0\n20.0\n2\n8\n50.0\n1\n46\n25.0\n20.0\n400\n360\n3.0\n2.0\n2.0\nصحيح\n60\n2\n40\nصحيح\n2\nهما طبعتا\n"
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم14.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge15_2_13_all_layers(self):
        # موجة عمق سادسة: 41 دالة في 13 مكتبة + عناوين/توفير + اطبعنّ
        src = ('اطبع استدعِ حساب مجموع مضاعفات ثلاثة حتى العدد عند 10.\n' +
               'اطبع استدعِ حساب مكعب فرق عددين عند 5 و 3.\n' +
               'اطبع استدعِ فحص وفرة العدد عند 12.\n' +
               'اطبع استدعِ عدّ كلمات النص الطويلة عند «العربية لغة جميلة جدا».\n' +
               'اطبع استدعِ استخراج ثاني كلمة من النص عند «أول ثاني ثالث».\n' +
               'اطبع استدعِ فحص احتواء النص على كلمة عند «العربية لغة» و «لغة».\n' +
               'اجعل أعدادي قائمة فيها 5 ثم 2 ثم 8 ثم 2 ثم 0 ناقص 4.\n' +
               'اطبع استدعِ عدّ العناصر المساوية لقيمة عند أعدادي و 2.\n' +
               'اطبع استدعِ حساب مجموع العناصر الأصغر من قيمة عند أعدادي و 4.\n' +
               'اطبع استدعِ حساب متوسط العناصر السالبة عند أعدادي.\n' +
               'اطبع استدعِ عدّ التاء المربوطة في النص عند «مدرسة كبيرة».\n' +
               'اطبع استدعِ عدّ الألفات في النص عند «أنا أحب العربية».\n' +
               'اطبع استدعِ فحص نهاية الجملة بكلمة عند «العربية لغة» و «لغة».\n' +
               'اطبع استدعِ حساب مساحة السداسي المنتظم عند 2.\n' +
               'اطبع استدعِ حساب حجم الهرم الرباعي عند 9 و 4.\n' +
               'اطبع استدعِ حساب طول وتر المثلث القائم عند 3 و 4.\n' +
               'اطبع استدعِ حساب المقاومة الكهربائية عند 12 و 3.\n' +
               'اطبع استدعِ حساب القدرة الكهربائية عند 12 و 3.\n' +
               'اطبع استدعِ حساب الطاقة الكهربائية المستهلكة عند 100 و 5.\n' +
               'اطبع استدعِ حساب كتلة المحلول الكاملة عند 20 و 80.\n' +
               'اطبع استدعِ تحويل الحرارة من كلفن إلى فهرنهايت عند 273.15.\n' +
               'اطبع استدعِ حساب تركيز المحلول بالغرام عند 50 و 2.\n' +
               'اطبع استدعِ عدّ الأعداد الأصغر من المتوسط عند أعدادي.\n' +
               'اطبع استدعِ حساب مجموع الأعداد الزوجية في الأعداد عند أعدادي.\n' +
               'اطبع استدعِ حساب نسبة الأعداد الفردية عند أعدادي.\n' +
               'اجعل النقط قائمة فيها 12 ثم 6 ثم 20 ثم 10.\n' +
               'اطبع استدعِ حساب نسبة النقط الناجحة عند النقط.\n' +
               'اطبع استدعِ حساب متوسط نقط الفصل عند النقط.\n' +
               'اطبع استدعِ عدّ النقط الكاملة في الفصل عند النقط.\n' +
               'اطبع استدعِ حساب الثمن بعد زيادة النسبة عند 200 و 10.\n' +
               'اطبع استدعِ حساب أجرة العمل بالأيام عند 100 و 5.\n' +
               'اطبع استدعِ حساب كلفة الاشتراك في الأسبوع عند 120.\n' +
               'اطبع استدعِ تحويل الأسابيع إلى ساعات عند 2.\n' +
               'اطبع استدعِ تحويل الدقائق إلى أيام عند 2880.\n' +
               'اطبع استدعِ حساب مجموع دقائق وقتين عند 90 و 30.\n' +
               'اطبع استدعِ حساب عدد الشهور في السنوات عند 3.\n' +
               'اطبع استدعِ فحص الشهر ثلاثيني عند 4.\n' +
               'اطبع استدعِ حساب عدد أيام موسم السنة عند 2.\n' +
               'اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n' +
               'اجعل ضبطي استدعِ ضبط حجم خط العناوين عند ضبطي و 55.\n' +
               'اطبع استدعِ حساب حجم خط العناوين عند ضبطي.\n' +
               'اجعل ضبطي استدعِ تفعيل وضع التوفير عند ضبطي.\n' +
               'اطبع استدعِ فحص وضع التوفير عند ضبطي.\n' +
               'اطبعنّ «نون التوكيد».\n')
        expected = '18\n8\nصحيح\n2\nثاني\nصحيح\n2\n0\n-4.0\n2\n4\nصحيح\n10.392\n12.0\n5.0\n4.0\n36\n500\n100\n32.0\n25.0\n3\n8\n20.0\n75.0\n12.0\n1\n220.0\n500\n30.0\n336\n2.0\n120\n36\nصحيح\n182\n55\nصحيح\nنون التوكيد\n'
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم15.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge16_2_13_all_layers(self):
        # موجة عمق سابعة: 41 دالة في 13 مكتبة + فقرات/طباعة + سأطبعنّ
        src = ('اطبع استدعِ حساب مجموع مضاعفات خمسة حتى العدد عند 20.\n' +
               'اطبع استدعِ حساب مكعب مجموع عددين عند 2 و 3.\n' +
               'اطبع استدعِ فحص نقصان العدد عند 8.\n' +
               'اطبع استدعِ عدّ كلمات النص القصيرة عند «العربية لغة جميلة جدا».\n' +
               'اطبع استدعِ استخراج ثالث كلمة من النص عند «أول ثاني ثالث رابع».\n' +
               'اطبع استدعِ إزالة الأرقام من النص كاملة عند «أ1ب2ج3».\n' +
               'اجعل أعدادي قائمة فيها 5 ثم 2 ثم 8 ثم 2 ثم 0 ناقص 4.\n' +
               'اطبع استدعِ حساب مجموع العناصر المساوية لقيمة عند أعدادي و 2.\n' +
               'اطبع استدعِ عدّ العناصر المختلفة عن قيمة عند أعدادي و 2.\n' +
               'اطبع استدعِ حساب متوسط العناصر غير الصفرية عند أعدادي.\n' +
               'اطبع استدعِ عدّ الياءات في النص عند «يحيى يحب العربية».\n' +
               'اطبع استدعِ عدّ الواوات في النص عند «نور وسرور».\n' +
               'اطبع استدعِ فحص احتواء الجملة على كلمة عند «العربية لغة جميلة» و «لغة».\n' +
               'اطبع استدعِ حساب مساحة الخماسي المنتظم عند 2.\n' +
               'اطبع استدعِ حساب مساحة سطح المكعب عند 3.\n' +
               'اطبع استدعِ حساب طول قطر المستطيل عند 3 و 4.\n' +
               'اطبع استدعِ حساب التيار الكهربائي عند 12 و 4.\n' +
               'اطبع استدعِ حساب الجهد الكهربائي عند 3 و 4.\n' +
               'اطبع استدعِ حساب الشحنة الكهربائية عند 2 و 5.\n' +
               'اطبع استدعِ حساب كتلة المذاب من النسبة عند 200 و 10.\n' +
               'اطبع استدعِ حساب حجم المحلول من التركيز عند 50 و 25.\n' +
               'اطبع استدعِ تحويل الحرارة من فهرنهايت إلى كلفن عند 212.\n' +
               'اطبع استدعِ عدّ الأعداد المساوية لمتوسطها عند أعدادي.\n' +
               'اطبع استدعِ عدّ الأعداد غير الصفرية عند أعدادي.\n' +
               'اطبع استدعِ حساب نسبة الأعداد الصفرية عند أعدادي.\n' +
               'اجعل النقط قائمة فيها 12 ثم 6 ثم 20 ثم 10.\n' +
               'اطبع استدعِ حساب نسبة النقط الضعيفة عند النقط.\n' +
               'اطبع استدعِ حساب مجموع النقط الناجحة عند النقط.\n' +
               'اطبع استدعِ عدّ النقط فوق متوسط الفصل عند النقط.\n' +
               'اطبع استدعِ حساب الدخل السنوي من الشهري عند 5000.\n' +
               'اطبع استدعِ حساب المصروف اليومي من الشهري عند 3000.\n' +
               'اطبع استدعِ حساب الباقي بعد المصروف عند 5000 و 3200.\n' +
               'اطبع استدعِ تحويل الأسابيع إلى دقائق عند 2.\n' +
               'اطبع استدعِ تحويل الأيام إلى ثواني عند 2.\n' +
               'اطبع استدعِ حساب مجموع ساعات وقتين عند 5 و 3.\n' +
               'اطبع استدعِ فحص الشهر الطويل عند 1.\n' +
               'اطبع استدعِ حساب عدد أيام ستة أشهر عند 2.\n' +
               'اطبع استدعِ حساب عدد أسابيع السنوات عند 3.\n' +
               'اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n' +
               'اجعل ضبطي استدعِ ضبط تباعد فقرات الإعدادات عند ضبطي و 45.\n' +
               'اطبع استدعِ حساب تباعد فقرات الإعدادات عند ضبطي.\n' +
               'اجعل ضبطي استدعِ تفعيل وضع الطباعة عند ضبطي.\n' +
               'اطبع استدعِ فحص وضع الطباعة عند ضبطي.\n' +
               'سأطبعنّ «مستقبل مؤكد».\n')
        expected = '50\n125\nصحيح\n2\nثالث\nأبج\n4\n3\n2.6\n4\n3\nصحيح\n6.88\n54\n5.0\n3.0\n12\n10\n20.0\n2.0\n373.15\n0\n5\n0.0\n25.0\n42\n1\n60000\n100.0\n1800\n20160\n172800\n8\nصحيح\n364\n156\n45\nصحيح\nمستقبل مؤكد\n'
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم16.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})


    def test_huge17_2_13_all_layers(self):
        # موجة عمق ثامنة: 41 دالة في 13 مكتبة + خط نصوص/تبسيط + سيطبعنّ
        src = ('اطبع استدعِ حساب مجموع مضاعفات سبعة حتى العدد عند 21.\n' +
               'اطبع استدعِ حساب عدد قواسم العدد عند 12.\n' +
               'اطبع استدعِ حساب مجموع أرقام العدد عند 123.\n' +
               'اطبع استدعِ عدّ كلمات النص المتوسطة عند «العربية لغة جميلة جدا».\n' +
               'اطبع استدعِ استخراج رابع كلمة من النص عند «أول ثاني ثالث رابع».\n' +
               'اطبع استدعِ عدّ حروف النص دون أرقام عند «أ1ب2ج».\n' +
               'اجعل أعدادي قائمة فيها 5 ثم 2 ثم 8 ثم 2 ثم 0 ناقص 4.\n' +
               'اطبع استدعِ حساب مجموع العناصر المختلفة عن قيمة عند أعدادي و 2.\n' +
               'اطبع استدعِ حساب حاصل ضرب العناصر غير الصفرية عند أعدادي.\n' +
               'اطبع استدعِ عدّ العناصر فوق الصفر عند أعدادي.\n' +
               'اطبع استدعِ عدّ النونات في النص عند «نون وإنسان».\n' +
               'اطبع استدعِ عدّ الميمات في النص عند «محمد ومريم».\n' +
               'اطبع استدعِ فحص أول كلمة في الجملة عند «العربية لغة» و «العربية».\n' +
               'اطبع استدعِ حساب مساحة السباعي المنتظم عند 2.\n' +
               'اطبع استدعِ حساب حجم المنشور الثلاثي عند 10 و 4.\n' +
               'اطبع استدعِ حساب مساحة سطح الكرة عند 2.\n' +
               'اطبع استدعِ حساب سرعة الموجة عند 5 و 2.\n' +
               'اطبع استدعِ حساب زمن الحركة عند 100 و 20.\n' +
               'اطبع استدعِ حساب مسافة الحركة عند 20 و 3.\n' +
               'اطبع استدعِ حساب كتلة المذيب من المحلول عند 200 و 20.\n' +
               'اطبع استدعِ حساب نسبة المذيب في المحلول عند 80 و 200.\n' +
               'اطبع استدعِ حساب حجم المذيب التقريبي عند 100 و 2.\n' +
               'اطبع استدعِ حساب مجموع الأعداد غير الصفرية عند أعدادي.\n' +
               'اطبع استدعِ حساب مجموع مربعات الأعداد الموجبة عند أعدادي.\n' +
               'اطبع استدعِ عدّ الأعداد فوق الصفر عند أعدادي.\n' +
               'اجعل النقط قائمة فيها 12 ثم 6 ثم 20 ثم 10.\n' +
               'اطبع استدعِ حساب نسبة النقط فوق متوسط الفصل عند النقط.\n' +
               'اطبع استدعِ حساب مجموع النقط الضعيفة عند النقط.\n' +
               'اطبع استدعِ عدّ النقط من عشرة إلى عشرين عند النقط.\n' +
               'اطبع استدعِ حساب الدخل الأسبوعي من الشهري عند 4000.\n' +
               'اطبع استدعِ حساب المصروف الأسبوعي من الشهري عند 1200.\n' +
               'اطبع استدعِ حساب التوفير السنوي من الشهري عند 500.\n' +
               'اطبع استدعِ تحويل الأسابيع إلى ثواني عند 1.\n' +
               'اطبع استدعِ تحويل الساعات إلى أسابيع عند 336.\n' +
               'اطبع استدعِ حساب مجموع ثواني وقتين عند 90 و 30.\n' +
               'اطبع استدعِ حساب عدد أيام أربعة أشهر عند 1.\n' +
               'اطبع استدعِ فحص شهر شباط عند 2.\n' +
               'اطبع استدعِ حساب عدد أشهر الفصول عند 4.\n' +
               'اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n' +
               'اجعل ضبطي استدعِ ضبط حجم خط النصوص عند ضبطي و 55.\n' +
               'اطبع استدعِ حساب حجم خط النصوص عند ضبطي.\n' +
               'اجعل ضبطي استدعِ تفعيل وضع التبسيط عند ضبطي.\n' +
               'اطبع استدعِ فحص وضع التبسيط عند ضبطي.\n' +
               'سيطبعنّ «مستقبل جمع مؤنث مؤكد».\n')
        expected = '42\n6\n6.0\n1\nرابع\n3\n9\n-640\n4\n4\n4\nصحيح\n14.536\n20.0\n50.24\n10\n5.0\n60\n180\n40.0\n50.0\n13\n97\n4\n25.0\n6\n3\n1000.0\n300.0\n6000\n604800\n2.0\n120\n121\nصحيح\n12\n55\nصحيح\nمستقبل جمع مؤنث مؤكد\n'
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم17.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge18_2_13_all_layers(self):
        # موجة عمق تاسعة: 41 دالة في 13 مكتبة + تباعد كلمات/هدوء + لنطبعنّ
        src = ('اطبع استدعِ حساب مجموع مضاعفات تسعة حتى العدد عند 27.\n' +
               'اطبع استدعِ حساب حاصل ضرب أرقام العدد عند 123.\n' +
               'اطبع استدعِ حساب مربع اختلاف عددين عند 5 و 3.\n' +
               'اطبع استدعِ استخراج خامس كلمة من النص عند «أول ثاني ثالث رابع خامس».\n' +
               'اطبع استدعِ عدّ أسئلة النص عند «أهلا؟ وسهلا؟».\n' +
               'اطبع استدعِ عدّ حروف النص الكاملة عند «رُمح».\n' +
               'اجعل أعدادي قائمة فيها 5 ثم 2 ثم 8 ثم 2 ثم 0 ناقص 4.\n' +
               'اطبع استدعِ حساب مجموع العناصر تحت الصفر عند أعدادي.\n' +
               'اطبع استدعِ حساب حاصل ضرب العناصر الموجبة عند أعدادي.\n' +
               'اطبع استدعِ حساب متوسط العناصر فوق الصفر عند أعدادي.\n' +
               'اطبع استدعِ عدّ الراءات في النص عند «رُمح رائع».\n' +
               'اطبع استدعِ عدّ اللامات في النص عند «العربية لغة».\n' +
               'اطبع استدعِ فحص آخر كلمة في الجملة عند «العربية لغة» و «لغة».\n' +
               'اطبع استدعِ حساب مساحة الثماني المنتظم عند 2.\n' +
               'اطبع استدعِ حساب مساحة سطح الأسطوانة عند 2 و 3.\n' +
               'اطبع استدعِ حساب محيط المثلث عند 3 و 4 و 5.\n' +
               'اطبع استدعِ حساب قوة الجسم عند 10 و 2.\n' +
               'اطبع استدعِ حساب وزن الجسم فوق القمر عند 60.\n' +
               'اطبع استدعِ حساب سرعة الجسم المتوسطة عند 100 و 20.\n' +
               'اطبع استدعِ حساب كتلة الماء في المحلول عند 200 و 20.\n' +
               'اطبع استدعِ حساب نسبة الماء في المحلول عند 180 و 200.\n' +
               'اطبع استدعِ حساب حجم الماء التقريبي عند 100 و 2.\n' +
               'اطبع استدعِ عدّ الأعداد عند الصفر عند أعدادي.\n' +
               'اطبع استدعِ حساب متوسط مربعات الأعداد عند أعدادي.\n' +
               'اطبع استدعِ حساب نسبة الأعداد عند الصفر عند أعدادي.\n' +
               'اجعل النقط قائمة فيها 12 ثم 6 ثم 20 ثم 10.\n' +
               'اطبع استدعِ حساب نسبة النقط المتوسطة عند النقط.\n' +
               'اطبع استدعِ حساب مجموع النقط الممتازة عند النقط.\n' +
               'اطبع استدعِ عدّ النقط تحت متوسط الفصل عند النقط.\n' +
               'اطبع استدعِ حساب الدخل اليومي من الشهري عند 3000.\n' +
               'اطبع استدعِ حساب المصروف السنوي من الشهري عند 1000.\n' +
               'اطبع استدعِ حساب التوفير الأسبوعي من الشهري عند 400.\n' +
               'اطبع استدعِ تحويل الشهور إلى أيام عند 2.\n' +
               'اطبع استدعِ تحويل ساعات العمل إلى دقائق عند 3.\n' +
               'اطبع استدعِ حساب مجموع أيام وقتين عند 5 و 3.\n' +
               'اطبع استدعِ حساب عدد أيام خمسة أشهر عند 1.\n' +
               'اطبع استدعِ فحص شهر نيسان عند 4.\n' +
               'اطبع استدعِ حساب عدد أيام ثلاث سنوات عند 1.\n' +
               'اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n' +
               'اجعل ضبطي استدعِ ضبط تباعد كلمات الإعدادات عند ضبطي و 35.\n' +
               'اطبع استدعِ حساب تباعد كلمات الإعدادات عند ضبطي.\n' +
               'اجعل ضبطي استدعِ تفعيل وضع الهدوء عند ضبطي.\n' +
               'اطبع استدعِ فحص وضع الهدوء عند ضبطي.\n' +
               'لنطبعنّ «لام أمر جمع مؤنث مؤكد».\n')
        expected = '54\n6.0\n4\nخامس\n2\n4\n-4\n160\n4.25\n2\n2\nصحيح\n19.312\n62.8\n12\n20\n96.0\n5.0\n180\n90.0\n50.0\n0\n22.6\n0.0\n50.0\n20\n2\n100.0\n12000\n100.0\n60\n180\n8\n152\nصحيح\n1096\n35\nصحيح\nلام أمر جمع مؤنث مؤكد\n'
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم18.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_huge19_2_13_all_layers(self):
        # موجة عمق عاشرة: 27 دالة + تباعد حروف/خصوصية
        src = ('اطبع استدعِ حساب مجموع مضاعفات أحد عشر حتى العدد عند 33.\n' +
               'اطبع استدعِ حساب مجموع مربعات أرقام العدد عند 123.\n' +
               'اطبع استدعِ فحص تناظر العدد عند 121.\n' +
               'اطبع استدعِ استخراج سادس كلمة من النص عند «أول ثاني ثالث رابع خامس سادس».\n' +
               'اطبع استدعِ عدّ تعجبات النص عند «أهلا! وسهلا!».\n' +
               'اطبع استدعِ عدّ نقاط النص عند «أهلا. وسهلا.».\n' +
               'اجعل أعدادي قائمة فيها 5 ثم 0 ناقص 2 ثم 8 ثم 0 ناقص 4.\n' +
               'اطبع استدعِ حساب مجموع العناصر السالبة عند أعدادي.\n' +
               'اطبع استدعِ حساب حاصل ضرب العناصر السالبة عند أعدادي.\n' +
               'اطبع استدعِ عدّ العناصر فوق قيمة عند أعدادي و 4.\n' +
               'اطبع استدعِ عدّ السينات في النص عند «السلام أساس».\n' +
               'اطبع استدعِ عدّ العينات في النص عند «العربية عظيمة».\n' +
               'اطبع استدعِ حساب مساحة التساعي المنتظم عند 1.\n' +
               'اطبع استدعِ حساب حجم الهرم الثلاثي عند 9 و 6.\n' +
               'اطبع استدعِ حساب مسافة السقوط الحر عند 3.\n' +
               'اطبع استدعِ حساب كتلة ملح المحلول عند 200 و 10.\n' +
               'اطبع استدعِ حساب نسبة ملح المحلول عند 20 و 200.\n' +
               'اجعل النقط قائمة فيها 12 ثم 6 ثم 20 ثم 10.\n' +
               'اطبع استدعِ حساب نسبة النقط فوق عشرة عند النقط.\n' +
               'اطبع استدعِ حساب التوفير اليومي من الشهري عند 300.\n' +
               'اطبع استدعِ حساب الدخل اليومي من الأسبوعي عند 700.\n' +
               'اطبع استدعِ تحويل الشهور إلى ساعات عند 1.\n' +
               'اطبع استدعِ حساب عدد أيام سبعة أشهر عند 1.\n' +
               'اطبع استدعِ فحص شهر أيار عند 5.\n' +
               'اجعل ضبطي استدعِ حساب إعدادات افتراضية عند «العربية».\n' +
               'اجعل ضبطي استدعِ ضبط تباعد حروف الإعدادات عند ضبطي و 25.\n' +
               'اطبع استدعِ حساب تباعد حروف الإعدادات عند ضبطي.\n' +
               'اجعل ضبطي استدعِ تفعيل وضع الخصوصية عند ضبطي.\n' +
               'اطبع استدعِ فحص وضع الخصوصية عند ضبطي.\n')
        expected = '66\n14.0\nصحيح\nسادس\n2\n2\n-6\n8\n2\n3\n2\n6.181824\n18.0\n45\n20.0\n10.0\n50.0\n10.0\n100.0\n720\n212\nصحيح\n25\nصحيح\n'
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "ضخم19.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, expected,
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})

    def test_highlight_command_ansi_html_nocolor(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "مثال.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write("إلى الكمبيوتر.\nالنقط هي: 12-14.\n"
                         "ملاحظة: شرح\nاطبع «المجموع {النقط}» ثم 114.\n")
            env = dict(os.environ, RUMH_COLOR="1")
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "highlight", prog, "--legend"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=60, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("\033[35m", r.stdout)  # كلمات مفتاحية
            self.assertIn("\033[34m", r.stdout)  # أفعال
            self.assertIn("\033[33m", r.stdout)  # أعداد
            self.assertIn("كلمات مفتاحية", r.stdout)
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "highlight", prog, "--html"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=60, env=env)
            self.assertIn('class="rumh-keyword"', r.stdout)
            self.assertIn('dir="rtl"', r.stdout)
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "highlight", prog],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=60,
                env=dict(env, NO_COLOR="1"))
            self.assertNotIn("\033[", r.stdout)

    def test_ascii_quotes_syntax_error_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "خاطئ.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write('اطبع "مرحبا"\n')
            for args in (["run", prog],
                         ["build", prog, "-o", os.path.join(tmp, "x")]):
                r = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py")] + args,
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
                self.assertNotEqual(r.returncode, 0, args)
                self.assertNotIn("مرحبا\n", r.stdout)
                self.assertIn("«", r.stderr)
                self.assertNotIn("أرجع إلى rumhc", r.stderr)

    def test_tatweel_ba_and_literal_preserved_all_layers(self):
        # تطويل «بـ» خارج النص يُطبَّع (الرمز «ب» واسم العقدة
        # «اجمع ب») فيعمل اجمع/استبدل ذاتياً، وداخل النص الحرفي
        # يبقى التطويل والتشكيل كما كُتبا: «رُمح بـ»
        src = ("ضع قائمة فيها «أ» ثم «ب» في الحروف.\n"
               "اطبع اجمع الحروف بـ«-».\n"
               "اطبع «رُمح بـ».\n"
               "اطبع استبدل «يوسف» بـ«رُمح» في «مرحباً يوسف».\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "تطويل.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, "أ-ب\nرُمح بـ\nمرحباً رُمح\n")

    def test_cc_failure_never_silent(self):
        # cc يفشل بلا stderr (كقتل cc1 ذاكرةً): خطأ عربي دائماً،
        # لا rc=1 بسطر فارغ ولا ادعاء فشل المترجم الذاتي
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "سلام.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write("اطبع «سلام»\n")
            env = dict(os.environ, CC="/bin/false")
            for args in (["build", prog, "-o",
                          os.path.join(tmp, "x"), "--rumhc"],
                         ["build", prog, "-o",
                          os.path.join(tmp, "y"), "--selfhost"]):
                r = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumh.py")]
                    + args, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=300,
                    env=env)
                self.assertNotEqual(r.returncode, 0, args)
                self.assertIn("مترجم C", r.stderr, args)
                self.assertNotIn("فشل مترجم رُمح الذاتي دون رسالة",
                                 r.stderr, args)

    def test_cc_prefers_clang_with_gcc_fallback(self):
        # خارج Windows: clang أولاً لسرعته، وإن فشل جرّب التالي
        # حتى لا ينكسر جهاز كان يعمل بـgcc؛ CC معيّن وحده بلا
        # بديل، والفشل بإشارة لا يُعاد، و-pipe للمعروف فقط
        sys.path.insert(0, HERE)
        import rumh as rumh_cli
        if rumh_cli.IS_WINDOWS:
            self.skipTest("تفضيل clang خارج Windows فقط")
        orig_candidates = rumh_cli._cc_candidates
        orig_which = rumh_cli.shutil.which
        orig_cc = os.environ.pop("CC", None)
        try:
            rumh_cli.shutil.which = lambda c: "/usr/bin/" + c
            # التفضيل معمّم لكل المستويات بعد قياس 2026-12-28
            # بالتناوب (معدل الفصل والمنفّذ الذاتي) وسلامة GC؛
            # كسر clang -O1 للمنفّذ حُسم بمنشئات noinline أدناه
            for opt in ("-O0", "-O1", "-O2", "-O3"):
                self.assertEqual(rumh_cli._cc_candidates(opt),
                                 ["clang", "cc", "gcc"], opt)
            os.environ["CC"] = "/opt/my-cc"
            for opt in ("-O0", "-O2"):
                self.assertEqual(rumh_cli._cc_candidates(opt),
                                 ["/opt/my-cc"], opt)
            del os.environ["CC"]
            rumh_cli.shutil.which = orig_which
            self.assertIn("-pipe", rumh_cli._cc_cmd(
                "clang", "x.c", "x", False, "-O0"))
            self.assertIn("-pipe", rumh_cli._cc_cmd(
                "/usr/bin/x86_64-linux-gnu-gcc", "x.c", "x",
                False, "-O0"))
            self.assertNotIn("-pipe", rumh_cli._cc_cmd(
                "tcc", "x.c", "x", False, "-O0"))
            with tempfile.TemporaryDirectory() as tmp:
                log = os.path.join(tmp, "log")
                def fake(name, body):
                    path = os.path.join(tmp, name)
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write("#!/bin/sh\n"
                                 f"echo {name} >> {log}\n" + body)
                    os.chmod(path, 0o755)
                    return path
                bad = fake("badclang", "echo broken >&2\nexit 1\n")
                good = fake("goodgcc", "exit 0\n")
                rumh_cli._cc_candidates = lambda opt="-O0": [bad, good]
                self.assertEqual(rumh_cli._cc(
                    "x.c", os.path.join(tmp, "x"), opt="-O2"), 0)
                with open(log, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().split(),
                                     ["badclang", "goodgcc"])
                os.unlink(log)
                segv = fake("segvclang", "kill -SEGV $$\n")
                rumh_cli._cc_candidates = lambda opt="-O0": [segv, good]
                self.assertEqual(rumh_cli._cc(
                    "x.c", os.path.join(tmp, "y"), opt="-O0"), 1)
                with open(log, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().split(), ["segvclang"])
        finally:
            rumh_cli._cc_candidates = orig_candidates
            rumh_cli.shutil.which = orig_which
            if orig_cc is not None:
                os.environ["CC"] = orig_cc
            else:
                os.environ.pop("CC", None)

    def test_executor_clang_o1_gc_value_constructors(self):
        # تراجع 2026-12-28: المنفّذ الذاتي المبني بـclang -O1
        # أخطأ تنفيذياً («اسم غير معرّف»/«وقع خطأ») في دالة
        # طويلة وبرنامج تعلم آلي مع جمع قمامة Boehm، ونجح
        # بـgcc وclang -O0 وبلا جمع قمامة. السبب تضمين منشئات
        # القيم وتفكيك Value في السجلات فتختفي مؤشرات حية عن
        # جذور الجامع المحافظ؛ المنشئات noinline في runtime.
        import shutil
        if os.name == "nt" or not shutil.which("clang"):
            self.skipTest("يحتاج clang خارج Windows")
        long_src = ("دالة طويلة تأخذ س\n"
                    + "".join(f"ضع {i} في متغير_{i}\n"
                              for i in range(100))
                    + "أرجع س\nنهاية الدالة\nاطبع طويلة عند 7\n")
        ml_src = ("استورد ملف «تعلم_آلي»\n"
                  "ضع قائمة فارغة في النقاط\n"
                  "ضع قائمة فيها 0 ثم 0 في نقطة\n"
                  "أضف نقطة إلى النقاط\n"
                  "ضع قائمة فيها 10 ثم 10 في نقطة\n"
                  "أضف نقطة إلى النقاط\n"
                  "ضع استدعِ تجميع النقاط في مجموعات النقاط و 2 "
                  "في النتيجة\n"
                  "اطبع التكرارات من النتيجة\n")
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "منفذ")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", os.path.join(HERE, "selfhost", "منفذ.rumh"),
                 "-o", exe, "--rumhc", "-O1"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", cwd=tmp,
                env=dict(os.environ, CC="clang"), timeout=600)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            for name, src, expected in (
                    ("طويلة.rumh", long_src, "7\n"),
                    ("تعلم.rumh", ml_src, "2\n")):
                prog = os.path.join(tmp, name)
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                run = subprocess.run(
                    [exe, prog], capture_output=True, text=True,
                    encoding="utf-8", errors="replace", cwd=tmp,
                    env=dict(os.environ,
                             RUMH_STDLIB=os.path.join(HERE, "stdlib"),
                             GC_FREE_SPACE_DIVISOR="1"),
                    timeout=120)
                self.assertEqual(run.returncode, 0,
                                 run.stdout + run.stderr)
                self.assertEqual(run.stdout, expected, name)

    def test_gui_audio_o0_not_false_static(self):
        # كشف الثبات كان يقرأ بايتات غير مهيأة عند -O0 (مسار
        # rumh run) فيمنع الواجهة في ملف ديناميكي؛ dummy بلا شاشة
        src = ("استعمل مكتبة الواجهة\n"
               "استعمل مكتبة الصوت\n"
               "ضع افتح من الواجهة عند «رُمح» و 320 و 240 في النافذة\n"
               "اطبع حدث من الواجهة عند النافذة\n"
               "ضع أغلق من الواجهة عند النافذة في مهمل\n"
               "ضع نغمة من الصوت عند «نغمة.wav» و 440 و 0.05 في مهمل\n"
               "اطبع شغّل من الصوت عند «نغمة.wav»\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "واجهة.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            exe = os.path.join(tmp, "واجهة")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "build", prog, "-o", exe, "--rumhc", "-O0"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=300)
            self.assertEqual(build.returncode, 0,
                             build.stdout + build.stderr)
            env = dict(os.environ, SDL_VIDEODRIVER="dummy",
                       SDL_AUDIODRIVER="dummy")
            r = subprocess.run([exe], capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               cwd=tmp, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(r.stdout, "لاشيء\n2205\n")

    def test_missing_cc_arabic_error_no_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "سلام.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write("اطبع «سلام»\n")
            env = dict(os.environ, CC="nonexistent-cc-xyz")
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumh.py"),
                 "run", prog], capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=120, env=env)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("لم أجد مترجم C", r.stderr)
            self.assertNotIn("Traceback", r.stderr)


    def test_bare_pattern_auto_import_and_longest_match_all_layers(self):
        # تراجع سرعة بناء أنماط المكتبة: النداء العاري بلا استيراد
        # صريح ما يزال يستورد مكتبته، وأطول عبارة بنفس البداية
        # («حساب») تفوز، وبرنامج بلا أنماط لا يتأثر، في الطبقات كلها
        src = ("المعدل هو استدعاء حساب معدل النقط عند "
               "قائمة فيها 10 ثم 12.\n"
               "اطبع المعدل.\n"
               "اطبع استدعاء حساب نسبة النقط فوق عشرة عند "
               "قائمة فيها 5 ثم 15.\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "عارٍ.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            self._run_all_layers(
                tmp, prog, "11.0\n50.0\n",
                env_extra={"RUMH_STDLIB": os.path.join(HERE, "stdlib")})
            plain = os.path.join(tmp, "بسيط.rumh")
            with open(plain, "w", encoding="utf-8") as fh:
                fh.write("اطبع 1.\n")
            self._run_all_layers(tmp, plain, "1\n")

class TestExamplesAndFuzz(unittest.TestCase):
    def test_example_projects(self):
        script = os.path.join(os.path.dirname(HERE), "examples",
                              "اختبار_الأمثلة.py")
        r = subprocess.run([sys.executable, script], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=3600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("كل الأمثلة ناجحة", r.stdout)

    def test_malformed_check_never_hangs(self):
        import random
        rng = random.Random(20261220)
        tokens = ["ضع", "في", "اطبع", "إذا", "إذن", "نهاية الشرط",
                  "دالة", "تأخذ", "أرجع", "قائمة", "فيها", "ثم",
                  "«نص»", "5", ".", "استدعِ", "عمر", "التلميذ",
                  "خادم", "نهاية الخادم", "حاول", "نهاية المحاولة"]
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(20):
                src = "\n".join(
                    " ".join(rng.choice(tokens)
                             for _ in range(rng.randint(1, 9)))
                    for _ in range(rng.randint(1, 6))) + "\n"
                prog = os.path.join(tmp, f"مشوه{i}.rumh")
                with open(prog, "w", encoding="utf-8") as fh:
                    fh.write(src)
                try:
                    r = subprocess.run(
                        [sys.executable, os.path.join(HERE, "rumh.py"),
                         "check", prog],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
                except subprocess.TimeoutExpired:
                    self.fail(f"علّق فحص برنامج مشوّه:\n{src}")
                out = r.stdout + r.stderr
                self.assertTrue(
                    any("\u0600" <= ch <= "\u06ff" for ch in out),
                    f"خرج غير عربي: {out}\n{src}")


class TestRelease20(unittest.TestCase):
    """تدقيق إصدار 2.0: توافق الأساليب القديمة وفحص أمني."""

    def test_compatibility_1_2_and_1_6_styles(self):
        for name, expected in (
                ("توافق_1_2.rumh", "يوسف 81\nيعمل\n1\n2\n3\n"),
                ("توافق_1_6.rumh", "سارة 16\nتعمل\n")):
            src = os.path.join(HERE, "توافق", name)
            with tempfile.TemporaryDirectory() as tmp:
                exe = os.path.join(tmp, "prog")
                build = subprocess.run(
                    [sys.executable, os.path.join(HERE, "rumhc.py"), src,
                     "-o", exe], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
                self.assertEqual(build.returncode, 0, build.stderr)
                run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                     env={}, cwd=tmp, timeout=30)
                self.assertEqual(run.stdout, expected, name)

    def test_security_page_url_shell_path(self):
        # صفحة: قيمة مستخدم لا تُحقن وسماً (XSS) في الأصلي والمفسر
        src = ("ضع «<script>alert(1)</script>» في الاسم\n"
               "اطبع صفحة عنوانها «<b>عنوان</b>» فيها "
               "عنوان كبير الاسم ثم فقرة «أ & ب»\n")
        r = compile_and_run(source=src)
        self.assertNotIn("<script>", r.stdout)
        self.assertIn("&lt;script&gt;", r.stdout)
        self.assertIn("&lt;b&gt;عنوان&lt;/b&gt;", r.stdout)
        self.assertIn("أ &amp; ب", r.stdout)
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "converter"))
        from rumh_interpreter import Interpreter
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            Interpreter().run(src)
        self.assertNotIn("<script>", buf.getvalue())
        # رابط فيه سطر جديد: حقن طلب مرفوض عربياً ويلتقطه حاول
        src2 = ("حاول\n"
                "اطبع اجلب من «http://127.0.0.1/\\r\\nX: y»\n"
                "وإذا وقع خطأ\n"
                "اطبع «ترفض»\n"
                "نهاية المحاولة\n")
        r2 = compile_and_run(source=src2)
        self.assertIn("ترفض", r2.stdout)
        # اقتباس الصدفة وفحص المسار من مكتبة أمان
        src3 = ("استورد ملف «أمان»\n"
                "ضع استدعِ اقتباس النص للصدفة عند «x; echo مخترق» "
                "في المقتبس\n"
                "ضع ناتج أمر «echo » زائد المقتبس في النتيجة\n"
                "اطبع النص من النتيجة\n"
                "اطبع استدعِ فحص بقاء المسار داخل المجلد عند "
                "«../سر.txt»\n"
                "اطبع استدعِ فحص بقاء المسار داخل المجلد عند "
                "«صور/قطة.png»\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "prog.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src3)
            exe = os.path.join(tmp, "prog")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), prog,
                 "-o", exe], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            env = {"PATH": "/usr/bin:/bin",
                   "RUMH_STDLIB": os.path.join(HERE, "stdlib")}
            run = subprocess.run([exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 env=env, cwd=tmp, timeout=30)
            self.assertIn("x; echo مخترق", run.stdout)
            self.assertNotIn("\nمخترق", run.stdout)
            self.assertIn("خطأ", run.stdout)
            self.assertIn("صحيح", run.stdout)

            # خادم: تجاوز مسار مرمّز لا يخرج عن المسارات المعلنة
            sock = socket.socket(); sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]; sock.close()
            web = os.path.join(tmp, "web.rumh")
            with open(web, "w", encoding="utf-8") as fh:
                fh.write(
                    f"خادم على المنفذ {port}\n"
                    "عند طلب «/ملف/:الاسم» أرجع «ملف:» زائد الاسم\n"
                    "وإلا أرجع «غير موجود»\n"
                    "نهاية الخادم\n")
            wexe = os.path.join(tmp, "web")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"), web,
                 "-o", wexe], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            proc = subprocess.Popen([wexe], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env={}, cwd=tmp)
            try:
                import time as _t
                deadline = _t.time() + 10
                body = None
                while _t.time() < deadline:
                    try:
                        with urllib.request.urlopen(
                                f"http://127.0.0.1:{port}/"
                                "%D9%85%D9%84%D9%81/%2e%2e%2fsecret",
                                timeout=2) as resp:
                            body = resp.read().decode()
                        break
                    except urllib.error.HTTPError as exc:
                        body = exc.read().decode(); break
                    except OSError:
                        _t.sleep(0.1)
                # إما 404 «غير موجود» أو اسم معامل حرفي — لا محتوى ملف
                self.assertIsNotNone(body)
                self.assertNotIn("root:", body)
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


    def test_https_server_native_and_missing_cert(self):
        # خادم آمن أصلي بشهادة ذاتية التوقيع + خطأ شهادة مفقودة عربي
        import ssl as _ssl
        import time as _t
        with tempfile.TemporaryDirectory() as tmp:
            cert = os.path.join(tmp, "شهادة.pem")
            key = os.path.join(tmp, "مفتاح.pem")
            gen = subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048",
                 "-keyout", key, "-out", cert, "-days", "1", "-nodes",
                 "-subj", "/CN=localhost"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()
            src = os.path.join(tmp, "آمن.rumh")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(
                    f"خادم آمن على المنفذ {port} بشهادة «{cert}» "
                    f"ومفتاح «{key}»\n"
                    "عند طلب «/» أرجع «مرحباً آمناً»\n"
                    "وإلا أرجع «غير موجود»\nنهاية الخادم\n")
            exe = os.path.join(tmp, "آمن")
            build = subprocess.run(
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 src, "-o", exe], capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            proc = subprocess.Popen([exe], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env={}, cwd=tmp)
            try:
                ctx = _ssl._create_unverified_context()
                body = None
                deadline = _t.time() + 10
                while _t.time() < deadline:
                    try:
                        with urllib.request.urlopen(
                                f"https://127.0.0.1:{port}/",
                                timeout=2, context=ctx) as resp:
                            body = resp.read().decode("utf-8")
                        break
                    except OSError:
                        _t.sleep(0.1)
                self.assertEqual(body, "مرحباً آمناً")
                with self.assertRaises(urllib.error.HTTPError) as ectx:
                    urllib.request.urlopen(
                        f"https://127.0.0.1:{port}/nope",
                        timeout=2, context=ctx)
                self.assertEqual(ectx.exception.code, 404)
            finally:
                proc.terminate()
                proc.wait(timeout=5)
            bad = compile_and_run(
                source=("حاول\n"
                        "خادم آمن على المنفذ 0 بشهادة «لا-يوجد.pem» "
                        "ومفتاح «لا-يوجد.pem»\n"
                        "عند طلب «/» أرجع «س»\nنهاية الخادم\n"
                        "وإذا وقع خطأ\nاطبع «التقطت الخطأ»\n"
                        "نهاية المحاولة\n"))
            self.assertIn("التقطت الخطأ", bad.stdout)

    def test_package_install_from_file_url_and_shorthand(self):
        # تثبيت حزمة من مستودع git عبر file:// + تطبيع اختصار GitHub
        rumh = [sys.executable, os.path.join(HERE, "rumh.py")]
        with tempfile.TemporaryDirectory() as tmp:
            repo = os.path.join(tmp, "repo")
            os.makedirs(repo)
            with open(os.path.join(repo, "حزمة.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("ضع «تجربة» في اسم_الحزمة\n"
                         "ضع «1.0.0» في إصدار_الحزمة\n")
            with open(os.path.join(repo, "تجربة.rumh"), "w",
                      encoding="utf-8") as fh:
                fh.write("دالة ضعف تأخذ س\nأرجع س مضروب في 2\n"
                         "نهاية الدالة\n")
            for cmd in (["git", "init", "-q", repo],
                        ["git", "-C", repo, "add", "."],
                        ["git", "-C", repo, "-c", "user.email=a@b.c",
                         "-c", "user.name=a", "commit", "-qm", "حزمة"]):
                subprocess.run(cmd, check=True, capture_output=True,
                               timeout=60)
            proj = os.path.join(tmp, "proj")
            os.makedirs(proj)
            inst = subprocess.run(
                rumh + ["package", "install", "file://" + repo],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=proj, timeout=120)
            self.assertEqual(inst.returncode, 0, inst.stderr)
            self.assertTrue(os.path.isfile(os.path.join(
                proj, ".rumh-packages", "تجربة", "تجربة.rumh")))
            prog = os.path.join(proj, "برنامج.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write("استورد ملف «تجربة»\nاطبع ضعف عند 21\n")
            run = subprocess.run(rumh + ["run", prog],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 cwd=proj, timeout=300)
            self.assertEqual(run.stdout.strip(), "42", run.stderr)
            bad = subprocess.run(
                rumh + ["package", "install", "ext::sh -c id"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=proj, timeout=60)
            self.assertNotEqual(bad.returncode, 0)

    def test_debugger_scripted_session(self):
        # مصحّح: نقطة توقف ومتغيرات وخطوة وتابع + بناء أصلي معها
        rumh = [sys.executable, os.path.join(HERE, "rumh.py")]
        src = ("ضع 0 في المجموع\n"
               "لكل عدد من 1 إلى 3\n"
               "زد المجموع بمقدار عدد\n"
               "نهاية التكرار\n"
               "اطبع المجموع\n")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "برنامج.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            session = subprocess.run(
                rumh + ["debug", prog, "--break", "3"],
                input="المتغيرات\nاطبع المجموع\nتابع\nتابع\nتابع\n",
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, timeout=120)
            self.assertEqual(session.returncode, 0, session.stderr)
            self.assertIn("توقّف عند السطر 3", session.stdout)
            self.assertIn("المجموع = 0", session.stdout)
            self.assertIn("اكتمل البرنامج", session.stdout)
            self.assertIn("مصحّح> 6\nاكتمل البرنامج.", session.stdout)
        r = compile_and_run(
            source="ضع 1 في س\nنقطة توقف\nاطبع س\n")
        self.assertEqual(r.stdout, "1\n")


    # -- مدخل ملف المبتدئ: BOM وترميز وملف مفقود ومجلد وlocale
    def _cli(self, argv, env=None, timeout=300):
        return subprocess.run(
            argv, capture_output=True, text=True, encoding="utf-8",
            errors="replace", env=env, timeout=timeout)

    def test_bom_source_runs_in_every_layer(self):
        # ملف محفوظ من محرر ويندوز بعلامة BOM في أوله برنامج صحيح
        src = "\ufeffاطبع «سلام»\n"
        r = compile_and_run(source=src)
        self.assertEqual(r.stdout, "سلام\n", r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "برنامجي.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write(src)
            interp = self._cli([sys.executable, os.path.join(
                HERE, "..", "converter", "rumh_interpreter.py"), prog])
            self.assertEqual(interp.stdout, "سلام\n", interp.stderr)
            self.assertEqual(interp.returncode, 0, interp.stderr)
            run = self._cli([sys.executable,
                             os.path.join(HERE, "rumh.py"), "run", prog])
            self.assertEqual(run.stdout, "سلام\n", run.stderr)
            self.assertEqual(run.returncode, 0, run.stderr)
            check = self._cli([sys.executable,
                               os.path.join(HERE, "rumh.py"), "check", prog])
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_missing_directory_and_bad_encoding_arabic(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "لا-يوجد.rumh")
            bad = os.path.join(tmp, "bad.rumh")
            with open(bad, "wb") as fh:
                fh.write("اطبع «سلام»\n".encode("utf-16"))
            rumh = [sys.executable, os.path.join(HERE, "rumh.py")]
            cases = [
                rumh + ["run", missing], rumh + ["build", missing],
                rumh + ["check", missing], rumh + ["run", tmp],
                rumh + ["build", tmp], rumh + ["check", tmp],
                rumh + ["run", bad], rumh + ["build", bad],
                [sys.executable, os.path.join(
                    HERE, "..", "converter", "rumh_interpreter.py"), missing],
                [sys.executable, os.path.join(
                    HERE, "..", "converter", "rumh_interpreter.py"), tmp],
                [sys.executable, os.path.join(
                    HERE, "..", "converter", "rumh_interpreter.py"), bad],
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 missing, "-o", os.path.join(tmp, "x")],
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 tmp, "-o", os.path.join(tmp, "x")],
                [sys.executable, os.path.join(HERE, "rumhc.py"),
                 bad, "-o", os.path.join(tmp, "x")],
            ]
            for argv in cases:
                r = self._cli(argv)
                text = r.stdout + r.stderr
                self.assertNotEqual(r.returncode, 0, (argv, text))
                self.assertNotIn("Traceback", text, argv)
                self.assertNotIn("Errno", text, argv)
                self.assertNotIn("codec", text, argv)
                self.assertNotIn("تنبيه: مترجم", text, argv)
                self.assertTrue(
                    any(w in text for w in
                        ("غير موجود", "مجلد", "UTF-8", "لم أستطع")),
                    (argv, text))

    def test_c_locale_arabic_filename(self):
        # LC_ALL=C بلا UTF-8: اسم ملف عربي وبرنامج عربي يشتغلان،
        # ولا يتسرب Traceback من Python
        env = dict(os.environ, LC_ALL="C", LANG="C",
                   PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "برنامجي.rumh")
            with open(prog, "w", encoding="utf-8") as fh:
                fh.write("اطبع «سلام بالعربية»\n")
            rumh = [sys.executable, os.path.join(HERE, "rumh.py")]
            for argv in (rumh + ["run", prog], rumh + ["check", prog],
                         rumh + ["version"],
                         [sys.executable, os.path.join(
                             HERE, "..", "converter",
                             "rumh_interpreter.py"), prog]):
                r = self._cli(argv, env=env)
                self.assertEqual(r.returncode, 0, (argv, r.stderr))
                self.assertNotIn("Traceback", r.stdout + r.stderr, argv)
            run = self._cli(rumh + ["run", prog], env=env)
            self.assertIn("سلام بالعربية", run.stdout)

    def test_read_file_bom_and_directory(self):
        # «محتوى ملف» على ملف نصي بـBOM يرجع النص بلا العلامة،
        # وعلى مجلد يخطئ بالعربية لا يرجع نصاً فارغاً بصمت
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "بيانات.txt")
            with open(data, "wb") as fh:
                fh.write(b"\xef\xbb\xbf" + "أهلاً".encode("utf-8"))
            src = f"اطبع محتوى ملف «{data}»\n"
            r = compile_and_run(source=src)
            self.assertEqual(r.stdout, "أهلاً\n", r.stderr)
            src_dir = f"اطبع محتوى ملف «{tmp}»\n"
            r2 = compile_and_run(source=src_dir)
            self.assertNotEqual(r2.returncode, 0)
            self.assertIn("مجلد", r2.stderr)

    def test_beginner_first_run_fixes_guarded(self):
        # ملاحظات فحص 3de05b3 من نسخة نظيفة لا ترجع:
        # make install يعمل بوضع 100644 لأنه ينادي sh،
        # ورسالة أول بناء بلا «بضع دقائق»، وحزمة VSIX
        # تولّد أيقونة PNG صالحة عند غياب الأصلية
        root = os.path.join(HERE, "..")
        with open(os.path.join(HERE, "Makefile"),
                  encoding="utf-8") as fh:
            makefile = fh.read()
        self.assertIn("sh ./install.sh", makefile)
        self.assertNotIn("\n\t./install.sh", makefile)
        for path in (os.path.join(HERE, "rumh.py"),
                     os.path.join(root, "docs", "للمبتدئ.md")):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("ثوانٍ معدودة", text, path)
            self.assertNotIn("بضع دقائق", text, path)
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "build_vsix", os.path.join(
                root, "editors", "vscode", "build-vsix.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        icon = module.generated_icon_png()
        self.assertTrue(icon.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertIn(b"IEND", icon)


if __name__ == "__main__":
    unittest.main()
