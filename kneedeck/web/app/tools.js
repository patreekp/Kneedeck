/* TOOLS: runway wind, radial/DME, timers, whiteboard and small calculators (T1-T11).
   Calculators work in aviation units (kt, ft, nm) and say so in every label. */
'use strict';

const TOOLS = [
  ['wind', 'Runway wind', 'Head / cross wind for every runway', 'T1'],
  ['radial', 'Radial / DME', 'Radial and distance from the nearest VORs', 'T2'],
  ['triangle', 'Wind triangle', 'Heading, GS and time per leg', 'T3'],
  ['timers', 'Timers', 'Since take-off, countdown, laps', 'T4'],
  ['board', 'Whiteboard', 'Write with a finger', 'T5'],
  ['descent', 'Descent', 'Top of descent and vertical speed', 'T6'],
  ['convert', 'Converter', 'hPa/inHg, kg/lb, L/gal, m/ft…', 'T7'],
  ['fuel', 'Fuel', 'Endurance, trip, alternate, reserve', 'T8'],
  ['density', 'Pressure / density alt', 'From elevation, QNH, temperature', 'T9'],
  ['holding', 'Holding entry', 'Direct, teardrop or parallel', 'T10'],
  ['calc', 'Calculator', 'Big keys', 'T11'],
];
S.tool = store.get('tool', {});
function toolSave() { store.set('tool', S.tool); }
async function viewTools(id) {
  if (!id) return `<div class="tools">${TOOLS.map(([k, ti, d, n]) =>
      `<a class="toolt" href="#/tools/${k}"><span class="n">${n}</span><b>${esc(t(ti))}</b><span class="mut">${esc(t(d))}</span></a>`).join('')}</div>`;
  const tl = TOOLS.find(x => x[0] === id);
  const head = `<div class="tool-head"><a class="btn small" href="#/tools">← ${esc(t('Tools'))}</a><h2>${esc(tl ? t(tl[1]) : id)}</h2></div>`;
  if (id === 'wind') return head + toolWind();
  if (id === 'radial') return head + await toolRadial();
  if (id === 'timers') return head + toolTimers();
  if (id === 'board') return head + boardHtml(flightKey(), 'full');
  if (TOOLF[id]) return head + toolForm(id);
  return head + `<div class="empty">${esc(t('Unknown tool.'))}</div>`;
}

// ------------------------------------------------------------ T1 runway wind
function toolWind() {
  if (!plan()) return `<div class="empty">${esc(t('Needs a flight plan (airports of departure, arrival, alternates).'))}</div>`;
  const d = S.data, roles = rolesOf(d), st = S.tool.wind || {};
  const role = roles.includes(st.role) ? st.role : 'arr', a = d.apts[role];
  const auto = metarWind(a.icao), man = st.man && st.man[a.icao];
  const w = man && man.spd !== '' && man.spd != null ? (man.dir === 'VRB' ? {vrb: true, spd: +man.spd, gst: +man.gst || 0}
            : {dir: +man.dir || 0, spd: +man.spd, gst: +man.gst || 0}) : auto;
  const tabs = `<div class="tabs">${roles.map(r => `<a class="tab ${r === role ? 'on' : ''}" data-twrole="${r}"><span class="role ${r}">${ROLE_SHORT[r]}</span><b>${esc(d.apts[r].icao)}</b></a>`).join('')}</div>`;
  if (a.missing) return tabs + `<div class="warnbox">${esc(t('{icao} is not in the data sources.', {icao: a.icao}))}</div>`;
  const rows = w ? rwyComponents(a, w) : [];
  return tabs + `<div class="grid g2"><div class="card"><h3>${esc(t('Wind'))}</h3>
      <div class="mut" style="margin-bottom:8px">${esc(t('From the METAR'))}: <b style="color:var(--fg)">${auto ? esc(auto.label) : esc(t('not downloaded'))}</b>
        <button class="btn small" data-wx="${esc(a.icao)}" style="margin-left:8px">⟳ ${esc(t('Refresh'))}</button></div>
      <div class="row c3">
        <div class="fld"><label>${esc(t('Direction ° (or VRB)'))}</label><input data-tw="dir" value="${esc(man ? man.dir : '')}" placeholder="${auto && !auto.vrb ? auto.dir : ''}" inputmode="numeric"></div>
        <div class="fld"><label>${esc(t('Speed kt'))}</label><input data-tw="spd" value="${esc(man ? man.spd : '')}" placeholder="${auto ? auto.spd : ''}" inputmode="numeric"></div>
        <div class="fld"><label>${esc(t('Gust kt'))}</label><input data-tw="gst" value="${esc(man ? man.gst : '')}" placeholder="${auto && auto.gst ? auto.gst : ''}" inputmode="numeric"></div></div>
      <div class="mut" style="font-size:12px">${esc(t('Leave empty to use the METAR. METAR wind is true north, like the runway headings used here.'))}</div></div>
    <div class="card"><h3>${esc(t('Runways · best first'))}</h3>${rows.length ? `<table class="ftable plan">${rows.map((c, i) => c.vrb
        ? `<tr><td class="mono"><b>${esc(c.end)}</b></td><td colspan="3">${esc(t('variable {s} kt', {s: c.spd}))}</td></tr>`
        : `<tr${i === 0 ? ' class="bestrow"' : ''}><td class="mono"><b>${esc(c.end)}</b><div class="n">${esc(c.hdg || '—')}° · ${U.alt(c.len)}</div></td>
          <td class="mono" style="color:${c.hw >= 0 ? 'var(--ok)' : 'var(--bad)'}">${c.hw >= 0 ? 'HW ' + c.hw : 'TW ' + -c.hw}${c.ghw != null ? `<div class="n">${esc(t('gust'))} ${c.ghw >= 0 ? 'HW ' + c.ghw : 'TW ' + -c.ghw}</div>` : ''}</td>
          <td class="mono">XW ${c.xw ? (c.xw > 0 ? 'R ' : 'L ') + Math.abs(c.xw) : 0}${c.gxw != null ? `<div class="n">${esc(t('gust'))} ${Math.abs(c.gxw)}</div>` : ''}</td>
          <td>${i === 0 ? `<span class="chip ok">${esc(t('best'))}</span>` : ''}</td></tr>`).join('')}</table>`
      : `<div class="empty">${esc(t('No wind: download the METAR or type it.'))}</div>`}</div></div>`;
}

