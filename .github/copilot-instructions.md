# Copilot talimatları

Bu depoda çalışan tüm AI araçları için talimatların tamamı **[CLAUDE.md](../CLAUDE.md)** dosyasındadır; işe başlamadan önce onu oku.

Özet (ayrıntısı ve kesin hali CLAUDE.md'de):
- Kullanıcının mesajı **`CODE`** kelimesiyle başlamıyorsa dosya değiştirme; yalnız açıkla, öner, soru sor.
- Kodu etkileyen **her kullanıcı isteğini** `docs/ISTERLER.md` §8 "İstek günlüğü"ne ve ilgili ister tablosuna işle.
- Kurulum **yönetici yetkisi gerektirmemeli** (IT kısıtlı PC'ler); servis, HKLM, Program Files, ProgramData ekleme.
- Değişiklikler `main`'e gider (AI dalı CI geçince otomatik merge edilir).
- Testleri çalıştır (`python -m pytest -q tests`), sonucu dürüst raporla; ölçmediğini yazma. Türkçe, kısa yanıt.

Bağlam belgeleri: `docs/ISTERLER.md`, `docs/MIMARI.md`, `docs/DURUM.md`, `docs/WINDOWS_PAKETLEME.md`.
