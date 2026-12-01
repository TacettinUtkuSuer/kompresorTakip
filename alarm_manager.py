"""
alarm_manager.py
Surge / Choke erken uyarı katmanı.

Surge ve Choke çizgileri harita koordinatlarında (haritanın kendi birimleri)
geometrik sınır olarak tutulur. Çalışma noktası önce harita birimlerine
çevrilir, sonra aynı Y seviyesinde sınır debisi interpolasyonla bulunur:

    Surge marjı  SM = (Q_op - Q_surge(Y_op)) / Q_surge(Y_op)
    Choke marjı  CM = (Q_choke(Y_op) - Q_op) / Q_choke(Y_op)

Durumlar (her çizgi için ayrı):
    OK        marj >= tolerans
    WARNING   0 <= marj < tolerans      (sarı, "SURGE/CHOKE WARNING")
    CRITICAL  marj < 0 (çizgi aşıldı)   (kırmızı)

Titreşimli (flicker) alarmları önlemek için histerezis uygulanır: aktif bir
alarm ancak marj >= tolerans + histerezis olduğunda temizlenir.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass

import numpy as np

from map_parser import CompressorMap, Curve

log = logging.getLogger("alarm")

LEVELS = {"NA": -1, "OK": 0, "WARNING": 1, "CRITICAL": 2}


@dataclass
class AlarmConfig:
    enabled: bool = True
    surge_tolerance: float = 0.05     # %5
    choke_tolerance: float = 0.05
    hysteresis: float = 0.005         # %0.5

    @classmethod
    def from_dict(cls, d: dict | None) -> "AlarmConfig":
        d = d or {}
        cfg = cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})
        # UI yüzde gönderirse (örn. 5) oran'a çevir
        for k in ("surge_tolerance", "choke_tolerance", "hysteresis"):
            v = float(getattr(cfg, k))
            if v >= 1.0:
                v /= 100.0
            setattr(cfg, k, max(0.0, v))
        return cfg


class BoundaryLine:
    """Y -> Q sınır fonksiyonu (uçlarda doğrusal ekstrapolasyon)."""

    def __init__(self, curve: Curve):
        order = np.argsort(curve.y)
        y = np.asarray(curve.y, float)[order]
        q = np.asarray(curve.flow, float)[order]
        ok = np.isfinite(y) & np.isfinite(q)
        y, q = y[ok], q[ok]
        # aynı y değerlerini birleştir (interp monoton x ister)
        uy, inv = np.unique(y, return_inverse=True)
        uq = np.bincount(inv, weights=q) / np.bincount(inv)
        self.y, self.q = uy, uq
        self.valid = len(uy) >= 2

    def flow_at(self, y: float) -> float:
        if not self.valid:
            return math.nan
        ys, qs = self.y, self.q
        if y < ys[0]:
            i0, i1 = 0, 1
        elif y > ys[-1]:
            i0, i1 = -2, -1
        else:
            return float(np.interp(y, ys, qs))
        dy = ys[i1] - ys[i0]
        if dy == 0:
            return float(qs[i0])
        return float(qs[i0] + (qs[i1] - qs[i0]) * (y - ys[i0]) / dy)


class _LineState:
    def __init__(self):
        self.level = "OK"
        self.since = time.time()

    def update(self, margin: float, tol: float, hyst: float) -> str:
        if not math.isfinite(margin):
            new = "NA"
        elif margin < 0:
            new = "CRITICAL"
        elif margin < tol:
            new = "WARNING"
        elif self.level in ("WARNING", "CRITICAL") and margin < tol + hyst:
            new = "WARNING"  # histerezis bandında alarmı koru
        else:
            new = "OK"
        if new != self.level:
            self.level, self.since = new, time.time()
        return new


class AlarmManager:
    """Tek bir plot/harita için alarm durumu."""

    def __init__(self, plot_id: str, config: AlarmConfig | dict | None = None):
        self.plot_id = plot_id
        self.config = config if isinstance(config, AlarmConfig) else AlarmConfig.from_dict(config)
        self._surge: BoundaryLine | None = None
        self._choke: BoundaryLine | None = None
        self._states = {"surge": _LineState(), "choke": _LineState()}
        self.events: list[dict] = []  # son olaylar (UI geçmişi)

    def configure(self, config: AlarmConfig | dict | None):
        self.config = config if isinstance(config, AlarmConfig) else AlarmConfig.from_dict(config)

    def set_map(self, cmap: CompressorMap | None):
        self._surge = BoundaryLine(cmap.surge) if cmap and cmap.surge is not None else None
        self._choke = BoundaryLine(cmap.choke) if cmap and cmap.choke is not None else None
        self._states = {"surge": _LineState(), "choke": _LineState()}

    @staticmethod
    def margins(q: float, y: float, surge: BoundaryLine | None, choke: BoundaryLine | None):
        sm = cm = math.nan
        if surge is not None and surge.valid and math.isfinite(q) and math.isfinite(y):
            qs = surge.flow_at(y)
            if math.isfinite(qs) and qs > 0:
                sm = (q - qs) / qs
        if choke is not None and choke.valid and math.isfinite(q) and math.isfinite(y):
            qc = choke.flow_at(y)
            if math.isfinite(qc) and qc > 0:
                cm = (qc - q) / qc
        return sm, cm

    def evaluate(self, q_map: float | None, y_map: float | None) -> dict:
        """
        q_map, y_map: çalışma noktası HARİTA birimlerinde.
        Dönüş: {"level", "type", "message", "surge": {...}, "choke": {...}}
        """
        cfg = self.config
        q = math.nan if q_map is None else float(q_map)
        y = math.nan if y_map is None else float(y_map)
        sm, cm = self.margins(q, y, self._surge, self._choke)

        if not cfg.enabled:
            return {"level": "OK", "type": None, "message": "Alarm devre dışı",
                    "surge": _fmt(sm, "OK"), "choke": _fmt(cm, "OK"), "enabled": False}

        s_level = self._states["surge"].update(sm, cfg.surge_tolerance, cfg.hysteresis)
        c_level = self._states["choke"].update(cm, cfg.choke_tolerance, cfg.hysteresis)

        worst, kind = "OK", None
        for name, lvl in (("surge", s_level), ("choke", c_level)):
            if LEVELS[lvl] > LEVELS[worst]:
                worst, kind = lvl, name
        if s_level == "NA" and c_level == "NA":
            worst = "NA"

        msg = ""
        if kind == "surge":
            msg = "SURGE WARNING" if worst == "WARNING" else "SURGE CRITICAL — POMPA SINIRI AŞILDI"
        elif kind == "choke":
            msg = "CHOKE WARNING" if worst == "WARNING" else "CHOKE CRITICAL — TIKANMA SINIRI AŞILDI"

        self._record(kind, worst, sm if kind == "surge" else cm)
        return {"level": worst, "type": kind, "message": msg, "enabled": True,
                "surge": _fmt(sm, s_level), "choke": _fmt(cm, c_level)}

    _last_logged = None

    def _record(self, kind, level, margin):
        key = (kind, level)
        if key == self._last_logged:
            return
        self._last_logged = key
        if level in ("WARNING", "CRITICAL"):
            ev = {"t": time.time(), "plot": self.plot_id, "type": kind, "level": level,
                  "margin": None if not math.isfinite(margin) else round(margin * 100, 2)}
            self.events.append(ev)
            self.events = self.events[-200:]
            log.warning("[%s] %s %s (marj %% %s)", self.plot_id, kind.upper(), level, ev["margin"])


def _fmt(margin: float, level: str) -> dict:
    return {"margin_pct": None if not math.isfinite(margin) else round(margin * 100.0, 2),
            "level": level}
