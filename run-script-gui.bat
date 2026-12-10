@echo off
setlocal
where pwsh.exe >nul 2>&1
if errorlevel 1 goto inbox
pwsh.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-script-gui.ps1" %*
exit /b %errorlevel%
:inbox
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-script-gui.ps1" %*
exit /b %errorlevel%
