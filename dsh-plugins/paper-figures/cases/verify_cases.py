"""Independent checks of the seven cases (plus regression tests R for the plugin checks) against textbook constants and against the plugin's own records.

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

# ---------------------------------------------------------------- 5 multi-panel TiO2
d = case_dir("05")
SM_K = 1.26
designed = {400: 100.0, 500: 93.0, 600: 70.0, 700: 32.0, 800: 0.0}       # make_case_data.py MULTI
csv = {}
for line in open(os.path.join(d, "data", "phase_content.csv"), encoding="utf-8"):
    if line[:1].isdigit():
        t, v, s = line.strip().split(",")
        csv[int(t)] = (float(v), float(s))
for t, want in designed.items():
    a = read_xy(os.path.join(d, "data", "xrd", f"TiO2_{t}C.xy"))
    x, y = a[:, 0], a[:, 1]
    ia, ir = max(area(x, y, 24.2, 26.4), 0.0), max(area(x, y, 26.6, 28.3), 0.0)
    mine = 100 * ia / (ia + SM_K * ir)
    check("05 multi-panel", f"{t} °C: csv anatase content = independent re-computation from raw XRD (±0.3 wt%)",
          abs(csv[t][0] - mine) <= 0.3, f"csv {csv[t][0]:.2f}, recomputed {mine:.2f} wt%")
    check("05 multi-panel", f"{t} °C: anatase content within 3 wt% of the simulated {want:g} wt%",
          abs(csv[t][0] - want) <= 3.0, f"{csv[t][0]:.2f} wt%")
for name, modes in (("TiO2_400C_raman", [144, 399, 516, 639]), ("TiO2_800C_raman", [447, 612])):
    a = read_xy(os.path.join(d, "data", "raman", name + ".txt"))
    for m in modes:
        xp, _ = local_max(a[:, 0], a[:, 1], m, 15)
        check("05 multi-panel", f"{name}: mode at {m} cm-1 (±3)", abs(xp - m) <= 3, f"measured {xp:.1f} cm-1")
prov = json.load(open(os.path.join(d, "figures", "fig_tio2_annealing_overview.provenance.json"), encoding="utf-8"))
check("05 multi-panel", "overview: one provenance record with 3 panels lettered (a)(b)(c) (Wiley style)",
      [p["letter"] for p in prov.get("panels", [])] == ["(a)", "(b)", "(c)"], str([p["letter"] for p in prov.get("panels", [])]))
want_src = {"a": 3, "b": 3, "c": 1}
check("05 multi-panel", "overview: every panel lists its own source files (3 XRD, 3 Raman, 1 csv)",
      all(len(p["sources"]) == want_src[p["id"]] for p in prov["panels"]), str({p["id"]: len(p["sources"]) for p in prov["panels"]}))
cols = {s["key"]: s["color"] for s in prov["series"]}
check("05 multi-panel", "overview: the same sample has the same colour in (a) and (b)",
      all(cols[f"a:{k}"] == cols[f"b:{k}"] for k in ("T400", "T600", "T800")), str({k: cols[f"a:{k}"] for k in ("T400", "T600", "T800")}))
tr = json.load(open(os.path.join(d, "figures", "fig_tio2_annealing_overview.trace.json"), encoding="utf-8"))
per_panel = {pid: [c for c in tr["checks"] if c["check"] == "arrays_match" and c.get("series", "").startswith(pid + ":")] for pid in "abc"}
check("05 multi-panel", "overview: trace-back re-derived the plotted arrays of every panel from raw data",
      all(v and all(c["ok"] for c in v) for v in per_panel.values()), str({k: len(v) for k, v in per_panel.items()}))
yerr = [c for c in tr["checks"] if c["check"] == "yerr_match"]
check("05 multi-panel", "overview: error bars of (c) traced back to the csv", yerr and all(c["ok"] for c in yerr), f"{len(yerr)} check(s)")
prs = json.load(open(os.path.join(d, "figures", "figS_raman_shared_x.provenance.json"), encoding="utf-8"))
check("05 multi-panel", "SI figure: panels (a)(b) share the x axis (recorded in provenance)",
      all(any(sh["axis"] == "x" for sh in p["axes"]["shared"]) for p in prs["panels"]), str([p["axes"]["shared"] for p in prs["panels"]]))

# ---------------------------------------------------------------- 6 XPS fit
d = case_dir("06")
sys.path.insert(0, os.path.join(HERE, "..", "dsh-plugin-paper-figures", "python"))
import xpsfit  # noqa: E402  (the fit engine itself is under test here)
prov = json.load(open(os.path.join(d, "figures", "fig_xps_tio2_fit.provenance.json"), encoding="utf-8"))
fits = {p["id"]: p["fit"] for p in prov["panels"]}
truth = {"Ti2p3": (458.75, 1.00, 40000.0), "Ti2p1": (464.45, 1.95, 20000.0),
         "O_lat": (530.00, 1.15, 60000.0), "O_OH": (531.55, 1.60, 13000.0)}   # make_case_data.py XPS
for pid, f in fits.items():
    for c in f["components"]:
        cen, fw, ar = truth[c["id"]]
        check("06 XPS fit", f"{c['id']}: centre within 0.03 eV of {cen}", abs(c["center"]["value"] - cen) <= 0.03,
              f"{c['center']['value']:.3f} ± {c['center']['sigma']:.3f} eV")
        check("06 XPS fit", f"{c['id']}: FWHM within 4 % of {fw}", abs(c["fwhm"]["value"] / fw - 1) <= 0.04,
              f"{c['fwhm']['value']:.3f} ± {c['fwhm']['sigma']:.3f} eV")
        check("06 XPS fit", f"{c['id']}: area within 3 % of {ar:g}", abs(c["area"]["value"] / ar - 1) <= 0.03,
              f"{c['area']['value']:.0f} ± {c['area']['sigma']:.0f}")
        check("06 XPS fit", f"{c['id']}: 1-sigma uncertainties recorded for centre, FWHM and area",
              all(c[p_]["sigma"] is not None and c[p_]["sigma"] >= 0 for p_ in ("center", "fwhm", "area")), "")
    q = f["quality"]
    check("06 XPS fit", f"panel {pid}: reduced chi-square 0.85-1.25 (Poisson-weighted) and R² > 0.999",
          0.85 <= q["chi2_reduced"] <= 1.25 and q["r2"] > 0.999, f"chi2_red {q['chi2_reduced']:.3f}, R² {q['r2']:.6f}")
oh = next(c for c in fits["b"]["components"] if c["id"] == "O_OH")
check("06 XPS fit", "O 1s: surface OH share within 1.5 points of the simulated 17.8 %", abs(oh["area_percent"] - 100 * 13000 / 73000) <= 1.5,
      f"{oh['area_percent']:.1f} %")
check("06 XPS fit", "Ti 2p: doublet constraints recorded (Δ = 5.7 eV, area 2p1/2 : 2p3/2 = 0.5)",
      fits["a"]["constraints"] == ["Ti2p1.center = Ti2p3.center + 5.7", "Ti2p1.area = Ti2p3.area × 0.5"], str(fits["a"]["constraints"]))
# the constraints must be consistent with the data: refit Ti 2p with splitting, ratio and widths all free
a = read_xy(os.path.join(d, "data", "TiO2_Ti2p.txt"))
rec, _ = xpsfit.fit(a[:, 0], a[:, 1], {"background": "shirley", "end_points": 15, "lineshape": "GL", "lorentzian_percent": 30,
                                       "components": [{"id": "p3", "center": 458.6, "fwhm": 1.1}, {"id": "p1", "center": 464.3, "fwhm": 2.0}]})
c3, c1 = rec["components"]
dlt, ratio = c1["center"]["value"] - c3["center"]["value"], c1["area"]["value"] / c3["area"]["value"]
check("06 XPS fit", "unconstrained refit: spin-orbit splitting 5.70 ± 0.03 eV (Thermo Fisher / Cardiff reference: 5.7 eV)", abs(dlt - 5.70) <= 0.03, f"Δ = {dlt:.3f} eV")
check("06 XPS fit", "unconstrained refit: area ratio 2p1/2 : 2p3/2 = 0.50 ± 0.02 (2j+1 degeneracy)", abs(ratio - 0.5) <= 0.02, f"{ratio:.3f}")
check("06 XPS fit", "unconstrained refit: 2p1/2 broader than 2p3/2 (Coster-Kronig)", c1["fwhm"]["value"] > 1.5 * c3["fwhm"]["value"],
      f"{c1['fwhm']['value']:.2f} vs {c3['fwhm']['value']:.2f} eV")
check("06 XPS fit", "Ti 2p3/2 inside the 458.5-459.3 eV range reported for TiO2 (Thermo Fisher 458.5; Krishnan 2017 lit. 458.6-459.5)",
      458.5 <= fits["a"]["components"][0]["center"]["value"] <= 459.3, f"{fits['a']['components'][0]['center']['value']:.2f} eV")
check("06 XPS fit", "O 1s lattice in 529.7-530.7 eV and OH 1.1-2.3 eV above it (Krishnan 2017)",
      529.7 <= fits["b"]["components"][0]["center"]["value"] <= 530.7 and 1.1 <= oh["center"]["value"] - fits["b"]["components"][0]["center"]["value"] <= 2.3,
      f"{fits['b']['components'][0]['center']['value']:.2f} eV, OH +{oh['center']['value'] - fits['b']['components'][0]['center']['value']:.2f} eV")
# shared-FWHM constraint on a generic synthetic doublet with equal widths (engine test, not a chemistry claim)
rng = np.random.default_rng(5)
xg = np.round(np.arange(172.0, 158.0 - 1e-9, -0.05), 2)
ua = xpsfit.unit_area(30)
yg = 500 + 5000 / (0.9 * ua) * xpsfit.shape(xg, 164.0, 0.9, 30) + 2500 / (0.9 * ua) * xpsfit.shape(xg, 165.2, 0.9, 30)
yg = rng.poisson(yg).astype(float)
rg, _ = xpsfit.fit(xg, yg, {"background": "linear", "end_points": 15, "components": [
    {"id": "a", "center": 163.9, "fwhm": 1.2}, {"id": "b", "center": {"ref": "a", "offset": 1.2}, "fwhm": {"ref": "a", "ratio": 1.0},
                                                 "area": {"ref": "a", "ratio": 0.5}}]})
check("06 XPS fit", "engine test: shared FWHM ({'ref': id}) recovers a common 0.90 eV width within 3 %",
      abs(rg["components"][1]["fwhm"]["value"] / 0.9 - 1) <= 0.03 and rg["components"][0]["fwhm"]["value"] == rg["components"][1]["fwhm"]["value"],
      f"{rg['components'][0]['fwhm']['value']:.3f} eV")
tr = json.load(open(os.path.join(d, "figures", "fig_xps_tio2_fit.trace.json"), encoding="utf-8"))
fp = [c for c in tr["checks"] if c["check"] in ("fit_parameters", "fit_envelope", "fit_arrays_hash")]
check("06 XPS fit", "trace-back re-ran both fits from the raw files and matched parameters, envelope and drawn arrays",
      len(fp) == 6 and all(c["ok"] for c in fp), f"{sum(c['ok'] for c in fp)}/{len(fp)}")

# ---------------------------------------------------------------- 7 xlsx isotherm
d = case_dir("07")
import xlsxio  # noqa: E402
wb1, wb2 = xlsxio.read_stdlib(os.path.join(d, "data", "TiO2_N2_77K.xlsx")), None
try:
    wb2 = xlsxio.read_openpyxl(os.path.join(d, "data", "TiO2_N2_77K.xlsx"))
except ImportError:
    pass
if wb2:
    same = all(wb1["grids"][s].cells == wb2["grids"][s].cells for s in wb1["sheets"])
    check("07 xlsx isotherm", "stdlib reader and openpyxl read identical cells in every sheet", same, wb2["reader"])
t_ads = xlsxio.find_table(wb1["grids"]["Adsorption"])
t_des = xlsxio.find_table(wb1["grids"]["Desorption"])
check("07 xlsx isotherm", "header row + separate units row detected (Adsorption sheet)", t_ads["units_row"] == t_ads["header_row"] + 1,
      f"header row {t_ads['header_row']}, units row {t_ads['units_row']}, {t_ads['columns']}")
check("07 xlsx isotherm", "blank rows inside the Desorption table skipped and recorded", t_des["blank_rows_skipped"] == [18, 28], str(t_des["blank_rows_skipped"]))
P = np.array([r[0] for r in t_ads["data"]]); V = np.array([r[1] for r in t_ads["data"]])
m = (P >= 0.05) & (P <= 0.30)
yb = P[m] / (V[m] * (1 - P[m]))
slope, icpt = np.polyfit(P[m], yb, 1)
vm, C = 1 / (slope + icpt), slope / icpt + 1
S = vm * 0.162e-18 * 6.02214076e23 / 22414.0
check("07 xlsx isotherm", "BET (0.05-0.30 P/P0) surface area within 2 % of the simulated 120 m² g⁻¹", abs(S / 120 - 1) <= 0.02, f"S_BET = {S:.1f} m² g⁻¹, C = {C:.0f}")
check("07 xlsx isotherm", "BET C constant positive (Rouquerol criterion)", C > 0, f"C = {C:.0f}")
Pd = np.array([r[0] for r in t_des["data"]]); Vd = np.array([r[1] for r in t_des["data"]])
gap = Vd - np.interp(Pd, P, V)
closed = Pd[gap < 0.03 * np.interp(Pd, P, V)]
closure = max(p_ for p_ in closed if p_ < 0.6)
check("07 xlsx isotherm", "hysteresis closes at 0.40-0.50 P/P0 (N2 77 K lower closure ≈ 0.42, Thommes et al. 2015)", 0.40 <= closure <= 0.50, f"closes at {closure:.2f}")
prov = json.load(open(os.path.join(d, "figures", "fig_n2_isotherm.provenance.json"), encoding="utf-8"))
check("07 xlsx isotherm", "provenance records sheet and cell range for every series",
      all(s["source"].get("sheet") and s["source"].get("cell_range") for s in prov["series"]),
      "; ".join(f"{s['source']['sheet']}!{s['source']['cell_range']}" for s in prov["series"]))
tr = json.load(open(os.path.join(d, "figures", "fig_n2_isotherm.trace.json"), encoding="utf-8"))
rp = [c for c in tr["checks"] if c["check"] == "raw_reparse"]
check("07 xlsx isotherm", "trace-back re-read the workbook (recorded sheet + range) and got the same rows",
      rp and all(c["ok"] for c in rp), "; ".join(f"{c.get('reader_render')} -> {c.get('reader_trace')}" for c in rp))

# ---------------------------------------------------------------- R regression tests for the reviewer findings (round-2 real-model review)
import copy as _copy  # noqa: E402
import contextlib as _cl  # noqa: E402
import io as _io  # noqa: E402
import figcore as fc  # noqa: E402


def _codes(spec, ws):
    with _cl.redirect_stderr(_io.StringIO()):
        r = fc.check(spec, ws, sketch=False)
    return {i["code"] for i in r["issues"] if i["severity"] == "error"}


R = "R regression"
for raw, want in [("Ti4+ 2p3/2", "Ti$^{4+}$ 2p$_{3/2}$"), ("E (V vs. Fc/Fc+)", "E (V vs. Fc/Fc$^{+}$)"), ("Fc+/Fc", "Fc$^{+}$/Fc"),
                  ("Pt 4f7/2, Ti 3d5/2", "Pt 4f$_{7/2}$, Ti 3d$_{5/2}$"), ("Relative pressure (P/P0)", "Relative pressure ($P/P_0$)"),
                  ("2Theta (deg)", "2$\\theta$ (°)"), ("2θ (degree)", "2θ (°)"), ("Quantity adsorbed (cm3/g STP)", "Quantity adsorbed (cm$^{3}$ g$^{-1}$ STP)"),
                  ("j (mA/cm2)", "j (mA cm$^{-2}$)"), ("50 mV/s", "50 mV s$^{-1}$"), ("O2- lattice", "O$^{2-}$ lattice"),
                  ("Sample S1, P25, Ser177, (S2), m/z", "Sample S1, P25, Ser177, (S2), m/z")]:
    got = fc.chem_format(raw)
    check(R, f"notation: {raw!r} -> {want!r} (and idempotent)", got == want and fc.chem_format(got) == got, repr(got))

ws1 = case_dir("01")
nmr = json.load(open(os.path.join(ws1, "specs", "fig_13C_ethyl_acetate.json"), encoding="utf-8"))
t = _copy.deepcopy(nmr); t.pop("xlim", None); t["series"][0]["transforms"] = [{"op": "crop", "min": 0, "max": 180}]
check(R, "NMR cropped at 0 ppm: TMS on the frame blocks export (data/peak-at-edge)", "data/peak-at-edge" in _codes(t, ws1), str(_codes(t, ws1)))
t = _copy.deepcopy(nmr); t["peak_labels"] = [pl for pl in t["peak_labels"] if pl["text"] != "TMS"]
check(R, "NMR with TMS in range but unlabelled blocks export (annotation/nmr-peak-unlabelled)", "annotation/nmr-peak-unlabelled" in _codes(t, ws1), str(_codes(t, ws1)))
t = _copy.deepcopy(nmr); t["peak_labels"] = [pl for pl in t["peak_labels"] if pl["x"] != 60.49]
check(R, "NMR literature shift present in the data but unlabelled blocks export (annotation/reference-unlabelled)",
      "annotation/reference-unlabelled" in _codes(t, ws1), str(_codes(t, ws1)))
check(R, "NMR committed spec passes the new checks", not _codes(nmr, ws1), str(_codes(nmr, ws1)))

ws5 = case_dir("05")
ov = json.load(open(os.path.join(ws5, "specs", "fig_tio2_annealing_overview.json"), encoding="utf-8"))
t = _copy.deepcopy(ov); t["panels"][2]["ylim"] = [0, 105]
check(R, "panel (c) with ylim [0, 105]: the 800 °C symbol at y = 0 is cut -> data/marker-at-edge", "data/marker-at-edge" in _codes(t, ws5), str(_codes(t, ws5)))
t = _copy.deepcopy(ov); t["panels"][2]["series"][0].pop("yerr"); t["panels"][2]["series"][0].pop("yerr_note")
check(R, "panel (c) without yerr while the csv has an uncertainty column -> data/error-column-unused", "data/error-column-unused" in _codes(t, ws5), str(_codes(t, ws5)))
t = _copy.deepcopy(ov); t["panels"][2]["series"][0].pop("yerr_note")
check(R, "panel (c) error bars smaller than the symbols without yerr_note -> errorbar/hidden", "errorbar/hidden" in _codes(t, ws5), str(_codes(t, ws5)))
with _cl.redirect_stderr(_io.StringIO()):
    ent = fc.inspect_path(os.path.join(ws5, "data", "phase_content.csv"), ws5)
dr = fc.draft_specs(ent)[0]["spec"]["series"][0]
check(R, "figure_inspect: phase_content.csv is a derived x-y table (not XRD); draft uses the uncertainty column as yerr, line+markers",
      dr.get("yerr") == "Uncertainty (wt%)" and dr.get("y") == "Anatase content (wt%)" and dr.get("style") == "line+markers"
      and fc.draft_specs(ent)[0]["spec"]["type"] == "line", json.dumps({k: dr.get(k) for k in ("y", "yerr", "style")}, ensure_ascii=False))

ws2 = case_dir("02")
xr = json.load(open(os.path.join(ws2, "specs", "fig_xrd_tio2_annealing.json"), encoding="utf-8"))
t = _copy.deepcopy(xr); t["height_mm"] = 140
check(R, "single-column XRD 85 × 140 mm blocks export (figure/aspect-ratio)", "figure/aspect-ratio" in _codes(t, ws2), str(_codes(t, ws2)))
t = _copy.deepcopy(xr); t.pop("height_mm")
check(R, "default height for a single-column figure passes the aspect check", "figure/aspect-ratio" not in _codes(t, ws2), str(_codes(t, ws2)))
ws6 = case_dir("06")
xp = json.load(open(os.path.join(ws6, "specs", "fig_xps_tio2_fit.json"), encoding="utf-8"))
t = _copy.deepcopy(xp); t["panels"][0]["series"][0]["transforms"] = [{"op": "crop", "min": 455, "max": 468}]
check(R, "XPS fit data cropped to 455-468 eV: symbols get an automatic margin, none on the frame", "data/marker-at-edge" not in _codes(t, ws6), str(_codes(t, ws6)))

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
