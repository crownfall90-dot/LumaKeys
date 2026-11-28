@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Enable-BootLighting.ps1" %*
if errorlevel 1 pause
