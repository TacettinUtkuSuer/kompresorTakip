"""
density_engine.py
Termodinamik yoğunluk (ρ) motoru. Üç mod:

    plc    : ρ canlı PLC sensöründen okunur (birimi config'de belirtilir)
    manual : kullanıcı sabit değer girer (örn. 1.225 kg/m³)
    ideal  : ideal gaz, ρ = P / (R·T)  (giriş basıncı + giriş sıcaklığı sinyali gerekir)
    lut    : .csv tablosundan anlık interpolasyon
               - 2 sütun  : T, rho          (1-D, numpy.interp)
               - 3 sütun  : T, P, rho       (2-D, scipy LinearNDInterpolator,
                                             konveks gövde dışında en yakın komşu)

Motor her zaman kg/m³ döndürür; UI gösterimi için convert_density kullanılır.
"""
from __future__ import annotations

import io
import logging
import math
import threading
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from unit_converter import convert_density, normalize_unit, pressure_to_pa

log = logging.getLogger("density")

VALID_MODES = ("plc", "manual", "lut", "ideal")


class DensityError(RuntimeError):
    pass


@dataclass
class DensityConfig:
    mode: str = "manual"
    manual_value: float = 1.225
    unit: str = "kg/m³"               # manuel değerin ve LUT rho sütununun birimi
    plc_unit: str = "kg/m³"           # PLC sensörünün gönderdiği birim
    lut_file: str | None = None       # storage_manager içindeki LUT adı
    lut_pressure_unit: str = "bar"    # 2-D LUT'ta P sütununun birimi
    fallback_value: float = 1.225     # hata durumunda kullanılacak [kg/m³]
    r_gas: float = 287.05             # ideal gaz modu için özgül gaz sabiti [J/(kg·K)]

    @classmethod
    def from_dict(cls, d: dict | None) -> "DensityConfig":
        d = d or {}
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        cfg = cls(**known)
        if cfg.mode not in VALID_MODES:
            raise DensityError(f"Geçersiz yoğunluk modu: {cfg.mode}")
        return cfg


class LookupTable:
    """T→ρ veya (T,P)→ρ tablosu."""

    def __init__(self, df: pd.DataFrame, pressure_unit: str = "bar"):
        df = df.dropna()
        cols = [c.strip().lower() for c in df.columns]
        df.columns = cols
        self.pressure_unit = pressure_unit
        if len(cols) < 2:
            raise DensityError("LUT en az 2 sütun içermeli (T, rho)")

        # sütunları isimden veya sıradan tespit et
        t_col = next((c for c in cols if c in ("t", "temp", "temperature", "sicaklik")), cols[0])
        rho_col = next((c for c in cols if c in ("rho", "density", "yogunluk")), cols[-1])
        p_col = next((c for c in cols if c in ("p", "pressure", "basinc")), None)
        if p_col is None and len(cols) >= 3:
            p_col = [c for c in cols if c not in (t_col, rho_col)][0]

        self.dim = 2 if p_col else 1
        if self.dim == 1:
            d = df[[t_col, rho_col]].astype(float).sort_values(t_col)
            d = d.groupby(t_col, as_index=False).mean()
            self._t = d[t_col].to_numpy()
            self._rho = d[rho_col].to_numpy()
            if len(self._t) < 2:
                raise DensityError("1-D LUT en az 2 satır içermeli")
        else:
            from scipy.interpolate import (LinearNDInterpolator, NearestNDInterpolator,
                                           RegularGridInterpolator)
            d = df[[t_col, p_col, rho_col]].astype(float)
            d = d.groupby([t_col, p_col], as_index=False)[rho_col].mean()
            pts = d[[t_col, p_col]].to_numpy()
            vals = d[rho_col].to_numpy()
            if len(pts) < 3:
                raise DensityError("2-D LUT en az 3 satır içermeli")
            ts, ps = np.unique(pts[:, 0]), np.unique(pts[:, 1])
            self._grid = None
            if len(ts) >= 2 and len(ps) >= 2 and len(ts) * len(ps) == len(pts):
                # tam ızgara -> bilineer interpolasyon (tablo sınırlarına sabitlenir)
                pivot = d.pivot(index=t_col, columns=p_col, values=rho_col).loc[ts, ps].to_numpy()
                self._grid = RegularGridInterpolator((ts, ps), pivot)
                self._bounds = (ts[0], ts[-1], ps[0], ps[-1])
            else:
                self._lin = LinearNDInterpolator(pts, vals)
                self._near = NearestNDInterpolator(pts, vals)
        self.rows = len(df)

    @classmethod
    def from_csv_text(cls, text: str, pressure_unit: str = "bar") -> "LookupTable":
        # ; veya , ayraçlı dosyaları otomatik algıla, # yorum satırlarını at
        df = pd.read_csv(io.StringIO(text), sep=None, engine="python", comment="#")
        return cls(df, pressure_unit)

    def __call__(self, temperature: float, pressure_pa: float | None = None) -> float:
        if self.dim == 1:
            # tablo dışında uç değerlere sabitlenir (clamp)
            return float(np.interp(temperature, self._t, self._rho))
        if pressure_pa is None:
            raise DensityError("2-D LUT için basınç değeri gerekli")
        p = pressure_pa / pressure_to_pa(1.0, self.pressure_unit)
        if self._grid is not None:
            t0, t1, p0, p1 = self._bounds
            return float(self._grid([[min(max(temperature, t0), t1), min(max(p, p0), p1)]])[0])
        v = float(self._lin(temperature, p))
        if not math.isfinite(v):
            v = float(self._near(temperature, p))
        return v


