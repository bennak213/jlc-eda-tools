"""Per-workspace model preferences and validated draft cache. No project writes."""
from contextlib import closing
import base64
import ctypes
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
from urllib.parse import urlsplit

from library import require


def _protect(data,decode=False):
    if os.name!="nt":
        raise ValueError("仅 Windows 支持保存密钥，其他系统请用环境变量")
    class Blob(ctypes.Structure):
        _fields_=[("length",ctypes.c_uint32),("buffer",ctypes.c_void_p)]
    buf=ctypes.create_string_buffer(data)
    source=Blob(len(data),ctypes.addressof(buf))
    out=Blob()
    fn=ctypes.windll.crypt32.CryptUnprotectData if decode else ctypes.windll.crypt32.CryptProtectData
    if not fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(out)):
        raise ValueError("当前 Windows 用户无法处理密钥，请重新输入")
    try:
        return ctypes.string_at(out.buffer,out.length)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.buffer))


def location(store,name):
    folder=store.root/"ai-private"
    file=folder/name
    require(not folder.is_symlink() and not file.is_symlink() and
            file.resolve().is_relative_to(store.root.resolve()),"请使用当前元件库的本地配置")
    return file


def read(store):
    file=location(store,"settings.json")
    return json.loads(file.read_text("utf8")) if file.is_file() else {"source":"env","cache":True}


def endpoint(base,kind,model):
    require(isinstance(base,str) and isinstance(model,str) and kind in ("chat","messages"),"接口类型无效")
    base=base.strip().rstrip("/")
    model=model.strip()
    require(len(base)<=600 and not re.search(r"[\\\s?#]",base) and base.isascii(),"请填写不含参数的服务根地址")
    require(re.fullmatch(r"[^\x00-\x1f\x7f]{1,160}",model),"请填写模型名称")
    try:
        url=urlsplit(base)
        port=url.port
    except ValueError:
        raise ValueError("服务地址或端口不正确") from None
    require(url.hostname and "@" not in url.netloc and (url.scheme=="https" or
            (url.hostname in ("localhost","127.0.0.1","::1") and url.scheme=="http")),
            "远程模型须用 HTTPS，本机可用 http://127.0.0.1:端口")
    suffix="/chat/completions" if kind=="chat" else "/messages"
    if base.endswith(suffix):
        base=base[:-len(suffix)]
    if not urlsplit(base).path:
        base+="/v1"
    return dict(base=base,kind=kind,model=model,label=model+" · "+base+" · "+kind)


def environment():
    base=os.getenv("EDA_AI_BASE_URL","").strip()
    model=os.getenv("EDA_AI_MODEL","").strip()
    try:
        if base or model:
            return dict(**endpoint(base,"chat",model),secret=os.getenv("EDA_AI_KEY",""))
        base=os.getenv("ANTHROPIC_BASE_URL","").strip()
        if base and urlsplit(base).hostname in ("localhost","127.0.0.1","::1"):
            return dict(**endpoint(base,"messages",os.getenv("ANTHROPIC_MODEL","")),
                        secret=os.getenv("ANTHROPIC_AUTH_TOKEN",""),bearer=True)
    except ValueError:
        pass
    return None


def _sealed(base,kind,secret):
    data=json.dumps([base,kind,secret]).encode()
    return base64.b64encode(_protect(data)).decode("ascii")


def _unseal(cfg):
    if not cfg.get("sealed"):
        return ""
    try:
        base,kind,value=json.loads(_protect(base64.b64decode(cfg["sealed"],validate=True),True))
        require((base,kind)==(cfg["base"],cfg["kind"]),"密钥与地址不匹配")
        return value
    except (ValueError,TypeError):
        raise ValueError("密钥无法在当前账户或服务地址使用，请重新输入") from None


def active(store=None):
    cfg=read(store) if store is not None else {"source":"env"}
    if cfg["source"]=="env":
        return environment()
    if cfg["source"]=="off":
        return None
    return dict(**endpoint(cfg["base"],cfg["kind"],cfg["model"]),secret=_unseal(cfg))


def public(store):
    cfg=read(store)
    data=environment() if cfg["source"]=="env" else cfg
    data=data or {}
    return dict(source=cfg["source"],cache=cfg["cache"],count=count(store),
                kind=data.get("kind","chat"),base=data.get("base",""),model=data.get("model",""),
                hasKey=bool(data.get("secret") or data.get("sealed")))


def proposed(store,q):
    source=q.get("source")
    require(source in ("manual","env","off") and type(q.get("cache")) is bool,"请选择配置来源和缓存方式")
    if source=="off":
        return None
    if source=="env":
        return environment()
    out=endpoint(q.get("base"),q.get("kind"),q.get("model"))
    key=q.get("key","")
    require(isinstance(key,str) and re.fullmatch(r"[!-~]{0,4096}",key),"密钥格式有误")
    if not key and q.get("keep") is True:
        prev=read(store)
        require(prev["source"]=="manual" and (prev["base"],prev["kind"])==(out["base"],out["kind"]),
                "服务地址或协议已改变，请重新输入密钥，或选择不使用密钥")
        key=_unseal(prev)
    out["secret"]=key
    return out


def save(store,q):
    current=proposed(store,q)
    data=dict(source=q["source"],cache=q["cache"])
    if q["source"]=="manual":
        secret=current.pop("secret")
        data.update(current)
        if secret:
            data["sealed"]=_sealed(current["base"],current["kind"],secret)
    path=location(store,"settings.json")
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=path.parent,delete=False) as f:
        json.dump(data,f)
    os.replace(f.name,path)
    return public(store)


def cache_key(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def _db(store):
    path=location(store,"drafts.sqlite3")
    path.parent.mkdir(exist_ok=True)
    db=sqlite3.connect(path,timeout=8)
    db.execute("CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, created INTEGER NOT NULL, result TEXT NOT NULL)")
    return db


def count(store,*,clear=False):
    if not location(store,"drafts.sqlite3").exists():
        return 0
    with closing(_db(store)) as db,db:
        if clear:
            db.execute("DELETE FROM drafts")
        return db.execute("SELECT count(*) FROM drafts").fetchone()[0]


def get(store,key):
    if not location(store,"drafts.sqlite3").exists():
        return None
    with closing(_db(store)) as db:
        row=db.execute("SELECT result FROM drafts WHERE id=?",(key,)).fetchone()
        if row:
            return json.loads(row[0])


def put(store,key,result):
    with closing(_db(store)) as db,db:
        db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?,?)",(key,time.time_ns(),json.dumps(result)))
        db.execute("DELETE FROM drafts WHERE id IN (SELECT id FROM drafts ORDER BY created DESC LIMIT -1 OFFSET 500)")
