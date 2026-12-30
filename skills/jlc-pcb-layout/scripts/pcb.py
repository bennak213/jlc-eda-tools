"""PCB intake, local candidate planning, review lock, and independent readback."""
import argparse
import hashlib
import html
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from pcb_geometry import audit, copper, require
from pcb_planner import SENSITIVE, plan


def distinct(items):
    obj = {}
    for k,v in items:
        require(k not in obj,f"重复字段 {k}")
        obj[k] = v
    return obj


def read(path):
    return json.loads(Path(path).read_text("utf-8-sig"),object_pairs_hook=distinct)


def save(path,obj):
    with path.open("x",encoding="utf8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)


def digest(obj):
    data = json.dumps(obj,allow_nan=False,ensure_ascii=True,sort_keys=True,separators=(",",":"))
    return hashlib.sha256(data.encode()).hexdigest()


def intake(netlist):
    parts = {}
    by_net = defaultdict(list)
    nc = []
    skipped = set()
    for ref,p in netlist["components"].items():
        if p.get("pcb")=="no":
            skipped.update(f"{ref}.{pin}" for pin in p.get("pins",{}))
            continue
        require(p.get("footprint") and p["pins"],f"{ref} 缺少封装或引脚")
        parts[ref] = {key:p.get(key) for key in ("footprint","code","mpn","bom")}
        for pin,net in p["pins"].items():
            pad = f"{ref}.{pin}"
            require(isinstance(pin,str) and pin and (net is None or isinstance(net,str)),
                    f"{pad} 脚号或网络无效")
            if net:
                by_net[net].append(pad)
            else:
                nc.append(pad)
    require(parts,"缺少转 PCB 器件")
    if "noConnect" in netlist:
        require(sorted(p for p in netlist["noConnect"] if p not in skipped)==sorted(nc),
                "原理图 noConnect 与逐脚空网不一致")
    return dict(source={k:netlist.get(k) for k in ("project","schematic","page","pageUuid")},
                parts=parts,nets={k:sorted(v) for k,v in sorted(by_net.items())},
                noConnect=sorted(nc),singlePads=sorted(k for k,v in by_net.items() if len(v)==1),
                sensitive=sorted(k for k in by_net if SENSITIVE.search(k)),
                unclassified=sorted(k for k,v in by_net.items() if len(v)>1 and not SENSITIVE.search(k)))


def net_diff(source,board):
    expected = intake(source)
    names = {key:n for n,pins in expected["nets"].items() for key in pins}
    names.update(dict.fromkeys(expected["noConnect"],""))
    actual = {o.label:o.net for o in copper(board) if o.kind=="pad"}
    errors = []
    for ref in sorted(set(board["parts"]) | set(expected["parts"])):
        want,got = expected["parts"].get(ref,{}),board["parts"].get(ref,{})
        if want.get("footprint")!=got.get("footprint"):
            errors.append(["FOOTPRINT",ref,want.get("footprint"),got.get("footprint")])
        if want.get("code") and want["code"]!=got.get("code"):
            errors.append(["PART",ref,want["code"],got.get("code")])
        if want.get("bom") in ("yes","no") and want["bom"]!=got.get("bom"):
            errors.append(["BOM",ref,want["bom"],got.get("bom")])
    for pin in sorted(set(names) | set(actual)):
        if names.get(pin)!=actual.get(pin):
            errors.append(["PIN",pin,names.get(pin),actual.get(pin)])
    return errors


def line_key(row):
    net,layer,w,x,y,u,v = row
    return net,layer,w,*sorted(((x,y),(u,v)))


def compare(expected,actual):
    changes = []
    for key in ("native","project","pcb","build","unit","layers","box","keepouts","rules","nativeRules"):
        if expected.get(key)!=actual.get(key):
            changes.append(key)
    if Counter(line_key(["",11,0,*t]) for t in expected.get("outline",[])) != Counter(
            line_key(["",11,0,*t]) for t in actual.get("outline",[])):
        changes.append("outline")
    for ref in sorted(set(expected["parts"])|set(actual["parts"])):
        def fields(board):
            p = board["parts"].get(ref)
            if not p:
                return None
            return {**p,"pads":sorted(p["pads"])}
        if fields(expected)!=fields(actual):
            changes.append(ref)
    for key,fn in (("tracks",line_key),("vias",tuple)):
        a,b = (Counter(fn(x) for x in board[key]) for board in (expected,actual))
        if a!=b:
            changes.append({key:dict(missing=list((a-b).elements()),extra=list((b-a).elements()))})
    return changes


def native_issues(board):
    issues = []
    if board.get("native"):
        if type(board.get("ratlines")) is not int or board["ratlines"]!=0:
            issues.append("原生飞线未清零或证据缺失")
        if board.get("drcPassed") is not True:
            issues.append("原生严格 DRC 未通过或证据缺失")
    return issues


def svg(board):
    x,y,right,top = board["box"]
    width,height = right-x,top-y
    size = max(width,height)/82
    esc = html.escape
    elements = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-10} {-top-10} {width+20} {height+20}" width="1240" height="{1240*(height+20)/(width+20):.1f}">',
                f'<rect x="{x-10}" y="{-top-10}" width="{width+20}" height="{height+20}" fill="white"/>']

    def box(b,fill,stroke):
        l,d,r,u = b
        elements.append(f'<rect x="{l}" y="{-u}" width="{r-l}" height="{u-d}" fill="{fill}" stroke="{stroke}"/>')

    box(board["box"],"#f5faf7","#103f38")
    for z in board["keepouts"]:
        box(z,"#ffe6c3","#d67716")
    for ref,p in board["parts"].items():
        box(p["body"],"none","#2c504b" if p["locked"] else "#709c94")
    for o in sorted(copper(board),key=lambda t: t.kind!="line"):
        color = {1:"#ba3934",2:"#2659ba",3:"#643d84"}[o.layer]
        elements.append(f'<g><title>{esc(o.label)} {esc(o.net)} L{o.layer}</title>')
        if o.rectangle:
            box(o.bounds,color,color)
        else:
            elements.append(f'<line x1="{o.a[0]}" y1="{-o.a[1]}" x2="{o.b[0]}" y2="{-o.b[1]}" stroke="{color}" stroke-width="{o.radius*2}" stroke-linecap="round"/>')
        elements.append('</g>')
    for net,u,v,d,h in board["vias"]:
        elements.append(f'<circle cx="{u}" cy="{-v}" r="{h/2}" fill="white"/>')
    for ref,p in board["parts"].items():
        b = p["body"]
        elements.append(f'<text x="{(b[0]+b[2])/2}" y="{-b[3]-2}" text-anchor="middle" font-family="Arial" font-size="{size}" fill="#123932">{esc(ref)}</text>')
    return "".join(elements)+"</svg>"


