/* TOUR view (module "tour"): several tours (one active), legs, progress from the logbook, decisions, "fly this leg". */
'use strict';

S.tourFilter = store.get('tourFilter', 'all');
S.tourView = null;          // the tour shown here (null = the active one)
const TOUR_ST = {flown: ['✓', 'ok', 'leg.flown'], decide: ['?', 'warn', 'leg.decide'], repeat: ['↻', 'bad', 'leg.repeat'], todo: ['', '', 'leg.todo']};
const tq = (sep) => S.tourView ? (sep || '?') + 'tour=' + encodeURIComponent(S.tourView) : '';
const TOUR_FILES = '.csv,.txt,.xlsx,.kml,.kmz,.pln,.lnmpln,.zip';

async function viewTour() {
  let T = await api('/api/tour' + tq());
  if (S.tourView && T.tour && T.tour.active) S.tourView = null;
  if (!T.tours.length) return tourWelcome(T);
  if (!T.tour) return tourBar(T) + `<div class="card"><p>${esc(t('No tour is active: choose one above to see it, or activate it to count the next flights.'))}</p></div>`;
  const f = S.tourFilter, nextLeg = T.legs.find(l => l.next);
  const shown = T.legs.filter(l => f === 'all' || (f === 'todo' ? l.status !== 'flown' : l.status === 'flown'));
  let html = tourBar(T) + `<div class="legs-head">
      <div><div class="big">${T.count} ${esc(t('legs'))}</div>
        <div class="mut">${esc(t('{f} flown · {r} to go', {f: T.flown, r: T.count - T.flown}))}${nextLeg ? ` · ${esc(t('next'))} <b style="color:var(--fg)">${esc(nextLeg.n)} ${esc(nextLeg.dep)} → ${esc(nextLeg.arr)}</b>` : ''}</div>
        <div class="progress" style="margin-top:8px;max-width:260px"><div style="width:${T.count ? 100 * T.flown / T.count : 0}%"></div></div>
        ${T.logbook ? '' : `<div class="warnbox" style="margin-top:8px">${esc(t('No Little Navmap logbook found: progress comes from it (on this PC, or sent by the Kneedeck agent).'))}</div>`}</div>
      <div class="grow"></div>
      ${mod('charts') && nextLeg ? `<button class="btn small" data-tcharts="5" title="${esc(t('Generate the charts of the next 5 legs (departure, arrival, alternates)'))}">▤ ${esc(t('Charts for the next 5 legs'))}</button>` : ''}
      <div class="seg">${[['all', 'All'], ['todo', 'To fly'], ['done', 'Flown']].map(([k, x]) =>
        `<button class="${f === k ? 'on' : ''}" data-tfilter="${k}">${esc(t(x))}</button>`).join('')}</div>
    </div><div class="leglist">`;
  // groups (e.g. continents): progress, and finished ones folded unless opened by hand (per tour, on this tablet)
  const gstat = {};
  T.legs.forEach(l => { const g = gstat[l.group] = gstat[l.group] || {n: 0, f: 0}; g.n++; if (l.status === 'flown') g.f++; });
  const fold = store.get('tour.fold.' + T.tour.id, {});
  const jump = typeof S.tourJump === 'string' ? S.tourJump : null;
  const folded = g => jump === null && (g in fold ? fold[g] : gstat[g].f === gstat[g].n && !(nextLeg && nextLeg.group === g));
  let group = null;
  shown.forEach(l => {
    if (l.group !== group) {
      group = l.group;
      const gs = gstat[group], done = gs.f === gs.n;
      html += `<button class="legcountry foldable" data-tfold="${esc(group)}" data-tid="${esc(T.tour.id)}" data-open="${folded(group) ? 0 : 1}">${folded(group) ? '▸' : '▾'} ${esc(group || '—')}
        <span class="mut" style="font-weight:400">${gs.f}/${gs.n}${done ? ' ✓' : ''}</span></button>`;
    }
    if (folded(group)) return;
    const st = TOUR_ST[l.status];
    const links = l.flights.map(fl => `<a class="chip ok" href="#/flights/logbook/${fl.id}" title="${esc(t('Open the flight in the logbook'))}">✓ ${esc(fl.date)}</a>`).join(' ') +
      l.other.filter(fl => fl.decision === 'flown').map(fl => `<a class="chip ok" href="#/flights/logbook/${fl.id}">✓ ${esc(fl.date)} → ${esc(fl.arr)}</a>`).join(' ') +
      (l.plan_id ? ` <a class="chip" href="#/flights/planning/${encodeURIComponent(l.plan_id)}" title="${esc(t('Open the plan in Planning'))}">☰ ${esc(t('plan'))}</a>` : '');
    html += `<div class="planrow ${l.next ? 'cur' : ''}" data-legn="${esc(l.n)}" style="${l.status === 'flown' ? 'opacity:.6' : ''}">
      <span class="route"><span class="mut" style="font-size:14px;margin-right:8px">${esc(l.n)}</span><b>${esc(l.dep)}</b><span class="arrow">→</span><b>${esc(l.arr)}</b></span>
      <span class="desc"><span class="nm">${esc(l.arr_name || '')}</span><span class="mut">${esc(tourFacts(l))}</span>${links ? `<span class="fllinks">${links}</span>` : ''}${(l.poi || []).length || (l.checks || []).length ? `<span class="mut">${esc([...(l.poi || []), ...(l.checks || [])].join(' · '))}</span>` : ''}</span>
      <span class="facts">${st[0] || l.next ? `<span class="chip ${l.next ? 'acc' : st[1]}">${esc(l.next ? '▶ ' + t('Next leg') : st[0] + ' ' + t(st[2]))}</span>` : ''}
        ${mod('map') ? `<button class="btn small" data-show="leg:${esc(l.n)}" data-tour="${esc(T.tour.id)}" aria-label="${esc(t('View on the map'))}" title="${esc(t('View on the map'))}">◈</button>` : ''}
        <button class="btn small ${l.status === 'flown' ? '' : 'pri'}" data-tfly="${esc(l.n)}">${esc(t('Fly'))}</button></span></div>`;
    l.other.forEach(fl => {
      const q = t('{date}: departed {dep}, landed at {arr} instead of {exp} ({nm} nm).', {date: fl.date, dep: fl.dep, arr: fl.arr, exp: l.arr, nm: fl.nm});
      html += `<div class="warnbox" style="margin:4px 0 8px 24px">${esc(q)}${fl.decision ? ` <b>${esc(t(fl.decision === 'flown' ? 'Counted as flown' : 'Leg to repeat'))}</b>
          <button class="btn small" data-tdec="${fl.id}" data-choice="">${esc(t('Change'))}</button>` : `<div style="margin-top:8px">
          <button class="btn small" data-tdec="${fl.id}" data-choice="flown">${esc(t('Counts as flown'))}</button>
          <button class="btn small" data-tdec="${fl.id}" data-choice="repeat">${esc(t('Leg to repeat'))}</button></div>`}</div>`;
    });
  });
  html += (shown.length ? '' : `<div class="empty">${esc(t('No legs here.'))}</div>`) + '</div>';
  return html + tourCards(T);
}

