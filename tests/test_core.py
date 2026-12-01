"""Çekirdek modül testleri.  Çalıştırma:  python -m pytest -q tests  (veya python tests/test_core.py)"""
import math
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from alarm_manager import AlarmManager  # noqa: E402
from density_engine import DensityEngine  # noqa: E402
from log_rotator import CsvRecorder, RetentionService  # noqa: E402
from map_parser import parse_map_text  # noqa: E402
from plc_handler import stage1_point  # noqa: E402
from storage_manager import StorageManager  # noqa: E402
from unit_converter import convert_density, convert_flow, convert_pressure  # noqa: E402


def close(a, b, rel=1e-6):
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-9)


def test_pressure():
    assert close(convert_pressure(1.0, "bar", "kPa"), 100.0)
    assert close(convert_pressure(1000, "mbar", "bar"), 1.0)
    assert close(convert_pressure(2.0, "PR", "bar", p_in=1e5), 2.0)
    assert close(convert_pressure(3e5, "Pa", "PR", p_in=1e5), 3.0)
    h = convert_pressure(2e5, "Pa", "head", p_in=1e5, rho=1000)
    assert close(h, 1e5 / (1000 * 9.80665))
    assert close(convert_pressure(h, "head", "Pa", p_in=1e5, rho=1000), 2e5)


def test_flow():
    assert close(convert_flow(1.0, "kg/s", "kg/h"), 3600)
    assert close(convert_flow(60, "kg/dk", "kg/s"), 1.0)
    assert close(convert_flow(1.0, "m³/sn", "LPM"), 60000)
    assert close(convert_flow(1.225, "kg/s", "m³/sn", rho=1.225), 1.0)
    assert close(convert_flow(3600, "m3/hr", "kg/s", rho=2.0), 2.0)


def test_density():
    assert close(convert_density(1.0, "g/cm³", "kg/m³"), 1000)
    assert close(convert_density(1.0, "lb/ft³", "kg/m³"), 16.018463373960138)


def test_density_engine_modes():
    lut1 = "T,rho\n0,1.2\n100,1.0\n"
    lut2 = "T,P,rho\n0,1,1.0\n100,1,0.8\n0,2,2.0\n100,2,1.6\n"
    files = {"a.csv": lut1, "b.csv": lut2}
    e = DensityEngine({"mode": "manual", "manual_value": 1.0, "unit": "g/L"}, lut_loader=files.__getitem__)
    assert e.compute() == (1.0, "manual")
    e.configure({"mode": "lut", "lut_file": "a.csv"})
    rho, src = e.compute(temperature=50)
    assert src == "lut" and close(rho, 1.1)
    e.configure({"mode": "lut", "lut_file": "b.csv", "lut_pressure_unit": "bar"})
    rho, src = e.compute(temperature=50, pressure_pa=1.5e5)
    assert src == "lut" and close(rho, 1.35)
    e.configure({"mode": "plc", "fallback_value": 9.9})
    assert e.compute(plc_density=None) == (9.9, "fallback")


SAMPLE = """
@flow_unit kg/s
@y_unit PR
[SPEED 1]
1 2 0.7
2 1.8 0.8
3 1.5 0.7
[SPEED 2]
2 3 0.7
3 2.8 0.8
4 2.4 0.7
"""


def test_map_and_alarm():
    m = parse_map_text(SAMPLE)
    assert m.surge_derived and m.choke_derived
    a = AlarmManager("p", {"surge_tolerance": 5, "choke_tolerance": 5, "hysteresis": 1})
    a.set_map(m)
    # surge çizgisi (1,2)-(2,3): y=2.5 -> Qs=1.5
    assert a.evaluate(1.6, 2.5)["level"] == "OK"          # %6.7
    assert a.evaluate(1.55, 2.5)["level"] == "WARNING"    # %3.3
    assert a.evaluate(1.4, 2.5)["level"] == "CRITICAL"
    assert a.evaluate(1.585, 2.5)["level"] == "WARNING"   # histerezis bandı (%5.7 < %6)
    assert a.evaluate(1.62, 2.5)["level"] == "OK"
    g = m.converted("kg/h", "bar", 1e5, 1.2)
    assert close(g["surge"]["flow"][0], 3600) and close(g["surge"]["y"][0], 2.0)


def test_sample_map_alarm():
    m = parse_map_text((ROOT / "samples" / "ornek_kademe1.txt").read_text("utf-8"))
    a = AlarmManager("p", {})
    a.set_map(m)
    q, pr, _ = stage1_point(0.8, -0.05)
    assert a.evaluate(q, pr)["type"] == "surge"
    q, pr, _ = stage1_point(0.8, 0.5)
    assert a.evaluate(q, pr)["level"] == "OK"


