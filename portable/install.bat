@echo off
chcp 65001 >nul
set "REQ=%~dp0requirements.txt"
if not exist "%REQ%" set "REQ=%~dp0..\src\requirements.txt"
where py >nul 2>nul || (echo Python не найден. Установите: winget install Python.Python.3.12 & pause & exit /b 1)
py -m pip install --user -r "%REQ%"
if errorlevel 1 (echo Ошибка установки & pause & exit /b 1)
echo.
echo Готово. Запуск: start.bat
pause
