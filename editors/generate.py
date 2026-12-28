#!/usr/bin/env python3
"""توليد ملفات تلوين رُمح لكل المحررات من مصدر واحد.

المصدر الوحيد هو قواعد التلوين في native/rumh.py:
_HL_KEYWORDS و_HL_VERBS و_HL_CONNECT و_HL_CSS و_HL_ANSI.
يُقرأ الملف بتحليل AST فقط (بلا استيراد وبلا تنفيذ)، ثم تُولَّد:

- editors/vscode/syntaxes/rumh.tmLanguage.json  (قواعد TextMate)
- editors/textmate/rumh.tmLanguage.json         (نفس القواعد)
- editors/vim/syntax/rumh.vim + editors/vim/ftdetect/rumh.vim
- editors/kate/rumh.xml
- editors/sublime/RUMH.sublime-syntax

كما تُحقن ألوان _HL_CSS في editors/vscode/package.json
(configurationDefaults) حتى لا تنحرف ألوان VS Code عن ألوان اللغة.

التشغيل:  python3 editors/generate.py
"""

import ast
import json
import os
import re
import sys
from xml.sax.saxutils import escape as xml_escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SOURCE = os.path.join(ROOT, "native", "rumh.py")

# ثوابت لغوية داخل _HL_KEYWORDS تُلوَّن كثوابت لا ككلمات تحكم
CONSTANTS = ("صحيح", "خطأ", "لاشيء")

PUNCT = r"[.،:؛؟!(){}\[\]«»\-+*/=<>]"
NUMBER = r"[0-9٠-٩]+(?:\.[0-9٠-٩]+)?"
# حدود كلمة عربية: ليست حرفاً ولا رقماً ولا علامة تشكيل ولا شرطة سفلية
BEFORE = r"(?<![\p{L}\p{N}\p{M}_])"
AFTER = r"(?![\p{L}\p{N}\p{M}_])"


