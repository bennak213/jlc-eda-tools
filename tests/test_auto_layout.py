"""Use library geometry only. No live session or user database needed."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/jlc-image-schematic"
sys.path.insert(0, str(SKILL / "scripts"))
import auto_layout
import batch
from ortho import Router, line
sys.path.pop(0)


class AutoLayout(unittest.TestCase):
    def setUp(self):
        self.plan, self.symbols, self.hints = [
            batch.design_check.load(SKILL / "assets" / (name+".json"))
            for name in ("design-plan", "auto-symbols", "auto-hints")]

    def generate(self):
        return auto_layout.generate(self.plan,self.symbols,self.hints)

    def test_compact_auto_expands_both_parallel_capacitors(self):
        parts = self.plan["components"]
        parts["C21,C22"] = parts.pop("C21")
        self.symbols["C22"] = self.symbols["C21"]
        for ref,part in parts.items():
            part["pins"] = list(part["pins"].values())
            part["spec"] = self.hints["specs"][ref.split(",")[0]]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            dest = folder/"auto"
            batch.write_json(folder/"compact.json",self.plan)
            batch.write_json(folder/"symbols.json",self.symbols)
            subprocess.run([sys.executable,"-X","utf8","-B",str(SKILL/"scripts/batch.py"),
                            "auto","compact.json","--symbols","symbols.json","--out","auto"],
                           cwd=folder,check=True,capture_output=True)
            plan = batch.design_check.load(dest/"plan.json")
            layout = batch.design_check.load(dest/"layout.json")
            job = batch.batch_plan.prepare(plan,layout)
            self.assertEqual(set(plan["components"]),set(self.symbols))
            self.assertEqual(plan["components"]["C22"]["pins"],{"1":"GND","2":"3V3"})
            self.assertEqual(job["specs"]["C22"],self.hints["specs"]["C21"])
            self.assertNotEqual(layout["parts"]["C21"][2:4],layout["parts"]["C22"][2:4])

    def test_zero_coordinates_and_connectivity(self):
        result = self.generate()
        self.assertEqual(result,self.generate())
        layout,svg,stats = result
        ElementTree.fromstring(svg)
        self.assertEqual(stats["parts"],6)
        self.assertEqual(layout["parts"]["D1"][4],180)
        # Signal bus branches are collinear at the protection and termination pins.
        r,d = [layout["parts"][r][5] for r in ("R4","D1")]
        self.assertEqual(r["1"][0],d["2"][0])
        self.assertEqual(r["2"][0],d["1"][0])
        occupied=set()
        for route in layout["routes"]:
            cells=set()
            for start,end in route["paths"]:
                self.assertNotEqual(start,end)
                cells.update(line(tuple(start),tuple(end)))
            self.assertFalse(occupied & cells)
            occupied.update(cells)
        self.assertEqual(sum(t[0]=="Ground" for t in layout["terminals"]),5)
        self.assertEqual(sum(r.get("label")=="RS485_DIR" for r in layout["routes"]),1)
        job=batch.batch_plan.prepare(self.plan,layout)
        self.assertEqual(sum(len(v) for v in job["layout"]["nets"].values()),20)

    def test_reject_stale_geometry_or_crowded_region(self):
        self.hints["area"]=[0,0,70,70]
        with self.assertRaises(ValueError):
            self.generate()
        self.hints.pop("area")
        self.symbols["R3"]["code"]="C999"
        with self.assertRaises(ValueError):
            self.generate()

    def test_obstacle_and_no_route(self):
        router=Router([],{},[0,0,100,100])
        router.block={(50,y) for y in range(0,80,5)}
        path=router.search((10,30),(1,0),{(80,30)})
        self.assertTrue(path)
        self.assertFalse(set(path)&router.block)
        router.block.update((50,y) for y in range(80,101,5))
        self.assertIsNone(router.search((10,30),(1,0),{(80,30)}))

    def test_unnamed_and_nc(self):
        parts=self.plan["components"]
        self.plan["components"]={r:parts[r] for r in ("U3","R3")}
        self.symbols={r:self.symbols[r] for r in self.plan["components"]}
        self.hints={"rails":{"3V3":"Power","GND":"Ground"}}
        parts["U3"]["pins"]={"1":"@1","2":None,"3":None,"4":None,"5":"GND",
                             "6":None,"7":None,"8":"3V3"}
        parts["R3"]["pins"]["2"]="@1"
        layout,_,_=self.generate()
        self.assertFalse(any(r.get("label") for r in layout["routes"]))
        self.assertEqual(len(layout["routes"]),4)
        self.assertEqual(layout["parts"]["R3"][4],90)
        self.assertTrue(layout["parts"]["R3"][2]<layout["parts"]["U3"][2])

    def test_logic_input_between_supply_pins(self):
        self.plan["components"]={"U2":dict(code="C82942",basis="pinout",
            pins={"1":"5V","2":"GND","3":"5V","4":None,"5":"3V3"})}
        self.symbols={"U2":dict(code="C82942",name="ME6211C33M5G-N",footprint="SOT-23-5",
            body=[-40,-22,40,22],pins={"1":[-50,10,"left"],"2":[-50,0,"left"],
            "3":[-50,-10,"left"],"4":[50,-10,"right"],"5":[50,10,"right"]})}
        self.hints={}
        layout,_,_=self.generate()
        self.assertIn("GND",[r.get("label") for r in layout["routes"]])
        self.assertEqual(set(t[1] for t in layout["terminals"]),{"5V","3V3"})

    @unittest.skipUnless(shutil.which("node"),"需要 Node.js 验证 EDA 写入模拟")
    def test_auto_to_batch(self):
        layout,_,_=self.generate()
        job=batch.batch_plan.prepare(self.plan,layout)
        proc=subprocess.run(["node",str(ROOT/"tests/batch_mock.js")],
            input=json.dumps(dict(job=job,source=batch.program(job))),
            capture_output=True,encoding="utf-8",timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)
        netlist=json.loads(proc.stdout)["netlist"]["components"]
        for ref,part in self.plan["components"].items():
            self.assertEqual(netlist[ref]["pins"],part["pins"])
