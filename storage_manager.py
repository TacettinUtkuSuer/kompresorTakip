"""
storage_manager.py
Sunucu tarafı kalıcılık: aktif yapılandırma, isimli preset'ler, .txt haritalar
ve .csv LUT dosyaları. Her şey Docker volume'üne bağlı DATA_DIR altında durur;
böylece ağdaki herhangi bir PC'den girildiğinde aynı ayarlar gelir.

    DATA_DIR/
      config/active.json        aktif (en son uygulanan) yapılandırma
      presets/<ad>.json         isimli preset'ler
      maps/<ad>.txt             kompresör haritaları
      luts/<ad>.csv             yoğunluk LUT tabloları
      records/                  CSV kayıtları (log_rotator yönetir)
      logs/                     sistem logları   (log_rotator yönetir)

Yazma işlemleri atomiktir (geçici dosya + os.replace), eşzamanlı istekler
için tek bir kilit kullanılır.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

_NAME_RE = re.compile(r"[^A-Za-z0-9_.\-ğüşıöçĞÜŞİÖÇ ]+")


class StorageError(ValueError):
    pass


def default_config() -> dict:
    """İlk açılışta kullanılan varsayılan yapılandırma (simülasyon açık)."""
    return {
        "plc": {
            "ams_net_id": "5.1.2.3.1.1",
            "ip": "192.168.0.10",
            "port": 851,
            "poll_ms": 200,
            "simulate": True,
            "sim_follow_maps": True,          # simülasyonda nokta yüklü haritanın içinde gezinsin
            "timeout_ms": 1000,
            # notification: ADS abonelik (ADSTRANS_SERVERONCHA) — PLC yalnız değer değişince gönderir
            # poll        : her poll_ms'de toplu okuma (sum-read)
            "read_mode": "notification",
            "cycle_ms": 50,                   # abonelikte PLC'nin değişim kontrol periyodu
            "max_delay_ms": 100,              # abonelikte en fazla bekletme
            "heartbeat_ms": 1000,             # abonelikte bağlantı kontrolü (read_state)
            "channels": {
                "flow1":  {"symbol": "MAIN.fMassFlow1",   "plc_type": "LREAL", "unit": "kg/s",  "scale": 1.0, "offset": 0.0},
                "p_in1":  {"symbol": "MAIN.fPressIn1",    "plc_type": "LREAL", "unit": "bar",   "scale": 1.0, "offset": 0.0},
                "p_out1": {"symbol": "MAIN.fPressOut1",   "plc_type": "LREAL", "unit": "bar",   "scale": 1.0, "offset": 0.0},
                "temp1":  {"symbol": "MAIN.fTempIn1",     "plc_type": "LREAL", "unit": "°C",    "scale": 1.0, "offset": 0.0},
                "rho1":   {"symbol": "MAIN.fDensity1",    "plc_type": "LREAL", "unit": "kg/m³", "scale": 1.0, "offset": 0.0},
                "flow2":  {"symbol": "MAIN.fVolFlow2",    "plc_type": "LREAL", "unit": "m³/hr", "scale": 1.0, "offset": 0.0},
                "p_in2":  {"symbol": "MAIN.fPressIn2",    "plc_type": "LREAL", "unit": "bar",   "scale": 1.0, "offset": 0.0},
                "p_out2": {"symbol": "MAIN.fPressOut2",   "plc_type": "LREAL", "unit": "bar",   "scale": 1.0, "offset": 0.0},
                "temp2":  {"symbol": "MAIN.fTempIn2",     "plc_type": "LREAL", "unit": "°C",    "scale": 1.0, "offset": 0.0},
            },
        },
        "plots": {
            "plot1": _default_plot("Plot 1 — Kademe 1", "ornek_kademe1.txt", "kg/s", "PR",
                                   {"flow": "flow1", "p_in": "p_in1", "p_out": "p_out1",
                                    "temperature": "temp1", "density": "rho1"},
                                   {"mode": "manual", "manual_value": 1.225, "unit": "kg/m³"}),
            "plot2": _default_plot("Plot 2 — Kademe 2", "ornek_kademe2.txt", "m³/hr", "bar",
                                   {"flow": "flow2", "p_in": "p_in2", "p_out": "p_out2",
                                    "temperature": "temp2", "density": None},
                                   {"mode": "lut", "lut_file": "hava_T_P.csv", "unit": "kg/m³",
                                    "lut_pressure_unit": "bar"}),
        },
        "recording": {"enabled": True, "interval_s": 1.0},
        "retention": {"max_total_mb": 500, "max_age_days": 7, "check_interval_s": 300,
                      "log_max_mb": 10, "log_backups": 5},
        "ui": {"refresh_hz": 5, "density_display_unit": "kg/m³"},
    }


def _default_plot(title, map_name, xu, yu, signals, density):
    return {
        "title": title,
        "enabled": True,
        "map": map_name,
        "x_unit": xu,
        "y_unit": yu,
        "signals": {"temperature_out": None, **signals},
        "map_view": {},                     # tablo haritalarında X/Y/grup/kontur büyüklüğü seçimi
        "thermo": {"enabled": False, "p_in_type": "static", "p_out_type": "static",
                   "t_in_type": "static", "t_out_type": "static", "d_in_mm": None, "d_out_mm": None,
                   "gamma": 1.4, "r_gas": 287.05, "eta_est": 0.80, "t_ref_k": 288.15,
                   "p_ref_pa": 101325.0, "legacy_basis": "total"},
        "density": {"mode": "manual", "manual_value": 1.225, "unit": "kg/m³",
                    "plc_unit": "kg/m³", "lut_file": None, "lut_pressure_unit": "bar",
                    "fallback_value": 1.225, **density},
        "alarm": {"enabled": True, "surge_tolerance": 5.0, "choke_tolerance": 5.0, "hysteresis": 0.5},
        "axis_lock": {"locked": False, "x_min": None, "x_max": None, "y_min": None, "y_max": None},
        "tail_length": 150,
        "show_eff": True,
    }


def deep_merge(base: dict, override: dict) -> dict:
    """override'daki anahtarları base üzerine özyinelemeli yazar (yeni sözlük döner)."""
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k != "channels":
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def safe_name(name: str, ext: str) -> str:
    base = os.path.basename(str(name or "")).strip()
    if base.lower().endswith(ext):
        base = base[: -len(ext)]
    base = _NAME_RE.sub("_", base).strip(" ._")
    if not base:
        raise StorageError("Geçersiz dosya adı")
    if len(base) > 80:
        base = base[:80]
    return base + ext


