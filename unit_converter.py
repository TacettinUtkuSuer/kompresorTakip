"""
unit_converter.py
Basınç, debi ve yoğunluk için saf matematiksel birim dönüşümleri.

Kanonik (SI) temsil:
    * Basınç   -> Pa (mutlak)
    * Kütlesel debi -> kg/s
    * Hacimsel debi -> m³/s
    * Yoğunluk -> kg/m³

Özel Y ekseni büyüklükleri:
    * "PR"   (Pressure Ratio) = P_çıkış / P_giriş            (boyutsuz)
    * "head" (Pressure Head)  = (P_çıkış - P_giriş) / (ρ·g)  [m]
Bu ikisi dönüşüm için giriş basıncı (p_in, Pa) ve yoğunluk (rho, kg/m³) ister.
"""
from __future__ import annotations

import math

G = 9.80665  # m/s²

# ---------------------------------------------------------------- basınç
PRESSURE_TO_PA = {
    "Pa": 1.0,
    "kPa": 1e3,
    "bar": 1e5,
    "mbar": 1e2,
}
PRESSURE_SPECIAL = ("PR", "head")
PRESSURE_UNITS = list(PRESSURE_TO_PA) + list(PRESSURE_SPECIAL)

PRESSURE_LABELS = {
    "Pa": "Pa", "kPa": "kPa", "bar": "Bar", "mbar": "mBar",
    "PR": "Pressure Ratio [-]", "head": "Pressure Head [m]",
}

# ---------------------------------------------------------------- debi
MASS_FLOW_TO_KGS = {
    "kg/s": 1.0,
    "kg/h": 1.0 / 3600.0,
    "kg/dk": 1.0 / 60.0,
}
VOL_FLOW_TO_M3S = {
    "LPM": 1e-3 / 60.0,
    "m³/dk": 1.0 / 60.0,
    "m³/hr": 1.0 / 3600.0,
    "m³/sn": 1.0,
}
FLOW_UNITS = list(MASS_FLOW_TO_KGS) + list(VOL_FLOW_TO_M3S)

# ---------------------------------------------------------------- yoğunluk
DENSITY_TO_KGM3 = {
    "kg/m³": 1.0,
    "g/cm³": 1000.0,
    "g/L": 1.0,
    "lb/ft³": 16.018463373960138,
}
DENSITY_UNITS = list(DENSITY_TO_KGM3)

# ASCII takma adlar (txt dosyaları / eski presetler için)
_ALIASES = {
    "pa": "Pa", "kpa": "kPa", "bar": "bar", "mbar": "mbar",
    "pr": "PR", "ratio": "PR", "pressure_ratio": "PR", "head": "head", "m": "head",
    "kg/s": "kg/s", "kg/h": "kg/h", "kg/hr": "kg/h", "kg/dk": "kg/dk", "kg/min": "kg/dk",
    "lpm": "LPM", "l/min": "LPM", "l/dk": "LPM",
    "m3/dk": "m³/dk", "m3/min": "m³/dk", "m³/dk": "m³/dk", "m³/min": "m³/dk",
    "m3/hr": "m³/hr", "m3/h": "m³/hr", "m³/hr": "m³/hr", "m³/h": "m³/hr",
    "m^3/dk": "m³/dk", "m^3/min": "m³/dk", "m^3/hr": "m³/hr", "m^3/h": "m³/hr",
    "m^3/sn": "m³/sn", "m^3/s": "m³/sn",
    "m3/sn": "m³/sn", "m3/s": "m³/sn", "m³/sn": "m³/sn", "m³/s": "m³/sn",
    "kg/m3": "kg/m³", "kg/m³": "kg/m³", "g/cm3": "g/cm³", "g/cm³": "g/cm³",
    "g/l": "g/L", "lb/ft3": "lb/ft³", "lb/ft³": "lb/ft³",
}


class UnitError(ValueError):
    pass


def normalize_unit(unit: str) -> str:
    """Kullanıcı/dosya kaynaklı birim yazımını kanonik anahtara çevirir."""
    if unit is None:
        raise UnitError("Birim boş olamaz")
    u = str(unit).strip()
    for table in (PRESSURE_TO_PA, MASS_FLOW_TO_KGS, VOL_FLOW_TO_M3S, DENSITY_TO_KGM3):
        if u in table:
            return u
    if u in PRESSURE_SPECIAL:
        return u
    key = u.lower().replace(" ", "")
    if key in _ALIASES:
        return _ALIASES[key]
    raise UnitError(f"Bilinmeyen birim: {unit!r}")


def is_mass_flow(unit: str) -> bool:
    return normalize_unit(unit) in MASS_FLOW_TO_KGS


def is_vol_flow(unit: str) -> bool:
    return normalize_unit(unit) in VOL_FLOW_TO_M3S


