/* Router, delegated events, start-up. */
'use strict';

const VIEWS = [   // [route, icon, label, module that must be on (null = always)]
  ['flight', '✈', 'Flight', 'plan'], ['airports', '◎', 'Airports', 'airports'], ['charts', '▤', 'Charts', 'charts'],
  ['search', '⌕', 'Search', 'airports'], ['map', '◈', 'Map', 'map'], ['tools', '⚙', 'Tools', 'tools'],
  ['checklists', '☑', 'Checklists', 'checklists'], ['kneeboard', '✎', 'Kneeboard', 'kneeboard'], ['flights', '☰', 'Flights', 'plan'],
];
function drawRail() {
  $('#rail').innerHTML = VIEWS.filter(v => !v[3] || mod(v[3])).map(([k, ic, label]) =>
    `<a data-view="${k}" href="#/${k}"><span class="ic">${ic}</span><span>${esc(t(label))}</span></a>`).join('');
}

// Each page (and each checklist section) comes back where it was left; kept for the tab's life, also across reloads
const SCROLL = (() => { try { return JSON.parse(sessionStorage.getItem('kd.scroll')) || {}; } catch (e) { return {}; } })();
function scrollSave() {
  const el = $('#view'), m = $('.ck-main'), s = $('.ck-side');
  if (m) { SCROLL['ck/' + m.dataset.id + '/' + m.dataset.si] = m.scrollTop; if (s) SCROLL['ck-side/' + m.dataset.id] = s.scrollTop; }
  else if (el.dataset.k && !el.classList.contains('mapv')) SCROLL[el.dataset.k] = el.scrollTop;
  try { sessionStorage.setItem('kd.scroll', JSON.stringify(SCROLL)); } catch (e) { /* private mode: memory only */ }
}
function scrollRestore() {
  const el = $('#view'), m = $('.ck-main'), s = $('.ck-side');
  if (!m) { el.scrollTop = SCROLL[el.dataset.k] || 0; return; }
  m.scrollTop = SCROLL['ck/' + m.dataset.id + '/' + m.dataset.si] || 0;
  const on = $('.ck-sec.on');
  if (s && ('ck-side/' + m.dataset.id) in SCROLL) s.scrollTop = SCROLL['ck-side/' + m.dataset.id];
  else if (s && on) s.scrollTop += on.getBoundingClientRect().top - s.getBoundingClientRect().top - s.clientHeight / 2;
}
window.addEventListener('pagehide', scrollSave);
document.addEventListener('visibilitychange', () => { if (document.hidden) scrollSave(); });

