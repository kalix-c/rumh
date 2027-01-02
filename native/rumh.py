#!/usr/bin/env python3
"""أمر رُمح الواحد: rumh build / rumh run / rumh version.

Python أداة بناء فقط؛ البرنامج الناتج ملف تنفيذي أصلي بلا Python
وقت التشغيل.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "converter"))

from rumhc import Compiler  # noqa: E402
from rumh_interpreter import (DebugQuit, Interpreter, Parser, RumhError,
                              __version__, format_value)  # noqa: E402

IS_WINDOWS = os.name == "nt"
EXE_SUFFIX = ".exe" if IS_WINDOWS else ""


def _ensure_utf8_filesystem(argv):
    """تحت LC_ALL=C ترميز أسماء الملفات ASCII فينكسر أي مسار عربي
    بخطأ Python خام؛ أعد تشغيل نفسك بـUTF-8 مرة واحدة بدل ذلك."""
    if argv is not None:
        return
    if sys.getfilesystemencoding().lower().replace("-", "") == "utf8":
        return
    if os.environ.get("RUMH_UTF8_REEXEC") == "1":
        return
    env = dict(os.environ, PYTHONUTF8="1", RUMH_UTF8_REEXEC="1")
    try:
        os.execvpe(sys.executable, [sys.executable] + sys.argv, env)
    except OSError:
        pass


def _source_file_error(path: str):
    """رسالة عربية إن لم يكن path ملف برنامج قابلاً للقراءة UTF-8،
    وإلا None. تُفحص قبل أي بناء حتى لا يتحول ملف مفقود أو مجلد
    أو ترميز خاطئ إلى ضجيج رجوع للمترجم أو نجاح صامت فارغ."""
    if os.path.isdir(path):
        return (f"خطأ: «{path}» مجلد لا ملف برنامج. "
                "أعطني اسم ملف .rumh داخل المجلد.")
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return (f"خطأ: الملف غير موجود: «{path}». "
                "تأكد من الاسم والمسار.")
    except OSError:
        return (f"خطأ: لم أستطع قراءة الملف «{path}». "
                "تأكد من الاسم والصلاحيات.")
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return (f"خطأ: الملف «{path}» ليس بترميز UTF-8. "
                "احفظه من محررك بترميز UTF-8 ثم حاول من جديد.")
    return None


def _cc_candidates(opt: str = "-O0") -> list:
    """مرشحو مترجم C بالترتيب: CC إن عُيّن وحده بلا بديل، وإلا
    الموجودون فعلاً. خارج Windows يُفضَّل clang في كل مستويات
    التحسين: عند -O0 بناء برنامج مكتبة قيس 0.40 ثانية مقابل
    1.28 لـgcc على جهاز القياس (2026-12-28) وأول تشغيل كامل
    من مخبأ نظيف 9.1 مقابل 22.8 ثانية؛ وعُمّم إلى -O1/-O2/-O3
    بعد قياس بالتناوب في اليوم نفسه على «معدل الفصل» (5 جولات:
    وسيط clang ‏4.52/4.30/3.79 ثانية مقابل gcc ‏4.10/5.12/6.81)
    وعلى بناء المنفّذ الذاتي الكبير (جولتان: وسيط clang
    ‏37.8/29.1/45.5 مقابل gcc ‏39.6/79.4/100.0، وذاكرة قصوى
    نحو 300MiB مقابل 532-578)، والناتج مطابق وسليم تحت ضغط
    جامع القمامة في كل المستويات، وتنفيذ المنفّذ المبني
    بـclang أسرع في برنامج تعلم آلي. سبب كسر المنفّذ الذاتي
    بـclang -O1/-O2 حُسم قبل التعميم (تضمين منشئات القيم
    يفكك Value في السجلات فتختفي مؤشرات حية عن جامع القمامة
    المحافظ؛ المنشئات الآن noinline في rumh_runtime.h).
    على Windows يبقى الترتيب القديم حرفياً في كل المستويات
    لأنه غير مختبر هناك بهذا التفضيل. إن لم يوجد أي مرشح أعد
    الاسم الافتراضي القديم لرسالة الخطأ العربية كما هي."""
    env_cc = os.environ.get("CC")
    if env_cc:
        return [env_cc]
    if IS_WINDOWS:
        order = ("cc", "gcc", "clang")
    else:
        order = ("clang", "cc", "gcc")
    found = [cand for cand in order if shutil.which(cand)]
    return found or ["gcc" if IS_WINDOWS else "cc"]


def _find_cc() -> str:
    """مترجم C المفضّل لمسار -O0 (rumh run وdoctor ومفتاح مخبأه)."""
    return _cc_candidates("-O0")[0]


def _cache_dir() -> str:
    env = os.environ.get("RUMH_CACHE")
    if env:
        return env
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "rumh", "cache")
    return os.path.join(os.path.expanduser("~"), ".cache", "rumh")


def _cc_cmd(compiler: str, c_path: str, output: str,
            static: bool, opt: str) -> list:
    cmd = [compiler, opt, "-std=gnu11"]
    if not IS_WINDOWS:
        # -pipe: بلا ملفات مؤقتة بين مراحل المترجم؛ قيس توفير
        # نحو 0.1 ثانية عند gcc و0.01 عند clang (2026-12-28).
        # للمترجمات المعروفة فقط حتى لا يكسر CC غريباً لا يعرفه،
        # ولا على Windows حيث لم يُختبر.
        base = os.path.basename(compiler).lower()
        if base.endswith(".exe"):
            base = base[:-4]
        if base in ("cc", "gcc", "clang") \
                or base.startswith(("gcc-", "clang-")) \
                or base.endswith(("-gcc", "-clang")):
            cmd.append("-pipe")
    if static:
        cmd.append("-static")
    cmd += ["-o", output, c_path]
    if IS_WINDOWS:
        # Winsock وCommandLineToArgvW ومكدس رئيسي كبير احتياطاً
        cmd += ["-lws2_32", "-lshell32", "-Wl,--stack,536870912"]
    else:
        cmd += ["-lm", "-ldl", "-pthread"]
    return cmd


def _cc(c_path: str, output: str, static: bool = False,
        opt: str = "-O2") -> int:
    # خارج Windows وبلا CC معيّن: إن فشل المفضّل (clang ناقص
    # التثبيت مثلاً) جرّب المرشح التالي قبل إعلان الفشل، حتى لا
    # يكسر تفضيل clang جهازاً كان يعمل بـgcc. الفشل بإشارة
    # (قتل ذاكرة غالباً) لا يُعاد بمترجم آخر أثقل. على Windows
    # ومع CC معيّن محاولة واحدة كما قبل حرفياً.
    candidates = _cc_candidates(opt)
    if IS_WINDOWS:
        candidates = candidates[:1]
    proc = None
    for idx, compiler in enumerate(candidates):
        cmd = _cc_cmd(compiler, c_path, output, static, opt)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        except OSError:
            proc = None
            if idx + 1 < len(candidates):
                continue
            print("خطأ: لم أجد مترجم C في هذا الجهاز "
                  f"(أريد «{cmd[0]}»). رُمح تحتاج إليه لصنع "
                  "الملف التنفيذي الأصلي.\n"
                  "ثبّته: في Debian/Ubuntu اكتب "
                  "sudo apt install gcc، وفي Fedora اكتب "
                  "sudo dnf install gcc، وفي macOS اكتب "
                  "xcode-select --install، وفي Windows ثبّت "
                  "MSYS2 ثم حزمة mingw-w64-x86_64-gcc "
                  "(أو عيّن CC لمسار gcc.exe).\n"
                  "أو عيّن متغير CC لمترجم آخر موجود لديك.",
                  file=sys.stderr)
            return 127
        if proc.returncode == 0:
            if idx:
                print(f"تنبيه: فشل مترجم C ‏({candidates[0]}) "
                      f"ونجح البديل ({compiler}).",
                      file=sys.stderr)
            return 0
        if proc.returncode < 0 or idx + 1 == len(candidates):
            break
    if proc.returncode != 0:
        # لا فشل صامت أبداً: cc1 المقتول ذاكرةً يخرج بلا stderr،
        # فكان البناء يرجع rc=1 بسطر فارغ (عند Instinct).
        detail = (proc.stderr or "").strip()
        if detail:
            print(detail, file=sys.stderr)
        if proc.returncode < 0:
            print(f"خطأ: توقف مترجم C ‏({cmd[0]}) بإشارة "
                  f"{-proc.returncode} دون إتمام البناء؛ غالباً قُتل "
                  "لتجاوز الذاكرة عند تحسين البرامج الضخمة. "
                  "جرّب بناءً أخف: rumh build -O1 (أو -O0).",
                  file=sys.stderr)
            return 1
        if not detail:
            print(f"خطأ: فشل مترجم C ‏({cmd[0]}) برمز "
                  f"{proc.returncode} دون أي رسالة؛ لم يُصنع "
                  "الملف التنفيذي. جرّب -O1 للبرامج الضخمة، "
                  "وتحقق من CC إن عيّنته بنفسك.",
                  file=sys.stderr)
    return proc.returncode


def _unique_path(base: str, suffix: str) -> str:
    """مسار مؤقت فريد لهذه العملية بجانب base.

    بناءان متوازيان أول مرة كانا يتشاركان exe.c وexe.tmp في
    ذاكرة التخزين، فحذف أحدهما ملف C أثناء ترجمة الآخر وفشل
    البناء بـFileNotFoundError (ظهر في اختبارات متوازية).
    """
    directory = os.path.dirname(os.path.abspath(base))
    if not os.path.isdir(directory):
        return base + suffix
    fd, path = tempfile.mkstemp(
        dir=directory,
        prefix=os.path.basename(base) + ".", suffix=suffix)
    os.close(fd)
    return path


def _unlink_quiet(path: str) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def _interpreter_path() -> str:
    """مسار المفسر في المستودع أو في التثبيت."""
    for cand in (os.path.join(HERE, "..", "converter",
                              "rumh_interpreter.py"),
                 os.path.join(HERE, "rumh_interpreter.py")):
        if os.path.isfile(cand):
            return cand
    return os.path.join(HERE, "rumh_interpreter.py")


def _selfhost_compiler() -> str:
    """ابنِ مترجم رُمح الذاتي مرة بـrumhc وخزّنه؛ أعد مساره أو ''."""
    sources = [os.path.join(HERE, "selfhost", "مترجم.rumh"),
               os.path.join(HERE, "selfhost", "شجرة.rumh"),
               os.path.join(HERE, "rumh_runtime.h"),
               os.path.join(HERE, "rumhc.py"),
               _interpreter_path()]
    digest = hashlib.sha256()
    for path in sources:
        with open(path, "rb") as fh:
            digest.update(fh.read())
    cache = _cache_dir()
    os.makedirs(cache, exist_ok=True)
    exe = os.path.join(cache, "mutarjim-" + digest.hexdigest()[:16]
                       + EXE_SUFFIX)
    if os.path.isfile(exe) and os.access(exe, os.X_OK):
        return exe
    print("أبني مترجم رُمح الذاتي أول مرة؛ ثوانٍ معدودة على "
          "الأجهزة الحديثة، وقد يصل إلى نحو نصف دقيقة على جهاز "
          "أبطأ، ثم يُخزَّن للمرات التالية.", file=sys.stderr, flush=True)
    with open(sources[0], encoding="utf-8") as fh:
        source = fh.read()
    c_code = Compiler().compile(
        source, base_dir=os.path.join(HERE, "selfhost"))
    c_path = _unique_path(exe, ".c")
    with open(c_path, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    tmp_exe = _unique_path(exe, ".tmp")
    # -O0 لا -O1: أول تشغيل هو انطباع المبتدئ الأول، وبناء cc
    # على ملف C نفسه قيس بنحو النصف عند -O0 (64–73 ثانية مقابل
    # 128–149 عند -O1 على جهاز القياس)، بينما ترجمة المترجم
    # الذاتي لبرنامج لاحق لم تبطأ ملموساً بالتناوب بينهما.
    # المقايضة: ملف مترجم مخزّن أكبر قليلاً (نحو 4.9 مقابل
    # 3.4 ميغابايت) مقابل انتظار أول أقصر بكثير؛ والسلوك واحد.
    if _cc(c_path, tmp_exe, opt="-O0") != 0:
        _unlink_quiet(c_path)
        _unlink_quiet(tmp_exe)
        return ""
    os.replace(tmp_exe, exe)
    _unlink_quiet(c_path)
    return exe


def _rumh_tool(name: str, source_rel: str) -> str:
    """ابنِ أداة رُمح (منسق/مدقق) مرة بـrumhc وخزّنها؛ أعد مسارها أو ''."""
    sources = [os.path.join(HERE, "selfhost", source_rel),
               os.path.join(HERE, "selfhost", "شجرة.rumh"),
               os.path.join(HERE, "rumh_runtime.h"),
               os.path.join(HERE, "rumhc.py"),
               _interpreter_path()]
    digest = hashlib.sha256()
    for path in sources:
        with open(path, "rb") as fh:
            digest.update(fh.read())
    cache = _cache_dir()
    os.makedirs(cache, exist_ok=True)
    exe = os.path.join(cache, name + "-" + digest.hexdigest()[:16]
                       + EXE_SUFFIX)
    if os.path.isfile(exe) and os.access(exe, os.X_OK):
        return exe
    print("أبني أداة رُمح أول مرة؛ قد يستغرق هذا قليلاً، "
          "ثم تُخزَّن للمرات التالية.", file=sys.stderr, flush=True)
    with open(sources[0], encoding="utf-8") as fh:
        source = fh.read()
    c_code = Compiler().compile(
        source, base_dir=os.path.join(HERE, "selfhost"))
    c_path = _unique_path(exe, ".c")
    with open(c_path, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    tmp_exe = _unique_path(exe, ".tmp")
    if _cc(c_path, tmp_exe, opt="-O0") != 0:
        _unlink_quiet(c_path)
        _unlink_quiet(tmp_exe)
        return ""
    os.replace(tmp_exe, exe)
    _unlink_quiet(c_path)
    return exe


def _run_tool(name: str, source_rel: str, args, extra_env=None) -> int:
    try:
        exe = _rumh_tool(name, source_rel)
    except Exception as exc:
        print(f"لم أستطع بناء أداة رُمح: {exc}", file=sys.stderr)
        return 1
    if not exe:
        print("لم أستطع بناء أداة رُمح.", file=sys.stderr)
        return 1
    env = dict(os.environ)
    env.setdefault("RUMH_STDLIB", os.path.join(HERE, "stdlib"))
    env.setdefault("RUMH_BIN",
                   f"{sys.executable} {os.path.join(HERE, 'rumh.py')}")
    env.setdefault("RUMH_RUNTIME_H", os.path.join(HERE, "rumh_runtime.h"))
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run([exe] + args, env=env)
    return proc.returncode


def _raise_stack_limit():
    """ارفع حد المكدس الناعم قبل تشغيل المترجم الذاتي ما أمكن."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
        want = 512 * 1024 * 1024
        if hard != resource.RLIM_INFINITY:
            want = min(want, hard)
        if soft < want:
            resource.setrlimit(resource.RLIMIT_STACK, (want, hard))
    except Exception:
        pass