class StorageManager:
    MAX_UPLOAD_BYTES = 5 * 1024 * 1024

    def __init__(self, data_dir: str | os.PathLike):
        self.root = Path(data_dir)
        self.dirs = {k: self.root / k for k in ("config", "presets", "maps", "luts", "records", "logs")}
        for d in self.dirs.values():
            d.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    # ------------------------------------------------------------ yardımcılar
    def _atomic_write(self, path: Path, data: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def _list(self, kind: str, ext: str) -> list[dict]:
        out = []
        for p in sorted(self.dirs[kind].glob(f"*{ext}")):
            st = p.stat()
            out.append({"name": p.name, "size": st.st_size, "modified": st.st_mtime})
        return out

    # ------------------------------------------------------------ aktif config
    def load_active_config(self) -> dict:
        path = self.dirs["config"] / "active.json"
        with self._lock:
            if path.exists():
                try:
                    return deep_merge(default_config(), json.loads(path.read_text("utf-8")))
                except (json.JSONDecodeError, OSError):
                    bak = path.with_suffix(f".corrupt_{int(time.time())}.json")
                    path.rename(bak)
            cfg = default_config()
            self.save_active_config(cfg)
            return cfg

    def save_active_config(self, cfg: dict):
        with self._lock:
            self._atomic_write(self.dirs["config"] / "active.json",
                               json.dumps(cfg, indent=2, ensure_ascii=False).encode("utf-8"))

    # ------------------------------------------------------------ preset'ler
    def list_presets(self) -> list[dict]:
        return self._list("presets", ".json")

    def save_preset(self, name: str, cfg: dict) -> str:
        fname = safe_name(name, ".json")
        payload = {"name": fname[:-5], "saved_at": time.time(), "config": cfg}
        with self._lock:
            self._atomic_write(self.dirs["presets"] / fname,
                               json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))
        return fname

    def load_preset(self, name: str) -> dict:
        path = self.dirs["presets"] / safe_name(name, ".json")
        if not path.exists():
            raise StorageError(f"Preset bulunamadı: {name}")
        data = json.loads(path.read_text("utf-8"))
        return deep_merge(default_config(), data.get("config", data))

    def delete_preset(self, name: str):
        self._delete("presets", safe_name(name, ".json"))

    # ------------------------------------------------------------ haritalar
    def list_maps(self) -> list[dict]:
        return self._list("maps", ".txt")

    def save_map(self, name: str, content: bytes) -> str:
        return self._save_blob("maps", safe_name(name, ".txt"), content)

    def read_map(self, name: str) -> str:
        return self._read_text("maps", safe_name(name, ".txt"))

    def delete_map(self, name: str):
        self._delete("maps", safe_name(name, ".txt"))

    # ------------------------------------------------------------ LUT'lar
    def list_luts(self) -> list[dict]:
        return self._list("luts", ".csv")

    def save_lut(self, name: str, content: bytes) -> str:
        return self._save_blob("luts", safe_name(name, ".csv"), content)

    def read_lut(self, name: str) -> str:
        return self._read_text("luts", safe_name(name, ".csv"))

    def delete_lut(self, name: str):
        self._delete("luts", safe_name(name, ".csv"))

    # ------------------------------------------------------------ ortak
    def _save_blob(self, kind, fname, content: bytes) -> str:
        if len(content) > self.MAX_UPLOAD_BYTES:
            raise StorageError("Dosya çok büyük (maks 5 MB)")
        with self._lock:
            self._atomic_write(self.dirs[kind] / fname, content)
        return fname

    def _read_text(self, kind, fname) -> str:
        path = self.dirs[kind] / fname
        if not path.exists():
            raise StorageError(f"Dosya bulunamadı: {fname}")
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    def _delete(self, kind, fname):
        path = self.dirs[kind] / fname
        with self._lock:
            if not path.exists():
                raise StorageError(f"Dosya bulunamadı: {fname}")
            path.unlink()

    def seed_samples(self, samples_dir: str | os.PathLike):
        """Volume boşsa örnek harita ve LUT'ları kopyalar (üzerine yazmaz)."""
        sd = Path(samples_dir)
        if not sd.exists():
            return
        for src in sd.glob("*.txt"):
            dst = self.dirs["maps"] / src.name
            if not dst.exists():
                self._atomic_write(dst, src.read_bytes())
        for src in sd.glob("*.csv"):
            dst = self.dirs["luts"] / src.name
            if not dst.exists():
                self._atomic_write(dst, src.read_bytes())