// the list of tours: choose the one shown, activate / pause it, new, rename, delete
function tourBar(T) {
  const cur = T.tour, opts = T.tours.map(x => `<option value="${esc(x.id)}"${cur && cur.id === x.id ? ' selected' : ''}>${esc(x.name)} · ${
    esc(x.active ? t('active') : x.done ? t('completed') : t('paused'))} · ${x.flown}/${x.count}</option>`).join('');
  return `<div class="tourbar card">
    <select id="tsel" class="acpick" style="max-width:none;flex:1;min-width:200px">${cur ? '' : `<option value="" selected>— ${esc(t('no active tour'))} —</option>`}${opts}</select>
    ${cur && !cur.active ? `<button class="btn small pri" data-tact="${esc(cur.id)}">▶ ${esc(t('Activate'))}</button>` : ''}
    ${cur && cur.active ? `<button class="btn small" data-tact="none" data-tcur="${esc(cur.id)}" title="${esc(t('Flights made while no tour is active count for none'))}">⏸ ${esc(t('Pause'))}</button>` : ''}
    <button class="btn small" data-tnew="1">+ ${esc(t('New tour'))}</button>
    ${cur ? `<button class="btn small" data-tren="${esc(cur.id)}" title="${esc(t('Rename'))}">✎</button>
    <button class="btn small danger" data-tdel="${esc(cur.id)}" title="${esc(t('Delete'))}">✕</button>` : ''}
  </div>${cur && !cur.active ? `<div class="warnbox" style="margin-bottom:10px">${esc(t('This tour is paused: new flights count for the active tour. Activate it to go on with it.'))}</div>` : ''}`;
}

