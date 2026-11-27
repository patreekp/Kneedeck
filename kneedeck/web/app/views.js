/* Flight, airports, search, charts and plans views. */
'use strict';

// ------------------------------------------------------------ FLIGHT view
// controlled (a tower frequency) or not: blue / magenta, as on ICAO and FAA charts and in Little Navmap
const APT_CTL = '#3d8bff', APT_UNCTL = '#c0457f';
function aptCtl(a) { return (a.coms || []).some(c => c.type === 'TWR'); }
function ctlChip(a) {
  return aptCtl(a) ? `<span class="chip ctl" title="${esc(t('Controlled airport: it has a tower'))}">TWR</span>`
    : `<span class="chip unctl" title="${esc(t('Uncontrolled airport: no tower'))}">${esc(t('uncontrolled'))}</span>`;
}
function aptMini(role, a) {
  if (a.missing) return `<div class="card aptcard" data-go="#/airports/${role}"><div class="head"><span class="role ${role}">${ROLE_SHORT[role]}</span><span class="icao">${esc(a.icao)}</span></div>
    <div class="warnbox">${esc(t('Not in the data sources'))}</div></div>`;
  const keys = ['ATIS', 'AWOS', 'CLR', 'GND', 'TWR', 'AFIS', 'CTAF', 'UNICOM', 'APP'];
  const fr = (a.coms || []).filter(c => keys.includes(c.type)).slice(0, 5);
  return `<div class="card aptcard" data-go="#/airports/${role}">
    <div class="head"><span class="role ${role}">${ROLE_SHORT[role]}</span><span class="icao">${esc(a.icao)}</span>
      <span class="mut" style="flex:1;font-size:14px">${esc(a.name)}</span>${ctlChip(a)}</div>
    ${fr.length ? fr.map(c => `<div class="kv"><span class="k">${c.type}</span><span class="freq">${c.list[0].f}</span></div>`).join('')
      : `<div class="warnbox">${esc(t('No frequencies: uncontrolled field'))}</div>`}
    <div class="kv"><span class="k">RWY</span><span>${(a.rwys || []).map(x => `<b>${esc(x.ends.join('/'))}</b> ${U.alt(x.len)}${x.hard ? '' : ' <span class="chip warn">' + esc(t(x.surf)) + '</span>'}${acShort(x.len) ? ' <span class="chip bad">' + esc(t('short')) + '</span>' : ''}`).join('<br>') || '—'}</span></div>
    <div class="kv"><span class="k">${esc(t('Elev'))}</span><span>${U.alt(a.elev)}${a.ta ? ' · TA ' + U.alt(a.ta) : ''}</span></div>
  </div>`;
}
function atcCard(list) {
  return `<div class="card"><h3>${esc(t('ATC along the route'))}</h3>
    ${list.length ? `<table class="ftable plan">${list.map(x => `<tr>
        <td class="mono mut" style="width:80px">${x.nm ? U.dist(x.nm) : 'DEP'}</td>
        <td>${esc(x.name)}<div class="n">${esc([x.fir, x.country].filter(Boolean).join(' · '))}</div></td>
        <td class="mono" style="text-align:right"><span class="freq">${esc(x.freq)}</span></td></tr>`).join('')}</table>`
      : `<div class="empty">${esc(t('No ATC sector with a frequency on this route (needs a data source with airspaces, e.g. Little Navmap).'))}</div>`}</div>`;
}
function planCard(p) {
  const rows = p.wpts.map((w, i) => `<tr>
      <td class="mono" style="color:var(--acc);font-weight:600">${esc(w.id)}</td>
      <td>${esc(w.comment || w.name)}<div class="n">${esc((w.type || '').toLowerCase())}</div></td>
      <td class="mono" style="text-align:right">${w.crs ? w.crs + '°' : ''}</td>
      <td class="mono" style="text-align:right">${w.dist ? U.dist(w.dist) : ''}</td>
      <td class="mono" style="text-align:right">${w.total ? U.dist(w.total) : ''}</td>
      <td class="mono" style="text-align:right">${w.alt ? U.alt(w.alt) : ''}</td>
      <td class="mono safe" style="text-align:right" data-safe="${i}"></td></tr>`).join('');
  return `<div class="card"><h3>${esc(t('Flight plan'))} · ${esc(p.type || '—')} · ${U.dist(p.nm)}</h3>
    <table class="ftable plan"><tr class="n"><td>WPT</td><td></td><td style="text-align:right">MC</td><td style="text-align:right">${esc(t('Leg'))}</td><td style="text-align:right">${esc(t('Total'))}</td><td style="text-align:right">${esc(t('Alt'))}</td><td style="text-align:right" title="${esc(t('Safe level: highest terrain within the corridor of the leg plus the terrain margin'))}">${esc(t('Safe'))}</td></tr>${rows}</table>
    ${p.aircraft ? `<div class="mut" style="font-size:13px;margin-top:8px">${esc(t('Aircraft'))}: ${esc(p.aircraft)}</div>` : ''}</div>`;
}
function noPlan() {
  return `<div class="card"><h3>${esc(t('No flight plan'))}</h3>
    <p>${esc(t('Save a plan in Little Navmap or MSFS (in a folder set in the configuration), upload a .pln / .lnmpln, or write one here.'))}</p>
    <a class="btn pri" href="#/flights/planning">${esc(t('Plans'))} →</a></div>`;
}
function viewFlight() {
  const p = plan();
  if (!p) return noPlan();
  const A = S.data.apts, alts = ['alt1', 'alt2'].filter(r => A[r]);
  const quick = [];   // only the airport charts here; everything else is in the Charts tab
  ['dep', 'arr'].forEach(r => (A[r].charts || []).filter(c => c.kind === 'diagram').forEach(c => quick.push(chartTile(c, A[r].icao))));
  return `
  <div class="card">
    <div class="hero">
      <div><div class="icao">${esc(p.dep)}</div><div class="name">${esc(A.dep.name || '')}</div></div>
      <div class="path"><div>${U.dist(p.nm)}</div><div class="line"></div><div>${p.wpts.length - 2} ${esc(t('waypoints'))}</div></div>
      <div style="text-align:right"><div class="icao">${esc(p.arr)}</div><div class="name">${esc(A.arr.name || '')}</div></div>
    </div>
    <div class="stats">
      <div class="stat"><span>${esc(t('Distance'))}</span><b>${U.dist(p.nm)}</b></div>
      <div class="stat"><span>${esc(t('Cruise'))}</span><b>${p.cruise ? U.alt(p.cruise) : '—'}</b></div>
      <div class="stat"><span>${esc(t('Rules'))}</span><b>${esc(p.type || '—')}</b></div>
      <div class="stat"><span>${esc(t('Alternates'))}</span><b>${alts.map(r => esc(A[r].icao)).join(' · ') || '—'}</b></div>
      <div class="stat"><span>${esc(t('Aircraft profile'))}</span>${acPicker()}</div>
      <div class="grow"></div>
      <a class="chip ${S.data.mode === 'auto' ? 'acc' : ''}" href="#/flights/planning" style="font-size:14px;align-self:center">${esc(S.data.mode === 'auto' ? t('Newest plan (auto)') : t('Chosen plan'))}</a>
    </div>
  </div>
  ${profCard()}
  <div class="grid g2">${aptMini('dep', A.dep)}${aptMini('arr', A.arr)}${alts.map(r => aptMini(r, A[r])).join('')}</div>
  <div class="grid g2">
    <div>${planCard(p)}${atcCard(S.data.atc || [])}</div>
    <div>${mod('charts') ? `<div class="card"><h3>${esc(t('Airport charts'))}</h3>${quick.length ? '<div class="tiles">' + quick.join('') + '</div>' : `<div class="empty">${esc(t('No airport charts.'))}</div>`}
      <a class="btn small" style="margin-top:10px" href="#/charts/arr">${esc(t('All charts'))} →</a></div>` : ''}
      ${wxCard(legIcaos())}</div>
  </div>`;
}