def test_retention():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        old = d / "old.csv"
        old.write_text("x")
        os.utime(old, (time.time() - 10 * 86400,) * 2)
        for i in range(5):
            p = d / f"f{i}.csv"
            p.write_bytes(b"0" * 400_000)
            os.utime(p, (time.time() - 100 + i,) * 2)
        active = d / "f0.csv"
        r = RetentionService([d], protected=lambda: {active})
        r.configure(max_total_mb=1.0, max_age_days=7)
        res = r.run_once()
        names = sorted(p.name for p in d.iterdir())
        assert res["deleted_by_age"] == 1
        assert "f0.csv" in names and "old.csv" not in names
        assert sum(p.stat().st_size for p in d.iterdir()) <= 1048576


def test_recorder_and_storage():
    with tempfile.TemporaryDirectory() as d:
        s = StorageManager(d)
        cfg = s.load_active_config()
        s.save_preset("test/../kötü ad", cfg)
        assert s.list_presets()[0]["name"].endswith(".json")
        rec = CsvRecorder(s.dirs["records"])
        rec.configure(True, 0.05)
        rec.write({"a": 1}, now=time.time())
        rec.close()
        assert list(s.dirs["records"].glob("*.csv"))



# ---------------------------------------------------------------- v6.1 eklemeleri
def test_table_map_parse():
    from map_parser import TableMap, parse_map_text
    tm = parse_map_text((ROOT / "samples" / "ornek_stage_tablo.txt").read_text("utf-8"))
    assert isinstance(tm, TableMap) and tm.n_points == 84
    d = tm.design
    assert abs(d["p_t_in_pa"] - 5.6e5) < 1e3 and abs(d["t_t_in_k"] - 403.12) < 0.1
    assert abs(d["rho_in"] - 4.8396) < 1e-3 and abs(d["r_gas"] - 287.04) < 0.1
    m = tm.build()
    assert [len(c.flow) for c in m.speed_lines] == [11] * 7        # tekil RPM serisi ayrıldı
    assert close(m.surge.flow[0], 0.2496) and close(m.choke.flow[-1], 0.7488)
    assert m.x_kind == "mflow" and m.y_kind == "pr_tt"
    m2 = tm.build({"x": "STAGE VFLOW", "y": "STAGE PR TS", "contour": "STAGE POWER"})
    assert m2.x_kind == "vflow" and m2.y_kind == "pr_ts" and m2.flow_unit == "m³/sn"
    # boşluk ayraçlı ve eksik satırlı varyant da okunmalı
    txt = "\n".join(l.replace("\t", " ") for l in (ROOT / "samples" / "ornek_stage_tablo.txt")
                    .read_text("utf-8").splitlines() if "POWER" not in l and "WEXIT" not in l)
    tm3 = parse_map_text(txt)
    assert "STAGE POWER" not in tm3.quantities and len(tm3.build().speed_lines) == 7


def test_thermo_static_total():
    from thermo import ThermoConfig, compute, station
    w = []
    # küçük Mach: Pt ≈ Ps + ½ρV²
    area = math.pi * 0.05 ** 2 / 4
    st = station(0.3, 5.0e5, 4.3, "static", area, 1.4, w, "g")
    v = 0.3 / (4.3 * area)
    assert abs((st.p_t - st.p_s) - 0.5 * 4.3 * v * v) / (0.5 * 4.3 * v * v) < 0.01
    # total ölçümden statiğe geri dönüş aynı noktayı vermeli
    back = station(0.3, st.p_t, st.rho_t, "total", area, 1.4, w, "g")
    assert abs(back.p_s - 5.0e5) < 1.0 and abs(back.mach - st.mach) < 1e-6
    # dönüşüm kapalıyken statik = total
    cfg = ThermoConfig()
    r = compute(cfg, m_dot=0.3, v_dot=None, p_in=5e5, p_out=8e5, rho_in=4.3, t_in_k=400)
    assert r["pr_tt"] == r["pr_ts"] == 1.6 and r["mach_in"] == 0
    # açık + çap: PR TT > PR TS, düzeltilmiş debi standart referansa göre
    cfg = ThermoConfig.from_dict({"enabled": True, "d_in_mm": 50, "d_out_mm": 40})
    r = compute(cfg, m_dot=0.3, v_dot=None, p_in=5e5, p_out=8e5, rho_in=4.3, t_in_k=400)
    assert r["pr_tt"] > r["pr_ts"] and r["p_in_t"] > 5e5 and r["mach_out"] > 0
    assert abs(r["m_corr"] - 0.3 * math.sqrt(r["t_in_t"] / 288.15) / (r["p_in_t"] / 101325)) < 1e-12


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK", name)
