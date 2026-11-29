; 로컬 강의노트 설치 프로그램 (Inno Setup 6) — 빌드: packaging\build.bat
#define AppName "로컬 강의노트"
#define AppVersion "0.5.0"
#define AppExe "LocalLectureNote.exe"
#ifndef DistDir
  #define DistDir GetEnv("USERPROFILE") + "\.lecturenote\build\dist\LocalLectureNote"
#endif

[Setup]
AppId={{6B0E9C3A-3F7C-4B6E-9D2C-7A1E5F4C8B21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=로컬 강의노트
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\LocalLectureNote
DisableProgramGroupPage=yes
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=LocalLectureNote-Setup-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로가기 만들기"; GroupDescription: "바로가기:"
Name: "autostart"; Description: "윈도우를 켤 때 자동으로 실행 (트레이에서 조용히)"; GroupDescription: "실행:"; Flags: unchecked

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 크롬 확장은 짧고 고정된 경로에 둬요 (크롬에서 "압축해제된 확장 프로그램 로드"로 이 폴더를 선택)
Source: "..\extension\*"; DestDir: "{localappdata}\LocalLectureNote\extension"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autoprograms}\{#AppName} 처음 설정"; Filename: "http://127.0.0.1:8765/#setup"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "LocalLectureNote"; ValueData: """{app}\{#AppExe}"" --background"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "로컬 강의노트 실행 (처음 설정이 열려요)"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#AppExe}"; Flags: runhidden; RunOnceId: "KillApp"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM llama-server.exe"; Flags: runhidden; RunOnceId: "KillLLM"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\LocalLectureNote\extension"
Type: filesandordirs; Name: "{localappdata}\LocalLectureNote\engine"

[Code]
procedure KillRunning();
var R: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, R);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM llama-server.exe', '', SW_HIDE, ewWaitUntilTerminated, R);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  KillRunning();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    if MsgBox('강의 기록과 내려받은 AI 모델(수 GB)도 지울까요?' + #13#10 + '(' + ExpandConstant('{localappdata}\LocalLectureNote') + ')',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{localappdata}\LocalLectureNote'), True, True, True);
end;
