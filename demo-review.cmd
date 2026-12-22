@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=apps\api\.venv\Scripts\python.exe"
if not exist "%PY%" goto setup
if not exist "apps\web\node_modules\.bin\vite.cmd" goto setup
echo Building the local review demo. No business database is used.
set "OPEN=--open-copy"
if /i "%~2"=="--preview" set "OPEN=--open-preview"
if /i "%~1"=="--preview" set "OPEN=--open-preview"
call npm.cmd --prefix apps/web run build
if errorlevel 1 goto failed
if /i "%~1"=="--check" (
  "%PY%" -I -B -X utf8 apps/api/scripts/demo_web.py --practice %OPEN% --check
) else (
  echo Press Ctrl+C after the demo to stop the temporary server.
  "%PY%" -I -B -X utf8 apps/api/scripts/demo_web.py --practice %OPEN%
)
if errorlevel 1 goto failed
exit /b 0

:setup
echo Install the project dependencies first. See docs/clean_install.md.
:failed
if /i not "%~1"=="--check" pause
exit /b 1
