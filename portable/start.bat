@echo off
rem Переносная версия: нужен установленный Python 3.10+ (см. install.bat)
set "SCRIPT=%~dp0dm_hotkey.py"
if not exist "%SCRIPT%" set "SCRIPT=%~dp0..\src\dm_hotkey.py"
start "" pyw "%SCRIPT%"