def _build_selfhost(source_path: str, c_path: str) -> bool:
    """ترجم بمترجم رُمح الذاتي؛ True عند النجاح. لا فشل صامت أبداً:
    last_error رسالة عربية دائماً عند الفشل، حتى لو قُتل المترجم
    بإشارة (انهيار مكدس مثلاً) دون أي مخرجات."""
    try:
        mutarjim = _selfhost_compiler()
    except Exception as exc:
        _build_selfhost.last_error = (
            f"خطأ: لم أستطع بناء مترجم رُمح الذاتي: {exc}")
        return False
    if not mutarjim:
        _build_selfhost.last_error = (
            "خطأ: لم أستطع بناء مترجم رُمح الذاتي "
            "(مترجم C مفقود أو فشل بناؤه).")
        return False
    env = dict(os.environ)
    env.setdefault("RUMH_STDLIB", os.path.join(HERE, "stdlib"))
    proc = subprocess.run(
        [mutarjim, os.path.abspath(source_path), os.path.abspath(c_path),
         os.path.join(HERE, "rumh_runtime.h")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
        cwd=os.path.dirname(os.path.abspath(source_path)) or ".",
        **({} if IS_WINDOWS
           else {"preexec_fn": _raise_stack_limit}))
    if proc.returncode != 0 or "خطأ" in proc.stdout:
        detail = "\n".join(
            t.strip() for t in (proc.stdout, proc.stderr) if t.strip())
        if proc.returncode < 0:
            detail = (detail + "\n" if detail else "") + (
                f"خطأ: توقف مترجم رُمح الذاتي بإشارة "
                f"{-proc.returncode} دون إتمام الترجمة "
                f"(غالباً تجاوز حد مكدس أو ذاكرة في هذه البيئة).")
        elif not detail:
            detail = (f"خطأ: فشل مترجم رُمح الذاتي برمز "
                      f"{proc.returncode} دون رسالة.")
        _build_selfhost.last_error = detail
        return False
    _build_selfhost.last_error = ""
    if not (os.path.isfile(c_path) and os.path.getsize(c_path) > 0):
        _build_selfhost.last_error = (
            "خطأ: مترجم رُمح الذاتي لم يكتب كود C.")
        return False
    return True


def build(source_path: str, output: str, static: bool = False,
          emit_c: str = None, compiler: str = None,
          opt: str = "-O2") -> int:
    compiler = compiler or os.environ.get("RUMH_COMPILER", "selfhost")
    file_error = _source_file_error(source_path)
    if file_error:
        print(file_error, file=sys.stderr)
        return 1
    c_path = emit_c or _unique_path(output, ".c")

    def _done(rc):
        # ملف C المؤقت لا يبقى بعد البناء نجاحاً أو فشلاً (كان
        # يبقى عند الفشل، وصار يلوّث مجلد مخبأ rumh run)
        if not emit_c:
            _unlink_quiet(c_path)
        return rc

    if compiler != "rumhc":
        if _build_selfhost(source_path, c_path):
            rc = _cc(c_path, output, static, opt=opt)
            if rc == 0:
                return _done(0)
            # المترجم الذاتي نجح وفشل cc وحده (رسالته العربية
            # طُبعت في _cc): لا ندّعي فشل المترجم الذاتي،
            # والرجوع إلى rumhc يعيد cc نفسه على C مشابه.
            if compiler == "selfhost-only":
                return _done(rc)
            print("تنبيه: فشل مترجم C على كود المترجم الذاتي؛ "
                  "أجرّب rumhc مرة واحدة.", file=sys.stderr)
        else:
            last_error = getattr(_build_selfhost, "last_error", "")
            if compiler == "selfhost-only":
                print(last_error or
                      "خطأ: فشل مترجم رُمح الذاتي دون رسالة.",
                      file=sys.stderr)
                return _done(1)
            if last_error.startswith("خطأ في السطر"):
                # خطأ صياغة في برنامج المستخدم يوقف البناء:
                # الرجوع إلى rumhc يخفي تباين المحللين وقد
                # يقبل صياغة مرفوضة (علامات اقتباس إنجليزية).
                print(last_error, file=sys.stderr)
                return _done(1)
            print("تنبيه: مترجم رُمح الذاتي لم يستطع ترجمة هذا "
                  "البرنامج؛ أرجع إلى rumhc الآن. السبب:",
                  file=sys.stderr)
            print(last_error or
                  "خطأ: فشل مترجم رُمح الذاتي دون رسالة.",
                  file=sys.stderr)
    try:
        with open(source_path, encoding="utf-8-sig") as fh:
            source = fh.read()
    except OSError:
        print(_source_file_error(source_path)
              or f"خطأ: لم أستطع قراءة الملف «{source_path}».",
              file=sys.stderr)
        return _done(1)
    try:
        c_code = Compiler().compile(
            source,
            base_dir=os.path.dirname(os.path.abspath(source_path)))
    except RumhError as exc:
        print(f"خطأ في السطر {exc.line}: {exc.message}", file=sys.stderr)
        if exc.source_line:
            print(f"  {exc.source_line}", file=sys.stderr)
        return _done(1)
    with open(c_path, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    rc = _cc(c_path, output, static, opt=opt)
    return _done(rc)


# ------------------------------------------------------- مخبأ rumh run
# rumh run كان يبني البرنامج من الصفر في كل تشغيل (مترجم ذاتي +
# cc -O0 داخل مجلد مؤقت)، فالتشغيل الدافئ لبرنامج بسيط نحو
# 8 ثوانٍ ولبرنامج يستورد مكتبة نحو 23 ثانية (قياس 2026-12-28).
# الآن يُخزَّن الملف التنفيذي في _cache_dir()/run بمفتاح تجزئة
# محتوى، والتشغيل المتكرر بلا أي تغيير يشغّله مباشرة بنفس
# الوسائط ومجلد العمل ورمز الخروج. RUMH_NO_CACHE=1 يعطّل المخبأ
# كلياً (بناء مؤقت كما قبل). build لا يتغير أبداً.
#
# نطاق المفتاح محافظ عن قصد: حلّ الاستيرادات يبحث في مجلد الملف
# المستورِد ثم مجلد العمل الحالي ثم RUMH_STDLIB ثم native/stdlib
# ثم converter/stdlib ثم .rumh-packages تحت مجلد المصدر ومجلد
# العمل (rumhc._resolve_import والمترجم الذاتي مثله)، والاستيراد
# المتداخل نسبي لمجلد ملفه، وأنماط المكتبات تُستورد تلقائياً بلا
# «استورد». لذلك يشمل المفتاح كل ملفات .rumh تحت مجلد المصدر
# وتحت مجلد العمل إن اختلف وكل مكتبات stdlib، لا المستورد فعلاً
# فقط: تغيير أي ملف منها يبطل المخبأ (إبطال زائد آمن، لا ناتج
# قديم أبداً). ويشمل أيضاً المسار المطلق للمصدر (احتياطاً إن
# ضُمّن في الناتج) وrumh_runtime.h ومصادر المترجم الذاتي
# وrumhc.py والمفسر وrumh.py نفسه وخيار التحسين وRUMH_COMPILER
# وCC والمنصة.
# حدّان موثقان: شجرة أكبر من _RUN_CACHE_MAX_FILES ملف .rumh أو
# أي ملف لا يُقرأ => بلا مخبأ أصلاً وبناء عادي؛ واستيراد بمسار
# مطلق أو بـ../ فوق مجلد المصدر/العمل لا يغطيه المفتاح، فعطّل
# المخبأ عندها بـRUMH_NO_CACHE=1.
_RUN_CACHE_MAX_FILES = 20000


def _hash_tree(digest, label: str, root: str, budget: list) -> bool:
    """ضمّن كل .rumh تحت root (بمساراتها النسبية) في التجزئة.

    False عند تجاوز الميزانية أو ملف لا يُقرأ: عندها لا مخبأ.
    المجلدات المخفية تُتخطى عدا .rumh-packages (حزم مثبّتة)،
    والروابط الرمزية للمجلدات تُتبع مرة واحدة لكل هدف حقيقي."""
    if not os.path.isdir(root):
        digest.update(label.encode("utf-8", "surrogateescape") + b"\0absent\0")
        return True
    seen_dirs = set()
    stack = [root]
    found = []
    while stack:
        current = stack.pop()
        real = os.path.realpath(current)
        if real in seen_dirs:
            continue
        seen_dirs.add(real)
        if len(seen_dirs) > _RUN_CACHE_MAX_FILES:
            return False
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name)
        except OSError:
            return False
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=True):
                    if entry.name.startswith(".") \
                            and entry.name != ".rumh-packages":
                        continue
                    stack.append(entry.path)
                elif entry.name.endswith(".rumh") \
                        and entry.is_file(follow_symlinks=True):
                    found.append(entry.path)
                    if len(found) > budget[0]:
                        return False
            except OSError:
                return False
    budget[0] -= len(found)
    for path in sorted(found):
        rel = os.path.relpath(path, root)
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            return False
        digest.update(label.encode("utf-8", "surrogateescape") + b"\0"
                      + rel.encode("utf-8", "surrogateescape")
                      + b"\0" + str(len(data)).encode() + b"\0")
        digest.update(data)
        digest.update(b"\0")
    return True


