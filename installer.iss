; Inno Setup script for Lucid EDA (64-bit Nuitka --standalone build)

#define MyAppName "Lucid EDA"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Lucid EDA"
#define MyAppExeName "Lucid EDA.exe"
#define MyBuildDir "dist\main.dist"

[Setup]
AppId={{8F4B9A2E-7C31-4E5B-9D1A-2B6E4C8A1F01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=dist\installer
OutputBaseFilename=Lucid-EDA-Setup-{#MyAppVersion}
SetupIconFile=lucid_eda\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "associate_lcde"; Description: ".lcde proje dosyalarını Lucid EDA ile ilişkilendir"; GroupDescription: "Dosya İlişkilendirme"

[Files]
Source: "{#MyBuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; .lcde file extension and project.ico association
Root: HKA; Subkey: "Software\Classes\.lcde"; ValueType: string; ValueName: ""; ValueData: "LucidEDA.Project"; Flags: uninsdeletevalue; Tasks: associate_lcde
Root: HKA; Subkey: "Software\Classes\.lcde"; ValueType: string; ValueName: "Content Type"; ValueData: "application/x-lucideda-project"; Flags: uninsdeletevalue; Tasks: associate_lcde
Root: HKA; Subkey: "Software\Classes\.lcde\OpenWithProgids"; ValueType: string; ValueName: "LucidEDA.Project"; ValueData: ""; Flags: uninsdeletevalue; Tasks: associate_lcde
Root: HKA; Subkey: "Software\Classes\LucidEDA.Project"; ValueType: string; ValueName: ""; ValueData: "Lucid EDA Projesi"; Flags: uninsdeletekey; Tasks: associate_lcde
Root: HKA; Subkey: "Software\Classes\LucidEDA.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\lucid_eda\assets\project.ico,0"; Tasks: associate_lcde
Root: HKA; Subkey: "Software\Classes\LucidEDA.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: associate_lcde
Root: HKA; Subkey: "Software\Classes\MIME\Database\Content Type\application/x-lucideda-project"; ValueType: string; ValueName: "Extension"; ValueData: ".lcde"; Flags: uninsdeletekey; Tasks: associate_lcde

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
