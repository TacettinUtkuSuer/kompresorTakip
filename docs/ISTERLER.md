# İsterler ve karar geçmişi (AI'lar için)

Bu belge, proje sahibinin (Utku) bugüne kadar sohbetlerde verdiği tüm istekleri, kısıtları ve
kararları **numaralı, test edilebilir isterler** olarak toplar. Amaç: bu projeye sonradan katılan
bir AI'ın (veya insanın) eski sohbetleri görmeden işi eksiksiz ve hatasız sürdürebilmesi.

**Kaynak notu:** v1–v6 sürümlerini oluşturan ilk istek metinleri artık mevcut değil; o kısım
kodun, eski README'nin ve sohbet özetlerinin incelenmesiyle yeniden kuruldu. v6.1 ve v7 isterleri
doğrudan kullanıcı mesajlarından alındı.

**Durum işaretleri**

| İşaret | Anlamı |
|---|---|
| ✅ | Uygulandı ve otomatik testle doğrulandı (Linux, `python -m pytest -q tests`) |
| 🧪 | Uygulandı; doğrulaması Windows CI'daki duman testinde (`packaging/smoke_*.ps1`). Durumu `docs/DURUM.md` §2'de |
| ❌ | Kaldırıldı / yerini başka ister aldı (geçmiş için tutuluyor) |
| 🟡 | Uygulandı; otomatik testi yok, sahada/elle doğrulanmalı |
| ⏳ | Açık / karar bekliyor |

---

## 1. Bağlam ve kısıtlar

| No | Kısıt / bağlam |
|---|---|
| C-1 | Veri kaynağı Beckhoff **TwinCAT 3 PLC**; Python tarafında `pyads` kullanılır. Kullanıcı ADS notification ile çalışan bir pyads örneği paylaştı ve bunun esas alınmasını istedi (bkz. §6). |
| C-2 | Sahada PLC'den **yalnız statik** basınç/sıcaklık okunabiliyor. Haritalar ise total büyüklüklerle (PR TT, PR TS, düzeltilmiş debi) veriliyor. |
| C-3 | Hedef bilgisayar test tezgâhındaki **Windows 10/11 (64-bit)** PC. Sanallaştırma/WSL kapalı kalmalı → **Docker kullanılamaz**. Python kurulu olmayabilir. |
| C-4 | Panel ağdaki diğer PC'lerden de açılabilmeli; ayarlar sunucuda tutulur, her PC aynı ayarı görür. |
| C-5 | Çalışma anında internet olduğu varsayılmaz (Plotly.js yerelden servis edilir). |
| C-6 | Aynı PC'de kullanıcının **Bench Monitor** uygulaması da çalışabilir (FastAPI, port örneği 8989). Paketleme yöntemi o projede doğrulanmış yöntemle aynıdır; port çakışmasın diye bu proje **8990** kullanır. |
| C-7 | Proje GitHub'a taşınacak ve bir arkadaşa **fork** ile devredilecek; devralan kişi Claude Code ile devam edecek. |

---

## 2. Fonksiyonel isterler

### 2.1 PLC okuma

