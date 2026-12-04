; WALKER account server installer (stage 3, 03.12.2026): NSIS 3, Unicode.
; makensis -DVERSION=<v> -DSOURCE=<folder with walker-server.exe> -DOUTFILE=<setup.exe> walker-server.nsi
; (walker/server/build.sh). Installs for the current user, without administrator
; rights: C:\WalkerServer by default, Start menu shortcuts, an uninstall entry in
; HKCU. Asks the mail settings and passes them to "walker-server.exe -initconfig" in
; the environment (the password does not show in the command line); an existing
; walker-server.cfg is kept. The uninstaller keeps the base, the settings and the
; logs unless "remove the data" is ticked. DEVELOPMENT.md, section 18.
;
; This file is part of WALKER (GPL v2, see COPYING.txt).

Unicode true
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

!ifndef VERSION
  !define VERSION "0.0"
!endif
!ifndef SOURCE
  !define SOURCE "..\..\dist\server"
!endif
!ifndef OUTFILE
  !define OUTFILE "WalkerServerSetup.exe"
!endif
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\WalkerServer"
!define MENU_FOLDER "$SMPROGRAMS\WALKER Server"

Name "WALKER Server ${VERSION}"
Caption "WALKER — сервер аккаунтов ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "C:\WalkerServer"
InstallDirRegKey HKCU "Software\WalkerServer" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "WALKER"

Var MailDialog
Var HostField
Var PortField
Var SecurityField
Var UserField
Var PasswordField
Var FromField
Var MailHost
Var MailPort
Var MailSecurity
Var MailUser
Var MailPassword
Var MailFrom
Var RemoveDataBox
Var RemoveData

!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Сервер аккаунтов WALKER"
!define MUI_WELCOMEPAGE_TEXT "Программа установит сервер аккаунтов WALKER ${VERSION}: регистрация игроков с подтверждением почты, вход, аккаунты.$\r$\n$\r$\nСервер работает на этом компьютере (http://127.0.0.1:8080). Права администратора не нужны.$\r$\n$\r$\nТолько 64-битная Windows 7, 10, 11."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
Page custom MailPageCreate MailPageLeave
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\walker-server.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Запустить сервер"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\README.txt"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Открыть инструкцию"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
UninstPage custom un.DataPageCreate un.DataPageLeave
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Russian"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Сервер аккаунтов WALKER работает только в 64-битной Windows."
    Abort
  ${EndIf}
  StrCpy $MailHost "smtp.yandex.ru"
  StrCpy $MailPort "465"
  StrCpy $MailSecurity "ssl"
FunctionEnd

; --- the running server and panel (04.12.2026): their files cannot be replaced or removed while
; they run; after a yes the server is asked to end ("walker-server.exe -stop" - POST
; /panel/shutdown, the base is closed properly), the panel is closed; what still runs after
; 10 seconds is ended by taskkill /F ---
Var StopExe

!macro FILES_LOCKED_FUNCTION PREFIX
; $0: "1" when walker-server.exe or walker-panel.exe of the folder is in use
Function ${PREFIX}FilesLocked
  StrCpy $0 "0"
  ${If} ${FileExists} "$INSTDIR\walker-server.exe"
    ClearErrors
    FileOpen $1 "$INSTDIR\walker-server.exe" a
    ${If} ${Errors}
      StrCpy $0 "1"
    ${Else}
      FileClose $1
    ${EndIf}
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\walker-panel.exe"
    ClearErrors
    FileOpen $1 "$INSTDIR\walker-panel.exe" a
    ${If} ${Errors}
      StrCpy $0 "1"
    ${Else}
      FileClose $1
    ${EndIf}
  ${EndIf}
FunctionEnd

; $StopExe: a walker-server.exe that knows -stop
Function ${PREFIX}StopRunning
  Call ${PREFIX}FilesLocked
  ${If} $0 == "0"
    Return
  ${EndIf}
  MessageBox MB_OKCANCEL|MB_ICONQUESTION "Сервер аккаунтов WALKER или панель управления сейчас работают.$\n$\nОстановить их и продолжить?" /SD IDOK IDOK stop
  Abort
