"""SQLite catalogue. Source PDFs and automatic captures stay in the reference archive."""
from contextlib import contextmanager, closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
from urllib.parse import urlsplit,quote

from . import ROOT, supplier
from .categories import checked, classify
import library
import reference_db as refs
import reference_pdf as pdf
import reference_sources as web

PDF_LOCK = threading.RLock()  # PyMuPDF must not process two documents concurrently.
SCHEMA = """
CREATE TABLE IF NOT EXISTS parts(
 id INTEGER PRIMARY KEY, model TEXT NOT NULL, part TEXT NOT NULL, vendor TEXT NOT NULL,
 package TEXT NOT NULL, code TEXT NOT NULL, note TEXT NOT NULL, supplier_package TEXT NOT NULL DEFAULT '',
 category TEXT NOT NULL DEFAULT 'other', specs TEXT NOT NULL DEFAULT '', updated TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(part,code));
CREATE TABLE IF NOT EXISTS docs(
 part_id INTEGER NOT NULL REFERENCES parts(id), ref INTEGER NOT NULL, url TEXT, UNIQUE(part_id,ref));
CREATE TABLE IF NOT EXISTS figures(
 id INTEGER PRIMARY KEY, part_id INTEGER NOT NULL REFERENCES parts(id), ref INTEGER NOT NULL,
 page INTEGER NOT NULL, title TEXT NOT NULL, box TEXT NOT NULL, manual INTEGER DEFAULT 0,
 selected INTEGER NOT NULL, png BLOB, variant TEXT DEFAULT '', UNIQUE(part_id,ref,page,box));
CREATE TABLE IF NOT EXISTS copies(
 id INTEGER PRIMARY KEY, part_id INTEGER NOT NULL REFERENCES parts(id), version TEXT NOT NULL,
 state TEXT NOT NULL, review TEXT NOT NULL, binding TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(part_id,version));
"""
KINDS = {"datasheet":"数据手册","evm":"评估板","design":"参考设计"}
VENDORS = {"TI":"Texas Instruments","ADI":"Analog Devices","ST":"STMicroelectronics",
           "NXP":"NXP","ON":"onsemi","MPS":"Monolithic Power Systems","INJOINIC":"英集芯",
           "MICROCHIP":"Microchip","INFINEON":"Infineon"}
AUTO_VENDORS = frozenset({"TI","ADI","ST","NXP","ON","MPS","MICROCHIP","INFINEON"})


def clean(obj,key,limit=100):
    v = obj.get(key,"")
    if not isinstance(v,str) or len(v)>limit or "\x00" in v:
        raise ValueError("字段无效 "+key)
    return v.strip()


def infer(model):
    for pattern,brand in [(r"^(TPS|BQ|LM[0-9]|SN[0-9]|TCA|INA[0-9]|TLV)","TI"),
                          (r"^(AD[AGPUSMV]?\d|LT[CM]?\d|MAX\d)","ADI"),(r"^(STM|ST[PM])","ST"),
                          (r"^(IP\d{4})","INJOINIC"),(r"^(PIC|MCP)","MICROCHIP"),
                          (r"^(PCA|LPC|MCX)","NXP"),(r"^MP\d","MPS"),(r"^NC[PV]","ON")]:
        if re.search(pattern,model):
            return brand
    return ""


