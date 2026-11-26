@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop.ps1"
set "CODE=%ERRORLEVEL%"
if not "%CODE%"=="0" (
  echo.
  echo 停止未完成，退出码 %CODE%。窗口保持打开，方便查看原因。
  pause
  exit /b %CODE%
)
exit /b 0