stop:
  ; the output of the programs is not shown (nsExec::Exec): the console of Windows writes in
  ; the OEM code page (866), the window of the installer shows it as 1251 - unreadable
  DetailPrint "Остановка сервера аккаунтов..."
  nsExec::Exec '"$StopExe" -stop -config "$INSTDIR\walker-server.cfg"'
  Pop $3
  StrCpy $1 $3
  ${If} $1 == "0"
    DetailPrint "Сервер аккаунтов остановлен (или не отвечал по своему адресу)"
  ${ElseIf} $1 == "2"
    DetailPrint "Работает сервер старше 0.6 без команды остановки: он будет завершён"
  ${Else}
    DetailPrint "Сервер аккаунтов не остановился за 10 секунд (код $1): он будет завершён"
  ${EndIf}
  ; the panel: closed if it runs (it asks itself about the battle servers started from it)
  ${If} ${FileExists} "$INSTDIR\walker-panel.exe"
    ClearErrors
    FileOpen $1 "$INSTDIR\walker-panel.exe" a
    ${If} ${Errors}
      DetailPrint "Закрытие панели управления..."
      nsExec::Exec '"$SYSDIR\taskkill.exe" /IM walker-panel.exe'
      Pop $1
    ${Else}
      FileClose $1
    ${EndIf}
  ${EndIf}
  StrCpy $2 0
  ${If} $3 == "2"
    StrCpy $2 20        ; an old server does not stop by itself: no waiting
  ${EndIf}
  ${Do}
    Call ${PREFIX}FilesLocked
    ${If} $0 == "0"
    ${OrIf} $2 >= 20
      ${Break}
    ${EndIf}
    Sleep 500
    IntOp $2 $2 + 1
  ${Loop}
  ${If} $0 == "1"
    DetailPrint "Завершение процессов сервера аккаунтов и панели"
    nsExec::Exec '"$SYSDIR\taskkill.exe" /F /IM walker-server.exe'
    Pop $1
    nsExec::Exec '"$SYSDIR\taskkill.exe" /F /IM walker-panel.exe'
    Pop $1
    Sleep 1500
    Call ${PREFIX}FilesLocked
    ${If} $0 == "1"
      DetailPrint "Файлы в папке всё ещё заняты: закройте сервер и панель вручную и нажмите «Повтор»"
    ${EndIf}
  ${EndIf}
FunctionEnd
!macroend
!insertmacro FILES_LOCKED_FUNCTION ""
!insertmacro FILES_LOCKED_FUNCTION "un."

; --- the mail page: skipped when walker-server.cfg is already in the folder ---

