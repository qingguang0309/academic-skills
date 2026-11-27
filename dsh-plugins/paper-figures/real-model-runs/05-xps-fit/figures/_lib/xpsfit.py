"""xpsfit — XPS peak fitting for the paper-figures plugin (numpy only, no scipy).

* backgrounds: iterative Shirley (Shirley 1972; Proctor & Sherwood 1982 iteration) and linear,
  both anchored on the mean of ``end_points`` points at each end of the fit window;
* line shapes, CasaXPS notation, m = Lorentzian percentage:
    GL(m)  product form  exp(-4 ln2 (1-m/100) t^2) / (1 + 4 (m/100) t^2),   t = (x - E)/F
    SGL(m) sum form      (1-m/100) exp(-4 ln2 t^2) + (m/100) / (1 + 4 t^2)   (pseudo-Voigt)
  components are parametrised by centre E, FWHM F and *area* (infinite integral), so area ratios
  can be constrained directly;
* constraints per parameter: free number, {"value", "fixed": true}, {"value", "min", "max"},
  {"ref": id, "offset": d} (centre), {"ref": id, "ratio": r} (area, fwhm);
* least squares: Levenberg-Marquardt with a forward-difference Jacobian and box bounds;
  weights 1/sqrt(counts) for counting data (Poisson), otherwise unweighted;
* uncertainties: covariance (J^T W J)^-1 scaled by the reduced chi-square (curve_fit's
  absolute_sigma=False convention), propagated linearly to constrained parameters.

Everything is deterministic: the same data and spec give bit-identical parameters, which the
trace-back check relies on.
"""
from __future__ import annotations

import math

import numpy as np

LN2 = math.log(2.0)
_UNIT_AREA_CACHE: dict = {}


# ------------------------------------------------------------------ line shapes

def shape(x, centre, fwhm, mix, kind="GL"):
    """Unit-height line shape. mix = Lorentzian percentage (GL(30) -> 30)."""
    t = (np.asarray(x, float) - centre) / fwhm
    m = mix / 100.0
    if kind == "GL":
        return np.exp(-4.0 * LN2 * (1.0 - m) * t * t) / (1.0 + 4.0 * m * t * t)
    if kind == "SGL":
        return (1.0 - m) * np.exp(-4.0 * LN2 * t * t) + m / (1.0 + 4.0 * t * t)
    raise ValueError(f"unknown line shape {kind!r} (use 'GL' or 'SGL')")


def unit_area(mix, kind="GL"):
    """Area of the unit-height, unit-FWHM shape (multiply by height * FWHM)."""
    key = (round(float(mix), 9), kind)
    if key not in _UNIT_AREA_CACHE:
        m = mix / 100.0
        if kind == "SGL":
            a = (1.0 - m) * math.sqrt(math.pi / (4.0 * LN2)) + m * math.pi / 2.0
        else:
            if m >= 1.0:
                a = math.pi / 2.0
            else:
                t = np.linspace(-60.0, 60.0, 1_200_001)
                a = float(np.trapezoid(shape(t, 0.0, 1.0, mix, "GL"), t))
        _UNIT_AREA_CACHE[key] = a
    return _UNIT_AREA_CACHE[key]


# ------------------------------------------------------------------ backgrounds

