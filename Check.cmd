@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -u -m bench.tryout
if errorlevel 1 pause
