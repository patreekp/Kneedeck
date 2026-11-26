/* Kneedeck client: shared helpers, state, units, weather and chart widgets.
   Plain JS, no framework, no build step: it must run on old Android tablets (1 GB RAM). */
'use strict';

// Old PowerVR GPU drivers (e.g. Galaxy Tab 3) hang on GPU-accelerated <canvas>: willReadFrequently makes Chrome draw
// every 2D canvas on the CPU, which is plenty for our drawings. Must run before Leaflet or the board create contexts.
(function () {
  const getCtx = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (type, opts) {
    if (type === '2d') opts = Object.assign({willReadFrequently: true}, opts);
    return getCtx.call(this, type, opts);
  };
})();

// ------------------------------------------------------------ utilities
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const t = (s, vars) => KD.t(s, vars);
const store = {
  get(k, d) { try { const v = localStorage.getItem('kd.' + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem('kd.' + k, JSON.stringify(v)); } catch (e) { /* storage unavailable */ } },
};
const PIN_KEY = 'kd.pin';
async function api(path, opts, retried) {
  opts = Object.assign({}, opts);
  const pin = sessionStorage.getItem(PIN_KEY);
  if (pin) opts.headers = Object.assign({}, opts.headers, {'X-Kneedeck-Pin': pin});
  const r = await fetch(path, opts);
  if (r.status === 401 && !retried) {           // write protected by the PIN: ask once, then retry
    const ok = await new Promise(done => KD.askPin(done));
    if (ok) return api(path, opts, true);
  }
  const j = await r.json().catch(() => null);
  if (!r.ok) {
    const d = j && j.detail;
    const err = new Error(typeof d === 'string' ? d : (d && d.icao ? t('{icao} not found', {icao: d.icao}) : 'HTTP ' + r.status));
    err.status = r.status;
    throw err;
  }
  return j;
}
const putJSON = (path, data) => api(path, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
const postJSON = (path, data) => api(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
let toastT;
function toast(msg, err) {
  const el = $('#toast');
  el.textContent = msg; el.className = 'show' + (err ? ' err' : '');
  clearTimeout(toastT); toastT = setTimeout(() => { el.className = ''; }, err ? 5000 : 2200);
}
function status(msg) { $('#status').textContent = msg || ''; }
// confirmation dialog in the app's style (the native confirm() is the grey Android one)
function ask(msg, okLabel, danger) {
  return new Promise(done => {
    const d = document.createElement('div');
    d.className = 'dlg';
    d.innerHTML = `<div class="dlg-box"><div class="dlg-msg">${esc(msg)}</div>
      <div class="dlg-act"><button class="btn" data-dlg="0">${esc(t('Cancel'))}</button><button class="btn ${danger ? 'danger' : 'pri'}" data-dlg="1">${esc(okLabel || 'OK')}</button></div></div>`;
    d.addEventListener('click', e => {
      const b = e.target.closest('[data-dlg]');
      if (!b && e.target !== d) return;
      e.stopPropagation(); d.remove(); done(!!b && b.dataset.dlg === '1');
    });
    document.body.appendChild(d);
  });
}
const dash = v => v == null || v === '' ? '—' : v;

// Native bridge, present only inside the Android app
const APP = window.KneedeckApp || window.EFBApp || null;

// ------------------------------------------------------------ settings from the server (language, units, modules)
const CFG = {general: {}, modules: []};
const mod = id => CFG.modules.includes(id);

// Units: data are always ft / NM / kt / hPa / °C; only the display changes
const U = {
  alt(ft, bare) {   // altitudes, elevations, runway lengths
    if (ft == null || ft === '') return '—';
    return CFG.general.unit_altitude === 'm' ? Math.round(ft * 0.3048) + (bare ? '' : ' m') : Math.round(ft) + (bare ? '' : ' ft');
  },
  altUnit() { return CFG.general.unit_altitude === 'm' ? 'm' : 'ft'; },
  dist(nm, nd) {
    if (nm == null || nm === '') return '—';
    const km = CFG.general.unit_distance === 'km';
    const v = km ? nm * 1.852 : nm;
    return (nd ? v.toFixed(nd) : Math.round(v)) + (km ? ' km' : ' nm');
  },
  spd(kt) {
    if (kt == null || kt === '') return '—';
    return CFG.general.unit_speed === 'kmh' ? Math.round(kt * 1.852) + ' km/h' : Math.round(kt) + ' kt';
  },
  press(hpa) {
    if (!hpa) return '—';
    return CFG.general.unit_pressure === 'inhg' ? (hpa / 33.8639).toFixed(2) + ' inHg' : Math.round(hpa) + ' hPa';
  },
  temp(c) {
    if (c == null) return '—';
    return CFG.general.unit_temperature === 'f' ? Math.round(c * 9 / 5 + 32) + '°F' : Math.round(c) + '°C';
  },
  fuelUnit() { return {l: 'L', gal: 'gal', kg: 'kg', lb: 'lb'}[CFG.general.unit_fuel] || 'L'; },
};

// ------------------------------------------------------------ state: the active flight plan
const ROLE_SHORT = {dep: 'DEP', arr: 'ARR', alt1: 'ALT 1', alt2: 'ALT 2'};
const S = {data: null, wx: {}, cls: null, cl: {}, aircraft: store.get('aircraft', null)};
const plan = () => S.data && S.data.plan;
const flightKey = () => (S.data && S.data.key) || 'scratch';
function rolesOf(d) { return d && d.apts ? ['dep', 'arr', 'alt1', 'alt2'].filter(r => d.apts[r]) : []; }
function legIcaos() { return rolesOf(S.data).map(r => S.data.apts[r].icao); }

async function loadPlan() {
  status(t('Loading…'));
  S.data = await api('/api/plan');
  const p = plan();
  $('#legname').innerHTML = p ? `${esc(p.dep)}<span class="arrow">→</span>${esc(p.arr)}${S.data.mode === 'auto' ? ' <span class="auto">AUTO</span>' : ''}`
                              : `<span class="mut">${esc(t('No flight plan'))}</span>`;
  S.wx = legIcaos().length ? await api('/api/wx?ids=' + legIcaos().join(',')).catch(() => ({})) : {};   // saved copy only
  status('');
}

// ------------------------------------------------------------ WEATHER (real METAR/TAF; internet only on "Refresh")
const CAT_CLS = {VFR: 'ok', MVFR: 'acc', IFR: 'bad', LIFR: 'bad'};
function wxVis(v) {
  if (v == null || v === '') return '—';
  const s = String(v);
  if (s.endsWith('+')) return '≥10 km';
  const km = parseFloat(s) * 1.609;
  return km >= 5 ? Math.round(km) + ' km' : Math.round(km * 10) * 100 + ' m';
}
function wxAge(m) {
  if (!m || !m.obsTime) return '';
  const min = Math.round((Date.now() / 1000 - m.obsTime) / 60);
  return min < 60 ? t('{m} min ago', {m: min}) : t('{h} h {m} min ago', {h: Math.floor(min / 60), m: min % 60});
}
function wxBlock(icao, e) {
  if (!e) return `<div class="mut">${esc(icao)}: ${esc(t('not downloaded yet'))}</div>`;
  const m = e.metar;
  if (!m) return `<div class="mut">${esc(icao)}: ${esc(t('no weather station within 80 nm'))}</div>`;
  const wind = !m.wspd ? t('Calm') : `${m.wdir === 'VRB' ? 'VRB' : String(m.wdir).padStart(3, '0') + '°'} ${U.spd(m.wspd)}${m.wgst ? ' G' + m.wgst : ''}`;
  const clouds = m.cover === 'CAVOK' ? 'CAVOK' : (m.clouds || []).map(c => `${c.cover} ${c.base != null ? c.base : ''}`).join(' · ') || (m.cover || '—');
  const taf = m.rawTaf ? m.rawTaf.split(/ (?=FM\d|BECMG|TEMPO|PROB)/).map(esc).join('<br>&nbsp;&nbsp;') : '';
  return `<div class="wx">
    <div class="wxh"><b class="mono">${esc(icao)}</b>
      ${m.fltCat ? `<span class="chip ${CAT_CLS[m.fltCat] || ''}">${esc(m.fltCat)}</span>` : ''}
      ${e.from !== icao ? `<span class="chip warn">${esc(t('from {s}, {d}', {s: e.from, d: U.dist(e.dist)}))}</span>` : ''}
      <span class="mut" style="font-size:13px">${wxAge(m)}</span></div>
    <div class="wxg">
      <div><span>${esc(t('Wind'))}</span><b>${wind}</b></div><div><span>${esc(t('Visibility'))}</span><b>${wxVis(m.visib)}</b></div>
      <div><span>${esc(t('Clouds'))}</span><b>${esc(clouds)}</b></div><div><span>T / Td</span><b>${U.temp(m.temp)} / ${U.temp(m.dewp)}</b></div>
      <div><span>QNH</span><b>${U.press(m.altim)}</b></div></div>
    <div class="mono raw">${esc(m.rawOb || '')}</div>
    ${taf ? `<div class="mono raw">${taf}</div>` : ''}</div>`;
}
function wxCard(icaos) {
  if (!mod('weather') || !icaos.length) return '';
  const fetched = icaos.map(i => S.wx && S.wx[i] && S.wx[i].fetched).filter(Boolean).sort()[0];
  return `<div class="card"><div style="display:flex;align-items:center;gap:10px;margin-bottom:6px">
      <h3 style="margin:0;flex:1">${esc(t('Weather'))} <span class="mut" style="font-weight:400;text-transform:none;letter-spacing:0">· ${esc(t('real METAR/TAF'))}${
        fetched ? ' · ' + esc(t('downloaded {time}', {time: new Date(fetched).toLocaleTimeString(CFG.general.language || [], {hour: '2-digit', minute: '2-digit'})})) : ''}</span></h3>
      <button class="btn small" data-wx="${esc(icaos.join(','))}">⟳ ${esc(t('Refresh'))}</button></div>
    ${icaos.map(i => wxBlock(i, S.wx && S.wx[i])).join('')}</div>`;
}
function metarWind(icao) {
  const e = S.wx && S.wx[icao], m = e && e.metar;
  if (!m || m.wspd == null) return null;
  if (!m.wspd) return {dir: 0, spd: 0, gst: 0, label: t('calm')};
  if (m.wdir === 'VRB' || m.wdir == null) return {vrb: true, spd: m.wspd, gst: m.wgst || 0, label: `VRB ${m.wspd} kt`};
  return {dir: +m.wdir, spd: m.wspd, gst: m.wgst || 0, label: `${String(m.wdir).padStart(3, '0')}° ${m.wspd}${m.wgst ? 'G' + m.wgst : ''} kt`};
}

// ------------------------------------------------------------ CHARTS: category -> runway -> charts
const CB_CATS = [['diagram', 'Airport chart'], ['approach', 'Approach'], ['sid', 'SID'], ['star', 'STAR'], ['other', 'Other']];
S.cb = store.get('cb', {});
const KNOWN = {};   // airports shown on screen, by ICAO (to redraw one chart browser)
function chartBrowser(a) {
  KNOWN[a.icao] = a;
  const ch = a.charts || [];
  if (!ch.length) return `<div class="cb" data-icao="${esc(a.icao)}"><div class="empty">${esc(t('No charts for this airport.'))}</div>${cbJob(a)}</div>`;
  const has = k => ch.some(c => c.kind === k);
  const st = S.cb[a.icao] || {};
  const cat = st.cat && has(st.cat) ? st.cat : null;
  let html = `<div class="cb" data-icao="${esc(a.icao)}"><div class="segw">${CB_CATS.filter(([k]) => k !== 'other' || has(k)).map(([k, txt]) =>
    `<button class="${k === cat ? 'on' : ''}" data-cbcat="${k}" ${has(k) ? '' : 'disabled'}>${esc(t(txt))}${has(k) && k !== 'diagram' ? ` <small>${ch.filter(c => c.kind === k).length}</small>` : ''}</button>`).join('')}</div>`;
  if (!cat) return html + cbJob(a) + '</div>';
  let list = ch.filter(c => c.kind === cat);
  if (['approach', 'sid', 'star'].includes(cat)) {
    const rwys = [...new Set(list.map(c => c.rwy || '—'))].sort();
    const rwy = rwys.includes(st.rwy) ? st.rwy : (rwys.length === 1 ? rwys[0] : null);
    html += `<div class="segw">${rwys.map(r => `<button class="${r === rwy ? 'on' : ''}" data-cbrwy="${esc(r)}">RWY ${esc(r)} <small>${list.filter(c => (c.rwy || '—') === r).length}</small></button>`).join('')}</div>`;
    if (!rwy) return html + '</div>';
    list = list.filter(c => (c.rwy || '—') === rwy);
  }
  return html + '<div class="tiles">' + list.map(c => chartTile(c)).join('') + '</div>' + cbJob(a) + '</div>';
}
// P5: charts made by amdbgen on the sim PC (or downloaded): state of the job and the "Generate charts" button
const CJ_TXT = {queued: 'Waiting for the simulator PC…', running: 'Making the charts…', error: 'Could not make the charts', nodata: 'The simulator does not have this airport', done: 'Charts made'};
function cbJob(a) {
  if (!mod('charts')) return '';
  const j = ((S.data && S.data.chartjobs) || {})[a.icao], busy = j && ['queued', 'running'].includes(j.state);
  const none = !(a.charts || []).length;
  const info = j ? `<span class="chip ${{queued: '', running: 'acc', error: 'bad', nodata: 'warn', done: 'ok'}[j.state] || ''}">${busy ? '⏳ ' : ''}${esc(t(CJ_TXT[j.state] || j.state))}</span>
      ${j.message ? `<span class="mut" style="font-size:12px">${esc(j.message)}</span>` : ''}` : '';
  const btn = busy ? '' : `<button class="btn small ${none ? 'pri' : ''}" data-cfetch="${esc(a.icao)}">${esc(t(none ? 'Generate charts' : 'Generate missing charts'))}</button>`;
  return info || none ? `<div class="cbjob">${info}<span class="grow"></span>${btn}</div>`
    : `<div class="cbjob"><span class="grow"></span>${btn}</div>`;
}
async function chartFetch(icaos, onlyMissing) {   // returns {ICAO: state}
  const r = await postJSON('/api/chartjobs', {icaos, only_missing: !!onlyMissing}).catch(e => { toast(e.message, true); return null; });
  if (!r) return null;
  if (S.data) S.data.chartjobs = Object.assign({}, S.data.chartjobs, Object.fromEntries(Object.entries(r).filter(([, s]) => s).map(([k, s]) => [k, {state: s, message: ''}])));
  return r;
}
function cbUpdate(el, patch) {   // redraw only this browser (no page jump)
  const icao = el.dataset.icao;
  S.cb[icao] = Object.assign({}, S.cb[icao], patch); store.set('cb', S.cb);
  if (KNOWN[icao]) el.outerHTML = chartBrowser(KNOWN[icao]);
}
function chartTile(c, prefix) {
  const kind = {diagram: t('Airport'), approach: t('Approach'), sid: 'SID', star: 'STAR'}[c.kind] || t('Chart');
  return `<button class="tile ${c.kind}" data-pdf="${esc(c.url)}" data-label="${esc(c.label)}">
     <span class="k">${prefix ? esc(prefix) + ' · ' : ''}${esc(kind)}</span>
     <span class="l">${esc(c.kind === 'diagram' ? t(c.label) : c.label.replace('Approach ', ''))}</span></button>`;
}
function openPdf(url, label) {
  toast(t('Opening {x}…', {x: label || 'PDF'}));
  if (APP && APP.openPdf) {   // inside the app: native PDF viewer with our pinch zoom
    try { APP.openPdf(location.origin + url); } catch (e) { toast(t('Cannot open the PDF: {e}', {e: e.message}), true); }
    return;
  }
  window.open(url, '_blank');
}

// ------------------------------------------------------------ small domain helpers
function freqOf(a, types) {
  if (!a || a.missing) return '';
  for (const ty of types) {
    const c = (a.coms || []).find(x => x.type === ty);
    if (c) return c.list[0].f;
  }
  return '';
}
const fq = (f, unit) => `<span class="freq">${esc(f)}</span>${unit ? ` <small class="mut">${unit}</small>` : ''}`;