| No | İster | Durum |
|---|---|---|
| PLC-1 | AMS Net ID, IP, ADS portu (TC3: 851) ve zaman aşımı arayüzden girilir. | ✅ (sahte pyads) · gerçek PLC ⏳ |
| PLC-2 | Varsayılan okuma modu **abonelik**: her kanal `add_device_notification` + `ADSTRANS_SERVERONCHA`; PLC değeri yalnız değişince gönderir. `cycle_ms` (50), `max_delay_ms` (100) ayarlanabilir. Bildirim uzunluğu PLC tipinden hesaplanır. | ✅ (sahte pyads) · gerçek PLC ⏳ |
| PLC-3 | Yedek mod **polling**: `poll_ms`'de tek sum-read (`read_list_by_name`), desteklenmezse tekli okuma. | ✅ |
| PLC-4 | Abonelikte değişmeyen değer bayat sayılmaz; bağlantı `heartbeat_ms` (1000) aralıklı `read_state()` ile izlenir, PLC durumu (RUN/STOP…) gösterilir. | ✅ |
| PLC-5 | Bağlantı koparsa abonelikler silinir; 1 s → 15 s üstel geri çekilmeyle yeniden bağlanılıp yeniden abone olunur. Kanal sembolü/tipi değişince yalnız abonelikler yenilenir. | ✅ |
| PLC-6 | Hatalı bir sembol diğer kanalları durdurmaz; ayarlar tablosunda "HATA", üst barda "N sembol hatalı". | ✅ |
| PLC-7 | Kanal değeri $v = v_\text{ham}\cdot k + b$ (ölçek, ofset). Tipler: LREAL, REAL, DINT, INT, UDINT, UINT, WORD, DWORD, SINT, USINT, BYTE, BOOL. | ✅ |
| PLC-8 | **Simülasyon modu** (varsayılan açık): PLC olmadan sanal tesis; "nokta yüklü haritada gezinsin" seçeneğiyle haritanın tasarım giriş koşullarında harita içinde dolaşır, periyodik olarak surge/choke'a yaklaşır. | ✅ |
| PLC-9 | Kopukken alarmlar `NA`, yılan durur, üst barda "PLC bağlantı yok". | ✅ |

### 2.2 Harita

| No | İster | Durum |
|---|---|---|
| HAR-1 | **Blok formatı** (`.txt`): `@flow_unit`, `@y_unit`, `@ref_p_in`, `@ref_rho`, `[SPEED …]`, `[SURGE]`, `[CHOKE]`, `[EFF x]`; ayraç boşluk/tab/virgül/noktalı virgül. | ✅ |
| HAR-2 | **Tablo formatı** (STAGE satırları): her satır bir büyüklük (`ad <TAB> birim <TAB> değerler…`), her sütun bir nokta. Satır sayısı/sırası serbest, eksik/fazla satır olabilir, TAB yerine boşluk kabul edilir. | ✅ |
| HAR-3 | Tablo haritada eksenler seçilebilir: X = MFLOW / VFLOW / MFLOW CORRECTED, Y = PR TT / PR TS, grup = RPM / RPM CORRECTED, kontur = EFF_TT, EFF_TS, POWER vb. | ✅ |
| HAR-4 | Surge/choke dosyada yoksa her hız çizgisinin en düşük debili ucundan surge, en yüksek debili ucundan choke türetilir. | ✅ |
| HAR-5 | Tablo haritadan tasarım giriş koşulları çıkarılır: $\theta=(N/N_\text{corr})^2$, $\delta=\dot m\sqrt{\theta}/\dot m_\text{corr}$, $T_t=288.15\,\theta$, $P_t=101325\,\delta$, $\rho=\dot m/\dot V$, $R=P_t/(\rho T_t)$. Örnek harita: $P_t=5.6$ bar, $T_t=130$ °C, $\rho_t=4.84$ kg/m³, $R=287$. | ✅ |
| HAR-6 | RPM'i her noktada değişen tekil seri (örnek haritanın son 7 sütunu) surge/choke'a katılmaz, kesikli ayrı seri çizilir. | ✅ uygulandı · anlamı ⏳ (bkz. §7 S-1) |
| HAR-7 | Harita ve LUT dosyaları arayüzden yüklenir/görüntülenir/silinir; ilk açılışta örnekler veri klasörüne kopyalanır (üzerine yazılmaz). | ✅ |
| HAR-8 | Görüntü birimi harita biriminden farklıysa harita dönüştürülür; PR/head ↔ mutlak basınç ve kütlesel ↔ hacimsel için `@ref_*` yoksa canlı değerler kullanılır; koşullar %2'den fazla kayarsa harita yeniden çizilir. | ✅ |

### 2.3 Statik → total dönüşümü (v6.1 isteği)

