"""
app_info.py
Uygulamanın kimliği ve çalışma yolları — TEK KAYNAK.

Windows kurulumu (packaging/kur.iss), PyInstaller spec'i ve CI bu sabitleri kullanır.
Bir sabiti değiştirirseniz packaging/kur.iss içindeki aynı adlı #define'ı da değiştirin;
tests/test_app_info.py ikisinin tutarlı olduğunu denetler.

Yol kuralları (isterler V-1, V-2, S-7):
  * Program (salt okunur) dosyaları : resource_dir()
        kaynak koddan çalışırken repo klasörü, PyInstaller exe'sinde sys._MEIPASS.
        Bu klasöre ASLA yazılmaz.
  * Veri (ayar, harita, kayıt, log)   : data_dir()
        1) KOMPRESOR_IZLEME_DATA ortam değişkeni
        2) DATA_DIR ortam değişkeni (Docker/eski kurulumlarla uyum)
        3) Windows'ta paketlenmiş exe : %LOCALAPPDATA%\\KompresorIzleme
           (kullanıcı başına; yönetici yetkisi gerektirmez — ister Y-2)
        4) diğer paketlenmiş durumlar : <exe klasörü>/data
        5) kaynak koddan çalışma       : <repo>/data
  * Port                               : server_port()
        KOMPRESOR_IZLEME_PORT geçerliyse o, değilse DEFAULT_PORT.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "KompresorIzleme"                 # klasör / exe adı (ASCII)
APP_DISPLAY_NAME = "Kompresör Harita İzleme"  # kullanıcıya görünen ad
APP_VERSION = "8.0.0"
DEFAULT_PORT = 8990
DEFAULT_HOST = "0.0.0.0"                     # ağdaki diğer PC'ler de erişebilsin

ENV_PREFIX = "KOMPRESOR_IZLEME"
ENV_PORT = f"{ENV_PREFIX}_PORT"
ENV_DATA = f"{ENV_PREFIX}_DATA"
ENV_HOST = f"{ENV_PREFIX}_HOST"
LEGACY_ENV_DATA = "DATA_DIR"


def is_frozen() -> bool:
    """PyInstaller ile paketlenmiş exe içinde mi çalışıyoruz?"""
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """static/, samples/ gibi salt okunur dosyaların klasörü."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def data_dir(environ=None, frozen: bool | None = None, os_name: str | None = None) -> Path:
    """Yazılabilir veri klasörü (klasörü oluşturmaz; StorageManager oluşturur)."""
    env = os.environ if environ is None else environ
    for key in (ENV_DATA, LEGACY_ENV_DATA):
        value = (env.get(key) or "").strip()
        if value:
            return Path(value).expanduser()
    frozen = is_frozen() if frozen is None else frozen
    os_name = os.name if os_name is None else os_name
    if frozen and os_name == "nt":
        base = (env.get("LOCALAPPDATA") or env.get("LocalAppData")
                or str(Path(env.get("USERPROFILE") or Path.home()) / "AppData" / "Local"))
        return Path(base) / APP_NAME
    if frozen:
        return Path(sys.executable).resolve().parent / "data"
    return Path(__file__).resolve().parent / "data"


def parse_port(value) -> int | None:
    """'8990' -> 8990; sayı değilse veya 1–65535 dışındaysa None."""
    try:
        text = str(value).strip()
        if not text.isdigit():
            return None
        port = int(text)
    except (TypeError, ValueError):
        return None
    return port if 1 <= port <= 65535 else None


def server_port(environ=None) -> tuple[int, str | None]:
    """(port, uyarı). Ortam değişkeni yoksa/geçersizse varsayılan porta düşer."""
    env = os.environ if environ is None else environ
    raw = env.get(ENV_PORT)
    if raw is None or not str(raw).strip():
        return DEFAULT_PORT, None
    port = parse_port(raw)
    if port is None:
        return DEFAULT_PORT, f"{ENV_PORT}={raw!r} geçersiz; varsayılan port {DEFAULT_PORT} kullanılıyor"
    return port, None


def server_host(environ=None) -> str:
    env = os.environ if environ is None else environ
    return (env.get(ENV_HOST) or "").strip() or DEFAULT_HOST
