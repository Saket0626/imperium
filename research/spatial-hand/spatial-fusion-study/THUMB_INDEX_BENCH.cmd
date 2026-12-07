@echo off
setlocal
set "benchPython=%~dp0.venv-bench\Scripts\python.exe"
if not exist "%benchPython%" set "benchPython=python"
if "%~1"=="" (
    "%benchPython%" "%~dp0run_thumb_index.py" --check
    exit /b
)
"%benchPython%" "%~dp0run_thumb_index.py" %*
exit /b %ERRORLEVEL%
