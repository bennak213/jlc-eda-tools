"""Local, independent PDF and figure archive. No EDA writes or approval path."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from reference_sources import model_key

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "local-library/references.sqlite3"
SCHEMA = """
CREATE TABLE IF NOT EXISTS pdfs(
    sha TEXT PRIMARY KEY, data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS refs(
    id INTEGER PRIMARY KEY, model TEXT NOT NULL, vendor TEXT NOT NULL,
    part TEXT NOT NULL, package TEXT NOT NULL, kind TEXT NOT NULL,
    board TEXT NOT NULL, source TEXT NOT NULL, revision TEXT NOT NULL,
    sha TEXT NOT NULL REFERENCES pdfs(sha), metadata TEXT NOT NULL,
    report TEXT NOT NULL, signature TEXT NOT NULL UNIQUE,
    added_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_refs_model ON refs(model, vendor, board);
CREATE INDEX IF NOT EXISTS idx_refs_part ON refs(part);
CREATE TABLE IF NOT EXISTS crops(
    reference INTEGER NOT NULL REFERENCES refs(id), page INTEGER NOT NULL,
    digest TEXT NOT NULL, png BLOB NOT NULL, PRIMARY KEY(reference,page)
);
"""
KEYS = ("model","vendor","part","package","kind","board","source","revision","sha")


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@contextmanager
def connect(path, write=False):
    path = Path(path).resolve()
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path.as_uri()+("?mode=rwc" if write else "?mode=ro"),
                                 uri=True, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables and not {"pdfs","refs","crops"} <= tables:
            raise ValueError("参考库路径指向其他数据库，已停止")
        if write:
            conn.executescript(SCHEMA)
        with conn:
            yield conn


def mentions(pages, name):
    # Prevent a shorter base string from matching a different product such as TPS552882.
    pattern = re.compile(r"(?<![A-Z0-9])" + re.escape(name.upper()) + r"(?![A-Z0-9])", re.I)
    return any(pattern.search(s) for s in pages)


def metadata(pages, model, *, source, vendor="", part="", package="", board="", kind="datasheet",
             revision="", conditions="", notes=""):
    model = model_key(model)
    part = model_key(part) if part else ""
    board = model_key(board) if board else ""
    if board and not mentions(pages, board):
        raise ValueError("PDF 正文未检出指定板号 " + board)
    if not mentions(pages, model):
        raise ValueError("PDF 正文未检出完整型号 " + model + "，请核对基础型号或 OCR")
    header = "\n".join(pages[:2])
    if not revision:
        found = re.search(r'\b(?:SLV[A-Z0-9]{4,7}|REV[._ ]*\d+(?:\.\d+)+|V\d+(?:\.\d+)*)\b', header, re.I)
        revision = found[0] if found else ""
    return dict(model=model, vendor=vendor.upper(), part=part, package=package.upper(), kind=kind,
                board=board, source=source, revision=revision, conditions=conditions, notes=notes,
                partMentioned=bool(part and mentions(pages, part)),
                packageMentioned=bool(package and mentions(pages, package)),
                reviewRequired=True)


def signature(meta, report):
    stable = {k: v for k, v in report.items() if k not in ("textCacheHit","ocr","source")}
    return sha256(encode([meta, stable]).encode("utf8")).hexdigest()


def save(path, data, meta, info, images):
    if sha256(data).hexdigest() != info["sha256"] or not info["candidates"]:
        raise ValueError("PDF 校验失败或没有可存储的候选图")
    meta = dict(meta,sha=info["sha256"])
    cards = []
    for row in info["candidates"]:
        content = images[row["image"]]
        digest = sha256(content).hexdigest()
        cards.append((row["page"], digest, content))
    report = dict(info, imageDigests={str(n): digest for n,digest,_ in cards})
    sig = signature(meta, report)
    with connect(path, True) as conn:
        conn.execute("INSERT OR IGNORE INTO pdfs VALUES (?,?)", (meta["sha"],data))
        conn.execute("""INSERT INTO refs(model,vendor,part,package,kind,board,source,revision,sha,
                       metadata,report,signature) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(signature) DO NOTHING""",
                     (*(meta[k] for k in KEYS),encode(meta),encode(report),sig))
        ref = conn.execute("SELECT id FROM refs WHERE signature=?",(sig,)).fetchone()[0]
        conn.executemany("INSERT OR IGNORE INTO crops VALUES (?,?,?,?)",
                         ((ref, n, digest, blob) for n,digest,blob in cards))
    return ref


def unpack(row):
    meta, info = json.loads(row["metadata"]), json.loads(row["report"])
    if signature(meta, info) != row["signature"] or any(meta[k] != row[k] for k in KEYS):
        raise ValueError("参考记录元数据校验失败")
    return meta, info


def find(path, model="", *, vendor="", board="", part="", package="", kind=""):
    if not path.exists():
        return []
    where, values = [], []
    if model:
        key = model_key(model)
        where.append("(model=? OR part=?)")
        values += [key,key]
    for name,value in (("vendor",vendor),("part",part),("package",package),("kind",kind)):
        if value:
            where.append(name+"=?")
            values.append(value if name == "kind" else value.upper())
    if board:
        where.append("(kind='datasheet' OR board=?)")
        values.append(board.upper())
    sql = "SELECT * FROM refs" + (" WHERE "+" AND ".join(where) if where else "")
    with connect(path) as c:
        result = []
        for row in c.execute(sql+" ORDER BY id DESC", values):
            meta, info = unpack(row)
            result.append(dict(id=row["id"], **meta, addedUtc=row["added_utc"],
                               candidates=info["candidates"], sections=info["sections"]))
        return result


def export(path, ref, folder, *, pdf=False, top=3):
    with connect(path) as c:
        row = c.execute("SELECT * FROM refs WHERE id=?",(ref,)).fetchone()
        if not row:
            raise ValueError("未找到参考记录")
        meta, info = unpack(row)
        files = {}
        for card in info["candidates"][:top]:
            n = card["page"]
            image = c.execute("SELECT png,digest FROM crops WHERE reference=? AND page=?",(ref,n)).fetchone()
            if not image or sha256(image[0]).hexdigest() != image[1] or image[1] != info["imageDigests"][str(n)]:
                raise ValueError("参考图校验失败")
            files[f"circuit-{n}.png"] = image[0]
        if pdf:
            blob = c.execute("SELECT data FROM pdfs WHERE sha=?",(meta["sha"],)).fetchone()
            if not blob or sha256(blob[0]).hexdigest() != meta["sha"]:
                raise ValueError("参考 PDF 校验失败")
            files["source.pdf"] = blob[0]
        files["reference.json"] = json.dumps(dict(id=ref, **meta, report=info),ensure_ascii=False,
                                              indent=2).encode("utf8")
    folder.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        (folder/name).write_bytes(content)
    return {k:str(folder/k) for k in files}
