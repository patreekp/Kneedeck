/* KNEEBOARD view (ATC log), one sheet per flight, saved on the server. */
'use strict';

let KB = null, kbTimer = null, kbPending = null, kbKey = null;

function kbDefaults() {
  const p = plan(), A = (S.data && S.data.apts) || {}, ac = (S.cls || []).find(c => c.id === S.aircraft);
  const prof = store.get('profile.' + (S.aircraft || ''), {}), acp = profile() || {};   // aircraft profile (P7c) first
  const now = new Date(), pad = x => String(x).padStart(2, '0');
  const ifr = !!(p && p.type === 'IFR');
  return {
    vfr: !ifr, ifr,
    date: `${pad(now.getDate())}/${pad(now.getMonth() + 1)}/${now.getFullYear()}`,
    aircraft: (p && p.aircraft) || acp.name || (ac ? ac.aircraft : ''), reg: acp.reg || prof.reg || '', callsign: acp.callsign || prof.callsign || '',
    from: p ? p.dep : '', to: p ? p.arr : '', altn: p ? (p.alternates || []).join(' / ') : '',
    cruise: p && p.cruise ? U.alt(p.cruise) : '', squawk: '',
    route: p ? p.wpts.slice(1, -1).map(w => w.id + (w.comment ? ' (' + w.comment.split(' - ')[0] + ')' : '')).join(' – ') : '',
    f: {
      dep_atis: freqOf(A.dep, ['ATIS', 'AWOS', 'ASOS']), dep_del: freqOf(A.dep, ['CLR']),
      dep_gnd: freqOf(A.dep, ['GND']), dep_twr: freqOf(A.dep, ['TWR', 'AFIS', 'CTAF', 'UNICOM', 'MULTICOM']),
      enr_dep: freqOf(A.dep, ['DEP', 'APP']), enr_ctr: freqOf(A.arr, ['CTR']), enr_app: freqOf(A.arr, ['APP']),
      enr_ctaf: freqOf(A.arr, ['CTAF', 'UNICOM', 'MULTICOM']),
      arr_atis: freqOf(A.arr, ['ATIS', 'AWOS', 'ASOS']), arr_twr: freqOf(A.arr, ['TWR', 'AFIS', 'CTAF', 'UNICOM', 'MULTICOM']),
      arr_gnd: freqOf(A.arr, ['GND']),
      arr_altn: A.alt1 ? (A.alt1.icao + ' ' + freqOf(A.alt1, ['TWR', 'CTAF', 'UNICOM', 'ATIS', 'APP'])).trim() : '',
    },
    dw: {}, clr: {}, taxi: {cleared: false}, enr: [{}, {}, {}, {}, {}], aw: {},
    arr: {pattern: []},
  };
}
const getP = (o, p) => p.split('.').reduce((x, k) => (x == null ? undefined : x[k]), o);
function setP(o, p, v) { const ks = p.split('.'); const last = ks.pop(); ks.reduce((x, k) => (x[k] = x[k] || {}), o)[last] = v; }
function fld(label, key, opt) {
  opt = opt || {};
  const v = getP(KB, key) || '';
  const tag = opt.area ? `<textarea data-k="${key}" rows="${opt.area}">${esc(v)}</textarea>`
    : `<input data-k="${key}" value="${esc(v)}" class="${opt.freq ? 'f' : ''}" ${opt.num ? 'inputmode="decimal"' : ''} autocomplete="off">`;
  return `<div class="fld"><label>${esc(t(label))}</label>${tag}</div>`;
}
function kbWx(prefix) {
  return `<div class="row c7">${fld('ATIS', prefix + '.atis')}${fld('Wind', prefix + '.wind')}${fld('Vis', prefix + '.vis')}
    ${fld('Clouds', prefix + '.clouds')}${fld('T / Td', prefix + '.ttd')}${fld('QNH', prefix + '.qnh', {num: 1})}${fld('RWY', prefix + '.rwy')}</div>`;
}
function tg(label, key, on) { return `<button class="tg ${on ? 'on' : ''}" data-tg="${key}">${esc(t(label))}</button>`; }
function enrRows() {
  return KB.enr.map((r, i) => `<tr>
    <td style="width:16%"><input data-k="enr.${i}.e" value="${esc(r.e)}" placeholder="${esc(t('Station / time'))}"></td>
    <td style="width:16%"><input data-k="enr.${i}.f" value="${esc(r.f)}" class="f" inputmode="decimal"></td>
    <td style="width:24%"><input data-k="enr.${i}.a" value="${esc(r.a)}"></td>
    <td><input data-k="enr.${i}.i" value="${esc(r.i)}"></td>
    <td style="width:46px"><button class="del" data-del="${i}" aria-label="${esc(t('Delete row'))}">✕</button></td></tr>`).join('');
}
async function viewKneeboard() {
  if (!S.cls && mod('checklists')) S.cls = await api('/api/checklists').catch(() => []);
  kbKey = flightKey();
  const saved = await api('/api/kneeboard/' + kbKey).catch(() => null);
  KB = saved || kbDefaults();
  KB.enr = KB.enr || []; KB.arr = KB.arr || {}; KB.arr.pattern = KB.arr.pattern || []; KB.taxi = KB.taxi || {};
  const P = KB.arr.pattern, ifr = !!KB.ifr;
  const clearance = ifr
    ? `<div class="kb-sec"><div class="h">${esc(t('Clearance'))} <span class="hint">C-R-A-F-T</span></div><div class="kb-body">
    <div class="row">${fld('Cleared to', 'clr.to')}</div>
    <div class="row">${fld('Route / SID', 'clr.route')}</div>
    <div class="row c3">${fld('Climb', 'clr.climb')}${fld('Expect', 'clr.expect')}${fld('Dep freq', 'clr.depfreq', {freq: 1})}</div>
    <div class="row c2">${fld('Squawk', 'clr.squawk', {num: 1})}${fld('Notes', 'clr.notes')}</div>
  </div></div>`
    : `<div class="kb-sec"><div class="h">${esc(t('VFR departure'))}</div><div class="kb-body">
    <div class="row c3">${fld('Exit point / route', 'clr.route')}${fld('Altitude', 'clr.climb')}${fld('Squawk', 'clr.squawk', {num: 1})}</div>
    <div class="row">${fld('Notes', 'clr.notes')}</div>
  </div></div>`;
  const arrival = ifr
    ? `<div class="row c3">${fld('STAR', 'arr.star')}${fld('Transition', 'arr.trans')}${fld('Approach', 'arr.entry')}</div>`
    : `<div class="row">${fld('VFR entry / reporting point', 'arr.entry')}</div>
    <div class="row"><div class="fld"><label>${esc(t('Pattern'))}</label><div class="toggles">
      ${['LEFT', 'RIGHT', 'DOWNWIND', 'BASE', 'STRAIGHT-IN', 'REPORT'].map(x => `<button class="tg ${P.includes(x) ? 'on' : ''}" data-pat="${x}">${esc(t(x))}</button>`).join('')}
      <input data-k="arr.report" value="${esc(KB.arr.report)}" placeholder="${esc(t('report point'))}" style="max-width:220px;background:var(--bg);border:1px solid var(--line2);border-radius:6px;padding:8px">
    </div></div></div>`;
  return `<div class="kb">
  <div class="kb-tools">
    <div class="toggles">${tg('VFR', 'vfr', KB.vfr)}${tg('IFR', 'ifr', KB.ifr)}</div>
    <div class="grow"></div>
    <span class="mut" style="font-size:13px">${esc(saved ? t('Saved') : t('Prefilled from the flight plan (not saved yet)'))}</span>
    <button class="btn small" id="kbreset">↺ ${esc(t('Start over'))}</button>
  </div>
  <div class="kb-sec"><div class="h">${esc(t('Flight'))}</div><div class="kb-body">
    <div class="row c4">${fld('Date', 'date')}${fld('Aircraft', 'aircraft')}${fld('Reg', 'reg')}${fld('Callsign', 'callsign')}</div>
    <div class="row c5">${fld('From (ICAO)', 'from')}${fld('To (ICAO)', 'to')}${fld('Altn', 'altn')}${fld('Cruise alt', 'cruise')}${fld('Squawk', 'squawk', {num: 1})}</div>
    <div class="row">${fld('Route', 'route', {area: 2})}</div>
  </div></div>
  <div class="kb-sec"><div class="h">${esc(t('Frequencies'))} <span class="hint">${esc(t('from the data sources, editable'))}</span></div><div class="kb-body">
    <div class="row c3">
      <div class="freqcol"><h5>${esc(t('Departure'))}</h5>${fld('ATIS', 'f.dep_atis', {freq: 1})}${ifr ? fld('Delivery', 'f.dep_del', {freq: 1}) : ''}${fld('Ground', 'f.dep_gnd', {freq: 1})}${fld('Tower', 'f.dep_twr', {freq: 1})}</div>
      <div class="freqcol"><h5>${esc(t('En route'))}</h5>${fld('Departure', 'f.enr_dep', {freq: 1})}${fld('Center', 'f.enr_ctr', {freq: 1})}${fld('Approach', 'f.enr_app', {freq: 1})}${fld('CTAF / Info', 'f.enr_ctaf', {freq: 1})}</div>
      <div class="freqcol"><h5>${esc(t('Arrival'))}</h5>${fld('ATIS', 'f.arr_atis', {freq: 1})}${fld('Tower', 'f.arr_twr', {freq: 1})}${fld('Ground', 'f.arr_gnd', {freq: 1})}${fld('Altn', 'f.arr_altn', {freq: 1})}</div>
    </div></div></div>
  <div class="kb-sec"><div class="h">${esc(t('Departure'))}</div><div class="kb-body">${kbWx('dw')}</div></div>
  ${clearance}
  <div class="kb-sec"><div class="h">${esc(t('Taxi'))}</div><div class="kb-body">
    <div class="row c2">${fld('Hold short RWY', 'taxi.hold')}${fld('Intersection / holding point', 'taxi.inter')}</div>
    <div class="row">${fld('Via', 'taxi.via', {area: 2})}</div>
    <div class="row c3">${fld('Contact TWR', 'taxi.twr', {freq: 1})}${fld('Then DEP', 'taxi.dep', {freq: 1})}
      <div class="fld"><label>T/O</label><div class="toggles">${tg('Cleared for takeoff', 'taxi.cleared', KB.taxi.cleared)}</div></div></div>
  </div></div>
  <div class="kb-sec"><div class="h">${esc(t('En route'))} <span class="grow"></span><button class="btn small" id="enradd">＋ ${esc(t('Row'))}</button></div><div class="kb-body">
    <table class="enr"><thead><tr><th>${esc(t('Station / time'))}</th><th>Freq</th><th>${esc(t('Alt / Hdg / QNH'))}</th><th>${esc(t('Instructions'))}</th><th></th></tr></thead>
    <tbody id="enrbody">${enrRows()}</tbody></table>
  </div></div>
  <div class="kb-sec"><div class="h">${esc(t('Arrival'))}</div><div class="kb-body">
    ${kbWx('aw')}
    ${arrival}
    <div class="row c3">${fld('Land RWY', 'arr.land')}${fld('Contact GND', 'arr.gnd', {freq: 1})}${fld('Parking', 'arr.parking')}</div>
    <div class="row">${fld('Taxi via', 'arr.taxi')}</div>
    <div class="row">${fld('Notes', 'arr.notes', {area: 3})}</div>
  </div></div>
  <div class="kb-sec"><div class="h">${esc(t('Notes board'))} <span class="hint">${esc(t('write with a finger · same board as Tools → Whiteboard'))}</span></div><div class="kb-body">${boardHtml(kbKey, 'kb')}</div></div>
  </div>`;
}
function kbSave() {
  clearTimeout(kbTimer);
  status(t('Editing…'));
  const key = kbKey, data = KB;   // this flight's sheet, even if the plan changes meanwhile
  kbPending = () => putJSON('/api/kneeboard/' + key, data);
  kbTimer = setTimeout(async () => {
    const run = kbPending; kbPending = null;
    try { await run(); status(t('Kneeboard saved ✓')); } catch (e) { status(''); toast(t('Save failed: {e}', {e: e.message}), true); }
  }, 700);
}
async function kbFlush() { if (kbPending) { clearTimeout(kbTimer); const run = kbPending; kbPending = null; await run().catch(() => {}); } }
function kbInput(e) {
  const k = e.target.dataset.k; if (!k || !KB) return;
  setP(KB, k, e.target.value);
  if (k === 'reg' || k === 'callsign') {   // remember for the next flights with the same aircraft
    const pk = 'profile.' + (S.aircraft || ''), p = store.get(pk, {}); p[k] = e.target.value; store.set(pk, p);
  }
  kbSave();
}
function kbClick(tgt) {
  if (!KB) return false;
  if (tgt.dataset.tg === 'vfr' || tgt.dataset.tg === 'ifr') {   // the sheet changes with the flight rules: save, then redraw
    if (KB[tgt.dataset.tg]) return true;
    KB.vfr = tgt.dataset.tg === 'vfr'; KB.ifr = !KB.vfr;
    clearTimeout(kbTimer); kbPending = null;
    putJSON('/api/kneeboard/' + kbKey, KB).then(render).catch(err => toast(t('Save failed: {e}', {e: err.message}), true));
    return true;
  }
  if (tgt.dataset.tg) {
    const k = tgt.dataset.tg, v = !getP(KB, k);
    setP(KB, k, v); tgt.classList.toggle('on', v);
    kbSave(); return true;
  }
  if (tgt.dataset.pat) {
    const p = tgt.dataset.pat, P = KB.arr.pattern, i = P.indexOf(p);
    if (i >= 0) P.splice(i, 1); else {
      P.push(p);
      const ex = {LEFT: 'RIGHT', RIGHT: 'LEFT'}[p];   // left and right exclude each other
      if (ex && P.includes(ex)) { P.splice(P.indexOf(ex), 1); $(`[data-pat="${ex}"]`).classList.remove('on'); }
    }
    tgt.classList.toggle('on', i < 0);
    kbSave(); return true;
  }
  if (tgt.id === 'enradd') { KB.enr.push({}); $('#enrbody').innerHTML = enrRows(); const ins = $$('#enrbody tr:last-child input'); if (ins[0]) ins[0].focus(); kbSave(); return true; }
  if (tgt.dataset.del != null) { KB.enr.splice(+tgt.dataset.del, 1); $('#enrbody').innerHTML = enrRows(); kbSave(); return true; }
  if (tgt.id === 'kbreset') {
    ask(t('Start this flight\'s sheet over? Everything written will be lost.'), t('Start over'), true)
      .then(ok => { if (ok) { KB = kbDefaults(); kbSave(); render(); } });
    return true;
  }
  return false;
}
