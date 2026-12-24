"""Read only explicitly listed personal preferences from the saved Excel workbook."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import re
import sys
import unicodedata

from part_book import BOOK, read_book

DEFAULT = BOOK
STOCK = ("unknown", "in", "out")


def normalized(text):
    s = unicodedata.normalize("NFKC", text).replace("μ","u").replace("µ","u")
    return re.sub(r"\s+", "", s).lower()


def capacitance(value):
    v = normalized(value)
    if v in ("104","104k"):
        return Decimal(100)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([pnu])f", v)
    if m:
        return Decimal(m[1]) * {"p":Decimal(".001"),"n":1,"u":1000}[m[2]]


def constraints(text):
    """Extract only explicit MLCC constraints. Never infer a rail voltage from a net name."""
    text = unicodedata.normalize("NFKC", text).lower().replace("µ","u").replace("μ","u")
    def first(pattern):
        m = re.search(pattern, text)
        return m[1] if m else ""
    return dict(value=first(r"(?<![\d.])(\d+(?:\.\d+)?\s*[pnu]f)(?![a-z])")
                or first(r"(?<!\w)(104k?)(?!\w)"),
                voltage=first(r"(?<![\d.])(\d+(?:\.\d+)?)\s*v(?![a-z])"),
                tolerance=first(r"(?<![\d.])(\d+(?:\.\d+)?)\s*%"),
                dielectric=first(r"(x[5-9][a-z]|y5v|c0g|np0)"),
                package=first(r"(?<![a-z0-9])c?(01005|0201|0402|0603|0805|1206|1210|1812|2220)(?!\d)"))


def compatible(part, query):
    requested = constraints(query)
    value = capacitance(requested["value"])
    nominal = capacitance(part["value"])
    if nominal is None:
        return part["category"] in ("电阻","电感") and normalized(query)==normalized(part["value"]) and part["value"]!="见参数"
    if part["category"]!="贴片陶瓷电容" or re.search(r"电解|钽|安规|穿心|薄膜|压敏|有极性|Y[12]类", query):
        return False
    if re.search(r"(?i)\bC[1-9][0-9]{3,}\b", query):
        return False
    if value != nominal:
        return False
    spec = constraints(part["spec"])
    if requested["package"] and requested["package"] != normalized(part["package"]).removeprefix("c"):
        return False
    if requested["dielectric"] and requested["dielectric"] != spec["dielectric"]:
        return False
    if requested["voltage"] and (not spec["voltage"] or Decimal(spec["voltage"]) < Decimal(requested["voltage"])):
        return False
    if requested["tolerance"] and (not spec["tolerance"] or Decimal(spec["tolerance"]) > Decimal(requested["tolerance"])):
        return False
    return True


def load(path=None):
    path = Path(path or DEFAULT)
    if not path.exists():
        return []
    ids, data = read_book(path)
    counts = Counter(ids.values())
    selected = []
    def part(row,parent):
        code,category,maker,model,pkg,value,spec,policy,source = row
        return dict(code=code,preferred=parent,category=category,maker=maker,model=model,
                    package=pkg,value=value,spec=spec,source=source)
    for code,count in counts.items():
        if count!=1 or code not in data or data[code][7]!="首选" or code=="C14663":
            continue
        base=part(data[code],code)
        selected.append(base)
        if code=="C1591" and "C14663" in data and data["C14663"][7]=="仅备选":
            alternative=part(data["C14663"],code)
            if compatible(alternative,base["spec"]+" "+base["package"]):
                selected.append(alternative)
    return selected


def bom_row(part):
    return {"立创编号":part["code"],"型号":part["model"],"厂商":part["maker"],
            "规格":part["spec"],"封装":part["package"],"分类":part["category"],
            "source":"常用器件库","资料":part["source"]}


def pick(parts, query, stock=None):
    if not normalized(query):
        return dict(status="no-match",candidates=[])
    stock = stock or {}
    if not isinstance(stock,dict) or any(v not in STOCK for v in stock.values()):
        raise ValueError("库存状态应为 in、out 或 unknown")
    bases = [p for p in parts if p["preferred"]==p["code"] and
             (compatible(p,query) or normalized(query) in (normalized(p["code"]), normalized(p["model"])))]
    if any(p["code"]=="C1591" for p in bases):
        bases = [p for p in bases if p["code"]=="C1591"]
    if len(bases)!=1:
        return dict(status="ambiguous" if bases else "no-match",candidates=[p["code"] for p in bases])
    p=bases[0]
    state=stock.get(p["code"],"unknown")
    report=dict(status="out" if state=="out" else "preferred", preferred=p, stock=state,
                check="核对额定余量、封装、引脚及用途，须本人核对方案卡")
    if state=="out":
        report["alternatives"]=[dict(q,stock=stock.get(q["code"],"unknown")) for q in parts
            if q["preferred"]==p["code"] and q["code"]!=p["code"] and stock.get(q["code"])!="out"
            and compatible(q,query if compatible(p,query) else p["value"])]
        report["check"]="首选料缺货，复核候选兼容性和库存，须本人明确同意换用"
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--book",type=Path,default=DEFAULT)
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("list")
    find=sub.add_parser("pick")
    find.add_argument("query")
    find.add_argument("--unavailable",nargs="+",default=[])
    args=parser.parse_args()
    parts=load(args.book)
    result=pick(parts,args.query,{k.upper():"out" for k in args.unavailable}) if args.command=="pick" else parts
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError) as exc:
        sys.exit(str(exc))
