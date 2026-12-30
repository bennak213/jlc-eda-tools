"""Compile an independent design and placement description, or a library pull."""
from collections import Counter
import math
import re
import sys
from pathlib import Path

import design_check as audit
import layout_annotations
from routing_preflight import junctions

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jlc-module-library/scripts"))
import library
sys.path.pop(0)
require = library.require


def point(pair):
    require(len(pair) == 2 and all(type(n) in (int, float) and math.isfinite(n) for n in pair),
            f"坐标无效 {pair}")
    return list(pair)


def style_flags(layout):
    """Format new designs only. Coordinates are in the editor's Y-up frame."""
    edges = {}
    for group in layout["wires"]:
        for x,y,u,v in group:
            if (x,y) != (u,v):
                edges.setdefault((x,y),set()).add((u,v))
                edges.setdefault((u,v),set()).add((x,y))
    for t in layout["terminals"]:
        if t["kind"] != "netflag":
            continue
        x,y = t["x"],t["y"]
        incoming = edges.get((x,y),set())
        if t["type"] == "Power":
            if incoming and all(v==y and u<x for u,v in incoming):
                t["rotation"] = 270
            elif incoming and all(v==y and u>x for u,v in incoming) and t["rotation"] in (90,270):
                t["rotation"] = 90
            # Align at the near end, independent of name length.
            dx,dy,align = {270:(10,0,2),90:(-10,0,8),0:(0,10,6),180:(0,-10,4)}[t["rotation"]]
        else:
            require(not any(u==x and v<y for u,v in incoming),
                    "地符号下方有导线，请移到支路下端 "+t["net"])
            t["rotation"] = 0
            dx,dy,align = 0,-25,5
        t["nameAt"] = [x+dx,y+dy,align]

    # Prefer an open right end after the last tap over a longer, busy trunk.
    fixed = {(p["x"],p["y"]) for c in layout.get("components",[]) for p in c["pins"]}
    fixed.update((t["x"],t["y"]) for t in layout["terminals"])
    obstacles = None
    for i,(name,at) in enumerate(zip(layout["wireNets"],layout["labelAt"])):
        if not name or at:
            continue
        span = layout_annotations.span(name)
        choices = []
        for a,b,c,d in layout["wires"][i]:
            if b==d and abs(c-a)>=span+10:
                right = (max(a,c),b)
                free = right not in fixed and len(edges[right])==1
                choices.append((free,right[0],b,min(a,c)))
        if choices:
            if obstacles is None:
                obstacles = [t.box() for t in layout_annotations.labels({"layout":layout}) if t.fixed]
                obstacles.extend((min(a,c),min(b,d),max(a,c),max(b,d))
                                 for group in layout["wires"] for a,b,c,d in group)
            free,right,y,left = max(choices)
            # A fully occupied segment still gets a visible, flagged candidate.
            pos = layout_annotations.free_position(choices,span,obstacles)
            x,y = pos or [right-span-5 if free else left+5,y]
            layout["labelAt"][i] = [x,y]
            obstacles.append((x,y+1,x+span,y+8))


def layout_warnings(layout):
    """Advisory only. Editor fonts, symbol artwork and label alignment may differ."""
    warnings = [f"导线组 {i} 有四向接点 {pt}，建议拆为同网双 T" for i, pt in junctions(layout)]
    pins = {(p["x"], p["y"]) for c in layout["components"] for p in c["pins"]}
    terminals = {(t["x"], t["y"]) for t in layout["terminals"]}
    for i, (group, net) in enumerate(zip(layout["wires"], layout["wireNets"])):
        ends = Counter((x, y) for a,b,c,d in group for x,y in ((a,b), (c,d)))
        off_grid = [pt for pt in ends if pt[0] % 5 or pt[1] % 5]
        if off_grid:
            warnings.append(f"导线组 {i} 偏离 5 单位网格 {off_grid[0]}")
        for pt, degree in ends.items():
            if degree == 1 and pt not in pins and pt not in terminals:
                if not net or any(p in terminals for p in ends):
                    warnings.append(f"导线组 {i} 可能有多余线头 {pt}")
    items = layout_annotations.labels({"layout":layout})
    warnings.extend(msg for _,msg in layout_annotations.overlaps(items,layout["wires"]))
    return warnings