def _run_cache_exe(source_path: str, opt: str = "-O0"):
    """مسار الملف التنفيذي المخزّن لهذا البرنامج، أو None بلا مخبأ."""
    if os.environ.get("RUMH_NO_CACHE") == "1":
        return None
    source_abs = os.path.abspath(source_path)
    if not os.path.isfile(source_abs):
        # مصدر مفقود: اترك البناء العادي يطبع رسالته العربية كما هي
        return None
    digest = hashlib.sha256()
    digest.update(b"rumh-run-cache-v1\0")
    for value in (source_abs, opt,
                  os.environ.get("RUMH_COMPILER", "selfhost"),
                  _find_cc(), sys.platform):
        digest.update(value.encode("utf-8", "surrogateescape") + b"\0")
    budget = [_RUN_CACHE_MAX_FILES]
    source_dir = os.path.dirname(source_abs)
    cwd = os.getcwd()
    trees = [("source", source_dir)]
    if os.path.realpath(cwd) != os.path.realpath(source_dir):
        trees.append(("cwd", cwd))
    env_std = os.environ.get("RUMH_STDLIB")
    if env_std:
        trees.append(("env-stdlib", env_std))
    trees.append(("stdlib", os.path.join(HERE, "stdlib")))
    trees.append(("converter-stdlib",
                  os.path.join(HERE, "..", "converter", "stdlib")))
    trees.append(("selfhost", os.path.join(HERE, "selfhost")))
    for label, root in trees:
        if not _hash_tree(digest, label, root, budget):
            return None
    for path in (os.path.join(HERE, "rumh_runtime.h"),
                  os.path.join(HERE, "rumhc.py"),
                  _interpreter_path(),
                  os.path.abspath(__file__)):
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            return None
        digest.update(os.path.basename(path).encode(
            "utf-8", "surrogateescape") + b"\0"
                      + str(len(data)).encode() + b"\0")
        digest.update(data)
        digest.update(b"\0")
    return os.path.join(_cache_dir(), "run",
                        "program-" + digest.hexdigest()[:32]
                        + EXE_SUFFIX)


