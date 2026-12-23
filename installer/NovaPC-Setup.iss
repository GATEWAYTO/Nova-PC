; Nova PC v1.0.2 — Dual-Mode Inno Setup 6 Windows 10 & 11 Installer
; Offers TWO installation modes right inside the setup wizard:
;   Mode 1: Normal PC Installation (Standard install, Desktop/Start Menu shortcuts, 24/7 Boot Auto-Start)
;   Mode 2: Pendrive / Portable USB Mode (Installs onto USB drive, creates autorun.inf + Launch_NovaPC.bat,
;           zero host-PC clutter, and optionally installs NovaUSBWatcher.exe on this PC for true plug-in auto-run!)

#define MyAppName "Nova PC"
#define MyAppVersion "1.0.2"
#define MyAppPublisher "Nova PC"
#define MyAppExeName "NovaPC.exe"
#define MyAppGuidePdf "docs\NovaPC_Complete_Guide.pdf"

[Setup]
AppId={{8D4F2C6E-9B17-4A5E-A2D1-6E0C7F91B401}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=NovaPC-Setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Uninstallable=not IsPendriveMode
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]

; PC & Voice Permissions (asked right during installation so voice works immediately)
Name: "micperm"; Description: "Grant Desktop Microphone Permission in Windows Privacy (required to talk to Nova PC)"; GroupDescription: "Voice & PC Permissions (Recommended):"
Name: "fwrule"; Description: "Allow Nova PC through Windows Defender Firewall (for Local & Cloud AI)"; GroupDescription: "Voice & PC Permissions (Recommended):"
; Normal PC Mode tasks
Name: "desktopicon"; Description: "Create a &Desktop shortcut for Nova PC"; GroupDescription: "Normal PC Shortcuts:"; Check: not IsPendriveMode
Name: "desktoppdf"; Description: "Create a &Desktop shortcut for the Offline Setup Guide (PDF)"; GroupDescription: "Normal PC Shortcuts:"; Check: not IsPendriveMode
Name: "autostart"; Description: "Start Nova PC automatically when Windows boots (24/7 mode)"; GroupDescription: "Normal PC Startup:"; Check: not IsPendriveMode

; Pendrive Mode optional task (installs tiny background USB watcher on THIS PC so plugging in the pendrive auto-runs Nova PC!)
Name: "usbautorun"; Description: "Enable Automatic Plug-In Launch on THIS PC (installs lightweight NovaUSBWatcher)"; GroupDescription: "Pendrive Plug & Auto-Run (Windows 10/11):"; Check: IsPendriveMode

[Dirs]
Name: "{app}\assets"
Name: "{app}\config"; Permissions: users-modify
Name: "{app}\docs"
Name: "{app}\downloads"
Name: "{app}\knowledge"
Name: "{app}\assets\fonts"; Permissions: users-modify
Name: "{app}\logs"; Permissions: users-modify
Name: "{app}\models\ollama"; Permissions: users-modify
Name: "{app}\models\vosk"; Permissions: users-modify
Name: "{app}\runtime\ollama"; Permissions: users-modify

[Files]
Source: "..\dist\NovaPC\NovaPC.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\NovaPC\NovaWatchdog.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\NovaPC\NovaUSBWatcher.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\NovaPC\assets\*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\NovaPC\docs\NovaPC_Complete_Guide.pdf"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\dist\NovaPC\README.md"; DestDir: "{app}"; Flags: ignoreversion

; Also copy NovaUSBWatcher.exe to %LocalAppData%\NovaPC-USBWatcher when Pendrive Auto-Run task is checked
Source: "..\dist\NovaPC\NovaUSBWatcher.exe"; DestDir: "{localappdata}\NovaPC-USBWatcher"; Flags: ignoreversion; Tasks: usbautorun

[Icons]
; Start Menu shortcuts (Normal PC Mode only)
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icon.ico"; Comment: "Launch Nova PC Futuristic AI Cockpit"; Check: not IsPendriveMode
Name: "{group}\Nova PC Complete Guide (Offline PDF)"; Filename: "{app}\{#MyAppGuidePdf}"; Comment: "Open Nova PC Offline Setup & Hotkeys Manual"; Check: not IsPendriveMode
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"; Check: not IsPendriveMode

