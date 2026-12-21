; ============================================================================
;  CogniFinance - Inno Setup installer (per-user, unsigned)
;
;  NOT COMPILED IN THIS REPOSITORY'S CURRENT ENVIRONMENT: Inno Setup is not
;  installed on the build machine. This script is the reviewed recipe; see
;  packaging/README.md for the exact compile command and the signing steps.
;
;  Compile AFTER packaging/build_windows.ps1 has produced dist\CogniFinance\:
;      iscc /DCOGNI_VERSION=0.9.73 packaging\installer.iss
;  Output: dist\CogniFinance-<version>-win64-setup.exe
;
;  UNSIGNED BUILD NOTE
;  -------------------
;  This installer is unsigned by default. Windows SmartScreen will show
;  "Windows protected your PC" for a downloaded, unsigned setup, and some
;  enterprise policy blocks unsigned installers outright. Signing is a release
;  step, not a source change: configure a code-signing certificate and either
;  pass /Ssigntool=... to iscc or set SignTool below (see README "Signing").
;  Never commit signing secrets.
; ============================================================================

#ifndef COGNI_VERSION
  #define COGNI_VERSION "0.9.73"
#endif

#define MyAppName "CogniFinance"
#define MyAppVersion COGNI_VERSION
#define MyAppPublisher "CogniFinance"
#define MyAppExeName "CogniFinance.exe"
#define MyAppId "{{9C6E3A1B-5D2F-4B7A-8E14-3F0A2D7B6C51}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} installer (per-user, unsigned)

; Per-user install: no administrator prompt, files under %LOCALAPPDATA%.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=no

; 64-bit payload only.
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

; Output goes next to the zip produced by build_windows.ps1.
OutputDir=..\dist
OutputBaseFilename={#MyAppName}-{#MyAppVersion}-win64-setup
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
SetupLogging=yes
CloseApplications=yes
RestartApplications=no
UninstallDisplayName={#MyAppName} {#MyAppVersion}
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupIconFile=CogniFinance.ico
AppMutex=CogniFinance-Installer-{#MyAppVersion}

; Unsigned by default. To sign at compile time, uncomment and point at your
; certificate (never commit the .pfx or its password):
; SignTool=signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a $f
; SignedUninstaller=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
; The complete PyInstaller one-directory payload (CogniFinance.exe + _internal).
Source: "..\dist\{#MyAppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Licence/notice bundle (LGPLv3 obligations for Qt/PySide6).
Source: "LICENSES\*"; DestDir: "{app}\LICENSES"; Flags: ignoreversion recursesubdirs createallsubdirs

; Seed the app's live tax-template directory once. The app reads
; ~/CogniSuite/TaxTemplates on first run; shipped templates travel in the
; bundle, so the installer places them where the app expects them. A user copy
; is never overwritten (onlyifdoesntexist), and uninstall leaves it in place.
Source: "..\tax_templates\shipped\*"; DestDir: "{userappdata}\CogniSuite\TaxTemplates\shipped"; Flags: ignoreversion onlyifdoesntexist recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autoprograms}\{#MyAppName}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Only installer-created files live here; user data in {userappdata}\CogniSuite
; is deliberately preserved across uninstall.
Type: filesandordirs; Name: "{app}\LICENSES"

[Code]
{ Refuse to install over a running copy: the one-directory payload cannot be
  replaced while CogniFinance.exe holds its DLLs. }
function InitializeSetup(): Boolean;
var
  ResultCode: Integer;
begin
  Result := True;
  if CheckForMutexes('CogniFinance-AppMutex') then
  begin
    if MsgBox('CogniFinance appears to be running. Close it and click Retry, or Cancel to abort.',
              mbError, MB_RETRYCANCEL) = IDRETRY then
      Result := InitializeSetup()
    else
      Result := False;
  end;
end;
