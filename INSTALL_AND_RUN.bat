@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title GameShelf v0.9.40
echo ===================================================
echo      GAMESHELF v0.9.40 - RATE-LIMIT RESILIENT UPDATES
echo ===================================================
if not exist "main.py" (
  echo ERROR: main.py was not found beside this launcher.
  pause
  exit /b 1
)
if exist ".venv\Scripts\python.exe" goto checkdeps
where py >nul 2>&1
if not errorlevel 1 (set "PY=py -3") else (set "PY=python")
%PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo Python 3.10 or newer is required. Install it and run again.
  pause
  exit /b 1
)
echo Creating local Python environment...
%PY% -m venv ".venv"
if errorlevel 1 goto failed
:checkdeps
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10 or newer is required'"
if errorlevel 1 (
 echo ERROR: The existing GameShelf Python environment is older than Python 3.10.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -c "from version_info import version_file_matches; assert version_file_matches(), 'Version metadata mismatch'"
if errorlevel 1 (
 echo ERROR: GameShelf installation version mismatch.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -c "import PySide6" >nul 2>&1
if errorlevel 1 (
  echo Installing the PySide6 interface library...
  ".venv\Scripts\python.exe" -m pip install "PySide6>=6.6,<7"
  if errorlevel 1 goto failed
)
rem Existing installations have PySide6 but may lack the new SDL controller support.
".venv\Scripts\python.exe" -c "import pygame; import pygame._sdl2.controller" >nul 2>&1
if errorlevel 1 (
  echo Installing SDL controller support for Xbox, PlayStation and other gamepads...
  ".venv\Scripts\python.exe" -m pip install "pygame-ce>=2.5.3,<3"
  if errorlevel 1 echo WARNING: SDL install failed; XInput controllers may still work.
)
"%~dp0.venv\Scripts\python.exe" -c "import py7zr" >nul 2>&1
if errorlevel 1 (
  echo Installing 7z archive support for emulator updates...
  ".venv\Scripts\python.exe" -m pip install "py7zr>=0.22,<2"
  if errorlevel 1 echo WARNING: 7z updates (PCSX2/Dolphin/Vita3K) need py7zr installed.
)
".venv\Scripts\python.exe" -c "import psutil" >nul 2>&1
if errorlevel 1 (
  echo Installing emulator process monitoring support...
  ".venv\Scripts\python.exe" -m pip install "psutil>=5.9,<8"
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" main.py
if errorlevel 1 (
 echo GameShelf exited with an error.
 pause
 exit /b 1
)
exit /b 0
:failed
echo Setup failed. Check Python or your internet connection.
pause
exit /b 1
