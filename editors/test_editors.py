#!/usr/bin/env python3
"""اختبارات ملفات محررات رُمح: JSON وXML وYAML وبنية VSIX وتغطية الكلمات.

التشغيل:  python3 editors/test_editors.py
يخرج برمز 0 عند نجاح الكل، ويطبع نتيجة كل فحص بلا تجميل.
"""

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import generate  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok))
    print(f"{'نجح' if ok else 'فشل'}: {name}"
          + (f" — {detail}" if detail else ""))


def load_json(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as fh:
        return json.load(fh)


def run_rumh(source):
    """يترجم مصدر رُمح أصلياً بـrumhc ويشغّله؛ يعيد (رمز، ناتج، خطأ)."""
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "prog.rumh")
        exe = os.path.join(tmp, "prog")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(source)
        build = subprocess.run(
            [sys.executable, os.path.join(ROOT, "native", "rumhc.py"),
             src, "-o", exe],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=120)
        if build.returncode != 0:
            return build.returncode, build.stdout, build.stderr
        run = subprocess.run(
            [exe], capture_output=True, text=True, encoding="utf-8",
            errors="replace", cwd=tmp, timeout=60)
        return run.returncode, run.stdout, run.stderr


def expand_snippet(body):
    """يوسّع مقتطف VS Code بقيمه الافتراضية كما يقبلها المبتدئ بـTab."""
    text = "\n".join(body) + "\n"
    defaults = {}

    def keep(match):
        defaults[match.group(1)] = match.group(2)
        return match.group(2)

    text = re.sub(r"\$\{(\d+):([^}]*)\}", keep, text)
    return re.sub(r"\$(\d+)",
                  lambda m: defaults.get(m.group(1), ""), text)


