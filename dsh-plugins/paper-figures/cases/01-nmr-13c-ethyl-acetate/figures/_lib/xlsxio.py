"""xlsxio — read numeric tables from .xlsx workbooks for the paper-figures plugin.

Two independent readers:

* ``read_openpyxl``  openpyxl (when installed), cached values (data_only=True);
* ``read_stdlib``    zipfile + xml.etree only (sheet XML, shared strings, inline strings, merged cells).

``load`` reads with openpyxl when available and falls back to the stdlib reader; ``strict_read``
(used by the trace-back check) deliberately uses the *other* reader when both exist, re-reading
only the recorded sheet and cell range.

``find_table`` turns a sheet grid into a table: the longest block of numeric rows with the same
columns (blank rows inside are skipped and recorded), the header row above it (merged header
cells are filled from their top-left cell), an optional units row between header and data
("(V)", "[mA]", "cm3/g"), and "key: value" metadata above.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import zipfile
import xml.etree.ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
XLSX_EXT = {".xlsx", ".xlsm"}
_NUM = re.compile(r"^\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?\s*$")


def col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch.upper()) - 64)
    return n


def split_ref(ref: str):
    m = re.fullmatch(r"\$?([A-Za-z]+)\$?(\d+)", ref)
    if not m:
        raise ValueError(f"bad cell reference {ref!r}")
    return int(m.group(2)), col_index(m.group(1))


def openpyxl_version():
    if os.environ.get("PAPERFIG_NO_OPENPYXL"):      # test switch: behave as if openpyxl were not installed
        return None
    try:
        import openpyxl
        return openpyxl.__version__
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ readers -> {sheets: [name], grids: {name: Grid}}

class Grid:
    """Sparse cell grid: cells[(row, col)] = float | str | bool (1-based), merged = ['A1:C1', ...]."""

    def __init__(self, name):
        self.name = name
        self.cells = {}
        self.merged = []
        self.max_row = 0
        self.max_col = 0

    def set(self, r, c, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return
        self.cells[(r, c)] = v
        self.max_row = max(self.max_row, r)
        self.max_col = max(self.max_col, c)

    def get(self, r, c):
        return self.cells.get((r, c))


def _norm(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, (_dt.datetime, _dt.date, _dt.time)):
        return v.isoformat()
    if v is None:
        return None
    return str(v)


def read_openpyxl(path):
    import warnings
    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    out = {"reader": f"openpyxl {openpyxl.__version__}", "sheets": [], "grids": {}}
    for ws in wb.worksheets:
        g = Grid(ws.title)
        for row in ws.iter_rows():
            for cell in row:
                if cell.value is not None:
                    g.set(cell.row, cell.column, _norm(cell.value))
        g.merged = [str(r) for r in ws.merged_cells.ranges]
        out["sheets"].append(ws.title)
        out["grids"][ws.title] = g
    wb.close()
    return out


def read_stdlib(path):
    out = {"reader": "stdlib zip+xml", "sheets": [], "grids": {}}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels.findall("pr:Relationship", NS)}
        for sh in wb.find("m:sheets", NS).findall("m:sheet", NS):
            name = sh.get("name")
            rid = sh.get(f"{{{NS['r']}}}id")
            t = target[rid]
            p = t.lstrip("/") if t.startswith("/") else "xl/" + t
            p = os.path.normpath(p).replace(os.sep, "/")
            g = Grid(name)
            root = ET.fromstring(z.read(p))
            data = root.find("m:sheetData", NS)
            for row in data.findall("m:row", NS) if data is not None else []:
                for c in row.findall("m:c", NS):
                    r_, col = split_ref(c.get("r"))
                    typ = c.get("t", "n")
                    v = c.find("m:v", NS)
                    if typ == "s":
                        val = shared[int(v.text)] if v is not None else None
                    elif typ == "inlineStr":
                        is_ = c.find("m:is", NS)
                        val = "".join(t.text or "" for t in is_.iter(f"{{{NS['m']}}}t")) if is_ is not None else None
                    elif typ in ("str", "e"):
                        val = v.text if v is not None else None
                    elif typ == "b":
                        val = (v.text == "1") if v is not None else None
                    else:
                        val = float(v.text) if v is not None and v.text not in (None, "") else None
                    g.set(r_, col, val)
            mc = root.find("m:mergeCells", NS)
            if mc is not None:
                g.merged = [m.get("ref") for m in mc.findall("m:mergeCell", NS)]
            out["sheets"].append(name)
            out["grids"][name] = g
    return out


def load(path):
    """Workbook -> {reader, sheets, grids}; openpyxl when importable, else stdlib."""
    if openpyxl_version():
        try:
            return read_openpyxl(path)
        except Exception:  # noqa: BLE001  (corrupt styles etc.: fall back)
            pass
    return read_stdlib(path)


# ------------------------------------------------------------------ table detection

def _is_num(v):
    return isinstance(v, float) or (isinstance(v, str) and bool(_NUM.match(v)))


def _num(v):
    return float(v) if isinstance(v, float) else float(v.strip())


def _merged_value(g, r, c):
    v = g.get(r, c)
    if v is not None:
        return v
    for ref in g.merged:
        a, _, b = ref.partition(":")
        r0, c0 = split_ref(a)
        r1, c1 = split_ref(b or a)
        if r0 <= r <= r1 and c0 <= c <= c1:
            return g.get(r0, c0)
    return None


_UNITISH = re.compile(r"^\s*[\(\[].*[\)\]]\s*$")


def find_table(g: Grid):
    """Locate the main numeric table of a sheet. Returns a dict or None."""
    rows = {}
    for (r, c), v in g.cells.items():
        rows.setdefault(r, {})[c] = v
    best = None
    cur = None
    for r in range(1, g.max_row + 2):
        cells = rows.get(r, {})
        if not cells:
            if cur is not None:
                cur["blank"].append(r)
            continue
        cols = tuple(sorted(cells))
        numeric = all(_is_num(v) for v in cells.values())
        if numeric and cur is not None and cols == cur["cols"]:
            cur["rows"].append(r)
            continue
        if cur is not None:
            if best is None or len(cur["rows"]) > len(best["rows"]):
                best = cur
            cur = None
        if numeric:
            cur = {"cols": cols, "rows": [r], "blank": []}
    if cur is not None and (best is None or len(cur["rows"]) > len(best["rows"])):
        best = cur
    if not best or len(best["rows"]) < 3:
        return None
    data_rows = best["rows"]
    blank = [b for b in best["blank"] if data_rows[0] < b < data_rows[-1]]
    cols = list(best["cols"])

    def text_row(r):
        vals = [_merged_value(g, r, c) for c in cols]
        if all(v is None for v in vals) or any(v is not None and _is_num(v) for v in vals):
            return None
        return vals

    header_row, units_row, names, units = None, None, None, [""] * len(cols)
    r = data_rows[0] - 1
    while r >= 1 and not rows.get(r):
        r -= 1
    first = text_row(r) if r >= 1 else None
    if first is not None:
        above = r - 1
        while above >= 1 and not rows.get(above):
            above -= 1
        second = text_row(above) if above >= 1 else None
        unitish = all(v is None or _UNITISH.match(str(v)) or (len(str(v)) <= 12 and " " not in str(v).strip())
                      for v in first)
        if second is not None and unitish and any(_UNITISH.match(str(v)) for v in first if v is not None):
            header_row, units_row = above, r
            names = [str(v).strip() if v is not None else f"col{k + 1}" for k, v in enumerate(second)]
            units = [str(v).strip().strip("()[]").strip() if v is not None else "" for v in first]
        else:
            header_row = r
            names = [str(v).strip() if v is not None else f"col{k + 1}" for k, v in enumerate(first)]
    if names is None:
        names = [f"col{k + 1}" for k in range(len(cols))]
    columns = [f"{n} ({u})" if u and not re.search(r"[\(\[].*[\)\]]\s*$", n) else n for n, u in zip(names, units)]
    meta = {}
    top = (header_row or data_rows[0]) - 1
    for rr in range(1, top + 1):
        cells = rows.get(rr, {})
        if not cells:
            continue
        vals = [cells[c] for c in sorted(cells)]
        if len(vals) >= 2 and isinstance(vals[0], str):
            meta[vals[0].strip().rstrip(":")] = " ".join(str(v) for v in vals[1:])
        elif len(vals) == 1 and isinstance(vals[0], str):
            m = re.match(r"^\s*([^:=]{1,60}?)\s*[:=]\s*(.+)$", vals[0])
            if m:
                meta[m.group(1).strip()] = m.group(2).strip()
            elif "title" not in meta:
                meta["title"] = vals[0].strip()
    data = [[_num(rows[r][c]) for c in cols] for r in data_rows]
    letters = [col_letter(c) for c in cols]
    return {"columns": columns, "data": data, "header_row": header_row, "units_row": units_row,
            "first_data_row": data_rows[0], "last_data_row": data_rows[-1], "data_rows": len(data_rows),
            "blank_rows_skipped": blank, "column_letters": letters,
            "cell_range": f"{letters[0]}{data_rows[0]}:{letters[-1]}{data_rows[-1]}",
            "merged_cells": [m for m in g.merged], "meta": meta}


def sheet_tables(path, sheet=None):
    """[(sheet_name, sheet_index, table_or_None)] for every sheet (or the selected one), plus the reader name."""
    wb = load(path)
    out = []
    for i, name in enumerate(wb["sheets"]):
        if sheet is not None and not (sheet == name or (isinstance(sheet, int) and sheet == i)
                                      or (isinstance(sheet, str) and sheet.isdigit() and int(sheet) == i)):
            continue
        out.append((name, i, find_table(wb["grids"][name])))
    if sheet is not None and not out:
        raise ValueError(f"no sheet {sheet!r}; sheets are {wb['sheets']}")
    return out, wb["reader"], wb["sheets"]


def strict_read(path, parse):
    """Trace-back re-read: the *other* reader when both exist, only the recorded sheet/range."""
    used = parse.get("reader", "")
    if used.startswith("openpyxl"):
        wb, reader = read_stdlib(path), "stdlib zip+xml"
    elif openpyxl_version():
        wb, reader = read_openpyxl(path), f"openpyxl {openpyxl_version()}"
    else:
        wb, reader = read_stdlib(path), "stdlib zip+xml (openpyxl not installed: same reader as rendering)"
    g = wb["grids"].get(parse["sheet"])
    if g is None:
        raise ValueError(f"sheet {parse['sheet']!r} no longer in the workbook ({wb['sheets']})")
    cols = [col_index(c) for c in parse["column_letters"]]
    blank = set(parse.get("blank_rows_skipped", []))
    rows = []
    for r in range(parse["first_data_row"], parse["last_data_row"] + 1):
        vals = [g.get(r, c) for c in cols]
        if r in blank:
            if any(v is not None for v in vals):
                raise ValueError(f"row {r} was blank when the figure was made and now has values")
            continue
        if any(v is None or not _is_num(v) for v in vals):
            raise ValueError(f"row {r} in {parse['cell_range']} is not numeric any more: {vals}")
        rows.append([_num(v) for v in vals])
    header = []
    if parse.get("header_row"):
        header = [str(_merged_value(g, parse["header_row"], c) or "") for c in cols]
        if parse.get("units_row"):
            header = [h + " " + str(_merged_value(g, parse["units_row"], c) or "") for h, c in zip(header, cols)]
    return rows, reader, header
