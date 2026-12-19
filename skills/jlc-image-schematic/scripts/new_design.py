"""Prepare material candidates, reusable circuits and datasheet evidence for a new IC."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

import batch_plan
from batch_plan import library

CACHE = library.ROOT / "tmp/new-design-cache"
SECTIONS = {
    "application": ["典型应用原理图", "典型应用电路", "application schematic", "typical application circuit"],
    "pins": ["引脚定义", "管脚定义", "pin definition", "pin description", "pin configuration"],
    "electrical": ["电气特性", "电气参数", "推荐工作条件", "electrical characteristics", "recommended operating"],
    "settings": ["设置充电电流", "充电电流设置", "设置电池端充电电流", "ichg=", "计算公式", "charge current setting", "selection of inductor"],
    "bom": ["bom", "物料清单", "bill of materials"],
}
# Roles map to numbered pins. Each selection supplies the actual part and its basis.
TEMPLATES = {
    "decoupling": {"cap": ["rail", "return"]},
    "divider": {"upper": ["high", "sense"], "lower": ["sense", "return"]},
    "pull": {"resistor": ["signal", "rail"]},
    "crystal": {"crystal": ["xin", "xout"], "load_in": ["xin", "return"], "load_out": ["xout", "return"]},
}


def cached(path, build):
    if path.exists():
        return library.read(path)
    value = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as stream:
        json.dump(value, stream, ensure_ascii=False)
    os.replace(stream.name, path)
    return value


def materials(db_path):
    with closing(sqlite3.connect(db_path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        revisions = list(db.execute("SELECT sha256 FROM modules ORDER BY sha256"))
        def build():
            rows = []
            for sha, payload in db.execute("SELECT sha256,payload FROM modules ORDER BY model,variant,version"):
                library.require(library.digest(payload) == sha, "模块内容不符")
                module = json.loads(payload)
                parts = {p["ref"]: p for p in module["layout"]["components"]}
                for row in module["bom"]:
                    p = parts[row["位号"]]
                    rows.append(dict(row, source=module["model"], revision=sha,
                                     pins=[str(pin["number"]) for pin in p["pins"]]))
            return rows
        return cached(CACHE / ("parts-v1-"+library.digest(library.encode(revisions))+".json"), build)


def expand(request, rows):
    schema = TEMPLATES[request["template"]]
    library.require(set(schema)==set(request["parts"]), "模板角色不完整")
    library.require(set(request["nets"])=={role for roles in schema.values() for role in roles}, "模板端口不符")
    result = {}
    for role, ports in schema.items():
        item = request["parts"][role]
        ref, code = item["ref"], item["code"]
        order = item["pinOrder"]
        library.require(len(order)==len(ports) and len(set(order))==len(order), "物理脚映射重复或缺失")
        library.require(any(r["立创编号"]==code and sorted(r["pins"])==sorted(order) for r in rows), "料号或引脚集合未匹配")
        library.require(re.fullmatch(r"[A-Za-z]+[0-9]+",ref) and ref.upper() not in {r.upper() for r in result}, "位号冲突")
        library.require(item["basis"].strip() and all(isinstance(n,str) and n.strip() for n in request["nets"].values()), "连接或依据缺失")
        result[ref] = dict(code=code,basis=item["basis"],pins=dict(zip(order,[request["nets"][p] for p in ports])))
    return result


def evidence(pdf, out):
    import pymupdf
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    with pymupdf.open(pdf) as doc:
        pages = cached(CACHE / ("pdf-v1-"+sha+".json"), lambda: [p.get_text() for p in doc])
        hits = {}
        for section, words in SECTIONS.items():
            found = []
            for i, page in enumerate(pages):
                normalized = " ".join(page.lower().split())
                if any(w in normalized for w in words):
                    found.append(i+1)
            hits[section] = found
        for n in sorted(set(hits["application"]+hits["pins"]+hits["bom"])):
            doc[n-1].get_pixmap(matrix=pymupdf.Matrix(1.6,1.6)).save(out/f"page-{n}.png")
    return dict(source=str(pdf.resolve()),sha256=sha,pages=len(pages),sections=hits,
                textAvailable=any(p.strip() for p in pages))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=library.DEFAULT)
    parser.add_argument("--pdf",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--find",nargs="+",default=[])
    parser.add_argument("--block",type=Path,action="append",default=[])
    args = parser.parse_args()
    rows = materials(args.db)
    parts = {}
    for path in args.block:
        fragment = expand(library.read(path),rows)
        library.require({r.upper() for r in parts}.isdisjoint(r.upper() for r in fragment),"模板间位号冲突")
        parts.update(fragment)
    args.out.mkdir(parents=True,exist_ok=False)
    report = evidence(args.pdf,args.out)
    norm = lambda s: s.casefold().replace("μ","u").replace("µ","u").replace(" ","")
    for term in args.find:
        selected = {}
        for row in rows:
            if norm(term) in norm(" ".join(row[k] for k in ["立创编号","型号","封装","规格"])):
                selected.setdefault((row["立创编号"],row["规格"]),row)
        report.setdefault("candidates",{})[term]=list(selected.values())
    report.update(templates=TEMPLATES,components=parts)
    (args.out/"review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(args.out,report["sections"],len(parts),"components")

if __name__=="__main__":
    main()
