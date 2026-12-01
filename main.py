"""
main.py
Kompresör Haritası Canlı İzleme — FastAPI uygulaması.

  * WebSocket (/ws) ile canlı çalışma noktası, alarm ve PLC durumu yayını
    (WebSocket kullanılamazsa arayüz /api/live üzerinden HTTP polling'e düşer)
  * REST API: yapılandırma, preset, harita, LUT, kayıt, PNG export (Kaleido)
  * Arka plan görevleri: canlı işlem döngüsü, disk temizlik (retention) döngüsü

Çalıştırma:  python run_server.py            (önerilen; port/veri klasörü ortam değişkenlerinden)
             uvicorn main:app --host 0.0.0.0 --port 8990 --workers 1
Yollar ve port kuralları app_info.py içindedir.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import math
import os
import time
from collections import deque
from dataclasses import asdict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

import app_info
from alarm_manager import AlarmManager
from density_engine import DensityConfig, DensityEngine, validate_lut_text
from log_rotator import CsvRecorder, RetentionService, setup_logging
from map_parser import CompressorMap, MapParseError, TableMap, parse_map_text
from thermo import ThermoConfig, compute as thermo_compute, map_coordinate
from plc_handler import PlcHandler
from storage_manager import StorageError, StorageManager, deep_merge, default_config
from unit_converter import (PRESSURE_LABELS, UnitError, convert_density, convert_flow,
                            convert_pressure, is_mass_flow, normalize_unit, pressure_to_pa,
                            unit_catalog)

RESOURCE_DIR = app_info.resource_dir()   # salt okunur: static/, samples/ (exe'de _MEIPASS)
DATA_DIR = app_info.data_dir()           # yazılabilir: ayar, harita, kayıt, log
STATIC_DIR = RESOURCE_DIR / "static"
PLOT_IDS = ("plot1", "plot2")
P_ATM = 101325.0

log = logging.getLogger("app")


# =====================================================================
# Yapılandırma doğrulama
# =====================================================================
def validate_config(cfg: dict) -> dict:
    cfg = deep_merge(default_config(), cfg or {})
    plc = cfg["plc"]
    plc["port"] = int(plc.get("port", 851))
    plc["poll_ms"] = max(20, int(plc.get("poll_ms", 200)))
    plc["simulate"] = bool(plc.get("simulate"))
    plc["sim_follow_maps"] = bool(plc.get("sim_follow_maps", True))
    if plc.get("read_mode") not in ("notification", "poll"):
        raise ValueError("Okuma modu 'notification' veya 'poll' olmalı")
    plc["cycle_ms"] = max(1, int(plc.get("cycle_ms", 50)))
    plc["max_delay_ms"] = max(0, int(plc.get("max_delay_ms", 100)))
    plc["heartbeat_ms"] = max(200, int(plc.get("heartbeat_ms", 1000)))
    channels = plc.get("channels") or {}
    for name, ch in channels.items():
        if not isinstance(ch, dict):
            raise ValueError(f"Kanal tanımı hatalı: {name}")
        ch.setdefault("plc_type", "LREAL")
        ch["scale"] = float(ch.get("scale", 1.0) or 1.0)
        ch["offset"] = float(ch.get("offset", 0.0) or 0.0)
        unit = ch.get("unit") or ""
        if unit and unit not in ("°C", "K", "-"):
            ch["unit"] = normalize_unit(unit)

    for pid in PLOT_IDS:
        p = cfg["plots"][pid]
        p["x_unit"] = normalize_unit(p["x_unit"])
        p["y_unit"] = normalize_unit(p["y_unit"])
        for role in ("flow", "p_in", "p_out", "temperature", "temperature_out", "density"):
            sig = p["signals"].get(role)
            if sig and sig not in channels:
                raise ValueError(f"{pid}: '{role}' sinyali tanımsız kanala bağlı: {sig}")
        if not p["signals"].get("flow") or not p["signals"].get("p_out"):
            raise ValueError(f"{pid}: 'flow' ve 'p_out' sinyalleri zorunlu")
        d = p["density"]
        d["unit"] = normalize_unit(d.get("unit", "kg/m³"))
        d["manual_value"] = float(d.get("manual_value", 1.225))
        d["fallback_value"] = float(d.get("fallback_value", 1.225))
        DensityConfig.from_dict(d)  # mod kontrolü
        p["thermo"] = asdict(ThermoConfig.from_dict(p.get("thermo")))
        mv = p.get("map_view") or {}
        p["map_view"] = {k: mv[k] for k in ("x", "y", "group", "contour") if mv.get(k) is not None}
        a = p["alarm"]
        for k in ("surge_tolerance", "choke_tolerance", "hysteresis"):
            a[k] = max(0.0, float(a.get(k, 0)))
        p["tail_length"] = max(2, min(5000, int(p.get("tail_length", 150))))
        lock = p["axis_lock"]
        for k in ("x_min", "x_max", "y_min", "y_max"):
            v = lock.get(k)
            lock[k] = None if v in (None, "") else float(v)
        lock["locked"] = bool(lock.get("locked"))
    r = cfg["retention"]
    r["max_total_mb"] = max(1.0, float(r["max_total_mb"]))
    r["max_age_days"] = max(0.01, float(r["max_age_days"]))
    cfg["ui"]["refresh_hz"] = max(0.5, min(20.0, float(cfg["ui"].get("refresh_hz", 5))))
    cfg["ui"]["density_display_unit"] = normalize_unit(cfg["ui"].get("density_display_unit", "kg/m³"))
    return cfg


def _finite(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _r(v, nd=6):
    return round(float(v), nd) if _finite(v) else None


# =====================================================================
# Plot çalışma zamanı durumu
# =====================================================================
class PlotRuntime:
    def __init__(self, pid: str, storage: StorageManager):
        self.pid = pid
        self.storage = storage
        self.cfg: dict = {}
        self.table: TableMap | None = None      # tablo formatlı harita (ham)
        self.map: CompressorMap | None = None   # çizime/alarma hazır görünüm
        self.map_error: str | None = None
        self.density = DensityEngine(lut_loader=storage.read_lut)
        self.alarm = AlarmManager(pid)
        self.thermo = ThermoConfig()
        self.history: deque = deque(maxlen=150)
        self.geom_version = 1
        self._geom_cache = None
        self._geom_cond = None
        self._last_bump = 0.0
        self.last: dict = {}

    def configure(self, cfg: dict):
        old = self.cfg
        self.cfg = copy.deepcopy(cfg)
        dcfg = dict(cfg["density"])
        dcfg["plc_unit"] = "kg/m³"  # kanal birimi app içinde kg/m³'e çevrilir
        dcfg["r_gas"] = float(cfg["thermo"].get("r_gas", 287.05))   # ideal gaz modu aynı R'yi kullanır
        self.density.configure(dcfg)
        self.alarm.configure(cfg["alarm"])
        self.thermo = ThermoConfig.from_dict(cfg["thermo"])
        if old.get("map") != cfg.get("map") or (self.map is None and self.table is None):
            self.reload_map()
        elif old.get("map_view") != cfg.get("map_view") and self.table is not None:
            self._build_view()
        keys = ("x_unit", "y_unit", "map", "map_view")
        if tuple(old.get(k) for k in keys) != tuple(cfg.get(k) for k in keys):
            self.history.clear()
            self.bump()
        if self.history.maxlen != cfg["tail_length"]:
            self.history = deque(self.history, maxlen=cfg["tail_length"])

    def reload_map(self):
        self.map, self.table, self.map_error = None, None, None
        name = self.cfg.get("map")
        if name:
            try:
                parsed = parse_map_text(self.storage.read_map(name), default_name=name)
                if isinstance(parsed, TableMap):
                    self.table = parsed
                    self._build_view()
                else:
                    self.map = parsed
            except (StorageError, MapParseError, UnitError) as exc:
                self.map_error = str(exc)
                log.error("[%s] Harita yüklenemedi: %s", self.pid, exc)
        self.alarm.set_map(self.map)
        self.bump()

    def _build_view(self):
        try:
            self.map = self.table.build(self.cfg.get("map_view") or {})
            self.map_error = None
        except (MapParseError, UnitError) as exc:
            self.map, self.map_error = None, str(exc)
        self.alarm.set_map(self.map)
        self.bump()

    def map_info(self) -> dict | None:
        """UI için harita özeti + tablo haritalarında seçilebilir büyüklükler."""
        if self.table is not None:
            info = {**(self.map.summary() if self.map else {}), **self.table.summary(),
                    "options": self.table.options(), "view": self.table.resolve_view(self.cfg.get("map_view"))}
            return info
        return self.map.summary() if self.map else None

    def bump(self):
        self.geom_version += 1
        self._geom_cache = None

    # ------------------------------------------------------------ geometri
    def geometry(self) -> dict:
        if self._geom_cache and self._geom_cache["version"] == self.geom_version:
            return self._geom_cache
        cfg = self.cfg
        m = self.map
        x_name = m.x_label if m is not None and m.x_label else "Debi"
        y_name = m.y_label if m is not None and m.y_label and cfg["y_unit"] == "PR" else None
        out = {"version": self.geom_version, "plot_id": self.pid, "title": cfg.get("title"),
               "x_unit": cfg["x_unit"], "y_unit": cfg["y_unit"],
               "x_kind": m.x_kind if m else None, "y_kind": m.y_kind if m else None,
               "x_title": f"{x_name} [{cfg['x_unit']}]",
               "y_title": f"{y_name} [-]" if y_name else PRESSURE_LABELS.get(cfg["y_unit"], cfg["y_unit"]),
               "map": None, "error": self.map_error}
        if m is not None:
            p_in = self.last.get("p_in_pa") or (m.design or {}).get("p_t_in_pa") or P_ATM
            rho = self.last.get("rho_kgm3") or float(cfg["density"].get("fallback_value", 1.225))
            try:
                out["map"] = m.converted(cfg["x_unit"], cfg["y_unit"], p_in, rho)
                self._geom_cond = (p_in, rho)
            except UnitError as exc:
                out["error"] = f"Harita dönüştürülemedi: {exc}"
        self._geom_cache = out
        return out

    def _maybe_bump_for_conditions(self, p_in, rho):
        """Harita canlı koşullarla çevrildiyse ve koşullar %2'den fazla kaydıysa geometriyi yenile."""
        if self._geom_cond is None or self.map is None:
            return
        needs_p = self.map.ref_p_in_pa is None and self.map.y_unit != self.cfg["y_unit"] and \
            ("PR" in (self.map.y_unit, self.cfg["y_unit"]) or "head" in (self.map.y_unit, self.cfg["y_unit"]))
        needs_rho = self.map.ref_rho is None and (
            is_mass_flow(self.map.flow_unit) != is_mass_flow(self.cfg["x_unit"])
            or "head" in (self.map.y_unit, self.cfg["y_unit"]))
        p0, r0 = self._geom_cond
        drift = (needs_p and _finite(p_in) and abs(p_in - p0) / p0 > 0.02) or \
                (needs_rho and _finite(rho) and abs(rho - r0) / r0 > 0.02)
        if drift and time.time() - self._last_bump > 2.0:
            self._last_bump = time.time()
            self.bump()

    # ------------------------------------------------------------ canlı işlem
    def process(self, snap: dict, channels: dict, now: float, density_unit: str) -> dict:
        cfg = self.cfg
        vals = snap.get("values") or {}
        sig = cfg["signals"]
        m = self.map

        def read(role):
            name = sig.get(role)
            if not name:
                return None, None
            v = vals.get(name)
            return (v if _finite(v) else None), channels.get(name, {}).get("unit")

        res = {"title": cfg.get("title"), "enabled": cfg.get("enabled", True), "error": None,
               "geom_version": self.geom_version, "x": None, "y": None,
               "thermo_enabled": self.thermo.enabled}
        errors, warnings = [], []
        if self.map_error:
            errors.append(f"Harita: {self.map_error}")
        try:
            flow_raw, flow_unit = read("flow")
            p_out_raw, p_out_unit = read("p_out")
            p_in_raw, p_in_unit = read("p_in")
            temp, temp_unit = read("temperature")
            temp_out, temp_out_unit = read("temperature_out")
            rho_plc_raw, rho_plc_unit = read("density")

            if p_in_raw is not None:
                p_in_pa = pressure_to_pa(p_in_raw, p_in_unit or "bar")
            elif m is not None and m.ref_p_in_pa:
                p_in_pa = m.ref_p_in_pa
            elif m is not None and (m.design or {}).get("p_t_in_pa"):
                p_in_pa = m.design["p_t_in_pa"]
                warnings.append("Giriş basıncı sinyali yok: harita tasarım basıncı kullanılıyor")
            else:
                p_in_pa = P_ATM
            p_out_pa = pressure_to_pa(p_out_raw, p_out_unit or "bar") if p_out_raw is not None else None
            t_in_k = to_kelvin(temp, temp_unit)
            t_out_k = to_kelvin(temp_out, temp_out_unit)
            rho_plc = convert_density(rho_plc_raw, rho_plc_unit or "kg/m³", "kg/m³") \
                if rho_plc_raw is not None else None

            rho, rho_src = self.density.compute(temp, p_in_pa, rho_plc, temperature_k=t_in_k)
            if rho_src == "fallback":
                errors.append(f"Yoğunluk: {self.density.last_error} (yedek değer kullanılıyor)")

            res.update({
                "flow_raw": _r(flow_raw), "flow_raw_unit": flow_unit,
                "p_in_pa": _r(p_in_pa, 2), "p_out_pa": _r(p_out_pa, 2),
                "temperature": _r(temp, 3), "temperature_unit": temp_unit or "°C",
                "rho_kgm3": _r(rho), "rho_source": rho_src,
                "rho_display": _r(convert_density(rho, "kg/m³", density_unit)),
                "rho_display_unit": density_unit,
            })

            if flow_raw is None or p_out_pa is None:
                raise UnitError("Debi veya çıkış basıncı sinyali okunamadı")
            if is_mass_flow(flow_unit):
                m_dot, v_dot = convert_flow(flow_raw, flow_unit, "kg/s"), None
            else:
                m_dot, v_dot = None, convert_flow(flow_raw, flow_unit, "m³/sn")

            th = thermo_compute(self.thermo, m_dot=m_dot, v_dot=v_dot, p_in=p_in_pa, p_out=p_out_pa,
                                rho_in=rho, t_in_k=t_in_k, t_out_k=t_out_k)
            warnings.extend(th["warnings"])
            rho_t = th["rho_in_t"]
            res.update({
                "p_in_t_pa": _r(th["p_in_t"], 2), "p_out_t_pa": _r(th["p_out_t"], 2),
                "p_in_s_pa": _r(th["p_in_s"], 2), "p_out_s_pa": _r(th["p_out_s"], 2),
                "pr_tt": _r(th["pr_tt"]), "pr_ts": _r(th["pr_ts"]), "pr_ss": _r(th["pr_ss"]),
                "mach_in": _r(th["mach_in"], 4), "mach_out": _r(th["mach_out"], 4),
                "m_dot": _r(th["m_dot"]), "m_corr": _r(th["m_corr"]),
                "t_in_t_c": _r(th["t_in_t"] - 273.15, 3) if th["t_in_t"] else None,
            })

            # --- harita büyüklükleri (harita birimlerinde)
            if m is not None and m.y_kind in ("pr_tt", "pr_ts"):
                ym = th[m.y_kind]
                p_in_b = th["p_in_t"]
            else:
                total = self.thermo.legacy_basis == "total"
                p_in_b = th["p_in_t"] if total else th["p_in_s"]
                p_out_b = th["p_out_t"] if total else th["p_out_s"]
                ym = convert_pressure(p_out_b, "Pa", m.y_unit if m else "PR", p_in_b, rho_t)
            x_kind = m.x_kind if m is not None else "mflow"
            x_si = map_coordinate(th, x_kind)
            if x_si is None:
                raise UnitError("Debi hesaplanamadı")
            x_si_unit = "m³/sn" if x_kind == "vflow" else "kg/s"
            map_x_unit = m.flow_unit if m is not None else "kg/s"
            xm = convert_flow(x_si, x_si_unit, map_x_unit, rho_t)
            if x_kind == "mflow_corr" and not is_mass_flow(cfg["x_unit"]):
                raise UnitError("Düzeltilmiş debi yalnız kütlesel birimde gösterilebilir")
            x = convert_flow(xm, map_x_unit, cfg["x_unit"], rho_t)
            y = convert_pressure(ym, m.y_unit if m else "PR", cfg["y_unit"], p_in_b, rho_t)
            res["x"], res["y"] = _r(x), _r(y)
            res["pr"] = res["pr_tt"]
            self.last.update({"p_in_pa": p_in_b, "rho_kgm3": rho_t})

            if m is not None:
                res["alarm"] = self.alarm.evaluate(xm, ym)
            else:
                res["alarm"] = {"level": "NA", "type": None, "message": "Harita yok", "enabled": False,
                                "surge": {"margin_pct": None, "level": "NA"},
                                "choke": {"margin_pct": None, "level": "NA"}}
            self._maybe_bump_for_conditions(p_in_b, rho_t)
            res["geom_version"] = self.geom_version

            if snap.get("connected") and _finite(x) and _finite(y):
                self.history.append({"t": round(now, 3), "x": res["x"], "y": res["y"],
                                     "level": res["alarm"]["level"]})
        except (UnitError, ValueError, TypeError, ZeroDivisionError) as exc:
            errors.append(str(exc))
            res.setdefault("alarm", {"level": "NA", "type": None, "message": "", "enabled": False,
                                     "surge": {"margin_pct": None, "level": "NA"},
                                     "choke": {"margin_pct": None, "level": "NA"}})
        if not snap.get("connected"):
            res["alarm"] = {**res["alarm"], "level": "NA"}
        res["error"] = " | ".join(errors) or None
        res["warning"] = " | ".join(dict.fromkeys(warnings)) or None
        return res