def _ends(x, y, n):
    order = np.argsort(x)
    xs, ys = x[order], y[order]
    n = max(1, min(int(n), xs.size // 4))
    return order, xs, ys, float(np.mean(ys[:n])), float(np.mean(ys[-n:])), n


def shirley(x, y, end_points=5, max_iter=100, tol=1e-7):
    """Iterative Shirley background. Low-BE end intensity I_L, high-BE end I_H:
    B(E) = I_L + (I_H - I_L) * A(E) / A_total, A(E) = integral of (y - B) from the low-BE end to E."""
    x = np.asarray(x, float); y = np.asarray(y, float)
    order, xs, ys, i_lo, i_hi, n = _ends(x, y, end_points)
    b = np.full_like(ys, i_lo)
    it = 0
    for it in range(1, max_iter + 1):
        s = ys - b
        cum = np.concatenate([[0.0], np.cumsum(0.5 * (s[1:] + s[:-1]) * np.diff(xs))])
        total = cum[-1]
        if total == 0:
            break
        nb = i_lo + (i_hi - i_lo) * cum / total
        done = np.max(np.abs(nb - b)) <= tol * max(abs(i_hi - i_lo), 1e-12)
        b = nb
        if done:
            break
    out = np.empty_like(b); out[order] = b
    return out, {"method": "shirley", "end_points": n, "intensity_low_BE_end": i_lo,
                 "intensity_high_BE_end": i_hi, "iterations": it}


def linear(x, y, end_points=5):
    x = np.asarray(x, float); y = np.asarray(y, float)
    order, xs, ys, i_lo, i_hi, n = _ends(x, y, end_points)
    x_lo, x_hi = float(np.mean(xs[:n])), float(np.mean(xs[-n:]))
    slope = (i_hi - i_lo) / (x_hi - x_lo)
    b = i_lo + slope * (x - x_lo)
    return b, {"method": "linear", "end_points": n, "intensity_low_BE_end": i_lo,
               "intensity_high_BE_end": i_hi, "slope": slope}


BACKGROUNDS = {"shirley": shirley, "linear": linear}


# ------------------------------------------------------------------ parameter model

PARAMS = ("center", "fwhm", "area")
DEFAULT_BOUNDS = {"center": 1.5, "fwhm": (0.2, 5.0)}


class FitSpecError(ValueError):
    def __init__(self, msg, field=None, fix=None):
        super().__init__(msg)
        self.field = field
        self.fix = fix


def _resolve(components, x, ysub, mix, kind):
    """Turn the component specs into a free-parameter vector with bounds and a builder."""
    ids = [c.get("id") for c in components]
    if any(not i for i in ids) or len(set(ids)) != len(ids):
        raise FitSpecError("every fit component needs a unique 'id'", "fit.components[*].id",
                           "give each component an id such as \"Ti4+ 2p3/2\"")
    free, lo, hi, names = [], [], [], []
    plan = {}                 # (comp, param) -> ("free", k) | ("fixed", v) | ("ref", id, kind, number)
    span = float(np.max(x) - np.min(x))
    for ci, c in enumerate(components):
        for p in PARAMS:
            raw = c.get(p, "auto" if p == "area" else None)
            field = f"fit.components[{ci}].{p}"
            if raw is None:
                raise FitSpecError(f"{field} is required", field,
                                   "give an initial value, e.g. \"center\": 458.7, \"fwhm\": 1.0")
            if isinstance(raw, dict) and "ref" in raw:
                if raw["ref"] not in ids:
                    raise FitSpecError(f"{field}.ref {raw['ref']!r} is not a component id", field,
                                       f"use one of {ids}")
                if p == "center":
                    plan[(c["id"], p)] = ("ref", raw["ref"], "offset", float(raw.get("offset", 0.0)))
                else:
                    plan[(c["id"], p)] = ("ref", raw["ref"], "ratio", float(raw.get("ratio", 1.0)))
                continue
            if isinstance(raw, dict):
                v = raw.get("value")
                fixed = bool(raw.get("fixed"))
                bmin, bmax = raw.get("min"), raw.get("max")
            else:
                v, fixed, bmin, bmax = raw, False, None, None
            if v == "auto" or v is None:
                if p != "area":
                    raise FitSpecError(f"{field}: 'auto' is only allowed for area", field, "give a number")
                cen = c["center"] if isinstance(c["center"], (int, float)) else c["center"].get("value") if isinstance(c["center"], dict) and "value" in c["center"] else None
                fw = c["fwhm"] if isinstance(c["fwhm"], (int, float)) else c["fwhm"].get("value", 1.0) if isinstance(c["fwhm"], dict) else 1.0
                if cen is None:
                    v = float(np.max(ysub)) * fw * unit_area(mix, kind) * 0.5
                else:
                    v = max(float(np.interp(cen, np.sort(x), ysub[np.argsort(x)])), 1e-9) * fw * unit_area(mix, kind)
            v = float(v)
            if fixed:
                plan[(c["id"], p)] = ("fixed", v)
                continue
            if p == "center":
                d = DEFAULT_BOUNDS["center"]
                a = v - d if bmin is None else float(bmin)
                b = v + d if bmax is None else float(bmax)
            elif p == "fwhm":
                a = DEFAULT_BOUNDS["fwhm"][0] if bmin is None else float(bmin)
                b = DEFAULT_BOUNDS["fwhm"][1] if bmax is None else float(bmax)
            else:
                a = 0.0 if bmin is None else float(bmin)
                b = math.inf if bmax is None else float(bmax)
            if not a <= v <= b:
                raise FitSpecError(f"{field}: initial value {v} outside its bounds [{a}, {b}]", field,
                                   "move the initial value inside min/max")
            plan[(c["id"], p)] = ("free", len(free))
            free.append(v); lo.append(a); hi.append(b); names.append(f"{c['id']}.{p}")
    # reference cycles
    for key, pl in plan.items():
        seen, cur = {key}, pl
        while cur[0] == "ref":
            nxt = (cur[1], key[1])
            if nxt in seen:
                raise FitSpecError(f"constraint cycle through {nxt}", f"fit.components ({key[0]}.{key[1]})",
                                   "make one component of the chain a free or fixed value")
            seen.add(nxt); cur = plan[nxt]
    return np.array(free, float), np.array(lo, float), np.array(hi, float), names, plan, span


def _values(plan, comp_ids, p_vec):
    vals = {}

    def get(cid, p):
        if (cid, p) in vals:
            return vals[(cid, p)]
        pl = plan[(cid, p)]
        if pl[0] == "free":
            v = float(p_vec[pl[1]])
        elif pl[0] == "fixed":
            v = pl[1]
        else:
            base = get(pl[1], p)
            v = base + pl[3] if pl[2] == "offset" else base * pl[3]
        vals[(cid, p)] = v
        return v
    for cid in comp_ids:
        for p in PARAMS:
            get(cid, p)
    return vals


def _model(x, plan, comp_ids, p_vec, mix, kind):
    vals = _values(plan, comp_ids, p_vec)
    ua = unit_area(mix, kind)
    comps = {}
    for cid in comp_ids:
        c, f, a = vals[(cid, "center")], vals[(cid, "fwhm")], vals[(cid, "area")]
        comps[cid] = a / (f * ua) * shape(x, c, f, mix, kind)
    return comps, vals


# ------------------------------------------------------------------ Levenberg-Marquardt

def _lm(resid, p0, lo, hi, max_iter=300):
    p = np.clip(p0, lo, hi)
    r = resid(p)
    ssr = float(r @ r)
    lam = 1e-3
    it, converged = 0, False

    def jac(p, r):
        J = np.empty((r.size, p.size))
        for k in range(p.size):
            h = 1e-6 * max(abs(p[k]), 1e-3)
            q = p.copy(); q[k] = p[k] + h
            if q[k] > hi[k]:
                q[k] = p[k] - h; h = -h
            J[:, k] = (resid(q) - r) / h
        return J

    for it in range(1, max_iter + 1):
        J = jac(p, r)
        A = J.T @ J
        g = J.T @ r
        D = np.diag(np.diag(A)) + 1e-12 * np.eye(p.size)
        stepped = False
        for _ in range(30):
            try:
                dp = np.linalg.solve(A + lam * D, g)
            except np.linalg.LinAlgError:
                lam *= 10; continue
            pn = np.clip(p - dp, lo, hi)
            rn = resid(pn)
            sn = float(rn @ rn)
            if sn < ssr:
                rel = (ssr - sn) / max(ssr, 1e-300)
                step = float(np.max(np.abs(pn - p) / np.maximum(np.abs(p), 1e-9)))
                p, r, ssr = pn, rn, sn
                lam = max(lam / 3.0, 1e-12)
                stepped = True
                if rel < 1e-12 or step < 1e-10:
                    converged = True
                break
            lam *= 4.0
        if not stepped:
            converged = True       # no downhill step exists any more: at the minimum
            break
        if converged:
            break
    return p, r, ssr, jac(p, r), it, converged


# ------------------------------------------------------------------ public entry

def fit(x, y, spec):
    """Fit ``spec`` (the figure spec's "fit" block) to x, y (binding energy, intensity).

    Returns a JSON-ready record plus arrays (background, envelope, components, residual)."""
    x = np.asarray(x, float); y = np.asarray(y, float)
    kind = spec.get("lineshape", "GL")
    mix = float(spec.get("lorentzian_percent", spec.get("mix", 30)))
    if kind not in ("GL", "SGL"):
        raise FitSpecError(f"fit.lineshape {kind!r} unknown", "fit.lineshape", "use \"GL\" (CasaXPS product form) or \"SGL\" (sum, pseudo-Voigt)")
    if not 0 <= mix <= 100:
        raise FitSpecError("fit.lorentzian_percent must be 0-100", "fit.lorentzian_percent", "30 gives GL(30)")
    bg_name = spec.get("background", "shirley")
    if bg_name not in BACKGROUNDS:
        raise FitSpecError(f"fit.background {bg_name!r} unknown", "fit.background", "use \"shirley\" or \"linear\"")
    comps_spec = spec.get("components") or []
    if not comps_spec:
        raise FitSpecError("fit.components is empty", "fit.components",
                           "add at least one component {\"id\", \"center\", \"fwhm\"}")
    bg, bg_rec = BACKGROUNDS[bg_name](x, y, spec.get("end_points", 5))
    ysub = y - bg
    weighting = spec.get("weighting", "auto")
    if weighting == "auto":
        weighting = "poisson" if np.all(y >= 0) and np.allclose(y, np.round(y), atol=1e-9) else "none"
    if weighting not in ("poisson", "none"):
        raise FitSpecError("fit.weighting must be auto, poisson or none", "fit.weighting", "use \"auto\"")
    sigma = np.sqrt(np.maximum(y, 1.0)) if weighting == "poisson" else np.ones_like(y)
    p0, lo, hi, names, plan, _ = _resolve(comps_spec, x, ysub, mix, kind)
    comp_ids = [c["id"] for c in comps_spec]

    def resid(p):
        comps, _ = _model(x, plan, comp_ids, p, mix, kind)
        env = np.sum(list(comps.values()), axis=0)
        return (ysub - env) / sigma

    if p0.size:
        p, r, ssr, J, iters, converged = _lm(resid, p0, lo, hi, int(spec.get("max_iter", 300)))
    else:
        p, iters, converged = p0, 0, True
        r = resid(p); ssr = float(r @ r); J = np.zeros((r.size, 0))
    n, k = x.size, p.size
    dof = max(n - k, 1)
    chi2_red = ssr / dof
    cov = None
    if k:
        try:
            cov = np.linalg.inv(J.T @ J) * chi2_red
        except np.linalg.LinAlgError:
            cov = None
    sig_free = np.sqrt(np.clip(np.diag(cov), 0, None)) if cov is not None else np.full(k, np.nan)
    comps, vals = _model(x, plan, comp_ids, p, mix, kind)
    env = np.sum(list(comps.values()), axis=0)
    total_fit = bg + env
    ss_res = float(np.sum((y - total_fit) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")

    def sigma_of(cid, par):
        pl = plan[(cid, par)]
        if pl[0] == "free":
            return float(sig_free[pl[1]])
        if pl[0] == "fixed":
            return 0.0
        base = sigma_of(pl[1], par)
        return base if pl[2] == "offset" else abs(pl[3]) * base

    def how(cid, par):
        pl = plan[(cid, par)]
        if pl[0] == "free":
            k_ = pl[1]
            at_b = bool(math.isclose(p[k_], lo[k_], rel_tol=0, abs_tol=1e-9) or math.isclose(p[k_], hi[k_], rel_tol=0, abs_tol=1e-9))
            return {"free": True, "bounds": [lo[k_], hi[k_] if math.isfinite(hi[k_]) else None], "at_bound": at_b}
        if pl[0] == "fixed":
            return {"fixed": True}
        return {"constraint": f"{par} = {pl[1]}.{par} {'+ ' + format(pl[3], 'g') if pl[2] == 'offset' else '× ' + format(pl[3], 'g')}"}

    total_area = sum(vals[(cid, "area")] for cid in comp_ids)
    ua = unit_area(mix, kind)
    comp_rec = []
    for c in comps_spec:
        cid = c["id"]
        rec = {"id": cid, "label": c.get("label", cid)}
        for par in PARAMS:
            rec[par] = {"value": vals[(cid, par)], "sigma": sigma_of(cid, par), **how(cid, par)}
        rec["height"] = vals[(cid, "area")] / (vals[(cid, "fwhm")] * ua)
        rec["area_percent"] = 100.0 * vals[(cid, "area")] / total_area if total_area > 0 else None
        comp_rec.append(rec)
    constraints = []
    for c in comps_spec:
        for par in PARAMS:
            pl = plan[(c["id"], par)]
            if pl[0] == "ref":
                constraints.append(f"{c['id']}.{par} = {pl[1]}.{par} " + (f"+ {pl[3]:g}" if pl[2] == "offset" else f"× {pl[3]:g}"))
            elif pl[0] == "fixed":
                constraints.append(f"{c['id']}.{par} fixed at {pl[1]:g}")
    record = {
        "background": bg_rec,
        "lineshape": {"name": kind, "lorentzian_percent": mix,
                      "definition": ("GL(m) = exp(-4 ln2 (1-m/100) t^2) / (1 + 4 (m/100) t^2), t = (E-E0)/FWHM (CasaXPS product form)"
                                     if kind == "GL" else
                                     "SGL(m) = (1-m/100) exp(-4 ln2 t^2) + (m/100)/(1 + 4 t^2) (pseudo-Voigt sum form)"),
                      "unit_area": ua},
        "weighting": weighting,
        "components": comp_rec,
        "constraints": constraints,
        "free_parameters": names,
        "quality": {"n_points": int(n), "n_free": int(k), "chi2": ssr, "chi2_reduced": chi2_red, "r2": r2,
                    "iterations": int(iters), "converged": bool(converged),
                    "chi2_definition": "sum((y - fit)^2 / sigma^2), sigma^2 = max(counts, 1)" if weighting == "poisson"
                    else "sum((y - fit)^2) in squared intensity units (unweighted)"},
        "uncertainty_method": "1-sigma from (J^T W J)^-1 x reduced chi-square; constrained parameters propagated linearly",
    }
    arrays = {"background": bg, "envelope": total_fit, "components": {cid: bg + comps[cid] for cid in comp_ids},
              "residual": y - total_fit, "residual_over_sigma": (y - total_fit) / sigma}
    return record, arrays
