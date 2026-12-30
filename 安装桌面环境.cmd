@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PIP_CACHE_DIR=%CD%\tmp\pip-cache"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "VPY=%CD%\.venv\Scripts\python.exe"

if not exist "%VPY%" (
    where py.exe >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3.12 -m venv .venv
    )
    if errorlevel 1 goto failed
)
"%VPY%" -c "import sys; sys.exit(0 if sys.prefix != sys.base_prefix and sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32 else 'Requires a 64-bit Python 3.12 virtual environment.')"
if errorlevel 1 goto failed
"%VPY%" -m pip install --index-url https://pypi.org/simple --only-binary=:all: --no-binary=proxy-tools --require-hashes -r eda_agent\requirements-windows.txt
if errorlevel 1 goto failed
"%VPY%" -m pip check
if errorlevel 1 goto failed
"%VPY%" -X utf8 -B -m eda_agent.desktop_host
if errorlevel 1 goto failed
".venv\desktop-host\python.exe" -X utf8 -B -c "import clr, webview, pymupdf, PIL, sqlite3, PyInstaller; from eda_agent.__main__ import serve; print('Desktop dependencies OK')"
if errorlevel 1 goto failed
exit /b 0

:failed
echo Could not prepare the desktop environment. See eda_agent\README.md for details.
pause
exit /b 1