// ------------------------------------------------------------ T2 radial / DME (also map long-press)
function radialHtml(r) {
  if (r.error) return `<div class="warnbox">${esc(r.error === 'not_found' ? t('Point not found') : r.error)}</div>`;
  return `<div class="pp-sub">${esc(r.point.desc)}</div>
    ${r.vors.map(v => `<div class="kv"><span class="k"><b style="color:var(--fg)">${esc(v.id)}</b> ${esc(v.name)}<br>${fq(v.freq, 'MHz')}</span>
      <span class="mono" style="text-align:right">${v.radial ? `R-<b style="font-size:20px">${v.radial}</b>` : esc(t('DME only'))}<br>${v.dme} nm</span></div>`).join('') || `<div class="empty">${esc(t('No VOR within 180 nm.'))}</div>`}
    ${r.dest ? `<div class="kv"><span class="k">${esc(t('To {id}', {id: r.dest.id}))}</span><span class="mono">MC <b style="font-size:18px">${r.dest.crs || '—'}°</b> · ${r.dest.dist} nm</span></div>` : ''}`;
}
async function toolRadial() {
  const st = S.tool.radial || {}, dest = plan() ? plan().arr : '';
  let res = '';
  if (st.q) res = radialHtml(await api(`/api/radial?q=${encodeURIComponent(st.q)}&vor=${encodeURIComponent(st.vor || '')}&dest=${encodeURIComponent(dest)}`).catch(e => ({error: e.message})));
  return `<div class="grid g2"><div class="card"><h3>${esc(t('Point'))}</h3>
      <div class="row c2"><div class="fld"><label>${esc(t('Code or lat, lon'))}</label><input data-tr="q" value="${esc(st.q || '')}" placeholder="LIRA, OST, 41.8, 12.6" autocomplete="off"></div>
        <div class="fld"><label>${esc(t('VOR (optional)'))}</label><input data-tr="vor" value="${esc(st.vor || '')}" placeholder="${esc(t('nearest 3'))}" autocomplete="off"></div></div>
      <button class="btn pri" data-trgo="1">${esc(t('Compute'))}</button>
      <div class="mut" style="font-size:12px;margin-top:10px">${esc(t('Tip: on the Map, press and hold a point for the same result. Radials are magnetic, from the VOR (its own declination).'))}</div></div>
    <div class="card"><h3>${esc(t('Result'))}${dest ? ' · ' + esc(t('distance to {id}', {id: dest})) : ''}</h3>${res ? `<div class="pp">${res}</div>` : `<div class="empty">${esc(t('Type a point and press Compute.'))}</div>`}</div></div>`;
}
function toolInput(e) {
  const tg = e.target;
  if (tg.dataset.tw) {
    const st = S.tool.wind = S.tool.wind || {}, icao = S.data.apts[rolesOf(S.data).includes(st.role) ? st.role : 'arr'].icao;
    st.man = st.man || {}; st.man[icao] = Object.assign({dir: '', spd: '', gst: ''}, st.man[icao], {[tg.dataset.tw]: tg.value.trim().toUpperCase()});
    toolSave(); clearTimeout(S.twT);
    const k = tg.dataset.tw;   // redraw the table, then put the cursor back (keyboard stays open)
    S.twT = setTimeout(() => render().then(() => { const el = $(`[data-tw="${k}"]`); if (el) { el.focus(); el.setSelectionRange(el.value.length, el.value.length); } }), 900);
    return true;
  }
  if (tg.dataset.tml) { TM.cd.label = tg.value; tmSave(); return true; }
  if (tg.dataset.tmm) return true;
  if (tg.dataset.tr) { (S.tool.radial = S.tool.radial || {})[tg.dataset.tr] = tg.value.trim(); toolSave(); return true; }
  return false;
}

