@echo off
setlocal
cd /d "%~dp0"

rem Refuse to create a second server or attach to an unrelated service on port 3000.
netstat -ano -p tcp | findstr /R /C:":3000 .*LISTENING" >nul
if not errorlevel 1 (
  echo Port 3000 is already in use. JobInja was not started again.
  echo If JobInja is already running, open http://127.0.0.1:3000.
  echo Otherwise stop the process using port 3000 and retry.
  pause
  exit /b 1
)

where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher was not found. Install Python 3.13 and enable PATH integration.
  pause
  exit /b 1
)

py -3.13 -c "import sys; assert sys.version_info[:2] == (3, 13)" >nul 2>nul
if errorlevel 1 (
  echo Python 3.13 was not found by the Python Launcher.
  echo Install Python 3.13 or repair the Python Launcher registration.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating the local JobInja environment...
  py -3.13 -m venv .venv
  if errorlevel 1 goto :failed
)

set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys; assert sys.version_info[:2] == (3, 13)" >nul 2>nul
if errorlevel 1 (
  echo The existing .venv is not Python 3.13. It was preserved; remove it manually only if you intend to recreate it.
  pause
  exit /b 1
)
"%PY%" scripts\check_demo_environment.py --quiet
if errorlevel 1 (
  echo Installing the exact pinned Demo Mode dependencies.
  if exist "wheelhouse\." (
    "%PY%" -m pip install --no-index --find-links wheelhouse -r requirements-demo.txt
  ) else (
    "%PY%" -m pip install -r requirements-demo.txt
  )
  if errorlevel 1 goto :failed
  "%PY%" scripts\check_demo_environment.py
  if errorlevel 1 goto :failed
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 goto :failed
python -c "import sys; assert sys.version_info[:2] == (3, 13) and sys.prefix != sys.base_prefix" >nul 2>nul
if errorlevel 1 goto :failed

rem Let private_directory create the isolated directory and ACL.
echo.
echo Starting JobInja in isolated Demo Mode...
echo Open http://127.0.0.1:3000
echo Press Ctrl+C to stop the server.
echo.
python -m jobinja.demo --serve --output-dir "data\demo" --port 3000
exit /b %errorlevel%

:failed
echo.
echo JobInja could not prepare its Python environment.
echo Review the missing or mismatched package names printed above.
echo Check Python 3.13, package-index access, or the complete exact wheelhouse.
echo Never substitute package versions to bypass this check.
pause
exit /b 1
