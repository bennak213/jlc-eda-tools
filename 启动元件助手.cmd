@echo off
setlocal
cd /d "%~dp0"
python -X utf8 -B -m eda_agent
if errorlevel 1 pause