def prepare(source,sch=None):
    before = audit(source)
    if sch is not None:
        errors = net_diff(sch,source)
        require(not errors, f"图板不一致 {errors[:8]}")
    result,report = plan(source)
    edited = [k for k in result["parts"] if result["parts"][k]!=source["parts"][k]]
    new_tracks = result["tracks"][len(source["tracks"]):]
    new_vias = result["vias"][len(source["vias"]):]
    payload = dict(version=1,source=source,expected=result,netlist=sch,
                   before=before,report=report,moved=edited)
    key = digest(payload)[:12].upper()
    ready = (sch is not None and not report["failed"] and not report["opens"]
             and bool(new_tracks or new_vias or edited) and source.get("native") is True
             and all(source.get(k) for k in ("project","pcb","build","nativeRules","outline")))
    if ready:
        from pcb_native import check_outline
        check_outline(source,source["box"])
        require(type(source["ratlines"]) is int and source["ratlines"]>=0,"缺少飞线基线")
        require(type(source.get("drcPassed")) is bool,"缺少原生 DRC 基线")
    action = "确认PCB "+key if ready else None
    title = f"# PCB 方案 {key}"
    summary = [title,"",f"工程 {source.get('project','离线')}　PCB {source.get('pcb','离线')}",
               "",f"器件 {report['parts']} 个，焊盘 {report['pads']} 个。新增 {len(new_tracks)} 段线，{len(new_vias)} 个过孔。",
               f"未连网络 {len(before['opens'])} → {len(report['opens'])}。总线长 {report['lengthMil']} mil。",
               "","[原布局](before.svg)　[候选布局](preview.svg)　[候选和基线](plan.json)",
               "","红色为顶层，蓝色为底层，紫色为过孔，橙色为禁布区。","",
               "## 变更",""]
    for ref in edited:
        a,b = source["parts"][ref],result["parts"][ref]
        summary.append(f"- {ref} 从 ({a['x']}, {a['y']}) 平移至 ({b['x']}, {b['y']}) mil")
    for net in sorted({t[0] for t in new_tracks+new_vias}):
        summary.append(f"- {net} 新增 {sum(t[0]==net for t in new_tracks)} 段线及 {sum(v[0]==net for v in new_vias)} 个过孔")
    if source.get("native"):
        summary.extend(["",f"采集时飞线 {source['ratlines']} 条，原生严格 DRC "
                        +("通过" if source.get("drcPassed") is True else "未通过或未查")+
                        "。候选方案须在编辑器中重新检查。"])
    supplied = source["plan"].get("manualTracks",[])+source["plan"].get("manualVias",[])
    singles = intake(sch)["singlePads"] if sch is not None else None
    deferred = [f"{n}（{reason}）" for n,reason in report["manual"].items()]
    summary += ["", "## 复核", "", "按指定路径处理的网络 "+("、".join(sorted({t[0] for t in supplied})) or "无"),
                "", "暂缓自动处理的网络 "+("、".join(deferred) or "无"),
                "", "单焊盘网络 "+(("、".join(singles) or "无") if singles is not None else "未提供原理图网表"),
                "","未能布通 "+("、".join(report["failed"]) or "无"),
                "","仍有断点 "+("、".join(report["opens"]) or "无"),
                "", "规则（mil） "+"，".join(f"{k} = {v}" for k,v in source["rules"].items()),
                "","本地仅检查双层矩形板模型，不验证回流、温升、阻抗、丝印或板厂工艺。"]
    summary += ["",f"请本人回复 **{action}** 后写入对应 PCB。" if action else
                "仅供离线预览或继续补充。未签发写入确认语。"]
    return payload,action,"\n".join(summary)+"\n"


