# Windows paketleme, kurulum ve servis

Bu belge `kur.exe`'nin nasıl üretildiğini, kurulumun ne yaptığını ve sahada sorun gidermeyi anlatır.
İster listesi ve durumları: `docs/ISTERLER.md` §3.

## 1. Değerler

| Ad | Değer | Tanımlandığı yer |
|---|---|---|
| Uygulama / klasör / exe | `KompresorIzleme` / `KompresorIzleme.exe` | `app_info.py`, `packaging/kur.iss` |
| Görünen ad | Kompresör Harita İzleme | aynı |
| Servis adı | `KompresorIzleme` | aynı |
| Varsayılan port | 8990 (Bench Monitor 8989 ile çakışmasın diye) | aynı |
| Port ortam değişkeni | `KOMPRESOR_IZLEME_PORT` | aynı |
| Veri ortam değişkeni | `KOMPRESOR_IZLEME_DATA` (yoksa `DATA_DIR`, yoksa ProgramData) | `app_info.py` |
| Dinlenen adres | `KOMPRESOR_IZLEME_HOST`, varsayılan `0.0.0.0` | `app_info.py` |
| Program klasörü | `C:\Program Files\KompresorIzleme` | `kur.iss` |
| Veri klasörü | `C:\ProgramData\KompresorIzleme` | `app_info.py` |
| Inno AppId | `{8F3C2A51-6B7D-4E2C-9A1F-3D5E7B9C0A12}` — **değiştirme** | `kur.iss` |

## 2. Derleme

### GitHub Actions (önerilen)
`.github/workflows/windows-build.yml` her push'ta çalışır: `packaging/build.ps1` → `smoke_exe.ps1` →
`smoke_installer.ps1`. Çıktı, çalıştırmanın **Artifacts** bölümünde `kur-exe`.
Sürüm yayınlamak için:

```bash
git tag v7.0.0 && git push origin v7.0.0     # kur.exe Releases sayfasına eklenir
```
Etiket, `app_info.APP_VERSION` ile aynı olmalı.

> Fork edilmiş depolarda Actions varsayılan olarak kapalıdır: fork'ta **Actions** sekmesinden etkinleştirin.

### Kendi Windows PC'nizde
Gerekenler: Python 3.11 (64-bit), Inno Setup 6, internet.
```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1          # Output\kur.exe
powershell -ExecutionPolicy Bypass -File packaging\smoke_exe.ps1      # kurmadan exe testi
```
İnternet yoksa: `nssm.exe` (NSSM 2.24-101, win64) dosyasını elle `packaging\bin\` içine koyun.

## 3. Kurulumun yaptıkları (sırayla)

1. Yönetici izni ister (UAC). Geçersiz `/PORT=` verilmişse başlamaz.
2. Port sayfası: `/PORT=` > önceki kurulumun portu > 8990.
3. Servis varsa durdurur; açık kalmış exe'yi kapatır.
4. Eski `_internal` klasörünü siler, yeni dosyaları `Program Files\KompresorIzleme`'ye kopyalar (`nssm.exe` dahil).
5. NSSM ile servisi kurar ya da günceller:
   `Application`, `AppDirectory`, `DisplayName`, `Description`, `ObjectName LocalSystem`,
   `Start SERVICE_AUTO_START`, `AppEnvironmentExtra KOMPRESOR_IZLEME_PORT=<port>`,
   `AppExit Default Restart`, `AppRestartDelay 5000`, `AppStopMethodConsole 10000`,
   `AppStdout/AppStderr → ProgramData\KompresorIzleme\logs\service.log` (10 MB'da döner).
6. `sc failure ... restart/5000/restart/5000/restart/30000` ve `sc failureflag ... 1`.
7. Güvenlik duvarı: `KompresorIzleme` adlı gelen TCP kuralı (seçilen port).
8. Servisi başlatır, `http://127.0.0.1:<port>/healthz` yanıtını 45 sn bekler.
9. Masaüstü ve Başlat menüsüne `.url` kısayolları; TwinCAT ADS yoksa bilgi mesajı.
10. Bitişte "Paneli tarayıcıda aç" (sessiz kurulumda yok).

