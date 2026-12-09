; Inno Setup script for MusicSync's Windows installer.
; Build the program first (PyInstaller, see packaging/README.md), then:
;   iscc /DAppVersion=1.0.0 packaging\MusicSync.iss
; The installer ends up in packaging\Output\MusicSync-Setup-<version>.exe.
;
; What it does:
;   - installs the program to C:\Program Files\MusicSync (read-only program files only);
;   - adds MusicSync to the Start menu for everyone on the PC (and optionally the desktop);
;   - can turn on "Start with Windows" for the person installing it (others can turn it on
;     from the tray icon's menu; it's a per-user choice);
;   - each Windows user's settings, library index, caches and logs stay in their own
;     %AppData%\MusicSync and %LocalAppData%\MusicSync, and the uninstaller leaves them alone.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
; The AppId identifies MusicSync to Windows across versions. Never change it.
AppId={{C7C135C0-E68B-46CB-B9E7-06CA2819D805}
AppName=MusicSync
AppVersion={#AppVersion}
AppVerName=MusicSync {#AppVersion}
AppPublisher=MusicSync
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\MusicSync
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
SetupIconFile=build\musicsync.ico
UninstallDisplayIcon={app}\MusicSync.exe
UninstallDisplayName=MusicSync
OutputDir=Output
OutputBaseFilename=MusicSync-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; MusicSync holds this mutex while running (for any signed-in user), so setup and the
; uninstaller ask for it to be closed first instead of failing on files in use.
AppMutex=MusicSyncRunning,Global\MusicSyncRunning
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[InstallDelete]
; Updating: clear out the previous version's program files, so nothing stale is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\MusicSync\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\MusicSync"; Filename: "{app}\MusicSync.exe"; Comment: "Sync your music to a device"
Name: "{autoprograms}\MusicSync (console)"; Filename: "{app}\MusicSync-console.exe"; Comment: "MusicSync with a console window, for troubleshooting"
Name: "{autodesktop}\MusicSync"; Filename: "{app}\MusicSync.exe"; Tasks: desktopicon

[Run]
; Both run as the person who started setup, not the administrator account used to install,
; so the setting and the first launch are theirs.
Filename: "{app}\MusicSync.exe"; Parameters: "--set-autostart on"; Description: "Start MusicSync when I sign in to Windows"; Flags: postinstall unchecked runasoriginaluser waituntilterminated skipifsilent
Filename: "{app}\MusicSync.exe"; Description: "Open MusicSync now"; Flags: postinstall nowait runasoriginaluser skipifsilent

[UninstallRun]
; Remove "Start with Windows" for the person uninstalling. (For other users, a leftover entry
; just points at a program that's gone, which Windows ignores.)
Filename: "{app}\MusicSync.exe"; Parameters: "--set-autostart off"; RunOnceId: "RemoveAutostart"; Flags: runhidden waituntilterminated
