; =============================================================================
;  Kompresör Harita İzleme — Windows kurulum betiği (Inno Setup 6)
;  Derleme:  ISCC.exe /DAppVersion=8.0.0 packaging\kur.iss      ->  Output\kur.exe
;  Ön koşul: dist\KompresorIzleme\ (PyInstaller çıktısı)
;  Hepsini tek komutla yapmak için:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
;
;  v8: YÖNETİCİ YETKİSİ GEREKMEZ (IT kısıtlı PC'ler). Kullanıcı başına kurulur:
;    program  -> %LOCALAPPDATA%\Programs\KompresorIzleme
;    veri     -> %LOCALAPPDATA%\KompresorIzleme  (app_info.data_dir)
;    otomatik başlatma -> kullanıcının Başlangıç klasöründeki kısayol (--background)
;  Servis, güvenlik duvarı kuralı ve HKLM yazımı YOKTUR.
;
;  Karşılanan isterler (docs/ISTERLER.md):
;    K-1 tek kur.exe · K-3 klasör sayfası yok · K-4 port sayfası · K-5 önceki port hatırlanır
;    K-6 /SILENT /PORT=9000 · K-7 Türkçe · K-8 kısayollar · K-9 "Paneli tarayıcıda aç"
;    Y-1 yönetici gerekmez · Y-2 kullanıcı klasörleri · Y-3 pencere yok · Y-4 oturum açılışında başlar
;
;  Aşağıdaki #define değerleri app_info.py ile AYNI olmalı (tests/test_app_info.py denetler).
;  Bu dosya UTF-8 BOM'lu kaydedilmelidir (Türkçe karakterler için).
; =============================================================================

#define AppName        "KompresorIzleme"
#define AppDisplayName "Kompresör Harita İzleme"
#define ExeName        "KompresorIzleme.exe"
#define DefaultPort    "8990"
#define EnvPort        "KOMPRESOR_IZLEME_PORT"
#ifndef AppVersion
  #define AppVersion   "8.0.0"
#endif
#ifndef DistDir
  #define DistDir      "..\dist\KompresorIzleme"
#endif

[Setup]
; AppId sabit kalmalı: güncellemeler ve "önceki port" bu kimlikle bulunur.
AppId={{8F3C2A51-6B7D-4E2C-9A1F-3D5E7B9C0A12}
AppName={#AppDisplayName}
AppVersion={#AppVersion}
AppVerName={#AppDisplayName} {#AppVersion}
AppPublisher={#AppDisplayName}
VersionInfoVersion={#AppVersion}
DefaultDirName={userpf}\{#AppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
; Y-1: yönetici izni istenmez, UAC penceresi çıkmaz.
PrivilegesRequired=lowest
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
; Çalışan exe'yi kendimiz kapatıp başlatıyoruz.
CloseApplications=no
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Dirs]
; Veri klasörü kaldırmada SİLİNMEZ (ayarlar, haritalar, kayıtlar korunur).
Name: "{localappdata}\{#AppName}"; Flags: uninsneveruninstall
Name: "{localappdata}\{#AppName}\logs"; Flags: uninsneveruninstall

[InstallDelete]
; Güncellemede eski sürümün kalıntı modülleri kalmasın (PyInstaller _internal klasörü)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; K-8: masaüstü ve Başlat menüsü. Kısayol, uygulama kapalıysa başlatır, açıksa yalnız paneli açar.
Name: "{userdesktop}\{#AppDisplayName}"; Filename: "{app}\{#ExeName}"; Parameters: "--port {code:GetPort}"; WorkingDir: "{app}"
Name: "{userprograms}\{#AppDisplayName}\{#AppDisplayName}"; Filename: "{app}\{#ExeName}"; Parameters: "--port {code:GetPort}"; WorkingDir: "{app}"
Name: "{userprograms}\{#AppDisplayName}\Kaldır"; Filename: "{uninstallexe}"
; Y-4: Windows oturumu açılınca tarayıcı açmadan arka planda başlar.
Name: "{userstartup}\{#AppDisplayName}"; Filename: "{app}\{#ExeName}"; Parameters: "--port {code:GetPort} --background"; WorkingDir: "{app}"

[Run]
; K-9: sessiz kurulumda açılmaz (skipifsilent).
Filename: "http://localhost:{code:GetPort}/"; Description: "Paneli tarayıcıda aç"; Flags: postinstall shellexec nowait skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM {#ExeName}"; Flags: runhidden waituntilterminated; RunOnceId: "KillApp"

[Code]
var
  PortPage: TInputQueryWizardPage;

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

{ Seçilen port. [Icons], [Run] ve başlatma bunu kullanır. }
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

{ Panel yanıt veriyor mu? (WinHTTP ile /healthz). Her deneme en çok ~1 sn + 1 sn bekleme. }
function WaitForPanel(const Port: String; Seconds: Integer): Boolean;
var
  Http: Variant;
  I: Integer;
begin
  Result := False;
  for I := 1 to Seconds do
  begin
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
  end;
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

{ Dosyalar kopyalanmadan önce çalışan kopyayı kapat (exe kilitli olmasın).
  Kullanıcı kendi süreçlerini yönetici olmadan kapatabilir. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  RunHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM {#ExeName}');
  Sleep(1000);
end;

procedure StartApp(const Port: String);
var
  Code: Integer;
begin
  Log('Uygulama başlatılıyor (port ' + Port + ')');
  if not Exec(ExpandConstant('{app}\{#ExeName}'), '--port ' + Port + ' --background',
              ExpandConstant('{app}'), SW_HIDE, ewNoWait, Code) then
    Log('UYARI: uygulama başlatılamadı: ' + SysErrorMessage(Code));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Port: String;
begin
  if CurStep = ssPostInstall then
  begin
    Port := GetPort('');
    WizardForm.StatusLabel.Caption := 'Panel başlatılıyor...';
    StartApp(Port);
    if WaitForPanel(Port, 45) then
      Log('Panel yanıt veriyor: http://localhost:' + Port + '/')
    else
    begin
      Log('UYARI: panel 45 sn içinde yanıt vermedi (port ' + Port + ').');
      if not WizardSilent() then
        MsgBox('Kurulum tamamlandı ancak panel 45 saniye içinde yanıt vermedi.' + #13#10 +
          'Port başka bir program tarafından kullanılıyor olabilir.' + #13#10 +
          'Ayrıntı: ' + ExpandConstant('{localappdata}\{#AppName}\logs'), mbError, MB_OK);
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
