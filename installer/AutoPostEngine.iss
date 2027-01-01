; Inno Setup script for Auto Post Engine
#ifndef MyAppVersion
  #define MyAppVersion "0.6.2"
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
Source: "..\dist\AutoPostEngine\hashtags.txt"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "..\dist\AutoPostEngine\*"; DestDir: "{app}"; Excludes: "bin\*,hashtags.txt"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{src}\Desktop\*"; DestDir: "{app}"; Flags: external ignoreversion recursesubdirs createallsubdirs
Source: "{src}\ffmpeg.exe"; DestDir: "{app}\bin"; Flags: external ignoreversion
Source: "{src}\ffprobe.exe"; DestDir: "{app}\bin"; Flags: external ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "x3studios.AutoPostEngine.Desktop"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; AppUserModelID: "x3studios.AutoPostEngine.Desktop"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Registry]
Root: HKCU; Subkey: "Software\Classes\SystemFileAssociations\video\shell\AutoPostEngine"; ValueType: none; Flags: uninsdeletekey dontcreatekey
Root: HKCU; Subkey: "Software\x3studios\AutoPostEngine"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "AutoPostEngine"; Flags: uninsdeletevalue

[UninstallDelete]
Type: files; Name: "{app}\{#MyAppExeName}"
Type: files; Name: "{app}\Engine.exe"
Type: dirifempty; Name: "{app}\.studio"
Type: dirifempty; Name: "{app}"

[Code]
var
  LastPercent: Integer;

function InitializeUninstall(): Boolean;
var
  Remaining: Integer;
begin
  Result := False;
  Remaining := 30;
  if ExpandConstant('{param:WAITFORAPP|0}') = '1' then
    Remaining := 600;
  while CheckForMutexes('Local\x3studios.AutoPostEngine,Local\x3studios.AutoPostEngine.Worker') do begin
    if Remaining = 0 then begin
      SuppressibleMsgBox('Exit Auto Post Engine from the system tray and try uninstalling again.', mbError, MB_OK, IDOK);
      Exit;
    end;
    Sleep(100);
    Remaining := Remaining - 1;
  end;
  Result := True;
end;

procedure VerifyRemoved(const FileName: String);
var
  Attempt: Integer;
begin
  for Attempt := 1 to 30 do begin
    if not FileExists(FileName) then Exit;
    if DeleteFile(FileName) then Exit;
    Sleep(100);
  end;
  if FileExists(FileName) then
    RaiseException('Windows could not remove ' + FileName + '. Close the app and retry.');
end;

function RemoveGroup(Name, Description: String): Boolean;
begin
  Result := ExpandConstant('{param:REMOVE'+Name+'|0}') = '1';
  if not UninstallSilent then
    Result := MsgBox('Also permanently delete ' + Description + '?' + #13#10 +
      'Choose No to keep these files.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then begin
    VerifyRemoved(ExpandConstant('{app}\{#MyAppExeName}'));
    VerifyRemoved(ExpandConstant('{app}\Engine.exe'));
    VerifyRemoved(ExpandConstant('{app}\Media.exe'));
    if RemoveGroup('SETTINGS','preferences, history and schedules') then begin
      DeleteFile(ExpandConstant('{app}\config.json'));
      DeleteFile(ExpandConstant('{app}\config.json.backup'));
      DeleteFile(ExpandConstant('{app}\config.before-060.json'));
      DeleteFile(ExpandConstant('{app}\calendar.db'));
      DeleteFile(ExpandConstant('{app}\history.db'));
      DeleteFile(ExpandConstant('{app}\recovery.json'));
      DeleteFile(ExpandConstant('{app}\appearance.txt'));
      DeleteFile(ExpandConstant('{app}\accent.txt'));
      DeleteFile(ExpandConstant('{app}\last-version.txt'));
      DeleteFile(ExpandConstant('{app}\.studio\workspace.json'));
      DeleteFile(ExpandConstant('{app}\.studio\state.json'));
      DeleteFile(ExpandConstant('{app}\.studio\metadata-draft.json'));
    end;
    if RemoveGroup('ACCOUNTS','browser accounts and sign-in profiles') then
      DelTree(ExpandConstant('{app}\browser_profiles'),True,True,True);
    if RemoveGroup('CACHE','temporary downloads and thumbnail cache') then begin
      DelTree(ExpandConstant('{app}\downloads\temp'),True,True,True);
      DelTree(ExpandConstant('{app}\.studio\*.jpg'),False,True,False);
    end;
    if RemoveGroup('VIDEOS','downloaded and processed videos in the app directory') then begin
      DelTree(ExpandConstant('{app}\downloads'),True,True,True);
      DelTree(ExpandConstant('{app}\processed'),True,True,True);
    end;
  end;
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
  if CurStep = ssPostInstall then begin
    if ExpandConstant('{param:ADVANCED|}') <> '' then
      RegWriteStringValue(HKCU,'Software\x3studios\AutoPostEngine','Advanced',ExpandConstant('{param:ADVANCED|0}'));
    if ExpandConstant('{param:ADVANCED|}') <> '' then
      SaveStringToFile(ExpandConstant('{app}\first-mode.txt'),ExpandConstant('{param:ADVANCED|0}'),False);
    if ExpandConstant('{param:SHORTCUT|}') = '0' then
      DeleteFile(ExpandConstant('{autodesktop}\{#MyAppName}.lnk'));
    if ExpandConstant('{param:STARTUP|}') = '1' then
      RegWriteStringValue(HKCU,'Software\Microsoft\Windows\CurrentVersion\Run','AutoPostEngine','"'+ExpandConstant('{app}\AutoPostEngine.exe')+'" --tray');
    if ExpandConstant('{param:STARTUP|}') = '0' then
      RegDeleteValue(HKCU,'Software\Microsoft\Windows\CurrentVersion\Run','AutoPostEngine');
  end;
  if CurStep = ssDone then
    SaveStringToFile(ExpandConstant('{src}\location.txt'), ExpandConstant('{app}'), False);
end;