// ------------------------------------------------------------ T4 timers (survive page changes and app restarts)
const TM = Object.assign({flight: {start: null, acc: 0}, cd: {end: null, dur: 0, label: '', fired: false}, laps: []}, store.get('timers', {}));
function tmSave() { store.set('timers', TM); }
const tmFlight = () => TM.flight.acc + (TM.flight.start ? Date.now() - TM.flight.start : 0);
function hms(ms, short) {
  const s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  const p = v => String(v).padStart(2, '0');
  return h || !short ? `${h}:${p(m)}:${p(x)}` : `${m}:${p(x)}`;
}
let audioCtx = null;
function beep(times) {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    for (let i = 0; i < times; i++) {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain(), t0 = audioCtx.currentTime + i * 0.35;
      o.frequency.value = 880; o.connect(g); g.connect(audioCtx.destination);
      g.gain.setValueAtTime(0.25, t0); g.gain.exponentialRampToValueAtTime(0.001, t0 + 0.25);
      o.start(t0); o.stop(t0 + 0.26);
    }
  } catch (e) { /* no audio */ }
}
function tmFlightToggle() {
  if (TM.flight.start) { TM.flight.acc += Date.now() - TM.flight.start; TM.flight.start = null; }
  else TM.flight.start = Date.now();
  if (!audioCtx) beep(0);   // unlock audio with this tap, for the countdown alarm later
  tmSave(); tmTick();
}
function tmTick() {
  const cdLeft = TM.cd.end ? TM.cd.end - Date.now() : null;
  if (TM.cd.end && cdLeft <= 0 && !TM.cd.fired) {
    TM.cd.fired = true; tmSave(); beep(4); toast(`⌛ ${TM.cd.label || t('Countdown')}: ${t('time!')}`, true);
  }
  const b = $('#tmr');
  if (b) {
    const alarm = TM.cd.end && TM.cd.fired;
    b.classList.toggle('run', !!TM.flight.start); b.classList.toggle('alarm', !!alarm);
    b.innerHTML = `⏱ ${hms(tmFlight(), true)}${TM.cd.end ? ` <span class="cd">⌛ ${alarm ? esc(t('TIME')) : hms(cdLeft, true)}</span>` : ''}`;
  }
  const f = $('#t-flight'); if (f) f.textContent = hms(tmFlight());
  const c = $('#t-cd'); if (c) c.textContent = TM.cd.end ? (cdLeft > 0 ? hms(cdLeft) : t('TIME')) : hms(TM.cd.dur || 0);
}
function toolTimers() {
  const p = plan(), next = p && p.wpts[TM.laps.length + 1];
  const pre = [1, 2, 3, 5, 10, 15, 30, 45, 60];
  let prev = 0;
  return `<div class="grid g2">
    <div class="card"><h3>${esc(t('Flight time'))}</h3><div class="tbig mono" id="t-flight">${hms(tmFlight())}</div>
      <div class="tbtns"><button class="btn pri" data-tm="flight">${TM.flight.start ? '❚❚ ' + esc(t('Stop')) : '▶ ' + esc(t('Start'))}</button>
        <button class="btn" data-tm="freset">${esc(t('Reset'))}</button></div>
      <div class="mut" style="font-size:12px;margin-top:8px">${esc(t('Same timer as ⏱ in the top bar (tap it to start/stop).'))}</div></div>
    <div class="card"><h3>${esc(t('Countdown'))} ${TM.cd.label ? '· ' + esc(TM.cd.label) : ''}</h3><div class="tbig mono ${TM.cd.fired ? 'alarm' : ''}" id="t-cd">—</div>
      <div class="tbtns">${pre.map(m => `<button class="btn small" data-tmcd="${m}">${m}′</button>`).join('')}</div>
      <div class="row c2" style="margin-top:8px"><div class="fld"><label>${esc(t('Label'))}</label><input data-tml="1" value="${esc(TM.cd.label || '')}" placeholder="${esc(t('Tank switch, approach…'))}"></div>
        <div class="fld"><label>${esc(t('Minutes'))}</label><input data-tmm="1" inputmode="decimal" placeholder="7.5"></div></div>
      <div class="tbtns"><button class="btn pri" data-tm="cdgo">▶ ${esc(t('Start custom'))}</button><button class="btn" data-tm="cdstop">${TM.cd.fired ? '✓ OK' : '✕ ' + esc(t('Cancel'))}</button></div></div>
  </div>
  <div class="card"><div style="display:flex;align-items:center;gap:10px"><h3 style="flex:1;margin:0">${esc(t('Laps'))}</h3>
      <button class="btn pri" data-tm="lap">⚑ ${esc(t('Lap'))}${next ? ' · ' + esc(next.id) : ''}</button><button class="btn small" data-tm="lclear">${esc(t('Clear'))}</button></div>
    ${TM.laps.length ? `<table class="ftable plan" style="margin-top:8px">${TM.laps.map((l, i) => { const d = l.t - prev; prev = l.t;
        return `<tr><td class="mono mut">${i + 1}</td><td>${esc(l.label)}</td><td class="mono" style="text-align:right">${hms(l.t)}</td><td class="mono mut" style="text-align:right">+${hms(d, true)}</td></tr>`; }).join('')}</table>`
      : `<div class="empty">${esc(t('Tap Lap at each waypoint: it records the flight time (next waypoint of the plan as label).'))}</div>`}</div>`;
}
function tmClick(tg) {
  const k = tg.dataset.tm;
  if (tg.dataset.tmcd) { const m = +tg.dataset.tmcd; Object.assign(TM.cd, {dur: m * 60000, end: Date.now() + m * 60000, fired: false}); beep(0); }
  else if (k === 'flight') tmFlightToggle();
  else if (k === 'freset') { ask(t('Reset the flight time?'), t('Reset'), true).then(ok => { if (ok) { TM.flight = {start: null, acc: 0}; tmSave(); render(); } }); return; }
  else if (k === 'cdgo') { const m = parseFloat(($('[data-tmm]') || {}).value); if (!(m > 0)) return toast(t('Type the minutes'), true);
    Object.assign(TM.cd, {dur: m * 60000, end: Date.now() + m * 60000, fired: false}); beep(0); }
  else if (k === 'cdstop') Object.assign(TM.cd, {end: null, fired: false});
  else if (k === 'lap') { const p = plan(), w = p && p.wpts[TM.laps.length + 1]; TM.laps.push({t: tmFlight(), label: w ? w.id + (w.comment ? ' · ' + w.comment.split(' - ')[0] : '') : t('Lap') + ' ' + (TM.laps.length + 1)}); }
  else if (k === 'lclear') { ask(t('Clear all laps?'), t('Clear'), true).then(ok => { if (ok) { TM.laps = []; tmSave(); render(); } }); return; }
  tmSave(); render();
}
setInterval(tmTick, 1000);

