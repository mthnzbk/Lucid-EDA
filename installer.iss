; Inno Setup script for Devre Atolyesi (Nuitka --standalone build)

#define MyAppName "Devre Atölyesi"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Devre Atölyesi"
#define MyAppExeName "DevreAtolyesi.exe"
#define MyBuildDir "dist\main.dist"

[Setup]
AppId={{8F4B9A2E-7C31-4E5B-9D1A-2B6E4C8A1F01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\DevreAtolyesi
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=dist\installer
OutputBaseFilename=DevreAtolyesi-Setup-{#MyAppVersion}
SetupIconFile=devre_atolyesi\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "associate_devre"; Description: ".devre proje dosyalarını Devre Atölyesi ile ilişkilendir"; GroupDescription: "Dosya İlişkilendirme"

[Files]
Source: "{#MyBuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; .devre file extension and project.ico association
Root: HKA; Subkey: "Software\Classes\.devre"; ValueType: string; ValueName: ""; ValueData: "Devre.Project"; Flags: uninsdeletevalue; Tasks: associate_devre
Root: HKA; Subkey: "Software\Classes\.devre"; ValueType: string; ValueName: "Content Type"; ValueData: "application/x-devre-project"; Flags: uninsdeletevalue; Tasks: associate_devre
Root: HKA; Subkey: "Software\Classes\.devre\OpenWithProgids"; ValueType: string; ValueName: "Devre.Project"; ValueData: ""; Flags: uninsdeletevalue; Tasks: associate_devre
Root: HKA; Subkey: "Software\Classes\Devre.Project"; ValueType: string; ValueName: ""; ValueData: "Devre Projesi"; Flags: uninsdeletekey; Tasks: associate_devre
Root: HKA; Subkey: "Software\Classes\Devre.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\devre_atolyesi\assets\project.ico,0"; Tasks: associate_devre
Root: HKA; Subkey: "Software\Classes\Devre.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: associate_devre
Root: HKA; Subkey: "Software\Classes\MIME\Database\Content Type\application/x-devre-project"; ValueType: string; ValueName: "Extension"; ValueData: ".devre"; Flags: uninsdeletekey; Tasks: associate_devre

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
