/* Results: headline tiles (sheet 5) and the detailed charts and table (appendix A).
   Nothing here is invented. Until results/results.json exists, every slot shows "awaiting results".
   Schema: see INTEGRATION.md, section "Results file". */
(function () {
  'use strict';
  const CFG = window.RS_CONFIG;
  const $ = (s) => document.querySelector(s);
  let data = null;

  const PLANNED_TILES = [
    { label: 'Built while links were down', format: 'pct', note: 'vs best baseline' },
    { label: 'Wasted trips', format: 'int', note: 'vs consensus auction' },
    { label: 'Lost results', format: 'int', note: 'never merged' },
    { label: 'Rule violations', format: 'int', note: 'unapproved actions' },
  ];
  const PLANNED_CHARTS = [
    { id: 'timeline', wide: true, title: 'Build progress over time', sub: 'Earth blackout plus rover link loss, same seed for every method', x_label: 'Tick (1 tick = 1 minute)', y_label: '% of blueprint built', y_format: 'pct' },
    { id: 'loss', title: 'Final completion vs packet loss', sub: 'p = 0, 0.2, 0.4, 0.6, 0.8, mean over seeds', x_label: 'Packet loss', x_format: 'pct', y_label: '% built', y_format: 'pct', x: [0, 0.2, 0.4, 0.6, 0.8] },
    { id: 'blackout', title: 'Time to finish vs blackout length', sub: 'Rover links and Earth cut for L ticks', x_label: 'Blackout length L (ticks)', y_label: 'Ticks to finish', y_format: 'int' },
  ];
  const COLS = [
    ['method', 'Method'], ['completion', 'Built', 'pct'], ['makespan', 'Ticks to finish', 'int'], ['wasted', 'Wasted trips', 'int'],
    ['dup_chase', 'Duplicate chases', 'int'], ['idle_pct', 'Idle', 'pct'], ['records', 'Radio records', 'int'], ['violations', 'Violations', 'int'], ['lost', 'Lost results', 'int'],
  ];
  const fmt = (f, v) => window.RSCharts.fmt(f, v);
  const methodName = (k) => (window.RS.methodMap[k] ? window.RS.methodMap[k].name : k);

  function tiles() {
    const host = $('#headlineStats'); if (!host) return;
    host.innerHTML = '';
    const list = data && data.headline && data.headline.length ? data.headline : PLANNED_TILES;
    list.slice(0, 4).forEach((t) => {
      const has = data && t.ours != null;
      const el = document.createElement('div'); el.className = 'stat' + (has ? '' : ' pending');
      const k = document.createElement('p'); k.className = 'stat-k'; k.textContent = t.label;
      const v = document.createElement('p'); v.className = 'stat-v';
      if (has) {
        v.textContent = fmt(t.format, t.ours);
        if (t.baseline != null) { const vs = document.createElement('span'); vs.className = 'vs'; vs.textContent = 'vs ' + fmt(t.format, t.baseline) + (t.baseline_label ? ' ' + t.baseline_label : ''); v.appendChild(vs); }
      } else v.textContent = '—';
      const s = document.createElement('p'); s.className = 'stat-s';
      if (has) s.textContent = t.note || '';
      else { const p = document.createElement('span'); p.className = 'pill'; p.textContent = 'Awaiting results'; s.appendChild(p); s.appendChild(document.createTextNode(' ' + (t.note || ''))); }
      el.append(k, v, s); host.appendChild(el);
    });
  }

  function seriesFrom(obj) {
    const out = [];
    const keys = Object.keys(obj || {});
    CFG.methods.forEach((m) => {
      if (!keys.includes(m.key)) return;
      out.push({ key: m.key, label: m.name, short: m.short, values: obj[m.key], color: window.RS.methodColor(m.key), dash: m.ref === 'lower' ? '2 4' : m.ref === 'upper' ? '6 4' : null, emph: m.key === 'OURS' });
    });
    keys.filter((k) => !window.RS.methodMap[k]).forEach((k) => out.push({ key: k, label: k, short: k, values: obj[k], color: window.RS.cssVar('--ref') }));
    return out;
  }

  function charts() {
    const host = $('#resCharts'); if (!host) return;
    host.innerHTML = '';
    const sweeps = (data && data.sweeps) || [];
    const specs = PLANNED_CHARTS.map((p) => {
      let d = null;
      if (p.id === 'timeline' && data && data.timeline) d = data.timeline;
      else d = sweeps.find((s) => s.id === p.id) || null;
      return Object.assign({}, p, d || {}, { _has: !!d });
    });
    sweeps.filter((s) => !PLANNED_CHARTS.some((p) => p.id === s.id)).forEach((s) => specs.push(Object.assign({ _has: true }, s)));
    specs.forEach((sp) => {
      const fig = document.createElement('figure'); fig.className = 'chartcard' + (sp.wide ? ' wide' : '');
      const h = document.createElement('h4'); h.textContent = sp.title;
      const sub = document.createElement('p'); sub.className = 'csub'; sub.textContent = sp.sub || '';
      const box = document.createElement('div');
      const lg = document.createElement('div'); lg.className = 'legend';
      fig.append(h, sub, box, lg); host.appendChild(fig);
      const series = sp._has ? seriesFrom(sp.series) : [];
      window.RSCharts.line(box, {
        x: sp._has ? sp.x : [], series, xLabel: sp.x_label, yLabel: sp.y_label, yFormat: sp.y_format, xFormat: sp.x_format,
        yMin: 0, yMax: sp.y_format === 'pct' ? 1 : undefined, bands: sp.bands, height: sp.wide ? 250 : 230,
        empty: 'Awaiting results from the team environment', xName: sp.x_label,
      });
      (series.length ? series : CFG.methods.map((m) => ({ label: m.name, color: window.RS.methodColor(m.key), dash: m.ref ? (m.ref === 'lower' ? '2 4' : '6 4') : null }))).forEach((s) => {
        const sp2 = document.createElement('span'); const i = document.createElement('i'); i.style.borderTopColor = s.color; if (s.dash) i.style.borderTopStyle = 'dashed';
        sp2.append(i, document.createTextNode(s.label)); lg.appendChild(sp2);
      });
    });
  }

  function faultsTable() {
    const t = $('#resFaults'); if (!t) return;
    const ft = data && data.faults_table;
    t.closest('.table-wrap').hidden = !ft;
    if (!ft) return;
    t.innerHTML = '';
    const cap = document.createElement('caption'); cap.textContent = ft.caption; t.appendChild(cap);
    const thead = document.createElement('thead'), tr = document.createElement('tr');
    ['Method', ...ft.columns].forEach((c) => { const th = document.createElement('th'); th.scope = 'col'; th.textContent = c; tr.appendChild(th); });
    thead.appendChild(tr); t.appendChild(thead);
    const tb = document.createElement('tbody');
    ft.rows.forEach((row) => {
      const r = document.createElement('tr'); if (row.method === 'OURS') r.className = 'ours';
      const th = document.createElement('th'); th.scope = 'row'; th.textContent = methodName(row.method); r.appendChild(th);
      row.values.forEach((v) => { const td = document.createElement('td'); td.textContent = fmt('pct', v); r.appendChild(td); });
      tb.appendChild(r);
    });
    t.appendChild(tb);
  }

  function table() {
    const t = $('#resTable'); if (!t) return;
    t.querySelectorAll('thead, tbody').forEach((x) => x.remove());
    const cap = t.querySelector('caption');
    if (cap) cap.textContent = (data && data.table_caption) || 'Per-method summary, mean over seeds';
    const thead = document.createElement('thead'), tr = document.createElement('tr');
    COLS.forEach((c) => { const th = document.createElement('th'); th.scope = 'col'; th.textContent = c[1]; tr.appendChild(th); });
    thead.appendChild(tr); t.appendChild(thead);
    const tb = document.createElement('tbody');
    const rows = data && data.table && data.table.length ? data.table : null;
    if (!rows) {
      const r = document.createElement('tr'), td = document.createElement('td'); td.colSpan = COLS.length; td.className = 'empty'; td.textContent = 'Awaiting results from the team environment';
      r.appendChild(td); tb.appendChild(r);
    } else rows.forEach((row) => {
      const r = document.createElement('tr'); if (row.method === 'OURS') r.className = 'ours';
      COLS.forEach((c) => { const td = document.createElement(c[0] === 'method' ? 'th' : 'td'); if (c[0] === 'method') { td.scope = 'row'; td.textContent = methodName(row.method); } else td.textContent = fmt(c[2], row[c[0]]); r.appendChild(td); });
      tb.appendChild(r);
    });
    t.appendChild(tb);
  }

  function renderAll() {
    tiles(); charts(); table(); faultsTable();
    $('#resSource').textContent = data ? 'Source: ' + (data.source || 'results file') : 'Source: awaiting the team environment';
    $('#resStatus').textContent = data ? 'Loaded results from ' + (data.source || 'file') + (data.generated ? ', generated ' + data.generated : '') + '. Load another file:' : 'No results loaded yet. They appear automatically once results/results.json exists, or load a file:';
  }
  function accept(obj, origin) {
    if (!obj || typeof obj !== 'object') throw new Error('Not a JSON object');
    data = obj; if (!data.source) data.source = origin;
    renderAll();
  }

  document.addEventListener('DOMContentLoaded', () => {
    renderAll();
    if (location.protocol.startsWith('http')) {
      fetch(CFG.api + '/results', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((j) => { if (j && !j.none) accept(j, 'results/results.json'); }).catch(() => {});
    }
    $('#resultsFile').addEventListener('change', (e) => {
      const f = e.target.files[0]; if (!f) return;
      f.text().then((txt) => accept(JSON.parse(txt), f.name)).catch((err) => { $('#resStatus').textContent = 'Could not read ' + f.name + ': ' + err.message + '. Check it matches the schema in INTEGRATION.md.'; });
    });
    let rz = null;
    window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(charts, 150); });
    window.addEventListener('rs-theme', renderAll);
  });
  window.RSResults = { accept };
})();
