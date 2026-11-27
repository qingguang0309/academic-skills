#!/usr/bin/env python3
"""figtool — JSON command line used by the DSH tools (and usable on its own).

    python figtool.py env
    python figtool.py inspect  <file-or-dir> [--workspace W]
    python figtool.py render   <spec.json | -> [--workspace W] [--out-dir figures]
    python figtool.py check    <spec.json | figure-name> [--workspace W] [--no-sketch]
    python figtool.py trace    <figure-name> [--workspace W] [--no-reproduce]
    python figtool.py show     <figure-name> [--workspace W]
    python figtool.py list     [--workspace W]

Every command prints exactly one JSON object on stdout: {"ok": true, ...} or
{"ok": false, "error": "..."}; human-readable noise goes to stderr.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback


def _emit(obj, code=0):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
    sys.exit(code)


def _env():
    info = {"python": sys.executable, "version": sys.version.split()[0]}
    missing = []
    for mod in ("numpy", "matplotlib", "PIL"):
        try:
            m = __import__(mod)
            info[mod] = getattr(m, "__version__", "?")
        except Exception as exc:  # noqa: BLE001
            missing.append(mod)
            info[mod] = f"missing ({exc.__class__.__name__})"
    if not missing:
        from matplotlib import font_manager as fm
        try:
            info["arial"] = os.path.basename(fm.findfont("Arial", fallback_to_default=False))
        except Exception:  # noqa: BLE001
            info["arial"] = "not installed (falls back to Liberation Sans / DejaVu Sans; font/fallback warning)"
    try:
        import openpyxl
        info["openpyxl"] = openpyxl.__version__
    except Exception:  # noqa: BLE001
        info["openpyxl"] = "not installed (optional: .xlsx is read with the built-in zip+xml reader)"
    info["missing"] = missing
    return info


def _spec_from(arg, workspace, out_dir):
    if arg == "-":
        return json.loads(sys.stdin.read())
    p = arg if os.path.isabs(arg) else os.path.join(workspace, arg)
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    # a figure name: use its saved spec
    cand = os.path.join(out_dir, arg + ".spec.json")
    if os.path.exists(cand):
        return json.load(open(cand, encoding="utf-8"))
    raise FileNotFoundError(f"no spec file or figure named {arg!r} (looked for {p} and {cand})")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="figtool")
    ap.add_argument("command", choices=["env", "inspect", "render", "check", "trace", "show", "list"])
    ap.add_argument("target", nargs="?")
    ap.add_argument("--workspace", default=os.getcwd())
    ap.add_argument("--out-dir", default="figures")
    ap.add_argument("--no-reproduce", action="store_true")
    ap.add_argument("--no-sketch", action="store_true")
    a = ap.parse_args(argv)
    ws = os.path.abspath(a.workspace)
    out_dir = a.out_dir if os.path.isabs(a.out_dir) else os.path.join(ws, a.out_dir)

    if a.command == "env":
        info = _env()
        _emit({"ok": not info["missing"], **info,
               **({"error": "missing Python packages: " + ", ".join(info["missing"]) +
                   f". Install with: {sys.executable} -m pip install numpy matplotlib pillow"} if info["missing"] else {})})
    real_stdout = sys.stdout
    sys.stdout = sys.stderr          # anything printed by libraries goes to stderr
    try:
        import figcore as fc
        if a.command == "inspect":
            if not a.target:
                raise ValueError("inspect needs a file or directory")
            p = a.target if os.path.isabs(a.target) else os.path.join(ws, a.target)
            files = []
            if os.path.isdir(p):
                for root, dirs, fs in os.walk(p):
                    dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("figures", "_lib", "node_modules")]
                    files += [os.path.join(root, f) for f in sorted(fs) if os.path.splitext(f)[1].lower() in fc.DATA_EXT]
                    if len(files) > 40:
                        break
            else:
                files = [p]
            results = []
            for f in files[:40]:
                try:
                    results.extend(fc.inspect_path(f, ws))
                except Exception as exc:  # noqa: BLE001
                    results.append({"file": fc.rel(f, ws), "error": str(exc)})
            res = {"ok": True, "files": results, "truncated": len(files) > 40,
                   "draft_specs": fc.draft_specs(results)}
        elif a.command == "render":
            spec = _spec_from(a.target, ws, out_dir)
            r = fc.render(spec, ws, out_dir=out_dir)
            res = {"ok": r.get("status") == "exported", **r}
            if r.get("status") == "invalid-spec":
                res["error"] = "; ".join(r["errors"])
            elif r.get("status") == "blocked":
                res["error"] = r["blocked_reason"]
        elif a.command == "check":
            spec = _spec_from(a.target, ws, out_dir)
            r = fc.check(spec, ws, sketch=not a.no_sketch)
            res = {"ok": True, **r}
        elif a.command == "trace":
            r = fc.trace(a.target, ws, out_dir=out_dir, reproduce=not a.no_reproduce)
            res = {"ok": r.get("status") == "pass", **r}
            if r.get("error"):
                res["error"] = r["error"]
        elif a.command == "show":
            p = os.path.join(out_dir, a.target + ".provenance.json")
            prov = json.load(open(p, encoding="utf-8"))
            tp = os.path.join(out_dir, a.target + ".trace.json")
            res = {"ok": True, "provenance": prov,
                   "trace": json.load(open(tp, encoding="utf-8")) if os.path.exists(tp) else None}
        else:
            res = {"ok": True, "figures": fc.list_figures(ws, out_dir)}
    except Exception as exc:  # noqa: BLE001
        sys.stdout = real_stdout
        traceback.print_exc(file=sys.stderr)
        out = {"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}
        if getattr(exc, "field", None) or getattr(exc, "fix", None):
            out.update({"status": "invalid-spec", "field": exc.field, "fix": exc.fix})
        _emit(out, 1)
    sys.stdout = real_stdout
    _emit(res, 0)


if __name__ == "__main__":
    main()
