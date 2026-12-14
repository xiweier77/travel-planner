@echo off
setlocal
cd /d "%~dp0"
set "SSLKEYLOGFILE="
".venv\Scripts\python.exe" -m course.setup_key
pause
