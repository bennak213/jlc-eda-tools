import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT/"skills/jlc-pcb-layout"
sys.path.insert(0,str(SKILL/"scripts"))
import pcb
from pcb_geometry import audit
from pcb_planner import eligible, plan
from pcb_native import check_outline


def demo():
    return pcb.read(SKILL/"assets/demo.json")


def linked():
    board = demo()
    board.update(project="test",pcb="board",native=True,build="test-1",
                 nativeRules={"testRule":8},ratlines=3,unsupported=[],drcPassed=False,
                 outline=[[0,0,850,0],[850,0,850,490],[850,490,0,490],[0,490,0,0]])
    parts = {}
    for ref,part in board["parts"].items():
        part.update(id="id-"+ref,rotation=0,bom="no" if ref=="TP1" else "yes")
        parts[ref] = dict(footprint=part["footprint"],code=part["code"],bom=part["bom"],
                          pins={p[0]:p[1] for p in part["pads"]})
    return board,{"components":parts}


class PCBTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result,cls.report = plan(demo())

    def test_route(self):
        before = demo()
        self.assertIn("OVERLAP",{e[0] for e in audit(before)["errors"]})
        self.assertEqual(self.report["opens"],{})
        self.assertEqual(self.report["errors"],[])
        self.assertEqual(self.report["failed"],[])
        self.assertEqual(self.report["vias"],1)
        self.assertEqual(len(self.report["trials"]),3)
        self.assertEqual(self.result["parts"]["J2"],before["parts"]["J2"])
        self.assertNotEqual(self.result["parts"]["R1"]["x"],130)
        self.assertFalse(pcb.prepare(before)[1])

    def test_different_layers_without_via(self):
        b = deepcopy(self.result)
        b["vias"] = []
        self.assertIn("UART_TX",audit(b)["opens"])

    def test_same_name_does_not_bridge_a_gap(self):
        b = deepcopy(self.result)
        row = next(t for t in b["tracks"] if t[0]=="DATA")
        row[5] -= 30
        self.assertIn("DATA",audit(b)["opens"])

    def test_crossing_and_wrong_layer(self):
        b = deepcopy(self.result)
        b["tracks"].append(["CROSS",2,8,160,265,160,315])
        self.assertNotIn("SHORT",{e[0] for e in audit(b)["errors"]})
        b["tracks"][-1][1] = 1
        self.assertIn("SHORT",{e[0] for e in audit(b)["errors"]})

    def test_clearance_and_keepout(self):
        b = deepcopy(self.result)
        b["tracks"].extend([["OTHER",1,8,145,300,180,300],["BAD",1,8,340,270,460,270]])
        self.assertTrue({"CLEARANCE","COPPER_KEEPOUT"}<={e[0] for e in audit(b)["errors"]})

    def test_denied_moves(self):
        b = demo()
        b["parts"]["R1"]["locked"] = True
        with self.assertRaisesRegex(ValueError,"锁定"):
            plan(b)
        b = demo()
        b["tracks"].append(["DATA",1,8,80,290,100,290])
        with self.assertRaisesRegex(ValueError,"已有铜"):
            plan(b)

    def test_net_policy(self):
        for n in ["SYS_GND","F103_XI","CELL_POS","USB_5V","$1N77","VCC","PHASE_SW","UART_RX_P",
                  "F103_OSC32O","F103_PA13/SWDIO","F103_PB2/BOOT1","MCU:NRST"]:
            self.assertFalse(eligible(n,{n:"signal"}))
        self.assertFalse(eligible("CUSTOM",{}))
        b = demo()
        b["plan"]["classes"].pop("DATA")
        result,r = plan(b)
        self.assertIn("DATA",r["manual"])
        self.assertFalse(any(t[0]=="DATA" for t in result["tracks"]))

    def test_partial_route_not_kept(self):
        b = demo()
        # An accessible third pad lets the first branch succeed before the layer change fails.
        b["parts"]["TP2"] = dict(footprint="DEMO-TP",code="DEMO5",locked=True,layer=1,
                                 x=250,y=420,body=[225,400,275,440],
                                 pads=[["1","UART_TX",1,250,420,25,25,"circle"]])
        complete,report = plan(b)
        self.assertEqual(report["opens"],{})
        self.assertTrue(any(t[0]=="UART_TX" for t in complete["tracks"]))
        del b["rules"]["via"]
        result,rep = plan(b)
        self.assertEqual(rep["failed"],["UART_TX"])
        self.assertFalse(any(t[0]=="UART_TX" for t in result["tracks"]))

    def test_missing_geometry_and_units(self):
        for field,value in [("unit","mm"),("layers",[1,2,15,16]),("unsupported",["pour"]),
                            ("pours",["GND"]),("holes",[[20,20,5]]),("slots",[[100,100,20,5]])]:
            b = demo()
            b[field] = value
            with self.assertRaises(ValueError):
                plan(b)
        b = demo()
        b["parts"]["R1"]["pads"][0][5] = 0
        with self.assertRaises(ValueError):
            audit(b)

    def test_dnp_and_nc(self):
        b,n = linked()
        self.assertEqual(pcb.intake(n)["parts"]["TP1"]["bom"],"no")
        b["parts"]["TP1"]["bom"]="yes"
        self.assertEqual(pcb.net_diff(n,b),[["BOM","TP1","no","yes"]])
        n["noConnect"]=["TP1.1"]
        with self.assertRaisesRegex(ValueError,"noConnect"):
            pcb.intake(n)
        n["components"]["TP1"]["pins"]["1"]=""
        self.assertEqual(pcb.intake(n)["noConnect"],["TP1.1"])

    def test_native_evidence(self):
        b,n = linked()
        self.assertEqual(len(pcb.native_issues(b)),2)
        b.update(ratlines=0,drcPassed=True)
        self.assertEqual(pcb.native_issues(b),[])
        del b["drcPassed"]
        self.assertEqual(len(pcb.native_issues(b)),1)
        with self.assertRaisesRegex(ValueError,"DRC"):
            pcb.prepare(b,n)

    def test_cli_offline(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            def cli(*args):
                return subprocess.run([sys.executable,"-B","-X","utf8",str(SKILL/"scripts/pcb.py"),*args],
                                      capture_output=True,encoding="utf8",timeout=20)
            out = dest/"plan"
            run = cli("plan",SKILL/"assets/demo.json","--out",out)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertIsNone(json.loads(run.stdout)["action"])
            self.assertEqual({p.name for p in out.iterdir()},{"before.svg","preview.svg","plan.json","方案核对.md"})
            job = out/"plan.json"
            actual = dest/"actual.json"
            pcb.save(actual,pcb.read(job)["expected"])
            run = cli("verify",job,"--actual",actual,"--out",dest/"verify")
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertIsNone(json.loads(run.stdout)["netDiff"])
            run = cli("apply",job,"--session","unused","--reply","同意","--out",dest/"apply")
            self.assertNotEqual(run.returncode,0)
            self.assertIn("未确认当前版本",run.stderr)
            self.assertFalse((dest/"apply").exists())

    def test_schematic_binding(self):
        b,n = linked()
        self.assertEqual(len(pcb.intake(n)["nets"]),3)
        self.assertEqual(pcb.net_diff(n,b),[])
        b["parts"]["R1"]["pads"][0][1]="WRONG"
        b["parts"]["R1"]["code"]="CHANGED"
        with self.assertRaisesRegex(ValueError,"图板不一致"):
            pcb.prepare(b,n)
        self.assertEqual({e[0] for e in pcb.net_diff(n,b)},{"PART","PIN"})

    def test_orientation_independent_readback(self):
        b = deepcopy(self.result)
        b["tracks"].reverse()
        t = b["tracks"][0]
        t[3:] = t[5:]+t[3:5]
        self.assertEqual(pcb.compare(self.result,b),[])
        b["tracks"].append(t)
        self.assertTrue(pcb.compare(self.result,b))
        self.assertRaises(ValueError, check_outline,{"outline":[]},b["box"])

    def test_confirmation_invalidated(self):
        job,action,_ = pcb.prepare(*linked())
        self.assertTrue(action)
        self.assertTrue(pcb.verify_review(job,action))
        with self.assertRaises(ValueError):
            pcb.verify_review(job,"同意")
        bad = deepcopy(job)
        bad["expected"]["tracks"][0][2] += 1
        with self.assertRaises(ValueError):
            pcb.verify_review(bad,action)
        bad = deepcopy(job)
        bad["source"]["pcb"]="another-board"
        with self.assertRaises(ValueError):
            pcb.verify_review(bad,action)

    @unittest.skipUnless(shutil.which("node"),"requires Node.js for editor mocks")
    def test_editor(self):
        job,action,_ = pcb.prepare(*linked())
        data = pcb.verify_review(job,action)
        p = subprocess.run(["node",str(ROOT/"tests/pcb_editor_mock.js")],
                           input=json.dumps(data),capture_output=True,encoding="utf8",timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn("passed",p.stdout)