def read_highlight_rules(path=SOURCE):
    """قراءة قوائم الكلمات والألوان من native/rumh.py عبر AST فقط."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        name = target.id
        if name in ("_HL_KEYWORDS", "_HL_VERBS", "_HL_CONNECT"):
            # الصورة في المصدر: set("كلمة كلمة ...".split())
            call = node.value
            text = call.args[0].func.value.value  # النص الحرفي
            found[name] = text.split()
        elif name in ("_HL_CSS", "_HL_ANSI"):
            found[name] = {
                k.value: v.value
                for k, v in zip(node.value.keys, node.value.values)
            }
    missing = {"_HL_KEYWORDS", "_HL_VERBS", "_HL_CONNECT",
               "_HL_CSS", "_HL_ANSI"} - set(found)
    if missing:
        raise SystemExit(f"لم أجد في {path}: {sorted(missing)}")
    return found


def dedupe_by_priority(rules):
    """إزالة التكرار بأولوية _hl_class نفسها: مفتاحية ثم فعل ثم رابط."""
    seen = set()
    groups = {}
    for key, label in (("_HL_KEYWORDS", "keywords"),
                       ("_HL_VERBS", "verbs"),
                       ("_HL_CONNECT", "connect")):
        words = []
        for word in rules[key]:
            if word not in seen:
                seen.add(word)
                words.append(word)
        groups[label] = words
    constants = [w for w in groups["keywords"] if w in CONSTANTS]
    groups["keywords"] = [w for w in groups["keywords"]
                          if w not in CONSTANTS]
    groups["constants"] = constants
    return groups


def alternation(words, escape=re.escape, joiner="|"):
    """بدائل مرتبة بالأطول أولاً حتى لا يسبق القصيرُ الطويلَ."""
    ordered = sorted(words, key=lambda w: (-len(w), words.index(w)))
    return joiner.join(escape(w) for w in ordered)


def word_pattern(words):
    return BEFORE + "(?:" + alternation(words) + ")" + AFTER


# ---------------------------------------------------------------- TextMate

def textmate_grammar(groups):
    return {
        "$schema": "https://raw.githubusercontent.com/martinring/tmlanguage"
                   "/master/tmlanguage.json",
        "name": "RUMH",
        "scopeName": "source.rumh",
        "fileTypes": ["rumh"],
        "patterns": [
            {"include": "#comment"},
            {"include": "#string"},
            {"include": "#number"},
            {"include": "#constant"},
            {"include": "#keyword"},
            {"include": "#verb"},
            {"include": "#connect"},
            {"include": "#punct"},
            {"include": "#name"},
        ],
        "repository": {
            "comment": {
                "name": "comment.line.rumh",
                "match": r"ملاحظة:.*$",
            },
            "string": {
                "name": "string.quoted.guillemet.rumh",
                "begin": "«",
                "end": "»",
                "beginCaptures": {
                    "0": {"name": "punctuation.definition.string.begin.rumh"}
                },
                "endCaptures": {
                    "0": {"name": "punctuation.definition.string.end.rumh"}
                },
                "patterns": [
                    {
                        "name": "variable.other.interpolation.rumh",
                        "match": r"\{[^{}]*\}",
                    }
                ],
            },
            "number": {
                "name": "constant.numeric.rumh",
                "match": BEFORE + NUMBER + AFTER,
            },
            "constant": {
                "name": "constant.language.rumh",
                "match": word_pattern(groups["constants"]),
            },
            "keyword": {
                "name": "keyword.control.rumh",
                "match": word_pattern(groups["keywords"]),
            },
            "verb": {
                "name": "support.function.builtin.rumh",
                "match": word_pattern(groups["verbs"]),
            },
            "connect": {
                "name": "keyword.operator.rumh",
                "match": word_pattern(groups["connect"]),
            },
            "punct": {
                "name": "punctuation.rumh",
                "match": PUNCT,
            },
            "name": {
                "name": "variable.other.rumh",
                "match": r"[\p{L}\p{M}_][\p{L}\p{N}\p{M}_]*",
            },
        },
    }


# --------------------------------------------------------------------- Vim

def vim_escape(word):
    return re.escape(word).replace("/", r"\/")


def vim_pattern(words):
    # حدود صريحة بدل \< \> لأن حدود الكلمة في Vim لا تثق بالعربية دائماً
    edge = r"[\s.،:؛؟!(){}\[\]«»\-+*/=<>]"
    # في صياغة Vim البديل هو \| لا |
    return (r"/\%(^\|" + edge + r"\)\zs\%("
            + alternation(words, vim_escape, joiner=r"\|")
            + r"\)\ze\%($\|" + edge + r"\)/")


def vim_syntax(groups, css, ansi):
    # ترتيب التعريف مهم: الأخير يفوز عند نفس الموضع، فالأسماء أولاً
    lines = [
        '" تلوين صياغة رُمح RUMH لـ Vim/Neovim — مولّد آلياً، لا تحرّره يدوياً.',
        '" المصدر: editors/generate.py من قواعد native/rumh.py',
        'if exists("b:current_syntax")',
        "  finish",
        "endif",
        "",
        r"syn match rumhName /[^\s.،:؛؟!(){}\[\]«»\-+*/=<>]\+/",
        r"syn match rumhPunct /[.،:؛؟!(){}\[\]«»\-+*/=<>]/",
        r"syn match rumhNumber /[0-9٠-٩]\+\(\.[0-9٠-٩]\+\)\?/",
        f"syn match rumhConnect {vim_pattern(groups['connect'])}",
        f"syn match rumhVerb {vim_pattern(groups['verbs'])}",
        f"syn match rumhKeyword {vim_pattern(groups['keywords'])}",
        f"syn match rumhConstant {vim_pattern(groups['constants'])}",
        r"syn match rumhTemplate /{[^{}]*}/ contained",
        r"syn region rumhString start=/«/ end=/»/ contains=rumhTemplate",
        r"syn match rumhComment /ملاحظة:.*$/",
        "",
    ]
    cterm = {"keyword": "5", "verb": "4", "name": "6", "number": "3",
             "string": "2", "punct": "8", "comment": "8", "connect": "1",
             "template": "11"}
    for group, kind in (("rumhKeyword", "keyword"),
                        ("rumhConstant", "keyword"),
                        ("rumhVerb", "verb"), ("rumhConnect", "connect"),
                        ("rumhName", "name"), ("rumhNumber", "number"),
                        ("rumhString", "string"), ("rumhTemplate", "template"),
                        ("rumhPunct", "punct"), ("rumhComment", "comment")):
        lines.append(
            f"hi def {group} guifg={css[kind]} ctermfg={cterm[kind]}"
            + (" gui=italic cterm=italic" if kind == "comment" else ""))
    lines += ["", 'let b:current_syntax = "rumh"', ""]
    return "\n".join(lines)


VIM_FTDETECT = '''" تعرّف Vim/Neovim على ملفات رُمح — مولّد آلياً من editors/generate.py
autocmd BufNewFile,BufRead *.rumh setfiletype rumh
'''

# -------------------------------------------------------------------- Kate

def kate_xml(groups, css):
    def items(words):
        return "\n".join(f"        <item>{xml_escape(w)}</item>"
                         for w in words)

    def item_data(name, style, kind, bold=False, italic=False):
        extra = ""
        if bold:
            extra += ' bold="1"'
        if italic:
            extra += ' italic="1"'
        return (f'      <itemData name="{name}" defStyleNum="{style}" '
                f'color="{css[kind]}" selColor="{css[kind]}"{extra}/>')

    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE language SYSTEM "language.dtd">
<!-- تلوين صياغة رُمح RUMH لـ Kate/KWrite — مولّد آلياً، لا تحرّره يدوياً.
     المصدر: editors/generate.py من قواعد native/rumh.py -->
<language name="RUMH" version="1" kateversion="5.0" section="Scripts"
          extensions="*.rumh" mimetype="text/x-rumh" author="RUMH"
          license="MIT">
  <highlighting>
    <list name="keywords">
{items(groups["keywords"])}
    </list>
    <list name="constants">
{items(groups["constants"])}
    </list>
    <list name="verbs">
{items(groups["verbs"])}
    </list>
    <list name="connect">
{items(groups["connect"])}
    </list>
    <contexts>
      <context name="Normal" attribute="Name" lineEndContext="#stay">
        <RegExpr String="ملاحظة:.*$" attribute="Comment"/>
        <DetectChar char="«" context="String" attribute="String"/>
        <RegExpr String="{xml_escape(NUMBER)}" attribute="Number"/>
        <keyword String="constants" attribute="Constant"/>
        <keyword String="keywords" attribute="Keyword"/>
        <keyword String="verbs" attribute="Verb"/>
        <keyword String="connect" attribute="Connect"/>
        <RegExpr String="{xml_escape(PUNCT)}" attribute="Punct"/>
        <RegExpr String="[^\\s.،:؛؟!(){{}}\\[\\]«»\\-+*/=&lt;&gt;]+"
                 attribute="Name"/>
      </context>
      <context name="String" attribute="String" lineEndContext="#pop">
        <DetectChar char="»" context="#pop" attribute="String"/>
        <RegExpr String="\\{{[^{{}}]*\\}}" attribute="Template"/>
      </context>
    </contexts>
    <itemDatas>
{item_data("Keyword", "dsKeyword", "keyword", bold=True)}
{item_data("Constant", "dsBuiltIn", "keyword")}
{item_data("Verb", "dsFunction", "verb")}
{item_data("Connect", "dsOperator", "connect")}
{item_data("Name", "dsVariable", "name")}
{item_data("Number", "dsDecVal", "number")}
{item_data("String", "dsString", "string")}
{item_data("Template", "dsVariable", "template", bold=True)}
{item_data("Punct", "dsOperator", "punct")}
{item_data("Comment", "dsComment", "comment", italic=True)}
    </itemDatas>
  </highlighting>
  <general>
    <comments>
      <comment name="singleLine" start="ملاحظة:"/>
    </comments>
    <keywords casesensitive="1" weakDeliminator=""
              additionalDeliminator=".،:؛؟!()[]{{}}«»-+*/=&lt;&gt;"/>
  </general>
</language>
'''

# ----------------------------------------------------------------- Sublime

def sublime_syntax(groups):
    def rule(words, scope):
        return (f"    - match: '{word_pattern(words)}'\n"
                f"      scope: {scope}")

    return f"""%YAML 1.2
