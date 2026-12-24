@echo off
setlocal
chcp 65001 >nul
set "tool=%~dp0..\skills\jlc-image-schematic\scripts\part_book.py"
if not exist "%tool%" set "tool=%~dp0part_book.py"
python -X utf8 -B "%tool%"
set "rc=%errorlevel%"
pause
exit /b %rc%