def main():
    rules = generate.read_highlight_rules()
    groups = generate.dedupe_by_priority(rules)
    all_words = (groups["keywords"] + groups["constants"]
                 + groups["verbs"] + groups["connect"])

    # 1) كل ملفات JSON صالحة
    json_files = [
        "vscode/package.json",
        "vscode/language-configuration.json",
        "vscode/snippets/rumh.json",
        "vscode/syntaxes/rumh.tmLanguage.json",
        "textmate/rumh.tmLanguage.json",
    ]
    parsed = {}
    for rel in json_files:
        try:
            parsed[rel] = load_json(rel)
            check(f"JSON صالح: {rel}", True)
        except Exception as exc:
            check(f"JSON صالح: {rel}", False, str(exc))

    # 2) grammar VS Code وTextMate متطابقتان وتغطيان كل الكلمات
    with open(os.path.join(HERE, json_files[3]), encoding="utf-8") as fh:
        grammar_text = fh.read()
    with open(os.path.join(HERE, json_files[4]), encoding="utf-8") as fh:
        check("قواعد TextMate تطابق قواعد VS Code",
              fh.read() == grammar_text)
    missing = [w for w in all_words if w not in grammar_text]
    check(f"قواعد TextMate تغطي كل الكلمات ({len(all_words)})",
          not missing, f"ناقص: {missing}" if missing else "")

    # 3) package.json: لغة وامتداد وأوامر وألوان من _HL_CSS
    package = parsed.get("vscode/package.json", {})
    contributes = package.get("contributes", {})
    languages = contributes.get("languages", [{}])
    check("package.json يعرّف لغة rumh بامتداد .rumh",
          languages[0].get("id") == "rumh"
          and ".rumh" in languages[0].get("extensions", []))
    commands = [c["command"] for c in contributes.get("commands", [])]
    check("package.json فيه الأوامر الخمسة",
          commands == ["rumh.run", "rumh.build", "rumh.check",
                       "rumh.format", "rumh.doctor"], str(commands))
    defaults = contributes.get("configurationDefaults", {})
    token_rules = (defaults.get("editor.tokenColorCustomizations", {})
                   .get("textMateRules", []))
    colors = {r["settings"]["foreground"] for r in token_rules}
    check("ألوان VS Code هي ألوان _HL_CSS نفسها",
          colors == set(rules["_HL_CSS"].values()), str(sorted(colors)))

    # 4) Kate XML صالح ويغطي الكلمات
    try:
        kate = ET.parse(os.path.join(HERE, "kate", "rumh.xml"))
        items = {e.text for e in kate.getroot().iter("item")}
        missing = [w for w in all_words if w not in items]
        check("Kate XML صالح ويغطي كل الكلمات", not missing,
              f"ناقص: {missing}" if missing else f"{len(items)} كلمة")
    except Exception as exc:
        check("Kate XML صالح ويغطي كل الكلمات", False, str(exc))

    # 5) Sublime YAML صالح ويغطي الكلمات
    try:
        import yaml
        with open(os.path.join(HERE, "sublime", "RUMH.sublime-syntax"),
                  encoding="utf-8") as fh:
            sublime_text = fh.read()
        doc = yaml.safe_load(sublime_text)
        missing = [w for w in all_words if w not in sublime_text]
        check("Sublime YAML صالح ويغطي كل الكلمات",
              doc.get("scope") == "source.rumh"
              and doc.get("file_extensions") == ["rumh"] and not missing,
              f"ناقص: {missing}" if missing else "")
    except Exception as exc:
        check("Sublime YAML صالح ويغطي كل الكلمات", False, str(exc))

    # 6) Vim يغطي الكلمات وftdetect يعرف الامتداد
    with open(os.path.join(HERE, "vim", "syntax", "rumh.vim"),
              encoding="utf-8") as fh:
        vim_text = fh.read()
    missing = [w for w in all_words if w not in vim_text]
    with open(os.path.join(HERE, "vim", "ftdetect", "rumh.vim"),
              encoding="utf-8") as fh:
        ftdetect = fh.read()
    check("Vim syntax يغطي كل الكلمات وftdetect يعرف *.rumh",
          not missing and "*.rumh" in ftdetect
          and "setfiletype rumh" in ftdetect
          and r"اطبع\|" in vim_text,  # بدائل Vim هي \| لا |
          f"ناقص: {missing}" if missing else "")

    # 7) extension.js: صياغة سليمة ومحلّل الأخطاء يعمل
    node = shutil.which("node")
    if node:
        proc = subprocess.run(
            [node, "--check", os.path.join(HERE, "vscode", "extension.js")],
            capture_output=True, text=True)
        check("node --check لملف extension.js", proc.returncode == 0,
              proc.stderr.strip()[:200])
        probe = (
            "const m=require(process.argv[1]);"
            "const d=m._parseDiagnostics("
            "'خطأ في السطر 3: شيء ما\\nتحذير في السطر 5: هذه التعليمة لن تُنفَّذ أبداً\\n"
            "برنامج.rumh:7:4: خطأ آخر',1);"
            "console.log(JSON.stringify(d.map(x=>"
            "[x.range.start.line,x.range.start.character,x.severity])));"
            "const e=m._parseDiagnostics('رسالة بلا سطر',1);"
            "console.log(e.length,e[0].range.start.line);"
            "console.log(m._parseDiagnostics('',0).length);"
        )
        proc = subprocess.run(
            [node, "-e", probe,
             os.path.join(HERE, "vscode", "extension.js")],
            capture_output=True, text=True)
        lines = proc.stdout.strip().splitlines()
        check("محلّل أخطاء rumh check (سطر/عمود/تحذير/بلا سطر)",
              proc.returncode == 0
              and lines == ["[[2,0,0],[4,0,1],[6,3,0]]", "1 0", "0"],
              proc.stdout.strip() + proc.stderr.strip()[:200])
    else:
        check("node --check لملف extension.js", False, "node غير موجود")

    # 8) بنية VSIX: فكّها والتحقق من ملفاتها وبياناتها
    version = package.get("version", "?")
    vsix = os.path.join(HERE, "vscode", f"rumh-{version}.vsix")
    if not os.path.exists(vsix):
        # الحزمة ثنائية لا تسكن المستودع؛ من نسخة نظيفة تُبنى
        # هنا أولاً ثم تُفحص بنيتها ومطابقتها كالمعتاد
        subprocess.run(
            [sys.executable,
             os.path.join(HERE, "vscode", "build-vsix.py")],
            capture_output=True, text=True, timeout=120)
    if not os.path.exists(vsix):
        check("بنية VSIX", False, f"الحزمة غير موجودة: {vsix}")
    else:
        try:
            with zipfile.ZipFile(vsix) as zf:
                bad = zf.testzip()
                names = set(zf.namelist())
                required = {
                    "[Content_Types].xml", "extension.vsixmanifest",
                    "extension/package.json", "extension/extension.js",
                    "extension/language-configuration.json",
                    "extension/syntaxes/rumh.tmLanguage.json",
                    "extension/snippets/rumh.json",
                    "extension/README.md", "extension/CHANGELOG.md",
                    "extension/LICENSE", "extension/images/icon.png",
                }
                manifest = ET.fromstring(zf.read("extension.vsixmanifest"))
                ET.fromstring(zf.read("[Content_Types].xml"))
                inner = json.loads(zf.read("extension/package.json"))
            ns = {"v": "http://schemas.microsoft.com/developer/"
                       "vsx-schema/2011"}
            identity = manifest.find(".//v:Identity", ns)
            ok = (bad is None and required <= names
                  and identity is not None
                  and identity.get("Id") == "rumh"
                  and identity.get("Version") == version
                  and identity.get("Publisher") == package.get("publisher")
                  and inner.get("name") == "rumh")
            check("بنية VSIX (فكّ وXML وpackage.json داخلها)", ok,
                  f"{len(names)} ملفاً، ناقص: {sorted(required - names)}"
                  if required - names else f"{len(names)} ملفاً")
        except Exception as exc:
            check("بنية VSIX", False, str(exc))

    # 9) أمثلة السطح العام تشتغل فعلاً: مقتطفات VS Code بقيمها
    # الافتراضية، ومثال README الإضافة، ومثال صفحة الهبوط
    snippets = parsed.get("vscode/snippets/rumh.json", {})
    broken = []
    for name, snippet in snippets.items():
        rc, out, err = run_rumh(expand_snippet(snippet["body"]))
        if rc != 0:
            broken.append(f"{name}: {err.strip()[:120]}")
        elif name == "مجموع قائمة" and out != "المجموع هو 114\n":
            broken.append(f"{name}: ناتج {out!r}")
    check(f"مقتطفات VS Code السبعة تشتغل بقيمها الافتراضية "
          f"({len(snippets)})",
          len(snippets) == 7 and not broken, "؛ ".join(broken))

    with open(os.path.join(HERE, "vscode", "README.md"),
              encoding="utf-8") as fh:
        vscode_readme = fh.read()
    block = re.search(r"```rumh\n(.*?)```\s*الناتج: `([^`]+)`",
                      vscode_readme, re.S)
    if block:
        rc, out, err = run_rumh(block.group(1))
        ok = rc == 0 and out == block.group(2) + "\n"
        detail = err.strip()[:200] if rc else f"ناتج {out!r}"
    else:
        ok, detail = False, "لا مثال rumh بناتج موثق في README الإضافة"
    check("مثال README إضافة VS Code يشتغل ويطابق ناتجه الموثق",
          ok, "" if ok else detail)

    with open(os.path.join(ROOT, "docs", "index.html"),
              encoding="utf-8") as fh:
        landing = fh.read()
    pre = re.search(r'<pre class="code">(.*?)</pre>\s*'
                    r'<p>الناتج: <span class="output">([^<]+)</span>',
                    landing, re.S)
    if pre:
        source = html.unescape(re.sub(r"<[^>]+>", "", pre.group(1)))
        rc, out, err = run_rumh(source + "\n")
        ok = rc == 0 and out == pre.group(2) + "\n"
        detail = err.strip()[:200] if rc else f"ناتج {out!r}"
    else:
        ok, detail = False, "لا مثال كود بناتج موثق في صفحة الهبوط"
    check("مثال صفحة الهبوط يشتغل ويطابق ناتجه الموثق",
          ok, "" if ok else detail)

    # حزمة VSIX تحمل المقتطفات وREADME الحاليين لا نسخة قديمة
    if os.path.exists(vsix):
        try:
            with zipfile.ZipFile(vsix) as zf:
                inner_snippets = zf.read(
                    "extension/snippets/rumh.json").decode("utf-8")
                inner_readme = zf.read(
                    "extension/README.md").decode("utf-8")
            with open(os.path.join(HERE, "vscode", "snippets",
                                   "rumh.json"), encoding="utf-8") as fh:
                current_snippets = fh.read()
            ok = (inner_snippets == current_snippets
                  and inner_readme == vscode_readme)
            detail = "" if ok else "أعد بناء VSIX: build-vsix.py"
        except Exception as exc:
            ok, detail = False, str(exc)
    else:
        ok, detail = False, f"الحزمة غير موجودة: {vsix}"
    check("VSIX تحمل المقتطفات وREADME الحاليين", ok, detail)

    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\nالنتيجة: {passed}/{len(RESULTS)} فحصاً ناجحاً")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
