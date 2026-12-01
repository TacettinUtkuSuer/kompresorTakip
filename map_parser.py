"""
map_parser.py
Kompresör haritası (.txt) okuyucu ve birim dönüştürücü.

Dosya formatı (ayrıntılar README.md'de):

    # yorum satırı
    @name       Kademe-1 Kompresör
    @flow_unit  kg/s          # X ekseni birimi
    @y_unit     PR            # Pa | kPa | bar | mbar | PR | head
    @ref_p_in   1.01325 bar   # (ops.) PR/head <-> mutlak basınç dönüşümü için referans giriş basıncı
    @ref_rho    1.225 kg/m3   # (ops.) kütlesel <-> hacimsel dönüşüm için referans yoğunluk

    [SPEED 60000]             # hız çizgisi (etiket serbest)
    0.20  1.80  0.70          # debi  y  [verim]
    ...
    [SURGE]                   # (ops.) yoksa hız çizgilerinin min-debi uçlarından türetilir
    [CHOKE]                   # (ops.) yoksa hız çizgilerinin max-debi uçlarından türetilir
    [EFF 0.78]                # (ops.) hazır iso-verim eğrisi

Sütun ayracı boşluk, tab, virgül veya noktalı virgül olabilir.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from unit_converter import (UnitError, convert_density, convert_flow, convert_pressure,
                            is_mass_flow, normalize_unit, pressure_to_pa)


class MapParseError(ValueError):
    pass


@dataclass
class Curve:
    label: str
    flow: np.ndarray
    y: np.ndarray
    eff: np.ndarray | None = None

    def to_dict(self):
        d = {"label": self.label, "flow": _clean(self.flow), "y": _clean(self.y)}
        if self.eff is not None:
            d["eff"] = _clean(self.eff)
        return d


def _clean(arr) -> list:
    """NaN/inf -> None (JSON uyumlu)."""
    return [float(v) if np.isfinite(v) else None for v in np.asarray(arr, dtype=float)]


@dataclass
class CompressorMap:
    name: str
    flow_unit: str
    y_unit: str
    speed_lines: list[Curve] = field(default_factory=list)
    surge: Curve | None = None
    choke: Curve | None = None
    eff_lines: list[Curve] = field(default_factory=list)
    ref_p_in_pa: float | None = None
    ref_rho: float | None = None
    surge_derived: bool = False
    choke_derived: bool = False
    # Harita büyüklüklerinin fiziksel anlamı (çalışma noktası bu büyüklüğe göre hesaplanır)
    #   x_kind: "mflow" | "vflow" | "mflow_corr"
    #   y_kind: "legacy" (y_unit'e göre) | "pr_tt" | "pr_ts"
    x_kind: str = "mflow"
    y_kind: str = "legacy"
    x_label: str | None = None
    y_label: str | None = None
    contour_label: str | None = None
    design: dict | None = None          # haritadan çıkarılan tasarım giriş koşulları
    fmt: str = "blocks"                 # "blocks" (eski .txt) | "table" (STAGE satırlı)

    # ------------------------------------------------------------ özet
    def summary(self) -> dict:
        return {
            "name": self.name, "flow_unit": self.flow_unit, "y_unit": self.y_unit,
            "x_kind": self.x_kind, "y_kind": self.y_kind, "format": self.fmt,
            "x_label": self.x_label, "y_label": self.y_label, "contour_label": self.contour_label,
            "design": self.design, "extra_points": getattr(self, "extra_points", 0),
            "view": getattr(self, "view", None),
            "speed_lines": len(self.speed_lines), "eff_lines": len(self.eff_lines),
            "has_surge": self.surge is not None, "has_choke": self.choke is not None,
            "surge_derived": self.surge_derived, "choke_derived": self.choke_derived,
            "has_eff_data": any(c.eff is not None for c in self.speed_lines),
        }

    # ------------------------------------------------------------ dönüşüm
    def converted(self, x_unit: str, y_unit: str,
                  live_p_in_pa: float | None, live_rho: float | None) -> dict:
        """
        Haritayı görüntü birimlerine çevirir. Referans koşullar dosyada varsa
        onlar, yoksa canlı değerler kullanılır. Dönüşüm yapılamazsa UnitError.
        """
        p_in = self.ref_p_in_pa if self.ref_p_in_pa is not None else live_p_in_pa
        rho = self.ref_rho if self.ref_rho is not None else live_rho
        if self.x_kind == "mflow_corr" and not is_mass_flow(x_unit):
            raise UnitError("Düzeltilmiş (corrected) debi hacimsel birime çevrilemez; kütlesel birim seçin")

        def conv(c: Curve | None):
            if c is None:
                return None
            d = c.to_dict()
            d["flow"] = _clean(convert_flow(c.flow, self.flow_unit, x_unit, rho))
            d["y"] = _clean(convert_pressure(c.y, self.y_unit, y_unit, p_in, rho))
            return d

        return {
            "summary": self.summary(),
            "speed_lines": [conv(c) for c in self.speed_lines],
            "surge": conv(self.surge),
            "choke": conv(self.choke),
            "eff_lines": [conv(c) for c in self.eff_lines],
            "eff_contour": self._eff_contour(x_unit, y_unit, p_in, rho),
            "conditions": {"p_in_pa": p_in, "rho": rho,
                           "p_in_source": "map" if self.ref_p_in_pa is not None else "live",
                           "rho_source": "map" if self.ref_rho is not None else "live"},
        }

    def _eff_contour(self, x_unit, y_unit, p_in, rho, n=60):
        """Hız çizgilerinde verim sütunu varsa iso-verim konturu için ızgara üretir."""
        pts, vals = [], []
        for c in self.speed_lines:
            if c.eff is None:
                continue
            for q, y, e in zip(c.flow, c.y, c.eff):
                if np.isfinite(e):
                    pts.append((q, y))
                    vals.append(e)
        if len(pts) < 6:
            return None
        try:
            from scipy.interpolate import griddata
            pts = np.asarray(pts)
            vals = np.asarray(vals)
            # normalize edilmiş uzayda interpolasyon (eksen ölçekleri çok farklı olabilir)
            mn, mx = pts.min(axis=0), pts.max(axis=0)
            span = np.where(mx - mn == 0, 1, mx - mn)
            gx = np.linspace(mn[0], mx[0], n)
            gy = np.linspace(mn[1], mx[1], n)
            GX, GY = np.meshgrid(gx, gy)
            Z = griddata((pts - mn) / span, vals,
                         (np.c_[GX.ravel(), GY.ravel()] - mn) / span, method="linear")
            Z = Z.reshape(GX.shape)
            # dönüşüm: debi yalnız X'e, basınç yalnız Y'ye bağlı -> ızgara ekseni ayrı çevrilebilir
            cx = np.asarray(convert_flow(gx, self.flow_unit, x_unit, rho))
            cy = np.asarray(convert_pressure(gy, self.y_unit, y_unit, p_in, rho))
            Zl = [[None if not np.isfinite(v) else round(float(v), 5) for v in row] for row in Z]
            return {"x": _clean(cx), "y": _clean(cy), "z": Zl,
                    "min": float(np.nanmin(vals)), "max": float(np.nanmax(vals))}
        except (UnitError, Exception):  # noqa: BLE001
            return None


_HEADER_RE = re.compile(r"^\[(\w+)\s*(.*?)\]\s*$")
_SPLIT_RE = re.compile(r"[\s,;]+")


def _parse_value_with_unit(text: str, kind: str):
    parts = text.split()
    if not parts:
        raise MapParseError(f"@{kind} değeri boş")
    val = float(parts[0].replace(",", "."))
    unit = parts[1] if len(parts) > 1 else None
    return val, unit


def parse_block_map(text: str, default_name: str = "map") -> CompressorMap:
    meta = {"name": default_name, "flow_unit": "kg/s", "y_unit": "PR"}
    ref_p_in = None
    ref_rho = None
    blocks: list[tuple[str, str, list[list[float]]]] = []
    current = None

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            if line.startswith("@"):
                key, _, val = line[1:].partition(" ")
                key, val = key.strip().lower(), val.strip()
                if key == "name":
                    meta["name"] = val
                elif key == "flow_unit":
                    meta["flow_unit"] = normalize_unit(val)
                elif key == "y_unit":
                    meta["y_unit"] = normalize_unit(val)
                elif key == "ref_p_in":
                    v, u = _parse_value_with_unit(val, key)
                    ref_p_in = pressure_to_pa(v, u or "bar")
                elif key == "ref_rho":
                    v, u = _parse_value_with_unit(val, key)
                    ref_rho = convert_density(v, u or "kg/m³", "kg/m³")
                continue
            m = _HEADER_RE.match(line)
            if m:
                current = (m.group(1).upper(), m.group(2).strip(), [])
                blocks.append(current)
                continue
            if current is None:
                raise MapParseError("Veri satırı bir [SPEED ...] / [SURGE] bloğundan önce geldi")
            nums = [t for t in _SPLIT_RE.split(line) if t]
            try:
                row = [float(t) for t in nums]
            except ValueError:
                continue  # sütun başlığı satırı (örn. "flow pr eff") atlanır
            if len(row) < 2:
                raise MapParseError("En az 2 sütun (debi, y) gerekli")
            current[2].append(row)
        except (UnitError, ValueError) as exc:
            raise MapParseError(f"Satır {lineno}: {exc}") from exc

    cmap = CompressorMap(name=meta["name"], flow_unit=meta["flow_unit"], y_unit=meta["y_unit"],
                         ref_p_in_pa=ref_p_in, ref_rho=ref_rho)

    for kind, label, rows in blocks:
        if not rows:
            continue
        arr = np.asarray([r[:3] + [np.nan] * (3 - len(r[:3])) for r in rows], dtype=float)
        eff = arr[:, 2] if np.isfinite(arr[:, 2]).any() else None
        if kind in ("SPEED", "N", "RPM"):
            order = np.argsort(arr[:, 0])
            cmap.speed_lines.append(Curve(label or f"N{len(cmap.speed_lines)+1}",
                                          arr[order, 0], arr[order, 1],
                                          eff[order] if eff is not None else None))
        elif kind == "SURGE":
            cmap.surge = Curve("Surge", arr[:, 0], arr[:, 1])
        elif kind == "CHOKE":
            cmap.choke = Curve("Choke", arr[:, 0], arr[:, 1])
        elif kind in ("EFF", "ETA"):
            cmap.eff_lines.append(Curve(f"η={label}" if label else "η", arr[:, 0], arr[:, 1]))
        else:
            raise MapParseError(f"Bilinmeyen blok: [{kind}]")

    if not cmap.speed_lines and cmap.surge is None:
        raise MapParseError("Haritada hiç [SPEED] veya [SURGE] bloğu yok")

    # hız çizgilerini y seviyesine göre sırala (düşük hız -> yüksek hız)
    cmap.speed_lines.sort(key=lambda c: float(np.nanmean(c.y)))

    if cmap.surge is None and len(cmap.speed_lines) >= 2:
        cmap.surge = Curve("Surge (türetilmiş)",
                           np.array([c.flow[0] for c in cmap.speed_lines]),
                           np.array([c.y[0] for c in cmap.speed_lines]))
        cmap.surge_derived = True
    if cmap.choke is None and len(cmap.speed_lines) >= 2:
        cmap.choke = Curve("Choke (türetilmiş)",
                           np.array([c.flow[-1] for c in cmap.speed_lines]),
                           np.array([c.y[-1] for c in cmap.speed_lines]))
        cmap.choke_derived = True
    return cmap


# =====================================================================
# Tablo formatı (her satır bir büyüklük, her sütun bir harita noktası)
#
#   STAGE MFLOW<TAB>Kg/s<TAB>0.2496<TAB>0.26208 ...
#   STAGE RPM<TAB>rpm<TAB>51000<TAB>51000 ...
#   STAGE PR TT<TAB>-<TAB>1.3024 ...
#
# Satır sayısı/sırası serbesttir. Ayraç TAB ya da boşluk olabilir; boşluklu
# satırlarda ilk sayısal değerden hemen önceki kelime birim kabul edilir.
# Noktalar hız (RPM) değerine göre gruplanır; her grubun en düşük debili
# noktası SURGE, en yüksek debili noktası CHOKE sınırını oluşturur.
# =====================================================================
_NUM_RE = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")

X_KINDS = ("mflow", "vflow", "mflow_corr")
Y_KINDS = ("pr_tt", "pr_ts")
GROUP_KINDS = ("speed", "speed_corr")
T_REF_K = 288.15
P_REF_PA = 101325.0


def quantity_kind(name: str) -> str:
    n = re.sub(r"^STAGE\s+", "", name.upper()).replace("_", " ")
    toks = n.split()
    if "VFLOW" in toks or "VOLFLOW" in toks:
        return "vflow"
    if any(t.startswith("WEXIT") for t in toks) or "EXIT" in toks:
        return "other"
    if "MFLOW" in toks or "FLOW" in toks:
        return "mflow_corr" if any(t.startswith("CORR") for t in toks) else "mflow"
    if "RPM" in toks or "SPEED" in toks or "N" == n.strip():
        return "speed_corr" if any(t.startswith("CORR") for t in toks) else "speed"
    if "PR" in toks or "PRESSURE RATIO" in n:
        return "pr_ts" if "TS" in toks else "pr_tt"
    if any(t.startswith("EFF") for t in toks):
        return "eff"
    if "POWER" in toks:
        return "power"
    return "other"


def _is_table(text: str) -> bool:
    rows = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") or line.startswith("@"):
            return False
        if line.upper().startswith("STAGE") or line.count("\t") >= 3:
            rows += 1
        else:
            return False
    return rows >= 2


@dataclass
class TableMap:
    name: str
    quantities: dict            # ad -> {"unit": str, "values": ndarray, "kind": str}
    n_points: int
    design: dict | None = None

    def options(self) -> dict:
        def pick(kinds):
            return [q for q, d in self.quantities.items() if d["kind"] in kinds]
        numeric = list(self.quantities)
        return {"x": pick(X_KINDS), "y": pick(Y_KINDS), "group": pick(GROUP_KINDS),
                "contour": [q for q in numeric if self.quantities[q]["kind"] in ("eff", "power", "other")],
                "units": {q: d["unit"] for q, d in self.quantities.items()},
                "kinds": {q: d["kind"] for q, d in self.quantities.items()}}

    def default_view(self) -> dict:
        o = self.options()

        def first(lst, prefer):
            for k in prefer:
                for q in lst:
                    if self.quantities[q]["kind"] == k:
                        return q
            return lst[0] if lst else None
        contour = next((q for q in o["contour"] if "TT" in q.upper() and self.quantities[q]["kind"] == "eff"),
                       o["contour"][0] if o["contour"] else None)
        return {"x": first(o["x"], ("mflow", "vflow", "mflow_corr")),
                "y": first(o["y"], ("pr_tt", "pr_ts")),
                "group": first(o["group"], ("speed", "speed_corr")),
                "contour": contour}

    def resolve_view(self, view: dict | None) -> dict:
        v = self.default_view()
        o = self.options()
        for key, allowed in (("x", o["x"]), ("y", o["y"]), ("group", o["group"]), ("contour", o["contour"])):
            want = (view or {}).get(key)
            if want in allowed or (key == "contour" and want == ""):
                v[key] = want or None
        return v

    def build(self, view: dict | None = None) -> CompressorMap:
        v = self.resolve_view(view)
        if not v["x"] or not v["y"]:
            raise MapParseError("Haritada debi (MFLOW/VFLOW) ve basınç oranı (PR TT/TS) satırları gerekli")
        if not v["group"]:
            raise MapParseError("Haritada hız çizgilerini ayırmak için RPM satırı gerekli")
        qx, qy, qg = (self.quantities[v[k]] for k in ("x", "y", "group"))
        qc = self.quantities.get(v["contour"]) if v["contour"] else None
        x, y, g = qx["values"], qy["values"], qg["values"]
        c = qc["values"] if qc else None

        keys = np.round(g, 6)
        valid = np.isfinite(keys) & np.isfinite(x) & np.isfinite(y)
        # Ardışık aynı-RPM blokları hız çizgisidir; RPM'i her noktada değişen tekil
        # noktalar (ör. çalışma/tasarım hattı) ayrı bir seri olarak tutulur.
        in_line = np.zeros(len(keys), bool)
        i = 0
        while i < len(keys):
            j = i
            while j + 1 < len(keys) and keys[j + 1] == keys[i]:
                j += 1
            if j > i:
                in_line[i:j + 1] = True
            i = j + 1
        in_line &= valid
        if len(np.unique(keys[in_line])) < 2:   # sırasız dosya: bloklama yok, hepsini grupla
            in_line = valid.copy()
        extra_idx = np.where(valid & ~in_line)[0]

        def label(gv):
            return f"{gv:.0f} {qg['unit']}" if abs(gv) >= 100 else f"{gv:g} {qg['unit']}"

        lines = []
        for gv in np.unique(keys[in_line]):
            idx = np.where(in_line & (keys == gv))[0]
            if len(idx) < 2:
                continue
            idx = idx[np.argsort(x[idx])]
            lines.append((gv, Curve(label(gv), x[idx], y[idx], c[idx] if c is not None else None)))
        extra = None
        if len(extra_idx) >= 2:
            e = extra_idx[np.argsort(keys[extra_idx])]
            extra = Curve("Ek seri (tekil RPM noktaları)", x[e], y[e])
        if len(lines) < 2:
            raise MapParseError("En az 2 hız çizgisi (RPM grubu) gerekli")
        lines.sort(key=lambda t: t[0])
        speed_lines = [cv for _, cv in lines]

        x_unit = normalize_unit(qx["unit"])
        cmap = CompressorMap(
            name=self.name, flow_unit=x_unit, y_unit="PR", speed_lines=speed_lines,
            surge=Curve("Surge (harita sınırı)", np.array([cv.flow[0] for cv in speed_lines]),
                        np.array([cv.y[0] for cv in speed_lines])),
            choke=Curve("Choke (harita sınırı)", np.array([cv.flow[-1] for cv in speed_lines]),
                        np.array([cv.y[-1] for cv in speed_lines])),
            surge_derived=True, choke_derived=True,
            x_kind=qx["kind"], y_kind=qy["kind"], x_label=v["x"], y_label=v["y"],
            contour_label=v["contour"], design=self.design, fmt="table",
            ref_rho=(self.design or {}).get("rho_in"),
        )
        if extra is not None:
            cmap.eff_lines.append(extra)   # kesikli yardımcı eğri olarak çizilir
            cmap.extra_points = int(len(extra_idx))
        cmap.view = v
        return cmap

    def summary(self) -> dict:
        return {"name": self.name, "format": "table", "points": self.n_points,
                "quantities": list(self.quantities), "design": self.design}


def _infer_design(q: dict) -> dict | None:
    """RPM/RPM CORRECTED ve MFLOW/MFLOW CORRECTED oranlarından tasarım giriş koşullarını çıkarır.
    θ = (N / N_corr)², δ = ṁ·√θ / ṁ_corr  ->  Tt = θ·288.15 K, Pt = δ·101325 Pa (standart referans)."""
    by = {}
    for name, d in q.items():
        by.setdefault(d["kind"], d["values"])
    out = {}
    with np.errstate(divide="ignore", invalid="ignore"):
        if "speed" in by and "speed_corr" in by:
            th = np.nanmedian((by["speed"] / by["speed_corr"]) ** 2)
            if np.isfinite(th) and th > 0:
                out["theta"] = float(th)
                out["t_t_in_k"] = float(th * T_REF_K)
                if "mflow" in by and "mflow_corr" in by:
                    de = np.nanmedian(by["mflow"] * np.sqrt(th) / by["mflow_corr"])
                    if np.isfinite(de) and de > 0:
                        out["delta"] = float(de)
                        out["p_t_in_pa"] = float(de * P_REF_PA)
        if "mflow" in by and "vflow" in by:
            vf = by["vflow"]
            rho = np.nanmedian(by["mflow"] / vf)
            if np.isfinite(rho) and rho > 0:
                out["rho_in"] = float(rho)
                if "p_t_in_pa" in out and "t_t_in_k" in out:
                    out["r_gas"] = float(out["p_t_in_pa"] / (rho * out["t_t_in_k"]))
    if not out:
        return None
    out["t_ref_k"], out["p_ref_pa"] = T_REF_K, P_REF_PA
    return out


def parse_table_map(text: str, default_name: str = "map") -> TableMap:
    q: dict = {}
    n = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if "\t" in line:
            parts = [p.strip() for p in line.split("\t")]
            parts = [p for p in parts if p != ""] if len(parts) > 2 else parts
            name, unit, vals = parts[0], parts[1] if len(parts) > 1 else "-", parts[2:]
            if unit and _NUM_RE.match(unit.replace(",", ".")):  # birim sütunu yok
                vals, unit = [unit] + vals, "-"
        else:
            toks = line.split()
            k = next((i for i, t in enumerate(toks) if _NUM_RE.match(t.replace(",", "."))), None)
            if k is None or k < 2:
                raise MapParseError(f"Satır {lineno}: ad/birim/değer ayrıştırılamadı")
            name, unit, vals = " ".join(toks[:k - 1]), toks[k - 1], toks[k:]
        try:
            arr = np.array([float(v.replace(",", ".")) for v in vals], dtype=float)
        except ValueError as exc:
            raise MapParseError(f"Satır {lineno} ({name}): sayısal olmayan değer: {exc}") from exc
        if n is None:
            n = len(arr)
        elif len(arr) != n:
            raise MapParseError(f"Satır {lineno} ({name}): {len(arr)} değer var, diğer satırlarda {n}")
        kind = quantity_kind(name)
        norm_unit = unit
        if kind in ("mflow", "vflow", "mflow_corr"):
            try:
                norm_unit = normalize_unit(unit)
            except UnitError as exc:
                raise MapParseError(f"Satır {lineno} ({name}): {exc}") from exc
        q[name] = {"unit": norm_unit, "values": arr, "kind": kind}
    if not q:
        raise MapParseError("Harita boş")
    tm = TableMap(name=default_name, quantities=q, n_points=n or 0)
    tm.design = _infer_design(q)
    tm.build()  # doğrulama: temel görünüm kurulabilmeli
    return tm


def parse_map_text(text: str, default_name: str = "map"):
    """Formatı otomatik algılar: TableMap (STAGE satırları) veya CompressorMap (blok .txt)."""
    if _is_table(text):
        return parse_table_map(text, default_name)
    return parse_block_map(text, default_name)
