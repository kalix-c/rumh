# دعم رُمح RUMH في المحررات

ملفات تلوين صياغة رُمح لأشهر المحررات، كلها مولّدة من
مصدر واحد هو قواعد تلوين `rumh highlight` في
`native/rumh.py` (`_HL_KEYWORDS` و`_HL_VERBS` و`_HL_CONNECT`
وألوان `_HL_CSS`)، حتى لا تنحرف المحررات عن اللغة.

## إعادة التوليد والاختبار

بعد أي تغيير في قواعد التلوين في `native/rumh.py`:

```sh
python3 editors/generate.py
python3 editors/vscode/build-vsix.py
python3 editors/test_editors.py
```

الملفات المولّدة لا تُحرَّر يدوياً؛ عدّل المصدر ثم ولّد.

## VS Code

إضافة كاملة في `editors/vscode/`: تلوين ومقتطفات عربية
وأوامر تشغيل وبناء وفحص وتنسيق وفحص سلامة وأخطاء عربية
في لوحة المشكلات. التجربة المحلية من حزمة
`editors/vscode/rumh-0.1.0.vsix`:

```sh
code --install-extension editors/vscode/rumh-0.1.0.vsix
```

النشر في سوق VS Code يحتاج حساب ناشر باسم صاحب المشروع؛
الخطوات كاملة في `editors/vscode/README.md`.

## Vim / Neovim

انسخ المجلدين إلى إعداداتك، أو أضف `editors/vim` إلى
`runtimepath`:

```sh
cp -r editors/vim/syntax editors/vim/ftdetect ~/.vim/
# Neovim:
cp -r editors/vim/syntax editors/vim/ftdetect ~/.config/nvim/
```

ثم افتح أي ملف `.rumh` وسيُلوَّن تلقائياً.

## Kate / KWrite

```sh
mkdir -p ~/.local/share/org.kde.syntax-highlighting/syntax
cp editors/kate/rumh.xml \
  ~/.local/share/org.kde.syntax-highlighting/syntax/
```

ثم أعد تشغيل Kate وافتح ملف `.rumh`.

## Sublime Text

```sh
cp editors/sublime/RUMH.sublime-syntax \
  ~/.config/sublime-text/Packages/User/
```

(على macOS المسار `~/Library/Application Support/Sublime Text/Packages/User/`.)
ثم افتح ملف `.rumh` أو اختر صياغة RUMH من أسفل النافذة.

## TextMate

`editors/textmate/rumh.tmLanguage.json` هي قواعد TextMate
نفسها المستعملة في إضافة VS Code، تصلح أساساً لأي محرر
يفهم قواعد TextMate بصيغة JSON.

## حدود معروفة

- التلوين يطابق كلمات `rumh highlight` كما هي: كلمة ملتصقة
  بحرف عطف مثل «فاطبع» لا تُلوَّن فعلاً، تماماً كما في
  تلوين الطرفية.
- ألوان VS Code وVim وKate مأخوذة من `_HL_CSS`؛ أما
  Sublime وTextMate فيتبعان سمة المحرر بحسب نطاقات
  (scopes) قياسية.
