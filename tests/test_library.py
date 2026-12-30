"""Offline checks for approved module storage and electrical layout invariants."""
import base64
import copy
import importlib.util
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/jlc-module-library/scripts/library.py"
SPEC = importlib.util.spec_from_file_location("module_library", SCRIPT)
library = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(library)


def fixture():
    return {
        "model": "DEMO-IC",
        "variant": "two-terminal",
        "notes": "Synthetic test module; no EDA project or vendor file.",
        "preview": base64.b64encode(b"\x89PNG\r\n\x1a\nsynthetic").decode("ascii"),
        "bom": [{"位号": "R1", "立创编号": "C000001", "型号": "DEMO-RES", "封装": "R0603"}],
        "layout": {
            "format": 1,
            "anchor": "R1",
            "components": [{
                "ref": "R1", "lcsc": "C000001", "name": "DEMO-RES", "footprint": "R0603",
                "x": 50, "y": 0, "rotation": 0, "mirror": False, "attributes": [],
                "pins": [{"number": "1", "x": 0, "y": 0}, {"number": "2", "x": 100, "y": 0}],
            }],
            "terminals": [
                {"kind": "port", "type": "IN", "net": "IN", "x": -20, "y": 0},
                {"kind": "port", "type": "OUT", "net": "OUT", "x": 120, "y": 0},
            ],
            "texts": [], "drc": [],
            "wires": [[[-20, 0, 0, 0]], [[100, 0, 120, 0]]],
            "nets": {"IN": ["R1.1"], "OUT": ["R1.2"]},
        },
    }


class LibraryTests(unittest.TestCase):
    def test_scene_search_uses_positive_function_and_exact_model(self):
        with tempfile.TemporaryDirectory() as tmp, closing(library.connect(Path(tmp) / "test.db")) as db:
            m = fixture()
            m["scenario"] = dict(function="同相放大", conditions="5V", redesign="滤波要重做")
            library.accept(db, m, library.digest(library.encode(m)))
            self.assertEqual(len(list(library.scenarios(db, "demo-ic", "放大"))), 1)
            self.assertEqual(len(list(library.scenarios(db, "DEMO-RES"))), 1)
            self.assertEqual(list(library.scenarios(db, keyword="滤波")), [])
            self.assertEqual(list(library.scenarios(db, "demo")), [])

    def test_pull_moves_labels_and_remaps_only_real_nc_pins(self):
        m = fixture()
        layout = m["layout"]
        layout["labelAt"] = [[-10, 0], None]
        layout["terminals"][1].update(kind="netflag",type="Power",rotation=270,nameAt=[130,0,2])
        layout["noConnect"] = ["R1.3"]
        with self.assertRaises(ValueError):
            library.validate(m)
        part = layout["components"][0]
        part.update(name="DEMO-RES_C000001", mpn="DEMO-RES")
        part["pins"].append(dict(number="3", x=60, y=40))
        library.plan(m, 15, 20, ["R1"])
        self.assertEqual(layout["labelAt"], [[5, 20], None])
        self.assertEqual(layout["terminals"][1]["nameAt"], [145,20,2])
        self.assertEqual(layout["noConnect"], ["R2.3"])
        layout["noConnect"].append("R2.1")
        with self.assertRaises(ValueError):
            library.validate(m)

    def test_review_keeps_source_files_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "modules.sqlite3"
            path = library.candidate_path(db, "TP4056", "v1.json")
            library.save_candidate(path, b"json", b"png", b"csv")
            self.assertEqual(path.read_bytes(), b"json")
            self.assertEqual(path.with_suffix(".png").read_bytes(), b"png")
            self.assertEqual((path.parent / "v1-BOM.csv").read_bytes(), b"csv")
            with self.assertRaises(ValueError):
                library.save_candidate(path, b"changed", b"png", b"csv")
            self.assertEqual(path.read_bytes(), b"json")
            (path.parent / "v2-BOM.csv").write_bytes(b"existing")
            with self.assertRaises(ValueError):
                library.save_candidate(path.parent / "v2.json", b"new", b"png", b"csv")
            self.assertFalse((path.parent / "v2.png").exists())
            self.assertEqual((path.parent / "v2-BOM.csv").read_bytes(), b"existing")

    def test_review_paths_group_by_model(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp).resolve() / "modules.sqlite3"
            review = db.parent / "review"
            for model in ("TP4056", "TPS54560DDAR-JSM"):
                expected = review / model / "v1.json"
                for path in ("v1.json", review / "v1.json", expected):
                    self.assertEqual(library.candidate_path(db, model, path), expected)
            with self.assertRaises(ValueError):
                library.candidate_path(db, "TP4056", review / "STM32F407VET6" / "v1.json")
            for model in ("..", "../outside", r"..\outside"):
                with self.assertRaises(ValueError):
                    library.candidate_path(db, model, "v1.json")

    def test_named_wire_groups_preserve_networks(self):
        module = fixture()
        layout = module["layout"]
        layout["terminals"] = []
        layout["wireNets"] = ["VIN", "VOUT"]
        layout["nets"] = {"VIN": ["R1.1"], "VOUT": ["R1.2"]}
        library.validate(module)
        library.plan(module, 100, 200, [])
        self.assertEqual(layout["wireNets"], ["VIN", "VOUT"])
        bad = copy.deepcopy(module)
        bad["layout"]["wireNets"][1] = "VIN"
        with self.assertRaisesRegex(ValueError, "布线与网表不符"):
            library.validate(bad)

    def test_pin_directly_on_net_flag(self):
        module = fixture()
        layout = module["layout"]
        layout["terminals"][1]["x"] = 100
        layout["wires"][1] = [[100, 0, 100, 0]]
        library.validate(module)
        bad = copy.deepcopy(module)
        bad["layout"]["terminals"].pop()
        with self.assertRaisesRegex(ValueError, "零长度组未连接引脚与网络符号"):
            library.validate(bad)

    def test_valid_module_and_rejects_ambiguous_groups(self):
        module = fixture()
        library.validate(module)
        bad = copy.deepcopy(module)
        bad["layout"]["wires"].append([[0, 0, 0, 20]])
        with self.assertRaisesRegex(ValueError, "不同导线组共享端点"):
            library.validate(bad)

    def test_approval_binds_exact_candidate_and_is_idempotent(self):
        module = fixture()
        with tempfile.TemporaryDirectory() as temp:
            db = library.connect(Path(temp) / "modules.sqlite3")
            try:
                with self.assertRaisesRegex(ValueError, "候选内容已改变"):
                    library.accept(db, module, "0" * 64)
                sha = library.digest(library.encode(module))
                self.assertEqual(library.accept(db, module, sha), 1)
                self.assertEqual(library.accept(db, module, sha), 1)
                saved, version = library.fetch(db, "demo-ic", "two-terminal")
                self.assertEqual((saved["model"], version), ("DEMO-IC", 1))
                self.assertEqual(db.execute("SELECT count(*) FROM modules").fetchone()[0], 1)
            finally:
                db.close()

    def test_reuse_renumbers_and_translates_without_changing_connectivity(self):
        module = fixture()
        mapping = library.plan(module, 1000, 2000, ["R1"])
        self.assertEqual(mapping, {"R1": "R2"})
        self.assertEqual(module["layout"]["components"][0]["x"], 1050)
        self.assertEqual(module["layout"]["components"][0]["pins"][0]["y"], 2000)
        self.assertEqual(module["layout"]["nets"], {"IN": ["R2.1"], "OUT": ["R2.2"]})
        library.validate(module)


if __name__ == "__main__":
    unittest.main()
