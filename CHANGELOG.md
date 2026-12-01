# Değişiklik günlüğü

## 8.0.0 — 2026-12-01
- **Yöneticisiz kurulum** (IT kısıtlı PC'ler): `kur.exe` artık UAC istemez; kullanıcı başına
  `%LOCALAPPDATA%\Programs\KompresorIzleme`'ye kurar. Veri `%LOCALAPPDATA%\KompresorIzleme`.
- **Windows servisi (NSSM) ve güvenlik duvarı kuralı kaldırıldı.** Uygulama oturum açılınca Başlangıç
  kısayoluyla arka planda başlar; exe konsolsuz (pencere açmaz).
- Exe: `--port`, `--background`; aynı portta tek kopya; çift tıklanınca panel tarayıcıda açılır.
  `/healthz` uygulama adını (`app`) da döner. Konsol çıktısı `logs\console.log`.
- **Taşınabilir zip** (kurulumsuz) eklendi.
- GitHub: `main`'deki her başarılı derleme **son-surum** Release'ini günceller (telefondan/tarayıcıdan
  girişsiz indirme: `releases/latest/download/kur.exe`); `claude/*` dalları testler geçince `main`'e
  otomatik merge edilir; kod değişip `docs/ISTERLER.md` değişmezse CI uyarır.
- `kur.iss` derleme hatası düzeltildi (`GetTickCount` Inno Setup'ta yok; ilk CI koşusu bu yüzden kırıldı).
- AI talimatları: istek günlüğü kuralı (`CLAUDE.md` §0.1, `docs/ISTERLER.md` §8); `GEMINI.md`,
  `.github/copilot-instructions.md`, `.cursor/rules/proje.mdc` eklendi.
- Satır sonları `.gitattributes`'a göre normalize edildi.
- **Hata düzeltmesi:** Kaleido (PNG export) takılınca 90 sn sonraki yeniden başlatma, takılı çağrının
  kilidini beklediği için sunucuyu tamamen kilitliyordu (`/healthz` dahil). Artık Kaleido süreç ağacı
  kilit beklemeden öldürülür (`main._restart_kaleido`, test: `test_kaleido_restart_does_not_wait_for_lock`).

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
