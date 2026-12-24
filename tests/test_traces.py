"""Exercise the reference archive with an isolated, temporary database."""
import base64
import importlib.util
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TRACE_DB = ROOT / "local-library" / "traces.sqlite3"
SPEC = importlib.util.spec_from_file_location("traces", ROOT / "skills/jlc-module-library/scripts/traces.py")
traces = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(traces)


class TraceTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for the editor mock")
    def test_two_frames_readonly(self):
        r = subprocess.run(["node", str(Path(__file__).with_name("trace_frames_mock.js"))],
                           capture_output=True, timeout=15)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", errors="replace"))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        with closing(sqlite3.connect(traces.DB.as_uri()+"?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM traces WHERE model=? ORDER BY id LIMIT 1",
                             ("ESP32-C3-WROOM-02-N4",)).fetchone()
        self.assertIsNotNone(row)
        self.data = json.loads(row["snapshot"])
        self.data.update(source=row["source"], png=base64.b64encode(row["preview_png"]).decode())
        layout = json.loads(row["layout"])
        self.args = SimpleNamespace(capture=self.root/"capture.json", reference=self.root/"ref.png",
                                    anchor=layout["anchor"], title=row["title"], notes=layout["notes"])
        self.args.reference.write_bytes(row["reference_png"])
        self.args.capture.write_bytes(self.response())
        self.sha = row["sha256"]
        override = patch.object(traces, "DB", self.root/"test.sqlite3")
        override.start()
        self.addCleanup(override.stop)

    def response(self):
        return json.dumps(dict(ok=True, value=self.data)).encode()

    def test_archive_and_export(self):
        out = self.root/"export"
        with redirect_stdout(io.StringIO()):
            traces.add(self.args)
            traces.add(self.args)
            traces.read(SimpleNamespace(command="export", id=1, out=out))
        self.assertEqual((out/"reference.png").read_bytes(), self.args.reference.read_bytes())
        self.assertEqual((out/"page-source.txt").read_bytes(), self.data["source"].encode())
        with closing(sqlite3.connect(traces.DB)) as db:
            self.assertEqual(db.execute("SELECT sha256 FROM traces").fetchall(), [(self.sha,)])
            for view, n in (("parts",10), ("pins",38), ("wires",34)):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {view}").fetchone(), (n,))
            self.assertEqual(db.execute("SELECT name,net FROM pins WHERE ref='U3' AND number='8'").fetchone(),
                             ("IO9", "BOOT"))
            self.assertEqual(db.execute("SELECT net FROM wires WHERE label='IO9'").fetchone(), ("BOOT",))
            db.execute("UPDATE traces SET source='changed'")
            db.commit()
        with self.assertRaisesRegex(ValueError, "校验失败"):
            traces.read(SimpleNamespace(command="export", id=1, out=self.root/"changed"))

    def test_capture_does_not_write_database(self):
        args = SimpleNamespace(out=self.root/"raw", session="test", project="仿真", board="单片机",
                               schematic="Schematic2", page="esp32", refs=list(self.data["pins"]),
                               region=None, cli="lceda-pro")
        result = SimpleNamespace(returncode=0, stdout=self.response())
        with patch.object(traces.subprocess, "run", return_value=result), redirect_stdout(io.StringIO()):
            args.page = "different"
            with self.assertRaisesRegex(ValueError, "目标不符"):
                traces.capture(args)
            self.assertFalse(args.out.exists())
            args.page = "esp32"
            traces.capture(args)
        self.assertFalse(traces.DB.exists())
        self.assertEqual((args.out/"capture.json").read_bytes(), result.stdout)
        self.assertEqual((args.out/"preview.png").read_bytes(), base64.b64decode(self.data["png"]))

    def test_mismatched_netlist_rejected_before_write(self):
        self.data["pins"]["U3"].pop()
        self.args.capture.write_bytes(self.response())
        with self.assertRaisesRegex(ValueError, "引脚不匹配"):
            traces.add(self.args)
        self.assertFalse(traces.DB.exists())

    def test_frame_rejects_partial_components_and_foreign_source(self):
        d = self.data
        d["scope"] = d["sourceScope"] = "frame"
        count = len(d["pins"])
        r = d["rectangles"][0]
        bounds = dict(minX=r["topLeftX"], maxX=r["topLeftX"]+r["width"],
                      minY=r["topLeftY"]-r["height"], maxY=r["topLeftY"])
        d["frame"] = dict(index=1, total=2, pagePartCount=count+1,
                          capturedPartCount=count, bounds=bounds)
        with self.assertRaisesRegex(ValueError, "源码片段包含框外"):
            traces.layout_for(d, self.args.anchor, "test", "")
        d["pins"][self.args.anchor][0]["x"] = bounds["maxX"]+1
        with self.assertRaisesRegex(ValueError, "图框之外"):
            traces.layout_for(d, self.args.anchor, "test", "")

    def test_frame_record_exports_only_the_framed_module(self):
        with closing(sqlite3.connect(TRACE_DB.as_uri()+"?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT id,layout,snapshot,source FROM traces WHERE model=? AND "
                             "json_extract(layout,'$.scope')='frame' ORDER BY id LIMIT 1",
                             ("IP5306",)).fetchone()
        self.assertIsNotNone(row)
        layout = json.loads(row["layout"])
        snapshot = json.loads(row["snapshot"])
        self.assertEqual(layout["scope"], "frame")
        self.assertEqual(snapshot["scope"], "frame")
        self.assertEqual(layout["frame"], snapshot["frame"])
        self.assertEqual(layout["frame"]["index"], 2)
        self.assertEqual(layout["frame"]["total"], 2)
        self.assertEqual(layout["frame"]["bounds"], {"minX":345,"minY":510,"maxX":865,"maxY":810})
        self.assertEqual((layout["frame"]["pagePartCount"], layout["frame"]["capturedPartCount"]), (21, 17))
        self.assertEqual(len(layout["components"]), 17)
        self.assertEqual(len(snapshot["netlist"]), 17)
        self.assertNotIn("PCA9555PW(UMW)", {p["mpn"] for p in layout["components"]})
        self.assertIn("PCA9555PW(UMW)", row["source"])
        out = self.root/"frame-export"
        with patch.object(traces, "DB", TRACE_DB), redirect_stdout(io.StringIO()):
            traces.read(SimpleNamespace(command="export", id=row["id"], out=out))
        exported = json.loads((out/"layout.json").read_text(encoding="utf-8"))
        self.assertEqual(exported["frame"], layout["frame"])
        self.assertEqual((out/"page-source.txt").read_text(encoding="utf-8"), row["source"])

    def test_capture_forwards_frame_without_refs_and_derives_anchor(self):
        with closing(sqlite3.connect(TRACE_DB.as_uri()+"?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT snapshot,source,preview_png FROM traces WHERE model=? AND "
                             "json_extract(layout,'$.scope')='frame' ORDER BY id LIMIT 1",
                             ("IP5306",)).fetchone()
        self.assertIsNotNone(row)
        data = json.loads(row["snapshot"])
        data.update(source=row["source"], png=base64.b64encode(row["preview_png"]).decode())
        result = SimpleNamespace(returncode=0, stdout=json.dumps(dict(ok=True, value=data)).encode())
        args = SimpleNamespace(out=self.root/"frame-capture", session="test", project="仿真",
                               board="功能芯片", schematic="Schematic5", page="P1",
                               refs=None, frame=2, region=None, cli="lceda-pro")
        with patch.object(traces.subprocess, "run", return_value=result) as run, \
                redirect_stdout(io.StringIO()) as output:
            traces.capture(args)
        command = run.call_args.args[0]
        payload = json.loads(command[command.index("--args")+1])
        self.assertEqual(payload["frame"], 2)
        self.assertNotIn("refs", payload)
        summary = json.loads(output.getvalue())
        self.assertEqual((summary["scope"], summary["frame"]["index"], summary["frame"]["total"]), ("frame", 2, 2))
        self.assertEqual(len(summary["components"]), 17)
        self.assertTrue((args.out/"capture.json").exists())
