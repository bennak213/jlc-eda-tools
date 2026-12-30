import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/jlc-image-schematic"
sys.path.insert(0, str(SKILL / "scripts"))
import batch
import batch_plan
import library
sys.path.pop(0)


class BatchTests(unittest.TestCase):
    def test_library_keeps_explicit_nc_and_rejects_wired_nc(self):
        m = dict(model="DEMO", variant="buffer", version=1, refMap={"U1":"U1"},
                 bom=[{"位号":"U1","立创编号":"C1","型号":"DEMO"}],
                 layout=dict(components=[dict(ref="U1")], nets={"GND":["U1.1"]},
                             noConnect=["U1.2"]))
        plan, _, _ = batch_plan.from_library(m, "project", "page")
        self.assertEqual(plan["components"]["U1"]["pins"], {"1":"GND","2":None})
        m["layout"]["nets"]["GND"].append("U1.2")
        with self.assertRaises(ValueError):
            batch_plan.from_library(m, "project", "page")

    def setUp(self):
        self.plan = batch.design_check.load(SKILL / "assets/design-plan.json")
        self.drawing = batch.design_check.load(SKILL / "assets/batch-layout.json")

    def compile(self):
        return batch_plan.prepare(self.plan, self.drawing)

    def test_ready(self):
        layout = self.compile()["layout"]
        self.assertEqual(len(layout["wires"]), 13)
        self.assertEqual(layout["wireNets"].count("RS485_DIR"), 1)
        self.assertIn([[615, 510, 615, 510]], layout["wires"])

    def test_visible_value_preserves_catalog_binding(self):
        self.drawing["displayNames"] = {"C21":"100nF"}
        part = next(c for c in self.compile()["layout"]["components"] if c["ref"]=="C21")
        self.assertEqual((part["nameExpression"],part["lcsc"],part["name"]),
                         ("100nF","C1591","CL10B104KB8NNNC"))
        self.drawing["displayNames"]["C99"] = "100nF"
        with self.assertRaisesRegex(ValueError, "显示名称"):
            self.compile()

    def test_closed_session_never_invoked(self):
        bridge = dict(connected=True, versionMatch=True, bridgeVersion="test")
        sessions = [dict(sessionId="old",status="closed"), dict(sessionId="another",status="alive")]
        def read(_, *args):
            return {("doctor",):bridge, ("session","list"):sessions}[args]

        with patch.object(batch.eda_tools,"detect",return_value=("jlceda","test")), \
                patch.object(batch.eda_tools,"query",side_effect=read) as query:
            with self.assertRaisesRegex(ValueError, "会话"):
                batch.invoke(self.compile(), SimpleNamespace(cli=sys.executable,session="old"))
            self.assertEqual(query.call_count, 2)

    def test_layout_warnings(self):
        layout = self.compile()["layout"]
        self.assertEqual(batch_plan.layout_warnings(layout), [])
        layout["wireNets"][0] = "A"*30
        layout["wires"].append([[105, 155, 112, 155]])
        layout["terminals"].append(dict(x=105, y=155))
        layout["wireNets"].append("")
        layout["labelAt"].append(None)
        problems = batch_plan.layout_warnings(layout)
        for message in ("标签", "网格", "线头"):
            self.assertTrue(any(message in p for p in problems), problems)

    @unittest.skipUnless(shutil.which("node"), "需要 Node.js 模拟器件库")
    def test_parallel_catalog(self):
        subprocess.run(["node",str(ROOT / "tests/catalog_mock.js")],check=True,timeout=10)

    def test_reject_invalid_before_eda(self):
        self.drawing["routes"][0]["paths"][0][1] = [446, 466]
        with self.assertRaises(ValueError):
            self.compile()
        self.drawing["routes"][0]["paths"][0][1] = [445, 465]
        # U3 stubs inherit their label from the plan. H2 has an independent routed path.
        self.plan["components"]["H2"]["pins"]["1"] = "RS485_B"
        with self.assertRaises(ValueError):
            self.compile()
        self.plan["components"]["H2"]["pins"]["1"] = "RS485_A"
        self.plan["components"]["U3"]["pins"]["3"] = None
        with self.assertRaises(ValueError):
            self.compile()

    def test_database_examples_readonly(self):
        db = ROOT / "local-library/modules.sqlite3"
        if not db.exists():
            self.skipTest("本机没有已验收案例")
        con = sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)
        self.addCleanup(con.close)
        con.row_factory = sqlite3.Row
        for name, variant, version in con.execute("SELECT model,variant,version FROM modules"):
            with self.subTest(name=name, variant=variant, version=version):
                m, _ = library.fetch(con, name, variant, version)
                used = {c["ref"] for c in m["layout"]["components"]}
                m.update(version=version, refMap=library.plan(m,600,450,used))
                m.pop("preview")
                job = batch_plan.prepare(m, project="example", page="demo")
                self.assertEqual(len(job["plan"]["components"]),len(m["bom"]))
                self.assertTrue(set(job["plan"]["components"]).isdisjoint(used))
                if name=="TPS54560DDAR-JSM" and variant=="24V-5V5A-300kHz-P2" and version==1:
                    self.assertEqual(sum(c["dnp"] for c in job["plan"]["components"].values()),3)

    @unittest.skipUnless(shutil.which("node"), "需要 Node.js 模拟 EDA")
    def test_destination_and_frame_readback(self):
        job = self.compile()
        job["destination"]=dict(sheet="sheet",schematic="sch",board="Board",width=1170,height=825,titlePosition="3")
        job["layout"]["frames"]=[[35,780,470,225],[35,545,470,340],[515,780,620,575]]
        proc = subprocess.run(["node",str(ROOT / "tests/batch_mock.js")],
                              input=json.dumps(dict(job=job,source=batch.program(job))),
                              capture_output=True,encoding="utf-8",timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["saved"])

    @unittest.skipUnless(shutil.which("node"), "需要 Node.js 模拟 EDA")
    def test_end_to_end(self):
        self.plan["components"]["R4"]["dnp"] = True
        job = self.compile()
        proc = subprocess.run(["node",str(ROOT / "tests/batch_mock.js")],
                              input=json.dumps(dict(job=job,source=batch.program(job),
                                                   checkpoint=batch.program(dict(job,baseline="[]")))),
                              capture_output=True,encoding="utf-8",timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch.export(job, json.loads(proc.stdout),root / "result")
            self.assertEqual(len(list(root.iterdir())),7)
            self.assertNotIn("R4",batch.design_check.read_bom(root / "result-assembly-BOM.csv"))
            self.assertIn("R4",batch.design_check.read_bom(root / "result-BOM.csv"))
            with self.assertRaises(FileExistsError):
                batch.export(job,json.loads(proc.stdout),root / "result")
