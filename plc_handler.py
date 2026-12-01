"""
plc_handler.py
Beckhoff TwinCAT PLC okuyucusu (pyads). Arka plan thread'inde çalışır:

  * İki okuma modu:
      - notification (varsayılan): her sembole ADS device notification ile abone olur
        (ADSTRANS_SERVERONCHA). PLC değeri yalnız DEĞİŞTİĞİNDE gönderir; PLC'ye yük
        bindirmez. Bağlantı sağlığı heartbeat (read_state) ile izlenir.
      - poll: her poll_ms'de tüm kanalları tek ADS sum-read (read_list_by_name) ile okur,
        desteklenmiyorsa sembol sembol okur.
  * Bağlantı koparsa üstel geri çekilme (1 s -> 15 s) ile otomatik yeniden bağlanır.
  * Her kanal için ölçek/ofset uygular: değer = ham * scale + offset
  * simulate=True iken (veya pyads kurulu değilse ve simülasyon istenmişse)
    örnek haritalarla uyumlu sanal bir tesis üretir; PLC olmadan UI testi için.

Dış dünyaya yalnızca snapshot() ile thread-safe kopya verir.
"""
from __future__ import annotations

import copy
import ctypes
import logging
import math
import random
import threading
import time

from unit_converter import (UnitError, convert_density, convert_flow, convert_pressure,
                            normalize_unit, pa_to_pressure, pressure_to_pa)

log = logging.getLogger("plc")

try:  # pyads opsiyonel: yoksa yalnız simülasyon modu çalışır
    import pyads  # type: ignore
    _PYADS_ERR = None
except Exception as _exc:  # noqa: BLE001
    pyads = None
    _PYADS_ERR = str(_exc)


def _plc_type(name: str):
    if pyads is None:
        return None
    name = (name or "LREAL").upper()
    attr = f"PLCTYPE_{name}"
    if not hasattr(pyads, attr):
        raise ValueError(f"Desteklenmeyen PLC tipi: {name}")
    return getattr(pyads, attr)


# ============================================================ simülasyon
R_AIR = 287.05
P_ATM_BAR = 1.01325


def stage1_point(n: float, s: float):
    """Örnek Kademe-1 haritası: (debi kg/s, PR, verim). s=0 surge, s=1 choke."""
    qs = 0.55 * n ** 1.3
    q = qs + s * (0.9 * qs)
    pr = 1.0 + 2.2 * n * n * (1.0 - 0.3 * s * s)
    eff = 0.82 - 0.35 * (s - 0.55) ** 2 - 0.25 * (n - 0.85) ** 2
    return q, pr, eff


STAGE2_P_IN_BAR = 2.0
STAGE2_T_C = 40.0


def stage2_point(n: float, s: float):
    """Örnek Kademe-2 haritası: (hacimsel debi m³/hr, çıkış basıncı bar(a), verim)."""
    rho = STAGE2_P_IN_BAR * 1e5 / (R_AIR * (STAGE2_T_C + 273.15))
    qs = 0.30 * n ** 1.25
    m = qs + s * (0.8 * qs)
    pr = 1.0 + 1.2 * n * n * (1.0 - 0.3 * s * s)
    eff = 0.80 - 0.30 * (s - 0.5) ** 2 - 0.2 * (n - 0.8) ** 2
    return m / rho * 3600.0, pr * STAGE2_P_IN_BAR, eff


