@echo off
chcp 65001 >nul
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DataMatrix hotkey.lnk"
set "SCRIPT=%~dp0dm_hotkey.py"
if not exist "%SCRIPT%" set "SCRIPT=%~dp0..\src\dm_hotkey.py"
for %%I in ("%SCRIPT%") do set "SCRIPT=%%~fI"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK); $s.TargetPath=(Get-Command pyw).Source; $s.Arguments='\"' + $env:SCRIPT + '\" --autostart'; $s.WorkingDirectory=(Split-Path $env:SCRIPT); $s.Save()"
if exist "%LNK%" (echo Добавлено в автозагрузку) else (echo Не получилось добавить в автозагрузку)
pause
