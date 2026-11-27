"""figcore — raw instrument data -> journal figure, with provenance and trace-back.

Part of the DSH plugin ``dsh-plugin-paper-figures``. Styling and the layout check
come from ``paperfig.py`` (copied unchanged from the paper-figures Skill). This
module adds what the Skill left to the model:

* ``load_table``  sniff an instrument text export (metadata header, delimiter,
  column names, units) and remember exactly how it was parsed;
* ``detect_type`` guess XRD / XPS / Raman / FTIR / CV / EIS / isotherm from the
  column names and the numbers themselves;
* ``render``      draw a figure from a small declarative spec, export PDF/PNG,
  write a reproducible script, the plotted arrays and a provenance record;
* ``check``       re-run the geometry check plus plotting-convention checks;
* ``trace``       re-read the raw files with the recorded parse settings (an
  independent ``numpy.loadtxt`` path), re-apply the recorded transformations and
  verify the arrays inside the figure, plus file hashes and a clean re-render.

Only numpy + matplotlib (+ Pillow, already a matplotlib dependency) are needed.
"""

from __future__ import annotations

import contextlib
import copy
import datetime as _dt
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np

os.environ.setdefault("MPLBACKEND", "Agg")
# Fixed PDF CreationDate -> the same spec + data give byte-identical PDFs.
os.environ.setdefault("SOURCE_DATE_EPOCH", "946684800")

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import paperfig as pf  # noqa: E402

PLUGIN = "dsh-plugin-paper-figures"
VERSION = "0.1.0"
PAPERFIG_SOURCE = {
    "repo": "academic-skills/skills/paper-figures",
    "commit": "f1acef54c70f1d701a120fcd0e32adcbbd1dd536",
    "file": "scripts/paperfig.py",
    "sha256": "d8b350d9b646a3ff3021d99a00fba80da66cf8bf510fd40d697a53f82d15cbb5",
}
PROV_SCHEMA = "paper-figures-provenance/1"
DATA_EXT = {".csv", ".txt", ".xy", ".dat", ".tsv", ".asc", ".prn", ".mpt", ".chi", ".uxd", ".ras"}

# ------------------------------------------------------------------ helpers


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_arrays(*arrays) -> str:
    h = hashlib.sha256()
    for a in arrays:
        h.update(np.ascontiguousarray(np.asarray(a, dtype="<f8")).tobytes())
    return h.hexdigest()


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def rel(path: str, root: str) -> str:
    try:
        r = os.path.relpath(os.path.abspath(path), os.path.abspath(root))
    except ValueError:          # other drive on Windows
        return os.path.abspath(path)
    return r.replace(os.sep, "/") if not r.startswith("..") else os.path.abspath(path)


def _finite(a):
    a = np.asarray(a, dtype=float)
    return a[np.isfinite(a)]


def _rng(a):
    f = _finite(a)
    return [float(f.min()), float(f.max())] if f.size else [None, None]


# ------------------------------------------------------------------ parsing

_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eEdD][+-]?\d+)?$")
_DELIMS = [("\t", "tab"), (",", "comma"), (";", "semicolon"), (None, "whitespace")]


def _split(line: str, delim):
    if delim is None:
        return line.split()
    return [t.strip() for t in line.rstrip("\r\n").split(delim)]


def _is_num(tok: str) -> bool:
    return bool(_NUM.match(tok.strip()))


def _to_float(tok: str) -> float:
    return float(tok.strip().replace("D", "E").replace("d", "e"))


def _read_text(path: str):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace"), "latin-1"


_UNIT_RE = [
    re.compile(r"^(?P<name>.*?)\s*\((?P<unit>[^()]*)\)\s*$"),
    re.compile(r"^(?P<name>.*?)\s*\[(?P<unit>[^\[\]]*)\]\s*$"),
    re.compile(r"^(?P<name>[^/]+?)\s*/\s*(?P<unit>[^/]+)$"),
]


def split_unit(header: str):
    """'Potential (V vs. Ag/AgCl)' -> ('Potential', 'V vs. Ag/AgCl'); 'Ewe/V' -> ('Ewe', 'V')."""
    h = header.strip().strip('"').strip()
    if re.fullmatch(r"(?i)p\s*/\s*p[0o°]", h) or re.fullmatch(r"(?i)relative pressure.*", h):
        return h, ""
    for rx in _UNIT_RE:
        m = rx.match(h)
        if m and m.group("name").strip():
            return m.group("name").strip(), m.group("unit").strip()
    return h, ""


def _numeric_runs(lines, delim):
    """Longest run of fully numeric rows with a constant column count."""
    best = (0, 0, 0)  # (length, start, ncols)
    start, ncols, length = None, 0, 0
    for i, line in enumerate(lines + [""]):
        s = line.strip()
        toks = _split(line, delim) if s else []
        toks = [t for t in toks if t != ""] if delim is None else toks
        if delim is not None and toks and toks[-1] == "":
            toks = toks[:-1]          # trailing delimiter
        ok = bool(toks) and all(_is_num(t) for t in toks)
        if ok and (start is None or len(toks) == ncols):
            if start is None:
                start, ncols, length = i, len(toks), 0
            length += 1
            continue
        if start is not None and length > best[0]:
            best = (length, start, ncols)
        start, ncols, length = (i, len(toks), 1) if ok else (None, 0, 0)
    return best


def load_table(path: str, parse: dict | None = None) -> dict:
    """Read a numeric table from an instrument text export.

    Returns {columns, units, data (n x m float array), parse, meta}. ``parse``
    records everything needed to re-read the same numbers: encoding, delimiter,
    1-based header line, first/last data line, column names.
    """
    text, enc = _read_text(path)
    lines = text.splitlines()
    if parse and parse.get("delimiter_name"):
        cands = [d for d in _DELIMS if d[1] == parse["delimiter_name"]]
    else:
        cands = _DELIMS
    best = None
    for delim, dname in cands:
        length, start, ncols = _numeric_runs(lines, delim)
        score = length * (1 + 0.01 * min(ncols, 20)) if ncols >= 1 else 0
        if ncols == 1 and delim is not None:
            score *= 0.5     # a single column is better explained by whitespace
        if best is None or score > best[0]:
            best = (score, delim, dname, length, start, ncols)
    if not best or best[3] < 3:
        raise ValueError(f"{os.path.basename(path)}: no block of >=3 numeric rows found (not a data table?)")
    _, delim, dname, length, start, ncols = best
    rows = []
    for line in lines[start:start + length]:
        toks = _split(line, delim)
        toks = [t for t in toks if t != ""] if delim is None else toks
        if delim is not None and len(toks) > ncols and toks[-1] == "":
            toks = toks[:-1]
        rows.append([_to_float(t) for t in toks[:ncols]])
    data = np.array(rows, dtype=float)

    # header: nearest non-empty line above the block whose token count matches
    header_line, names = None, None
    j = start - 1
    while j >= 0 and not lines[j].strip():
        j -= 1
    if j >= 0:
        cand = lines[j].lstrip("#%;").strip()
        toks = _split(cand, delim)
        if delim is None and len(toks) != ncols:
            toks = [t for t in re.split(r"\t|\s{2,}", cand) if t.strip()]
        if delim is not None and len(toks) > ncols and toks[-1] == "":
            toks = toks[:-1]
        if len(toks) == ncols and not all(_is_num(t) for t in toks):
            header_line, names = j + 1, [t.strip().strip('"') for t in toks]
    if names is None:
        names = [f"col{k + 1}" for k in range(ncols)]
    pairs = [split_unit(n) for n in names]

    meta = {}
    for line in lines[: (header_line - 1) if header_line else start]:
        m = re.match(r"^\s*[#%;]?\s*([^:=\t]{1,60}?)\s*[:=\t]\s*(.+?)\s*$", line)
        if m and len(meta) < 40:
            meta[m.group(1).strip()] = m.group(2).strip()

    rec = {
        "encoding": enc,
        "delimiter_name": dname,
        "header_line": header_line,
        "first_data_line": start + 1,
        "last_data_line": start + length,
        "n_rows": int(data.shape[0]),
        "n_columns": int(ncols),
        "columns": names,
        "skipped_lines_before_data": start,
        "trailing_lines_ignored": max(0, len([l for l in lines[start + length:] if l.strip()])),
    }
    return {"columns": names, "names": [p[0] for p in pairs], "units": [p[1] for p in pairs],
            "data": data, "parse": rec, "meta": meta}


def strict_reload(path: str, parse: dict) -> np.ndarray:
    """Independent re-read for trace-back: only the recorded settings, numpy.loadtxt."""
    raw = open(path, "rb").read().decode(parse["encoding"])
    lines = raw.splitlines()[parse["first_data_line"] - 1: parse["last_data_line"]]
    delim = {"tab": "\t", "comma": ",", "semicolon": ";", "whitespace": None}[parse["delimiter_name"]]
    lines = [l.rstrip(delim) if delim else l for l in lines]
    arr = np.loadtxt(lines, delimiter=delim, ndmin=2,
                     usecols=range(parse["n_columns"]),
                     converters=None)
    return arr


