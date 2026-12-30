"""Match an approved scenario and redraw it on one independent schematic page."""
import argparse
from contextlib import closing, contextmanager
import json
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import batch
import batch_plan
from batch_plan import library


def select(db, args):
    matches = [row for row in library.scenarios(db, args.model, args.function)
               if (args.variant is None or args.variant == row["variant"])
               and (args.version is None or args.version == row["version"])]
    if len(matches) != 1:
        options = [(row["variant"], row["version"]) for row in matches]
        raise ValueError(f"需要唯一的已验收场景，匹配 {len(matches)} 个。可指定 --variant 和 --version。{options}")
    return matches[0]


def prefix_nets(layout, prefix, shared):
    names = {t["net"] for t in layout["terminals"]} | set(filter(None, layout.get("wireNets", [])))
    unknown = set(shared) - names
    if unknown:
        raise ValueError("共用网名不在原模块中 " + str(sorted(unknown)))
    if not prefix:
        return
    rename = {name:prefix + name for name in names if name not in shared}
    nets = {rename.get(n, n):pins for n, pins in layout["nets"].items()}
    if len(nets) != len(layout["nets"]):
        raise ValueError("加前缀后的网名发生冲突")
    layout["nets"] = nets
    for t in layout["terminals"]:
        t["net"] = rename.get(t["net"], t["net"])
    if "wireNets" in layout:
        layout["wireNets"] = [rename.get(n, n) for n in layout["wireNets"]]


@contextmanager
def timed(log, stage):
    start = time.perf_counter()
    try:
        yield
    finally:
        log[stage] = round((time.perf_counter() - start) * 1000, 2)


def execute(args, log):
    folder = args.out
    checkpoint = folder / "checkpoint.json"
    resuming = args.mode in ("resume", "export")
    if resuming:
        if not checkpoint.is_file() or (folder / "result").exists():
            raise ValueError("需要已创建且未完成的任务目录")
        record = batch.design_check.load(checkpoint)
        task = record["task"]
        if library.digest(library.encode(task)) != record["sha256"]:
            raise ValueError("任务记录已改变")
        job = task["job"]
        options = SimpleNamespace(**task["options"])
        # Never launch an executable specified by a checkpoint on disk.
        options.cli = args.cli
        if args.session:
            options.session = args.session
        options.mode = args.mode
    else:
        if not args.model or not (args.function or args.variant):
            raise ValueError("请指定型号及已核对的 --function 或 --variant")
        live = args.mode == "draw"
        if live and not all((args.project, args.page, args.session, args.project_name, args.page_name)):
            raise ValueError("绘制需要会话、工程和图页的名称及实际 ID")
        if not args.at:
            raise ValueError("请指定基准器件坐标 --at X Y")
        project = args.project_name or "离线复核"
        page = args.page_name or args.model
        options = SimpleNamespace(project=args.project, page=args.page, session=args.session,
                                  cli=args.cli, share=args.share, mode="inventory",
                                  reply=args.reply, new_page=args.new_page, unavailable=args.unavailable,
                                  replacement=args.replacement)
        with closing(sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            with timed(log, "scenarioLookupMs"):
                row = select(db, args)
            used = args.used
            info = None
            if args.check_target:
                with timed(log, "inspectMs"):
                    info = batch.inspect_target(args, args.project_name, args.page_name)
                used = info["used"]
            elif live:
                with timed(log, "inventoryMs"):
                    empty = dict(plan=dict(project=project, page=page, components={}), layout=dict(components=[]))
                    inventory = batch.invoke(empty, options)
                    used = inventory["used"]
            with timed(log, "extractAndPlanMs"):
                module, preview = library.extract(db, row["model"], row["variant"], row["version"], args.at, used)
                prefix_nets(module["layout"], args.net_prefix, args.share)
                job = batch_plan.prepare(module, project=project, page=page)
                if args.net_prefix:
                    job["plan"]["decisions"].append(f"网络前缀 {args.net_prefix}，保留原名 {args.share}")
        if not live:
            log["targetCheck"] = batch.target_report(job["plan"],args.share,info)
            issues = batch.target_issues(log["targetCheck"])
            if issues:
                raise ValueError("。".join(issues))
        row["notes"] = module["notes"]
        warnings = batch_plan.layout_warnings(job["layout"])
        log.update(parts=len(module["bom"]), layoutWarningCount=len(warnings), layoutWarnings=warnings[:3])
        (folder / "approved-preview.png").write_bytes(preview)
        batch.write_json(folder / "module.json", dict(match=row, sha256=module["sha256"],
                         refMap=module["refMap"], netPrefix=args.net_prefix, shared=args.share,
                         preferences=module.get("drawingPreferences", {}), layoutWarnings=warnings))
        if not live:
            batch.write_json(folder / "batch-input.json", job)
            log["review"] = batch.review_card.save(folder, job, options,log["targetCheck"])
            return "checked"
        batch.review_card.verify(job,options)
        job["baseline"] = inventory["baseline"]
        options.mode = "place" if args.pause_after_placement else "draw"
        task = dict(job=job, options=vars(options))
        batch.write_json(checkpoint, dict(task=task, sha256=library.digest(library.encode(task))))
    with timed(log, "edaInvocationMs"):
        result = batch.invoke(job, options)
    log["edaStagesMs"] = result["timings"]
    if result.get("paused"):
        return "paused"
    if result.get("saved") is not (args.mode != "export"):
        raise ValueError("图页保存状态不符")
    log.update(parts=len(job["plan"]["components"]), out=str(folder / "result"),
               drcWarnings=len(result["drc"]["local"]))
    with timed(log, "localExportMs"):
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            payload = Path(tmp) / "export"
            payload.mkdir()
            batch.export(job, result, payload / "schematic")
            batch.write_json(payload / "design-plan.json", job["plan"])
            payload.rename(folder / "result")
    return "completed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "draw", "resume", "export"))
    parser.add_argument("model", nargs="?")
    parser.add_argument("--db", type=Path, default=library.DEFAULT)
    parser.add_argument("--out", required=True, type=Path)
    for key in ("function", "variant", "session", "project", "page", "project-name", "page-name"):
        parser.add_argument("--"+key)
    parser.add_argument("--version", type=int)
    parser.add_argument("--at", type=int, nargs=2)
    parser.add_argument("--share", nargs="+", default=[])
    parser.add_argument("--used", nargs="+", default=[], help="离线复核时模拟已用位号")
    parser.add_argument("--check-target", action="store_true", help="只读取得位号并核对目标页、跨页网名")
    parser.add_argument("--net-prefix", default="", help="给独立网络增加前缀，共用网络保留原名")
    parser.add_argument("--cli", default="lceda-pro")
    parser.add_argument("--pause-after-placement", action="store_true", help="在接线前暂停，供验证续画")
    batch.review_card.arguments(parser)
    args = parser.parse_args()
    if args.check_target and (args.mode!="check" or args.used):
        parser.error("--check-target 仅供 check 使用，自动读取位号，不与 --used 同用")
    if args.mode not in ("resume", "export"):
        if args.mode != "check" and args.used:
            parser.error("绘制时自动读取已用位号，--used 仅供 check 使用")
        if args.mode != "draw" and args.pause_after_placement:
            parser.error("--pause-after-placement 仅供 draw 使用")
        args.out.mkdir(parents=True, exist_ok=False)
    elif not (args.out / "checkpoint.json").is_file():
        parser.error("续画或复核需要原任务目录中的 checkpoint.json")
    elif any((args.model, args.function, args.variant, args.project, args.page, args.project_name,
              args.page_name, args.at, args.version is not None, args.used, args.net_prefix, args.share,
              args.pause_after_placement, args.reply, args.new_page, args.replacement, args.unavailable)):
        parser.error("续画或复核使用原任务参数，只允许指定 --out、--session 和 --cli")
    # SQLite releases this process lock even if the client exits abnormally.
    with closing(sqlite3.connect(args.out / "run.lock.sqlite3", timeout=0)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        log = dict(mode=args.mode, status="failed")
        try:
            with timed(log, "totalMs"):
                log["status"] = execute(args, log)
        finally:
            with (args.out / "timings.jsonl").open("a", encoding="utf8") as stream:
                print(json.dumps(log, ensure_ascii=False), file=stream)
            print(json.dumps(log, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
