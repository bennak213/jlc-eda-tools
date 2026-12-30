"""New design pipeline tests. Never connects to a real EDA session."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/jlc-image-schematic"
sys.path.insert(0, str(SKILL / "scripts"))
import auto_layout
import candidate_filter
import chip_flow as flow
import eda_tools
import routing_preflight as routing
sys.path.pop(0)


class Preflight(unittest.TestCase):
    def test_rails(self):
        nets = ["XL1509_GND","XL1509_12V","XL1509_5V","CPU_3V3","IP53_VIN","PGND","@GND",
                "SENSE_5V","GPIO_3V3","BAT_EN","IO2","XR_GND_TEST","X_5V_FB","@SW"]
        self.assertEqual(auto_layout.classify(nets, {"XL1509_5V":"Signal", "IO2":"Power"}),
                         {"XL1509_GND":"Ground","XL1509_12V":"Power","CPU_3V3":"Power",
                          "IP53_VIN":"Power","PGND":"Ground","IO2":"Power"})
        with self.assertRaises(ValueError):
            auto_layout.classify(nets, {"@SW":"Power"})

    def example(self):
        plan = dict(project="X",page="Y",decisions=["test"],sources=["fixture"],unresolved=[],components={})
        drawing = dict(parts={},routes=[dict(paths=[[[0,0],[50,0],[100,0]],[[50,0],[50,-60]],
                                                     [[50,0],[50,50],[-25,50]]])],terminals=[])
        for n, xy in enumerate([[0,0],[100,0],[50,-60],[-25,50]],1):
            ref = "J"+str(n)
            plan["components"][ref] = dict(code="C1",pins={"1":"@bus"},basis="fixture")
            drawing["parts"][ref] = ["header","TH",*xy,0,[xy]]
        return plan, drawing

    def test_split_verified_and_opt_in(self):
        plan, drawing = self.example()
        original = deepcopy(drawing)
        old, _, changes = routing.compile_routes(plan,drawing)
        self.assertFalse(changes)
        self.assertEqual(list(routing.junctions(old["layout"])), [(0,(50,0))])
        new, _, changes = routing.compile_routes(plan,drawing,True)
        self.assertEqual(changes[0]["added"], [25,0])
        self.assertEqual(drawing, original)
        self.assertEqual(new["layout"]["nets"], old["layout"]["nets"])
        self.assertFalse(list(routing.junctions(new["layout"])))

    def test_crossings_and_blocked(self):
        self.assertFalse(list(routing.junctions(dict(wires=[[[0,5,10,5]],[[5,0,5,10]]]))))
        plan, drawing = self.example()
        drawing["texts"] = [dict(x=45,y=30,text="keep")]
        self.assertFalse(routing.compile_routes(plan,drawing,True)[2])

    def test_filter_units_stock_fallback_and_preference(self):
        req = dict(C1=dict(terms=["cap","cap"],value="100nF",minVoltage="50V",package="C0603"))
        base = dict(category="贴片陶瓷电容",model="X",spec="100nF 50V",code="C1591",
                    preferred="C1591",package="C0603",value="100nF")
        prefs = candidate_filter.preferences(req,[base],[])
        self.assertEqual(candidate_filter.terms(req["C1"],prefs["C1"]),["C1591","cap"])
        ok = dict(n="X",p="C0603",code="C1591",desc="容值:0.1μF;额定电压:50V;")
        rows = [dict(ok,code="C9"),ok,ok,dict(ok,code="C2",desc="容值:100nF;额定电压:16V;"),
                dict(ok,code="C3",desc=""),dict(ok,code="C4",p="C06030")]
        response = [dict(res=dict(cap=dict(rows=rows)))]
        picked = candidate_filter.select(req,response,prefs)
        self.assertEqual(picked["codes"]["C1"],["C1591","C9"])
        self.assertEqual(picked["unverified"],1)
        self.assertEqual(candidate_filter.select(req,response,prefs,["C1591"])["codes"]["C1"],["C9"])
        self.assertNotEqual(candidate_filter.quantity("1mΩ"),candidate_filter.quantity("1MΩ"))
        self.assertEqual(candidate_filter.assess(dict(desc="精度:±20%;温度系数:X7R;"),
                         dict(maxTolerance="10%",dielectric="X7R")), (["maxTolerance"], []))
        self.assertEqual(candidate_filter.assess(dict(desc="额定电流:3000mA;饱和电流(Isat):4A;"),
                         dict(minCurrent="3A",minSaturation="5A")), (["minSaturation"], []))

    def test_cache_coalescing_and_refresh(self):
        names = ["DMT_SchematicPage.create","DMT_Schematic.createSchematicPage","DM_Schematic",
                 "SCH_Schematic","SCH_Document.getDocumentSource"]
        with tempfile.TemporaryDirectory() as tmp, patch.object(eda_tools,"query",return_value={"returns":{}}) as read:
            path = Path(tmp)/"build1"
            first, info = eda_tools.load_docs("",path,names)
            self.assertEqual(read.call_count,3)
            self.assertEqual(len(info["checkDirectory"]),2)
            self.assertEqual(eda_tools.load_docs("",path,names)[1]["cacheHits"],3)
            self.assertEqual(read.call_count,3)
            self.assertEqual(eda_tools.load_docs("",path,names,True)[0],first)
            self.assertEqual(read.call_count,6)
            (path/"DMT_Schematic.json").write_text("{}",encoding="utf-8")
            self.assertEqual(eda_tools.load_docs("",path,names)[1]["cacheHits"],2)
            self.assertEqual(eda_tools.load_docs("",Path(tmp)/"build2",names)[1]["cacheHits"],0)


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.out = self.base / "work"
        self.recipe = self.base / "recipe.json"
        self.data = dict(model="TEST-NEW",plan=str(SKILL/"assets/design-plan.json"),
                         layout=str(SKILL/"assets/batch-layout.json"))
        self.refs = patch.object(flow.references.db,"DB",self.base/"empty.db")
        self.refs.start()
        self.addCleanup(self.refs.stop)
        self.parts = patch.object(flow.common_parts,"load",return_value=[])
        self.parts.start()
        self.addCleanup(self.parts.stop)

    def execute(self, *args):
        return flow.execute(flow.parser().parse_args(list(map(str,args))))

    def prepare(self, *where):
        self.recipe.write_text(json.dumps(self.data),encoding="utf-8")
        return self.execute("prepare",self.recipe,"--out",self.out,"--project","P",*where)["review"]["action"]

    def test_model_only_offline(self):
        result = self.execute("prepare","--model","TEST-NEW","--out",self.out)
        self.assertEqual(result["stage"],"search")
        self.assertFalse((self.out/"prepared.json").exists())

    def test_approved_brief_has_exact_preview_without_live_calls(self):
        from test_library import fixture
        lib = flow.batch.batch_plan.library
        obj = fixture()
        obj["scenario"] = dict(function="输入滤波",conditions="测试条件",redesign="复核边界")
        with flow.closing(lib.connect(self.base/"modules.sqlite3")) as db:
            lib.accept(db,obj,lib.digest(lib.encode(obj)))
        with patch.object(flow.batch,"checked_client",side_effect=AssertionError("no EDA")), \
             patch.object(flow,"candidates",side_effect=AssertionError("no search")):
            result = self.execute("prepare","--model","DEMO-RES","--session","s","--out",self.out)
        self.assertEqual(result["status"],"select_module")
        note = Path(result["brief"]).read_text("utf8")
        for key in ("测试条件","复核边界","DEMO-RES"):
            self.assertIn(key,note)
        self.assertIn(next((self.out/"approved").glob("*.png")).name,note)
        self.assertNotIn("review",result)

    def test_unresolved_stops_before_catalog_and_geometry(self):
        draft = self.base/"partial.json"
        draft.write_text(json.dumps(dict(decisions=["5V 输出"],unresolved=["电流？","启用 PG？"])),encoding="utf8")
        self.data.update(plan=str(draft),unresolved=[" 电流？ "])
        self.recipe.write_text(json.dumps(self.data),encoding="utf8")
        with patch.object(flow.batch,"checked_client",side_effect=AssertionError("no EDA")), \
             patch.object(flow,"candidates",side_effect=AssertionError("no search")):
            result = self.execute("prepare",self.recipe,"--session","s","--out",self.out)
        self.assertEqual(result["pending"],["电流？","启用 PG？"])
        self.assertEqual(result["status"],"needs_input")
        self.assertIn("5V 输出",Path(result["brief"]).read_text("utf8"))
        self.assertFalse((self.out/"prepared.json").exists())

    def test_target_conflicts_collected_before_material_search(self):
        self.recipe.write_text(json.dumps(self.data),encoding="utf8")
        def target(job, opts, **extra):
            self.assertEqual(opts.mode,"inspect")
            self.assertFalse(job["plan"]["components"])
            self.assertEqual(extra["inspection_client"],"exe")
            return dict(used=["u3","C21"],named=["GND","3V3","RS485_TX"],schematic="S")
        with patch.object(flow.batch,"checked_client",return_value=("exe","edition","build")), \
             patch.object(flow.batch,"invoke",side_effect=target), \
             patch.object(flow,"candidates",side_effect=AssertionError("no search")):
            for where in ("--new-page","--page"):
                folder = self.base/where
                result = self.execute("prepare",self.recipe,"--project","P",where,"S","--share","GND",
                                      "--session","s","--out",folder)
                self.assertEqual(result["status"],"target_conflict")
                self.assertEqual(result["targetCheck"]["occupied"],["U3","C21"])
                self.assertEqual(result["targetCheck"]["netConflicts"],["3V3","RS485_TX"])
                self.assertNotIn("review",result)
                self.assertFalse((folder/"prepared.json").exists())

    def test_inspection_keeps_same_review_version(self):
        action = self.prepare("--new-page","S")
        info = dict(used=["U1"],named=["GND_A"],schematic="S")
        with patch.object(flow.batch,"checked_client",return_value=("exe","edition","build")), \
             patch.object(flow.batch,"invoke",return_value=info) as invoke,patch.object(flow,"warm",return_value={}):
            folder = self.base/"live"
            result = self.execute("prepare",self.recipe,"--project","P","--new-page","S",
                                  "--session","s","--out",folder)
            self.assertEqual(invoke.call_count,1)
            self.assertEqual(invoke.call_args.args[1].mode,"inspect")
            self.assertTrue(result["targetCheck"]["checked"])
            self.assertEqual(result["review"]["action"],action)
            self.assertIn("已只读核对 S",(folder/"方案核对.md").read_text("utf8"))

    def test_missing_stock_reports_all_before_compile(self):
        self.recipe.write_text(json.dumps(self.data),encoding="utf8")
        with patch.object(flow,"compile_job",side_effect=AssertionError("no placement")):
            result = self.execute("prepare",self.recipe,"--out",self.out,"--unavailable","C1591","C25804")
        self.assertEqual(result["status"],"material_conflict")
        self.assertEqual(len(result["pending"]),2)
        self.assertNotIn("review",result)
        self.assertFalse((self.out/"prepared.json").exists())

    def test_installed_script_prefers_active_workspace_and_explicit_root(self):
        current = self.base / "workspace"
        db = current / "local-library"
        db.mkdir(parents=True)
        with patch.object(eda_tools,"workspace",return_value=current):
            self.assertEqual(eda_tools.api_folder("jlceda","1"),current/"tmp/eda-tools/api/jlceda-1")
            result = self.execute("prepare","--model","TEST-NEW","--out",self.out)
            self.assertEqual(Path(result["library"]),db)
            another = self.execute("prepare","--model","TEST-NEW","--library-dir",self.base,
                                   "--out",self.base/"other")
            self.assertEqual(Path(another["library"]),self.base)

    def test_approval_and_modified_plan(self):
        with patch.object(flow.batch, "invoke",side_effect=AssertionError("EDA call")):
            action = self.prepare("--page","X")
            with self.assertRaisesRegex(ValueError,"确认"):
                self.execute("draw",self.out,"--session","s","--reply","确认")
            path = self.out/"plan.json"
            plan = flow.design_check.load(path)
            plan["page"] = "elsewhere"
            path.write_text(json.dumps(plan),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"已改变"):
                self.execute("draw",self.out,"--session","s","--reply",action)
            self.assertFalse((self.out/"checkpoint.json").exists())

    def test_existing_and_new_page_resume(self):
        for new in (False, True):
            self.out = self.base / ("new" if new else "existing")
            action = self.prepare("--new-page" if new else "--page","parent" if new else "X")
            modes = []
            def invoke(job,opts):
                modes.append(opts.mode)
                if opts.mode != "inventory":
                    flow.review_card.verify(job,opts)
                if opts.mode=="create":
                    return {"page":"X","project":"P"}
                self.assertEqual(opts.page,"X")
                if opts.mode=="inventory":
                    return dict(used=["U99"],baseline="[]")
                self.assertEqual(job["baseline"],"[]")
                if opts.mode=="place":
                    return dict(paused=True,parts=6)
                return dict(saved=True,drc=dict(local=[]),timings={})
            with patch.object(flow.batch,"invoke",side_effect=invoke), patch.object(flow.batch,"export"):
                cmd = ["draw",self.out,"--session","s","--reply",action,"--pause-after-placement"]
                self.assertTrue(self.execute(*cmd)["paused"])
                with self.assertRaisesRegex(ValueError,"写入记录"):
                    self.execute(*cmd)
                with self.assertRaisesRegex(ValueError,"上次调用"):
                    self.execute("resume",self.out,"--session","s")
                self.assertTrue(self.execute("resume",self.out,"--session","s","--previous-ended")["saved"])
                with self.assertRaisesRegex(ValueError,"完成"):
                    self.execute(*cmd)
            self.assertEqual(modes,(["create"] if new else [])+["inventory","place","resume"])

    def test_failed_create_cannot_retry(self):
        action = self.prepare("--new-page","S")
        with patch.object(flow.batch,"invoke",side_effect=TimeoutError) as call:
            for _ in range(2):
                with self.assertRaises(OSError):
                    self.execute("draw",self.out,"--session","s","--reply",action)
            self.assertEqual(call.call_count,1)

    def test_continue_after_new_page_ack_only_if_guarded_inventory_passes(self):
        action = self.prepare("--new-page","S")
        draw = ["draw",self.out,"--session","s","--reply",action]
        recover = [*draw,"--created-page","X","--pause-after-placement"]
        modes = []
        def check(job, opts):
            modes.append(opts.mode)
            self.assertEqual((opts.page,opts.new_page),("X","S"))
            if opts.mode=="inventory":
                return dict(used=[],baseline="[]")
            return dict(paused=True,parts=6)
        with patch.object(flow.batch,"invoke",side_effect=TimeoutError):
            with self.assertRaisesRegex(ValueError,"创建"):
                self.execute(*recover)
            with self.assertRaises(TimeoutError):
                self.execute(*draw)
        with patch.object(flow.batch,"invoke",side_effect=ValueError("非目标空白页")):
            with self.assertRaisesRegex(ValueError,"空白页"):
                self.execute(*recover)
            self.assertFalse((self.out/"created.json").exists())
        with patch.object(flow.batch,"invoke",side_effect=check):
            self.assertTrue(self.execute(*recover)["paused"])
            self.assertEqual(modes,["inventory","place"])
            self.assertEqual(flow.design_check.load(self.out/"created.json")["page"],"X")

    def test_auto_layout_and_reference_anchors(self):
        self.data.update(symbols=str(SKILL/"assets/auto-symbols.json"),hints=str(SKILL/"assets/auto-hints.json"))
        del self.data["layout"]
        self.assertIsNone(self.prepare())
        self.assertTrue((self.out / "preview.svg").exists())
        drawing = flow.design_check.load(self.out/"layout.json")
        copy = deepcopy(drawing)
        for k, part in drawing["parts"].items():
            copy["parts"][k] = part[2:5]
        flow.complete_anchors(flow.design_check.load(self.out/"plan.json"),copy,
                              flow.design_check.load(self.out/"symbols.json"))
        self.assertEqual(copy,drawing)

    @unittest.skipUnless(shutil.which("node"),"Node.js")
    def test_live_helpers_with_mock(self):
        subprocess.run(["node",str(ROOT/"tests/chip_flow_mock.js")],check=True,timeout=15)
