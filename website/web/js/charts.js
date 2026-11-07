/* Minimal SVG line charts: one y-axis, thin 2px lines, recessive grid, crosshair tooltip, empty state. */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const mk = (tag, attrs, parent) => { const el = document.createElementNS(NS, tag); for (const k in attrs) el.setAttribute(k, attrs[k]); if (parent) parent.appendChild(el); return el; };
  const css = (n) => window.RS.cssVar(n);
  let tip = null;
  function tipEl() { if (!tip) { tip = document.createElement('div'); tip.className = 'charttip'; tip.hidden = true; document.body.appendChild(tip); } return tip; }

  function niceTicks(min, max, n) {
    const span = max - min || 1, step0 = span / Math.max(1, n), mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) || 10 * mag;
    const out = [];
    for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }
  const fmt = (f, v) => v == null || Number.isNaN(v) ? '—'
    : f === 'pct' ? Math.round(v * 100) + '%' : f === 'pct1' ? (v * 100).toFixed(1) + '%'
    : f === 'dec2' ? v.toFixed(2) : f === 'dec1' ? v.toFixed(1) : f === 'int' ? Math.round(v).toLocaleString('en-GB')
    : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-GB') : (Math.round(v * 10) / 10).toString();

  /**
   * opts: { x:[...], series:[{key,label,values,color,dash,emph}], xLabel, yLabel, yFormat, xFormat,
   *         yMin, yMax, bands:[{start,end,label}], empty:'text', height, labels:boolean }
   */
  function line(host, opts) {
    host.innerHTML = '';
    const Wd = Math.max(280, host.clientWidth || 600), Hd = opts.height || 240;
    const m = { l: 46, r: opts.labels === false ? 14 : 64, t: 12, b: 38 };
    const svg = mk('svg', { viewBox: `0 0 ${Wd} ${Hd}`, role: 'img', 'aria-label': opts.aria || opts.yLabel || 'chart' }, host);
    const pw = Wd - m.l - m.r, ph = Hd - m.t - m.b;
    const series = (opts.series || []).filter((s) => s.values && s.values.some((v) => v != null));
    const xs = opts.x || [];
    const empty = !series.length || !xs.length;
    const xMin = empty ? 0 : Math.min(...xs), xMax = empty ? 1 : Math.max(...xs);
    let yMin = opts.yMin != null ? opts.yMin : 0, yMax = opts.yMax;
    if (yMax == null) { yMax = empty ? 1 : Math.max(...series.flatMap((s) => s.values.filter((v) => v != null))); yMax = yMax <= 0 ? 1 : yMax * 1.08; }
    const X = (v) => m.l + (xMax === xMin ? 0 : ((v - xMin) / (xMax - xMin)) * pw);
    const Y = (v) => m.t + ph - ((v - yMin) / (yMax - yMin || 1)) * ph;
    const ink = css('--chart-ink'), grid = css('--chart-grid'), axis = css('--chart-axis');
    const font = '500 10px "Martian Mono", Consolas, monospace';
    // bands (e.g. blackout intervals)
    (opts.bands || []).forEach((b) => {
      if (empty && !opts.bandsWhenEmpty) return;
      const x0 = X(Math.max(xMin, b.start)), x1 = X(Math.min(xMax, b.end == null ? xMax : b.end));
      if (x1 <= x0) return;
      mk('rect', { x: x0, y: m.t, width: x1 - x0, height: ph, fill: b.color || css('--critical'), 'fill-opacity': '0.09' }, svg);
      const t = mk('text', { x: x0 + 4, y: m.t + 11, fill: ink, style: `font:${font}` }, svg); t.textContent = b.label || '';
    });
    // grid + y ticks
    const yt = niceTicks(yMin, yMax, 4);
    const showY = !empty || opts.yFormat === 'pct' || opts.yMax != null;
    yt.forEach((v) => {
      mk('line', { x1: m.l, x2: m.l + pw, y1: Y(v), y2: Y(v), stroke: grid, 'stroke-width': 1 }, svg);
      if (!showY) return;
      const t = mk('text', { x: m.l - 8, y: Y(v) + 3, 'text-anchor': 'end', fill: ink, style: `font:${font}` }, svg); t.textContent = fmt(opts.yFormat, v);
    });
    mk('line', { x1: m.l, x2: m.l + pw, y1: m.t + ph, y2: m.t + ph, stroke: axis, 'stroke-width': 1 }, svg);
    // x ticks
    const xt = opts.xTicks || (empty ? [] : (xs.length <= 8 ? xs : niceTicks(xMin, xMax, 6)));
    xt.forEach((v) => { const t = mk('text', { x: X(v), y: m.t + ph + 16, 'text-anchor': 'middle', fill: ink, style: `font:${font}` }, svg); t.textContent = opts.xFormat === 'pct' ? Math.round(v * 100) + '%' : String(v); });
    if (opts.xLabel) { const t = mk('text', { x: m.l + pw / 2, y: Hd - 4, 'text-anchor': 'middle', fill: ink, style: `font:${font}` }, svg); t.textContent = opts.xLabel; }
    if (opts.yLabel) { const t = mk('text', { x: 12, y: m.t + ph / 2, 'text-anchor': 'middle', fill: ink, transform: `rotate(-90 12 ${m.t + ph / 2})`, style: `font:${font}` }, svg); t.textContent = opts.yLabel; }
    if (empty) {
      const t = mk('text', { x: m.l + pw / 2, y: m.t + ph / 2, 'text-anchor': 'middle', fill: css('--muted'), style: 'font:600 12px "Martian Mono", Consolas, monospace' }, svg);
      t.textContent = opts.empty || 'Awaiting results';
      return svg;
    }
    // lines: references first, emphasised last
    const order = series.slice().sort((a, b) => (a.emph ? 1 : 0) - (b.emph ? 1 : 0));
    order.forEach((s) => {
      let d = '', pen = false;
      s.values.forEach((v, i) => { if (v == null || xs[i] == null) { pen = false; return; } d += (pen ? 'L' : 'M') + X(xs[i]).toFixed(1) + ' ' + Y(v).toFixed(1); pen = true; });
      mk('path', { d, fill: 'none', stroke: s.color, 'stroke-width': s.emph ? 2.5 : 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', 'stroke-dasharray': s.dash || 'none' }, svg);
      if (xs.length <= 8) s.values.forEach((v, i) => { if (v != null) mk('circle', { cx: X(xs[i]), cy: Y(v), r: 3.5, fill: s.color, stroke: css('--plate'), 'stroke-width': 2 }, svg); });
    });
    // direct labels at the line ends, nudged apart so they never collide
    if (opts.labels !== false) {
      const ends = series.map((s) => { let i = s.values.length - 1; while (i >= 0 && s.values[i] == null) i--; return i < 0 ? null : { s, y: Y(s.values[i]), x: X(xs[i]) }; }).filter(Boolean).sort((a, b) => a.y - b.y);
      for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 12) ends[i].y = ends[i - 1].y + 12;
      ends.forEach((e) => { const t = mk('text', { x: e.x + 8, y: e.y + 3, fill: ink, style: `font:${e.s.emph ? '700' : '500'} 10px "Martian Mono", Consolas, monospace` }, svg); t.textContent = e.s.short || e.s.label; });
    }
    // crosshair + tooltip
    const cross = mk('line', { y1: m.t, y2: m.t + ph, stroke: axis, 'stroke-width': 1, visibility: 'hidden' }, svg);
    const hit = mk('rect', { x: m.l, y: m.t, width: pw, height: ph, fill: 'transparent' }, svg);
    hit.addEventListener('mousemove', (ev) => {
      const r = svg.getBoundingClientRect(), px = ((ev.clientX - r.left) / r.width) * Wd;
      let bi = 0, bd = Infinity;
      xs.forEach((v, i) => { const d = Math.abs(X(v) - px); if (d < bd) { bd = d; bi = i; } });
      cross.setAttribute('x1', X(xs[bi])); cross.setAttribute('x2', X(xs[bi])); cross.setAttribute('visibility', 'visible');
      const tp = tipEl(); tp.hidden = false;
      tp.innerHTML = '';
      const h = document.createElement('b'); h.textContent = (opts.xName || opts.xLabel || 'x') + ': ' + (opts.xFormat === 'pct' ? Math.round(xs[bi] * 100) + '%' : xs[bi]); tp.appendChild(h);
      series.slice().sort((a, b) => (b.values[bi] ?? -1) - (a.values[bi] ?? -1)).forEach((s) => {
        const row = document.createElement('div'); const l = document.createElement('span'); const i = document.createElement('i'); i.style.background = s.color;
        l.append(i, document.createTextNode(s.short || s.label)); const v = document.createElement('span'); v.textContent = fmt(opts.yFormat, s.values[bi]);
        row.append(l, v); tp.appendChild(row);
      });
      tp.style.left = Math.min(window.innerWidth - 200, ev.clientX + 14) + 'px'; tp.style.top = (ev.clientY + 14) + 'px';
    });
    hit.addEventListener('mouseleave', () => { cross.setAttribute('visibility', 'hidden'); tipEl().hidden = true; });
    return svg;
  }

  window.RSCharts = { line, fmt };
})();
