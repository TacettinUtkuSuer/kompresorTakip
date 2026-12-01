; =============================================================================
;  Kompresör Harita İzleme — Windows kurulum betiği (Inno Setup 6)
;  Derleme:  ISCC.exe /DAppVersion=7.0.0 packaging\kur.iss      ->  Output\kur.exe
;  Ön koşul: dist\KompresorIzleme\ (PyInstaller çıktısı) ve packaging\bin\nssm.exe
;  Hepsini tek komutla yapmak için:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
;
;  Karşılanan isterler (docs/ISTERLER.md):
;    K-1 tek kur.exe · K-2 yönetici · K-3 Program Files, klasör sayfası yok · K-4 port sayfası
;    K-5 önceki port hatırlanır · K-6 /SILENT /PORT=9000 · K-7 Türkçe · K-8 kısayollar
;    K-9 "Paneli tarayıcıda aç" · S-1..S-7 NSSM servisi · V-1 ProgramData
;
;  Aşağıdaki #define değerleri app_info.py ile AYNI olmalı (tests/test_app_info.py denetler).
;  Bu dosya UTF-8 BOM'lu kaydedilmelidir (Türkçe karakterler için).
; =============================================================================

#define AppName        "KompresorIzleme"
#define AppDisplayName "Kompresör Harita İzleme"
#define ServiceName    "KompresorIzleme"
#define ExeName        "KompresorIzleme.exe"
#define DefaultPort    "8990"
#define EnvPort        "KOMPRESOR_IZLEME_PORT"
#define FirewallRule   "KompresorIzleme"
#ifndef AppVersion
  #define AppVersion   "7.0.0"
#endif
#ifndef DistDir
  #define DistDir      "..\dist\KompresorIzleme"
#endif
#ifndef NssmExe
  #define NssmExe      "bin\nssm.exe"
#endif

