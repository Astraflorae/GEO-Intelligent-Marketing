@echo off
setlocal
if /i "%~1"=="--check" (
  call "%~dp0demo-review.cmd" --check --preview
) else (
  call "%~dp0demo-review.cmd" --preview
)
exit /b %errorlevel%
