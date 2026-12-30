"""Review a read-only library snapshot. One claim per version, including on timeouts."""
from pathlib import Path
from types import SimpleNamespace
import json
import re
import shutil
import tempfile

from . import ROOT
import batch
import eda_tools

HERE=Path(__file__).parent


def script(name):
    return (HERE/name).read_text(encoding="utf8")


def sessions():
    exe=shutil.which("lceda-pro")
    if not exe:
        raise ValueError("未找到嘉立创专业版 CLI")
    return [s["sessionId"] for s in eda_tools.query(exe,"session","list") if s["status"]=="alive"]


def client(session):
    if not re.fullmatch("[0-9a-zA-Z-]{1,80}",session):
        raise ValueError("请选择活动会话")
    exe,edition,build=batch.checked_client(SimpleNamespace(cli="lceda-pro",session=session),with_version=True)
    return exe,edition+"-"+build


def invoke(exe,session,code):
    folder=ROOT/"tmp"/"component-agent"
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        file=Path(temp)/"library.js"
        file.write_text(code,encoding="utf8")
        return eda_tools.query(exe,"invoke","--session",session,"--code-file",file.as_posix(),
                               "--timeout","90000",timeout=100)


def identity(part):
    return {k:part[k] for k in ("id","part","model","package","code","vendor")}


def tag(review):
    return eda_tools.digest([review,script("inspect.js"),script("create.js")])[:10].upper()


def inspect(store,pid,session):
    data=identity(store.get(pid))
    exe,build=client(session)
    src=script("inspect.js")+"\nreturn await inspect("+json.dumps(data)+");"
    snap=invoke(exe,session,src)
    if not snap.get("target") or not snap["geom"]["pads"] or not snap["geom"]["pins"]:
        raise ValueError("未获得个人库、符号或封装的完整信息")
    review=dict(input=data,session=session,build=build,snapshot=snap)
    version=tag(review)
    with store.connect() as db:
        db.execute("""INSERT OR IGNORE INTO copies(part_id,version,state,review)
                      VALUES(?,?,'review',?)""",(pid,version,json.dumps(review)))
        row=db.execute("SELECT id FROM copies WHERE part_id=? AND version=?",(pid,version)).fetchone()
    return present(store,pid,row[0])


def present(store,pid,cid):
    with store.connect() as db:
        r=db.execute("SELECT * FROM copies WHERE id=? AND part_id=?",(cid,pid)).fetchone()
    if not r:
        raise ValueError("没有该器件的核对记录")
    review=json.loads(r["review"])
    snap=review["snapshot"]
    geom=snap["geom"]
    state=r["state"]
    if state=="review" and (tag(review)!=r["version"] or identity(store.get(pid))!=review["input"]):
        state="stale"
    return dict(id=cid,version=r["version"],state=state,code=snap["code"],part=snap["part"],maker=snap["maker"],
                name=snap["part"]+"_REF_"+r["version"],package=snap["footprint"]["name"],
                target=snap["target"],session=review["session"],build=review["build"],
                pins=geom["pins"],pads=geom["pads"],body=geom["body"],extent=geom["extent"],
                action="确认创建 "+r["version"] if state=="review" else None)


def create(store,pid,cid,reply):
    with store.connect() as db:
        row=db.execute("SELECT * FROM copies WHERE id=? AND part_id=?",(cid,pid)).fetchone()
    if not row or row["state"]!="review" or reply!="确认创建 "+row["version"]:
        raise ValueError("需本人明确确认本版，已执行或结果未明的创建任务不能重试")
    review=json.loads(row["review"])
    version=tag(review)
    if row["version"]!=version or identity(store.get(pid))!=review["input"]:
        raise ValueError("核对资料已变化，请重新预览")
    exe,build=client(review["session"])
    if build!=review["build"]:
        raise ValueError("嘉立创版本已变，请重新预览")
    code=script("inspect.js")+"\n"+script("create.js")+"\nreturn await createPersonal(JSON.parse("+json.dumps(row["review"])+"),"+json.dumps(version)+");"
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if identity(store.get(pid))!=review["input"]:
            raise ValueError("资料已改变")
        prior=db.execute("""SELECT id FROM copies WHERE id<>? AND part_id=? AND state IN ('started','created','uncertain')
            AND json_extract(review,'$.snapshot.target')=?""",(cid,pid,review["snapshot"]["target"])).fetchone()
        if prior:
            raise ValueError("该个人库已有创建记录，请核对库内器件，避免重复")
        if not db.execute("UPDATE copies SET state='started' WHERE id=? AND state='review'",(cid,)).rowcount:
            raise ValueError("创建任务已经开始")
    try:
        bound=invoke(exe,review["session"],code)
        if (not bound["deviceUuid"] or not bound["symbolUuid"] or not bound["footprintUuid"] or
            bound["libraryUuid"]!=review["snapshot"]["target"] or bound["footprintLibraryUuid"]!=bound["libraryUuid"]
            or bound["deviceName"]!=review["snapshot"]["part"]+"_REF_"+version):
            raise ValueError("创建结果不完整")
    except Exception as exc:
        with store.connect() as db:
            db.execute("UPDATE copies SET state='uncertain' WHERE id=?",(cid,))
        raise ValueError("请先回读个人库，可能有部分副本，不能重复提交。"+str(exc)[:240]) from None
    with store.connect() as db:
        db.execute("UPDATE copies SET state='created',binding=? WHERE id=?",(json.dumps(bound),cid))
    return present(store,pid,cid)
