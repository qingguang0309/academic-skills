---
name: paper-figures
description: Use whenever the user wants a publication figure from raw instrument data (XRD, XPS incl. peak fitting, Raman, FTIR, NMR, CV/LSV, EIS, sorption isotherms, any x-y export, csv/txt or .xlsx), a multi-panel figure, wants to redo/check a figure, or asks where a plotted curve comes from. Makes journal-size figures with the figure_* tools, which record provenance and trace the figure back to the raw files. 论文图、组图、XPS 分峰、XRD/CV/EIS/等温线画图、xlsx 数据出图、图的数据溯源与核对都用这个 skill。
---

# paper-figures — do these six steps, in order, with the figure_* tools only

1. `figure_inspect {"path": "<data folder or file>"}` → read `draft_specs` (ready specs with the exact column names) and their `todo`.
2. Edit one draft (labels, journal, transforms, reference lines, fit, panels) → `figure_render {"spec": "<JSON>"}`.
3. Result `blocked` / `invalid-spec`: change exactly the fields named in `spec_changes` / `field` + `fix`, render again. Max 3 rounds, then report what is left.
4. `figure_check {"name": "<name>"}` → read `LAYOUT`: every label with its position in mm, the peak it marks, gaps, data overlap, a character sketch.
   This replaces looking at the PNG (only use an image tool if your model accepts images).
5. `figure_trace {"name": "<name>"}` → must be `pass`. `stale` = raw file changed → re-render; `fail` = edited outside the pipeline → tell the user.
6. `figure_provenance {"action": "show", "name": "<name>"}` → write the caption/methods (files, rows/cycle/sheet, every transform, fit model) and answer in the user's language.

Every tool result ends with `NEXT STEP:` — do that. **Do not** read plugin source, write helper scripts, run Python or shell
to look at data or pixels, spawn workflows/sub-agents, call other models, or open files outside the working folder or any
credential file. The tools already return everything needed. Missing information (a constant, an electrode area, which cycle)
→ ask the user.

## Spec reference (one block)

```
single panel: {"name","type":xrd|xps|raman|ftir|nmr|cv|eis|isotherm|line, "journal":wiley|acs|rsc|elsevier|nature|science,
  "width":"single"|"double"|mm, "height_mm",
  "series":[{"id","file","sheet"(xlsx),"x","y","yerr","label","color","style":line|markers|line+markers,
             "where":{"column","equals"|"min"|"max"}, "rows":[a,b], "branch":adsorption|desorption, "transforms":[...]}],
  "xlabel","ylabel","xlim","xlim_reason","ylim","legend","legend_loc","stack_gap","nucleus",
  "reference":[{"label","positions":[...],"intensities":[...],"source"}],
  "peak_labels":[{"series","x","text","window"}],          # placed automatically next to the measured maximum
  "fit":{...}}                                              # XPS, see below
transforms: crop{min,max} | convert{axis,to} | scale{axis,factor,unit} | divide{axis,value,unit,note} | shift{axis,value,unit,note}
  | baseline{method:min|linear} | normalize{method:max|minmax|value} | offset{value} | smooth{method,window,order} | negate{axis} | downsample{every}
multi-panel: {"name","journal","width":"double","height_mm","layout":[["a","b","c"]] (rows of ids, "." = empty),
  "panel_labels":"auto"|"a"|"A"|"(a)"|"none", "share_x":true|[["a","b"]], "share_y":..., "panels":[{"id":"a", <single-panel keys>}, ...]}
fit: {"series","background":"shirley"|"linear","end_points":15,"lineshape":"GL"|"SGL","lorentzian_percent":30,
  "components":[{"id","label","center":458.6,"fwhm":1.0},
                {"id","label","center":{"ref":"<id>","offset":5.7},"area":{"ref":"<id>","ratio":0.5},"fwhm":2.0}]}
  parameter forms: number = free start value | {"value","fixed":true} | {"value","min","max"} | {"ref","offset"} (center) | {"ref","ratio"} (area, fwhm)
only when a check asks for it: "edge_reason", "unlabelled_reason", "yerr_reason", series "yerr_note", "aspect_reason", "xlim_reason"
```

