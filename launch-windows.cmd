@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\python.exe" (
    echo Extract all files from the release ZIP before launching.
    pause
    exit /b 1
)
"runtime\python.exe" launch.py
if errorlevel 1 (
    echo Launch failed. Review the error above.
    pause
    exit /b 1
)
