"""Compare a pre-drawing design record with one module's saved exports, offline."""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path


AUTO_NET = re.compile(r"\$\d+N\d+")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复字段或位号 {key}")
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def load_plan(path):
    """Expand only explicit duplicate parts and sequential physical pin numbers."""
    return expand_plan(load(path))


def expand_plan(plan):
    if "layout" in plan or not isinstance(plan.get("components"), dict):
        return plan
    components, seen = {}, set()
    for group, part in plan["components"].items():
        if not isinstance(part, dict):
            raise ValueError(f"{group} 器件定义应为对象")
        pins = part.get("pins")
        if isinstance(pins, list):
            pins = {str(i): net for i, net in enumerate(pins, 1)}
        if not isinstance(pins, dict):
            raise ValueError(f"{group} 缺少逐脚连接")
        for raw in group.split(","):
            ref = raw.strip()
            if not ref or ref.upper() in seen:
                raise ValueError(f"重复或空白位号 {group}")
            seen.add(ref.upper())
            components[ref] = dict(part, pins=pins.copy())
    return dict(plan, components=components)


def read_bom(path):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            ref = (row.get("位号") or row.get("ref") or "").strip()
            code = (row.get("立创编号") or row.get("lcsc") or "").strip()
            if not ref or not code or ref in result:
                raise ValueError(f"{path.name} 空白或重复位号、缺少料号 {ref!r}")
            result[ref] = code
    return result


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate(plan):
    for key in ("project", "page"):
        if not nonempty(plan.get(key)):
            raise ValueError(f"缺少 {key}")
    for key in ("sources", "decisions", "unresolved"):
        lines = plan.get(key)
        if not isinstance(lines, list) or not all(map(nonempty, lines)) or (key != "unresolved" and not lines):
            raise ValueError(f"请检查 {key} 列表")
    if plan["unresolved"]:
        raise ValueError("关键项待核实：" + "、".join(plan["unresolved"]))
    if not isinstance(plan.get("components"), dict) or not plan["components"]:
        raise ValueError("计划缺少器件")
    groups = Counter()
    for ref, p in plan["components"].items():
        if not nonempty(ref) or not nonempty(p.get("basis")) or not nonempty(p.get("code")):
            raise ValueError(f"{ref} 缺位号、依据或料号")
        if not isinstance(p.get("dnp", False), bool):
            raise ValueError(f"{ref} 的 dnp 应为布尔值")
        if not isinstance(p.get("pins"), dict) or not p["pins"]:
            raise ValueError(f"{ref} 缺少逐脚连接")
        for pin, net in p["pins"].items():
            if plan.get("placementOnly") is True and nonempty(pin) and net == "":
                continue  # An intentionally unwired symbol, without an NC marker.
            if not nonempty(pin) or (net is not None and (not nonempty(net) or net == "@")):
                raise ValueError(f"{ref}.{pin} 需明确网络或填 null 表示 NC")
            if net and AUTO_NET.fullmatch(net):
                raise ValueError(f"{ref}.{pin} 请用 @ 分组代替编辑器自动网名")
            if net and net.startswith("@"):
                groups[net] += 1
    for name, count in groups.items():
        if count == 1:
            raise ValueError(f"内部网 {name} 只有一个引脚，核实缺失连接或改用外部网名")


