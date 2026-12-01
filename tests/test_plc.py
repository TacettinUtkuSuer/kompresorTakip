"""PLC handler testleri — sahte bir pyads modülüyle abonelik (notification) davranışı.
Çalıştırma: python -m pytest -q tests  (veya python tests/test_plc.py)"""
import ctypes
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class FakeConn:
    instances = []
    fail_state = False
    bad_symbols = {"MAIN.yok"}

    def __init__(self, net_id, port, ip=None):
        self.subs = {}
        self.deleted = []
        self.closed = False
        FakeConn.instances.append(self)

    def open(self): pass
    def close(self): self.closed = True
    def set_timeout(self, ms): pass

    def read_state(self):
        if FakeConn.fail_state:
            raise OSError("ADS bağlantısı koptu")
        return (5, 0)

    def read_list_by_name(self, names):
        return {n: 0 for n in names if n not in self.bad_symbols}

    def read_by_name(self, name, t):
        return 0

    def add_device_notification(self, symbol, attr, cb):
        if symbol in self.bad_symbols:
            raise RuntimeError("ADSError: symbol not found")
        h = (len(self.subs) + 1, 100 + len(self.subs))
        self.subs[symbol] = (h, cb, attr)
        return h

    def del_device_notification(self, h, u):
        self.deleted.append((h, u))

    def parse_notification(self, notification, plc_type):
        return (1, 0, notification)   # testte "notification" doğrudan değerdir

    def push(self, symbol, value):
        self.subs[symbol][1](value, symbol)


fake = types.ModuleType("pyads")
fake.Connection = FakeConn
fake.NotificationAttrib = lambda length, trans_mode, max_delay, cycle_time: dict(
    length=length, trans_mode=trans_mode, max_delay=max_delay, cycle_time=cycle_time)
fake.ADSTRANS_SERVERONCHA = 4
fake.PLCTYPE_LREAL = ctypes.c_double
fake.PLCTYPE_DINT = ctypes.c_int32
fake.open_port = lambda: None
fake.set_local_address = lambda a: None
sys.modules["pyads"] = fake

import plc_handler  # noqa: E402

plc_handler.pyads = fake


def wait_for(cond, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_notification_mode():
    FakeConn.instances.clear()
    FakeConn.fail_state = False
    cfg = {"ams_net_id": "1.2.3.4.1.1", "ip": "10.0.0.1", "port": 852, "simulate": False,
           "read_mode": "notification", "cycle_ms": 20, "max_delay_ms": 50, "heartbeat_ms": 200,
           "channels": {
               "raw": {"symbol": "GVL.W_S10_FB_RAW", "plc_type": "DINT", "scale": 0.001, "offset": 1.0},
               "p": {"symbol": "GVL.P", "plc_type": "LREAL"},
               "bad": {"symbol": "MAIN.yok", "plc_type": "LREAL"}}}
    h = plc_handler.PlcHandler(cfg)
    h.start()
    try:
        assert wait_for(lambda: h.snapshot()["connected"] and FakeConn.instances and FakeConn.instances[-1].subs)
        conn = FakeConn.instances[-1]
        attr = conn.subs["GVL.W_S10_FB_RAW"][2]
        assert attr["length"] == 4 and attr["trans_mode"] == 4 and attr["cycle_time"] == 20
        assert conn.subs["GVL.P"][2]["length"] == 8
        conn.push("GVL.W_S10_FB_RAW", 2500)   # 2500*0.001 + 1 = 3.5
        conn.push("GVL.P", 1.23)
        assert wait_for(lambda: abs((h.snapshot()["values"].get("raw") or 0) - 3.5) < 1e-9)
        snap = h.snapshot()
        assert snap["mode"] == "notification" and snap["plc_state"] == "RUN"
        assert snap["values"]["p"] == 1.23
        assert "bad" in snap["channel_errors"] and snap["notifications"] == 2

        # bağlantı kopması -> bağlantı yok, sonra yeniden bağlanıp yeniden abone olmalı
        FakeConn.fail_state = True
        assert wait_for(lambda: not h.snapshot()["connected"])
        assert conn.closed and len(conn.deleted) == 2
        FakeConn.fail_state = False
        assert wait_for(lambda: h.snapshot()["connected"] and FakeConn.instances[-1] is not conn
                        and FakeConn.instances[-1].subs, timeout=8)
        # sembol değişince yeniden abonelik
        new_cfg = dict(cfg, channels={"p": {"symbol": "GVL.P2", "plc_type": "LREAL"}})
        conn2 = FakeConn.instances[-1]
        h.configure(new_cfg)
        assert wait_for(lambda: "GVL.P2" in conn2.subs)
    finally:
        h.stop()


def test_simulation_follows_table_map():
    from map_parser import parse_map_text
    tm = parse_map_text((ROOT / "samples" / "ornek_stage_tablo.txt").read_text("utf-8"))
    cmap = tm.build({"x": "STAGE MFLOW CORRECTED"})
    sim = plc_handler.SimulatedPlant()
    sim.tracks = {"plot1": {"map": cmap, "signals": {"flow": "f", "p_in": "pi", "p_out": "po",
                                                     "temperature": "t"}, "thermo": None}}
    ch = {"f": {"unit": "kg/s"}, "pi": {"unit": "bar"}, "po": {"unit": "bar"}, "t": {"unit": "°C"}}
    v = sim.read(ch)
    assert 5.5 < v["pi"] < 5.7 and 125 < v["t"] < 135      # haritanın tasarım giriş koşulları
    assert 0.15 < v["f"] < 0.85 and 1.2 < v["po"] / v["pi"] < 2.8


if __name__ == "__main__":
    test_notification_mode()
    print("OK test_notification_mode")
    test_simulation_follows_table_map()
    print("OK test_simulation_follows_table_map")