def verify_review(payload,reply):
    rebuilt,action,_ = prepare(payload["source"],payload["netlist"])
    require(action and reply==action and digest(rebuilt)==digest(payload),
            "未确认当前版本，或计划、规则、目标与生成时不一致")
    return dict(payload=rebuilt,action=action,reply=reply)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode",required=True)
    for name in ("intake","plan","audit","verify","capture","apply"):
        p = sub.add_parser(name)
        p.add_argument("input",type=Path)
        p.add_argument("--out",type=Path,required=True)
        if name in ("plan","audit"):
            p.add_argument("--netlist",type=Path)
        if name=="verify":
            p.add_argument("--actual",type=Path,required=True)
        if name in ("capture","apply"):
            p.add_argument("--session",required=True)
        if name=="apply":
            p.add_argument("--reply",required=True)
    args = parser.parse_args()
    src = read(args.input)
    out = args.out
    require(not out.exists(),"输出目录已存在，请使用新目录")
    if args.mode=="intake":
        obj = intake(src)
        out.mkdir(parents=True)
        save(out/"inventory.json",obj)
        print(json.dumps({k:len(obj[k]) for k in ("parts","nets","singlePads","sensitive","noConnect")}))
        return 0
    if args.mode in ("capture","apply"):
        from pcb_native import execute
        return execute(args,src,verify_review,save,compare,net_diff,native_issues)
    sch = read(args.netlist) if getattr(args,"netlist",None) else None
    if args.mode=="plan":
        payload,action,card = prepare(src,sch)
        out.mkdir(parents=True)
        save(out/"plan.json",payload)
        (out/"before.svg").write_text(svg(src),"utf8")
        (out/"preview.svg").write_text(svg(payload["expected"]),"utf8")
        (out/"方案核对.md").write_text(card,"utf8")
        rep = payload["report"]
        print(json.dumps(dict(out=str(out),moved=payload["moved"],action=action,
                              manual=rep["manual"],failed=rep["failed"],opens=len(rep["opens"]),
                              lengthMil=rep["lengthMil"],vias=rep["vias"]),ensure_ascii=False))
        return 2 if rep["failed"] else 0
    if args.mode=="verify":
        board = read(args.actual)
        sch = src["netlist"]
        diff = compare(src["expected"],board)
    else:
        board,diff = src,[]
    rep = audit(board)
    rep.update(changes=diff,nativeIssues=native_issues(board),
               netDiff=net_diff(sch,board) if sch is not None else None)
    out.mkdir(parents=True)
    save(out/"check.json",rep)
    checks = ("errors","opens","changes","netDiff","nativeIssues")
    print(json.dumps({k:len(rep[k]) if rep[k] is not None else None for k in checks}))
    return 2 if any(rep[k] for k in checks) else 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,KeyError,IndexError,TypeError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
