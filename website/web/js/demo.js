/* Live demo: talks to the Python bridge (/api) or plays a recorded run, and draws whatever frames the
   team's environment sends. The frame format is documented in INTEGRATION.md. No simulation happens here. */
(function () {
  'use strict';
  const CFG = window.RS_CONFIG;
  const $ = (s, el) => (el || document).querySelector(s);
  const css = (n) => window.RS.cssVar(n);
  const API = CFG.api;
  const isHttp = location.protocol.startsWith('http');

  // ---------------------------------------------------------------- API client (live mode)
  async function call(method, path, body) {
    const r = await fetch(API + path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined, cache: 'no-store' });
    let j = null; try { j = await r.json(); } catch (e) { /* empty body */ }
    if (!r.ok) throw new Error((j && j.error) || r.status + ' ' + r.statusText);
    return j;
  }
  const api = {
    status: () => call('GET', '/status'),
    create: (b) => call('POST', '/sessions', b),
    step: (id, n) => call('POST', '/sessions/' + encodeURIComponent(id) + '/step', { n }),
    control: (id, cmd) => call('POST', '/sessions/' + encodeURIComponent(id) + '/control', { cmd }),
    close: (id) => call('DELETE', '/sessions/' + encodeURIComponent(id)).catch(() => {}),
  };

  // ---------------------------------------------------------------- state
  const S = {
    mode: 'live', connected: false, status: null, replay: null,
    cmp: 'B1', scenario: 'normal', seed: 1, speed: 4, playing: false, busy: false,
    toggles: {}, arenas: [], log: [], lastChart: 0,
  };
  const arenaEls = Array.from(document.querySelectorAll('.arena'));

  // ---------------------------------------------------------------- renderer
  const KIND = { pad: '#d9a27a', wall: '#f1c9ad', solar: '#5aa7ff', apron: '#b5bec8' };
  function drawArena(a) {
    const cv = a.el.querySelector('canvas'), ctx = cv.getContext('2d');
    const r = cv.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
    if (cv.width !== Math.round(r.width * dpr) || cv.height !== Math.round(r.height * dpr)) { cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const Wp = r.width, Hp = r.height;
    ctx.clearRect(0, 0, Wp, Hp);
    const w = a.world, f = a.frame;
    const ink = css('--ink'), muted = css('--muted'), line = css('--line'), crit = css('--critical'), signal = css('--signal'), warn = css('--warn');
    if (!w) { // idle plate: a faint grid so the empty arena still reads as a site plan
      ctx.strokeStyle = line; ctx.lineWidth = 1;
      for (let x = 0; x <= Wp; x += Wp / 32) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, Hp); ctx.stroke(); }
      for (let y = 0; y <= Hp; y += Hp / 20) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(Wp, y); ctx.stroke(); }
      return;
    }
    const cs = Math.min(Wp / w.w, Hp / w.h), ox = (Wp - cs * w.w) / 2, oy = (Hp - cs * w.h) / 2;
    const cx = (x) => ox + (x + 0.5) * cs, cy = (y) => oy + (y + 0.5) * cs;
    // terrain
    const terr = w.terrain || [];
    for (let y = 0; y < w.h; y++) {
      const row = terr[y] || '';
      for (let x = 0; x < w.w; x++) {
        const ch = row[x] || '.';
        const px = ox + x * cs, py = oy + y * cs;
        if (ch === '#') { ctx.fillStyle = 'rgba(120,110,100,0.55)'; ctx.beginPath(); ctx.arc(px + cs / 2, py + cs / 2, cs * 0.38, 0, 6.283); ctx.fill(); }
        else if (ch === 'o') { ctx.fillStyle = 'rgba(0,0,0,0.35)'; ctx.fillRect(px, py, cs, cs); }
        else if (ch === 'x') {
          ctx.fillStyle = 'rgba(226,80,79,0.10)'; ctx.fillRect(px, py, cs, cs);
          ctx.strokeStyle = 'rgba(226,80,79,0.45)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(px, py + cs); ctx.lineTo(px + cs, py); ctx.stroke();
        }
      }
    }
    // grid
    ctx.strokeStyle = line; ctx.lineWidth = 0.5;
    for (let x = 0; x <= w.w; x++) { ctx.beginPath(); ctx.moveTo(ox + x * cs, oy); ctx.lineTo(ox + x * cs, oy + w.h * cs); ctx.stroke(); }
    for (let y = 0; y <= w.h; y++) { ctx.beginPath(); ctx.moveTo(ox, oy + y * cs); ctx.lineTo(ox + w.w * cs, oy + y * cs); ctx.stroke(); }
    // blueprint and built cells
    const cells = f ? cellStates(f, w) : {};
    (w.tasks || []).forEach((t) => {
      const st = cells[t.id] || 0, col = KIND[t.kind] || muted;
      const px = ox + t.x * cs, py = oy + t.y * cs;
      if (st) {
        ctx.fillStyle = col; ctx.fillRect(px + 1, py + 1, cs - 2, cs - 2);
        if (st >= 2) { ctx.strokeStyle = 'rgba(0,0,0,0.45)'; ctx.lineWidth = 1.5; ctx.strokeRect(px + 3, py + 3, cs - 6, cs - 6); }
      } else {
        ctx.setLineDash([2, 2]); ctx.strokeStyle = col; ctx.globalAlpha = 0.55; ctx.lineWidth = 1; ctx.strokeRect(px + 1.5, py + 1.5, cs - 3, cs - 3); ctx.setLineDash([]); ctx.globalAlpha = 1;
      }
    });
    if (f && f.overlay && f.overlay.recheck) f.overlay.recheck.forEach((id) => { const t = taskById(w, id); if (!t) return; ctx.strokeStyle = warn; ctx.lineWidth = 2; ctx.strokeRect(ox + t.x * cs + 1, oy + t.y * cs + 1, cs - 2, cs - 2); });
    if (f && f.markers) f.markers.forEach((v, id) => { if (v >= 0 && v !== null) { const t = taskById(w, id); if (!t) return; ctx.fillStyle = warn; ctx.beginPath(); ctx.moveTo(cx(t.x) - cs * 0.2, cy(t.y) + cs * 0.3); ctx.lineTo(cx(t.x) - cs * 0.2, cy(t.y) - cs * 0.3); ctx.lineTo(cx(t.x) + cs * 0.25, cy(t.y) - cs * 0.15); ctx.lineTo(cx(t.x) - cs * 0.2, cy(t.y)); ctx.fill(); } });
    // fixtures
    const label = (txt, x, y, color) => { ctx.fillStyle = color || ink; ctx.font = `700 ${Math.max(8, cs * 0.5)}px "Martian Mono", Consolas, monospace`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(txt, cx(x), cy(y)); };
    const box = (p, color) => { ctx.fillStyle = color; ctx.fillRect(ox + p.x * cs + 1, oy + p.y * cs + 1, cs - 2, cs - 2); };
    if (w.depot) { box(w.depot, 'rgba(255,122,61,0.35)'); label('D', w.depot.x, w.depot.y); }
    (w.stockpiles || []).forEach((p) => { box(p, 'rgba(255,122,61,0.22)'); label('S', p.x, p.y); });
    if (w.charger) { box(w.charger, 'rgba(12,163,12,0.25)'); label('C', w.charger.x, w.charger.y); }
    if (w.base) { box(w.base, 'rgba(140,200,255,0.25)'); label('B', w.base.x, w.base.y, signal); }
    (w.beacons || []).forEach((p) => { ctx.strokeStyle = signal; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(cx(p.x), cy(p.y) + cs * 0.35); ctx.lineTo(cx(p.x), cy(p.y) - cs * 0.35); ctx.moveTo(cx(p.x) - cs * 0.25, cy(p.y) + cs * 0.35); ctx.lineTo(cx(p.x), cy(p.y) - cs * 0.1); ctx.lineTo(cx(p.x) + cs * 0.25, cy(p.y) + cs * 0.35); ctx.stroke(); });
    if (!f) return;
    // dust storm
    if (f.ctl && f.ctl.dust) {
      const d = w.dust_rect || w.dustRect || { x0: 0, y0: 0, x1: w.w - 1, y1: w.h - 1 };
      ctx.fillStyle = 'rgba(210,150,90,0.16)'; ctx.fillRect(ox + d.x0 * cs, oy + d.y0 * cs, (d.x1 - d.x0 + 1) * cs, (d.y1 - d.y0 + 1) * cs);
    }
    // radio links
    const pos = agentPositions(w, f);
    (f.links || []).forEach((l) => {
      let p1, p2, q;
      if (l.length >= 5) { p1 = { x: l[0], y: l[1] }; p2 = { x: l[2], y: l[3] }; q = l[4]; } else { p1 = pos[l[0]]; p2 = pos[l[1]]; q = l[2] == null ? 1 : l[2]; }
      if (!p1 || !p2) return;
      ctx.strokeStyle = signal; ctx.globalAlpha = 0.15 + 0.45 * q; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(cx(p1.x), cy(p1.y)); ctx.lineTo(cx(p2.x), cy(p2.y)); ctx.stroke(); ctx.globalAlpha = 1;
    });
    // ghosts (silent teammates as one rover predicts them)
    ((f.overlay && f.overlay.ghosts) || []).forEach((g) => {
      ctx.setLineDash([3, 3]); ctx.strokeStyle = muted; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(cx(g.x), cy(g.y), Math.max(cs * 0.45, (g.r || 0) * cs + cs * 0.45), 0, 6.283); ctx.stroke(); ctx.setLineDash([]);
    });
    // rovers
    const accent = window.RS.methodColor(a.method);
    (f.rovers || []).forEach((rv) => {
      const x = cx(rv.x), y = cy(rv.y), rad = cs * 0.4;
      const t = rv.task != null && rv.task >= 0 ? taskById(w, rv.task) : null;
      if (t && rv.status === 'ok') { ctx.setLineDash([2, 3]); ctx.strokeStyle = accent; ctx.globalAlpha = 0.6; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(cx(t.x), cy(t.y)); ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1; }
      const fill = rv.status === 'dead' ? crit : rv.status === 'stuck' ? warn : (rv.status === 'ok' || !rv.status) ? ink : muted;
      ctx.fillStyle = fill; ctx.beginPath(); ctx.arc(x, y, rad, 0, 6.283); ctx.fill();
      ctx.strokeStyle = accent; ctx.lineWidth = 2; ctx.stroke();
      if (rv.lease != null) { ctx.strokeStyle = accent; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(x, y, rad + 3, -Math.PI / 2, -Math.PI / 2 + 6.283 * rv.lease); ctx.stroke(); }
      ctx.fillStyle = css('--plate'); ctx.font = `700 ${Math.max(7, cs * 0.46)}px "Martian Mono", Consolas, monospace`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(rv.status === 'dead' ? '×' : String(rv.label || (typeof rv.id === 'number' ? rv.id + 1 : rv.id)), x, y + 0.5);
      if (rv.carrying) { ctx.fillStyle = KIND.pad; ctx.fillRect(x + rad * 0.45, y - rad * 1.15, rad * 0.7, rad * 0.7); }
      if (rv.foreman === rv.id) { ctx.fillStyle = accent; ctx.beginPath(); ctx.moveTo(x - rad * 0.6, y - rad * 1.1); ctx.lineTo(x - rad * 0.3, y - rad * 1.6); ctx.lineTo(x, y - rad * 1.2); ctx.lineTo(x + rad * 0.3, y - rad * 1.6); ctx.lineTo(x + rad * 0.6, y - rad * 1.1); ctx.fill(); }
    });
    // recent events with a position flash briefly
    a.flashes = (a.flashes || []).filter((fl) => f.tick - fl.tick < 12);
    a.flashes.forEach((fl) => { const k = 1 - (f.tick - fl.tick) / 12; ctx.strokeStyle = fl.color; ctx.globalAlpha = k; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(cx(fl.x), cy(fl.y), cs * (0.6 + (1 - k) * 1.2), 0, 6.283); ctx.stroke(); ctx.globalAlpha = 1; });
    // Earth link badge
    if (f.earth) {
      ctx.font = '600 10px "Martian Mono", Consolas, monospace'; ctx.textAlign = 'left'; ctx.textBaseline = 'top';
      ctx.fillStyle = f.earth.up ? signal : crit;
      ctx.fillText(f.earth.up ? 'EARTH LINK' : 'EARTH SILENT' + (f.earth.queued ? ' · ' + f.earth.queued + ' waiting' : ''), ox + 6, oy + 5);
      if (f.ctl && f.ctl.mesh === false) { ctx.fillStyle = crit; ctx.fillText('ROVER RADIO CUT', ox + 6, oy + 18); }
    }
  }
  function cellStates(f, w) {
    if (f._cells) return f._cells;
    const out = {};
    if (Array.isArray(f.cells)) f.cells.forEach((v, i) => { if (v) out[(w.tasks[i] || { id: i }).id] = v; });
    else if (f.built && typeof f.built === 'object') Object.keys(f.built).forEach((k) => { const v = f.built[k]; out[k] = v === 'bonded' ? 2 : v ? 1 : 0; });
    f._cells = out;
    return out;
  }
  function taskById(w, id) { if (!w._byId) { w._byId = {}; (w.tasks || []).forEach((t) => { w._byId[t.id] = t; }); } return w._byId[id]; }
  function agentPositions(w, f) {
    const p = {};
    (w.beacons || []).forEach((b) => { p[b.id] = b; });
    if (w.base) { p.base = w.base; p[w.base.id != null ? w.base.id : 'base'] = w.base; }
    (f.rovers || []).forEach((r) => { p[r.id] = r; });
    return p;
  }

  // ---------------------------------------------------------------- per-arena UI
  function setArenaHeader(a) {
    const m = window.RS.methodMap[a.method];
    $('.arena-name', a.el).textContent = m ? m.name : a.method;
    $('.arena-swatch', a.el).style.background = window.RS.methodColor(a.method);
    const f = a.frame, mt = (f && f.metrics) || {};
    $('.arena-tick', a.el).textContent = f ? 'tick ' + f.tick : 'tick —';
    $('.arena-prog', a.el).textContent = mt.progress != null ? Math.round(mt.progress * 100) + '%' : '—';
    const foot = $('.arena-metrics', a.el);
    foot.innerHTML = '';
    if (!f) return;
    const items = [
      ['wasted trips', mt.wasted], ['duplicate chases', mt.dupChase ?? mt.dup_chase], ['idle', mt.idlePct != null ? Math.round(mt.idlePct * 100) + '%' : (mt.idle_pct != null ? Math.round(mt.idle_pct * 100) + '%' : null)],
      ['radio records', mt.records], ['violations', mt.violations, true], ['lost', mt.lost, true],
    ];
    items.forEach(([k, v, bad]) => { if (v == null) return; const s = document.createElement('span'); const b = document.createElement('b'); b.textContent = v; if (bad && +v > 0) b.className = 'warnv'; s.append(b, document.createTextNode(' ' + k)); foot.appendChild(s); });
  }

  function absorb(a, frame) {
    a.frame = frame;
    const mt = frame.metrics || {};
    if (mt.progress != null) a.hist.push([frame.tick, mt.progress]);
    if (a.hist.length > 4000) a.hist.splice(0, a.hist.length - 4000);
    const down = (frame.ctl && frame.ctl.mesh === false) || (frame.earth && frame.earth.up === false);
    if (down && !a.downStart) a.downStart = frame.tick;
    if (!down && a.downStart != null) { a.bands.push({ start: a.downStart, end: frame.tick }); a.downStart = null; }
    (frame.events || []).forEach((e) => {
      if (e.x != null && e.y != null) a.flashes = (a.flashes || []).concat({ tick: e.tick ?? frame.tick, x: e.x, y: e.y, color: e.kind === 'violation' || e.kind === 'fail' || e.kind === 'wasted' ? css('--critical') : window.RS.methodColor(a.method) });
      if (!e.quiet) pushLog(a.method, e.tick ?? frame.tick, e.text || e.kind);
    });
  }

  // ---------------------------------------------------------------- log, chart, watch card
  function pushLog(method, tick, text) {
    S.log.unshift({ method, tick, text });
    if (S.log.length > 80) S.log.length = 80;
    const ol = $('#eventLog'); ol.innerHTML = '';
    S.log.slice(0, 40).forEach((e) => {
      const li = document.createElement('li');
      const t = document.createElement('span'); t.className = 't'; t.textContent = e.tick;
      const m = document.createElement('span'); m.className = 'm'; m.style.background = window.RS.methodColor(e.method); m.textContent = (window.RS.methodMap[e.method] || { short: e.method }).short;
      const x = document.createElement('span'); x.textContent = e.text;
      li.append(t, m, x); ol.appendChild(li);
    });
  }
  function drawLiveChart(force) {
    const now = performance.now();
    if (!force && now - S.lastChart < 400) return;
    S.lastChart = now;
    const box = $('#liveChartBox');
    const a0 = S.arenas[0];
    const xs = a0 && a0.hist.length ? a0.hist.map((h) => h[0]) : [];
    const series = S.arenas.filter((a) => a.hist.length).map((a) => {
      const map = new Map(a.hist); const m = window.RS.methodMap[a.method] || { short: a.method, name: a.method };
      return { key: a.method, short: m.short, label: m.name, values: xs.map((x) => (map.has(x) ? map.get(x) : null)), color: window.RS.methodColor(a.method), emph: a.method === 'OURS' };
    });
    const bands = (a0 ? a0.bands.concat(a0.downStart != null ? [{ start: a0.downStart, end: null }] : []) : []).map((b) => ({ start: b.start, end: b.end, label: 'link down' }));
    window.RSCharts.line(box, { x: xs, series, yMin: 0, yMax: 1, yFormat: 'pct', height: 130, bands, empty: S.connected || S.replay ? 'Press Play' : 'No environment connected', xName: 'tick', labels: true });
    const lg = $('#liveLegend'); lg.innerHTML = '';
    S.arenas.forEach((a) => { const s = document.createElement('span'); const i = document.createElement('i'); i.style.background = window.RS.methodColor(a.method); s.append(i, document.createTextNode((window.RS.methodMap[a.method] || { name: a.method }).name)); lg.appendChild(s); });
  }
  function setWatch() {
    const sc = availableScenarios().find((x) => x.key === S.scenario);
    $('#watchText').textContent = sc && sc.watch ? sc.watch : 'Pick a scenario above.';
  }
  function controlList() {
    return (S.mode === 'live' && S.status && Array.isArray(S.status.controls) && S.status.controls.length) ? S.status.controls : CFG.controls;
  }

  // ---------------------------------------------------------------- building the UI
  function buildControls() {
    const sel = $('#cmpMethod'); sel.innerHTML = '';
    availableMethods().filter((m) => m.key !== 'OURS').forEach((m) => { const o = document.createElement('option'); o.value = m.key; o.textContent = m.short + ' · ' + m.name; sel.appendChild(o); });
    if (![...sel.options].some((o) => o.value === S.cmp) && sel.options.length) S.cmp = sel.options[0].value;
    sel.value = S.cmp;
    const row = $('#scenarioRow'); row.innerHTML = '';
    availableScenarios().forEach((sc) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'scn'; b.dataset.key = sc.key; b.title = sc.trigger;
      const n = document.createElement('b'); n.textContent = sc.n != null ? sc.n : '•';
      b.append(n, document.createTextNode(sc.name));
      b.setAttribute('aria-pressed', String(sc.key === S.scenario));
      b.addEventListener('click', () => { S.scenario = sc.key; row.querySelectorAll('.scn').forEach((x) => x.setAttribute('aria-pressed', String(x.dataset.key === sc.key))); setWatch(); restart(); });
      row.appendChild(b);
    });
    const fc = $('#failControls');
    fc.querySelectorAll('.btn').forEach((b) => b.remove());
    const roverField = $('#roverSel').closest('.field');
    controlList().forEach((c) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'btn ghost sm'; b.textContent = c.label; b.dataset.ctl = c.id;
      b.addEventListener('click', () => {
        let on;
        if (c.toggle) { S.toggles[c.id] = !S.toggles[c.id]; on = S.toggles[c.id]; b.classList.toggle('on', on); }
        if (c.id === 'reconnect_all') { ['blackout', 'isolate', 'split'].forEach((k) => { S.toggles[k] = false; fc.querySelectorAll(`[data-ctl="${k}"]`).forEach((x) => x.classList.remove('on')); }); $('#lossRange').value = 0; $('#lossOut').textContent = '0%'; }
        const rover = +$('#roverSel').value;
        sendControl(c.cmd ? c.cmd(on, rover) : { type: c.id, on: !!on, rover }, c.label + (c.rover ? ' ' + (rover + 1) : '') + (c.toggle ? (on ? ' on' : ' off') : ''));
      });
      fc.appendChild(b);
    });
    const firstRover = fc.querySelector('.btn[data-ctl="kill"]') || null;
    if (firstRover) fc.insertBefore(roverField, firstRover);
    fc.appendChild($('#lossRange').closest('.field'));
    setWatch();
  }
  function availableMethods() {
    const fromEnv = S.mode === 'live' && S.status && S.status.methods;
    const fromReplay = S.mode === 'replay' && S.replay && Object.keys(S.replay.runs);
    const keys = fromEnv ? S.status.methods.map((m) => (typeof m === 'string' ? m : m.key)) : fromReplay ? fromReplay : null;
    const known = CFG.methods.filter((m) => !keys || keys.includes(m.key));
    if (keys) keys.filter((k) => !window.RS.methodMap[k]).forEach((k) => known.push({ key: k, short: k, name: k }));
    return known;
  }
  function availableScenarios() {
    const env = S.mode === 'live' && S.status && S.status.scenarios;
    if (!env) return CFG.scenarios;
    const keys = env.map((s) => (typeof s === 'string' ? s : s.key));
    const out = CFG.scenarios.filter((s) => keys.includes(s.key));
    env.forEach((s) => { const k = typeof s === 'string' ? s : s.key; if (!out.some((o) => o.key === k)) out.push({ key: k, name: (s && s.name) || k, trigger: '', watch: (s && s.watch) || '' }); });
    return out;
  }
  function rovers() {
    const sel = $('#roverSel'); const cur = sel.value; sel.innerHTML = '';
    const w = S.arenas[0] && S.arenas[0].world;
    const list = (w && w.rovers) || Array.from({ length: 6 }, (_, i) => ({ id: i, name: 'Rover ' + (i + 1) }));
    list.forEach((r) => { const o = document.createElement('option'); o.value = r.id; o.textContent = r.name || 'Rover ' + r.id; sel.appendChild(o); });
    if (cur) sel.value = cur;
  }
  function enable() {
    const live = S.mode === 'live' && S.connected, rep = S.mode === 'replay' && !!S.replay;
    ['#playBtn', '#stepBtn', '#resetBtn'].forEach((id) => { $(id).disabled = !(live || rep); });
    $('#failControls').querySelectorAll('button, select, input').forEach((el) => { el.disabled = !live; });
    $('#scenarioRow').querySelectorAll('button').forEach((el) => { el.disabled = rep; });
    $('#demoEmpty').hidden = live || rep;
    const chip = $('#envChip');
    chip.dataset.state = live ? 'live' : rep ? 'replay' : 'off';
    $('span', chip).textContent = live ? 'Env live' + (S.status && S.status.name ? ': ' + S.status.name : '') : rep ? 'Replay: ' + S.replay.name : 'Env offline';
    $('#playBtn').textContent = S.playing ? 'Pause' : 'Play';
  }

  // ---------------------------------------------------------------- sessions
  function makeArenas(methods) {
    S.arenas = methods.map((m, i) => ({ method: m, el: arenaEls[i], world: null, frame: null, sid: null, hist: [], bands: [], downStart: null, flashes: [], idx: 0 }));
    S.arenas.forEach(setArenaHeader);
  }
  async function restart() {
    S.playing = false; S.log = []; $('#eventLog').innerHTML = '';
    if (S.mode === 'replay') return restartReplay();
    const old = S.arenas.slice();
    old.forEach((a) => { if (a.sid) api.close(a.sid); });
    makeArenas(['OURS', S.cmp]);
    S.toggles = {}; document.querySelectorAll('#failControls .btn.on').forEach((x) => x.classList.remove('on'));
    if (!S.connected) { enable(); drawAll(); return; }
    try {
      const res = await Promise.all(S.arenas.map((a) => api.create({ method: a.method, seed: S.seed, scenario: S.scenario })));
      res.forEach((r, i) => { const a = S.arenas[i]; a.sid = r.id; a.world = r.world; fitStage(a); absorb(a, r.frame || { tick: 0 }); setArenaHeader(a); });
      rovers();
    } catch (e) { pushLog('OURS', 0, 'Environment error: ' + e.message); }
    enable(); drawAll(); drawLiveChart(true);
  }
  // The environment replays the episode with the new fault from the next tick, so this takes a moment.
  async function sendControl(cmd, label) {
    if (!(S.mode === 'live' && S.connected)) return;
    const fc = $('#failControls');
    while (S.busy) await new Promise((r) => setTimeout(r, 30)); // let an in-flight step land first
    S.busy = true;
    const tick = S.arenas[0] && S.arenas[0].frame ? S.arenas[0].frame.tick : 0;
    fc.classList.add('applying');
    pushLog('OURS', tick, 'Applying: ' + (label || cmd.type) + '…');
    try {
      const res = await Promise.all(S.arenas.filter((a) => a.sid).map((a) => api.control(a.sid, cmd)));
      res.forEach((r, i) => { if (r && r.frame) { S.arenas[i].frame = r.frame; setArenaHeader(S.arenas[i]); } });
      drawAll();
    } catch (e) { pushLog('OURS', tick, 'Control failed: ' + e.message); }
    fc.classList.remove('applying');
    S.busy = false;
  }
  function fitStage(a) {
    if (a.world && a.el) $('.arena-stage', a.el).style.aspectRatio = a.world.w + ' / ' + a.world.h;
  }
  async function stepOnce(n) {
    if (S.busy) return;
    S.busy = true;
    try {
      if (S.mode === 'live') {
        const res = await Promise.all(S.arenas.map((a) => (a.sid ? api.step(a.sid, n) : null)));
        res.forEach((r, i) => { if (r && r.frame) { absorb(S.arenas[i], r.frame); setArenaHeader(S.arenas[i]); } });
        if (res.every((r) => !r || (r.frame && r.frame.finished))) S.playing = false;
      } else stepReplay(n);
    } catch (e) { S.playing = false; pushLog('OURS', 0, 'Environment error: ' + e.message); }
    S.busy = false;
    drawAll(); drawLiveChart(); enable();
  }
  function drawAll() { S.arenas.forEach((a) => drawArena(a)); }

  // ---------------------------------------------------------------- replay mode
  function loadReplay(obj, name) {
    // accepted: {world, runs:{METHOD:{frames:[...]}}} or {world, runs:{METHOD:[...]}} or {world, method, frames:[...]}
    if (!obj || !obj.world) throw new Error('missing "world"');
    let runs = obj.runs;
    if (!runs && obj.frames) runs = { [obj.method || 'OURS']: obj.frames };
    if (!runs) throw new Error('missing "runs"');
    Object.keys(runs).forEach((k) => { if (!Array.isArray(runs[k])) runs[k] = runs[k].frames || []; });
    S.replay = { name, world: obj.world, runs, scenario: obj.scenario };
    S.mode = 'replay';
    $('#srcReplay').setAttribute('aria-selected', 'true'); $('#srcLive').setAttribute('aria-selected', 'false');
    buildControls(); restart();
  }
  function restartReplay() {
    const keys = Object.keys(S.replay.runs);
    const first = keys.includes('OURS') ? 'OURS' : keys[0];
    const second = keys.includes(S.cmp) && S.cmp !== first ? S.cmp : keys.find((k) => k !== first);
    makeArenas([first, second].filter(Boolean));
    S.arenas.forEach((a) => { a.world = S.replay.world; fitStage(a); a.idx = 0; const fr = S.replay.runs[a.method][0]; if (fr) absorb(a, fr); setArenaHeader(a); });
    rovers(); enable(); drawAll(); drawLiveChart(true);
  }
  function stepReplay(n) {
    let more = false;
    S.arenas.forEach((a) => {
      const frames = S.replay.runs[a.method];
      for (let k = 0; k < n && a.idx < frames.length - 1; k++) { a.idx++; absorb(a, frames[a.idx]); }
      if (a.idx < frames.length - 1) more = true;
      setArenaHeader(a);
    });
    if (!more) S.playing = false;
  }

  // ---------------------------------------------------------------- loop
  // about 11 updates a second; speed sets how many ticks each update advances
  function loop() { if (S.playing) stepOnce(S.speed); }

  // ---------------------------------------------------------------- connection polling
  async function poll() {
    if (S.mode !== 'live') return;
    if (!isHttp) { enable(); return; }
    try {
      const st = await api.status();
      const was = S.connected;
      S.status = st; S.connected = !!(st && st.connected);
      if (S.connected && !was) { buildControls(); restart(); pushLog('OURS', 0, 'Connected to ' + (st.name || 'environment')); }
      if (!S.connected && was) { S.playing = false; pushLog('OURS', 0, 'Environment disconnected'); }
      if (!S.connected) { const p = $('#demoEmpty .de-title'); if (p) p.textContent = 'Waiting for the environment'; if (st && st.message) setEmptyNote(st.message); }
    } catch (e) {
      S.connected = false; setEmptyNote('The bridge is not running. Start the website with Start Website.bat to connect the environment.');
    }
    enable();
  }
  function setEmptyNote(msg) {
    let n = $('#demoEmpty .de-note');
    if (!n) { n = document.createElement('p'); n.className = 'de-note muted small'; $('#demoEmpty').appendChild(n); }
    n.textContent = msg;
  }

  // ---------------------------------------------------------------- wiring
  document.addEventListener('DOMContentLoaded', () => {
    buildControls(); makeArenas(['OURS', S.cmp]); rovers(); enable(); drawAll(); drawLiveChart(true);
    if (!isHttp) setEmptyNote('This page was opened as a file, so it cannot reach the environment. Start it with Start Website.bat instead.');
    $('#cmpMethod').addEventListener('change', (e) => { S.cmp = e.target.value; restart(); });
    $('#seedInput').addEventListener('change', (e) => { S.seed = Math.max(0, parseInt(e.target.value, 10) || 0); restart(); });
    $('#speedSel').addEventListener('change', (e) => { S.speed = +e.target.value; });
    $('#playBtn').addEventListener('click', () => { S.playing = !S.playing; enable(); });
    $('#stepBtn').addEventListener('click', () => { S.playing = false; stepOnce(1); });
    $('#resetBtn').addEventListener('click', () => restart());
    $('#lossRange').addEventListener('input', (e) => { $('#lossOut').textContent = e.target.value + '%'; });
    $('#lossRange').addEventListener('change', (e) => sendControl({ type: 'loss', p: +e.target.value / 100 }));
    $('#srcLive').addEventListener('click', () => { S.mode = 'live'; $('#srcLive').setAttribute('aria-selected', 'true'); $('#srcReplay').setAttribute('aria-selected', 'false'); buildControls(); restart(); poll(); });
    $('#srcReplay').addEventListener('click', () => { if (S.replay) { S.mode = 'replay'; $('#srcReplay').setAttribute('aria-selected', 'true'); $('#srcLive').setAttribute('aria-selected', 'false'); buildControls(); restart(); } else $('#replayFile').click(); });
    $('#replayFile').addEventListener('change', (e) => {
      const f = e.target.files[0]; if (!f) return;
      f.text().then((t) => loadReplay(JSON.parse(t), f.name)).catch((err) => setEmptyNote('Could not load ' + f.name + ': ' + err.message + '. See INTEGRATION.md for the format.'));
    });
    document.addEventListener('keydown', (e) => {
      const tag = (e.target.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
      if ((e.key === 'p' || e.key === 'P') && !$('#playBtn').disabled) { S.playing = !S.playing; enable(); }
    });
    window.addEventListener('resize', () => { drawAll(); drawLiveChart(true); });
    window.addEventListener('rs-theme', () => { S.arenas.forEach(setArenaHeader); drawAll(); drawLiveChart(true); });
    setInterval(loop, 90);
    poll(); setInterval(poll, 4000);
  });
  window.RSDemo = { loadReplay, state: S };
})();
