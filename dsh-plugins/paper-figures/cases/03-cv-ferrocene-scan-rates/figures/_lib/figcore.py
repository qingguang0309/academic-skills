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
import xlsxio  # noqa: E402
import xpsfit  # noqa: E402

PLUGIN = "dsh-plugin-paper-figures"
VERSION = "0.2.0"
PAPERFIG_SOURCE = {
    "repo": "academic-skills/skills/paper-figures",
    "commit": "f1acef54c70f1d701a120fcd0e32adcbbd1dd536",
    "file": "scripts/paperfig.py",
    "sha256": "d8b350d9b646a3ff3021d99a00fba80da66cf8bf510fd40d697a53f82d15cbb5",
}
PROV_SCHEMA = "paper-figures-provenance/1"
DATA_EXT = {".csv", ".txt", ".xy", ".dat", ".tsv", ".asc", ".prn", ".mpt", ".chi", ".uxd", ".ras"} | xlsxio.XLSX_EXT


class SpecError(ValueError):
    """A spec problem the model can fix: names the spec field and the change to make."""

    def __init__(self, msg, field=None, fix=None):
        super().__init__(msg)
        self.field = field
        self.fix = fix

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


def load_table(path: str, parse: dict | None = None, sheet=None) -> dict:
    """Read a numeric table from an instrument text export.

    Returns {columns, units, data (n x m float array), parse, meta}. ``parse``
    records everything needed to re-read the same numbers: encoding, delimiter,
    1-based header line, first/last data line, column names.
    """
    if os.path.splitext(path)[1].lower() in xlsxio.XLSX_EXT:
        return _load_xlsx(path, parse, sheet)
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


def _load_xlsx(path, parse=None, sheet=None):
    """Workbook sheet -> the same table dict as load_table, parse record says sheet + cell range."""
    if parse and parse.get("sheet") is not None:
        sheet = parse["sheet"]
    tabs, reader, sheets = xlsxio.sheet_tables(path, sheet)
    chosen = next(((n, i, t) for n, i, t in tabs if t), None)
    if chosen is None:
        raise SpecError(f"{os.path.basename(path)}: no numeric table (>= 3 rows) in sheet(s) {[n for n, _, _ in tabs]}",
                        "series[].sheet", f"pick a sheet that holds the data; sheets are {sheets}")
    name, idx, t = chosen
    pairs = [split_unit(c) for c in t["columns"]]
    rec = {"format": "xlsx", "reader": reader, "sheet": name, "sheet_index": idx, "sheets": sheets,
           "header_row": t["header_row"], "units_row": t["units_row"],
           "first_data_row": t["first_data_row"], "last_data_row": t["last_data_row"],
           "blank_rows_skipped": t["blank_rows_skipped"], "column_letters": t["column_letters"],
           "cell_range": t["cell_range"], "merged_cells": t["merged_cells"],
           "n_rows": len(t["data"]), "n_columns": len(t["columns"]), "columns": t["columns"],
           # line-style keys so code written for text files keeps working (rows, not lines)
           "first_data_line": t["first_data_row"], "last_data_line": t["last_data_row"],
           "delimiter_name": None, "encoding": None}
    return {"columns": t["columns"], "names": [p[0] for p in pairs], "units": [p[1] for p in pairs],
            "data": np.array(t["data"], dtype=float), "parse": rec, "meta": t["meta"]}


def data_row_number(parse: dict, idx: int) -> int:
    """File line (text) or sheet row (xlsx) of the idx-th data row."""
    if parse.get("format") != "xlsx":
        return parse["first_data_line"] + int(idx)
    r = parse["first_data_row"] + int(idx)
    for b in sorted(parse.get("blank_rows_skipped", [])):
        if b <= r:
            r += 1
    return r


def strict_reload(path: str, parse: dict) -> np.ndarray:
    """Independent re-read for trace-back: only the recorded settings, numpy.loadtxt
    (xlsx: the other workbook reader, recorded sheet and cell range only)."""
    if parse.get("format") == "xlsx":
        rows, _reader, _hdr = xlsxio.strict_read(path, parse)
        return np.array(rows, dtype=float).reshape(-1, parse["n_columns"])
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


SPECTRA_TYPES = {"xrd", "xps", "raman", "ftir", "nmr"}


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
        ys = [c for c in tab["columns"][1:] if not is_error_column(c)][:1]
        return {"type": "line", "confidence": "low", "reasons": ["no instrument-specific signature found"],
                "candidates": [], "suggested_columns": {"x": tab["columns"][0], "y": ys or tab["columns"][1:2]}}
    t, s = ranked[0]
    if t in SPECTRA_TYPES and data.shape[0] < 40:
        # a handful of rows is a derived table (e.g. phase content vs temperature), not a spectrum
        ys = [c for c in tab["columns"][1:] if not is_error_column(c)][:1]
        return {"type": "line", "confidence": "medium",
                "reasons": [f"only {data.shape[0]} rows: a derived x-y table, not a {t} spectrum ({'; '.join(reasons[t])})"],
                "candidates": [{"type": k, "score": v} for k, v in ranked],
                "suggested_columns": {"x": tab["columns"][0], "y": ys or tab["columns"][1:2]}}
    conf = "high" if s >= 5 else "medium" if s >= 3 else "low"
    sug = {}
    m = mapping.get(t)
    if isinstance(m, tuple):
        sug = {"x": tab["columns"][m[0]], "y": [tab["columns"][m[1]]]}
    else:
        xi = m if isinstance(m, int) else 0
        sug = {"x": tab["columns"][xi], "y": [c for k, c in enumerate(tab["columns"]) if k != xi and not is_error_column(c)][:1]}
    cyc = _col(cols, r"cycle", r"scan\b", r"segment")
    if t == "cv" and cyc is not None:
        vals = np.unique(data[:, cyc])
        sug["select"] = {"column": tab["columns"][cyc], "values": [float(v) for v in vals[:20]]}
    return {"type": t, "confidence": conf, "reasons": reasons[t],
            "candidates": [{"type": k, "score": v} for k, v in ranked], "suggested_columns": sug}


def inspect_path(path: str, workspace: str) -> list:
    """One entry per table: a text file gives one, a workbook one per sheet that holds data."""
    if os.path.splitext(path)[1].lower() in xlsxio.XLSX_EXT:
        tabs, reader, sheets = xlsxio.sheet_tables(path)
        out = []
        for name, idx, t in tabs:
            if not t:
                out.append({"file": rel(path, workspace), "sheet": name, "error": "no numeric table in this sheet"})
                continue
            out.append(inspect_file(path, workspace, sheet=name))
        return out
    return [inspect_file(path, workspace)]


def inspect_file(path: str, workspace: str, sheet=None) -> dict:
    tab = load_table(path, sheet=sheet)
    det = detect_type(tab)
    cols = []
    for k, name in enumerate(tab["columns"]):
        c = tab["data"][:, k]
        cols.append({"index": k, "name": name, "quantity": tab["names"][k], "unit": tab["units"][k],
                     "role": "error (use as yerr)" if is_error_column(name) else None,
                     "min": _rng(c)[0], "max": _rng(c)[1], "nan": int(np.sum(~np.isfinite(c))),
                     "monotonic": "increasing" if np.all(np.diff(c) > 0) else
                                  "decreasing" if np.all(np.diff(c) < 0) else "no"})
    out = {"file": rel(path, workspace), "sha256": sha256_file(path), "bytes": os.path.getsize(path),
           "parse": tab["parse"], "metadata": tab["meta"], "columns": cols,
           "preview_rows": tab["data"][:3].tolist(), "detected": det}
    if tab["parse"].get("format") == "xlsx":
        out["sheet"] = tab["parse"]["sheet"]
    return out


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


# ------------------------------------------------------------------ notation: ions, spin-orbit, P/P0, 2θ, units

_UNIT_BASE = (r"(?:[yzafpnµμumcdkMGT]?(?:mol|Torr|bar|Ohm|ohm|Ω|eV|Hz|Wh|Ah|Pa|min|m|g|s|A|V|W|J|L|S|F|C|K|M|h)"
              r"|°C|°)")
_LENGTH = re.compile(r"^(?:[nµμumckd]?m)$")
_UNIT_TOK = re.compile(rf"^({_UNIT_BASE})(-?\d|−\d|²|³)?$")
_SUP = {"²": "2", "³": "3"}


def _unit_part(part, negate):
    m = _UNIT_TOK.match(part)
    if not m:
        return None
    base, exp = m.group(1), m.group(2)
    if exp is None:
        return f"{base}$^{{-1}}$" if negate else base
    e = _SUP.get(exp, exp.replace("−", "-"))
    if e.startswith("-"):
        if negate:
            return None                 # g/cm-3: ambiguous, leave it
        return f"{base}$^{{{e}}}$"
    if not negate and not _LENGTH.match(base) and exp not in _SUP:
        return None                     # 'S2', 'C1' are sample names, not units; only m2/cm3 ... get exponents
    if negate:
        return f"{base}$^{{-{e}}}$"
    return f"{base}$^{{{e}}}$" if exp not in _SUP else base + exp


def _unit_token(tok):
    """'cm3/g' -> 'cm$^3$ g$^{-1}$', 'mA/cm2' -> 'mA cm$^{-2}$', 'cm-1' -> 'cm$^{-1}$'; None if tok is not a unit."""
    if "/" in tok:
        parts = tok.split("/")
        if len(parts) < 2 or not all(parts):
            return None
        first = _unit_part(parts[0], False)
        rest = [_unit_part(p, True) for p in parts[1:]]
        if first is None or any(r is None for r in rest):
            return None
        return " ".join([first] + rest)
    m = _UNIT_TOK.match(tok)
    if m and m.group(2) is not None and m.group(2) not in _SUP:
        return _unit_part(tok, False)
    return None


def _units_in_parens(seg):
    def fix_group(m):
        inner = m.group(1)
        toks = inner.split(" ")
        out = [(_unit_token(t) or t) for t in toks]
        return "(" + " ".join(out) + ")"
    seg = re.sub(r"\(([^()$]*)\)", fix_group, seg)
    # '25 mV/s', '0.1 mA/cm2' outside parentheses: a unit right after a number
    seg = re.sub(r"(?<=\d )([^\s$()]+/[^\s$()]+)", lambda m: _unit_token(m.group(1)) or m.group(1), seg)
    return seg


ION_SYMBOLS = ELEMENTS | {"Fc", "Cp"}
_ION_POS = re.compile(r"(?<![\w$\\^])([A-Z][A-Za-z0-9]*?)\+(?=$|[\s,;:/)\]])")
_ION_NEG = re.compile(r"(?<![\w$\\^])(OH|O|F|Cl|Br|I|S|N|PF6|BF4|ClO4|NO3|SO4|CO3|HCO3|H2PO4|PO4)(\d?)[-−](?=$|[\s,;:/)\]])")
_SPIN_ORBIT = re.compile(r"(?<![\w$])(\d)([spdf])(1/2|3/2|5/2|7/2)(?![\w/])")
_PP0 = re.compile(r"(?<![\w$])([Pp])\s*/\s*([Pp])(?:0|°|o)(?![\w])")
_THETA = re.compile(r"(?<![\w$])2\s?[Tt]heta(?![A-Za-z])")
_DEGREE = re.compile(r"\(\s*(?:deg|deg\.|degree|degrees)\s*\)")


def _ion_pos(m):
    tok = m.group(1)
    parts = _PARTS.findall(tok)
    if "".join(parts) != tok or parts[0].isdigit():
        return m.group(0)
    symbols = [q for q in parts if q[0].isalpha()]
    if not symbols or any(q not in ION_SYMBOLS and q not in ORGANIC_ABBR for q in symbols):
        return m.group(0)
    if len(symbols) == 1:               # Ti4+, Fe3+, Li+, Fc+: digits are the charge
        charge = "".join(q for q in parts[1:] if q.isdigit())
        return f"{symbols[0]}$^{{{charge}+}}$"
    body = _formula_sub(tok) or tok     # NH4+, Cp2Fe+: digits are counts
    return f"{body}$^{{+}}$"


