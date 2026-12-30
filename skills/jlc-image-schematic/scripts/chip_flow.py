"""Prepare a new IC design once, then draw or recover only that reviewed job."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import csv
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid
from time import perf_counter
from types import SimpleNamespace

import auto_layout
import batch
import candidate_filter
import common_parts
import design_check
import eda_tools
import references
import review_card
import routing_preflight


@contextmanager
def timed(log, stage):
    start = perf_counter()
    try:
        yield
    finally:
        log[stage] = round((perf_counter()-start)*1000, 2)


def reference_args(args, recipe):
    cmd = ["find", recipe["model"], "--out", str(args.out / "references")]
    if args.library_dir:
        cmd = ["--reference-db", str(args.library_dir / "references.sqlite3"), *cmd]
    for key in ("part", "vendor", "package", "board", "conditions"):
        if recipe.get(key):
            cmd.extend(["--"+key, recipe[key]])
    if args.need_reference:
        cmd.append("--need-reference")
    if args.online:
        cmd.append("--online")
    if args.pdf:
        cmd.extend(["--pdf", str(args.pdf)])
    return references.parser().parse_args(cmd)


def warm(client, profiles, refresh):
    exe, edition, build = client
    keys = [k for profile in profiles for k in eda_tools.PROFILES[profile]]
    folder = eda_tools.api_folder(edition, build)
    _, stats = eda_tools.load_docs(exe, folder, keys, refresh)
    return dict(build=build, cacheHits=stats["cacheHits"], fetched=stats["fetched"])


def candidates(args, recipe, client, summary):
    requirements = recipe.get("requirements", {})
    if client and not requirements and not recipe.get("plan"):
        requirements = {"chip": {"terms": list(dict.fromkeys([recipe.get("part") or recipe["model"],
                                                               recipe["model"]]))}}
    if not requirements:
        return {}
    book = args.library_dir / "常用器件库.xlsx" if args.library_dir else None
    parts = common_parts.load(book) if book else common_parts.load()
    prefs = candidate_filter.preferences(requirements, parts, args.unavailable)
    terms = list(dict.fromkeys(t for ref, req in requirements.items()
                              for t in candidate_filter.terms(req, prefs[ref])))
    if not terms:
        return {}
    files = recipe.get("searchFiles", [])
    if files:
        responses = [design_check.load(args.recipe.parent / p) for p in files]
    elif client:
        responses = [eda_tools.query(client[0], "invoke", "--session", args.session, "--code-file",
                     (batch.HERE / "candidate_search.js").as_posix(), "--args", json.dumps(dict(terms=terms)),
                     "--timeout", "120000", timeout=135)]
    else:
        raise ValueError("筛选器件需要 searchFiles 或 --session")
    for i, response in enumerate(responses, 1):
        batch.write_json(args.out / f"search-{i}.json", dict(res=response.get("value", response)["res"]))
    report = candidate_filter.select(requirements, responses, prefs, args.unavailable)
    details = report.pop("details")
    batch.write_json(args.out / "candidates.json", details)
    summary["candidates"] = report
    return details


def complete_anchors(plan, drawing, symbols):
    for ref, anchor in drawing["parts"].items():
        if len(anchor) != 3:
            continue
        x, y, angle = anchor
        geom = symbols[ref]
        part = plan["components"][ref]
        if angle not in (0,90,180,270) or geom["code"] != part["code"]:
            raise ValueError("旋转或料号不匹配 " + ref)
        for key in ("model", "footprint"):
            expected = drawing.get(key+"s", {}).get(ref) or part.get(key)
            if expected and expected != geom["name" if key=="model" else key]:
                raise ValueError("符号与参考型号或封装不符 " + ref)
        pins = {}
        for num, (a, b, *_) in geom["pins"].items():
            dx, dy = auto_layout.rotate(a, b, angle)
            pins[num] = [x+dx, y+dy]
        drawing["parts"][ref] = [geom["name"], geom["footprint"], x, y, angle, pins]


def compile_job(args, recipe, summary, options, plan):
    base = args.recipe.parent
    drawing = design_check.load(base / recipe["layout"]) if recipe.get("layout") else {}
    if recipe.get("hints") and drawing:
        raise ValueError("参考布局和自动布局偏好只能选一项")
    hints = design_check.load(base / recipe["hints"]) if recipe.get("hints") else {}
    if not drawing or any(len(a)==3 for a in drawing["parts"].values()):
        if recipe.get("symbols"):
            symbols = design_check.load(base / recipe["symbols"])
        elif args.session:
            options.mode = "auto"
            symbols = batch.invoke(dict(plan=plan, hints=drawing or hints), options)
        else:
            raise ValueError("缺少库引脚，提供 symbols 或 --session")
        batch.write_json(args.out / "symbols.json", symbols)
        if drawing:
            complete_anchors(plan, drawing, symbols)
        else:
            specs = {r:p["spec"] for r,p in plan["components"].items() if "spec" in p}
            hints["specs"] = {**specs, **hints.get("specs", {})}
            drawing, preview, info = auto_layout.generate(plan, symbols, hints)
            summary["auto"] = info
    repair = recipe.get("repair", False)
    if type(repair) is not bool:
        raise ValueError("repair 应为布尔值")
    job, final, changes = routing_preflight.compile_routes(plan, drawing, repair)
    if "auto" in summary and not changes:
        (args.out / "preview.svg").write_text(preview, encoding="utf-8")
    if changes:
        plan["decisions"].extend(f"导线组 {c['group']} 的四向接点 {c['original']} 拆为两个 T，增加接点 {c['added']}。"
                                 for c in changes)
    for group, point in routing_preflight.junctions(job["layout"]):
        plan["decisions"].append(f"导线组 {group} 保留四向接点 {point}，需核对编辑器接线风险。")
    batch.write_json(args.out / "layout.json", final)
    batch.write_json(args.out / "plan.json", plan)
    warnings = batch.batch_plan.layout_warnings(job["layout"])
    summary.update(parts=len(plan["components"]), groups=len(job["layout"]["wires"]),
                   repairs=changes, warnings=warnings[:3], warningCount=len(warnings))
    batch.write_json(args.out / "preflight.json", dict(warnings=warnings, repairs=changes))
    return job


def pending(args, result, status, issues, decisions=()):
    """Drafts have no confirmation token or executable snapshot."""
    questions = list(dict.fromkeys(q.strip() for q in issues))
    note = args.out / "待核对.md"
    lines = ["# 绘制前待核对",""]
    if decisions:
        lines += ["## 已明确的条件","",*["- "+d for d in decisions],""]
    lines += ["## 待处理","",*["- "+q for q in questions],"","补齐后重新生成方案卡。本次未创建或修改图页。"]
    note.write_text("\n".join(lines)+"\n",encoding="utf8")
    result.update(status=status,pending=questions,brief=str(note),next="集中处理待核对项，保留已明确的条件")
    return result


def existing_options(args, result, refs):
    lines = ["# 绘制前候选","", "对照本次用途、参数及可选功能，只询问尚未明确的差异。",""]
    if refs["stage"]=="approved":
        for item in refs["approved"]:
            title = f"{item['mpn']} · {item['variant']} v{item['version']}"
            lines += ["## "+title,""]
            if item["scenario"]:
                sc = item["scenario"]
                lines += [sc["function"],"",sc["conditions"],"","需要改型或复核的情形　"+sc["redesign"],""]
            if item["notes"]:
                lines += [item["notes"],""]
            if item.get("symbolCopies"):
                lines += ["个人库副本　"+"、".join(f"{r} {n}" for r,n in item["symbolCopies"].items()),""]
            if item.get("noConnect"):
                lines += ["NC　"+"、".join(item["noConnect"]),""]
            if item["warnings"]:
                lines += ["原版警告　"+"、".join(f"{k} × {v}" for k,v in item["warnings"].items()),""]
            lines += [f"![验收原图](approved/{Path(item['preview']).name})",""]
        result.update(status="select_module",next="核对用途及改型条件，匹配后按型号、变体、版本使用 reuse.py check")
    else:
        lines += ["## 拓印候选","",*[
            f"- #{t['id']} {t['model']}　{t['title']}" for t in refs["traces"]],"",
            "先核对原图范围、位号、接线和功能。拓印记录未经正式库验收。"]
        result.update(status="select_trace",next="按记录编号查看拓印原图及范围，需改型时使用 --need-reference")
    brief = args.out/"候选核对.md"
    brief.write_text("\n".join(lines)+"\n",encoding="utf8")
    result["brief"] = str(brief)
    return result


def material_issues(plan, recipe, details, args):
    issues = []
    used = {part["code"].upper() for part in plan["components"].values()}
    changed = review_card.replacements(args,used)
    missing = sorted(changed-used)
    if missing:
        issues.append("声明换用的料号未出现在计划中 " + "、".join(missing))
    for ref,part in plan["components"].items():
        code = part["code"]
        if code.upper() in args.unavailable:
            alternatives = [r["code"] for r in details.get(ref,{}).get("shortlist",[])
                            if r["code"].upper() not in args.unavailable][:3]
            message = f"{ref} {code} 缺货，需核对兼容替代料"
            if alternatives:
                message += "。符合筛选条件的候选有 " + "、".join(alternatives) + "，仍需核对兼容性及库存"
            issues.append(message)
            continue
        if ref not in details:
            continue
        detail = details[ref]
        specified = recipe["requirements"][ref].get("code")
        if specified and specified != code and code not in args.replacement:
            issues.append(f"{ref} 与指定料号 {specified} 不符，需声明换用 {code} 并核对")
        if code not in {r["code"] for r in detail["shortlist"]+detail["extra"]}:
            issues.append(f"{ref} {code} 不符合条件或缺资料，检查 candidates.json")
        if detail["preference"]["status"] == "out" and code not in args.replacement:
            issues.append(f"{ref} 首选缺货，须声明拟换用 {code} 并等本人核对")
    if args.unavailable and not issues and not changed:
        issues.append("已声明缺货，请用 --replacement 列出本版拟换用的料号并核对差异")
    return issues


def prepare(args):
    recipe = design_check.load(args.recipe) if args.recipe else dict(model=args.model)
    workspace = eda_tools.workspace()
    if args.library_dir is None and workspace and workspace.resolve() != batch.HERE.parents[2]:
        args.library_dir = workspace / "local-library"
    if args.library_dir and not args.library_dir.is_dir():
        raise ValueError("库目录不存在 " + str(args.library_dir))
    unknown = set(recipe) - {"model","vendor","part","package","board","conditions","plan","layout",
                            "hints","symbols","repair","requirements","searchFiles","unresolved"}
    if unknown:
        raise ValueError("未知配置项 " + ", ".join(sorted(unknown)))
    args.out.mkdir(parents=True, exist_ok=False)
    times = {}
    result = dict(out=str(args.out), library=str(args.library_dir or references.db.DB.parent), ms=times)
    # The local lookup precedes catalog work, including when only a model was supplied.
    with timed(times, "references"):
        refs = references.run(reference_args(args, recipe),approved_out=args.out/"approved")
    result.update(stage=refs["stage"], approved=len(refs["approved"]), traces=len(refs["traces"]),
                  references=len(refs["references"]), referenceErrors=len(refs["errors"]))
    existing = refs["stage"] in ("approved", "trace")
    draft = {}
    if recipe.get("plan"):
        path = args.recipe.parent / recipe["plan"]
        if not existing or path.is_file():
            draft = design_check.load(path)
    questions = []
    for source in (recipe,draft):
        items = source.get("unresolved",[])
        if not isinstance(items,list) or not all(map(design_check.nonempty,items)):
            raise ValueError("unresolved 应为待核对事项列表")
        questions.extend(items)
    if existing:
        existing_options(args,result,refs)
        if not questions:
            return result
        result["candidatesBrief"] = result["brief"]
    if questions:
        return pending(args,result,"needs_input",questions,draft.get("decisions",[]))
    plan = None
    if recipe.get("plan"):
        if "layout" in draft:
            raise ValueError("正式模块使用 reuse.py，禁止在这里改动验收布局")
        plan = design_check.expand_plan(draft)
        design_check.validate(plan)
        unknown = set(recipe.get("requirements",{}))-set(plan["components"])
        if unknown:
            raise ValueError("选料条件含计划外位号 "+", ".join(sorted(unknown)))
    target = {k:getattr(args,k) for k in ("project","page","new_page","share","unavailable","replacement")}
    options = SimpleNamespace(**target, cli=args.cli, session=args.session)
    client = None
    if args.session:
        with timed(times, "client"):
            client = batch.checked_client(options, with_version=True)
    if plan:
        info = None
        if client and options.project and (options.page or options.new_page):
            with timed(times,"inspect"):
                info = batch.inspect_target(options,plan["project"],plan["page"],client[0])
        result["targetCheck"] = batch.target_report(plan,options.share,info)
        issues = batch.target_issues(result["targetCheck"])
        if issues:
            return pending(args,result,"target_conflict",issues,plan["decisions"])
    with ThreadPoolExecutor(max_workers=1) as pool:
        if client:
            profiles = ["library"] + (["draw"] if recipe.get("plan") else []) + (["page"] if args.new_page else [])
            docs = pool.submit(warm, client, profiles, args.refresh)
        with timed(times, "filter"):
            details = candidates(args, recipe, client, result)
        if client:
            result["api"] = docs.result()
    if not plan:
        result["status"] = "needs_plan"
        result["next"] = "核对资料和候选，再补充逐脚计划及布局"
        return result
    issues = material_issues(plan,recipe,details,args)
    if issues:
        return pending(args,result,"material_conflict",issues,plan["decisions"])
    with timed(times, "compile"):
        job = compile_job(args, recipe, result, options, plan)
    review = review_card.save(args.out, job, options, result["targetCheck"])
    batch.write_json(args.out / "prepared.json", dict(job=job, target=target, version=review["version"]))
    result.update(review=review,status="review" if review["action"] else "draft",
                  next="等待本人核对" if review["action"] else "补齐目标再核对")
    return result


def run_task(args):
    folder = args.folder
    checkpoint = folder / "checkpoint.json"
    if (folder / "result").exists():
        raise ValueError("此任务已经完成，禁止重复执行")
    record = design_check.load(folder / "prepared.json")
    # Only the reviewed snapshot is executable. Layout and plan copies must still match.
    job = batch.batch_plan.prepare(design_check.load(folder / "plan.json"),
                                   design_check.load(folder / "layout.json"))
    if job != record["job"]:
        raise ValueError("准备后的方案或布局已改变，请重新核对")
    opts = SimpleNamespace(**record["target"], cli=args.cli, session=args.session)
    times = {}
    if args.mode == "draw":
        opts.reply = args.reply
        if review_card.verify(job, opts) != record["version"]:
            raise ValueError("核对版本不一致")
        if checkpoint.exists():
            raise ValueError("已有写入记录，确认先前调用结束后使用 resume 或 export")
        if args.created_page:
            if not opts.new_page or not (folder / "creation-started.json").is_file():
                raise ValueError("仅允许接续本次已启动的新页创建")
            if design_check.load(folder / "creation-started.json") != dict(version=record["version"]):
                raise ValueError("创建记录与本次确认不符")
            opts.page = args.created_page
            if (folder / "created.json").exists() and design_check.load(folder / "created.json") != dict(
                    project=opts.project, page=opts.page):
                raise ValueError("新建图页 ID 已改变")
        elif opts.new_page:
            # A timeout during page creation must never cause a second creation.
            if (folder / "creation-started.json").exists():
                raise FileExistsError("已有新页创建记录，先只读核对实际图页，禁止再次建页")
            batch.write_json(folder / "creation-started.json", dict(version=record["version"]))
            opts.mode = "create"
            with timed(times, "create"):
                created = batch.invoke(job, opts)
            if not created.get("page") or created["project"] != opts.project:
                raise ValueError("新页创建结果待核对")
            opts.page = created["page"]
            batch.write_json(folder / "created.json", created)
        opts.mode = "inventory"
        with timed(times, "inventory"):
            inventory = batch.invoke(job, opts)
        if args.created_page and not (folder / "created.json").exists():
            # The guarded inventory call checked the UUID, parent, page name and blank canvas.
            batch.write_json(folder / "created.json", dict(project=opts.project, page=opts.page))
        used = {r.upper() for r in inventory["used"]}
        conflict = [r for r in job["plan"]["components"] if r.upper() in used]
        if conflict:
            raise ValueError("位号已用，请重新规划并核对 "+", ".join(conflict))
        task = dict(prepared=eda_tools.digest(record), baseline=inventory["baseline"], page=opts.page,
                    reply=opts.reply)
        batch.write_json(checkpoint, dict(task=task, sha256=eda_tools.digest(task)))
        opts.mode = "place" if args.pause_after_placement else "draw"
    else:
        if args.mode == "resume" and not args.previous_ended:
            raise ValueError("先核实上次调用已结束，再指定 --previous-ended")
        saved = design_check.load(checkpoint)
        task = saved["task"]
        if (eda_tools.digest(task) != saved["sha256"] or task["prepared"] != eda_tools.digest(record)
                or not task["page"] or (not opts.new_page and opts.page != task["page"])):
            raise ValueError("断点、方案或图页已改变")
        if opts.new_page and design_check.load(folder / "created.json") != dict(project=opts.project,page=task["page"]):
            raise ValueError("新建图页 ID 已改变")
        opts.mode, opts.page, opts.reply = args.mode, task["page"], task["reply"]
        review_card.verify(job, opts)
    job["baseline"] = task["baseline"]
    with timed(times, opts.mode):
        result = batch.invoke(job, opts)
    if opts.mode == "place" and result.get("paused"):
        return dict(paused=True, page=opts.page, ms=times, parts=result["parts"])
    if result.get("saved") is not (opts.mode != "export"):
        raise ValueError("未确认保存状态，请只读回读")
    with timed(times, "localExport"):
        # Inherit the workspace ACL. Windows keeps the ACL on a renamed directory.
        payload = folder / ("export-" + uuid.uuid4().hex)
        payload.mkdir()
        batch.export(job, result, payload / "schematic")
        payload.rename(folder / "result")
    return dict(saved=result["saved"], page=opts.page, out=str(folder / "result"),
                warnings=len(result["drc"]["local"]), eda=result["timings"],
                recoveredGroups=result.get("recoveredGroups", []), ms=times)


def parser():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="mode", required=True)
    prepare_cmd = sub.add_parser("prepare")
    source = prepare_cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("recipe", nargs="?", type=Path)
    source.add_argument("--model")
    prepare_cmd.add_argument("--out", type=Path, required=True)
    prepare_cmd.add_argument("--project")
    page = prepare_cmd.add_mutually_exclusive_group()
    page.add_argument("--page")
    page.add_argument("--new-page")
    for key in ("share", "unavailable", "replacement"):
        prepare_cmd.add_argument("--"+key, nargs="+", default=[], type=str if key=="share" else str.upper)
    prepare_cmd.add_argument("--pdf", type=Path)
    prepare_cmd.add_argument("--library-dir", type=Path, help="指定本次查询的 local-library 目录")
    for flag in ("need-reference", "online", "refresh"):
        prepare_cmd.add_argument("--"+flag, action="store_true")
    for mode in ("prepare","draw","resume","export"):
        cmd = prepare_cmd if mode=="prepare" else sub.add_parser(mode)
        cmd.add_argument("--cli", default="lceda-pro")
        cmd.add_argument("--session", required=mode!="prepare")
        if mode!="prepare":
            cmd.add_argument("folder", type=Path)
        if mode=="draw":
            cmd.add_argument("--reply", required=True)
            cmd.add_argument("--created-page", help="创建中断后经回读核实的本次新页 UUID，仍须原确认及空白页检查")
            cmd.add_argument("--pause-after-placement", action="store_true")
        if mode=="resume":
            cmd.add_argument("--previous-ended", action="store_true")
    return ap


def execute(args):
    started = perf_counter()
    if args.mode == "prepare":
        result = prepare(args)
        result["totalMs"] = round((perf_counter()-started)*1000, 2)
        batch.write_json(args.out / "summary.json", result)
        return result
    with closing(sqlite3.connect(args.folder / "task.lock", timeout=0)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        result = run_task(args)
        result["totalMs"] = round((perf_counter()-started)*1000, 2)
        batch.write_json(args.folder / (args.mode+".json"), result)
        return result


if __name__ == "__main__":
    try:
        print(json.dumps(execute(parser().parse_args()), ensure_ascii=False))
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, sqlite3.Error, OSError, RuntimeError,
            csv.Error, subprocess.TimeoutExpired) as error:
        sys.exit("新芯片流程中止 " + str(error)[:600])