## Rules that matter

- Every change to the numbers is a `transforms` entry (unit conversion, reference-electrode shift, area normalisation, baseline,
  normalise, smooth, crop) — anything else is invisible to provenance and trace-back. Give `note` for every constant you use and
  take constants from the file metadata or the user.
- Column names exactly as `figure_inspect` prints them. Workbooks: add `"sheet"`; provenance records sheet + cell range.
- Reference positions (cards, literature shifts, Raman modes) only from a source the user gives or names; put it in `source`.
- `peak_labels` must sit on a measured maximum (`annotation/not-a-peak` blocks export). Leave `ha`/`dy` out; placement is automatic.
- Formulas and isotopes plainly (`TiO2`, `CDCl3`, `13C`); sub/superscripts are automatic. For symmetry labels use mathtext (`E$_\mathrm{g}$`).
- XPS fits: binding-energy axis runs high → low automatically; Shirley background for core levels; GL(30) is the usual line shape.
  Doublets: tie the partner with `{"ref","offset"}` (spin–orbit splitting) and `{"ref","ratio"}` (area 1:2 for p, 2:3 for d, 3:4 for f).
  Share a FWHM (`{"ref","ratio":1}`) only where the widths are physically equal; Ti 2p1/2 is broader than 2p3/2 (Coster–Kronig),
  so leave it free. Report χ²red, R² and the ± values from the result; say the splitting/ratio were constrained.
- Multi-panel: one spec, one provenance record; the same sample label gets the same colour in every panel; letters follow the
  journal (`(a)` Wiley/ACS/RSC/Elsevier, `a` Nature, `A` Science). Use `share_x` only for the same quantity and unit.
- Intensity in a.u.: no y tick numbers (automatic). Do not set `xlim` wider than the data; crop instead.
- Export is blocked when a peak or a data symbol sits on the frame (`data/peak-at-edge`, `data/marker-at-edge`: widen the crop or
  delete `ylim`), when an NMR signal (solvent, TMS) or a listed reference shift present in the data has no label, when the file has an
  error column you did not plot (`yerr`) or the error bars are hidden behind the symbols (`yerr_note`, say it in the caption), and when
  the figure is taller than 1.2 × its width (single panel). Let `height_mm` default unless the user names a size.
- Notation is automatic: Ti4+, Fc/Fc+, O2-, 2p3/2, P/P0, 2theta, (deg), cm3/g, mV/s are typeset (Ti⁴⁺, 2p₃/₂, P/P₀, 2θ, (°), cm³ g⁻¹);
  write them plainly.
- CV with several cycles: `"where": {"column": "Cycle", "equals": 2}` and name the cycle in the caption. EIS: −Z'' and 1:1 axes are automatic.
- Never invent data. Sample/case data in this plugin are synthetic and labelled so.

## Files

`figures/<name>.pdf|.png|.py|.spec.json|.provenance.json|.check.json|.trace.json|.plotted.json` + `figures/_lib/`
(`python figures/<name>.py` reproduces the figure without DSH). The **Figures** tab in the right sidebar shows preview, panels,
sources, transforms, fits, check and trace status.

## Host without the figure_* tools

Run the same operations through a shell in the working folder (each prints one JSON object):
`python <figtool> inspect data` · `render specs/x.json` (or `render -` with the spec on stdin) · `check <name>` · `trace <name>` ·
`show <name>` · `list`, where `<figtool>` is `scripts/figtool.py` here (standalone copy) or `../../python/figtool.py` (inside the DSH plugin).
Needs Python with numpy + matplotlib (`python <figtool> env`); openpyxl optional.

More detail only when needed: `references/chart-types.md` (per-measurement conventions), `references/journal-specs.md`, `references/color-and-style.md`.
