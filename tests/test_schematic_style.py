"""Regressions for rail endpoints, grounding and reviewed symbol copies."""
from pathlib import Path
from copy import deepcopy
import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"skills/jlc-image-schematic/scripts"))
import auto_layout
import batch_plan
import layout_preview
from reuse import prefix_nets
import review_card
import symbol_style
sys.path.pop(0)


class SchematicAppearance(unittest.TestCase):
    def test_offline_module_previews_and_prefixed_copy(self):
        lib = batch_plan.library
        if not lib.DEFAULT.exists():
            self.skipTest("没有本机验收版")
        db = sqlite3.connect(lib.DEFAULT.resolve().as_uri()+"?mode=ro",uri=True)
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT model,variant,version FROM modules"):
            with self.subTest(model=row["model"],variant=row["variant"]):
                module,_ = lib.extract(db,*row,[690,445],["U630","C637","R633"])
                job = batch_plan.prepare(module,project="复核",page=row["model"])
                original = lib.encode(job)
                svg,_ = layout_preview.review(job,"example")
                ET.fromstring(svg)
                self.assertEqual(lib.encode(job),original)
                if row["model"]!="TPS63070" or row["version"]!=1 or "轻载节能" not in row["variant"]:
                    continue
                self.assertEqual(job["layout"]["noConnect"],["U1.6"])
                self.assertIn(">U1<",svg)
                self.assertIn(">FB2<",svg)
                prefix_nets(module["layout"],"POWER_TEST_",[])
                prefixed = batch_plan.prepare(module,project="复核",page=row["model"])
                svg,warnings = layout_preview.review(prefixed,"example")
                self.assertIn("POWER_TEST_T630_PG",svg)
                self.assertTrue(any("水平线长" in w for w in warnings))
                self.assertTrue(any("GND" in w and "压住" in w for w in warnings))
                self.assertEqual(warnings,batch_plan.layout_warnings(prefixed["layout"]))
                part = next(c for c in module["layout"]["components"] if c["ref"]=="U1")
                part["symbolCopy"]["pins"]["6"][0]+=5
                with self.assertRaisesRegex(ValueError,"副本引脚"):
                    batch_plan.prepare(module,project="复核",page=row["model"])

    def test_auto_label_slides_without_moving_fixed_geometry(self):
        layout = dict(components=[],terminals=[],texts=[],labelAt=[None,None],
                      wires=[[[0,0,100,0]],[[80,-20,80,20]]],wireNets=["CELL_POS",""])
        original = deepcopy(layout)
        batch_plan.style_flags(layout)
        self.assertEqual(layout["labelAt"][0],[35,0])
        self.assertEqual(layout["wires"],original["wires"])
        self.assertEqual(layout["wireNets"],original["wireNets"])
        # The user supplied an explicit anchor. Report the conflict without moving it.
        layout["labelAt"][0] = [55,0]
        batch_plan.style_flags(layout)
        self.assertEqual(layout["labelAt"][0],[55,0])
        self.assertTrue(any("CELL_POS" in w and "压住" in w for w in batch_plan.layout_warnings(layout)))

    def test_final_review_marks_long_labels_and_nc_without_mutating_job(self):
        from tempfile import TemporaryDirectory
        plan = dict(project="P",page="T",decisions=[],sources=[],unresolved=[],
                    components={"U1":dict(code="C1",pins={"1":"TEST_<PG>","2":None})})
        layout = dict(components=[dict(ref="U1",name="DEMO",x=0,y=0,
                      pins=[dict(number="1",x=20,y=0),dict(number="2",x=-20,y=0)])],
                      wires=[[[20,0,65,0]],[[50,-20,50,20]]],wireNets=["TEST_<PG>",""],
                      labelAt=[[30,0],None],terminals=[],texts=[])
        job = dict(plan=plan,layout=layout)
        original = deepcopy(job)
        args = SimpleNamespace(project=None,page=None,share=[])
        with TemporaryDirectory() as tmp:
            info = review_card.save(Path(tmp),job,args)
            self.assertEqual(info["textWarnings"],2)
            self.assertEqual(info["version"],review_card.card(original,args)["version"])
            text = (Path(tmp)/"方案核对.md").read_text("utf8")
            self.assertIn("U1.2",text)
            self.assertIn("水平线长",text)
            self.assertIn("压住",text)
            svg = (Path(tmp)/"review.svg").read_text("utf8")
            self.assertIn("TEST_&lt;PG&gt;",svg)
            self.assertIn("stroke-dasharray",svg)
            self.assertIn("M-22 2 L-18 -2",svg)
            ET.fromstring(svg)
            self.assertEqual(original,job)

    def test_visible_text_boxes_but_not_hidden_attributes(self):
        layout = dict(components=[dict(ref="C1",name="CAP",nameExpression="22uF",x=0,y=0,pins=[],
                      attributes=[dict(key=key,x=10,y=10,valueVisible=True)
                                  for key in ("Designator","Name")])],
                      wires=[],wireNets=[],labelAt=[],texts=[],terminals=[])
        self.assertIn("文字可能重叠",batch_plan.layout_warnings(layout)[0])
        layout["components"][0]["attributes"][1]["valueVisible"] = False
        self.assertEqual(batch_plan.layout_warnings(layout),[])

    def test_right_output_shunt_and_return(self):
        plan = dict(project="布局验证",page="图三",sources=["给定图三"],decisions=["仅用于外观测试"],
                    unresolved=[], components={
            "U1":dict(code="C100",basis="示例引脚",pins={"1":"SYS_5V","2":"CELL_POS","3":"SYS_GND"}),
            "C17":dict(code="C101",basis="示例电容",pins={"1":"CELL_POS","2":"SYS_GND"})})
        symbols = {
            "U1":dict(code="C100",name="POWER",footprint="demo",body=[-35,-110,35,45],pins={
                "1":[45,30,"right","VOUT"],"2":[45,0,"right","BAT"],"3":[45,-95,"right","GND"]}),
            "C17":dict(code="C101",name="22uF",footprint="demo",body=[-9,-2,9,2],pins={
                "1":[0,20,"top"],"2":[0,-20,"bottom"]})}
        raw,svg,info = auto_layout.generate(plan,symbols,{"specs":{"C17":"22uF"}})
        layout = batch_plan.prepare(plan,raw)["layout"]
        self.assertFalse(info["layoutWarningCount"])
        self.assertEqual(len(layout["terminals"]),2)
        flags = {t["net"]:t for t in layout["terminals"]}
        power,ground = flags["SYS_5V"],flags["SYS_GND"]
        self.assertEqual(power["rotation"],270)
        self.assertEqual(power["nameAt"],[power["x"]+10,power["y"],2])
        self.assertEqual(ground["rotation"],0)
        self.assertEqual(ground["nameAt"],[ground["x"],ground["y"]-25,5])
        label = layout["labelAt"][layout["wireNets"].index("CELL_POS")]
        self.assertEqual(label[0],power["nameAt"][0])
        self.assertGreater(label[0],ground["x"])
        self.assertEqual(svg.count("SYS_GND"),1)
        cap = next(c for c in layout["components"] if c["ref"]=="C17")
        self.assertEqual(cap["nameExpression"],"22uF")
        self.assertTrue(all(p["x"]==ground["x"] for p in cap["pins"]))
        self.assertTrue(all(a["x"]>cap["x"] and a["rotation"]==0 for a in cap["attributes"]))

    def test_manual_flags_corrected_without_changing_ports_or_nets(self):
        layout = dict(terminals=[
            dict(kind="netflag",net="SYS_5V",type="Power",x=100,y=200,rotation=90),
            dict(kind="netflag",net="SYS_GND",type="Ground",x=100,y=100,rotation=270),
            dict(kind="netport",net="IN",type="IN",x=50,y=200,rotation=90)],
            wires=[[[50,200,100,200]],[[50,100,100,100]]],wireNets=["",""],labelAt=[None,None])
        batch_plan.style_flags(layout)
        p,g,port = layout["terminals"]
        self.assertEqual((p["rotation"],g["rotation"],port["rotation"]),(270,0,90))
        self.assertNotIn("nameAt",port)
        self.assertEqual(g["net"],"SYS_GND")
        layout["wires"].append([[0,160,100,160],[100,160,160,160],[100,160,100,130]])
        layout["wireNets"].append("CELL_POS")
        layout["labelAt"].append(None)
        batch_plan.style_flags(layout)
        self.assertEqual(layout["labelAt"][-1],[115,160])
        layout["wires"][1].append([100,100,100,65])
        with self.assertRaisesRegex(ValueError,"地符号下方"):
            batch_plan.style_flags(layout)

    @unittest.skipUnless(shutil.which("node"),"requires Node.js")
    def test_reflow_copy_check_and_reuse(self):
        copy = json.loads(subprocess.check_output(["node",str(ROOT/"tests/symbol_style_mock.js")],timeout=15))
        pins = {n:[x+300,y+400] for n,(x,y,*_) in copy["pins"].items()}
        plan = dict(components={"U1":dict(code="C16581",pins={n:"N"+n for n in pins})})
        raw = dict(parts={"U1":[copy["model"],copy["footprint"],300,400,0,pins]},symbolCopies={"U1":copy})
        layout,_ = batch_plan.expand(plan,raw)
        self.assertEqual(layout["components"][0]["symbolCopy"],copy)
        component = deepcopy(layout["components"][0])
        component.update(x=200,y=300,rotation=90)
        for pin in component["pins"]:
            x,y = copy["pins"][pin["number"]][:2]
            pin.update(x=200-y,y=300+x)
        batch_plan.library.validate_symbol_copy(component)
        component["pins"][0]["name"]="CHANGED"
        with self.assertRaisesRegex(ValueError,"副本引脚"):
            batch_plan.library.validate_symbol_copy(component)
        pins["9"][0] += 5
        with self.assertRaisesRegex(ValueError,"副本引脚几何"):
            batch_plan.expand(plan,raw)

    def test_offline_or_stale_review_cannot_write(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            review = dict(before={},after={"pins":[]},target=None)
            for target in (None,"personal"):
                review.update(target=target)
                reply = "确认符号 "+symbol_style.version(review)
                if target:
                    review["after"]["pins"].append("changed")
                (Path(tmp)/"review.json").write_text(json.dumps(review),encoding="utf8")
                with self.assertRaisesRegex(ValueError,"确认"):
                    symbol_style.create(SimpleNamespace(out=Path(tmp),reply=reply))
                self.assertFalse((Path(tmp)/"copy-started.txt").exists())