def expand(plan, drawing):
    """Only expand explicit orthogonal paths and stubs. No guessed pin locations."""
    parts, positions, names, rows = [], {}, {}, []
    display_names = drawing.get("displayNames", {})
    copies = drawing.get("symbolCopies", {})
    require(isinstance(copies,dict) and set(copies)<=set(drawing["parts"]), "符号副本位号不符")
    require(isinstance(display_names, dict) and set(display_names) <= set(drawing["parts"])
            and all(isinstance(v, str) and v.strip() for v in display_names.values()), "显示名称或位号无效")
    for ref, (name, footprint, x, y, rotation, pins) in drawing["parts"].items():
        data = plan["components"][ref]
        if isinstance(pins, list):
            pins = {str(i): xy for i, xy in enumerate(pins, 1)}
        geometry = []
        for num, pos in pins.items():
            key = ref + "." + num
            positions[key] = point(pos)
            names[key] = data["pins"][num]
            geometry.append(dict(number=num, x=pos[0], y=pos[1]))
        parts.append(dict(ref=ref, name=name, footprint=footprint, x=x, y=y, rotation=rotation,
                          lcsc=data["code"], pins=geometry, attributes=drawing.get("attributes", {}).get(ref, [])))
        if ref in display_names:
            parts[-1]["nameExpression"] = display_names[ref]
        if ref in copies:
            copy = copies[ref]
            parts[-1]["symbolCopy"] = copy
            library.validate_symbol_copy(parts[-1])
            for pin in geometry:
                pin["name"] = copy["pins"][pin["number"]][3]
        rows.append({"位号": ref, "型号": name, "立创编号": data["code"],
                     "规格": drawing.get("specs", {}).get(ref, data.get("spec", ""))})

    def xy(value):
        return positions[value] if isinstance(value, str) else point(value)

    wires, labels, offsets, terminals = [], [], [], []
    for pin, delta in drawing.get("leads", {}).items():
        x, y = positions[pin]
        dx, dy = point(delta)
        require(names[pin] and not names[pin].startswith("@") and bool(dx) != bool(dy), f"引出线错误 {pin}")
        wires.append([[x, y, x+dx, y+dy]])
        labels.append(names[pin])
        offsets.append([min(x, x+dx)+10, y] if dx < -20 else None)
    for route in drawing.get("routes", []):
        group = []
        for path in route["paths"]:
            require(len(path) >= 2, "路径缺少端点")
            points = [xy(item) for item in path]
            group.extend(a+b for a, b in zip(points, points[1:]))
        wires.append(group)
        labels.append(route.get("label", ""))
        offsets.append(route.get("at"))
    for kind, net, location, *rotation in drawing.get("terminals", []):
        pos = xy(location)
        terminals.append(dict(kind="netport" if kind in ("IN", "OUT", "BI") else "netflag",
                              type=kind, net=net, x=pos[0], y=pos[1], rotation=rotation[0] if rotation else 0))
        if isinstance(location, str) and not any(pos in (s[:2], s[2:]) for g in wires for s in g):
            wires.append([pos+pos])
            labels.append("")
            offsets.append(None)
    return dict(components=parts, anchor=parts[0]["ref"], drc=[], wires=wires, wireNets=labels,
                labelAt=offsets, terminals=terminals, texts=drawing.get("texts", [])), rows


def from_library(module, project, page):
    layout = module["layout"]
    pins = {c["ref"]: {} for c in layout["components"]}
    for key in layout.get("noConnect", []):
        ref, number = key.split(".", 1)
        require(number not in pins[ref], f"重复 NC 引脚 {key}")
        pins[ref][number] = None
    for net, members in layout["nets"].items():
        name = "@" + net if audit.AUTO_NET.fullmatch(net) else net
        for key in members:
            ref, number = key.split(".", 1)
            require(number not in pins[ref], f"引脚重复 {key}")
            pins[ref][number] = name
    origin = f"{module['model']} / {module['variant']} v{module['version']}"
    if module.get("sha256"):
        origin += " " + module["sha256"]
    parts = {}
    for b in module["bom"]:
        ref = b["位号"]
        parts[ref] = dict(code=b["立创编号"], pins=pins[ref], basis=b["型号"]+" "+b.get("规格", ""),
                          dnp=b.get("装配", "fit").upper() == "DNP")
    plan = dict(project=project, page=page, sources=[origin], unresolved=[], components=parts,
                decisions=[module.get("notes") or "复用已验收布局", "位号映射 " + str(module["refMap"])])
    return plan, layout, module["bom"]


