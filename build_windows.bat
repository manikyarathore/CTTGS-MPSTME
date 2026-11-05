@echo off
REM Builds the offline app for Windows into dist\TimetableGenerator\  (run on a Windows PC with Python 3.10+)
cd /d %~dp0
where npm >nul 2>nul && (pushd admin && call npm ci && call npm run build && popd)
py -m pip install -r requirements-dev.txt || goto :err
py -m PyInstaller --noconfirm --clean timetable.spec || goto :err
echo Done. Double-click dist\TimetableGenerator\TimetableGenerator.exe
goto :eof
:err
echo Build failed.
exit /b 1
