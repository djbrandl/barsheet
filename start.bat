@echo off
rem Starts barsheet's desk: the director's local browser app (pipelines/film/references/desk.md).
rem Serves http://127.0.0.1:8770/ on this machine only and opens it in the browser.
rem Close this window to stop it. Extra arguments are passed through (e.g. --no-open, --port 8771).
setlocal
set ROOT=%~dp0.
cd /d "%ROOT%"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% "%ROOT%\scripts\film_production\desk\server.py" --port 8770 %*
if errorlevel 1 (
  echo The desk stopped with an error. If it says the port is in use, the desk is already running.
  timeout /t 8
)
endlocal
