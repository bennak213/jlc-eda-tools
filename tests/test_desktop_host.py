"""Check the repo-local desktop host builder without starting WebView2."""
from pathlib import Path
import tempfile
import unittest

from eda_agent import ROOT, desktop_host


class DesktopHostTest(unittest.TestCase):
    def test_copies_only_runtime_and_adds_host_config(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as d:
            base = Path(d) / "base"
            host = Path(d) / "host"
            base.mkdir()
            for name in ("python.exe", "pythonw.exe", "python3.dll", "python312.dll", "vcruntime140.dll"):
                (base / name).write_bytes(name.encode())
            (base / "notes.txt").write_text("not runtime", encoding="utf-8")

            self.assertEqual(desktop_host.ensure_host(base, host), host)
            for name in ("python.exe", "pythonw.exe", "python3.dll", "python312.dll", "vcruntime140.dll"):
                self.assertEqual((host / name).read_bytes(), name.encode())
            self.assertFalse((host / "notes.txt").exists())
            for name in ("python.exe.config", "pythonw.exe.config"):
                config = (host / name).read_text(encoding="utf-8")
                self.assertIn("<loadFromRemoteSources enabled=\"true\" />", config)

    def test_unchanged_runtime_is_kept_and_changed_file_is_refreshed(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as d:
            base = Path(d) / "base"
            host = Path(d) / "host"
            base.mkdir()
            (base / "python.exe").write_bytes(b"one")
            (base / "pythonw.exe").write_bytes(b"w")
            (base / "python3.dll").write_bytes(b"dll")
            desktop_host.ensure_host(base, host)
            target = host / "python.exe"
            old_mtime = target.stat().st_mtime_ns
            desktop_host.ensure_host(base, host)
            self.assertEqual(target.stat().st_mtime_ns, old_mtime)
            (base / "python.exe").write_bytes(b"two")
            desktop_host.ensure_host(base, host)
            self.assertEqual(target.read_bytes(), b"two")

    def test_missing_runtime_file_is_reported(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as d:
            base = Path(d) / "base"
            base.mkdir()
            with self.assertRaises(FileNotFoundError):
                desktop_host.ensure_host(base, Path(d) / "host")


if __name__ == "__main__":
    unittest.main()