def prepare(source, drawing=None, project=None, page=None):
    if "layout" in source:
        require(drawing is None, "库计划自带布局")
        plan, layout, rows = from_library(source, project, page)
    else:
        plan = dict(source)
        if project:
            plan["project"] = project
        if page:
            plan["page"] = page
        audit.validate(plan)
        require(drawing is not None, "新设计需要 --layout")
        layout, rows = expand(plan, drawing)
    audit.validate(plan)
    data = plan["components"]
    require(set(data) == {p["ref"] for p in layout["components"]}, "计划与布局位号不一致")
    require(len({r.upper() for r in data}) == len(data), "位号大小写冲突")
    nets, nc = {}, set()
    for ref, p in data.items():
        require(re.fullmatch(r"[A-Za-z]+\d+", ref) and re.fullmatch(r"C\d+", p["code"]), f"位号或料号无效 {ref}")
        for num, net in p["pins"].items():
            key = ref+"."+num
            if net is None:
                nc.add(key)
            else:
                nets.setdefault(net, []).append(key)
    layout = dict(layout, nets=nets)
    wires = layout["wires"]
    labels = layout.setdefault("wireNets", [""]*len(wires))
    offsets = layout.setdefault("labelAt", [None]*len(wires))
    require(len(wires) == len(labels) == len(offsets), "导线和标签数量不符")
    for name, at in zip(labels, offsets):
        if at is not None:
            require(name and point(at), "标签位置缺少网名")
    for t in layout["terminals"]:
        kinds = {"netport": ("IN","OUT","BI"), "netflag": ("Power","Ground","AnalogGround","ProtectGround")}
        require(t["type"] in kinds[t["kind"]], "未知端口或电源符号")
        if t.get("nameAt") is not None:
            pos = t["nameAt"]
            require(isinstance(pos,list) and len(pos)==3 and point(pos[:2])
                    and type(pos[2]) is int and 1<=pos[2]<=9, "电源标注位置或对齐方式无效")
    named = {t["net"] for t in layout["terminals"]} | set(filter(None, labels))
    require(named == {n for n in nets if not n.startswith("@")}, "导线或端口与预期网名不一致")
    anchors = set()
    for p in layout["components"]:
        ref = p["ref"]
        expected = data[ref]["pins"]
        require(len(p["pins"]) == len(expected) and {str(s["number"]) for s in p["pins"]} == set(expected),
                f"引脚集合不符 {ref}")
        require(p["lcsc"] == data[ref]["code"] and p["name"].strip(), f"料号或型号不符 {ref}")
        for obj in p["pins"] + p.get("attributes", []):
            point([obj["x"], obj["y"]])
        require("subParts" not in p or p["subParts"], f"子部件为空 {ref}")
        for sub in p.get("subParts", [{}]):
            require(sub.get("rotation",0) in (0,90,180,270), "子部件旋转角度不支持")
            require(not sub.get("mirror", p.get("mirror", False)), "镜像布局需单独核对 "+ref)
            at = tuple(point([p["x"]+sub.get("dx",0), p["y"]+sub.get("dy",0)]))
            require(at not in anchors, f"器件锚点重合 {ref}")
            anchors.add(at)
    for obj in layout["components"] + layout["terminals"] + layout["texts"]:
        point([obj["x"], obj["y"]])
        require(obj.get("rotation", 0) in (0,90,180,270), "旋转角度不支持")
    for group in wires:
        for x,y,u,v in group:
            point([x,y])
            point([u,v])
    if drawing is not None:
        style_flags(layout)
    library.validate_layout(layout, rows, nc)
    # The editor splits a wire if another endpoint lands in its interior.
    # Reject such implicit T junctions; a plain crossing has no endpoint.
    points = {(pin["x"], pin["y"]) for p in layout["components"] for pin in p["pins"]}
    ends = {(x,y):i for i,g in enumerate(wires) for a,b,c,d in g for x,y in ((a,b),(c,d))}
    require(set(ends[p] for p in points if p in ends) == set(range(len(wires))), "有导线组未连接任何引脚")
    for i, group in enumerate(wires):
        for a,b,c,d in group:
            for x,y in points | ends.keys():
                if ((a == x == c and min(b,d) < y < max(b,d)) or
                        (b == y == d and min(a,c) < x < max(a,c))):
                    require(ends.get((x,y)) == i, f"导线中部与其他引脚或线端相接 {(x,y)}")
    return dict(plan=plan, layout=layout, specs={r["位号"]:r.get("规格","") for r in rows})
