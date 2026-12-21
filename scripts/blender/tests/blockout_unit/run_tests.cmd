@echo off
rem blender-blockout unit assertions for the library changes of 2026-11-01 (one per change; see test_lib_changes.py).
rem Headless, about 20 s; writes only under a temp folder it removes. Exit 0 all pass, 1 a failure, 3 a crash.
setlocal
set HERE=%~dp0
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --background --factory-startup --python-exit-code 3 ^
  --python "%HERE%test_lib_changes.py"
exit /b %ERRORLEVEL%