---
# تلوين صياغة رُمح RUMH لـ Sublime Text — مولّد آلياً، لا تحرّره يدوياً.
# المصدر: editors/generate.py من قواعد native/rumh.py
name: RUMH
file_extensions:
  - rumh
scope: source.rumh
contexts:
  main:
    - match: 'ملاحظة:.*$'
      scope: comment.line.rumh
    - match: '«'
      scope: punctuation.definition.string.begin.rumh
      push: string
    - match: '{BEFORE}{NUMBER}{AFTER}'
      scope: constant.numeric.rumh
{rule(groups["constants"], "constant.language.rumh")}
{rule(groups["keywords"], "keyword.control.rumh")}
{rule(groups["verbs"], "support.function.builtin.rumh")}
{rule(groups["connect"], "keyword.operator.rumh")}
    - match: '{PUNCT}'
      scope: punctuation.rumh
    - match: '[\\p{{L}}\\p{{M}}_][\\p{{L}}\\p{{N}}\\p{{M}}_]*'
      scope: variable.other.rumh
  string:
    - meta_scope: string.quoted.guillemet.rumh
    - match: '\\{{[^{{}}]*\\}}'
      scope: variable.other.interpolation.rumh
    - match: '»'
      scope: punctuation.definition.string.end.rumh
      pop: true