# ------------------------------------------------------------------ detection

TYPE_LABELS = {
    "xrd": "X-ray diffraction pattern",
    "xps": "X-ray photoelectron spectrum",
    "nmr": "NMR spectrum (1D, chemical-shift axis)",
    "raman": "Raman spectrum",
    "ftir": "FTIR spectrum",
    "cv": "Cyclic voltammogram (also LSV)",
    "eis": "Impedance (Nyquist)",
    "isotherm": "Gas sorption isotherm",
    "line": "Generic x-y line plot",
}


def _turning_points(x):
    d = np.sign(np.diff(_finite(x)))
    d = d[d != 0]
    return int(np.sum(d[1:] != d[:-1])) if d.size > 1 else 0


def _col(names, *pats):
    for i, n in enumerate(names):
        low = n.lower()
        if any(re.search(p, low) for p in pats):
            return i
    return None


def detect_type(tab: dict) -> dict:
    cols = [c.lower() for c in tab["columns"]]
    joined = " ".join(cols) + " " + " ".join(f"{k} {v}" for k, v in tab["meta"].items()).lower()
    data = tab["data"]
    x = data[:, 0]
    xr = _rng(x)
    scores, reasons, mapping = {}, {}, {}

    def add(t, s, why):
        scores[t] = scores.get(t, 0) + s
        reasons.setdefault(t, []).append(why)

    i_tt = _col(cols, r"2\s*-?\s*th", r"2θ", r"two.?theta", r"angle", r"\bdeg")
    if i_tt is not None:
        add("xrd", 3, f"column '{tab['columns'][i_tt]}' looks like 2theta"); mapping["xrd"] = i_tt
    if re.search(r"xrd|diffract|cu ?k|wavelength.*1\.54", joined):
        add("xrd", 2, "metadata mentions diffraction / Cu K-alpha")
    if xr[0] is not None and 3 <= xr[0] and xr[1] <= 150 and data.shape[1] <= 3 and np.all(np.diff(x) > 0):
        step = float(np.median(np.diff(x)))
        if 0.002 <= step <= 0.1:
            add("xrd", 2, f"monotonic x {xr[0]:.3g}-{xr[1]:.3g} with step {step:.3g} (typical 2theta scan)")

    i_be = _col(cols, r"binding", r"\bbe\b", r"\bev\b")
    if i_be is not None or re.search(r"\bxps\b|photoelectron|binding energy", joined):
        add("xps", 3, "binding energy / XPS keywords"); mapping["xps"] = i_be if i_be is not None else 0
    if xr[0] is not None and xr[0] >= 0 and xr[1] <= 1500 and data.shape[0] > 50 and np.all(np.diff(x) < 0):
        add("xps", 1, "x decreasing (binding-energy scans usually run high->low)")

    i_ppm = _col(cols, r"\bppm\b", r"chemical shift", r"^δ", r"delta")
    if i_ppm is not None or re.search(r"\bnmr\b|cdcl3|dmso-d6|13c|1h", joined):
        add("nmr", 3 if i_ppm is not None else 1, "chemical-shift / ppm / NMR keywords"); mapping["nmr"] = i_ppm if i_ppm is not None else 0
        if re.search(r"\bnmr\b|cdcl3|dmso|13c|\bmhz\b", joined):
            add("nmr", 2, "metadata mentions NMR / deuterated solvent / spectrometer frequency")
    i_rs = _col(cols, r"raman", r"raman shift") if i_ppm is not None else _col(cols, r"raman", r"shift")
    if i_rs is not None or "raman" in joined:
        add("raman", 3, "Raman shift keyword"); mapping["raman"] = i_rs if i_rs is not None else 0
    i_wn = _col(cols, r"wavenumber", r"cm-1", r"cm\^-1", r"1/cm")
    if i_wn is not None or re.search(r"ftir|infrared|transmittance|absorbance", joined):
        add("ftir", 2, "wavenumber / transmittance keyword"); mapping["ftir"] = i_wn if i_wn is not None else 0
        if re.search(r"raman", joined):
            add("raman", 1, "Raman also mentioned")

    i_e = _col(cols, r"potential", r"^e\b", r"^ewe", r"volt", r"^e\s*\(", r"^u\b")
    i_i = _col(cols, r"current", r"^i\b", r"<i>", r"^j\b", r"density")
    if i_e is not None and i_i is not None:
        add("cv", 3, f"potential '{tab['columns'][i_e]}' + current '{tab['columns'][i_i]}' columns")
        mapping["cv"] = (i_e, i_i)
        tp = _turning_points(data[:, i_e])
        if tp >= 1:
            add("cv", 1, f"potential reverses direction {tp} time(s) (cyclic sweep)")
    if re.search(r"cyclic voltam|\bcv\b|scan rate", joined):
        add("cv", 1, "metadata mentions CV / scan rate")

    i_zr = _col(cols, r"z'(?!')", r"zre", r"re\s*\(z\)", r"z_?real", r"^re\b")
    i_zi = _col(cols, r"z''", r"zim", r"im\s*\(z\)", r"z_?imag", r"^-?im\b")
    if i_zr is not None and i_zi is not None:
        add("eis", 4, "real / imaginary impedance columns"); mapping["eis"] = (i_zr, i_zi)
    if _col(cols, r"freq") is not None:
        add("eis", 1, "frequency column")

    i_p = _col(cols, r"p\s*/\s*p", r"relative pressure", r"p/p0")
    if i_p is not None:
        add("isotherm", 3, "relative pressure column"); mapping["isotherm"] = i_p
    if re.search(r"bet|adsorb|isotherm|stp", joined):
        add("isotherm", 2, "sorption keywords")

    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    if not ranked:
        return {"type": "line", "confidence": "low", "reasons": ["no instrument-specific signature found"],
                "candidates": [], "suggested_columns": {"x": tab["columns"][0], "y": tab["columns"][1:2]}}
    t, s = ranked[0]
    conf = "high" if s >= 5 else "medium" if s >= 3 else "low"
    sug = {}
    m = mapping.get(t)
    if isinstance(m, tuple):
        sug = {"x": tab["columns"][m[0]], "y": [tab["columns"][m[1]]]}
    else:
        xi = m if isinstance(m, int) else 0
        sug = {"x": tab["columns"][xi], "y": [c for k, c in enumerate(tab["columns"]) if k != xi][:1]}
    cyc = _col(cols, r"cycle", r"scan\b", r"segment")
    if t == "cv" and cyc is not None:
        vals = np.unique(data[:, cyc])
        sug["select"] = {"column": tab["columns"][cyc], "values": [float(v) for v in vals[:20]]}
    return {"type": t, "confidence": conf, "reasons": reasons[t],
            "candidates": [{"type": k, "score": v} for k, v in ranked], "suggested_columns": sug}


def inspect_file(path: str, workspace: str) -> dict:
    tab = load_table(path)
    det = detect_type(tab)
    cols = []
    for k, name in enumerate(tab["columns"]):
        c = tab["data"][:, k]
        cols.append({"index": k, "name": name, "quantity": tab["names"][k], "unit": tab["units"][k],
                     "min": _rng(c)[0], "max": _rng(c)[1], "nan": int(np.sum(~np.isfinite(c))),
                     "monotonic": "increasing" if np.all(np.diff(c) > 0) else
                                  "decreasing" if np.all(np.diff(c) < 0) else "no"})
    return {"file": rel(path, workspace), "sha256": sha256_file(path), "bytes": os.path.getsize(path),
            "parse": tab["parse"], "metadata": tab["meta"], "columns": cols,
            "preview_rows": tab["data"][:3].tolist(), "detected": det}


# ------------------------------------------------------------------ transforms

UNIT_FACTORS = {  # to SI-ish base of the same family
    "A": ("A", 1.0), "mA": ("A", 1e-3), "uA": ("A", 1e-6), "µA": ("A", 1e-6), "μA": ("A", 1e-6), "nA": ("A", 1e-9),
    "V": ("V", 1.0), "mV": ("V", 1e-3),
    "Ohm": ("Ohm", 1.0), "ohm": ("Ohm", 1.0), "Ω": ("Ohm", 1.0), "kOhm": ("Ohm", 1e3), "kΩ": ("Ohm", 1e3),
    "s": ("s", 1.0), "min": ("s", 60.0), "h": ("s", 3600.0),
    "nm": ("m", 1e-9), "um": ("m", 1e-6), "µm": ("m", 1e-6), "Å": ("m", 1e-10),
}


def _unit_head(u: str) -> str:
    return (u or "").split(" vs")[0].strip()


def savgol_coeffs(window: int, order: int) -> np.ndarray:
    if window % 2 == 0 or window < order + 2:
        raise ValueError("savgol window must be odd and > order + 1")
    half = window // 2
    A = np.vander(np.arange(-half, half + 1, dtype=float), order + 1, increasing=True)
    return np.linalg.pinv(A)[0]


