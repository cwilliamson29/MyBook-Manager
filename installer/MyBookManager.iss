
#define MyAppName "MyBook Manager"
#define MyAppVersion "1.3.1"
#define MyAppPublisher "Chris Williamson"
#define MyAppExeName "MyBook Manager.exe"
#define MyAppInstallerName "MyBook_Manager_Setup_1.3.1"

[Setup]
AppId={{B79E4F22-8C71-4B36-9C15-2F8A6D34E921}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}

DefaultDirName={autopf}\MyBook Manager
DefaultGroupName=MyBook Manager

OutputDir=..\installer_output
OutputBaseFilename={#MyAppInstallerName}

SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

Compression=lzma2
SolidCompression=yes
WizardStyle=modern

PrivilegesRequired=admin

CloseApplications=yes
RestartApplications=no
RestartIfNeededByRun=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\MyBook Manager\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: postinstall nowait skipifsilent