class SimulatedPlant:
    """Harita içinde gezinen, periyodik olarak surge/choke sınırına yaklaşan sanal tesis."""

    NATIVE_UNITS = {"flow1": "kg/s", "p_in1": "bar", "p_out1": "bar", "temp1": "°C", "rho1": "kg/m³",
                    "flow2": "m³/hr", "p_in2": "bar", "p_out2": "bar", "temp2": "°C", "rho2": "kg/m³"}

    def __init__(self):
        self.t0 = time.time()
        self.tracks: dict = {}

    # ---------------------------------------------------------- harita takibi
    @staticmethod
    def _on_line(c, s):
        """Hız çizgisi üzerinde s∈[0,1] (0=surge ucu, 1=choke ucu) konumu; uçlarda doğrusal uzatma."""
        n = len(c.flow)
        u = s * (n - 1)
        i = min(max(int(math.floor(u)), 0), n - 2)
        f = u - i
        return (c.flow[i] + (c.flow[i + 1] - c.flow[i]) * f, c.y[i] + (c.y[i + 1] - c.y[i]) * f)

    def _track_point(self, cmap, t, phase):
        lines = [c for c in cmap.speed_lines if len(c.flow) >= 2]
        if len(lines) < 2:
            return None
        L = len(lines) - 1
        n = (0.5 + 0.42 * math.sin(2 * math.pi * t / 95.0 + phase)) * L
        s = 0.5 + 0.56 * math.sin(2 * math.pi * t / 41.0 + 0.7 + phase)
        i = min(int(n), L - 1)
        fr = n - i
        x0, y0 = self._on_line(lines[i], s)
        x1, y1 = self._on_line(lines[i + 1], s)
        return x0 + (x1 - x0) * fr, y0 + (y1 - y0) * fr

    def _track_values(self, track, t, phase, channels):
        cmap, sig, thermo = track["map"], track["signals"], track.get("thermo")
        pt = self._track_point(cmap, t, phase)
        if pt is None:
            return {}
        xm, ym = pt
        d = cmap.design or {}
        r_gas = getattr(thermo, "r_gas", R_AIR) or R_AIR
        p_in = d.get("p_t_in_pa") or P_ATM_BAR * 1e5
        t_in = d.get("t_t_in_k") or 293.15
        rho = p_in / (r_gas * t_in)
        noise = lambda a: 1.0 + random.gauss(0.0, a)  # noqa: E731
        if cmap.y_kind in ("pr_tt", "pr_ts"):
            p_out = ym * p_in
        else:
            p_out = convert_pressure(ym, cmap.y_unit, "Pa", p_in, rho)
        if cmap.x_kind == "vflow":
            m_dot = convert_flow(xm, cmap.flow_unit, "m³/sn") * rho
        elif cmap.x_kind == "mflow_corr":
            t_ref, p_ref = d.get("t_ref_k", 288.15), d.get("p_ref_pa", 101325.0)
            m_dot = convert_flow(xm, cmap.flow_unit, "kg/s") * (p_in / p_ref) / math.sqrt(t_in / t_ref)
        else:
            m_dot = convert_flow(xm, cmap.flow_unit, "kg/s", rho)
        out = {}

        def put(role, fn):
            name = sig.get(role)
            if name and name in channels:
                try:
                    out[name] = fn(channels[name].get("unit"))
                except (UnitError, TypeError, ValueError):
                    out[name] = math.nan
        put("flow", lambda u: convert_flow(m_dot * noise(0.003), "kg/s", u or "kg/s", rho))
        put("p_in", lambda u: pa_to_pressure(p_in * noise(0.001), u or "bar"))
        put("p_out", lambda u: pa_to_pressure(p_out * noise(0.0015), u or "bar"))
        put("temperature", lambda u: t_in if u == "K" else t_in - 273.15)
        put("density", lambda u: convert_density(rho, "kg/m³", u or "kg/m³"))
        return out

    def read(self, channels: dict) -> dict:
        t = time.time() - self.t0
        noise = lambda a: random.gauss(0.0, a)  # noqa: E731
        tau = 2 * math.pi

        n1 = 0.78 + 0.17 * math.sin(tau * t / 90.0)
        s1 = 0.50 + 0.58 * math.sin(tau * t / 40.0 + 0.7)
        q1, pr1, _ = stage1_point(n1, s1)
        p_in1 = P_ATM_BAR + noise(0.002)
        temp1 = 20.0 + 5.0 * math.sin(tau * t / 300.0)
        rho1 = p_in1 * 1e5 / (R_AIR * (temp1 + 273.15))

        n2 = 0.80 + 0.15 * math.sin(tau * t / 70.0 + 1.0)
        s2 = 0.50 + 0.47 * math.sin(tau * t / 55.0)
        v2, pout2, _ = stage2_point(n2, s2)
        p_in2 = STAGE2_P_IN_BAR + noise(0.003)
        temp2 = STAGE2_T_C + 2.0 * math.sin(tau * t / 200.0)
        rho_nom = STAGE2_P_IN_BAR * 1e5 / (R_AIR * (STAGE2_T_C + 273.15))
        rho2 = p_in2 * 1e5 / (R_AIR * (temp2 + 273.15))
        v2 *= rho_nom / rho2  # aynı kütlesel debi, gerçek yoğunlukla hacim

        native = {
            "flow1": q1 * (1 + noise(0.004)), "p_in1": p_in1, "p_out1": pr1 * p_in1 * (1 + noise(0.002)),
            "temp1": temp1 + noise(0.05), "rho1": rho1,
            "flow2": v2 * (1 + noise(0.004)), "p_in2": p_in2, "p_out2": pout2 * (1 + noise(0.002)),
            "temp2": temp2 + noise(0.05), "rho2": rho2,
        }
        out = {}
        for name, ch in channels.items():
            if name not in native:
                out[name] = math.nan
                continue
            out[name] = self._to_unit(native[name], self.NATIVE_UNITS[name], ch.get("unit"), rho1 if name.endswith("1") else rho2)
        for k, (pid, track) in enumerate(sorted(self.tracks.items())):
            out.update(self._track_values(track, t, 1.3 * k, channels))
        return out

    @staticmethod
    def _to_unit(value, native, target, rho):
        if not target or target == native:
            return value
        try:
            t = normalize_unit(target)
            if native in ("kg/s", "m³/hr"):
                return convert_flow(value, native, t, rho)
            if native == "bar":
                return pa_to_pressure(pressure_to_pa(value, "bar"), t)
            if native == "kg/m³":
                return convert_density(value, native, t)
        except UnitError:
            pass
        return value