def to_kelvin(value, unit):
    if value is None:
        return None
    u = (unit or "°C").strip()
    return value if u == "K" else value + 273.15


# =====================================================================
# Uygulama çalışma zamanı
# =====================================================================
class Runtime:
    def __init__(self):
        self.storage = StorageManager(DATA_DIR)
        self.storage.seed_samples(RESOURCE_DIR / "samples")
        self.config = self.storage.load_active_config()
        setup_logging(self.storage.dirs["logs"], self.config["retention"].get("log_max_mb", 10),
                      self.config["retention"].get("log_backups", 5))
        self.plc = PlcHandler()
        self.recorder = CsvRecorder(self.storage.dirs["records"])
        self.retention = RetentionService(
            [self.storage.dirs["records"], self.storage.dirs["logs"]],
            protected=lambda: {self.recorder.active_path, self.storage.dirs["logs"] / "system.log"})
        self.plots = {pid: PlotRuntime(pid, self.storage) for pid in PLOT_IDS}
        self.clients: set[WebSocket] = set()
        self.last_message: dict = {}
        self._tasks: list[asyncio.Task] = []
        try:
            self.apply_config(self.config, save=False)
        except Exception as exc:  # noqa: BLE001
            log.error("Kayıtlı yapılandırma geçersiz, varsayılana dönülüyor: %s", exc)
            self.apply_config(default_config())

    def apply_config(self, cfg: dict, save: bool = True) -> dict:
        cfg = validate_config(cfg)
        self.config = cfg
        self.plc.configure(cfg["plc"])
        for pid in PLOT_IDS:
            self.plots[pid].configure(cfg["plots"][pid])
        self.update_sim_tracks()
        self.recorder.configure(cfg["recording"]["enabled"], cfg["recording"]["interval_s"])
        self.retention.configure(**cfg["retention"])
        if save:
            self.storage.save_active_config(cfg)
        return cfg

    def update_sim_tracks(self):
        """Simülasyonda her plot kendi haritasının içinde gezinsin (harita yüklüyse)."""
        tracks = {}
        if self.config["plc"].get("sim_follow_maps", True):
            for pid, pr in self.plots.items():
                if pr.map is not None:
                    tracks[pid] = {"map": pr.map, "signals": dict(pr.cfg["signals"]),
                                   "thermo": pr.thermo}
        self.plc.set_sim_tracks(tracks)

    # ------------------------------------------------------------ döngüler
    async def live_loop(self):
        while True:
            t0 = time.time()
            try:
                msg = self.tick()
                self.last_message = msg
                await self.broadcast(msg)
            except Exception:  # noqa: BLE001
                log.exception("Canlı döngü hatası")
            period = 1.0 / self.config["ui"]["refresh_hz"]
            await asyncio.sleep(max(0.01, period - (time.time() - t0)))

    def tick(self) -> dict:
        now = time.time()
        snap = self.plc.snapshot()
        pc = self.config["plc"]
        period_ms = pc["heartbeat_ms"] if pc.get("read_mode") == "notification" and not pc.get("simulate") else pc["poll_ms"]
        stale = snap.get("t", 0) and now - snap["t"] > max(3.0, 5 * period_ms / 1000)
        if stale:
            snap["connected"] = False
            snap["error"] = snap.get("error") or "PLC verisi bayat (okuma durdu)"
        channels = self.config["plc"]["channels"]
        dunit = self.config["ui"]["density_display_unit"]
        plots = {pid: pr.process(snap, channels, now, dunit) for pid, pr in self.plots.items()}

        if snap.get("connected"):
            row = {f"raw_{k}": _r(v) for k, v in (snap.get("values") or {}).items()}
            for pid, p in plots.items():
                row.update({f"{pid}_x": p.get("x"), f"{pid}_y": p.get("y"), f"{pid}_rho": p.get("rho_kgm3"),
                            f"{pid}_alarm": (p.get("alarm") or {}).get("level"),
                            f"{pid}_surge_margin_pct": ((p.get("alarm") or {}).get("surge") or {}).get("margin_pct"),
                            f"{pid}_choke_margin_pct": ((p.get("alarm") or {}).get("choke") or {}).get("margin_pct")})
            try:
                self.recorder.write(row, now)
            except OSError as exc:
                log.error("CSV kaydı yazılamadı: %s", exc)

        return {"type": "live", "t": now,
                "plc": {k: snap.get(k) for k in ("connected", "source", "error", "reconnects", "latency_ms",
                                                  "pyads_available", "mode", "plc_state", "channel_errors",
                                                  "notifications", "updates_per_s")},
                "values": {k: _r(v) for k, v in (snap.get("values") or {}).items()},
                "plots": plots}

    async def retention_loop(self):
        while True:
            try:
                await asyncio.to_thread(self.retention.run_once)
            except Exception:  # noqa: BLE001
                log.exception("Retention hatası")
            await asyncio.sleep(self.retention.check_interval_s)

    async def broadcast(self, msg: dict):
        if not self.clients:
            return
        data = json.dumps(msg, allow_nan=False, default=str)
        dead = []
        for ws in list(self.clients):
            try:
                await asyncio.wait_for(ws.send_text(data), timeout=2.0)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def start(self):
        self.plc.start()
        self._tasks = [asyncio.create_task(self.live_loop()), asyncio.create_task(self.retention_loop())]
        log.info("Uygulama başladı (%s). Veri klasörü: %s", app_info.APP_VERSION, DATA_DIR)

    async def stop(self):
        for t in self._tasks:
            t.cancel()
        self.plc.stop()
        self.recorder.close()


