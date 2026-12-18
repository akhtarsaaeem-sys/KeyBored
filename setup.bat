@echo off
setlocal
cd /d "%~dp0"

set "PY=python"
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    %PY% -m venv .venv
    if errorlevel 1 goto :fail
)

echo Installing dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-dev.txt
if errorlevel 1 goto :fail

echo.
echo Setup complete. Double-click run.bat to start KeyBored.
exit /b 0

:fail
echo.
echo Setup failed. Install Python 3.10 or newer, then run setup.bat again.
exit /b 1
