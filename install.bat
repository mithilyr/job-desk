@echo off
rem Installs Job Desk into this folder and puts a shortcut on the desktop. Needs no administrator rights.
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto nopython
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>nul || goto nopython
echo Setting up Job Desk. This can take a few minutes.
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check --upgrade . || goto failed
".venv\Scripts\python.exe" -c "from job_desk.shortcut import make; make()" || echo The shortcut could not be made. Start the app with start.bat instead.
echo.
echo Done. Open "Job Desk" from your desktop.
rem Start-Process lets go of this window, so a tool that runs this file is not left waiting for the app to close.
powershell -NoProfile -Command "Start-Process -FilePath (Resolve-Path '.venv\Scripts\pythonw.exe') -ArgumentList '-m','job_desk'"
goto end
:nopython
echo Job Desk needs Python 3.10 or newer.
echo Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this file again.
goto end
:failed
echo Something went wrong. The message above says what. You can also ask at https://github.com/mithilyr/job-desk/issues
:end
if not defined JOB_DESK_NO_PAUSE pause
