# Değişiklik günlüğü

## 7.0.0 — 2026-12-01
- **Windows tek-dosya kurulum:** `kur.exe` (Inno Setup 6, Türkçe), Python gerektirmez; uygulama
  NSSM ile **Windows servisi** olarak kurulur (otomatik başlar, çökünce 5 sn'de yeniden başlar).
- Port kurulumda sorulur (varsayılan **8990**), `KOMPRESOR_IZLEME_PORT` ile servise verilir; sessiz kurulum `/PORT=`.
- Veri `C:\ProgramData\KompresorIzleme` altında (`KOMPRESOR_IZLEME_DATA` ile değiştirilebilir); kaldırmada korunur.
- Yeni: `app_info.py` (ad/sürüm/yol/port tek kaynak), `run_server.py` (giriş noktası), `packaging/`
  (PyInstaller spec, kur.iss, build ve duman testi betikleri), GitHub Actions derleme + release.
- Güvenlik duvarı kuralı, kurulum sonunda panel sağlık kontrolü, TwinCAT ADS uyarısı.
- `/healthz` sürüm döner; Ayarlar → Kayıt & Disk'te sürüm ve veri klasörü görünür.
- PNG export'a 90 sn zaman aşımı.
- Devir belgeleri: `README.md` (insanlar), `CLAUDE.md` + `AGENTS.md` + `docs/` (AI'lar), `CODE` kuralı.

## 6.1
- Tablo formatlı (STAGE satırları) harita; eksen/kontur seçimi; tasarım giriş koşullarının çıkarımı.
- Statik → total dönüşümü (Mach), PR TT / PR TS, düzeltilmiş debi; yoğunlukta ideal gaz modu.
- ADS abonelik (notification) okuma modu, heartbeat, kanal bazlı hata.
- Çalışma noktası canvas katmanına taşındı (açılır listelerdeki yavaşlık giderildi), haritayı izleyen simülatör.

## 6.0 ve öncesi
- pyads polling, blok formatlı haritalar, surge/choke erken uyarı, yoğunluk motoru (manuel/PLC/LUT),
  eksen kilidi, CSV kaydı ve disk temizliği, preset'ler, Kaleido PNG, Docker dağıtımı.
  (Ayrıntılı geçmiş kayıtları bulunmuyor.)