runtime: Runtime | None = None


@asynccontextmanager
async def lifespan(_app):
    global runtime
    runtime = Runtime()
    await runtime.start()
    yield
    await runtime.stop()


app = FastAPI(title=app_info.APP_DISPLAY_NAME, version=app_info.APP_VERSION, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def rt() -> Runtime:
    if runtime is None:
        raise HTTPException(503, "Uygulama başlatılıyor")
    return runtime


def bad_request(exc: Exception):
    raise HTTPException(status_code=400, detail=str(exc))


# =====================================================================
# Sayfa ve vendor
# =====================================================================
@app.get("/", response_class=HTMLResponse)
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/vendor/plotly.min.js")
async def plotly_js():
    """Plotly.js'i internet gerektirmeden Python plotly paketinin içinden servis eder."""
    local = STATIC_DIR / "vendor" / "plotly.min.js"
    if local.exists():
        return FileResponse(local, media_type="application/javascript")
    try:
        import plotly
        path = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
        if path.exists():
            return FileResponse(path, media_type="application/javascript",
                                headers={"Cache-Control": "public, max-age=86400"})
    except ImportError:
        pass
    raise HTTPException(404, "plotly.min.js bulunamadı")


# =====================================================================
# Durum & yapılandırma
# =====================================================================
@app.get("/api/state")
async def get_state():
    r = rt()
    return {"config": r.config, "units": unit_catalog(),
            "maps": r.storage.list_maps(), "luts": r.storage.list_luts(),
            "presets": r.storage.list_presets(), "plc": r.plc.snapshot(),
            "retention": {**r.retention.usage(), "last_run": r.retention.last_run},
            "map_summaries": {pid: p.map_info() for pid, p in r.plots.items()},
            "map_errors": {pid: p.map_error for pid, p in r.plots.items()},
            "app": {"name": app_info.APP_DISPLAY_NAME, "version": app_info.APP_VERSION,
                    "data_dir": str(DATA_DIR), "frozen": app_info.is_frozen()}}


@app.put("/api/config")
async def put_config(request: Request):
    r = rt()
    try:
        cfg = r.apply_config(await request.json())
    except (ValueError, UnitError, KeyError, TypeError) as exc:
        bad_request(exc)
    return {"ok": True, "config": cfg}


@app.patch("/api/config/plot/{plot_id}")
async def patch_plot(plot_id: str, request: Request):
    r = rt()
    if plot_id not in PLOT_IDS:
        raise HTTPException(404, "Plot yok")
    patch = await request.json()
    cfg = copy.deepcopy(r.config)
    cfg["plots"][plot_id] = deep_merge(cfg["plots"][plot_id], patch)
    try:
        cfg = r.apply_config(cfg)
    except (ValueError, UnitError, KeyError, TypeError) as exc:
        bad_request(exc)
    return {"ok": True, "plot": cfg["plots"][plot_id]}


@app.get("/api/live")
async def live_poll():
    """WebSocket kullanılamayan ortamlar için polling yedeği."""
    return rt().last_message or {"type": "live", "plots": {}}


@app.get("/api/plot/{plot_id}/geometry")
async def plot_geometry(plot_id: str):
    r = rt()
    if plot_id not in PLOT_IDS:
        raise HTTPException(404, "Plot yok")
    return r.plots[plot_id].geometry()


@app.get("/api/plot/{plot_id}/history")
async def plot_history(plot_id: str):
    r = rt()
    if plot_id not in PLOT_IDS:
        raise HTTPException(404, "Plot yok")
    return {"points": list(r.plots[plot_id].history)}


@app.get("/api/alarms/events")
async def alarm_events():
    r = rt()
    ev = [e for p in r.plots.values() for e in p.alarm.events]
    return {"events": sorted(ev, key=lambda e: e["t"], reverse=True)[:200]}


# =====================================================================
# Preset'ler
# =====================================================================
@app.get("/api/presets")
async def list_presets():
    return {"presets": rt().storage.list_presets()}


@app.post("/api/presets")
async def save_preset(request: Request):
    r = rt()
    body = await request.json()
    try:
        name = r.storage.save_preset(body.get("name"), r.config)
    except StorageError as exc:
        bad_request(exc)
    return {"ok": True, "name": name}


@app.post("/api/presets/{name}/load")
async def load_preset(name: str):
    r = rt()
    try:
        cfg = r.apply_config(r.storage.load_preset(name))
    except (StorageError, ValueError, UnitError, KeyError) as exc:
        bad_request(exc)
    return {"ok": True, "config": cfg}


@app.delete("/api/presets/{name}")
async def delete_preset(name: str):
    try:
        rt().storage.delete_preset(name)
    except StorageError as exc:
        bad_request(exc)
    return {"ok": True}


# =====================================================================
# Haritalar & LUT'lar
# =====================================================================
async def _read_upload(request: Request):
    form = await request.form()
    up = form.get("file")
    if up is None or not hasattr(up, "read"):
        raise HTTPException(400, "'file' alanı gerekli")
    content = await up.read()
    name = form.get("name") or up.filename
    return name, content


def _decode(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


@app.get("/api/maps")
async def list_maps():
    return {"maps": rt().storage.list_maps()}


@app.post("/api/maps")
async def upload_map(request: Request):
    r = rt()
    name, content = await _read_upload(request)
    try:
        parsed = parse_map_text(_decode(content), default_name=name)
        fname = r.storage.save_map(name, content)
    except (MapParseError, UnitError, StorageError) as exc:
        bad_request(exc)
    for p in r.plots.values():  # aynı ad kullanılıyorsa yeniden yükle
        if p.cfg.get("map") == fname:
            p.reload_map()
    r.update_sim_tracks()
    return {"ok": True, "name": fname, "summary": parsed.summary()}


@app.get("/api/maps/{name}")
async def get_map(name: str):
    try:
        return Response(rt().storage.read_map(name), media_type="text/plain; charset=utf-8")
    except StorageError as exc:
        raise HTTPException(404, str(exc))


@app.delete("/api/maps/{name}")
async def delete_map(name: str):
    r = rt()
    try:
        r.storage.delete_map(name)
    except StorageError as exc:
        bad_request(exc)
    for p in r.plots.values():
        if p.cfg.get("map") == name:
            p.reload_map()
    r.update_sim_tracks()
    return {"ok": True}


@app.get("/api/luts")
async def list_luts():
    return {"luts": rt().storage.list_luts()}


@app.post("/api/luts")
async def upload_lut(request: Request):
    r = rt()
    name, content = await _read_upload(request)
    try:
        info = validate_lut_text(_decode(content))
        fname = r.storage.save_lut(name, content)
    except (StorageError, UnitError) as exc:
        bad_request(exc)
    except Exception as exc:  # noqa: BLE001  (pandas/scipy hataları)
        bad_request(ValueError(f"LUT okunamadı: {exc}"))
    for p in r.plots.values():
        if p.cfg["density"].get("lut_file") == fname:
            p.density._lut_key = None
            p.density.configure(p.density.config)
    return {"ok": True, "name": fname, **info}


@app.delete("/api/luts/{name}")
async def delete_lut(name: str):
    try:
        rt().storage.delete_lut(name)
    except StorageError as exc:
        bad_request(exc)
    return {"ok": True}


# =====================================================================
# Kayıtlar, disk temizliği, export
# =====================================================================
@app.get("/api/records")
async def list_records():
    r = rt()
    d = r.storage.dirs["records"]
    files = [{"name": p.name, "size": p.stat().st_size, "modified": p.stat().st_mtime}
             for p in sorted(d.glob("*.csv"), reverse=True)]
    return {"records": files, "retention": {**r.retention.usage(), "last_run": r.retention.last_run}}


@app.get("/api/records/{name}")
async def download_record(name: str):
    r = rt()
    path = (r.storage.dirs["records"] / os.path.basename(name)).resolve()
    if path.parent != r.storage.dirs["records"].resolve() or not path.exists():
        raise HTTPException(404, "Kayıt bulunamadı")
    return FileResponse(path, media_type="text/csv", filename=path.name)


@app.post("/api/retention/run")
async def run_retention():
    r = rt()
    result = await asyncio.to_thread(r.retention.run_once)
    return {"ok": True, "result": result, "usage": r.retention.usage()}


def _restart_kaleido():
    """Takılan Kaleido alt sürecini öldür: bekleyen çağrı hata ile döner, sonraki export yeni süreç açar.

    scope._shutdown_kaleido() KULLANILMAZ: takılı to_image çağrısının tuttuğu kilidi bekler ve
    olay döngüsünü sonsuza kadar kilitler (CI'da /healthz dahil sunucu yanıtsız kaldı).
    Kilit almadan süreci (Windows'ta kaleido.cmd -> kaleido.exe ağacını) öldürürüz."""
    try:
        import plotly.io as pio
        scope = getattr(pio.kaleido, "scope", None)
        proc = getattr(scope, "_proc", None) if scope is not None else None
        kill_process_tree(proc)
    except Exception:  # noqa: BLE001
        log.exception("Kaleido kapatılamadı")


def kill_process_tree(proc) -> bool:
    """subprocess.Popen sürecini alt süreçleriyle birlikte, kilit beklemeden öldürür."""
    if proc is None or proc.poll() is not None:
        return False
    if os.name == "nt":
        import subprocess
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                           timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:  # noqa: BLE001
            pass
    if proc.poll() is None:
        proc.kill()
    return True


@app.get("/api/export/{plot_id}.png")
async def export_png(plot_id: str, request: Request):
    r = rt()
    if plot_id not in PLOT_IDS:
        raise HTTPException(404, "Plot yok")
    try:
        from figure_export import build_figure, figure_to_png  # plotly/kaleido yalnız burada gerekir
    except ImportError as exc:
        raise HTTPException(501, f"PNG export için plotly/kaleido kurulu değil: {exc}")
    q = request.query_params
    try:
        width = max(400, min(4000, int(q.get("width", 1600))))
        height = max(300, min(3000, int(q.get("height", 1000))))
    except ValueError:
        raise HTTPException(400, "width/height tam sayı olmalı")
    pr = r.plots[plot_id]
    fig = build_figure(pr.geometry(), list(pr.history), pr.cfg, r.last_message.get("plots", {}).get(plot_id))
    try:
        # Kaleido bazı Windows kurulumlarında takılabiliyor; istek sonsuza kadar beklemesin.
        png = await asyncio.wait_for(asyncio.to_thread(figure_to_png, fig, width, height), timeout=90)
    except asyncio.TimeoutError:
        await asyncio.to_thread(_restart_kaleido)
        raise HTTPException(504, "PNG export zaman aşımı (Kaleido yanıt vermedi)")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Kaleido export hatası: {exc}")
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return Response(png, media_type="image/png",
                    headers={"Content-Disposition": f'attachment; filename="{plot_id}_{stamp}.png"'})


# =====================================================================
# WebSocket
# =====================================================================
@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    r = rt()
    await websocket.accept()
    r.clients.add(websocket)
    try:
        if r.last_message:
            await websocket.send_text(json.dumps(r.last_message, allow_nan=False, default=str))
        while True:
            # istemciden gelen ping/mesajları tüket (bağlantı kopmasını algılamak için)
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        r.clients.discard(websocket)


@app.get("/healthz")
async def healthz():
    r = rt()
    snap = r.plc.snapshot()
    return JSONResponse({"ok": True, "app": app_info.APP_NAME, "version": app_info.APP_VERSION,
                         "plc_connected": snap.get("connected"), "source": snap.get("source")})
