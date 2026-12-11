@echo off
rem Double-click to start LEAD ENGINE. No PowerShell policy change needed.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
if errorlevel 1 pause
