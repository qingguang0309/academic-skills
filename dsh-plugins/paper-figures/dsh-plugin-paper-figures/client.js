// dsh-plugin-paper-figures — browser half: a right-sidebar "Figures" workbench.
// Lists <figuresDir>/*.provenance.json in the session workspace, previews the PNG next to its
// provenance (sources, transforms), the layout/convention check and the trace-back status.
// Read-only: all reads go through the host's workspaceFiles Remote. Hand-written lazy factory, no build step.
window.__ModuleLoader__.load({
  id: 'dsh-plugin-paper-figures',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const { useEffect, useState, useCallback } = React
    const ID = 'dsh-plugin-paper-figures'
    const KIND = 'paper-figures'
    const DIR = 'figures'

    const zh = () => (document.documentElement.lang || navigator.language || '').toLowerCase().startsWith('zh')
    const T = {
      title: ['Figures', '论文图'],
      guide: ['Figures, provenance and trace-back for this workspace', '本工作区的论文图、数据溯源与回溯核对'],
      refresh: ['Refresh', '刷新'],
      empty: ['No figures yet. Ask the agent to make one (figure_render); records appear in ', '还没有图。让 Agent 用 figure_render 出图后，记录会出现在 '],
      sources: ['Sources', '原始数据'],
      transforms: ['Transformations', '数据变换'],
      check: ['Layout / convention check', '版式与规范体检'],
      trace: ['Trace back to raw data', '回溯原始数据'],
      notrace: ['Not run yet — ask the agent to run figure_trace.', '还没运行——让 Agent 调用 figure_trace。'],
      older: ['Trace is older than the figure: run figure_trace again.', '回溯结果早于当前图，需重新运行 figure_trace。'],
      noimg: ['No PNG (export blocked by the check).', '没有 PNG（体检有 error，导出被拦截）。'],
      rows: ['rows', '行'], lines: ['file lines', '文件行'], none: ['none', '无'],
      openPdf: ['Open PDF', '打开 PDF'], openProv: ['Open provenance JSON', '打开溯源 JSON'], openPy: ['Open script', '打开脚本'],
      panels: ['Panels', '分图'], fit: ['Peak fit', '分峰拟合'], panel: ['panel', '分图'],
    }
    const t = k => T[k][zh() ? 1 : 0]

    const css = {
      root: { padding: '10px 12px', fontSize: 12.5, lineHeight: 1.45, color: 'var(--dsw-alias-label-primary, inherit)', overflowY: 'auto', height: '100%', boxSizing: 'border-box' },
      bar: { display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 },
      h: { fontSize: 13, fontWeight: 600, margin: 0, flex: 1 },
      btn: { font: 'inherit', fontSize: 12, padding: '2px 8px', borderRadius: 6, cursor: 'pointer', background: 'transparent',
        color: 'var(--dsw-alias-label-secondary, inherit)', border: '1px solid var(--dsw-alias-border-l3, rgba(127,127,127,.35))' },
      row: sel => ({ display: 'flex', gap: 6, alignItems: 'center', padding: '4px 6px', borderRadius: 6, cursor: 'pointer',
        background: sel ? 'var(--dsw-alias-interactive-bg-active, rgba(127,127,127,.18))' : 'transparent' }),
      name: { flex: 1, fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
      sec: { margin: '12px 0 4px', fontSize: 12, fontWeight: 600, color: 'var(--dsw-alias-label-secondary, inherit)' },
      mono: { fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 11.5, wordBreak: 'break-all' },
      dim: { color: 'var(--dsw-alias-label-tertiary, #888)' },
      img: { width: '100%', background: '#fff', borderRadius: 4, border: '1px solid var(--dsw-alias-border-l3, rgba(127,127,127,.3))' },
      ul: { margin: '2px 0', paddingLeft: 16 },
      card: { border: '1px solid var(--dsw-alias-border-l3, rgba(127,127,127,.3))', borderRadius: 6, padding: '6px 8px', margin: '4px 0' },
    }
    const TONE = {
      pass: 'var(--dsw-alias-state-success-primary, #1a7f37)', exported: 'var(--dsw-alias-state-success-primary, #1a7f37)',
      stale: 'var(--dsw-alias-state-warn-primary, #9a6700)', 'not-run': 'var(--dsw-alias-label-tertiary, #888)',
      fail: 'var(--dsw-alias-state-error-primary, #cf222e)', blocked: 'var(--dsw-alias-state-error-primary, #cf222e)',
    }
    function Badge({ label, tone }) {
      const c = TONE[tone] || TONE['not-run']
      return h('span', { style: { fontSize: 11, padding: '0 6px', borderRadius: 9, border: `1px solid ${c}`, color: c, whiteSpace: 'nowrap' } }, label)
    }

    const dec = new TextDecoder()
    async function readJson(face, path, signal) {
      const r = await face.readBytes(path, signal)
      if (!r || !r.ok) return undefined
      try { return JSON.parse(dec.decode(r.value.data)) } catch { return undefined }
    }

    function fmtOp(r) {
      const p = Object.entries(r).filter(([k]) => k !== 'op').map(([k, v]) => `${k}=${typeof v === 'number' ? +v.toPrecision(6) : JSON.stringify(v)}`)
      return `${r.op}${p.length ? ' (' + p.join(', ') + ')' : ''}`
    }

    function Detail({ face, name, entryVersion, openFile }) {
      const [state, setState] = useState({ loading: true })
      useEffect(() => {
        const ac = new AbortController()
        let url
        ;(async () => {
          const [prov, check, trace] = await Promise.all([
            readJson(face, `${DIR}/${name}.provenance.json`, ac.signal),
            readJson(face, `${DIR}/${name}.check.json`, ac.signal),
            readJson(face, `${DIR}/${name}.trace.json`, ac.signal),
          ])
          const img = await face.readBytes(`${DIR}/${name}.png`, ac.signal)
          if (img && img.ok) url = URL.createObjectURL(new Blob([new Uint8Array(img.value.data)], { type: 'image/png' }))
          if (!ac.signal.aborted) setState({ prov, check, trace, url })
        })().catch(e => { if (!ac.signal.aborted) setState({ error: String(e) }) })
        return () => { ac.abort(); if (url) URL.revokeObjectURL(url) }
      }, [name, entryVersion])
      if (state.loading) return h('div', { style: css.dim }, '…')
      if (state.error) return h('div', { style: { color: TONE.fail } }, state.error)
      const { prov, check, trace, url } = state
      if (!prov) return h('div', { style: css.dim }, `${name}.provenance.json ?`)
      const traceOld = trace && prov.created && trace.checked_at < prov.created
      return h('div', { 'data-paper-figures-detail': name },
        url ? h('img', { src: url, alt: name, style: css.img }) : h('div', { style: css.dim }, t('noimg')),
        h('div', { style: { ...css.dim, marginTop: 4 } },
          `${prov.type} · ${prov.journal} ${prov.size_mm[0]}×${prov.size_mm[1]} mm · ${prov.created}`),
        openFile && h('div', { style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 } },
          prov.outputs.pdf && h('button', { type: 'button', style: css.btn, onClick: () => openFile(prov.outputs.pdf.path) }, t('openPdf')),
          h('button', { type: 'button', style: css.btn, onClick: () => openFile(`${DIR}/${name}.provenance.json`) }, t('openProv')),
          prov.outputs.script && h('button', { type: 'button', style: css.btn, onClick: () => openFile(prov.outputs.script.path) }, t('openPy'))),

        h('div', { style: css.sec }, t('trace')),
        !trace ? h('div', { style: css.dim }, t('notrace')) : h('div', { style: css.card, 'data-trace-status': trace.status },
          h('div', { style: { display: 'flex', gap: 6, alignItems: 'center' } }, h(Badge, { label: trace.status, tone: trace.status }),
            h('span', null, trace.summary), h('span', { style: css.dim }, trace.checked_at)),
          traceOld && h('div', { style: { color: TONE.stale } }, t('older')),
          trace.failed && trace.failed.length > 0 && h('ul', { style: css.ul }, trace.failed.map((f, i) => h('li', { key: i, style: { color: TONE.fail } }, f)))),

        prov.panels && prov.panels.length > 0 && h('div', null,
          h('div', { style: css.sec }, t('panels')),
          h('ul', { style: css.ul }, prov.panels.map(p => h('li', { key: p.id, 'data-panel': p.id },
            h('b', null, p.letter || p.id), ` ${p.type} — `, h('span', { style: css.mono }, (p.sources || []).join(', ')))))),

        h('div', { style: css.sec }, t('sources')),
        prov.series.map(s => h('div', { key: s.key || s.id, style: css.card },
          h('div', null, h('b', null, s.label), h('span', { style: css.dim }, `  [${s.key || s.id}]`)),
          h('div', { style: css.mono }, s.source.path + (s.source.sheet ? ` [${s.source.sheet}!${s.source.cell_range}]` : '')),
          h('div', { style: { ...css.mono, ...css.dim } }, `sha256 ${s.source.sha256.slice(0, 16)}…`),
          h('div', null, `x: ${s.x.column} → ${s.x.unit_plotted || '-'};  y: ${s.y.column} → ${s.y.unit_plotted || '-'}`
            + (s.yerr ? `;  yerr: ${s.yerr.column}` : '')),
          h('div', { style: css.dim }, `${s.rows.selected} ${t('rows')}, ${s.source.sheet ? 'rows' : t('lines')} ${s.rows.file_line_first}–${s.rows.file_line_last}`
            + (s.rows.where ? `, where ${JSON.stringify(s.rows.where)}` : '')),
          h('div', { style: { ...css.sec, margin: '6px 0 2px' } }, t('transforms')),
          s.transforms.length ? h('ol', { style: css.ul }, s.transforms.map((r, i) => h('li', { key: i, style: css.mono },
            fmtOp(r)))) : h('div', { style: css.dim }, t('none')))),
        (prov.panels ? prov.panels.map(p => p.reference_marks || []).flat() : prov.reference_marks || []).length > 0 && h('div', { style: css.dim },
          (prov.panels ? prov.panels.map(p => p.reference_marks || []).flat() : prov.reference_marks).map(r => `${r.label}: ${r.positions.join(', ')} (${r.source})`).join('; ')),

        (prov.panels ? prov.panels.filter(p => p.fit).map(p => [p.letter || p.id, p.fit]) : prov.fit ? [['', prov.fit]] : []).map(([letter, f]) =>
          h('div', { key: 'fit' + letter, style: css.card, 'data-fit': f.series },
            h('div', { style: { ...css.sec, margin: '0 0 2px' } }, `${t('fit')} ${letter}`),
            h('div', { style: css.dim }, `${f.background.method} background · ${f.lineshape.name}(${f.lineshape.lorentzian_percent}) · χ²red ${f.quality.chi2_reduced.toFixed(3)} · R² ${f.quality.r2.toFixed(5)}`),
            h('ul', { style: css.ul }, f.components.map(c => h('li', { key: c.id, style: css.mono },
              `${c.id}: ${c.center.value.toFixed(3)} ± ${c.center.sigma.toFixed(3)} eV, FWHM ${c.fwhm.value.toFixed(3)} ± ${c.fwhm.sigma.toFixed(3)}, ${c.area_percent.toFixed(1)} %`))),
            f.constraints.length > 0 && h('div', { style: { ...css.mono, ...css.dim } }, f.constraints.join('; ')))),

        h('div', { style: css.sec }, t('check')),
        check ? h('div', { style: css.card },
          h('div', { style: { display: 'flex', gap: 6 } }, h(Badge, { label: check.passed ? 'passed' : 'blocked', tone: check.passed ? 'pass' : 'fail' }),
            h('span', null, `${check.errors} error, ${check.warnings} warning`)),
          check.issues && check.issues.length > 0 && h('ul', { style: css.ul }, check.issues.slice(0, 20).map((i, k) =>
            h('li', { key: k, style: { color: i.severity === 'error' ? TONE.fail : TONE.stale } }, `[${i.code}] ${i.message}`)))) : h('div', { style: css.dim }, '-'),
      )
    }

    function FiguresPanel(props) {
      const { face } = props
      const info = typeof props.useTabInfo === 'function' ? props.useTabInfo() : undefined
      const [list, setList] = useState({ loading: true, items: [] })
      const [sel, setSel] = useState()
      const [tick, setTick] = useState(0)
      const faceRef = React.useRef(face)
      faceRef.current = face
      const load = useCallback(async (signal) => {
        const face = faceRef.current
        const r = await face.list(DIR, signal)
        if (!r || !r.ok) { setList({ loading: false, items: [], missing: true }); return }
        const names = r.value.entries.filter(e => e.type === 'file' && e.name.endsWith('.provenance.json'))
          .map(e => ({ name: e.name.slice(0, -'.provenance.json'.length), size: e.size }))
        const items = await Promise.all(names.map(async n => {
          const [prov, trace] = await Promise.all([readJson(face, `${DIR}/${n.name}.provenance.json`, signal), readJson(face, `${DIR}/${n.name}.trace.json`, signal)])
          return { name: n.name, prov, trace, version: `${prov && prov.created}|${trace && trace.checked_at}` }
        }))
        if (!signal.aborted) setList({ loading: false, items })
      }, [])
      useEffect(() => {
        const ac = new AbortController()
        load(ac.signal).catch(() => {})
        // poll while visible; catch up at once when the page becomes visible again
        const timer = setInterval(() => { if (document.visibilityState === 'visible') load(ac.signal).catch(() => {}) }, 5000)
        const onVis = () => { if (document.visibilityState === 'visible') load(ac.signal).catch(() => {}) }
        document.addEventListener('visibilitychange', onVis)
        window.addEventListener('focus', onVis)
        return () => { ac.abort(); clearInterval(timer); document.removeEventListener('visibilitychange', onVis); window.removeEventListener('focus', onVis) }
      }, [load, tick])
      const items = list.items
      const current = sel && items.find(i => i.name === sel) ? sel : (items[0] && items[0].name)
      const cur = items.find(i => i.name === current)
      const openFile = info && info.tab && info.tab.actions && props.sessionId
        ? path => info.tab.actions.openResource(`dsh-resource://file/session/${encodeURIComponent(props.sessionId)}/${path.split('/').map(encodeURIComponent).join('/')}`)
        : undefined
      return h('div', { style: css.root, 'data-paper-figures': '' },
        h('div', { style: css.bar }, h('h3', { style: css.h }, `${t('title')} (${items.length})`),
          h('button', { type: 'button', style: css.btn, onClick: () => setTick(x => x + 1) }, t('refresh'))),
        list.loading ? h('div', { style: css.dim }, '…')
          : items.length === 0 ? h('div', { style: css.dim }, t('empty'), h('code', null, `${DIR}/`))
            : h('div', null, items.map(i => h('div', { key: i.name, style: css.row(i.name === current), onClick: () => setSel(i.name), 'data-figure-row': i.name },
              h('span', { style: css.name, title: i.name }, i.name),
              h(Badge, { label: i.prov && i.prov.check && i.prov.check.passed ? 'check ok' : 'check ✗', tone: i.prov && i.prov.check && i.prov.check.passed ? 'pass' : 'fail' }),
              h(Badge, { label: i.trace ? `trace ${i.trace.status}` : 'trace –', tone: i.trace ? i.trace.status : 'not-run' })))),
        cur && h('div', { style: { marginTop: 10 } }, h(Detail, { face, name: cur.name, entryVersion: cur.version + tick, openFile })),
      )
    }

    return {
      inject: ['slots', 'sidebarRightTabs', 'remote', 'remote.workspaceFiles'],
      apply(ctx) {
        ctx.effect(() => ctx.sidebarRightTabs.register({
          id: ID, kind: KIND,
          title: () => t('title'),
          guide: [{ id: 'open', order: 40, title: () => t('title'), description: () => t('guide') }],
        }), 'paper-figures tab type')
        ctx.slots.inject('sidebar.right.pane.tab', () => ctx.slots.register(
          {
            name: 'sidebar.right.pane.tab', key: ID,
            inject: (sessionId) => ({
              face: {
                list: (path, signal) => ctx.remote.workspaceFiles.list(sessionId, path, signal),
                readBytes: (path, signal) => ctx.remote.workspaceFiles.readBytes(sessionId, path, {}, signal),
              },
            }),
          },
          FiguresPanel,
        ))
        console.log('[paper-figures] client: sidebar tab kind', KIND, 'registered')
      },
    }
  },
})
