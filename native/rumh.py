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
from rumh_interpreter import (Interpreter, Parser, RumhError, __version__,
                              format_value)  # noqa: E402


def _cc(c_path: str, output: str, static: bool = False) -> int:
    cmd = [os.environ.get("CC", "cc"), "-O2", "-std=gnu11"]
    if static:
        cmd.append("-static")
    cmd += ["-o", output, c_path, "-lm", "-ldl"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
    return proc.returncode


def _selfhost_compiler() -> str:
    """ابنِ مترجم رُمح الذاتي مرة بـrumhc وخزّنه؛ أعد مساره أو ''."""
    sources = [os.path.join(HERE, "selfhost", "مترجم.rumh"),
               os.path.join(HERE, "selfhost", "شجرة.rumh"),
               os.path.join(HERE, "rumh_runtime.h"),
               os.path.join(HERE, "rumhc.py")]
    digest = hashlib.sha256()
    for path in sources:
        with open(path, "rb") as fh:
            digest.update(fh.read())
    cache = os.environ.get(
        "RUMH_CACHE",
        os.path.join(os.path.expanduser("~"), ".cache", "rumh"))
    os.makedirs(cache, exist_ok=True)
    exe = os.path.join(cache, "mutarjim-" + digest.hexdigest()[:16])
    if os.path.isfile(exe) and os.access(exe, os.X_OK):
        return exe
    with open(sources[0], encoding="utf-8") as fh:
        source = fh.read()
    c_code = Compiler().compile(
        source, base_dir=os.path.join(HERE, "selfhost"))
    c_path = exe + ".c"
    with open(c_path, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    tmp_exe = exe + ".tmp"
    if _cc(c_path, tmp_exe) != 0:
        return ""
    os.replace(tmp_exe, exe)
    os.unlink(c_path)
    return exe


def _rumh_tool(name: str, source_rel: str) -> str:
    """ابنِ أداة رُمح (منسق/مدقق) مرة بـrumhc وخزّنها؛ أعد مسارها أو ''."""
    sources = [os.path.join(HERE, "selfhost", source_rel),
               os.path.join(HERE, "selfhost", "شجرة.rumh"),
               os.path.join(HERE, "rumh_runtime.h"),
               os.path.join(HERE, "rumhc.py")]
    digest = hashlib.sha256()
    for path in sources:
        with open(path, "rb") as fh:
            digest.update(fh.read())
    cache = os.environ.get(
        "RUMH_CACHE",
        os.path.join(os.path.expanduser("~"), ".cache", "rumh"))
    os.makedirs(cache, exist_ok=True)
    exe = os.path.join(cache, name + "-" + digest.hexdigest()[:16])
    if os.path.isfile(exe) and os.access(exe, os.X_OK):
        return exe
    with open(sources[0], encoding="utf-8") as fh:
        source = fh.read()
    c_code = Compiler().compile(
        source, base_dir=os.path.join(HERE, "selfhost"))
    c_path = exe + ".c"
    with open(c_path, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    tmp_exe = exe + ".tmp"
    if _cc(c_path, tmp_exe) != 0:
        return ""
    os.replace(tmp_exe, exe)
    os.unlink(c_path)
    return exe


def _run_tool(name: str, source_rel: str, args, extra_env=None) -> int:
    try:
        exe = _rumh_tool(name, source_rel)
    except Exception as exc:
        print(f"ما قدرتش نبني أداة رُمح: {exc}", file=sys.stderr)
        return 1
    if not exe:
        print("ما قدرتش نبني أداة رُمح.", file=sys.stderr)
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


def _build_selfhost(source_path: str, c_path: str) -> bool:
    """ترجم بمترجم رُمح الذاتي؛ True عند النجاح."""
    try:
        mutarjim = _selfhost_compiler()
    except Exception:
        return False
    if not mutarjim:
        return False
    env = dict(os.environ)
    env.setdefault("RUMH_STDLIB", os.path.join(HERE, "stdlib"))
    proc = subprocess.run(
        [mutarjim, os.path.abspath(source_path), os.path.abspath(c_path),
         os.path.join(HERE, "rumh_runtime.h")],
        capture_output=True, text=True, env=env,
        cwd=os.path.dirname(os.path.abspath(source_path)) or ".")
    if proc.returncode != 0 or "خطأ" in proc.stdout:
        # أظهر أخطاء المترجم الذاتي نفسها (أرقام أسطر عربية)
        for text in (proc.stdout, proc.stderr):
            if text.strip():
                print(text.strip(), file=sys.stderr)
        return False
    return os.path.isfile(c_path) and os.path.getsize(c_path) > 0


def build(source_path: str, output: str, static: bool = False,
          emit_c: str = None, compiler: str = None) -> int:
    compiler = compiler or os.environ.get("RUMH_COMPILER", "selfhost")
    c_path = emit_c or (output + ".c")
    if compiler != "rumhc":
        if _build_selfhost(source_path, c_path):
            rc = _cc(c_path, output, static)
            if rc == 0:
                if not emit_c:
                    os.unlink(c_path)
                return 0
            print("مترجم رُمح الذاتي ولّد C ما تبناش؛ "
                  "كنرجع لـrumhc.", file=sys.stderr)
        else:
            print("مترجم رُمح الذاتي ما قدرش يترجم هاد البرنامج؛ "
                  "كنرجع لـrumhc.", file=sys.stderr)
        if compiler == "selfhost-only":
            return 1
    try:
        with open(source_path, encoding="utf-8") as fh:
            source = fh.read()
    except OSError as exc:
        print(f"ما قدرتش نقرا الملف: {exc}", file=sys.stderr)
        return 1
    try:
        c_code = Compiler().compile(
            source,
            base_dir=os.path.dirname(os.path.abspath(source_path)))
    except RumhError as exc:
        print(f"خطأ في السطر {exc.line}: {exc.message}", file=sys.stderr)
        if exc.source_line:
            print(f"  {exc.source_line}", file=sys.stderr)
        return 1
    with open(c_path, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    rc = _cc(c_path, output, static)
    if rc == 0 and not emit_c:
        os.unlink(c_path)
    return rc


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


def _install_package(source: str, project: str, seen: set) -> int:
    """ثبّت حزمة من مجلد محلي أو رابط git في .rumh-packages."""
    tmp_clone = None
    if re.match(r"(https?://|git@)", source):
        tmp_clone = tempfile.mkdtemp(prefix="rumh-pkg-")
        proc = subprocess.run(
            ["git", "clone", "--depth", "1", source, tmp_clone],
            capture_output=True, text=True)
        if proc.returncode != 0:
            print(f"ما قدرتش نجيب الحزمة من git: {proc.stderr.strip()}",
                  file=sys.stderr)
            shutil.rmtree(tmp_clone, ignore_errors=True)
            return 1
        source_dir = tmp_clone
    else:
        source_dir = os.path.abspath(source)
    try:
        manifest = _parse_manifest(source_dir)
        if not manifest or not manifest["name"]:
            print(f"ما لقيتش بيان حزمة.rumh صالح في {source}",
                  file=sys.stderr)
            return 1
        name = manifest["name"]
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
            dep_source = dep if re.match(r"(https?://|git@)", dep) \
                else os.path.normpath(os.path.join(source_dir, dep))
            if _install_package(dep_source, project, seen) != 0:
                return 1
        return 0
    finally:
        if tmp_clone:
            shutil.rmtree(tmp_clone, ignore_errors=True)


def package_command(rest) -> int:
    if not rest:
        print("اكتب: rumh package install <مجلد|رابط git> | list | "
              "remove <الاسم>", file=sys.stderr)
        return 2
    sub, args = rest[0], rest[1:]
    project = os.getcwd()
    if sub == "install":
        if not args:
            print("اكتب: rumh package install <مجلد|رابط git>",
                  file=sys.stderr)
            return 2
        return _install_package(args[0], project, set())
    if sub == "list":
        base = os.path.join(project, PKG_DIR)
        names = sorted(os.listdir(base)) if os.path.isdir(base) else []
        if not names:
            print("ما كاينة حتى حزمة مثبّتة.")
            return 0
        for name in names:
            m = _parse_manifest(os.path.join(base, name)) or {}
            print(f"{name} {m.get('version', '')}".strip())
        return 0
    if sub == "remove":
        if not args:
            print("اكتب: rumh package remove <الاسم>", file=sys.stderr)
            return 2
        dest = os.path.join(project, PKG_DIR, args[0])
        if not os.path.isdir(dest):
            print(f"الحزمة «{args[0]}» ما مثبّتاش.", file=sys.stderr)
            return 1
        shutil.rmtree(dest)
        print(f"تحذفت الحزمة «{args[0]}».")
        return 0
    print(f"أمر حزم مجهول: {sub}", file=sys.stderr)
    return 2


OPENERS = ("إذا", "لكل", "كرر", "طالما", "دالة", "حاول", "صنف", "خادم",
           "طابق")
REPL_KEYWORDS = (
    "ضع اطبع إذا وإلا إذن لكل من إلى في كرر مرات طالما نهاية الشرط "
    "التكرار الدالة دالة تأخذ أرجع حاول وإذا وقع خطأ المحاولة صنف عنده "
    "جديد يرث اسأل وضع الجواب قائمة فيها بطاقة ثم زائد ناقص مضروب "
    "مقسوم أكبر أصغر يساوي مختلف صحيح خطأ لاشيء استعمل مكتبة استورد "
    "ملف باسم خادم على المنفذ عند طلب أرجع صفحة عنوانها طول مجموع "
    "تقريب مطلق اخرج تابع زد نقص بمقدار اخرج :مساعدة").split()
REPL_HELP = (
    "أوامر الوضع التفاعلي:\n"
    "  :مساعدة   هاد المساعدة\n"
    "  اخرج      الخروج\n"
    "اكتب تعليمات رُمح سطراً سطراً؛ الكتل (إذا/لكل/دالة...) تكمل "
    "بموجّه «...» حتى «نهاية ...».\n"
    "لصق عدة أسطر يخدم: تُنفَّذ بالترتيب. Tab يكمل الكلمات المفتاحية "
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


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print("رُمح RUMH — لغة برمجة عربية أصلية\n"
              "الاستعمال:\n"
              "  rumh build program.rumh [-o program] [--static] "
              "[--rumhc|--selfhost]\n"
              "  rumh run program.rumh\n"
              "  rumh format program.rumh [--stdout]\n"
              "  rumh check program.rumh\n"
              "  rumh test [مجلد|ملف اختبار]\n"
              "  rumh package install <مجلد|رابط git> | list | "
              "remove <الاسم>\n"
              "  rumh repl\n"
              "  rumh version")
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "repl":
        return repl()
    if cmd in ("version", "--version", "-v"):
        print(f"رُمح RUMH {__version__}")
        return 0
    if cmd == "build":
        if not rest:
            print("اكتب: rumh build program.rumh", file=sys.stderr)
            return 2
        source = rest[0]
        output = None
        static = False
        emit_c = None
        compiler = None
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
            else:
                print(f"خيار مجهول: {rest[i]}", file=sys.stderr)
                return 2
        output = output or os.path.splitext(os.path.basename(source))[0]
        rc = build(source, output, static=static, emit_c=emit_c,
                   compiler=compiler)
        if rc == 0:
            print(f"تم: {output} (ملف تنفيذي أصلي، بلا Python وقت التشغيل)")
        return rc
    if cmd == "format":
        if not rest:
            print("اكتب: rumh format program.rumh [--stdout]",
                  file=sys.stderr)
            return 2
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
        return _run_tool("mudaqqiq", "مدقق.rumh",
                         [os.path.abspath(rest[0])])
    if cmd == "test":
        return run_tests(rest[0] if rest else None)
    if cmd == "package":
        return package_command(rest)
    if cmd == "run":
        if not rest:
            print("اكتب: rumh run program.rumh", file=sys.stderr)
            return 2
        source = rest[0]
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "program")
            rc = build(source, exe)
            if rc != 0:
                return rc
            proc = subprocess.run([exe] + rest[1:])
            return proc.returncode
    print(f"أمر مجهول: {cmd}. جرّب: rumh help", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
