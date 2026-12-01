# Windows paketleme ve kurulum (yöneticisiz, v8)

Bu belge `kur.exe`'nin nasıl üretildiğini, kurulumun ne yaptığını ve sahada sorun gidermeyi anlatır.
İster listesi ve durumları: `docs/ISTERLER.md` §3 (özellikle §3.5 Y-*, §3.6 G-*).

> v8.0'dan beri **yönetici yetkisi gerekmez** (IT kısıtlı PC'ler). Windows servisi, NSSM, güvenlik
> duvarı kuralı ve ProgramData kullanılmaz. v7 kurulumu hiç dağıtılmadığı için göç adımı yoktur.

## 1. Değerler

| Ad | Değer | Tanımlandığı yer |
|---|---|---|
| Uygulama / klasör / exe | `KompresorIzleme` / `KompresorIzleme.exe` | `app_info.py`, `packaging/kur.iss` |
| Görünen ad | Kompresör Harita İzleme | aynı |
| Varsayılan port | 8990 (Bench Monitor 8989 ile çakışmasın diye) | aynı |
| Port | `--port` argümanı > `KOMPRESOR_IZLEME_PORT` > 8990 | `run_server.py`, `app_info.py` |
| Veri ortam değişkeni | `KOMPRESOR_IZLEME_DATA` (yoksa `DATA_DIR`, yoksa `%LOCALAPPDATA%\KompresorIzleme`) | `app_info.py` |
| Dinlenen adres | `KOMPRESOR_IZLEME_HOST`, varsayılan `0.0.0.0` | `app_info.py` |
| Program klasörü | `%LOCALAPPDATA%\Programs\KompresorIzleme` | `kur.iss` (`{userpf}`) |
| Veri klasörü | `%LOCALAPPDATA%\KompresorIzleme` | `app_info.py` |
| Inno AppId | `{8F3C2A51-6B7D-4E2C-9A1F-3D5E7B9C0A12}` — **değiştirme** | `kur.iss` |

## 2. Derleme ve indirme

### GitHub Actions (önerilen)
`.github/workflows/windows-build.yml` her push'ta çalışır: `packaging/build.ps1` → `smoke_exe.ps1` →
`smoke_installer.ps1`. Sonra:

- `claude/*` dalıysa ve hepsi geçtiyse dal **`main`'e otomatik merge** edilir. `.github/workflows`
  değiştiren commit'leri GitHub `GITHUB_TOKEN` ile merge ettirmez; onlar elle `main`'e itilir.
- `main` ise **son-surum** Release'i güncellenir. Sabit, girişsiz indirme adresleri (telefon dahil):
  - <https://github.com/TacettinUtkuSuer/kompresorTakip/releases/latest/download/kur.exe>
  - <https://github.com/TacettinUtkuSuer/kompresorTakip/releases/latest/download/KompresorIzleme-tasinabilir.zip>
- `v*` etiketi itilirse ayrıca sürümlü Release (etiket `app_info.APP_VERSION` ile aynı olmalı):

```bash
git tag v8.0.0 && git push origin v8.0.0
```

Her çalıştırmanın **Artifacts** bölümünde de `kurulum` (kur.exe + zip) ve `ci-logs` bulunur.

> Fork edilmiş depolarda Actions varsayılan olarak kapalıdır: fork'ta **Actions** sekmesinden etkinleştirin.

### Kendi Windows PC'nizde
Gerekenler: Python 3.11 (64-bit), Inno Setup 6, internet (pip).
```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1          # Output\kur.exe + taşınabilir zip
powershell -ExecutionPolicy Bypass -File packaging\smoke_exe.ps1      # kurmadan exe testi
```

## 3. Kurulumun yaptıkları (sırayla)

