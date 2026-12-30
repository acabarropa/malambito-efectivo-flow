; Instalador de Windows (Inno Setup 6). Se instala solo para tu usuario, sin administrador.
#ifndef Version
  #define Version "1.0.0"
#endif

[Setup]
AppId={{6E0B4A52-6C0D-4C7E-9B53-0A7C5B1E7F21}
AppName=malambitoefectivoflow
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\malambitoefectivoflow
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex=malambitoefectivoflow-unico
SetupIconFile=..\assets\malambito.ico
UninstallDisplayIcon={app}\malambito.exe
OutputDir=..\dist
OutputBaseFilename=malambitoefectivoflow-{#Version}-windows
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\dist\malambito\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\malambitoefectivoflow"; Filename: "{app}\malambito.exe"
Name: "{autodesktop}\malambitoefectivoflow"; Filename: "{app}\malambito.exe"

[UninstallDelete]
Type: files; Name: "{userstartup}\malambitoefectivoflow.lnk"

[Run]
Filename: "{app}\malambito.exe"; Description: "Abrir malambitoefectivoflow"; Flags: nowait postinstall skipifsilent
