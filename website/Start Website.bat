@echo off
setlocal
title Red Silence
cd /d "%~dp0"

rem Find a working Python 3 (the Microsoft Store stub does not count).
set "PY="
where py >nul 2>&1 && py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY (
  where python >nul 2>&1 && python -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1 && set "PY=python"
)

if not defined PY (
  echo.
  echo  Python 3 was not found, so the live demo cannot connect to the environment.
  echo  Opening the pitch on its own. Install Python 3 from python.org for the live demo.
  echo.
  start "" "%~dp0web\index.html"
  pause
  exit /b 0
)

echo.
echo  Starting Red Silence. Keep this window open while presenting; close it to stop.
echo.
%PY% "%~dp0server.py" --open
if errorlevel 1 (
  echo.
  echo  The server stopped with an error ^(see above^). Opening the pitch on its own.
  start "" "%~dp0web\index.html"
  pause
)
endlocal