def _smooth(y, method, window, order):
    y = np.asarray(y, float)
    if window > y.size:
        raise ValueError(f"smooth window {window} is longer than the series ({y.size} points)")
    c = np.ones(window) / window if method == "moving_average" else savgol_coeffs(window, order)
    pad = window // 2
    yp = np.concatenate([np.full(pad, y[0]), y, np.full(pad, y[-1])])
    return np.convolve(yp, c[::-1], mode="valid")   # correlation with the window weights


def apply_transforms(x, y, ops, xunit, yunit, ctx_label=""):
    """Apply ordered transformations; return x, y, units and the fully-resolved op records."""
    x = np.asarray(x, float).copy()
    y = np.asarray(y, float).copy()
    records = []
    for raw in ops or []:
        op = dict(raw)
        kind = op.get("op")
        axis = op.get("axis", "x" if kind == "crop" else "y")
        rec = {"op": kind}
        if kind == "crop":
            lo = op.get("min", -np.inf); hi = op.get("max", np.inf)
            keep = (x >= lo) & (x <= hi)
            idx = np.nonzero(keep)[0]
            rec.update({"axis": "x", "min": None if lo == -np.inf else lo, "max": None if hi == np.inf else hi,
                        "kept_points": int(keep.sum()), "kept_index_range": [int(idx[0]), int(idx[-1])] if idx.size else None})
            x, y = x[keep], y[keep]
        elif kind in ("scale", "divide", "convert"):
            if kind == "convert":
                src = _unit_head(xunit if axis == "x" else yunit)
                dst = op["to"]
                if src not in UNIT_FACTORS or dst not in UNIT_FACTORS or UNIT_FACTORS[src][0] != UNIT_FACTORS[dst][0]:
                    raise ValueError(f"cannot convert '{src}' to '{dst}' ({ctx_label})")
                factor = UNIT_FACTORS[src][1] / UNIT_FACTORS[dst][1]
                rec.update({"from_unit": src, "to_unit": dst})
                newunit = dst + (xunit if axis == "x" else yunit)[len(src):]
            elif kind == "divide":
                factor = 1.0 / float(op["value"])
                rec["divisor"] = float(op["value"])
                newunit = op.get("unit")
            else:
                factor = float(op["factor"])
                newunit = op.get("unit")
            rec.update({"axis": axis, "factor": factor})
            if newunit is not None:
                rec["unit"] = newunit
            if axis == "x":
                x = x * factor; xunit = newunit if newunit is not None else xunit
            else:
                y = y * factor; yunit = newunit if newunit is not None else yunit
        elif kind == "shift":
            v = float(op["value"])
            rec.update({"axis": axis, "value": v})
            if op.get("unit") is not None:
                rec["unit"] = op["unit"]
            if axis == "x":
                x = x + v; xunit = op.get("unit", xunit)
            else:
                y = y + v; yunit = op.get("unit", yunit)
        elif kind == "baseline":
            method = op.get("method", "min")
            if method == "min":
                b = float(np.nanmin(y)); y = y - b
                rec.update({"method": "min", "subtracted": b})
            elif method == "linear":
                n = int(op.get("edge_points", 10))
                xa, ya = np.mean(x[:n]), np.mean(y[:n]); xb, yb = np.mean(x[-n:]), np.mean(y[-n:])
                slope = (yb - ya) / (xb - xa); icpt = ya - slope * xa
                y = y - (slope * x + icpt)
                rec.update({"method": "linear", "edge_points": n, "slope": float(slope), "intercept": float(icpt)})
            else:
                raise ValueError(f"unknown baseline method {method}")
        elif kind == "normalize":
            method = op.get("method", "max")
            if method == "max":
                d = float(np.nanmax(y)); y = y / d
                rec.update({"method": "max", "divisor": d})
            elif method == "minmax":
                lo, hi = float(np.nanmin(y)), float(np.nanmax(y)); y = (y - lo) / (hi - lo)
                rec.update({"method": "minmax", "min": lo, "max": hi})
            elif method == "value":
                d = float(op["value"]); y = y / d
                rec.update({"method": "value", "divisor": d})
            else:
                raise ValueError(f"unknown normalize method {method}")
            yunit = "a.u." if method != "value" or op.get("unit") is None else op["unit"]
        elif kind == "offset":
            v = float(op["value"]); y = y + v
            rec.update({"axis": "y", "value": v})
            if op.get("auto"):
                rec["auto"] = True
        elif kind == "smooth":
            method = op.get("method", "savgol")
            w = int(op.get("window", 11)); o = int(op.get("order", 3))
            y = _smooth(y, method, w, o)
            rec.update({"method": method, "window": w, "order": o if method == "savgol" else None,
                        "edge": "nearest-value padding"})
        elif kind == "negate":
            if axis == "x":
                x = -x
            else:
                y = -y
            rec.update({"axis": axis})
        elif kind == "downsample":
            k = int(op["every"]); x, y = x[::k], y[::k]
            rec.update({"every": k})
        else:
            raise ValueError(f"unknown transform op '{kind}' ({ctx_label})")
        if "note" in op:
            rec["note"] = op["note"]
        records.append(rec)
    return x, y, xunit, yunit, records


def replay_transforms(x, y, records):
    """Independent re-application for trace-back, from *resolved* records only.

    Data-dependent ops (normalize, baseline) are replayed with the recorded
    numbers and, separately, recomputed so a mismatch shows which one drifted.
    """
    x = np.asarray(x, float).copy(); y = np.asarray(y, float).copy()
    notes = []
    for r in records:
        k = r["op"]; ax = r.get("axis", "y")
        if k == "crop":
            lo = -np.inf if r["min"] is None else r["min"]; hi = np.inf if r["max"] is None else r["max"]
            m = (x >= lo) & (x <= hi)
            if int(m.sum()) != r["kept_points"]:
                notes.append(f"crop kept {int(m.sum())} points, record says {r['kept_points']}")
            x, y = x[m], y[m]
        elif k in ("scale", "divide", "convert"):
            if ax == "x":
                x = x * r["factor"]
            else:
                y = y * r["factor"]
        elif k == "shift":
            if ax == "x":
                x = x + r["value"]
            else:
                y = y + r["value"]
        elif k == "baseline":
            if r["method"] == "min":
                b = float(np.nanmin(y))
                if not math.isclose(b, r["subtracted"], rel_tol=1e-9, abs_tol=1e-12):
                    notes.append(f"baseline min recomputed {b} vs recorded {r['subtracted']}")
                y = y - r["subtracted"]
            else:
                y = y - (r["slope"] * x + r["intercept"])
        elif k == "normalize":
            if r["method"] in ("max", "value"):
                if r["method"] == "max":
                    d = float(np.nanmax(y))
                    if not math.isclose(d, r["divisor"], rel_tol=1e-9):
                        notes.append(f"normalize max recomputed {d} vs recorded {r['divisor']}")
                y = y / r["divisor"]
            else:
                y = (y - r["min"]) / (r["max"] - r["min"])
        elif k == "offset":
            y = y + r["value"]
        elif k == "smooth":
            y = _smooth(y, r["method"], r["window"], r["order"] or 0)
        elif k == "negate":
            if ax == "x":
                x = -x
            else:
                y = -y
        elif k == "downsample":
            x, y = x[::r["every"]], y[::r["every"]]
        else:
            notes.append(f"unknown op {k}")
    return x, y, notes


