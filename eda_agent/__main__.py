"""Serve the private workspace on a single loopback port."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import re
import secrets
import sqlite3
import subprocess
from urllib.parse import urlsplit, parse_qs
import webbrowser

from . import ROOT, personal, report, combination, ai_service, ai_drafts
from .categories import CATEGORIES, checked
from .store import Store,VENDORS,web

WEB=Path(__file__).parent/"web"
STATIC={"app.js":"text/javascript; charset=utf-8","combination.js":"text/javascript; charset=utf-8",
        "workspace.js":"text/javascript; charset=utf-8","workspace.css":"text/css; charset=utf-8",
        "style.css":"text/css; charset=utf-8"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,data,kind="application/json",status=200,file=None):
        if not isinstance(data,bytes):
            data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'")
        if file:
            self.send_header("Content-Disposition",'attachment; filename="'+file+'"')
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            host=self.headers.get("Host")
            if host!=self.server.host or self.headers.get("Sec-Fetch-Site")=="cross-site":
                return self.reply({"error":"仅允许本机访问"},status=403)
            path=urlsplit(self.path)
            db=self.server.store
            if self.command=="POST":
                if (self.headers.get("Origin")!="http://"+host or
                    not secrets.compare_digest(self.headers.get("X-Local-Key",""),self.server.key)):
                    return self.reply({"error":"页面已失效，请重新载入"},status=403)
                return self.post(db,path)
            if path.path=="/":
                return self.reply((WEB/"index.html").read_bytes().replace(b"__LOCAL_KEY__",self.server.key.encode()),
                                  "text/html; charset=utf-8")
            name=path.path.removeprefix("/")
            if name in STATIC:
                return self.reply((WEB/name).read_bytes(),STATIC[name])
            if name=="api/list":
                parts=db.list()
                modules=combination.matches(db,parts) if parts else {}
                return self.reply(dict(parts=parts,vendors=VENDORS,categories=CATEGORIES,
                                       aiIds=combination.ai_drafts.candidates(db,parts),
                                       moduleIds=list(modules),usbIds=[p["id"] for p in parts if combination.pair.is_usb(p)]))
            match=re.fullmatch(r"api/(part|figure|pdf|page|archive|summary|copy|binding)/(\d+)(?:/(\d+))?",name)
            if not match:
                return self.reply({"error":"未找到资源"},status=404)
            kind,a,b=match.groups()
            i=int(a)
            if kind=="part":
                return self.reply(db.details(i))
            if kind=="figure":
                return self.reply(db.image(i),"image/png")
            if kind=="pdf":
                return self.reply(db.original(i),"application/pdf")
            if kind=="page":
                return self.reply(db.render(i,int(b)),"image/png")
            if kind=="copy":
                return self.reply(personal.present(db,i,int(b)))
            if kind=="binding":
                with db.connect() as conn:
                    row=conn.execute("SELECT binding FROM copies WHERE part_id=? AND id=? AND state='created'",(i,int(b))).fetchone()
                if not row:
                    raise ValueError("尚未创建并核对")
                return self.reply(dict(symbolCopies={"U1":json.loads(row[0])}),file="binding.json")
            category=parse_qs(path.query,keep_blank_values=True).get("category")
            if category is not None:
                if i or len(category)!=1:
                    raise ValueError("只能按一个板块导出")
                key=checked(category[0])
                ids=[p["id"] for p in db.list() if p["category"]==key]
            else:
                ids=[i] if i else [p["id"] for p in db.list()]
            if kind=="archive":
                return self.reply(report.build(db,ids,True),"application/zip",file="schematics.zip")
            return self.reply(report.build(db,ids),"text/html; charset=utf-8",file="schematics.html")
        except (ConnectionAbortedError,BrokenPipeError,ConnectionResetError):
            pass
        except (ValueError,TypeError,RuntimeError,OSError,KeyError,AttributeError,OverflowError,
                IndexError,sqlite3.Error,subprocess.TimeoutExpired) as e:
            self.reply(dict(error=str(e)[:450] or "操作未完成，请核对资料"),status=400)

    do_POST=do_GET

    def post(self,db,path):
        n=int(self.headers.get("Content-Length",0))
        if path.path=="/api/import":
            if not 0<n<=web.MAX_PDF:
                raise ValueError("PDF 必须小于 48 MiB")
            query=parse_qs(path.query)
            pid=int(query["id"][0])
            rid=db.ingest(pid,self.rfile.read(n),"本地导入",query["kind"][0])
            return self.reply(dict(id=pid,ref=rid))
        limit=2_000_000 if path.path in ("/api/combo/preview","/api/combo/ports") else 20000
        if not 0<n<=limit or self.headers.get_content_type()!="application/json":
            raise ValueError("请求不符合要求")
        q=json.loads(self.rfile.read(n))
        if not isinstance(q,dict):
            raise ValueError("请求格式不正确")
        pid=int(q.get("id",0))
        match path.path:
            case "/api/ai/settings": return self.reply(ai_service.public(db))
            case "/api/ai/save": return self.reply(ai_service.save(db,q))
            case "/api/ai/test": return self.reply(ai_drafts.test_connection(db,q))
            case "/api/ai/clear":
                ai_service.count(db,clear=True)
                return self.reply(ai_service.public(db))
            case "/api/combo/options": return self.reply(combination.options(db,q["ids"]))
            case "/api/combo/ports": return self.reply(combination.draft_ports(db,q))
            case "/api/combo/brief": return self.reply(combination.brief(db,q))
            case "/api/combo/sessions": return self.reply(combination.sessions())
            case "/api/combo/preview": return self.reply(combination.preview(db,q))
            case "/api/combo/draw": return self.reply(combination.draw(db,q["ticket"],q["reply"]))
            case "/api/lookup": return self.reply(db.lookup(q["model"]))
            case "/api/identify": return self.reply(db.identify(q["code"].strip().upper()))
            case "/api/add": return self.reply(dict(id=db.create(q)))
            case "/api/edit": db.edit(pid,q)
            case "/api/search": return self.reply(db.collect(pid,q))
            case "/api/select": db.select(pid,int(q["figure"]),q["selected"])
            case "/api/crop": return self.reply(dict(id=db.crop(pid,q)))
            case "/api/sessions": return self.reply(personal.sessions())
            case "/api/inspect": return self.reply(personal.inspect(db,pid,q["session"]))
            case "/api/create": return self.reply(personal.create(db,pid,int(q["copy"]),q["reply"]))
            case _: return self.reply(dict(error="未知操作"),status=404)
        return self.reply({"ok":True})


def serve(port,store):
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    server.host="127.0.0.1:"+str(server.server_port)
    server.key=secrets.token_hex(32)
    server.store=store
    return server


def main():
    os.chdir(ROOT)
    ap=argparse.ArgumentParser(description="元件资料库和嘉立创个人库助手")
    ap.add_argument("--no-browser",action="store_true")
    ap.add_argument("--port",type=int,default=0)
    args=ap.parse_args()
    with serve(args.port,Store()) as server:
        url="http://"+server.host+"/"
        print("元件资料库",url,"  关闭窗口或按 Ctrl+C 停止服务",flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