// ------------------------------------------------------------ T5 whiteboard (one per flight, vector strokes, saved on the server)
const BD = {pen: store.get('pen', {c: '#ffffff', w: 3}), cache: {}, timers: {}};
const PEN_COLORS = ['#ffffff', '#ffd166', '#3fb6ff', '#f85149', '#3fb950'];
function boardHtml(key, mode) {
  const P = BD.pen;
  return `<div class="board ${mode}" data-board="${esc(key)}">
    <div class="bd-tools">${PEN_COLORS.map(c => `<button class="bd-c ${P.c === c ? 'on' : ''}" data-bdc="${c}" style="background:${c}"></button>`).join('')}
      <button class="tg ${P.w === 3 && P.c !== 'erase' ? 'on' : ''}" data-bdw="3">${esc(t('Thin'))}</button><button class="tg ${P.w === 7 && P.c !== 'erase' ? 'on' : ''}" data-bdw="7">${esc(t('Thick'))}</button>
      <button class="tg ${P.c === 'erase' ? 'on' : ''}" data-bdc="erase">⌫ ${esc(t('Eraser'))}</button>
      <span class="grow"></span><button class="btn small" data-bd="undo">↶ ${esc(t('Undo'))}</button><button class="btn small" data-bd="clear">${esc(t('Clear'))}</button></div>
    <canvas></canvas></div>`;
}
async function boardInit() {
  for (const el of $$('.board')) {
    const key = el.dataset.board, cv = $('canvas', el);
    const h = el.classList.contains('full') ? Math.max(300, $('#view').clientHeight - 120) : 420;
    cv.width = cv.clientWidth; cv.height = h; cv.style.height = h + 'px';
    if (!BD.cache[key]) BD.cache[key] = (await api('/api/board/' + encodeURIComponent(key)).catch(() => null)) || {strokes: []};
    boardDraw(cv, BD.cache[key]);
    let cur = null;
    const pos = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) / cv.width, (e.clientY - r.top) / cv.width]; };
    cv.onpointerdown = e => { e.preventDefault(); cv.setPointerCapture(e.pointerId); cur = {c: BD.pen.c, w: BD.pen.w, p: [pos(e)]}; BD.cache[key].strokes.push(cur); };
    cv.onpointermove = e => { if (!cur) return; cur.p.push(pos(e)); boardStroke(cv.getContext('2d'), cur, cv.width, cur.p.length - 2); };
    cv.onpointerup = cv.onpointercancel = () => { if (!cur) return; cur = null; boardSave(key); };
  }
}
function boardStroke(g, s, W, from) {
  g.save();
  g.globalCompositeOperation = s.c === 'erase' ? 'destination-out' : 'source-over';
  g.strokeStyle = s.c === 'erase' ? '#000' : s.c; g.lineWidth = s.c === 'erase' ? 24 : s.w; g.lineCap = g.lineJoin = 'round';
  g.beginPath();
  const i0 = Math.max(0, from || 0);
  g.moveTo(s.p[i0][0] * W, s.p[i0][1] * W);
  for (let i = i0 + 1; i < s.p.length; i++) g.lineTo(s.p[i][0] * W, s.p[i][1] * W);
  if (s.p.length === 1) g.lineTo(s.p[0][0] * W + 0.1, s.p[0][1] * W);
  g.stroke(); g.restore();
}
function boardDraw(cv, b) { const g = cv.getContext('2d'); g.clearRect(0, 0, cv.width, cv.height); b.strokes.forEach(s => boardStroke(g, s, cv.width, 0)); }
function boardSave(key) {
  clearTimeout(BD.timers[key]);
  BD.timers[key] = setTimeout(() => putJSON('/api/board/' + encodeURIComponent(key), BD.cache[key]).catch(e => toast(t('Board not saved: {e}', {e: e.message}), true)), 800);
}
function boardClick(tg) {
  const el = tg.closest('.board'), key = el.dataset.board, b = BD.cache[key];
  if (tg.dataset.bdc) BD.pen.c = tg.dataset.bdc;
  if (tg.dataset.bdw) { BD.pen.w = +tg.dataset.bdw; if (BD.pen.c === 'erase') BD.pen.c = '#ffffff'; }
  if (tg.dataset.bd === 'undo' && b) { b.strokes.pop(); boardSave(key); }
  if (tg.dataset.bd === 'clear' && b) {
    ask(t('Clear the whole board?'), t('Clear'), true).then(ok => {
      if (!ok) return; b.strokes = []; boardSave(key);
      const cv = $('canvas', el); if (cv) boardDraw(cv, b);
    });
    return;
  }
  store.set('pen', BD.pen);
  el.outerHTML = boardHtml(key, el.classList.contains('full') ? 'full' : 'kb');
  boardInit();
}

