"""
thermo.py
Statik -> Total (durma) dönüşümü ve harita büyüklüklerinin canlı hesabı.

Sahada genellikle yalnız STATİK basınç/sıcaklık ölçülür; kompresör haritaları ise
TOTAL büyüklüklerle (PR TT, PR TS, düzeltilmiş debi) verilir. Boru kesit alanı ve
kütlesel debi biliniyorsa ölçüm noktasındaki hız ve Mach sayısı bulunur:

    V  = ṁ / (ρs · A)
    a  = √(γ · Ps / ρs)            (ideal gaz; sıcaklık gerekmez)
    M  = V / a
    f  = 1 + (γ-1)/2 · M²
    Pt = Ps · f^(γ/(γ-1))          Tt = Ts · f          ρt = ρs · f^(1/(γ-1))

Ölçüm total ise ters yönde sabit nokta iterasyonu ile statik değer bulunur.

Harita büyüklükleri:
    PR TT = Pt_çıkış / Pt_giriş
    PR TS = Ps_çıkış / Pt_giriş
    ṁ_corr = ṁ · √(Tt_giriş / T_ref) / (Pt_giriş / P_ref)     (T_ref=288.15 K, P_ref=101325 Pa)
    V̇      = ṁ / ρt_giriş      (haritadaki VFLOW giriş total yoğunluğuna göredir)

Çıkış yoğunluğu: çıkış sıcaklığı ölçülüyorsa ideal gaz oranından, yoksa
politropik tahminle bulunur:  Tç/Tg = 1 + (PR^((γ-1)/γ) − 1) / η_tahmin
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

T_REF_K = 288.15
P_REF_PA = 101325.0


@dataclass
class ThermoConfig:
    enabled: bool = False          # statik -> total dönüşümü açık mı
    p_in_type: str = "static"      # ölçülen giriş basıncı: static | total
    p_out_type: str = "static"     # ölçülen çıkış basıncı
    t_in_type: str = "static"      # ölçülen giriş sıcaklığı
    t_out_type: str = "static"     # ölçülen çıkış sıcaklığı (varsa)
    d_in_mm: float | None = None   # ölçüm noktasındaki iç çap (giriş)
    d_out_mm: float | None = None  # ölçüm noktasındaki iç çap (çıkış)
    gamma: float = 1.4
    r_gas: float = 287.05
    eta_est: float = 0.80          # çıkış sıcaklığı yoksa tahmin için verim
    t_ref_k: float = T_REF_K
    p_ref_pa: float = P_REF_PA
    legacy_basis: str = "total"    # eski (blok) haritalarda Y ekseni total mı statik mi

    @classmethod
    def from_dict(cls, d: dict | None) -> "ThermoConfig":
        d = dict(d or {})
        cfg = cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})
        for k in ("d_in_mm", "d_out_mm"):
            v = getattr(cfg, k)
            setattr(cfg, k, None if v in (None, "", 0) else float(v))
        for k in ("gamma", "r_gas", "eta_est", "t_ref_k", "p_ref_pa"):
            setattr(cfg, k, float(getattr(cfg, k)))
        if not 1.0 < cfg.gamma < 2.0:
            raise ValueError("γ (izentropik üs) 1 ile 2 arasında olmalı")
        if not 0.1 <= cfg.eta_est <= 1.0:
            raise ValueError("Tahmini verim 0.1–1.0 arasında olmalı")
        for k in ("p_in_type", "p_out_type", "t_in_type", "t_out_type"):
            if getattr(cfg, k) not in ("static", "total"):
                raise ValueError(f"{k}: 'static' veya 'total' olmalı")
        if cfg.legacy_basis not in ("static", "total"):
            raise ValueError("legacy_basis: 'static' veya 'total' olmalı")
        cfg.enabled = bool(cfg.enabled)
        return cfg


def _area(d_mm):
    if not d_mm or d_mm <= 0:
        return None
    d = d_mm / 1000.0
    return math.pi * d * d / 4.0


@dataclass
class Station:
    p_s: float
    p_t: float
    rho_s: float
    rho_t: float
    mach: float = 0.0
    velocity: float = 0.0
    f: float = 1.0              # 1 + (γ-1)/2 M²


def station(m_dot: float, p_meas: float, rho_meas: float, p_type: str,
            area: float | None, gamma: float, warnings: list, tag: str) -> Station:
    """Tek bir ölçüm noktasında statik/total durumu hesaplar."""
    if not area or not m_dot or m_dot <= 0 or not rho_meas or rho_meas <= 0 or p_meas <= 0:
        return Station(p_meas, p_meas, rho_meas, rho_meas)
    g = gamma
    ep, er = g / (g - 1.0), 1.0 / (g - 1.0)

    def mach(p_s, rho_s):
        v = m_dot / (rho_s * area)
        return v, v / math.sqrt(g * p_s / rho_s)

    if p_type == "static":
        p_s, rho_s = p_meas, rho_meas
        v, m = mach(p_s, rho_s)
        f = 1.0 + 0.5 * (g - 1.0) * m * m
        st = Station(p_s, p_s * f ** ep, rho_s, rho_s * f ** er, m, v, f)
    else:
        p_t, rho_t = p_meas, rho_meas
        p_s, rho_s, m, v, f = p_t, rho_t, 0.0, 0.0, 1.0
        for _ in range(40):
            v, m = mach(p_s, rho_s)
            if m >= 0.99:
                m = 0.99
                break
            f_new = 1.0 + 0.5 * (g - 1.0) * m * m
            p_s, rho_s = p_t / f_new ** ep, rho_t / f_new ** er
            if abs(f_new - f) < 1e-10:
                f = f_new
                break
            f = f_new
        st = Station(p_s, p_t, rho_s, rho_t, m, v, f)
    if st.mach > 0.6:
        warnings.append(f"{tag} Mach {st.mach:.2f}: çap/debi değerlerini kontrol edin")
    return st


def compute(cfg: ThermoConfig, *, m_dot: float | None, v_dot: float | None,
            p_in: float, p_out: float, rho_in: float,
            t_in_k: float | None = None, t_out_k: float | None = None) -> dict:
    """
    Ölçümlerden giriş/çıkış statik+total durumlarını ve harita büyüklüklerini hesaplar.
      m_dot  [kg/s]  ölçülen kütlesel debi (veya None)
      v_dot  [m³/s]  ölçülen hacimsel debi, ölçüm (giriş) koşulunda (m_dot yoksa)
      p_in, p_out [Pa] ölçülen mutlak basınçlar (tipleri cfg'de)
      rho_in [kg/m³]  giriş ölçüm koşulundaki yoğunluk (yoğunluk motorundan)
      t_in_k, t_out_k [K] ölçülen sıcaklıklar (opsiyonel)
    """
    w: list[str] = []
    if m_dot is None:
        if v_dot is None:
            raise ValueError("Debi sinyali yok")
        m_dot = rho_in * v_dot
    g = cfg.gamma
    a_in = _area(cfg.d_in_mm) if cfg.enabled else None
    a_out = _area(cfg.d_out_mm) if cfg.enabled else None
    if cfg.enabled and (a_in is None or a_out is None):
        w.append("Total dönüşümü açık ama giriş/çıkış çapı girilmemiş: o tarafta statik = total kabul edildi")

    s_in = station(m_dot, p_in, rho_in, cfg.p_in_type, a_in, g, w, "Giriş")

    # çıkış yoğunluğu (ölçüm koşulunda)
    pr_meas = p_out / p_in if p_in > 0 else float("nan")
    if t_in_k and t_out_k and t_in_k > 0 and t_out_k > 0:
        tau = t_out_k / t_in_k
    else:
        tau = 1.0 + (max(pr_meas, 1e-6) ** ((g - 1.0) / g) - 1.0) / cfg.eta_est
    rho_out = rho_in * pr_meas / tau if math.isfinite(pr_meas) and tau > 0 else rho_in
    s_out = station(m_dot, p_out, rho_out, cfg.p_out_type, a_out, g, w, "Çıkış")

    # sıcaklıklar
    t_in_s = t_in_t = None
    if t_in_k:
        if cfg.t_in_type == "static":
            t_in_s, t_in_t = t_in_k, t_in_k * s_in.f
        else:
            t_in_t, t_in_s = t_in_k, t_in_k / s_in.f
    t_out_s = t_out_t = None
    if t_out_k:
        if cfg.t_out_type == "static":
            t_out_s, t_out_t = t_out_k, t_out_k * s_out.f
        else:
            t_out_t, t_out_s = t_out_k, t_out_k / s_out.f

    m_corr = None
    if t_in_t and s_in.p_t > 0:
        m_corr = m_dot * math.sqrt(t_in_t / cfg.t_ref_k) / (s_in.p_t / cfg.p_ref_pa)

    return {
        "m_dot": m_dot,
        "v_dot_t": m_dot / s_in.rho_t if s_in.rho_t > 0 else None,   # giriş total yoğunluğuna göre
        "m_corr": m_corr,
        "p_in_s": s_in.p_s, "p_in_t": s_in.p_t, "p_out_s": s_out.p_s, "p_out_t": s_out.p_t,
        "rho_in_s": s_in.rho_s, "rho_in_t": s_in.rho_t, "rho_out_s": s_out.rho_s,
        "mach_in": s_in.mach, "mach_out": s_out.mach, "v_in": s_in.velocity, "v_out": s_out.velocity,
        "t_in_s": t_in_s, "t_in_t": t_in_t, "t_out_s": t_out_s, "t_out_t": t_out_t,
        "pr_tt": s_out.p_t / s_in.p_t if s_in.p_t > 0 else None,
        "pr_ts": s_out.p_s / s_in.p_t if s_in.p_t > 0 else None,
        "pr_ss": s_out.p_s / s_in.p_s if s_in.p_s > 0 else None,
        "warnings": w,
    }


def map_coordinate(state: dict, kind: str):
    """Harita büyüklüğünün canlı değerini (SI) döndürür."""
    if kind == "mflow":
        return state["m_dot"]
    if kind == "vflow":
        return state["v_dot_t"]
    if kind == "mflow_corr":
        if state["m_corr"] is None:
            raise ValueError("Düzeltilmiş debi için giriş sıcaklığı sinyali gerekli")
        return state["m_corr"]
    if kind == "pr_tt":
        return state["pr_tt"]
    if kind == "pr_ts":
        return state["pr_ts"]
    raise ValueError(f"Bilinmeyen harita büyüklüğü: {kind}")