// ------------------------------------------------------------ AIRPORTS view
function roleTabs(base, role, count) {
  return `<div class="tabs">${rolesOf(S.data).map(r => `<a class="tab ${r === role ? 'on' : ''}" href="#/${base}/${r}">
      <span class="role ${r}">${ROLE_SHORT[r]}</span><b>${esc(S.data.apts[r].icao)}</b>${count ? ` <span class="mut" style="font-size:13px">${(S.data.apts[r].charts || []).length}</span>` : ''}</a>`).join('')}
      <a class="tab" href="#/search">⌕ ${esc(t('Other airport'))}</a></div>`;
}
function viewAirports(role) {
  if (!plan()) return viewSearch();
  if (!rolesOf(S.data).includes(role)) role = 'arr';
  return roleTabs('airports', role) + aptDetail(S.data.apts[role]);
}
function rwyComponents(a, w) {   // every runway end, best (most headwind, then least crosswind) first
  const comp = (rwyTrue, spd) => { const d = (w.dir - rwyTrue) * Math.PI / 180; return {hw: Math.round(spd * Math.cos(d)), xw: Math.round(spd * Math.sin(d))}; };
  const out = [];
  (a.rwys || []).forEach(r => r.ends.forEach((e, i) => {
    if (w.vrb) { out.push({end: e, vrb: true, spd: w.spd, gst: w.gst}); return; }
    if (r.thdg[i] == null) return;
    const c = comp(r.thdg[i], w.spd), g = w.gst ? comp(r.thdg[i], w.gst) : null;
    out.push({end: e, hdg: r.hdg[i], len: r.len, hard: r.hard, hw: c.hw, xw: c.xw, ghw: g && g.hw, gxw: g && g.xw});
  }));
  return out.sort((p, q) => (q.hw || 0) - (p.hw || 0) || Math.abs(p.xw || 0) - Math.abs(q.xw || 0));
}
function windRow(c, best) {
  if (!c) return '';
  if (c.vrb) return `<div class="rw-e"><b class="mono">${esc(c.end)}</b><span>${esc(t('variable {s} kt', {s: c.spd}))}</span></div>`;
  const head = c.hw >= 0 ? `<span class="hw">▲ ${esc(t('{n} kt head', {n: c.hw}))}</span>` : `<span class="tw">▼ ${esc(t('{n} kt tail', {n: -c.hw}))}</span>`;
  const cross = c.xw ? `${c.xw > 0 ? '◀' : '▶'} ${esc(t(c.xw > 0 ? '{n} kt cross from right' : '{n} kt cross from left', {n: Math.abs(c.xw)}))}` : esc(t('no crosswind'));
  const gust = c.gxw != null ? ` <span class="mut">(${esc(t('gust'))} ${Math.abs(c.gxw)})</span>` : '';
  return `<div class="rw-e${best ? ' best' : ''}"><b class="mono">${esc(c.end)}</b>${head}<span>${cross}${gust}</span>${best ? `<span class="bst">${esc(t('BEST'))}</span>` : ''}</div>`;
}
function aptDetail(a) {   // one airport (Airports, Search, map)
  if (a.missing) return `<div class="warnbox">${esc(t('{icao} is not in the data sources.', {icao: a.icao}))}</div>${mod('charts') ? chartBrowser(a) : ''}`;
  const coms = a.coms.length ? `<table class="ftable">${a.coms.map(c => `<tr><td class="t">${c.type}</td><td>${
      c.list.map(f => `<div><span class="freq">${f.f}</span> <span class="n">${esc(f.name)}</span></div>`).join('')}</td></tr>`).join('')}</table>`
    : `<div class="warnbox">${esc(t('No frequencies in the data: uncontrolled field.'))}</div>`;
  const wind = metarWind(a.icao), comps = wind ? rwyComponents(a, wind) : [];
  const best = comps.length ? comps[0].end : null;
  const rwys = a.rwys.map(r => `<div class="rwy">
      <div class="ends">${esc(r.ends.join('/'))}<div class="mut" style="font-size:13px;font-weight:400">${r.hdg.map(h => h ? h + '°' : '—').join(' / ')}</div></div>
      <div style="flex:1">${U.alt(r.len, true)} × ${U.alt(r.width)}${acShort(r.len) ? ` <span class="chip bad" title="${esc(t('Shorter than the minimum of {a}', {a: profile().name}))}">${esc(t('short'))}</span>` : ''}<br><span class="${r.hard ? 'mut' : ''}" style="${r.hard ? '' : 'color:var(--warn)'}">${esc(t(r.surf))}</span></div>
      <div class="ils">${r.ils.map(i => `${esc(i.rwy)} ${esc(i.id)} ${i.f}<br><span class="mut">CRS ${i.crs}</span>`).join('<br>')}</div></div>
    ${wind ? `<div class="rwind">${r.ends.map(e => windRow(comps.find(c => c.end === e), e === best)).join('')}</div>` : ''}`).join('')
    + (wind ? `<div class="mut" style="font-size:12px;margin-top:6px">${esc(t('Wind {w} from the downloaded METAR', {w: wind.label}))}</div>` : '');
  const byRwy = [];
  (a.apps || []).forEach(x => { let g = byRwy.find(y => y.rwy === x.rwy); if (!g) byRwy.push(g = {rwy: x.rwy, list: []}); g.list.push(x.name); });
  byRwy.sort((p, q) => p.rwy.localeCompare(q.rwy));
  const apps = byRwy.length ? byRwy.map(g =>
      `<div class="kv"><span class="k">RWY ${esc(g.rwy)}</span><span class="apps">${g.list.map(n => `<span class="chip acc">${esc(n)}</span>`).join('')}</span></div>`).join('')
    : `<div class="empty">${esc(t('No instrument procedures in the data sources.'))}</div>`;
  return `
  <div class="card"><div class="hero">
    <div><div class="icao">${esc(a.icao)} ${ctlChip(a)}</div><div class="name">${esc(a.name)} · ${esc(a.city)} ${esc(a.country)}</div></div>
    <div class="grow"></div>
    <div class="stats" style="margin:0">
      <div class="stat"><span>${esc(t('Elevation'))}</span><b>${U.alt(a.elev)}</b></div>
      ${a.ta ? `<div class="stat"><span>${esc(t('Trans. alt'))}</span><b>${U.alt(a.ta)}</b></div>` : ''}
      <div class="stat"><span>${esc(t('Fuel'))}</span><b style="font-size:16px">${(a.fuel || []).join(' · ') || '—'}</b></div>
    </div></div>
    ${a.ident && a.ident !== a.icao ? `<div class="warnbox" style="margin-top:10px">${esc(t('In the simulator this is {id}', {id: a.ident}))}</div>` : ''}
    <div class="mut" style="font-size:12px;margin-top:6px">${esc(t('Source'))}: ${esc(a.source || '—')}</div>
    ${mod('map') && a.lat != null ? `<button class="btn small" style="margin-top:10px" data-aptmap="${a.lat},${a.lon}">◈ ${esc(t('Airport on the map'))}</button>` : ''}
  </div>
  <div class="grid g2">
    <div class="card"><h3>${esc(t('Frequencies'))}</h3>${coms}</div>
    <div><div class="card"><h3>${esc(t('Runways'))}</h3>${rwys || '—'}</div>
      ${mod('charts') ? `<div class="card"><h3>${esc(t('Charts'))}</h3>${chartBrowser(a)}</div>` : ''}</div>
  </div>
  <div class="grid g2">${wxCard([a.icao])}</div>
  <div class="card"><h3>${esc(t('Approaches'))}</h3>${apps}</div>`;
}

