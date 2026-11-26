/* FLIGHTS view: three tabs on the same flights seen at three moments.
     #/flights/planning[/<plan id>]          next flight and the plans (flown or not)
     #/flights/tour[/<tour id>[/<leg n>]]    the tour (tour.js)
     #/flights/logbook[/<flight id>]         every flight of every logbook source
   Links: a flight shows its plan and its tour leg; a leg its flights and plan; a plan its flights and leg. */
'use strict';

const FL_TABS = [['planning', 'Planning'], ['tour', 'Tour', 'tour'], ['logbook', 'Logbook']];
S.flTab = null;

async function viewFlights(tab, a, b) {
  const tabs = FL_TABS.filter(x => !x[2] || mod(x[2]));
  if (!tabs.find(x => x[0] === tab)) tab = 'planning';
  const fresh = S.flTab !== tab;
  S.flTab = tab;
  const head = `<div class="tabs fltabs">${tabs.map(([k, l]) => `<a class="tab ${k === tab ? 'on' : ''}" href="#/flights/${k}">${esc(t(l))}</a>`).join('')}</div>`;
  let body;
  if (tab === 'tour') {
    if (fresh) { S.tourFilter = 'all'; S.tourJump = true; }          // every visit: the whole tour, at the next leg
    if (a) { S.tourView = a; S.tourJump = b || true; }
    body = await viewTour();
  } else if (tab === 'logbook') body = await viewLog(a);
  else body = await viewPlanning(a ? decodeURIComponent(a) : null);
  return head + body;
}
// after the page is drawn: bring the wanted row into view
function flightsAfter() {
  const el = $('#view');
  const leg = typeof S.tourJump === 'string' && $$('.planrow[data-legn]').find(r => r.dataset.legn === S.tourJump);
  if (leg) leg.classList.add('flfocus');
  const target = $('.flfocus') || (S.tourJump && $('.planrow.cur'));
  if (target) {
    el.scrollTop += target.getBoundingClientRect().top - el.getBoundingClientRect().top - 120;
    S.tourJump = false;
  }
}

const fmtDay = iso => iso ? new Date(iso).toLocaleDateString(CFG.general.language || [], {day: '2-digit', month: '2-digit', year: '2-digit'}) : '';
const legChip = (l, extra) => l ? `<a class="chip acc" href="#/flights/tour/${encodeURIComponent(l.tour)}/${encodeURIComponent(l.n)}" title="${esc(t('Open the leg in the tour'))}">⚑ ${esc(l.tour_name)} · ${esc(t('leg {n}', {n: l.n}))}${extra || ''}</a>` : '';
const planHref = id => '#/flights/planning/' + encodeURIComponent(id);

