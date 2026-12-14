#ifndef BuildRoot
  #error BuildRoot is required
#endif
#ifndef Version
  #error Version is required
#endif
[Setup]
AppId={{9D257B7D-287C-4E08-B197-B1190A6296D3}
AppName=Strider
AppVersion={#Version}
AppPublisher=Polski Bramy
DefaultDirName={localappdata}\Strider
DefaultGroupName=Strider
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#BuildRoot}\output
OutputBaseFilename=Strider-Setup
SetupIconFile={#BuildRoot}\native\strider.ico
UninstallDisplayIcon={app}\Strider.exe
UninstallFilesDir={app}\launcher\uninstall
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
AppMutex=StriderLauncherV033
SetupMutex=StriderSetupV033
CloseApplications=no
RestartApplications=no
UsePreviousAppDir=yes
DisableDirPage=no
[Languages]
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"
[Tasks]
Name: "desktopicon"; Description: "Створити ярлик Strider на робочому столі"; Flags: checkedonce
Name: "autostart"; Description: "Запускати лаунчер разом із Windows"; Flags: unchecked
[Dirs]
Name: "{app}\app\versions"; Flags: uninsneveruninstall
Name: "{app}\launcher"; Flags: uninsneveruninstall
Name: "{app}\data\database"; Flags: uninsneveruninstall
Name: "{app}\data\imports"; Flags: uninsneveruninstall
Name: "{app}\data\exports"; Flags: uninsneveruninstall
Name: "{app}\data\documents"; Flags: uninsneveruninstall
Name: "{app}\data\cache"; Flags: uninsneveruninstall
Name: "{app}\config"; Flags: uninsneveruninstall
Name: "{app}\backups"; Flags: uninsneveruninstall
Name: "{app}\logs"; Flags: uninsneveruninstall
Name: "{app}\updates"; Flags: uninsneveruninstall
Name: "{app}\state"; Flags: uninsneveruninstall
[Files]
Source: "{#BuildRoot}\native\Strider.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#BuildRoot}\native\Strider.exe"; DestName: "strider-probe.exe"; Flags: dontcopy
Source: "{#BuildRoot}\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#BuildRoot}\seed\*"; DestDir: "{tmp}\strider-seed"; Flags: recursesubdirs createallsubdirs deleteafterinstall
[Icons]
Name: "{userdesktop}\Strider"; Filename: "{app}\Strider.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{userprograms}\Strider"; Filename: "{app}\Strider.exe"; WorkingDir: "{app}"
Name: "{userstartup}\Strider"; Filename: "{app}\Strider.exe"; Parameters: "--minimized"; WorkingDir: "{app}"; Tasks: autostart
[Run]
Filename: "{app}\Strider.exe"; Description: "Відкрити Strider"; Flags: postinstall nowait skipifsilent
[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var ExitCode: Integer;
begin
  Result := '';
  ExtractTemporaryFile('strider-probe.exe');
  if (not Exec(ExpandConstant('{tmp}\strider-probe.exe'), '--probe "' + ExpandConstant('{app}') + '"', '', SW_HIDE, ewWaitUntilTerminated, ExitCode)) or (ExitCode <> 0) then
    Result := 'Закрийте Strider через Налаштування → Завершити роботу, перш ніж продовжувати встановлення.';
end;
procedure CurStepChanged(CurStep: TSetupStep);
var ExitCode: Integer; Params: String;
begin
  if CurStep = ssPostInstall then begin
    Params := '-s -B "' + ExpandConstant('{tmp}\strider-seed\install.py') + '" --root "' + ExpandConstant('{app}') + '" --no-launch --no-autostart --no-shortcuts --bundled';
    if (not Exec(ExpandConstant('{app}\runtime\python.exe'), Params, ExpandConstant('{tmp}\strider-seed'), SW_HIDE, ewWaitUntilTerminated, ExitCode)) or (ExitCode <> 0) then
      RaiseException('Не вдалося підготувати Strider. Перевірте, що попередня версія закрита. Робочі дані не видалено.');
  end;
end;
