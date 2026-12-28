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
echo Running one round NOW: it WILL send one private message to each enabled target.
echo Press Ctrl+C to cancel. Otherwise press any key to send now.
pause
!PYCMD! "%~dp0run.py" --now
echo.
echo Exit code: %errorlevel%  -- check 执行日志.txt in this folder.
pause
