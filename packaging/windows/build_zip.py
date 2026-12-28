#!/usr/bin/env python3
"""ابنِ حزمة Windows: rumh-<version>-windows.zip

فيها install.bat وinstall.ps1 ومجلد lib/rumh كاملاً والدروس
والأمثلة، بنفس بنية حزمة tar.gz. الاستعمال:
    python3 packaging/windows/build_zip.py [--out مجلد]
"""
import argparse
import os
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
VERSION = "2.14.0"


def add_tree(zf, src_dir, arc_prefix):
    for dirpath, dirnames, filenames in os.walk(src_dir):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            if name.endswith((".db", ".kv", ".pyc")):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, src_dir)
            zf.write(full, os.path.join(arc_prefix, rel))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "native", "dist"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    base = f"rumh-{VERSION}-windows"
    out_path = os.path.join(args.out, base + ".zip")
    native = os.path.join(ROOT, "native")
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in ("install.bat", "install.ps1"):
            zf.write(os.path.join(native, name), f"{base}/{name}")
        zf.write(os.path.join(ROOT, "README.md"), f"{base}/README.md")
        zf.write(os.path.join(ROOT, "LICENSE"), f"{base}/LICENSE")
        for doc in ("دروس.md", "للمبتدئ.md", "مرجع.md", "أسلوب.md",
                    "سجل_التغييرات.md", "ويندوز.md",
                    "ملاحظات_إصدار_2.14.0.md"):
            path = os.path.join(ROOT, "docs", doc)
            if os.path.isfile(path):
                zf.write(path, f"{base}/docs/{doc}")
        lib = f"{base}/lib/rumh"
        for name in ("rumh.py", "rumhc.py", "rumh_runtime.h", "README.md"):
            zf.write(os.path.join(native, name), f"{lib}/{name}")
        zf.write(os.path.join(ROOT, "converter", "rumh_interpreter.py"),
                 f"{lib}/rumh_interpreter.py")
        for tree in ("stdlib", "selfhost", "examples", "اختبارات", "bench"):
            add_tree(zf, os.path.join(native, tree), f"{lib}/{tree}")
        add_tree(zf, os.path.join(ROOT, "examples"), f"{lib}/examples")
        add_tree(zf, os.path.join(ROOT, "converter", "examples"),
                 f"{lib}/converter-examples")
    print(f"تم: {out_path} ({os.path.getsize(out_path)} بايت)")


if __name__ == "__main__":
    main()
