@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
set "PYCMD=python"
python -c "import playwright" >nul 2>&1
if errorlevel 1 (
  py -3 -c "import playwright" >nul 2>&1
  if errorlevel 1 (
    echo [ERROR] Playwright missing. Run: python -m pip install playwright
    pause
    exit /b 1
  )
  set "PYCMD=py -3"
)
echo Paste a Douyin profile link, or the whole share text, then press ENTER.
echo Tip: the link can also be passed as an argument to this .bat file.
echo Added users are saved ONLY to local config.json (never uploaded).
!PYCMD! "%~dp0续火花.py" --add %*
pause
