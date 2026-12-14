[Setup]
AppId={{8E9A3F21-7C45-4F92-9A61-2D8F11A509E2}
AppName=AlphaVN Terminal
AppVersion=29.0.0
AppPublisher=AlphaVN
DefaultDirName={autopf}\AlphaVN
DefaultGroupName=AlphaVN Terminal
OutputDir=..\release
OutputBaseFilename=AlphaVN-Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "..\release\dist\AlphaVN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AlphaVN Terminal"; Filename: "{app}\AlphaVN.exe"
Name: "{autodesktop}\AlphaVN Terminal"; Filename: "{app}\AlphaVN.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AlphaVN.exe"; Description: "Launch AlphaVN Terminal"; Flags: nowait postinstall skipifsilent
