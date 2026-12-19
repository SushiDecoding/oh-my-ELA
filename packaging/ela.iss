; Inno Setup script for ela (CLI + optional desktop component).
; Build with: packaging\build.ps1

#define MyAppName "ela"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "oh-my-ELA"
#define MyAppURL "https://github.com/oh-my-ELA"
#define MyAppExeName "ela-desktop.exe"

[Setup]
AppId={{7D4B5E6C-4C38-4D2A-9E5B-7D1F5A2F8C11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\ela
DefaultGroupName=ela
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=ela-setup-{#MyAppVersion}
SetupIconFile=..\ela\assets\ela.ico
UninstallDisplayIcon={app}\ela.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
ShowLanguageDialog=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "languages\ChineseSimplified.isl"

[Types]
Name: "full"; Description: "完整安装（CLI + Desktop）"
Name: "cli"; Description: "仅安装 CLI（命令行）"
Name: "custom"; Description: "自定义安装"; Flags: iscustom

[Components]
Name: "cli"; Description: "ela CLI（命令行工具，必装）"; Types: full cli; Flags: fixed
Name: "desktop"; Description: "ela desktop（桌面图形界面）"; Types: full

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加快捷方式："; Components: desktop; Flags: unchecked

[Files]
Source: "..\dist\ela.exe"; DestDir: "{app}"; Components: cli; Flags: ignoreversion
Source: "..\dist\ela-desktop\ela-desktop.exe"; DestDir: "{app}\desktop"; Components: desktop; Flags: ignoreversion
Source: "..\dist\ela-desktop\_internal\*"; DestDir: "{app}\desktop\_internal"; Components: desktop; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ela desktop"; Filename: "{app}\desktop\{#MyAppExeName}"; Components: desktop
Name: "{group}\卸载 ela"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ela desktop"; Filename: "{app}\desktop\{#MyAppExeName}"; Components: desktop; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Check: NeedsAddPath('{app}'); Components: cli

[Run]
Filename: "{app}\desktop\{#MyAppExeName}"; Description: "启动 ela desktop"; Flags: nowait postinstall skipifsilent; Components: desktop

[UninstallDelete]
Type: filesandordirs; Name: "{app}\desktop"

[Code]
function NeedsAddPath(Param: string): boolean;
var
  OrigPath: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', OrigPath) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + ExpandConstant(Param) + ';', ';' + OrigPath + ';') = 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  OrigPath, AppDir, NewPath: string;
  P: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if RegQueryStringValue(HKCU, 'Environment', 'Path', OrigPath) then
    begin
      AppDir := ExpandConstant('{app}');
      NewPath := ';' + OrigPath + ';';
      P := Pos(';' + AppDir + ';', NewPath);
      if P > 0 then
      begin
        Delete(NewPath, P, Length(AppDir) + 1);
        while Pos(';;', NewPath) > 0 do
          StringChangeEx(NewPath, ';;', ';', True);
        if (Length(NewPath) > 0) and (NewPath[1] = ';') then
          Delete(NewPath, 1, 1);
        if (Length(NewPath) > 0) and (NewPath[Length(NewPath)] = ';') then
          Delete(NewPath, Length(NewPath), 1);
        RegWriteExpandStringValue(HKCU, 'Environment', 'Path', NewPath);
      end;
    end;
  end;
end;
