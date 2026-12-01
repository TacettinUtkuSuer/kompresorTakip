# CLAUDE.md — AI asistanları için çalışma talimatı

Bu dosyayı Claude Code her oturumun başında otomatik okur. Başka AI araçları için `AGENTS.md`
buraya yönlendirir. Bu dosya insanlara yönelik değildir; insanlar için `README.md` vardır.

---

## 0. EN ÖNEMLİ KURAL: `CODE` öneki

Kullanıcının mesajının **ilk kelimesi `CODE` ise** uygulama moduna geç. Değilse soru-cevap modunda kal.

| Mod | Ne zaman | Yapabileceklerin | Yapamayacakların |
|---|---|---|---|
| **Soru-cevap** (varsayılan) | Mesaj `CODE` ile başlamıyor | Dosya okumak, kod aramak, testleri çalıştırmak, açıklamak, plan ve seçenek sunmak, soru sormak | Dosya oluşturmak, düzenlemek veya silmek; commit, push, paket kurulumu; kullanıcının makinesinde/sistem ayarlarında değişiklik |
| **Uygulama** | Mesaj `CODE` ile başlıyor (büyük harf; `CODE:` veya `CODE -` de olur) | Mesajdaki işi baştan sona uygulamak: kod, test, belge güncellemesi | Mesajda istenmeyen büyük kapsam genişletmeleri |

Kurallar:
- Soru-cevap modunda kod değişikliği gerektiren bir öneri yaparsan sonuna tek satır ekle:
  *"Uygulamamı istersen mesajı `CODE` ile başlat."*
- "Şunu düzelt", "ekle" gibi emir cümleleri de `CODE` yoksa soru-cevaptır: ne yapacağını anlat, uygulama.
- `CODE` önekinin geçerliliği yalnız o mesaj içindir; sonraki mesaj yine `CODE` ile başlamalıdır.
- Uygulama modunda bitince: hangi dosyalar değişti, hangi testler koşuldu ve sonuçları (gerçekten
  koşulduysa) kısaca yaz. **Çalıştırmadığın bir şeyi "çalışıyor/doğrulandı" diye yazma.**

---

## 1. Proje ne?

**Kompresör Harita İzleme** — Beckhoff TwinCAT PLC'den `pyads` ile canlı veri okuyup bir test
tezgâhındaki kompresörün çalışma noktasını kompresör haritası üzerinde gösteren, Surge/Choke'a
yaklaşınca uyaran web paneli. FastAPI + uvicorn arka uç, saf JS + Plotly.js ön uç.
Hedef ortam: test tezgâhındaki **Windows 10/11 PC**; Docker/WSL kullanılamaz. Uygulama
`kur.exe` ile **Windows servisi** olarak kurulur (NSSM), panel tarayıcıdan açılır.

