"""
run_server.py
Uygulamanın giriş noktası. PyInstaller exe'si (KompresorIzleme.exe) bu dosyadan üretilir.
Exe konsolsuz (pencere açmadan) çalışır; yönetici yetkisi gerekmez (ister Y-1..Y-4).

Komut satırı:
    KompresorIzleme.exe                     sunucuyu başlat, hazır olunca paneli tarayıcıda aç
    KompresorIzleme.exe --port 9000         belirli portla
    KompresorIzleme.exe --background        tarayıcı açmadan (Windows oturum açılışında bu kullanılır)
Aynı portta zaten çalışan bir kopya varsa yenisi başlamaz; (--background yoksa) yalnız panel açılır.

Kaynak koddan çalıştırma:   python run_server.py      (kaynakta tarayıcı varsayılan olarak açılmaz)
Ortam değişkenleri (bkz. app_info.py); --port verilirse ortam değişkenini ezer:
    KOMPRESOR_IZLEME_PORT   (varsayılan 8990; geçersizse varsayılana düşer)
    KOMPRESOR_IZLEME_DATA   (varsayılan: paketli exe'de %LOCALAPPDATA%\\KompresorIzleme, kaynakta ./data)
    KOMPRESOR_IZLEME_HOST   (varsayılan 0.0.0.0)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
import urllib.request


def _fix_std_streams():
    """Windows kod sayfası (cp1252/cp1254) Türkçe karakterlerde UnicodeEncodeError üretmesin diye
    akışlar UTF-8'e çevrilir. Konsolsuz exe'de akışlar None olur; o durumda devnull'a bağlanır
    (sonra _redirect_console_to_log ile log klasörüne yönlendirilir)."""
    missing = False
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            missing = True
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass
    return missing


def _redirect_console_to_log(log_dir):
    """Konsolsuz exe'de yakalanmamış hatalar kaybolmasın: stdout/stderr -> logs/console.log."""
    try:
        f = open(log_dir / "console.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    except OSError:
        pass


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="KompresorIzleme", add_help=True)
    ap.add_argument("--port", help="dinlenecek port (KOMPRESOR_IZLEME_PORT'u ezer)")
    ap.add_argument("--background", action="store_true", help="tarayıcıyı açma")
    ap.add_argument("--open", action="store_true", help="kaynak koddan çalışırken de tarayıcıyı aç")
    # Bilinmeyen argümanlar (ör. Windows'un eklediği) uygulamayı durdurmasın
    args, _unknown = ap.parse_known_args(argv)
    return args


def should_open_browser(args, frozen: bool) -> bool:
    if args.background:
        return False
    return frozen or args.open


def running_instance(port: int, timeout: float = 1.5) -> dict | None:
    """Bu portta bu uygulama zaten çalışıyorsa /healthz yanıtını döndürür, değilse None."""
    import app_info
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    if isinstance(data, dict) and data.get("ok") and data.get("app") == app_info.APP_NAME:
        return data
    return None


def open_browser_when_ready(port: int, wait_s: float = 60.0):
    import webbrowser

    def _run():
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            if running_instance(port, timeout=1.0):
                break
            time.sleep(0.5)
        webbrowser.open(f"http://localhost:{port}/")

    threading.Thread(target=_run, name="open-browser", daemon=True).start()


def main(argv=None) -> int:
    streams_missing = _fix_std_streams()
    args = parse_args(argv)

    import app_info
    from log_rotator import setup_logging

    if args.port is not None:
        os.environ[app_info.ENV_PORT] = str(args.port)

    data = app_info.data_dir()
    (data / "logs").mkdir(parents=True, exist_ok=True)
    if streams_missing:
        _redirect_console_to_log(data / "logs")
    setup_logging(data / "logs")
    log = logging.getLogger("run")

    port, warning = app_info.server_port()
    host = app_info.server_host()
    if warning:
        log.warning(warning)
    open_browser = should_open_browser(args, app_info.is_frozen())

    # Tek kopya: aynı portta zaten çalışıyorsa ikinciyi başlatma (Başlat menüsü kısayolu tekrar tıklanınca)
    if running_instance(port):
        log.info("Port %d üzerinde zaten çalışıyor; yeni kopya başlatılmadı.", port)
        if open_browser:
            import webbrowser
            webbrowser.open(f"http://localhost:{port}/")
        return 0

    log.info("%s %s başlıyor: http://%s:%d  (veri: %s)", app_info.APP_DISPLAY_NAME,
             app_info.APP_VERSION, host, port, data)

    import uvicorn
    from main import app  # main.py, veri klasörünü app_info.data_dir() ile aynı kurala göre seçer

    if open_browser:
        open_browser_when_ready(port)

    # Tek worker zorunlu: PLC okuyucu thread'i ve canlı durum süreç içinde tutulur.
    uvicorn.run(app, host=host, port=port, workers=1, ws_ping_interval=20,
                log_config=None, log_level="info", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