Function MailPageCreate
  ${If} ${FileExists} "$INSTDIR\walker-server.cfg"
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Почта для писем игрокам" "Через этот ящик сервер отправляет коды подтверждения регистрации"
  nsDialogs::Create 1018
  Pop $MailDialog
  ${If} $MailDialog == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 24u "Ящик почтовой службы (лучше отдельный, для игры) и его «пароль приложения» — он создаётся в настройках ящика, это не пароль от самого ящика. Можно оставить пустым и заполнить позже в walker-server.cfg."
  Pop $0
  ${NSD_CreateLabel} 0 30u 30% 10u "SMTP-сервер"
  Pop $0
  ${NSD_CreateText} 32% 28u 50% 12u "$MailHost"
  Pop $HostField
  ${NSD_CreateLabel} 0 46u 30% 10u "Порт / защита"
  Pop $0
  ${NSD_CreateText} 32% 44u 15% 12u "$MailPort"
  Pop $PortField
  ${NSD_CreateDropList} 49% 44u 33% 50u ""
  Pop $SecurityField
  ${NSD_CB_AddString} $SecurityField "ssl"
  ${NSD_CB_AddString} $SecurityField "starttls"
  ${NSD_CB_SelectString} $SecurityField "$MailSecurity"
  ${NSD_CreateLabel} 0 62u 30% 10u "Ящик (логин)"
  Pop $0
  ${NSD_CreateText} 32% 60u 50% 12u "$MailUser"
  Pop $UserField
  ${NSD_CreateLabel} 0 78u 30% 10u "Пароль приложения"
  Pop $0
  ${NSD_CreatePassword} 32% 76u 50% 12u "$MailPassword"
  Pop $PasswordField
  ${NSD_CreateLabel} 0 94u 30% 10u "Отправитель"
  Pop $0
  ${NSD_CreateText} 32% 92u 50% 12u "$MailFrom"
  Pop $FromField
  ${NSD_CreateLabel} 0 108u 100% 24u "Отправитель, например: WALKER <walker.game@yandex.ru>; пусто — как ящик.$\r$\nЯндекс, Mail.ru, Gmail: порт 465 и ssl или 587 и starttls."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function MailPageLeave
  ${NSD_GetText} $HostField $MailHost
  ${NSD_GetText} $PortField $MailPort
  ${NSD_GetText} $SecurityField $MailSecurity
  ${NSD_GetText} $UserField $MailUser
  ${NSD_GetText} $PasswordField $MailPassword
  ${NSD_GetText} $FromField $MailFrom
FunctionEnd

Section "Сервер" MainSection
  ; the new walker-server.exe stops the old one: the old may not know -stop
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File /oname=walker-server-stop.exe "${SOURCE}\walker-server.exe"
  StrCpy $StopExe "$PLUGINSDIR\walker-server-stop.exe"
  Call StopRunning
  SetOutPath "$INSTDIR"
  File "${SOURCE}\walker-server.exe"
  File "${SOURCE}\walker-panel.exe"
  File "README.txt"
  CreateDirectory "$INSTDIR\logs"
  ; the settings: from the defaults of the program and the page above (a kept file is not touched)
  System::Call 'Kernel32::SetEnvironmentVariable(t "WALKER_SMTP_HOST", t "$MailHost")'
  System::Call 'Kernel32::SetEnvironmentVariable(t "WALKER_SMTP_PORT", t "$MailPort")'
  System::Call 'Kernel32::SetEnvironmentVariable(t "WALKER_SMTP_SECURITY", t "$MailSecurity")'
  System::Call 'Kernel32::SetEnvironmentVariable(t "WALKER_SMTP_USER", t "$MailUser")'
  System::Call 'Kernel32::SetEnvironmentVariable(t "WALKER_SMTP_PASSWORD", t "$MailPassword")'
  System::Call 'Kernel32::SetEnvironmentVariable(t "WALKER_SMTP_FROM", t "$MailFrom")'
  nsExec::Exec '"$INSTDIR\walker-server.exe" -initconfig'
  Pop $0
  System::Call 'Kernel32::SetEnvironmentVariable(t "WALKER_SMTP_PASSWORD", p 0)'
  ${If} $0 != 0
    DetailPrint "walker-server.cfg не создан (код $0); он появится при первом запуске сервера"
  ${EndIf}

  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "Software\WalkerServer" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "WALKER — сервер аккаунтов"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "WALKER"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1

  CreateDirectory "${MENU_FOLDER}"
  CreateShortcut "${MENU_FOLDER}\Панель управления.lnk" "$INSTDIR\walker-panel.exe" "" "$INSTDIR\walker-panel.exe" 0 SW_SHOWNORMAL "" "Запуск и остановка серверов, статистика"
  CreateShortcut "${MENU_FOLDER}\Walker Server.lnk" "$INSTDIR\walker-server.exe" "" "$INSTDIR\walker-server.exe" 0 SW_SHOWNORMAL "" "Запустить сервер аккаунтов"
  CreateShortcut "${MENU_FOLDER}\Проверить почту.lnk" "$INSTDIR\walker-server.exe" "-testmail ask" "$INSTDIR\walker-server.exe" 0 SW_SHOWNORMAL "" "Пробное письмо через ящик из настроек"
  CreateShortcut "${MENU_FOLDER}\Проверить соединения.lnk" "$SYSDIR\cmd.exe" '/k ""$INSTDIR\walker-server.exe" -testnet"' "$INSTDIR\walker-server.exe" 0 SW_SHOWNORMAL "" "Соединения с почтовыми серверами"
  CreateShortcut "${MENU_FOLDER}\Настройки.lnk" "$WINDIR\notepad.exe" '"$INSTDIR\walker-server.cfg"' "$WINDIR\notepad.exe" 0
  CreateShortcut "${MENU_FOLDER}\Журнал.lnk" "$WINDIR\notepad.exe" '"$INSTDIR\logs\walker-server.log"' "$WINDIR\notepad.exe" 0
  CreateShortcut "${MENU_FOLDER}\Папка сервера.lnk" "$INSTDIR"
  CreateShortcut "${MENU_FOLDER}\Инструкция.lnk" "$WINDIR\notepad.exe" '"$INSTDIR\README.txt"' "$WINDIR\notepad.exe" 0
  WriteINIStr "${MENU_FOLDER}\Тестовая страница.url" "InternetShortcut" "URL" "http://127.0.0.1:8080/dev"
  CreateShortcut "${MENU_FOLDER}\Удалить.lnk" "$INSTDIR\uninstall.exe"
  CreateShortcut "$DESKTOP\Walker Server.lnk" "$INSTDIR\walker-server.exe" "" "$INSTDIR\walker-server.exe" 0
  CreateShortcut "$DESKTOP\WALKER - панель управления.lnk" "$INSTDIR\walker-panel.exe" "" "$INSTDIR\walker-panel.exe" 0