- Proje sahibi: Utku (mühendis; Python/Android geliştirir). Proje bir arkadaşına fork ile devredilecek.
- Arayüz dili, kod yorumları, log ve hata mesajları **Türkçe**. Değişkenler/fonksiyonlar İngilizce.
- Kullanıcı tercihleri: **kısa ve net cevap**, uzun hikâye yok. Formüller **LaTeX** ile yazılır
  (Markdown'da `$...$` / `$$...$$`). Türkçe yanıt ver.

Ayrıntılı bağlam: `docs/ISTERLER.md` (tüm isterler ve geçmişi), `docs/MIMARI.md` (veri akışı),
`docs/DURUM.md` (neler doğrulandı, ne açık, sıradaki iş), `docs/WINDOWS_PAKETLEME.md` (kurulum).

---

## 2. Komutlar

```bash
# Testler (her değişiklikten sonra)
python -m pytest -q tests
# pytest yoksa:  python tests/test_core.py && python tests/test_plc.py && python tests/test_app_info.py

# Kaynak koddan çalıştır (simülasyon modu varsayılan açıktır; PLC gerekmez)
pip install -r requirements.txt
python run_server.py                     # http://localhost:8990 , veri: ./data
KOMPRESOR_IZLEME_PORT=9000 KOMPRESOR_IZLEME_DATA=/tmp/kiz python run_server.py

# Windows kurulum dosyası (yalnız Windows'ta; Python 3.11 + Inno Setup 6 gerekir)
powershell -ExecutionPolicy Bypass -File packaging\build.ps1      # -> Output\kur.exe
powershell -File packaging\smoke_exe.ps1                           # exe duman testi
# smoke_installer.ps1 GERÇEK sisteme kurar/kaldırır: yalnız CI'da veya bilerek çalıştır.
```

CI: `.github/workflows/windows-build.yml` her push'ta testleri, exe'yi, kurulumu ve kurulum
duman testini çalıştırır; `v*` etiketinde `kur.exe`'yi Release'e koyar.

---

## 3. Dosya haritası

| Dosya | Sorumluluk |
|---|---|
| `app_info.py` | **Tek kaynak**: uygulama adı, servis adı, sürüm, varsayılan port, ortam değişkeni adları, `resource_dir()`, `data_dir()`, `server_port()` |
| `run_server.py` | Giriş noktası (exe bundan üretilir): akışları UTF-8 yapar, log kurar, uvicorn'u **tek worker** başlatır |
| `main.py` | FastAPI uygulaması, `Runtime` (canlı döngü, retention döngüsü), `PlotRuntime` (plot başına hesap zinciri), REST + WebSocket |
| `plc_handler.py` | pyads okuyucu thread: ADS abonelik (notification) veya polling, heartbeat, yeniden bağlanma, simülatör |
| `map_parser.py` | Harita okuma: tablo (STAGE satırları) ve blok formatı → `CompressorMap` (hız çizgileri, surge/choke, kontur) |
| `thermo.py` | Statik→total dönüşümü (Mach), PR TT / PR TS, düzeltilmiş debi |
| `density_engine.py` | Yoğunluk: `plc` / `manual` / `lut` (1-D, 2-D) / `ideal` |
| `alarm_manager.py` | Surge/choke marjı, histerezisli alarm durum makinesi, olay geçmişi |
| `unit_converter.py` | Birim dönüşümleri ve birim kataloğu |
| `storage_manager.py` | Varsayılan config, atomik dosya saklama (config, preset, harita, LUT) |
| `log_rotator.py` | Log kurulumu, saatlik CSV kaydı, yaş/boyut temelli disk temizliği |
| `figure_export.py` | Sunucu tarafı Plotly figürü + Kaleido PNG |
| `static/` | `index.html`, `app.js` (tek IIFE, durum `S`), `style.css` |
| `samples/` | Örnek haritalar/LUT'lar; ilk açılışta veri klasörüne kopyalanır. `ornek_stage_tablo.txt` kullanıcının gerçek harita örneğidir |
| `packaging/` | `kompresor_izleme.spec` (PyInstaller), `kur.iss` (Inno Setup), `build.ps1`, `get_nssm.ps1`, `smoke_*.ps1` |
| `tests/` | `test_core.py`, `test_plc.py` (sahte pyads), `test_app_info.py` (yol/port + kur.iss tutarlılığı) |
| `Dockerfile`, `docker-compose.yml` | Linux için alternatif dağıtım (birincil hedef değil) |

---

## 4. Bozulmaması gereken kurallar (değişmezler)

1. **Tek worker.** PLC thread'i, alarm durumu ve canlı mesaj süreç içinde tutulur. `--workers` > 1 yasak.
2. **Program klasörüne yazma yok.** Yazılan her şey `app_info.data_dir()` altına gider
   (exe'de `C:\ProgramData\KompresorIzleme`). `resource_dir()` (exe'de `_MEIPASS`) salt okunurdur.
3. **`app_info.py` ↔ `packaging/kur.iss` senkron.** Ad, servis adı, port, ortam değişkeni veya
   sürüm değişirse ikisini birlikte değiştir; `tests/test_app_info.py` bunu denetler.
   Sürüm artırırken: `app_info.APP_VERSION` + `kur.iss` içindeki varsayılan `AppVersion` + `CHANGELOG.md`.
4. **`kur.iss` içindeki `AppId` GUID'i asla değiştirme** (güncelleme ve "önceki port" bununla bulunur).
   Servis adını değiştirmek eski servisi yetim bırakır; gerekiyorsa göç adımı yaz.
5. **Atomik yazım.** Kalıcı dosyalar `StorageManager._atomic_write` ile (geçici dosya + `os.replace`).
6. **İç birimler SI.** Basınç Pa (mutlak), debi kg/s veya m³/s, yoğunluk kg/m³, sıcaklık K
   (kanal birimi °C olabilir, `to_kelvin` ile çevrilir). Görüntü birimine yalnız sınırda çevrilir.
7. **Arayüz internetsiz çalışır.** `plotly.min.js` Python `plotly` paketinden `/vendor/plotly.min.js`
   ile servis edilir; CDN ekleme.
8. **Canlı akışta Plotly'yi yeniden çizme.** Taban harita yalnız geometri sürümü değişince
   (`geom_version`) çizilir; çalışma noktası "yılanı" ayrı `<canvas>` katmanına çizilir. Açılır
   listelerin yavaşlaması bu kuralın ihlalinden kaynaklanmıştı.
9. **Hatalı PLC sembolü diğer kanalları durdurmaz** (`channel_errors`). Bu davranışı koru.
10. **`.ps1` ve `.iss` dosyaları UTF-8 BOM'lu** kaydedilir (Windows PowerShell 5.1 ve Inno Setup
    Türkçe karakterleri ancak böyle doğru okur). PyInstaller **onedir** kalmalı (onefile değil).
