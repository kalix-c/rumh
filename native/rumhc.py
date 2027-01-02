#!/usr/bin/env python3
"""مترجم رُمح إلى C ثم إلى ملف تنفيذي أصلي (native).

Python هنا أداة بناء فقط (مثل gcc مكتوب بـC): البرنامج الناتج
ملف تنفيذي أصلي يعمل بلا Python نهائياً وقت التشغيل.
"""
from __future__ import annotations

import tempfile
import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "converter")
)
from rumh_interpreter import (  # noqa: E402
    Node, RumhError, make_pattern_loader, parse_rumh)

HERE = os.path.dirname(os.path.abspath(__file__))
LIBS = {"الرياضيات", "العشوائي", "الوقت", "النظام", "الشبكة",
        "التشفير", "التاريخ", "البيانات", "القاعدة", "الأنماط", "المقابس",
        "الربط", "المقابس_الحية", "الواجهة", "الصورة", "الصوت"}
PREDEFINED = {"وسائط_البرنامج", "آخر_قيمة", "آخر_اسم"}
SERVER_PREDEFINED = {"المسار", "الطريقة", "الجسم", "الاستعلام"}


# ------------------------------------------------ محليات بمؤشرات ثابتة
# الاسم المحلي المؤهل يسكن متغير C (_slot_N) بدل بحث البيئة في كل
# قراءة/كتابة. التأهيل محافظ حتى لا تتغير الدلالات: لا اسم يلتقطه
# تعريف متداخل (دالة/صنف/خادم)، لا اسم دالة تُنادى (إعادة التعريف
# تسري)، لا اسم صنف، والإسناد داخل دالة لا يؤهل إن كان الاسم معروفاً
# في نطاق خارجي (الإسناد الأصلي يحدّث أقرب ربط موجود). الأساليب
# تستقبل بيئة المنادي ديناميكياً فلا يؤهل فيها إلا الوسائط. القراءة
# قبل الإسناد ترجع لبحث البيئة بقيمة v_undef، ونداء الأسلوب يزامن
# المؤشرات مع البيئة قبل النداء ويقرأها بعده (الأسلوب قد يقرأ/يعدّل
# أسماء المنادي ديناميكياً).
def _children(obj):
    if isinstance(obj, Node):
        yield obj
        for v in obj.args.values():
            yield from _children(v)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _children(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _children(v)


def _own_nodes(body):
    """عقد الجسم دون النزول في تعريفات متداخلة (دالة/صنف/خادم)."""
    for st in body:
        yield st
        if st.kind in ("function_def", "class_def"):
            continue
        if st.kind == "server":
            yield from _children(st.args["port"])
            if st.args.get("secure"):
                yield from _children(st.args["cert"])
                yield from _children(st.args["key"])
            continue
        for v in st.args.values():
            yield from _own_children(v)


def _own_children(obj):
    if isinstance(obj, Node):
        yield obj
        if obj.kind in ("function_def", "class_def", "server"):
            return
        for v in obj.args.values():
            yield from _own_children(v)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _own_children(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _own_children(v)


def _node_refs(nd):
    """(مراجع, مناداة, أصناف) لعقدة واحدة دون أبنائها."""
    k, a = nd.kind, nd.args
    if k == "name":
        return {a["name"]}, set(), set()
    if k in ("call", "task_start"):
        return {a["name"]}, {a["name"]}, set()
    if k == "method_call":
        return (set() if a["obj"] in LIBS else {a["obj"]}), set(), set()
    if k in ("field", "dynamic_field", "set_field", "set_dynamic"):
        return ({a["obj"]} if isinstance(a["obj"], str) else set(),
                set(), set())
    if k in ("upper", "lower", "list_append", "list_remove",
             "list_sort", "list_reverse", "augment"):
        return {a["name"]}, set(), set()
    if k == "new":
        return {a["class_name"]}, set(), {a["class_name"]}
    if k == "class_def" and a.get("parent"):
        return {a["parent"]}, set(), {a["parent"]}
    return set(), set(), set()


def _pattern_binds(pattern):
    kind = pattern[0]
    if kind == "bind":
        return {pattern[1]}
    if kind == "list":
        out = set()
        for sub in pattern[1]:
            out |= _pattern_binds(sub)
        return out
    if kind == "card":
        out = set()
        for _key, sub in pattern[1]:
            out |= _pattern_binds(sub)
        return out
    return set()


def _analyze_body(body, params, outer, is_method=False, is_main=False,
                  main_captured=None, ref_counts=None):
    own = list(_own_nodes(body))
    candidates = list(params)
    bindings = set()
    callees, classrefs, refs = set(), set(), set()
    for nd in own:
        r, c, cl = _node_refs(nd)
        refs |= r; callees |= c; classrefs |= cl
        if nd.kind in ("assign", "for_range", "for_each", "ask"):
            if nd.args["name"] not in candidates:
                candidates.append(nd.args["name"])
        if nd.kind in ("function_def", "class_def"):
            bindings.add(nd.args["name"])
            if nd.args.get("alias"):
                bindings.add(nd.args["alias"])
        if nd.kind == "match":
            # اسم يربطه نمط يُكتب في البيئة، فلا يؤهل بمؤشر
            for pattern, _body in nd.args["cases"]:
                bindings |= _pattern_binds(pattern)
        if nd.kind == "comprehension":
            bindings.add(nd.args["name"])
    captured, capture_all = set(), False
    for nd in own:
        if nd.kind in ("function_def", "class_def", "server"):
            for sub in _children(nd):
                r, _, _ = _node_refs(sub)
                captured |= r
                if sub.kind == "method_call" and sub.args["obj"] not in LIBS:
                    capture_all = True
                if sub.kind in ("assign", "augment", "for_range",
                                "for_each", "ask"):
                    captured.add(sub.args["name"])
                if sub.kind == "match":
                    for pattern, _b in sub.args["cases"]:
                        captured |= _pattern_binds(pattern)
                if sub.kind == "comprehension":
                    captured.add(sub.args["name"])
    if is_main and main_captured is not None:
        captured |= main_captured
        capture_all = False
    slots = {}
    for name in candidates:
        if name in LIBS or name in PREDEFINED or name in bindings:
            continue
        if name in callees or name in classrefs:
            continue
        if capture_all or name in captured:
            continue
        if is_method and name not in params:
            continue
        if name not in params and name in outer:
            continue
        # اسم يُسند هنا ويُذكر في جسم آخر قد يكون عاماً مشتركاً
        # (يُهيَّأ داخل دالة ويُقرأ في أخرى) فلا يؤهل بمؤشر
        if (name not in params and ref_counts
                and ref_counts.get(name, 0) >= 2):
            continue
        slots[name] = f"_slot_{len(slots)}"
    scope = set(params) | set(candidates) | bindings | refs
    return slots, scope


def _top_level_names(program):
    names = set(PREDEFINED)
    for nd in _own_nodes(program):
        r, _, _ = _node_refs(nd)
        names |= r
        if nd.kind in ("assign", "augment", "for_range", "for_each",
                       "ask", "function_def", "class_def"):
            names.add(nd.args["name"])
            if nd.args.get("alias"):
                names.add(nd.args["alias"])
        if nd.kind == "match":
            for pattern, _b in nd.args["cases"]:
                names |= _pattern_binds(pattern)
        if nd.kind == "comprehension":
            names.add(nd.args["name"])
    return names


def _ref_counts(program):
    bodies = [program]
    for nd in _children(program):
        if nd.kind == "function_def":
            bodies.append(nd.args["body"])
        elif nd.kind == "server":
            for _path, expr in nd.args["routes"]:
                bodies.append([expr])
            if nd.args["fallback"] is not None:
                bodies.append([nd.args["fallback"]])
    counts = {}
    for body in bodies:
        names = set()
        for nd in _own_nodes(body):
            r, _, _ = _node_refs(nd)
            names |= r
            if nd.kind in ("assign", "for_range", "for_each", "ask"):
                names.add(nd.args["name"])
        for name in names:
            counts[name] = counts.get(name, 0) + 1
    return counts


def _main_captured(program):
    captured = set()
    for nd in _own_nodes(program):
        if nd.kind in ("function_def", "class_def", "server"):
            for sub in _children(nd):
                r, _, _ = _node_refs(sub)
                captured |= r
                if sub.kind in ("assign", "augment", "for_range",
                                "for_each", "ask"):
                    captured.add(sub.args["name"])
                if sub.kind == "match":
                    for pattern, _b in sub.args["cases"]:
                        captured |= _pattern_binds(pattern)
                if sub.kind == "comprehension":
                    captured.add(sub.args["name"])
    return captured


def cstr(s: str) -> str:
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


class Compiler:
    def __init__(self):
        self.functions = []  # (c_name, params, body, line, is_method)
        self.counter = 0
        self.fn_counter = 0
        self.try_depth = 0
        self.in_function = 0
        self.slots = {}
        self.param_slots = set()
        self.scope_stack = []
        self.top_names = set(PREDEFINED)
        self.ref_counts = {}

    def _slot_name(self, name):
        if name not in self.slots and isinstance(name, str) \
                and name.startswith("ال") and name[2:] in self.slots:
            return name[2:]
        return name

    def _read_name(self, name, line):
        name = self._slot_name(name)
        c = self.slots.get(name)
        if c is None:
            # أسماء الخانات المعروفة تلميح لاقتراح «هل تقصد؟»
            # في رسالة الاسم غير المعرّف
            hints = cstr("\x01".join(
                n for n in self.slots if "_" not in n)
            ).replace("\x01", "\\001")
            return f"env_get_hint(env,{cstr(name)},{line},{hints})"
        if name in self.param_slots:
            return c
        return f"({c}.type==10?env_get(env,{cstr(name)},{line}):{c})"

    def _method_call_expr(self, obj_expr, method, arg_exprs, line):
        # مزامنة المؤشرات مع البيئة حول نداء أسلوب: الأسلوب يستقبل
        # بيئة المنادي وقد يقرأ أسماءه أو يعدّلها ديناميكياً.
        self.counter += 1
        t = self.counter
        temps = [f"_ma{t}_{i}" for i in range(len(arg_exprs))]
        decls = "".join(f"Value {tmp}={e};"
                        for tmp, e in zip(temps, arg_exprs))
        call = (f"rumh_method_value(env,{line},{obj_expr},"
                f"{cstr(method)},{len(temps)}"
                f"{',' + ','.join(temps) if temps else ''})")
        if not self.slots:
            return f"({{ {decls} {call}; }})" if decls else call
        sync = "".join(
            f"env_define(env,{cstr(n)},{c});" if n in self.param_slots
            else f"if({c}.type!=10)env_define(env,{cstr(n)},{c});"
            for n, c in self.slots.items())
        back = "".join(
            f"{{Value _rb;if(env_lookup(env,{cstr(n)},&_rb)){c}=_rb;}}"
            for n, c in self.slots.items())
        return (f"({{ {decls}{sync}Value _mr{t}={call};{back}_mr{t}; }})")

    def _seq(self, head, arg_exprs):
        """نداء C بوسائط قيم تُقيَّم بالترتيب من اليسار لليمين."""
        if len(arg_exprs) <= 1:
            args = ",".join(arg_exprs)
            return f"{head}{',' + args if args else ''})"
        self.counter += 1
        t = self.counter
        temps = [f"_sa{t}_{i}" for i in range(len(arg_exprs))]
        decls = "".join(f"Value {tmp}={e};"
                        for tmp, e in zip(temps, arg_exprs))
        return f"({{ {decls}{head},{','.join(temps)}); }})"

    # ---------------------------------------------------------- تعبيرات
    def expr(self, nd) -> str:
        k, a, line = nd.kind, nd.args, nd.line
        if k == "literal":
            v = a["value"]
            if v is None:
                return "v_nil()"
            if v is True:
                return "v_bool(1)"
            if v is False:
                return "v_bool(0)"
            if isinstance(v, int):
                return f"v_int({v})"
            if isinstance(v, float):
                return f"v_double({v!r})"
            return f"v_str({cstr(v)})"
        if k == "name":
            return self._read_name(a["name"], line)
        if k == "list":
            return self._seq(f"rumh_list({line},{len(a['items'])}",
                             [self.expr(i) for i in a["items"]])
        if k == "card":
            parts = ",".join(f"{cstr(key)},{self.expr(v)}" for key, v in a["pairs"])
            return f"rumh_card({line},{len(a['pairs'])}{',' + parts if parts else ''})"
        if k == "binop":
            return (f"rumh_binop({line},{cstr(a['op'])},"
                    f"{self.expr(a['left'])},{self.expr(a['right'])})")
        if k == "compare":
            return (f"rumh_compare({line},{cstr(a['op'])},"
                    f"{self.expr(a['left'])},{self.expr(a['right'])})")
        if k == "neg":
            return f"rumh_neg({line},{self.expr(a['value'])})"
        if k == "not":
            return f"v_bool(!truthy({self.expr(a['value'])}))"
        if k == "and":
            return (f"({{Value _t={self.expr(a['left'])};"
                    f"truthy(_t)?v_bool(truthy({self.expr(a['right'])})):v_bool(0);}})")
        if k == "or":
            return (f"({{Value _t={self.expr(a['left'])};"
                    f"truthy(_t)?v_bool(1):v_bool(truthy({self.expr(a['right'])}));}})")
        if k == "has_field":
            _obj = a["obj"]
            if _obj not in self.slots and _obj.startswith("ال") \
                    and _obj[2:] in self.slots:
                _obj = _obj[2:]
            if _obj in self.slots:
                return (f"v_bool(rumh_has_field("
                        f"{self._read_name(_obj, line)},"
                        f"{cstr(a['field'])}))")
            return (f"rumh_has_field_env(env,{line},{cstr(a['obj'])},"
                    f"{cstr(a['field'])})")
        if k == "keys":
            return f"rumh_card_keys({line},{self.expr(a['value'])})"
        if k == "builtin":
            if a["name"] == "raise":
                return f"rumh_raise({line},{self.expr(a['value'])})"
            return f"rumh_builtin({line},{cstr(a['name'])},{self.expr(a['value'])})"
        if k == "index":
            return (f"rumh_index({line},{self.expr(a['container'])},"
                    f"{self.expr(a['index'])})")
        if k == "dynamic_field":
            a = dict(a, obj=self._slot_name(a["obj"]))
            if a["obj"] in self.slots:
                return (f"rumh_field_dynamic_value({line},"
                        f"{self._read_name(a['obj'], line)},"
                        f"{self.expr(a['key'])})")
            return (f"rumh_field_dynamic(env,{line},{cstr(a['obj'])},"
                    f"{self.expr(a['key'])})")
        if k == "field":
            if a["obj"] == "التاريخ" and a["field"] in (
                    "وقت_الآن", "تاريخ_اليوم"):
                return ("rumh_date_now()" if a["field"] == "وقت_الآن"
                        else "rumh_date_today()")
            if isinstance(a["obj"], str):
                a = dict(a, obj=self._slot_name(a["obj"]))
            if isinstance(a["obj"], Node):
                return (f"rumh_field_value({line},"
                        f"{self.expr(a['obj'])},{cstr(a['field'])})")
            if a["obj"] in self.slots:
                return (f"rumh_field_value({line},"
                        f"{self._read_name(a['obj'], line)},"
                        f"{cstr(a['field'])})")
            return f"rumh_field(env,{line},{cstr(a['obj'])},{cstr(a['field'])})"
        if k == "upper":
            a = dict(a, name=self._slot_name(a["name"]))
            if a["name"] in self.slots:
                return f"rumh_upper_value({self._read_name(a['name'], line)})"
            return f"rumh_upper(env,{line},{cstr(a['name'])})"
        if k == "lower":
            a = dict(a, name=self._slot_name(a["name"]))
            if a["name"] in self.slots:
                return f"rumh_lower_value({self._read_name(a['name'], line)})"
            return f"rumh_lower(env,{line},{cstr(a['name'])})"
        if k == "randint":
            return (f"rumh_randint({line},{self.expr(a['low'])},"
                    f"{self.expr(a['high'])})")
        if k == "choice":
            return f"rumh_choice({line},{self.expr(a['value'])})"
        if k == "sqrt":
            return f"rumh_sqrt({line},{self.expr(a['value'])})"
        if k == "split":
            return f"rumh_split({line},{self.expr(a['value'])},{self.expr(a['sep'])})"
        if k == "join":
            return f"rumh_join({line},{self.expr(a['value'])},{self.expr(a['sep'])})"
        if k == "replace":
            return (f"rumh_replace({line},{self.expr(a['value'])},"
                    f"{self.expr(a['old'])},{self.expr(a['new'])})")
        if k == "fetch":
            return f"rumh_fetch({line},{self.expr(a['url'])})"
        if k == "list_dir":
            return f"rumh_list_dir({line},{self.expr(a['path'])})"
        if k == "run_command":
            return f"rumh_run_command({line},{self.expr(a['command'])})"
        if k == "stored":
            return f"rumh_stored({line},{cstr(a['key'])})"
        if k == "today":
            return "rumh_today()"
        if k == "now":
            return "rumh_now()"
        if k == "to_json":
            return f"rumh_to_json({self.expr(a['value'])})"
        if k == "read_file":
            p = a["path"]
            path = cstr(p.args["value"]) if p.kind == "literal" else f"value_to_string({self.expr(p)})"
            return f"rumh_read_file({line},{path})"
        if k == "page":
            _esc = (a["title"].replace("&", "&amp;").replace("<", "&lt;")
                    .replace(">", "&gt;").replace('"', "&quot;"))
            html_head = ('<!DOCTYPE html><html lang="ar" dir="rtl"><head>'
                         '<meta charset="utf-8"><title>' + _esc +
                         "</title></head><body>")
            exprs = [f"v_str({cstr(html_head)})"]
            for tag, val in a["parts"]:
                exprs.append(f"v_str({cstr('<' + tag + '>')})")
                exprs.append(f"rumh_html_escape({self.expr(val)})")
                exprs.append(f"v_str({cstr('</' + tag + '>')})")
            exprs.append(f"v_str({cstr('</body></html>')})")
            out = exprs[0]
            for e in exprs[1:]:
                out = f"rumh_binop({line},\"+\",{out},{e})"
            return out
        if k == "new":
            parts = ",".join(f"{cstr(key)},{self.expr(v)}" for key, v in a["fields"])
            return (f"rumh_new(env,{line},{cstr(a['class_name'])},"
                    f"{len(a['fields'])}{',' + parts if parts else ''})")
        if k == "call":
            return self._seq(
                f"rumh_call(env,{line},{cstr(a['name'])},{len(a['args'])}",
                [self.expr(x) for x in a["args"]])
        if k == "task_start":
            return self._seq(
                f"rumh_task_start(env,{line},{cstr(a['name'])},"
                f"{len(a['args'])}",
                [self.expr(x) for x in a["args"]])
        if k == "task_result":
            return f"rumh_task_result({line},{self.expr(a['value'])})"
        if k == "gen_next":
            return f"rumh_gen_next_value({line},{self.expr(a['value'])})"
        if k == "format":
            fmt = self.expr(a["fmt"])
            return self._seq(f"rumh_format({line},{fmt},{len(a['args'])}",
                             [self.expr(x) for x in a["args"]])
        if k == "comprehension":
            self.counter += 1
            t = self.counter
            cond = (f"truthy({self.expr(a['cond'])})"
                    if a["cond"] is not None else "1")
            return (
                f"({{ Value _src{t}={self.expr(a['source'])};"
                f" Value _res{t}=rumh_list({line},0);"
                f" int _ex{t}; Value _sv{t}=rumh_env_save(env,"
                f"{cstr(a['name'])},&_ex{t});"
                f" int _n{t}=_src{t}.type==13?0:rumh_iter_len(_src{t},{line});"
                f" int _i{t}=0; Value _gv{t}; const char* _cur{t}=0;"
                f" while(1){{ int _has{t};"
                f" if(_src{t}.type==13)"
                f" _has{t}=rumh_gen_next({line},_src{t},&_gv{t});"
                f" else{{ _has{t}=_i{t}<_n{t};"
                f" if(_has{t})_gv{t}=rumh_iter_item_cur(_src{t},_i{t}++,&_cur{t},{line}); }}"
                f" if(!_has{t})break;"
                f" env_define(env,{cstr(a['name'])},_gv{t});"
                f" if({cond})rumh_list_append_value({line},_res{t},"
                f"{self.expr(a['value'])}); }}"
                f" rumh_gen_close(_src{t});"
                f" rumh_env_restore(env,{cstr(a['name'])},_ex{t},_sv{t});"
                f" _res{t}; }})")
        if k == "method_call":
            if a["obj"] in LIBS:
                return self.library_call(nd)
            arg_exprs = [self.expr(x) for x in a["args"]]
            obj_expr = self._read_name(a["obj"], line)
            return self._method_call_expr(obj_expr, a["method"],
                                          arg_exprs, line)
        raise RumhError(line, f"التعبير «{k}» غير مدعوم بعد في المترجم الأصلي.",
                        nd.raw)

    def library_call(self, nd):
        a, line = nd.args, nd.line
        obj, m, args = a["obj"], a["method"], a["args"]
        def one(fn):
            return f"{fn}({self.expr(args[0])})" if len(args) == 1 else None
        if obj == "الرياضيات":
            if m == "sqrt" and len(args) == 1:
                return f"rumh_sqrt({line},{self.expr(args[0])})"
            if m in ("floor", "ceil") and len(args) == 1:
                return f"v_double({m}(as_double({self.expr(args[0])})))"
            if m in ("sin", "cos", "tan", "log", "exp") and len(args) == 1:
                return f"v_double({m}(as_double({self.expr(args[0])})))"
            if m == "pow" and len(args) == 2:
                return (f"v_double(pow(as_double({self.expr(args[0])}),"
                        f"as_double({self.expr(args[1])})))")
        if obj == "التشفير" and m in ("sha256", "بصمة"):
            r = one("rumh_sha256")
            if r: return r
        if obj == "البيانات":
            if m in ("حلّل", "حلل") and len(args) == 1:
                return f"rumh_json_parse({line},{self.expr(args[0])})"
            if m == "نص" and len(args) == 1:
                return f"rumh_to_json({self.expr(args[0])})"
            if m in ("اقرأ_جدول", "اقرا_جدول") and len(args) == 1:
                return f"rumh_csv_parse({line},{self.expr(args[0])})"
            if m == "نص_جدول" and len(args) == 1:
                return f"rumh_csv_write({line},{self.expr(args[0])})"
            if m in ("حلّل_XML", "حلل_XML") and len(args) == 1:
                return f"rumh_xml_parse({line},{self.expr(args[0])})"
            if m == "نص_XML" and len(args) == 1:
                return f"rumh_xml_write({line},{self.expr(args[0])})"
        if obj == "التاريخ":
            if m in ("وقت_الآن", "الآن") and len(args) == 0:
                return "rumh_date_now()"
            if m in ("تاريخ_اليوم", "اليوم") and len(args) == 0:
                return "rumh_date_today()"
            if m in ("سنة", "شهر", "يوم", "ساعة", "دقيقة", "ثانية") \
                    and len(args) == 1:
                part = {"سنة": "year", "شهر": "month", "يوم": "day",
                        "ساعة": "hour", "دقيقة": "minute",
                        "ثانية": "second"}[m]
                return (f"rumh_date_part2({line},{cstr(part)},"
                        f"{self.expr(args[0])})")
            if m in ("فرق_أيام", "فرق") and len(args) == 2:
                return (f"rumh_date_diff_days({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m in ("أضف_أيام", "اضف_أيام") and len(args) == 2:
                return (f"rumh_date_add_days({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m in ("تنسيق", "نسّق", "نسق") and len(args) == 2:
                return (f"rumh_date_format({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m in ("يوم_الأسبوع", "يوم_الاسبوع") and len(args) == 1:
                return f"rumh_date_weekday({line},{self.expr(args[0])})"
        if obj == "القاعدة":
            if m == "افتح" and len(args) == 1:
                return f"rumh_db_open({line},{self.expr(args[0])})"
            if m in ("نفّذ", "نفذ", "استعلم") and len(args) >= 2:
                fn = "rumh_db_query" if m == "استعلم" else "rumh_db_exec"
                rest = ",".join(self.expr(x) for x in args[2:])
                return (f"{fn}({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])},{len(args) - 2}"
                        f"{',' + rest if rest else ''})")
            if m in ("أغلق", "اغلق") and len(args) == 1:
                return f"rumh_db_close({self.expr(args[0])})"
            if m == "قيمة" and len(args) == 1:
                return f"rumh_stored({line},value_to_string({self.expr(args[0])}))"
            if m == "خزّن" and len(args) == 2:
                return (f"({{rumh_store({line},value_to_string({self.expr(args[0])}),"
                        f"{self.expr(args[1])});v_nil();}})")
        if obj == "العشوائي" and m == "عدد" and len(args) == 2:
            return (f"rumh_randint({line},{self.expr(args[0])},"
                    f"{self.expr(args[1])})")
        if obj == "النظام" and m == "متغير" and len(args) == 1:
            return f"rumh_getenv({self.expr(args[0])})"
        if obj == "النظام" and m == "سرد" and len(args) == 1:
            return f"rumh_list_dir({line},{self.expr(args[0])})"
        if obj == "النظام" and m in ("شغّل", "شغل") and len(args) == 1:
            return f"rumh_run_command({line},{self.expr(args[0])})"
        if obj == "الشبكة":
            if m == "اجلب" and len(args) == 1:
                return f"rumh_fetch({line},{self.expr(args[0])})"
            if m == "اجلب_برؤوس" and len(args) == 2:
                return (f"rumh_fetch_headers({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m == "اجلب_كامل" and len(args) in (1, 2):
                headers = self.expr(args[1]) if len(args) == 2 else "v_nil()"
                return (f"rumh_fetch_full({line},{self.expr(args[0])},"
                        f"{headers})")
            if m in ("أرسل_برؤوس", "ارسل_برؤوس") and len(args) == 3:
                return (f"rumh_send_headers({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])},{self.expr(args[2])})")
            if m == "أرسل_كامل" and len(args) in (2, 3):
                headers = self.expr(args[2]) if len(args) == 3 else "v_nil()"
                return (f"rumh_send_full({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])},{headers})")
        if obj == "الأنماط":
            if m == "طابق" and len(args) == 2:
                return (f"rumh_regex_match({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m == "ابحث" and len(args) == 2:
                return (f"rumh_regex_search({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m in ("استبدل", "استبدل_بنمط") and len(args) == 3:
                return (f"rumh_regex_replace({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])},{self.expr(args[2])})")
            if m in ("قسّم", "قسم", "قسّم_بنمط", "قسم_بنمط") and len(args) == 2:
                return (f"rumh_regex_split({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
        if obj == "المقابس":
            if m in ("افتح", "اتصل") and len(args) == 2:
                return (f"rumh_sock_connect({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m == "استمع" and len(args) == 1:
                return f"rumh_sock_listen({line},{self.expr(args[0])})"
            if m == "اقبل" and len(args) == 1:
                return f"rumh_sock_accept({line},{self.expr(args[0])})"
            if m in ("ابعث", "أرسل", "ارسل") and len(args) == 2:
                return (f"rumh_sock_send({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m == "استقبل" and len(args) in (1, 2):
                limit = self.expr(args[1]) if len(args) == 2 else "v_int(4096)"
                return f"rumh_sock_recv({line},{self.expr(args[0])},{limit})"
            if m in ("أغلق", "اغلق") and len(args) == 1:
                return f"rumh_sock_close({self.expr(args[0])})"
        if obj == "المقابس_الحية":
            if m in ("اتصل", "افتح") and len(args) == 1:
                return f"rumh_ws_connect({line},{self.expr(args[0])})"
            if m in ("اتصل", "افتح") and len(args) == 2:
                return (f"rumh_ws_connect_opts({line},"
                        f"{self.expr(args[0])},{self.expr(args[1])})")
            if m in ("ابعث", "أرسل", "ارسل") and len(args) == 2:
                return (f"rumh_ws_send({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])})")
            if m == "استقبل" and len(args) == 1:
                return f"rumh_ws_recv({line},{self.expr(args[0])})"
            if m in ("أغلق", "اغلق") and len(args) == 1:
                return f"rumh_ws_close({self.expr(args[0])})"
        if obj == "الربط":
            if m == "افتح" and len(args) == 1:
                return f"rumh_ffi_open({line},{self.expr(args[0])})"
            if m in ("ناد_عشري", "ناد_صحيح") and 2 <= len(args) <= 6:
                fn = ("rumh_ffi_call_double" if m == "ناد_عشري"
                      else "rumh_ffi_call_int")
                rest = ",".join(self.expr(x) for x in args[2:])
                return (f"{fn}({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])},{len(args) - 2}"
                        f"{',' + rest if rest else ''})")
            if m == "ناد_نصي" and len(args) == 3:
                return (f"rumh_ffi_call_str({line},{self.expr(args[0])},"
                        f"{self.expr(args[1])},{self.expr(args[2])})")
            if m in ("أغلق", "اغلق") and len(args) == 1:
                return f"rumh_ffi_close({self.expr(args[0])})"
        if obj == "الواجهة":
            gui = {"افتح": ("rumh_gui_open", 3), "امسح": ("rumh_gui_clear", 2),
                   "ارسم_مستطيل": ("rumh_gui_rect", 6),
                   "ارسم_خط": ("rumh_gui_line", 6),
                   "ارسم_نص": ("rumh_gui_text", 5),
                   "شكّل": ("rumh_gui_shape", 1), "شكل": ("rumh_gui_shape", 1),
                   "اعرض": ("rumh_gui_present", 1),
                   "حدث": ("rumh_gui_event", 1),
                   "أغلق": ("rumh_gui_close", 1), "اغلق": ("rumh_gui_close", 1),
                   "توقف": ("rumh_gui_delay", 1)}
            if m in gui and len(args) == gui[m][1]:
                rest = ",".join(self.expr(x) for x in args)
                return f"{gui[m][0]}({line},{rest})"
        if obj == "الصورة":
            img = {"اقرأ": ("rumh_img_read", 1), "اقرا": ("rumh_img_read", 1),
                   "اكتب": ("rumh_img_write", 2),
                   "أنشئ": ("rumh_img_create", 3), "انشئ": ("rumh_img_create", 3),
                   "رمّد": ("rumh_img_gray", 1), "رمد": ("rumh_img_gray", 1),
                   "صغّر": ("rumh_img_resize", 3), "صغر": ("rumh_img_resize", 3)}
            if m in img and len(args) == img[m][1]:
                rest = ",".join(self.expr(x) for x in args)
                return f"{img[m][0]}({line},{rest})"
        if obj == "الصوت":
            snd = {"نغمة": ("rumh_audio_tone", 3),
                   "معلومات": ("rumh_audio_info", 1),
                   "شغّل": ("rumh_audio_play", 1),
                   "شغل": ("rumh_audio_play", 1),
                   "شغّل_نغمة": ("rumh_audio_play_tone", 2),
                   "شغل_نغمة": ("rumh_audio_play_tone", 2)}
            if m in snd and len(args) == snd[m][1]:
                rest = ",".join(self.expr(x) for x in args)
                return f"{snd[m][0]}({line},{rest})"
        raise RumhError(
            line,
            f"الدالة «{m}» من مكتبة «{obj}» غير مدعومة بعد في الأصلي.",
            nd.raw)

    # ---------------------------------------------------------- تعليمات
    def block(self, stmts, indent=1):
        lines = []
        for st in stmts:
            lines.extend(self.stmt(st, indent))
        return lines

    def _pattern_cond(self, pattern, value_c, line):
        kind = pattern[0]
        if kind in ("any", "bind"):
            return "1"
        if kind == "lit":
            return (f"truthy(rumh_compare({line},\"==\",{value_c},"
                    f"{self.expr(pattern[1])}))")
        if kind == "list":
            conds = [f"rumh_is_list_len({value_c},{len(pattern[1])})"]
            for i, sub in enumerate(pattern[1], start=1):
                conds.append(self._pattern_cond(
                    sub,
                    f"rumh_index({line},{value_c},v_int({i}))", line))
            return "(" + "&&".join(conds) + ")"
        if kind == "card":
            conds = []
            for key, sub in pattern[1]:
                conds.append(f"rumh_has_field({value_c},{cstr(key)})")
                conds.append(self._pattern_cond(
                    sub,
                    f"rumh_field_value({line},{value_c},{cstr(key)})",
                    line))
            return "(" + "&&".join(conds) + ")" if conds else "1"
        return "0"

    def _pattern_binds_c(self, pattern, value_c, line, pad):
        kind = pattern[0]
        if kind == "bind":
            return [f"{pad}env_set(env,{cstr(pattern[1])},{value_c});"]
        if kind == "list":
            lines = []
            for i, sub in enumerate(pattern[1], start=1):
                lines.extend(self._pattern_binds_c(
                    sub, f"rumh_index({line},{value_c},v_int({i}))",
                    line, pad))
            return lines
        if kind == "card":
            lines = []
            for key, sub in pattern[1]:
                lines.extend(self._pattern_binds_c(
                    sub,
                    f"rumh_field_value({line},{value_c},{cstr(key)})",
                    line, pad))
            return lines
        return []

    def stmt(self, nd, indent=1):
        # إعادة استعمال أسماء المؤقتات في كل تعليمة: أسماء فريدة لكل
        # تعليمة في دالة ضخمة (أنماط المكتبة) تنفخ إطار المكدس لمئات
        # الكيلوبايتات فينهار المترجم الذاتي بصمت عند حد مكدس صغير.
        # المؤقتات داخل كتل متداخلة تظلّل الخارجية في C بأمان.
        self.counter = 0
        pad = "    " * indent
        k, a, line = nd.kind, nd.args, nd.line
        if k == "assign":
            self.counter += 1
            t = self.counter
            target = (self.slots[a["name"]] if a["name"] in self.slots
                      else None)
            store = (f"{target}=_lv{t};" if target else
                     f"env_set(env,{cstr(a['name'])},_lv{t});")
            return [f"{pad}{{ Value _lv{t}={self.expr(a['value'])}; {store}"
                    f" env_set(env,{cstr('آخر_قيمة')},_lv{t});"
                    f" if(_lv{t}.type==5)env_set(env,{cstr('آخر_اسم')},"
                    f"v_str({cstr(a['name'])})); }}"]
        if k == "append_last":
            # القائمة قد تسكن مؤشراً محلياً: زامنه مع البيئة حول النداء
            sync = "".join(
                f"env_define(env,{cstr(n)},{c});"
                if n in self.param_slots else
                f"if({c}.type!=10)env_define(env,{cstr(n)},{c});"
                for n, c in self.slots.items())
            back = "".join(
                f"{{Value _rb;if(env_lookup(env,{cstr(n)},&_rb))"
                f"{c}=_rb;}}"
                for n, c in self.slots.items())
            return [f"{pad}{{ {sync}rumh_append_last(env,{line});"
                    f"{back} }}"]
        if k == "set_field":
            if isinstance(a["obj"], str):
                a = dict(a, obj=self._slot_name(a["obj"]))
            if isinstance(a["obj"], Node):
                return [f"{pad}rumh_set_field_value({line},"
                        f"{self.expr(a['obj'])},"
                        f"{cstr(a['field'])},{self.expr(a['value'])});"]
            if a["obj"] in self.slots:
                return [f"{pad}rumh_set_field_value({line},"
                        f"{self._read_name(a['obj'], line)},"
                        f"{cstr(a['field'])},{self.expr(a['value'])});"]
            return [f"{pad}rumh_set_field(env,{line},{cstr(a['obj'])},"
                    f"{cstr(a['field'])},{self.expr(a['value'])});"]
        if k == "set_dynamic":
            if a["obj"] in self.slots:
                return [f"{pad}rumh_set_dynamic_value({line},"
                        f"{self._read_name(a['obj'], line)},"
                        f"{self.expr(a['key'])},{self.expr(a['value'])});"]
            return [f"{pad}rumh_set_dynamic(env,{line},{cstr(a['obj'])},"
                    f"{self.expr(a['key'])},{self.expr(a['value'])});"]
        if k == "augment":
            op = "+" if a["sign"] > 0 else "-"
            if a["name"] in self.slots:
                c = self.slots[a["name"]]
                return [f"{pad}{c}=rumh_binop({line},{cstr(op)},"
                        f"{self._read_name(a['name'], line)},"
                        f"{self.expr(a['value'])});"]
            return [f"{pad}env_set(env,{cstr(a['name'])},rumh_binop({line},"
                    f"{cstr(op)},env_get(env,{cstr(a['name'])},{line}),"
                    f"{self.expr(a['value'])}));"]
        if k == "setcolor":
            return [f"{pad}rumh_set_color({a.get('color',0)});"]
        if k == "print":
            if a.get("err"):
                call = self._seq(f"rumh_print_err({line},{len(a['values'])}",
                                 [self.expr(v) for v in a["values"]])
            elif a.get("color"):
                call = self._seq(
                    f"rumh_print_color({line},{a['color']},"
                    f"{len(a['values'])}",
                    [self.expr(v) for v in a["values"]])
            else:
                call = self._seq(f"rumh_print({line},{len(a['values'])}",
                                 [self.expr(v) for v in a["values"]])
            return [f"{pad}(void){call};"]
        if k == "ask":
            self.counter += 1
            t = self.counter
            store = (f"{self.slots[a['name']]}=_lv{t};"
                     if a["name"] in self.slots else
                     f"env_set(env,{cstr(a['name'])},_lv{t});")
            return [f"{pad}{{ Value _lv{t}=rumh_ask_value({line},"
                    f"{cstr(a['prompt'])},{1 if a['numeric'] else 0});"
                    f" {store} env_set(env,{cstr('آخر_قيمة')},_lv{t}); }}"]
        if k == "if":
            lines = []
            for i, (cond, body) in enumerate(a["branches"]):
                if cond is None:
                    lines.append(f"{pad}else {{")
                elif i == 0:
                    lines.append(f"{pad}if(truthy({self.expr(cond)})) {{")
                else:
                    lines.append(f"{pad}else if(truthy({self.expr(cond)})) {{")
                lines.extend(self.block(body, indent + 1))
                lines.append(f"{pad}}}")
            return lines
        if k == "repeat":
            self.counter += 1
            t = self.counter
            lines = [f"{pad}{{ long long _n{t}=rumh_repeat_count({line},{self.expr(a['count'])});",
                     f"{pad}  for(long long _i{t}=0;_i{t}<_n{t};_i{t}++) {{"]
            lines.extend(self.block(a["body"], indent + 1))
            lines.append(f"{pad}  }} }}")
            return lines
        if k == "for_range":
            self.counter += 1
            t = self.counter
            lines = [
                f"{pad}{{ double _s{t}=rumh_loop_bound({line},{self.expr(a['start'])},1);"
                f" double _e{t}=rumh_loop_bound({line},{self.expr(a['end'])},0);"
                f" double _step{t}=_s{t}<=_e{t}?1:-1;",
                f"{pad}  for(double _i{t}=_s{t};_step{t}>0?_i{t}<=_e{t}:_i{t}>=_e{t};_i{t}+=_step{t}) {{",
                (f"{pad}    {self.slots[a['name']]}="
                 f"_i{t}==floor(_i{t})?v_int((long long)_i{t}):v_double(_i{t});"
                 if a["name"] in self.slots else
                 f"{pad}    env_set(env,{cstr(a['name'])},"
                 f"_i{t}==floor(_i{t})?v_int((long long)_i{t}):v_double(_i{t}));"),
            ]
            lines.extend(self.block(a["body"], indent + 1))
            lines.append(f"{pad}  }} }}")
            return lines
        if k == "for_each":
            self.counter += 1
            t = self.counter
            assign = (f"{self.slots[a['name']]}=_gv{t};"
                      if a["name"] in self.slots else
                      f"env_set(env,{cstr(a['name'])},_gv{t});")
            lines = [
                f"{pad}{{ Value _it{t}={self.expr(a['iterable'])};"
                f" int _n{t}=_it{t}.type==13?0:rumh_iter_len(_it{t},{line});"
                f" int _i{t}=0; Value _gv{t}; const char* _cur{t}=0;",
                f"{pad}  while(1) {{ int _has{t};"
                f" if(_it{t}.type==13)"
                f" _has{t}=rumh_gen_next({line},_it{t},&_gv{t});"
                f" else {{ _has{t}=_i{t}<_n{t};"
                f" if(_has{t})_gv{t}=rumh_iter_item_cur(_it{t},_i{t}++,&_cur{t},{line}); }}"
                f" if(!_has{t})break;",
                f"{pad}    {assign}",
            ]
            lines.extend(self.block(a["body"], indent + 1))
            lines.append(f"{pad}  }} rumh_gen_close(_it{t}); }}")
            return lines
        if k == "while":
            lines = [f"{pad}while(truthy({self.expr(a['cond'])})) {{"]
            lines.extend(self.block(a["body"], indent + 1))
            lines.append(f"{pad}}}")
            return lines
        if k == "break":
            pre = f"try_pop_n({self.try_depth}); " if self.try_depth else ""
            return [f"{pad}{pre}break;"]
        if k == "exit":
            val = self.expr(a["value"]) if a["value"] is not None else "v_int(0)"
            return [f"{pad}exit(rumh_exit_code({line},{val}));"]
        if k == "continue":
            pre = f"try_pop_n({self.try_depth}); " if self.try_depth else ""
            return [f"{pad}{pre}continue;"]
        if k == "return":
            pre = f"try_pop_n({self.try_depth}); " if self.try_depth else ""
            if not self.in_function:
                return [f"{pad}{pre}return 0;"]
            val = self.expr(a["value"]) if a["value"] is not None else "v_nil()"
            self.counter += 1
            t = self.counter
            return [f"{pad}{{ Value _ret{t}={val}; {pre}"
                    f"env_release(env); return _ret{t}; }}"]
        if k == "yield":
            return [f"{pad}rumh_yield({line},{self.expr(a['value'])});"]
        if k == "function_def":
            c_name = self.collect_function(a["name"], a["params"], a["body"],
                                           line, is_method=False)
            register = ("register_generator_env" if a.get("generator")
                        else "register_function_env")
            lines = [f"{pad}{register}(env,{cstr(a['name'])},{c_name},"
                     f"{len(a['params'])});"]
            for dec in reversed(a.get("decorators") or []):
                lines.append(
                    f"{pad}rumh_apply_decorator(env,{line},{cstr(dec)},"
                    f"{cstr(a['name'])});")
            if a.get("alias"):
                # الاسم المختصر (أول كلمة) ما لم يكن معرفاً قبلاً
                lines.append(
                    f"{pad}{{ Value _av,_fv;"
                    f" if(!env_lookup(env,{cstr(a['alias'])},&_av)"
                    f"&&env_lookup(env,{cstr(a['name'])},&_fv))"
                    f"env_define(env,{cstr(a['alias'])},_fv); }}")
            return lines
        if k == "class_def":
            fields = ",".join(cstr(f) for f in a["fields"])
            parent = cstr(a["parent"]) if a["parent"] else "NULL"
            self.counter += 1
            t = self.counter
            lines = [
                f"{pad}{{ const char* _fields{t}[]={{{fields}}};",
                f"{pad}  RumhClass* _cls{t}=register_class({line},"
                f"{cstr(a['name'])},{parent},{len(a['fields'])},_fields{t});",
                f"{pad}  env_define(env,{cstr(a['name'])},v_class(_cls{t}));",
            ]
            for m in a["methods"]:
                c_name = self.collect_function(
                    m.args["name"], ["نفسه"] + m.args["params"],
                    m.args["body"], m.line, is_method=True)
                lines.append(
                    f"{pad}  class_add_method_gen(_cls{t},"
                    f"{cstr(m.args['name'])},{c_name},"
                    f"{len(m.args['params'])},"
                    f"{1 if m.args.get('generator') else 0});")
                for dec in reversed(m.args.get("decorators") or []):
                    lines.append(
                        f"{pad}  rumh_class_apply_decorator(env,{m.line},"
                        f"_cls{t},{cstr(m.args['name'])},{cstr(dec)});")
                alias = m.args.get("alias")
                if alias and alias not in {
                        x.args["name"] for x in a["methods"]}:
                    lines.append(
                        f"{pad}  class_add_method_gen(_cls{t},"
                        f"{cstr(alias)},{c_name},"
                        f"{len(m.args['params'])},"
                        f"{1 if m.args.get('generator') else 0});")
                    for dec in reversed(m.args.get("decorators") or []):
                        lines.append(
                            f"{pad}  rumh_class_apply_decorator(env,"
                            f"{m.line},_cls{t},{cstr(alias)},"
                            f"{cstr(dec)});")
            lines.append(f"{pad}}}")
            return lines
        if k == "match":
            self.counter += 1
            t = self.counter
            subject_c = f"_m{t}"
            lines = [f"{pad}{{ Value {subject_c}={self.expr(a['subject'])};"]
            for i, (pattern, body) in enumerate(a["cases"]):
                cond = self._pattern_cond(pattern, subject_c, line)
                head = "if" if i == 0 else "else if"
                lines.append(f"{pad}  {head}({cond}) {{")
                lines.extend(self._pattern_binds_c(
                    pattern, subject_c, line, pad + "    "))
                lines.extend(self.block(body, indent + 2))
                lines.append(f"{pad}  }}")
            lines.append(f"{pad}}}")
            return lines
        if k == "try":
            self.counter += 1
            t = self.counter
            lines = [f"{pad}{{ jmp_buf _jb{t};",
                     f"{pad}  if(setjmp(_jb{t})==0) {{ try_push(&_jb{t});"]
            self.try_depth += 1
            lines.extend(self.block(a["body"], indent + 1))
            self.try_depth -= 1
            lines.append(f"{pad}    try_pop();")
            lines.append(f"{pad}  }} else {{")
            lines.extend(self.block(a["handler"], indent + 1))
            lines.append(f"{pad}  }} }}")
            return lines
        if k == "server":
            parts = []
            for path, expr in a["routes"]:
                ret = Node("return", line, "", {"value": expr})
                fn = self.collect_function(
                    f"مسار {path}", [], [ret], line, is_method=False,
                    is_route=True)
                parts.append(f"{cstr(path)},{fn}")
            if a["fallback"] is not None:
                ret = Node("return", line, "", {"value": a["fallback"]})
                fb = self.collect_function(
                    "احتياط", [], [ret], line, is_method=False,
                    is_route=True)
            else:
                fb = "NULL"
            args = ",".join(parts)
            if a.get("secure"):
                return [f"{pad}rumh_serve_tls({line},env,"
                        f"{self.expr(a['port'])},{self.expr(a['cert'])},"
                        f"{self.expr(a['key'])},"
                        f"{len(a['routes'])}{',' + args if args else ''},"
                        f"{fb});"]
            return [f"{pad}rumh_serve({line},env,{self.expr(a['port'])},"
                    f"{len(a['routes'])}{',' + args if args else ''},{fb});"]
        if k == "expr_stmt":
            self.counter += 1
            t = self.counter
            return [f"{pad}{{ Value _lv{t}={self.expr(a['value'])};"
                    f" env_set(env,{cstr('آخر_قيمة')},_lv{t}); }}"]
        if k == "list_append":
            if a["name"] in self.slots:
                return [f"{pad}rumh_list_append_value({line},"
                        f"{self._read_name(a['name'], line)},"
                        f"{self.expr(a['value'])});"]
            return [f"{pad}rumh_list_append(env,{line},{cstr(a['name'])},"
                    f"{self.expr(a['value'])});"]
        if k == "list_remove":
            if a["name"] in self.slots:
                return [f"{pad}rumh_list_remove_value({line},"
                        f"{self._read_name(a['name'], line)},"
                        f"{self.expr(a['value'])});"]
            return [f"{pad}rumh_list_remove(env,{line},{cstr(a['name'])},"
                    f"{self.expr(a['value'])});"]
        if k == "list_sort":
            if a["name"] in self.slots:
                return [f"{pad}rumh_list_sort_value({line},"
                        f"{self._read_name(a['name'], line)});"]
            return [f"{pad}rumh_list_sort(env,{line},{cstr(a['name'])});"]
        if k == "list_reverse":
            if a["name"] in self.slots:
                return [f"{pad}rumh_list_reverse_value({line},"
                        f"{self._read_name(a['name'], line)});"]
            return [f"{pad}rumh_list_reverse(env,{line},{cstr(a['name'])});"]
        if k in ("save_file", "append_file"):
            p = a["path"]
            path = (cstr(p.args["value"]) if p.kind == "literal"
                    else f"value_to_string({self.expr(p)})")
            append = 1 if k == "append_file" else 0
            return [f"{pad}rumh_save_file({line},{self.expr(a['value'])},"
                    f"{path},{append});"]
        if k == "store":
            return [f"{pad}rumh_store({line},{cstr(a['key'])},"
                    f"{self.expr(a['value'])});"]
        if k == "send":
            return [f"{pad}rumh_send({line},{self.expr(a['value'])},"
                    f"{self.expr(a['url'])});"]
        if k == "sleep":
            return [f"{pad}rumh_sleep({line},{self.expr(a['value'])});"]
        if k == "breakpoint":
            return [f"{pad}/* نقطة توقف: للمصحّح فقط */"]
        if k == "use_library":
            if a["name"] in LIBS:
                return [f"{pad}/* مكتبة {a['name']} */"]
            raise RumhError(line, f"المكتبة «{a['name']}» غير معروفة.", nd.raw)
        raise RumhError(line, f"التعليمة «{k}» غير مدعومة بعد في المترجم الأصلي.",
                        nd.raw)

    def collect_function(self, name, params, body, line, is_method,
                         is_route=False):
        self.fn_counter += 1
        c_name = f"rumh_fn_{self.fn_counter}"
        outer = set(self.top_names)
        for scope in self.scope_stack:
            outer |= scope
        if is_route:
            outer |= SERVER_PREDEFINED
        slots, scope = _analyze_body(body, params, outer,
                                     is_method=is_method,
                                     ref_counts=self.ref_counts)
        entry = [c_name, name, params, body, line, is_method, None, slots]
        self.functions.append(entry)
        saved = self.try_depth
        saved_slots, saved_params = self.slots, self.param_slots
        self.try_depth = 0
        self.in_function += 1
        self.slots = slots
        self.param_slots = {n for n in slots if n in params}
        self.scope_stack.append(scope)
        entry[6] = self.block(body, 1)
        self.scope_stack.pop()
        self.slots, self.param_slots = saved_slots, saved_params
        self.in_function -= 1
        self.try_depth = saved
        return c_name

    def _resolve_import(self, nd, path, base_dir):
        bases = [base_dir, os.getcwd()]
        env_std = os.environ.get("RUMH_STDLIB")
        if env_std:
            bases.append(env_std)
        bases += [os.path.join(HERE, "stdlib"),
                  os.path.join(HERE, "..", "converter", "stdlib")]
        names = [path] if path.endswith(".rumh") else [path, path + ".rumh"]
        # حزم مثبّتة محلياً بـ rumh package install
        stem = os.path.splitext(os.path.basename(path))[0]
        pkg_bases = [os.path.join(b, ".rumh-packages", stem)
                     for b in (base_dir, os.getcwd()) if b]
        pkg_bases += [os.path.join(b, ".rumh-packages")
                      for b in (base_dir, os.getcwd()) if b]
        for base in bases + pkg_bases:
            if not base:
                continue
            for name in names:
                cand = os.path.normpath(os.path.join(base, name))
                if os.path.isfile(cand):
                    return cand
        raise RumhError(
            nd.line,
            f"الملف المستورد «{path}» غير موجود. تأكد من الاسم والمسار.",
            nd.raw)

    def _rename_module(self, stmts, alias):
        defined = []
        for st in stmts:
            if st.kind in ("function_def", "class_def", "assign"):
                if st.args["name"] not in defined:
                    defined.append(st.args["name"])
                fn_alias = st.args.get("alias")
                if fn_alias and fn_alias not in defined:
                    defined.append(fn_alias)
        mapping = {name: f"{alias}__{name}" for name in defined}

        def walk(obj):
            if isinstance(obj, Node):
                a = obj.args
                for key in ("name", "obj", "class_name", "parent",
                            "alias"):
                    if key in a and isinstance(a[key], str) and a[key] in mapping:
                        a[key] = mapping[a[key]]
                for v in a.values():
                    walk(v)
            elif isinstance(obj, dict):
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, (list, tuple)):
                for v in obj:
                    walk(v)

        for st in stmts:
            walk(st)
        pairs = [(name, Node("name", 0, "", {"name": mapping[name]}))
                 for name in defined]
        ns = Node("assign", 0, "", {
            "name": alias,
            "value": Node("card", 0, "", {"pairs": pairs})})
        return stmts + [ns]

    def _expand_imports(self, stmts, base_dir, imported, stack):
        out = []
        for st in stmts:
            if st.kind != "import_file":
                out.append(st)
                continue
            resolved = self._resolve_import(st, st.args["path"], base_dir)
            real = os.path.realpath(resolved)
            alias = st.args.get("alias")
            if real in stack:
                chain = " ← ".join(os.path.basename(x)
                                    for x in stack + [real])
                raise RumhError(st.line, f"استيراد دائري: {chain}.", st.raw)
            key = (real, alias or "")
            if key in imported:
                continue
            imported.add(key)
            with open(resolved, encoding="utf-8") as fh:
                module = parse_rumh(
                    fh.read(),
                    pattern_loader=self._loader(os.path.dirname(resolved)))
            expanded = self._expand_imports(
                module, os.path.dirname(resolved), imported,
                stack + [real])
            if alias:
                expanded = self._rename_module(expanded, alias)
            out.extend(expanded)
        return out

    def _loader(self, base_dir):
        def resolve(path, alias, line, base):
            fake = Node("import_file", line.number, line.raw,
                        {"path": path, "alias": alias})
            return self._resolve_import(fake, path, base)
        return make_pattern_loader(resolve)(base_dir)

    def compile(self, source: str, base_dir: str = None) -> str:
        base = os.path.abspath(base_dir) if base_dir else os.getcwd()
        program = self._expand_imports(
            parse_rumh(source, pattern_loader=self._loader(base)),
            base, set(), [])
        self.top_names = _top_level_names(program)
        self.ref_counts = _ref_counts(program)
        main_slots, _ = _analyze_body(
            program, [], set(), is_main=True,
            main_captured=_main_captured(program),
            ref_counts=self.ref_counts)
        self.slots = main_slots
        self.param_slots = set()
        main_lines = [f"    Value {c}=v_undef();"
                      for c in main_slots.values()]
        main_lines.extend(self.block(program, 1))
        with open(os.path.join(HERE, "rumh_runtime.h"), encoding="utf-8") as fh:
            runtime = fh.read()
        out = ["/* مولّد من رُمح بـrumhc — ملف تنفيذي أصلي بلا Python */",
               runtime, ""]
        for c_name, *_ in self.functions:
            out.append(f"static Value {c_name}(Env*,Value*,int,int);")
        out.append("")
        for (c_name, name, params, body, line, is_method,
             body_lines, slots) in self.functions:
            out.append(f"static Value {c_name}(Env* caller,Value* args,"
                       f"int nargs,int line) {{")
            out.append("    (void)nargs; (void)line;")
            out.append("    Env* env=env_new(caller);")
            for pname, c in slots.items():
                if pname in params:
                    idx = len(params) - 1 - params[::-1].index(pname)
                    out.append(f"    Value {c}=args[{idx}];")
                else:
                    out.append(f"    Value {c}=v_undef();")
            for i, p in enumerate(params):
                if p not in slots:
                    out.append(f"    env_define(env,{cstr(p)},args[{i}]);")
            out.extend(body_lines)
            out.append("    env_release(env); return v_nil();")
            out.append("}")
            out.append("")
        out.append("static int rumh_real_main(int argc,char** argv) {")
        out.append("    rumh_init_args(argc,argv);")
        out.append("    Env* env=global_env;")
        out.extend(main_lines)
        out.append("    return 0;")
        out.append("}")
        out.append("int main(int argc,char** argv) {"
                   " return rumh_run_big_stack(rumh_real_main,argc,argv); }")
        return "\n".join(out) + "\n"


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


def _force_utf8():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None) -> int:
    _ensure_utf8_filesystem(argv)
    _force_utf8()
    ap = argparse.ArgumentParser(
        description="مترجم رُمح RUMH إلى ملف تنفيذي أصلي")
    ap.add_argument("input", help="ملف رُمح .rumh")
    ap.add_argument("-o", "--output", help="اسم الملف التنفيذي الناتج")
    ap.add_argument("--emit-c", help="اكتب كود C المولّد في هذا الملف أيضاً")
    ap.add_argument("--cc", default=os.environ.get("CC", "cc"),
                    help="مترجم C (افتراضياً cc)")
    ap.add_argument("--static", action="store_true",
                    help="ملف تنفيذي ثابت بلا مكتبات مشتركة")
    args = ap.parse_args(argv)
    try:
        with open(args.input, encoding="utf-8-sig") as fh:
            source = fh.read()
    except FileNotFoundError:
        print(f"خطأ: الملف غير موجود: «{args.input}». "
              "تأكد من الاسم والمسار.", file=sys.stderr)
        return 1
    except IsADirectoryError:
        print(f"خطأ: «{args.input}» مجلد لا ملف برنامج. "
              "أعطني اسم ملف .rumh داخل المجلد.", file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print(f"خطأ: الملف «{args.input}» ليس بترميز UTF-8. "
              "احفظه من محررك بترميز UTF-8 ثم حاول من جديد.",
              file=sys.stderr)
        return 1
    except OSError:
        print(f"خطأ: لم أستطع قراءة الملف «{args.input}». "
              "تأكد من الاسم والصلاحيات.", file=sys.stderr)
        return 1
    try:
        c_code = Compiler().compile(
            source, base_dir=os.path.dirname(os.path.abspath(args.input)))
    except RumhError as exc:
        print(f"خطأ في السطر {exc.line}: {exc.message}", file=sys.stderr)
        if exc.source_line:
            print(f"  {exc.source_line}", file=sys.stderr)
        return 1
    output = args.output or os.path.splitext(os.path.basename(args.input))[0]
    if args.emit_c:
        c_path = args.emit_c
    else:
        # اسم فريد: بناءان متوازيان لنفس الناتج لا يتشاركان ملف C
        fd, c_path = tempfile.mkstemp(
            dir=os.path.dirname(os.path.abspath(output)),
            prefix=os.path.basename(output) + ".", suffix=".c")
        os.close(fd)
    with open(c_path, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    cmd = [args.cc, "-O2", "-std=gnu11"]
    if args.static:
        cmd.append("-static")
    cmd += ["-o", output, c_path, "-lm", "-ldl", "-pthread"]
    proc = subprocess.run(
        cmd,
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        return proc.returncode
    if not args.emit_c:
        try:
            os.unlink(c_path)
        except FileNotFoundError:
            pass
    print(f"تم: {output} (ملف تنفيذي أصلي، بلا Python وقت التشغيل)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
