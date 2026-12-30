"""Exercise AI drafts offline. Never invoke a real model, editor or user project."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from eda_agent import ROOT, ai_drafts as ai, combination as b


def symbol(code,name,body,pins):
    return dict(code=code,name=name,footprint="TEST",body=body,
                pins={str(i):pin for i,pin in enumerate(pins,1)})


def geometries():
    def edge(x,y,step,names):
        return [[x,y+i*step,"right" if x>0 else "left",n] for i,n in enumerate(names.split())]
    result={k:symbol(k,"PART"+k,[-10,-5,10,5],edge(-20,0,0,"1")+edge(20,0,0,"2")) for k in ai.PASSIVES}
    result["C19191089"]=symbol("C19191089","IP2320",[-30,-30,30,30],
        edge(-40,10,-10,"VSYS VOUT VSET NTC")+edge(40,-20,10,"LED VIN BST LX GND"))
    result["C347222"]=symbol("C347222","AMS1117-3.3_C347222",[-50,-20,40,15],
        edge(-60,10,-10,"ADJ(GND) VOUT(TAB) VIN")+edge(50,0,0,"TAB"))
    result["C701342"]=symbol("C701342","ESP32-WROOM-32E-N8",[-50,-110,50,90],
        edge(-60,100,-10,"GND 3V3 EN VP VN IO34 IO35 IO32 IO33 IO25 IO26 IO27 IO14 IO12 GND IO13 NC NC NC")+
        edge(60,-80,10,"NC NC NC IO15 IO2 IO0 IO4 IO16 IO17 IO5 IO18 IO19 NC IO21 RXD0 TXD0 IO22 IO23 GND")+
        [[0,130,"top","GND"]])
    return result


class DraftTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.parts=[]
        self.data={}
        self.symbols=geometries()
        self.dest=dict(projectName="Test",pageName="Draft",project="X",page="P",session="demo",
                       width=1170,height=825,titlePosition="3")
        self.q=dict(mode="ai",ids=[0,1,2],session="demo",prefix="M",versions=[""]*3,drafts={})
        for i,code in enumerate(("C19191089","C347222","C701342")):
            part,digest,page,_=ai.REFERENCE[code]
            self.parts.append(dict(id=i,part=part,model=part,code=code,category="other",vendor="",package=""))
            self.data[i]=dict(docs=[dict(id=i,sha=digest,source="manual",kind="数据手册",exact=True)],
                figures=[dict(id=i+10,page=page,ref=i,selected=True,variant="",manual=False,title="Application")])
            self.q["drafts"][str(i)]=dict(engine="local",figure=i+10,current="400",ntc="external")
        self.db=SimpleNamespace(root=Path(tmp.name),get=self.parts.__getitem__,details=self.data.__getitem__,
                                image=lambda fid:b"test image")
        stock=patch.object(ai,"catalogue",return_value=ai.PASSIVES)
        stock.start()
        self.addCleanup(stock.stop)

    def geometry(self,codes):
        return {code:self.symbols[code] for code in codes}

    def add_usb(self):
        code=b.pair.USB_CODE
        part,digest,page,_=ai.REFERENCE[code]
        self.parts.append(dict(id=3,part=part,model=part,code=code,category="interface",vendor="",
                               package=b.pair.USB_FOOTPRINT))
        self.data[3]=dict(docs=[dict(id=3,sha=digest,source="P1",kind="参考设计",exact=True)],
            figures=[dict(id=13,page=page,ref=3,selected=True,variant="",manual=False,title="Type-C")])
        usb=dict(code=code,name=part,footprint=b.pair.USB_FOOTPRINT,body=[-40,-60,30,70],pins={})
        for i,k in enumerate("A1B12 A4B9 A5 A6 A7 A8 B1A12 B4A9 B5 B6 B7 B8".split()):
            usb["pins"][k]=[-50,50-i*10,"left",k]
        for k,y in zip(("13","14","15","16"),(50,40,-50,-60)):
            usb["pins"][k]=[50,y,"right","GND"]
        self.symbols[code]=usb
        for k,name,footprint in [("C2907044","FRC0603F5101TS","R0603"),("C7467055","FCC0603X106M250CT","C0603")]:
            self.symbols[k]=deepcopy(self.symbols["C3012381"])|dict(code=k,name=name,footprint=footprint)
        return dict(mode="ai",versions=[""],drafts={"3":dict(engine="local",figure=13)})

    def test_typec_p1_defaults_without_model_or_paste(self):
        q=self.add_usb()
        with patch.object(ai,"model_settings",return_value=None),patch.object(ai,"infer") as infer,patch.object(
                ai,"USB_IMAGE_SHA",sha256(self.db.image(13)).hexdigest()):
            info=b.options(self.db,[3])
            self.assertTrue(info["ai"])
            self.assertIn("纯供电",info["items"][0]["refs"][0]["preset"])
            job=b.module_job(self.db,self.parts[3:],self.dest,[],q,geometry=self.geometry)
            b.check_page(job)
            parts=job["plan"]["components"]
            self.assertEqual(sorted(c["code"] for c in parts.values()),["C2840392","C2907044","C2907044","C7467055"])
            pins=parts["USB1"]["pins"]
            self.assertEqual(pins["A4B9"],pins["B4A9"])
            self.assertEqual(pins["A4B9"],parts["C1"]["pins"]["2"])
            self.assertEqual(pins["13"],parts["C1"]["pins"]["1"])
            self.assertNotEqual(pins["A5"],pins["B5"])
            self.assertEqual(len(job["layout"]["noConnect"]),6)
            self.assertFalse(b.layout_preview.review(job,"")[1])
            ai.verify_sources(self.db,job["aiEvidence"])
            q["drafts"]["1"]=self.q["drafts"]["1"]
            mixed=b.module_job(self.db,[self.parts[3],self.parts[1]],self.dest,["USB1","C1"],
                               q|dict(versions=["",""]),geometry=self.geometry)
            b.check_page(mixed)
            self.assertEqual(len(mixed["layout"]["frames"]),2)
            self.assertEqual(len(mixed["layout"]["components"]),7)
            self.assertFalse({"USB1","C1"} & set(mixed["plan"]["components"]))
            infer.assert_not_called()

    def test_port_lookup_validates_only_endpoints_without_target_or_packing(self):
        q=dict(ids=[1,2],session="demo",drafts={k:self.q["drafts"][k] for k in ("1","2")})
        with patch.object(b.personal,"client"),patch.object(b,"target",side_effect=AssertionError),patch.object(
             b,"draft_boxes",side_effect=AssertionError),patch.object(ai,"infer",side_effect=AssertionError),patch.object(
             b,"library_geometry",side_effect=lambda dest,codes:self.geometry(codes)):
            result=b.draft_ports(self.db,q)
            self.assertEqual(set(result),{"ports","generation"})
            self.assertEqual(result["generation"],dict(calls=0,hits=0))
            self.assertEqual(set(result["ports"]["1"]),{"VIN","3V3","GND"})
            self.assertIn("IO34",result["ports"]["2"])
            for item in b.options(self.db,[1,2])["items"]:
                self.assertEqual(set(item["presetPorts"]),set(result["ports"][str(item["id"])]))
            for invalid in (self.q,q|dict(ids=[2]),q|dict(drafts={})):
                with self.assertRaises(ValueError):
                    b.draft_ports(self.db,invalid)

    def test_link_modules_and_remove_ground(self):
        q=self.add_usb()
        parts=[self.parts[i] for i in (3,1,2)]
        q["versions"]=[""]*3
        q["drafts"].update({k:v for k,v in self.q["drafts"].items() if k!="0"})
        usb={"from":3,"out":"IN5V","to":1,"in":"VIN","ground":True}
        ldo={"from":1,"out":"3V3","to":2,"in":"3V3","ground":True}
        def build(*links):
            return b.module_job(self.db,parts,self.dest,[],q|dict(links=list(links)),geometry=self.geometry)
        with patch.object(ai,"USB_IMAGE_SHA",sha256(self.db.image(13)).hexdigest()):
            job=build(ldo,usb)
            b.check_page(job)
            nets=job["layout"]["nets"]
            self.assertIn("U1.3",nets["M1_IN5V"])
            self.assertIn("U2.2",nets["M2_3V3"])
            self.assertIn("U2.39",nets["M1_GND"])
            self.assertNotIn("M3_GND",nets)
            self.assertIn("M3_GND",build(usb)["layout"]["nets"])
            for bad in (ldo|{"from":3,"out":"IN5V"},usb|{"in":"GND"},usb|{"out":"BAD"},
                        usb|{"ground":"false"},ldo|{"to":1},ldo|{"from":2,"to":1}):
                with self.assertRaises(ValueError):
                    build(bad)
            with self.assertRaises(ValueError):
                build(usb,usb)

    def add_pd(self):
        self.add_usb()
        for k,n in zip("A1B12 A4B9 A5 A6 A7 A8 B1A12 B4A9 B5 B6 B7 B8".split(),
                       "GND VBUS CC1 DP1 DN1 SBU1 GND VBUS CC2 DP2 DN2 SBU2".split()):
            self.symbols[b.pair.USB_CODE]["pins"][k][3]=n
        self.parts.append(dict(id=4,part="CH224A",model="CH224A",code="C42459160"))
        self.data[4]=dict(docs=[dict(id=4,sha=b.pd_input.DOC,source="WCH",kind="数据手册",exact=True)],
            figures=[dict(id=14,page=9,ref=4,selected=True,variant="",manual=False,title="6.1.1")])
        ic=symbol("C42459160","CH224A",[-50,-25,50,35],
            [[-60,15-10*i,"left",n] for i,n in enumerate("VHV CFG2/SCL CFG3/SDA DP DM".split())]+
            [[60,-25+10*i,"right",n] for i,n in enumerate("CC2 CC1 VBUS CFG1 PG".split())]+
            [[10,35,"top","GND"]])
        ic["footprint"]="ESSOP-10_L4.9-W3.9-P1.0-LS6.0-TL-EP"
        self.symbols[ic["code"]]=ic
        self.symbols["C20070310"].update(name="CSA0603X5R105K500JT",footprint="C0603")
        for _,code,name in b.pd_input.GEARS.values():
            self.symbols[code]=deepcopy(self.symbols["C3012381"])|dict(name=name,code=code,footprint="R0603")
        info=b.options(self.db,[4,3])["pd"]
        return dict(mode="pd",versions=["",""],pd=dict(token=info["token"],voltage="12",pg=False))

    def test_pd_preset_variants(self):
        q=self.add_pd()
        for v,r in (("9","C49330131"),("12","C153122"),("15","C2841982"),("20","C5356160")):
            for pg in (True,False):
                with self.subTest(v=v,pg=pg):
                    q["pd"].update(voltage=v,pg=pg)
                    job=b.module_job(self.db,self.parts[3:],self.dest,[],q,geometry=self.geometry)
                    b.check_page(job)
                    ai.verify_sources(self.db,job["aiEvidence"])
                    self.assertFalse(b.layout_preview.review(job,"")[1])
                    self.assertEqual(len(job["layout"]["frames"]),1)
                    parts=job["plan"]["components"]
                    self.assertEqual(len(parts),4)
                    self.assertEqual(parts["R1"]["code"],r)
                    self.assertEqual(set(job["ports"]["4"]),{"GND","PD_VBUS"}|({"PG"} if pg else set()))
                    self.assertEqual("U1.10" in job["layout"]["noConnect"],not pg)
                    for pin,jpin in [("7","A5"),("6","B5"),("4","B6"),("5","A7"),("8","A4B9")]:
                        self.assertEqual(parts["U1"]["pins"][pin],parts["J1"]["pins"][jpin])

    def test_pd_reject_unknown_voltage_stale_source_or_internal_port(self):
        q=self.add_pd()
        def build():
            return b.module_job(self.db,self.parts[3:],self.dest,[],q,geometry=self.geometry)
        for change in (dict(voltage="5"),dict(pg="NC"),dict(token="new")):
            with patch.dict(q["pd"],change),self.assertRaises(ValueError):
                build()
        with patch.dict(self.data[4]["figures"][0],selected=False),self.assertRaises(ValueError):
            build()
        with patch.dict(self.symbols["C42459160"]["pins"],{"6":[60,-25,"right","CC1"]}),self.assertRaises(ValueError):
            build()
        q.update(versions=[""]*3,drafts={"1":self.q["drafts"]["1"]})
        for output in ("CC1","USB_DM","PD_VBUS"):
            q["links"]=[{"from":4,"out":output,"to":1,"in":"VIN"}]
            with self.assertRaisesRegex(ValueError,"端口已变化|不适用当前快充"):
                b.module_job(self.db,self.parts[3:]+[self.parts[1]],self.dest,[],q,geometry=self.geometry)

    def test_typec_reject_changed_source_pin_and_package(self):
        q=self.add_usb()
        def build():
            return b.module_job(self.db,self.parts[3:],self.dest,[],q,geometry=self.geometry)
        with self.assertRaisesRegex(ValueError,"参考图与 P1"):
            build()
        with patch.object(ai,"USB_IMAGE_SHA",sha256(self.db.image(13)).hexdigest()):
            self.symbols[b.pair.USB_CODE]["pins"]["A5"][1]+=5
            with self.assertRaisesRegex(ValueError,"预设引脚位置"):
                build()
        self.parts[3]["package"]="other"
        self.assertFalse(b.options(self.db,[3])["items"][0]["refs"][0]["preset"])
        with self.assertRaises(ValueError):
            build()

    def build(self):
        return b.module_job(self.db,self.parts,self.dest,[],self.q,geometry=self.geometry)

    def test_local_draft_variants_and_isolation(self):
        with patch.object(ai,"model_settings",return_value=None),patch.object(ai,"infer") as infer:
            self.assertTrue(b.options(self.db,self.q["ids"])["ai"])
            for current in ("400","1000"):
                for ntc in ("external","fixed"):
                    self.q["drafts"]["0"].update(current=current,ntc=ntc)
                    job=self.build()
                    b.check_page(job)
                    self.assertFalse(b.layout_preview.review(job,"")[1])
                    self.assertEqual(len(job["layout"]["frames"]),3)
                    parts=job["plan"]["components"]
                    self.assertEqual(len(parts),16+(current=="400")+(ntc=="fixed"))
                    self.assertEqual(parts["U1"]["pins"]["9"],"M1_GND")
                    self.assertEqual(parts["U1"]["pins"]["4"]=="M1_NTC",ntc=="external")
                    self.assertEqual(parts["U2"]["pins"],{"1":"M2_GND","2":"M2_3V3","3":"M2_VIN","4":"M2_3V3"})
                    self.assertEqual(parts["U3"]["pins"]["39"],"M3_GND")
                    self.assertEqual(len(job["layout"]["noConnect"]),8)
            infer.assert_not_called()

    def test_selection_changes_and_mismatches(self):
        job=self.build()
        ai.verify_sources(self.db,job["aiEvidence"])
        with patch.object(self.db,"image",return_value=b"modified"),self.assertRaises(ValueError):
            ai.verify_sources(self.db,job["aiEvidence"])
        for field,value in (("variant","other"),("selected",False),("manual",True),("page",99)):
            with patch.dict(self.data[0]["figures"][0],{field:value}),self.assertRaises(ValueError):
                self.build()
        with patch.dict(self.symbols["C347222"],name="AMS1117-5.0"),self.assertRaises(ValueError):
            self.build()
        with patch.dict(self.q["drafts"]["0"],ntc=""),self.assertRaises(ValueError):
            self.build()

    def test_untrusted_design(self):
        raw=ai.local_plan("C701342",{})
        for change in (dict(pins={"1":"GND"}),dict(pins=raw["pins"]|{"32":"GND"}),
                       dict(pins=raw["pins"]|{"1":"3V3"}),dict(pins=raw["pins"]|{"2":"GND"}),
                       dict(extras=[["C9999","3V3","GND"]]),dict(extras=[["C3012381","A","B"]]),
                       dict(extras=[["C3012381","GND","GND"]]),dict(unresolved=["电流"]),
                       dict(script="invalid"),dict(pins=raw["pins"]|{"3":"bad!name"})):
            with self.assertRaises(ValueError):
                ai.validate_result(self.parts[2],raw|change,self.symbols["C701342"],ai.PASSIVES)

    def test_sketch_cannot_draw_and_target_guard_runs_first(self):
        def invoke(data,args):
            self.assertEqual(args.mode,"auto")
            return self.geometry(data["plan"]["components"])
        with patch.object(b.personal,"client"),patch.object(b,"target") as target,patch.object(
                b.batch,"invoke",side_effect=invoke),patch.object(b.review_card,"save") as save:
            review=b.preview(self.db,self.q|dict(sketch=True))
            self.assertTrue(review["sketch"])
            self.assertFalse(set(review)&{"ticket","action"})
            self.assertEqual(review["parts"],17)
            target.assert_not_called()
            target.return_value=self.dest
            with patch.object(b.batch,"inspect_target",side_effect=ValueError("occupied")),patch.object(
                    ai,"generate") as generate,self.assertRaisesRegex(ValueError,"occupied"):
                b.preview(self.db,self.q)
            generate.assert_not_called()
            save.assert_not_called()

    def test_blank_page_review_requires_user_reply(self):
        def invoke(data,args):
            if args.mode=="auto":
                return self.geometry(data["plan"]["components"])
            self.assertEqual(args.mode,"probe")
            return dict(ready=True,timings={})
        info=dict(used=["U1"],named=[],schematic="S")
        with patch.object(b,"WORK",self.db.root),patch.object(b,"target",return_value=self.dest),patch.object(
                b.batch,"inspect_target",return_value=info),patch.object(b.batch,"invoke",side_effect=invoke):
            r=b.preview(self.db,self.q)
            self.assertRegex(r["version"],r"^[0-9A-F]{10}$")
            self.assertNotIn("U1",[item[0] for item in r["bom"]])
            for reply in ("","确认绘制","wrong"):
                with self.assertRaisesRegex(ValueError,"未收到本人"):
                    b.draw(self.db,r["ticket"],reply)
            self.assertFalse((self.db.root/r["ticket"]/"started.json").exists())
            info["named"]=["M2_3V3"]
            with self.assertRaisesRegex(ValueError,"跨页同名"):
                b.preview(self.db,self.q)

    def test_mixed_approved_and_draft(self):
        self.db.root=ROOT/"local-library"
        approved=self.parts[0]|dict(id=3,part="TP4056-42-ESOP8",model="TP4056-42-ESOP8",code="C16581")
        self.parts.append(approved)
        self.data[3]=dict(docs=[],figures=[])
        opts=b.options(self.db,[3,1])
        if not any(m["sha"]==b.pair.CHARGER for m in opts["items"][0]["modules"]):
            self.skipTest("Test revision absent")
        self.assertTrue(opts["ai"])
        j=b.module_job(self.db,[approved,self.parts[1]],self.dest,[],
                       self.q|dict(versions=[b.pair.CHARGER,""]),geometry=self.geometry)
        b.check_page(j)
        self.assertEqual(len(j["layout"]["frames"]),2)
        self.assertEqual([r["part"] for r in j["aiEvidence"]],[1])

    def test_family_reference_can_be_confirmed_without_a_service(self):
        self.data[1]["docs"][0].update(exact=False)
        figure=self.data[1]["figures"][0]
        figure.update(variant="AMS1117-5.0",selected=False,manual=True)
        part=self.parts[1]
        with patch.object(ai,"model_settings",return_value=None),patch.object(ai,"infer") as http:
            options=b.options(self.db,[1])
            self.assertTrue(options["ai"])
            ref=options["items"][0]["refs"][0]
            self.assertIn("5.0",ref["warning"])
            self.assertFalse(ref["preset"])
            draft=dict(engine="paste",figure=ref["id"],token=ref["token"])
            with self.assertRaisesRegex(ValueError,"核对图中型号"):
                ai.brief(self.db,part,draft,self.geometry)
            draft["checked"]=ref["token"]
            request=ai.brief(self.db,part,draft,self.geometry)
            self.assertIn("VOUT(TAB)",request["prompt"])
            self.assertIn("默认应用电路",request["prompt"])
            draft["answer"]=json.dumps(dict(ai.local_plan("C347222",{}),task=request["task"]))
            draft["goal"]="改变了用途"
            with self.assertRaisesRegex(ValueError,"不属于本次任务"):
                ai.generate(self.db,[part],{"1":draft},None,self.geometry)
            http.assert_not_called()
            self.assertFalse(figure["selected"])
            figure["page"]+=1
            with self.assertRaisesRegex(ValueError,"已改变"):
                ai.brief(self.db,part,draft,self.geometry)

    def test_generic_handoff_routes_new_device(self):
        part=self.parts[1]|dict(code="C9999",part="TEST",model="TEST")
        self.parts[1]=part
        self.symbols["C9999"]=symbol("C9999","TEST",[-40,-20,40,20],
            [[0,-30,"bottom","GND"],[50,0,"right","OUT"],[-50,0,"left","IN"]])
        self.data[1]["figures"][0].update(selected=False)
        ref=ai.references(self.db,part)[0]
        draft=dict(engine="paste",figure=11,checked=ref["token"])
        with patch.object(ai,"model_settings",return_value=None),patch.object(ai,"infer") as http:
            brief=ai.brief(self.db,part,draft,self.geometry)
            result=ai.local_plan("C347222",{})
            del result["pins"]["4"]
            draft["answer"]=json.dumps(dict(result,task=brief["task"]))
            job=b.module_job(self.db,[part],self.dest,[],dict(mode="ai",versions=[""],drafts={"1":draft}),
                             geometry=self.geometry)
            b.check_page(job)
            self.assertEqual(job["plan"]["components"]["U1"]["pins"]["3"],"M1_VIN")
            self.assertEqual(job["layout"]["noConnect"],[])
            ai.verify_sources(self.db,job["aiEvidence"])
            self.data[1]["figures"][0].update(selected=True)
            with self.assertRaises(ValueError):
                ai.verify_sources(self.db,job["aiEvidence"])
            http.assert_not_called()

    def test_fallback_not_treated_as_a_circuit(self):
        self.data[0]["figures"][0].update(fallback=True,selected=False)
        self.assertFalse(b.options(self.db,[0])["ai"])
        self.data[0]["figures"][0].update(selected=True)
        ref=b.options(self.db,[0])["items"][0]["refs"][0]
        self.assertTrue(ref["warning"])
        self.assertFalse(ref["preset"])
        self.data[0]["figures"][0].update(fallback=False,manual=True,selected=False)
        self.assertTrue(b.options(self.db,[0])["ai"])

    def test_messages_default_goal_with_checked_family(self):
        part=self.parts[1]|dict(code="C9999",part="TEST-33",model="TEST")
        self.parts[1]=part
        self.data[1]["docs"][0]["exact"]=False
        self.symbols["C9999"]=symbol("C9999","TEST-33",[-40,-20,40,20],
            [[0,-30,"bottom","GND"],[50,0,"right","OUT"],[-50,0,"left","IN"]])
        ref=ai.references(self.db,part)[0]
        draft=dict(engine="vision",figure=11,token=ref["token"])
        config=dict(base="http://localhost:1234",kind="messages",model="demo",label="demo · localhost")
        result=ai.local_plan("C347222",{})
        del result["pins"]["4"]
        with patch.object(ai,"model_settings",return_value=config),patch.object(ai,"build_opener") as opener:
            with self.assertRaisesRegex(ValueError,"核对图中型号"):
                ai.generate(self.db,[part],{"1":draft},config["label"],self.geometry)
            opener.assert_not_called()
            draft["checked"]=ref["token"]
            call=opener.return_value.open
            response=dict(content=[dict(type="text",text=json.dumps(result))])
            call.return_value=BytesIO(json.dumps(response).encode())
            row,module,_=ai.generate(self.db,[part],{"1":draft},config["label"],self.geometry)[1]
            self.assertEqual(len(module["layout"]["components"]),3)
            req=call.call_args.args[0]
            self.assertEqual(req.full_url,config["base"]+"/v1/messages")
            content=json.loads(req.data)["messages"][0]["content"]
            self.assertIn("默认应用电路",content[0]["text"])
            self.assertIn("系列型号",content[0]["text"])
            self.assertEqual(content[1]["type"],"image")

    def test_approved_version_can_be_kept_or_redrafted(self):
        part=self.parts[1]
        row=dict(version=1,variant="approved")
        layout=dict(nets={"VIN":[]})
        matches={1:[(row,dict(layout=layout,notes="test"),"approved")]}
        with patch.object(b,"matches",return_value=matches):
            options=b.options(self.db,[1])
            self.assertTrue(options["ai"])
            self.assertEqual(options["items"][0]["modules"][0]["sha"],"approved")
            job=b.module_job(self.db,[part],self.dest,[],self.q|dict(versions=[""]),geometry=self.geometry)
            self.assertEqual(job["aiEvidence"][0]["part"],1)
            with self.assertRaises(ValueError):
                b.module_job(self.db,[part],self.dest,[],self.q|dict(versions=["bad"]),geometry=self.geometry)

    def test_materials_by_value_and_model(self):
        mats=ai.ai_materials
        def lookup(terms):
            self.assertIn("4.7uF 16V 0805",terms)
            self.assertIn("DIODE01",terms)
            return {"res":{
                "4.7uF":dict(rows=[dict(code="C221",n="LOW",p="C0805",desc="容值:4.7uF;额定电压:10V;温度系数:X5R;"),
                                  dict(code="C222",n="UNKNOWN",p="C0805",desc="容值:4.7uF;额定电压:25V;"),
                                  dict(code="C223",n="PASS",p="C0805",desc="容值:4.7uF;额定电压:25V;温度系数:X5R;")]),
                "DIODE01":dict(rows=[dict(code="C224",n="DIODE01",p="SOD-123",desc="test")])}}
        cap=dict(value="4.7uF",minVoltage="16V",package="0805")
        diode=dict(kind="D",model="DIODE01",pins={"1":"VIN","2":"GND"})
        raw=ai.local_plan("C347222",{})
        raw["extras"]=[[cap,"VIN","GND"],diode]
        with patch.object(mats.common_parts,"load",return_value=[]):
            result,stock=mats.resolve(raw,{},lookup)
        entries=ai.validate_result(self.parts[1],result,self.symbols["C347222"],stock)
        self.assertEqual(entries["C1"]["code"],"C223")
        self.assertEqual(entries["D1"]["code"],"C224")
        self.assertEqual(entries["D1"]["pins"],diode["pins"])
        for bad in (dict(value="1uF"),dict(value="1uH"),dict(value="0V"),dict(value="4kΩ",terms=["no"])):
            with self.assertRaises(ValueError):
                mats.resolve(dict(raw,extras=[[bad,"A","B"]]),{},lambda t:self.fail(t))
        with self.assertRaises(ValueError):
            mats.resolve(dict(raw,extras=[diode|dict(model="do_something(1);")]),{},lambda t:self.fail(t))

    def test_runtime_model_consent_and_response(self):
        config=dict(base="http://127.0.0.1:11434/v1",kind="chat",model="demo",label="demo · localhost")
        part=self.parts[1]|dict(code="C9999",part="TEST",model="TEST")
        self.symbols["C9999"]=symbol("C9999","TEST",[-40,-20,40,20],
            [[0,-30,"bottom","GND"],[50,0,"right","OUT"],[-50,0,"left","IN"]])
        choices={"1":dict(engine="vision",figure=11,goal="5 V 转 3.3 V")}
        raw=ai.local_plan("C347222",{})
        del raw["pins"]["4"]
        response=dict(choices=[dict(message=dict(content=json.dumps(raw)))])
        with patch.object(ai,"model_settings",return_value=config),patch.object(ai,"build_opener") as opener:
            for token in ("",None,"other"):
                with self.assertRaises(ValueError):
                    ai.generate(self.db,[part],choices,token,self.geometry)
            with self.assertRaisesRegex(ValueError,"没有匹配的方案缓存"):
                ai.generate(self.db,[part],choices,"",self.geometry,cache_only=True)
            opener.assert_not_called()
            call=opener.return_value.open
            call.return_value=BytesIO(json.dumps(response).encode())
            row,module,_=ai.generate(self.db,[part],choices,config["label"],self.geometry)[1]
            self.assertEqual(len(module["layout"]["components"]),3)
            self.assertEqual(row["evidence"]["figure"],11)
            request=call.call_args.args[0]
            self.assertEqual(request.full_url,config["base"]+"/chat/completions")
            self.assertNotIn("session",request.data.decode())
            stats={}
            ai.generate(self.db,[part],choices,"",self.geometry,cache_only=True,stats=stats)
            self.assertEqual(stats,{"hits":1})
            self.assertEqual(call.call_count,1)
            self.assertEqual(ai.ai_service.count(self.db),1)
            for changed in (patch.dict(choices["1"],goal="新要求"),patch.dict(config,model="v2"),
                            patch.object(self.db,"image",return_value=b"edited figure")):
                with changed:
                    call.return_value=BytesIO(json.dumps(response).encode())
                    ai.generate(self.db,[part],choices,config["label"],self.geometry,stats=stats)
            self.assertEqual(stats,{"hits":1,"calls":3})
            self.assertEqual(ai.ai_service.count(self.db),4)
            call.return_value=BytesIO(b"{}")
            with self.assertRaises(ValueError):
                ai.generate(self.db,[part],deepcopy(choices),config["label"],self.geometry,refresh=True)
