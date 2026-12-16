"""Local Codex task statistics. Never save prompts, tool output or credentials."""
import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "tmp" / "eda-tools"
FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")


def session_file():
    thread = os.getenv("CODEX_THREAD_ID", "")
    if not re.fullmatch(r"[\da-fA-F-]{32,36}", thread):
        raise ValueError("缺少 CODEX_THREAD_ID，请用 --log 指定当前会话的 JSONL")
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    files = list((home / "sessions").glob("*/*/*/rollout-*-" + thread + ".jsonl"))
    if len(files) != 1:
        raise ValueError("无法唯一定位当前会话，请用 --log 指定文件")
    return files[0]


def events(path):
    with path.open("rb") as stream:
        for line in stream:
            if b'"event_msg"' not in line or not any(key in line for key in (
                    b'"token_count"', b'"task_started"', b'"task_complete"', b'"turn_aborted"')):
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                if not line.endswith(b"\n"):  # a concurrent write at EOF
                    break
                raise
            if record.get("type") == "event_msg":
                yield record["timestamp"], record["payload"]


def counts(data):
    if not data or any(not isinstance(data.get(k), int) for k in FIELDS):
        return None
    return tuple(data[k] for k in FIELDS)


def read_turns(path):
    tasks = []
    current = previous = None
    for when, event in events(path):
        kind = event.get("type")
        if kind == "task_started":
            if current:
                current["state"] = "incomplete"
            current = dict(id=event["turn_id"], start=when, end=when, state="running",
                           samples=[], gaps=0)
            tasks.append(current)
        elif kind in ("turn_aborted", "task_complete"):
            if current and event.get("turn_id", current["id"]) == current["id"]:
                current.update(state="complete" if kind == "task_complete" else "aborted", end=when)
                current = None
        elif kind == "token_count" and event.get("info"):
            info = event["info"]
            total = counts(info.get("total_token_usage"))
            last = counts(info.get("last_token_usage"))
            if total is not None and total == previous:
                continue  # some limit updates repeat the same counters
            delta = None
            if total and previous:
                delta = tuple(a - b for a, b in zip(total, previous))
            previous = total
            if not current:
                continue
            if delta and min(delta) >= 0:
                step = delta
                if last and delta != last:
                    current["gaps"] += 1
            else:
                step = last
                if delta or not step:
                    current["gaps"] += 1
            if step:
                inp, cached, out, all_tokens = step
                if not 0 <= cached <= inp or min(out, all_tokens) < 0:
                    current["gaps"] += 1
                    continue
                current["samples"].append((when, inp - cached, cached, out, all_tokens))
                current["end"] = when
    return tasks


def summary(task):
    samples = task["samples"]
    def parse(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    seconds = (parse(task["end"]) - parse(task["start"])).total_seconds()
    result = dict(start=task["start"], state=task["state"], elapsedSeconds=round(seconds, 1),
                  records=len(samples), counterWarnings=task["gaps"])
    if samples:
        fresh, cached, out, total = map(sum, zip(*(row[1:] for row in samples)))
        result.update(uncachedInput=fresh, cachedInput=cached, output=out,
                      uncachedPlusOutput=fresh + out, total=total)
    else:
        result["warning"] = "暂无用量记录"
    return result


def csv_path(task, folder):
    stem = hashlib.sha256(task["id"].encode()).hexdigest()[:16]
    return folder / (stem + ".csv")


def save(task, folder):
    folder.mkdir(parents=True, exist_ok=True)
    target = csv_path(task, folder)
    state = summary(task)
    with tempfile.NamedTemporaryFile(mode="w", newline="", encoding="utf-8-sig",
                                     dir=folder, delete=False) as tmp:
        writer = csv.writer(tmp)
        writer.writerow(["记录", "日志时间", "非缓存输入", "缓存输入", "输出", "非缓存输入加输出", "总计"])
        for i, (stamp, fresh, cached, out, total) in enumerate(task["samples"], 1):
            writer.writerow([i, stamp, fresh, cached, out, fresh + out, total])
        writer.writerow([state["state"], task["end"]] + [state.get(k) for k in (
            "uncachedInput", "cachedInput", "output", "uncachedPlusOutput", "total")])
    os.replace(tmp.name, target)
    return {**state, "csv": str(target)}


def report(log=None, turn="latest", folder=None):
    tasks = read_turns(log or session_file())
    folder = folder or ROOT / "usage"
    # The final reply is recorded only after the previous preview returned.
    # Finish just those tasks for which this tool already produced a report.
    for task in tasks[:-1]:
        path = csv_path(task, folder)
        if task["state"] in ("complete", "aborted") and path.is_file():
            if b"running," in path.read_bytes():
                save(task, folder)
    if turn == "last-complete":
        tasks = [t for t in tasks if t["state"] == "complete"]
    elif turn != "latest":
        tasks = [t for t in tasks if t["id"] == turn]
    if not tasks:
        raise ValueError("没有找到该任务的日志")
    return save(tasks[-1], folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--turn", default="latest", help="latest、last-complete 或完整 turn_id")
    parser.add_argument("--list", action="store_true", help="列出本会话最近 20 个任务及时间")
    args = parser.parse_args()
    try:
        if args.list:
            for task in read_turns(args.log or session_file())[-20:]:
                print(task["id"], task["start"], task["state"], len(task["samples"]))
        else:
            print(json.dumps(report(args.log, args.turn), ensure_ascii=False))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
