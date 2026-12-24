"""Local EDA tracing archive. No editor writes and no link to the approval database."""
import argparse
import base64
import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

DB = Path(__file__).resolve().parents[3] / "local-library" / "traces.sqlite3"
SCHEMA = """
CREATE TABLE IF NOT EXISTS traces(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, model TEXT NOT NULL,
  captured_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  sha256 TEXT NOT NULL UNIQUE, layout TEXT NOT NULL CHECK(json_valid(layout)),
  snapshot TEXT NOT NULL CHECK(json_valid(snapshot)), source TEXT NOT NULL,
  reference_png BLOB NOT NULL, preview_png BLOB NOT NULL
);
CREATE VIEW IF NOT EXISTS parts AS
 SELECT t.id AS trace_id, p.value->>'ref' AS ref, p.value->>'mpn' AS mpn,
        p.value->>'lcsc' AS lcsc, p.value->>'value' AS value,
        p.value->>'footprint' AS footprint, p.value->>'x' AS dx, p.value->>'y' AS dy,
        p.value->>'rotation' AS rotation
 FROM traces t, json_each(t.layout,'$.components') p;
CREATE VIEW IF NOT EXISTS pins AS
 SELECT t.id AS trace_id, p.value->>'ref' AS ref, pin.value->>'number' AS number,
        pin.value->>'name' AS name, pin.value->>'net' AS net,
        pin.value->>'x' AS dx, pin.value->>'y' AS dy
 FROM traces t, json_each(t.layout,'$.components') p, json_each(p.value,'$.pins') pin;
CREATE VIEW IF NOT EXISTS wires AS
 SELECT t.id AS trace_id, w.key AS group_id, w.value->>'label' AS label,
        w.value->>'net' AS net, w.value->>'segments' AS segments
 FROM traces t, json_each(t.layout,'$.wires') w;
"""


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def checksum(*fields):
    h = hashlib.sha256()
    for field in fields:
        data = field.encode("utf-8") if isinstance(field, str) else field
        h.update(hashlib.sha256(data).digest())
    return h.hexdigest()


def check_frame(d, count):
    frame = d.get("frame") or {}
    if len(d["rectangles"]) != 1 or not 1 <= frame.get("index", 0) <= frame.get("total", 0):
        raise ValueError("缺少独立的图框或编号无效")
    r = d["rectangles"][0]
    left, top = r["topLeftX"], r["topLeftY"]
    right, bottom = left + r["width"], top - r["height"]
    bounds = dict(minX=left, minY=bottom, maxX=right, maxY=top)
    if (r.get("rotation") or right <= left or top <= bottom or frame.get("bounds") != bounds
            or count != frame.get("capturedPartCount") or not 0 < count <= frame.get("pagePartCount", 0)):
        raise ValueError("图框坐标或器件数量不符")

    def check(x, y):
        if not (left <= x <= right and bottom <= y <= top):
            raise ValueError("记录含有图框之外的图元")

    objects = d["objects"] + d["wires"]
    roots = {o["primitiveId"] for o in objects + d["texts"] + [r]}
    if (not d["attrs"].keys() <= roots or
            any(e["primitiveId"] not in roots and not
                (e["type"] == "NetLabel" and e.get("parentId") in roots) for e in d["elements"])):
        raise ValueError("图框混入无关的属性或图元")
    for o in d["objects"] + d["texts"]:
        check(o["x"], o["y"])
    for attrs in d["attrs"].values():
        for a in attrs:
            if (a.get("valueVisible") or a.get("keyVisible")) and a.get("value"):
                check(a["x"], a["y"])
    for pins in d["pins"].values():
        for pin in pins:
            check(pin["x"], pin["y"])
            box = pin.get("bodyBBox")
            if box:
                check(box["minX"], box["minY"])
                check(box["maxX"], box["maxY"])
    for wire in d["wires"]:
        for x, y in zip(*[iter(wire["line"])]*2):
            check(x, y)
    # Older frame records deliberately contain page source. Never relabel it
    # as a frame excerpt, and reject foreign records in new excerpts.
    if d.get("sourceScope") == "frame":
        parents = roots | {p["pinId"] for pins in d["pins"].values() for p in pins}
        wire_ids = {w["primitiveId"] for w in d["wires"]}
        seen, groups = set(), set()
        for line in d["source"].splitlines():
            head, payload = line.split("||", 1)
            head, payload = json.loads(head), json.loads(payload.removesuffix("|"))
            if head["type"] == "ATTR" and payload["parentId"] in parents:
                continue
            if head["type"] == "LINE" and payload["lineGroup"] in wire_ids:
                groups.add(payload["lineGroup"])
            elif head.get("id") in roots:
                seen.add(head["id"])
            else:
                raise ValueError("源码片段包含框外图元")
        if seen != roots or groups != wire_ids:
            raise ValueError("源码片段缺少图元或线段")


