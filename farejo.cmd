@echo off
rem Atalho para scripts\farejo.ps1. Uso: .\farejo backup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\farejo.ps1" %*
exit /b %ERRORLEVEL%
