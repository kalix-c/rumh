#!/usr/bin/env python3
"""اختبار المشاريع النموذجية: دفتر رسائل، بوت، مهام، معدل، تسوق."""
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUMH = [sys.executable, str(ROOT / "native" / "rumh.py")]


def run(args, cwd, timeout=180, env=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    r = subprocess.run(args, cwd=cwd, timeout=timeout, env=e,
                       capture_output=True, text=True)
    return r


def main():
    with tempfile.TemporaryDirectory() as td:
        # أداة المهام
        cli = ROOT / "examples" / "أداة_مهام" / "مهام.rumh"
        for args, expect in [
            (["أضف", "اشتري الخبز"], "المجموع 1"),
            (["أضف", "راجع الدرس"], "المجموع 2"),
            (["اعرض"], "راجع الدرس"),
            (["احذف", "اشتري الخبز"], "بقى 1"),
        ]:
            r = run(RUMH + ["run", str(cli)] + args, td)
            assert r.returncode == 0, r.stderr
            assert expect in r.stdout, (args, r.stdout)
        print("أداة المهام: ناجحة")

        # مشروعان مصغران حتميان بالنموذج
        for rel, expect in [
            ("معدل_الفصل/معدل.rumh", "المعدل هو 12.5"),
            ("قائمة_تسوق/تسوق.rumh", "المجموع هو 51 درهم"),
            ("رحلة/رحلة.rumh", "كلفة الرحلة هي 900 درهم"),
            ("ميزانية/ميزانية.rumh", "الربح هو 20 درهم"),
            ("حديقة/حديقة.rumh", "مساحة الحديقة هي 50 متراً مربعاً"),
        ]:
            r = run(RUMH + ["run", str(ROOT / "examples" / rel)], td)
            assert r.returncode == 0, r.stderr
            assert expect in r.stdout, (rel, r.stdout)
        print("معدل الفصل وقائمة التسوق: ناجحان")

        # البوت بلا رمز يطبع رسالة إعداد ويخرج 0
        bot = ROOT / "examples" / "بوت_رسائل" / "بوت_رسائل.rumh"
        env = dict(os.environ)
        env.pop("RUMH_BOT_TOKEN", None)
        r = subprocess.run(RUMH + ["run", str(bot)], cwd=td, timeout=180,
                           env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert "RUMH_BOT_TOKEN" in r.stdout, r.stdout
        print("البوت: ناجح")

        # دفتر الرسائل: بناء أصلي ثم خادم وطلبات HTTP
        web = ROOT / "examples" / "دفتر_رسائل" / "دفتر_رسائل.rumh"
        r = run(RUMH + ["build", str(web), "-o", "دفتر"], td)
        assert r.returncode == 0, r.stderr
        proc = subprocess.Popen(["./دفتر"], cwd=td,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)
        try:
            deadline = time.time() + 20
            body = None
            while time.time() < deadline:
                try:
                    req = urllib.request.Request(
                        "http://localhost:8765/" + urllib.parse.quote("أضف"),
                        data="رسالة اختبار".encode(), method="POST")
                    body = urllib.request.urlopen(req, timeout=5).read().decode()
                    break
                except Exception:
                    time.sleep(0.5)
            assert body and "تخزنت" in body, body
            got = urllib.request.urlopen(
                "http://localhost:8765/" + urllib.parse.quote("رسائل"), timeout=5).read().decode()
            assert "رسالة اختبار" in got, got
            page = urllib.request.urlopen(
                "http://localhost:8765/", timeout=5).read().decode()
            assert "دفتر الرسائل" in page, page[:200]
        finally:
            proc.terminate()
            proc.wait(timeout=10)
        print("دفتر الرسائل: ناجح")
    print("كل الأمثلة ناجحة")


if __name__ == "__main__":
    main()