def layout_for(d, anchor, title, notes):
    parts = [o for o in d["objects"] if o["componentType"] == "part"]
    refs = {p["designator"]: p for p in parts}
    netlist = {c["props"]["Designator"]: c for c in d["netlist"]}
    if (anchor not in refs or refs.keys() != netlist.keys() or len(refs) != len(parts)
            or len(netlist) != len(d["netlist"]) or refs.keys() != d["pins"].keys()):
        raise ValueError("锚点、位号或网表不匹配")
    if d.get("scope") == "frame":
        check_frame(d, len(parts))
    x, y = refs[anchor]["x"], refs[anchor]["y"]
    elements = {e["primitiveId"]: e for e in d["elements"]}
    for o in d["objects"] + d["texts"] + d["rectangles"] + d["wires"]:
        key = o["primitiveId"]
        # Region queries omit the short-circuit symbol even though the source includes it.
        if key not in d["source"] or (key not in elements and o.get("componentType") != "short_symbol"):
            raise ValueError(f"图元未在源码或预览区域中找到 {key}")

    def position(o):
        return dict(x=o["x"]-x, y=o["y"]-y, rotation=o.get("rotation") or 0)

    def attributes(o):
        return [{**a, **position(a)} for a in d["attrs"][o["primitiveId"]]
                if a.get("keyVisible") or a.get("valueVisible")]

    components = []
    for ref, obj in refs.items():
        props = netlist[ref]["props"]
        pins = {str(p["number"]): p for p in netlist[ref]["pinInfoMap"].values()}
        geom = d["pins"][ref]
        if (obj["uniqueId"] != props["Unique ID"] or len(geom) != len(pins)
                or {str(p["pinNumber"]) for p in geom} != pins.keys()):
            raise ValueError(f"实例或引脚不匹配 {ref}")
        components.append(dict(ref=ref, **position(obj), mirror=obj["mirror"],
            mpn=props.get("Manufacturer Part") or props["DeviceName"], lcsc=props.get("Supplier Part"),
            value=props.get("Value"), footprint=obj["footprint"]["name"], symbol=obj["symbol"]["name"],
            attributes=attributes(obj), pins=[dict(number=p["pinNumber"], name=p["pinName"],
                x=p["x"]-x, y=p["y"]-y, net=pins[str(p["pinNumber"])]["net"]) for p in geom]))
    wires = []
    for w in d["wires"]:
        line = w["line"]
        if not line or len(line) % 4:
            raise ValueError("导线格式不匹配")
        segments = [[a-x, b-y, c-x, e-y] for a,b,c,e in zip(*[iter(line)]*4)]
        wires.append(dict(label=w.get("net"), net=elements[w["primitiveId"]].get("net"),
                          segments=segments, attributes=attributes(w)))
    symbols = [dict(kind=o["componentType"], name=o["component"]["name"], net=o.get("net"),
                    **position(o), mirror=o["mirror"], attributes=attributes(o))
               for o in d["objects"] if o["componentType"] != "part"]
    layout = dict(format="trace-v1", title=title, location=d["location"], anchor=anchor, notes=notes,
                  origin=[x,y], units="10 mil, +X right, +Y up", components=components,
                  symbols=symbols, wires=wires, texts=[{**t, **position(t)} for t in d["texts"]],
                  rectangles=[{**r, "topLeftX":r["topLeftX"]-x, "topLeftY":r["topLeftY"]-y}
                              for r in d["rectangles"]])
    # Optional provenance for captures made after frame-scoped tracing was added.
    # Do not add defaults here: legacy snapshots must keep reproducing their original checksum.
    for key in ("scope", "frame", "sourceScope"):
        if key in d:
            layout[key] = d[key]
    return layout


