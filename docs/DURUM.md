# Proje durumu — kaldığımız yer

**Sürüm:** 8.0.0 · **Son güncelleme:** 2026-12-01 · Bu belgeyi her anlamlı değişiklikten sonra güncelle.

## 1. Özet

Uygulama (v6.1) işlevsel olarak tamam: tablo/blok harita, statik→total dönüşümü, ADS abonelik,
alarm, kayıt, disk temizliği. v7.0'da Windows kurulum ve devir belgeleri eklendi. v8.0'da kurulum
**yöneticisiz, kullanıcı başına** yapıldı (servis/NSSM kaldırıldı), taşınabilir zip, GitHub'da
otomatik Release (`son-surum`) ve `claude/*` → `main` otomatik merge eklendi.
Kod GitHub'da (`main`). v7'nin ilk CI koşusu `kur.iss` derleme hatasıyla (`GetTickCount`) kırılmıştı;
v8'de düzeltildi, sonucu Actions'ta.

## 2. Ne nerede doğrulandı

| Konu | Doğrulama | Sonuç |
|---|---|---|
| Birim dönüşümleri, harita ayrıştırma (blok + tablo), tasarım koşulu, alarm/histerezis, yoğunluk modları, statik→total, CSV, retention, preset | `tests/test_core.py` (Linux) | Geçti |
| ADS abonelik akışı (abone ol, bildirim, ölçek, hatalı sembol, kopma → yeniden abonelik), haritayı izleyen simülatör | `tests/test_plc.py`, **sahte pyads** (Linux) | Geçti |
| Port/veri klasörü kuralları, `kur.iss` ↔ `app_info.py` tutarlılığı | `tests/test_app_info.py` (Linux) | Geçti |
| `main.Runtime` açılışı, simülasyonla `tick()`, `/api/state` ve `/healthz` içeriği, veri klasörüne yazım | FastAPI taklit modülüyle elle (Linux) | Geçti |
| Yöneticisizlik kuralları (`PrivilegesRequired=lowest`, makine geneline yazım yok), BOM, `run_server` argümanları, tek kopya | `tests/test_app_info.py` (Linux) | Geçti |
| Tek kopya: aynı portta ikinci başlatma hemen çıkar | Kaynak koddan elle (Linux) | Geçti |
| Exe derleme, konsolsuz exe, `--port`, tek kopya, plotly.min.js'in exe içinden servisi | `packaging/smoke_exe.ps1` (Windows CI, 2026-12-01) | Geçti |
| `kur.exe` yöneticisiz kurulum, Başlangıç kısayolu, güncelleme, kaldırma | `packaging/smoke_installer.ps1` (Windows CI; runner yönetici ama Inno logunda yönetici kipi olmadığı denetlenir) | Geçti (CI, 2026-12-01, commit 121a8cc) |
| Otomatik merge, `son-surum` Release'i | GitHub Actions (2026-12-01) | Geçti: `claude/*` → `main` ileri sarıldı, Release'e kur.exe + zip yüklendi |
| Gerçekten yetkisiz (IT kısıtlı) kullanıcıyla kurulum | — | **Hiç denenmedi** |
| Gerçek TwinCAT PLC ile bağlantı | — | **Hiç denenmedi** |
| Arayüz: açılır liste hızı, canvas yılan, ses, eksen kilidi | — | Gerçek tarayıcıda ölçülmedi |
| Kaleido PNG export (Windows) | smoke_exe'de kritik olmayan adım | Aralıklı: bir CI koşusunda geçti, iki koşuda 90 sn zaman aşımına düştü. Takılınca sunucuyu kilitleme hatası düzeltildi (artık 504 döner, sunucu çalışmaya devam eder); takılmanın kendisi çözülmedi |

## 3. Sıradaki işler (öncelik sırasıyla)

1. **Actions'ı izle.** Kırmızıysa `ci-logs` artifact'ındaki kurulum logu, `console.log` ve
   `system.log`'a bak. Olası sorunlar: PyInstaller gizli import eksikliği (konsolsuz exe sessizce
   kapanır → `console.log`), Kaleido, Inno log satırı biçimi (`smoke_installer.ps1` Y-1 denetimi).
2. `kur.exe`'yi **IT kısıtlı, yönetici olmayan bir kullanıcıyla** tezgâh PC'sinde dene (Y-1, Y-3, Y-4,
   K-4, K-8 Başlat menüsü, K-9); diğer PC'den erişimi (güvenlik duvarı) kontrol et.
3. TwinCAT ADS kurulu PC'de gerçek PLC'ye bağlan: route ekle, sembolleri gir, abonelik modunu dene
   (`docs/WINDOWS_PAKETLEME.md` → PLC bağlantısı).
4. Açık soru S-1'i kullanıcıyla netleştir (aşağıda); gerekiyorsa surge çizgisi kaynağını değiştir.
5. Gerçek tarayıcıda arayüz kontrolü (açılır listeler, alarm sesi, iki panel).

## 4. Açık sorular

- **S-1:** Örnek haritanın son 7 sütunu (RPM 51000→102000, her noktada farklı) çalışma/tasarım hattı
  mı, gerçek surge noktaları mı? Şu an çalışma hattı kabul ediliyor (surge/choke'a katılmıyor).
- **S-2:** Sahadaki gerçek PLC sembol adları/tipleri/birimleri.
- ~~S-3~~: v8'de güvenlik duvarı kuralı yok; kapandı.

## 5. Bilinen sınırlar

- Gerçek PLC için hedef PC'de **TwinCAT ADS** (`TcAdsDll.dll`) gerekir; yoksa yalnız simülasyon.
- Servis olmadığından uygulama yalnız kullanıcı oturumu açıkken çalışır, çökünce kendiliğinden dönmez.
- Diğer PC'lerden erişim Windows güvenlik duvarına (IT) bağlı; kurulum kural ekleyemez.
- Kurulumda seçilen portun başka programca kullanılıp kullanılmadığı önceden denetlenmez; kurulum
  sonunda panel yanıt vermezse uyarı verir.
- `kur.exe` kod imzasız; Windows SmartScreen "tanınmayan yayımcı" uyarısı gösterebilir.
- Kaleido (PNG export) kendi Chromium'unu getirdiği için kurulum dosyasını belirgin büyütür
  (boyut henüz ölçülmedi; ilk CI çıktısında `build.ps1` yazdırır). Windows'ta takılırsa istek 90 sn'de 504 döner.
  Gerekmezse spec'ten çıkarılabilir; arayüzdeki Plotly araç çubuğu da tarayıcıda PNG indirebilir (ama yılan canvas katmanı o görüntüye girmez).

## 6. Sürüm geçmişi

Ayrıntı `CHANGELOG.md`'de.
