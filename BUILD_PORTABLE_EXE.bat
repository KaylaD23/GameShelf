@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title GameShelf portable build

where py >nul 2>&1
if not errorlevel 1 (set "PY=py -3") else (set "PY=python")
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

rem The output folder is generated build output, not the user's installed GameShelf.
if exist "dist\GameShelf" rmdir /s /q "dist\GameShelf"
if exist "build\GameShelf" rmdir /s /q "build\GameShelf"

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --hidden-import cover_ui --hidden-import cover_downloader --icon "assets\gameshelf.ico" --add-data "assets\gameshelf.ico;assets" --add-data "assets\gameshelf.png;assets" --add-data "assets\gameshelf_wordmark.png;assets" --name GameShelf main.py
if errorlevel 1 goto :fail

echo.
echo Downloading official emulator distributions into the build output...
".venv\Scripts\python.exe" prepare_build_emulators.py --destination "dist\GameShelf\Emulators"
if errorlevel 1 goto :fail

echo.
echo Build complete: dist\GameShelf\GameShelf.exe
echo Emulator archives were downloaded from their official project release pages.
echo Emulator binaries are not stored in the source repository.
pause
exit /b 0

:fail
echo.
echo BUILD FAILED. The output may be incomplete and must not be distributed.
pause
exit /b 1
