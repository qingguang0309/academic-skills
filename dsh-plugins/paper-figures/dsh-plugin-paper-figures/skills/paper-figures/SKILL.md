---
name: paper-figures
description: Use whenever the user wants a publication figure from raw instrument data (XRD, XPS, Raman, FTIR, NMR, CV/LSV, EIS, sorption isotherms, any x-y export), wants to redo/check a figure, or asks where a plotted curve comes from. Makes journal-size figures with the figure_* tools, which record provenance and trace the figure back to the raw files. 论文图、作图、出图、XRD/XPS/CV/EIS 数据画图、图的数据溯源与核对都用这个 skill。
---

# paper-figures (DSH tools edition)

Goal: a figure a reviewer can trust — journal size and style, no layout defects, and every plotted
number traceable to a raw file, a row range and a list of declared transformations.
The tools do the heavy work. Your job: pick the right columns and transforms, fix diagnostics, look at the result, report honestly.

## Must do, in this order

1. **Inspect first.** `figure_inspect {"path": "<file or folder>"}`. Read `detected.type`, the columns with units,
   and `parse` (header line, data lines). If confidence is low or columns are ambiguous, ask the user — do not guess a column.
2. **Write a spec and render.** `figure_render {"spec": "<JSON string>"}` (schema in the tool description).
   - Use the column names exactly as `figure_inspect` printed them.
   - Every change to the numbers must be a `transforms` entry (unit conversion, reference-electrode shift, area
     normalisation, baseline, normalise, smooth, crop). Never pre-process data in your own script or by hand:
     anything outside `transforms` is invisible to provenance and trace-back.
   - Give `note` for any physical constant you use (e.g. `"E(RHE)=E(Ag/AgCl)+0.197+0.0591*pH, pH 7"`, electrode area). Take such
     values from the data file metadata or from the user; if missing, ask.
   - Default journal `wiley`, width `single`; use what the user names.
3. **If export is blocked**, fix the spec using the diagnostics' `fixes`, in the listed order, and render again.
   Never delete units, labels or data to pass; if two rounds do not reduce the errors, stop and report the remaining diagnostics.
4. **Look at the PNG** with the file-read tool (`figures/<name>.png`). The check cannot see colour confusion or a misleading
   scale. Fix and re-render if needed.
5. **Trace back.** `figure_trace {"name": "<name>"}`. Report the status. `pass` = raw files unchanged, rows and
   transforms reproduce the plotted arrays exactly, clean re-render is identical. `stale` = raw data changed after
   rendering → re-render. `fail` = something was edited outside the pipeline → say so, do not hide it.
6. **Report** in the user's language: figure files (`.pdf` for the manuscript, `.png` preview, `.py` to reproduce),
   design choices in one or two lines, and a caption/methods sentence built from `figure_provenance {"action":"show"}`
   (source files, cycle/rows used, every transformation with its parameters). Mention smoothing or normalisation explicitly.

## Rules

- Do not invent data. If the user has no data, say so; sample data in this plugin is synthetic and labelled as such.
- One figure = one spec = one name (`fig2_cv`, `figS3_xps_Ti2p`). Re-rendering the same name overwrites it and invalidates the old trace.
- Units: `Quantity (unit)`, e.g. `Potential (V vs. RHE)`, `Current density (mA cm-2)`. XPS, FTIR and NMR x axes run high → low (automatic).
- Reference positions (JCPDS/ICDD lines, literature NMR shifts, Raman modes) go in `reference` as tick rows, with their `source`.
  Copy the numbers from a source the user gives or names; never type positions from memory without saying so.
- `peak_labels` sit on the measured maximum within `window`; a label where the data have no peak blocks export
  (`annotation/not-a-peak`). Label text is yours: write the measured value or the assignment, not a guess.
- NMR: type `nmr`; the x label is set to δ with the nucleus (δ_C, δ_H) automatically, do not write your own. Say solvent,
  reference (TMS or residual solvent) and spectrometer frequency in the caption.
- Chemical text: write formulas and isotopes plainly (`CDCl3`, `OCH2`, `TiO2`, `13C{1H}`); the plugin sets the sub/superscripts.
  Any formula left without them blocks export (`text/unformatted-formula`).
- Intensity in a.u. (NMR, XRD, Raman, XPS): y tick numbers are hidden automatically; do not set `ylim`/`show_y_ticks` to bring them back.
- x range: do not set `xlim` wider than the data. To show a window, use a `crop` transform (the axis follows it). An x range more
  than 3 % beyond the data blocks export (`axis/xlim-beyond-data`) unless you give `xlim_reason`; if a label at the edge
  collides with the frame, prefer `"ha": "left"/"right"` on that label.
- Stacked spectra (XRD/XPS/Raman/FTIR, several series) are offset automatically; offsets are recorded as transforms.
- CV files with several cycles: select one with `"where": {"column": "Cycle", "equals": 2}` and say which cycle in the caption.
- EIS: −Z'' is plotted automatically when the file stores Z'' negative (recorded as a `negate` transform); axes are 1:1.
- Colour-blind-safe palette (Okabe–Ito) is the default; do not switch to rainbow/jet.

## Where results are

`figures/<name>.pdf|.png|.py|.spec.json|.provenance.json|.check.json|.trace.json|.plotted.json` plus `figures/_lib/`
(copies of paperfig.py and figcore.py so `python figures/<name>.py` reproduces the figure without DSH).
The **Figures** tab in the right sidebar shows the preview next to sources, transforms, check and trace status.

## No figure_* tools in this host?

If the skill is loaded without the plugin's tools (a host that only loads Skills), run the same operations through the
shell from the session working directory; each prints one JSON object:
`python <figtool> inspect data` · `python <figtool> render specs/x.json` (or `render -` with the spec on stdin) ·
`python <figtool> check <name>` · `python <figtool> trace <name>` · `python <figtool> show <name>` · `python <figtool> list`,
where `<figtool>` is `scripts/figtool.py` in this skill folder (standalone copy) or `../../python/figtool.py` (inside the DSH plugin).
Needs Python with numpy + matplotlib (`python <figtool> env` checks). Same rules and outputs as above.

## More detail (read only when needed)

- `references/chart-types.md` — conventions per measurement type (what reviewers expect for XRD, XPS, CV, EIS…).
- `references/journal-specs.md` — column widths, font sizes, DPI per publisher.
- `references/color-and-style.md` — palette and style notes.
Multi-panel figures, schematics and fitted XPS components are outside these tools: build them with paperfig.py
directly (copy in `figures/_lib/`) and say that those panels have no automatic provenance.