Kaldırma: servisi durdurur ve siler, güvenlik duvarı kuralını ve kısayolları siler.
**`C:\ProgramData\KompresorIzleme` korunur** (ayar, harita, kayıt). Tamamen temizlemek için elle silin.

## 4. Sahada kullanım

| İş | Komut (yönetici PowerShell/CMD) |
|---|---|
| Durum | `sc query KompresorIzleme` veya `services.msc` |
| Durdur / başlat | `net stop KompresorIzleme` / `net start KompresorIzleme` |
| Portu değiştir | `kur.exe`'yi tekrar çalıştırıp yeni portu girin (veya `kur.exe /SILENT /PORT=9100`) |
| Sessiz kurulum | `kur.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /PORT=9000 /LOG=C:\kur.log` |
| Sessiz kaldırma | `"C:\Program Files\KompresorIzleme\unins000.exe" /VERYSILENT` |
| Servis ayarlarını görmek | `"C:\Program Files\KompresorIzleme\nssm.exe" edit KompresorIzleme` |

## 5. Sorun giderme

| Belirti | Bakılacak yer / çözüm |
|---|---|
| Panel açılmıyor | `C:\ProgramData\KompresorIzleme\logs\service.log` (exe çıktısı, Python hataları) ve `system.log` (uygulama). |
| `service.log`'da "address already in use" / errno 10048 | Port dolu: `netstat -ano | findstr :8990` ile süreci bulun veya kurulumu farklı portla tekrar çalıştırın. |
| Servis sürekli yeniden başlıyor | `service.log`'daki ilk hata; genelde eksik gizli import (PyInstaller) → spec'e `hiddenimports` ekleyip yeniden derleyin. |
| Başka PC'den açılmıyor | Güvenlik duvarı kuralı (`wf.msc` → `KompresorIzleme`), ağ profili, adres `http://<pc-ip>:<port>`. |
| Üst barda "pyads yüklenemedi" | TwinCAT ADS kurulu değil (`TcAdsDll.dll` yok). Yalnız simülasyon çalışır. |
| "PLC bağlantı yok", ADS hatası 6/7/1861 | TwinCAT route yok veya AMS Net ID/port yanlış. Aşağıya bakın. |
| SmartScreen uyarısı | `kur.exe` imzasız; "Ek bilgi → Yine de çalıştır". |

## 6. PLC bağlantısı (Windows)

1. Panel PC'sinde TwinCAT ADS router olmalı (TwinCAT 3 XAE/XAR veya Beckhoff'un yalnız-ADS kurulumu).
2. TwinCAT router'a PLC için **route** ekleyin (sistem tepsisi TwinCAT simgesi → Router → Edit Routes →
   Add, veya PLC tarafında panel PC'si için route). Windows'ta pyads route'u kendisi ekleyemez;
   arayüzdeki "Yerel AMS Net ID" alanı yalnız Linux'ta kullanılır.
3. Panelde **Ayarlar → PLC & Kanallar**: AMS Net ID, port (TC3 runtime 1: 851), kanal sembolleri;
   "Simülasyon modu"nu kapatın; **Uygula & Kaydet**.
4. Servis `LocalSystem` olarak çalışır; TwinCAT router'ı yerel bir Windows servisi olduğundan erişim sorunu beklenmez
   (sahada doğrulanmadı).

## 7. Bu şablonu başka bir projede kullanmak

`app_info.py` sabitlerini ve `packaging/kur.iss` başındaki `#define`'ları değiştirin (yeni **AppId**
GUID üretin), spec'teki `datas`/`hiddenimports`'u uygulamaya göre düzenleyin, `smoke_*.ps1` içindeki
ad/port değerlerini güncelleyin. `tests/test_app_info.py` iki dosyanın tutarlılığını denetler.