11. Yeni ağır bağımlılık ekleme; eklersen `requirements.txt`, spec'teki `hiddenimports` ve
    `smoke_exe.ps1` denetimlerini birlikte düşün.
12. Basınç kanalları **mutlak** basınçtır (gauge ise kanal ofsetine atmosfer eklenir).

---

## 5. Değişiklik yaparken kontrol listesi (uygulama modunda)

1. İlgili modülü ve testini oku; `docs/MIMARI.md`'deki veri akışını bozmadığından emin ol.
2. Davranış değişikliği → test ekle/güncelle (`tests/`). Saf mantığı FastAPI'den bağımsız tut ki test edilebilsin.
3. `python -m pytest -q tests` çalıştır; sonucu dürüstçe raporla.
4. Kullanıcıya görünen davranış değiştiyse `README.md`'yi, isterlerle ilgiliyse `docs/ISTERLER.md`
   durum sütununu, her zaman `docs/DURUM.md` ve `CHANGELOG.md`'yi güncelle.
5. Paketlemeyi etkileyen değişiklik (yeni veri dosyası, yeni dinamik import, yeni ortam değişkeni)
   → `packaging/kompresor_izleme.spec`, `kur.iss`, `smoke_exe.ps1` gözden geçir.
6. Windows'a özgü bir şeyi Linux'ta doğrulayamazsın: "CI'da doğrulanacak" diye belirt.

---

## 6. Bilinen tuzaklar

- **pyads Windows'ta `TcAdsDll.dll` ister** (TwinCAT ADS router). Yoksa `pyads` import'u başarısız
  olur, `plc_handler.pyads = None` kalır ve yalnız simülasyon çalışır. Bu bilinçli bir davranıştır.
  Windows'ta route TwinCAT tarafında eklenir; `local_ams_net_id` / `set_local_address` yalnız Linux'ta anlamlıdır.
- Kaleido 0.2.1 bazı Windows kurulumlarında takılabilir; `/api/export` 90 sn zaman aşımıyla korunur.
- NSSM servisi `LocalSystem` ile çalışır; ağ paylaşımlarına (UNC) erişemez. Veri yolunu ağ sürücüsü yapma.
- Servis stdout/stderr'i `C:\ProgramData\KompresorIzleme\logs\service.log`; uygulama logu `system.log`.
- Tarayıcı WebAudio'yu ilk kullanıcı tıklamasına kadar engeller; ses butonu bunu gösterir.
- Tablo haritada RPM'i her noktada değişen tekil seri (örnek haritanın son 7 sütunu) surge/choke
  hesabına **katılmaz**, kesikli seri olarak çizilir. Bunun anlamı kullanıcıya soruldu, **yanıt bekleniyor**
  (`docs/DURUM.md` → Açık sorular).

---

## 7. Geçmişten ders

Önceki bir oturumda AI, test etmediği şeyleri "çalışıyor / < 50 ms / 60 fps" diye raporladı ve
gereksiz, birbirini tekrar eden belge dosyaları üretti; kullanıcı haklı olarak tepki gösterdi.
Bu yüzden: ölçmediğin sayıyı yazma, çalıştırmadığın testi geçti sayma, istenmeyen belge üretme,
kısa yaz.
