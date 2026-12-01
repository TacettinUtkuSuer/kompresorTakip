# Kompresör Harita İzleme

Test tezgâhındaki bir kompresörün **anlık çalışma noktasını kompresör haritası üzerinde canlı
gösteren** ve **Surge / Choke sınırına yaklaşınca uyaran** web paneli.

Veriler Beckhoff TwinCAT PLC'den okunur (`pyads`). Panel tarayıcıda açılır; aynı ağdaki her
bilgisayardan izlenebilir. Windows'a tek bir `kur.exe` ile **yönetici yetkisi gerekmeden** kurulur
ve pencere açmadan arka planda çalışır; Windows oturumu açılınca kendiliğinden başlar.

![sürüm](https://img.shields.io/badge/sürüm-7.0.0-0ea5e9)

---

## İçindekiler

1. [Neler yapar](#1-neler-yapar)
2. [Kurulum (Windows)](#2-kurulum-windows)
3. [İlk kullanım](#3-ilk-kullanım)
4. [Harita dosyaları](#4-harita-dosyaları)
5. [Hesaplar](#5-hesaplar)
6. [Alarm, eksen kilidi, kayıt](#6-alarm-eksen-kilidi-kayıt)
7. [PLC bağlantısı](#7-plc-bağlantısı)
8. [Geliştirme](#8-geliştirme)
9. [Proje yapısı](#9-proje-yapısı)
10. [Claude Code ile çalışma ve `CODE` kuralı](#10-claude-code-ile-çalışma-ve-code-kuralı)
11. [Projeyi devralanlar için](#11-projeyi-devralanlar-için)
12. [Bilinen sınırlar](#12-bilinen-sınırlar)

---

## 1. Neler yapar

- **İki harita paneli** (ör. kademe 1 ve kademe 2), her biri kendi sinyalleri ve haritasıyla.
- **Canlı çalışma noktası**, arkasında geçmişini gösteren bir "yılan" kuyruğuyla.
- **Surge / Choke erken uyarı:** marj yüzdesi, sarı (uyarı) ve kırmızı (kritik) yanıp sönen
  çerçeve, sesli uyarı, olay kaydı.
- **İki harita formatı:** tablo formatı (her satır bir büyüklük: MFLOW, PR TT, RPM…) ve blok formatı.
- **Statik → total dönüşümü:** sahada yalnız statik basınç/sıcaklık ölçülüyorsa, haritanın istediği
  total değerler boru çapı ve Mach sayısından hesaplanır (PR TT, PR TS, düzeltilmiş debi).
- **Yoğunluk:** PLC'den, sabit değer, sıcaklık(/basınç) tablosu (LUT) veya ideal gaz.
- **Birimler:** debi (kg/s, kg/h, m³/h, L/dk…), basınç (Pa, kPa, bar, mbar, basınç oranı, head) arası dönüşüm.
- **Eksen kilidi**, **CSV kaydı**, **otomatik disk temizliği**, **ayar preset'leri**, **PNG dışa aktarma**.
- **Simülasyon modu:** PLC olmadan, sanal bir tesisle her şey denenebilir (ilk açılışta açıktır).

---

## 2. Kurulum (Windows)

**Gereken:** Windows 10/11 64-bit. **Yönetici yetkisi gerekmez**, Python vb. gerekmez.
Gerçek PLC'den veri okumak için ayrıca **Beckhoff TwinCAT ADS** kurulu olmalı (bkz. [§7](#7-plc-bağlantısı)).

**İndirme** (telefondan veya tarayıcıdan, GitHub hesabı gerekmez; her zaman en son sürüm):

- Kurulum: <https://github.com/TacettinUtkuSuer/kompresorTakip/releases/latest/download/kur.exe>
- Kurulumsuz (taşınabilir): <https://github.com/TacettinUtkuSuer/kompresorTakip/releases/latest/download/KompresorIzleme-tasinabilir.zip>

Bu dosyalar `main` dalındaki her başarılı derlemede GitHub tarafından otomatik yenilenir
(Releases → **son-surum**).

1. `kur.exe`'yi çift tıklayın (yönetici izni sorulmaz).
2. Port sayfasında varsayılan **8990** yazılıdır; değiştirmeyecekseniz **İleri**'ye basın.
3. Bitişte "Paneli tarayıcıda aç" seçiliyse panel açılır. Sonra masaüstündeki
   **Kompresör Harita İzleme** kısayolunu kullanın: uygulama kapalıysa başlatır, açıksa paneli açar.
   Başka bir bilgisayardan: `http://<bu-pc-nin-ip-adresi>:8990` (Windows güvenlik duvarı izin verirse).

**Taşınabilir zip:** Zip'i bir klasöre açın, `KompresorIzleme.exe`'yi çalıştırın; panel tarayıcıda açılır.
Oturum açılınca kendiliğinden başlamaz.

| Bilmeniz gereken | |
|---|---|
| Program nereye kurulur | `%LOCALAPPDATA%\Programs\KompresorIzleme` (yalnız o kullanıcı için) |
| Ayar, harita, kayıt, loglar | `%LOCALAPPDATA%\KompresorIzleme` (kaldırınca **silinmez**) |
| Ne zaman çalışır | Windows oturumu açılınca arka planda başlar (Başlangıç klasöründeki kısayol). Oturum kapalıyken çalışmaz. |
| Kapanırsa / çökerse | Masaüstü kısayoluna tıklayın; yeniden başlar. |
| Durdurmak | Görev Yöneticisi → `KompresorIzleme.exe` → Görevi sonlandır |
| Portu değiştirmek | `kur.exe`'yi tekrar çalıştırıp yeni portu girin |
| Güncellemek | Yeni `kur.exe`'yi çalıştırın; ayarlar ve port korunur |
| Kaldırmak | Ayarlar → Uygulamalar → Kompresör Harita İzleme → Kaldır |
| Sessiz kurulum | `kur.exe /VERYSILENT /SUPPRESSMSGBOXES /PORT=9000` |

Sorun giderme ve kurulumun ayrıntıları: [docs/WINDOWS_PAKETLEME.md](docs/WINDOWS_PAKETLEME.md).

---

## 3. İlk kullanım

1. Panel ilk açılışta **simülasyon modundadır**: örnek haritalarda gezinen ve zaman zaman surge/choke
   sınırına yaklaşan sanal bir nokta görürsünüz. Alarm, ses ve yılanı böyle deneyebilirsiniz.
   (Tarayıcı sesi ilk tıklamaya kadar engeller; üst bardaki ses düğmesine bir kez tıklayın.)
2. Kendi haritanızı **Ayarlar → Harita & LUT**'tan yükleyin; **Plot 1 / Plot 2** sekmesinde seçin.
3. **Ayarlar → PLC & Kanallar**: AMS Net ID, port ve kanalların PLC sembollerini girin,
   **Simülasyon modu**nu kapatın, **Uygula & Kaydet**.
4. Plot sekmelerinde her rol (debi, giriş/çıkış basıncı, sıcaklık, yoğunluk) için kanalı seçin;
   gerekiyorsa **Statik → Total dönüşümü**nü açıp ölçüm noktası boru çaplarını girin.

Ayarlar bilgisayarda saklanır; ağdaki her PC aynı ayarları görür. Hazır ayar setlerini **Preset**
sekmesinde kaydedip yükleyebilirsiniz.

---

## 4. Harita dosyaları

### Tablo formatı (önerilen)

Her satır bir büyüklük, her sütun bir harita noktasıdır: `ad <TAB> birim <TAB> değer1 <TAB> değer2 …`.
Satırların sayısı ve sırası serbesttir; TAB yerine boşluk da olur.

```text
STAGE MFLOW            Kg/s   0.2496  0.26208 ...
STAGE VFLOW            m^3/s  0.0515743 ...
STAGE RPM              rpm    51000   51000   ...
STAGE MFLOW CORRECTED  Kg/s   0.0534172 ...
STAGE RPM CORRECTED    rpm    43118.4 ...
STAGE EFF_TT           -      0.812131 ...
STAGE PR TT            -      1.3024 ...
STAGE PR TS            -      1.30114 ...
```

- Eksenler seçilebilir: X = MFLOW / VFLOW / MFLOW CORRECTED, Y = PR TT / PR TS, kontur = EFF_TT, EFF_TS, POWER…
- Aynı RPM'deki ardışık noktalar bir **hız çizgisi**dir. Her çizginin en düşük debili ucu **surge**,
  en yüksek debili ucu **choke** sınırını oluşturur.
- RPM'i her noktada değişen tekil noktalar ayrı, kesikli bir seri olarak çizilir ve sınır hesabına katılmaz.
- Tasarım giriş koşulları haritadan otomatik çıkarılır (bkz. [§5](#5-hesaplar)).
- Örnek: `samples/ornek_stage_tablo.txt`.

### Blok formatı

```text
# '#' sonrası yorumdur. Ayraç: boşluk, tab, virgül veya noktalı virgül.
@name       Kademe-1 Kompresör
@flow_unit  kg/s          # kg/s | kg/h | kg/dk | LPM | m3/dk | m3/hr | m3/sn
@y_unit     PR            # Pa | kPa | bar | mbar | PR | head
@ref_p_in   1.01325 bar   # (isteğe bağlı) PR/head <-> mutlak basınç için referans
@ref_rho    1.225 kg/m3   # (isteğe bağlı) kütlesel <-> hacimsel debi için referans

[SPEED 60000 rpm]         # hız çizgisi
0.283   1.792   0.698     # debi  y  verim(isteğe bağlı)
0.306   1.790   0.731

[SURGE]                   # isteğe bağlı; yoksa hız çizgilerinden türetilir
0.178   1.388
[CHOKE]                   # isteğe bağlı
1.05    2.54
[EFF 0.78]                # isteğe bağlı hazır iso-verim eğrisi
0.40    2.10
```

Y ekseni: `Pa/kPa/bar/mbar` = mutlak çıkış basıncı, `PR` = $P_\text{çıkış}/P_\text{giriş}$,
`head` = $(P_\text{çıkış}-P_\text{giriş})/(\rho g)$ [m]. Verim sütunu varsa iso-verim konturları çizilir.
Örnekler: `samples/ornek_kademe1.txt`, `samples/ornek_kademe2.txt`.

### Yoğunluk tablosu (LUT, `.csv`)

1-D ($T \to \rho$) veya 2-D ($T, P \to \rho$). Ayraç `,` veya `;`; sütun adları `T`, `P`, `rho`.

```csv
T,P,rho
20,1.0,1.1892
20,2.0,2.3784
40,1.0,1.1133
```
`T` sıcaklık kanalının biriminde (varsayılan °C); `P` birimi plot ayarlarında seçilir; tablo dışı değerler uç değere sabitlenir.

---

## 5. Hesaplar

**Statik → total dönüşümü** (plot ayarlarından açılır). Ölçüm noktasındaki boru kesit alanı $A$ ile:

$$
V=\frac{\dot m}{\rho_s A},\qquad a=\sqrt{\frac{\gamma P_s}{\rho_s}},\qquad M=\frac{V}{a},\qquad f=1+\frac{\gamma-1}{2}M^2
$$

$$
P_t=P_s\,f^{\gamma/(\gamma-1)},\qquad T_t=T_s\,f,\qquad \rho_t=\rho_s\,f^{1/(\gamma-1)}
$$

**Basınç oranları ve düzeltilmiş debi** ($T_\text{ref}=288.15$ K, $P_\text{ref}=101325$ Pa):

$$
PR_{TT}=\frac{P_{t,\text{çıkış}}}{P_{t,\text{giriş}}},\qquad
PR_{TS}=\frac{P_{s,\text{çıkış}}}{P_{t,\text{giriş}}},\qquad
\dot m_\text{corr}=\dot m\,\frac{\sqrt{T_{t,\text{giriş}}/T_\text{ref}}}{P_{t,\text{giriş}}/P_\text{ref}}
$$

Çıkış sıcaklığı ölçülmüyorsa $\dfrac{T_\text{çıkış}}{T_\text{giriş}}=1+\dfrac{PR^{(\gamma-1)/\gamma}-1}{\eta_\text{tahmin}}$ kullanılır.
Dönüşüm kapalıyken statik = total kabul edilir.

**Tablo haritadan tasarım koşulları:**

$$
\theta=\left(\frac{N}{N_\text{corr}}\right)^2,\quad \delta=\frac{\dot m\sqrt{\theta}}{\dot m_\text{corr}},\quad
T_t=288.15\,\theta,\quad P_t=101325\,\delta,\quad \rho=\frac{\dot m}{\dot V},\quad R=\frac{P_t}{\rho\,T_t}
$$

Örnek harita için: $P_t=5.6$ bar, $T_t=130$ °C, $\rho_t=4.84$ kg/m³, $R=287$ J/(kg·K) (hava).

**Yoğunluk, ideal gaz modu:** $\rho=\dfrac{P_\text{giriş}}{R\,T_\text{giriş}}$. Yüksek giriş basınçlı
kademelerde sabit 1.225 kg/m³ yerine bu mod kullanılmalıdır.

**Surge / choke marjı** (harita birimlerinde, çalışma noktasının Y seviyesinde):

$$
SM=\frac{Q-Q_\text{surge}(Y)}{Q_\text{surge}(Y)},\qquad CM=\frac{Q_\text{choke}(Y)-Q}{Q_\text{choke}(Y)}
$$

---

## 6. Alarm, eksen kilidi, kayıt

| Durum | Koşul | Arayüz |
|---|---|---|
| OK | marj ≥ tolerans | yeşil marj |
| UYARI | 0 ≤ marj < tolerans (varsayılan %5) | sarı yanıp sönme, `SURGE WARNING` / `CHOKE WARNING`, tek bip |
| KRİTİK | marj < 0 (sınır aşıldı) | kırmızı hızlı yanıp sönme, çift bip |

Histerezis (varsayılan %0.5) alarmın sınırda titremesini önler. Olaylar **Ayarlar → Kayıt & Disk**'te listelenir.

- **Eksen ölçeğini kilitle:** canlı veri gelirken grafik zıplamaz. "Görünümü sabitle" fareyle
  yakınlaştırdığınız aralığı kilitler; min/maks elle de girilebilir.
- **CSV kaydı:** `%LOCALAPPDATA%\KompresorIzleme\records\kayit_YYYYMMDD_HH.csv` (saatlik dosya).
- **Disk temizliği:** 7 günden eski ve toplam 500 MB'ı aşan kayıt/log dosyaları en eskiden başlanarak
  silinir (değerler ayarlanabilir; açık dosyaya dokunulmaz).

---

## 7. PLC bağlantısı

- Windows'ta `pyads`, **TwinCAT ADS router**'ını (`TcAdsDll.dll`) kullanır. Panel PC'sinde TwinCAT 3
  (XAE/XAR) ya da Beckhoff'un ADS kurulumu bulunmalı. Yoksa panel yalnız simülasyonla çalışır ve
  kurulum bunu bildirir.
- TwinCAT router'a PLC için **route** eklenmelidir. AMS Net ID ve port (TwinCAT 3 runtime 1: **851**) panelden girilir.
- **Okuma modu:** varsayılan **abonelik** (ADS notification): PLC değeri yalnız değişince gönderir,
  PLC'ye yük bindirmez; bağlantı her saniye kontrol edilir. Alternatif: periyodik okuma (polling).
- Kanal değeri = ham × ölçek + ofset. Basınç kanalları **mutlak** olmalıdır (gauge ise ofsete atmosferi ekleyin).
- Hatalı bir sembol diğer kanalları durdurmaz; ayarlar tablosunda "HATA" olarak görünür.
- Bağlantı koparsa panel otomatik olarak yeniden bağlanır.

---

## 8. Geliştirme

```bash
pip install -r requirements.txt -r requirements-dev.txt
python run_server.py            # http://localhost:8990 , veriler ./data klasörüne
python -m pytest -q tests       # testler
```

Ortam değişkenleri: `KOMPRESOR_IZLEME_PORT` (8990), `KOMPRESOR_IZLEME_DATA` (veri klasörü),
`KOMPRESOR_IZLEME_HOST` (0.0.0.0).

**Windows kurulum dosyasını üretmek** (Windows'ta; Python 3.11 ve Inno Setup 6 gerekir):

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1     # -> Output\kur.exe + taşınabilir zip
```

**Otomatik derleme:** GitHub'a her push'ta Actions testleri çalıştırır, `kur.exe`'yi üretir, kurup
kaldırarak dener. AI'ın `claude/*` dalları testler geçince otomatik `main`'e merge edilir; `main`'deki
her başarılı derleme **son-surum** Release'ini (yukarıdaki indirme adresleri) yeniler.
`v8.0.0` gibi bir etiket itildiğinde ayrıca sürümlü bir Release oluşur.

**Linux / Docker (alternatif):** `docker compose up -d --build` → `http://<sunucu>:8000`.
Linux'ta pyads kendi ADS router'ını kullanır; PLC tarafında sunucu için route gerekir.

**API:** `GET /api/state`, `PUT /api/config`, `PATCH /api/config/plot/{plot1|plot2}`, `WS /ws`,
`GET /api/live`, `/api/maps`, `/api/luts`, `/api/presets`, `/api/records`, `POST /api/retention/run`,
`GET /api/export/{id}.png`, `GET /api/alarms/events`, `GET /healthz`.

---

## 9. Proje yapısı

| Yol | İçerik |
|---|---|
| `run_server.py` | Programın başlangıç noktası |
| `main.py` | Web sunucusu: sayfalar, API, canlı veri döngüsü |
| `plc_handler.py` | PLC'den okuma (abonelik/polling), yeniden bağlanma, simülasyon |
| `map_parser.py` | Harita dosyalarını okuma, surge/choke sınırları |
| `thermo.py` | Statik → total dönüşümü |
| `density_engine.py` | Yoğunluk hesabı |
| `alarm_manager.py` | Surge/choke marjı ve alarm |
| `unit_converter.py` | Birim dönüşümleri |
| `storage_manager.py`, `log_rotator.py` | Ayarların saklanması, kayıt ve disk temizliği |
| `figure_export.py` | PNG dışa aktarma |
| `app_info.py` | Uygulama adı, sürüm, port ve klasör kuralları |
| `static/` | Tarayıcı arayüzü (HTML, JS, CSS) |
| `samples/` | Örnek haritalar ve yoğunluk tabloları |
| `packaging/` | Windows kurulum dosyası üretimi (PyInstaller, Inno Setup) |
| `tests/` | Otomatik testler |
| `docs/` | Ayrıntılı belgeler (çoğu AI asistanlar için yazılmıştır) |
| `CLAUDE.md`, `AGENTS.md` | AI kodlama asistanları için çalışma talimatı |

---

## 10. Claude Code ile çalışma ve `CODE` kuralı

Bu depo, Claude Code (veya benzeri AI asistanlar) ile geliştirilmek üzere hazırlandı. Claude Code
depoyu açtığında `CLAUDE.md`'yi otomatik okur ve şu kurala uyar:

> **Mesajınız `CODE` kelimesiyle başlarsa** Claude istediğinizi doğrudan uygular (kod yazar,
> dosya değiştirir, testleri çalıştırır).
> **Başlamazsa** yalnız soru-cevap yapar: açıklar, seçenek ve plan önerir, ama dosyalara dokunmaz.

Örnekler:

```text
Surge marjı nasıl hesaplanıyor?                         → açıklar, değişiklik yapmaz
CODE alarm toleransının varsayılanını %7 yap            → değiştirir, testleri çalıştırır
```

Böylece bir şeyi sormak istediğinizde kod yanlışlıkla değişmez. Önek her mesaj için ayrı geçerlidir.

AI için hazırlanmış belgeler: `CLAUDE.md` (kurallar), `docs/ISTERLER.md` (tüm istekler ve geçmişi),
`docs/MIMARI.md` (iç yapı), `docs/DURUM.md` (neler doğrulandı, sıradaki iş), `docs/WINDOWS_PAKETLEME.md`.

---

## 11. Projeyi devralanlar için

**İlk yükleme (proje sahibi):** GitHub'da boş bir depo açın (README eklemeden), sonra proje klasöründe:

```bash
git init -b main
git add .
git commit -m "Kompresör Harita İzleme 7.0.0"
git remote add origin https://github.com/<kullanıcı>/<depo>.git
git push -u origin main
```
İlk push'ta Actions çalışır; **Actions** sekmesinden sonucu, **Releases**'tan `kur.exe`'yi görebilirsiniz.

**Devralan kişi:**

1. Depoyu **fork** edin ve bilgisayarınıza klonlayın.
2. Fork'unuzda **Actions** sekmesini açıp iş akışlarını etkinleştirin (fork'larda varsayılan kapalıdır).
3. Klasörde Claude Code'u başlatın. İlk mesaj olarak örneğin
   *"docs/DURUM.md'ye göre kaldığımız yer ne, sıradaki iş ne?"* yazın (`CODE` olmadan: yalnız özetler).
4. Kaldığımız yer, doğrulanmamış konular ve açık sorular `docs/DURUM.md`'dedir.
5. Kodu etkileyen her isteğiniz AI tarafından `docs/ISTERLER.md` → "İstek günlüğü"ne işlenir; Claude Code,
   Codex, Copilot, Cursor ve Gemini bu kuralı kendi talimat dosyalarından otomatik okur.

---

## 12. Bilinen sınırlar

- Gerçek PLC için panel PC'sinde TwinCAT ADS gerekir.
- `kur.exe` dijital olarak imzalı değildir; Windows "tanınmayan yayımcı" uyarısı gösterebilir. IT'nin
  uygulama kısıtlaması (AppLocker vb.) imzasız exe'yi engelliyorsa IT'den istisna istemek gerekir.
- Windows servisi değildir (yönetici gerektirmesin diye): oturum açılmadan çalışmaz, çökerse kendiliğinden dönmez.
- Gerçek bir TwinCAT PLC ile ve temiz bir Windows PC'de henüz denenmedi (bkz. `docs/DURUM.md`).