def online(part,opts):
    model,vendor = part["model"],part["vendor"]
    if opts.get("supplier"):
        return supplier.datasheet(part)
    product,domain,links = "","",[]
    url = clean(opts,"url",1600)
    kind = opts.get("kind","datasheet")
    if url:
        host = urlsplit(url).hostname or ""
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}",host):
            raise ValueError("请输入 HTTPS 产品页或 PDF 链接")
        # A manually specified source is confined to its public host or the chosen vendor.
        domain = host
        if kind=="product":
            product=url
        elif kind in KINDS:
            links=[web.Link(kind,url)]
        else:
            raise ValueError("资料类型无效")
    elif vendor not in ("ADI","TI"):
        slug=quote(model.lower(),safe="")
        address = {"ST":f"https://www.st.com/resource/en/datasheet/{slug}.pdf",
                   "ON":f"https://www.onsemi.com/download/data-sheet/pdf/{slug}-d.pdf",
                   "NXP":f"https://www.nxp.com/docs/en/data-sheet/{slug.upper()}.pdf"}
        if vendor in address:
            links=[web.Link("datasheet",address[vendor])]
        elif vendor=="MICROCHIP":
            product=f"https://www.microchip.com/en-us/product/{slug}"
        elif vendor=="INFINEON":
            product=f"https://www.infineon.com/part/{slug.upper()}"
        elif vendor=="MPS":
            product=f"https://www.monolithicpower.com/en/{slug}.html"
        else:
            if part.get("code"):
                return supplier.datasheet(part)
            raise ValueError("请用网页检索入口定位原厂资料，粘贴产品页或 PDF 链接，也可导入手册")
    return web.search(model,vendor,product=product,urls=links,domain=domain)


def title_for(c):
    title=next(iter(c.get("evidence",[])),"").strip()
    return title[:160] or f"第 {c['page']} 页 · 待核对"


def different_variant(text,part):
    """A family datasheet can contain a different numbered IC in the actual figure."""
    model=part["model"]
    candidates=re.findall(r"(?<![A-Z0-9])"+re.escape(model)+r"[0-9][A-Z0-9]*",text.upper())
    return ", ".join(sorted({v for v in candidates if not part["part"].startswith(v)}))[:120]


