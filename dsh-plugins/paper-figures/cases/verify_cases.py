"""Independent checks of the four cases against textbook constants and against the plugin's own records.

Reads the raw files with its own minimal parser (not the plugin's), measures peak positions,
peak separations and ratios, and compares them with the literature values quoted in each case
README. Then checks that every figure was exported with a clean layout check and that its
trace-back result is "pass".

    python verify_cases.py          # exit code 0 = every check passed
"""
import glob
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
results = []


def check(case, name, ok, detail):
    results.append((case, name, bool(ok), detail))


def read_xy(path, ncols=2):
    rows = []
    for line in open(path, encoding="utf-8"):
        parts = line.replace(",", " ").replace("\t", " ").split()
        try:
            vals = [float(p) for p in parts]
        except ValueError:
            continue
        if len(vals) == ncols:
            rows.append(vals)
    return np.array(rows)


def local_max(x, y, x0, win):
    m = np.abs(x - x0) <= win
    i = np.nonzero(m)[0][np.argmax(y[m])]
    return float(x[i]), float(y[i])


def case_dir(prefix):
    return glob.glob(os.path.join(HERE, prefix + "*"))[0]


# ---------------------------------------------------------------- 1 NMR
d = case_dir("01")
a = read_xy(os.path.join(d, "data", "ethyl_acetate_13C_CDCl3.txt"))
x, y = a[:, 0], a[:, 1]
lit = {"C=O": 171.36, "OCH2": 60.49, "CH3C(O)": 21.04, "OCH2CH3": 14.19}   # Fulmer et al. 2010, CDCl3
for k, v in lit.items():
    xp, _ = local_max(x, y, v, 0.2)
    check("01 13C NMR", f"{k} maximum at {v} ppm (Fulmer 2010)", abs(xp - v) <= 0.01, f"measured {xp:.3f} ppm")
split = 32.0 / 100.6
for off, lab in ((-split, "upfield"), (0.0, "centre"), (split, "downfield")):
    xp, _ = local_max(x, y, 77.16 + off, 0.05)
    check("01 13C NMR", f"CDCl3 triplet {lab} line at {77.16 + off:.2f} ppm", abs(xp - (77.16 + off)) <= 0.01, f"measured {xp:.3f} ppm")
xp, _ = local_max(x, y, 0.0, 0.2)
check("01 13C NMR", "TMS at 0.00 ppm", abs(xp) <= 0.01, f"measured {xp:.3f} ppm")
check("01 13C NMR", "no signal above 3 sigma outside the expected lines",
      np.max(y[(x > 180) | ((x > 90) & (x < 165))]) < 0.05, f"max {np.max(y[(x > 180) | ((x > 90) & (x < 165))]):.3f}")

# ---------------------------------------------------------------- 2 XRD
d = case_dir("02")
lam = 1.540598


def tt(a_, c_, h, k, l):
    return 2 * math.degrees(math.asin(lam / (2 / math.sqrt((h * h + k * k) / a_ ** 2 + l * l / c_ ** 2))))


A101, A200, R110, R211 = tt(3.7852, 9.5139, 1, 0, 1), tt(3.7852, 9.5139, 2, 0, 0), tt(4.5933, 2.9592, 1, 1, 0), tt(4.5933, 2.9592, 2, 1, 1)
check("02 XRD", "anatase (101) from a = 3.7852, c = 9.5139 A is 25.28-25.31 deg", 25.28 <= A101 <= 25.31, f"{A101:.3f} deg")
check("02 XRD", "rutile (110) from a = 4.5933, c = 2.9592 A is 27.43-27.46 deg", 27.43 <= R110 <= 27.46, f"{R110:.3f} deg")


def area(x, y, lo, hi):
    m = (x >= lo) & (x <= hi)
    xb, yb = x[m], y[m]
    base = np.interp(xb, [xb[0], xb[-1]], [np.mean(yb[:5]), np.mean(yb[-5:])])
    return float(np.trapezoid(yb - base, xb))


fr = {}
for name in ("TiO2_400C", "TiO2_600C", "TiO2_800C"):
    a = read_xy(os.path.join(d, "data", name + ".xy"))
    x, y = a[:, 0], a[:, 1]
    ia, ir = area(x, y, 24.2, 26.4), area(x, y, 26.6, 28.3)
    fr[name] = 1 / (1 + 1.26 * max(ir, 0) / ia) if ia > 0 else 0.0
    if name != "TiO2_800C":
        xp, _ = local_max(x, y, A101, 0.3)
        check("02 XRD", f"{name}: A(101) maximum within 0.04 deg of {A101:.2f}", abs(xp - A101) <= 0.04, f"measured {xp:.2f}")
    if name != "TiO2_400C":
        xp, _ = local_max(x, y, R110, 0.3)
        check("02 XRD", f"{name}: R(110) maximum within 0.04 deg of {R110:.2f}", abs(xp - R110) <= 0.04, f"measured {xp:.2f}")
check("02 XRD", "400 °C: anatase fraction (Spurr-Myers) > 0.98", fr["TiO2_400C"] > 0.98, f"{fr['TiO2_400C']:.3f}")
check("02 XRD", "600 °C: anatase fraction (Spurr-Myers) 0.70 ± 0.03", abs(fr["TiO2_600C"] - 0.70) <= 0.03, f"{fr['TiO2_600C']:.3f}")
check("02 XRD", "800 °C: anatase fraction (Spurr-Myers) < 0.02", fr["TiO2_800C"] < 0.02, f"{fr['TiO2_800C']:.3f}")

