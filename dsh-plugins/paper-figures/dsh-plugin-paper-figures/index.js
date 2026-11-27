// dsh-plugin-paper-figures — Host half.
// Five agent tools that wrap python/figtool.py, plus the paper-figures Skill.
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

export function apply(ctx, config) {
  async function workspace(exec) {
    const cwd = exec.agent ? await ctx.workingDirectory.ensure(exec.agent, exec.signal) : process.cwd()
    return cwd
  }
  async function call(exec, args, stdin) {
    const cwd = await workspace(exec)
    return runFigtool(config, [...args, '--workspace', cwd, '--out-dir', config.figuresDir], { cwd, signal: exec.signal, stdin })
  }

  ctx.tools.register(defineTool({
    name: 'figure_inspect',
    description: 'Inspect raw instrument data before plotting: for a file or a folder of text exports (csv/txt/xy/dat...) '
      + 'returns how it parses (metadata lines skipped, delimiter, header line, first/last data line), each column with unit and range, '
      + 'and the detected measurement type (xrd, xps, raman, ftir, nmr, cv, eis, isotherm or line) with reasons and suggested x/y columns.',
    parameters: {
      path: { type: 'string', required: true, description: 'Data file or folder, relative to the working directory.' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      const r = await call(exec, ['inspect', args.path])
      if (!r.ok) throw new Error(r.error)
      const files = r.files.map(f => f.error ? { file: f.file, error: f.error } : {
        file: f.file, sha256: f.sha256.slice(0, 16),
        parse: { delimiter: f.parse.delimiter_name, header_line: f.parse.header_line, data_lines: [f.parse.first_data_line, f.parse.last_data_line], rows: f.parse.n_rows },
        metadata: Object.fromEntries(Object.entries(f.metadata).slice(0, 8)),
        columns: f.columns.map(c => `${c.index}: "${c.name}" unit=${c.unit || '-'} range=[${c.min}, ${c.max}] ${c.monotonic !== 'no' ? c.monotonic : ''}`.trim()),
        detected: { type: f.detected.type, confidence: f.detected.confidence, reasons: f.detected.reasons, suggested: f.detected.suggested_columns },
      })
      return J({ files, truncated: r.truncated })
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_render',
    description: 'Render a journal figure from a declarative spec: loads the raw files, applies the listed transforms, runs the layout/convention check '
      + '(error-level problems block export), and on success writes <figuresDir>/<name>.pdf/.png, a reproducible <name>.py, <name>.spec.json, '
      + 'the plotted arrays and <name>.provenance.json (source sha256, columns, rows, every transform with resolved parameters). '
      + 'Spec: {"name","type":xrd|xps|raman|ftir|nmr|cv|eis|isotherm|line,"journal":nature|science|acs|wiley|elsevier|rsc,"width":"single"|"double"|mm,"height_mm",'
      + '"series":[{"id","file","x":column name or index,"y","label","where":{"column","equals"|"min"|"max"},"rows":[start,end],'
      + '"transforms":[{"op":"crop","min","max"}|{"op":"convert","axis","to":"mA"}|{"op":"scale","axis","factor","unit"}|{"op":"divide","axis","value","unit","note"}'
      + '|{"op":"shift","axis","value","unit","note"}|{"op":"baseline","method":"min"|"linear"}|{"op":"normalize","method":"max"|"minmax"|"value"}'
      + '|{"op":"offset","value"}|{"op":"smooth","method":"savgol"|"moving_average","window","order"}|{"op":"negate","axis"}|{"op":"downsample","every"}]}],'
      + '"xlabel","ylabel","xlim","ylim","reference":[{"label","positions":[...],"intensities":[...],"source","color"}] (one tick row each),'
      + '"peak_labels":[{"series","x","text","window","ha"}] (label placed on the data maximum within ±window; it is an error if there is no peak there),"legend_loc","stack_gap",'
      + '"xlim_reason" (required to make the x axis >3 % wider than the data), "nucleus" (nmr, e.g. "13C")}. '
      + 'Write chemical formulas plainly (CDCl3, TiO2, 13C): sub/superscripts are added automatically. '
      + 'Arbitrary-unit intensity axes (nmr, xrd, raman, xps) get no y tick numbers; a crop transform also sets the x range. '
      + 'Stacked spectra get automatic offsets, which are recorded as transforms.',
    parameters: {
      spec: { type: 'string', description: 'The spec as a JSON string. Give this or spec_path.' },
      spec_path: { type: 'string', description: 'Path to a spec JSON file, or the name of an existing figure to re-render from its saved spec.' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      if (!args.spec && !args.spec_path) throw new Error('figure_render needs spec or spec_path')
      if (args.spec) { try { JSON.parse(args.spec) } catch (e) { throw new Error(`spec is not valid JSON: ${e.message}`) } }
      const r = args.spec ? await call(exec, ['render', '-'], args.spec) : await call(exec, ['render', args.spec_path])
      const { log: _log, ...rest } = r
      if (r.status === 'blocked') {
        return J({ ...rest, next: 'Fix the listed diagnostics in the spec (move/shorten labels, change limits or size; never drop units or data) and render again. Full diagnostics: ' + `${config.figuresDir}/${r.figure}.check.json` })
      }
      if (!r.ok && (!r.status || r.status === 'invalid-spec')) throw new Error(r.error)
      return J({ ...rest, next: r.ok ? `Look at ${r.outputs?.png} with the file-read tool, then run figure_trace {"name":"${r.figure}"}.` : undefined })
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_check',
    description: 'Re-run the geometry/quality check for a figure without exporting: text overlaps, text over data or axes, clipped text, missing glyphs, '
      + 'font size below the print minimum, missing units, XPS/FTIR axis direction, mixed units, too many series or points, smoothing to disclose. '
      + 'Returns structured diagnostics (code, subject, evidence, fixes) and the list of all text on the figure.',
    parameters: {
      name: { type: 'string', required: true, description: 'Figure name (uses its saved spec) or a path to a spec JSON file.' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      const r = await call(exec, ['check', args.name])
      if (!r.ok) throw new Error(r.error)
      return J({ figure: r.figure, passed: r.passed, errors: r.errors, warnings: r.warnings,
        issues: r.issues.map(i => ({ code: i.code, severity: i.severity, message: i.message, evidence: i.evidence, fixes: i.fixes })),
        text_on_figure: r.text_inventory.map(t => `${t.text} (${t.size_pt} pt)`), repair_rules: r.repair_rules })
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_trace',
    description: 'Trace a figure back to its raw data: re-reads every source file with the recorded parse settings, checks its sha256, re-selects the rows, '
      + 're-applies the recorded transforms and verifies they reproduce the arrays drawn in the figure; also checks output-file hashes and that a clean '
      + 're-render gives an identical PNG. Status pass | stale (raw data changed since rendering) | fail. Writes <name>.trace.json.',
    parameters: {
      name: { type: 'string', required: true, description: 'Figure name.' },
      reproduce: { type: 'boolean', description: 'Also re-render in a temporary folder and compare the PNG (default true).' },
    },
    output: { schema: { type: 'string' }, render: text },
    async execute(args, exec) {
      const r = await call(exec, ['trace', args.name, ...(args.reproduce === false ? ['--no-reproduce'] : [])])
      if (r.error && !r.status) throw new Error(r.error)
      return J({ figure: r.figure, status: r.status, summary: r.summary, failed: r.failed,
        checks: (r.checks || []).map(c => `${c.ok ? 'ok  ' : 'FAIL'} ${c.check}${c.series ? ' [' + c.series + ']' : ''}${c.max_abs_dy !== undefined ? ` max|dy|=${c.max_abs_dy}` : ''}`) })
    },
  }))

  ctx.tools.register(defineTool({
    name: 'figure_provenance',
    description: 'Read provenance. action "list": every figure in the figures folder with check and trace status (plus the Python environment in use). '
      + 'action "show": one figure\'s record — per series the source file, sha256, columns, file lines, row filter and the ordered transforms with resolved parameters — '
      + 'use it to write the figure caption/methods text and to answer "where does this curve come from".',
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
        return J({ figures: r.figures, python: { exe: py.exe, numpy: py.info.numpy, matplotlib: py.info.matplotlib } })
      }
      if (!args.name) throw new Error('show needs name')
      const r = await call(exec, ['show', args.name])
      if (!r.ok) throw new Error(r.error)
      const p = r.provenance
      return J({
        figure: p.figure, type: p.type, created: p.created, status: p.status, size_mm: p.size_mm, journal: p.journal,
        axes: p.axes, check: p.check, outputs: Object.fromEntries(Object.entries(p.outputs).map(([k, v]) => [k, v.path])),
        series: p.series.map(s => ({ id: s.id, label: s.label, source: `${s.source.path} (sha256 ${s.source.sha256.slice(0, 16)}…)`,
          x: `${s.x.column} -> ${s.x.unit_plotted}`, y: `${s.y.column} -> ${s.y.unit_plotted}`,
          rows: `${s.rows.selected} rows, file lines ${s.rows.file_line_first}-${s.rows.file_line_last}${s.rows.where ? ', where ' + JSON.stringify(s.rows.where) : ''}`,
          transforms: s.transforms })),
        reference_marks: p.reference_marks, generator: p.generator,
        trace: r.trace ? { status: r.trace.status, checked_at: r.trace.checked_at, summary: r.trace.summary, failed: r.trace.failed } : 'not run',
      })
    },
  }))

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

