@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    call setup.bat
    if errorlevel 1 exit /b 1
)

if /I "%~1"=="--console" (
    ".venv\Scripts\python.exe" -m keybored
    exit /b %errorlevel%
)

start "" ".venv\Scripts\pythonw.exe" -m keybored %*
exit /b 0