; Desktop shortcuts (Normal PC Mode only)
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icon.ico"; Tasks: desktopicon; Comment: "Launch Nova PC"
Name: "{autodesktop}\Nova PC Guide (PDF)"; Filename: "{app}\{#MyAppGuidePdf}"; Tasks: desktoppdf; Comment: "Open Nova PC Offline Setup & Hotkeys PDF Manual"

[Registry]

; Grant Windows 10/11 Microphone Privacy access for desktop apps when approved during setup
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"; ValueType: string; ValueName: "Value"; ValueData: "Allow"; Tasks: micperm
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged"; ValueType: string; ValueName: "Value"; ValueData: "Allow"; Tasks: micperm
; Normal PC Mode: auto-start NovaPC.exe on Windows boot
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "NovaPC"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

; Pendrive Mode: auto-start lightweight NovaUSBWatcher.exe so plugging in the pendrive auto-launches Nova PC
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "NovaPC_USBWatcher"; ValueData: """{localappdata}\NovaPC-USBWatcher\NovaUSBWatcher.exe"""; Flags: uninsdeletevalue; Tasks: usbautorun

[Run]

; Grant Windows Firewall inbound rule for NovaPC.exe
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""Nova PC"" dir=in action=allow program=""{app}\NovaPC.exe"" enable=yes"; Flags: runhidden; Tasks: fwrule
; Open Windows Microphone Privacy Settings so desktop app access can be confirmed
Filename: "cmd.exe"; Parameters: "/c start ms-settings:privacy-microphone"; Description: "Check Windows Microphone Permission"; Flags: postinstall nowait shellexec skipifsilent
Filename: "{localappdata}\NovaPC-USBWatcher\NovaUSBWatcher.exe"; Flags: nowait runhidden; Tasks: usbautorun
Filename: "{app}\{#MyAppGuidePdf}"; Description: "Open Offline Setup & Hotkeys Guide (PDF)"; Flags: postinstall shellexec skipifsilent unchecked
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} now (Zero-Click Local AI Setup)"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM NovaWatchdog.exe /F"; Flags: runhidden; RunOnceId: "KillNovaWatchdog"
Filename: "{sys}\taskkill.exe"; Parameters: "/IM NovaPC.exe /F"; Flags: runhidden; RunOnceId: "KillNovaPC"
Filename: "{sys}\taskkill.exe"; Parameters: "/IM NovaUSBWatcher.exe /F"; Flags: runhidden; RunOnceId: "KillNovaUSBWatcher"

[Code]
var
  ModePage: TInputOptionWizardPage;
  NormalDefaultDir: String;

function GetDriveTypeW(lpRootPathName: String): UINT;
  external 'GetDriveTypeW@kernel32.dll stdcall';

function FindFirstRemovableDrive(): String;
var
  I: Integer;
  Root: String;
begin
  Result := '';
  for I := Ord('D') to Ord('Z') do
  begin
    Root := Chr(I) + ':\';
    if GetDriveTypeW(Root) = 2 then
    begin
      Result := Root;
      Exit;
    end;
  end;
end;

function IsPendriveMode(): Boolean;
begin
  Result := (ModePage <> nil) and (ModePage.SelectedValueIndex = 1);
end;

procedure InitializeWizard();
begin
  NormalDefaultDir := ExpandConstant('{autopf}\{#MyAppName}');

  ModePage := CreateInputOptionPage(
    wpWelcome,
    'Choose Nova PC Installation Mode',
    'Select whether to install Nova PC on this PC or onto a Pendrive (USB Drive).',
    'Pick your preferred mode below. In Pendrive Mode, all AI models, config, and the offline PDF guide stay on the USB drive with zero clutter on the host PC.',
    True,
    False
  );
  ModePage.Add('Normal PC Installation (Recommended — Installs on this PC with Desktop shortcuts & 24/7 boot auto-start)');
  ModePage.Add('Pendrive / Portable USB Mode (Plug & Run — Installs onto a USB pendrive with Auto-Run launcher & zero host PC clutter)');
  ModePage.SelectedValueIndex := 0;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  UsbRoot: String;
