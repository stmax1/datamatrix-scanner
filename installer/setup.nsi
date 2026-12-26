; Установщик «Сканер DataMatrix»
; Ставится в профиль пользователя (права администратора не нужны), как VS Code / Telegram.
Target amd64-unicode
SetCompressor /SOLID lzma
SetCompressorDictSize 64

!define APPNAME   "Сканер DataMatrix"
!define APPID     "DataMatrixScanner"
!define EXE       "DataMatrixScanner.exe"
!ifndef VERSION
  !define VERSION "1.0.0"
!endif
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPID}"
!define RUNKEY    "Software\Microsoft\Windows\CurrentVersion\Run"
!define STARTDIR  "$SMPROGRAMS\${APPNAME}"
!define LAUNCH_ARGS '"$INSTDIR\app\dm_hotkey.py"'

; Пути к исходникам — по умолчанию относительно этой папки (installer\); tools\build_installer.py передаёт свои.
!ifndef ASSETS
  !define ASSETS "assets"
!endif
!ifndef SRC
  !define SRC "..\src"
!endif
!ifndef STAGE
  !define STAGE "..\build\stage"
!endif
!ifndef OUTDIR
  !define OUTDIR "..\dist"
!endif

Name "${APPNAME}"
OutFile "${OUTDIR}\DataMatrixScanner-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\${APPID}"
InstallDirRegKey HKCU "Software\${APPID}" "InstallDir"
RequestExecutionLevel user
ShowInstDetails nevershow
ShowUninstDetails nevershow
BrandingText "${APPNAME} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1049 "ProductName" "${APPNAME}"
VIAddVersionKey /LANG=1049 "FileDescription" "Установка ${APPNAME}"
VIAddVersionKey /LANG=1049 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1049 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1049 "LegalCopyright" "Свободное использование"

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"

!define MUI_ICON "${ASSETS}\icon.ico"
!define MUI_UNICON "${ASSETS}\icon.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${ASSETS}\wizard.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "${ASSETS}\wizard.bmp"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP "${ASSETS}\header.bmp"
!define MUI_ABORTWARNING

!define MUI_WELCOMEPAGE_TITLE "Установка ${APPNAME} ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "Сканер распознаёт DataMatrix, QR, штрихкоды и текст прямо с экрана по горячей клавише и копирует результат в буфер обмена.$\r$\n$\r$\nF1 — скриншот$\r$\nCtrl+Alt+D — код или штрихкод$\r$\nCtrl+Alt+F — весь экран$\r$\nWin+Shift+T — текст$\r$\n$\r$\nПрава администратора не нужны: программа ставится в ваш профиль. Если сканер уже запущен, он будет закрыт и обновлён, настройки сохранятся."
!insertmacro MUI_PAGE_WELCOME
!define MUI_COMPONENTSPAGE_SMALLDESC
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "Готово"
!define MUI_FINISHPAGE_TEXT "${APPNAME} установлен.$\r$\n$\r$\nЗначок появится в трее рядом с часами. Сочетания клавиш и остальные параметры — в «Настройках»."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Запустить сканер"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\app\README.txt"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Открыть краткую инструкцию"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Russian"

; ---------- закрыть работающий сканер (установленный и переносной из zip) ----------
!macro StopScanner
  ; сканер с правами администратора taskkill не закроет — просим его выйти сам через файл команды
  IfFileExists "$APPDATA\${APPID}\*.*" 0 +6
    FileOpen $0 "$APPDATA\${APPID}\command.txt" w
    FileWrite $0 "quit"
    FileClose $0
    Sleep 1500
    Delete "$APPDATA\${APPID}\command.txt"
  nsExec::Exec 'taskkill /F /IM ${EXE}'
  Pop $0
  nsExec::Exec `powershell -NoProfile -NonInteractive -WindowStyle Hidden -Command "Get-CimInstance Win32_Process -Filter \"name='pythonw.exe' or name='python.exe'\" | Where-Object { $$_.CommandLine -like '*dm_hotkey.py*' } | Invoke-CimMethod -MethodName Terminate | Out-Null"`
  Pop $0
  Sleep 700
!macroend

Function LaunchApp
  Exec '"$INSTDIR\${EXE}" ${LAUNCH_ARGS}'
FunctionEnd