class Store:
    def __init__(self,folder=None):
        self.root=Path(folder or ROOT/"local-library")
        if not self.root.resolve().is_relative_to(ROOT.resolve()) and folder is None:
            raise ValueError("元件库目录不能指向仓库外")
        self.root.mkdir(parents=True,exist_ok=True)
        self.db=self.root/"components.sqlite3"
        self.refs=self.root/"references.sqlite3"
        if self.db.is_symlink() or self.refs.is_symlink():
            raise ValueError("请使用本仓库内的数据库")
        with self.connect() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            if "category" not in {r["name"] for r in db.execute("PRAGMA table_info(parts)")}:
                db.execute("ALTER TABLE parts ADD COLUMN category TEXT NOT NULL DEFAULT 'other'")
                rows=db.execute("SELECT id,model,part FROM parts").fetchall()
                db.executemany("UPDATE parts SET category=? WHERE id=?",
                               [(classify(r["model"],r["part"]),r["id"]) for r in rows])
            if "supplier_package" not in {r["name"] for r in db.execute("PRAGMA table_info(parts)")}:
                db.execute("ALTER TABLE parts ADD COLUMN supplier_package TEXT NOT NULL DEFAULT ''")
            if "specs" not in {r["name"] for r in db.execute("PRAGMA table_info(parts)")}:
                db.execute("ALTER TABLE parts ADD COLUMN specs TEXT NOT NULL DEFAULT ''")
            if db.execute("PRAGMA user_version").fetchone()[0]<1:
                # Split the former combined section once. Later manual choices win.
                rows=db.execute("SELECT id,model,part,specs FROM parts WHERE category='interface'").fetchall()
                db.executemany("UPDATE parts SET category='communication' WHERE id=?",
                               [(r["id"],) for r in rows
                                if classify(r["model"],r["part"],r["specs"])=="communication"])
                db.execute("PRAGMA user_version=1")
            if "url" not in {r["name"] for r in db.execute("PRAGMA table_info(docs)")}:
                db.execute("ALTER TABLE docs ADD COLUMN url TEXT")
            if "variant" not in {r["name"] for r in db.execute("PRAGMA table_info(figures)")}:
                db.execute("ALTER TABLE figures ADD COLUMN variant TEXT DEFAULT ''")
                for pair in db.execute("SELECT part_id,ref FROM docs").fetchall():
                    for page,name in self.variants(*pair).items():
                        if name:
                            db.execute("UPDATE figures SET variant=?,selected=0 WHERE part_id=? AND ref=? AND page=? AND manual=0",
                                       (name,*pair,page))

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.db,timeout=12)) as con:
            con.row_factory=sqlite3.Row
            con.execute("PRAGMA foreign_keys=ON")
            with con:
                yield con

    def list(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("""SELECT p.*,
                (SELECT count(*) FROM figures WHERE part_id=p.id AND selected=1) AS count,
                (SELECT count(*) FROM docs WHERE part_id=p.id) AS documents,
                EXISTS(SELECT 1 FROM copies WHERE part_id=p.id AND state='created') AS placed
                FROM parts p ORDER BY updated DESC,id DESC""")]

    def get(self,pid):
        with self.connect() as db:
            row=db.execute("SELECT * FROM parts WHERE id=?",(pid,)).fetchone()
        if not row:
            raise ValueError("找不到元件")
        return dict(row)

    def set_category(self,pid,category):
        with self.connect() as db:
            if not db.execute("UPDATE parts SET category=?,updated=CURRENT_TIMESTAMP WHERE id=?",
                              (checked(category),pid)).rowcount:
                raise ValueError("找不到元件")
        return self.get(pid)

    def lookup(self,model):
        """Resolve only exact aliases, never strip an arbitrary ordering suffix."""
        model=web.model_key(model)
        matches=[]
        path=self.root/"modules.sqlite3"
        if path.is_file():
            if path.is_symlink():
                raise ValueError("请使用本仓库内的模块库")
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                db.row_factory=sqlite3.Row
                for row,mod,_ in library.matching_modules(db,[model]):
                    layout=mod["layout"]
                    at=next(p for p in layout["components"] if p["ref"]==layout["anchor"])
                    matches.append(dict(model=row["model"],part=row["mpn"],code=at["lcsc"],package=at["footprint"]))
        existing=refs.find(self.refs,model)
        ids={(m["model"],m["part"],m["code"],m["package"]) for m in matches}
        hint=matches[0] if len(ids)==1 else dict(model=model,part=model)
        if existing and not matches and len({r["model"] for r in existing})==1:
            hint["model"]=existing[0]["model"]
            pkgs={r["package"] for r in existing if r["part"]==model and r["package"]}
            if len(pkgs)==1:
                hint["package"]=pkgs.pop()
        vendors={r["vendor"] for r in existing if r["vendor"]}
        hint["vendor"]=vendors.pop() if len(vendors)==1 else infer(hint["model"])
        with self.connect() as db:
            known=db.execute("SELECT * FROM parts WHERE part=?",(model,)).fetchall()
        if len(known)==1 and not matches:
            hint.update({k:known[0][k] for k in ("model","package","code","vendor")})
        hint["category"]=known[0]["category"] if len(known)==1 else classify(hint["model"],hint["part"])
        return dict(**hint,approved=len(matches),local=len(existing))

    def create(self,payload):
        model=web.model_key(clean(payload,"model"))
        part=web.model_key(clean(payload,"part") or model)
        code=clean(payload,"code").upper()
        if code and not re.fullmatch("C[1-9][0-9]{0,11}",code):
            raise ValueError("立创编号格式应为 C 加数字")
        vendor=clean(payload,"vendor").upper()
        pkg=clean(payload,"package",180)
        label=clean(payload,"supplierPackage",180) if code else ""
        note=clean(payload,"note",3000)
        specs=clean(payload,"specs",1000)
        category=checked(payload.get("category") or classify(model,part,specs))
        with self.connect() as db:
            old=db.execute("SELECT * FROM parts WHERE part=? AND code=?",(part,code)).fetchone()
            if old:
                if model!=old["model"] or (vendor and old["vendor"] and vendor!=old["vendor"]):
                    raise ValueError("同料号已经归档，基础型号或厂商不一致，请核对")
                pid=old["id"]
                if label and label!=old["supplier_package"]:
                    db.execute("UPDATE parts SET supplier_package=? WHERE id=?",(label,pid))
            else:
                pid=db.execute("""INSERT INTO parts(model,part,vendor,package,code,note,supplier_package,category,specs)
                                  VALUES(?,?,?,?,?,?,?,?,?)""",
                               (model,part,vendor,pkg,code,note,label,category,specs)).lastrowid
        self.attach_local(pid)
        return pid

    def identify(self,code):
        record=supplier.product(code)
        hint=self.lookup(record["part"])
        # A supplier package label is not a valid EasyEDA footprint identifier.
        if hint.get("code")!=code:
            hint.pop("package",None)
        brand=record["maker"].upper()
        aliases={"TEXAS INSTRUMENTS":"TI","ANALOG DEVICES":"ADI","STMICROELECTRONICS":"ST",
                 "ON SEMI":"ON","ONSEMI":"ON","MONOLITHIC POWER SYSTEMS":"MPS"}
        vendor=aliases.get(brand,brand) or hint.get("vendor","")
        if hint["category"]=="other" and hint.get("code")!=code:
            hint["category"]=classify(hint["model"],record["part"],record.get("classification",""))
        return dict(hint,part=record["part"],vendor=vendor,code=code,
                    maker=record["maker"],supplierPackage=record["supplierPackage"],
                    datasheet=bool(record["url"]))

    def edit(self,pid,data):
        code=clean(data,"code").upper()
        if code and not re.fullmatch("C[1-9][0-9]{0,11}",code):
            raise ValueError("立创编号格式错误")
        pkg=clean(data,"package",180)
        vendor=clean(data,"vendor").upper()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            p=self.get(pid)
            if vendor!=p["vendor"] and p["vendor"] and db.execute(
                    "SELECT 1 FROM docs WHERE part_id=?",(pid,)).fetchone():
                raise ValueError("已有该厂商的手册，变更厂商请另建条目，避免错用资料")
            if (p["code"],p["package"],p["vendor"])!=(code,pkg,vendor) and db.execute(
                    "SELECT 1 FROM copies WHERE part_id=? AND state!='review'",(pid,)).fetchone():
                raise ValueError("已有个人库创建记录，变更器件请另建条目")
            category=checked(data.get("category",p["category"]))
            specs=clean(data,"specs",1000) if "specs" in data else p["specs"]
            db.execute("""UPDATE parts SET supplier_package=CASE WHEN code=? THEN supplier_package ELSE '' END,
                          code=?,package=?,vendor=?,note=?,category=?,specs=?,updated=CURRENT_TIMESTAMP WHERE id=?""",
                       (code,code,pkg,vendor,clean(data,"note",3000),category,specs,pid))
        self.attach_local(pid)

    def attach_local(self,pid):
        part=self.get(pid)
        for entry in refs.find(self.refs,part["model"]):
            if entry["model"]!=part["model"]:
                continue
            if part["vendor"] and entry["vendor"] and entry["vendor"]!=part["vendor"]:
                continue
            if entry["part"] and entry["part"]!=part["part"] and part["part"]!=part["model"]:
                continue
            self.attach(pid,entry["id"])

    def attach(self,pid,rid):
        meta,info=self.doc(rid)
        with self.connect() as db:
            if db.execute("SELECT 1 FROM docs WHERE part_id=? AND ref=?",(pid,rid)).fetchone():
                return
        variants=self.variants(pid,rid)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            part=self.get(pid)
            if (meta["model"]!=part["model"] or
                (meta["vendor"] and part["vendor"] and meta["vendor"]!=part["vendor"])):
                raise ValueError("资料与当前基础型号或厂商不匹配")
            if not db.execute("INSERT OR IGNORE INTO docs(part_id,ref) VALUES (?,?)",(pid,rid)).rowcount:
                return
            for c in info["candidates"]:
                variant=variants[c["page"]]
                db.execute("""INSERT OR IGNORE INTO figures(part_id,ref,page,title,box,selected,variant)
                              VALUES(?,?,?,?,?,?,?)""",(pid,rid,c["page"],title_for(c),json.dumps(c["clip"]),
                                                       int(not c.get("fallback") and not variant),variant))
            db.execute("UPDATE parts SET updated=CURRENT_TIMESTAMP WHERE id=?",(pid,))

    def variants(self,pid,rid):
        import pymupdf
        part=self.get(pid)
        _,info=self.doc(rid)
        with PDF_LOCK,pymupdf.open(stream=self.original(rid),filetype="pdf") as doc:
            return {c["page"]:different_variant(doc[c["page"]-1].get_text(clip=pymupdf.Rect(c["clip"])),part)
                    for c in info["candidates"]}

    def doc(self,rid):
        with refs.connect(self.refs) as db:
            row=db.execute("SELECT * FROM refs WHERE id=?",(rid,)).fetchone()
            if not row:
                raise ValueError("缺少资料")
            return refs.unpack(row)

    def ingest(self,pid,data,source,kind="datasheet",board="",pages=()):
        part=self.get(pid)
        if len(data)>web.MAX_PDF or b"%PDF-" not in data[:1024] or kind not in KINDS:
            raise ValueError("请提供不超过 48 MiB 的 PDF")
        sha=hashlib.sha256(data).hexdigest()
        if self.refs.exists() and not pages:
            # The local cache and a distributor may serve byte-identical PDFs.
            with self.connect() as db:
                for row in db.execute("SELECT ref FROM docs WHERE part_id=?",(pid,)).fetchall():
                    prior,_=self.doc(row["ref"])
                    if prior["sha"]==sha and prior["kind"]==kind:
                        if source.startswith("https://") and not prior["source"].startswith("https://"):
                            db.execute("UPDATE docs SET url=? WHERE part_id=? AND ref=?",(source,pid,row["ref"]))
                        return row["ref"]
            with refs.connect(self.refs) as db:
                row=db.execute("""SELECT id FROM refs WHERE sha=? AND model=? AND part=? AND kind=?
                                 AND vendor=? AND source=?""",
                    (sha,part["model"],part["part"],kind,part["vendor"],source)).fetchone()
            if row:
                self.attach(pid,row[0])
                return row[0]
        with PDF_LOCK:
            report,images,text=pdf.analyze(data,top=3,selected=pages)
            if not report["candidates"]:
                report,images,text=pdf.analyze(data,selected=[1])
                report["candidates"][0].update(fallback=True,evidence=["未定位应用图，请手动选页框选"])
        meta=refs.metadata(text,part["model"],source=source,vendor=part["vendor"],part=part["part"],
                           package=part["package"],kind=kind,board=board)
        rid=refs.save(self.refs,data,meta,report,images)
        self.attach(pid,rid)
        return rid

    def collect(self,pid,opts):
        part=self.get(pid)
        direct=bool(opts.get("url") or opts.get("supplier"))
        if not direct and not opts.get("refresh") and self.details(pid)["docs"]:
            return dict(cached=True,errors=[],ids=[])
        ids,errors=[],[]
        attempts=[opts]
        if not direct and part["code"] and part["vendor"] in AUTO_VENDORS:
            attempts.append({"supplier":True})
        for attempt in attempts:
            try:
                docs,misses=online(part,attempt)
            except (ValueError,OSError) as e:
                errors.append(dict(url="",error=str(e)[:240]))
                continue
            errors.extend(misses)
            for link,_,blob in sorted(docs,key=lambda d:(web.KINDS.index(d[0].kind),d[0].url)):
                try:
                    ids.append(self.ingest(pid,blob,link.url,link.kind,link.board))
                except (ValueError,RuntimeError,OSError) as e:
                    errors.append(dict(url=link.url,error=str(e)[:240]))
            if ids:
                break
        ids=list(dict.fromkeys(ids))
        return dict(cached=False,errors=errors,ids=ids)

    def details(self,pid):
        part=self.get(pid)
        with self.connect() as db:
            ids=db.execute("SELECT ref,url FROM docs WHERE part_id=? ORDER BY ref DESC",(pid,)).fetchall()
            figures=[dict(r) for r in db.execute("""SELECT id,ref,page,title,selected,manual,box,variant
                     FROM figures WHERE part_id=? ORDER BY id""",(pid,))]
            copies=[dict(r) for r in db.execute("SELECT id,state,version,created FROM copies WHERE part_id=? ORDER BY id DESC",(pid,))]
        docs=[]
        for row in ids:
            meta,info=self.doc(row[0])
            docs.append(dict(id=row[0],kind=KINDS.get(meta["kind"],meta["kind"]),source=row["url"] or meta["source"],
                board=meta["board"],revision=meta["revision"],pages=info["pages"],sections=info["sections"],
                exact=bool(meta.get("partMentioned") or part["part"]==part["model"]) and
                      part["part"] in (meta["part"],meta["model"]),sha=meta["sha"]))
            for f in figures:
                if f["ref"]==row[0]:
                    card=next((c for c in info["candidates"] if c["page"]==f["page"]),{})
                    f.update(score=card.get("score"),ocr=card.get("ocr",False),figure=card.get("figure"),
                             fallback=bool(card.get("fallback") and not f["manual"]))
        docs.sort(key=lambda r:list(KINDS.values()).index(r["kind"]))
        order={d["id"]:i for i,d in enumerate(docs)}
        figures.sort(key=lambda f:order[f["ref"]])
        return dict(**part,docs=docs,figures=figures,copies=copies,
                    queries=web.queries(part["model"],part["vendor"]))

    def original(self,rid):
        meta,_=self.doc(rid)
        with refs.connect(self.refs) as db:
            data=db.execute("SELECT data FROM pdfs WHERE sha=?",(meta["sha"],)).fetchone()[0]
        if hashlib.sha256(data).hexdigest()!=meta["sha"]:
            raise ValueError("手册完整性检查失败")
        return data

    def image(self,fid):
        with self.connect() as db:
            row=db.execute("SELECT ref,page,png FROM figures WHERE id=?",(fid,)).fetchone()
        if not row:
            raise ValueError("截图不存在")
        if row["png"]:
            return row["png"]
        with refs.connect(self.refs) as db:
            png,digest=db.execute("SELECT png,digest FROM crops WHERE reference=? AND page=?",tuple(row)[:2]).fetchone()
        if hashlib.sha256(png).hexdigest()!=digest or digest!=self.doc(row["ref"])[1]["imageDigests"][str(row["page"])]:
            raise ValueError("截图校验失败")
        return png

    def render(self,rid,n,box=None):
        import pymupdf
        data=self.original(rid)
        with PDF_LOCK,pymupdf.open(stream=data,filetype="pdf") as doc:
            if not 1<=n<=len(doc):
                raise ValueError("页码越界")
            page=doc[n-1]
            if box is None:
                return pdf.png(page,scale=1.8,max_side=1700)
            if not isinstance(box,list) or len(box)!=4 or not all(type(v) in (int,float) and 0<=v<=1 for v in box):
                raise ValueError("截图坐标无效")
            a,b,c,d=box
            if c-a<.025 or d-b<.025:
                raise ValueError("请框选更大的区域")
            w,h=page.rect.width,page.rect.height
            rect=pymupdf.Rect(a*w,b*h,c*w,d*h)
            return pdf.png(page,clip=rect,scale=3.5,max_side=2600)

    def crop(self,pid,opts):
        rid,n=int(opts["ref"]),int(opts["page"])
        title=clean(opts,"title",160) or f"手动截取 · 第 {n} 页"
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM docs WHERE part_id=? AND ref=?",(pid,rid)).fetchone():
                raise ValueError("资料不属于该元件")
            png=self.render(rid,n,opts["box"])
            box=json.dumps([round(x,6) for x in opts["box"]])
            db.execute("""INSERT INTO figures(part_id,ref,page,title,box,manual,selected,png)
                       VALUES(?,?,?,?,?,1,1,?) ON CONFLICT(part_id,ref,page,box)
                       DO UPDATE SET title=excluded.title,selected=1""",(pid,rid,n,title,box,png))
            return db.execute("SELECT id FROM figures WHERE part_id=? AND ref=? AND page=? AND box=?",
                              (pid,rid,n,box)).fetchone()[0]

    def select(self,pid,fid,selected):
        if type(selected) is not bool:
            raise ValueError("请选择是否纳入汇总")
        with self.connect() as db:
            if not db.execute("UPDATE figures SET selected=? WHERE id=? AND part_id=?",(selected,fid,pid)).rowcount:
                raise ValueError("元件截图不匹配")
