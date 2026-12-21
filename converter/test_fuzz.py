"""فز متانة رُمح: برامج مشوّهة عشوائياً (بذرة ثابتة) يجب أن
تخطئ بالعربية أو تنجح، بلا تعليق ولا انهيار بمكدس Python."""

import random
import signal
import sys
import unittest
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

from rumh_interpreter import run_rumh

SEED = 20261220
TOKENS = [
    "ضع", "في", "اطبع", "إذا", "إذن", "وإلا", "نهاية الشرط",
    "لكل", "من", "إلى", "كرر", "مرات", "طالما", "دالة", "تأخذ",
    "أرجع", "نهاية الدالة", "حاول", "وإذا وقع خطأ", "نهاية المحاولة",
    "قائمة", "فيها", "ثم", "بطاقة", "زائد", "ناقص", "مضروب", "في",
    "أكبر", "يساوي", "عند", "استدعِ", "إلى الكمبيوتر", "وشكراً",
    "أولاً", "من فضلك", "اطبعه", "عمر", "التلميذ", "خادم", "على",
    "المنفذ", "نهاية الخادم", "صنف", "نهاية الصنف", "طابق", "عندما",
    "نهاية المطابقة", "«نص»", "«", "»", "5", "0", "-3", "2.5",
    "صحيح", "خطأ", "لاشيء", "س", "العدد", ".", "،", "(", ")",
    "وسائط_البرنامج", "طول", "مجموع", "قسّم", "على", "اجمع", "بـ",
]


class Timeout(Exception):
    pass


def _handler(signum, frame):
    raise Timeout()


class TestFuzz(unittest.TestCase):
    def test_malformed_programs_never_hang_or_crash(self):
        rng = random.Random(SEED)
        signal.signal(signal.SIGALRM, _handler)
        errors = successes = 0
        for i in range(400):
            lines = []
            for _ in range(rng.randint(1, 8)):
                lines.append(" ".join(
                    rng.choice(TOKENS) for _ in range(rng.randint(1, 10))))
            src = "\n".join(lines) + "\n"
            signal.setitimer(signal.ITIMER_REAL, 2.0)
            try:
                result = run_rumh(src, stdin_text="")
            except Timeout:
                self.fail(f"علّق البرنامج المشوّه رقم {i}:\n{src}")
            except RecursionError:
                self.fail(f"انهار بمكدس Python رقم {i}:\n{src}")
            except Exception as exc:  # أي استثناء Python خام انهيار
                self.fail(f"استثناء خام {type(exc).__name__}: {exc}\n{src}")
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            if result.error is not None:
                errors += 1
                msg = result.error.format()
                self.assertTrue(
                    any("\u0600" <= ch <= "\u06ff" for ch in msg),
                    f"خطأ غير عربي: {msg}\n{src}")
            else:
                successes += 1
        # أغلب المشوّه يخطئ، وقليل قد يصادف برنامجاً صالحاً
        self.assertGreater(errors, 300)
        print(f"فز: {errors} خطأ عربي، {successes} نجاح، بلا تعليق")

    def test_deep_nesting_errors_not_crashes(self):
        src = "اطبع " + "زائد ".join(["1"] * 500) + "\n"
        signal.signal(signal.SIGALRM, _handler)
        signal.setitimer(signal.ITIMER_REAL, 5.0)
        try:
            result = run_rumh(src)
        except Timeout:
            self.fail("علّقت سلسلة زائد الطويلة")
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        self.assertTrue(result.error is None or "خطأ" in result.error.format())


if __name__ == "__main__":
    unittest.main()