def _ion_neg(m):
    base, n = m.group(1), m.group(2)
    body = _formula_sub(base) or base
    return f"{body}$^{{{n}-}}$"


def _notation(seg):
    seg = _DEGREE.sub("(°)", seg)
    seg = _THETA.sub(r"2$\\theta$", seg)
    seg = _PP0.sub(lambda m: f"${m.group(1)}/{m.group(2)}_0$" if m.group(1) == m.group(2) else m.group(0), seg)
    seg = _SPIN_ORBIT.sub(lambda m: f"{m.group(1)}{m.group(2)}$_{{{m.group(3)}}}$", seg)
    seg = _ION_POS.sub(_ion_pos, seg)
    seg = _ION_NEG.sub(_ion_neg, seg)
    return _units_in_parens(seg)


def chem_format(text):
    """Subscripts for chemical formulas, superscripts for NMR isotope labels, δ with the nucleus as subscript,
    ion charges (Ti4+, Fc/Fc+, O2-), spin-orbit labels (2p3/2), P/P0, 2theta, (deg) -> (°) and unit exponents
    inside parentheses or after a number (cm3/g -> cm³ g⁻¹, mV/s -> mV s⁻¹). Text inside $...$ is left alone, so formatting is idempotent; plain numbers (77.16, 2θ, Ser177) are untouched."""
    if not isinstance(text, str) or not text:
        return text
    pieces = _MATH_SPLIT.split(text)
    for k in range(0, len(pieces), 2):
        pieces[k] = _notation(pieces[k])
    pieces = _MATH_SPLIT.split("".join(pieces))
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
            raise SpecError(f"{what}: column index {key} out of range (0..{len(tab['columns']) - 1})", what,
                            f"use a column name from figure_inspect: {tab['columns']}")
        return key
    for i, (c, n) in enumerate(zip(tab["columns"], tab["names"])):
        if key in (c, n):
            return i
    low = str(key).lower()
    for i, c in enumerate(tab["columns"]):
        if c.lower() == low or tab["names"][i].lower() == low:
            return i
    raise SpecError(f"{what}: no column named {key!r}; available: {tab['columns']}", what,
                    f"set {what} to one of {tab['columns']} (exactly as figure_inspect prints them)")


def _resolve_path(p, workspace):
    return p if os.path.isabs(p) else os.path.join(workspace, p)


PANEL_KEYS = {"type", "series", "xlabel", "ylabel", "xlim", "ylim", "xlim_reason", "reference", "peak_labels",
              "legend", "legend_loc", "stack", "stack_gap", "direct_labels", "nucleus", "show_y_ticks",
              "y_ticks_reason", "zero_line", "fit", "id", "title"}


