/* Page controller: config, presenter keys, notes, theme, hero animation, appendix interactions. */
(function () {
  'use strict';
  const CFG = window.RS_CONFIG;
  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));

  // ---------- shared helpers for the other scripts ----------
  const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const methodMap = {};
  CFG.methods.forEach((m) => { methodMap[m.key] = m; });
  function methodColor(key) {
    const m = methodMap[key];
    if (!m) return cssVar('--ref');
    return m.ref ? cssVar('--ref') : cssVar('--s' + m.slot);
  }
  window.RS = { cssVar, methodMap, methodColor, $, $$ };

  // ---------- config into the page ----------
  $$('[data-cfg]').forEach((el) => { const v = CFG[el.dataset.cfg]; if (v != null && v !== '') el.textContent = v; });
  document.title = CFG.project;

  // ---------- sheets, progress rail, active nav ----------
  const sheets = $$('.sheet');
  const navLinks = $$('.sheetnav a');
  function currentIndex() {
    const y = window.scrollY + 90;
    let idx = 0;
    sheets.forEach((s, i) => { if (s.offsetTop <= y) idx = i; });
    return idx;
  }
  function onScroll() {
    const idx = currentIndex(), s = sheets[idx];
    const main = sheets.filter((x) => /^\d$/.test(x.dataset.sheet));
    const mainIdx = main.indexOf(s);
    $('#railFill').style.width = (mainIdx >= 0 ? ((mainIdx + 1) / main.length) * 100 : 100) + '%';
    navLinks.forEach((a) => a.classList.toggle('active', a.getAttribute('href') === '#' + s.id || (a.classList.contains('appx') && s.classList.contains('appx'))));
    updateNotes(s);
  }
  window.addEventListener('scroll', onScroll, { passive: true });

  // ---------- speaker notes ----------
  const notesPanel = $('#notesPanel'), notesBtn = $('#notesBtn');
  function updateNotes(s) {
    const n = $('.notes', s);
    $('#notesText').textContent = n ? n.textContent.trim() : 'No notes for this sheet.';
  }
  function toggleNotes() {
    notesPanel.hidden = !notesPanel.hidden;
    notesBtn.setAttribute('aria-pressed', String(!notesPanel.hidden));
    updateNotes(sheets[currentIndex()]);
  }
  notesBtn.addEventListener('click', toggleNotes);

  // ---------- theme ----------
  function toggleTheme() {
    const next = document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('rs-theme', next); } catch (e) { /* storage may be blocked */ }
    window.dispatchEvent(new Event('rs-theme'));
  }
  $('#themeBtn').addEventListener('click', toggleTheme);

  // ---------- full screen ----------
  function toggleFs() {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else document.documentElement.requestFullscreen().catch(() => {});
  }
  $('#fsBtn').addEventListener('click', toggleFs);

  // ---------- presenter keys ----------
  // Arrow keys step through every sheet, plus extra stops inside tall sheets ([data-stop], e.g. the demo panel).
  function go(delta) {
    const top = (el) => el.getBoundingClientRect().top + window.scrollY;
    const stops = sheets.concat($$('[data-stop]')).sort((a, b) => top(a) - top(b));
    const y = window.scrollY + 90;
    let cur = 0;
    stops.forEach((s, i) => { if (top(s) <= y) cur = i; });
    const i = Math.max(0, Math.min(stops.length - 1, cur + delta));
    stops[i].scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  document.addEventListener('keydown', (e) => {
    const tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea' || e.metaKey || e.ctrlKey || e.altKey) return;
    switch (e.key) {
      case 'ArrowRight': case 'PageDown': e.preventDefault(); go(1); break;
      case 'ArrowLeft': case 'PageUp': e.preventDefault(); go(-1); break;
      case 'Home': e.preventDefault(); sheets[0].scrollIntoView({ behavior: 'smooth' }); break;
      case 'End': e.preventDefault(); $('#beyond').scrollIntoView({ behavior: 'smooth' }); break;
      case 'n': case 'N': toggleNotes(); break;
      case 't': case 'T': toggleTheme(); break;
      case 'f': case 'F': toggleFs(); break;
      default: if (/^[1-6]$/.test(e.key)) { const s = sheets.find((x) => x.dataset.sheet === e.key); if (s) s.scrollIntoView({ behavior: 'smooth' }); }
    }
  });
  setTimeout(() => { const k = $('#keyhint'); if (k) k.classList.add('gone'); }, 7000);

  // ---------- hero: the signal drops, the base keeps growing ----------
  function hero() {
    const cv = $('#heroCanvas'); if (!cv) return;
    const ctx = cv.getContext('2d');
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let W = 0, H = 0, dpr = 1, stars = [], colors = {};
    let rnd = 7; const rand = () => { rnd = (rnd * 16807) % 2147483647; return rnd / 2147483647; };
    function readColors() { colors = { ink: cssVar('--ink'), signal: cssVar('--signal'), mars: cssVar('--mars'), crit: cssVar('--critical'), bg: cssVar('--bg'), muted: cssVar('--muted') }; }
    function resize() {
      const r = cv.getBoundingClientRect(); dpr = Math.min(2, window.devicePixelRatio || 1);
      W = r.width; H = r.height; cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      rnd = 7; stars = Array.from({ length: Math.round(W * H / 5000) }, () => ({ x: rand() * W, y: rand() * H * 0.75, r: rand() * 1.2 + 0.2, a: rand() * 0.6 + 0.2 }));
    }
    // base layout: a little blueprint on the Mars horizon, filled in over time
    const COLS = 14, ROWS = 5, cells = [];
    for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) {
      const ring = (y === 0 || y === ROWS - 1 || x === 0 || x === 7) && x <= 7;
      const pad = x > 0 && x < 7 && y > 0 && y < ROWS - 1;
      const solar = x >= 9 && x <= 13 && (y === 1 || y === 3);
      if ((ring && !(x === 0 && y === 2)) || pad || solar) cells.push({ x, y, kind: solar ? 'solar' : ring ? 'wall' : 'pad' });
    }
    cells.sort((a, b) => (a.kind === 'pad' ? 0 : a.kind === 'wall' ? 1 : 2) - (b.kind === 'pad' ? 0 : b.kind === 'wall' ? 1 : 2) || a.x - b.x || a.y - b.y);
    const CYCLE = 14000;
    let t0 = performance.now(), visible = true;
    new IntersectionObserver((es) => { visible = es[0].isIntersecting; }, { threshold: 0.01 }).observe(cv);
    function frame(now) {
      requestAnimationFrame(frame);
      if (!visible && !reduce) return;
      const t = reduce ? 5200 : (now - t0);
      const phase = t % CYCLE, cycleN = Math.floor(t / CYCLE);
      const cut = phase > 6000 && phase < 11500;
      ctx.clearRect(0, 0, W, H);
      // stars
      for (const s of stars) { ctx.globalAlpha = s.a; ctx.fillStyle = colors.ink; ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 6.283); ctx.fill(); }
      ctx.globalAlpha = 1;
      // Mars limb
      const narrow = W < 900;
      const mR = narrow ? W * 1.1 : W * 0.75, mx = narrow ? W * 0.6 : W * 0.9, my = H + mR * (narrow ? 0.78 : 0.55);
      const grd = ctx.createRadialGradient(mx - mR * 0.2, my - mR * 0.4, mR * 0.1, mx, my, mR);
      grd.addColorStop(0, '#c4532a'); grd.addColorStop(0.7, '#8a3418'); grd.addColorStop(1, '#3d1609');
      ctx.fillStyle = grd; ctx.beginPath(); ctx.arc(mx, my, mR, 0, 6.283); ctx.fill();
      ctx.strokeStyle = 'rgba(255,170,120,0.35)'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(mx, my, mR + 1, Math.PI * 1.05, Math.PI * 1.95); ctx.stroke();
      // base blueprint sitting on the horizon
      const cs = Math.max(7, Math.min(13, W / 110));
      const baseX = narrow ? W * 0.62 : W * 0.8;
      const limbY = my - Math.sqrt(Math.max(0, mR * mR - (baseX - mx) * (baseX - mx)));
      const bx = baseX - (COLS * cs) / 2, by = limbY + cs * 0.9;
      ctx.save(); ctx.translate(bx, by); ctx.transform(1, 0, -0.35, 0.42, 0, 0);
      const built = reduce ? cells.length * 0.6 : ((t / 380) % (cells.length + 18));
      cells.forEach((c, i) => {
        const done = i < built;
        ctx.strokeStyle = 'rgba(255,220,200,0.35)'; ctx.lineWidth = 1;
        ctx.strokeRect(c.x * cs, c.y * cs, cs - 1, cs - 1);
        if (done) {
          ctx.fillStyle = c.kind === 'solar' ? '#5aa7ff' : c.kind === 'wall' ? '#ffd2b8' : '#e8a27c';
          ctx.fillRect(c.x * cs, c.y * cs, cs - 1, cs - 1);
        }
      });
      ctx.restore();
      // Earth
      const ex = W * 0.86, ey = H * 0.16;
      ctx.fillStyle = colors.signal; ctx.beginPath(); ctx.arc(ex, ey, 5, 0, 6.283); ctx.fill();
      ctx.globalAlpha = 0.25; ctx.beginPath(); ctx.arc(ex, ey, 11, 0, 6.283); ctx.fill(); ctx.globalAlpha = 1;
      ctx.font = '600 10px "Martian Mono", Consolas, monospace'; ctx.fillStyle = colors.muted; ctx.textAlign = 'left';
      ctx.fillText('EARTH', ex + 14, ey + 4);
      // signal path
      const tx = baseX, ty = by - 6;
      ctx.setLineDash(cut ? [3, 7] : [2, 6]); ctx.lineWidth = 1.5;
      ctx.strokeStyle = cut ? colors.crit : colors.signal; ctx.globalAlpha = cut ? 0.8 : 0.45;
      ctx.beginPath(); ctx.moveTo(ex, ey + 8); ctx.lineTo(tx, ty); ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1;
      if (!cut && !reduce) {
        for (let k = 0; k < 3; k++) {
          const f = ((phase / 2200) + k / 3) % 1;
          ctx.fillStyle = colors.signal; ctx.beginPath(); ctx.arc(ex + (tx - ex) * f, ey + 8 + (ty - ey - 8) * f, 3, 0, 6.283); ctx.fill();
        }
      }
      if (cut) {
        const lx = (ex + tx) / 2, ly = (ey + ty) / 2;
        ctx.fillStyle = colors.crit; ctx.font = '700 11px "Martian Mono", Consolas, monospace'; ctx.textAlign = 'center';
        ctx.fillText('NO SIGNAL', lx + 34, ly);
        ctx.fillStyle = colors.muted; ctx.font = '500 10px "Martian Mono", Consolas, monospace';
        ctx.fillText('still building', lx + 34, ly + 15);
      }
      void cycleN;
    }
    readColors(); resize();
    window.addEventListener('resize', resize);
    window.addEventListener('rs-theme', readColors);
    requestAnimationFrame(frame);
  }

  // ---------- appendix C: failure map ----------
  const MECH = {
    A2: ['Evidence log', 'Append-only log of first-hand readings and actions. Cell state is a fixed function of the log, so merging is a union and every rover ends up with the same view.'],
    A3: ['Gossip, beacons, data mules', 'Summaries on contact, send only what is missing, critical records twice, store and forward, message age instead of a shared clock.'],
    A5: ['Expiring leases', 'Claims last 30 ticks and are renewed only with progress. Deadlines use durations and message age, plus a margin larger than clock drift.'],
    A6: ['Backups and clash rule', 'Rendezvous hashing gives every rover the same backup for each task. When claims clash, the older Lamport time wins.'],
    A7: ['Suspicion score', 'Phi-accrual suspicion from heartbeat gaps. Patchy teammates get more patience; a reliable one that goes quiet is suspected quickly.'],
    A8: ['Foreman per group', 'The lowest-ID healthy rover in each connected group assigns free rovers to tasks. Helpful, never required for correctness.'],
    A9: ['Blackout preparation', 'Envelope for the whole blackout, clock sync, pre-assigned task lists, pre-staged bricks, beacons where walls will block radio, full charge.'],
    A10: ['Ghosts', 'A silent teammate is walked along its last announced path, with uncertainty growing one cell every five ticks.'],
    A11: ['Safe-to-place rule', 'Supports first, no trapping, nobody there, doorway last. Works with zero communication.'],
    A12: ['Energy and night', 'Battery reserve, go-and-charge rule, a charging queue by lowest battery, and claims released at night. Not modelled in our test environment yet.'],
    A13: ['Motion safety', 'A* paths, separation from rovers and ghosts, right of way to the lower ID, and a seeded deadlock back-off.'],
    A15: ['Reboot and rejoin', 'Reload the log, bump the incarnation number, assume old leases expired, quarantine, then announce.'],
    A16: ['Envelope check', 'Checksum and signature, allowed zones, undoable vs irreversible, budgets. Refused actions hold position; they are counted, not executed.'],
    A17: ['Witnesses', 'A load-bearing block is VERIFIED only with confident first-hand readings from two different rovers.'],
  };
  const FAILS = [
    ['Earth blackout (conjunction)', 'No Earth messages for about two weeks.', ['A9', 'A16']],
    ['Corrupted Earth command', 'An uplink arrives damaged. This is NASA’s stated reason for the conjunction pause.', ['A16']],
    ['Rover link loss', 'Out of range, line of sight blocked by terrain or new walls, or dust.', ['A3', 'A8']],
    ['Corrupted, late, repeated or reordered messages', 'Bad, late or duplicate records arrive.', ['A2', 'A3', 'A6']],
    ['Rover crash', 'A teammate goes silent.', ['A5', 'A6', 'A7']],
    ['Rover stuck but alive', 'Still sends heartbeats but makes no progress.', ['A5']],
    ['Rover reboot', 'Loses working memory and possibly its clock, keeps its flash log.', ['A15']],
    ['Sensor error', 'A false block, or a missed block.', ['A2', 'A17']],
    ['Clock drift or reset', 'Rovers disagree on the time.', ['A5']],
    ['Low battery or night', 'A rover must stop to charge.', ['A12']],
    ['Collisions and deadlocks', 'Two rovers want the same cell or passage.', ['A13']],
  ];
  function failMap() {
    const list = $('#fmapFail'), panel = $('#fmapMech');
    if (!list) return;
    FAILS.forEach((f, i) => {
      const li = document.createElement('li');
      const b = document.createElement('button');
      b.type = 'button'; b.setAttribute('role', 'option'); b.textContent = f[0];
      b.addEventListener('click', () => select(i));
      li.appendChild(b); list.appendChild(li);
    });
    function select(i) {
      const f = FAILS[i];
      $$('button', list).forEach((b, k) => b.setAttribute('aria-selected', String(k === i)));
      panel.innerHTML = '';
      const show = document.createElement('p'); show.className = 'fm-show';
      show.innerHTML = '<b>How it shows up:</b> '; show.appendChild(document.createTextNode(f[1]));
      const chips = document.createElement('div'); chips.className = 'mchips';
      Object.keys(MECH).forEach((k) => { const c = document.createElement('span'); c.className = 'mchip' + (f[2].includes(k) ? ' on' : ''); c.textContent = k + ' ' + MECH[k][0]; chips.appendChild(c); });
      const det = document.createElement('div'); det.className = 'fm-detail';
      f[2].forEach((k) => { const d = document.createElement('div'); const bb = document.createElement('b'); bb.textContent = k + ' · ' + MECH[k][0]; d.appendChild(bb); d.appendChild(document.createTextNode(MECH[k][1])); det.appendChild(d); });
      panel.append(show, chips, det);
    }
    select(4);
  }

  // ---------- method colour chips (appendix B and D) ----------
  function methodChips() {
    $$('.bcard').forEach((c) => { const mk = $('.mk', c); if (mk && !mk.classList.contains('ref')) mk.style.background = methodColor(c.dataset.m); });
    const fc = $('#fairChips');
    if (fc) {
      fc.innerHTML = '';
      CFG.methods.forEach((m) => { const s = document.createElement('span'); const i = document.createElement('i'); i.style.background = methodColor(m.key); s.append(i, document.createTextNode(m.short + ' · ' + m.name)); fc.appendChild(s); });
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    hero(); failMap(); methodChips(); onScroll();
    window.addEventListener('rs-theme', methodChips);
  });
})();
