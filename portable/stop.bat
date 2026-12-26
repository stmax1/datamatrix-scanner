@echo off
chcp 65001 >nul
powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process -Filter \"name='pythonw.exe' or name='python.exe'\" | ? CommandLine -like '*dm_hotkey*'; if ($p) { $p | Invoke-CimMethod -MethodName Terminate | Out-Null; Write-Host ('Остановлено экземпляров: ' + @($p).Count) } else { Write-Host 'Сканер не запущен' }"
timeout /t 3 >nul
