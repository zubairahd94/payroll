@echo off
setlocal enabledelayedexpansion

echo ============================================================
echo   PAYROLL PRO v7.0.0 - WINDOWS EXE & INSTALLER BUILD SCRIPT
echo ============================================================

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Creating Python 3.12 virtual environment...
    py -3.12 -m venv .venv
    if errorlevel 1 (
        echo ERROR: Python 3.12 not found. Install Python 3.12 (64-bit) from python.org.
        exit /b 1
    )
)

echo [2/5] Installing runtime and build dependencies...
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install -r requirements.txt -r requirements-build.txt
if errorlevel 1 exit /b 1

echo [3/5] Running automated test suite...
pytest -v
if errorlevel 1 (
    echo ERROR: Tests failed! Aborting build.
    exit /b 1
)

echo [4/5] Packaging dist\PayrollPro\PayrollPro.exe via PyInstaller...
pyinstaller PayrollPro.spec --clean --noconfirm
if errorlevel 1 (
    echo ERROR: PyInstaller build failed.
    exit /b 1
)

echo [5/5] Building Windows Installer via Inno Setup (if installed)...
set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    "%ISCC%" installer\PayrollPro.iss
    if errorlevel 1 (
        echo ERROR: Inno Setup failed.
        exit /b 1
    )
    echo SUCCESS: Installer created in installer\output\
) else (
    echo NOTE: Inno Setup 6 not found at "%ISCC%".
    echo       Executable is ready at dist\PayrollPro\PayrollPro.exe
    echo       Install Inno Setup 6 and run: "%ISCC%" installer\PayrollPro.iss
)

echo ============================================================
echo   BUILD COMPLETE
echo ============================================================
pause
