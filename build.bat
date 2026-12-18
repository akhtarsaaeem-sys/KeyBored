@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    call setup.bat
    if errorlevel 1 exit /b 1
)

".venv\Scripts\python.exe" -c "import PyInstaller, pytest" >nul 2>nul
if errorlevel 1 (
    call setup.bat
    if errorlevel 1 exit /b 1
)

echo Running tests...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 exit /b 1

echo Building dist\KeyBored.exe...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean KeyBored.spec
if errorlevel 1 exit /b 1

echo.
echo Build complete: dist\KeyBored.exe
exit /b 0