# ---------------------------------------------------------------- 3 CV
d = case_dir("03")
F, R, T, A, C, n = 96485.332, 8.314462, 298.15, 0.0707, 1.0e-6, 1
rows = []
for f in sorted(glob.glob(os.path.join(d, "data", "Fc_*mVs.csv"))):
    v = int(os.path.basename(f)[3:6]) / 1000
    a = read_xy(f)
    E, i = a[:, 0], a[:, 1]
    k = int(np.argmax(E))                       # switching point
    ipa_i = int(np.argmax(i[:k + 1])); ipc_i = k + int(np.argmin(i[k:]))

    def apex(idx, sign):                         # parabola through the top of the (broad, noisy) peak
        m = np.arange(max(idx - 15, 0), min(idx + 16, len(E)))
        c2, c1, _ = np.polyfit(E[m], sign * i[m], 2)
        return -c1 / (2 * c2)
    Epa, Epc = apex(ipa_i, 1), apex(ipc_i, -1)
    ipa = i[ipa_i] - i[0]                       # forward-sweep baseline = current at the start
    ipc0, isp0 = i[ipc_i], i[k]
    nich = abs(ipc0) / ipa + 0.485 * isp0 / ipa + 0.086   # Nicholson 1966
    rows.append((v, Epa, Epc, ipa, nich))
    dEp = (Epa - Epc) * 1000
    check("03 CV", f"{v * 1000:g} mV/s: ΔEp in 57-75 mV (reversible 1 e-, small iR)", 57 <= dEp <= 75, f"ΔEp = {dEp:.0f} mV")
    check("03 CV", f"{v * 1000:g} mV/s: E1/2 = 0.090 ± 0.003 V vs Ag/Ag+", abs((Epa + Epc) / 2 - 0.090) <= 0.003, f"E1/2 = {(Epa + Epc) / 2:.4f} V")
    check("03 CV", f"{v * 1000:g} mV/s: ipc/ipa (Nicholson) = 1.00 ± 0.05", abs(nich - 1) <= 0.05, f"{nich:.3f}")
v = np.array([r[0] for r in rows]); ip = np.array([r[3] for r in rows])
slope, icpt = np.polyfit(np.sqrt(v), ip, 1)
r2 = 1 - np.sum((ip - (slope * np.sqrt(v) + icpt)) ** 2) / np.sum((ip - ip.mean()) ** 2)
check("03 CV", "ipa ∝ √v (Randles-Ševčík), R² ≥ 0.999", r2 >= 0.999, f"R² = {r2:.5f}, slope {slope * 1e6:.2f} µA (V/s)^-1/2, intercept {icpt * 1e6:.2f} µA")
D = (slope / (0.4463 * n * F * A * C * math.sqrt(n * F / (R * T)))) ** 2
check("03 CV", "D from the Randles-Ševčík slope within 10 % of 2.4e-5 cm² s⁻¹", abs(D / 2.4e-5 - 1) <= 0.10, f"D = {D:.2e} cm² s⁻¹")

# ---------------------------------------------------------------- 4 Raman
d = case_dir("04")
for name, modes in (("TiO2_400C_raman", [144, 399, 516, 639]), ("TiO2_800C_raman", [447, 612])):
    a = read_xy(os.path.join(d, "data", name + ".txt"))
    for m in modes:
        xp, _ = local_max(a[:, 0], a[:, 1], m, 15)
        check("04 Raman", f"{name}: mode at {m} cm-1 (±3)", abs(xp - m) <= 3, f"measured {xp:.1f} cm-1")

# ---------------------------------------------------------------- figures: check + trace
for cdir in sorted(glob.glob(os.path.join(HERE, "0*"))):
    case = os.path.basename(cdir)[:2] + " figures"
    provs = sorted(glob.glob(os.path.join(cdir, "figures", "*.provenance.json")))
    check(case, "at least one figure with provenance", provs, f"{len(provs)} figure(s)")
    for p in provs:
        stem = p[: -len(".provenance.json")]
        prov = json.load(open(p, encoding="utf-8"))
        chk = json.load(open(stem + ".check.json", encoding="utf-8"))
        name = os.path.basename(stem)
        check(case, f"{name}: exported", prov["status"] == "exported", prov["status"])
        check(case, f"{name}: layout/convention check 0 errors 0 warnings", chk["errors"] == 0 and chk["warnings"] == 0,
              f"{chk['errors']} errors, {chk['warnings']} warnings")
        tr = stem + ".trace.json"
        st = json.load(open(tr, encoding="utf-8")) if os.path.exists(tr) else {"status": "not run", "summary": ""}
        check(case, f"{name}: trace-back pass", st["status"] == "pass", f"{st['status']} {st.get('summary', '')}")

width = max(len(r[1]) for r in results)
fails = 0
for case, name, ok, detail in results:
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {case:<12} {name:<{width}}  {detail}")
print(f"\n{len(results) - fails}/{len(results)} checks passed")
sys.exit(1 if fails else 0)