# ------------------------------------------------------------------ chemical text formatting

ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr
Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re
Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am D""".split())
# single-element species that are formulas even with one symbol (C60, O2 ...); otherwise a formula needs >= 2 symbols,
# so sample names such as "S1" or "P25" are left alone
ORGANIC_ABBR = {"Me", "Et", "Pr", "Bu", "Ph", "Ac", "Bn", "Cp", "Py", "Bz", "Tf", "Ts"}   # allowed inside formulas (Bu4NPF6)
SINGLE_ELEMENT_FORMULAS = {"C60", "C70", "O2", "O3", "H2", "N2", "S8", "P4", "Cl2", "Br2", "I2", "F2", "D2"}
NMR_ISOTOPES = {"1H", "2H", "3H", "6Li", "7Li", "10B", "11B", "13C", "14N", "15N", "17O", "19F", "23Na", "27Al", "29Si",
                "31P", "33S", "35Cl", "37Cl", "51V", "59Co", "77Se", "79Br", "81Br", "89Y", "103Rh", "113Cd", "119Sn",
                "127I", "129Xe", "133Cs", "195Pt", "199Hg", "207Pb"}
_MATH_SPLIT = re.compile(r"(\$[^$]*\$)")
_ISOTOPE = re.compile(r"(?<![A-Za-z0-9.\$^])(\d{1,3})([A-Z][a-z]?)(?![a-z])")
_TOKEN = re.compile(r"(?<![A-Za-z0-9\$_])[A-Z(\[][A-Za-z0-9()\[\]]*")
_PARTS = re.compile(r"\(|\)|\[|\]|[A-Z][a-z]?|\d+")
_CHARGE = re.compile(r"(\]|\))(\d*)([+\-−])(?=$|[\s,;.)])")
_DELTA = re.compile(r"δ\s?(H|C|N|F|P|Si|B|Li|Al|Sn|Pt|Se)(?![a-z])")


def _formula_sub(tok):
    """'CDCl3' -> 'CDCl$_3$'; returns None if tok is not a chemical formula with counts."""
    parts = _PARTS.findall(tok)
    if "".join(parts) != tok or not re.search(r"[A-Za-z\)\]]\d", tok):
        return None
    symbols = [q for q in parts if q[0].isalpha()]
    if not symbols or any(q not in ELEMENTS and q not in ORGANIC_ABBR for q in symbols) or parts[0].isdigit():
        return None
    if not any(q in ELEMENTS for q in symbols):
        return None
    if len(symbols) < 2 and tok not in SINGLE_ELEMENT_FORMULAS:
        return None
    out, prev = [], None
    for q in parts:
        if q.isdigit() and prev is not None and (prev[0].isalpha() or prev in (")", "]")):
            out.append(f"$_{{{q}}}$" if len(q) > 1 else f"$_{q}$")
        else:
            out.append(q)
        prev = q
    return "".join(out)


def chem_format(text):
    """Subscripts for chemical formulas, superscripts for NMR isotope labels, δ with the nucleus as subscript.
    Text inside $...$ is left alone, so formatting is idempotent; plain numbers (77.16, 2θ, Ser177) are untouched."""
    if not isinstance(text, str) or not text:
        return text
    pieces = _MATH_SPLIT.split(text)
    for k, seg in enumerate(pieces):
        if k % 2 == 1:          # math segment
            continue
        seg = _DELTA.sub(lambda m: f"$\\delta_\\mathrm{{{m.group(1)}}}$", seg)
        seg = _ISOTOPE.sub(lambda m: f"$^{{{m.group(1)}}}${m.group(2)}" if m.group(1) + m.group(2) in NMR_ISOTOPES else m.group(0), seg)
        seg = _CHARGE.sub(lambda m: f"{m.group(1)}$^{{{m.group(2)}{'-' if m.group(3) in '-−' else '+'}}}$", seg)
        sub = _MATH_SPLIT.split(seg)
        for j in range(0, len(sub), 2):
            sub[j] = _TOKEN.sub(lambda m: _formula_sub(m.group(0)) or m.group(0), sub[j])
        pieces[k] = "".join(sub)
    return "".join(pieces)


def nmr_nucleus(spec, tabs_meta_text):
    """Nucleus for the δ axis label: spec['nucleus'], else the first isotope named in labels/metadata."""
    if spec.get("nucleus"):
        return re.sub(r"^\d+", "", str(spec["nucleus"]))
    m = re.search(r"(?<![0-9])(1H|13C|15N|19F|31P|29Si|11B|7Li|27Al|119Sn|195Pt|77Se)(?![0-9a-z])", tabs_meta_text)
    return re.sub(r"^\d+", "", m.group(1)) if m else None


# ------------------------------------------------------------------ figure types

AXIS_DEFAULTS = {
    "xrd":   (r"2$\theta$ (°)", "Intensity (a.u.)"),
    "xps":   ("Binding energy (eV)", "Intensity (a.u.)"),
    "nmr":   (r"$\delta_\mathrm{C}$ (ppm)", "Intensity (a.u.)"),
    "raman": (r"Raman shift (cm$^{-1}$)", "Intensity (a.u.)"),
    "ftir":  (r"Wavenumber (cm$^{-1}$)", "Transmittance (%)"),
    "cv":    ("Potential (V)", "Current (mA)"),
    "eis":   (r"Z$'$ ($\Omega$)", r"$-$Z$''$ ($\Omega$)"),
    "isotherm": (r"Relative pressure ($P/P_0$)", r"Quantity adsorbed (cm$^3$ g$^{-1}$, STP)"),
    "line":  (None, None),
}
STACKED = {"xrd", "xps", "raman", "ftir", "nmr"}
SPECTRA = {"xrd", "xps", "raman", "ftir", "nmr"}
AU_TYPES = {"xrd", "xps", "raman", "nmr"}


def is_au_axis(ftype, ax):
    return ftype in AU_TYPES or "a.u." in ax.get_ylabel()
REVERSED_X = {"xps", "ftir", "nmr"}

_PRETTY_UNITS = [("cm-1", r"cm$^{-1}$"), ("cm^-1", r"cm$^{-1}$"), ("cm-2", r"cm$^{-2}$"),
                 ("cm^-2", r"cm$^{-2}$"), ("g-1", r"g$^{-1}$"), ("Ohm", r"$\Omega$"), ("ohm", r"$\Omega$"),
                 ("deg", "°"), ("uA", "µA")]


def _pretty_unit(u: str) -> str:
    for a, b in _PRETTY_UNITS:
        u = u.replace(a, b)
    return u


def _label(quantity: str, unit: str) -> str:
    return f"{quantity} ({_pretty_unit(unit)})" if unit else quantity


def _resolve_col(tab, key, what):
    if isinstance(key, int):
        if not 0 <= key < len(tab["columns"]):
            raise ValueError(f"{what}: column index {key} out of range (0..{len(tab['columns']) - 1})")
        return key
    for i, (c, n) in enumerate(zip(tab["columns"], tab["names"])):
        if key in (c, n):
            return i
    low = str(key).lower()
    for i, c in enumerate(tab["columns"]):
        if c.lower() == low or tab["names"][i].lower() == low:
            return i
    raise ValueError(f"{what}: no column named {key!r}; available: {tab['columns']}")


def _resolve_path(p, workspace):
    return p if os.path.isabs(p) else os.path.join(workspace, p)


def validate_spec(spec: dict) -> list[str]:
    errs = []
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", str(spec.get("name", ""))):
        errs.append("spec.name is required: letters, digits, _ . - only (it becomes the file stem)")
    if spec.get("type", "line") not in AXIS_DEFAULTS:
        errs.append(f"spec.type must be one of {sorted(AXIS_DEFAULTS)}")
    if spec.get("journal", "wiley") not in pf.JOURNALS:
        errs.append(f"spec.journal must be one of {sorted(pf.JOURNALS)}")
    ser = spec.get("series")
    if not isinstance(ser, list) or not ser:
        errs.append("spec.series must be a non-empty list")
    else:
        for k, s in enumerate(ser):
            for f in ("file", "x", "y"):
                if f not in s:
                    errs.append(f"series[{k}].{f} is required")
    return errs


def build_figure(spec: dict, workspace: str):
    """Load data, apply transforms, draw. Returns fig, ax, series records (no files written)."""
    errs = validate_spec(spec)
    if errs:
        raise ValueError("invalid spec: " + "; ".join(errs))
    ftype = spec.get("type", "line")
    journal = spec.get("journal", "wiley")
    pf.setup(journal)
    width = spec.get("width", "single")
    jw = pf.JOURNALS[journal]
    if isinstance(width, str) and width not in jw:
        raise ValueError(f"width '{width}' not defined for {journal}; use one of {[k for k in jw if k not in ('font', 'max_height')]} or a number in mm")
    w_mm = jw[width] if isinstance(width, str) else float(width)
    h_mm = float(spec.get("height_mm", round(w_mm * 0.75, 1)))
    fig, ax = pf.figure(width=width, height_mm=h_mm, journal=journal)

    series_out = []
    meta_text = []
    nser = len(spec["series"])
    stack = spec.get("stack", ftype in STACKED and nser > 1)
    gap = float(spec.get("stack_gap", 0.15))
    xunit0 = yunit0 = None
    xq = yq = None
    for k, s in enumerate(spec["series"]):
        sid = s.get("id", f"s{k + 1}")
        path = _resolve_path(s["file"], workspace)
        tab = load_table(path)
        xi = _resolve_col(tab, s["x"], f"series[{k}].x")
        yi = _resolve_col(tab, s["y"], f"series[{k}].y")
        data = tab["data"]
        mask = np.ones(len(data), bool)
        where = s.get("where")
        where_rec = None
        if where:
            ci = _resolve_col(tab, where["column"], f"series[{k}].where.column")
            if "equals" in where:
                mask &= np.isclose(data[:, ci], float(where["equals"]))
            if "min" in where:
                mask &= data[:, ci] >= float(where["min"])
            if "max" in where:
                mask &= data[:, ci] <= float(where["max"])
            where_rec = {"column": tab["columns"][ci], **{kk: where[kk] for kk in ("equals", "min", "max") if kk in where}}
        if "rows" in s:
            a, b = s["rows"]
            rm = np.zeros(len(data), bool); rm[int(a):int(b)] = True
            mask &= rm
        idx = np.nonzero(mask)[0]
        if idx.size < 2:
            raise ValueError(f"series[{k}] selects {idx.size} rows; check 'where'/'rows'")
        x_raw, y_raw = data[idx, xi], data[idx, yi]
        ops = list(s.get("transforms", []))
        yunit_in = tab["units"][yi]
        if ftype == "eis" and np.nanmedian(y_raw) < 0 and not any(o.get("op") == "negate" for o in ops):
            ops.insert(0, {"op": "negate", "axis": "y", "note": "plot -Z'' (auto: imaginary part stored negative)"})
        x, y, xu, yu, recs = apply_transforms(x_raw, y_raw, ops, tab["units"][xi], yunit_in, f"series[{k}]")
        if stack:
            off = k * (1.0 + gap) if any(r["op"] == "normalize" for r in recs) else None
            if off is None:
                span = float(np.nanmax(y) - np.nanmin(y)) if y.size else 1.0
                off = k * span * (1.0 + gap)
            if k > 0:
                y = y + off
                recs.append({"op": "offset", "axis": "y", "value": float(off), "auto": True,
                             "note": f"stacking: series {k} shifted by {off:g}"})
        style = {}
        if ftype == "isotherm":
            filled = s.get("branch", "adsorption") != "desorption"
            style = dict(marker="o", ms=3, lw=0.8, mfc=None if filled else "white")
        elif ftype == "eis":
            style = dict(marker="o", ms=2.5, lw=0.6)
        color = s.get("color", pf.CYCLE[k % len(pf.CYCLE)])
        line, = ax.plot(x, y, color=color, label=chem_format(s.get("label", sid)), gid=f"pfdsh:{sid}", **style)
        meta_text.append(f"{s.get('label', '')} {tab['meta']}")
        if xunit0 is None:
            xunit0, yunit0 = xu, yu
            xq, yq = tab["names"][xi], tab["names"][yi]
        series_out.append({
            "id": sid, "label": chem_format(s.get("label", sid)), "color": color,
            "source": {"path": rel(path, workspace), "abs_path": os.path.abspath(path),
                       "sha256": sha256_file(path), "bytes": os.path.getsize(path), "parse": tab["parse"]},
            "x": {"column": tab["columns"][xi], "index": xi, "unit_raw": tab["units"][xi], "unit_plotted": xu},
            "y": {"column": tab["columns"][yi], "index": yi, "unit_raw": yunit_in, "unit_plotted": yu},
            "rows": {"where": where_rec, "range": s.get("rows"), "selected": int(idx.size),
                     "data_row_index_first": int(idx[0]), "data_row_index_last": int(idx[-1]),
                     "file_line_first": tab["parse"]["first_data_line"] + int(idx[0]),
                     "file_line_last": tab["parse"]["first_data_line"] + int(idx[-1]),
                     "contiguous": bool(idx[-1] - idx[0] + 1 == idx.size)},
            "transforms": recs,
            "landmarks": {"raw_argmax_x": float(x_raw[int(np.nanargmax(y_raw))]),
                          "plotted_argmax_x": float(x[int(np.nanargmax(y))]) if ftype not in ("eis",) else None},
            "_line": line,
        })

    # axes labels
    dx, dy = AXIS_DEFAULTS[ftype]
    if ftype == "cv":
        dx = _label("Potential", xunit0 or "V")
        dy = _label("Current density" if "cm" in (yunit0 or "") else "Current", yunit0 or "mA")
    if ftype == "line" or dx is None:
        dx = _label(xq or "x", xunit0 or "")
        dy = _label(yq or "y", yunit0 or "")
    xlabel = spec.get("xlabel", dx)
    if ftype == "nmr":      # always δ with the nucleus as subscript
        nuc = nmr_nucleus(spec, " ".join(meta_text))
        xlabel = f"$\\delta_\\mathrm{{{nuc}}}$ (ppm)" if nuc else "$\\delta$ (ppm)"
    ax.set_xlabel(chem_format(xlabel))
    ax.set_ylabel(chem_format(spec.get("ylabel", dy)))
    xs = np.concatenate([np.asarray(s_["_line"].get_xdata(), float) for s_ in series_out])
    data_lo, data_hi = float(np.nanmin(xs)), float(np.nanmax(xs))
    if "xlim" in spec:
        ax.set_xlim(*spec["xlim"])
    elif ftype != "eis":
        crops = [r for s_ in series_out for r in s_["transforms"] if r["op"] == "crop"]
        if crops:           # the crop range is the intended window
            lo = min(r["min"] if r["min"] is not None else data_lo for r in crops)
            hi = max(r["max"] if r["max"] is not None else data_hi for r in crops)
            ax.set_xlim(max(lo, data_lo), min(hi, data_hi))
        elif ftype in SPECTRA:
            ax.set_xlim(data_lo, data_hi)
        else:
            pad = 0.02 * (data_hi - data_lo)
            ax.set_xlim(data_lo - pad, data_hi + pad)
    if "ylim" in spec:
        ax.set_ylim(*spec["ylim"])
    if ftype in REVERSED_X and not ax.xaxis_inverted():
        ax.invert_xaxis()
    if ftype == "eis" and "xlim" not in spec and "ylim" not in spec:
        _equal_nyquist(fig, ax, series_out)
    if is_au_axis(ftype, ax) and not spec.get("show_y_ticks"):
        ax.set_yticks([])   # arbitrary units: the numbers carry no meaning
    if ftype == "cv" and spec.get("zero_line", True):
        ax.axhline(0, color="0.6", lw=0.5, zorder=0)

    refs = []
    ref_specs = spec.get("reference") or []
    if isinstance(ref_specs, dict):
        ref_specs = [ref_specs]
    if ref_specs:
        y0, y1 = ax.get_ylim()
        h = (y1 - y0) * 0.06
        base = y0
        xl = ax.get_xlim()
        for i, r in enumerate(ref_specs):
            pos = [float(p) for p in r.get("positions", [])]
            inten = r.get("intensities")
            if inten is not None and len(inten) != len(pos):
                raise ValueError(f"reference[{i}]: intensities must have one value per position")
            floor = float(r.get("min_height", 0.3))
            rel_h = [max(floor, float(v) / max(float(m) for m in inten)) for v in inten] if inten else [1.0] * len(pos)
            base = base - h * 1.6
            color = r.get("color", "0.35")
            ax.vlines(pos, [base] * len(pos), [base + h * f for f in rel_h], color=color, lw=0.7, gid=f"pfdsh:reference{i}")
            if r.get("show_label", True):
                # put the row label in the widest empty stretch of the row, so it never sits on a tick
                lo, hi = sorted(xl)
                pts = [lo] + sorted(p_ for p_ in pos if lo <= p_ <= hi) + [hi]
                gaps = [(pts[j + 1] - pts[j], j) for j in range(len(pts) - 1)]
                _, j = max(gaps)
                ax.text((pts[j] + pts[j + 1]) / 2, base + h / 2, chem_format(r.get("label", "reference")),
                        ha="center", va="center", color=color, fontsize=matplotlib.rcParams["legend.fontsize"])
            refs.append({"label": r.get("label", "reference"), "positions": pos, "relative_heights": inten,
                         "source": r.get("source", "typed in spec"), "drawn_as": f"tick row {i + 1} below the data" + (f"; tick height proportional to intensity, floored at {floor:.0%} of the tallest so weak lines stay visible" if inten else "; equal tick heights")})
        ax.set_ylim(base - h * 0.4, y1)

    annotations = []
    for k, pl in enumerate(spec.get("peak_labels", []) or []):
        sid = pl.get("series", series_out[0]["id"])
        s_match = [s for s in series_out if s["id"] == sid]
        if not s_match:
            raise ValueError(f"peak_labels[{k}]: no series with id {sid!r}")
        line = s_match[0]["_line"]
        xd = np.asarray(line.get_xdata(), float); yd = np.asarray(line.get_ydata(), float)
        span = float(np.nanmax(xd) - np.nanmin(xd))
        x0 = float(pl["x"]); win = float(pl.get("window", 0.01 * span))
        idxs = np.nonzero(np.abs(xd - x0) <= win)[0]
        if idxs.size == 0:
            raise ValueError(f"peak_labels[{k}]: no data within {win} of x={x0}")
        i = int(idxs[np.nanargmax(yd[idxs])])
        is_peak = 0 < i < len(yd) - 1 and yd[i] >= yd[i - 1] and yd[i] >= yd[i + 1] and i not in (idxs[0], idxs[-1])
        y_lo, y_hi = ax.get_ylim()
        pad = 0.025 * (y_hi - y_lo)
        t = ax.text(xd[i], yd[i] + pad + float(pl.get("dy", 0.0)) * (y_hi - y_lo), chem_format(pl["text"]),
                    ha=pl.get("ha", "center"), va="bottom",
                    fontsize=pl.get("fontsize", matplotlib.rcParams["legend.fontsize"]), color=pl.get("color", "black"))
        annotations.append({"series": sid, "text": chem_format(pl["text"]), "x_requested": x0, "window": win,
                            "x_peak": float(xd[i]), "y_peak": float(yd[i]), "is_local_max": bool(is_peak),
                            "offset_from_requested": float(xd[i] - x0)})
        if yd[i] + pad * 6 > y_hi:
            ax.set_ylim(y_lo, yd[i] + pad * 6)
    spec_annotations = annotations

    # labels: direct labels for stacked spectra, legend otherwise
    if nser > 1 or spec.get("legend"):
        if stack and spec.get("direct_labels", True):
            _direct_labels(ax, series_out, ftype)
        else:
            ax.legend(loc=spec.get("legend_loc", "best"))
    return fig, ax, series_out, refs, {"width_mm": w_mm, "height_mm": h_mm, "journal": journal,
                                       "annotations": spec_annotations}


def _equal_nyquist(fig, ax, series_out):
    """Nyquist plots need 1:1 axes. Pick limits so one ohm has the same length on x and y,
    y starting just below 0, without shrinking the axes box."""
    fig.canvas.draw()
    bb = ax.get_window_extent()
    ratio = bb.height / bb.width
    xs = np.concatenate([np.asarray(s["_line"].get_xdata(), float) for s in series_out])
    ys = np.concatenate([np.asarray(s["_line"].get_ydata(), float) for s in series_out])
    x0, x1 = float(np.nanmin(xs)), float(np.nanmax(xs))
    y1 = float(np.nanmax(ys))
    pad = 0.05 * (x1 - x0)
    xspan = (x1 - x0) + 2 * pad
    ylo = min(0.0, float(np.nanmin(ys))) - pad
    if (y1 + pad - ylo) > xspan * ratio:          # tall data: widen x instead
        xspan = (y1 + pad - ylo) / ratio
    ax.set_xlim(x0 - pad, x0 - pad + xspan)
    ax.set_ylim(ylo, ylo + xspan * ratio)


def _direct_labels(ax, series_out, ftype):
    """Sample name above the right end of each stacked trace, height computed from the data."""
    x0, x1 = ax.get_xlim()
    lo, hi = min(x0, x1), max(x0, x1)
    reversed_x = ax.xaxis_inverted()
    tops = []
    for s in series_out:
        line = s["_line"]
        x = np.asarray(line.get_xdata(), float); y = np.asarray(line.get_ydata(), float)
        span = hi - lo
        if reversed_x:   # visual right end = small x
            m = x <= lo + 0.30 * span; xt = lo + 0.02 * span
        else:
            m = x >= hi - 0.30 * span; xt = hi - 0.02 * span
        ytop = float(np.nanmax(y[m])) if m.any() else float(np.nanmax(y))
        tops.append((s, xt, ytop))
    y0, y1 = ax.get_ylim()
    pad = 0.04 * (y1 - y0)
    for s, xt, ytop in tops:
        ax.text(xt, ytop + pad, s["label"], ha="right", va="bottom", color=s["color"],
                fontsize=matplotlib.rcParams["legend.fontsize"])
    need = max(t[2] for t in tops) + pad * 4.5
    if need > y1:
        ax.set_ylim(y0, need)


# ------------------------------------------------------------------ convention checks

def convention_issues(fig, ax, spec, series_out, annotations=()) -> list:
    out = []
    ftype = spec.get("type", "line")
    # chemical formulas written without subscripts (anything chem_format would still change)
    for t in fig.findobj(matplotlib.text.Text):
        txt = t.get_text()
        if t.get_visible() and txt.strip() and chem_format(txt) != txt:
            out.append(pf.Issue("text/unformatted-formula", f"'{txt}' contains a chemical formula or isotope without sub/superscripts",
                                subject=txt, evidence={"suggested": chem_format(txt)},
                                fixes=[f"write it as {chem_format(txt)!r} (mathtext)", "or keep it in plain text form the plugin formats (CDCl3, 13C)"]))
    if ftype == "nmr" and "delta" not in ax.get_xlabel() and "δ" not in ax.get_xlabel():
        out.append(pf.Issue("axis/nmr-label", f"NMR x axis label '{ax.get_xlabel()}' should be δ with the nucleus, e.g. δ_C (ppm)",
                            subject=ax.get_xlabel(), fixes=["remove xlabel from the spec (set automatically) or give 'nucleus'"]))
    # arbitrary-unit intensity axes: no tick numbers (and so no visible negative range)
    if is_au_axis(ftype, ax):
        lo, hi = sorted(ax.get_ylim())
        visible = [v for v in ax.get_yticks() if lo <= v <= hi]
        if visible and not spec.get("y_ticks_reason"):
            out.append(pf.Issue("axis/au-ticks", "intensity in arbitrary units but the y axis shows tick numbers"
                                + (" including negative values" if min(visible) < 0 else ""),
                                subject=ax.get_ylabel(), evidence={"ticks": [round(float(v), 3) for v in visible]},
                                fixes=["drop show_y_ticks / ylim from the spec (ticks are hidden by default for a.u.)",
                                       "if the numbers really carry meaning, give 'y_ticks_reason' and use a real unit"]))
    # x range wider than the data
    if ftype != "eis" and series_out and "_line" in series_out[0]:
        xs = np.concatenate([np.asarray(s_["_line"].get_xdata(), float) for s_ in series_out])
        dlo, dhi = float(np.nanmin(xs)), float(np.nanmax(xs))
        span = dhi - dlo
        xlo, xhi = sorted(ax.get_xlim())
        over = max(dlo - xlo, 0.0) + max(xhi - dhi, 0.0)
        if span > 0 and (dlo - xlo > 0.03 * span or xhi - dhi > 0.03 * span) and not spec.get("xlim_reason"):
            out.append(pf.Issue("axis/xlim-beyond-data", f"x axis {xlo:g}–{xhi:g} extends past the plotted data {dlo:g}–{dhi:g} "
                                f"by {over / span:.0%} of the data range",
                                subject="xlim", evidence={"xlim": [xlo, xhi], "data": [dlo, dhi]},
                                fixes=["remove xlim (defaults to the crop range / data range)", "set xlim inside the data range",
                                       "if empty space is intended (e.g. room for a label), say why in 'xlim_reason'"]))
    for a in annotations:
        if not a["is_local_max"]:
            out.append(pf.Issue("annotation/not-a-peak",
                                f"label '{a['text']}' requested at x={a['x_requested']} but the data have no local maximum within ±{a['window']:g}; "
                                f"the nearest high point is at the window edge (x={a['x_peak']:g})",
                                subject=a["text"], evidence={"x_requested": a["x_requested"], "x_found": a["x_peak"]},
                                fixes=["check the peak position against the data (figure_inspect, or open the raw file)",
                                       "widen 'window' only if the peak really is there", "remove the label if the peak is absent"]))
        elif abs(a["offset_from_requested"]) > a["window"] / 2:
            out.append(pf.Issue("annotation/offset", f"label '{a['text']}': data maximum at x={a['x_peak']:g}, "
                                f"{a['offset_from_requested']:+.3g} from the requested x={a['x_requested']:g}",
                                subject=a["text"], severity="warning", evidence={"offset": a["offset_from_requested"]},
                                fixes=["make the label text match the measured position, or check the assignment"]))
    ftype = spec.get("type", "line")
    unit_rx = re.compile(r"\(.+\)|\[.+\]|/\s*\S+")
    for which, label in (("x", ax.get_xlabel()), ("y", ax.get_ylabel())):
        if not label.strip():
            out.append(pf.Issue("convention/axis-label-missing", f"{which} axis has no label",
                                subject=which, fixes=["set xlabel/ylabel in the spec"]))
        elif not unit_rx.search(label):
            out.append(pf.Issue("convention/axis-unit-missing", f"{which} axis label '{label}' has no unit in parentheses",
                                subject=label, severity="warning",
                                fixes=["write 'Quantity (unit)', e.g. 'Potential (V vs. RHE)'", "dimensionless: add '(a.u.)' or '(%)'"]))
    if ftype in REVERSED_X and not ax.xaxis_inverted():
        out.append(pf.Issue("convention/x-not-reversed", f"{ftype} x axis should run high -> low",
                            subject="x", fixes=["remove the explicit xlim order that undoes the inversion"]))
    if len(series_out) > 6:
        out.append(pf.Issue("convention/too-many-series", f"{len(series_out)} series in one panel",
                            severity="warning", evidence={"series": len(series_out)},
                            fixes=["split into panels", "move secondary samples to SI"]))
    if len(series_out) > 1:
        labs = [s["label"] for s in series_out]
        if len(set(labs)) != len(labs):
            out.append(pf.Issue("convention/duplicate-labels", "two series share a label", subject=labs,
                                fixes=["give each series a distinct label"]))
        yu = {s["y"]["unit_plotted"] for s in series_out}
        if len(yu) > 1:
            out.append(pf.Issue("convention/mixed-units", f"series plotted with different y units {sorted(yu)}",
                                subject=sorted(yu), fixes=["add a convert/scale transform so all series share one unit"]))
    jw = pf.JOURNALS[spec.get("journal", "wiley")]
    w_mm = fig.get_size_inches()[0] * pf.MM_PER_IN
    if not any(abs(w_mm - v) < 0.5 for k, v in jw.items() if k not in ("font", "max_height")):
        out.append(pf.Issue("convention/width-not-column", f"figure width {w_mm:.1f} mm is not a {spec.get('journal', 'wiley')} column width",
                            severity="warning", evidence={"width_mm": round(w_mm, 1)},
                            fixes=["use width 'single' or 'double'"]))
    for s in series_out:
        if s["rows"]["selected"] > 50000:
            out.append(pf.Issue("convention/too-many-points", f"series {s['id']} has {s['rows']['selected']} points",
                                severity="warning", subject=s["id"],
                                fixes=["add {'op':'downsample','every':N} (recorded in provenance)"]))
        if any(r["op"] == "smooth" for r in s["transforms"]):
            out.append(pf.Issue("convention/smoothed", f"series {s['id']} is smoothed; state it in the caption",
                                severity="warning", subject=s["id"], fixes=["mention method and window in the caption"]))
    return out


# ------------------------------------------------------------------ render / check / trace

def _issues_summary(issues):
    issues = pf.sort_issues(issues)
    errors = sum(1 for i in issues if i.severity == "error")
    return {"passed": errors == 0, "errors": errors, "warnings": len(issues) - errors,
            "repair_rules": pf.REPAIR_RULES, "issues": [i.to_dict() for i in issues]}


def _vendor_lib(out_dir):
    lib = os.path.join(out_dir, "_lib")
    os.makedirs(lib, exist_ok=True)
    for f in ("paperfig.py", "figcore.py"):
        src = os.path.join(HERE, f); dst = os.path.join(lib, f)
        if not os.path.exists(dst) or sha256_file(src) != sha256_file(dst):
            shutil.copyfile(src, dst)
    return lib


SCRIPT_TMPL = '''"""Reproducible figure script generated by {plugin} {version}.

