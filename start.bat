@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
set "CODE=%ERRORLEVEL%"
if not "%CODE%"=="0" (
  echo.
  echo 启动未完成，退出码 %CODE%。请看上面分别给出的后端结果和前端结果。
  pause
  exit /b %CODE%
)
exit /b 0
