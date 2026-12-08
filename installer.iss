#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppName=Neon Dash
AppVersion={#AppVersion}
DefaultDirName={autopf}\NeonDash
DefaultGroupName=Neon Dash
OutputDir=installer
OutputBaseFilename=NeonDash-Setup
Compression=lzma
SolidCompression=yes
PrivilegesRequired=lowest
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\NeonDash.exe

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "dist\NeonDash.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Neon Dash"; Filename: "{app}\NeonDash.exe"
Name: "{autodesktop}\Neon Dash"; Filename: "{app}\NeonDash.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NeonDash.exe"; Description: "Launch Neon Dash"; Flags: nowait postinstall skipifsilent
