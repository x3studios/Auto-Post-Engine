; Inno Setup script for Auto Post Engine
#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif

#define MyAppName "Auto Post Engine"
#define MyAppPublisher "x3studios"
#define MyAppExeName "AutoPostEngine.exe"

[Setup]
AppId={{6F0B7E7A-3C8B-4B4E-9B6F-2A6E4D5A9C11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=AutoPostEngine-{#MyAppVersion}-core
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest

CloseApplications=yes
AppPublisherURL=https://github.com/x3studios/Auto-Post-Engine
AppUpdatesURL=https://github.com/x3studios/Auto-Post-Engine/releases/latest
UninstallDisplayName=Auto Post Engine {#MyAppVersion}
UninstallFilesDir={app}
WizardResizable=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\AutoPostEngine\*"; DestDir: "{app}"; Excludes: "bin\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{src}\ffmpeg.exe"; DestDir: "{app}\bin"; Flags: external ignoreversion
Source: "{src}\ffprobe.exe"; DestDir: "{app}\bin"; Flags: external ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "AutoPostEngine"; Flags: uninsdeletevalue

[Code]
var
  LastPercent: Integer;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
    MsgBox('Auto Post Engine was removed. Your videos, history and account profiles were kept in ' +
           ExpandConstant('{app}') + '.', mbInformation, MB_OK);
end;


procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  Pct: Integer;
begin
  if MaxProgress > 0 then begin
    Pct := Round(100.0 * CurProgress / MaxProgress);
    if Pct <> LastPercent then begin
      SaveStringToFile(ExpandConstant('{src}\progress.txt'), IntToStr(Pct), False);
      LastPercent := Pct;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssDone then
    SaveStringToFile(ExpandConstant('{src}\location.txt'), ExpandConstant('{app}'), False);
end;
