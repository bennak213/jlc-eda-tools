"""Prepare material candidates, reusable circuits and datasheet evidence for a new IC."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

import batch_plan
import common_parts
import references
import reference_pdf
import reference_db
from batch_plan import library

CACHE = library.ROOT / "tmp/new-design-cache"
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


def evidence(pdf, out, args=None):
    if pdf.stat().st_size > references.MAX_PDF:
        raise ValueError("文件超过 48 MiB")
    data = pdf.read_bytes()
    if args is None:
        report, images, pages = reference_pdf.analyze(data, cache=CACHE, full=True)
    else:
        report, images, pages = references.analyze(data, args, full=True)
    for name, blob in images.items():
        with (out / name).open("xb") as stream:
            stream.write(blob)
    if args and args.model and report["candidates"]:
        report["referenceId"] = references.archive(data, pages, report, images, args,
            args.source or str(pdf.resolve()), args.kind, args.board)
    report["source"] = str(pdf.resolve())
    report["circuitCandidates"] = report.pop("candidates")
    return report


def candidates(term, rows, preferences, stock):
    decision = common_parts.pick(preferences,term,stock)
    selected = {}
    if decision["status"]=="preferred":
        part = decision["preferred"]
        selected[part["code"]] = common_parts.bom_row(part)
    norm = common_parts.normalized
    excluded = {p["code"] for p in preferences if p["code"]!=p["preferred"]}
    for row in rows:
        code = row["立创编号"]
        if code in excluded or stock.get(code)=="out":
            continue
        if norm(term) in norm(" ".join(row[k] for k in ["立创编号","型号","封装","规格"])):
            if code in selected and "pins" not in selected[code]:
                selected[code]["pins"] = row["pins"]
            selected.setdefault(code,row)
    return decision,list(selected.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=library.DEFAULT)
    parser.add_argument("--pdf",type=Path,required=True)
    parser.add_argument("--model",help="指定已核实的型号，将候选图写入独立参考库")
    parser.add_argument("--reference-db", type=Path, default=reference_db.DB)
    parser.add_argument("--source",help="原厂 PDF 链接")
    parser.add_argument("--kind",choices=references.KINDS,default="datasheet")
    references.source_options(parser)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--find",nargs="+",default=[])
    parser.add_argument("--book",type=Path,default=common_parts.DEFAULT)
    parser.add_argument("--unavailable",nargs="+",default=[],type=str.upper)
    parser.add_argument("--block",type=Path,action="append",default=[])
    args = parser.parse_args()
    rows = materials(args.db)
    preferences = common_parts.load(args.book)
    stock = dict.fromkeys(args.unavailable,"out")
    parts = {}
    for path in args.block:
        fragment = expand(library.read(path),rows)
        library.require(not any(p["code"] in stock for p in fragment.values()),"模板仍含已知缺货料，请先核对换料方案")
        library.require({r.upper() for r in parts}.isdisjoint(r.upper() for r in fragment),"模板间位号冲突")
        parts.update(fragment)
    args.out.mkdir(parents=True,exist_ok=False)
    report = evidence(args.pdf,args.out,args)
    for term in args.find:
        decision,selected = candidates(term,rows,preferences,stock)
        report.setdefault("preferredParts",{})[term]=decision
        report.setdefault("candidates",{})[term]=selected
    report.update(templates=TEMPLATES,components=parts)
    (args.out/"review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(args.out,report["sections"],len(parts),"components")

if __name__=="__main__":
    main()
