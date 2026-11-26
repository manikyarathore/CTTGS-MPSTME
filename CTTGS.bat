@echo off
REM ============================================================================
REM  CTTGS - College Time Table Generator System  (Windows)
REM  Double-click this file. It does everything by itself:
REM    1. finds Python 3.10-3.13 (installs Python 3.12 with winget if missing)
REM    2. the first time only: builds dist\TimetableGenerator\TimetableGenerator.exe
REM    3. starts the app WITH LOGIN (admin, dean, faculty, student) and opens the browser
REM  First sign-in: admin / admin  (you are asked to set a new password)
REM
REM  Options (run from a Command Prompt in this folder):
REM    CTTGS.bat            start with login (Dean panel available)
REM    CTTGS.bat offline    start without login (one user, admin only)
REM    CTTGS.bat lan        start with login, shared on the college network (port 8000)
REM    CTTGS.bat rebuild    build the .exe again, then start with login
REM ============================================================================
setlocal
cd /d "%~dp0"
title CTTGS - College Time Table Generator System
set "EXE=dist\TimetableGenerator\TimetableGenerator.exe"
set "ARGS=--auth"
if /i "%~1"=="offline" set "ARGS="
if /i "%~1"=="lan" set "ARGS=--auth --host 0.0.0.0 --port 8000"
if /i "%~1"=="rebuild" if exist "dist" rmdir /s /q "dist"
if exist "%EXE%" goto run

echo.
echo  First run: building CTTGS. This takes 5 to 10 minutes and needs internet once.
echo.

REM ---- 1. find a Python the solver supports (OR-Tools: 3.10 to 3.13)
set "PY="
call :try "py -3.12"
call :try "py -3.11"
call :try "py -3.13"
call :try "py -3.10"
call :try "python"
call :tryexe "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto found
echo  Python 3.10-3.13 not found. Installing Python 3.12 with winget...
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :tryexe "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
call :try "py -3.12"
if defined PY goto found
echo.
echo  Could not install Python automatically.
echo  Install Python 3.12 from https://www.python.org/downloads/ (tick "Add python.exe to PATH"),
echo  then double-click CTTGS.bat again.
goto fail

:found
echo  Using %PY%

REM ---- 2. private environment + build the .exe
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || goto fail
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt "pyinstaller>=6.5" || goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean timetable.spec || goto fail
if exist "build" rmdir /s /q "build"
if not exist "%EXE%" goto fail
echo.
echo  Built %EXE%
echo.

REM ---- 3. start
:run
echo  Starting CTTGS %ARGS%
if "%ARGS%"=="--auth" echo  Sign in as admin. Add a Dean under Users, and publish a timetable for the Dean to see it.
if "%~1"=="lan" echo  Others on the network open http://THIS-PC-IP:8000  (find the IP with: ipconfig)
echo  Close this window to stop the app.
echo.
"%EXE%" %ARGS%
goto :eof

:try
if defined PY goto :eof
%~1 -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>nul && set "PY=%~1"
goto :eof

:tryexe
if defined PY goto :eof
if not exist "%~1" goto :eof
"%~1" -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>nul && set PY="%~1"
goto :eof

:fail
echo.
echo  Something went wrong. Read the messages above, fix it, and run CTTGS.bat again.
pause
exit /b 1
