"""
Örnek harita ve LUT dosyalarını üretir (simülasyon modu ile birebir uyumlu).
    python samples/generate_samples.py
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from plc_handler import R_AIR, stage1_point, stage2_point  # noqa: E402

S = np.linspace(0.0, 1.0, 12)


def write_map(path, header, point_fn, speeds, rpm_base, surge_speeds, fmt):
    lines = [header.rstrip(), ""]
    for n in speeds:
        lines.append(f"[SPEED {int(round(n * rpm_base))} rpm]")
        lines.append("# debi       y          verim")
        for s in S:
            q, y, e = point_fn(n, s)
            lines.append(fmt.format(q, y, e))
        lines.append("")
    lines.append("[SURGE]")
    for n in surge_speeds:
        q, y, _ = point_fn(n, 0.0)
        lines.append(fmt.format(q, y, float("nan")).rsplit(None, 1)[0])
    lines.append("")
    lines.append("# [CHOKE] bloğu verilmedi -> hız çizgilerinin max-debi uçlarından türetilir")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    write_map(
        os.path.join(HERE, "ornek_kademe1.txt"),
        """# Örnek kompresör haritası - Kademe 1
# X: kütlesel debi [kg/s], Y: basınç oranı P_out/P_in
@name       Örnek Kademe 1
@flow_unit  kg/s
@y_unit     PR
""",
        stage1_point, np.arange(0.5, 1.01, 0.1), 100000, np.linspace(0.42, 1.08, 12),
        "{:10.5f} {:10.5f} {:8.4f}",
    )
    write_map(
        os.path.join(HERE, "ornek_kademe2.txt"),
        """# Örnek kompresör haritası - Kademe 2
# X: giriş hacimsel debisi [m³/hr], Y: mutlak çıkış basıncı [bar]
@name       Örnek Kademe 2
@flow_unit  m3/hr
@y_unit     bar
@ref_p_in   2.0 bar      # PR / head gösterimi için referans giriş basıncı
""",
        stage2_point, np.arange(0.6, 1.01, 0.1), 80000, np.linspace(0.55, 1.05, 10),
        "{:10.3f} {:10.5f} {:8.4f}",
    )

    # 1-D LUT: T[°C] -> rho [kg/m³] (1 atm hava, ideal gaz)
    with open(os.path.join(HERE, "hava_T.csv"), "w", encoding="utf-8") as f:
        f.write("# Hava yoğunluğu, 1.01325 bar, ideal gaz\nT,rho\n")
        for t in range(-20, 81, 5):
            f.write(f"{t},{101325 / (R_AIR * (t + 273.15)):.5f}\n")

    # 2-D LUT: T[°C], P[bar(a)] -> rho [kg/m³]
    with open(os.path.join(HERE, "hava_T_P.csv"), "w", encoding="utf-8") as f:
        f.write("# Hava yoğunluğu, ideal gaz. P mutlak bar\nT,P,rho\n")
        for t in range(-20, 101, 10):
            for p in (0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0):
                f.write(f"{t},{p},{p * 1e5 / (R_AIR * (t + 273.15)):.5f}\n")
    print("Örnek dosyalar üretildi:", HERE)


if __name__ == "__main__":
    main()
