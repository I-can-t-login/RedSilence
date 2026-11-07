/* Earth-Mars geometry from J2000 orbital elements (coplanar approximation, good to a few percent).
   Used for the live delay readout on sheet 1 and the orbit graphic on sheet 2. */
(function () {
  'use strict';
  const D2R = Math.PI / 180, AU_KM = 149.597870e6, LIGHT_S_PER_AU = 499.005;
  const EL = {
    earth: { a: 1.00000261, e: 0.01671123, L: 100.46457166, Ld: 35999.37244981, w: 102.93768193, wd: 0.32327364 },
    mars: { a: 1.52371034, e: 0.0933941, L: -4.55343205, Ld: 19140.30268499, w: -23.94362959, wd: 0.44441088 },
  };
  const BLACKOUT_DEG = 2; // Mars within ~2 degrees of the Sun as seen from Earth: commanding stops

  const jd = (d) => d.getTime() / 86400000 + 2440587.5;
  function pos(p, date) {
    const T = (jd(date) - 2451545) / 36525, o = EL[p];
    const L = o.L + o.Ld * T, w = o.w + o.wd * T;
    const M = ((L - w) % 360) * D2R;
    let E = M;
    for (let i = 0; i < 8; i++) E -= (E - o.e * Math.sin(E) - M) / (1 - o.e * Math.cos(E));
    const xp = o.a * (Math.cos(E) - o.e), yp = o.a * Math.sqrt(1 - o.e * o.e) * Math.sin(E), W = w * D2R;
    return [xp * Math.cos(W) - yp * Math.sin(W), xp * Math.sin(W) + yp * Math.cos(W)];
  }
  function info(date) {
    const e = pos('earth', date), m = pos('mars', date);
    const dx = m[0] - e[0], dy = m[1] - e[1], dist = Math.hypot(dx, dy);
    const cos = (-e[0] * dx - e[1] * dy) / (Math.hypot(e[0], e[1]) * dist);
    const elong = Math.acos(Math.max(-1, Math.min(1, cos))) / D2R;
    return { e, m, distAU: dist, delayS: dist * LIGHT_S_PER_AU, elong, blackout: elong < BLACKOUT_DEG };
  }
  function nextBlackout(from) {
    let start = null;
    for (let i = 0; i < 1000; i++) {
      const d = new Date(from.getTime() + i * 86400000), b = info(d).blackout;
      if (b && !start) start = d;
      if (!b && start) return { start, end: d, days: Math.round((d - start) / 86400000) };
    }
    return null;
  }
  const fmtDelay = (s) => { const m = Math.floor(s / 60), r = Math.round(s - m * 60); return m + ' min ' + String(r).padStart(2, '0') + ' s'; };
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const fmtDate = (d) => d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();

  // ---------- sheet 1 live readout ----------
  function liveReadout() {
    const now = new Date(), i = info(now);
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    set('liveDelay', fmtDelay(i.delayS));
    set('liveDist', Math.round(i.distAU * AU_KM / 1e6).toLocaleString('en-GB'));
    const nb = i.blackout ? { start: now, days: 0 } : nextBlackout(now);
    if (nb) set('nextConj', MONTHS[nb.start.getUTCMonth()] + ' ' + nb.start.getUTCFullYear() + (nb.days ? ', about ' + nb.days + ' days' : ''));
    if (i.blackout) set('nextConj', 'happening now');
  }

  // ---------- sheet 2 orbit graphic ----------
  const NS = 'http://www.w3.org/2000/svg';
  const mk = (tag, attrs, parent) => { const el = document.createElementNS(NS, tag); for (const k in attrs) el.setAttribute(k, attrs[k]); if (parent) parent.appendChild(el); return el; };
  function mountOrbit() {
    const svg = document.getElementById('orbitSvg');
    if (!svg) return;
    const C = 200, S = 104; // centre, px per AU
    const P = (xy) => [C + xy[0] * S, C - xy[1] * S];
    const defs = mk('defs', {}, svg);
    const g = mk('radialGradient', { id: 'sunGlow' }, defs);
    mk('stop', { offset: '0%', 'stop-color': '#fff3c4' }, g);
    mk('stop', { offset: '35%', 'stop-color': '#ffc24d', 'stop-opacity': '0.9' }, g);
    mk('stop', { offset: '100%', 'stop-color': '#ff7a3d', 'stop-opacity': '0' }, g);
    // orbits
    const base = new Date(Date.UTC(2026, 0, 1));
    for (const [p, days, cls] of [['earth', 366, 'var(--signal)'], ['mars', 688, 'var(--mars)']]) {
      let d = '';
      for (let i = 0; i <= days; i += 3) { const [x, y] = P(pos(p, new Date(base.getTime() + i * 86400000))); d += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1); }
      mk('path', { d: d + 'Z', fill: 'none', stroke: cls, 'stroke-opacity': '0.35', 'stroke-width': '1', 'stroke-dasharray': '2 4' }, svg);
    }
    mk('circle', { cx: C, cy: C, r: 34, fill: 'url(#sunGlow)' }, svg);
    mk('circle', { cx: C, cy: C, r: 9, fill: '#ffd166' }, svg);
    mk('text', { x: C, y: C + 26, 'text-anchor': 'middle', class: 'olbl', fill: 'var(--ink-2)' }, svg).textContent = 'Sun';
    const link = mk('line', { 'stroke-width': '2', stroke: 'var(--signal)' }, svg);
    const pulses = [0, 1, 2, 3].map(() => mk('circle', { r: 2.6, fill: 'var(--signal)' }, svg));
    const earth = mk('circle', { r: 7, fill: 'var(--signal)', stroke: 'var(--plate)', 'stroke-width': 2 }, svg);
    const mars = mk('circle', { r: 6, fill: 'var(--mars)', stroke: 'var(--plate)', 'stroke-width': 2 }, svg);
    const eL = mk('text', { class: 'olbl', fill: 'var(--ink)' }, svg); eL.textContent = 'Earth';
    const mL = mk('text', { class: 'olbl', fill: 'var(--ink)' }, svg); mL.textContent = 'Mars';
    const dL = mk('text', { class: 'olbl mono', 'text-anchor': 'middle', fill: 'var(--ink-2)' }, svg);
    const warn = mk('text', { x: C, y: 30, 'text-anchor': 'middle', class: 'olbl warnlbl', fill: 'var(--critical)' }, svg);
    const style = mk('style', {}, svg);
    style.textContent = '.olbl{font:600 11px "Martian Mono",Consolas,monospace}.warnlbl{font-size:12px;letter-spacing:.06em}';

    const range = document.getElementById('orbitDate'), lbl = document.getElementById('orbitDateLbl');
    const delayEl = document.getElementById('orbitDelay'), stateEl = document.getElementById('orbitState');
    const start = new Date(Date.UTC(2025, 10, 1));
    const today = new Date();
    const todayIdx = Math.round((today - start) / 86400000);
    range.max = 4 * 365;
    range.value = Math.max(0, Math.min(+range.max, todayIdx));
    let cur = null;
    function draw() {
      const d = new Date(start.getTime() + +range.value * 86400000);
      const i = info(d); cur = i;
      const [ex, ey] = P(i.e), [mx, my] = P(i.m);
      earth.setAttribute('cx', ex); earth.setAttribute('cy', ey);
      mars.setAttribute('cx', mx); mars.setAttribute('cy', my);
      eL.setAttribute('x', ex + 10); eL.setAttribute('y', ey - 10);
      mL.setAttribute('x', mx + 9); mL.setAttribute('y', my - 9);
      link.setAttribute('x1', ex); link.setAttribute('y1', ey); link.setAttribute('x2', mx); link.setAttribute('y2', my);
      link.setAttribute('stroke', i.blackout ? 'var(--critical)' : 'var(--signal)');
      link.setAttribute('stroke-dasharray', i.blackout ? '3 5' : 'none');
      link.setAttribute('stroke-opacity', i.blackout ? '0.9' : '0.55');
      dL.setAttribute('x', (ex + mx) / 2); dL.setAttribute('y', (ey + my) / 2 - 8);
      dL.textContent = i.distAU.toFixed(2) + ' AU';
      warn.textContent = i.blackout ? 'SUN IN THE WAY: NO COMMANDS' : '';
      lbl.textContent = fmtDate(d);
      delayEl.textContent = (i.delayS / 60).toFixed(1) + ' min';
      stateEl.textContent = i.blackout ? 'Blackout: ' + i.elong.toFixed(1) + '° from Sun' : 'Link open';
      stateEl.dataset.state = i.blackout ? 'dark' : 'ok';
    }
    range.addEventListener('input', draw);
    document.getElementById('orbitToday').addEventListener('click', () => { range.value = Math.max(0, Math.min(+range.max, todayIdx)); stopPlay(); draw(); });
    const playBtn = document.getElementById('orbitPlay');
    let playing = false, last = 0;
    function stopPlay() { playing = false; playBtn.setAttribute('aria-pressed', 'false'); playBtn.textContent = 'Play 2 years'; }
    playBtn.addEventListener('click', () => {
      playing = !playing;
      playBtn.setAttribute('aria-pressed', String(playing));
      playBtn.textContent = playing ? 'Pause' : 'Play 2 years';
      if (playing && +range.value >= +range.max - 2) range.value = 0;
    });
    draw();

    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let visible = false;
    new IntersectionObserver((es) => { visible = es[0].isIntersecting; }, { threshold: 0.1 }).observe(svg);
    let phase = 0;
    function tick(ts) {
      requestAnimationFrame(tick);
      if (!visible) return;
      const dt = Math.min(64, ts - (last || ts)); last = ts;
      if (playing) {
        // two years in about 18 seconds, slowing down near a blackout so the audience sees it
        const slow = cur && cur.elong < 8 ? 0.25 : 1;
        range.value = Math.min(+range.max, +range.value + dt * 0.04 * slow * 1.0);
        if (+range.value >= +range.max) stopPlay();
        draw();
      }
      if (!cur || reduce) { pulses.forEach((p) => p.setAttribute('r', 0)); return; }
      // pulses travel at a speed proportional to the real delay (longer delay, slower pulse)
      phase += dt / (cur.delayS * 2.2);
      const [ex, ey] = P(cur.e), [mx, my] = P(cur.m);
      pulses.forEach((p, k) => {
        const f = (phase + k / pulses.length) % 1;
        if (cur.blackout) { p.setAttribute('r', 0); return; }
        p.setAttribute('r', 2.6);
        p.setAttribute('cx', ex + (mx - ex) * f); p.setAttribute('cy', ey + (my - ey) * f);
      });
    }
    requestAnimationFrame(tick);
  }

  window.RSOrbit = { info, nextBlackout, fmtDelay };
  document.addEventListener('DOMContentLoaded', () => { liveReadout(); mountOrbit(); setInterval(liveReadout, 30000); });
})();