| No | İster | Durum |
|---|---|---|
| TH-1 | Dönüşüm **istenirse** açılır (plot başına). Kapalıyken statik = total kabul edilir. | ✅ |
| TH-2 | Ölçüm noktası boru iç çapı girilir; hız ve Mach bulunur: $V=\dfrac{\dot m}{\rho_s A}$, $a=\sqrt{\gamma P_s/\rho_s}$, $M=V/a$, $f=1+\dfrac{\gamma-1}{2}M^2$, $P_t=P_s f^{\gamma/(\gamma-1)}$, $T_t=T_s f$, $\rho_t=\rho_s f^{1/(\gamma-1)}$ | ✅ |
| TH-3 | Her ölçüm için tip seçilir (statik/total); total ölçülmüşse statik değer iterasyonla bulunur. | ✅ |
| TH-4 | $PR_{TT}=P_{t,\text{çıkış}}/P_{t,\text{giriş}}$, $PR_{TS}=P_{s,\text{çıkış}}/P_{t,\text{giriş}}$ | ✅ |
| TH-5 | Düzeltilmiş debi $\dot m_\text{corr}=\dot m\,\dfrac{\sqrt{T_{t,\text{giriş}}/T_\text{ref}}}{P_{t,\text{giriş}}/P_\text{ref}}$, $T_\text{ref}=288.15$ K, $P_\text{ref}=101325$ Pa. Yalnız kütlesel birimde gösterilir, giriş sıcaklığı gerekir. | ✅ |
| TH-6 | Çıkış sıcaklığı yoksa $\dfrac{T_\text{ç}}{T_\text{g}}=1+\dfrac{PR^{(\gamma-1)/\gamma}-1}{\eta_\text{tahmin}}$ ile tahmin. | ✅ |
| TH-7 | Panelde: ölçülen P'ler, $P_t$ giriş/çıkış, PR TT, PR TS, Mach giriş/çıkış, düzeltilmiş debi. | ✅ |

### 2.4 Yoğunluk, alarm, arayüz, kayıt