// ------------------------------------------------------------ SEARCH view: airports, VOR/NDB, ATC sectors
S.sq = store.get('sq', '');
let searchTimer = null;
function searchResults(r) {
  if (!r) return `<div class="empty">${esc(t('Type at least 2 letters: ICAO code, name or city, navaid ident, ATC sector name.'))}</div>`;
  const sec = (title, rows) => `<div class="card"><h3>${title}</h3>${rows || `<div class="empty">${esc(t('Nothing found.'))}</div>`}</div>`;
  return sec(`${esc(t('Airports'))} · ${r.airports.length}`, r.airports.map(a => `<a class="srow" href="#/search/apt/${esc(a.icao)}">
        <b class="mono id">${esc(a.icao)}</b><span class="nm">${esc(a.name)}</span><span class="mut">${esc([a.city, a.country].filter(Boolean).join(' · '))}</span></a>`).join(''))
    + sec(`VOR / NDB · ${r.navaids.length}`, r.navaids.map(n => `<div class="srow">
        <b class="mono id">${esc(n.ident)}</b><span class="chip ${n.kind === 'NDB' ? 'warn' : 'acc'}">${n.kind}</span>
        <span class="nm">${esc(n.name)}</span><span class="freq">${esc(n.freq)} <small>${n.unit}</small></span>
        <span class="mut">${esc(n.country || n.region)}</span></div>`).join(''))
    + (r.atc.length ? sec(`${esc(t('ATC sectors'))} · ${r.atc.length}`, r.atc.map(s => `<div class="srow">
        <b class="nm">${esc(s.name)}</b><span class="freq">${esc(s.freq)}</span>
        <span class="mut">${esc([s.fir, s.country].filter(Boolean).join(' · '))}</span></div>`).join('')) : '');
}
async function viewSearch(sub, icao) {
  if (sub === 'apt' && icao) {
    let a;
    try { a = await api('/api/apt/' + encodeURIComponent(icao)); } catch (e) {
      return `<a class="btn small" href="#/search" style="margin-bottom:12px">← ${esc(t('Search results'))}</a><div class="warnbox">${esc(e.message)}</div>`;
    }
    if (!(S.wx && S.wx[a.icao])) Object.assign(S.wx = S.wx || {}, await api('/api/wx?ids=' + a.icao).catch(() => ({})));
    return `<a class="btn small" href="#/search" style="margin-bottom:12px">← ${esc(t('Search results'))}</a>` + aptDetail(a);
  }
  const r = S.sq.length >= 2 ? await api('/api/search?q=' + encodeURIComponent(S.sq)) : null;
  return `<div class="card"><input id="sq" class="sq" type="search" autocomplete="off" placeholder="${esc(t('ICAO, city, VOR, sector…'))}" value="${esc(S.sq)}"></div>
    <div id="sres">${searchResults(r)}</div>`;
}
function searchInput(e) {
  if (e.target.id !== 'sq') return false;
  S.sq = e.target.value.trim(); store.set('sq', S.sq);
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const q = S.sq;
    const r = q.length >= 2 ? await api('/api/search?q=' + encodeURIComponent(q)).catch(() => null) : null;
    if (q === S.sq && $('#sres')) $('#sres').innerHTML = searchResults(r);
  }, 250);
  return true;
}

