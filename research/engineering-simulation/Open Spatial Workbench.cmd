@echo off
setlocal
cd /d "%~dp0"
if exist "..\..\.venv\Scripts\python.exe" (
  "..\..\.venv\Scripts\python.exe" -B open_workspace.py
) else (
  py -3 -B open_workspace.py
)
if errorlevel 1 pause