def run_program(source_path: str, args) -> int:
    """rumh run: من المخبأ عند الإصابة، وبناء وتخزين عند الإخفاق.

    الفشل لا يُخزَّن أبداً: أخطاء الصياغة تخرج برسالتها العربية
    كما هي من build، ولا يبقى في المخبأ إلا ملف تنفيذي ناجح."""
    exe = _run_cache_exe(source_path)
    if exe is not None:
        if os.path.isfile(exe) and os.access(exe, os.X_OK):
            return subprocess.run([exe] + list(args)).returncode
        try:
            os.makedirs(os.path.dirname(exe), exist_ok=True)
            tmp_exe = _unique_path(exe, ".tmp")
        except OSError:
            exe = None  # مخبأ غير قابل للكتابة: بناء مؤقت عادي
        else:
            rc = build(source_path, tmp_exe, opt="-O0")
            if rc != 0:
                _unlink_quiet(tmp_exe)
                return rc
            try:
                os.replace(tmp_exe, exe)
            except OSError:
                # سباق/Windows: شغّل المؤقت نفسه ولا تفشل التشغيل
                try:
                    return subprocess.run(
                        [tmp_exe] + list(args)).returncode
                finally:
                    _unlink_quiet(tmp_exe)
            return subprocess.run([exe] + list(args)).returncode
    with tempfile.TemporaryDirectory() as tmp:
        tmp_exe = os.path.join(tmp, "program" + EXE_SUFFIX)
        rc = build(source_path, tmp_exe, opt="-O0")
        if rc != 0:
            return rc
        return subprocess.run([tmp_exe] + list(args)).returncode


def run_tests(target: str = None) -> int:
    """rumh test: المنطق كله في مشغل_اختبارات.rumh (رُمح نفسها):
    اكتشاف بسرد مجلد، بناء بالمترجم الذاتي، تشغيل بناتج أمر، تقرير
    عربي. هنا فقط نبني الأداة ونمرّر لها مسارات المترجم والمكتبة."""
    extra = {}
    try:
        mutarjim = _selfhost_compiler()
    except Exception:
        mutarjim = ""
    if mutarjim:
        extra["RUMH_MUTARJIM"] = mutarjim
    return _run_tool("mushaghghil", "مشغل_اختبارات.rumh",
                     [target or ""], extra_env=extra)


PKG_DIR = ".rumh-packages"


def _parse_manifest(source_dir: str):
    """اقرأ حزمة.rumh: اسم_الحزمة/إصدار_الحزمة/الاعتماديات."""
    path = os.path.join(source_dir, "حزمة.rumh")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    def grab(var):
        m = re.search(r"ضع\s+«([^»]*)»\s+في\s+" + var, text)
        return m.group(1) if m else ""
    deps = []
    m = re.search(r"ضع\s+قائمة\s+فيها\s+(.+?)\s+في\s+الاعتماديات", text)
    if m:
        deps = re.findall(r"«([^»]*)»", m.group(1))
    return {"name": grab("اسم_الحزمة"), "version": grab("إصدار_الحزمة"),
            "deps": deps}


# مصدر حزمة مقبول: مجلد محلي، أو اختصار GitHub «owner/repo»، أو رابط
# https://github.com/owner/repo[.git]، أو رابط git عام
# (https/http/git/ssh/file أو git@host:path). ما عدا ذلك يُرفض قبل
# أن يصل إلى git: بداية بـ«-» (حقن خيارات)، نقل ext::/fd:: وأي
# «::»، مخططات مجهولة، مسافات/تحكم، وبيانات اعتماد داخل الرابط.
_GH_OWNER_RE = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?"
_GH_REPO_RE = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
_GITHUB_URL_RE = re.compile(
    r"https?://(?:www\.)?github\.com/(" + _GH_OWNER_RE + r")/("
    + _GH_REPO_RE + r")(?:\.git)?/?$")
_SHORTHAND_RE = re.compile(
    r"^(" + _GH_OWNER_RE + r")/(" + _GH_REPO_RE + r")(?:\.git)?$")
_SCP_GIT_RE = re.compile(
    r"^git@([A-Za-z0-9][A-Za-z0-9.-]*):([A-Za-z0-9._~/-]+)$")
_URL_SCHEMES = ("https", "http", "git", "ssh", "file")


