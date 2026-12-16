; Inno Setup script: per-user install (no admin rights), unsigned first release. Built by tools/build_installer.py.
#define AppName "Weapon Reference Finder"
#ifndef AppVersion
  #define AppVersion "1.0.3"  ; (tools/build_installer.py passes the number from pyproject.toml)
#endif
[Setup]
AppId={{6F3C2F0E-5C0B-4C1D-9A55-WRF000000001}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=WeaponReferenceFinder-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\WeaponReferenceFinder.exe
SetupIconFile=..\src\wrf\data\app_icon.ico
; (2026-12-16, the user) the license notice (GPL-3.0) is shown before installing; also copied into the app's folder
LicenseFile=LICENSE.txt
; a running copy is closed (the wizard asks; a silent install closes it by itself) instead of the install failing with "unable to close all applications"
CloseApplications=force
RestartApplications=no
[InstallDelete]
; what 0.13.0 no longer ships, removed when upgrading an older install (the installer only adds and replaces files)
Type: files; Name: "{app}\_internal\cv2\opencv_videoio_*.dll"
Type: files; Name: "{app}\licenses\*.txt"
Type: files; Name: "{app}\_internal\PySide6\opengl32sw.dll"
Type: filesandordirs; Name: "{app}\_internal\PySide6\translations"
; (2026-11-17, the user) an update leaves nothing of the older version behind: the program's own folders are emptied before the new
; files are copied, so the installed size never grows from update to update. Only program files live there: settings, the picture
; cache and the boards are in the user's own folders, and config\sites.toml (user-editable) is not touched here
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\models"
[Files]
Source: "..\dist\WeaponReferenceFinder\*"; DestDir: "{app}"; Excludes: "\config\sites.toml"; Flags: recursesubdirs createallsubdirs ignoreversion
; (2026-11-17, the user) the site list a buyer may edit survives an update: it is replaced only when the buyer never changed it
; (it still equals the list the last install shipped, kept beside it as sites.default.toml). The order of these two lines matters:
; the check reads the OLD sites.default.toml before the next line replaces it. An install without that copy (1.0.0) keeps its list.
Source: "..\dist\WeaponReferenceFinder\config\sites.toml"; DestDir: "{app}\config"; Flags: ignoreversion; Check: SiteListUnchanged
Source: "..\dist\WeaponReferenceFinder\config\sites.toml"; DestDir: "{app}\config"; DestName: "sites.default.toml"; Flags: ignoreversion
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "licenses\GPL-3.0.txt"; DestDir: "{app}"; DestName: "COPYING.txt"; Flags: ignoreversion
[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\WeaponReferenceFinder.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\WeaponReferenceFinder.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Run]
Filename: "{app}\WeaponReferenceFinder.exe"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent
; (2026-12-16) an update installed from the app (Install in its update prompt: /SILENT /FROMAPP=1) starts the new version when it is done
Filename: "{app}\WeaponReferenceFinder.exe"; Flags: nowait postinstall skipifnotsilent runasoriginaluser; Check: FromApp
[Code]
// True when the app's own Install button started this installer
function FromApp(): Boolean;
begin
  Result := ExpandConstant('{param:FROMAPP|0}') = '1';
end;

// True = install the shipped site list: there is none yet, or the buyer's one is still the list the last install shipped
function SiteListUnchanged(): Boolean;
var
  Mine, Shipped: String;
  A, B: AnsiString;
begin
  Mine := ExpandConstant('{app}\config\sites.toml');
  Shipped := ExpandConstant('{app}\config\sites.default.toml');
  if not FileExists(Mine) then
    Result := True
  else if not FileExists(Shipped) then
    Result := False
  else
    Result := LoadStringFromFile(Mine, A) and LoadStringFromFile(Shipped, B) and (A = B);
end;
