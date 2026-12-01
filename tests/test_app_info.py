"""app_info (port / veri klasörü kuralları) ve Windows kurulum betiği tutarlılık testleri.
İsterler: S-7 (port ortam değişkeni, geçersizse varsayılan), Y-1/Y-2 (yöneticisiz, LOCALAPPDATA),
V-2 (veri yolu ortam değişkeni), Y-3/Y-5 (run_server argümanları)."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app_info  # noqa: E402


def test_port_parsing():
    env = app_info.ENV_PORT
    assert app_info.server_port({}) == (app_info.DEFAULT_PORT, None)
    assert app_info.server_port({env: ""}) == (app_info.DEFAULT_PORT, None)
    assert app_info.server_port({env: " 9000 "}) == (9000, None)
    for bad in ("abc", "0", "65536", "-1", "80.5", "1e3"):
        port, warning = app_info.server_port({env: bad})
        assert port == app_info.DEFAULT_PORT and warning, bad
    assert app_info.parse_port("65535") == 65535 and app_info.parse_port("1") == 1


def test_data_dir_rules():
    # V-2: ortam değişkeni her şeyin önünde
    assert app_info.data_dir({app_info.ENV_DATA: "/tmp/x"}, frozen=True, os_name="nt") == Path("/tmp/x")
    # Docker/eski kurulum uyumu
    assert app_info.data_dir({"DATA_DIR": "/data"}, frozen=False) == Path("/data")
    assert app_info.data_dir({app_info.ENV_DATA: "/a", "DATA_DIR": "/b"}) == Path("/a")
    # Y-2: Windows'ta paketli exe -> %LOCALAPPDATA%\KompresorIzleme (yönetici gerektirmez)
    d = app_info.data_dir({"LOCALAPPDATA": r"C:\Users\u\AppData\Local", "ProgramData": r"C:\ProgramData"},
                          frozen=True, os_name="nt")
    assert str(d).replace("\\", "/").endswith("AppData/Local/KompresorIzleme")
    # LOCALAPPDATA yoksa kullanıcı profilinden türetilir, ProgramData'ya asla düşmez
    d = app_info.data_dir({"USERPROFILE": r"C:\Users\u"}, frozen=True, os_name="nt")
    assert str(d).replace("\\", "/").endswith("u/AppData/Local/KompresorIzleme")
    # kaynak koddan çalışma -> repo/data (program klasörü değil, _MEIPASS hiç değil)
    assert app_info.data_dir({}, frozen=False) == ROOT / "data"


def test_installer_constants_match_app_info():
    """packaging/kur.iss içindeki #define'lar app_info.py ile aynı olmalı."""
    iss = (ROOT / "packaging" / "kur.iss").read_text(encoding="utf-8-sig")
    defines = dict(re.findall(r'^\s*#define\s+(\w+)\s+"([^"]*)"', iss, flags=re.M))
    assert defines["AppName"] == app_info.APP_NAME
    assert defines["AppDisplayName"] == app_info.APP_DISPLAY_NAME
    assert defines["DefaultPort"] == str(app_info.DEFAULT_PORT)
    assert defines["EnvPort"] == app_info.ENV_PORT
    assert defines["ExeName"] == app_info.APP_NAME + ".exe"
    assert defines["AppVersion"] == app_info.APP_VERSION
    assert "Turkish.isl" in iss and "DisableDirPage=yes" in iss
    # Y-1: kurulum yönetici yetkisi istememeli ve makine geneline yazmamalı
    assert re.search(r"^PrivilegesRequired=lowest\s*$", iss, flags=re.M)
    assert "PrivilegesRequiredOverridesAllowed" not in iss
    for forbidden in ("{commonappdata}", "{commondesktop}", "{commonprograms}", "{commonstartup}",
                      "{autopf}", "{pf}", "HKLM", "nssm", "netsh", "sc.exe", "GetTickCount"):
        code = "\n".join(l for l in iss.splitlines() if not l.lstrip().startswith(";"))  # yorumlar hariç
        assert forbidden.lower() not in code.lower(), forbidden
    assert "{userpf}" in iss and "{userstartup}" in iss and "--background" in iss


def test_iss_encoding():
    """CLAUDE.md §4/10: .iss ve .ps1 UTF-8 BOM'lu olmalı."""
    for path in [ROOT / "packaging" / "kur.iss", *sorted((ROOT / "packaging").glob("*.ps1"))]:
        assert path.read_bytes().startswith(b"\xef\xbb\xbf"), path.name


def test_run_server_args():
    import run_server
    a = run_server.parse_args([])
    assert a.port is None and not a.background
    # exe çift tıklanınca tarayıcı açılır; Başlangıç kısayolu (--background) açmaz
    assert run_server.should_open_browser(a, frozen=True)
    assert not run_server.should_open_browser(a, frozen=False)
    a = run_server.parse_args(["--port", "9000", "--background", "--bilinmeyen"])
    assert a.port == "9000" and a.background
    assert not run_server.should_open_browser(a, frozen=True)
    assert run_server.should_open_browser(run_server.parse_args(["--open"]), frozen=False)


def test_running_instance_detects_only_this_app():
    """Y-5: tek kopya kontrolü yalnız bu uygulamanın /healthz yanıtını tanır."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import run_server

    payload = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        payload.update({"ok": True, "app": "BaskaUygulama"})
        assert run_server.running_instance(port) is None
        payload.update({"app": app_info.APP_NAME})
        assert run_server.running_instance(port)["app"] == app_info.APP_NAME
    finally:
        srv.shutdown()
    assert run_server.running_instance(port, timeout=0.3) is None


def test_kaleido_restart_does_not_wait_for_lock():
    """Takılı Kaleido çağrısı kilidi tutarken yeniden başlatma olay döngüsünü kilitlememeli,
    süreci öldürmeli (CI'da sunucunun tamamen yanıtsız kalmasına yol açan hata)."""
    import subprocess
    import threading
    import time
    import types

    import plotly.io as pio
    import main

    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    lock = threading.Lock()
    fake_scope = types.SimpleNamespace(_proc=proc, _proc_lock=lock)

    def _locked_shutdown():  # eski kod bunu çağırıyordu: kilidi bekler
        with lock:
            pass
    fake_scope._shutdown_kaleido = _locked_shutdown
    old = getattr(pio.kaleido, "scope", None)
    lock.acquire()  # takılı to_image çağrısını taklit et
    try:
        pio.kaleido.scope = fake_scope
        done = threading.Event()
        threading.Thread(target=lambda: (main._restart_kaleido(), done.set()), daemon=True).start()
        assert done.wait(10), "_restart_kaleido kilit bekleyerek takıldı"
        proc.wait(timeout=10)
        assert proc.poll() is not None
        assert main.kill_process_tree(proc) is False  # ölmüş süreç: işlem yok
        assert main.kill_process_tree(None) is False
    finally:
        lock.release()
        pio.kaleido.scope = old
        if proc.poll() is None:
            proc.kill()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK", name)
