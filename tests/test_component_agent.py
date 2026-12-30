"""Run the web app against isolated catalogues. No desktop client or internet required."""
from contextlib import closing
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from eda_agent import ROOT, catalog, personal, report, supplier
from eda_agent.__main__ import serve
from eda_agent.store import Store, online, web
from eda_agent.categories import CATEGORIES, classify


def sample(name="DEMO531", schematic=True, label=None):
    import pymupdf
    with pymupdf.open() as doc:
        page=doc.new_page(width=400,height=400)
        page.insert_text((25,24),name+"  V1.2")
        page.insert_text((25,42),"This technical document is for laboratory tests only. "*2)
        if schematic:
            page.draw_rect((140,115,210,180))
            page.insert_text((150,144),label or name)
            page.insert_text((60,130),"VIN")
            page.insert_text((236,130),"VOUT")
            page.insert_text((160,200),"GND")
            page.insert_text((65,220),"Figure 10. Typical Application Circuit")
        return doc.tobytes()


class AgentTest(unittest.TestCase):
    def setUp(self):
        (ROOT/"tmp").mkdir(exist_ok=True)
        tmp=tempfile.TemporaryDirectory(dir=ROOT/"tmp")
        self.addCleanup(tmp.cleanup)
        self.store=Store(tmp.name)
        self.fields=dict(model="DEMO531",part="DEMO531A",code="C12345",vendor="TI",
                         package="SOT-23",note="<script>test</script>")
        self.pid=self.store.create(self.fields)

    def test_lookup_download_and_reuse(self):
        link=web.Link("datasheet","https://example.org/abc.pdf")
        data=sample()
        results=[(link,link.url,data),(web.Link("evm","https://example.org/bad"),"",sample("DEMO5312"))]
        with patch("eda_agent.store.online",return_value=(results,[])) as fetch:
            out=self.store.collect(self.pid,{})
            self.assertEqual(len(out["ids"]),1)
            self.assertIn("DEMO531",out["errors"][0]["error"])
            self.assertTrue(self.store.collect(self.pid,{})["cached"])
            fetch.assert_called_once()
        rid=out["ids"][0]
        self.assertEqual(self.store.original(rid),data)
        self.assertEqual(self.store.ingest(self.pid,data,link.url),rid)
        self.assertEqual(self.store.create(self.fields),self.pid)
        self.assertEqual(self.store.lookup("demo531a")["model"],"DEMO531")
        self.assertFalse(self.store.details(self.pid)["docs"][0]["exact"])
        self.assertEqual(len(self.store.details(self.pid)["figures"]),1)
        with self.assertRaisesRegex(ValueError,"厂商"):
            self.store.edit(self.pid,dict(self.fields,vendor="ST"))

    def test_split_interfaces_and_communications_once(self):
        for name in ["TYPEC-304YSSW-ACP16","TYPE-C-31-M-17","USB-C","PCA9555PW","TCA9548APWR"]:
            self.assertEqual(classify(name),"interface")
        for name in ["CH340G","CP2102-GMR","TCAN1044VDRQ1","MAX3232IPWR","W5500"]:
            self.assertEqual(classify(name),"communication")
        self.assertEqual(classify("DEMO",description="连接器类型：Type-C"),"interface")
        self.assertEqual(classify("DEMO",description="CAN 收发器"),"communication")
        usb=self.store.create(dict(model="TYPEC-304YSSW-ACP16",code="C2840392"))
        serial=self.store.create(dict(model="CH340G",category="interface"))
        with self.store.connect() as con:
            con.execute("PRAGMA user_version=0")
        db=Store(self.store.root)
        self.assertEqual(db.get(usb)["category"],"interface")
        self.assertEqual(db.get(serial)["category"],"communication")
        db.edit(serial,{"category":"interface"})
        self.assertEqual(Store(self.store.root).get(serial)["category"],"interface")

    def test_sections_are_saved_and_keep_the_manual_choice(self):
        for name,key in [("TPS63070RNMR","dcdc"),("IP5306","battery"),("ME6211C33M5G-N","ldo"),
                         ("STM32F103C8T6","mcu"),("DEMO531","other")]:
            self.assertEqual(self.store.lookup(name)["category"],key)
            self.assertEqual(classify(name),key)
        self.assertEqual(classify("DEMO1",description="Low Dropout Regulators (LDO)"),"ldo")
        self.assertEqual(classify("DEMO2",description="Battery Management"),"battery")
        pid=self.store.create({"model":"TPS63070"})
        self.assertEqual(self.store.get(pid)["category"],"dcdc")
        self.store.edit(pid,{"category":"driver"})
        self.store.edit(pid,{"note":"manual"})
        self.store.create({"model":"TPS63070","category":"dcdc"})
        self.assertEqual(Store(self.store.root).get(pid)["category"],"driver")
        with self.assertRaises(ValueError):
            self.store.edit(pid,{"category":"invalid"})
        with self.assertRaises(ValueError):
            self.store.create({"model":"NEW","category":"invalid"})

    def test_catalog_commands(self):
        def call(*args):
            return catalog.execute(self.store,catalog.parser().parse_args(args))
        p=call("add","ME6211C33M5G-N","--model","ME6211","--note","3V3","--specs","3.3V / 500mA")
        self.assertEqual(p["specs"],"3.3V / 500mA")
        self.assertEqual(call("categories")["ldo"]["count"],1)
        self.assertEqual(call("list","--category","ldo")[0]["part"],p["part"])
        call("classify",str(p["id"]),"other")
        self.assertEqual(call("show",str(p["id"]))["category"],"other")
        self.assertEqual(call("add","ME6211C33M5G-N","--category","ldo")["note"],"3V3")
        with patch.object(catalog,"ROOT",self.store.root):
            out=self.store.root/"outputs"/"test.zip"
            self.assertEqual(call("export","--all","--out",str(out))["parts"],2)
            with self.assertRaises(FileExistsError):
                call("export","--all","--out",str(out))
            with self.assertRaises(ValueError):
                call("export","--all","--out",str(self.store.root/"x.html"))

    def test_key_parameters_are_saved_reported_and_migrated(self):
        specs="输入 4.5–28V；输出 5V / 3A"
        self.store.edit(self.pid,dict(self.fields,specs=specs))
        self.assertEqual(self.store.get(self.pid)["specs"],specs)
        self.assertEqual(self.store.list()[0]["specs"],specs)
        self.store.edit(self.pid,self.fields)
        self.assertEqual(self.store.get(self.pid)["specs"],specs)
        html=report.build(self.store,[self.pid])
        self.assertIn("关键参数".encode(),html)
        self.assertIn(specs.encode(),html)
        with self.store.connect() as db:
            db.execute("ALTER TABLE parts DROP COLUMN specs")
        self.assertEqual(Store(self.store.root).get(self.pid)["specs"],"")
        with self.assertRaises(ValueError):
            self.store.edit(self.pid,dict(self.fields,specs="x"*1001))

    def test_migrate_unclassified_catalogue_once(self):
        pid=self.store.create({"model":"IP5306"})
        self.store.ingest(self.pid,sample(),"本地导入")
        before=self.store.details(self.pid)
        with self.store.connect() as db:
            db.execute("ALTER TABLE parts DROP COLUMN category")
        updated=Store(self.store.root)
        self.assertEqual(updated.get(pid)["category"],"battery")
        self.assertEqual(updated.details(self.pid)["figures"],before["figures"])
        self.assertEqual(updated.details(self.pid)["docs"],before["docs"])
        self.assertEqual(updated.get(pid)["id"],pid)
        updated.edit(pid,{"category":"other"})
        self.assertEqual(Store(self.store.root).get(pid)["category"],"other")

    def test_section_exports_are_scoped(self):
        self.store.create({"model":"ME6211"})
        self.store.create({"model":"TP4056"})
        with serve(0,self.store) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                def fetch(path):
                    with closing(HTTPConnection(server.host,timeout=4)) as c:
                        c.request("GET","/api/"+path)
                        res=c.getresponse()
                        return res.status,res.read()
                self.assertEqual(json.loads(fetch("list")[1])["categories"],CATEGORIES)
                status,page=fetch("summary/0?category=ldo")
                self.assertEqual(status,200)
                self.assertIn(b"ME6211",page)
                self.assertIn(CATEGORIES["ldo"].encode(),page)
                self.assertNotIn(b"TP4056",page)
                self.assertNotIn(b"DEMO531A",page)
                with zipfile.ZipFile(BytesIO(fetch("archive/0?category=ldo")[1])) as archive:
                    self.assertEqual(archive.read("参考原理图汇总.html"),page)
                for bad in ["","bad","dcdc","ldo&category=battery"]:
                    self.assertEqual(fetch("summary/0?category="+bad)[0],400)
            finally:
                server.shutdown()
                thread.join()

    def test_figure_selection_and_portable_report(self):
        rid=self.store.ingest(self.pid,sample(),"本地导入")
        automatic=self.store.details(self.pid)["figures"][0]
        self.assertEqual(automatic["selected"],1)
        self.store.select(self.pid,automatic["id"],False)
        crop=dict(ref=rid,page=1,box=[.12,.15,.85,.59],title="=untrusted")
        fid=self.store.crop(self.pid,crop)
        self.assertEqual(self.store.crop(self.pid,crop),fid)
        other=self.store.crop(self.pid,dict(crop,box=[.05,.21,.74,.6],title="unused"))
        self.store.select(self.pid,other,False)
        self.assertEqual(self.store.list()[0]["count"],1)
        self.assertTrue(self.store.image(fid).startswith(b"\x89PNG"))
        html=report.build(self.store,[self.pid])
        self.assertIn(b"&lt;script&gt;",html)
        self.assertNotIn(b"unused",html)
        self.assertEqual(html.count(b"data:image/png;base64,"),1)
        with zipfile.ZipFile(BytesIO(report.build(self.store,[self.pid],True))) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read("参考原理图汇总.html"),html)
            self.assertIn(b"'=untrusted",z.read("原图索引.csv"))
            self.assertEqual(len(z.namelist()),3)
            self.assertEqual(z.read(z.namelist()[-1]),self.store.image(fid))

    def test_related_variant_gets_warning_and_is_not_preselected(self):
        data=sample(label="DEMO5312")
        rid=self.store.ingest(self.pid,data,"本地导入")
        url="https://example.org/DEMO531.pdf"
        self.assertEqual(self.store.ingest(self.pid,data,url),rid)
        p=self.store.details(self.pid)
        self.assertEqual(len(p["docs"]),1)
        self.assertEqual(p["docs"][0]["source"],url)
        f=p["figures"][0]
        self.assertEqual(f["variant"],"DEMO5312")
        self.assertFalse(f["selected"])
        self.store.select(self.pid,f["id"],True)
        self.assertIn(b"DEMO5312",report.build(self.store,[self.pid]))

    def test_lcsc_identity_and_link(self):
        node={"@type":"Product","mpn":"DEMO531A","sku":"C12345","brand":{"name":"TI"},
              "additionalProperty":[{"name":"Package","value":"SOT-23-3"}],
              "subjectOf":{"name":"Datasheet","url":"https://datasheet.lcsc.com/abc.pdf?productCode=C12345"}}
        def fetch(*args,**kwargs):
            return "",('<script type="application/ld+json">'+json.dumps(node)+'</script>').encode()
        with patch.object(web,"download",side_effect=fetch):
            info=self.store.identify("C12345")
            self.assertTrue(info["datasheet"])
            self.assertEqual(info["supplierPackage"],"SOT-23-3")
            self.assertEqual(info["package"],"SOT-23")
            self.assertEqual(info["model"],"DEMO531")
            self.assertEqual(self.store.create(info),self.pid)
            self.assertEqual(self.store.get(self.pid)["supplier_package"],"SOT-23-3")
            with self.assertRaises(ValueError):
                self.store.identify("C67890")
            with self.assertRaisesRegex(ValueError,"不符"):
                supplier.datasheet(dict(self.fields,part="DEMO531B"))
            node["subjectOf"]["url"]="https://datasheet.lcsc.com/abc.pdf?productCode=C999"
            self.assertFalse(self.store.identify("C12345")["datasheet"])
            node["subjectOf"]["url"]="https://example.org/abc.pdf?productCode=C12345"
            self.assertFalse(self.store.identify("C12345")["datasheet"])

    def test_vendor_failure_retries_supplier_only_on_automatic_search(self):
        link=web.Link("datasheet","https://datasheet.lcsc.com/demo.pdf?productCode=C12345")
        with patch("eda_agent.store.online",side_effect=[([],[]),([(link,link.url,sample())],[])]) as fetch:
            self.assertEqual(len(self.store.collect(self.pid,{})["ids"]),1)
            self.assertEqual(fetch.call_args.args[1],{"supplier":True})
        with patch("eda_agent.store.online",return_value=([],[])) as fetch:
            self.store.collect(self.pid,{"url":"https://example.org/x.pdf"})
            fetch.assert_called_once()

    def test_reject_mismatch_and_out_of_range(self):
        for data in [b"non-pdf",sample("DEMO5312")]:
            with self.assertRaises(ValueError):
                self.store.ingest(self.pid,data,"local")
        rid=self.store.ingest(self.pid,sample(schematic=False),"local")
        self.assertFalse(self.store.list()[0]["count"])
        for n,box in [(0,None),(2,None),(1,[0,0,0,1]),(1,[0,0,2,1]),(1,[0,0,1,float("nan")])]:
            with self.assertRaises(ValueError):
                self.store.render(rid,n,box)
        second=self.store.create(dict(model="X890"))
        with self.assertRaises(ValueError):
            self.store.crop(second,dict(ref=rid,page=1,box=[0,0,1,1]))
        self.assertEqual(len(self.store.details(second)["docs"]),0)
        with self.assertRaises(ValueError):
            self.store.attach(second,rid)
        with self.assertRaises(ValueError):
            online(self.fields,{"url":"https://127.0.0.1/secret"})

    def test_session_guards(self):
        with serve(0,self.store) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                def request(route,**headers):
                    with closing(HTTPConnection(server.host,timeout=4)) as c:
                        c.request("POST","/api/"+route,b'{"model":"TST"}',
                                  {"Content-Type":"application/json",**headers})
                        res=c.getresponse()
                        return res.status,json.loads(res.read())
                headers={"Origin":"http://"+server.host,"X-Local-Key":server.key}
                self.assertEqual(request("add")[0],403)
                self.assertEqual(request("add",**dict(headers,Origin="https://example.org"))[0],403)
                self.assertEqual(request("add",**dict(headers,Host="elsewhere"))[0],403)
                self.assertEqual(request("add",**headers)[0],200)
                self.assertEqual(len(self.store.list()),2)
            finally:
                server.shutdown()
                thread.join()

    def preview(self):
        snap=dict(target="private",code="C12345",part="DEMO531A",maker="test",
                  footprint={"name":"SOT-23"},geom=dict(pins=[1],pads=[1],body={},extent={}))
        with patch.object(personal,"client",return_value=("cli","build")), \
             patch.object(personal,"invoke",return_value=snap) as invoke:
            r=personal.inspect(self.store,self.pid,"mock")
            self.assertNotIn(".copy(",invoke.call_args.args[2])
            self.assertNotIn(".modify(",invoke.call_args.args[2])
            return r

    def test_exact_confirmation_and_duplicate(self):
        r=self.preview()
        create=lambda s: personal.create(self.store,self.pid,r["id"],s)
        bound=dict(deviceUuid="new",symbolUuid="s",footprintUuid="f",libraryUuid="private",
                   footprintLibraryUuid="private",deviceName=r["name"])
        with patch.object(personal,"client",return_value=("cli","build")), \
             patch.object(personal,"invoke",return_value=bound) as invoke:
            for bad in ["","确认创建",r["action"]+"!"]:
                with self.assertRaises(ValueError):
                    create(bad)
            invoke.assert_not_called()
            self.assertEqual(create(r["action"])["state"],"created")
            with self.assertRaises(ValueError):
                create(r["action"])
            invoke.assert_called_once()

    def test_stale_and_uncertain(self):
        r=self.preview()
        self.store.edit(self.pid,dict(self.fields,code="C23456"))
        with self.assertRaisesRegex(ValueError,"已变化"):
            personal.create(self.store,self.pid,r["id"],r["action"])
        self.assertEqual(personal.present(self.store,self.pid,r["id"])["state"],"stale")
        self.store.edit(self.pid,self.fields)
        with patch.object(personal,"client",return_value=("cli","build")), \
             patch.object(personal,"invoke",side_effect=TimeoutError()) as invoke:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    personal.create(self.store,self.pid,r["id"],r["action"])
            invoke.assert_called_once()
            self.assertEqual(personal.present(self.store,self.pid,r["id"])["state"],"uncertain")

    @unittest.skipUnless(shutil.which("node"),"needs Node.js")
    def test_library_bridge(self):
        subprocess.run(["node",str(Path(__file__).with_name("component_agent_mock.js"))],
                       cwd=ROOT,check=True,timeout=15)
