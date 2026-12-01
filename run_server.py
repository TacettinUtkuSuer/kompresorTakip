"""
run_server.py
Uygulamanın giriş noktası. PyInstaller exe'si (KompresorIzleme.exe) bu dosyadan üretilir;
Windows'ta NSSM bu exe'yi servis olarak çalıştırır.

Kaynak koddan çalıştırma:   python run_server.py
Port / veri klasörü / dinlenen adres ortam değişkenleriyle verilir (bkz. app_info.py):
    KOMPRESOR_IZLEME_PORT   (varsayılan 8990; geçersizse varsayılana düşer)
    KOMPRESOR_IZLEME_DATA   (varsayılan: paketli exe'de %ProgramData%\\KompresorIzleme, kaynakta ./data)
    KOMPRESOR_IZLEME_HOST   (varsayılan 0.0.0.0)
"""
from __future__ import annotations

import logging
import os
import sys


def _fix_std_streams():
    """Servis altında stdout/stderr dosyaya yönlenir; Windows kod sayfası (cp1252/cp1254)
    Türkçe karakterlerde UnicodeEncodeError üretmesin diye UTF-8'e çevrilir.
    Pencereli (konsolsuz) derlemede akışlar None olabilir; o durumda devnull'a bağlanır."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass


def main() -> int:
    _fix_std_streams()

    import app_info
    from log_rotator import setup_logging

    data = app_info.data_dir()
    (data / "logs").mkdir(parents=True, exist_ok=True)
    setup_logging(data / "logs")
    log = logging.getLogger("run")

    port, warning = app_info.server_port()
    host = app_info.server_host()
    if warning:
        log.warning(warning)
    log.info("%s %s başlıyor: http://%s:%d  (veri: %s)", app_info.APP_DISPLAY_NAME,
             app_info.APP_VERSION, host, port, data)

    import uvicorn
    from main import app  # main.py, veri klasörünü app_info.data_dir() ile aynı kurala göre seçer

    # Tek worker zorunlu: PLC okuyucu thread'i ve canlı durum süreç içinde tutulur.
    uvicorn.run(app, host=host, port=port, workers=1, ws_ping_interval=20,
                log_config=None, log_level="info", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