def _normalize_package_source(source: str):
    """طبّع مصدر حزمة إلى ("git", رابط) أو ("local", مسار مطلق).

    يرفع ValueError برسالة عربية عند مصدر خطير/غير صالح. الاختصار
    owner/repo يصير https://github.com/owner/repo.git ما لم يوجد
    مجلد محلي بهذا المسار فعلاً (سلوك المجلدات القديم محفوظ)."""
    src = (source or "").strip()
    if not src:
        raise ValueError("مصدر الحزمة فارغ.")
    if src.startswith("-"):
        raise ValueError(
            f"مصدر الحزمة مرفوض: «{src}» يبدأ بـ«-» وقد يُقرأ خياراً.")
    if "::" in src:
        raise ValueError(
            f"مصدر الحزمة مرفوض: «{src}» فيه «::» (نقل git خطير "
            "مثل ext::).")
    if any(ord(c) <= 32 or ord(c) == 127 for c in src):
        # مسار محلي بمسافات يبقى مقبولاً إن وُجد فعلاً على القرص
        if os.path.isdir(src):
            return ("local", os.path.abspath(src))
        raise ValueError(
            f"مصدر الحزمة مرفوض: «{src}» فيه مسافة أو حرف تحكم.")
    m = _GITHUB_URL_RE.match(src)
    if m:
        owner, repo = m.group(1), m.group(2)
        if repo.endswith(".git"):
            repo = repo[:-4]
        if repo in (".", "..") or repo.endswith("."):
            raise ValueError(f"اسم مستودع GitHub غير صالح: «{repo}».")
        return ("git", f"https://github.com/{owner}/{repo}.git")
    if re.match(r"https?://(?:www\.)?github\.com/", src):
        raise ValueError(
            f"رابط GitHub غير صالح: «{src}». اكتب "
            "https://github.com/owner/repo أو owner/repo.")
    if "://" in src:
        from urllib.parse import urlsplit
        parts = urlsplit(src)
        if parts.scheme not in _URL_SCHEMES:
            raise ValueError(
                f"مصدر الحزمة مرفوض: مخطط «{parts.scheme}» غير مدعوم؛ "
                "المقبول https/http/git/ssh/file.")
        if parts.username or parts.password:
            raise ValueError(
                "مصدر الحزمة مرفوض: الرابط فيه اسم مستخدم/كلمة سر.")
        if parts.scheme == "file":
            if parts.hostname not in (None, "", "localhost"):
                raise ValueError(
                    "مصدر الحزمة مرفوض: file:// يجب أن يكون محلياً.")
            if not parts.path or parts.path == "/":
                raise ValueError("رابط file:// بلا مسار مستودع.")
            if parts.query or parts.fragment:
                raise ValueError("رابط file:// فيه استعلام/جزء زائد.")
        elif not parts.hostname or not parts.path.strip("/"):
            raise ValueError(f"رابط الحزمة ناقص: «{src}».")
        if ".." in parts.path.split("/"):
            raise ValueError(f"رابط الحزمة فيه «..»: «{src}».")
        return ("git", src)
    m = _SCP_GIT_RE.match(src)
    if m:
        if ".." in m.group(2).split("/"):
            raise ValueError(f"رابط الحزمة فيه «..»: «{src}».")
        return ("git", src)
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", src):
        raise ValueError(
            f"مصدر الحزمة مرفوض: «{src}» ليس مجلداً ولا رابط git "
            "معروفاً.")
    if os.path.isdir(src):
        return ("local", os.path.abspath(src))
    m = _SHORTHAND_RE.match(src)
    if m:
        owner, repo = m.group(1), m.group(2)
        if repo.endswith(".git"):
            repo = repo[:-4]
        if repo in (".", "..") or repo.endswith("."):
            raise ValueError(f"اسم مستودع GitHub غير صالح: «{repo}».")
        return ("git", f"https://github.com/{owner}/{repo}.git")
    return ("local", os.path.abspath(src))


def _package_clone_timeout() -> int:
    try:
        return max(1, int(os.environ.get("RUMH_PACKAGE_TIMEOUT", "120")))
    except ValueError:
        return 120


