"""Exercise the reference archive with an isolated, temporary database."""
import base64
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("traces", ROOT / "skills/jlc-module-library/scripts/traces.py")
traces = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(traces)


class TraceTest(unittest.TestCase):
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
