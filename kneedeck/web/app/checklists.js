/* CHECKLISTS view: aircraft -> chapter -> section -> items (ticks kept on this tablet). */
'use strict';

const isEmer = s => /emerg|abnormal|emergenz/i.test(s);
function ckKey(id) { return 'ck.' + id; }
function ckSections(cl) {
  const out = [];
  cl.chapters.forEach((c, ci) => c.sections.forEach(s => out.push({chapter: c.title, ci, s, info: !!c.info})));
  return out;
}
function ckState(id) { return store.get(ckKey(id), {}); }

async function viewChecklists(id, si) {
  // the list is checked again every 30 s: a checklist changed in /config is reloaded and its ticks cleared
  if (!S.cls || Date.now() - (S.clsAt || 0) > 30000) {
    S.cls = await api('/api/checklists'); S.clsAt = Date.now();
    S.cls.forEach(c => {
      if (store.get('ck.m.' + c.id, null) !== c.mtime) {
        if (store.get('ck.m.' + c.id, null) != null) { delete S.cl[c.id]; store.set(ckKey(c.id), {}); store.set('ck.si.' + c.id, null); }
        store.set('ck.m.' + c.id, c.mtime);
      }
    });
  }
  if (!S.cls.length) return `<div class="empty">${esc(t('No checklists. Create one in the configuration page: Content.'))}</div>`;
  // no checklist asked: the one of the aircraft profile (P7c) when it changes, else the last one opened
  const pc = (profile() || {}).checklist;
  if (!id && pc && S.cls.find(c => c.id === pc) && store.get('ck.prof', null) !== pc) { id = pc; store.set('ck.prof', pc); }
  if (!id || !S.cls.find(c => c.id === id)) id = S.aircraft && S.cls.find(c => c.id === S.aircraft) ? S.aircraft : S.cls[0].id;
  S.aircraft = id; store.set('aircraft', id);
  if (!S.cl[id]) S.cl[id] = await api('/api/checklist/' + id);
  const cl = S.cl[id], secs = ckSections(cl), st = ckState(id), meta = S.cls.find(c => c.id === id);
  if (si == null || si === '') si = store.get('ck.si.' + id, null);   // back to the section left open
  if (si == null || si === '') si = Math.max(0, secs.findIndex(x => !x.info));
  si = Math.min(Math.max(+si || 0, 0), secs.length - 1);
  store.set('ck.si.' + id, si);
  const cur = secs[si];
  let lastCh = -1, side = '';
  secs.forEach((x, i) => {
    if (x.ci !== lastCh) { side += `<h4 class="${isEmer(x.chapter) ? 'emer' : ''}">${esc(x.chapter)}</h4>`; lastCh = x.ci; }
    const n = x.s.items.filter(it => it.k === 'item').length, done = (st[i] || []).length;
    side += `<a class="ck-sec ${i === si ? 'on' : ''}" href="#/checklists/${id}/${i}" data-sec="${i}">
      <span class="dot ${n && done >= n ? 'done' : done ? 'part' : ''}"></span>${esc(x.s.title)}</a>`;
  });
  const done = new Set(st[si] || []);
  const body = cur.s.items.map((it, i) => {
    if (it.k === 'item') return `<button class="ck-item ${done.has(i) ? 'done' : ''} ${it.imp ? 'imp' : ''} ${it.ind ? 'ind' : ''}" data-i="${i}">
        <span class="box">${done.has(i) ? '✓' : ''}</span><span class="t">${esc(it.t)}</span><span class="v">${esc(it.v)}</span></button>`;
    if (it.k === 'info') return `<div class="ck-info"><span class="t">${esc(it.t)}</span><span>${esc(it.v)}</span></div>`;
    if (it.k === 'sub') return `<div class="ck-sub">${esc(it.t)}</div>`;
    if (it.k === 'note') return `<div class="ck-note">${esc(it.t)}</div>`;
    if (it.k === 'warn') return `<div class="ck-warn">⚠ ${esc(it.t)}</div>`;
    if (it.k === 'row') return `<div class="ck-row">${it.cells.map(c => `<span>${esc(c)}</span>`).join('')}</div>`;
    return `<div class="ck-note" style="font-style:normal">${esc(it.t)}</div>`;
  }).join('');
  const acTabs = S.cls.map(c => `<a class="tab ${c.id === id ? 'on' : ''}" href="#/checklists/${c.id}">${esc(c.aircraft)}</a>`).join('');
  const nextBtn = si < secs.length - 1 ? `<a class="btn small pri" href="#/checklists/${id}/${si + 1}">${esc(secs[si + 1].s.title)} ›</a>` : '';
  return `<div class="ck">
    <div class="ck-side"><div class="tabs" style="padding:4px">${acTabs}</div>${side}</div>
    <div class="ck-main" data-id="${id}" data-si="${si}">
      <div class="ck-head ${isEmer(cur.chapter) ? 'emer' : ''}">
        <div class="mut" style="font-size:12px;text-transform:uppercase;letter-spacing:1px">${esc(cl.aircraft)} · ${esc(cur.chapter)}</div>
        <div style="display:flex;align-items:center;gap:10px"><h2>${esc(cur.s.title)}</h2><span id="ckcount" class="chip"></span></div>
        <div class="progress"><div id="ckprog"></div></div>
        <div class="ck-bar">
          ${si > 0 ? `<a class="btn small" href="#/checklists/${id}/${si - 1}">‹</a>` : ''}
          <button class="btn small" id="ckreset">↺ ${esc(t('Reset'))}</button>
          ${meta && meta.source ? `<button class="btn small" data-pdf="/api/checklist/${esc(id)}/source" data-label="PDF">PDF</button>` : ''}
          <div class="grow"></div>
          ${nextBtn}
        </div>
        ${cl.note ? `<div class="mut" style="font-size:12px">${esc(cl.note)}</div>` : ''}
      </div>
      <div class="ck-list">${body}</div>
      ${nextBtn ? `<div class="ck-end">${nextBtn}</div>` : ''}
    </div></div>`;
}
function ckRefresh() {
  const m = $('.ck-main'); if (!m) return;
  const id = m.dataset.id, si = +m.dataset.si, st = ckState(id), done = new Set(st[si] || []);
  const items = $$('.ck-item', m);
  let next = null;
  items.forEach(b => {
    const d = done.has(+b.dataset.i);
    b.classList.toggle('done', d); $('.box', b).textContent = d ? '✓' : '';
    b.classList.remove('next'); if (!d && !next) next = b;
  });
  if (next) next.classList.add('next');
  const n = items.length, k = items.filter(b => b.classList.contains('done')).length;
  $('#ckprog').style.width = (n ? 100 * k / n : 0) + '%';
  $('#ckcount').textContent = k + ' / ' + n;
  $('#ckcount').className = 'chip' + (n && k === n ? ' ok' : '');
  const dot = $(`.ck-sec[data-sec="${si}"] .dot`);
  if (dot) dot.className = 'dot ' + (n && k >= n ? 'done' : k ? 'part' : '');
}
function ckToggle(i) {
  const m = $('.ck-main'), id = m.dataset.id, si = +m.dataset.si, st = ckState(id);
  const set = new Set(st[si] || []);
  if (set.has(i)) set.delete(i); else set.add(i);
  st[si] = Array.from(set); store.set(ckKey(id), st);
  ckRefresh();
}
