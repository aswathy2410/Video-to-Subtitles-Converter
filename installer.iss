; Inno Setup script for TextIT! - compiled automatically by build.bat
#define MyAppName "TextIT!"
#define MyAppFile "TextIT"
#define MyAppVersion "1.0.0"
#define MyAppExe "TextIT.exe"

[Setup]
AppId={{8F3C2A1E-5B7D-4E9A-9C21-6D4F0B7A3E52}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
DefaultDirName={autopf}\{#MyAppFile}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Always install into the TextIT folder (also when replacing the older SRTify version)
UsePreviousAppDir=no
UsePreviousGroup=no
; Per-user install: no admin rights needed
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=TextIT-Setup
SetupIconFile=textit.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "sendto"; Description: "Add to the right-click 'Send to' menu (send videos straight to TextIT!)"; GroupDescription: "Shortcuts:"

[InstallDelete]
; Remove the older SRTify version (same app, previous name) if it is installed
Type: filesandordirs; Name: "{autopf}\SRTify"
Type: files; Name: "{autodesktop}\SRTify.lnk"
Type: files; Name: "{autoprograms}\SRTify.lnk"
Type: files; Name: "{usersendto}\SRTify.lnk"

[Files]
Source: "dist\TextIT\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon
Name: "{usersendto}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: sendto

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Open TextIT now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Models downloaded later from inside the app
Type: filesandordirs; Name: "{localappdata}\TextIT"
Type: filesandordirs; Name: "{localappdata}\SRTify"
