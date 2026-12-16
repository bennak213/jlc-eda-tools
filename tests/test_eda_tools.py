"""No live EDA connection, account or real Codex history required."""
import base64
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/jlc-image-schematic/scripts"
sys.path.insert(0, str(SCRIPTS))
import eda_tools
import usage
sys.path.pop(0)


class Workspace(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.log = self.root / "sample.jsonl"

    def emit(self, kind, **extra):
        with self.log.open("a", encoding="utf8") as stream:
            print(json.dumps(dict(type="event_msg", timestamp="2026-12-16T00:41:40Z",
                                  payload=dict(type=kind, **extra))), file=stream)

    def count(self, total, last):
        self.emit("token_count", info={
            "total_token_usage": dict(zip(usage.FIELDS, total)),
            "last_token_usage": dict(zip(usage.FIELDS, last))
        })


class UsageTests(Workspace):
    def test_previous_turn_and_duplicates(self):
        self.emit("task_started", turn_id="aaa")
        self.count([100, 80, 10, 110], [100, 80, 10, 110])
        self.emit("task_complete", turn_id="aaa", last_agent_message="PRIVATE")
        self.emit("task_started", turn_id="bbb")
        self.emit("token_count", info=None)
        for _ in range(2):
            self.count([160, 130, 17, 177], [60, 50, 7, 67])
        self.emit("task_complete", turn_id="bbb")
        self.emit("task_started", turn_id="ccc")
        result = usage.report(self.log, "last-complete", self.root)
        self.assertEqual(result["records"], 1)
        self.assertEqual(result["uncachedPlusOutput"], 17)
        self.assertEqual(result["total"], 67)
        self.assertEqual(result["state"], "complete")
        self.assertNotIn("PRIVATE", Path(result["csv"]).read_text(encoding="utf-8-sig"))
        self.assertEqual(usage.report(self.log, "aaa", self.root)["total"], 110)
        self.assertNotIn("total", usage.report(self.log, folder=self.root))
        with self.assertRaises(ValueError):
            usage.report(self.log, "unknown", self.root)

    def test_backfill_final_reply(self):
        self.emit("task_started", turn_id="demo")
        self.count([40, 11, 8, 48], [40, 11, 8, 48])
        result = usage.report(self.log, folder=self.root)
        self.assertEqual(result["state"], "running")
        self.count([45, 13, 14, 59], [5, 2, 6, 11])
        self.emit("task_complete", turn_id="demo")
        self.emit("task_started", turn_id="next")
        usage.report(self.log, folder=self.root)
        with open(result["csv"], encoding="utf-8-sig", newline="") as f:
            last = list(csv.reader(f))[-1]
        self.assertEqual(last[0], "complete")
        self.assertEqual(last[2:], ["32", "13", "14", "46", "59"])

    def test_counter_reset_and_partial_tail(self):
        self.emit("task_started", turn_id="one")
        self.count([100, 10, 10, 110], [100, 10, 10, 110])
        self.count([10, 5, 4, 14], [10, 5, 4, 14])
        self.emit("turn_aborted", turn_id="one")
        with self.log.open("ab") as f:
            f.write(b'{"type":"event_msg","payload":{"type":"token_count"')
        report = usage.report(self.log, folder=self.root)
        self.assertEqual(report["counterWarnings"], 1)
        self.assertEqual(report["total"], 124)
        self.assertEqual(report["state"], "aborted")


class CacheTests(Workspace):
    @patch.object(eda_tools, "query")
    def test_hit_refresh_corruption_and_build_change(self, query):
        doc = {"params": [{"name": "region", "type": "Rect", "required": True}],
               "returns": {"type": "File"}, "remarks": "constraint"}
        query.return_value = doc
        key = "SCH_Document.renderRegion"
        folder = self.root / "jlceda-4.1.128.a"
        self.assertEqual(eda_tools.load_doc("eda", folder, key), (doc, False))
        self.assertEqual(eda_tools.load_doc("eda", folder, key), (doc, True))
        self.assertEqual(query.call_count, 1)
        path = folder / (key + ".json")
        path.write_text(path.read_text().replace("constraint", "invalid"))
        self.assertFalse(eda_tools.load_doc("eda", folder, key)[1])
        self.assertFalse(eda_tools.load_doc("eda", folder, key, True)[1])
        self.assertFalse(eda_tools.load_doc("eda", self.root / "jlceda-4.1.128.b", key)[1])
        self.assertEqual(query.call_count, 4)
        with self.assertRaises(ValueError):
            eda_tools.load_doc("eda", folder, "../unsafe")

    def test_client_build(self):
        with patch.object(eda_tools, "run", return_value=" JLCEDA Pro 4.1.128.eafc08c8\nUsage:"):
            self.assertEqual(eda_tools.detect("eda"), ("jlceda", "4.1.128.eafc08c8"))


class PreviewTests(Workspace):
    def test_png_and_existing_file(self):
        pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        path = self.root / "test.png"
        with self.assertRaises(ValueError):
            eda_tools.write_preview(base64.b64encode(b"text"), path)
        self.assertEqual(eda_tools.write_preview(pixel, path)["pixels"], [1, 1])
        with self.assertRaises(FileExistsError):
            eda_tools.write_preview(pixel, path)

    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for the editor mock")
    def test_readonly_region_script(self):
        result = subprocess.run(["node", str(Path(__file__).with_name("preview_mock.js"))],
                                capture_output=True, text=True, encoding="utf8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