def _check_rho(rho):
    if rho is None or not math.isfinite(rho) or rho <= 0:
        raise UnitError("Bu dönüşüm için pozitif bir yoğunluk (ρ) gerekli")


# ================================================================ yoğunluk
def convert_density(value, from_unit: str, to_unit: str):
    f, t = normalize_unit(from_unit), normalize_unit(to_unit)
    if f not in DENSITY_TO_KGM3 or t not in DENSITY_TO_KGM3:
        raise UnitError(f"Yoğunluk birimi değil: {from_unit} -> {to_unit}")
    return value * DENSITY_TO_KGM3[f] / DENSITY_TO_KGM3[t]


# ================================================================ debi
def flow_to_si(value, unit: str):
    """(değer, 'mass'|'vol') döndürür: kg/s veya m³/s."""
    u = normalize_unit(unit)
    if u in MASS_FLOW_TO_KGS:
        return value * MASS_FLOW_TO_KGS[u], "mass"
    if u in VOL_FLOW_TO_M3S:
        return value * VOL_FLOW_TO_M3S[u], "vol"
    raise UnitError(f"Debi birimi değil: {unit}")


def convert_flow(value, from_unit: str, to_unit: str, rho: float | None = None):
    """
    Debi dönüşümü. Kütlesel <-> hacimsel geçişte rho [kg/m³] zorunludur:
        ṁ = ρ · V̇
    value skaler veya numpy dizisi olabilir.
    """
    si, kind_from = flow_to_si(value, from_unit)
    t = normalize_unit(to_unit)
    kind_to = "mass" if t in MASS_FLOW_TO_KGS else "vol" if t in VOL_FLOW_TO_M3S else None
    if kind_to is None:
        raise UnitError(f"Debi birimi değil: {to_unit}")
    if kind_from != kind_to:
        _check_rho(rho)
        si = si * rho if kind_from == "vol" else si / rho
    if kind_to == "mass":
        return si / MASS_FLOW_TO_KGS[t]
    return si / VOL_FLOW_TO_M3S[t]


# ================================================================ basınç
def pressure_to_pa(value, unit: str):
    u = normalize_unit(unit)
    if u not in PRESSURE_TO_PA:
        raise UnitError(f"Mutlak basınç birimi değil: {unit}")
    return value * PRESSURE_TO_PA[u]


def pa_to_pressure(value_pa, unit: str):
    u = normalize_unit(unit)
    if u not in PRESSURE_TO_PA:
        raise UnitError(f"Mutlak basınç birimi değil: {unit}")
    return value_pa / PRESSURE_TO_PA[u]


def convert_pressure(value, from_unit: str, to_unit: str,
                     p_in: float | None = None, rho: float | None = None):
    """
    Y ekseni dönüşümü. value 'from_unit' cinsinden çıkış tarafı büyüklüğüdür.
        Pa/kPa/bar/mbar : mutlak çıkış basıncı
        PR              : P_out / P_in           (p_in [Pa] gerekli)
        head            : (P_out - P_in)/(ρ g)   (p_in [Pa] ve rho gerekli)
    """
    f, t = normalize_unit(from_unit), normalize_unit(to_unit)
    if f == t:
        return value

    # 1) kanonik: mutlak çıkış basıncı [Pa]
    if f in PRESSURE_TO_PA:
        p_out = value * PRESSURE_TO_PA[f]
    elif f == "PR":
        if p_in is None:
            raise UnitError("PR dönüşümü için giriş basıncı gerekli")
        p_out = value * p_in
    elif f == "head":
        if p_in is None:
            raise UnitError("Head dönüşümü için giriş basıncı gerekli")
        _check_rho(rho)
        p_out = p_in + value * rho * G
    else:
        raise UnitError(f"Basınç birimi değil: {from_unit}")

    # 2) hedef
    if t in PRESSURE_TO_PA:
        return p_out / PRESSURE_TO_PA[t]
    if t == "PR":
        if not p_in:
            raise UnitError("PR dönüşümü için sıfırdan farklı giriş basıncı gerekli")
        return p_out / p_in
    if t == "head":
        if p_in is None:
            raise UnitError("Head dönüşümü için giriş basıncı gerekli")
        _check_rho(rho)
        return (p_out - p_in) / (rho * G)
    raise UnitError(f"Basınç birimi değil: {to_unit}")


def unit_catalog() -> dict:
    """UI açılır listeleri için birim kataloğu."""
    return {
        "pressure": PRESSURE_UNITS,
        "pressure_labels": PRESSURE_LABELS,
        "flow_mass": list(MASS_FLOW_TO_KGS),
        "flow_vol": list(VOL_FLOW_TO_M3S),
        "density": DENSITY_UNITS,
    }