begin
  Result := True;
  if CurPageID = ModePage.ID then
  begin
    if IsPendriveMode() then
    begin
      UsbRoot := FindFirstRemovableDrive();
      if UsbRoot <> '' then
        WizardForm.DirEdit.Text := UsbRoot + 'NovaPC'
      else
        WizardForm.DirEdit.Text := 'E:\NovaPC';
    end
    else
    begin
      WizardForm.DirEdit.Text := NormalDefaultDir;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  AppDir, DriveRoot, RelApp, AutorunTxt, LaunchBat, EnableBat, DisableBat: String;
begin
  if (CurStep = ssPostInstall) and IsPendriveMode() then
  begin
    AppDir := ExpandConstant('{app}');
    SaveStringToFile(AppDir + '\portable.flag', 'PENDRIVE_USB_PORTABLE_MODE' + #13#10, False);

    DriveRoot := ExtractFileDrive(AppDir);
    if DriveRoot <> '' then
    begin
      DriveRoot := DriveRoot + '\';
      RelApp := AppDir;
      if Pos(DriveRoot, RelApp) = 1 then
        Delete(RelApp, 1, Length(DriveRoot));

      { 1. autorun.inf at USB root (sets Nova PC icon & drive label in Windows Explorer) }
      AutorunTxt :=
        '[AutoRun]' + #13#10 +
        'label=Nova PC Portable' + #13#10 +
        'icon=' + RelApp + '\assets\icon.ico' + #13#10 +
        'open=' + RelApp + '\NovaPC.exe' + #13#10 +
        'action=Launch Nova PC' + #13#10 +
        'shell\open\command=' + RelApp + '\NovaPC.exe' + #13#10;
      SaveStringToFile(DriveRoot + 'autorun.inf', AutorunTxt, False);

      { 2. 1-Click Launcher at USB root for any new PC }
      LaunchBat :=
        '@echo off' + #13#10 +
        'cd /d "%~dp0' + RelApp + '"' + #13#10 +
        'start "" "NovaPC.exe"' + #13#10;
      SaveStringToFile(DriveRoot + 'Launch_NovaPC.bat', LaunchBat, False);

      { 3. 1-Click Helper to enable automatic plug-in launch on ANY trusted Windows 10/11 PC }
      EnableBat :=
        '@echo off' + #13#10 +
        'echo Installing Nova PC USB Plug-In Auto-Launcher on this PC...' + #13#10 +
        'mkdir "%LOCALAPPDATA%\NovaPC-USBWatcher" 2>nul' + #13#10 +
        'copy /Y "%~dp0' + RelApp + '\NovaUSBWatcher.exe" "%LOCALAPPDATA%\NovaPC-USBWatcher\NovaUSBWatcher.exe" >nul' + #13#10 +
        'reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "NovaPC_USBWatcher" /t REG_SZ /d "\"%LOCALAPPDATA%\NovaPC-USBWatcher\NovaUSBWatcher.exe\"" /f >nul' + #13#10 +
        'start "" "%LOCALAPPDATA%\NovaPC-USBWatcher\NovaUSBWatcher.exe"' + #13#10 +
        'echo.' + #13#10 +
        'echo DONE! From now on, plugging this pendrive into this PC will automatically launch Nova PC!' + #13#10 +
        'pause' + #13#10;
      SaveStringToFile(DriveRoot + 'Enable_USB_AutoRun_On_This_PC.bat', EnableBat, False);

      { 4. 1-Click Helper to remove the USB Plug-In Auto-Launcher from a PC }
      DisableBat :=
        '@echo off' + #13#10 +
        'taskkill /IM NovaUSBWatcher.exe /F 2>nul' + #13#10 +
        'reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "NovaPC_USBWatcher" /f 2>nul' + #13#10 +
        'rmdir /S /Q "%LOCALAPPDATA%\NovaPC-USBWatcher" 2>nul' + #13#10 +
        'echo Nova PC USB Auto-Launcher removed from this PC.' + #13#10 +
        'pause' + #13#10;
      SaveStringToFile(DriveRoot + 'Disable_USB_AutoRun_On_This_PC.bat', DisableBat, False);
    end;
  end;
end;
