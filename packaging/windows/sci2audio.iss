; The Windows installer of sci2audio (#215, D-797), built by scripts/build_installer.py:
;   ISCC /DAppVersion=1.4.0 /DSourceDir=<PyInstaller folder> /DRepoDir=<checkout>
;        /DOutputDir=<folder> /DOutputName=<file name without .exe> sci2audio.iss
; For one person, no administrator rights: the program always goes to
; %LOCALAPPDATA%\Programs\sci2audio (no folder page: a folder chosen by hand could be
; Documents\sci2audio, where the audiobooks live). Uninstalling removes the files it
; installed and then the empty folder; the audiobooks, the voice files, the settings and
; the library stay where they are.
; "Open with sci2audio" for PDF, EPUB, Markdown and text files (#640): registered for this
; person only (HKCU), as one more choice and never as the default (no file type's own
; default value is touched); the uninstaller removes those entries again.

#ifndef AppVersion
  #error AppVersion is not set
#endif

[Setup]
; never change: Windows finds an earlier installation of sci2audio by it
AppId={{6A0B7D62-5B7C-4C55-9E1B-2E3A54C1D0F7}
AppName=sci2audio
AppVersion={#AppVersion}
AppVerName=sci2audio {#AppVersion}
AppPublisher=sci2audio contributors
AppPublisherURL=https://github.com/dubidu22/sci2audio
AppSupportURL=https://github.com/dubidu22/sci2audio/issues
DefaultDirName={autopf}\sci2audio
DisableDirPage=yes
DefaultGroupName=sci2audio
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile={#RepoDir}\LICENSE
SetupIconFile={#RepoDir}\packaging\icons\sci2audio.ico
UninstallDisplayIcon={app}\sci2audio-app.exe
UninstallDisplayName=sci2audio
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
Compression=lzma2/normal
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
CloseApplications=yes
; Explorer reads the "Open with" entries again after installing and uninstalling
ChangesAssociations=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\sci2audio"; Filename: "{app}\sci2audio-app.exe"
Name: "{autodesktop}\sci2audio"; Filename: "{app}\sci2audio-app.exe"; Tasks: desktopicon

[Registry]
; the app as Explorer's "Open with" lists it: its name, its icon, the four file types it opens
; and how it is started with one (the file after "--", so no name is read as an option)
Root: HKCU; Subkey: "Software\Classes\Applications\sci2audio-app.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "sci2audio"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Applications\sci2audio-app.exe\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\sci2audio-app.exe"",0"
Root: HKCU; Subkey: "Software\Classes\Applications\sci2audio-app.exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\sci2audio-app.exe"" -- ""%1"""
Root: HKCU; Subkey: "Software\Classes\Applications\sci2audio-app.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\Applications\sci2audio-app.exe\SupportedTypes"; ValueType: string; ValueName: ".epub"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\Applications\sci2audio-app.exe\SupportedTypes"; ValueType: string; ValueName: ".md"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\Applications\sci2audio-app.exe\SupportedTypes"; ValueType: string; ValueName: ".txt"; ValueData: ""
; a type of its own that each file type names among the programs that may open it
Root: HKCU; Subkey: "Software\Classes\sci2audio.document"; ValueType: string; ValueName: ""; ValueData: "sci2audio"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\sci2audio.document\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\sci2audio-app.exe"",0"
Root: HKCU; Subkey: "Software\Classes\sci2audio.document\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\sci2audio-app.exe"" -- ""%1"""
Root: HKCU; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "sci2audio.document"; ValueData: ""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.epub\OpenWithProgids"; ValueType: string; ValueName: "sci2audio.document"; ValueData: ""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: string; ValueName: "sci2audio.document"; ValueData: ""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.txt\OpenWithProgids"; ValueType: string; ValueName: "sci2audio.document"; ValueData: ""; Flags: uninsdeletevalue

[Run]
Filename: "{app}\sci2audio-app.exe"; Description: "{cm:LaunchProgram,sci2audio}"; Flags: nowait postinstall skipifsilent
