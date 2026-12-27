@echo off
setlocal
pushd "%~dp0"
where git >nul 2>nul
if errorlevel 1 (
 echo Git was not found. Install Git and restart this window.
 pause
 exit /b 1
)
where py >nul 2>nul
if errorlevel 1 (
 python -X utf8 app.py
) else (
 py -3 -X utf8 app.py
)
if errorlevel 1 pause
popd
