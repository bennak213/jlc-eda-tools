"""Local, versioned schematic modules. No network or EDA writes."""
import argparse
import base64
import csv
import hashlib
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
    parts = {p["ref"]: p for p in layout["components"]}
    bom = {b["位号"]: b for b in m["bom"]}
    require(parts.keys() == bom.keys() and len(parts) == len(layout["components"]) == len(m["bom"])
            and layout["anchor"] in parts, "BOM 位号不一致或重复")
    require(not any(d["type"] in ("error", "fatalError") for d in layout["drc"]), "仍有电气错误")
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
        group = ends[xy(t)]
        require(terminals.setdefault(group,t["net"]) == t["net"], "端口短接")
        require(not wire_nets[group] or wire_nets[group] == t["net"], "端口与导线网名不符")
    actual = {}
    zero_pins = set()
    for ref,p in parts.items():
        require(p["lcsc"] == bom[ref]["立创编号"] and p["name"] == bom[ref]["型号"]
                and p["footprint"] and p["pins"], "器件或封装不一致 "+ref)
        for pin in p["pins"]:
            group = ends[xy(pin)]
            if group in zero_groups:
                zero_pins.add(group)
            net = terminals.get(group) or wire_nets[group] or group
            actual.setdefault(net,[]).append(ref+"."+str(pin["number"]))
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
    return db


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
    for group in layout["wires"]:
        for seg in group:
            seg[:] = [v + (x if i%2 == 0 else y) for i,v in enumerate(seg)]
    for pins in layout["nets"].values():
        pins[:] = [mapping[a]+"."+b for a,b in (p.split(".",1) for p in pins)]
    for row in m["bom"]:
        row["位号"] = mapping[row["位号"]]
    validate(m)
    return mapping


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=DEFAULT)
    sub = ap.add_subparsers(dest="command",required=True)
    ls = sub.add_parser("list")
    ls.add_argument("model", nargs="?")
    stage = sub.add_parser("stage")
    for arg in ("model","variant","layout","bom","preview","candidate"):
        stage.add_argument(arg)
    stage.add_argument("--notes",required=True)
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
        with open(args.bom,encoding="utf-8-sig",newline="") as f:
            bom = list(csv.DictReader(f))
        m = dict(model=args.model,variant=args.variant,notes=args.notes,bom=bom,layout=read(args.layout),
                 preview=base64.b64encode(Path(args.preview).read_bytes()).decode("ascii"))
        validate(m)
        data = encode(m)
        path = Path(args.candidate)
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
        print("待确认",digest(data))
        return
    db = connect(args.db)
    try:
        if args.command == "approve":
            m = read(args.candidate)
            rev = accept(db,m,args.confirmed_sha256)
            print("已确认",m["model"],m["variant"],"v"+str(rev))
        elif args.command == "list":
            for row in db.execute("""SELECT model,variant,version,approved_utc,sha256 FROM modules
                               WHERE ? IS NULL OR model=? ORDER BY model,variant,version DESC""",
                               (args.model,args.model)):
                print(*row)
        else:
            m,rev = fetch(db,args.model,args.variant,args.version)
            refs = plan(m,*args.at,args.used)
            args.folder.mkdir(parents=True,exist_ok=False)
            (args.folder/"approved-preview.png").write_bytes(base64.b64decode(m.pop("preview")))
            m.update(version=rev,refMap=refs)
            (args.folder/"plan.json").write_text(json.dumps(m,indent=2,ensure_ascii=False),encoding="utf-8")
            print("已提取",m["model"],m["variant"],"v"+str(rev),args.folder,refs)
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError,KeyError,OSError,sqlite3.Error) as e:
        raise SystemExit(str(e))
