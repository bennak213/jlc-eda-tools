"""Exercise independent plans and local exports without connecting to EDA."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/jlc-image-schematic"
CHECK = SKILL / "scripts/design_check.py"


class OfflineCheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = {"project": "demo", "page": "LDO", "sources": ["示例手册"],
                     "decisions": ["两只并联输入电容"], "unresolved": [],
                     "components": {
                         "U1": {"code": "C1", "basis": "芯片脚表",
                                "pins": {"1": "VIN", "2": "GND", "3": None}},
                         "C1": {"code": "C2", "basis": "高频", "pins": {"1": "VIN", "2": "GND"}},
                         "C2": {"code": "C2", "basis": "高频", "pins": {"1": "VIN", "2": "GND"}}}}
        self.actual = {"project": "demo", "page": "LDO", "noConnect": ["U1.3"], "components": {
            "U1": {"code": "C1", "pins": {"1": "VIN", "2": "GND", "3": ""}},
            "C1": {"code": "C2", "pins": {"1": "VIN", "2": "GND"}},
            "C2": {"code": "C2", "pins": {"1": "VIN", "2": "GND"}}}}
        self.bom = [["U1", "C1"], ["C1", "C2"], ["C2", "C2"]]
        self.note = self.root / "report.md"

    def check(self, status, assembly=None, preflight=False):
        args = [sys.executable, "-X", "utf8", "-B", str(CHECK), "plan.json"]
        for name, data in [("plan", self.plan), ("actual", self.actual)]:
            (self.root / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")
        if not preflight:
            args.extend(["--netlist", "actual.json", "--out", self.note])
            for key, rows in [("bom", self.bom), ("assembly", assembly)]:
                if rows is not None:
                    args.extend(["--" + key, key + ".csv"])
                    with (self.root / (key + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
                        csv.writer(f).writerows([["位号", "立创编号"], *rows])
        result = subprocess.run(args, cwd=self.root, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        return result.stderr

    def test_missing_parallel_cap_even_when_exports_agree(self):
        del self.actual["components"]["C2"]
        self.bom.pop()
        self.assertIn("C2", self.check(1))
        self.assertFalse(self.note.exists())

    def test_compact_plan_preserves_pin_order_nc_and_duplicate_parts(self):
        parts = self.plan["components"]
        parts["U1"]["pins"] = ["VIN", "GND", None]
        parts["C1, C2"] = parts.pop("C1")
        del parts["C2"]
        self.check(0)
        self.assertIn("| C1 |", self.note.read_text(encoding="utf-8"))
        self.assertIn("| C2 |", self.note.read_text(encoding="utf-8"))
        self.actual["components"]["C2"]["pins"]["1"] = "GND"
        self.assertIn("C2.1", self.check(1))
        parts["c2"] = parts["C1, C2"]
        self.assertIn("重复", self.check(2, preflight=True))

    def test_dnp_needs_footprint_and_exclusion(self):
        self.plan["components"]["C2"]["dnp"] = True
        actual = self.actual["components"]["C2"]
        actual.update(bom="no", pcb="no")
        self.assertIn("PCB", self.check(1, self.bom[:-1]))
        actual["pcb"] = "yes"
        self.check(1)
        self.check(1, self.bom)
        self.check(0, self.bom[:-1])
        self.assertIn("DNP", self.note.read_text(encoding="utf-8"))

    def test_nc_and_source_uncertainty(self):
        self.plan["unresolved"] = ["封装视角冲突"]
        self.check(2, preflight=True)
        self.plan["unresolved"] = []
        self.check(0, preflight=True)
        self.actual["components"]["U1"]["pins"]["3"] = "GND"
        self.assertIn("U1.3", self.check(1))
        self.actual["components"]["U1"]["pins"]["3"] = ""
        del self.actual["noConnect"]
        self.check(1)

    def test_internal_groups(self):
        self.plan["components"]["C1"]["pins"]["1"] = "@loose"
        self.check(2, preflight=True)
        self.plan["components"]["C1"]["pins"]["1"] = "$2N9"
        self.check(2, preflight=True)
        for ref in ("C1", "C2"):
            self.plan["components"][ref]["pins"] = {"1": "@a", "2": "@b"}
            self.actual["components"][ref]["pins"] = {"1": "$2N9", "2": "$2N7"}
        self.actual["components"]["C1"]["pins"]["1"] = "$2N1"
        self.check(1)
        for ref in ("C1", "C2"):
            self.actual["components"][ref]["pins"]["1"] = "$2N7"
        self.check(1)
        for ref in ("C1", "C2"):
            self.actual["components"][ref]["pins"]["1"] = "$2N4"
        self.check(0)

    def test_mismatch_and_existing_report(self):
        self.actual["page"] = "other"
        self.check(1)
        self.actual["page"] = "LDO"
        self.bom.append(["C2", "C2"])
        self.check(2)
        self.bom.pop()
        self.bom[1][1] = "C3"
        self.check(1)
        self.bom[1][1] = "C2"
        self.note.write_text("original", encoding="utf-8")
        self.check(2)
        self.assertEqual(self.note.read_text(encoding="utf-8"), "original")

    def test_bus_signals(self):
        self.plan = json.loads((SKILL / "assets/design-plan.json").read_text(encoding="utf-8"))
        self.check(0, preflight=True)
        self.actual = {"project": "示例工程", "page": "MAX3485ESA", "components": {}}
        self.bom = []
        for row in ("U3 C668204 RX DIR DIR TX GND A B 3V3", "H2 C2937625 A B GND",
                    "R4 C17909 A B", "D1 C293966 B A GND", "C21 C1591 GND 3V3", "R3 C25804 GND DIR"):
            ref, code, *nets = row.split()
            self.bom.append([ref, code])
            pins = {str(i): n if n in ("3V3", "GND") else "RS485_" + n for i, n in enumerate(nets, 1)}
            self.actual["components"][ref] = dict(code=code, pins=pins)
        pins = self.actual["components"]["H2"]["pins"]
        pins["1"], pins["2"] = pins["2"], pins["1"]
        self.assertIn("H2.1", self.check(1))
        pins["1"], pins["2"] = pins["2"], pins["1"]
        self.actual["components"]["U3"]["pins"]["2"] = ""
        self.assertIn("U3.2", self.check(1))
        self.actual["components"]["U3"]["pins"]["2"] = "RS485_DIR"
        self.check(0)
