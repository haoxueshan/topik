@echo off
setlocal
cd /d "%~dp0"
set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info < (3,11))" 2>nul
if errorlevel 1 set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3,11))" || goto missing
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 goto fail
call ".venv\Scripts\activate.bat" || goto fail
python -m pip install --disable-pip-version-check -r requirements.txt || goto fail
if not exist .env copy /y .env.example .env >nul
python server.py --init || goto fail
echo Ready. Run start.bat to begin.
if not "%1"=="--check" pause
exit /b 0
:missing
echo Install Python 3.11 or newer first.
:fail
echo Installation failed.
if not "%1"=="--check" pause
exit /b 1
