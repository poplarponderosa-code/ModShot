; Inno Setup script — builds ModShot-Setup-<version>.exe from dist\ModShot
#define AppName "ModShot"
#define AppVersion "2.0.0-phase3"
#define AppPublisher "ModShot"
#define AppURL "https://github.com/poplarponderosa-code/ModShot"

[Setup]
AppId={{6C1F0D3A-8E2B-4B6F-9C1A-4D2E7A9B5F10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=ModShot-Setup-{#AppVersion}
SetupIconFile=..\modshot\resources\modshot.ico
UninstallDisplayIcon={app}\ModShot.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\ModShot\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\ModShot.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\ModShot.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ModShot.exe"; Description: "Open ModShot"; Flags: nowait postinstall skipifsilent
