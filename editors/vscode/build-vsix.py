#!/usr/bin/env python3
"""بناء حزمة .vsix يدوياً بلا vsce.

حزمة VSIX أرشيف zip فيه:
- [Content_Types].xml
- extension.vsixmanifest
- extension/... (ملفات الإضافة)

التشغيل:  python3 editors/vscode/build-vsix.py
الناتج:   editors/vscode/rumh-<الإصدار>.vsix
"""

import json
import os
import struct
import sys
import zipfile
import zlib
from xml.sax.saxutils import escape as xml_escape

HERE = os.path.dirname(os.path.abspath(__file__))
EXCLUDE_NAMES = {"build-vsix.py", ".vscodeignore"}
EXCLUDE_SUFFIXES = (".vsix",)

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".md" ContentType="text/markdown"/>
  <Default Extension=".png" ContentType="image/png"/>
  <Default Extension=".txt" ContentType="text/plain"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
  <Override PartName="/extension/LICENSE" ContentType="text/plain"/>
</Types>
"""


def vsixmanifest(package):
    name = xml_escape(package["name"])
    version = xml_escape(package["version"])
    publisher = xml_escape(package["publisher"])
    display = xml_escape(package.get("displayName", name))
    description = xml_escape(package.get("description", ""))
    engine = xml_escape(package.get("engines", {}).get("vscode", "*"))
    categories = ",".join(package.get("categories", []))
    keywords = ",".join(package.get("keywords", []))
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{name}" Version="{version}" Publisher="{publisher}"/>
    <DisplayName>{display}</DisplayName>
    <Description xml:space="preserve">{description}</Description>
    <Tags>{xml_escape(keywords)}</Tags>
    <Categories>{xml_escape(categories)}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{engine}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionDependencies" Value=""/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionPack" Value=""/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
      <Property Id="Microsoft.VisualStudio.Code.LocalizedLanguages" Value=""/>
      <Property Id="Microsoft.VisualStudio.Services.Links.Source" Value="https://github.com/kalix-c/rumh.git"/>
      <Property Id="Microsoft.VisualStudio.Services.Links.Getstarted" Value="https://github.com/kalix-c/rumh"/>
      <Property Id="Microsoft.VisualStudio.Services.Links.GitHub" Value="https://github.com/kalix-c/rumh.git"/>
      <Property Id="Microsoft.VisualStudio.Services.Branding.Color" Value="#0d1117"/>
      <Property Id="Microsoft.VisualStudio.Services.Branding.Theme" Value="dark"/>
    </Properties>
    <License>extension/LICENSE</License>
    <Icon>extension/images/icon.png</Icon>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Changelog" Path="extension/CHANGELOG.md" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/images/icon.png" Addressable="true"/>
  </Assets>
</PackageManifest>
"""


def generated_icon_png(size=128):
    """أيقونة احتياطية تُولَّد عند غياب images/icon.png.

    الأيقونة الأصلية ملف ثنائي لا يصل عبر دفع اللقطات النصي،
    فمن نسخة مستنسخة نظيفة كانت الحزمة تُبنى بلا أيقونة وتفشل
    فحوص المحررات. هذه الصورة البسيطة (أسود وخط أبيض وطرف
    أحمر، روح الشعار) تضمن حزمة صالحة دائماً؛ وإن وُجدت
    الأيقونة الأصلية استُعملت هي كما كانت.
    """
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            # خط أبيض مائل يمثل ضربة «ر»، وطرفه السفلي أحمر
            on_stroke = abs(x - (size * 0.62 - y * 0.35)) < size * 0.09 \
                and size * 0.18 < y < size * 0.82
            on_head = (x - size * 0.62) ** 2 + (y - size * 0.30) ** 2 \
                < (size * 0.16) ** 2
            if on_stroke and y > size * 0.68:
                row += bytes((200, 30, 40))
            elif on_stroke or on_head:
                row += bytes((245, 245, 245))
            else:
                row += bytes((13, 17, 23))
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def extension_files():
    for base, dirs, files in os.walk(HERE):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for filename in sorted(files):
            if filename in EXCLUDE_NAMES:
                continue
            if filename.endswith(EXCLUDE_SUFFIXES):
                continue
            full = os.path.join(base, filename)
            rel = os.path.relpath(full, HERE)
            yield full, "extension/" + rel.replace(os.sep, "/")


def main():
    with open(os.path.join(HERE, "package.json"), encoding="utf-8") as fh:
        package = json.load(fh)
    out = os.path.join(
        HERE, f"{package['name']}-{package['version']}.vsix")
    files = list(extension_files())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)
        zf.writestr("extension.vsixmanifest", vsixmanifest(package))
        for full, arcname in files:
            zf.write(full, arcname)
        if "extension/images/icon.png" not in {a for _, a in files}:
            zf.writestr("extension/images/icon.png",
                        generated_icon_png())
    print(f"بُنيت الحزمة: {out} ({os.path.getsize(out)} بايت، "
          f"{len(files) + 2} ملفاً داخلها)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