function tourWelcome(T) {
  return `<div class="card"><h3>${esc(t('Tour'))}</h3>
    <p>${esc(t('A tour is a long series of legs. Kneedeck shows the next one and ticks each leg off when the logbook (Little Navmap or Kneedeck) has the flight.'))}</p>
    <p class="mut">${esc(t('Start from a list (CSV or Excel), a Google Earth / My Maps file (.kmz / .kml), a set of flight plans (.pln / .lnmpln, or a .zip of them), or from flights already in your logbook.'))}</p>
    <button class="btn pri" data-tnew="1">+ ${esc(t('New tour'))}</button></div>`;
}

function tourFacts(l) {
  return [l.nm ? U.dist(l.nm) : '', l.min ? '~' + l.min + ' min' : '', l.alt ? U.alt(l.alt) : '',
          l.alts.length ? 'ALT ' + l.alts.join(' / ') : '', l.notes.join(' · ')].filter(Boolean).join(' · ');
}
function tourCards(T) {
  const q = tq();
  return `<div class="card" style="margin-top:14px"><h3>${esc(t('Google Earth and backup'))}</h3>
      <a class="btn small" href="/api/tour/export/tour.kmz${q}">${esc(t('Tour map'))} (.kmz)</a>
      <a class="btn small" href="/api/tour/export/logbook.kmz${q}">${esc(t('Flown tracks'))} (.kmz)</a>
      <a class="btn small" href="/api/tour/export/logbook.csv${q}">logbook.csv</a></div>
    <div class="card"><h3>${esc(t('Import the legs again'))}</h3><p class="mut">${esc(t('Replaces the legs of this tour (decisions are kept; the previous list stays as a backup). CSV, Excel, .kmz / .kml, flight plans or a .zip of plans.'))}</p>
    <input type="file" id="tfile" accept="${TOUR_FILES}" multiple data-tour="${esc(T.tour.id)}"></div>
    <div class="card"><h3>${esc(t('Leg details'))}</h3><p class="mut">${esc(t('Optional: waypoints, points of interest, nm, minutes, VFR altitude, matched by leg number (CSV or Excel, e.g. the old EFB\'s Africa_tratte_alternati.xlsx). Replaces the details imported before.'))}</p>
    <input type="file" id="tdfile" accept=".csv,.txt,.xlsx"></div>`;
}

// files -> [{name, data: base64}]
async function tourFiles(list) {
  const out = [];
  for (const f of Array.from(list)) {
    const b = new Uint8Array(await f.arrayBuffer());
    let s = '';
    for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
    out.push({name: f.name, data: btoa(s)});
  }
  return out;
}

