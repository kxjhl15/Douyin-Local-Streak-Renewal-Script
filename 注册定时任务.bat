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
!PYCMD! "%~dp0setup_task.py"
if errorlevel 1 (
  echo [ERROR] Failed to generate task XML.
  pause
  exit /b 1
)
for /f "delims=" %%i in ('!PYCMD! "%~dp0setup_task.py" --name') do set "TN=%%i"
if not defined TN set "TN=XuHuoHua"
schtasks /Create /TN "!TN!" /XML "%~dp0任务定义.xml" /F
echo.
echo If you see SUCCESS above, the task follows schedule.rounds in config.json.
schtasks /Query /TN "!TN!" /FO LIST
pause
