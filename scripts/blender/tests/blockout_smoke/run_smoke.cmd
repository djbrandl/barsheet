@echo off
rem blender-blockout smoke test: a 6 s, two-shot guide clip built headless, audited, rendered lit, with the hand-off
rem sheet, stills and director's copy. Extra arguments (--force, --size 960x540, --keep-png) pass through.
setlocal
set HERE=%~dp0
if not defined SMOKE_OUT set SMOKE_OUT=%TEMP%\blender_smoke
set OUT=%SMOKE_OUT%\blockout_smoke_out
if not exist "%SMOKE_OUT%" mkdir "%SMOKE_OUT%"
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python-exit-code 3 ^
  --python "%HERE%..\..\blockout_run.py" -- ^
  --shots "%HERE%shots.md" --cast "%HERE%cast.json" --set "%HERE%set.json" --scene "%HERE%scene.py" ^
  --out "%OUT%" --size 1280x720 %*
exit /b %ERRORLEVEL%
