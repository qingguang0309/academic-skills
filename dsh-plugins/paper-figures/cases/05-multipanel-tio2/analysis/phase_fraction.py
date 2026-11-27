"""Anatase content of each annealed TiO2 sample from its raw XRD file (Spurr-Myers).

    python analysis/phase_fraction.py      # writes data/phase_content.csv

x_A = 1 / (1 + K * I_R(110) / I_A(101)), K = 1.26 (Spurr & Myers, Anal. Chem. 1957, 29, 760),
I = integrated intensity of A(101) (24.2-26.4 deg) and R(110) (26.6-28.3 deg) above a straight
background drawn between the window ends (mean of 5 points each). The 1-sigma uncertainty is the
counting (Poisson) error of the two areas propagated through the formula; the empirical constant K
and peak overlap add systematic error that is not included.

The csv header records the sha256 of every XRD file it was computed from, so a reader can check
that panel (c) of the figure belongs to the patterns in panel (a).
"""
import glob
import hashlib
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CASE = os.path.dirname(HERE)
K = 1.26


def read_xy(path):
    xs, ys = [], []
    for line in open(path, encoding="utf-8"):
        parts = line.split()
        try:
            a, b = float(parts[0]), float(parts[1])
        except (ValueError, IndexError):
            continue
        xs.append(a); ys.append(b)
    return xs, ys


def area(xs, ys, lo, hi):
    pts = [(x, y) for x, y in zip(xs, ys) if lo <= x <= hi]
    x = [p[0] for p in pts]; y = [p[1] for p in pts]
    b0 = sum(y[:5]) / 5; b1 = sum(y[-5:]) / 5
    x0, x1 = x[0], x[-1]
    a = var = 0.0
    for k in range(len(x) - 1):
        dx = x[k + 1] - x[k]
        for j in (k, k + 1):
            base = b0 + (b1 - b0) * (x[j] - x0) / (x1 - x0)
            a += 0.5 * dx * (y[j] - base)
            var += (0.5 * dx) ** 2 * max(y[j], 1.0)
    return a, math.sqrt(var)


def main():
    rows = []
    files = sorted(glob.glob(os.path.join(CASE, "data", "xrd", "TiO2_*C.xy")), key=lambda p: int(os.path.basename(p)[5:8]))
    for f in files:
        t = int(os.path.basename(f)[5:8])
        xs, ys = read_xy(f)
        ia, sa = area(xs, ys, 24.2, 26.4)
        ir, sr = area(xs, ys, 26.6, 28.3)
        ia, ir = max(ia, 0.0), max(ir, 0.0)          # a phase below the noise counts as absent
        d = ia + K * ir
        xa = ia / d                                   # = 1 / (1 + K I_R / I_A)
        s_x = math.sqrt((K * ir / d ** 2 * sa) ** 2 + (K * ia / d ** 2 * sr) ** 2)
        sha = hashlib.sha256(open(f, "rb").read()).hexdigest()
        rows.append((t, 100 * xa, 100 * s_x, os.path.relpath(f, CASE), sha))
    out = os.path.join(CASE, "data", "phase_content.csv")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("# Anatase content from XRD (Spurr-Myers, K = 1.26), computed by analysis/phase_fraction.py\n")
        fh.write("# Integrated A(101) 24.2-26.4 deg and R(110) 26.6-28.3 deg above a linear background; 1-sigma = counting error only\n")
        for t, _, _, rel, sha in rows:
            fh.write(f"# source {rel} sha256 {sha}\n")
        fh.write("Annealing temperature (°C),Anatase content (wt%),Uncertainty (wt%)\n")
        for t, xa, s, _, _ in rows:
            fh.write(f"{t},{xa:.2f},{s:.2f}\n")
    print("wrote", os.path.relpath(out, CASE))


if __name__ == "__main__":
    main()