1. Yönetici izni **istemez** (`PrivilegesRequired=lowest`). Geçersiz `/PORT=` verilmişse başlamaz.
2. Port sayfası: `/PORT=` > önceki kurulumun portu > 8990.
3. Çalışan `KompresorIzleme.exe`'yi kapatır (`taskkill`; kullanıcı kendi sürecini kapatabilir).
4. Eski `_internal` klasörünü siler, dosyaları `%LOCALAPPDATA%\Programs\KompresorIzleme`'ye kopyalar.
5. Kısayollar (hepsi exe'yi `--port <port>` ile çalıştırır):
   masaüstü, Başlat menüsü (+ Kaldır) ve **Başlangıç** klasörü (`--background`: oturum açılınca tarayıcısız başlar).
6. Uygulamayı başlatır, `http://127.0.0.1:<port>/healthz` yanıtını 45 sn bekler.
7. TwinCAT ADS yoksa bilgi mesajı; bitişte "Paneli tarayıcıda aç" (sessiz kurulumda yok).

Kaldırma: çalışan exe'yi kapatır, programı ve kısayolları siler.
**`%LOCALAPPDATA%\KompresorIzleme` korunur** (ayar, harita, kayıt). Tamamen temizlemek için elle silin.

Exe davranışı (`run_server.py`): pencere açmaz; aynı portta zaten çalışıyorsa yenisi başlamaz;
`--background` yoksa panel hazır olunca varsayılan tarayıcıda açılır.

## 4. Sahada kullanım

| İş | Nasıl |
|---|---|
| Başlat / paneli aç | Masaüstündeki **Kompresör Harita İzleme** kısayolu |
| Durdur | Görev Yöneticisi → `KompresorIzleme.exe` → Görevi sonlandır (veya `taskkill /IM KompresorIzleme.exe /F`) |
| Portu değiştir | `kur.exe`'yi tekrar çalıştırıp yeni portu girin (veya `kur.exe /SILENT /PORT=9100`) |
| Sessiz kurulum | `kur.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /PORT=9000 /LOG=%TEMP%\kur.log` |
| Sessiz kaldırma | `"%LOCALAPPDATA%\Programs\KompresorIzleme\unins000.exe" /VERYSILENT` |
| Kurulumsuz | Taşınabilir zip'i açıp `KompresorIzleme.exe` (isteğe bağlı `--port 9000`) |

## 5. Sorun giderme

| Belirti | Bakılacak yer / çözüm |
|---|---|
| Panel açılmıyor | `%LOCALAPPDATA%\KompresorIzleme\logs\console.log` (Python hataları) ve `system.log` (uygulama). |
| Logda "address already in use" / errno 10048 | Port başka programda: `netstat -ano \| findstr :8990` ile bulun veya kurulumu farklı portla tekrar çalıştırın. |
| Exe hemen kapanıyor | `console.log`'daki ilk hata; genelde eksik gizli import (PyInstaller) → spec'e `hiddenimports` ekleyip yeniden derleyin. |
| Exe hiç açılmıyor / "yöneticiniz engelledi" | IT uygulama kısıtlaması (AppLocker/WDAC) imzasız exe'yi engelliyor. Meşru çözüm: IT'den `%LOCALAPPDATA%\Programs\KompresorIzleme` için istisna. |
| Başka PC'den açılmıyor | Windows ilk açılışta güvenlik duvarı izni sorar; yönetici olmadan kalıcı kural eklenemez. IT'den 8990/TCP gelen izni isteyin. Adres `http://<pc-ip>:<port>`. |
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
4. Uygulama oturum açan kullanıcı olarak çalışır; yerel TwinCAT ADS router'ına erişim için yönetici
   gerekmemesi beklenir (sahada doğrulanmadı).

## 7. Bu şablonu başka bir projede kullanmak

`app_info.py` sabitlerini ve `packaging/kur.iss` başındaki `#define`'ları değiştirin (yeni **AppId**
GUID üretin), spec'teki `datas`/`hiddenimports`'u uygulamaya göre düzenleyin, `smoke_*.ps1` içindeki
ad/port değerlerini güncelleyin. `tests/test_app_info.py` iki dosyanın tutarlılığını denetler.