[Setup]
; AppId sabit kalmalı: güncellemeler ve "önceki port" bu kimlikle bulunur.
AppId={{8F3C2A51-6B7D-4E2C-9A1F-3D5E7B9C0A12}
AppName={#AppDisplayName}
AppVersion={#AppVersion}
AppVerName={#AppDisplayName} {#AppVersion}
AppPublisher={#AppDisplayName}
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\Output
OutputBaseFilename=kur
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppDisplayName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Servisi kendimiz durdurup başlatıyoruz; Inno'nun "uygulamaları kapat" mekanizması gerekmez.
CloseApplications=no
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Dirs]
; Veri klasörü kaldırmada SİLİNMEZ (ayarlar, haritalar, kayıtlar korunur).
Name: "{commonappdata}\{#AppName}"; Flags: uninsneveruninstall
Name: "{commonappdata}\{#AppName}\logs"; Flags: uninsneveruninstall
Name: "{commonprograms}\{#AppDisplayName}"

[InstallDelete]
; Güncellemede eski sürümün kalıntı modülleri kalmasın (PyInstaller _internal klasörü)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#NssmExe}"; DestDir: "{app}"; Flags: ignoreversion

[INI]
; Masaüstü ve Başlat menüsü kısayolu: seçilen porta giden internet kısayolu (K-8)
Filename: "{commondesktop}\{#AppDisplayName}.url"; Section: "InternetShortcut"; Key: "URL"; String: "http://localhost:{code:GetPort}/"
Filename: "{commondesktop}\{#AppDisplayName}.url"; Section: "InternetShortcut"; Key: "IconFile"; String: "{app}\{#ExeName}"
Filename: "{commondesktop}\{#AppDisplayName}.url"; Section: "InternetShortcut"; Key: "IconIndex"; String: "0"
Filename: "{commonprograms}\{#AppDisplayName}\{#AppDisplayName}.url"; Section: "InternetShortcut"; Key: "URL"; String: "http://localhost:{code:GetPort}/"
Filename: "{commonprograms}\{#AppDisplayName}\{#AppDisplayName}.url"; Section: "InternetShortcut"; Key: "IconFile"; String: "{app}\{#ExeName}"
Filename: "{commonprograms}\{#AppDisplayName}\{#AppDisplayName}.url"; Section: "InternetShortcut"; Key: "IconIndex"; String: "0"

[Icons]
Name: "{commonprograms}\{#AppDisplayName}\Kaldır"; Filename: "{uninstallexe}"

[Run]
; K-9: sessiz kurulumda açılmaz (skipifsilent). Tarayıcı yönetici olarak değil, kullanıcı olarak açılır.
Filename: "http://localhost:{code:GetPort}/"; Description: "Paneli tarayıcıda aç"; Flags: postinstall shellexec nowait skipifsilent runasoriginaluser

[UninstallRun]
Filename: "{app}\nssm.exe"; Parameters: "stop {#ServiceName}"; Flags: runhidden waituntilterminated; RunOnceId: "StopService"
Filename: "{app}\nssm.exe"; Parameters: "remove {#ServiceName} confirm"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveService"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""{#FirewallRule}"""; Flags: runhidden waituntilterminated; RunOnceId: "DeleteFirewallRule"

[UninstallDelete]
Type: files; Name: "{commondesktop}\{#AppDisplayName}.url"
Type: files; Name: "{commonprograms}\{#AppDisplayName}\{#AppDisplayName}.url"
Type: dirifempty; Name: "{commonprograms}\{#AppDisplayName}"

[Code]
var
  PortPage: TInputQueryWizardPage;
  ServiceWasStopped: Boolean;   { PrepareToInstall servisi durdurdu mu? }
  InstallFinished: Boolean;     { ssPostInstall tamamlandı mı? }

{ ---------------------------------------------------------------- yardımcılar }

function IsValidPort(S: String): Boolean;
var
  I, N: Integer;
begin
  Result := False;
  S := Trim(S);
  if (Length(S) = 0) or (Length(S) > 5) then
    Exit;
  for I := 1 to Length(S) do
    if (S[I] < '0') or (S[I] > '9') then
      Exit;
  N := StrToIntDef(S, -1);
  Result := (N >= 1) and (N <= 65535);
end;

function PortParam(): String;
begin
  Result := Trim(ExpandConstant('{param:PORT|}'));
end;

{ Seçilen port. [INI], [Run] ve servis ayarları bunu kullanır. }
function GetPort(Param: String): String;
begin
  Result := '{#DefaultPort}';
  if (PortPage <> nil) and IsValidPort(PortPage.Values[0]) then
    Result := Trim(PortPage.Values[0])
  else if IsValidPort(PortParam()) then
    Result := PortParam();
end;

function RunHidden(const FileName, Params: String): Integer;
var
  Code: Integer;
begin
  Log('Çalıştırılıyor: ' + FileName + ' ' + Params);
  if Exec(FileName, Params, '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Result := Code
  else
    Result := -1;
  Log('  sonuç: ' + IntToStr(Result));
end;

function Nssm(const Params: String): Integer;
begin
  Result := RunHidden(ExpandConstant('{app}\nssm.exe'), Params);
end;

function ServiceExists(): Boolean;
begin
  { sc query: servis yoksa 1060 döner }
  Result := RunHidden(ExpandConstant('{sys}\sc.exe'), 'query {#ServiceName}') = 0;
end;

{ Panel yanıt veriyor mu? (WinHTTP ile /healthz) }
function WaitForPanel(const Port: String; Seconds: Integer): Boolean;
var
  Http: Variant;
  Deadline: DWord;
begin
  Result := False;
  Deadline := GetTickCount + DWord(Seconds) * 1000;
  repeat
    try
      Http := CreateOleObject('WinHttp.WinHttpRequest.5.1');
      Http.SetTimeouts(1000, 1000, 1000, 1000);
      Http.Open('GET', 'http://127.0.0.1:' + Port + '/healthz', False);
      Http.Send('');
      if Http.Status = 200 then
      begin
        Result := True;
        Exit;
      end;
    except
    end;
    Sleep(1000);
  until GetTickCount > Deadline;
end;

function TwinCatAdsPresent(): Boolean;
begin
  Result := FileExists(ExpandConstant('{sys}\TcAdsDll.dll')) or
            FileExists('C:\TwinCAT\Common64\TcAdsDll.dll') or
            FileExists('C:\TwinCAT\AdsApi\TcAdsDll\x64\TcAdsDll.dll') or
            FileExists(ExpandConstant('{commonpf32}\Beckhoff\TwinCAT\Common64\TcAdsDll.dll')) or
            FileExists(ExpandConstant('{commonpf64}\Beckhoff\TwinCAT\Common64\TcAdsDll.dll'));
end;

{ ---------------------------------------------------------------- olaylar }

function InitializeSetup(): Boolean;
begin
  Result := True;
  { K-6: sessiz kurulumda /PORT= geçersizse kurulum başlamaz (çıkış kodu 1) }
  if (PortParam() <> '') and not IsValidPort(PortParam()) then
  begin
    SuppressibleMsgBox('Geçersiz /PORT değeri: "' + PortParam() + '". 1 ile 65535 arasında bir sayı olmalı.',
      mbCriticalError, MB_OK, IDOK);
    Result := False;
  end;
end;

procedure InitializeWizard();
var
  Initial: String;
begin
  PortPage := CreateInputQueryPage(wpWelcome,
    'Bağlantı noktası (port)',
    'Panel hangi portta yayın yapsın?',
    'Panel tarayıcıda http://localhost:PORT adresinden açılır. Emin değilseniz varsayılanı ' +
    'bırakıp İleri''ye basın. Portu sonradan değiştirmek için kurulumu tekrar çalıştırmanız yeterlidir.');
  PortPage.Add('Port (1–65535):', False);

  { Öncelik: /PORT= parametresi > önceki kurulumun portu (K-5) > varsayılan }
  Initial := PortParam();
  if not IsValidPort(Initial) then
    Initial := GetPreviousData('Port', '{#DefaultPort}');
  if not IsValidPort(Initial) then
    Initial := '{#DefaultPort}';
  PortPage.Values[0] := Initial;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (PortPage <> nil) and (CurPageID = PortPage.ID) and not IsValidPort(PortPage.Values[0]) then
  begin
    { K-4: geçersiz değerde uyar ve ilerleme }
    SuppressibleMsgBox('Geçersiz port: "' + PortPage.Values[0] + '". 1 ile 65535 arasında bir tam sayı girin.',
      mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'Port', GetPort(''));
end;

{ Dosyalar kopyalanmadan önce çalışan servisi durdur (exe kilitli olmasın). }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if ServiceExists() then
  begin
    ServiceWasStopped := True;
    if FileExists(ExpandConstant('{app}\nssm.exe')) then
      Nssm('stop {#ServiceName}')
    else
      RunHidden(ExpandConstant('{sys}\net.exe'), 'stop {#ServiceName}');
  end;
  { Servis dışı kalmış bir kopya varsa onu da kapat }
  RunHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM {#ExeName}');
end;

procedure ConfigureService();
var
  Port, Svc, LogFile: String;
begin
  Port := GetPort('');
  Svc := '{#ServiceName}';
  LogFile := ExpandConstant('{commonappdata}\{#AppName}\logs\service.log');

  { Servis varsa yeniden oluşturmak yerine ayarlarını güncelle
    ("silinmek üzere işaretlendi" hatasından kaçınmak için). }
  if not ServiceExists() then
    Nssm('install ' + Svc + ' "' + ExpandConstant('{app}\{#ExeName}') + '"');

  Nssm('set ' + Svc + ' Application "' + ExpandConstant('{app}\{#ExeName}') + '"');
  Nssm('set ' + Svc + ' AppDirectory "' + ExpandConstant('{app}') + '"');
  Nssm('set ' + Svc + ' DisplayName "{#AppDisplayName}"');
  Nssm('set ' + Svc + ' Description "Kompresör haritası canlı izleme paneli (http://localhost:' + Port + ')"');
  Nssm('set ' + Svc + ' ObjectName LocalSystem');                 { S-2 }
  Nssm('set ' + Svc + ' Start SERVICE_AUTO_START');               { S-2 }
  Nssm('set ' + Svc + ' Type SERVICE_WIN32_OWN_PROCESS');
  Nssm('set ' + Svc + ' AppEnvironmentExtra {#EnvPort}=' + Port); { S-7 }
  Nssm('set ' + Svc + ' AppExit Default Restart');                { S-3 }
  Nssm('set ' + Svc + ' AppRestartDelay 5000');                   { S-3: 5 sn }
  Nssm('set ' + Svc + ' AppStopMethodConsole 10000');             { önce Ctrl+C ile düzgün kapanış }
  Nssm('set ' + Svc + ' AppStdout "' + LogFile + '"');
  Nssm('set ' + Svc + ' AppStderr "' + LogFile + '"');
  Nssm('set ' + Svc + ' AppRotateFiles 1');
  Nssm('set ' + Svc + ' AppRotateOnline 1');
  Nssm('set ' + Svc + ' AppRotateBytes 10485760');

  { S-4: NSSM'in kendisi çökerse Windows yeniden başlatsın }
  RunHidden(ExpandConstant('{sys}\sc.exe'),
    'failure ' + Svc + ' reset= 86400 actions= restart/5000/restart/5000/restart/30000');
  RunHidden(ExpandConstant('{sys}\sc.exe'), 'failureflag ' + Svc + ' 1');

  { Ağdaki diğer PC'lerin paneli açabilmesi için gelen bağlantı kuralı (port değişirse yenilenir) }
  RunHidden(ExpandConstant('{sys}\netsh.exe'), 'advfirewall firewall delete rule name="{#FirewallRule}"');
  RunHidden(ExpandConstant('{sys}\netsh.exe'),
    'advfirewall firewall add rule name="{#FirewallRule}" dir=in action=allow protocol=TCP localport=' + Port);

  Nssm('start ' + Svc);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Port: String;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Windows servisi ayarlanıyor...';
    ConfigureService();
    InstallFinished := True;
    Port := GetPort('');
    WizardForm.StatusLabel.Caption := 'Panelin açılması bekleniyor...';
    if WaitForPanel(Port, 45) then
      Log('Panel yanıt veriyor: http://localhost:' + Port + '/')
    else
    begin
      Log('UYARI: panel 45 sn içinde yanıt vermedi (port ' + Port + ').');
      if not WizardSilent() then
        MsgBox('Servis kuruldu ancak panel 45 saniye içinde yanıt vermedi.' + #13#10 +
          'Port başka bir program tarafından kullanılıyor olabilir.' + #13#10 +
          'Ayrıntı: ' + ExpandConstant('{commonappdata}\{#AppName}\logs'), mbError, MB_OK);
    end;
    if not TwinCatAdsPresent() then
    begin
      Log('Bilgi: TwinCAT ADS (TcAdsDll.dll) bulunamadı; yalnız simülasyon çalışır.');
      if not WizardSilent() then
        MsgBox('Bilgi: Bu bilgisayarda TwinCAT ADS (TcAdsDll.dll) bulunamadı.' + #13#10 +
          'Panel simülasyon modunda çalışır; gerçek PLC''den veri okumak için Beckhoff TwinCAT ADS ' +
          '(TwinCAT 3 XAE/XAR veya "TwinCAT ADS" kurulumu) yüklenmeli ve PLC''ye route eklenmelidir.',
          mbInformation, MB_OK);
    end;
  end;
end;

{ Kurulum, servis durdurulduktan sonra iptal edilir/başarısız olursa eski servisi geri başlat. }
procedure DeinitializeSetup();
begin
  if ServiceWasStopped and not InstallFinished then
    RunHidden(ExpandConstant('{sys}\net.exe'), 'start {#ServiceName}');
end;