def capture(args):
    """Read one module page or one verified frame into a new directory, without opening a DB."""
    listing = getattr(args, "command", None) == "frames"
    if not listing and args.out.exists():
        raise ValueError("请为采集结果指定一个新目录")
    target = {key: getattr(args, key) for key in ("project", "board", "schematic", "page")}
    options = dict(target=target)
    if listing:
        options["listFrames"] = True
    elif not args.refs and getattr(args, "frame", None) is None:
        raise ValueError("请指定 --frame 编号或用 --refs 提供整页位号清单")
    if getattr(args, "refs", None):
        options["refs"] = args.refs
    if getattr(args, "frame", None) is not None:
        if args.frame < 1 or args.region:
            raise ValueError("图框编号从 1 开始，按框采集不再指定 --region")
        options["frame"] = args.frame
    if getattr(args, "region", None):
        options["region"] = dict(zip(("minX", "minY", "maxX", "maxY"), args.region))
    script = Path(__file__).with_name("trace-page.js")
    # Keep the CLI arguments ASCII for non-UTF-8 Windows consoles.
    command = [args.cli, "invoke", "--session", args.session, "--code-file", script.as_posix(),
               "--args", json.dumps(options), "--timeout", "90000"]
    result = subprocess.run(command, capture_output=True, timeout=105)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout).decode("utf-8", errors="replace")[:500])
    response = json.loads(result.stdout.decode("utf-8-sig"))
    if not response.get("ok"):
        raise ValueError(str(response.get("error", "EDA 采集失败"))[:500])
    data = response["value"]
    if listing:
        if data.get("target") != target or not isinstance(data.get("frames"), list):
            raise ValueError("返回的图框清单与目标不符")
        print(encode(data))
        return
    loc = data["location"]
    if (loc["projectName"], loc["board"], loc["schematicName"], loc["pageName"]) != (
            args.project, args.board, args.schematic, args.page):
        raise ValueError("EDA 返回的图页与目标不符")
    if "frame" in options and (data.get("scope") != "frame" or
                               (data.get("frame") or {}).get("index") != options["frame"]):
        raise ValueError("返回的采集范围与所选图框不符")
    if "refs" in options and sorted(options["refs"]) != sorted(data["pins"]):
        raise ValueError("返回的位号与清单不符")
    anchor = args.refs[0] if getattr(args, "refs", None) else next(
        obj["designator"] for obj in data["objects"] if obj.get("componentType") == "part")
    layout = layout_for(data, anchor, "", "")
    png = base64.b64decode(data["png"], validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("未取得 PNG 预览")
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "capture.json").write_bytes(result.stdout)
    (args.out / "preview.png").write_bytes(png)
    summary = dict(out=str(args.out), target=target,
                   components={p["ref"]:p["mpn"] for p in layout["components"]},
                   pins=sum(len(p["pins"]) for p in layout["components"]),
                   wires=len(layout["wires"]), scope=layout.get("scope", "page"))
    if layout.get("frame"):
        summary["frame"] = layout["frame"]
    print(encode(summary))