// New tour: from file(s) or from the logbook
function tourNewDlg(anyActive) {
  const today = new Date().toISOString().slice(0, 10);
  const d = document.createElement('div');
  d.className = 'dlg';
  d.innerHTML = `<div class="dlg-box" style="max-width:560px;width:92%">
    <div class="dlg-msg">${esc(t('New tour'))}</div>
    <div class="fld"><label>${esc(t('Name'))}</label><input id="tn-name" autocomplete="off" placeholder="${esc(t('e.g. Africa 2026'))}"></div>
    <div class="segw" style="margin:12px 0"><button class="on" data-tsrc="file">${esc(t('From file(s)'))}</button><button data-tsrc="lb">${esc(t('From the logbook'))}</button></div>
    <div id="tn-file">
      <input type="file" id="tn-files" accept="${TOUR_FILES}" multiple>
      <p class="mut" style="font-size:13px">${esc(t('CSV / Excel list, Google Earth .kmz / .kml (each line a leg), or flight plans .pln / .lnmpln (one leg each, in file-name order; also a .zip).'))}</p>
      <label class="chk"><input type="checkbox" id="tn-past"> ${esc(t('Count flights already made since'))}</label> <input type="date" id="tn-since" value="${today}" style="width:auto">
      <p class="mut" style="font-size:12px">${esc(t('Only flights that belong to no other tour. Otherwise the tour counts from now on.'))}</p>
    </div>
    <div id="tn-lb" style="display:none">
      <div class="row c2"><div class="fld"><label>${esc(t('From'))}</label><input type="date" id="tn-from" value="${today.slice(0, 4)}-01-01"></div>
        <div class="fld"><label>${esc(t('To'))}</label><input type="date" id="tn-to" value="${today}"></div></div>
      <p class="mut" id="tn-prev" style="font-size:13px"></p>
    </div>
    <label class="chk" style="display:block;margin-top:10px"><input type="checkbox" id="tn-act"${anyActive ? '' : ' checked'}> ${esc(t('Activate it now'))}${anyActive ? ` <span class="mut" style="font-size:12px">(${esc(t('the current tour will be paused'))})</span>` : ''}</label>
    <div class="dlg-act" style="margin-top:16px"><button class="btn" data-tn="0">${esc(t('Cancel'))}</button><button class="btn pri" data-tn="1">${esc(t('Create'))}</button></div></div>`;
  document.body.appendChild(d);
  let src = 'file';
  const preview = async () => {
    try {
      const p = await api(`/api/tours/logbook?start=${$('#tn-from').value}&end=${$('#tn-to').value}`);
      $('#tn-prev').textContent = t('{n} flights to use', {n: p.flights}) + (p.taken ? ' · ' + t('{n} left out: they belong to another tour', {n: p.taken}) : '');
    } catch (e) { $('#tn-prev').textContent = e.message; }
  };
  d.addEventListener('change', e => { if (e.target.id === 'tn-from' || e.target.id === 'tn-to') preview(); });
  d.addEventListener('click', async e => {
    const s = e.target.closest('[data-tsrc]');
    if (s) {
      src = s.dataset.tsrc;
      $$('[data-tsrc]', d).forEach(b => b.classList.toggle('on', b === s));
      $('#tn-file').style.display = src === 'file' ? '' : 'none';
      $('#tn-lb').style.display = src === 'lb' ? '' : 'none';
      if (src === 'lb') preview();
      return;
    }
    const b = e.target.closest('[data-tn]');
    if (!b && e.target !== d) return;
    if (!b || b.dataset.tn === '0') { d.remove(); return; }
    const name = $('#tn-name').value.trim(), activate = $('#tn-act').checked;
    if (!name) { toast(t('Type a name'), true); return; }
    b.disabled = true;
    try {
      let r;
      if (src === 'file') {
        const fl = $('#tn-files').files;
        if (!fl.length) { toast(t('Choose a file'), true); b.disabled = false; return; }
        r = await postJSON('/api/tours', {name, activate, files: await tourFiles(fl), since: $('#tn-past').checked ? $('#tn-since').value : null});
      } else {
        r = await postJSON('/api/tours/from-logbook', {name, activate, start: $('#tn-from').value, end: $('#tn-to').value});
      }
      d.remove();
      S.tourView = activate ? null : r.id;
      M.tour = null;
      toast(t('{n} legs imported', {n: r.legs}));
      render();
    } catch (err) { toast(err.message, true); b.disabled = false; }
  });
}

// a short text in the app's style (the Android WebView may not show window.prompt)
function askText(msg, value) {
  return new Promise(done => {
    const d = document.createElement('div');
    d.className = 'dlg';
    d.innerHTML = `<div class="dlg-box"><div class="dlg-msg">${esc(msg)}</div><input id="ask-in" value="${esc(value || '')}" style="width:100%">
      <div class="dlg-act" style="margin-top:14px"><button class="btn" data-dlg="0">${esc(t('Cancel'))}</button><button class="btn pri" data-dlg="1">OK</button></div></div>`;
    const close = ok => { const v = $('#ask-in', d).value.trim(); d.remove(); done(ok && v ? v : null); };
    d.addEventListener('click', e => {
      const b = e.target.closest('[data-dlg]');
      if (b) close(b.dataset.dlg === '1'); else if (e.target === d) close(false);
    });
    d.addEventListener('keydown', e => { if (e.key === 'Enter') close(true); });
    document.body.appendChild(d);
    $('#ask-in', d).focus();
  });
}

