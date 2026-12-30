"""Compile, preflight, draw or read back a single independent schematic page."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import batch_plan
import design_check
import eda_tools
import review_card

HERE = Path(__file__).resolve().parent


def program(job):
    # JSON is data, including when the plan is larger than the Windows argv limit.
    data = json.dumps(job, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return ("const input=JSON.parse(" + json.dumps(data) + ");\n" +
            (HERE / "catalog.js").read_text(encoding="utf-8") + "\n" +
            "async function renderDetail(__CLI__){\n" +
            (HERE / "preview.js").read_text(encoding="utf-8") + "\n}\n" +
            (HERE / "batch.js").read_text(encoding="utf-8"))


def symbol_program(job):
    # No document API or drawing code is sent for library-only geometry requests.
    data = json.dumps(job, ensure_ascii=True, allow_nan=False)
    return ((HERE / "catalog.js").read_text(encoding="utf-8") +
            "\nconst job=JSON.parse(" + json.dumps(data) + ");\nreturn await symbolData(job.plan,job.hints);")


def checked_client(args, with_version=False):
    exe = shutil.which(args.cli)
    if not exe:
        raise ValueError("未找到 EDA 客户端")
    # These independent CLI processes only read client state. Always wait for
    # all three, even when an earlier query fails, before invoking any script.
    with ThreadPoolExecutor(max_workers=3) as pool:
        banner = pool.submit(eda_tools.detect, exe)
        doctor = pool.submit(eda_tools.query, exe, "doctor")
        listing = pool.submit(eda_tools.query, exe, "session", "list")
        edition, build = banner.result()
        bridge = doctor.result()
        sessions = listing.result()
    if (edition != "jlceda" or not bridge.get("connected") or not bridge.get("versionMatch")
            or bridge.get("bridgeVersion") != build):
        raise ValueError("请检查嘉立创 EDA 客户端与运行端版本")
    if not any(s["sessionId"] == args.session and s.get("status") == "alive" for s in sessions):
        raise ValueError("目标会话已关闭或不可用，请重新核对活动工程与图页，不自动更换会话")
    return (exe, edition, build) if with_version else exe


def invoke(job, args, *, inspection_client=None):
    if getattr(args,"mode",None) in ("draw", "place", "resume", "create"):
        review_card.verify(job, args)
    exe = inspection_client if inspection_client and getattr(args,"mode",None)=="inspect" else checked_client(args)
    options = dict(project=args.project, page=args.page, mode=args.mode, shared=args.share)
    if getattr(args,"new_page",None):
        options["newPageParent"] = args.new_page
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "batch.js"
        if args.mode == "create" or (args.mode=="inspect" and options.get("newPageParent") and not args.page):
            if not options.get("newPageParent") or options["page"]:
                raise ValueError("新建图页需要已确认的原理图，图页 ID 须留空")
            options.update(projectName=job["plan"]["project"], pageName=job["plan"]["page"])
            if args.mode=="create":
                options.update(refs=list(job["plan"]["components"]), nets=list(job["layout"]["nets"]))
            script = (HERE / "new_page.js").read_text(encoding="utf-8")
        else:
            script = symbol_program(job) if args.mode == "auto" else program(job)
        path.write_text(script, encoding="utf-8")
        try:
            return eda_tools.query(exe, "invoke", "--session", args.session, "--code-file", path.as_posix(),
                                   "--args", json.dumps(options), "--timeout", "240000", timeout=260)
        except Exception:
            if args.mode in ("draw", "place", "resume", "create"):
                print("操作可能部分生效或仍在运行。先核实执行状态并回读图页，禁止自动重试。", file=sys.stderr)
            raise


def inspect_target(args, project_name, page_name, client=None):
    """Read a blank existing page or the parent of a proposed page. No placement data."""
    if not (args.session and args.project and project_name and page_name and bool(args.page)!=bool(args.new_page)):
        raise ValueError("只读核对需要会话、工程 ID、工程名、图页名，并指定现有图页 ID 或新页所属原理图")
    opts = SimpleNamespace(mode="inspect",session=args.session,project=args.project,page=args.page,
                           new_page=args.new_page,share=[],cli=args.cli)
    empty = dict(plan=dict(project=project_name,page=page_name,components={}),layout=dict(components=[]))
    info = invoke(empty,opts,inspection_client=client)
    if not all(isinstance(info.get(k),list) and all(isinstance(v,str) for v in info[k])
               for k in ("used","named")) or not info.get("schematic"):
        raise ValueError("只读核对未返回完整的原理图、位号和网名")
    return info


def target_report(plan, shared, info):
    """Compare external nets only. The editor assigns names for internal nets."""
    nets = {n for c in plan["components"].values() for n in c["pins"].values() if n and not n.startswith("@")}
    unknown = set(shared)-nets
    if unknown:
        raise ValueError("共用网名不在本次方案中 "+", ".join(sorted(unknown)))
    if info is None:
        return dict(checked=False)
    used = {r.upper() for r in info["used"]}
    conflicts = [r for r in plan["components"] if r.upper() in used]
    collisions = sorted(nets.intersection(info["named"])-set(shared))
    return dict(checked=True,schematic=info["schematic"],usedCount=len(used),namedCount=len(info["named"]),
                occupied=conflicts,netConflicts=collisions)


def target_issues(report):
    issues = []
    if report.get("occupied"):
        issues.append("位号已占用，需重排 " + "、".join(report["occupied"]))
    if report.get("netConflicts"):
        issues.append("跨页同名，需区分独立网或核对共用意图 " + "、".join(report["netConflicts"]))
    return issues


def write_json(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)


def export(job, result, base):
    plan = job["plan"]
    netlist = result["netlist"]
    rows = netlist["components"]
    bom = {r: c["code"] for r, c in rows.items()}
    fitted = {r: c["code"] for r, c in rows.items() if c["bom"] == "yes"}
    differences = design_check.compare(plan, netlist, bom, fitted)
    if differences:
        raise ValueError("；".join(differences))
    def target(suffix):
        return base.with_name(base.name + suffix)
    write_json(target("-netlist.json"), netlist)
    write_json(target("-drc.json"), result["drc"])
    for suffix, refs in [("-BOM.csv", bom), ("-assembly-BOM.csv", fitted)]:
        with target(suffix).open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["位号","立创编号","型号","厂商","封装","规格","装配"])
            for ref in refs:
                c = rows[ref]
                writer.writerow([ref,c["code"],c["mpn"],c["manufacturer"],c["footprint"],
                                 job["specs"][ref],"fit" if ref in fitted else "DNP"])
    eda_tools.write_preview(result["png"], target(".png"))
    eda_tools.write_preview(result["detail"], target("-detail.png"))
    with target("-设计依据.md").open("x", encoding="utf-8") as f:
        f.write(design_check.report(plan))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("auto", "check", "catalog", "probe", "draw", "export"))
    parser.add_argument("plan", type=Path, help="设计 JSON 或 library.py pull 生成的 plan.json")
    parser.add_argument("--layout", type=Path)
    parser.add_argument("--symbols", type=Path, help="auto 模式的离线库符号数据")
    parser.add_argument("--project-name")
    parser.add_argument("--page-name")
    parser.add_argument("--cli", default="lceda-pro")
    for key in ("session", "project", "page"):
        parser.add_argument("--"+key, help="目标实际 ID")
    parser.add_argument("--share", nargs="+", default=[], help="已确认共用的跨页网络")
    parser.add_argument("--check-target", action="store_true", help="check 时只读检查目标页、已用位号和跨页网名")
    parser.add_argument("--out", type=Path, help="新的输出目录，以目录名作为文件前缀")
    review_card.arguments(parser)
    args = parser.parse_args()
    if args.check_target and args.mode!="check":
        parser.error("--check-target 仅供 check 使用")
    source = design_check.load_plan(args.plan)
    drawing = design_check.load(args.layout) if args.layout else None
    if args.mode == "auto":
        import auto_layout
        if not args.out or args.out.exists() or not (args.symbols or args.session):
            parser.error("auto 需要 --out 新目录，以及 --session 或 --symbols")
        design_check.validate(source)
        hints = drawing or {}
        if "parts" in hints:
            parser.error("auto 使用布局偏好，无需已有 parts。手工布局请使用 check")
        specs = {r:p["spec"] for r,p in source["components"].items() if "spec" in p}
        hints["specs"] = {**specs, **hints.get("specs", {})}
        symbols = (design_check.load(args.symbols) if args.symbols else
                   invoke(dict(plan=source, hints=hints), args))
        full, preview, summary = auto_layout.generate(source, symbols, hints)
        args.out.mkdir(parents=True, exist_ok=False)
        write_json(args.out / "plan.json", source)
        write_json(args.out / "symbols.json", symbols)
        write_json(args.out / "layout.json", full)
        (args.out / "preview.svg").write_text(preview, encoding="utf-8")
        print(json.dumps(dict(out=str(args.out), **summary), ensure_ascii=False))
        return
    if args.mode != "check" and not all((args.session, args.project, args.page)):
        parser.error("EDA 操作需要 --session、--project、--page")
    if args.mode == "catalog":
        if not drawing or not args.out or args.out.suffix.lower() != ".json" or args.out.exists():
            parser.error("catalog 需要 --layout 和未占用的 --out 布局.json")
        if args.project_name:
            source["project"] = args.project_name
        if args.page_name:
            source["page"] = args.page_name
        design_check.validate(source)
        if set(drawing["parts"]) != set(source["components"]):
            parser.error("锚点与计划位号不一致")
        for x, y, rotation in drawing["parts"].values():
            batch_plan.point([x, y])
            if rotation not in (0, 90, 180, 270):
                parser.error("旋转角度不支持")
        full = invoke(dict(plan=source, layout=drawing), args)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.out, full)
        print(f"已读取 {len(full['parts'])} 个器件的库引脚，布局保存至 {args.out}")
        return
    job = batch_plan.prepare(source, drawing, args.project_name, args.page_name)
    plan, layout = job["plan"], job["layout"]
    warnings = batch_plan.layout_warnings(layout)
    summary = dict(mode=args.mode, project=plan["project"], page=plan["page"],
                   parts=len(plan["components"]), pins=sum(len(p["pins"]) for p in plan["components"].values()),
                   groups=len(layout["wires"]), labels=sum(bool(n) for n in layout["wireNets"]),
                   layoutWarningCount=len(warnings), layoutWarnings=warnings if args.mode=="check" else warnings[:3],
                   terminals=len(layout["terminals"]))
    if args.mode == "check":
        info = inspect_target(args,plan["project"],plan["page"]) if args.check_target else None
        summary["targetCheck"] = target_report(plan,args.share,info)
        issues = target_issues(summary["targetCheck"])
        if issues:
            raise ValueError("。".join(issues))
        if args.out:
            args.out.mkdir(parents=True,exist_ok=False)
            summary["review"] = review_card.save(args.out,job,args,summary["targetCheck"])
        else:
            info = review_card.card(job,args)
            summary["review"] = dict(version=info["version"], action=info["action"])
    if args.mode == "draw":
        review_card.verify(job,args)
    if args.mode != "check":
        if args.mode != "probe":
            if not args.out or not args.out.name:
                parser.error("绘制和导出需要 --out 新目录")
            args.out.mkdir(parents=True, exist_ok=False)
            base = args.out / args.out.name
            write_json(args.out / (base.name+"-plan.json"), plan)
            write_json(args.out / "batch-input.json", job)
        result = invoke(job, args)
        if args.mode == "probe":
            if result.get("ready") is not True:
                raise ValueError("预检未通过")
            summary.update(result)
        else:
            if result["saved"] is not (args.mode == "draw"):
                raise ValueError("保存状态不符")
            try:
                export(job, result, base)
            except Exception:
                if result["saved"]:
                    print("图页已保存，本地导出失败。使用 export 和新目录复核。", file=sys.stderr)
                raise
            summary.update(saved=result["saved"], out=str(args.out), edaStagesMs=result["timings"],
                           warnings=[d["rule"] for d in result["drc"]["local"]])
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
            csv.Error, subprocess.TimeoutExpired) as exc:
        sys.exit("批量流程中止 " + str(exc)[:600])