; ---------- разделы ----------
Section "${APPNAME} (обязательно)" SecMain
  SectionIn RO
  !insertmacro StopScanner

  ; чистая замена программы, кроме пользовательских данных (они в %APPDATA%)
  RMDir /r "$INSTDIR\Lib"
  RMDir /r "$INSTDIR\DLLs"
  RMDir /r "$INSTDIR\Library"
  RMDir /r "$INSTDIR\app"

  SetOutPath "$INSTDIR"
  File /r "${STAGE}\runtime\*.*"
  SetOutPath "$INSTDIR\app"
  File "${SRC}\dm_hotkey.py"
  File "/oname=scanner.ico" "${ASSETS}\icon.ico"   ; новое имя: со старым Windows показывает прежний значок из кэша
  File "README.txt"
  FileOpen $0 "$INSTDIR\app\installed.flag" w
  FileWrite $0 "${VERSION}"
  FileClose $0

  ; старый автозапуск переносной версии (autostart.bat) — убираем, чтобы не было двух сканеров
  Delete "$SMSTARTUP\DataMatrix hotkey.lnk"

  ; меню «Пуск»
  SetOutPath "$INSTDIR"
  CreateDirectory "${STARTDIR}"
  CreateShortcut "${STARTDIR}\${APPNAME}.lnk" "$INSTDIR\${EXE}" '${LAUNCH_ARGS}' "$INSTDIR\app\scanner.ico" 0 SW_SHOWNORMAL "" "Распознавание DataMatrix, штрихкодов и текста с экрана"
  CreateShortcut "${STARTDIR}\Настройки сканера DataMatrix.lnk" "$INSTDIR\${EXE}" '${LAUNCH_ARGS} --settings' "$INSTDIR\app\scanner.ico" 0
  CreateShortcut "${STARTDIR}\Инструкция.lnk" "$INSTDIR\app\README.txt"
  CreateShortcut "${STARTDIR}\Удалить ${APPNAME}.lnk" "$INSTDIR\Uninstall.exe"

  ; удаление через «Параметры → Приложения»
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\${APPID}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\${APPID}" "Version" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\app\scanner.ico"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" $0

  ; автозапуск по умолчанию убираем — раздел ниже добавит его, если отмечен
  DeleteRegValue HKCU "${RUNKEY}" "${APPID}"
SectionEnd

Section "Запускать при входе в Windows" SecAuto
  WriteRegStr HKCU "${RUNKEY}" "${APPID}" '"$INSTDIR\${EXE}" ${LAUNCH_ARGS} --autostart'
SectionEnd

Section "Ярлык на рабочем столе" SecDesk
  SetOutPath "$INSTDIR"
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${EXE}" '${LAUNCH_ARGS}' "$INSTDIR\app\scanner.ico" 0
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} "Программа, Python и библиотеки распознавания. Ярлыки в меню «Пуск»."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecAuto} "Сканер сам запускается при входе в Windows и ждёт горячих клавиш в трее."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesk} "Ярлык «${APPNAME}» на рабочем столе."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Function .onInit
  ; при обновлении — ставим туда же, где стояло
  ReadRegStr $0 HKCU "Software\${APPID}" "InstallDir"
  ${If} $0 != ""
    StrCpy $INSTDIR $0
  ${EndIf}
FunctionEnd

; ---------- удаление ----------
Function un.onInit
  MessageBox MB_YESNO|MB_ICONQUESTION "Удалить ${APPNAME}?" /SD IDYES IDYES +2
  Abort
FunctionEnd

Section "Uninstall"
  !insertmacro StopScanner
  DeleteRegValue HKCU "${RUNKEY}" "${APPID}"
  nsExec::Exec 'schtasks /Delete /F /TN "${APPID}"'
  Pop $0
  Delete "$DESKTOP\${APPNAME}.lnk"
  RMDir /r "${STARTDIR}"
  RMDir /r "$INSTDIR\Lib"
  RMDir /r "$INSTDIR\DLLs"
  RMDir /r "$INSTDIR\Library"
  RMDir /r "$INSTDIR\app"
  ; только свои файлы — на случай, если папку установки выбрали общую
  Delete "$INSTDIR\*.dll"
  Delete "$INSTDIR\python.exe"
  Delete "$INSTDIR\pythonw.exe"
  Delete "$INSTDIR\${EXE}"
  Delete "$INSTDIR\LICENSE_PYTHON.txt"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegKey HKCU "Software\${APPID}"
  IfSilent done
  IfFileExists "$APPDATA\${APPID}\*.*" 0 done
    MessageBox MB_YESNO|MB_ICONQUESTION "Удалить также настройки и журнал распознанных кодов?$\r$\n($APPDATA\${APPID})" IDNO done
    RMDir /r "$APPDATA\${APPID}"
  done:
SectionEnd