def compare(plan, actual, bom, assembly=None):
    errors = []
    expected = plan["components"]
    fitted = {r for r, p in expected.items() if not p.get("dnp")}
    rows = actual["components"]
    for key in ("project", "page"):
        if actual.get(key) != plan[key]:
            errors.append(f"{key} 不匹配，预期 {plan[key]}，导出 {actual.get(key)}")

    def check_set(label, want, got):
        for item in sorted(set(want) - set(got)):
            errors.append(f"{label} 缺少 {item}")
        for item in sorted(set(got) - set(want)):
            errors.append(f"{label} 多出 {item}")

    check_set("网表", expected, rows)
    check_set("选料表", expected, bom)
    if assembly is not None:
        check_set("装配 BOM", fitted, assembly)
    elif fitted != set(expected):
        errors.append("有 DNP，缺少独立装配 BOM")
    private, nc = {}, set()
    for ref, part in expected.items():
        row = rows.get(ref, {})
        codes = []
        if ref in rows:
            codes.append(("网表", row.get("code")))
        if ref in bom:
            codes.append(("选料表", bom[ref]))
        if assembly is not None and ref in assembly:
            codes.append(("装配 BOM", assembly[ref]))
        for name, code in codes:
            if code != part["code"]:
                errors.append(f"{name} {ref} 料号应为 {part['code']}，实际 {code}")
        if "bom" in row and row["bom"] != ("yes" if ref in fitted else "no"):
            errors.append(f"{ref} 装配标记不符")
        if "pcb" in row and row["pcb"] != "yes":
            errors.append(f"{ref} 缺 PCB 占位")
        if ref not in rows:
            continue
        pins = row["pins"]
        check_set(f"{ref} 引脚", part["pins"], pins)
        for pin, net in part["pins"].items():
            loc = f"{ref}.{pin}"
            got = pins.get(pin)
            if net is None:
                nc.add(loc)
                if got not in ("", None):
                    errors.append(f"{loc} 应 NC，实际 {got}")
            elif net.startswith("@"):
                if not nonempty(got) or not AUTO_NET.fullmatch(got):
                    errors.append(f"{loc} 预期自动命名内部网，实际 {got!r}")
                elif private.setdefault(net, got) != got:
                    errors.append(f"{loc} 内部网 {net} 断开")
            elif net != got:
                errors.append(f"{loc} 预期 {net}，实际 {got!r}")
    check_set("NC 标记", nc, actual.get("noConnect", []))
    if len(set(private.values())) != len(private):
        errors.append("不同内部网被短接")
    return errors


def report(plan):
    lines = [f"# {plan['page']} 设计依据", "", f"工程 {plan['project']}", ""]
    for title, key in (("资料", "sources"), ("应用条件与取舍", "decisions")):
        lines.extend([f"## {title}", "", *("- " + line for line in plan[key]), ""])
    lines.extend(["## 连接与选料", "", "| 位号 | 料号 | 装配 | 依据 | 脚号 → 网络 |",
                  "| --- | --- | --- | --- | --- |"])
    for ref, part in plan["components"].items():
        pins = "，".join(f"{pin} → {('未接线' if net=='' else net or 'NC')}" for pin, net in part["pins"].items())
        cells = [ref, part["code"], "DNP" if part.get("dnp") else "装配", part["basis"], pins]
        lines.append("| " + " | ".join(x.replace("|", r"\|").replace("\n", " ") for x in cells) + " |")
    lines.extend(["", "计划与提供的网表、物料清单核对一致。手册解读、图面、DRC 和实物性能需分别核实。", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    for name in ("netlist", "bom", "assembly", "out"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    try:
        plan = load_plan(args.plan)
        validate(plan)
        if not any((args.netlist, args.bom, args.assembly, args.out)):
            print("计划字段完整，尚未比对导出文件")
            return 0
        if not args.netlist or not args.bom:
            parser.error("复核时同时提供 --netlist 和 --bom")
        errors = compare(plan, load(args.netlist), read_bom(args.bom),
                         read_bom(args.assembly) if args.assembly else None)
        if errors:
            print(*errors, sep="\n", file=sys.stderr)
            return 1
        if args.out:
            with args.out.open("x", encoding="utf-8") as stream:
                stream.write(report(plan))
        parts = plan["components"]
        print(f"导出核对通过，{len(parts)} 个器件，{sum(len(p['pins']) for p in parts.values())} 个引脚")
        return 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError, csv.Error) as exc:
        print(f"无法复核 {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
