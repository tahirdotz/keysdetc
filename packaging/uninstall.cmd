@echo off
rem Double-click to remove KeySDetc and delete all data collected about this user.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1"
echo.
pause
