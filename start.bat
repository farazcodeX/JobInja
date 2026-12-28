@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not exist "scripts\local_launcher.py" goto :incomplete
rem Prefer registered CPython 3.13, then a verified PATH installation, then existing venv.
where py >nul 2>nul
if not errorlevel 1 (
  py -3.13 -I -c "import sys; assert sys.version_info[:2] == (3,13)" >nul 2>nul
  if not errorlevel 1 goto :py
)
where python >nul 2>nul
if not errorlevel 1 (
  python -I -c "import sys; assert sys.version_info[:2] == (3,13)" >nul 2>nul
  if not errorlevel 1 goto :python
)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -I -c "import sys; assert sys.version_info[:2] == (3,13)" >nul 2>nul
  if not errorlevel 1 goto :venv
)
echo Compatible CPython 3.13 not found. Install Python 3.13 from python.org with the launcher or PATH enabled.
echo Application startup was not attempted.
goto :failed
:py
py -3.13 -E -s scripts\local_launcher.py %*
goto :done
:python
python -E -s scripts\local_launcher.py %*
goto :done
:venv
".venv\Scripts\python.exe" -E -s scripts\local_launcher.py %*
goto :done
:incomplete
echo Incomplete JobInja checkout. Extract or clone all repository files.
echo Application startup was not attempted.
:failed
if "%~1"=="" pause
exit /b 1
:done
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" if "%~1"=="" pause
exit /b %RESULT%