Re-run:  python {name}.py        (needs numpy + matplotlib; library copies in ./_lib)
It re-reads the raw files named in the spec, applies the same transformations,
re-runs the layout check and rewrites {name}.pdf/.png/.provenance.json.
Edit SPEC (or {name}.spec.json and call figtool.py render) to change the figure.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "_lib"))
import figcore

WORKSPACE = os.path.normpath(os.path.join(HERE, {ws_rel!r}))
SPEC = json.loads(r"""{spec_json}""")

if __name__ == "__main__":
    result = figcore.render(SPEC, WORKSPACE, out_dir=HERE)
    print(json.dumps({{k: result[k] for k in ("status", "outputs", "check")}}, indent=2, ensure_ascii=False))
'''


def _versions():
    import PIL
    return {"python": sys.version.split()[0], "numpy": np.__version__,
            "matplotlib": matplotlib.__version__, "pillow": PIL.__version__}


def render(spec: dict, workspace: str, out_dir: str | None = None, write_script: bool = True) -> dict:
    workspace = os.path.abspath(workspace)
    out_dir = os.path.abspath(out_dir or os.path.join(workspace, "figures"))
    os.makedirs(out_dir, exist_ok=True)
    name = spec["name"] if isinstance(spec, dict) and "name" in spec else None
    errs = validate_spec(spec)
    if errs:
        return {"status": "invalid-spec", "errors": errs}
    stem = os.path.join(out_dir, name)
    spec_path = stem + ".spec.json"
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, indent=2, ensure_ascii=False)
    fig, ax, series_out, refs, size = build_figure(spec, workspace)
    try:
        conv = convention_issues(fig, ax, spec, series_out, size.get("annotations", ()))
        buf = io.StringIO()
        blocked = None
        with contextlib.redirect_stdout(buf):
            layout = pf.check_layout(fig)
        all_issues = list(layout) + conv
        summary = _issues_summary(all_issues)
        with open(stem + ".check.json", "w", encoding="utf-8") as fh:
            json.dump({"figure": name, "checked_at": now_iso(), **summary}, fh, indent=2, ensure_ascii=False)
        outputs = {}
        if summary["errors"]:
            blocked = f"{summary['errors']} error-level diagnostics; export blocked (see {name}.check.json)"
            for ext in ("pdf", "png"):
                p = f"{stem}.{ext}"
                if os.path.exists(p):
                    os.replace(p, p + ".stale")   # never leave a figure next to a failing check
        else:
            formats = tuple(spec.get("formats", ("pdf", "png")))
            with contextlib.redirect_stdout(buf):
                paths = pf.export(fig, stem, formats=formats, dpi=int(spec.get("dpi", 600)),
                                  strict=True, crops=False, report=False)
            for p in paths:
                outputs[p.rsplit(".", 1)[1]] = {"path": rel(p, workspace), "sha256": sha256_file(p)}
            for ext in ("pdf", "png"):
                if os.path.exists(f"{stem}.{ext}.stale"):
                    os.remove(f"{stem}.{ext}.stale")
        # plotted arrays, read back from the matplotlib artists that were drawn
        plotted = {"figure": name, "series": {}}
        for s in series_out:
            line = s.pop("_line")
            xd = np.asarray(line.get_xdata(), float); yd = np.asarray(line.get_ydata(), float)
            plotted["series"][s["id"]] = {"x": xd.tolist(), "y": yd.tolist()}
            s["plotted"] = {"n": int(xd.size), "x_range": _rng(xd), "y_range": _rng(yd),
                            "arrays_sha256": sha256_arrays(xd, yd)}
        plotted_path = stem + ".plotted.json"
        with open(plotted_path, "w", encoding="utf-8") as fh:
            json.dump(plotted, fh)
        outputs["plotted"] = {"path": rel(plotted_path, workspace), "sha256": sha256_file(plotted_path)}
        outputs["spec"] = {"path": rel(spec_path, workspace), "sha256": sha256_file(spec_path)}
        if write_script:
            _vendor_lib(out_dir)
            ws_rel = os.path.relpath(workspace, out_dir)
            script = SCRIPT_TMPL.format(plugin=PLUGIN, version=VERSION, name=name, ws_rel=ws_rel,
                                        spec_json=json.dumps(spec, indent=2, ensure_ascii=False))
            with open(stem + ".py", "w", encoding="utf-8") as fh:
                fh.write(script)
            outputs["script"] = {"path": rel(stem + ".py", workspace), "sha256": sha256_file(stem + ".py")}
        prov = {
            "schema": PROV_SCHEMA, "figure": name, "type": spec.get("type", "line"),
            "created": now_iso(), "status": "blocked" if blocked else "exported",
            "generator": {"plugin": PLUGIN, "version": VERSION, "paperfig_source": PAPERFIG_SOURCE, **_versions()},
            "workspace_hint": "paths are relative to the DSH session working directory",
            "size_mm": [round(size["width_mm"], 2), round(size["height_mm"], 2)], "journal": size["journal"],
            "axes": {"xlabel": ax.get_xlabel(), "ylabel": ax.get_ylabel(),
                     "xlim": [float(v) for v in ax.get_xlim()], "ylim": [float(v) for v in ax.get_ylim()],
                     "x_reversed": bool(ax.xaxis_inverted())},
            "outputs": outputs, "series": [{k: v for k, v in s.items() if k != "_line"} for s in series_out],
            "reference_marks": refs, "peak_labels": size.get("annotations", []),
            "check": {k: summary[k] for k in ("passed", "errors", "warnings")},
        }
        for s in prov["series"]:
            s["source"].pop("abs_path", None)
        with open(stem + ".provenance.json", "w", encoding="utf-8") as fh:
            json.dump(prov, fh, indent=2, ensure_ascii=False)
        tp = stem + ".trace.json"
        if os.path.exists(tp):
            os.remove(tp)      # an old trace result does not describe the new figure
        return {"status": prov["status"], "figure": name, "blocked_reason": blocked,
                "outputs": {k: v["path"] for k, v in outputs.items()},
                "provenance": rel(stem + ".provenance.json", workspace),
                "check": {k: summary[k] for k in ("passed", "errors", "warnings")},
                "issues": [f"[{i['severity']} {i['code']}] {i['message']}" for i in summary["issues"]][:12],
                "log": buf.getvalue()[-2000:]}
    finally:
        plt.close(fig)


def check(spec: dict, workspace: str) -> dict:
    fig, ax, series_out, refs, size = build_figure(spec, workspace)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            layout = pf.check_layout(fig)
        summary = _issues_summary(list(layout) + convention_issues(fig, ax, spec, series_out, size.get("annotations", ())))
        try:
            inv = pf.text_inventory(fig)
        except Exception:      # noqa: BLE001
            inv = []
        summary["text_inventory"] = inv
        return {"figure": spec.get("name"), "checked_at": now_iso(), **summary}
    finally:
        plt.close(fig)


def _close(a, b, rtol=1e-9, atol=1e-12):
    a = np.asarray(a, float); b = np.asarray(b, float)
    if a.shape != b.shape:
        return False, None
    both_nan = np.isnan(a) & np.isnan(b)
    diff = np.where(both_nan, 0.0, np.abs(a - b))
    ok = bool(np.all(both_nan | (diff <= atol + rtol * np.abs(b))))
    return ok, float(np.nanmax(diff)) if diff.size else 0.0


def trace(name: str, workspace: str, out_dir: str | None = None, reproduce: bool = True) -> dict:
    """Verify a figure against its raw data. Writes <name>.trace.json and returns it."""
    workspace = os.path.abspath(workspace)
    out_dir = os.path.abspath(out_dir or os.path.join(workspace, "figures"))
    stem = os.path.join(out_dir, name)
    checks = []

    def add(check_name, ok, **kw):
        checks.append({"check": check_name, "ok": bool(ok), **kw})

    try:
        prov = json.load(open(stem + ".provenance.json", encoding="utf-8"))
    except FileNotFoundError:
        return {"figure": name, "status": "error", "error": f"no provenance record {rel(stem + '.provenance.json', workspace)}"}
    if prov.get("schema") != PROV_SCHEMA:
        add("provenance_schema", False, found=prov.get("schema"))
    # output files unchanged since provenance was written
    for key, o in prov["outputs"].items():
        p = _resolve_path(o["path"], workspace)
        if not os.path.exists(p):
            add(f"output_present:{key}", False, path=o["path"])
            continue
        h = sha256_file(p)
        add(f"output_sha256:{key}", h == o["sha256"], path=o["path"],
            detail=None if h == o["sha256"] else "file changed after the provenance record was written")
    plotted_path = _resolve_path(prov["outputs"]["plotted"]["path"], workspace)
    plotted = json.load(open(plotted_path, encoding="utf-8")) if os.path.exists(plotted_path) else {"series": {}}
    stale = False
    replayed = {}
    for s in prov["series"]:
        sid = s["id"]
        src = _resolve_path(s["source"]["path"], workspace)
        if not os.path.exists(src):
            add("raw_present", False, series=sid, path=s["source"]["path"]); continue
        h = sha256_file(src)
        same = h == s["source"]["sha256"]
        stale |= not same
        add("raw_sha256", same, series=sid, path=s["source"]["path"],
            detail=None if same else "raw file differs from the one the figure was made from")
        try:
            arr = strict_reload(src, s["source"]["parse"])
        except Exception as exc:  # noqa: BLE001
            add("raw_reparse", False, series=sid, detail=str(exc)); continue
        add("raw_reparse", arr.shape[0] == s["source"]["parse"]["n_rows"], series=sid,
            rows=int(arr.shape[0]), expected=s["source"]["parse"]["n_rows"])
        # header names still where the record says
        if s["source"]["parse"].get("header_line"):
            text = open(src, "rb").read().decode(s["source"]["parse"]["encoding"]).splitlines()
            hl = text[s["source"]["parse"]["header_line"] - 1]
            add("column_names", s["x"]["column"] in hl and s["y"]["column"] in hl, series=sid,
                header_line=s["source"]["parse"]["header_line"])
        n = arr.shape[0]
        mask = np.ones(n, bool)
        w = s["rows"].get("where")
        if w:
            ci = s["source"]["parse"]["columns"].index(w["column"])
            if "equals" in w:
                mask &= np.isclose(arr[:, ci], float(w["equals"]))
            if "min" in w:
                mask &= arr[:, ci] >= float(w["min"])
            if "max" in w:
                mask &= arr[:, ci] <= float(w["max"])
        if s["rows"].get("range"):
            a, b = s["rows"]["range"]; rm = np.zeros(n, bool); rm[int(a):int(b)] = True; mask &= rm
        idx = np.nonzero(mask)[0]
        add("row_selection", idx.size == s["rows"]["selected"], series=sid,
            selected=int(idx.size), expected=s["rows"]["selected"],
            file_lines=[s["rows"]["file_line_first"], s["rows"]["file_line_last"]])
        x, y, notes = replay_transforms(arr[idx, s["x"]["index"]], arr[idx, s["y"]["index"]], s["transforms"])
        replayed[sid] = (x, y)
        if notes:
            add("transform_replay", False, series=sid, detail="; ".join(notes))
        p = plotted["series"].get(sid)
        if p is None:
            add("plotted_present", False, series=sid); continue
        okx, dx = _close(x, p["x"]); oky, dy = _close(y, p["y"])
        add("arrays_match", okx and oky, series=sid, n_raw_selected=int(idx.size), n_plotted=len(p["x"]),
            max_abs_dx=dx, max_abs_dy=dy,
            detail=None if (okx and oky) else (f"recomputed from raw differs from the figure: max|dx|={dx}, max|dy|={dy}"
                                                if dx is not None and dy is not None else
                                                f"length differs: raw->transforms gives {len(x)} points, figure has {len(p['x'])}"),
            transforms=[r["op"] for r in s["transforms"]])
        hok = sha256_arrays(p["x"], p["y"]) == s["plotted"]["arrays_sha256"]
        add("plotted_hash", hok, series=sid, detail=None if hok else "plotted arrays edited after rendering")
        lm = s.get("landmarks", {})
        if lm.get("plotted_argmax_x") is not None:
            raw_x = float(arr[idx, s["x"]["index"]][int(np.nanargmax(arr[idx, s["y"]["index"]]))])
            add("peak_position", math.isclose(raw_x, lm["raw_argmax_x"], rel_tol=1e-9, abs_tol=1e-12), series=sid,
                raw_argmax_x=raw_x, plotted_argmax_x=lm["plotted_argmax_x"],
                note="x of the strongest raw point; compare with the plotted maximum (x transforms shift it on purpose)")
    for a in prov.get("peak_labels", []):
        if a["series"] not in replayed:
            continue
        x, y = replayed[a["series"]]
        idxs = np.nonzero(np.abs(x - a["x_requested"]) <= a["window"])[0]
        ok = idxs.size > 0 and math.isclose(float(x[int(idxs[np.nanargmax(y[idxs])])]), a["x_peak"], rel_tol=0, abs_tol=1e-9)
        add("peak_label_position", ok and a["is_local_max"], series=a["series"], label=a["text"], x_peak=a["x_peak"],
            detail=None if ok and a["is_local_max"] else "label does not sit on a local maximum of the raw data")
    if reproduce and prov.get("status") == "exported":
        spec_p = _resolve_path(prov["outputs"]["spec"]["path"], workspace)
        try:
            spec = json.load(open(spec_p, encoding="utf-8"))
            with tempfile.TemporaryDirectory() as td:
                res = render(spec, workspace, out_dir=td, write_script=False)
                png = os.path.join(td, name + ".png")
                ok = os.path.exists(png) and "png" in prov["outputs"] and sha256_file(png) == prov["outputs"]["png"]["sha256"]
                add("rerender_identical_png", ok, status=res.get("status"),
                    detail=None if ok else "a clean re-render from spec + raw data does not give the same PNG")
        except Exception as exc:  # noqa: BLE001
            add("rerender_identical_png", False, detail=f"re-render failed: {exc}")
    failed = [c for c in checks if not c["ok"]]
    status = "pass" if not failed else ("stale" if stale and all(c["check"] in ("raw_sha256", "arrays_match", "transform_replay", "rerender_identical_png", "raw_reparse", "row_selection", "peak_position", "peak_label_position") for c in failed) else "fail")
    out = {"figure": name, "checked_at": now_iso(), "status": status,
           "provenance_created": prov.get("created"),
           "summary": f"{len(checks) - len(failed)}/{len(checks)} checks passed",
           "failed": [f"{c['check']}{' [' + c['series'] + ']' if 'series' in c else ''}: {c.get('detail') or ''}".strip() for c in failed],
           "checks": checks}
    with open(stem + ".trace.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
    return out


def list_figures(workspace: str, out_dir: str | None = None) -> list:
    out_dir = os.path.abspath(out_dir or os.path.join(workspace, "figures"))
    if not os.path.isdir(out_dir):
        return []
    rows = []
    for f in sorted(os.listdir(out_dir)):
        if not f.endswith(".provenance.json"):
            continue
        name = f[: -len(".provenance.json")]
        try:
            prov = json.load(open(os.path.join(out_dir, f), encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        tr = os.path.join(out_dir, name + ".trace.json")
        trace_status = json.load(open(tr, encoding="utf-8")).get("status") if os.path.exists(tr) else "not-run"
        rows.append({"figure": name, "type": prov.get("type"), "status": prov.get("status"),
                     "created": prov.get("created"), "check": prov.get("check"), "trace": trace_status,
                     "sources": sorted({s["source"]["path"] for s in prov.get("series", [])})})
    return rows
