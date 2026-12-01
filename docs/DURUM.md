# Proje durumu — kaldığımız yer

**Sürüm:** 7.0.0 · **Son güncelleme:** 2026-12-01 · Bu belgeyi her anlamlı değişiklikten sonra güncelle.

## 1. Özet

Uygulama (v6.1) işlevsel olarak tamam: tablo/blok harita, statik→total dönüşümü, ADS abonelik,
alarm, kayıt, disk temizliği. v7.0'da Windows tek-dosya kurulum (`kur.exe`, NSSM servisi) ve devir
belgeleri eklendi. **Kod henüz GitHub'a itilmedi**; Windows derlemesi ve kurulum testi ilk push'ta
GitHub Actions'ta ilk kez koşacak.

## 2. Ne nerede doğrulandı

| Konu | Doğrulama | Sonuç |
|---|---|---|
| Birim dönüşümleri, harita ayrıştırma (blok + tablo), tasarım koşulu, alarm/histerezis, yoğunluk modları, statik→total, CSV, retention, preset | `tests/test_core.py` (Linux) | Geçti |
| ADS abonelik akışı (abone ol, bildirim, ölçek, hatalı sembol, kopma → yeniden abonelik), haritayı izleyen simülatör | `tests/test_plc.py`, **sahte pyads** (Linux) | Geçti |
| Port/veri klasörü kuralları, `kur.iss` ↔ `app_info.py` tutarlılığı | `tests/test_app_info.py` (Linux) | Geçti |
| `main.Runtime` açılışı, simülasyonla `tick()`, `/api/state` ve `/healthz` içeriği, veri klasörüne yazım | FastAPI taklit modülüyle elle (Linux) | Geçti |
| Exe derleme, exe'nin ortam değişkenleri, plotly.min.js'in exe içinden servisi | `packaging/smoke_exe.ps1` (Windows CI) | **Henüz koşmadı** |
| `kur.exe` sessiz kurulum, servis, yeniden başlama, güncelleme, kaldırma | `packaging/smoke_installer.ps1` (Windows CI) | **Henüz koşmadı** |
| Gerçek TwinCAT PLC ile bağlantı | — | **Hiç denenmedi** |
| Arayüz: açılır liste hızı, canvas yılan, ses, eksen kilidi | — | Gerçek tarayıcıda ölçülmedi |
| Kaleido PNG export (Windows) | smoke_exe'de kritik olmayan adım | **Henüz koşmadı** |

## 3. Sıradaki işler (öncelik sırasıyla)

1. **GitHub'a it, Actions'ı izle.** Kırmızıysa `ci-logs` artifact'ındaki kurulum logu ve
   `service.log` / `system.log`'a bak. Olası ilk sorunlar: PyInstaller gizli import eksikliği
   (exe açılmaz → `service.log`), NSSM indirme (nssm.cc erişimi), Kaleido.
2. `kur.exe`'yi **Python'suz temiz bir Windows PC'de** elle dene (K-1, K-4, K-8 Başlat menüsü, K-9).
3. TwinCAT ADS kurulu PC'de gerçek PLC'ye bağlan: route ekle, sembolleri gir, abonelik modunu dene
   (`docs/WINDOWS_PAKETLEME.md` → PLC bağlantısı).
4. Açık soru S-1'i kullanıcıyla netleştir (aşağıda); gerekiyorsa surge çizgisi kaynağını değiştir.
5. Gerçek tarayıcıda arayüz kontrolü (açılır listeler, alarm sesi, iki panel).

## 4. Açık sorular

- **S-1:** Örnek haritanın son 7 sütunu (RPM 51000→102000, her noktada farklı) çalışma/tasarım hattı
  mı, gerçek surge noktaları mı? Şu an çalışma hattı kabul ediliyor (surge/choke'a katılmıyor).
- **S-2:** Sahadaki gerçek PLC sembol adları/tipleri/birimleri.
- **S-3:** Güvenlik duvarı kuralı tüm ağ profillerinde açık; kısıtlanmalı mı?

## 5. Bilinen sınırlar

- Gerçek PLC için hedef PC'de **TwinCAT ADS** (`TcAdsDll.dll`) gerekir; yoksa yalnız simülasyon.
- Kurulumda seçilen portun başka programca kullanılıp kullanılmadığı önceden denetlenmez; kurulum
  sonunda panel yanıt vermezse uyarı verir.
- `kur.exe` kod imzasız; Windows SmartScreen "tanınmayan yayımcı" uyarısı gösterebilir.
- Kaleido (PNG export) kendi Chromium'unu getirdiği için kurulum dosyasını belirgin büyütür
  (boyut henüz ölçülmedi; ilk CI çıktısında `build.ps1` yazdırır). Windows'ta takılırsa istek 90 sn'de 504 döner.
  Gerekmezse spec'ten çıkarılabilir; arayüzdeki Plotly araç çubuğu da tarayıcıda PNG indirebilir (ama yılan canvas katmanı o görüntüye girmez).

## 6. Sürüm geçmişi

Ayrıntı `CHANGELOG.md`'de.
