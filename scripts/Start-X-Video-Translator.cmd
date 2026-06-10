@echo off
set "SCRIPT_DIR=%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%launch-x-translator.ps1"
if errorlevel 1 (
  echo.
  echo Startup failed. Press any key to close.
  pause >nul
)
