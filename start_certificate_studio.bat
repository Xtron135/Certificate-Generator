@echo off
setlocal EnableExtensions
title Certificate Studio
cd /d "%~dp0"

echo.
echo  ============================================
echo     Certificate Studio - starting...
echo  ============================================
echo.

set "APPDIR=%~dp0"
set "VENV=%APPDIR%.venv"
set "VPY=%VENV%\Scripts\python.exe"

if exist "%VPY%" goto have_venv

rem ---------------------------------------------------------------- find Python 3.9+
set "PY="
call :try_python py -3
if not defined PY call :try_python python
if not defined PY call :try_python python3
if not defined PY call :try_python "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY call :try_python "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY call :try_python "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY call :try_python "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
if defined PY goto make_venv

echo  Python 3.9 or newer is required but was not found on this computer.
echo.
where winget >nul 2>nul
if errorlevel 1 goto no_python
choice /C YN /M "  Install Python 3.12 now using Windows Package Manager (winget)"
if errorlevel 2 goto no_python
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :try_python "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto make_venv
call :try_python py -3
if defined PY goto make_venv
echo.
echo  Python was installed. Please close this window and double-click the start script again.
pause
exit /b 1

:no_python
echo  Please install Python from https://www.python.org/downloads/
echo  IMPORTANT: tick "Add python.exe to PATH" during installation.
echo  Then double-click start_certificate_studio.bat again.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:make_venv
echo  Setting up Certificate Studio for the first time (this takes a few minutes)...
%PY% -m venv "%VENV%"
if errorlevel 1 (
  echo.
  echo  ERROR: Could not create the Python environment in "%VENV%".
  echo  Make sure the folder is writable and try again.
  pause
  exit /b 1
)

:have_venv
rem ---------------------------------------------------------------- install / update dependencies when requirements.txt changed
fc /b "%APPDIR%requirements.txt" "%VENV%\requirements.installed" >nul 2>nul
if not errorlevel 1 goto deps_ok
echo  Installing required components (needs internet the first time)...
"%VPY%" -m pip install --disable-pip-version-check -q --upgrade pip
"%VPY%" -m pip install --disable-pip-version-check -r "%APPDIR%requirements.txt"
if errorlevel 1 (
  echo.
  echo  ERROR: Installing the required components failed.
  echo  Check your internet connection or proxy settings and run this script again.
  echo  Details are shown above.
  pause
  exit /b 1
)
copy /y "%APPDIR%requirements.txt" "%VENV%\requirements.installed" >nul

:deps_ok
rem ---------------------------------------------------------------- start (the launcher detects an already-running copy)
"%VPY%" "%APPDIR%backend\launcher.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo  Certificate Studio stopped with an error ^(code %RC%^).
  echo  See the log file in %%LOCALAPPDATA%%\CertificateStudio\logs\app.log
  pause
  exit /b %RC%
)
timeout /t 3 >nul
exit /b 0

:try_python
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=%*"
exit /b 0