// ---------------------------------------------------------------------------------------- Planning
async function viewPlanning(focus) {
  const P = await api('/api/flights/plans').catch(() => ({plans: [], next_leg: null, mode: 'auto'}));
  const hide = store.get('pl.hideFlown', false), auto = P.mode === 'auto', p = plan();
  const nl = P.next_leg;
  let html = `<div class="grid g2">
    <div class="card"><h3>${esc(t('Next flight'))}</h3>
      ${p ? `<div class="big" style="font-size:22px">${esc(p.dep)} → ${esc(p.arr)}</div>
        <div class="mut" style="font-size:13px">${esc(auto ? t('Automatic: the newest plan saved') : t('Plan chosen by hand'))}</div>
        <div style="margin-top:10px"><a class="btn small pri" href="#/flight">✈ ${esc(t('Flight page'))}</a>
        ${auto ? '' : `<button class="btn small" data-plan="">${esc(t('Back to automatic'))}</button>`}</div>`
        : `<div class="mut">${esc(t('No active plan.'))}</div>`}</div>
    ${nl ? `<div class="card"><h3>${esc(t('Next tour leg'))}</h3>
      <div class="big" style="font-size:22px">${esc(nl.n)}. ${esc(nl.dep)} → ${esc(nl.arr)}</div>
      <div class="mut" style="font-size:13px">${esc(nl.tour_name)}${nl.alts.length ? ' · ALT ' + esc(nl.alts.join(' / ')) : ''}</div>
      <div style="margin-top:10px"><button class="btn small pri" data-tfly="${esc(nl.n)}">${esc(t('Fly this leg'))}</button>
        <a class="btn small" href="#/flights/tour/${encodeURIComponent(nl.tour)}/${encodeURIComponent(nl.n)}">⚑ ${esc(t('Open in the tour'))}</a></div></div>` : ''}
  </div>
  <div class="card"><div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
    <h3 style="margin:0;flex:1">${esc(t('Plans'))} · ${P.plans.length}</h3>
    <label class="chk"><input type="checkbox" id="pl-hide"${hide ? ' checked' : ''}> ${esc(t('Hide plans already flown'))}</label>
    <button class="btn small pri" data-plnew="1">+ ${esc(t('New plan'))}</button></div>
    <div id="pl-new" style="display:${S.plNew ? '' : 'none'};margin-top:12px">${planForms()}</div>
  </div>`;
  const rows = P.plans.filter(x => !hide || !x.flown || x.id === focus);
  html += '<div class="leglist">' + rows.map(x => {
    const cur = x.id === P.active;
    return `<div class="planrow ${cur ? 'cur' : ''} ${x.id === focus ? 'flfocus' : ''}" style="${x.flown && !cur ? 'opacity:.75' : ''}">
      <span class="route"><b>${esc(x.dep)}</b><span class="arrow">→</span><b>${esc(x.arr)}</b></span>
      <span class="desc"><span class="nm">${esc(x.file)}</span><span class="mut">${esc([x.type, x.cruise ? U.alt(x.cruise) : '',
        t(x.source === 'local' ? 'uploaded / manual' : 'folder'), fmtDay(x.mtime * 1000)].filter(Boolean).join(' · '))}</span>
        <span class="fllinks">${x.flown ? (x.flight_ids.length ? `<a class="chip ok" href="#/flights/logbook/${x.flight_ids[0]}">✓ ${esc(t('flown {d}', {d: x.flown_on ? fmtDay(x.flown_on) : ''}))}</a>` : `<span class="chip ok">✓ ${esc(t('flown'))}</span>`) : ''}
        ${x.mark ? `<span class="chip" title="${esc(t('Set by hand'))}">✎</span>` : ''} ${legChip(x.leg)}</span></span>
      <span class="facts">${mod('map') ? `<button class="btn small" data-show="plan:${esc(x.id)}" title="${esc(t('View on the map'))}">◈</button>` : ''}
        <button class="btn small" data-plmark="${esc(x.id)}" data-state="${x.flown ? 'todo' : 'flown'}" title="${esc(t(x.flown ? 'Not flown yet' : 'Mark as flown'))}">${x.flown ? '↺' : '✓'}</button>
        ${cur && !auto ? `<span class="chip ok">${esc(t('chosen'))}</span>` : `<button class="btn small" data-plan="${esc(x.id)}">${esc(t('Fly this'))}</button>`}
        ${x.source === 'local' ? `<button class="btn small danger" data-pdel="${esc(x.id)}" aria-label="${esc(t('Delete'))}">✕</button>` : ''}</span></div>`;
  }).join('') + (rows.length ? '' : `<div class="empty">${esc(t(P.plans.length ? 'Every plan is already flown.' : 'No plans found. Check the plan folders in the configuration.'))}</div>`) + '</div>';
  return html;
}
function planForms() {
  return `<div class="grid g2">
      <div><h3>${esc(t('Upload a plan'))}</h3>
        <input type="file" id="pfile" accept=".pln,.lnmpln">
        <div class="mut" style="font-size:12px;margin-top:6px">.lnmpln (Little Navmap) · .pln (MSFS)</div></div>
      <div><h3>${esc(t('Write a plan'))}</h3>
        <div class="row c4"><div class="fld"><label>${esc(t('From'))}</label><input id="mp-dep" autocomplete="off" placeholder="LIRA"></div>
          <div class="fld"><label>${esc(t('To'))}</label><input id="mp-arr" autocomplete="off" placeholder="LIRF"></div>
          <div class="fld"><label>${esc(t('Cruise ft'))}</label><input id="mp-alt" inputmode="numeric" placeholder="4500"></div>
          <div class="fld"><label>${esc(t('Alternate'))}</label><input id="mp-altn" autocomplete="off"></div></div>
        <div class="row"><div class="fld"><label>${esc(t('Route (waypoints, VOR, NDB, separated by spaces)'))}</label><input id="mp-route" autocomplete="off" placeholder="OST TAQ"></div></div>
        <div class="toggles"><button class="tg on" data-mptype="VFR">VFR</button><button class="tg" data-mptype="IFR">IFR</button>
          <span class="grow"></span><button class="btn pri" id="mp-go">${esc(t('Create and fly'))}</button></div></div></div>`;
}

