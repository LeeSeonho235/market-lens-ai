@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" goto start
py -3.12 -m venv .venv
if errorlevel 1 python -m venv .venv
if errorlevel 1 goto failed
:start
".venv\Scripts\python.exe" scripts\start_demo.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Please install Python 3.12 and check the setup messages above.
pause
exit /b 1