async function render() {
  const h = location.hash.replace(/^#\/?/, '').split('/');
  const OLD = {plans: 'planning', tour: 'tour', logbook: 'logbook'};   // pages of earlier versions: tabs of Flights now
  if (OLD[h[0]]) { location.replace('#/flights/' + OLD[h[0]]); return; }
  let v = h[0] || 'flight';
  const allowed = VIEWS.find(x => x[0] === v);
  if (!allowed || (allowed[3] && !mod(allowed[3]))) v = 'flight';
  $$('#rail a').forEach(a => a.classList.toggle('on', a.dataset.view === v));
  const el = $('#view');
  try {
    await kbFlush();
    if (!S.data) await loadPlan();
    let html;
    if (v === 'airports') html = viewAirports(h[1] || 'arr');
    else if (v === 'charts') html = viewCharts(h[1]);
    else if (v === 'search') html = await viewSearch(h[1], h[2]);
    else if (v === 'map') html = viewMap();
    else if (v === 'tools') html = await viewTools(h[1]);
    else if (v === 'checklists') html = await viewChecklists(h[1], h[2]);
    else if (v === 'kneeboard') html = await viewKneeboard();
    else if (v === 'flights') html = await viewFlights(h[1], h[2], h[3]);
    else html = viewFlight();
    if (v !== 'kneeboard') KB = null;
    if (M.map) { M.map.remove(); M.map = null; }
    scrollSave();
    el.classList.toggle('full', v === 'checklists');
    el.classList.toggle('mapv', v === 'map');
    el.classList.toggle('profopen', v === 'map' && !!S.map.prof && !!plan() && !M.show);
    el.dataset.k = h.slice(1).join('/') ? v + '/' + h.slice(1).join('/') : v;
    el.innerHTML = html;
    if (v === 'map') await mapInit();
    if ($('.board')) boardInit();
    tmTick();
    if (v === 'checklists') ckRefresh();
    scrollRestore();
    if (v === 'flights') flightsAfter();
    if (v === 'flight' && plan()) profAfter();
  } catch (e) {
    el.innerHTML = `<div class="warnbox">${esc(t('Error'))}: ${esc(e.message)}</div>`;
  }
}

// ------------------------------------------------------------ events (delegated)
document.addEventListener('click', async e => {
  const x = e.target.closest('[data-pdf],[data-go],[data-i],[data-tg],[data-pat],[data-del],[data-cbcat],[data-cbrwy],[data-wx],[data-mp],[data-ml],[data-mt],[data-mb],[data-twrole],[data-trgo],[data-tm],[data-tmcd],[data-bd],[data-bdc],[data-bdw],[data-tseg],[data-ck],[data-plan],[data-pdel],[data-mptype],[data-tfilter],[data-tfly],[data-tdec],[data-tfold],[data-plnew],[data-plmark],[data-lbsrc],[data-lblink],[data-tnew],[data-tact],[data-tren],[data-tdel],[data-aptmap],[data-lbdel],[data-show],[data-msrc],[data-cfetch],[data-tcharts],#mshow,#mp-go,#tmr,#enradd,#ckreset,#kbreset,#mfollow');
  if (!x) return;
  if (x.id === 'tmr') {   // top bar: acknowledge the alarm, otherwise start/stop the flight time
    if (TM.cd.end && TM.cd.fired) { Object.assign(TM.cd, {end: null, fired: false}); tmSave(); tmTick(); return; }
    return tmFlightToggle();
  }
  if (liveClick(x) || aptMap(x) || await mapShowClick(x)) return;
  if (x.dataset.tm || x.dataset.tmcd) return tmClick(x);
  if (x.dataset.ck) return calcKey(x.dataset.ck);
  if (x.dataset.tseg) { const [id, k] = x.dataset.tseg.split('.'); (S.tool[id] = S.tool[id] || {})[k] = x.dataset.v; toolSave(); return render(); }
  if (x.dataset.bd || x.dataset.bdc || x.dataset.bdw) return boardClick(x);
  if (x.dataset.twrole) { (S.tool.wind = S.tool.wind || {}).role = x.dataset.twrole; toolSave(); return render(); }
  if (x.dataset.trgo) return render();
  if (x.dataset.mp || x.dataset.ml || x.dataset.mt || x.dataset.mb) return mapPanelClick(x);
  if (x.dataset.cbcat) { const cb = x.closest('.cb'); const same = (S.cb[cb.dataset.icao] || {}).cat === x.dataset.cbcat; return cbUpdate(cb, {cat: same ? null : x.dataset.cbcat, rwy: null}); }
  if (x.dataset.cbrwy) { const cb = x.closest('.cb'); const same = (S.cb[cb.dataset.icao] || {}).rwy === x.dataset.cbrwy; return cbUpdate(cb, {rwy: same ? null : x.dataset.cbrwy}); }
  if (x.dataset.wx) {
    x.disabled = true; x.textContent = t('Downloading…');
    putJSON('/api/wx', {ids: x.dataset.wx.split(',')})
      .then(r => { S.wx = Object.assign({}, S.wx, r); render(); })
      .catch(err => { toast(t('Weather') + ': ' + err.message, true); x.disabled = false; x.textContent = '⟳ ' + t('Refresh'); });
    return;
  }
  if (x.dataset.pdf) { e.preventDefault(); return openPdf(x.dataset.pdf, x.dataset.label); }
  if (x.dataset.cfetch) {
    x.disabled = true;
    const r = await chartFetch([x.dataset.cfetch]);
    if (r) { const cb = x.closest('.cb'); if (cb && KNOWN[cb.dataset.icao]) cb.outerHTML = chartBrowser(KNOWN[cb.dataset.icao]); else render(); }
    else x.disabled = false;
    return;
  }
  if (x.dataset.go) { location.hash = x.dataset.go; return; }
  if (await plansClick(x) || await flightsClick(x) || await tourClick(x) || await logbookClick(x)) return;
  if (x.dataset.i != null && x.classList.contains('ck-item')) return ckToggle(+x.dataset.i);
  if (x.id === 'ckreset') {
    const m = $('.ck-main'), st = ckState(m.dataset.id); delete st[m.dataset.si]; store.set(ckKey(m.dataset.id), st); return ckRefresh();
  }
  kbClick(x);
});
document.addEventListener('input', e => { if (!searchInput(e) && !toolInput(e) && !toolValue(e)) kbInput(e); });
document.addEventListener('change', e => { if (e.target.id === 'pfile') planUpload(e.target); if (e.target.id === 'tfile') tourImport(e.target); if (e.target.id === 'tdfile') tourDetails(e.target); });
window.addEventListener('hashchange', render);

function tick() {
  const d = new Date(), p = v => String(v).padStart(2, '0');
  $('#clock').textContent = p(d.getUTCHours()) + ':' + p(d.getUTCMinutes()) + 'Z';
}

// Charts being made for this plan (P5): follow the jobs, show the charts as soon as they arrive
setInterval(async () => {
  const mine = (S.data && S.data.chartjobs) || {};
  if (document.hidden || !Object.values(mine).some(j => ['queued', 'running'].includes(j.state))) return;
  const all = await api('/api/chartjobs').catch(() => null);
  if (!all) return;
  const changed = Object.keys(mine).filter(k => all[k] && (all[k].state !== mine[k].state || all[k].message !== mine[k].message));
  if (!changed.length) return;
  const v = (location.hash.replace(/^#\/?/, '').split('/')[0]) || 'flight';
  if (changed.some(k => all[k].state === 'done') && !kbPending) {
    await loadPlan();
    changed.filter(k => all[k].state === 'done').forEach(k => toast(t('Charts ready for {icao}', {icao: k})));
  } else S.data.chartjobs = Object.assign({}, mine, Object.fromEntries(changed.map(k => [k, all[k]])));
  if (['charts', 'airports', 'flight'].includes(v)) render();
}, 15000);

// In automatic mode, follow a newly saved plan (checked every minute, only when nothing is being edited)
setInterval(async () => {
  if (!S.data || S.data.mode !== 'auto' || kbPending || document.hidden) return;
  const fresh = await api('/api/plan').catch(() => null);
  if (fresh && fresh.id !== S.data.id) { await loadPlan(); toast(t('New flight plan: {t}', {t: fresh.plan ? fresh.plan.title : '—'})); render(); }
}, 60000);

// The round button top right: settings (the /config page, also inside the Android app) and, in the app, change server
function srvMenu() {
  if ($('#srvmenu')) return $('#srvmenu').remove();
  if (!(APP && APP.changeServer)) { location.href = '/config'; return; }
  const m = document.createElement('div');
  m.id = 'srvmenu'; m.className = 'srvmenu';
  m.innerHTML = `<button class="btn" data-sm="cfg">⚙ ${esc(t('Settings'))}</button><button class="btn" data-sm="srv">⇄ ${esc(t('Change server'))}</button>`;
  m.addEventListener('click', e => {
    const b = e.target.closest('[data-sm]'); if (!b) return;
    e.stopPropagation(); m.remove();
    if (b.dataset.sm === 'cfg') location.href = '/config'; else APP.changeServer();
  });
  document.body.appendChild(m);
  setTimeout(() => document.addEventListener('click', function off(e) {
    if (!m.contains(e.target) && !e.target.closest('#server')) { m.remove(); document.removeEventListener('click', off, true); }
  }, true));
}

async function start() {
  try {
    Object.assign(CFG, await api('/api/client'));
    await acLoad();
  } catch (e) { /* server not reachable: render() shows the error */ }
  KD.applyTheme(CFG.general.theme);
  await new Promise(done => KD.loadLang(CFG.general.language || 'en', done));
  document.title = 'Kneedeck';
  drawRail();
  $('#legname').onclick = () => { location.hash = '#/flights/planning'; };
  const srv = $('#server');
  srv.onclick = e => { e.stopPropagation(); srvMenu(); };
  tick(); setInterval(tick, 15000);
  liveStart();
  render();
}
start();
