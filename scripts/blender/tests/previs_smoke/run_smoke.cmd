@echo off
rem Smoke test for the blender-previs skill: 3 shots, 2 mannequins, a room, a bar-click song (1 beep per 1.0 s bar).
rem Headless only. Output: %SMOKE_OUT%\previs_smoke_out (default %TEMP%\blender_smoke; wiped and rebuilt on every run).
rem set.json has a reference block, so the run also makes match_frame.png and match_frame.json. Its location still,
rem reference.png, is SYNTHETIC: this fixture room rendered once from the reference camera (Workbench, 800x600 RGB),
rem in colour with shadows, plus a red rug and a wall picture that the grey set leaves out on purpose.
setlocal
set "HERE=%~dp0"
set "REPO=%HERE%..\..\..\.."
set "BLENDER=C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
if not defined SMOKE_OUT set "SMOKE_OUT=%TEMP%\blender_smoke"
set "SCRATCH=%SMOKE_OUT%"
if not exist "%SCRATCH%" mkdir "%SCRATCH%"
set "OUT=%SCRATCH%\previs_smoke_out"
set "CLICK=%SCRATCH%\previs_smoke_click.wav"
if exist "%OUT%" rmdir /s /q "%OUT%"
ffmpeg -v error -y -f lavfi -i "sine=frequency=330:beep_factor=4:duration=12" -c:a pcm_s16le "%CLICK%" || exit /b 2
"%BLENDER%" --background --factory-startup --python "%REPO%\scripts\blender\previs_run.py" -- --plan "%HERE%plan.md" --cast "%HERE%cast.json" --set "%HERE%set.json" --out "%OUT%" --song "%CLICK%" --song-start 1
set "RC=%ERRORLEVEL%"
echo previs smoke exit %RC%
exit /b %RC%
