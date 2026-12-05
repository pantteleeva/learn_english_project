#define MyAppName "Английская орфография"
#define MyAppVersion "1.0.0"
#define MyAppExe "EnglishSpelling.exe"

[Setup]
AppId={{B5C1D9A2-3F4E-4C6A-9E21-7A1F0C2D8E55}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\EnglishSpelling
DefaultGroupName={#MyAppName}
OutputDir=installer_output
OutputBaseFilename=EnglishSetup-{#MyAppVersion}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\{#MyAppExe}
CloseApplications=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "dist\EnglishSpelling\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "db_config.example.ini"; DestDir: "{userappdata}\EnglishSpelling"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "mail_config.example.ini"; DestDir: "{userappdata}\EnglishSpelling"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent
