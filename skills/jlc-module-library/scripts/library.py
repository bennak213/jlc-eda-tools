"""Local, versioned schematic modules. No network or EDA writes."""
import argparse
import base64
from collections import Counter
import csv
import hashlib
import io
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT = ROOT / "local-library" / "modules.sqlite3"


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def validate(m):
    layout = m["layout"]
    require(layout["format"] == 1 and m["model"].strip() and m["variant"].strip(), "缺少型号、版本或格式错误")
    require(base64.b64decode(m["preview"], validate=True).startswith(b"\x89PNG\r\n\x1a\n"), "无效预览")
    if "scenario" in m:
        scene = m["scenario"]
        require(all(isinstance(scene.get(k), str) and scene[k].strip()
                    for k in ("function", "conditions", "redesign")), "场景须包含用途、条件和改型边界")
    validate_layout(layout, m["bom"], layout.get("noConnect", []))


def validate_symbol_copy(part):
    """Compare the saved local pin map with this placement, including rotations."""
    ref, binding = part["ref"], part["symbolCopy"]
    keys = ("libraryUuid", "symbolUuid", "deviceUuid", "deviceName", "footprintUuid", "footprintLibraryUuid")
    require(isinstance(binding, dict) and all(isinstance(binding.get(k), str) and binding[k].strip() for k in keys)
            and (binding.get("code"), binding.get("model"), binding.get("footprint")) ==
                (part["lcsc"], part["name"], part["footprint"])
            and isinstance(binding.get("pins"), dict)
            and set(binding["pins"]) == {str(pin["number"]) for pin in part["pins"]},
            "符号副本绑定不完整 "+ref)
    angle = part.get("rotation", 0)
    require(angle in (0, 90, 180, 270) and not part.get("mirror") and not part.get("subParts"),
            "符号副本方向或子部件需单独核对 "+ref)
    for pin in part["pins"]:
        number = str(pin["number"])
        raw = binding["pins"][number]
        require(isinstance(raw, list) and len(raw)==5 and raw[2] in ("left", "right", "top", "bottom")
                and all(type(v) in (int, float) for v in raw[:2])
                and all(isinstance(s, str) and s.strip() for s in raw[3:]),
                f"副本引脚定义不完整 {ref}.{number}")
        x, y = raw[:2]
        for _ in range(int(angle // 90)):
            x, y = -y, x
        require((part["x"]+x, part["y"]+y) == (pin["x"], pin["y"])
                and pin.get("name", raw[3]) == raw[3], f"副本引脚几何或脚名不符 {ref}.{number}")


def validate_layout(layout, rows, no_connect=()):
    """Check connectivity before placement as well as during library review."""
    parts = {p["ref"]: p for p in layout["components"]}
    bom = {b["位号"]: b for b in rows}
    require(parts.keys() == bom.keys() and len(parts) == len(layout["components"]) == len(rows)
            and layout["anchor"] in parts, "BOM 位号不一致或重复")
    require(not any(d["type"] in ("error", "fatalError") for d in layout["drc"]), "仍有电气错误")
    all_pins = [p["ref"]+"."+str(pin["number"]) for p in parts.values() for pin in p["pins"]]
    require(len(set(all_pins)) == len(all_pins) and len(set(no_connect)) == len(no_connect)
            and set(no_connect) <= set(all_pins), "引脚重复或 NC 脚号无效")
    def xy(p):
        return p["x"], p["y"]
    # Connectivity follows wire groups. Distinct groups touching at a junction
    # are ambiguous in EDA, so reject that case rather than assuming a merge.
    ends = {}
    zero_groups = set()
    wire_nets = layout.get("wireNets", [""] * len(layout["wires"]))
    require(len(wire_nets) == len(layout["wires"]) and
            all(isinstance(n, str) for n in wire_nets), "导线网名数量不符")
    for i, group in enumerate(layout["wires"]):
        require(group, "导线组为空")
        graph = {}
        for x,y,u,v in group:
            a,b = (x,y),(u,v)
            require(x == u or y == v, "非正交导线")
            if a == b:
                require(len(group) == 1, "零长度导线组含有多余线段")
                require(ends.setdefault(a, i) == i, "不同导线组共享端点")
                graph.setdefault(a,set())
                zero_groups.add(i)
                continue
            for start, end in [(a,b),(b,a)]:
                require(ends.setdefault(start, i) == i, "不同导线组共享端点")
                graph.setdefault(start,set()).add(end)
        seen, todo = set(), [next(iter(graph))]
        while todo:
            node = todo.pop()
            if node not in seen:
                seen.add(node)
                todo.extend(graph[node]-seen)
        require(len(graph) == len(seen), "同组导线不连续")
    terminals = {}
    for t in layout["terminals"]:
        require(xy(t) in ends, "端口未接线 "+t["net"])
        group = ends[xy(t)]
        require(terminals.setdefault(group,t["net"]) == t["net"], "端口短接")
        require(not wire_nets[group] or wire_nets[group] == t["net"], "端口与导线网名不符")
    actual = {}
    zero_pins = set()
    for ref,p in parts.items():
        if "symbolCopy" in p:
            validate_symbol_copy(p)
        require(p["lcsc"] == bom[ref]["立创编号"] and p.get("mpn", p["name"]) == bom[ref]["型号"]
                and p["footprint"] and p["pins"], "器件或封装不一致 "+ref)
        for pin in p["pins"]:
            key = ref+"."+str(pin["number"])
            if key in no_connect:
                require(xy(pin) not in ends, "NC 引脚接线 "+key)
                continue
            require(xy(pin) in ends, "引脚未接线 "+key)
            group = ends[xy(pin)]
            if group in zero_groups:
                zero_pins.add(group)
            net = terminals.get(group) or wire_nets[group] or group
            actual.setdefault(net,[]).append(key)
    require(all(i in terminals and i in zero_pins for i in zero_groups), "零长度组未连接引脚与网络符号")
    def signatures(nets):
        named = set(terminals.values()) | {n for n in wire_nets if n}
        return sorted((name if name in named else "", sorted(pins)) for name,pins in nets.items())
    require(signatures(actual) == signatures(layout["nets"]), "布线与网表不符")


def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS modules(
       model TEXT COLLATE NOCASE NOT NULL, variant TEXT COLLATE NOCASE NOT NULL,
       version INTEGER NOT NULL, sha256 TEXT NOT NULL UNIQUE,
       approved_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, payload BLOB NOT NULL,
       PRIMARY KEY(model,variant,version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS drawing_preferences(
       name TEXT PRIMARY KEY NOT NULL, preference TEXT NOT NULL)""")
    return db


def drawing_preferences(db):
    return dict(db.execute("SELECT name, preference FROM drawing_preferences ORDER BY name"))


def matching_modules(db, models, keyword=None):
    """Scan once for all model names, including exact manufacturer aliases."""
    requested = {model.casefold() for model in models}
    for row in db.execute("SELECT * FROM modules ORDER BY model,variant,version DESC"):
        require(digest(row["payload"]) == row["sha256"], "数据库内容校验失败")
        m = json.loads(row["payload"])
        anchor = next(p for p in m["layout"]["components"] if p["ref"] == m["layout"]["anchor"])
        mpn = anchor.get("mpn", anchor["name"])
        if requested and requested.isdisjoint((m["model"].casefold(), mpn.casefold())):
            continue
        scene = m.get("scenario")
        if keyword and (not scene or keyword.casefold() not in scene["function"].casefold()):
            continue
        summary = dict(model=m["model"], mpn=mpn, variant=m["variant"], version=row["version"],
                       scenario=scene, notes=m["notes"] if not scene else "")
        yield summary, m, row["sha256"]


def scenarios(db, model=None, keyword=None):
    """Search positive use cases only. Results always require an explicit variant."""
    for summary, _, _ in matching_modules(db, [model] if model else [], keyword):
        yield summary


def lookup(db, models, folder=None):
    """Read all review context, even when no requested model has been approved."""
    matches, found = [], set()
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=False)
    for row, module, sha in matching_modules(db, models):
        found.update((row["model"].casefold(), row["mpn"].casefold()))
        layout = module["layout"]
        row.update(notes=module["notes"], parts=len(layout["components"]), sha256=sha,
                   warnings=Counter(d["rule"] for d in layout["drc"] if d["type"] == "warn"))
        copies = {p["ref"]:p["symbolCopy"]["deviceName"] for p in layout["components"] if p.get("symbolCopy")}
        if copies:
            row["symbolCopies"] = copies
        if layout.get("noConnect"):
            row["noConnect"] = layout["noConnect"]
        if folder is not None:
            preview = folder / (sha + ".png")
            with preview.open("xb") as stream:
                stream.write(base64.b64decode(module["preview"], validate=True))
            row["preview"] = str(preview)
        matches.append(row)
    return dict(matches=matches, missing=[m for m in models if m.casefold() not in found],
                preferences=drawing_preferences(db))


def accept(db, m, confirmed):
    data = encode(m)
    sha = digest(data)
    require(sha == confirmed, "候选内容已改变，需重新确认")
    validate(m)
    key = m["model"],m["variant"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT version FROM modules WHERE sha256=?", (sha,)).fetchone()
        if existing:
            return existing[0]
        revision = db.execute("SELECT coalesce(max(version),0)+1 FROM modules WHERE model=? AND variant=?",key).fetchone()[0]
        db.execute("INSERT INTO modules(model,variant,version,sha256,payload) VALUES(?,?,?,?,?)", (*key,revision,sha,data))
    return revision


def fetch(db, model, variant, version=None):
    row = db.execute("""SELECT * FROM modules WHERE model=? AND variant=?
                     AND (? IS NULL OR version=?) ORDER BY version DESC LIMIT 1""",
                     (model,variant,version,version)).fetchone()
    require(row is not None, "没有对应的已确认版本")
    require(digest(row["payload"]) == row["sha256"],"数据库内容校验失败")
    m = json.loads(row["payload"])
    validate(m)
    return m,row["version"]


def plan(m, x, y, used):
    mapping = place_layout(m, x, y, used)
    validate(m)
    return mapping


def place_layout(m, x, y, used):
    # All positions are relative to the reference component until this point.
    layout = m["layout"]
    occupied = {r.upper() for r in used}
    refs = {p["ref"] for p in layout["components"]}
    reserved = occupied | {r.upper() for r in refs}
    mapping = {}
    def move(p):
        p["x"] += x
        p["y"] += y
    for p in layout["components"]:
        ref = p["ref"]
        chosen = ref
        if ref.upper() in occupied:
            prefix = re.fullmatch(r"([A-Za-z]+)\d+",ref).group(1)
            i = 1
            while (prefix+str(i)).upper() in reserved:
                i += 1
            chosen = prefix+str(i)
        mapping[ref] = chosen
        reserved.add(chosen.upper())
        p["ref"] = chosen
        move(p)
        for obj in p["attributes"]+p["pins"]:
            move(obj)
    layout["anchor"] = mapping[layout["anchor"]]
    for t in layout["terminals"]+layout["texts"]:
        move(t)
        if t.get("nameAt"):
            t["nameAt"][0] += x
            t["nameAt"][1] += y
    for group in layout["wires"]:
        for seg in group:
            seg[:] = [v + (x if i%2 == 0 else y) for i,v in enumerate(seg)]
    for at in layout.get("labelAt", []):
        if at is not None:
            at[0] += x
            at[1] += y
    if "noConnect" in layout:
        layout["noConnect"] = [mapping[r]+"."+num for r,num in
                               (key.split(".",1) for key in layout["noConnect"])]
    for pins in layout["nets"].values():
        pins[:] = [mapping[a]+"."+b for a,b in (p.split(".",1) for p in pins)]
    for row in m["bom"]:
        row["位号"] = mapping[row["位号"]]
    return mapping


def extract(db, model, variant, version, at, used):
    module, version = fetch(db, model, variant, version)
    sha = digest(encode(module))
    refs = plan(module, *at, used)
    preview = base64.b64decode(module.pop("preview"))
    module.update(version=version, refMap=refs, sha256=sha)
    preferences = drawing_preferences(db)
    if preferences:
        module["drawingPreferences"] = preferences
    return module, preview


def candidate_path(db_path, model, candidate):
    """Group review files by model, preserving explicit exports outside review."""
    path = Path(candidate)
    review = (db_path.parent / "review").resolve()
    parent = path.parent.resolve()
    if path.parent != Path(".") and parent != review and review not in parent.parents:
        return path
    require(model.strip() == model and model and not model.endswith(".")
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]', model), "型号不能用作审核目录名")
    folder = review / model
    require(folder.resolve() == folder, "审核目录不能指向其他位置")
    require(path.parent == Path(".") or parent in (review, folder), "候选目录与芯片型号不符")
    return folder / path.name


def save_candidate(path, data, preview, bom):
    """Keep the exact input bytes with this revision, writing the JSON last."""
    attachments = {path.with_suffix(".png"): preview,
                   path.with_name(path.stem + "-BOM.csv"): bom}
    require(path not in attachments and not path.exists(), f"候选文件名冲突 {path}")
    pending = {}
    for target, content in attachments.items():
        if target.exists():
            require(target.read_bytes() == content, f"审核文件已存在且内容不同 {target}")
        else:
            pending[target] = content
    path.parent.mkdir(parents=True, exist_ok=True)
    pending[path] = data
    for target, content in pending.items():
        with target.open("xb") as stream:
            stream.write(content)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=DEFAULT)
    sub = ap.add_subparsers(dest="command",required=True)
    ls = sub.add_parser("list")
    ls.add_argument("model", nargs="?")
    scenes = sub.add_parser("scenes", help="查阅已验收用途、条件及改型边界")
    scenes.add_argument("model", nargs="?", help="归档型号或完整厂商型号")
    scenes.add_argument("--function", help="用途关键词，只筛选有明确记录的场景")
    search = sub.add_parser("lookup", help="一次查询多个型号、已知警告和绘图偏好")
    search.add_argument("models", nargs="+", help="归档型号或完整厂商型号")
    search.add_argument("--out", type=Path, help="将验收版预览保存到新目录")
    prefs = sub.add_parser("preferences", help="查看本地绘图偏好")
    prefs.add_argument("--set", dest="changes", nargs=2, action="append",
                       metavar=("NAME", "PREFERENCE"), help="新增或更新本人指定的偏好，可重复")
    stage = sub.add_parser("stage")
    for arg in ("model","variant","layout","bom","preview"):
        stage.add_argument(arg)
    stage.add_argument("candidate", help="候选文件名，默认保存到数据库旁的 review/<型号>/")
    stage.add_argument("--notes",required=True)
    stage.add_argument("--scenario", type=Path, help="用途、条件和改型边界 JSON")
    approve = sub.add_parser("approve")
    approve.add_argument("candidate")
    approve.add_argument("--confirmed-sha256",required=True)
    pull = sub.add_parser("pull")
    pull.add_argument("model")
    pull.add_argument("variant")
    pull.add_argument("folder",type=Path)
    pull.add_argument("--version",type=int)
    pull.add_argument("--at",type=int,nargs=2,default=[0,0])
    pull.add_argument("--used",nargs="*",default=[])
    args = ap.parse_args()
    if args.command == "stage":
        bom_bytes = Path(args.bom).read_bytes()
        preview = Path(args.preview).read_bytes()
        bom = list(csv.DictReader(io.StringIO(bom_bytes.decode("utf-8-sig"), newline="")))
        m = dict(model=args.model,variant=args.variant,notes=args.notes,bom=bom,layout=read(args.layout),
                 preview=base64.b64encode(preview).decode("ascii"))
        if args.scenario:
            m["scenario"] = read(args.scenario)
        validate(m)
        data = encode(m)
        path = candidate_path(args.db, args.model, args.candidate)
        save_candidate(path, data, preview, bom_bytes)
        print("候选文件",path)
        print("待确认",digest(data))
        return
    if args.command == "lookup":
        db = sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
    else:
        db = connect(args.db)
    try:
        if args.command == "approve":
            m = read(args.candidate)
            rev = accept(db,m,args.confirmed_sha256)
            print("已确认",m["model"],m["variant"],"v"+str(rev))
        elif args.command == "preferences":
            if args.changes:
                with db:
                    for name, preference in args.changes:
                        require(name.strip() and preference.strip(), "偏好名称和内容不能为空")
                        db.execute("""INSERT INTO drawing_preferences(name, preference) VALUES(?, ?)
                                   ON CONFLICT(name) DO UPDATE SET preference=excluded.preference""",
                                   (name.strip(), preference.strip()))
            print(json.dumps(drawing_preferences(db), ensure_ascii=False, indent=2))
        elif args.command == "scenes":
            print(json.dumps(list(scenarios(db, args.model, args.function)), ensure_ascii=False, indent=2))
        elif args.command == "lookup":
            print(json.dumps(lookup(db, args.models, args.out), ensure_ascii=False))
        elif args.command == "list":
            for row in db.execute("""SELECT model,variant,version,approved_utc,sha256 FROM modules
                               WHERE ? IS NULL OR model=? ORDER BY model,variant,version DESC""",
                               (args.model,args.model)):
                print(*row)
        else:
            m,preview = extract(db,args.model,args.variant,args.version,args.at,args.used)
            args.folder.mkdir(parents=True,exist_ok=False)
            (args.folder/"approved-preview.png").write_bytes(preview)
            (args.folder/"plan.json").write_text(json.dumps(m,indent=2,ensure_ascii=False),encoding="utf-8")
            print("已提取",m["model"],m["variant"],"v"+str(m["version"]),args.folder,m["refMap"])
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError,KeyError,OSError,sqlite3.Error) as e:
        raise SystemExit(str(e))