def add(args):
    response = json.loads(args.capture.read_text(encoding="utf-8-sig"))
    if not response.get("ok") or response["value"]["format"] != 1:
        raise ValueError("需要 trace-page.js 成功返回的完整结果")
    data = response["value"]
    reference = args.reference.read_bytes()
    preview = base64.b64decode(data.pop("png"), validate=True)
    if not all(buf.startswith(b"\x89PNG\r\n\x1a\n") for buf in (reference, preview)):
        raise ValueError("原图和预览须为 PNG")
    layout = layout_for(data, args.anchor, args.title, args.notes)
    model = next(p["mpn"] for p in layout["components"] if p["ref"] == args.anchor)
    source = data.pop("source")
    fields = (args.title, model, encode(layout), encode(data), source, reference, preview)
    sha = checksum(*fields)
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB)) as db, db:
        db.executescript(SCHEMA)
        db.execute("""INSERT INTO traces(title,model,layout,snapshot,source,reference_png,preview_png,sha256)
                      VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(sha256) DO NOTHING""", (*fields, sha))
        trace_id = db.execute("SELECT id FROM traces WHERE sha256=?", (sha,)).fetchone()[0]
    print(encode(dict(id=trace_id, model=model, database=str(DB), sha256=sha)))


def read(args):
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if args.command == "list":
            rows = db.execute("""SELECT id,title,model,captured_utc,sha256 FROM traces t
                WHERE instr(lower(title || ' ' || model),lower(?)) OR EXISTS (
                    SELECT 1 FROM parts p WHERE p.trace_id=t.id AND
                    instr(lower(p.mpn || ' ' || coalesce(p.lcsc,'')),lower(?))) ORDER BY id""",
                              (args.query, args.query))
            print(encode([dict(r) for r in rows]))
            return
        row = db.execute("""SELECT title,model,layout,snapshot,source,reference_png,preview_png,sha256
                            FROM traces WHERE id=?""", (args.id,)).fetchone()
        if not row or checksum(*row[:-1]) != row["sha256"]:
            raise ValueError("没有该记录或校验失败")
        args.out.mkdir(parents=True, exist_ok=False)
        for key in ("layout", "snapshot"):
            text = json.dumps(json.loads(row[key]), ensure_ascii=False, indent=2)
            (args.out / (key+".json")).write_bytes(text.encode("utf-8"))
        source_name = "frame-source.txt" if json.loads(row["snapshot"]).get("sourceScope") == "frame" else "page-source.txt"
        (args.out / source_name).write_bytes(row["source"].encode("utf-8"))
        for name in ("reference", "preview"):
            (args.out / (name+".png")).write_bytes(row[name+"_png"])
        print(encode(dict(out=str(args.out), sha256=row["sha256"])))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="独立拓印库，保留原图和图页数据，不能批准入正式库")
    cmd = cli.add_subparsers(dest="command", required=True)
    target = argparse.ArgumentParser(add_help=False)
    target.add_argument("--cli", default="lceda-pro")
    for key in ("session", "project", "board", "schematic", "page"):
        target.add_argument("--"+key, required=True)
    cmd.add_parser("frames", parents=[target], help="只读列出目标页的图框编号、文字、边界和位号")
    shot = cmd.add_parser("capture", parents=[target], help="按名称只读采集整张单模块图页，或用 --frame 采集一个完整模块外框")
    shot.add_argument("out", type=Path)
    shot.add_argument("--refs", nargs="+", help="所选范围的全部器件位号，指定 --frame 时可自动读取")
    shot.add_argument("--frame", type=int, help="要拓印的图框编号（从 1 开始，按页面从上到下、从左到右排序）")
    shot.add_argument("--region", nargs=4, type=float, metavar=("MINX", "MINY", "MAXX", "MAXY"))
    add_parser = cmd.add_parser("add")
    add_parser.add_argument("capture", type=Path)
    add_parser.add_argument("reference", type=Path)
    add_parser.add_argument("--title", required=True)
    add_parser.add_argument("--anchor", required=True)
    add_parser.add_argument("--notes", default="")
    cmd.add_parser("list").add_argument("query", nargs="?", default="")
    export = cmd.add_parser("export")
    export.add_argument("id", type=int)
    export.add_argument("out", type=Path)
    options = cli.parse_args()
    try:
        {"capture": capture, "frames": capture, "add": add, "export": read, "list": read}[options.command](options)
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