class DensityEngine:
    """Bir plota ait yoğunluk hesaplayıcı. Thread-safe."""

    def __init__(self, config: DensityConfig | dict | None = None, lut_loader=None):
        self._lock = threading.Lock()
        self._lut_loader = lut_loader  # callable(name) -> csv metni
        self._lut: LookupTable | None = None
        self._lut_key = None
        self.last_error: str | None = None
        self.config = DensityConfig()
        self.configure(config)

    def configure(self, config: DensityConfig | dict | None):
        cfg = config if isinstance(config, DensityConfig) else DensityConfig.from_dict(config)
        with self._lock:
            self.config = cfg
            if cfg.mode == "lut":
                self._load_lut()

    def _load_lut(self):
        cfg = self.config
        key = (cfg.lut_file, cfg.lut_pressure_unit)
        if key == self._lut_key and self._lut is not None:
            return
        self._lut, self._lut_key = None, None
        if not cfg.lut_file:
            self.last_error = "LUT dosyası seçilmedi"
            return
        if self._lut_loader is None:
            self.last_error = "LUT yükleyici tanımlı değil"
            return
        try:
            text = self._lut_loader(cfg.lut_file)
            self._lut = LookupTable.from_csv_text(text, cfg.lut_pressure_unit)
            self._lut_key = key
            self.last_error = None
            log.info("LUT yüklendi: %s (%d-D, %d satır)", cfg.lut_file, self._lut.dim, self._lut.rows)
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"LUT yüklenemedi: {exc}"
            log.error(self.last_error)

    def compute(self, temperature: float | None = None,
                pressure_pa: float | None = None,
                plc_density: float | None = None,
                temperature_k: float | None = None) -> tuple[float, str]:
        """
        (rho [kg/m³], kaynak) döndürür. Hata olursa fallback değeri ve
        kaynak='fallback' döner; UI bunu uyarı olarak gösterir.
        """
        with self._lock:
            cfg = self.config
            try:
                if cfg.mode == "manual":
                    rho = convert_density(float(cfg.manual_value), cfg.unit, "kg/m³")
                elif cfg.mode == "ideal":
                    if temperature_k is None or temperature_k <= 0:
                        raise DensityError("İdeal gaz modu için giriş sıcaklığı sinyali gerekli")
                    if not pressure_pa or pressure_pa <= 0:
                        raise DensityError("İdeal gaz modu için giriş basıncı gerekli")
                    rho = pressure_pa / (float(cfg.r_gas) * temperature_k)
                elif cfg.mode == "plc":
                    if plc_density is None:
                        raise DensityError("PLC yoğunluk sinyali yok")
                    rho = convert_density(float(plc_density), cfg.plc_unit, "kg/m³")
                else:  # lut
                    if self._lut is None:
                        self._load_lut()
                    if self._lut is None:
                        raise DensityError(self.last_error or "LUT hazır değil")
                    if temperature is None:
                        raise DensityError("LUT için sıcaklık sinyali yok")
                    rho = convert_density(self._lut(temperature, pressure_pa), cfg.unit, "kg/m³")
                if not math.isfinite(rho) or rho <= 0:
                    raise DensityError(f"Geçersiz yoğunluk: {rho}")
                self.last_error = None if cfg.mode != "lut" or self._lut else self.last_error
                return rho, cfg.mode
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
                return float(cfg.fallback_value), "fallback"


def validate_lut_text(text: str, pressure_unit: str = "bar") -> dict:
    """Yükleme sırasında LUT'u doğrular; özet bilgi döndürür."""
    normalize_unit(pressure_unit)
    lut = LookupTable.from_csv_text(text, pressure_unit)
    return {"dim": lut.dim, "rows": lut.rows}