def _clone_package(url: str, dest: str) -> bool:
    """git clone --depth 1 بمهلة وبلا مطالبة اعتماد؛ True عند النجاح."""
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    timeout = _package_clone_timeout()
    try:
        proc = subprocess.run(
            ["git", "-c", "protocol.ext.allow=never",
             "-c", "protocol.fd.allow=never",
             "clone", "--depth", "1", "--", url, dest],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        print(f"انتهت مهلة جلب الحزمة ({timeout} ثانية) من {url}؛ "
              "راجع الاتصال أو الرابط.", file=sys.stderr)
        return False
    except OSError as exc:
        print(f"لم أستطع تشغيل git لجلب الحزمة: {exc}", file=sys.stderr)
        return False
    if proc.returncode != 0:
        detail = [line for line in proc.stderr.strip().splitlines()
                  if line.strip()]
        fatal = next((line for line in detail
                      if line.startswith("fatal:")), None)
        print(f"لم أستطع جلب الحزمة من git ({url}): "
              f"{fatal or (detail[-1] if detail else 'خطأ مجهول')}",
              file=sys.stderr)
        return False
    return True


def _valid_package_name(name: str) -> bool:
    """اسم حزمة آمن كمجلد داخل .rumh-packages: بلا فواصل مسار/.."""
    return bool(name) and name not in (".", "..") \
        and not name.startswith(("-", ".")) \
        and "/" not in name and "\\" not in name \
        and not any(ord(c) <= 32 or ord(c) == 127 for c in name)


def _install_package(source: str, project: str, seen: set) -> int:
    """ثبّت حزمة من مجلد محلي أو اختصار/رابط git في .rumh-packages."""
    try:
        kind, normalized = _normalize_package_source(source)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    tmp_clone = None
    if kind == "git":
        tmp_clone = tempfile.mkdtemp(prefix="rumh-pkg-")
        if not _clone_package(normalized, tmp_clone):
            shutil.rmtree(tmp_clone, ignore_errors=True)
            return 1
        source_dir = tmp_clone
    else:
        source_dir = normalized
    try:
        manifest = _parse_manifest(source_dir)
        if not manifest or not manifest["name"]:
            print(f"لم أجد بيان حزمة.rumh صالح في {source}",
                  file=sys.stderr)
            return 1
        name = manifest["name"]
        if not _valid_package_name(name):
            print(f"اسم الحزمة في البيان غير صالح/خطير: «{name}».",
                  file=sys.stderr)
            return 1
        if name in seen:
            return 0
        seen.add(name)
        dest = os.path.join(project, PKG_DIR, name)
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.makedirs(dest)
        copied = 0
        for entry in sorted(os.listdir(source_dir)):
            src = os.path.join(source_dir, entry)
            if entry.endswith(".rumh") and os.path.isfile(src):
                shutil.copy2(src, os.path.join(dest, entry))
                copied += 1
        print(f"تثبّتت الحزمة «{name}» {manifest['version']} "
              f"({copied} ملفات) في {PKG_DIR}/{name}")
        for dep in manifest["deps"]:
            # الاعتمادية قد تكون رابطاً/اختصار owner/repo أو مساراً
            # نسبياً داخل الحزمة؛ مجلد نسبي موجود يسبق الاختصار.
            local_dep = os.path.normpath(os.path.join(source_dir, dep))
            if os.path.isdir(local_dep):
                dep_source = local_dep
            else:
                try:
                    dep_kind, _ = _normalize_package_source(dep)
                except ValueError as exc:
                    print(str(exc), file=sys.stderr)
                    return 1
                dep_source = dep if dep_kind == "git" else local_dep
            if _install_package(dep_source, project, seen) != 0:
                return 1
        return 0
    finally:
        if tmp_clone:
            shutil.rmtree(tmp_clone, ignore_errors=True)


PKG_USAGE = ("اكتب: rumh package install "
             "<مجلد|owner/repo|رابط GitHub|رابط git> | list | "
             "remove <الاسم>")


def package_command(rest) -> int:
    if not rest:
        print(PKG_USAGE, file=sys.stderr)
        return 2
    sub, args = rest[0], rest[1:]
    project = os.getcwd()
    if sub == "install":
        if not args:
            print(PKG_USAGE, file=sys.stderr)
            return 2
        return _install_package(args[0], project, set())
    if sub == "list":
        base = os.path.join(project, PKG_DIR)
        names = sorted(os.listdir(base)) if os.path.isdir(base) else []
        if not names:
            print("لا توجد أي حزمة مثبّتة.")
            return 0
        for name in names:
            m = _parse_manifest(os.path.join(base, name)) or {}
            print(f"{name} {m.get('version', '')}".strip())
        return 0
    if sub == "remove":
        if not args:
            print("اكتب: rumh package remove <الاسم>", file=sys.stderr)
            return 2
        if not _valid_package_name(args[0]):
            print(f"اسم الحزمة غير صالح/خطير: «{args[0]}».",
                  file=sys.stderr)
            return 1
        dest = os.path.join(project, PKG_DIR, args[0])
        if not os.path.isdir(dest):
            print(f"الحزمة «{args[0]}» غير مثبّتة.", file=sys.stderr)
            return 1
        shutil.rmtree(dest)
        print(f"حُذفت الحزمة «{args[0]}».")
        return 0
    print(f"أمر حزم مجهول: {sub}", file=sys.stderr)
    return 2


# ---------------------------------------------------------------- المصحّح
# rumh debug program.rumh [--break LINE]... [-- وسائط البرنامج]
# تنفيذ بالمفسّر وخطّافه: التوقف قبل تنفيذ السطر. «خطوة» توقف عند
# التعليمة المنفّذة التالية، بما فيها داخل الدوال والملفات المستوردة
# (step into)، لكن لا داخل مولد/مهمة (ابن fork). سطر «نقطة توقف» في
# المصدر يوقف أيضاً. أسطر --break تخص الملف الرئيسي وحده.
DEBUG_HELP = (
    "أوامر المصحّح:\n"
    "  تابع            كمّل حتى نقطة التوقف التالية أو النهاية\n"
    "  خطوة            نفّذ سطراً واحداً وتوقّف عند التالي\n"
    "  اطبع <اسم>      اعرض قيمة متغير\n"
    "  اعرض <تعبير>    احسب تعبير رُمح واعرضه (مثل: اعرض العدد زائد 1)\n"
    "  المتغيرات       اعرض المتغيرات الظاهرة هنا\n"
    "  مساعدة          هذه المساعدة\n"
    "  اخرج            أوقف البرنامج واخرج من المصحّح")
_DEBUG_HIDDEN = ("وسائط_البرنامج", "آخر_قيمة", "آخر_اسم")


class _Debugger:
    def __init__(self, breakpoints, main_path, source_lines):
        self.breakpoints = set(breakpoints)
        self.main_path = os.path.abspath(main_path)
        self._lines = {self.main_path: source_lines}
        self.stepping = False
        self.disabled = False
        self._in_repl = False

    def _source_line(self, path, number, raw):
        if path and path not in self._lines:
            try:
                with open(path, encoding="utf-8") as fh:
                    self._lines[path] = fh.read().splitlines()
            except OSError:
                self._lines[path] = []
        lines = self._lines.get(path) or []
        if 1 <= number <= len(lines):
            return lines[number - 1].strip()
        return (raw or "").strip()

    def hook(self, interp, nd, env):
        if self.disabled or self._in_repl:
            return
        path = interp.debug_source or self.main_path
        is_main = os.path.abspath(path) == self.main_path
        if not (self.stepping or nd.kind == "breakpoint"
                or (is_main and nd.line in self.breakpoints)):
            return
        self.stepping = False
        where = "" if is_main else f" في {os.path.basename(path)}"
        print(f"توقّف عند السطر {nd.line}{where}: "
              f"{self._source_line(path, nd.line, nd.raw)}")
        self._repl(interp, nd, env)

    def _lookup(self, env, name):
        cur = env
        while cur is not None:
            if name in cur.vars:
                return True, cur.vars[name]
            cur = cur.parent
        return False, None

    def _show_expr(self, interp, env, text):
        if not text:
            print("اكتب: اطبع <اسم> أو اعرض <تعبير>.")
            return
        found, value = self._lookup(env, text)
        if found and " " not in text:
            print(f"{text} = {format_value(value)}")
            return
        try:
            program = Parser(text).parse_program()
            if len(program) != 1 \
                    or program[0].kind != "expr_stmt":
                print("«اعرض» تحتاج إلى تعبير واحد، مثل: اعرض العدد زائد 1.")
                return
            value = interp.evaluate(program[0].args["value"], env)
        except RumhError as exc:
            print(f"لم أستطع عرض «{text}»: {exc.message}")
            return
        except Exception as exc:  # تعبير يغيّر الحالة/ينادي دالة
            print(f"لم أستطع عرض «{text}»: {exc}")
            return
        print(f"{text} = {format_value(value)}")

    def _show_vars(self, env):
        seen = {}
        cur = env
        while cur is not None:
            for name, value in cur.vars.items():
                if name not in seen and name not in _DEBUG_HIDDEN:
                    seen[name] = value
            cur = cur.parent
        if not seen:
            print("لا توجد متغيرات بعد.")
            return
        for name, value in seen.items():
            print(f"  {name} = {format_value(value)}")

    def _repl(self, interp, nd, env):
        self._in_repl = True
        try:
            while True:
                try:
                    command = input("مصحّح> ").strip()
                except EOFError:
                    print("\nانتهت أوامر المصحّح؛ أكمل التنفيذ "
                          "بلا توقف.")
                    self.disabled = True
                    return
                except KeyboardInterrupt:
                    print()
                    raise DebugQuit()
                if not command:
                    continue
                head, _, rest = command.partition(" ")
                rest = rest.strip()
                if head in ("تابع", "متابعة", "continue", "c"):
                    return
                if head in ("خطوة", "step", "s"):
                    self.stepping = True
                    return
                if head in ("اطبع", "اعرض", "print", "p"):
                    self._show_expr(interp, env, rest)
                elif head in ("المتغيرات", "متغيرات", "vars"):
                    self._show_vars(env)
                elif head in ("مساعدة", ":مساعدة", "help"):
                    print(DEBUG_HELP)
                elif head in ("اخرج", "خروج", "quit", "q"):
                    raise DebugQuit()
                else:
                    print(f"أمر مصحّح مجهول: «{head}». "
                          "اكتب «مساعدة».")
        finally:
            self._in_repl = False


def debug_command(rest) -> int:
    if not rest:
        print("اكتب: rumh debug program.rumh [--break رقم_السطر]...",
              file=sys.stderr)
        return 2
    source_path = rest[0]
    breakpoints = []
    program_args = []
    i = 1
    while i < len(rest):
        arg = rest[i]
        if arg == "--":
            program_args = rest[i + 1:]
            break
        if arg == "--break" and i + 1 < len(rest):
            value = rest[i + 1]
            i += 2
        elif arg.startswith("--break="):
            value = arg[len("--break="):]
            i += 1
        else:
            print(f"خيار مصحّح مجهول: {arg}. اكتب: rumh debug "
                  "program.rumh [--break رقم_السطر]...",
                  file=sys.stderr)
            return 2
        for piece in value.split(","):
            try:
                number = int(piece)
            except ValueError:
                number = 0
            if number < 1:
                print(f"رقم سطر نقطة التوقف غير صالح: «{piece}».",
                      file=sys.stderr)
                return 2
            breakpoints.append(number)
    try:
        with open(source_path, encoding="utf-8") as fh:
            source = fh.read()
    except OSError as exc:
        print(f"لم أستطع قراءة الملف: {exc}", file=sys.stderr)
        return 1
    lines = source.splitlines()
    for number in breakpoints:
        if number > len(lines):
            print(f"تنبيه: السطر {number} خارج الملف "
                  f"({len(lines)} أسطر)؛ لن يتوقف.",
                  file=sys.stderr)
    debugger = _Debugger(breakpoints, source_path, lines)
    interp = Interpreter(
        base_dir=os.path.dirname(os.path.abspath(source_path)),
        program_args=program_args, debug_hook=debugger.hook)
    interp.debug_source = os.path.abspath(source_path)
    print(f"مصحّح رُمح: {source_path} — التوقف قبل تنفيذ السطر. "
          "اكتب «مساعدة» عند التوقف.")
    if breakpoints:
        print("نقاط التوقف: "
              + "، ".join(str(n) for n in sorted(set(breakpoints))))
    elif not any(line.strip().rstrip(".") == "نقطة توقف"
                 for line in lines):
        print("لا توجد أي نقطة توقف؛ أضف --break رقم_السطر أو سطر "
              "«نقطة توقف» في المصدر، وإلا سيعمل البرنامج "
              "حتى يكمل.")
    try:
        interp.run(source)
    except DebugQuit:
        print("خرجتي من المصحّح؛ توقّف البرنامج.")
        return 0
    except RumhError as exc:
        print(exc.format(), file=sys.stderr)
        return 1
    except SystemExit as exc:
        return int(exc.code or 0)
    print("اكتمل البرنامج.")
    return 0


OPENERS = ("إذا", "لكل", "كرر", "طالما", "دالة", "حاول", "صنف", "خادم",
           "طابق")
REPL_KEYWORDS = (
    "ضع اطبع إذا وإلا إذن لكل من إلى في كرر مرات طالما نهاية الشرط "
    "التكرار الدالة دالة تأخذ أرجع حاول وإذا وقع خطأ المحاولة صنف عنده "
    "جديد يرث اسأل وضع الجواب قائمة فيها بطاقة ثم زائد ناقص مضروب "
    "مقسوم أكبر أصغر يساوي مختلف صحيح خطأ لاشيء استعمل مكتبة استورد "
    "ملف باسم خادم آمن على المنفذ بشهادة ومفتاح عند طلب أرجع صفحة عنوانها طول مجموع "
    "تقريب مطلق اخرج تابع زد نقص بمقدار اخرج :مساعدة").split()
REPL_HELP = (
    "أوامر الوضع التفاعلي:\n"
    "  :مساعدة   هذه المساعدة\n"
    "  اخرج      الخروج\n"
    "اكتب تعليمات رُمح سطراً سطراً؛ الكتل (إذا/لكل/دالة...) تكمل "
    "بموجّه «...» حتى «نهاية ...».\n"
    "لصق عدة أسطر يعمل: تُنفَّذ بالترتيب. Tab يكمل الكلمات المفتاحية "
    "والأسماء المعرّفة، والسجل يتحفظ في ~/.rumh_history "
    "(أو RUMH_HISTORY).")


def _repl_setup(interp) -> str:
    """سجل محفوظ وإكمال Tab بالكلمات المفتاحية والأسماء المعرّفة."""
    history = os.environ.get(
        "RUMH_HISTORY",
        os.path.join(os.path.expanduser("~"), ".rumh_history"))
    try:
        import readline
    except ImportError:
        return history
    try:
        readline.read_history_file(history)
    except (OSError, IOError):
        pass
    readline.set_history_length(1000)

    def completer(text, state):
        names = list(REPL_KEYWORDS)
        try:
            names += list(interp.globals.vars)
        except Exception:
            pass
        matches = [w for w in dict.fromkeys(names)
                   if w.startswith(text)]
        return matches[state] if state < len(matches) else None

    readline.set_completer(completer)
    readline.set_completer_delims(" \t\n")
    try:
        readline.parse_and_bind("tab: complete")
    except Exception:
        pass
    return history


def _repl_save_history(history: str) -> None:
    try:
        import readline
        readline.write_history_file(history)
    except Exception:
        pass


def repl() -> int:
    """وضع تفاعلي: سطر بسطر، بيئة محفوظة، كتل متعددة الأسطر،
    سجل محفوظ، إكمال Tab، وأمر :مساعدة. لصق عدة أسطر يُنفَّذ
    بالترتيب لأن كل سطر يُقرأ ويُعالج وحده."""
    interp = Interpreter()
    history = _repl_setup(interp)
    print("رُمح RUMH — وضع تفاعلي. اكتب «:مساعدة» للمساعدة "
          "و«اخرج» للخروج.")
    buffer = []
    depth = 0
    dot_mode = False
    incomplete_endings = ("في", "من", "إلى", "ثم", "و", "عند", "تأخذ",
                          "إذن", "أو", "زائد", "ناقص")
    while True:
        try:
            line = input("... " if buffer else "رُمح> ")
        except EOFError:
            print()
            _repl_save_history(history)
            return 0
        except KeyboardInterrupt:
            print()
            buffer, depth = [], 0
            continue
        if line.strip() and not sys.stdin.isatty():
            # الإدخال الموجّه/الملصق لا يمر بـreadline، فنسجّله يدوياً
            try:
                import readline
                readline.add_history(line)
            except Exception:
                pass
        stripped = line.strip()
        if not buffer and stripped in ("اخرج", "خروج", "quit", "exit"):
            _repl_save_history(history)
            return 0
        if not buffer and stripped in (":مساعدة", "مساعدة", ":help"):
            print(REPL_HELP)
            continue
        if not stripped and not buffer:
            continue
        buffer.append(line)
        first = stripped.split()[0] if stripped.split() else ""
        if first in OPENERS:
            depth += 1
        elif stripped.startswith("نهاية"):
            depth -= 1
        if depth > 0:
            continue
        # أسلوب الرسالة: جملة تنتهي بنقطة وقد تمتد على أسطر؛
        # بعد أول جملة منقّطة نجمع حتى النقطة، وسطر ينتهي
        # برابط ناقص (في/من/ثم...) يُجمَع أيضاً قبل أي نقطة.
        if stripped.endswith("."):
            dot_mode = True
        elif dot_mode or (stripped.split()
                          and stripped.split()[-1] in incomplete_endings):
            continue
        source = "\n".join(buffer)
        buffer, depth = [], 0
        try:
            program = Parser(source).parse_program()
            for stmt in program:
                if stmt.kind == "expr_stmt":
                    value = interp.evaluate(stmt.args["value"],
                                            interp.globals)
                    if value is not None:
                        print(format_value(value))
                else:
                    interp.exec_stmt(stmt, interp.globals)
        except RumhError as exc:
            print(exc.format(), file=sys.stderr)
        except Exception as exc:  # _Return/_Break من سطر وحيد
            print(f"خطأ: {exc}", file=sys.stderr)


def _force_utf8():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# --- تلوين الصياغة (2.12.6): كل نوع كلمة بلونه ---
_HL_KEYWORDS = set("إذا إن لو لولا لكل كل طالما ما دام كرر دالة صنف نهاية إذن فإذن وإلا حاول وإذا وقع خطأ طابق عندما أرجع اخرج تابع صحيح خطأ لاشيء استورد استعمل مكتبة ملف إلى الكمبيوتر وشكراً ملاحظة أريد أن".split())
_HL_VERBS = set("اطبع اجعل ضع أضف احذف استدعِ استدع ناد اسأل زد نقص رتب اعكس احفظ خزّن اقرأ اكتب أرسل اجلب حلّل حوّل قسّم اجمع استبدل أنشئ استخرج انتظر أنهِ أعط قم أخطئ عرّف".split())
_HL_CONNECT = set("في من إلى على عن ثم و أو هي هو باسم بقيمة عند لأجل إلا بل لكن بين على الأقل الأكثر زائد ناقص مضروب مقسوم أكبر أصغر يساوي مختلف يحتوي لي من فضلك أولاً أخيراً بعد ذلك".split())
_HL_ANSI = {"keyword": "35", "verb": "34", "name": "36", "number": "33",
            "string": "32", "punct": "90", "comment": "90", "connect": "31",
            "template": "93"}
_HL_CSS = {"keyword": "#c792ea", "verb": "#82aaff", "name": "#7fdbca",
           "number": "#ffcb6b", "string": "#c3e88d", "punct": "#546e7a",
           "comment": "#546e7a", "connect": "#f07178", "template": "#ffeb95"}
_HL_LEGEND = [("keyword", "كلمات مفتاحية"), ("verb", "أفعال وأوامر"),
              ("name", "أسماء"), ("number", "أعداد"), ("string", "نصوص"),
              ("connect", "روابط وحروف"), ("punct", "علامات وفواصل"),
              ("comment", "تعليقات"), ("template", "قالب داخل نص")]
_HL_TOKEN = re.compile(
    r"(?P<comment>ملاحظة:.*$)"
    r"|(?P<string>«[^»]*»)"
    r"|(?P<number>\d+(?:\.\d+)?)"
    r"|(?P<punct>[.،:؛؟!(){}\[\]«»\-+*/=<>])"
    r"|(?P<word>[^\s.،:؛؟!(){}\[\]«»\-+*/=<>]+)"
    r"|(?P<space>\s+)", re.M)


def _hl_class(word):
    w = word.strip("ًٌٍَُِّْ")
    if w in _HL_KEYWORDS:
        return "keyword"
    if w in _HL_VERBS:
        return "verb"
    if w in _HL_CONNECT:
        return "connect"
    return "name"


def _hl_tokens(source):
    for m in _HL_TOKEN.finditer(source):
        kind = m.lastgroup
        text = m.group()
        if kind == "word":
            kind = _hl_class(text)
        if kind == "string":
            # قالب {الاسم} داخل النص بلون آخر
            pos = 0
            for tm in re.finditer(r"\{[^{}]*\}", text):
                if tm.start() > pos:
                    yield "string", text[pos:tm.start()]
                yield "template", tm.group()
                pos = tm.end()
            if pos < len(text):
                yield "string", text[pos:]
            continue
        yield kind, text


def highlight_ansi(source):
    out = []
    for kind, text in _hl_tokens(source):
        if kind == "space":
            out.append(text)
        else:
            out.append(f"\033[{_HL_ANSI[kind]}m{text}\033[0m")
    return "".join(out)


def highlight_html(source, title="رُمح"):
    import html as _html
    body = []
    for kind, text in _hl_tokens(source):
        if kind == "space":
            body.append(_html.escape(text))
        else:
            body.append(f'<span class="rumh-{kind}">'
                        f'{_html.escape(text)}</span>')
    css = "\n".join(f".rumh-{k}{{color:{v}}}" for k, v in _HL_CSS.items())
    legend = " ".join(
        f'<span class="rumh-{k}">■</span> {label}'
        for k, label in _HL_LEGEND)
    return ("<!DOCTYPE html>\n<html lang=\"ar\" dir=\"rtl\"><head>"
            "<meta charset=\"utf-8\">"
            f"<title>{_html.escape(title)}</title><style>"
            "body{background:#0d1117;color:#e6edf3;font-family:monospace}"
            "pre{font-size:16px;line-height:1.9;text-align:right}\n"
            + css + "</style></head><body>"
            f"<p>{legend}</p><pre>" + "".join(body) +
            "</pre></body></html>\n")


def _color_enabled(stream=None):
    if os.environ.get("NO_COLOR") is not None:
        return False
    if os.environ.get("RUMH_COLOR") == "1":
        return True
    stream = stream or sys.stdout
    return bool(getattr(stream, "isatty", lambda: False)())


def highlight_command(rest):
    if not rest:
        print("اكتب: rumh highlight program.rumh [--html] [--legend]",
              file=sys.stderr)
        return 2
    path = rest[0]
    file_error = _source_file_error(path)
    if file_error:
        print(file_error, file=sys.stderr)
        return 1
    with open(path, encoding="utf-8-sig") as fh:
        source = fh.read()
    if "--html" in rest[1:]:
        sys.stdout.write(highlight_html(source, os.path.basename(path)))
        return 0
    if "--legend" in rest[1:] or "دليل" in rest[1:]:
        for kind, label in _HL_LEGEND:
            sample = f"\033[{_HL_ANSI[kind]}m■\033[0m" \
                if _color_enabled() else "■"
            print(f"{sample} {label}")
    if _color_enabled() or "--color" in rest[1:]:
        sys.stdout.write(highlight_ansi(source))
    else:
        sys.stdout.write(source)
    if not source.endswith("\n"):
        sys.stdout.write("\n")
    return 0


def main(argv=None) -> int:
    _ensure_utf8_filesystem(argv)
    _force_utf8()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print("رُمح RUMH — لغة برمجة عربية أصلية\n"
              "الاستعمال:\n"
              "  rumh build program.rumh [-o program] [--static] "
              "[--rumhc|--selfhost]\n"
              "  rumh run program.rumh\n"
              "  rumh format program.rumh [--stdout]\n"
              "  rumh check program.rumh\n"
              "  rumh highlight program.rumh [--html] [--legend]\n"
              "  rumh test [مجلد|ملف اختبار]\n"
              "  rumh package install "
              "<مجلد|owner/repo|رابط GitHub|رابط git> | list | "
              "remove <الاسم>\n"
              "  rumh debug program.rumh [--break رقم_السطر]...\n"
              "  rumh repl\n"
              "  rumh version")
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "repl":
        return repl()
    if cmd in ("version", "--version", "-v"):
        print(f"رُمح RUMH {__version__}")
        return 0
    if cmd in ("doctor", "طبيب", "فحص"):
        cc = _find_cc()
        print(f"رُمح RUMH {__version__}")
        print(f"Python (أداة بناء فقط): {sys.version.split()[0]}")
        found = shutil.which(cc)
        if found:
            print(f"مترجم C ‏({cc}): موجود في {found}")
        else:
            hint = ("ثبّت MSYS2 وحزمة mingw-w64-x86_64-gcc"
                    if IS_WINDOWS else "sudo apt install gcc")
            print(f"مترجم C ‏({cc}): غير موجود — ثبّت gcc "
                  f"({hint}) لبناء ملفات أصلية")
        stdlib = os.path.join(HERE, "stdlib")
        print("المكتبة القياسية: "
              + ("موجودة" if os.path.isdir(stdlib) else "ناقصة!"))
        if sys.platform.startswith("linux"):
            plat = " (Linux مدعومة أساساً)"
        elif IS_WINDOWS:
            plat = " (Windows مدعومة؛ حدودها في docs/ويندوز.md)"
        else:
            plat = " (تجريبية، Linux وWindows هما المدعومتان)"
        print("المنصة: " + sys.platform + plat)
        return 0 if found else 1
    if cmd == "build":
        if not rest:
            print("اكتب: rumh build program.rumh", file=sys.stderr)
            return 2
        source = rest[0]
        output = None
        static = False
        emit_c = None
        compiler = None
        opt = "-O2"
        i = 1
        while i < len(rest):
            if rest[i] == "-o" and i + 1 < len(rest):
                output = rest[i + 1]
                i += 2
            elif rest[i] == "--static":
                static = True
                i += 1
            elif rest[i] == "--rumhc":
                compiler = "rumhc"
                i += 1
            elif rest[i] == "--selfhost":
                compiler = "selfhost-only"
                i += 1
            elif rest[i] == "--emit-c" and i + 1 < len(rest):
                emit_c = rest[i + 1]
                i += 2
            elif rest[i] in ("-O0", "-O1", "-O2", "-O3"):
                # برامج ضخمة (المنفّذ الذاتي) قد تقتل cc1 ذاكرةً عند
                # -O2؛ -O1 أخف بناءً وبنفس السلوك.
                opt = rest[i]
                i += 1
            else:
                print(f"خيار مجهول: {rest[i]}", file=sys.stderr)
                return 2
        output = output or os.path.splitext(os.path.basename(source))[0]
        if IS_WINDOWS and not output.lower().endswith(".exe"):
            output += ".exe"
        rc = build(source, output, static=static, emit_c=emit_c,
                   compiler=compiler, opt=opt)
        if rc == 0:
            print(f"تم: {output} (ملف تنفيذي أصلي، بلا Python وقت التشغيل)")
        return rc
    if cmd == "format":
        if not rest:
            print("اكتب: rumh format program.rumh [--stdout]",
                  file=sys.stderr)
            return 2
        file_error = _source_file_error(rest[0])
        if file_error:
            print(file_error, file=sys.stderr)
            return 1
        source = os.path.abspath(rest[0])
        if "--stdout" in rest[1:]:
            return _run_tool("munassiq", "منسق.rumh", [source])
        rc = _run_tool("munassiq", "منسق.rumh", [source, source])
        if rc == 0:
            print(f"تم التنسيق: {rest[0]}")
        return rc
    if cmd == "check":
        if not rest:
            print("اكتب: rumh check program.rumh", file=sys.stderr)
            return 2
        file_error = _source_file_error(rest[0])
        if file_error:
            print(file_error, file=sys.stderr)
            return 2
        return _run_tool("mudaqqiq", "مدقق.rumh",
                         [os.path.abspath(rest[0])])
    if cmd in ("highlight", "تلوين"):
        return highlight_command(rest)
    if cmd == "test":
        return run_tests(rest[0] if rest else None)
    if cmd == "package":
        return package_command(rest)
    if cmd == "debug":
        if rest:
            file_error = _source_file_error(rest[0])
            if file_error:
                print(file_error, file=sys.stderr)
                return 1
        return debug_command(rest)
    if cmd == "run":
        if not rest:
            print("اكتب: rumh run program.rumh", file=sys.stderr)
            return 2
        return run_program(rest[0], rest[1:])
    print(f"أمر مجهول: {cmd}. جرّب: rumh help", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
