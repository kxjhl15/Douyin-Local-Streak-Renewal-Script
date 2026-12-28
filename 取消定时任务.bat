@echo off
chcp 65001 >nul
schtasks /Delete /TN "XuHuoHua" /F
echo Task XuHuoHua removed.
pause