SectionEnd

; --- uninstall ---

Function un.onInit
  ReadRegStr $0 HKCU "Software\WalkerServer" "InstallDir"
  ${If} $0 != ""
    StrCpy $INSTDIR $0
  ${EndIf}
FunctionEnd

Function un.DataPageCreate
  !insertmacro MUI_HEADER_TEXT "Данные сервера" "База аккаунтов, настройки и журналы"
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 30u "Программа и ярлыки будут удалены. База аккаунтов (walker.db), настройки (walker-server.cfg) и журналы останутся в папке $INSTDIR, если не отметить пункт ниже."
  Pop $0
  ${NSD_CreateCheckbox} 0 40u 100% 12u "Удалить и данные: базу аккаунтов, настройки, журналы"
  Pop $RemoveDataBox
  nsDialogs::Show
FunctionEnd

Function un.DataPageLeave
  ${NSD_GetState} $RemoveDataBox $RemoveData
FunctionEnd

Section "Uninstall"
  StrCpy $StopExe "$INSTDIR\walker-server.exe"
  Call un.StopRunning
  Delete "$INSTDIR\walker-server.exe"
  Delete "$INSTDIR\walker-panel.exe"
  Delete "$INSTDIR\README.txt"
  Delete "$INSTDIR\uninstall.exe"
  ${If} $RemoveData == ${BST_CHECKED}
    Delete "$INSTDIR\walker-server.cfg"
    Delete "$INSTDIR\walker.db"
    Delete "$INSTDIR\walker.db-wal"
    Delete "$INSTDIR\walker.db-shm"
    Delete "$INSTDIR\walker-panel.cfg"
    RMDir /r "$INSTDIR\logs"
    RMDir /r "$INSTDIR\backup"
  ${EndIf}
  RMDir "$INSTDIR"
  Delete "${MENU_FOLDER}\*.lnk"
  Delete "${MENU_FOLDER}\*.url"
  RMDir "${MENU_FOLDER}"
  Delete "$DESKTOP\Walker Server.lnk"
  Delete "$DESKTOP\WALKER - панель управления.lnk"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  DeleteRegKey HKCU "Software\WalkerServer"
SectionEnd
