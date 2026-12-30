@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\pythonw.exe" (
    echo Please install the desktop dependencies first. See eda_agent\README.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -B -m eda_agent.desktop_host
if errorlevel 1 (
    echo Could not prepare the desktop host. See eda_agent\README.md.
    pause
    exit /b 1
)
start "" ".venv\desktop-host\pythonw.exe" -X utf8 -B -m eda_agent.desktop
