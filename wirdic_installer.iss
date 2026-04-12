#define MyAppName "Wordiculum"
#define MyAppVersion "0.3.6"
#define MyAppPublisher "Gubbins Inc"
#define MyAppExe "wordiculum.exe"

[Setup]
AppId={{8851b111-75f0-418c-981c-4eb1c859ce4f}} ; Replace with a unique GUID
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppCopyright="Built by Gordon Smith, no copyright ownership asserted"
AppVerName="Wordiculum v0.4.0 - Experiment with Words"
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=Output
OutputBaseFilename={#MyAppName}_Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
SetupIconFile="build\assets_for_compile\installericon2.ico"
WizardImageFile="build\assets_for_compile\installerbig.bmp"
WizardSmallImageFile="build\assets_for_compile\loading-animation.bmp"
UninstallDisplayIcon="{app}\installericon3.ico"
UninstallIconFile="build\assets_for_compile\installericon.ico"
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription="Wordiculum Installation Package"
VersionInfoCopyright="Built by Gordon Smith"


[Files]
; Package the full Windows build output so plugin DLL additions do not
; require manual updates to this script.
Source: "build\windows\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Custom assets
Source: "build\assets_for_compile\installericon2.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\assets_for_compile\installerbig.bmp"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\assets_for_compile\loading-animation.bmp"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\assets_for_compile\installericon3.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "build\assets_for_compile\installericon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; IconFilename: "{app}\installericon3.ico"
Name: "{commondesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; IconFilename: "{app}\installericon3.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; GroupDescription: "Additional icons"; Flags: unchecked

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
