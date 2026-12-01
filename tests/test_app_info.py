"""app_info (port / veri klasörü kuralları) ve Windows kurulum betiği tutarlılık testleri.
İsterler: S-7 (port ortam değişkeni, geçersizse varsayılan), V-1 (ProgramData), V-2 (veri yolu ortam değişkeni)."""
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
    # V-1: Windows'ta paketli exe -> ProgramData\KompresorIzleme
    d = app_info.data_dir({"ProgramData": r"C:\ProgramData"}, frozen=True, os_name="nt")
    assert str(d).replace("\\", "/").endswith("ProgramData/KompresorIzleme")
    # kaynak koddan çalışma -> repo/data (program klasörü değil, _MEIPASS hiç değil)
    assert app_info.data_dir({}, frozen=False) == ROOT / "data"


def test_installer_constants_match_app_info():
    """packaging/kur.iss içindeki #define'lar app_info.py ile aynı olmalı."""
    iss = (ROOT / "packaging" / "kur.iss").read_text(encoding="utf-8-sig")
    defines = dict(re.findall(r'^\s*#define\s+(\w+)\s+"([^"]*)"', iss, flags=re.M))
    assert defines["AppName"] == app_info.APP_NAME
    assert defines["AppDisplayName"] == app_info.APP_DISPLAY_NAME
    assert defines["ServiceName"] == app_info.SERVICE_NAME
    assert defines["DefaultPort"] == str(app_info.DEFAULT_PORT)
    assert defines["EnvPort"] == app_info.ENV_PORT
    assert defines["ExeName"] == app_info.APP_NAME + ".exe"
    assert defines["AppVersion"] == app_info.APP_VERSION
    assert "Turkish.isl" in iss and "PrivilegesRequired=admin" in iss and "DisableDirPage=yes" in iss


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK", name)