async function tourClick(x) {
  if (x.dataset.tnew) { const T = await api('/api/tours'); tourNewDlg(T.some(z => z.active)); return true; }
  if (x.dataset.tact) {
    try { await postJSON('/api/tours/' + encodeURIComponent(x.dataset.tact) + '/activate', {}); } catch (e) { toast(e.message, true); return true; }
    S.tourView = x.dataset.tact === 'none' ? x.dataset.tcur : null;     // paused: keep showing it
    M.tour = null;
    render();
    return true;
  }
  if (x.dataset.tren) {
    const T = await api('/api/tours'), cur = T.find(z => z.id === x.dataset.tren);
    const name = await askText(t('New name'), cur ? cur.name : '');
    if (name) { await putJSON('/api/tours/' + encodeURIComponent(x.dataset.tren), {name: name.trim()}).catch(e => toast(e.message, true)); render(); }
    return true;
  }
  if (x.dataset.tdel) {
    if (!await ask(t('Delete this tour? Its legs and decisions go to the trash folder; its flights become free for other tours.'), t('Delete'), true)) return true;
    await api('/api/tours/' + encodeURIComponent(x.dataset.tdel), {method: 'DELETE'}).catch(e => toast(e.message, true));
    S.tourView = null; M.tour = null;
    render();
    return true;
  }
  if (x.dataset.tcharts) {
    const T = await api('/api/tour' + tq()), i = T.legs.findIndex(l => l.next);
    const legs = T.legs.slice(Math.max(i, 0)).filter(l => l.status !== 'flown').slice(0, +x.dataset.tcharts);
    const r = await chartFetch(legs.flatMap(l => [l.dep, l.arr, ...(l.alts || [])]), true);
    if (r) {
      const q = Object.values(r).filter(s => s === 'queued' || s === 'running').length;
      toast(q ? t('{n} airports queued: the simulator PC makes their charts', {n: q}) : t('Nothing to do: the charts are there or cannot be made'));
    }
    return true;
  }
  if (x.dataset.tfold != null) {
    const k = 'tour.fold.' + x.dataset.tid, f = store.get(k, {});
    f[x.dataset.tfold] = x.dataset.open === '1';
    store.set(k, f); render();
    return true;
  }
  if (x.dataset.tfilter) { S.tourFilter = x.dataset.tfilter; store.set('tourFilter', S.tourFilter); render(); return true; }
  if (x.dataset.tfly) {
    try { await postJSON('/api/tour/fly/' + encodeURIComponent(x.dataset.tfly) + tq(), {}); } catch (e) { toast(e.message, true); return true; }
    await loadPlan(); location.hash = '#/flight';
    return true;
  }
  if (x.dataset.tdec) {
    await putJSON('/api/tour/decision/' + x.dataset.tdec + tq(), {choice: x.dataset.choice || null}).catch(e => toast(e.message, true));
    render();
    return true;
  }
  return false;
}
document.addEventListener('change', e => {
  if (e.target.id === 'tsel' && e.target.value) { S.tourView = e.target.value; render(); }
});
async function tourImport(input) {
  if (!input.files || !input.files.length) return;
  try {
    const r = await postJSON('/api/tours/' + encodeURIComponent(input.dataset.tour) + '/import', {files: await tourFiles(input.files)});
    M.tour = null;
    toast(t('{n} legs imported', {n: r.legs}));
  } catch (e) { toast(e.message, true); }
  render();
}
async function tourDetails(input) {
  const f = input.files && input.files[0];
  if (!f) return;
  try {
    const r = await api('/api/tour/details' + tq(), {method: 'POST', body: await f.arrayBuffer()});
    let msg = t('Details for {m} of {n} legs', {m: r.matched, n: r.rows});
    if (r.unmatched.length) msg += ' · ' + t('not in the tour: {list}', {list: r.unmatched.join(', ')});
    if (r.different_airports.length) msg += ' · ' + t('different airports: {list}', {list: r.different_airports.join(', ')});
    toast(msg, !!(r.unmatched.length || r.different_airports.length));
  } catch (e) { toast(e.message, true); }
  render();
}