| No | İster | Durum |
|---|---|---|
| YOG-1 | Yoğunluk modları: PLC sinyali / manuel / LUT 1-D ($T\to\rho$) / LUT 2-D ($T,P\to\rho$) / ideal gaz $\rho=P/(RT)$. Hata olursa yedek değere düşer ve uyarı gösterir. | ✅ |
| ALR-1 | Marjlar: $SM=\dfrac{Q-Q_\text{surge}(Y)}{Q_\text{surge}(Y)}$, $CM=\dfrac{Q_\text{choke}(Y)-Q}{Q_\text{choke}(Y)}$ (harita birimlerinde, aynı Y seviyesinde). | ✅ |
| ALR-2 | OK / WARNING (0 ≤ marj < tolerans, varsayılan %5) / CRITICAL (marj < 0); histerezis %0.5; yanıp sönen çerçeve, banner, bip (WebAudio); olaylar loga ve "Son alarm olayları"na. | ✅ mantık · 🟡 görsel/ses |
| UI-1 | İki plot paneli; her birinde X/Y birimi ve harita seçimi. | 🟡 |
| UI-2 | Çalışma noktası "yılan" kuyruğuyla gösterilir (uzunluk ayarlı); görüntü dışına çıkınca kenarda ok. | 🟡 |
| UI-3 | Eksen ölçek kilidi, "görünümü sabitle", elle min/maks; birim değişince kilit açılır. | 🟡 |
| UI-4 | **Açılır listeler yavaş/yanıtsızdı** (v6.1 şikâyeti) → canlı akışta Plotly yeniden çizilmez, yılan ayrı canvas katmanında. Gerçek tarayıcıda ölçülmedi. | 🟡 |
| UI-5 | Ayarlar çekmecesi; preset kaydet/yükle/sil (sunucuda). | ✅ saklama · 🟡 UI |
| UI-6 | PNG export (sunucu tarafı Kaleido). | 🟡 (Windows'ta 🧪, kritik değil) |
| UI-7 | Canlı yayın WebSocket; olmazsa `/api/live` polling. | 🟡 |
| UI-8 | Ayarlar → Kayıt & Disk'te sürüm ve veri klasörü görünür (v7). | 🟡 |
| KAY-1 | CSV kaydı saatlik dosyalar (`records/kayit_YYYYMMDD_HH.csv`), aralık ayarlı. | ✅ |
| KAY-2 | Disk temizliği: yaş (7 gün) ve toplam boyut (500 MB) sınırı, en eskiden silme; açık dosyalar korunur; elle tetikleme. | ✅ |
| KAY-3 | Sistem logu dönen dosya (10 MB × 5). | ✅ |

---

## 3. Windows paketleme ve kurulum isterleri (v7.0, v8.0'da değişti)

> **v8.0 (2026-12-01):** Test tezgâhı PC'leri IT tarafından kısıtlı, kullanıcıların yönetici yetkisi yok.
> Bu yüzden kurulum **yöneticisiz, kullanıcı başına** yapıldı (§3.5 Y-1..Y-5): Windows servisi (S-*),
> güvenlik duvarı kuralı (E-1) ve ProgramData (V-1) kaldırıldı. Aşağıdaki eski isterler geçmiş için
> tutuluyor; ❌ olanlar artık geçerli değil.

Kullanıcının Bench Monitor'da uyguladığı ve doğruladığı genel isterler, bu proje için şu değerlerle
uygulandı: `<UYGULAMA>` = **KompresorIzleme**, `<SERVİS>` = **KompresorIzleme**, `<PORT>` = **8990**,
ortam değişkenleri `KOMPRESOR_IZLEME_PORT`, `KOMPRESOR_IZLEME_DATA`.
Araçlar: PyInstaller (exe), Inno Setup 6 (kurulum), GitHub Actions (otomatik derleme ve yayın).
NSSM v8'de çıkarıldı.
Uygulamanın ayrıntısı: `docs/WINDOWS_PAKETLEME.md`.

### 3.1 Kurulum dosyası

| No | İster | Kabul ölçütü | Durum |
|---|---|---|---|
| K-1 | Tek dosya: kullanıcı yalnız `kur.exe`'yi çift tıklar; hedef PC'de Python vb. gerekmez. | Python'suz temiz Win 10/11 x64'te kurulur ve açılır. | 🧪 (CI runner temiz PC değildir; temiz PC'de elle denenmeli 🟡) |
| K-2 | ~~Yönetici yetkisiyle çalışır (UAC).~~ → yerini Y-1 aldı | | ❌ |
| K-3 | Klasör seçme sayfası yok. Konum v8'den beri `%LOCALAPPDATA%\Programs\KompresorIzleme` (Y-2). | | ✅ ayar · 🧪 konum |
| K-4 | Sihirbaz portu bir kez sorar; varsayılan 8990 yazılı; İleri–İleri geçilebilir. | Geçersizde (sayı değil, 1–65535 dışı) uyarır, ilerlemez. | 🟡 (elle) |
| K-5 | Güncellemede önceki port hazır gelir. | Port değiştirmek için kurulumu tekrar çalıştırmak yeter. | 🧪 |
| K-6 | Sessiz kurulum: `kur.exe /SILENT /PORT=9000`. | Sihirbazsız, verilen portla kurulur. Geçersiz `/PORT` → kurulum başlamaz (çıkış kodu ≠ 0). | 🧪 |
| K-7 | Kurulum dili Türkçe (`Turkish.isl`). | | ✅ (kur.iss testi) |
| K-8 | Masaüstü ve Başlat menüsüne kısayol. v8: kısayol exe'yi `--port <port>` ile çalıştırır; uygulama kapalıysa başlatır, açıksa yalnız paneli açar (Y-5). | Kısayol seçilen portu kullanır. | 🧪 masaüstü · 🟡 Başlat |
| K-9 | Kurulum sonunda "Paneli tarayıcıda aç". | Sessiz kurulumda açılmaz. | 🟡 |

### 3.2 Windows servisi (❌ v8.0'da kaldırıldı — servis kurmak yönetici ister; yerine Y-4)

| No | İster | Kabul ölçütü | Durum |
|---|---|---|---|
| S-1 | Windows servisi; pencere/konsol yok. | `services.msc`'de `KompresorIzleme`. | ❌ |
| S-2 | Oturum açılmadan otomatik başlar. | Başlangıç: Otomatik; hesap: LocalSystem. | ❌ |
| S-3 | Uygulama çökerse/kapanırsa 5 sn sonra kendiliğinden başlar. | Görev Yöneticisi'nden öldürülünce birkaç sn'de geri gelir. | ❌ |
| S-4 | NSSM çökerse Windows yeniden başlatır. | `sc failure KompresorIzleme reset= 86400 actions= restart/5000/restart/5000/restart/30000` | ❌ |
| S-5 | Durdurmak/kaldırmak yönetici ister. | Normal kullanıcı servisi durduramaz. | ❌ |
| S-6 | Elle durdur/başlat. | `net stop/start KompresorIzleme` (yönetici). | ❌ |
| S-7 | Port ortam değişkeniyle (`KOMPRESOR_IZLEME_PORT`) veya v8'den beri `--port` argümanıyla verilir; geçersizse varsayılan. | Geçersiz → 8990; `--port` ortam değişkenini ezer. | ✅ kod · 🧪 exe |

### 3.3 Veri

| No | İster | Kabul ölçütü | Durum |
|---|---|---|---|
| V-1 | Ayar/kayıt program klasöründe değil, veri klasöründe. v8: `%LOCALAPPDATA%\KompresorIzleme` (v7'de `C:\ProgramData\KompresorIzleme` idi). | `_MEIPASS`'a yazılmaz; yeniden başlatmada ayarlar kaybolmaz. | ✅ kod · 🧪 exe |
| V-2 | Veri yolu `KOMPRESOR_IZLEME_DATA` ile değiştirilebilir. | Testlerde geçici klasör kullanılabilir. | ✅ |

### 3.4 Bu projede isterlere ek olarak yapılanlar

| No | Ek | Gerekçe |
|---|---|---|
| E-1 | ❌ v8: güvenlik duvarı kuralı eklenmez (yönetici ister). Diğer PC'lerden erişim için Windows ilk açılışta izin sorabilir; IT engellediyse panel yalnız o PC'den açılır. | C-4 artık IT'ye bağlı. |
| E-2 | Kurulum sonunda TwinCAT ADS (`TcAdsDll.dll`) yoksa bilgi verir (sessizde yalnız loga). | pyads Windows'ta bu DLL olmadan PLC'ye bağlanamaz; K-1 ile çelişen tek dış bağımlılık. |
| E-3 | Kurulum uygulamayı başlatıp `/healthz` yanıtını 45 sn bekler; yanıt yoksa uyarır. | Port çakışması gibi sorunları kurulumda görmek. |
| E-4 | Güncellemede eski `_internal` klasörü silinir. | Eski sürüm modül kalıntıları kalmasın. |
| E-5 | Kaldırmada veri klasörü (`%LOCALAPPDATA%\KompresorIzleme`) **silinmez**. | Ayar, harita ve kayıtlar korunur. |
| E-6 | ❌ v8: `service.log` yok. Konsolsuz exe'nin yakalanmamış hata çıktısı `logs\console.log`'a gider; uygulama logu `system.log`. | Hata ayıklanabilsin. |
| E-7 | `/healthz` uygulama adı (`app`) ve sürüm döner; `/api/state` → `app` (sürüm, veri klasörü). | Sahada hangi sürümün kurulu olduğunu görmek. |
| E-8 | ❌ v8: NSSM yok; güncelleme/kaldırmada süreç `taskkill /F` ile kapatılır. CSV saatlik dosyalara yazıldığından en çok son satırlar etkilenir. | |

### 3.5 Yöneticisiz kurulum (v8.0 isteği, 2026-12-01)

| No | İster | Kabul ölçütü | Durum |
|---|---|---|---|
| Y-1 | `kur.exe` **yönetici yetkisi istemez**; UAC penceresi çıkmaz. Makine geneline (HKLM, Program Files, ProgramData, servis, güvenlik duvarı) yazmaz. | `PrivilegesRequired=lowest`; Inno logunda `Administrative install mode: No`. | ✅ kur.iss testi · 🧪 log · 🟡 gerçek kısıtlı PC'de elle |
| Y-2 | Program `%LOCALAPPDATA%\Programs\KompresorIzleme`, veri `%LOCALAPPDATA%\KompresorIzleme`. | | ✅ kod · 🧪 |
| Y-3 | Exe pencere/konsol açmaz (PyInstaller `console=False`). | | 🟡 |
| Y-4 | Windows oturumu açılınca tarayıcı açmadan arka planda başlar (kullanıcının Başlangıç klasöründe `--background` kısayolu). Servis olmadığından **oturum açılmadan çalışmaz** ve çökünce kendiliğinden yeniden başlamaz. | Başlangıç kısayolu uygulamayı başlatır. | 🧪 |
| Y-5 | Tek kopya: aynı portta zaten çalışıyorsa yeni kopya başlamaz, yalnız panel açılır. | İkinci exe hemen 0 ile çıkar. | ✅ (`tests/test_app_info.py`) · 🧪 exe |
| Y-6 | **Taşınabilir zip** (kurulumsuz): zip'i aç, `KompresorIzleme.exe`'yi çalıştır. | Release'te `KompresorIzleme-tasinabilir.zip`. | 🧪 derleme |

Bilinen sınırlar: kod imzası olmayan exe'yi IT'nin AppLocker/SmartScreen kuralları engelleyebilir (meşru
aşma yolu yok; IT'den istisna istenir). Gerçek PLC için gereken TwinCAT ADS kurulumu yönetici ister;
tezgâh PC'sinde kurulu olduğu varsayılır.

### 3.6 GitHub: derleme, indirme, dal düzeni (v8.0 isteği, 2026-12-01)

| No | İster | Kabul ölçütü | Durum |
|---|---|---|---|
| G-1 | `.exe` GitHub'da üretilir; **telefondan ve tarayıcıdan girişsiz indirilebilir**. | `main`'e her başarılı derlemede `son-surum` Release'i güncellenir; sabit adres `…/releases/latest/download/kur.exe` (ve `…/KompresorIzleme-tasinabilir.zip`). | 🧪 |
| G-2 | Değişiklikler hep `main`'de olur. AI `claude/*` dalına iter; CI geçerse dal **otomatik `main`'e merge** edilir. `.github/workflows` değiştiren commit'leri GitHub otomatik merge'e izin vermez; onları AI doğrudan `main`'e iter (kullanıcı izni var). | | 🧪 |
| G-3 | Kodu etkileyen her istek bu belgeye işlenir ve tüm AI araçları bunu otomatik okur (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.github/copilot-instructions.md`, `.cursor/rules/`). CI, kod değişip bu belge değişmezse uyarır. | | ✅ belgeler · 🧪 CI uyarısı |

---

## 4. Devir isterleri (v7.0 isteği)

| No | İster | Durum |
|---|---|---|
| D-1 | Proje GitHub'a ve Claude Code'a taşınabilir halde olmalı; arkadaş fork edip kaldığı yerden sağlıklı devam edebilmeli. | ✅ belgeler hazır · GitHub'a itme kullanıcıda |
| D-2 | `README.md` **insanlar için**: proje ne yapar, içinde ne var — insan seviyesinde. | ✅ |
| D-3 | `CLAUDE.md` ve diğer yardımcı belgeler **AI'lar için**: işi eksiksiz anlayıp devam edebilsinler. | ✅ (`CLAUDE.md`, `AGENTS.md`, `docs/*`) |
| D-4 | Kullanıcının bugüne kadarki istekleri, kişisel prompt dili yerine AI'ın anlayacağı şekilde düzenlenip konmalı. | ✅ (bu belge) |
| D-5 | **`CODE` kuralı:** Claude Code'da mesaj `CODE` ile başlarsa kod yazılır; başlamazsa yalnız soru-cevap. Hem AI belgelerinde hem README'de yazmalı. | ✅ |

---

## 5. Kullanıcı tercihleri (AI davranışı)

- Kısa, net cevap; uzun açıklama hikâyesi istemiyor.
- Formüller LaTeX ile (render edilen matematik), düz metin denklem değil.
- Türkçe.
- Doğrulanmamış iddia istemiyor: bir önceki AI test etmeden "çalışıyor" dediği ve gereksiz belge
  yığdığı için "hiçbir dediğimi yapmamışsın" tepkisi verdi.

---

## 6. Kullanıcının verdiği girdiler

| Girdi | Nerede | Not |
|---|---|---|
| Çalışan pyads ADS notification örneği | Metni saklanmadı | Esas alınan noktalar: `pyads.Connection(...).open()`, `NotificationAttrib(length, trans_mode=ADSTRANS_SERVERONCHA, max_delay, cycle_time)`, `add_device_notification(sembol, attr, callback)`, callback'te `parse_notification`, kapanışta `del_device_notification`. `plc_handler.py` bu akışı kullanır. |
| 84 sütunlu STAGE tablo haritası (5.6 bar, 130 °C tasarım) | `samples/ornek_stage_tablo.txt` | Kullanıcının gerçek harita örneği; testler bu dosyaya dayanır, değiştirme. |
| Windows paketleme isterleri (Bench Monitor) | §3 | Genel şablon; bu projeye değerleri yerleştirilmiş hali §3'tedir. |

---

## 7. Açık sorular

| No | Soru | Etkisi |
|---|---|---|
| S-1 | Örnek haritanın son 7 sütunundaki (RPM 51000 → 102000, her noktada farklı) seri **tasarım/çalışma hattı** mı, yoksa **gerçek surge noktaları** mı? | Surge noktalarıysa surge çizgisi bu seriden alınmalı (`map_parser.TableMap.build`). Şu an çalışma hattı varsayılıyor. |
| S-2 | Sahadaki gerçek PLC sembol adları, tipleri ve birimleri | `storage_manager.default_config()` örnek semboller içerir (`MAIN.fMassFlow1` …); sahada arayüzden girilecek. |
| S-3 | ~~Güvenlik duvarı kuralı hangi ağ profillerinde olmalı?~~ v8'de kural yok; diğer PC'lerden erişim IT'nin güvenlik duvarı ayarına bağlı. | Kapandı (v8). |

---

## 8. İstek günlüğü

Kodu etkileyen her kullanıcı isteği buraya **tarih + özet + ilgili ister numaraları** ile eklenir
(en yeni en altta). Kural: `CLAUDE.md` §0.1. Eski istekler (v1–v7) §2–§4'te toplu halde.

| Tarih | İstek (kullanıcının sözleriyle özet) | İsterler | Sürüm |
|---|---|---|---|
| 2026-12-01 | GitHub'da `.exe` yapılsın; telefon uygulamasından ve tarayıcıdan indirilebilsin. | G-1 | 8.0.0 |
| 2026-12-01 | Değişiklikler hep `main`'de olsun ya da her değişiklikten sonra otomatik merge olsun. | G-2 | 8.0.0 |
| 2026-12-01 | PC'ler IT tarafından kısıtlı; `.exe`'nin kurulması ve çalışması admin yetkisine takılmasın. | Y-1..Y-6 (K-2, S-*, E-1, V-1 değişti) | 8.0.0 |
| 2026-12-01 | Kodu etkileyen her istek GitHub'da bir belgede olsun ve bu belge projede çalışan her AI'ı otomatik bilgilendirsin. | G-3 | 8.0.0 |
