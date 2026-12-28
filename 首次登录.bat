@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
set "PYCMD=python"
python -c "import playwright" >nul 2>&1
if errorlevel 1 (
  py -3 -c "import playwright" >nul 2>&1
  if errorlevel 1 (
    echo [ERROR] Playwright missing. Run: python -m pip install -r requirements.txt
    pause
    exit /b 1
  )
  set "PYCMD=py -3"
)
echo Opening Douyin web. Scan the QR code with the Douyin app, then press ENTER here.
!PYCMD! "%~dp0login.py"
pause
