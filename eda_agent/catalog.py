"""Local JSON interface for assistants. No EDA project or personal library operations."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from . import ROOT, report
from .categories import CATEGORIES
from .store import Store


def parser():
    ap=argparse.ArgumentParser(description="元件资料库。默认离线，操作结果为 JSON。")
    sub=ap.add_subparsers(dest="action",required=True)
    sub.add_parser("categories",help="显示板块及数量")
    ls=sub.add_parser("list",help="按板块列出元件")
    ls.add_argument("--category",choices=CATEGORIES)
    sub.add_parser("show",help="元件、资料来源与选图").add_argument("id",type=int)
    add=sub.add_parser("add",help="新建元件资料记录，同型号同编号复用原记录")
    add.add_argument("part",help="完整厂商型号")
    for field in ("model","vendor","package","code","note","specs"):
        add.add_argument("--"+field)
    add.add_argument("--category",choices=CATEGORIES)
    move=sub.add_parser("classify",help="只更改指定元件的板块")
    move.add_argument("id",type=int)
    move.add_argument("category",choices=CATEGORIES)
    collect=sub.add_parser("collect",help="联网检索并截取参考图")
    collect.add_argument("id",type=int)
    collect.add_argument("--supplier",action="store_true",help="用已填立创编号查询商城")
    export=sub.add_parser("export",help="导出选图，写入 outputs 下的新文件")
    scope=export.add_mutually_exclusive_group(required=True)
    scope.add_argument("--id",type=int)
    scope.add_argument("--category",choices=CATEGORIES)
    scope.add_argument("--all",action="store_true")
    export.add_argument("--out",required=True,type=Path)
    return ap


def execute(store,args):
    if args.action=="categories":
        rows=store.list()
        return {k:dict(label=v,count=sum(r["category"]==k for r in rows)) for k,v in CATEGORIES.items()}
    if args.action=="show":
        return store.details(args.id)
    if args.action=="add":
        hint=store.lookup(args.part)
        values={k:v for k,v in vars(args).items() if k!="action" and v is not None}
        if hint["part"]!=args.part.strip().upper():
            raise ValueError("请使用完整厂商型号，验收库匹配到 "+hint["part"])
        if args.code and args.code.upper()!=hint.get("code"):
            hint.pop("package",None)
        if args.model and not args.category:
            hint.pop("category",None)
        return store.get(store.create({**hint,**values}))
    if args.action=="classify":
        return store.set_category(args.id,args.category)
    if args.action=="collect":
        return store.collect(args.id,dict(supplier=args.supplier,refresh=True))
    rows=[r for r in store.list() if not args.category or r["category"]==args.category]
    if args.action=="list":
        return rows
    if args.id is not None:
        rows=[store.get(args.id)]
    path=args.out.resolve()
    base=(ROOT/"outputs").resolve()
    if not base.is_relative_to(ROOT) or not path.is_relative_to(base) or path.suffix.lower() not in (".html",".zip"):
        raise ValueError("请指定当前仓库 outputs 下的新 .html 或 .zip 文件")
    content=report.build(store,[r["id"] for r in rows],path.suffix.lower()==".zip")
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open("xb") as file:
        file.write(content)
    return dict(file=str(path),parts=len(rows),bytes=len(content))


if __name__=="__main__":
    args=parser().parse_args()
    try:
        print(json.dumps(execute(Store(),args),ensure_ascii=False))
    except (OSError,ValueError,RuntimeError,sqlite3.Error) as e:
        print(json.dumps(dict(error=str(e)),ensure_ascii=False),file=sys.stderr)
        sys.exit(1)
