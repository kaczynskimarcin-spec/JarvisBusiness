@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0set-openai-key.ps1"
exit /b %errorlevel%
