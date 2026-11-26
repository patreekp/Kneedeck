/* LOGBOOK view (module "logbook", P4d): flights recorded by Kneedeck from the live link. */
'use strict';

const LB_PHASE = {parked: 'Parked', taxi: 'Taxiing', airborne: 'Flying', landed: 'Landed'};

function lbTime(iso) { return iso ? iso.slice(11, 16) + 'Z' : '—'; }
function lbDur(a, b) {
  if (!a || !b) return '';
  const m = Math.round((Date.parse(b) - Date.parse(a)) / 60000);
  return m > 0 ? Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0') : '';
}
async function viewLogbook() {
  const L = await api('/api/logbook');
  const r = L.recording;
  const now = r.phase === 'parked'
    ? `<span class="mut">${esc(t(L.live ? 'Waiting for the next flight: recording starts when the aircraft moves.' : 'The Live module is off: nothing can be recorded.'))}</span>`
    : `<span class="chip acc">● ${esc(t(LB_PHASE[r.phase]))}</span> ${esc(t('from {dep}', {dep: r.dep || '?'}))}` +
      (r.takeoff ? ` · ${esc(t('takeoff'))} ${esc(lbTime(r.takeoff))}` : '') + ` · <span class="mut">${r.points} ${esc(t('points'))}</span>`;
  let html = `<div class="card"><h3>${esc(t('Recording'))}</h3>${now}</div>`;
  if (!L.flights.length) return html + `<div class="empty">${esc(t('No flights recorded yet.'))}</div>`;
  html += '<div class="leglist">';
  L.flights.forEach(f => {
    html += `<div class="planrow">
      <span class="route"><span class="mut" style="font-size:14px;margin-right:8px">${esc((f.takeoff || f.block_off).slice(0, 10))}</span><b>${esc(f.dep || '?')}</b><span class="arrow">→</span><b>${esc(f.arr || '?')}</b></span>
      <span class="desc"><span class="nm">${esc(f.aircraft || '')}</span><span class="mut">${esc([
        t('off {a} · on {b}', {a: lbTime(f.block_off), b: lbTime(f.block_on)}),
        lbDur(f.block_off, f.block_on) ? t('block {d}', {d: lbDur(f.block_off, f.block_on)}) : '',
        lbDur(f.takeoff, f.landing) ? t('air {d}', {d: lbDur(f.takeoff, f.landing)}) : '',
        U.dist(f.nm), f.landings > 1 ? t('{n} landings', {n: f.landings}) : ''].filter(Boolean).join(' · '))}</span></span>
      <span class="facts">${f.incomplete ? `<span class="chip warn">${esc(t('incomplete'))}</span>` : ''}
        ${mod('map') && f.points >= 2 ? `<button class="btn small" data-show="lb:${f.id}" aria-label="${esc(t('View on the map'))}" title="${esc(t('View on the map'))}">◈</button>` : ''}
        <button class="btn small" data-lbdel="${f.id}">✕</button></span></div>`;
  });
  return html + '</div>';
}
async function logbookClick(x) {
  if (!x.dataset.lbdel) return false;
  if (!await ask(t('Delete this flight from the Kneedeck logbook?'), t('Delete'), true)) return true;
  try { await api('/api/logbook/' + x.dataset.lbdel, {method: 'DELETE'}); } catch (e) { toast(e.message, true); }
  render();
  return true;
}
