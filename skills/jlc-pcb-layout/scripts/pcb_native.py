"""The only bridge to LCEDA. No writes on capture or failed local review."""
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from pcb_geometry import audit, require, rect, validate

HERE = Path(__file__).resolve().parent


def check_outline(data, box):
    l,b,r,t = rect(box)
    corners = [(l,b),(l,t),(r,t),(r,b),(l,b)]
    sides = {frozenset((a,c)) for a,c in zip(corners,corners[1:])}
    rows = data["outline"]
    got = {frozenset(((x,y),(u,v))) for x,y,u,v in rows}
    require(len(rows)==4 and got==sides,"板框必须与预期矩形的四条边完全一致")


def run(session,mode,source,review=None):
    sys.path.insert(0,str(HERE.parents[1]/"jlc-image-schematic"/"scripts"))
    import batch
    import eda_tools
    exe,edition,version = batch.checked_client(SimpleNamespace(cli="lceda-pro",session=session),True)
    build = edition+"-"+version
    if mode=="apply":
        require(source["build"]==build,"客户端已变化，请重新采集")
    target = dict(project=source["project"],pcb=source["pcb"])
    require(all(isinstance(v,str) and v.strip() for v in target.values()),"缺少工程或 PCB UUID")
    variables = dict(op=mode,target=target,review=review)
    code = "const {op,target,review}=JSON.parse("+json.dumps(json.dumps(variables,allow_nan=False))+");\n"
    code += (HERE/"editor.js").read_text("utf8")
    scratch = Path.cwd()/"tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as folder:
        script = Path(folder)/"pcb.js"
        script.write_text(code,"utf8")
        data = eda_tools.query(exe,"invoke","--session",session,"--code-file",script.as_posix(),
                               "--timeout","180000",timeout=200)
    for k in ("box","rules","plan","keepouts"):
        data[k] = source[k]
    data["build"] = build
    return data


def execute(args,src,verify_review,save,compare,net_diff,native_issues):
    out = args.out
    if args.mode=="capture":
        result = run(args.session,"capture",src)
        out.mkdir(parents=True)
        save(out/"board.json",result)
        check_outline(result,src["box"])
        validate(result)
        print(f"只读采集 {len(result['parts'])} 个器件，飞线 {result['ratlines']} 条，严格 DRC 通过 {result['drcPassed']}")
        return 0
    review = verify_review(src,args.reply)
    payload = review["payload"]
    before = payload["source"]
    check_outline(before,before["box"])
    out.mkdir(parents=True)
    save(out/"before.json",before)
    try:
        result = run(args.session,"apply",before,review)
        save(out/"board.json",result)
        report = audit(result)
        report["netDiff"] = net_diff(payload["netlist"],result)
        report["changes"] = compare(payload["expected"],result)
        report["nativeIssues"] = native_issues(result)
        save(out/"check.json",report)
        require(not any(report[k] for k in ("errors","opens","changes","netDiff","nativeIssues")),"保存后比对失败")
    except (Exception,KeyboardInterrupt):
        print("写入状态待查。保留现场，只读回查后再决定，不得自动重发。",file=sys.stderr)
        raise
    print("已保存，原生 DRC、飞线、网表和几何回读通过。重开后请再执行 capture 与 verify。")
    return 0
