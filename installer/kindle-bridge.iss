; Kindle Bridge 桌面版安装器（Inno Setup 6）
; 用法：
;   1. 先跑 build-desktop.bat 生成 dist\kindle-bridge.exe
;   2. 右键本文件 → Compile（或 iscc installer\kindle-bridge.iss）
; 产物：installer\output\kindle-bridge-<版本>-setup.exe
;
; 说明：
;   · 默认按用户安装到 %LOCALAPPDATA%，不需要管理员权限（便携、可卸载干净）
;   · 允许改到 Program Files（届时会请求提权）
;   · 不写注册表启动项，不装服务，卸载时保留用户书库数据

#define MyAppName "Kindle Bridge"
#define MyAppExeName "kindle-bridge.exe"

; 版本号直接读仓库根目录的 VERSION，避免两处维护不一致
#define VerPath AddBackslash(SourcePath) + "..\VERSION"
#if FileExists(VerPath)
  #define VerFileHandle FileOpen(VerPath)
  #define MyAppVersion Trim(FileRead(VerFileHandle))
  #expr FileClose(VerFileHandle)
#else
  #define MyAppVersion "0.0.0"
#endif

[Setup]
AppId={{7C4B2E9A-1D3F-4A55-9F62-2B8D1C6A7E10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Kindle Bridge
DefaultDirName={autopf}\Kindle Bridge
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=output
OutputBaseFilename=kindle-bridge-{#MyAppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
LicenseFile=..\LICENSE
; 代码签名：配置好证书后取消注释，或改用 installer\sign.ps1 在编译后签名
;SignTool=signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $f

[Languages]
; 默认英文向导；装了中文语言包的机器可以再加一行：
;   Name: "chinese"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"
Name: "quicklaunchicon"; Description: "创建开始菜单快捷方式"; GroupDescription: "附加任务:"; Flags: unchecked

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\kindle\data\cc-cedict.txt.gz"; DestDir: "{app}\kindle\data"; \
  Flags: ignoreversion skipifsourcedoesntexist
Source: "..\kindle\data\quickdict.json"; DestDir: "{app}\kindle\data"; \
  Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userappdata}\Microsoft\Windows\Start Menu\Programs\{#MyAppName}"; \
  Filename: "{app}\{#MyAppExeName}"; Tasks: quicklaunchicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; \
  Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 只清安装目录里的运行时产物，书库在用户数据目录，卸载不动
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\VERSION"
