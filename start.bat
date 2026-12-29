@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run install.bat first.
  pause
  exit /b 1
)
powershell -NoProfile -Command "Start-Process -FilePath (Resolve-Path '.venv\Scripts\pythonw.exe') -ArgumentList '-m','job_desk'"
