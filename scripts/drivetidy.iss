; Inno Setup script for DriveTidy 2.0.0 (Windows x64, per-user installer)
#define MyAppName "DriveTidy"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "AiBilouz"
#define MyAppURL "https://github.com/AiBilouz/drivetidy"
#define MyAppExeName "DriveTidy.exe"

[Setup]
AppId={{8C9B7C44-7F3E-4C1D-9B61-5C81D2B4E9A2}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\release
OutputBaseFilename=DriveTidy-{#MyAppVersion}-Setup-x64
SetupIconFile=..\DriveTidy\app\icon.ico
UninstallDisplayIcon={app}\app\icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\DriveTidy\DriveTidy.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\DriveTidy\README.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\DriveTidy\app\*"; DestDir: "{app}\app"; Excludes: "__pycache__,*.pyc,*.pyo"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\DriveTidy\runtime\*"; DestDir: "{app}\runtime"; Excludes: "__pycache__,*.pyc,*.pyo"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app\icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app\icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