// ------------------------------------------------------------ CHARTS view
function viewCharts(role) {
  if (!plan()) return viewSearch();
  if (!rolesOf(S.data).includes(role)) role = 'arr';
  const a = S.data.apts[role];
  return roleTabs('charts', role, true) + `<div class="card"><h3>${esc(a.icao)} · ${esc(a.name || '')}</h3>${chartBrowser(a)}</div>`;
}

// ------------------------------------------------------------ PLANS view: choose, upload, write by hand
async function viewPlans() {
  const list = await api('/api/plans').catch(() => []);
  const cur = S.data && S.data.id, auto = !S.data || S.data.mode === 'auto';
  const fmtDate = s => new Date(s * 1000).toLocaleString(CFG.general.language || [], {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
  const rows = list.map(p => `<div class="planrow ${p.id === cur ? 'cur' : ''}">
      <span class="route"><b>${esc(p.dep)}</b><span class="arrow">→</span><b>${esc(p.arr)}</b></span>
      <span class="desc"><span class="nm">${esc(p.file)}</span><span class="mut">${esc([p.type, p.cruise ? U.alt(p.cruise) : '', t(p.source === 'local' ? 'uploaded / manual' : 'folder'), fmtDate(p.mtime)].filter(Boolean).join(' · '))}</span></span>
      <span class="facts">${mod('map') ? `<button class="btn small" data-show="plan:${esc(p.id)}" aria-label="${esc(t('View on the map'))}" title="${esc(t('View on the map'))}">◈</button>` : ''}${p.id === cur && !auto ? `<span class="chip ok">${esc(t('chosen'))}</span>` : `<button class="btn small" data-plan="${esc(p.id)}">${esc(t('Fly this'))}</button>`}
        ${p.source === 'local' ? `<button class="btn small danger" data-pdel="${esc(p.id)}" aria-label="${esc(t('Delete'))}">✕</button>` : ''}</span></div>`).join('');
  return `<div class="card"><div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
      <div style="flex:1"><b>${esc(auto ? t('Automatic: the newest plan saved') : t('Plan chosen by hand'))}</b>
        <div class="mut" style="font-size:13px">${esc(t('In automatic mode the tablet follows the last plan saved in Little Navmap or MSFS.'))}</div></div>
      ${auto ? '' : `<button class="btn pri" data-plan="">${esc(t('Back to automatic'))}</button>`}</div></div>
    <div class="grid g2">
      <div class="card"><h3>${esc(t('Upload a plan'))}</h3>
        <input type="file" id="pfile" accept=".pln,.lnmpln">
        <div class="mut" style="font-size:12px;margin-top:6px">.lnmpln (Little Navmap) · .pln (MSFS)</div></div>
      <div class="card"><h3>${esc(t('Write a plan'))}</h3>
        <div class="row c4"><div class="fld"><label>${esc(t('From'))}</label><input id="mp-dep" autocomplete="off" placeholder="LIRA"></div>
          <div class="fld"><label>${esc(t('To'))}</label><input id="mp-arr" autocomplete="off" placeholder="LIRF"></div>
          <div class="fld"><label>${esc(t('Cruise ft'))}</label><input id="mp-alt" inputmode="numeric" placeholder="4500"></div>
          <div class="fld"><label>${esc(t('Alternate'))}</label><input id="mp-altn" autocomplete="off"></div></div>
        <div class="row"><div class="fld"><label>${esc(t('Route (waypoints, VOR, NDB, separated by spaces)'))}</label><input id="mp-route" autocomplete="off" placeholder="OST TAQ"></div></div>
        <div class="toggles"><button class="tg on" data-mptype="VFR">VFR</button><button class="tg" data-mptype="IFR">IFR</button>
          <span class="grow"></span><button class="btn pri" id="mp-go">${esc(t('Create and fly'))}</button></div></div>
    </div>
    <div class="card"><h3>${esc(t('Plans'))} · ${list.length}</h3>${rows || `<div class="empty">${esc(t('No plans found. Check the plan folders in the configuration.'))}</div>`}</div>`;
}
async function plansClick(tg) {
  if (tg.dataset.plan != null) {
    await putJSON('/api/plan/active', {id: tg.dataset.plan || null}).catch(e => toast(e.message, true));
    await loadPlan(); location.hash = tg.dataset.plan ? '#/flight' : '#/flights/planning'; render();
    return true;
  }
  if (tg.dataset.pdel) {
    if (!await ask(t('Delete this plan?'), t('Delete'), true)) return true;
    await api('/api/plans/' + tg.dataset.pdel, {method: 'DELETE'}).then(() => toast(t('Deleted'))).catch(e => toast(e.message, true));
    await loadPlan(); render();
    return true;
  }
  if (tg.dataset.mptype) { $$('[data-mptype]').forEach(b => b.classList.toggle('on', b === tg)); return true; }
  if (tg.id === 'mp-go') {
    const v = id => ($('#' + id).value || '').trim().toUpperCase();
    if (!v('mp-dep') || !v('mp-arr')) { toast(t('Type departure and destination'), true); return true; }
    const type = ($('[data-mptype].on') || {}).dataset.mptype || 'VFR';
    try {
      await postJSON('/api/plans/manual', {dep: v('mp-dep'), arr: v('mp-arr'), route: v('mp-route'), cruise: parseInt(v('mp-alt')) || 0,
                                           type, alternates: v('mp-altn') ? [v('mp-altn')] : []});
    } catch (e) { toast(e.message, true); return true; }
    await loadPlan(); location.hash = '#/flight';
    return true;
  }
  return false;
}
async function planUpload(input) {
  const f = input.files && input.files[0];
  if (!f) return;
  try {
    await api('/api/plans/upload?name=' + encodeURIComponent(f.name), {method: 'POST', body: await f.arrayBuffer()});
  } catch (e) { toast(e.message, true); return; }
  toast(t('Plan loaded'));
  await loadPlan(); location.hash = '#/flight';
}
