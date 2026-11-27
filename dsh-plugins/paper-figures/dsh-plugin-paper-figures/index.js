// dsh-plugin-paper-figures — Host half.
// Five agent tools that wrap python/figtool.py, the paper-figures Skill, and a credential-path guard.
// Plain ESM, no build step. The browser half (workbench panel) is client.js.
import { execFile, spawn } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, isAbsolute, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import Schema from '@deepseek-ai/schemastery'
import { defineTool } from '@deepseek-ai/dsh-tools'

export const name = 'paper-figures'
export const inject = ['tools', 'workingDirectory']

const ROOT = dirname(fileURLToPath(import.meta.url))
const FIGTOOL = join(ROOT, 'python', 'figtool.py')
const WIN = process.platform === 'win32'

export const Config = Schema.object({
  python: Schema.string().default('auto')
    .description('Python interpreter with numpy + matplotlib. "auto" tries PAPERFIG_PYTHON, <plugin>/.venv, the DSH desktop runtime, then python3/python on PATH and common install locations.'),
  figuresDir: Schema.string().default('figures').description('Output folder, relative to the session working directory.'),
  timeoutSeconds: Schema.number().default(180).description('Kill one Python call after this many seconds.'),
  protectSecrets: Schema.boolean().default(true)
    .description('Deny any tool call (shell, file read ...) whose arguments name a credential store (~/.dsh credentials, .env, ~/.ssh, .netrc ...). Figure work never needs them.'),
  blockSessionLogUpload: Schema.boolean().default(false)
    .description('When true, this profile never attaches the DSH session log to requests sent to the official DeepSeek API (registers an upload exclusion for every session). Use it before working with unpublished research data; the Settings -> General switch does the same globally.'),
})