"""

# ------------------------------------------------------- ألوان VS Code

TOKEN_SCOPES = [
    ("keyword", ["keyword.control.rumh", "constant.language.rumh"]),
    ("verb", ["support.function.builtin.rumh"]),
    ("connect", ["keyword.operator.rumh"]),
    ("name", ["variable.other.rumh"]),
    ("number", ["constant.numeric.rumh"]),
    ("string", ["string.quoted.guillemet.rumh"]),
    ("template", ["variable.other.interpolation.rumh"]),
    ("punct", ["punctuation.rumh"]),
    ("comment", ["comment.line.rumh"]),
]


def inject_vscode_colors(css):
    path = os.path.join(HERE, "vscode", "package.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        package = json.load(fh)
    rules = []
    for kind, scopes in TOKEN_SCOPES:
        settings = {"foreground": css[kind]}
        if kind == "comment":
            settings["fontStyle"] = "italic"
        rules.append({"scope": scopes, "settings": settings})
    contributes = package.setdefault("contributes", {})
    contributes["configurationDefaults"] = {
        "editor.tokenColorCustomizations": {"textMateRules": rules}
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(package, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    print(f"  {os.path.relpath(path, ROOT)}"
          f" ({len(content.encode('utf-8'))} بايت)")


def main():
    rules = read_highlight_rules()
    groups = dedupe_by_priority(rules)
    css, ansi = rules["_HL_CSS"], rules["_HL_ANSI"]
    print("كلمات التلوين من native/rumh.py بعد إزالة التكرار بالأولوية:")
    for label in ("keywords", "constants", "verbs", "connect"):
        print(f"  {label}: {len(groups[label])} كلمة")
    grammar = json.dumps(textmate_grammar(groups),
                         ensure_ascii=False, indent=2) + "\n"
    print("الملفات المولّدة:")
    write(os.path.join(HERE, "vscode", "syntaxes", "rumh.tmLanguage.json"),
          grammar)
    write(os.path.join(HERE, "textmate", "rumh.tmLanguage.json"), grammar)
    write(os.path.join(HERE, "vim", "syntax", "rumh.vim"),
          vim_syntax(groups, css, ansi))
    write(os.path.join(HERE, "vim", "ftdetect", "rumh.vim"), VIM_FTDETECT)
    write(os.path.join(HERE, "kate", "rumh.xml"), kate_xml(groups, css))
    write(os.path.join(HERE, "sublime", "RUMH.sublime-syntax"),
          sublime_syntax(groups))
    package = inject_vscode_colors(css)
    if package:
        print(f"  حُقنت ألوان _HL_CSS في {os.path.relpath(package, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
