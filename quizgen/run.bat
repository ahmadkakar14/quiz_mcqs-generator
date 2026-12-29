@echo off
cd /d "%~dp0"
if not exist app.py (echo Extract the zip first: right-click it and choose Extract All. & pause & exit /b)
set PY=python
where py >nul 2>nul && set PY=py
%PY% -m pip install -r requirements.txt || (echo Setup failed. Take a screenshot of this window. & pause & exit /b)
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:5000"
%PY% app.py
pause
