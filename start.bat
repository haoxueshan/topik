@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" goto fail
call ".venv\Scripts\activate.bat" || goto fail
python server.py --open
if errorlevel 1 goto fail
exit /b 0
:fail
echo Startup failed. Check the error above, .env and install.bat.
pause
exit /b 1