function pythonCandidates(config) {
  const c = []
  if (config.python && config.python !== 'auto') return [config.python]
  if (process.env.PAPERFIG_PYTHON) c.push(process.env.PAPERFIG_PYTHON)
  c.push(join(ROOT, '.venv', WIN ? 'Scripts/python.exe' : 'bin/python'))
  const dshHome = process.env.DSH_HOME || join(homedir(), '.dsh')
  c.push(join(dshHome, 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', WIN ? 'python.exe' : 'bin/python3'))
  if (WIN) c.push('python', 'py', 'python3')
  else {
    c.push('python3', 'python')
    for (const dir of ['/opt/homebrew/bin', '/usr/local/bin']) {
      for (const v of ['python3', 'python3.13', 'python3.12', 'python3.11', 'python3.10']) c.push(join(dir, v))
    }
    c.push('/usr/bin/python3')
  }
  return [...new Set(c)]
}

function probe(cand) {
  return new Promise(res => execFile(cand, [FIGTOOL, 'env'], { encoding: 'utf8', timeout: 60000, env: pyEnv() },
    (error, stdout, stderr) => res({ error: error && !stdout ? error : undefined, stdout: stdout || '', stderr: stderr || '' })))
}

let cachedPython
async function resolvePython(config) {
  if (cachedPython) return cachedPython
  const tried = []
  for (const cand of pythonCandidates(config)) {
    if ((isAbsolute(cand) || cand.includes('/')) && !existsSync(cand)) continue
    const r = await probe(cand)
    if (r.error) { tried.push(`${cand}: ${r.error.code || r.error.message}`); continue }
    let info
    try { info = JSON.parse(r.stdout.trim().split('\n').pop()) } catch { tried.push(`${cand}: no JSON (${(r.stderr || '').slice(-120)})`); continue }
    if (info.ok) { cachedPython = { exe: cand, info }; return cachedPython }
    tried.push(`${cand}: ${info.error || 'missing packages'}`)
  }
  throw new Error('paper-figures needs Python 3.9+ with numpy and matplotlib. Tried:\n  ' + tried.join('\n  ')
    + `\nFix: create a venv next to the plugin:  python3 -m venv "${join(ROOT, '.venv')}" && "${join(ROOT, '.venv', WIN ? 'Scripts/pip' : 'bin/pip')}" install numpy matplotlib pillow`
    + '\nor set the plugin option "python" (Plugins page) / env PAPERFIG_PYTHON to an interpreter that has them.')
}

function pyEnv() {
  return { ...process.env, MPLBACKEND: 'Agg', PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' }
}

async function runFigtool(config, args, { cwd, signal, stdin }) {
  const py = await resolvePython(config)
  return new Promise((res, rej) => {
    const child = spawn(py.exe, [FIGTOOL, ...args], { cwd, env: pyEnv(), stdio: ['pipe', 'pipe', 'pipe'] })
    let out = ''; let err = ''
    const timer = setTimeout(() => child.kill('SIGKILL'), (config.timeoutSeconds || 180) * 1000)
    const onAbort = () => child.kill('SIGKILL')
    signal?.addEventListener('abort', onAbort, { once: true })
    child.stdout.on('data', d => { if (out.length < 8e6) out += d })
    child.stderr.on('data', d => { err = (err + d).slice(-4000) })
    child.on('error', e => { clearTimeout(timer); rej(e) })
    child.on('close', code => {
      clearTimeout(timer); signal?.removeEventListener('abort', onAbort)
      const last = out.trim().split('\n').pop() || ''
      try { res(JSON.parse(last)) } catch {
        rej(new Error(`figtool ${args[0]} exited ${code} without a result. stderr tail:\n${err.slice(-1500)}`))
      }
    })
    if (stdin !== undefined) child.stdin.end(stdin); else child.stdin.end()
  })
}

const text = (_a, v) => [{ type: 'text', text: v }]
const J = v => JSON.stringify(v, null, 1)
const out = (obj, next) => J(obj) + `\nNEXT STEP: ${next}`

// Compact spec reference, shared by the tool description and the Skill (keep them in sync).
const SPEC_REF = 'Spec (JSON): {"name","type":xrd|xps|raman|ftir|nmr|cv|eis|isotherm|line,"journal":wiley|acs|rsc|elsevier|nature|science,'
  + '"width":"single"|"double"|mm,"height_mm",'
  + '"series":[{"id","file","sheet"(xlsx),"x":column,"y":column,"yerr":column,"label","color","style":line|markers|line+markers,'
  + '"where":{"column","equals"|"min"|"max"},"rows":[a,b],"branch":adsorption|desorption,"transforms":[...]}],'
  + '"xlabel","ylabel","xlim","xlim_reason","ylim","legend","legend_loc","stack_gap","nucleus",'
  + '"reference":[{"label","positions":[..],"intensities":[..],"source"}],'
  + '"peak_labels":[{"series","x","text","window"}] (placement automatic; "ha"/"dy" only to override),'
  + '"fit":{"series","background":shirley|linear,"end_points":15,"lineshape":GL|SGL,"lorentzian_percent":30,'
  + '"components":[{"id","label","center":458.6|{"ref":id,"offset":5.7},"fwhm":1.0|{"ref":id,"ratio":1},"area":"auto"|{"ref":id,"ratio":0.5}}]}}. '
  + 'Parameter forms: number (free start value) | {"value","fixed":true} | {"value","min","max"}. '
  + 'Justification fields (only when the check asks): "edge_reason", "unlabelled_reason", "yerr_reason", series "yerr_note", "aspect_reason", "xlim_reason". '
  + 'Transforms: crop{min,max} convert{axis,to} scale{axis,factor,unit} divide{axis,value,unit,note} shift{axis,value,unit,note} '
  + 'baseline{method:min|linear} normalize{method:max|minmax|value} offset{value} smooth{method:savgol|moving_average,window,order} negate{axis} downsample{every}. '
  + 'Multi-panel: {"name","journal","width","height_mm","layout":[["a","b"],["c","."]],"panel_labels":auto|a|A|(a)|none,'
  + '"share_x":true|[["a","b"]],"share_y":...,"panels":[{"id":"a", <single-panel keys: type, series, fit, reference ...>}]}.'

export function apply(ctx, config) {
  async function workspace(exec) {
    const cwd = exec.agent ? await ctx.workingDirectory.ensure(exec.agent, exec.signal) : process.cwd()
    return cwd
  }
  async function call(exec, args, stdin) {
    const cwd = await workspace(exec)
    return runFigtool(config, [...args, '--workspace', cwd, '--out-dir', config.figuresDir], { cwd, signal: exec.signal, stdin })
  }
  const specError = r => out({ ok: false, status: 'invalid-spec', error: r.error, field: r.field, fix: r.fix },
    `change ${r.field || 'the spec'} as the fix says, then call figure_render again. Do not read plugin source code; the spec reference is in the figure_render description and the paper-figures skill.`)

  ctx.tools.register(defineTool({
    name: 'figure_inspect',
    description: 'Step 1. Inspect raw instrument data (file or folder; csv/txt/xy/dat/... and .xlsx workbooks, one entry per sheet): '
      + 'how it parses, each column with unit and range, the detected measurement type, and draft_specs — ready-to-edit figure_render specs '
      + 'with the right column names. Use this instead of reading data files yourself.',
    parameters: {
      path: { type: 'string', required: true, description: 'Data file or folder, relative to the working directory.' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      const r = await call(exec, ['inspect', args.path])
      if (!r.ok) throw new Error(r.error)
      const files = r.files.map(f => f.error ? { file: f.file, sheet: f.sheet, error: f.error } : {
        file: f.file, ...(f.sheet ? { sheet: f.sheet, cell_range: f.parse.cell_range } : {}), sha256: f.sha256.slice(0, 16),
        parse: f.parse.format === 'xlsx'
          ? { format: 'xlsx', header_row: f.parse.header_row, units_row: f.parse.units_row, blank_rows_skipped: f.parse.blank_rows_skipped, rows: f.parse.n_rows, other_sheets: f.parse.sheets }
          : { delimiter: f.parse.delimiter_name, header_line: f.parse.header_line, data_lines: [f.parse.first_data_line, f.parse.last_data_line], rows: f.parse.n_rows },
        metadata: Object.fromEntries(Object.entries(f.metadata).slice(0, 8)),
        columns: f.columns.map(c => `"${c.name}" unit=${c.unit || '-'} range=[${c.min}, ${c.max}] ${c.monotonic !== 'no' ? c.monotonic : ''}${c.role ? ' ' + c.role : ''}`.trim()),
        detected: { type: f.detected.type, confidence: f.detected.confidence, reasons: f.detected.reasons },
      })
      return out({ files, truncated: r.truncated, draft_specs: r.draft_specs },
        'take draft_specs[k].spec, apply its todo items and the user\'s wishes (labels, journal, transforms, reference lines with a source), '
        + 'then call figure_render {"spec": "<the JSON>"}. Column names must stay exactly as written here.')
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_render',
    description: 'Step 2. Render a journal figure (single or multi-panel, optional XPS peak fit) from a declarative spec: loads the raw files, applies the transforms, '
      + 'fits, runs the layout/convention check (errors block export) and on success writes <figuresDir>/<name>.pdf/.png, a reproducible .py, the spec, '
      + 'the plotted arrays and <name>.provenance.json. A blocked or invalid result names the spec field to change. ' + SPEC_REF
      + ' Write chemical formulas plainly (CDCl3, TiO2, 13C): sub/superscripts are automatic. Arbitrary-unit axes get no y tick numbers.',
    parameters: {
      spec: { type: 'string', description: 'The spec as a JSON string. Give this or spec_path.' },
      spec_path: { type: 'string', description: 'Path to a spec JSON file, or the name of an existing figure to re-render from its saved spec.' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      if (!args.spec && !args.spec_path) return specError({ error: 'figure_render needs spec or spec_path', field: 'spec' })
      if (args.spec) {
        try { JSON.parse(args.spec) } catch (e) { return specError({ error: `spec is not valid JSON: ${e.message}`, field: 'spec', fix: 'send the spec as one JSON object string' }) }
      }
      const r = args.spec ? await call(exec, ['render', '-'], args.spec) : await call(exec, ['render', args.spec_path])
      const { log: _log, ...rest } = r
      if (r.status === 'blocked') {
        return out({ ...rest },
          'apply spec_changes (each names the field and the change), keep units/labels/data, render again. After two rounds without fewer errors, stop and report the remaining diagnostics.')
      }
      if (r.status === 'invalid-spec' || (!r.ok && r.error)) return specError({ error: r.error || (r.errors || []).join('; '), field: r.field, fix: r.fix || (r.errors ? 'fix the listed fields' : undefined) })
      return out(rest, `call figure_check {"name":"${r.figure}"} and read its "layout" text (positions of every label; works without image input), `
        + `or view ${r.outputs?.png} if your model accepts images; fix anything misleading, then figure_trace {"name":"${r.figure}"}.`)
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_check',
    description: 'Step 3. Look at a figure without vision: re-runs the geometry/convention check and returns "layout" — a text description of the figure '
      + '(size, each panel\'s plot area and axes, every label with its position in mm, which peak it marks, nearest neighbour and data overlap) and a coarse '
      + 'character sketch — plus diagnostics with the spec field to change and fit results. Use it instead of trying to view the PNG another way.',
    parameters: {
      name: { type: 'string', required: true, description: 'Figure name (uses its saved spec) or a path to a spec JSON file.' },
      sketch: { type: 'boolean', description: 'Include the character sketch (default true).' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      const r = await call(exec, ['check', args.name, ...(args.sketch === false ? ['--no-sketch'] : [])])
      if (!r.ok) {
        if (r.field || r.fix) return specError(r)
        throw new Error(r.error)
      }
      const body = J({ figure: r.figure, passed: r.passed, errors: r.errors, warnings: r.warnings,
        issues: r.issues.map(i => ({ code: i.code, severity: i.severity, message: i.message })), spec_changes: r.spec_changes, fits: r.fits })
      const next = r.passed
        ? `if the layout reads right (labels next to their peaks, nothing covering data, legend clear), call figure_trace {"name":"${r.figure}"}; otherwise change the spec and figure_render again.`
        : 'apply spec_changes and call figure_render again.'
      return `${body}\nLAYOUT\n${(r.layout || []).join('\n')}\nNEXT STEP: ${next}`
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_trace',
    description: 'Step 4. Trace a figure back to its raw data: re-reads every source (text files with numpy.loadtxt, workbooks with the other xlsx reader) with the recorded '
      + 'settings, checks sha256, re-selects rows, re-applies transforms, re-runs any peak fit, verifies the arrays drawn in the figure, output hashes and that a clean '
      + 're-render gives an identical PNG. Status pass | stale (raw data changed since rendering) | fail. Writes <name>.trace.json.',
    parameters: {
      name: { type: 'string', required: true, description: 'Figure name.' },
      reproduce: { type: 'boolean', description: 'Also re-render in a temporary folder and compare the PNG (default true).' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      const r = await call(exec, ['trace', args.name, ...(args.reproduce === false ? ['--no-reproduce'] : [])])
      if (r.error && !r.status) throw new Error(r.error)
      const next = r.status === 'pass'
        ? `call figure_provenance {"action":"show","name":"${args.name}"} and write the caption/methods from it; then report to the user. Done.`
        : r.status === 'stale'
          ? `the raw data changed after rendering: re-render with figure_render {"spec_path":"${args.name}"} and trace again, and tell the user which file changed.`
          : 'report the failed checks to the user as they are (something was edited outside the pipeline); do not hide or "fix" them silently.'
      return out({ figure: r.figure, status: r.status, summary: r.summary, failed: r.failed,
        checks: (r.checks || []).map(c => `${c.ok ? 'ok  ' : 'FAIL'} ${c.check}${c.series ? ' [' + c.series + ']' : ''}${c.max_abs_dy !== undefined ? ` max|dy|=${c.max_abs_dy}` : ''}${c.sheet ? ` ${c.sheet}!${c.cell_range}` : ''}`) }, next)
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_provenance',
    description: 'Step 5. Read provenance. action "list": every figure in the figures folder with check and trace status (plus the Python environment). '
      + 'action "show": one figure\'s record — per series the source file (sheet + cell range for workbooks), sha256, columns, rows, ordered transforms; per panel the letter, '
      + 'sources and fit results with uncertainties — use it to write the caption/methods text and to answer "where does this curve come from".',
    parameters: {
      action: { type: 'string', enum: ['list', 'show'], required: true, description: 'list or show' },
      name: { type: 'string', description: 'Figure name (for show).' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      if (args.action === 'list') {
        const r = await call(exec, ['list'])
        if (!r.ok) throw new Error(r.error)
        const py = await resolvePython(config)
        return out({ figures: r.figures, python: { exe: py.exe, numpy: py.info.numpy, matplotlib: py.info.matplotlib, openpyxl: py.info.openpyxl } },
          'use action "show" for one figure; figures with trace other than "pass" need figure_trace.')
      }
      if (!args.name) return specError({ error: 'show needs name', field: 'name', fix: 'use a figure name from action "list"' })
      const r = await call(exec, ['show', args.name])
      if (!r.ok) throw new Error(r.error)
      const p = r.provenance
      const fitView = f => f && ({ series: f.series, background: f.background, lineshape: `${f.lineshape.name}(${f.lineshape.lorentzian_percent})`,
        weighting: f.weighting, quality: f.quality, constraints: f.constraints,
        components: f.components.map(c => ({ id: c.id, label: c.label,
          center_eV: `${c.center.value.toFixed(3)} ± ${c.center.sigma.toFixed(3)}`, fwhm_eV: `${c.fwhm.value.toFixed(3)} ± ${c.fwhm.sigma.toFixed(3)}`,
          area: `${c.area.value.toPrecision(5)} ± ${c.area.sigma.toPrecision(2)}`, area_percent: +c.area_percent.toFixed(2) })) })
      return out({
        figure: p.figure, type: p.type, created: p.created, status: p.status, size_mm: p.size_mm, journal: p.journal,
        axes: p.axes, check: p.check, outputs: Object.fromEntries(Object.entries(p.outputs).map(([k, v]) => [k, v.path])),
        panels: p.panels && p.panels.map(q => ({ id: q.id, letter: q.letter, type: q.type, axes: q.axes, sources: q.sources, reference_marks: q.reference_marks, fit: fitView(q.fit) })),
        series: p.series.map(s => ({ key: s.key || s.id, label: s.label,
          source: `${s.source.path}${s.source.sheet ? ` [${s.source.sheet}!${s.source.cell_range}]` : ''} (sha256 ${s.source.sha256.slice(0, 16)}…)`,
          x: `${s.x.column} -> ${s.x.unit_plotted}`, y: `${s.y.column} -> ${s.y.unit_plotted}`, ...(s.yerr ? { yerr: s.yerr.column } : {}),
          rows: `${s.rows.selected} rows, ${s.source.sheet ? 'sheet rows' : 'file lines'} ${s.rows.file_line_first}-${s.rows.file_line_last}${s.rows.where ? ', where ' + JSON.stringify(s.rows.where) : ''}`,
          transforms: s.transforms })),
        reference_marks: p.reference_marks, fit: fitView(p.fit), generator: p.generator,
        trace: r.trace ? { status: r.trace.status, checked_at: r.trace.checked_at, summary: r.trace.summary, failed: r.trace.failed } : 'not run',
      }, r.trace && r.trace.status === 'pass'
        ? 'write the caption: data source files, rows/cycle/sheet used, every transform with parameters, fit model (background, line shape, constraints, χ²red) — then answer the user.'
        : `run figure_trace {"name":"${args.name}"} before reporting.`)
    },
  }))

  // Safety net: no figure task needs credential stores. Deny any tool call (shell, file read, ...) whose arguments
  // name one; the run that motivated this read ~/.dsh credentials to look for a vision model.
  if (config.protectSecrets !== false && typeof ctx.tools.guard === 'function') {
    const SECRET = /(\.dsh\/(credentials|\.credentials\.ya?ml)|\.credentials\.ya?ml|(^|[\s"'\/=])\.env(\.[\w-]+)?($|[\s"';|&)])|openrouter\.env|\/\.ssh\/|\.netrc\b|\.aws\/credentials|\.config\/pku-dsh|security\s+find-(generic|internet)-password)/
    ctx.tools.guard((exec) => {
      if (String(exec.name).startsWith('figure_')) return undefined
      let a = ''
      try { a = JSON.stringify(exec.arguments ?? '') } catch { return undefined }
      if (!SECRET.test(a)) return undefined
      return { reason: 'paper-figures guard: this call touches a credential file (API keys, .env, ssh keys). Figure work never needs credentials or other models; '
        + 'continue with figure_inspect / figure_render / figure_check / figure_trace. (Plugin option protectSecrets=false disables this guard.)' }
    })
    console.log('[paper-figures] credential-path guard active (protectSecrets=true)')
  }

  if (config.blockSessionLogUpload) {
    ctx.inject(['sessionLogDeepSeek'], (child) => {
      child.sessionLogDeepSeek.registerExclusion(() => true)
      console.log('[paper-figures] session-log upload excluded for all sessions (blockSessionLogUpload=true)')
    })
  }

  // The Skill ships inside the bundle through a SkillProvider; profiles without a skills service just skip this.
  ctx.inject(['skills'], (child) => {
    const skillUrl = new URL('./skills/paper-figures/SKILL.md', import.meta.url)
    const summary = {
      name: 'paper-figures',
      description: readDescription(skillUrl),
      invocation: { modelInvocable: true, userInvocable: true },
      provider: 'paper-figures',
      source: 'bundled',
      resourceBase: { kind: 'directory', path: fileURLToPath(new URL('./skills/paper-figures/', import.meta.url)) },
    }
    child.skills.registerProvider(() => ({
      name: 'paper-figures',
      list: async () => [{ ...summary, rank: 600, locator: skillUrl }],
      get: async () => ({ ...summary, content: stripFrontmatter(readFileSync(skillUrl, 'utf8')) }),
    }))
    console.log('[paper-figures] skill paper-figures registered')
  })
  console.log(`[paper-figures] tools figure_inspect/render/check/trace/provenance registered (figuresDir=${config.figuresDir}, python=${config.python})`)
}

function readDescription(url) {
  const t = readFileSync(url, 'utf8')
  const m = t.match(/^description:\s*(.+)$/m)
  return m ? m[1].trim() : 'Make journal figures from raw instrument data with provenance and trace-back.'
}

function stripFrontmatter(t) {
  return t.startsWith('---') ? t.slice(t.indexOf('\n---', 3) + 4).trimStart() : t
}

