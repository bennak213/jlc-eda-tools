"""Prepare the repo-local Python host used by the desktop window.

A Windows virtual environment's ``.venv/Scripts/python.exe`` is only a
redirector to the base interpreter.  A ``python.exe.config`` placed beside the
redirector is not read by .NET Framework.  Some machines put the workspace
drive (for example D:) in the Internet security zone; then pythonnet's
``Assembly.LoadFrom`` refuses Python.Runtime.dll and the desktop app exits
before any window appears:

    RuntimeError: Failed to resolve Python.Runtime.Loader.Initialize ...

This module copies the base interpreter's executable and runtime DLLs into
``.venv/desktop-host`` and writes a host config next to them that enables
``loadFromRemoteSources`` for this host only.  The copy sits in the same
virtual environment, so it still uses the venv's packages via ``pyvenv.cfg``.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from . import ROOT

HOST = ROOT / ".venv" / "desktop-host"

CONFIG = """<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <!-- Local runtime assembly; this Windows host maps this drive to the Internet zone. -->
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>
"""


def runtime_files(base: Path) -> list[str]:
    """Names of the base interpreter files the desktop host needs."""
    names = ["python.exe", "pythonw.exe"]
    names += sorted(p.name for p in base.glob("python3*.dll"))
    names += sorted(p.name for p in base.glob("vcruntime*.dll"))
    return names


def ensure_host(base: Path | None = None, host: Path | None = None) -> Path:
    """Copy the interpreter runtime and write both host config files."""
    base = Path(base or sys.base_prefix)
    host = Path(host or HOST)
    host.mkdir(parents=True, exist_ok=True)
    for name in runtime_files(base):
        source = base / name
        target = host / name
        if not source.is_file():
            raise FileNotFoundError(f"找不到 Python 运行时文件：{source}")
        if target.exists() and target.stat().st_size == source.stat().st_size and target.read_bytes() == source.read_bytes():
            continue
        shutil.copy2(source, target)
    for name in ("python.exe.config", "pythonw.exe.config"):
        config = host / name
        if not config.exists() or config.read_text(encoding="utf-8") != CONFIG:
            config.write_text(CONFIG, encoding="utf-8", newline="\n")
    return host


if __name__ == "__main__":
    location = ensure_host()
    print(f"桌面宿主已就绪：{location}")