def validate_spec(spec: dict) -> list[str]:
    errs = []
    if not isinstance(spec, dict):
        return ["the spec must be a JSON object"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", str(spec.get("name", ""))):
        errs.append("name is required: letters, digits, _ . - only (it becomes the file stem)")
    if spec.get("journal", "wiley") not in pf.JOURNALS:
        errs.append(f"journal must be one of {sorted(pf.JOURNALS)}")
    panels = spec.get("panels")
    if panels is not None:
        if not isinstance(panels, list) or not panels:
            errs.append("panels must be a non-empty list of panel specs")
            return errs
        ids = [p.get("id") for p in panels]
        if any(not i for i in ids) or len(set(ids)) != len(ids):
            errs.append("every panel needs a unique \"id\" (a, b, c ...)")
        lay = spec.get("layout")
        if lay is not None:
            flat = [c for row in lay for c in (row if isinstance(row, list) else [row])]
            missing = [i for i in ids if i not in flat]
            extra = sorted({c for c in flat if c not in ids and c != "."})
            if missing or extra:
                errs.append(f"layout must place every panel id once: missing {missing}, unknown {extra}")
        targets = [(f"panels[{k}].", p) for k, p in enumerate(panels)]
    else:
        targets = [("", spec)]
    for pre, p in targets:
        if p.get("type", "line") not in AXIS_DEFAULTS:
            errs.append(f"{pre}type must be one of {sorted(AXIS_DEFAULTS)}")
        ser = p.get("series")
        if not isinstance(ser, list) or not ser:
            errs.append(f"{pre}series must be a non-empty list")
            continue
        sids = [s.get("id", f"s{k + 1}") for k, s in enumerate(ser)]
        if len(set(sids)) != len(sids):
            errs.append(f"{pre}series ids must be unique within a panel: {sids}")
        for k, s in enumerate(ser):
            for f in ("file", "x", "y"):
                if f not in s:
                    errs.append(f"{pre}series[{k}].{f} is required")
    return errs


def _figure_size(spec):
    journal = spec.get("journal", "wiley")
    jw = pf.JOURNALS[journal]
    width = spec.get("width", "double" if spec.get("panels") and len(spec["panels"]) > 1 else "single")
    if isinstance(width, str) and width not in jw:
        raise SpecError(f"width '{width}' not defined for {journal}", "width",
                        f"use one of {[k for k in jw if k not in ('font', 'max_height')]} or a number in mm")
    w_mm = jw[width] if isinstance(width, str) else float(width)
    if spec.get("panels"):
        lay = spec.get("layout") or [[p["id"] for p in spec["panels"]]]
        nrows = len(lay)
        ncols = max(len(r) if isinstance(r, list) else 1 for r in lay)
        default_h = min(w_mm / ncols * 0.85 * nrows, 230.0)
    else:
        default_h = w_mm * 0.75
    return journal, width, w_mm, float(spec.get("height_mm", round(default_h, 1)))


def _letters(spec, n):
    style = spec.get("panel_labels", "auto")
    journal = spec.get("journal", "wiley")
    if style == "auto":
        style = {"nature": "a", "science": "A"}.get(journal, "(a)")
    if style in ("none", None, False):
        return [None] * n, "none"
    base = "abcdefghijklmnopqrstuvwxyz"
    out = []
    for k in range(n):
        ch = base[k]
        if style in ("A", "(A)"):
            ch = ch.upper()
        out.append(f"({ch})" if style.startswith("(") else ch)
    return out, style


def build_figure(spec: dict, workspace: str):
    """Load data, apply transforms, draw every panel. Returns fig, panel results, size info (no files written)."""
    errs = validate_spec(spec)
    if errs:
        raise SpecError("invalid spec: " + "; ".join(errs), "spec", "fix the listed fields")
    journal, width, w_mm, h_mm = _figure_size(spec)
    pf.setup(journal)
    composite = "panels" in spec
    panels = spec["panels"] if composite else [spec]
    fig = plt.figure(figsize=(pf.mm2in(w_mm), pf.mm2in(h_mm)), layout="constrained")
    if composite:
        lay = spec.get("layout") or [[p["id"] for p in panels]]
        lay = [r if isinstance(r, list) else [r] for r in lay]
        axd = fig.subplot_mosaic(lay, empty_sentinel=".")
    else:
        axd = {None: fig.add_subplot(111)}
    colour_map = {}
    results = []
    for pi, p in enumerate(panels):
        pid = p.get("id") if composite else None
        ax = axd[pid]
        rax = None
        if p.get("fit") and p["fit"].get("residual", True):
            ss = ax.get_subplotspec()
            ax.remove()
            gs = ss.subgridspec(2, 1, height_ratios=[3.4, 1.0], hspace=0.0)
            ax = fig.add_subplot(gs[0])
            rax = fig.add_subplot(gs[1], sharex=ax)
            ax.tick_params(labelbottom=False)
        prefix = f"panels[{pi}]." if composite else ""
        res = _draw_panel(fig, ax, rax, p, workspace, colour_map, pid, prefix)
        results.append(res)
    if composite:
        _share_axes(spec, results)
    letters, style = _letters(spec, len(results)) if composite else ([None], "none")
    fsize = max(8.0, float(pf.JOURNALS[journal]["font"]) + 1.0)
    for res, letter in zip(results, letters):
        res["letter"] = letter
        if letter:
            res["ax"].annotate(letter, xy=(0, 1), xycoords="axes fraction", xytext=(-2.0, 3.0),
                               textcoords="offset points", fontsize=fsize, fontweight="bold",
                               ha="right", va="bottom", annotation_clip=False, gid="pfdsh:panel-letter")
    for res in results:
        _auto_place_labels(fig, res)
    return fig, results, {"width_mm": w_mm, "height_mm": h_mm, "journal": journal, "width": width,
                          "composite": composite, "panel_label_style": style}


def _share_axes(spec, results):
    byid = {r["id"]: r for r in results}

    def groups(key):
        g = spec.get(key)
        if g is True:
            return [[r["id"] for r in results]]
        return g or []
    for key, axis in (("share_x", "x"), ("share_y", "y")):
        for gi, grp in enumerate(groups(key)):
            members = [byid[i] for i in grp if i in byid]
            unknown = [i for i in grp if i not in byid]
            if unknown:
                raise SpecError(f"{key}[{gi}] names unknown panels {unknown}", key, f"use panel ids {list(byid)}")
            if len(members) < 2:
                continue
            labels = {(m["ax"].get_xlabel() if axis == "x" else m["ax"].get_ylabel()) for m in members}
            if len(labels) > 1:
                raise SpecError(f"{key}[{gi}]: panels {grp} plot different {axis} quantities {sorted(labels)}; a shared axis must be the same quantity and unit",
                                key, f"remove {key} or make the {axis} labels/units identical (add convert transforms)")
            lims = [m["ax"].get_xlim() if axis == "x" else m["ax"].get_ylim() for m in members]
            lo = min(min(a) for a in lims); hi = max(max(a) for a in lims)
            rev = lims[0][0] > lims[0][1]
            first = members[0]["ax"]
            for m in members[1:]:
                (m["ax"].sharex if axis == "x" else m["ax"].sharey)(first)
            (first.set_xlim if axis == "x" else first.set_ylim)((hi, lo) if rev else (lo, hi))
            # hide the repeated labels: x on all but the lowest panels, y on all but the leftmost
            boxes = [(m, m["ax"].get_subplotspec()) for m in members]
            if axis == "x":
                bottom = max(ss.rowspan.stop for _, ss in boxes)
                for m, ss in boxes:
                    if ss.rowspan.stop < bottom and m.get("rax") is None:
                        m["ax"].tick_params(labelbottom=False); m["ax"].set_xlabel("")
            else:
                left = min(ss.colspan.start for _, ss in boxes)
                for m, ss in boxes:
                    if ss.colspan.start > left:
                        m["ax"].tick_params(labelleft=False); m["ax"].set_ylabel("")
            for m in members:
                m.setdefault("shared", []).append({"axis": axis, "with": grp})


def _yerr_ops(ops):
    """Transforms that act on an error bar: crop and multiplicative y ops (shifts and offsets do not)."""
    out = []
    for o in ops:
        k = o.get("op")
        ax_ = o.get("axis", "x" if k == "crop" else "y")
        if k == "crop" or k == "downsample" or (ax_ == "x" and k in ("scale", "divide", "convert", "shift", "negate")):
            out.append(o)
        elif k in ("scale", "divide", "convert") and ax_ == "y":
            out.append(o)
        elif k in ("baseline", "normalize", "smooth") or (k == "negate" and ax_ == "y"):
            raise SpecError(f"transform '{k}' cannot be applied to a series with yerr", "series[].yerr",
                            "use scale/divide/convert for y (they scale the error bar too), or drop yerr")
    return out


def _draw_panel(fig, ax, rax, p, workspace, colour_map, pid, prefix):
    ftype = p.get("type", "line")
    series_out = []
    meta_text = []
    nser = len(p["series"])
    stack = p.get("stack", ftype in STACKED and nser > 1)
    gap = float(p.get("stack_gap", 0.15))
    fit = p.get("fit")
    fit_sid = (fit.get("series") or p["series"][0].get("id", "s1")) if fit else None
    xunit0 = yunit0 = None
    xq = yq = None
    for k, s in enumerate(p["series"]):
        sid = s.get("id", f"s{k + 1}")
        fpre = f"{prefix}series[{k}]"
        path = _resolve_path(s["file"], workspace)
        if not os.path.exists(path):
            raise SpecError(f"{fpre}.file: {s['file']} does not exist", f"{fpre}.file",
                            "use a path relative to the working directory, as figure_inspect printed it")
        tab = load_table(path, sheet=s.get("sheet"))
        xi = _resolve_col(tab, s["x"], f"{fpre}.x")
        yi = _resolve_col(tab, s["y"], f"{fpre}.y")
        ei = _resolve_col(tab, s["yerr"], f"{fpre}.yerr") if s.get("yerr") is not None else None
        unused_err = [] if (s.get("yerr_reason") or p.get("yerr_reason")) else [
            c for k_, c in enumerate(tab["columns"]) if is_error_column(c) and k_ not in (xi, yi, ei)]
        data = tab["data"]
        mask = np.ones(len(data), bool)
        where = s.get("where")
        where_rec = None
        if where:
            ci = _resolve_col(tab, where["column"], f"{fpre}.where.column")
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
            raise SpecError(f"{fpre} selects {idx.size} rows", f"{fpre}.where",
                            "check where/rows against the values figure_inspect lists (e.g. the Cycle numbers)")
        x_raw, y_raw = data[idx, xi], data[idx, yi]
        ops = list(s.get("transforms", []))
        yunit_in = tab["units"][yi]
        if ftype == "eis" and np.nanmedian(y_raw) < 0 and not any(o.get("op") == "negate" for o in ops):
            ops.insert(0, {"op": "negate", "axis": "y", "note": "plot -Z'' (auto: imaginary part stored negative)"})
        try:
            x, y, xu, yu, recs = apply_transforms(x_raw, y_raw, ops, tab["units"][xi], yunit_in, fpre)
        except SpecError:
            raise
        except (ValueError, KeyError) as exc:
            raise SpecError(f"{fpre}.transforms: {exc}", f"{fpre}.transforms",
                            "check op names and parameters against the spec reference") from exc
        yerr = None
        if ei is not None:
            _, yerr, _, _, _ = apply_transforms(x_raw, data[idx, ei], _yerr_ops(ops), tab["units"][xi], tab["units"][ei], fpre)
            yerr = np.abs(yerr)
        if stack:
            off = k * (1.0 + gap) if any(r["op"] == "normalize" for r in recs) else None
            if off is None:
                span = float(np.nanmax(y) - np.nanmin(y)) if y.size else 1.0
                off = k * span * (1.0 + gap)
            if k > 0:
                y = y + off
                recs.append({"op": "offset", "axis": "y", "value": float(off), "auto": True,
                             "note": f"stacking: series {k} shifted by {off:g}"})
        label = chem_format(s.get("label", sid))
        if sid == fit_sid:
            color = s.get("color", "black")
            n_ = x.size
            style = dict(ls="none", marker="o", ms=2.0, mfc="none", mew=0.45, markevery=max(1, n_ // 140))
        else:
            if "color" in s:
                color = s["color"]
            else:
                if label not in colour_map:
                    colour_map[label] = pf.CYCLE[len(colour_map) % len(pf.CYCLE)]
                color = colour_map[label]
            st = s.get("style", "line+markers" if ftype == "isotherm" else "line")
            if st not in ("line", "markers", "line+markers"):
                raise SpecError(f"{fpre}.style must be line, markers or line+markers", f"{fpre}.style", "use \"line+markers\" for a few data points")
            style = {}
            if st != "line":
                style = dict(marker="o", ms=3 if ftype != "eis" else 2.5, lw=0.8 if st == "line+markers" else 0, ls="-" if st == "line+markers" else "none")
            if ftype == "isotherm":
                filled = s.get("branch", "adsorption") != "desorption"
                style.update(marker="o", ms=3, lw=0.8 if st != "markers" else 0, ls="-" if st != "markers" else "none",
                             mfc=None if filled else "white")
            elif ftype == "eis" and st == "line":
                style = dict(marker="o", ms=2.5, lw=0.6)
        if yerr is not None:
            cont = ax.errorbar(x, y, yerr=yerr, color=color, label=label, capsize=1.5, elinewidth=0.6,
                               gid=f"pfdsh:{sid}", **style)
            line = cont[0]
            line.set_gid(f"pfdsh:{sid}")
        else:
            line, = ax.plot(x, y, color=color, label=label, gid=f"pfdsh:{sid}", **style)
        meta_text.append(f"{s.get('label', '')} {tab['meta']}")
        if xunit0 is None:
            xunit0, yunit0 = xu, yu
            xq, yq = tab["names"][xi], tab["names"][yi]
        key = f"{pid}:{sid}" if pid else sid
        src = {"path": rel(path, workspace), "abs_path": os.path.abspath(path),
               "sha256": sha256_file(path), "bytes": os.path.getsize(path), "parse": tab["parse"]}
        if tab["parse"].get("format") == "xlsx":
            src["sheet"] = tab["parse"]["sheet"]; src["cell_range"] = tab["parse"]["cell_range"]
        series_out.append({
            "id": sid, "key": key, "panel": pid, "label": label, "color": color,
            "source": src,
            "x": {"column": tab["columns"][xi], "index": xi, "unit_raw": tab["units"][xi], "unit_plotted": xu},
            "y": {"column": tab["columns"][yi], "index": yi, "unit_raw": yunit_in, "unit_plotted": yu},
            **({"yerr": {"column": tab["columns"][ei], "index": ei, "transforms": [o.get("op") for o in _yerr_ops(ops)]}} if ei is not None else {}),
            "rows": {"where": where_rec, "range": s.get("rows"), "selected": int(idx.size),
                     "data_row_index_first": int(idx[0]), "data_row_index_last": int(idx[-1]),
                     "file_line_first": data_row_number(tab["parse"], int(idx[0])),
                     "file_line_last": data_row_number(tab["parse"], int(idx[-1])),
                     "contiguous": bool(idx[-1] - idx[0] + 1 == idx.size)},
            "transforms": recs,
            "landmarks": {"raw_argmax_x": float(x_raw[int(np.nanargmax(y_raw))]),
                          "plotted_argmax_x": float(x[int(np.nanargmax(y))]) if ftype not in ("eis",) else None},
            "_line": line, "_yerr": yerr, "_unused_err": unused_err, "_yerr_note": s.get("yerr_note"),
        })
        if s.get("yerr_note"):
            series_out[-1]["yerr"]["note"] = s["yerr_note"]

    # axes labels
    dx, dy = AXIS_DEFAULTS[ftype]
    if ftype == "cv":
        dx = _label("Potential", xunit0 or "V")
        dy = _label("Current density" if "cm" in (yunit0 or "") else "Current", yunit0 or "mA")
    if ftype == "line" or dx is None:
        dx = _label(xq or "x", xunit0 or "")
        dy = _label(yq or "y", yunit0 or "")
    xlabel = p.get("xlabel", dx)
    if ftype == "nmr":      # always δ with the nucleus as subscript
        nuc = nmr_nucleus(p, " ".join(meta_text))
        xlabel = f"$\\delta_\\mathrm{{{nuc}}}$ (ppm)" if nuc else "$\\delta$ (ppm)"
    (rax or ax).set_xlabel(chem_format(xlabel))
    ax.set_ylabel(chem_format(p.get("ylabel", dy)))
    xs = np.concatenate([np.asarray(s_["_line"].get_xdata(), float) for s_ in series_out])
    data_lo, data_hi = float(np.nanmin(xs)), float(np.nanmax(xs))
    if "xlim" in p:
        ax.set_xlim(*p["xlim"])
    elif ftype != "eis":
        crops = [r for s_ in series_out for r in s_["transforms"] if r["op"] == "crop"]
        markers = any(s_["_line"].get_marker() not in (None, "None", "", " ") for s_ in series_out)
        mpad = 0.025 * (data_hi - data_lo) if markers else 0.0     # symbols on the frame would be cut in half
        if crops:           # the crop range is the intended window
            lo = min(r["min"] if r["min"] is not None else data_lo for r in crops)
            hi = max(r["max"] if r["max"] is not None else data_hi for r in crops)
            ax.set_xlim(max(lo, data_lo) - mpad, min(hi, data_hi) + mpad)
        elif ftype in SPECTRA:
            ax.set_xlim(data_lo - mpad, data_hi + mpad)
        else:
            pad = 0.04 * (data_hi - data_lo) if any(s_["_line"].get_marker() not in (None, "None", "") for s_ in series_out) else 0.02 * (data_hi - data_lo)
            ax.set_xlim(data_lo - pad, data_hi + pad)
    if "ylim" in p:
        ax.set_ylim(*p["ylim"])
    if ftype in REVERSED_X and not ax.xaxis_inverted():
        ax.invert_xaxis()
    if ftype == "eis" and "xlim" not in p and "ylim" not in p:
        _equal_nyquist(fig, ax, series_out)
    if is_au_axis(ftype, ax) and not p.get("show_y_ticks"):
        ax.set_yticks([])   # arbitrary units: the numbers carry no meaning
    if ftype == "cv" and p.get("zero_line", True):
        ax.axhline(0, color="0.6", lw=0.5, zorder=0)

    fit_rec = fit_arrays = None
    if fit:
        fit_rec, fit_arrays = _do_fit(ax, rax, p, series_out, prefix)

    refs = []
    ref_specs = p.get("reference") or []
    if isinstance(ref_specs, dict):
        ref_specs = [ref_specs]
    if ref_specs:
        y0, y1 = ax.get_ylim()
        h = (y1 - y0) * 0.06
        base = y0
        xl = ax.get_xlim()
        for i, r in enumerate(ref_specs):
            pos = [float(q) for q in r.get("positions", [])]
            inten = r.get("intensities")
            if inten is not None and len(inten) != len(pos):
                raise SpecError(f"{prefix}reference[{i}]: intensities must have one value per position",
                                f"{prefix}reference[{i}].intensities", "give one intensity per position or drop intensities")
            floor = float(r.get("min_height", 0.3))
            rel_h = [max(floor, float(v) / max(float(m) for m in inten)) for v in inten] if inten else [1.0] * len(pos)
            base = base - h * 1.6
            color = r.get("color", "0.35")
            ax.vlines(pos, [base] * len(pos), [base + h * f for f in rel_h], color=color, lw=0.7, gid=f"pfdsh:reference{i}")
            if r.get("show_label", True):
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
    auto = []
    for k, pl in enumerate(p.get("peak_labels", []) or []):
        fpre = f"{prefix}peak_labels[{k}]"
        sid = pl.get("series", series_out[0]["id"])
        s_match = [s for s in series_out if s["id"] == sid]
        if not s_match:
            raise SpecError(f"{fpre}: no series with id {sid!r}", f"{fpre}.series", f"use one of {[s['id'] for s in series_out]}")
        if "x" not in pl or "text" not in pl:
            raise SpecError(f"{fpre} needs x and text", fpre, "e.g. {\"x\": 25.3, \"text\": \"A(101)\"}")
        line = s_match[0]["_line"]
        xd = np.asarray(line.get_xdata(), float); yd = np.asarray(line.get_ydata(), float)
        span = float(np.nanmax(xd) - np.nanmin(xd))
        x0 = float(pl["x"]); win = float(pl.get("window", 0.01 * span))
        idxs = np.nonzero(np.abs(xd - x0) <= win)[0]
        if idxs.size == 0:
            raise SpecError(f"{fpre}: no data within {win} of x={x0}", f"{fpre}.x",
                            f"x must lie inside the plotted range {np.nanmin(xd):g}..{np.nanmax(xd):g}")
        i = int(idxs[np.nanargmax(yd[idxs])])
        is_peak = 0 < i < len(yd) - 1 and yd[i] >= yd[i - 1] and yd[i] >= yd[i + 1] and i not in (idxs[0], idxs[-1])
        y_lo, y_hi = ax.get_ylim()
        pad = 0.025 * (y_hi - y_lo)
        ha = pl.get("ha", "auto")
        t = ax.text(xd[i], yd[i] + pad + float(pl.get("dy", 0.0)) * (y_hi - y_lo), chem_format(pl["text"]),
                    ha="center" if ha == "auto" else ha, va="bottom",
                    fontsize=pl.get("fontsize", matplotlib.rcParams["legend.fontsize"]), color=pl.get("color", "black"),
                    gid=f"pfdsh:peak_label{k}")
        a = {"series": sid, "series_key": s_match[0]["key"], "text": chem_format(pl["text"]), "x_requested": x0, "window": win,
             "x_peak": float(xd[i]), "y_peak": float(yd[i]), "is_local_max": bool(is_peak),
             "offset_from_requested": float(xd[i] - x0), "ha": ha, "dy": float(pl.get("dy", 0.0)), "field": fpre}
        annotations.append(a)
        if ha == "auto":
            auto.append((t, a, pad))
        if yd[i] + pad * 6 > y_hi:
            ax.set_ylim(y_lo, yd[i] + pad * 6)

    # a single-series panel inside a composite says which sample it is (legend), unless "legend": false
    single_named = pid is not None and nser == 1 and "label" in p["series"][0] and not fit
    if nser > 1 or p.get("legend", single_named) or fit:
        if stack and p.get("direct_labels", True) and not fit:
            _direct_labels(ax, series_out, ftype)
        else:
            ax.legend(loc=p.get("legend_loc", "best"))
    return {"id": pid, "ax": ax, "rax": rax, "spec": p, "prefix": prefix, "type": ftype,
            "series_out": series_out, "refs": refs, "annotations": annotations, "auto": auto,
            "fit": fit_rec, "fit_arrays": fit_arrays}


FIT_COLORS = ["#0072B2", "#009E73", "#E69F00", "#CC79A7", "#56B4E9", "#D55E00"]


def _do_fit(ax, rax, p, series_out, prefix):
    f = p["fit"]
    sid = f.get("series") or series_out[0]["id"]
    s = next((s_ for s_ in series_out if s_["id"] == sid), None)
    if s is None:
        raise SpecError(f"{prefix}fit.series {sid!r} is not a series id", f"{prefix}fit.series",
                        f"use one of {[x['id'] for x in series_out]}")
    x = np.asarray(s["_line"].get_xdata(), float); y = np.asarray(s["_line"].get_ydata(), float)
    try:
        rec, arr = xpsfit.fit(x, y, f)
    except xpsfit.FitSpecError as exc:
        raise SpecError(str(exc), prefix + (exc.field or "fit"), exc.fix) from exc
    names = {c["id"]: c.get("label", c["id"]) for c in f["components"]}
    for k, (cid, comp) in enumerate(arr["components"].items()):
        col = f["components"][k].get("color", FIT_COLORS[k % len(FIT_COLORS)])
        ax.fill_between(x, arr["background"], comp, color=col, alpha=0.22, lw=0, gid=f"pfdsh:fit-fill:{cid}")
        ax.plot(x, comp, color=col, lw=0.7, label=chem_format(names[cid]), gid=f"pfdsh:fit-component:{cid}")
    bg_label = {"shirley": "Shirley background", "linear": "Linear background"}[rec["background"]["method"]]
    ax.plot(x, arr["background"], color="0.45", lw=0.6, ls="--", label=bg_label, gid="pfdsh:fit-background")
    ax.plot(x, arr["envelope"], color="#D55E00", lw=0.9, label="Envelope", gid="pfdsh:fit-envelope")
    if rax is not None:
        if rec["weighting"] == "poisson":
            rr = arr["residual_over_sigma"]
            rax.plot(x, rr, color="black", lw=0.5, gid="pfdsh:fit-residual")
            m = max(3.5, float(np.nanmax(np.abs(rr))) * 1.15)
            rax.set_ylim(-m, m)
            rax.set_yticks([-3, 0, 3])
            rax.set_ylabel("Res./σ")
        else:
            rr = arr["residual"]
            rax.plot(x, rr, color="black", lw=0.5, gid="pfdsh:fit-residual")
            m = float(np.nanmax(np.abs(rr))) * 1.15 or 1.0
            rax.set_ylim(-m, m)
            rax.set_yticks([])
            rax.set_ylabel("Res.")
        rax.axhline(0, color="0.6", lw=0.5, zorder=0)
    rec = {"series": sid, "series_key": s["key"], "window": [float(np.min(x)), float(np.max(x))],
           "spec": f, "residual_panel": rax is not None, **rec}
    return rec, {"x": x, **arr}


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


# ------------------------------------------------------------------ automatic peak-label placement

def _line_points(ax, renderer):
    pts = []
    for ln in ax.get_lines():
        if not ln.get_visible():
            continue
        xy = np.column_stack([np.asarray(ln.get_xdata(), float), np.asarray(ln.get_ydata(), float)])
        if xy.size == 0:
            continue
        d = ax.transData.transform(xy)
        if len(d) > 1 and ln.get_linestyle() not in ("None", "", " "):
            # densify so a steep segment between samples still counts
            seg = np.hypot(*np.diff(d, axis=0).T)
            extra = [np.linspace(d[j], d[j + 1], int(seg[j] // 2) + 2)[1:-1] for j in np.nonzero(seg > 3)[0]]
            if extra:
                d = np.vstack([d] + extra)
        pts.append(d)
    for coll in ax.collections:
        try:
            for path in coll.get_paths():
                v = coll.get_transform().transform(path.vertices)
                if len(v) == 2:
                    v = np.linspace(v[0], v[1], 12)
                pts.append(v)
        except Exception:  # noqa: BLE001
            pass
    return np.vstack(pts) if pts else np.zeros((0, 2))


def _auto_place_labels(fig, res):
    """Put every peak label without an explicit "ha" where it hits nothing, close to its peak:
    above it (centre/left/right, at most 13 % of the y range higher), or beside the peak top.
    Only a label on the top-most trace may raise the y range to make room; otherwise the label
    stays on its peak and the layout check decides."""
    if not res["auto"]:
        return
    import matplotlib.transforms as mtrans
    ax = res["ax"]
    above = [(ha, dy) for dy in (0.0, 0.04, 0.08, 0.13) for ha in ("center", "left", "right")]
    for attempt in range(3):
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        abox = ax.get_window_extent(r)
        pts = _line_points(ax, r)
        auto_texts = {id(t) for t, _, _ in res["auto"]}
        fixed = [t.get_window_extent(r) for t in ax.texts if id(t) not in auto_texts and t.get_visible() and t.get_text().strip()]
        leg = ax.get_legend()
        if leg is not None:
            fixed.append(leg.get_window_extent(r))
        y_lo, y_hi = ax.get_ylim()
        raise_top = False
        placed = []
        for t, a, pad in res["auto"]:
            best = None
            cands = above[:3] + [("beside-left", 0.0), ("beside-right", 0.0)] + above[3:]
            for ha, dy in cands:
                if ha.startswith("beside"):
                    side = 1 if ha == "beside-left" else -1     # text left of the peak (ha=right) or right of it
                    t.set_transform(mtrans.offset_copy(ax.transData, fig=fig, x=-3.0 * side, y=0, units="points"))
                    t.set_ha("right" if side == 1 else "left"); t.set_va("center"); t.set_y(a["y_peak"])
                else:
                    t.set_transform(ax.transData); t.set_va("bottom"); t.set_ha(ha)
                    t.set_y(a["y_peak"] + pad + dy * (y_hi - y_lo))
                bb = t.get_window_extent(r)
                m = 1.0
                if bb.x0 < abox.x0 + m or bb.x1 > abox.x1 - m or bb.y1 > abox.y1 - m or bb.y0 < abox.y0 + m:
                    continue
                if any(bb.x0 < o.x1 + m and bb.x1 > o.x0 - m and bb.y0 < o.y1 + m and bb.y1 > o.y0 - m for o in fixed + placed):
                    continue
                if pts.size and np.any((pts[:, 0] > bb.x0 - m) & (pts[:, 0] < bb.x1 + m) & (pts[:, 1] > bb.y0 - m) & (pts[:, 1] < bb.y1 + m)):
                    continue
                best = (ha, dy, bb)
                break
            if best is None:
                t.set_transform(ax.transData); t.set_va("bottom"); t.set_ha("center"); t.set_y(a["y_peak"] + pad)
                placed.append(t.get_window_extent(r))
                a["placed"] = {"ha": "center", "dy": 0.0, "auto": "no free spot near the peak"}
                # only a label with no data above its peak can gain room by raising the top of the axis
                px = ax.transData.transform([[a["x_peak"], a["y_peak"]]])[0]
                col = pts[(np.abs(pts[:, 0] - px[0]) < 6) & (pts[:, 1] > px[1] + 2)] if pts.size else pts
                raise_top |= col.size == 0
            else:
                placed.append(best[2])
                a["placed"] = {"ha": best[0], "dy": best[1], "auto": True}
        if not raise_top:
            return
        ax.set_ylim(y_lo, y_hi + 0.15 * (y_hi - y_lo))


# ------------------------------------------------------------------ convention checks

def convention_issues(fig, ax, spec, series_out, annotations=(), prefix="") -> list:
    out = []
    ftype = spec.get("type", "line")
    texts = [t for t in ax.findobj(matplotlib.text.Text)]
    if prefix == "" or prefix.startswith("panels[0]"):
        texts = [t for t in fig.findobj(matplotlib.text.Text)]
    for t in texts:
        txt = t.get_text()
        if t.get_visible() and txt.strip() and chem_format(txt) != txt:
            out.append(pf.Issue("text/unformatted-formula", f"'{txt}' contains a chemical formula or isotope without sub/superscripts",
                                subject=txt, evidence={"suggested": chem_format(txt)},
                                fixes=[f"write it as {chem_format(txt)!r} (mathtext)", "or keep it in plain text form the plugin formats (CDCl3, 13C)"]))
    xlab = ax.get_xlabel() or next((a.get_xlabel() for a in fig.axes if a.get_shared_x_axes().joined(a, ax) and a.get_xlabel()), "")
    if ftype == "nmr" and "delta" not in xlab and "δ" not in xlab:
        out.append(pf.Issue("axis/nmr-label", f"NMR x axis label '{xlab}' should be δ with the nucleus, e.g. δ_C (ppm)",
                            subject=xlab, fixes=["remove xlabel from the spec (set automatically) or give 'nucleus'"]))
    if is_au_axis(ftype, ax):
        lo, hi = sorted(ax.get_ylim())
        visible = [v for v in ax.get_yticks() if lo <= v <= hi]
        if visible and not spec.get("y_ticks_reason"):
            out.append(pf.Issue("axis/au-ticks", "intensity in arbitrary units but the y axis shows tick numbers"
                                + (" including negative values" if min(visible) < 0 else ""),
                                subject=ax.get_ylabel(), evidence={"ticks": [round(float(v), 3) for v in visible]},
                                fixes=["drop show_y_ticks / ylim from the spec (ticks are hidden by default for a.u.)",
                                       "if the numbers really carry meaning, give 'y_ticks_reason' and use a real unit"]))
    if ftype != "eis" and series_out and "_line" in series_out[0]:
        xs = np.concatenate([np.asarray(s_["_line"].get_xdata(), float) for s_ in series_out])
        dlo, dhi = float(np.nanmin(xs)), float(np.nanmax(xs))
        span = dhi - dlo
        xlo, xhi = sorted(ax.get_xlim())
        over = max(dlo - xlo, 0.0) + max(xhi - dhi, 0.0)
        has_markers = any(s_["_line"].get_marker() not in (None, "None", "") for s_ in series_out)
        tol = 0.06 if has_markers else 0.03
        shared = len([a for a in fig.axes if a is not ax and a.get_shared_x_axes().joined(a, ax)]) > 0
        if span > 0 and (dlo - xlo > tol * span or xhi - dhi > tol * span) and not spec.get("xlim_reason") and not shared:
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
    unit_rx = re.compile(r"\(.+\)|\[.+\]|/\s*\S+")
    for which, label in (("x", xlab), ("y", ax.get_ylabel())):
        if which == "y" and not label.strip() and any(a is not ax and a.get_shared_y_axes().joined(a, ax) for a in fig.axes):
            continue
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
    for s in series_out:
        if s["rows"]["selected"] > 50000:
            out.append(pf.Issue("convention/too-many-points", f"series {s['id']} has {s['rows']['selected']} points",
                                severity="warning", subject=s["id"],
                                fixes=["add {'op':'downsample','every':N} (recorded in provenance)"]))
        if any(r["op"] == "smooth" for r in s["transforms"]):
            out.append(pf.Issue("convention/smoothed", f"series {s['id']} is smoothed; state it in the caption",
                                severity="warning", subject=s["id"], fixes=["mention method and window in the caption"]))
    return out


# ------------------------------------------------------------------ data-level checks (clipping, labels, error bars)

EDGE_FRAC = 0.015
_ERR_COL = re.compile(r"(^|[\s_(\-])(err|error|errors|sd|s\.d\.|std|stdev|stddev|sigma|σ|unc|uncert|uncertainty|sem|se)([\s_)\-]|$)|±|_e$", re.I)


def is_error_column(name: str) -> bool:
    return bool(_ERR_COL.search(str(name)))


def _peaks(x, y, thr, sep):
    """x of local maxima above thr, at least sep apart (strongest first)."""
    idx = np.nonzero(y > thr)[0]
    out = []
    for i in idx[np.argsort(-y[idx])][:4000]:
        if all(abs(x[i] - q) > sep for q in out):
            out.append(float(x[i]))
        if len(out) > 40:
            break
    return out


def data_issues(fig, ax, p, series_out, annotations=()) -> list:
    out = []
    ftype = p.get("type", "line")
    fig.canvas.draw()
    to_ax = ax.transAxes.inverted()
    xl = ax.get_xlim()
    for s in series_out:
        ln = s.get("_line")
        if ln is None:
            continue
        x = np.asarray(ln.get_xdata(), float); y = np.asarray(ln.get_ydata(), float)
        ok = np.isfinite(x) & np.isfinite(y)
        x, y = x[ok], y[ok]
        if not x.size:
            continue
        d = to_ax.transform(ax.transData.transform(np.column_stack([x, y])))
        has_marker = ln.get_marker() not in (None, "None", "", " ")
        if has_marker and ftype != "eis":
            bad = (d[:, 0] < EDGE_FRAC) | (d[:, 0] > 1 - EDGE_FRAC) | (d[:, 1] < EDGE_FRAC) | (d[:, 1] > 1 - EDGE_FRAC)
            if bad.any() and not p.get("edge_reason"):
                k = int(np.nonzero(bad)[0][0])
                out.append(pf.Issue("data/marker-at-edge",
                                    f"series {s['id']}: {int(bad.sum())} data marker(s) sit on or beyond the frame, e.g. x={x[k]:g}, y={y[k]:g} "
                                    "(a symbol cut by the axis hides the point)",
                                    subject=s["label"], evidence={"points": [[float(x[i]), float(y[i])] for i in np.nonzero(bad)[0][:5]]},
                                    fixes=["delete \"ylim\"/\"xlim\" (automatic limits keep a margin)", "or widen them so every symbol is fully inside"]))
        if ftype in SPECTRA and not has_marker:
            span = float(np.nanmax(y) - np.nanmin(y)) or 1.0
            zone = ((d[:, 0] < EDGE_FRAC) | (d[:, 0] > 1 - EDGE_FRAC)) & (d[:, 0] >= -1e-9) & (d[:, 0] <= 1 + 1e-9)
            thr = float(np.nanmin(y)) + 0.2 * span
            if zone.any() and np.nanmax(y[zone]) > thr and not p.get("edge_reason"):
                k = int(np.nonzero(zone)[0][np.argmax(y[zone])])
                out.append(pf.Issue("data/peak-at-edge",
                                    f"series {s['id']}: a peak at x≈{x[k]:g} sits on the frame of the x axis (cut in half)",
                                    subject=s["label"], evidence={"x": float(x[k]), "xlim": [float(v) for v in xl]},
                                    fixes=[f"widen the crop / xlim so x={x[k]:g} is inside with a margin (≥ 3 % of the range)",
                                           "or crop it out completely if it is not part of the figure, and give \"edge_reason\""]))
    # reference positions that fall inside the data but outside / on the edge of the axis
    xs = np.concatenate([np.asarray(s["_line"].get_xdata(), float) for s in series_out if s.get("_line") is not None]) if series_out else np.zeros(0)
    if xs.size:
        dlo, dhi = float(np.nanmin(xs)), float(np.nanmax(xs))
        missing = []
        for r in (p.get("reference") or []):
            for q in r.get("positions", []):
                q = float(q)
                if not (min(dlo, dhi) <= q <= max(dlo, dhi)):
                    continue
                f = (q - xl[0]) / (xl[1] - xl[0])
                if f < EDGE_FRAC or f > 1 - EDGE_FRAC:
                    missing.append((r.get("label", "reference"), q))
        if missing and not p.get("edge_reason"):
            out.append(pf.Issue("axis/reference-outside",
                                f"reference position(s) {', '.join(f'{lab} {q:g}' for lab, q in missing)} lie in the data but outside or on the edge of the x axis",
                                subject="xlim", evidence={"positions": [q for _, q in missing], "xlim": [float(v) for v in xl]},
                                fixes=["widen the crop / xlim so every reference position is inside with a margin",
                                       "or remove the position from the reference row"]))
    # NMR: every clear signal and every listed reference shift that is present in the data needs a label
    if ftype == "nmr" and annotations and not p.get("unlabelled_reason"):
        s0 = series_out[0]
        x = np.asarray(s0["_line"].get_xdata(), float); y = np.asarray(s0["_line"].get_ydata(), float)
        lo, hi = sorted(xl)
        m = (x > lo + EDGE_FRAC * (hi - lo)) & (x < hi - EDGE_FRAC * (hi - lo))
        x, y = x[m], y[m]
        if x.size:
            base, span = float(np.nanmedian(y)), float(np.nanmax(y) - np.nanmedian(y)) or 1.0
            labelled = [a["x_peak"] for a in annotations]
            sigs = [q for q in _peaks(x, y, base + 0.12 * span, 0.6) if all(abs(q - l) > 0.6 for l in labelled)]
            refs = []
            for r in (p.get("reference") or []):
                for q in r.get("positions", []):
                    w = np.abs(x - float(q)) <= 0.3
                    if w.any() and np.nanmax(y[w]) > base + 0.05 * span and all(abs(float(q) - l) > 0.6 for l in labelled):
                        refs.append(float(q))
            if sigs:
                out.append(pf.Issue("annotation/nmr-peak-unlabelled",
                                    f"NMR signal(s) at δ ≈ {', '.join(f'{(round(q, 2) or 0.0):.2f}' for q in sorted(sigs, reverse=True))} ppm carry no label while other peaks are labelled "
                                    "(solvent and TMS/reference signals included)",
                                    subject="peak_labels", evidence={"unlabelled": sorted(sigs, reverse=True)},
                                    fixes=["add a peak_labels entry for each (assignment, 'TMS', solvent name)",
                                           "or explain in \"unlabelled_reason\" why they stay unlabelled"]))
            if refs:
                out.append(pf.Issue("annotation/reference-unlabelled",
                                    f"reference shift(s) {', '.join(f'{q:g}' for q in refs)} ppm are present in the spectrum but not labelled",
                                    subject="peak_labels", evidence={"positions": refs},
                                    fixes=["label them in peak_labels", "or give \"unlabelled_reason\""]))
    # error columns and error bars
    for s in series_out:
        unused = s.get("_unused_err") or []
        if unused:
            out.append(pf.Issue("data/error-column-unused",
                                f"series {s['id']}: the file has an error column {unused} but no error bars are drawn",
                                subject=s["label"], evidence={"columns": unused},
                                fixes=[f"add \"yerr\": \"{unused[0]}\" to the series", "or give \"yerr_reason\" (why the uncertainty is not shown)"]))
        ye = s.get("_yerr")
        ln = s.get("_line")
        if ye is not None and ln is not None and ln.get_marker() not in (None, "None", "", " ") and not s.get("_yerr_note"):
            yv = np.asarray(ln.get_ydata(), float); xv = np.asarray(ln.get_xdata(), float)
            top = ax.transData.transform(np.column_stack([xv, yv + np.asarray(ye, float)]))[:, 1]
            mid = ax.transData.transform(np.column_stack([xv, yv]))[:, 1]
            half_px = float(np.nanmax(np.abs(top - mid)))
            r_px = float(ln.get_markersize()) / 2 * fig.dpi / 72
            if half_px < r_px:
                out.append(pf.Issue("errorbar/hidden",
                                    f"series {s['id']}: the error bars (largest ±{float(np.nanmax(ye)):g}) are smaller than the symbols, so the figure shows none",
                                    subject=s["label"], evidence={"max_yerr": float(np.nanmax(ye)), "bar_half_px": round(half_px, 2), "marker_radius_px": round(r_px, 2)},
                                    fixes=["give \"yerr_note\" on the series (e.g. \"error bars smaller than the symbols\"); it goes into provenance and the caption",
                                           "or plot the uncertainty another way (e.g. a second panel)"]))
    return out


def aspect_issues(fig, spec) -> list:
    if spec.get("aspect_reason"):
        return []
    w, h = (fig.get_size_inches() * pf.MM_PER_IN).tolist()
    if spec.get("panels"):
        lay = spec.get("layout") or [[q["id"] for q in spec["panels"]]]
        rows = len(lay); cols = max(len(r) if isinstance(r, list) else 1 for r in lay)
        hi, lo = min(1.2 * rows / cols, 1.6), 0.2 * rows / cols
    else:
        hi, lo = 1.2, 0.3
    r = h / w
    if r > hi or r < lo:
        return [pf.Issue("figure/aspect-ratio",
                         f"figure is {w:.0f} × {h:.0f} mm (height/width {r:.2f}); allowed {lo:.2f}–{hi:.2f} for this layout",
                         subject="height_mm", evidence={"width_mm": round(w, 1), "height_mm": round(h, 1), "ratio": round(r, 2)},
                         fixes=[f"set \"height_mm\" to about {w * min(max(0.75, lo), hi):.0f} (or delete it for the default)",
                                "or give \"aspect_reason\" if the journal asks for this shape"])]
    return []


def figure_issues(fig, spec, results) -> list:
    """Figure-level checks: column width, and across panels letter style, fonts and alignment."""
    out = []
    jw = pf.JOURNALS[spec.get("journal", "wiley")]
    w_mm = fig.get_size_inches()[0] * pf.MM_PER_IN
    if not any(abs(w_mm - v) < 0.5 for k, v in jw.items() if k not in ("font", "max_height")):
        out.append(pf.Issue("convention/width-not-column", f"figure width {w_mm:.1f} mm is not a {spec.get('journal', 'wiley')} column width",
                            severity="warning", evidence={"width_mm": round(w_mm, 1)},
                            fixes=["use width 'single' or 'double'"]))
    if not spec.get("panels"):
        return out
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    sizes = {}
    for t in fig.findobj(matplotlib.text.Text):
        if t.get_visible() and t.get_text().strip() and t.get_gid() != "pfdsh:panel-letter":
            sizes.setdefault(round(float(t.get_fontsize()), 1), []).append(t.get_text()[:30])
    if len(sizes) > 2:
        out.append(pf.Issue("panels/font-sizes", f"{len(sizes)} different font sizes across panels {sorted(sizes)}",
                            severity="warning", evidence={k: v[:3] for k, v in sizes.items()},
                            fixes=["remove per-label fontsize so all panels use the journal size"]))
    # panels in the same layout row should have aligned plot areas (bottom and top edges)
    rows = {}
    for res in results:
        ss = res["ax"].get_subplotspec()
        top_ss = ss.get_topmost_subplotspec()
        bb = res["ax"].get_window_extent(r)
        bottom = (res["rax"] or res["ax"]).get_window_extent(r).y0
        rows.setdefault(top_ss.rowspan.start, []).append((res["id"], bb.y1, bottom))
    mm = 25.4 / fig.dpi
    for row, items in rows.items():
        if len(items) < 2:
            continue
        tops = [i[1] for i in items]; bots = [i[2] for i in items]
        if (max(tops) - min(tops)) * mm > 1.0 or (max(bots) - min(bots)) * mm > 1.0:
            out.append(pf.Issue("panels/misaligned", f"panels {[i[0] for i in items]} in one row do not share top/bottom edges "
                                f"(spread {max(tops) - min(tops):.0f}/{max(bots) - min(bots):.0f} px)",
                                severity="warning", evidence={"panels": [i[0] for i in items]},
                                fixes=["give the panels in a row the same kind of axes (e.g. all with or all without a residual strip)",
                                       "or put the fitted panel in its own row"]))
    return out


# ------------------------------------------------------------------ hints: which spec field to change

def _find_field(spec, results, subject):
    """Map a text on the figure back to the spec field that produced it."""
    subs = subject if isinstance(subject, (list, tuple)) else [subject]
    out = []
    for sub in subs:
        sub = str(sub)
        hit = None
        for res in results:
            p, pre = res["spec"], res["prefix"]
            for k, pl in enumerate(p.get("peak_labels") or []):
                if chem_format(str(pl.get("text", ""))) == sub or str(pl.get("text", "")) == sub:
                    hit = f"{pre}peak_labels[{k}]"
            for k, rr in enumerate(p.get("reference") or []):
                if chem_format(str(rr.get("label", "reference"))) == sub:
                    hit = hit or f"{pre}reference[{k}].label"
            for k, s in enumerate(p.get("series") or []):
                if chem_format(str(s.get("label", s.get("id", "")))) == sub:
                    hit = hit or f"{pre}series[{k}].label (legend/direct label)"
            if res.get("letter") and res["letter"] == sub:
                hit = hit or "panel_labels"
            ax = res["ax"]
            if sub and sub == ax.get_ylabel():
                hit = hit or f"{pre}ylabel"
            if sub and (sub == ax.get_xlabel() or (res["rax"] is not None and sub == res["rax"].get_xlabel())):
                hit = hit or f"{pre}xlabel"
            for c in (p.get("fit") or {}).get("components", []):
                if chem_format(str(c.get("label", c.get("id")))) == sub:
                    hit = hit or f"{pre}fit.components (legend)"
        out.append((sub, hit))
    return out


def spec_hints(issues, spec, results):
    hints = []
    for it in issues:
        if it.severity != "error" and not it.code.startswith("axis/"):
            continue
        fields = _find_field(spec, results, it.subject) if it.subject is not None else []
        names = [f for _, f in fields if f]
        code = it.code
        if code in ("text/overlap", "text/over-data") and any("peak_labels" in f for f in names):
            pls = [f for f in names if "peak_labels" in f]
            do = (f"on {', '.join(pls)}: delete \"ha\"/\"dy\" so the label is placed automatically, or set \"ha\": \"left\"/\"right\" "
                  "or \"dy\": 0.08 (fraction of the y range); shorter text also helps")
        elif code in ("text/overlap", "text/over-data") and any("legend" in f for f in names):
            do = "set \"legend_loc\" (e.g. \"upper left\", \"center right\") to an empty corner, or \"direct_labels\": true for stacked spectra"
        elif code.startswith("text/") and any("peak_labels" in f for f in names) and ("axis" in code or "out-of" in code or "clip" in code):
            do = f"on {', '.join(names)}: set \"ha\": \"left\" for a label near the left frame or \"right\" near the right frame, or delete \"ha\" for automatic placement"
        elif code in ("text/overlap", "text/over-data", "text/crosses-axis", "text/out-of-axes"):
            do = (f"move or shorten {', '.join(names) or 'the text'}; or raise \"height_mm\" (now "
                  f"{spec.get('height_mm', 'default')}) / use \"width\": \"double\"")
        elif code in ("data/marker-at-edge", "data/peak-at-edge", "axis/reference-outside", "annotation/nmr-peak-unlabelled",
                      "annotation/reference-unlabelled", "data/error-column-unused", "errorbar/hidden", "figure/aspect-ratio"):
            do = "; or ".join(re.sub(r"^or ", "", f_) for f_ in it.fixes[:2]) if it.fixes else str(it)
            names = []
        elif code == "axis/xlim-beyond-data":
            do = "delete \"xlim\" (the axis follows the data or the crop transform) or give \"xlim_reason\""
        elif code == "axis/au-ticks":
            do = "delete \"show_y_ticks\" and \"ylim\""
        elif code == "annotation/not-a-peak":
            do = f"fix x of {', '.join(names) or 'the label'} to a measured peak (see figure_inspect / plotted data) or remove the label"
        elif code == "text/unformatted-formula":
            do = f"write {', '.join(names) or 'the text'} in plain form (CDCl3, TiO2) or as mathtext {it.evidence.get('suggested') if isinstance(it.evidence, dict) else ''}"
        elif code == "text/too-small":
            do = f"remove \"fontsize\" from {', '.join(names) or 'the text'} (journal size is the default)"
        elif code == "convention/x-not-reversed":
            do = "delete \"xlim\" or write it high -> low"
        else:
            do = (it.fixes or ["see the diagnostic"])[0]
        default_field = {"axis/xlim-beyond-data": "xlim", "axis/au-ticks": "show_y_ticks / ylim", "convention/x-not-reversed": "xlim",
                         "axis/nmr-label": "xlabel", "convention/axis-label-missing": "xlabel / ylabel",
                         "convention/mixed-units": "series[].transforms",
                         "data/marker-at-edge": "ylim / xlim", "data/peak-at-edge": "series[].transforms crop / xlim",
                         "axis/reference-outside": "series[].transforms crop / xlim", "annotation/nmr-peak-unlabelled": "peak_labels",
                         "annotation/reference-unlabelled": "peak_labels", "data/error-column-unused": "series[].yerr",
                         "errorbar/hidden": "series[].yerr_note", "figure/aspect-ratio": "height_mm"}.get(code)
        if not names and default_field and getattr(it, "panel_prefix", None) is not None:
            default_field = it.panel_prefix + default_field
        elif not names and default_field and spec.get("panels"):
            default_field = f"panels[?].{default_field} (the panel whose axis is named in the message)"
        hints.append({"code": code, "field": ", ".join(names) or default_field, "change": do})
    return hints


# ------------------------------------------------------------------ text view of the figure (for models without vision)

def _plain(t):
    s = re.sub(r"\$([^$]*)\$", lambda m: re.sub(r"\\mathrm\{([^}]*)\}", r"\1", m.group(1)).replace("\\", "").replace("{", "").replace("}", "").replace("_", "").replace("^", ""), t)
    return s.replace("\n", " / ")


def describe_layout(fig, results, sketch=True):
    """Plain-text description of where everything sits (mm from the bottom-left corner), the gaps
    between labels and between labels and data, plus a coarse character sketch."""
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    mm = 25.4 / fig.dpi
    W, H = fig.bbox.width, fig.bbox.height
    lines = [f"Figure {W * mm:.1f} x {H * mm:.1f} mm. Coordinates: mm from the bottom-left corner."]
    texts = []
    for res in results:
        ax = res["ax"]
        bb = ax.get_window_extent(r)
        name = f"panel {res['letter'] or res['id']}" if res["id"] else "axes"
        xl, yl = ax.get_xlim(), ax.get_ylim()
        lines.append(f"{name} ({res['type']}): plot area x {bb.x0 * mm:.1f}–{bb.x1 * mm:.1f}, y {bb.y0 * mm:.1f}–{bb.y1 * mm:.1f}; "
                     f"x axis {xl[0]:g} → {xl[1]:g} ({'high→low' if xl[0] > xl[1] else 'low→high'}) '{_plain(ax.get_xlabel() or (res['rax'].get_xlabel() if res['rax'] else ''))}', "
                     f"y '{_plain(ax.get_ylabel())}'{'' if ax.get_yticks().size else ' (no tick numbers)'}; "
                     f"{len(res['series_out'])} series: " + ", ".join(f"{_plain(s['label'])} [{s['color']}]" for s in res["series_out"]))
        if res.get("fit"):
            q = res["fit"]["quality"]
            lines.append(f"  fit: {len(res['fit']['components'])} components, {res['fit']['background']['method']} background, "
                         f"reduced chi2 {q['chi2_reduced']:.3g}, R2 {q['r2']:.5f}" + (", residual strip below" if res["rax"] is not None else ""))
        pts = _line_points(ax, r)
        for a in res["annotations"]:
            a["_ax"] = ax
        for t in ax.texts + [c for c in ax.get_children() if isinstance(c, matplotlib.text.Annotation)]:
            if t.get_visible() and t.get_text().strip():
                texts.append((t, res, pts))
        leg = ax.get_legend()
        if leg is not None:
            lb = leg.get_window_extent(r)
            hit = int(np.sum((pts[:, 0] > lb.x0) & (pts[:, 0] < lb.x1) & (pts[:, 1] > lb.y0) & (pts[:, 1] < lb.y1))) if pts.size else 0
            lines.append(f"  legend box x {lb.x0 * mm:.1f}–{lb.x1 * mm:.1f}, y {lb.y0 * mm:.1f}–{lb.y1 * mm:.1f}: "
                         + "; ".join(_plain(t.get_text()) for t in leg.get_texts())
                         + (f" — covers {hit} data points" if hit else " — clear of data"))
    seen = set()
    uniq = []
    for t, res, pts in texts:
        if id(t) in seen:
            continue
        seen.add(id(t)); uniq.append((t, res, pts))
    boxes = [(t, t.get_window_extent(r), res, pts) for t, res, pts in uniq]
    lines.append("Labels inside the plots (top → bottom):")
    for k, (t, bb, res, pts) in enumerate(sorted(boxes, key=lambda b: -b[1].y1)):
        others = [o for o in boxes if o[0] is not t]
        def gap(o):
            dx = max(o.x0 - bb.x1, bb.x0 - o.x1, 0); dy = max(o.y0 - bb.y1, bb.y0 - o.y1, 0)
            return math.hypot(dx, dy) * mm
        ng = min(((gap(o[1]), _plain(o[0].get_text())) for o in others), default=(None, None))
        inside = int(np.sum((pts[:, 0] > bb.x0) & (pts[:, 0] < bb.x1) & (pts[:, 1] > bb.y0) & (pts[:, 1] < bb.y1))) if pts.size else 0
        what = ""
        gid = t.get_gid() or ""
        if gid.startswith("pfdsh:peak_label"):
            kk = int(gid[len("pfdsh:peak_label"):])
            a = res["annotations"][kk]
            what = f"peak label on {a['series']} at x={a['x_peak']:g}" + (f" (placed {a['placed']['ha']}, dy {a['placed']['dy']})" if a.get("placed") else "")
        elif gid == "pfdsh:panel-letter":
            what = "panel letter"
        lines.append(f"  [{k + 1}] '{_plain(t.get_text())}' {t.get_fontsize():.1f} pt, x {bb.x0 * mm:.1f}–{bb.x1 * mm:.1f}, y {bb.y0 * mm:.1f}–{bb.y1 * mm:.1f}"
                     + (f"; {what}" if what else "")
                     + (f"; nearest label '{ng[1]}' {ng[0]:.1f} mm" if ng[0] is not None else "")
                     + (f"; OVERLAPS {inside} data points" if inside and gid != "pfdsh:panel-letter" else ""))
    if sketch:
        lines.append("Sketch (each character ≈ {:.1f} mm; '.' data, '|' reference ticks, digits = labels above, # = frame):".format(W * mm / 78))
        lines.extend(_sketch(fig, r, results, [b for b in sorted(boxes, key=lambda b: -b[1].y1)]))
    return lines


def _sketch(fig, r, results, boxes, cols=78):
    W, H = fig.bbox.width, fig.bbox.height
    rows = max(10, int(round(cols * H / W * 0.5)))
    grid = [[" "] * cols for _ in range(rows)]

    def cell(x, y):
        c = int(x / W * cols); rr = rows - 1 - int(y / H * rows)
        return min(max(rr, 0), rows - 1), min(max(c, 0), cols - 1)
    for res in results:
        for axx in [res["ax"]] + ([res["rax"]] if res["rax"] is not None else []):
            bb = axx.get_window_extent(r)
            r0, c0 = cell(bb.x0, bb.y1); r1, c1 = cell(bb.x1 - 1, bb.y0)
            for c in range(c0, c1 + 1):
                grid[r0][c] = "#"; grid[r1][c] = "#"
            for rr in range(r0, r1 + 1):
                grid[rr][c0] = "#"; grid[rr][c1] = "#"
            for ln in axx.get_lines():
                if not ln.get_visible():
                    continue
                xy = np.column_stack([np.asarray(ln.get_xdata(), float), np.asarray(ln.get_ydata(), float)])
                if xy.size == 0:
                    continue
                d = axx.transData.transform(xy)
                d = d[np.isfinite(d).all(axis=1)]
                d = d[(d[:, 0] >= bb.x0) & (d[:, 0] <= bb.x1)]
                if not d.size:
                    continue
                d[:, 1] = np.clip(d[:, 1], bb.y0, bb.y1)
                cs = np.minimum((d[:, 0] / W * cols).astype(int), cols - 1)
                solid = ln.get_linestyle() not in ("None", "", " ")
                for c in np.unique(cs):
                    ys = d[cs == c, 1]
                    r_top, _ = cell(0, ys.max()); r_bot, _ = cell(0, ys.min())
                    span = range(r_top, r_bot + 1) if solid else sorted({cell(0, y)[0] for y in ys})
                    for rr in span:
                        if grid[rr][c] == " ":
                            grid[rr][c] = "."
            for coll in axx.collections:
                try:
                    for path in coll.get_paths():
                        v = coll.get_transform().transform(path.vertices)
                        if len(v) == 2:
                            for y in np.linspace(v[0][1], v[1][1], 3):
                                rr, c = cell(v[0][0], y)
                                grid[rr][c] = "|"
                except Exception:  # noqa: BLE001
                    pass
    for k, (t, bb, _res, _pts) in enumerate(boxes):
        ch = str(k + 1) if k < 9 else chr(ord("a") + k - 9)
        r0, c0 = cell(bb.x0, bb.y1); r1, c1 = cell(bb.x1, bb.y0)
        for rr in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                grid[rr][c] = ch
    return ["  " + "".join(row).rstrip() for row in grid]


# ------------------------------------------------------------------ render / check / trace

def _issues_summary(issues):
    issues = pf.sort_issues(issues)
    errors = sum(1 for i in issues if i.severity == "error")
    return {"passed": errors == 0, "errors": errors, "warnings": len(issues) - errors,
            "repair_rules": pf.REPAIR_RULES, "issues": [i.to_dict() for i in issues]}


def _vendor_lib(out_dir):
    lib = os.path.join(out_dir, "_lib")
    os.makedirs(lib, exist_ok=True)
    for f in ("paperfig.py", "figcore.py", "xpsfit.py", "xlsxio.py"):
        src = os.path.join(HERE, f); dst = os.path.join(lib, f)
        if not os.path.exists(dst) or sha256_file(src) != sha256_file(dst):
            shutil.copyfile(src, dst)
    return lib


SCRIPT_TMPL = '''"""Reproducible figure script generated by {plugin} {version}.

Re-run:  python {name}.py        (needs numpy + matplotlib; library copies in ./_lib)
It re-reads the raw files named in the spec, applies the same transformations (and fits),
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
            "matplotlib": matplotlib.__version__, "pillow": PIL.__version__,
            "openpyxl": xlsxio.openpyxl_version()}


def _all_issues(fig, spec, results):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        layout = pf.check_layout(fig)
    conv = []
    for res in results:
        conv += convention_issues(fig, res["ax"], res["spec"], res["series_out"], res["annotations"], res["prefix"])
        for it in data_issues(fig, res["ax"], res["spec"], res["series_out"], res["annotations"]):
            it.panel_prefix = res["prefix"]
            conv.append(it)
    conv += figure_issues(fig, spec, results)
    conv += aspect_issues(fig, spec)
    # the text/unformatted-formula check scans the whole figure once
    seen, uniq = set(), []
    for i in conv:
        k = (i.code, str(i.subject), str(i))
        if k not in seen:
            seen.add(k); uniq.append(i)
    return list(layout) + uniq, buf.getvalue()


def _panel_axes_record(res):
    ax = res["ax"]
    return {"xlabel": ax.get_xlabel() or (res["rax"].get_xlabel() if res["rax"] is not None else ""),
            "ylabel": ax.get_ylabel(),
            "xlim": [float(v) for v in ax.get_xlim()], "ylim": [float(v) for v in ax.get_ylim()],
            "x_reversed": bool(ax.xaxis_inverted()), "shared": res.get("shared", [])}


def _fit_record_for_prov(f):
    if not f:
        return None
    out = {k: v for k, v in f.items()}
    return out


def render(spec: dict, workspace: str, out_dir: str | None = None, write_script: bool = True) -> dict:
    workspace = os.path.abspath(workspace)
    out_dir = os.path.abspath(out_dir or os.path.join(workspace, "figures"))
    os.makedirs(out_dir, exist_ok=True)
    errs = validate_spec(spec)
    if errs:
        return {"status": "invalid-spec", "errors": errs}
    name = spec["name"]
    stem = os.path.join(out_dir, name)
    spec_path = stem + ".spec.json"
    # build first: a spec that cannot even be drawn must not overwrite the saved spec of an existing figure
    fig, results, size = build_figure(spec, workspace)
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, indent=2, ensure_ascii=False)
    try:
        all_issues, log = _all_issues(fig, spec, results)
        summary = _issues_summary(all_issues)
        hints = spec_hints(pf.sort_issues(all_issues), spec, results)
        with open(stem + ".check.json", "w", encoding="utf-8") as fh:
            json.dump({"figure": name, "checked_at": now_iso(), **summary, "spec_changes": hints}, fh, indent=2, ensure_ascii=False)
        outputs = {}
        blocked = None
        buf = io.StringIO()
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
        plotted = {"figure": name, "series": {}, "fits": {}}
        all_series = []
        for res in results:
            for s in res["series_out"]:
                line = s.pop("_line")
                yerr = s.pop("_yerr", None)
                s.pop("_unused_err", None); s.pop("_yerr_note", None)
                xd = np.asarray(line.get_xdata(), float); yd = np.asarray(line.get_ydata(), float)
                plotted["series"][s["key"]] = {"x": xd.tolist(), "y": yd.tolist(), **({"yerr": np.asarray(yerr).tolist()} if yerr is not None else {})}
                s["plotted"] = {"n": int(xd.size), "x_range": _rng(xd), "y_range": _rng(yd),
                                "arrays_sha256": sha256_arrays(xd, yd, *([yerr] if yerr is not None else []))}
                s["source"].pop("abs_path", None)
                all_series.append(s)
            if res["fit"]:
                fa = res["fit_arrays"]
                plotted["fits"][res["fit"]["series_key"]] = {
                    "x": fa["x"].tolist(), "background": fa["background"].tolist(), "envelope": fa["envelope"].tolist(),
                    "residual": fa["residual"].tolist(), "components": {k: v.tolist() for k, v in fa["components"].items()}}
                res["fit"]["arrays_sha256"] = sha256_arrays(fa["background"], fa["envelope"], *fa["components"].values())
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
            "schema": PROV_SCHEMA, "figure": name,
            "type": "composite" if size["composite"] else spec.get("type", "line"),
            "created": now_iso(), "status": "blocked" if blocked else "exported",
            "generator": {"plugin": PLUGIN, "version": VERSION, "paperfig_source": PAPERFIG_SOURCE, **_versions()},
            "workspace_hint": "paths are relative to the DSH session working directory",
            "size_mm": [round(size["width_mm"], 2), round(size["height_mm"], 2)], "journal": size["journal"],
            "outputs": outputs, "series": all_series,
            "check": {k: summary[k] for k in ("passed", "errors", "warnings")},
        }
        for a in (a for res in results for a in res["annotations"]):
            a.pop("_ax", None)
        if size["composite"]:
            prov["panel_label_style"] = size["panel_label_style"]
            prov["layout"] = spec.get("layout") or [[res["id"] for res in results]]
            prov["panels"] = [{"id": res["id"], "letter": res["letter"], "type": res["type"],
                               "axes": _panel_axes_record(res),
                               "series": [s["key"] for s in res["series_out"]],
                               "sources": sorted({s["source"]["path"] for s in res["series_out"]}),
                               "reference_marks": res["refs"], "peak_labels": res["annotations"],
                               "fit": _fit_record_for_prov(res["fit"])} for res in results]
        else:
            res = results[0]
            prov["axes"] = _panel_axes_record(res)
            prov["reference_marks"] = res["refs"]
            prov["peak_labels"] = res["annotations"]
            if res["fit"]:
                prov["fit"] = _fit_record_for_prov(res["fit"])
        with open(stem + ".provenance.json", "w", encoding="utf-8") as fh:
            json.dump(prov, fh, indent=2, ensure_ascii=False, default=float)
        tp = stem + ".trace.json"
        if os.path.exists(tp):
            os.remove(tp)      # an old trace result does not describe the new figure
        issues_sorted = summary["issues"]
        return {"status": prov["status"], "figure": name, "blocked_reason": blocked,
                "outputs": {k: v["path"] for k, v in outputs.items()},
                "provenance": rel(stem + ".provenance.json", workspace),
                "check": {k: summary[k] for k in ("passed", "errors", "warnings")},
                "issues": [f"[{i['severity']} {i['code']}] {i['message']}" for i in issues_sorted][:12],
                "spec_changes": hints,
                "fits": [_fit_summary(res["fit"], res) for res in results if res["fit"]],
                "panels": [res["letter"] for res in results] if size["composite"] else None,
                "log": (log + buf.getvalue())[-2000:]}
    finally:
        plt.close(fig)


def _fit_summary(f, res=None):
    comps = []
    for c in f["components"]:
        comps.append(f"{c['id']}: E = {c['center']['value']:.3f} ± {c['center']['sigma']:.3f} eV, FWHM = {c['fwhm']['value']:.3f} ± {c['fwhm']['sigma']:.3f} eV, "
                     f"area {c['area_percent']:.1f} %" + (" (constrained)" if any("constraint" in c[p] for p in ("center", "area", "fwhm")) else ""))
    q = f["quality"]
    return {"panel": (res or {}).get("letter"), "series": f["series"], "background": f["background"]["method"],
            "lineshape": f"{f['lineshape']['name']}({f['lineshape']['lorentzian_percent']:g})",
            "components": comps, "chi2_reduced": round(q["chi2_reduced"], 4), "r2": round(q["r2"], 6),
            "converged": q["converged"], "constraints": f["constraints"]}


def check(spec: dict, workspace: str, sketch: bool = True) -> dict:
    fig, results, size = build_figure(spec, workspace)
    try:
        all_issues, _ = _all_issues(fig, spec, results)
        summary = _issues_summary(all_issues)
        summary["spec_changes"] = spec_hints(pf.sort_issues(all_issues), spec, results)
        try:
            inv = pf.text_inventory(fig)
        except Exception:      # noqa: BLE001
            inv = []
        summary["text_inventory"] = inv
        summary["layout"] = describe_layout(fig, results, sketch=sketch)
        summary["fits"] = [_fit_summary(res["fit"], res) for res in results if res["fit"]]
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


def _prov_panels(prov):
    """[(panel id, peak_labels, fit)] for single and composite records."""
    if prov.get("panels"):
        return [(p["id"], p.get("peak_labels", []), p.get("fit")) for p in prov["panels"]]
    return [(None, prov.get("peak_labels", []), prov.get("fit"))]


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
        sid = s.get("key", s["id"])
        src = _resolve_path(s["source"]["path"], workspace)
        if not os.path.exists(src):
            add("raw_present", False, series=sid, path=s["source"]["path"]); continue
        h = sha256_file(src)
        same = h == s["source"]["sha256"]
        stale |= not same
        add("raw_sha256", same, series=sid, path=s["source"]["path"],
            detail=None if same else "raw file differs from the one the figure was made from")
        parse = s["source"]["parse"]
        try:
            arr = strict_reload(src, parse)
        except Exception as exc:  # noqa: BLE001
            add("raw_reparse", False, series=sid, detail=str(exc)); continue
        extra = {}
        if parse.get("format") == "xlsx":
            extra = {"sheet": parse["sheet"], "cell_range": parse["cell_range"],
                     "reader_render": parse.get("reader"),
                     "reader_trace": xlsxio.strict_read(src, parse)[1]}
        add("raw_reparse", arr.shape[0] == parse["n_rows"], series=sid,
            rows=int(arr.shape[0]), expected=parse["n_rows"], **extra)
        if parse.get("header_line") and parse.get("format") != "xlsx":
            text = open(src, "rb").read().decode(parse["encoding"]).splitlines()
            hl = text[parse["header_line"] - 1]
            add("column_names", s["x"]["column"] in hl and s["y"]["column"] in hl, series=sid,
                header_line=parse["header_line"])
        elif parse.get("format") == "xlsx" and parse.get("header_row"):
            _rows, _rd, header = xlsxio.strict_read(src, parse)
            hdr = " | ".join(header)
            want = [split_unit(s["x"]["column"])[0], split_unit(s["y"]["column"])[0]]
            add("column_names", all(w in hdr for w in want), series=sid, header_row=parse["header_row"], header=hdr)
        n = arr.shape[0]
        mask = np.ones(n, bool)
        w = s["rows"].get("where")
        if w:
            ci = parse["columns"].index(w["column"])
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
        if s.get("yerr"):
            yrecs = [r for r in s["transforms"] if r["op"] in ("crop", "downsample") or (r["op"] in ("scale", "divide", "convert") and r.get("axis") == "y")
                     or (r.get("axis") == "x" and r["op"] in ("scale", "divide", "convert", "shift", "negate"))]
            _, ye, _ = replay_transforms(arr[idx, s["x"]["index"]], arr[idx, s["yerr"]["index"]], yrecs)
            oke, de = _close(np.abs(ye), p.get("yerr", []))
            add("yerr_match", oke, series=sid, max_abs_dyerr=de)
        hok = sha256_arrays(p["x"], p["y"], *([p["yerr"]] if "yerr" in p else [])) == s["plotted"]["arrays_sha256"]
        add("plotted_hash", hok, series=sid, detail=None if hok else "plotted arrays edited after rendering")
        lm = s.get("landmarks", {})
        if lm.get("plotted_argmax_x") is not None:
            raw_x = float(arr[idx, s["x"]["index"]][int(np.nanargmax(arr[idx, s["y"]["index"]]))])
            add("peak_position", math.isclose(raw_x, lm["raw_argmax_x"], rel_tol=1e-9, abs_tol=1e-12), series=sid,
                raw_argmax_x=raw_x, plotted_argmax_x=lm["plotted_argmax_x"],
                note="x of the strongest raw point; compare with the plotted maximum (x transforms shift it on purpose)")
    for pid, labels, fitrec in _prov_panels(prov):
        for a in labels:
            key = a.get("series_key", a["series"])
            if key not in replayed:
                continue
            x, y = replayed[key]
            idxs = np.nonzero(np.abs(x - a["x_requested"]) <= a["window"])[0]
            ok = idxs.size > 0 and math.isclose(float(x[int(idxs[np.nanargmax(y[idxs])])]), a["x_peak"], rel_tol=0, abs_tol=1e-9)
            add("peak_label_position", ok and a["is_local_max"], series=key, label=a["text"], x_peak=a["x_peak"],
                detail=None if ok and a["is_local_max"] else "label does not sit on a local maximum of the raw data")
        if fitrec:
            key = fitrec.get("series_key", fitrec["series"])
            if key not in replayed:
                add("fit_rerun", False, series=key, detail="fitted series could not be re-read"); continue
            x, y = replayed[key]
            try:
                rec2, arr2 = xpsfit.fit(x, y, fitrec["spec"])
            except Exception as exc:  # noqa: BLE001
                add("fit_rerun", False, series=key, detail=f"fit failed on the raw data: {exc}"); continue
            worst = 0.0
            mism = []
            for c1, c2 in zip(fitrec["components"], rec2["components"]):
                for par in ("center", "fwhm", "area"):
                    v1, v2 = c1[par]["value"], c2[par]["value"]
                    d = abs(v1 - v2) / max(abs(v1), 1e-12)
                    worst = max(worst, d)
                    if d > 1e-6:
                        mism.append(f"{c1['id']}.{par} {v1:.6g} vs {v2:.6g}")
            add("fit_parameters", not mism, series=key, panel=pid, max_rel_diff=worst,
                chi2_reduced=[fitrec["quality"]["chi2_reduced"], rec2["quality"]["chi2_reduced"]],
                detail=None if not mism else "re-running the recorded fit on the raw data gives different parameters: " + "; ".join(mism[:4]))
            pf_ = plotted.get("fits", {}).get(key)
            if pf_ is not None:
                oke, de = _close(arr2["envelope"], pf_["envelope"], rtol=1e-7, atol=1e-9)
                add("fit_envelope", oke, series=key, max_abs_diff=de,
                    detail=None if oke else "the drawn envelope is not the re-fitted envelope")
                h2 = sha256_arrays(pf_["background"], pf_["envelope"], *pf_["components"].values())
                add("fit_arrays_hash", h2 == fitrec.get("arrays_sha256"), series=key,
                    detail=None if h2 == fitrec.get("arrays_sha256") else "fit arrays edited after rendering")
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
    stale_ok = ("raw_sha256", "arrays_match", "transform_replay", "rerender_identical_png", "raw_reparse", "row_selection",
                "peak_position", "peak_label_position", "fit_parameters", "fit_envelope", "yerr_match", "fit_rerun")
    status = "pass" if not failed else ("stale" if stale and all(c["check"] in stale_ok for c in failed) else "fail")
    out = {"figure": name, "checked_at": now_iso(), "status": status,
           "provenance_created": prov.get("created"),
           "summary": f"{len(checks) - len(failed)}/{len(checks)} checks passed",
           "failed": [f"{c['check']}{' [' + c['series'] + ']' if 'series' in c else ''}: {c.get('detail') or ''}".strip() for c in failed],
           "checks": checks}
    with open(stem + ".trace.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False, default=float)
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
                     "panels": [p.get("letter") or p["id"] for p in prov.get("panels", [])] or None,
                     "fit": bool(prov.get("fit") or any(p.get("fit") for p in prov.get("panels", []))),
                     "sources": sorted({s["source"]["path"] + (f" [{s['source']['sheet']}]" if s["source"].get("sheet") else "") for s in prov.get("series", [])})})
    return rows


# ------------------------------------------------------------------ draft specs (figure_inspect)

_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def draft_specs(entries: list) -> list:
    """Ready-to-edit specs from figure_inspect results: one per group of files with the same type and columns."""
    groups = {}
    for e in entries:
        if e.get("error"):
            continue
        det = e["detected"]
        key = (det["type"], tuple(c["name"] for c in e["columns"]))
        groups.setdefault(key, []).append(e)
    out = []
    for (ftype, _cols), es in groups.items():
        det = es[0]["detected"]
        sug = det.get("suggested_columns", {})
        xcol = sug.get("x", es[0]["columns"][0]["name"])
        ycol = (sug.get("y") or [es[0]["columns"][1]["name"] if len(es[0]["columns"]) > 1 else xcol])[0]
        series, todo = [], []
        for e in es:
            stem = os.path.splitext(os.path.basename(e["file"]))[0] + (f"_{e['sheet']}" if e.get("sheet") else "")
            sid = _SAFE.sub("_", stem)[:40]
            md = e.get("metadata", {})
            label = md.get("Sample") or md.get("sample") or stem
            s = {"id": sid, "file": e["file"], "x": xcol, "y": ycol, "label": label}
            if e.get("sheet"):
                s["sheet"] = e["sheet"]
            errcols = [c["name"] for c in e["columns"] if is_error_column(c["name"]) and c["name"] not in (xcol, ycol)]
            if errcols:
                s["yerr"] = errcols[0]
                todo.append(f"{sid}: error bars from column {errcols[0]!r}; if they are smaller than the symbols the check asks for \"yerr_note\" (say so in the caption)")
            if ftype == "line" and e["parse"].get("n_rows", 999) <= 60:
                s["style"] = "line+markers"
            tr = []
            yunit = next((c["unit"] for c in e["columns"] if c["name"] == ycol), "")
            ymax = max(abs(c["min"] or 0) for c in e["columns"] if c["name"] == ycol) if e["columns"] else 0
            ymax = max(ymax, max(abs(c["max"] or 0) for c in e["columns"] if c["name"] == ycol))
            if ftype == "cv" and yunit in ("A",):
                tr.append({"op": "convert", "axis": "y", "to": "µA" if ymax < 1e-3 else "mA"})
            if ftype in ("xrd", "raman") and len(es) > 1:
                tr += [{"op": "baseline", "method": "min"}, {"op": "normalize", "method": "max"}]
            if tr:
                s["transforms"] = tr
            sel = det.get("suggested_columns", {}).get("select")
            if sel and ftype == "cv":
                vals = sel["values"]
                s["where"] = {"column": sel["column"], "equals": vals[1] if len(vals) > 1 else vals[0]}
                todo.append(f"{sid}: cycles present {vals}; the draft uses cycle {s['where']['equals']} — say which cycle in the caption")
            if ftype == "isotherm":
                xc = next((c for c in e["columns"] if c["name"] == xcol), None)
                if xc and xc.get("monotonic") == "decreasing":
                    s["branch"] = "desorption"
            series.append(s)
        base = _SAFE.sub("_", os.path.splitext(os.path.basename(es[0]["file"]))[0])[:30]
        spec = {"name": f"fig_{ftype}_{base}" if len(es) == 1 else f"fig_{ftype}_{len(es)}samples",
                "type": ftype, "journal": "wiley", "width": "single", "series": series}
        if ftype == "cv":
            todo.append("potential scale: if the user wants RHE/Fc+ etc., add a shift transform on x with value, unit and note (constant from the user or the file)")
            todo.append("area normalisation: add {\"op\":\"divide\",\"axis\":\"y\",\"value\":<area cm2>,\"unit\":\"mA cm-2\"} only if the area is known")
        if ftype in ("xrd", "raman", "nmr"):
            todo.append("reference lines: add \"reference\": [{\"label\", \"positions\", \"source\"}] only with numbers from a card/paper the user names")
            todo.append("peak labels: add \"peak_labels\": [{\"x\", \"text\"}] at measured maxima (placement is automatic)")
        if ftype == "xps":
            todo.append("peak fitting: add a \"fit\" block (background, lineshape, components with constraints) — see the spec reference in the skill")
            todo.append("crop to the core-level window with {\"op\":\"crop\",\"min\",\"max\"}")
        if det["confidence"] == "low":
            todo.insert(0, f"type detection is uncertain ({det['reasons']}); confirm the measurement type and columns with the user")
        out.append({"spec": spec, "todo": todo})
    return out
