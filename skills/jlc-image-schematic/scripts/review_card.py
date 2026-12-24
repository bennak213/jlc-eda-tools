"""Pin a pre-draw review to the design, material choices and target page."""
import hashlib
import json
from pathlib import Path


def arguments(parser):
    parser.add_argument("--reply", help="本人核对后发来的本版完整确认语")
    parser.add_argument("--new-page", metavar="SCHEMATIC", help="在指定原理图下新建同名空白页，确认前不创建")
    parser.add_argument("--unavailable", nargs="+", default=[], type=str.upper, help="本次商城已确认无货的编号")
    parser.add_argument("--replacement", nargs="+", default=[], type=str.upper, help="本次拟换用的备选编号")


def card(job, args):
    plan = job["plan"]
    new = getattr(args,"new_page",None)
    unavailable = sorted(set(getattr(args,"unavailable",[])))
    used = {p["code"].upper() for p in plan["components"].values()}
    changed = set(getattr(args,"replacement",[]))
    if used & set(unavailable):
        raise ValueError("方案仍含缺货料 "+", ".join(sorted(used & set(unavailable))))
    if "C14663" in used:
        changed.add("C14663")
    if changed-used:
        raise ValueError("换用的料号与方案不一致")
    if unavailable and not changed:
        raise ValueError("存在缺货，请先列出待核对的替代料及差异，再用 --replacement 指定方案中的候选")
    bound = dict(job={k:v for k,v in job.items() if k!="baseline"},project=args.project,
                 page=None if new else args.page,createIn=new,shared=sorted(args.share),
                 unavailable=unavailable,replacements=sorted(changed))
    encoded = json.dumps(bound,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))
    version = hashlib.sha256(encoded.encode()).hexdigest()[:10].upper()
    ready = bool(args.project and (new or args.page) and not plan.get("unresolved"))
    choice = "确认换用 "+"、".join(sorted(changed))+" 并绘制" if changed else "确认绘制"
    action = choice+" "+version if ready else None
    target = f"在 {new} 下新建" if new else "现有图页"
    lines = [f"# 方案核对 {version}", "", f"**{plan['project']}**　{target}　**{plan['page']}**",
             "","跨页共用网络　"+("、".join(sorted(args.share)) or "无"),"",
             "## 主要参数及可选功能","", *["- "+str(x) for x in plan["decisions"]],
             "","## 参考依据","", *["- "+str(x) for x in plan["sources"]], "", "## 物料", ""]
    if unavailable:
        lines.append("已查明缺货　"+"、".join(unavailable))
    if changed:
        lines.extend(["拟换用　"+"、".join(sorted(changed))+"。须核对兼容性和库存。",""])
    lines.extend(["| 位号 | 立创编号 | 规格 | 装配 |","|---|---|---|---|"])
    for ref,p in plan["components"].items():
        spec = str(job.get("specs",{}).get(ref) or p.get("spec") or "见器件资料").replace("|","／")
        lines.append(f"| {ref} | {p['code']} | {spec} | {'不装' if p.get('dnp') else '装配'} |")
    lines.extend(["", "## 本人核对", "",
                  ("可选择 **"+action+"**、修改参数、更换参考图或暂不绘制。") if action else
                  "待补齐目标工程、图页或未决事项后再确认。", "绘制完成后的版本需另行验收入库。"])
    return dict(version=version,action=action,markdown="\n".join(lines)+"\n")


def save(folder, job, args):
    data = card(job,args)
    (Path(folder)/"方案核对.md").write_text(data.pop("markdown"),encoding="utf8")
    return data


def verify(job, args):
    result = card(job,args)
    if not result["action"] or getattr(args,"reply",None)!=result["action"]:
        raise ValueError("未收到本人对当前方案的确认，或方案、目标、用料已变。请重新展示方案卡并等待本人核对。")
    return result["version"]
