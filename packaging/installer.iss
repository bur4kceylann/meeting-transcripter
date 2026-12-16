; Inno Setup: Transkript Windows kurulumu (yönetici izni gerektirmez, kullanıcıya kurulur)
; Kullanım: packaging/build_windows.ps1

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B0F3C5E-4A51-4E5B-9A57-0E4C3F7A8B21}
AppName=Transkript
AppVersion={#AppVersion}
AppPublisher=Burak Ceylan
DefaultDirName={localappdata}\Programs\Transkript
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Transkript-Windows-Kurulum
SetupIconFile=..\build\Transkript.ico
UninstallDisplayIcon={app}\Transkript.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstüne kısayol koy"; GroupDescription: "Kısayollar:"

[Files]
Source: "..\dist\Transkript\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Transkript"; Filename: "{app}\Transkript.exe"
Name: "{userdesktop}\Transkript"; Filename: "{app}\Transkript.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Transkript.exe"; Description: "Transkript'i aç"; Flags: nowait postinstall skipifsilent
