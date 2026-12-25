; Inno Setup recipe: makes PaperGlide-<version>-Windows-Setup.exe from dist\PaperGlide
; Usage: ISCC /DAppVersion=1.0.0 packaging\windows\paperglide.iss
#ifndef AppVersion
  #define AppVersion "1.4.0"
#endif

[Setup]
AppId={{6C1E5B0A-6A0C-4C38-9E41-3B7C9F1D52E7}
AppName=PaperGlide
AppVersion={#AppVersion}
AppVerName=PaperGlide {#AppVersion}
AppPublisher=moinulshdu
AppPublisherURL=https://github.com/moinulshdu/PaperGlide
AppSupportURL=https://github.com/moinulshdu/PaperGlide/issues
DefaultDirName={autopf}\PaperGlide
DefaultGroupName=PaperGlide
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename=PaperGlide-{#AppVersion}-Windows-Setup
SetupIconFile=..\..\paperglide\assets\icon.ico
UninstallDisplayIcon={app}\PaperGlide.exe
UninstallDisplayName=PaperGlide
LicenseFile=..\..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
ChangesAssociations=yes
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Put a PaperGlide icon on the desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\dist\PaperGlide\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\PaperGlide"; Filename: "{app}\PaperGlide.exe"; AppUserModelID: "moinulshdu.PaperGlide"
Name: "{autodesktop}\PaperGlide"; Filename: "{app}\PaperGlide.exe"; AppUserModelID: "moinulshdu.PaperGlide"; Tasks: desktopicon

[Registry]
; offers PaperGlide in "Open with" and in Windows Settings > Default apps; it does not take over .pdf by itself
Root: HKA; Subkey: "Software\Classes\PaperGlide.pdf"; ValueType: string; ValueData: "PDF document"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\PaperGlide.pdf\DefaultIcon"; ValueType: string; ValueData: "{app}\PaperGlide.exe,0"
Root: HKA; Subkey: "Software\Classes\PaperGlide.pdf\shell\open\command"; ValueType: string; ValueData: """{app}\PaperGlide.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "PaperGlide.pdf"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\PaperGlide.exe\shell\open\command"; ValueType: string; ValueData: """{app}\PaperGlide.exe"" ""%1"""; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\PaperGlide.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
; word libraries open with a double-click
Root: HKA; Subkey: "Software\Classes\.pgwords"; ValueType: string; ValueData: "PaperGlide.pgwords"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\PaperGlide.pgwords"; ValueType: string; ValueData: "PaperGlide word library"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\PaperGlide.pgwords\DefaultIcon"; ValueType: string; ValueData: "{app}\PaperGlide.exe,0"
Root: HKA; Subkey: "Software\Classes\PaperGlide.pgwords\shell\open\command"; ValueType: string; ValueData: """{app}\PaperGlide.exe"" ""%1"""
Root: HKA; Subkey: "Software\PaperGlide\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "PaperGlide"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\PaperGlide\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Fast, clean PDF reader"
Root: HKA; Subkey: "Software\PaperGlide\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "PaperGlide.pdf"
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "PaperGlide"; ValueData: "Software\PaperGlide\Capabilities"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\PaperGlide.exe"; Description: "Start PaperGlide"; Flags: nowait postinstall skipifsilent
Filename: "{app}\PaperGlide.exe"; Flags: nowait; Check: Relaunch

[Code]
{ an update from inside PaperGlide starts the new version again }
function Relaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;
