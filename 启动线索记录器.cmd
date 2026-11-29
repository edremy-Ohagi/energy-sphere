@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0EdremysArknightsClueRecorder.exe" (
    start "" "%~dp0EdremysArknightsClueRecorder.exe"
    exit /b
)
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run.py"
    exit /b
)
echo Please install requirements.txt in a Python virtual environment first.
pause
