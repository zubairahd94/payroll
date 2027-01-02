; Payroll Pro — Inno Setup 6 Installer Script (Windows 10 / Windows 11)
; Build on Windows after PyInstaller:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\PayrollPro.iss
;
; DATA SAFETY GUARANTEE:
; - Application binaries install into {autopf}\PayrollPro (or user-selected directory).
; - Database (payroll_pro.db), backups/, archive/, and config.json live inside
;   %LOCALAPPDATA%\PayrollPro — completely OUTSIDE the installation directory.
; - Uninstalling or upgrading NEVER deletes %LOCALAPPDATA%\PayrollPro!

#define MyAppName "Payroll Pro"
#define MyAppVersion "7.0.0"
#define MyAppPublisher "Reliance Poly Pack"
#define MyAppExeName "PayrollPro.exe"

[Setup]
AppId={{8F5E3B9A-6C42-4D8E-9A11-7E2C5F0B4A91}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\PayrollPro
DisableProgramGroupPage=no
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=output
OutputBaseFilename=PayrollPro_Setup_v{#MyAppVersion}
SetupIconFile=..\assets\payroll_pro.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "..\dist\PayrollPro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\User Manual"; Filename: "{app}\docs\USER_MANUAL.md"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
// Reminder shown during uninstall confirming payroll database is preserved
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usDone then
  begin
    MsgBox(
      'Payroll Pro program files have been removed.' + #13#10#13#10 +
      'Your payroll database, backups, and archived payslips remain safely preserved in:' + #13#10 +
      ExpandConstant('{localappdata}\PayrollPro'),
      mbInformation, MB_OK
    );
  end;
end;
