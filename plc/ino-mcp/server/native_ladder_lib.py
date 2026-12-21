# -*- coding: utf-8 -*-
"""native_ladder_lib — 把 CODESYS native XML (.native) 渲染成每线圈一行的文字梯形图。

语义（2026-12-04 由 DEMO01 实测定标）：
  * 网络 = NetworkItems → item(Input + Trees，可递归) / 叶子(RValue + OutputItems)
  * 触点 Flags：0=常开、1=常闭、16=上升沿；其他值原样标注待核
  * 线圈 Flags：0=普通、2=置位 S、3=复位 R
  * 盒子：BoxType + InputParam/OutputParam.Names + InputItems/OutputItems
自检：渲染出的触点/线圈/盒子数量必须与 XML 完全一致，否则 ok=False 并列出未渲染触点 id。
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

__all__ = ["render_file"]


class _Counters:
    def __init__(self):
        self.contacts = 0
        self.coils = 0
        self.boxes = 0
        self.ids = []


def _child(node, name):
    for ch in node:
        if ch.get("Name") == name:
            return ch
    return None


def _txt(node, name):
    ch = _child(node, name)
    return (ch.text or "").strip() if ch is not None else ""


def _scalar(node, name):
    ch = _child(node, name)
    if ch is None or len(list(ch)) > 0:
        return ""
    return (ch.text or "").strip()


def _ctext(n):
    return (n.text or "").strip() if n is not None else ""


def _is_contact(n):
    c = _child(n, "IsContact")
    return c is not None and _ctext(c) == "True"


def _is_coil(n):
    c = _child(n, "IsCoil")
    return c is not None and _ctext(c) == "True"


def _box_type(n):
    b = _child(n, "BoxType")
    return _ctext(b) if b is not None else ""


def _pin_names(node):
    ip = _child(node, "InputParam")
    if ip is None:
        return []
    names = _child(ip, "Names")
    return [(x.text or "").strip() for x in list(names)] if names is not None else []


def _out_pin_names(node):
    op = _child(node, "OutputParam")
    if op is None:
        return []
    names = _child(op, "Names")
    return [(x.text or "").strip() for x in list(names)] if names is not None else []


def _out_entries(node):
    outs = _child(node, "OutputItems")
    if outs is None:
        return []
    lst = _child(outs, "OutputItems")
    container = lst if lst is not None else outs
    return [(i + 1, x) for i, x in enumerate(list(container))]


def _segs(node, cnt):
    """表达式节点 → 串联段列表（触点和盒子各成一段）。"""
    if node is None or node.tag == "Null":
        return []
    if _is_contact(node):
        cnt.contacts += 1
        cnt.ids.append(_txt(node, "Id"))
        pre = _segs(_child(node, "Input"), cnt) if _child(node, "Input") is not None else []
        op = _child(node, "Operand")
        name = _txt(op, "Operand") if op is not None else ""
        fl = _txt(_child(op, "Flags"), "Flags") if op is not None else ""
        if not name:
            return pre
        if fl == "1":
            return pre + ["[/%s]" % name]
        if fl == "16":
            return pre + ["[↑%s]" % name]
        if fl and fl != "0":
            return pre + ["[?%s:%s]" % (fl, name)]
        return pre + ["[%s]" % name]

    bt = _box_type(node)
    if bt:
        cnt.boxes += 1
        pre = _segs(_child(node, "Input"), cnt) if _child(node, "Input") is not None else []
        isbox = _ctext(_child(node, "IsBoxType")) == "True"
        ins = _child(node, "InputItems")
        kids = [_as_condition(x, cnt) for x in list(ins)] if ins is not None else []
        if bt in ("AND", "OR") and not isbox:
            if bt == "AND":
                out = list(pre)
                for k in kids:
                    out += k
                return out
            alts = ["--".join(k) if k else "TRUE" for k in kids]
            return pre + ["[(" + " OR ".join(alts) + ")]"]
        pins = _pin_names(node)
        unnamed = max(0, len(kids) - len(pins))
        unnamed_seen = 0
        parts = []
        for i, k in enumerate(kids):
            val = " · ".join(k) if k else ""
            if not val:
                continue
            if i < len(pins) and pins[i]:
                pin = pins[i]
            else:
                unnamed_seen += 1
                pin = "IN" if unnamed == 1 else "IN%d" % unnamed_seen
            parts.append("%s:=%s" % (pin, val))
        onames = _out_pin_names(node)
        extra = []
        entries = _out_entries(node)
        for pos, x in entries:
            if _is_coil(x):
                continue
            v = _scalar(x, "Operand")
            if not v:
                continue
            if pos - 1 < len(onames) and onames[pos - 1]:
                name = onames[pos - 1]
            elif len(entries) == 2:
                name = "OUT"
            else:
                name = "OUT%d" % pos
            extra.append("%s:=%s" % (name, v))
        return pre + ["[%s(%s)]" % (bt, ", ".join(parts + extra))]

    op = _child(node, "Operand")
    if op is not None and len(list(op)) > 0:
        v = _txt(op, "Operand")
    else:
        v = _scalar(node, "Operand")
    return ["[%s]" % v] if v else []


def _as_condition(node, cnt):
    """把节点当条件求值：串联段列表；并联分支合并成 (A OR B)。"""
    if node is None or node.tag == "Null":
        return []
    if _is_contact(node) or _box_type(node):
        return _segs(node, cnt)
    trees = _child(node, "Trees")
    if trees is not None:
        pre = _as_condition(_child(node, "Input"), cnt) if _child(node, "Input") is not None else []
        alts = [_as_condition(t, cnt) for t in list(trees)]
        alts = [a for a in alts if a]
        if len(alts) == 1:
            return pre + alts[0]
        if alts:
            return pre + ["(" + " OR ".join("--".join(a) for a in alts) + ")"]
        return pre
    rv = _child(node, "RValue")
    if rv is not None:
        return _as_condition(rv, cnt)
    return _segs(node, cnt)


def _coils_of(node, cnt):
    outs = _child(node, "OutputItems")
    res = []
    if outs is None:
        return res
    for x in outs.iter("Single"):
        if _is_coil(x):
            cnt.coils += 1
            res.append((_scalar(x, "Operand"), _txt(_child(x, "Flags"), "Flags")))
    return res


def _collect(node, prefix, rungs, cnt):
    if _is_contact(node) or _box_type(node):
        seg = _segs(node, cnt)
        trees = _child(node, "Trees")
        if trees is not None:
            for t in list(trees):
                _collect(t, prefix + seg, rungs, cnt)
            return
        rungs.append((prefix + seg, _coils_of(node, cnt)))
        return
    trees = _child(node, "Trees")
    if trees is not None:
        pre = prefix + _as_condition(_child(node, "Input"), cnt) if _child(node, "Input") is not None else prefix
        for t in list(trees):
            _collect(t, pre, rungs, cnt)
        return
    outs = _child(node, "OutputItems")
    rv = _child(node, "RValue")
    if outs is not None or rv is not None:
        cond = prefix + _as_condition(rv, cnt) if rv is not None else prefix
        rungs.append((cond, _coils_of(node, cnt)))
        return


def _xml_counts(nets):
    c = _Counters()
    for net in nets:
        for n in net.iter("Single"):
            if _is_contact(n):
                c.contacts += 1
            elif _is_coil(n):
                c.coils += 1
            elif _box_type(n):
                c.boxes += 1
    return c


def render_file(path, only=None):
    """渲染一个 .native；only 是网络序号集合（1 起）。"""
    root = ET.parse(path).getroot()
    nl = None
    for el in root.iter():
        if el.tag == "List2" and el.get("Name") == "NetworkList":
            nl = el
            break
    if nl is None:
        return {"ok": False, "error": "没有 NetworkList（ST/CFC 等非 LD 对象）", "text": "", "networks": 0}
    nets = list(nl)
    sel = [(i, n) for i, n in enumerate(nets, 1) if not only or i in only]
    rendered = _Counters()
    lines = [
        "# 文字梯形图: %s" % path,
        "符号: [x] 常开   [/x] 常闭   [↑x] 上升沿   ( S x ) 置位   ( R x ) 复位   [(条件1) OR (条件2)] 并联",
        "",
    ]
    dangling = 0
    for i, net in sel:
        head = "网络 %d" % i
        marks = []
        if _txt(net, "Title"):
            marks.append(_txt(net, "Title"))
        if _txt(net, "Comment"):
            marks.append("注释: " + _txt(net, "Comment"))
        if _ctext(_child(net, "OutCommented")) == "True":
            marks.append("[已注释]")
        if marks:
            head += "  " + "  ".join(marks)
        lines.append(head)
        rungs = []
        items = _child(net, "NetworkItems")
        for it in list(items) if items is not None else []:
            _collect(it, [], rungs, rendered)
        for cond, cs in rungs:
            chain = "--".join(cond) if cond else "TRUE"
            if not cs:
                dangling += 1
                lines.append("  |--%s" % chain)
                continue
            for op, fl in cs:
                tag = {"2": "S ", "3": "R "}.get(fl, "")
                lines.append("  |--%s--( %s%s )" % (chain, tag, op))
        lines.append("")
    expect = _xml_counts([n for _, n in sel])
    xml_ids = []
    for _, net in sel:
        for n in net.iter("Single"):
            if _is_contact(n):
                xml_ids.append(_txt(n, "Id"))
    missing = [x for x in xml_ids if x not in rendered.ids]
    ok = (rendered.contacts == expect.contacts and rendered.coils == expect.coils
          and rendered.boxes == expect.boxes)
    lines.append("自检: 触点 %d/%d  线圈 %d/%d  盒子 %d/%d  悬空条件 %d" % (
        rendered.contacts, expect.contacts,
        rendered.coils, expect.coils,
        rendered.boxes, expect.boxes, dangling))
    lines.append("结果: " + ("OK" if ok else "MISMATCH"))
    if missing:
        lines.append("未渲染触点 id: " + ", ".join(missing[:20]))
    return {
        "ok": ok,
        "text": "\n".join(lines),
        "networks": len(sel),
        "contacts": [rendered.contacts, expect.contacts],
        "coils": [rendered.coils, expect.coils],
        "boxes": [rendered.boxes, expect.boxes],
        "dangling": dangling,
        "missing_contacts": missing[:20],
    }
