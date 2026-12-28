@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
set "PYCMD=python"
python -c "import sys" >nul 2>&1 || set "PYCMD=py -3"
for /f "delims=" %%i in ('!PYCMD! "%~dp0setup_task.py" --name') do set "TN=%%i"
if not defined TN set "TN=XuHuoHua"
schtasks /Delete /TN "!TN!" /F
echo Task !TN! removed.
pause