// ------------------------------------------------------------ T3 T6 T7 T8 T9 T10 T11: small calculators
// Each tool = a form + a pure result function. Typing never redraws the inputs (keyboard stays open):
// only the result box (#tres) is rewritten. Values are remembered per tool (S.tool[id]).
const num = v => { const x = parseFloat(String(v == null ? '' : v).replace(',', '.')); return isNaN(x) ? null : x; };
const r0 = x => Math.round(x), deg = x => ((Math.round(x) % 360) + 360) % 360 || 360;
const d3 = x => String(deg(x)).padStart(3, '0');
function tv(id, k, def) { const s = S.tool[id] || {}; return s[k] != null && s[k] !== '' ? s[k] : def; }
function tin(id, k, label, def, opt) {
  opt = opt || {};
  const s = S.tool[id] || {};
  return `<div class="fld"><label>${esc(label)}</label><input data-tv="${id}.${k}" value="${esc(s[k] != null ? s[k] : '')}"
    placeholder="${esc(def == null ? '' : def)}" ${opt.text ? 'autocomplete="off"' : 'inputmode="decimal"'}></div>`;
}
function tseg(id, k, opts, def) {
  const v = tv(id, k, def);
  return `<div class="segw" style="margin:0">${opts.map(([x, txt]) => `<button class="${v === x ? 'on' : ''}" data-tseg="${id}.${k}" data-v="${x}">${esc(txt)}</button>`).join('')}</div>`;
}
function depWind() { const p = plan(); const w = p && metarWind(p.dep); return w && !w.vrb ? w : null; }
function planMagvar() { const p = plan(), a = p && S.data.apts.dep; return a && a.magvar != null ? a.magvar : 0; }
const arrApt = () => (S.data && S.data.apts && S.data.apts.arr) || {};
const PRESS_INHG = () => CFG.general.unit_pressure === 'inhg';
const TOOLF = {
  triangle: {
    form(id) {
      const w = depWind();
      return `<div class="row c3">${tin(id, 'tas', t('TAS kt'), 150)}${tin(id, 'wd', t('Wind from ° (true)'), w ? w.dir : 0)}${tin(id, 'ws', t('Wind kt'), w ? w.spd : 0)}</div>
        <div class="row c3">${tin(id, 'tc', t('Single leg: true course °'), '')}${tin(id, 'dist', t('Distance nm'), '')}${tin(id, 'var', t('Variation ° (E +)'), planMagvar())}</div>
        <div class="mut" style="font-size:12px">${esc(t('Empty fields use the grey value. Wind default: departure METAR. The table below uses every leg of the flight plan.'))}</div>`;
    },
    calc(id) {
      const tas = num(tv(id, 'tas', 150)), w = depWind();
      const wd = num(tv(id, 'wd', w ? w.dir : 0)), ws = num(tv(id, 'ws', w ? w.spd : 0)), vr = num(tv(id, 'var', planMagvar())) || 0;
      if (!tas) return `<div class="empty">${esc(t('Type the TAS.'))}</div>`;
      const solve = tc => {
        const a = (wd - tc) * Math.PI / 180, x = ws * Math.sin(a) / tas;
        if (Math.abs(x) >= 1) return null;
        const wca = Math.asin(x) * 180 / Math.PI, gs = tas * Math.cos(wca * Math.PI / 180) - ws * Math.cos(a);
        return {wca, th: tc + wca, mh: tc + wca - vr, gs};
      };
      let html = '';
      const tc1 = num(tv(id, 'tc', '')), d1 = num(tv(id, 'dist', ''));
      if (tc1 != null) {
        const s = solve(tc1);
        html += s ? `<div class="bigres"><div><span>${esc(t('Heading (mag)'))}</span><b>${d3(s.mh)}°</b></div><div><span>GS</span><b>${r0(s.gs)} kt</b></div>
          <div><span>WCA</span><b>${s.wca >= 0 ? 'R' : 'L'} ${Math.abs(r0(s.wca))}°</b></div>${d1 ? `<div><span>${esc(t('Time'))}</span><b>${hms(d1 / s.gs * 3600000, true)}</b></div>` : ''}</div>`
          : `<div class="warnbox">${esc(t('Wind stronger than TAS on this course.'))}</div>`;
      }
      const p = plan();
      if (p && p.wpts.length > 1) {
        let tot = 0;
        html += `<table class="ftable plan"><tr class="n"><td>${esc(t('Leg'))}</td><td style="text-align:right">TC</td><td style="text-align:right">MH</td><td style="text-align:right">GS</td><td style="text-align:right">nm</td><td style="text-align:right">${esc(t('Time'))}</td><td style="text-align:right">${esc(t('Total'))}</td></tr>
          ${p.wpts.slice(1).map((wp, i) => { const s = solve(wp.tcrs); if (!s) return ''; const ms = wp.dist / s.gs * 3600000; tot += ms;
            return `<tr><td class="mono">${esc(p.wpts[i].id)} → ${esc(wp.id)}</td><td class="mono" style="text-align:right">${d3(wp.tcrs)}</td>
              <td class="mono" style="text-align:right"><b>${d3(s.mh)}</b></td><td class="mono" style="text-align:right">${r0(s.gs)}</td>
              <td class="mono" style="text-align:right">${wp.dist}</td><td class="mono" style="text-align:right">${hms(ms, true)}</td><td class="mono" style="text-align:right">${hms(tot, true)}</td></tr>`; }).join('')}</table>`;
      } else html += `<div class="mut" style="margin-top:8px">${esc(t('No flight plan: only the single-leg calculation.'))}</div>`;
      return html;
    },
  },
  descent: {
    form(id) {
      const p = plan(), cruise = p ? p.cruise : 0;
      return `<div class="row c3">${tin(id, 'from', t('From altitude ft'), cruise || 8500)}${tin(id, 'to', t('To altitude ft'), (arrApt().elev || 0) + 1500)}${tin(id, 'gs', t('Ground speed kt'), 150)}</div>
        <div class="row c2"><div class="fld"><label>${esc(t('Profile'))}</label>${tseg(id, 'mode', [['deg', t('Angle °')], ['fpm', t('Rate ft/min')]], 'deg')}</div>
          ${tv(id, 'mode', 'deg') === 'deg' ? tin(id, 'ang', t('Angle °'), 3) : tin(id, 'vs', t('Rate ft/min'), 500)}</div>
        <div class="mut" style="font-size:12px">${esc(t('Default target: arrival elevation + 1500 ft (pattern).'))}</div>`;
    },
    calc(id) {
      const p = plan(), cruise = p ? p.cruise : 0;
      const from = num(tv(id, 'from', cruise || 8500)), to = num(tv(id, 'to', (arrApt().elev || 0) + 1500)), gs = num(tv(id, 'gs', 150));
      if (from == null || to == null || !gs || from <= to) return `<div class="empty">${esc(t('From must be higher than To.'))}</div>`;
      const dh = from - to;
      let vs, nm;
      if (tv(id, 'mode', 'deg') === 'deg') { const a = num(tv(id, 'ang', 3)) || 3; vs = gs * 101.27 * Math.tan(a * Math.PI / 180); nm = dh / (6076 * Math.tan(a * Math.PI / 180)); }
      else { vs = num(tv(id, 'vs', 500)) || 500; nm = dh / vs * gs / 60; }
      const min = dh / vs;
      const marks = [];
      for (let h = Math.ceil(to / 1000) * 1000; h < from; h += 1000) marks.push(h);
      return `<div class="bigres"><div><span>${esc(t('Start descent'))}</span><b>${nm.toFixed(1)} nm</b></div><div><span>${esc(t('Vertical speed'))}</span><b>${r0(vs / 10) * 10} ft/min</b></div>
        <div><span>${esc(t('Time'))}</span><b>${hms(min * 60000, true)}</b></div><div><span>${esc(t('Height to lose'))}</span><b>${r0(dh)} ft</b></div></div>
        <table class="ftable plan"><tr class="n"><td>${esc(t('Altitude'))}</td><td style="text-align:right">${esc(t('nm before target'))}</td></tr>
        ${marks.reverse().map(h => `<tr><td class="mono">${h} ft</td><td class="mono" style="text-align:right">${((h - to) / dh * nm).toFixed(1)}</td></tr>`).join('')}</table>`;
    },
  },
  convert: {
    rows: [['hPa', 'inHg', x => x / 33.8639, x => x * 33.8639, 2, 0], ['°C', '°F', x => x * 9 / 5 + 32, x => (x - 32) * 5 / 9, 0, 1],
           ['kg', 'lb', x => x * 2.20462, x => x / 2.20462, 0, 0], ['L', 'US gal', x => x / 3.78541, x => x * 3.78541, 1, 0],
           ['m', 'ft', x => x * 3.28084, x => x / 3.28084, 0, 0], ['km', 'nm', x => x / 1.852, x => x * 1.852, 1, 1],
           ['kt', 'km/h', x => x * 1.852, x => x / 1.852, 0, 0], ['m/s', 'kt', x => x * 1.94384, x => x / 1.94384, 0, 1],
           ['L AVGAS', 'lb', x => x * 0.72 * 2.20462, x => x / 2.20462 / 0.72, 0, 0], ['L Jet A', 'lb', x => x * 0.80 * 2.20462, x => x / 2.20462 / 0.80, 0, 0]],
    form() {
      return `<table class="ftable conv">${this.rows.map((r, i) => `<tr><td><input data-cv="${i}.0" inputmode="decimal"></td><td class="u">${esc(r[0])}</td>
        <td class="mut">⇄</td><td><input data-cv="${i}.1" inputmode="decimal"></td><td class="u">${esc(r[1])}</td></tr>`).join('')}</table>
        <div class="mut" style="font-size:12px">${esc(t('Type in either box. Fuel: AVGAS 0.72 kg/L, Jet A 0.80 kg/L.'))}</div>`;
    },
    calc() { return ''; },
  },
  fuel: {
    // defaults from the aircraft profile (P7c): cruise TAS, fuel flow, unit, reserve, taxi
    pr() { const p = profile() || {}; return {tas: p.tas || 150, ff: p.ff || '', u: p.fuel_unit || U.fuelUnit(), res: p.reserve_min || 45, taxi: p.taxi || 0, cap: p.capacity || 0, name: p.name || ''}; },
    tripDef() { const p = plan(); return p ? r0(p.nm / this.pr().tas * 60) : ''; },
    form(id) {
      const d = this.pr();
      return `<div class="row c3"><div class="fld"><label>${esc(t('Unit'))}</label>${tseg(id, 'u', [['gal', 'US gal'], ['L', 'L'], ['lb', 'lb'], ['kg', 'kg']], d.u)}</div>
          ${tin(id, 'fob', t('Fuel on board') + (d.cap ? ` (max ${d.cap})` : ''), '')}${tin(id, 'ff', t('Fuel flow per hour'), d.ff)}</div>
        <div class="row c4">${tin(id, 'trip', t('Trip min'), this.tripDef())}${tin(id, 'alt', t('To alternate min'), 20)}${tin(id, 'res', t('Final reserve min'), d.res)}${tin(id, 'taxi', t('Taxi + extra'), d.taxi)}</div>
        <div class="mut" style="font-size:12px">${esc(d.name ? t('Defaults from the profile {a}: trip at {tas} kt.', {a: d.name, tas: d.tas}) : t('Trip default: plan distance at 150 kt.'))}</div>`;
    },
    calc(id) {
      const d = this.pr(), u = tv(id, 'u', d.u), fob = num(tv(id, 'fob', '')), ff = num(tv(id, 'ff', d.ff));
      if (!fob || !ff) return `<div class="empty">${esc(t('Type fuel on board and fuel flow.'))}</div>`;
      const m = k => (num(tv(id, k, {trip: this.tripDef() || 0, alt: 20, res: d.res}[k])) || 0) / 60 * ff;
      const taxi = num(tv(id, 'taxi', d.taxi)) || 0, need = m('trip') + m('alt') + m('res') + taxi, extra = fob - need;
      const f = x => `${x.toFixed(1)} ${u}`;
      return `<div class="bigres"><div><span>${esc(t('Endurance'))}</span><b>${hms(fob / ff * 3600000, true)}</b></div><div><span>${esc(t('Required'))}</span><b>${f(need)}</b></div>
        <div><span>${esc(extra >= 0 ? t('Extra') : t('MISSING'))}</span><b style="color:${extra >= 0 ? 'var(--ok)' : 'var(--bad)'}">${f(Math.abs(extra))}</b></div>
        <div><span>${esc(t('Extra time'))}</span><b>${extra >= 0 ? hms(extra / ff * 3600000, true) : '—'}</b></div></div>
        <table class="ftable plan"><tr><td>${esc(t('Taxi + extra'))}</td><td class="mono" style="text-align:right">${f(taxi)}</td></tr><tr><td>${esc(t('Trip'))}</td><td class="mono" style="text-align:right">${f(m('trip'))}</td></tr>
        <tr><td>${esc(t('Alternate'))}</td><td class="mono" style="text-align:right">${f(m('alt'))}</td></tr><tr><td>${esc(t('Final reserve'))}</td><td class="mono" style="text-align:right">${f(m('res'))}</td></tr></table>`;
    },
  },
  density: {
    def() {
      const a = arrApt(), m = a.icao && S.wx && S.wx[a.icao] && S.wx[a.icao].metar;
      const qnh = m && m.altim ? m.altim : 1013.25;
      return {elev: a.elev || 0, qnh: PRESS_INHG() ? (qnh / 33.8639).toFixed(2) : r0(qnh), oat: m && m.temp != null ? m.temp : 15};
    },
    form(id) {
      const d = this.def();
      return `<div class="row c3">${tin(id, 'elev', t('Elevation ft'), d.elev)}${tin(id, 'qnh', 'QNH ' + (PRESS_INHG() ? 'inHg' : 'hPa'), d.qnh)}${tin(id, 'oat', t('OAT °C'), d.oat)}</div>
        <div class="mut" style="font-size:12px">${esc(t('Defaults: arrival airport and its downloaded METAR.'))}</div>`;
    },
    calc(id) {
      const d = this.def(), elev = num(tv(id, 'elev', d.elev)), oat = num(tv(id, 'oat', d.oat));
      let qnh = num(tv(id, 'qnh', d.qnh));
      if (qnh && PRESS_INHG()) qnh *= 33.8639;
      if (elev == null || !qnh || oat == null) return '';
      const pa = elev + 145442.2 * (1 - Math.pow(qnh / 1013.25, 0.190263)), isa = 15 - 1.98 * pa / 1000, da = pa + 118.8 * (oat - isa);
      return `<div class="bigres"><div><span>${esc(t('Pressure altitude'))}</span><b>${r0(pa)} ft</b></div><div><span>${esc(t('Density altitude'))}</span><b style="color:${da - elev > 2000 ? 'var(--warn)' : 'var(--fg)'}">${r0(da)} ft</b></div>
        <div><span>${esc(t('ISA temp at PA'))}</span><b>${isa.toFixed(1)} °C</b></div><div><span>${esc(t('ISA deviation'))}</span><b>${(oat - isa) >= 0 ? '+' : ''}${(oat - isa).toFixed(1)} °C</b></div></div>`;
    },
  },
  holding: {
    form(id) {
      return `<div class="row c3">${tin(id, 'inb', t('Inbound course °'), '')}${tin(id, 'hdg', t('Your heading to the fix °'), '')}
        <div class="fld"><label>${esc(t('Turns'))}</label>${tseg(id, 'turn', [['R', t('Right (std)')], ['L', t('Left')]], 'R')}</div></div>`;
    },
    calc(id) {
      const inb = num(tv(id, 'inb', '')), hdg = num(tv(id, 'hdg', '')), R = tv(id, 'turn', 'R') === 'R';
      if (inb == null || hdg == null) return `<div class="empty">${esc(t('Type the inbound course and your heading.'))}</div>`;
      const th = ((hdg - inb) % 360 + 360) % 360;   // heading relative to the inbound course
      let e;
      if (R) e = th <= 110 || th >= 290 ? 'direct' : th <= 180 ? 'teardrop' : 'parallel';
      else e = th >= 250 || th <= 70 ? 'direct' : th >= 180 ? 'teardrop' : 'parallel';
      const out = inb + 180, tear = R ? inb + 150 : inb + 210, turn = t(R ? 'right' : 'left'), back = t(R ? 'left' : 'right');
      const how = {direct: t('Cross the fix, turn {turn} to outbound {out}°, 1 min, then turn {turn} inbound {inb}°.', {turn, out: d3(out), inb: d3(inb)}),
                   teardrop: t('Cross the fix, fly {tear}° for 1 min, then turn {turn} to intercept inbound {inb}°.', {turn, tear: d3(tear), inb: d3(inb)}),
                   parallel: t('Cross the fix, fly outbound {out}° (non-holding side) for 1 min, turn {back} back to the fix, then join the hold.', {back, out: d3(out)})}[e];
      const side = R ? 1 : -1, svgArrow = (a, c) => { const r = (a - inb) * Math.PI / 180, x = 150 - Math.sin(r) * 70, y = 40 - Math.cos(r) * -70;
        return `<line x1="${x}" y1="${y}" x2="150" y2="40" stroke="${c}" stroke-width="3" marker-end="url(#ah)"/>`; };
      return `<div class="bigres"><div><span>${esc(t('Entry'))}</span><b style="text-transform:uppercase;color:var(--acc)">${esc(t(e))}</b></div><div><span>${esc(t('Relative heading'))}</span><b>${r0(th)}°</b></div></div>
        <div class="warnbox" style="background:var(--panel2);border-color:var(--acc);color:var(--fg)">${esc(how)}</div>
        <svg viewBox="0 0 300 200" class="hold"><defs><marker id="ah" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 z" fill="#ffd166"/></marker></defs>
          <rect x="${side > 0 ? 150 : 90}" y="40" width="60" height="120" rx="30" fill="none" stroke="#3fb6ff" stroke-width="2"/>
          <line x1="150" y1="160" x2="150" y2="40" stroke="#3fb6ff" stroke-width="3"/>
          <circle cx="150" cy="40" r="6" fill="#fff"/><text x="160" y="30" fill="#8b98a5" font-size="12">FIX</text>
          <text x="${side > 0 ? 100 : 160}" y="175" fill="#8b98a5" font-size="12">inbound ${d3(inb)}°</text>
          ${svgArrow(hdg, '#ffd166')}</svg>`;
    },
  },
  calc: {
    form() {
      const k = ['7', '8', '9', '÷', '4', '5', '6', '×', '1', '2', '3', '−', '0', '.', '=', '+', 'C', '⌫', '(', ')'];
      return `<div class="calc"><div class="calc-d mono" id="cdisp">${esc((S.tool.calc || {}).e || '0')}</div>
        <div class="calc-k">${k.map(x => `<button class="btn ${'=÷×−+'.includes(x) ? 'pri' : ''}" data-ck="${x}">${x}</button>`).join('')}</div></div>`;
    },
    calc() { return ''; },
  },
};
function toolForm(id) {
  const T = TOOLF[id];
  const res = ['convert', 'calc'].includes(id) ? '' : `<div class="card" id="tres">${T.calc(id)}</div>`;
  return `<div class="card">${T.form(id)}</div>${res}`;
}
function toolValue(e) {   // typing in a tool: save, then rewrite only the result
  const tg = e.target;
  if (tg.dataset.tv) {
    const [id, k] = tg.dataset.tv.split('.');
    (S.tool[id] = S.tool[id] || {})[k] = tg.value.trim(); toolSave();
    const r = $('#tres'); if (r) r.innerHTML = TOOLF[id].calc(id);
    return true;
  }
  if (tg.dataset.cv) {   // converter: fill the other box of the row
    const [i, side] = tg.dataset.cv.split('.').map(Number), row = TOOLF.convert.rows[i], x = num(tg.value);
    const other = $(`[data-cv="${i}.${1 - side}"]`);
    if (other) other.value = x == null ? '' : (side === 0 ? row[2](x) : row[3](x)).toFixed(side === 0 ? row[4] : row[5]);
    return true;
  }
  return false;
}
function calcKey(k) {
  const st = S.tool.calc = S.tool.calc || {};
  let e = st.e && st.e !== 'Error' ? st.e : '';
  if (k === 'C') e = '';
  else if (k === '⌫') e = e.slice(0, -1);
  else if (k === '=') {
    const x = e.replace(/×/g, '*').replace(/÷/g, '/').replace(/−/g, '-');
    if (!/^[0-9+\-*/(). ]+$/.test(x)) e = 'Error';
    else { try { const v = Function('"use strict";return (' + x + ')')(); e = isFinite(v) ? String(+v.toFixed(6)) : 'Error'; } catch (err) { e = 'Error'; } }
  } else e += k;
  st.e = e; toolSave();
  const d = $('#cdisp'); if (d) d.textContent = e || '0';
}
