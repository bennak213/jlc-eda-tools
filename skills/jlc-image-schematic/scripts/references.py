"""Retrieve schematic references. No EDA writes, module approvals or online calls by default."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import time

import reference_db as db
import reference_pdf as pdf
from reference_sources import KINDS, MAX_PDF, Link, model_key, queries, search

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jlc-module-library/scripts"))
import library
sys.path.pop(0)


def inventory(root, model, part="", approved_out=None):
    """The approved and trace databases are read-only and optional."""
    names = list(dict.fromkeys(model_key(m) for m in (model,part) if m))
    modules, traces, prefs = [], [], {}
    path = root / "modules.sqlite3"
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            rows = library.lookup(conn, names, approved_out)
            prefs = rows["preferences"]
            modules = rows["matches"] if approved_out else [
                {k:r[k] for k in ("model","variant","version","scenario","warnings")} for r in rows["matches"]]
    path = root / "traces.sqlite3"
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            traces = [dict(r) for r in conn.execute("SELECT id,model,title FROM traces ORDER BY id")
                      if r['model'].upper() in names or r["title"].upper() in names]
    return dict(approved=modules, traces=traces, preferences=prefs)


def source_options(parser):
    for name in ("vendor","part","package","board","revision","conditions","notes"):
        parser.add_argument("--"+name,default="")
    parser.add_argument("--top",type=int,choices=(1,2,3),default=3)
    parser.add_argument("--ocr",choices=("auto","off","windows","tesseract"),default="auto")
    parser.add_argument("--ocr-limit",type=int,default=40)
    parser.add_argument("--lang",default="eng",help="Tesseract 语言包，如 chi_sim+eng")
    parser.add_argument("--pages",type=int,nargs="+",help="人工指定 PDF 页码，按整页保留")


def analyze(data, args, full=False):
    if len(data)>MAX_PDF:
        raise ValueError("单份原始 PDF 超过 48 MiB")
    if not 0 <= args.ocr_limit <= 200:
        raise ValueError("--ocr-limit 需在 0 到 200 之间")
    if args.pages and len(args.pages)>args.top:
        raise ValueError("指定页数不能大于 --top")
    return pdf.analyze(data,top=args.top,mode=args.ocr,limit=args.ocr_limit,lang=args.lang,
                       selected=args.pages or (),full=full)


def archive(data, pages, report, images, args, source, kind, board=""):
    if not report["candidates"]:
        raise ValueError("没有候选页，请检查 OCR 或通过 --pages 指定已核对的图页")
    meta = db.metadata(pages, args.model, source=source, vendor=args.vendor, part=args.part,
                       package=args.package, kind=kind, board=board, revision=args.revision,
                       conditions=args.conditions, notes=args.notes)
    return db.save(args.reference_db, data, meta, report, images)


def brief(record, top):
    return {**{k:record[k] for k in ("id","model","part","partMentioned","package","packageMentioned",
                                     "vendor","kind","board","revision","conditions","notes","source")},
            "pages":[p["page"] for p in record["candidates"][:top]],
            "first": record["candidates"][0].get("evidence",[])[:2]}


def decide(local, hits, need, board):
    if local["approved"] and not need:
        return "approved"
    if local["traces"] and not need:
        return "trace"
    if hits and (not board or any(x["board"]==board.upper() for x in hits)):
        return "reference"
    return "search"


def run(args, *, approved_out=None):
    start=time.perf_counter()
    if args.command=="export":
        return {"files":db.export(args.reference_db,args.id,args.out,pdf=args.include_pdf,top=args.top)}
    if args.command=="queries":
        return {"queries":queries(args.model,args.vendor,args.domain)}
    if args.command=="list":
        rows=db.find(args.reference_db,args.model,vendor=args.vendor)
        return {"count":len(rows),"references":[brief(r,args.top) for r in rows]}
    args.model=model_key(args.model)
    if args.out and args.out.exists():
        raise ValueError("输出目录已存在，请使用新目录")
    if args.refresh and not args.online:
        raise ValueError("--refresh 需要 --online")
    if args.url or args.product:
        if not args.online:
            raise ValueError("需要 --online 才会访问厂商页面")
    if args.online and (args.pdf or args.pages or args.source or args.revision):
        raise ValueError("本地 PDF、指定页码、版号和手填来源请使用离线 --pdf")
    if args.source and not args.pdf:
        raise ValueError("--source 需配合 --pdf")
    local=inventory(args.reference_db.parent,args.model,args.part,approved_out)
    def existing():
        return db.find(args.reference_db,args.model,vendor=args.vendor,board=args.board,
                       part=args.part,package=args.package)
    hits=existing()
    stage=decide(local,hits,args.need_reference,args.board)
    sources,errors,ids,notices=[],[],[],[]
    online=False
    if args.pdf:
        if args.pdf.stat().st_size>MAX_PDF:
            raise ValueError("文件超过 48 MiB")
        sources.append((Link(args.kind,args.source or str(args.pdf.resolve()),args.board),
                        args.pdf.read_bytes()))
    elif args.online and (args.refresh or stage=="search" or args.url or args.product):
        direct=[]
        for kind,url in args.url:
            if kind not in KINDS:
                raise ValueError("--url 需指定 datasheet、evm 或 design")
            direct.append(Link(kind,url,args.board if kind=="evm" else ""))
        if args.vendor.upper() in ("TI", "ADI") or args.product or direct:
            online=True
            docs,errors=search(args.model,args.vendor,board=args.board,product=args.product,
                               domain=args.domain,urls=direct)
            # Keep stable links instead of timestamped redirect URLs.
            sources=[(link,blob) for link,final,blob in docs]
        else:
            notices.append({"action":"请按 queries 批量检索厂商手册和评估板，补充 --product 或 --url"})
    for link,blob in sources:
        try:
            report,images,pages=analyze(blob,args)
            ocr=report["ocr"]
            if ocr.get("error") or ocr["skipped"] or ocr["errors"]:
                notices.append(dict(source=link.url,ocr=ocr))
            rid=archive(blob,pages,report,images,args,link.url,link.kind,link.board)
            ids.append(rid)
        except (ValueError,RuntimeError,OSError,ImportError) as exc:
            errors.append({"source":link.url,"error":str(exc)[:240]})
    if sources:
        hits=existing()
    stage=decide(local,hits,args.need_reference,args.board)
    if ids:
        stage="reference"
    selected=hits
    if ids:
        selected=[r for r in hits if r["id"] in ids]
    # Give each document/board its own entry; older revisions remain available through list/export.
    latest={}
    for record in selected:
        key=tuple(record[k] for k in ("model","vendor","part","package","kind","board","conditions"))
        if not record["board"] and record["kind"] != "datasheet":
            key += (record["source"],)
        latest.setdefault(key,record)
    selected=sorted(latest.values(),key=lambda r:(KINDS.index(r["kind"]),r["board"]))
    result=dict(**local,stage=stage,online=online,reviewRequired=True,ids=ids,errors=errors,
                notices=notices,references=[brief(r,args.top) for r in selected])
    if stage=="search" or errors or notices:
        result["queries"]=queries(args.model,args.vendor,args.domain)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        if stage=="reference":
            for brief_row,r in zip(result["references"],selected):
                files=db.export(args.reference_db, r["id"], args.out/f"ref-{r['id']}",top=args.top)
                brief_row["images"]=[v for k,v in files.items() if k.endswith(".png")]
    result["elapsedMs"]=round((time.perf_counter()-start)*1000,2)
    if args.out:
        (args.out/"references.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    return result


def parser():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference-db",type=Path,default=db.DB)
    sub=ap.add_subparsers(dest="command",required=True)
    find=sub.add_parser("find",help="查三库，可显式导入本地 PDF 或并行查找原厂资料")
    find.add_argument("model")
    source_options(find)
    find.add_argument("--out",type=Path)
    find.add_argument("--need-reference",action="store_true",help="正式版或拓印不满足场景，继续找原厂依据")
    find.add_argument("--online",action="store_true")
    find.add_argument("--refresh",action="store_true",help="强制更新来源，保留历史版本")
    find.add_argument("--product",default="",help="已核实的厂商产品页 HTTPS 地址")
    find.add_argument("--domain",default="",help="用户或代理已核实的额外厂商域名")
    find.add_argument("--url",nargs=2,action="append",default=[],metavar=("KIND","HTTPS_URL"))
    find.add_argument("--pdf",type=Path)
    find.add_argument("--source",help="本地 PDF 的原始来源")
    find.add_argument("--kind",choices=KINDS,default="datasheet")
    ls=sub.add_parser("list")
    ls.add_argument("model",nargs="?",default="")
    ls.add_argument("--vendor",default="")
    ls.add_argument("--top",type=int,choices=(1,2,3),default=3)
    exp=sub.add_parser("export")
    exp.add_argument("id",type=int)
    exp.add_argument("--out",type=Path,required=True)
    exp.add_argument("--include-pdf",action="store_true")
    exp.add_argument("--top",type=int,choices=(1,2,3),default=3)
    q=sub.add_parser("queries")
    q.add_argument("model")
    q.add_argument("--vendor",default="")
    q.add_argument("--domain",default="")
    return ap


def main():
    args=parser().parse_args()
    result=run(args)
    print(json.dumps(result,ensure_ascii=False))
    if result.get("errors") and not result.get("ids"):
        return 1
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, sqlite3.Error, RuntimeError, ImportError) as exc:
        sys.exit("参考检索中止 " + str(exc)[:400])