// ----------------------------------------------------------------------------------------- Logbook
const LB_SRC = {lnm: 'Little Navmap', kd: 'Kneedeck'};
async function viewLog(focus) {
  const o = store.get('lb.opts', {lnm: true, kd: true, merged: true});
  const L = await api(`/api/flights/logbook?lnm=${o.lnm}&kd=${o.kd}&merged=${o.merged}`);
  const f = S.lbFilter || (S.lbFilter = {month: '', tour: '', aircraft: ''});
  const rows = L.flights.filter(x => (!f.month || (x.off || '').slice(0, 7) === f.month) && (!f.tour || (x.leg ? x.leg.tour : '-') === f.tour)
    && (!f.aircraft || x.aircraft === f.aircraft));
  const uniq = arr => Array.from(new Set(arr.filter(Boolean)));
  const months = uniq(L.flights.map(x => (x.off || '').slice(0, 7))), tours = uniq(L.flights.map(x => x.leg && x.leg.tour)),
    tname = id => (L.flights.find(x => x.leg && x.leg.tour === id) || {}).leg.tour_name, acs = uniq(L.flights.map(x => x.aircraft));
  const sel = (k, opts, all) => `<select class="acpick" data-lbf="${k}"><option value="">${esc(all)}</option>${opts.map(([v, l]) =>
    `<option value="${esc(v)}"${f[k] === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  const hours = rows.reduce((s, x) => s + flMin(x) / 60, 0), nm = rows.reduce((s, x) => s + (x.nm || 0), 0);
  const r = L.recording;
  let html = '';
  if (r && r.phase !== 'parked') {
    html += `<div class="card"><h3>${esc(t('Recording'))}</h3><span class="chip acc">● ${esc(t(LB_PHASE[r.phase]))}</span> ${esc(t('from {dep}', {dep: r.dep || '?'}))}` +
      (r.takeoff ? ` · ${esc(t('takeoff'))} ${esc(lbTime(r.takeoff))}` : '') + ` · <span class="mut">${r.points} ${esc(t('points'))}</span></div>`;
  }
  html += `<div class="card lbbar">
    <div class="segw" style="margin:0">${['lnm', 'kd'].map(k => `<button class="${o[k] ? 'on' : ''}" data-lbsrc="${k}"${L.sources[k] ? '' : ' disabled title="' + esc(t('No flights from this source')) + '"'}>${esc(LB_SRC[k])}</button>`).join('')}
      <button class="${o.merged ? 'on' : ''}" data-lbsrc="merged" title="${esc(t('A flight recorded by both sources as one row'))}">${esc(t('Merge the same flight'))}</button></div>
    ${sel('month', months.map(m => [m, m]), t('Every month'))}
    ${tours.length ? sel('tour', [...tours.map(id => [id, tname(id)]), ['-', t('No tour')]], t('Every tour')) : ''}
    ${acs.length > 1 ? sel('aircraft', acs.map(a => [a, a]), t('Every aircraft')) : ''}
    <span class="grow"></span>
    <span class="mut">${esc(t('{n} flights · {h} h · {nm}', {n: rows.length, h: hours.toFixed(1), nm: U.dist(nm)}))}</span></div>`;
  if (!rows.length) return html + `<div class="empty">${esc(t(L.flights.length ? 'No flights with these filters.' : 'No flights yet: they come from the Little Navmap logbook and from Kneedeck\'s own recordings (Live module).'))}</div>`;
  html += '<div class="leglist">' + rows.map(x => {
    const kd = x.src.includes('kd'), del = kd && x.src.length === 1;
    const on = focus && x.ids.includes(+focus);
    const showKey = x.track ? `<button class="btn small" data-show="fl:${esc(x.key)}" title="${esc(t('View on the map'))}">◈</button>` : '';
    return `<div class="planrow ${on ? 'flfocus cur' : ''}">
      <span class="route"><span class="mut" style="font-size:14px;margin-right:8px">${esc(fmtDay(x.off))}</span><b>${esc(x.dep || '?')}</b><span class="arrow">→</span><b>${esc(x.arr || '?')}</b></span>
      <span class="desc"><span class="nm">${esc(x.arr_name || x.aircraft || '')}</span><span class="mut">${esc([x.aircraft, x.reg,
          t('off {a} · on {b}', {a: lbTime(x.off), b: lbTime(x.on)}), flMin(x) ? t('air {d}', {d: flDur(flMin(x))}) : '', U.dist(x.nm),
          x.landings > 1 ? t('{n} landings', {n: x.landings}) : ''].filter(Boolean).join(' · '))}</span>
        <span class="fllinks">${x.src.map(s => `<span class="chip">${esc(LB_SRC[s])}</span>`).join(' ')} ${legChip(x.leg, x.leg && x.leg.elsewhere ? ' · ' + t('landed elsewhere') : '')}
          ${x.plan ? `<a class="chip" href="${planHref(x.plan)}" title="${esc(t(PLAN_HOW[x.plan_how] || ''))}">☰ ${esc(x.plan_title || t('plan'))}</a>` : ''}
          <button class="chip linkbtn" data-lblink="${esc(x.key)}" data-cur="${esc(x.plan || '')}" data-how="${esc(x.plan_how || '')}">${esc(t(x.plan ? 'Change plan' : 'Link a plan'))}</button></span></span>
      <span class="facts">${x.incomplete ? `<span class="chip warn">${esc(t('incomplete'))}</span>` : ''}${mod('map') ? showKey : ''}
        ${del ? `<button class="btn small" data-lbdel="${x.kd_id}">✕</button>` : ''}</span></div>`;
  }).join('') + '</div>';
  return html;
}
const PLAN_HOW = {hand: 'Plan set by hand', recorded: 'Plan active in Kneedeck at block off', source: 'Plan recorded by the logbook source',
  route: 'Same departure and arrival, newest plan saved before the take-off'};
function flMin(x) { if (!x.off || !x.on) return 0; const m = (Date.parse(x.on) - Date.parse(x.off)) / 60000; return m > 0 && m < 2880 ? m : 0; }
function flDur(m) { m = Math.round(m); return Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0'); }

// "Plan used" of a flight: automatic, none, or a plan of the list
async function lbLinkDlg(key, cur, how) {
  const P = await api('/api/flights/plans');
  const d = document.createElement('div');
  d.className = 'dlg';
  d.innerHTML = `<div class="dlg-box" style="max-width:520px;width:92%"><div class="dlg-msg">${esc(t('Plan used'))}</div>
    <select id="lk-sel" style="width:100%">
      <option value="__auto"${how !== 'hand' ? ' selected' : ''}>${esc(t('Automatic'))}${how && how !== 'hand' && cur ? ' (' + esc(cur) + ')' : ''}</option>
      <option value=""${how === 'hand' && !cur ? ' selected' : ''}>${esc(t('No plan'))}</option>
      ${P.plans.map(p => `<option value="${esc(p.id)}"${how === 'hand' && cur === p.id ? ' selected' : ''}>${esc(p.dep + ' → ' + p.arr + ' · ' + p.file)}</option>`).join('')}</select>
    <div class="dlg-act" style="margin-top:14px"><button class="btn" data-lk="0">${esc(t('Cancel'))}</button><button class="btn pri" data-lk="1">OK</button></div></div>`;
  d.addEventListener('click', async e => {
    const b = e.target.closest('[data-lk]');
    if (!b && e.target !== d) return;
    if (b && b.dataset.lk === '1') {
      const v = $('#lk-sel', d).value;
      try { await putJSON('/api/flights/link', {flight: key, plan: v === '__auto' ? null : v}); } catch (err) { toast(err.message, true); return; }
      render();
    }
    d.remove();
  });
  document.body.appendChild(d);
}

async function flightsClick(x) {
  if (x.dataset.plnew) { S.plNew = !S.plNew; $('#pl-new').style.display = S.plNew ? '' : 'none'; return true; }
  if (x.dataset.plmark) {
    await putJSON('/api/flights/mark', {plan: x.dataset.plmark, state: x.dataset.state}).catch(e => toast(e.message, true));
    render();
    return true;
  }
  if (x.dataset.lbsrc) {
    const o = store.get('lb.opts', {lnm: true, kd: true, merged: true});
    o[x.dataset.lbsrc] = !o[x.dataset.lbsrc];
    store.set('lb.opts', o);
    render();
    return true;
  }
  if (x.dataset.lblink) { lbLinkDlg(x.dataset.lblink, x.dataset.cur, x.dataset.how); return true; }
  return false;
}
document.addEventListener('change', e => {
  if (e.target.id === 'pl-hide') { store.set('pl.hideFlown', e.target.checked); render(); }
  if (e.target.dataset && e.target.dataset.lbf) { S.lbFilter[e.target.dataset.lbf] = e.target.value; render(); }
});