# ============================================================ PLC handler
class PlcHandler:
    def __init__(self, config: dict | None = None):
        self._lock = threading.Lock()
        self._cfg_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._conn = None
        self._sim = SimulatedPlant()
        self._config: dict = {}
        self._conn_key = None
        self._sub_key = None
        self._subs: dict = {}          # kanal -> (h_notif, h_user)
        self._raw: dict = {}           # kanal -> son ham değer (abonelik)
        self._raw_t: dict = {}         # kanal -> son güncelleme zamanı
        self._n_updates = 0
        self._rate_t0 = time.time()
        self._rate = 0.0
        self._snapshot = {"t": 0.0, "connected": False, "source": "none", "values": {},
                          "error": None, "reconnects": 0, "latency_ms": None, "mode": None,
                          "plc_state": None, "channel_errors": {}, "notifications": 0,
                          "updates_per_s": None,
                          "pyads_available": pyads is not None, "pyads_error": _PYADS_ERR}
        self._backoff = 1.0
        self._sum_read_ok = True
        if config:
            self.configure(config)

    # ------------------------------------------------------------ yaşam döngüsü
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="plc-reader", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._close()

    def configure(self, config: dict):
        """Yeni yapılandırma. Bağlantı parametreleri değişirse yeniden bağlanır,
        kanal/abonelik parametreleri değişirse yeniden abone olur."""
        cfg = copy.deepcopy(config)
        key = (cfg.get("ams_net_id"), int(cfg.get("port", 851)), cfg.get("ip"),
               cfg.get("local_ams_net_id"), bool(cfg.get("simulate")), cfg.get("read_mode", "poll"))
        with self._cfg_lock:
            self._config = cfg
            if key != self._conn_key:
                self._conn_key = key
                self._backoff = 1.0
                self._sum_read_ok = True
                self._close()
        self._wake.set()

    def set_sim_tracks(self, tracks: dict):
        self._sim.tracks = dict(tracks or {})

    def snapshot(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._snapshot)

    # ------------------------------------------------------------ iç
    def _set(self, **kw):
        with self._lock:
            self._snapshot.update(kw)

    def _unsubscribe(self):
        conn = self._conn
        for name, handles in list(self._subs.items()):
            if conn is not None:
                try:
                    conn.del_device_notification(*handles)
                except Exception:  # noqa: BLE001
                    pass
        self._subs.clear()
        self._sub_key = None

    def _close(self):
        self._unsubscribe()
        conn, self._conn = self._conn, None
        with self._lock:
            self._raw.clear()
            self._raw_t.clear()
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def _connect(self, cfg):
        if pyads is None:
            raise RuntimeError(f"pyads yüklenemedi: {_PYADS_ERR}")
        if cfg.get("local_ams_net_id"):
            try:
                pyads.open_port()
                pyads.set_local_address(cfg["local_ams_net_id"])
            except Exception as exc:  # noqa: BLE001
                log.debug("Yerel AMS adresi ayarlanamadı: %s", exc)
        conn = pyads.Connection(cfg["ams_net_id"], int(cfg.get("port", 851)), cfg.get("ip") or None)
        conn.open()
        if cfg.get("timeout_ms"):
            try:
                conn.set_timeout(int(cfg["timeout_ms"]))
            except Exception:  # noqa: BLE001
                pass
        conn.read_state()  # bağlantıyı gerçekten doğrula
        log.info("PLC bağlandı: %s:%s (%s)", cfg["ams_net_id"], cfg.get("port"), cfg.get("ip"))
        return conn

    # ------------------------------------------------------------ polling
    def _read_plc(self, cfg) -> dict:
        channels = {k: v for k, v in (cfg.get("channels") or {}).items() if v.get("symbol")}
        raw: dict = {}
        if self._sum_read_ok and len(channels) > 1 and hasattr(self._conn, "read_list_by_name"):
            try:
                data = self._conn.read_list_by_name([c["symbol"] for c in channels.values()])
                raw = {name: data.get(c["symbol"]) for name, c in channels.items()}
            except Exception as exc:  # noqa: BLE001
                # bazı eski TwinCAT sürümleri sum-read desteklemez -> tekli okumaya düş
                if "ADS" in type(exc).__name__ or "ads" in str(exc).lower():
                    log.warning("Sum-read başarısız, tekli okumaya geçiliyor: %s", exc)
                    self._sum_read_ok = False
                else:
                    raise
        if not raw:
            for name, c in channels.items():
                raw[name] = self._conn.read_by_name(c["symbol"], _plc_type(c.get("plc_type")))
        return raw

    # ------------------------------------------------------------ abonelik
    def _make_callback(self, name: str, plc_type):
        conn = self._conn

        def callback(notification, data_name):
            # ADS router thread'inde çalışır: yalnız değeri sakla, hızlı dön
            try:
                _h, _ts, value = conn.parse_notification(notification, plc_type)
            except Exception as exc:  # noqa: BLE001
                log.debug("Bildirim çözülemedi (%s): %s", name, exc)
                return
            with self._lock:
                self._raw[name] = value
                self._raw_t[name] = time.time()
                self._n_updates += 1
        return callback

    def _subscribe(self, cfg) -> dict:
        """Tüm kanallara abone olur. Hatalı sembolleri atlayıp hata sözlüğü döndürür."""
        channels = {k: v for k, v in (cfg.get("channels") or {}).items() if v.get("symbol")}
        errors = {}
        # ilk değerleri tek seferde oku (bildirim gelene kadar ekran boş kalmasın)
        try:
            seed = self._read_plc(cfg)
            with self._lock:
                for k, v in seed.items():
                    self._raw[k], self._raw_t[k] = v, time.time()
        except Exception as exc:  # noqa: BLE001
            log.debug("İlk okuma başarısız, bildirimler bekleniyor: %s", exc)
        cycle = max(1, int(cfg.get("cycle_ms", 50)))
        delay = max(0, int(cfg.get("max_delay_ms", 100)))
        for name, c in channels.items():
            try:
                plc_type = _plc_type(c.get("plc_type"))
                attr = pyads.NotificationAttrib(length=ctypes.sizeof(plc_type),
                                                trans_mode=pyads.ADSTRANS_SERVERONCHA,
                                                max_delay=delay, cycle_time=cycle)
                self._subs[name] = self._conn.add_device_notification(
                    c["symbol"], attr, self._make_callback(name, plc_type))
            except Exception as exc:  # noqa: BLE001
                errors[name] = f"{type(exc).__name__}: {exc}"
                log.error("Abonelik başarısız %s (%s): %s", name, c.get("symbol"), exc)
        if channels and not self._subs:
            raise RuntimeError("Hiçbir sembole abone olunamadı: " + "; ".join(errors.values()))
        log.info("ADS abonelik: %d/%d kanal (cycle %d ms, max_delay %d ms)",
                 len(self._subs), len(channels), cycle, delay)
        return errors

    @staticmethod
    def _sub_signature(cfg):
        ch = cfg.get("channels") or {}
        return (tuple(sorted((k, v.get("symbol"), v.get("plc_type")) for k, v in ch.items())),
                int(cfg.get("cycle_ms", 50)), int(cfg.get("max_delay_ms", 100)))

    @staticmethod
    def _scale(raw: dict, channels: dict) -> dict:
        out = {}
        for name, val in raw.items():
            c = channels.get(name, {})
            try:
                out[name] = float(val) * float(c.get("scale", 1.0)) + float(c.get("offset", 0.0))
            except (TypeError, ValueError):
                out[name] = math.nan
        return out

    def _update_rate(self):
        now = time.time()
        if now - self._rate_t0 >= 2.0:
            with self._lock:
                n, self._n_updates = self._n_updates, 0
            self._rate = n / (now - self._rate_t0)
            self._rate_t0 = now
        return round(self._rate, 1)

    # ------------------------------------------------------------ ana döngü
    def _run(self):
        channel_errors: dict = {}
        while not self._stop.is_set():
            with self._cfg_lock:
                cfg = copy.deepcopy(self._config)
            mode = cfg.get("read_mode", "poll")
            poll = max(0.02, float(cfg.get("poll_ms", 200)) / 1000.0)
            period = poll
            channels = cfg.get("channels") or {}
            t_start = time.time()
            try:
                if cfg.get("simulate"):
                    raw = self._sim.read(channels)
                    values = self._scale(raw, {k: {} for k in raw})  # simülasyonda ölçek uygulanmaz
                    self._set(t=time.time(), connected=True, source="simulation", values=values,
                              error=None, mode="simulation", plc_state=None, channel_errors={},
                              latency_ms=round((time.time() - t_start) * 1000, 2))
                else:
                    if self._conn is None:
                        self._conn = self._connect(cfg)
                        self._backoff = 1.0
                    if mode == "notification":
                        period = max(0.2, float(cfg.get("heartbeat_ms", 1000)) / 1000.0)
                        sig = self._sub_signature(cfg)
                        if sig != self._sub_key:
                            self._unsubscribe()
                            channel_errors = self._subscribe(cfg)
                            self._sub_key = sig
                        state = self._conn.read_state()   # heartbeat: bağlantı canlı mı?
                        with self._lock:
                            raw = dict(self._raw)
                        values = self._scale(raw, channels)
                        self._set(t=time.time(), connected=True, source="plc", values=values,
                                  error=None, mode="notification", channel_errors=channel_errors,
                                  plc_state=_state_text(state), notifications=len(self._subs),
                                  updates_per_s=self._update_rate(),
                                  latency_ms=round((time.time() - t_start) * 1000, 2))
                    else:
                        if self._subs:
                            self._unsubscribe()
                        raw = self._read_plc(cfg)
                        values = self._scale(raw, channels)
                        self._set(t=time.time(), connected=True, source="plc", values=values,
                                  error=None, mode="poll", channel_errors={}, notifications=0,
                                  plc_state=None, updates_per_s=None,
                                  latency_ms=round((time.time() - t_start) * 1000, 2))
            except Exception as exc:  # noqa: BLE001
                msg = f"{type(exc).__name__}: {exc}"
                snap = self.snapshot()
                if snap.get("error") != msg:
                    log.error("PLC okuma/bağlantı hatası: %s (yeniden deneme %.0f s)", msg, self._backoff)
                self._close()
                self._set(connected=False, source="plc", error=msg, values={},
                          reconnects=snap.get("reconnects", 0) + 1)
                self._wake.wait(self._backoff)
                self._wake.clear()
                self._backoff = min(self._backoff * 2.0, 15.0)
                continue

            elapsed = time.time() - t_start
            if self._wake.wait(max(0.0, period - elapsed)):
                self._wake.clear()


_ADS_STATES = {0: "INVALID", 1: "IDLE", 2: "RESET", 3: "INIT", 4: "START", 5: "RUN", 6: "STOP",
               7: "SAVECFG", 8: "LOADCFG", 11: "ERROR", 15: "CONFIG", 16: "RECONFIG"}


def _state_text(state):
    try:
        ads_state = state[0] if isinstance(state, (tuple, list)) else state
        return _ADS_STATES.get(int(ads_state), str(ads_state))
    except Exception:  # noqa: BLE001
        return None
