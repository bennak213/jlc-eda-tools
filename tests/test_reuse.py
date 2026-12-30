"""Run the reuse CLI against a temporary library and a simulated EDA client."""
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

from test_library import fixture

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/jlc-image-schematic/scripts"))
import reuse
from batch_plan import library
sys.path.pop(0)


class Reuse(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "test.db"
        self.out = self.root / "run"
        self.module = fixture()
        for item in self.module["layout"]["terminals"]:
            item["kind"] = "netport"
        self.module["scenario"] = dict(function="双端", conditions="test", redesign="test only")
        self.module["layout"]["drc"] = [dict(type="warn", rule="TEST")]
        with closing(library.connect(self.db)) as db:
            db.execute("INSERT INTO drawing_preferences VALUES ('key','example')")
            db.commit()
            library.accept(db,self.module,library.digest(library.encode(self.module)))
        self.match = ["DEMO-RES","--function","双端","--at","300","200","--share","IN","--net-prefix","A_"]
        self.target = ["--session","s","--project","pid","--page","uuid","--project-name","P","--page-name","S"]

    def command(self, *args):
        cli = ["reuse.py", *args, "--out",str(self.out),"--db",str(self.db)]
        with patch.object(sys,"argv",cli), redirect_stdout(io.StringIO()) as buf:
            reuse.main()
        return json.loads(buf.getvalue())

    def test_lookup_includes_aliases_warnings_and_preferences_on_miss(self):
        with closing(library.connect(self.db)) as db:
            report = library.lookup(db, ["demo-res", "DEMO-IC", "DEMO"], self.out)
            self.assertEqual(report["missing"], ["DEMO"])
            self.assertEqual(len(report["matches"]), 1)
            row = report["matches"][0]
            self.assertEqual(row["warnings"], {"TEST":1})
            self.assertEqual(row["notes"], self.module["notes"])
            self.assertTrue(Path(row["preview"]).is_file())
            self.assertEqual(library.lookup(db, ["other"])["preferences"], {"key":"example"})

    def test_offline_check_is_readonly(self):
        initial = self.db.read_bytes()
        with patch.object(reuse.batch,"invoke",side_effect=AssertionError("online")):
            log = self.command("check", *self.match, "--used","r1")
        self.assertEqual(log["status"], "checked")
        job = library.read(self.out/"batch-input.json")
        self.assertEqual(job["plan"]["components"]["R2"]["pins"], {"1":"IN","2":"A_OUT"})
        preview = Path(log["review"]["preview"])
        names = [t.text for t in ET.parse(preview).iter("{http://www.w3.org/2000/svg}text")]
        self.assertEqual(set(names),{"R2","IN","A_OUT"})
        card = (self.out/"方案核对.md").read_text("utf8")
        self.assertIn("(approved-preview.png)",card)
        self.assertIn("(review.svg)",card)
        self.assertIsNone(log["review"]["action"])
        self.assertEqual(self.db.read_bytes(),initial)
        self.assertFalse((self.out/"checkpoint.json").exists())

    def test_inspect_remaps_before_review_and_checks_final_names(self):
        info = dict(used=["r1"], named=["IN","OUT"], schematic="S")
        with patch.object(reuse.batch,"invoke",return_value=info) as invoke:
            args = ["check",*self.match,*self.target,"--check-target"]
            result = self.command(*args)
            self.assertEqual(invoke.call_args.args[1].mode,"inspect")
            self.assertTrue(result["targetCheck"]["checked"])
            self.assertEqual(library.read(self.out/"module.json")["refMap"]["R1"],"R2")
            self.assertFalse((self.out/"checkpoint.json").exists())
            info["named"].append("A_OUT")
            self.out = self.root/"conflict"
            with self.assertRaisesRegex(ValueError,"A_OUT"):
                self.command(*args)
            self.assertFalse((self.out/"方案核对.md").exists())

    def test_no_silent_latest_and_no_conflicting_shared_networks(self):
        with closing(library.connect(self.db)) as db:
            self.module["notes"] = "second revision"
            library.accept(db,self.module,library.digest(library.encode(self.module)))
        with self.assertRaisesRegex(ValueError,"匹配 2"):
            self.command("check", *self.match)
        self.out = self.root / "v1"
        self.assertEqual(self.command("check", *self.match,"--version","1")["status"],"checked")
        with self.assertRaisesRegex(ValueError,"共用"):
            reuse.prefix_nets(self.module["layout"], "A_", ["A_OUT"])

    def client(self, job, options):
        self.assertEqual((options.project,options.page),("pid","uuid"))
        if options.mode == "inventory":
            return dict(used=["R1"],baseline="[]")
        self.assertEqual(job["baseline"],"[]")
        self.assertEqual(job["plan"]["components"]["R2"]["pins"]["2"], "A_OUT")
        if options.mode == "place":
            return dict(timings={"placementMs":10},paused=True)
        self.assertIn(options.mode,("resume","export"))
        part = dict(code="C000001", mpn="DEMO-RES", manufacturer="example", footprint="R0603",
                    pins={"1":"IN","2":"A_OUT"}, bom="yes", pcb="yes")
        netlist = dict(project="P",page="S",components={"R2":part})
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        return dict(timings={},saved=options.mode=="resume",netlist=netlist,
                    drc={"local":[]},png=png,detail=png)

    def test_pause_resume_export_and_checkpoint_integrity(self):
        self.out = self.root / "preview"
        card = self.command("check", *self.match,*self.target,"--used","R1")["review"]
        with patch.object(reuse.batch,"invoke",side_effect=self.client) as invoke:
            for mode in ("resume","export"):
                self.out = self.root / mode
                log = self.command("draw", *self.match,*self.target,"--pause-after-placement","--reply",card["action"])
                self.assertEqual(log["status"], "paused")
                checkpoint = self.out/"checkpoint.json"
                raw = checkpoint.read_bytes()
                task = library.read(checkpoint)
                task["task"]["options"]["page"] = "other"
                checkpoint.write_text(json.dumps(task),encoding="utf8")
                with self.assertRaisesRegex(ValueError, "任务记录已改变"):
                    self.command(mode)
                checkpoint.write_bytes(raw)
                self.assertEqual(self.command(mode)["status"],"completed")
                self.assertTrue((self.out/"result/schematic-assembly-BOM.csv").is_file())
                with self.assertRaisesRegex(ValueError,"未完成"):
                    self.command(mode)
            self.assertEqual(invoke.call_count,6)
