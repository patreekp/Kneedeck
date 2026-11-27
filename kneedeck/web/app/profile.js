/* Vertical profile of the active plan (DESIGN.md §10): terrain, planned altitude, waypoints.
   The server samples the route (/api/profile); here we only draw it, as SVG sized to its box.
   One component, two places: the Flight page (#prof) and the drawer on the map (#mprof). Each place is a
   ".profroot" element with a ".profbox" (the drawing) and a ".profinfo" (the line of values) inside. */
'use strict';

const PROF_C = {route: '#ff2bd6', terrain: '#8a6a45', terrainLine: '#b08a5a'};
// airspace bands in the colours of the map (FAA: A/B blue, C magenta, D blue dashed; special use red)
const PROF_ASP = {CA: ['#3d8bff', 0], CB: ['#3d8bff', 0], CC: ['#c0457f', 0], CD: ['#3d8bff', '5 3']};
const profAspStyle = a => PROF_ASP[a.type] || ['#f85149', 0];

function profCard() {
  return `<div class="card prof profroot" id="prof"><h3>${esc(t('Vertical profile'))}</h3>
    <div class="profbox"><div class="empty">${esc(t('Loading…'))}</div></div><div class="proflive" hidden></div><div class="profinfo mut"></div></div>`;
}

// the profile of the active plan, fetched again only when the plan changed (another plan, or the same file edited)
// or the aircraft profile did (its climb and descent make the top of climb / descent)
const PROF_PERF = ['tas', 'climb_fpm', 'climb_kt', 'descent_fpm', 'descent_kt'];
async function profLoad() {
  const p = plan();
  if (!p) return null;
  const ac = profile() || {}, q = PROF_PERF.map(k => k + '=' + (parseInt(ac[k]) || 0)).join('&');
  const sig = flightKey() + '|' + p.cruise + '|' + q + '|' + p.wpts.map(w => [w.id, w.lat, w.lon, w.alt].join(',')).join(';');
  if (!S.prof || S.prof.sig !== sig) S.prof = Object.assign(await api('/api/profile?' + q), {sig});
  return S.prof;
}

// draw the profile in `root` once it is loaded. opts: {height, onPick(i)} (onPick: a sample was tapped)
async function profMount(root, opts) {
  if (!root) return;
  root._opts = opts || {};
  try { await profLoad(); } catch (e) {
    const box = $('.profbox', root);
    if (box) box.innerHTML = `<div class="warnbox">${esc(t('Error'))}: ${esc(e.message)}</div>`;
    return;
  }
  if (root.isConnected && S.prof) profDraw(root);
}

async function profAfter() { await profMount($('#prof')); profSafeFill(); }

// the plan table on the Flight page: the safe level of the leg that ends at each waypoint, red when the plan is lower
function profSafeFill() {
  const P = S.prof, p = plan();
  if (!P || !p) return;
  $$('td[data-safe]').forEach(td => {
    const i = +td.dataset.safe, l = P.legs[i - 1];
    if (!l || l.safe == null) { td.textContent = ''; return; }
    const w = p.wpts[i], enroute = i < p.wpts.length - 1 ? (w.alt || p.cruise) : 0;
    const low = enroute && enroute < l.safe;
    td.innerHTML = `<span${low ? ' class="bad" style="color:var(--bad);font-weight:700"' : ''} title="${esc(t('Highest terrain within {n} of the leg: {h}', {n: U.dist(P.corridor), h: U.alt(l.cmax)}))}">${esc(U.alt(l.safe))}</span>`;
  });
}

function niceStep(range, n) {
  const raw = range / n, p = Math.pow(10, Math.floor(Math.log10(raw)));
  return [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw) || raw;
}

function profDraw(root) {
  const box = $('.profbox', root), P = S.prof, o = root._opts || {};
  if (!box || !P || !P.pts.length) return;
  const W = Math.max(280, box.clientWidth), H = o.height || (W < 600 ? 190 : 230);
  const L = 46, R = 12, T = 18, B = 22, iw = W - L - R, ih = H - T - B;
  const vals = [];
  P.pts.forEach(p => { if (p[1] != null) vals.push(p[1]); if (p[2] != null) vals.push(p[2]); });
  P.legs.forEach(l => { if (l.safe != null) vals.push(l.safe); });
  const um = CFG.general.unit_altitude === 'm' ? 0.3048 : 1;   // the grid in the unit shown
  const top = Math.max(1000, ...vals) * 1.12 * um;
  const ys = niceStep(top, H < 180 ? 3 : 4), ymax = Math.ceil(top / ys) * ys / um;
  const x = d => L + d / (P.nm || 1) * iw, y = ft => T + ih - Math.max(0, ft) / ymax * ih;
  root._x = x; root._y = y;
  let g = '';
  for (let v = 0; v <= ymax * um + 1e-6; v += ys) {   // altitude grid
    g += `<line x1="${L}" x2="${W - R}" y1="${y(v / um)}" y2="${y(v / um)}" class="pg"/>
      <text x="${L - 5}" y="${y(v / um) + 4}" text-anchor="end" class="pt">${Math.round(v)}</text>`;
  }
  g += `<text x="${L - 5}" y="${T - 6}" text-anchor="end" class="pt">${esc(U.altUnit())}</text>`;
  const xs = niceStep(CFG.general.unit_distance === 'km' ? P.nm * 1.852 : P.nm, Math.max(2, Math.floor(iw / 90)));
  const f = CFG.general.unit_distance === 'km' ? 1 / 1.852 : 1;
  for (let v = xs; x(v * f) < W - R - 50; v += xs) {   // distance ticks, clear of the total at the end
    g += `<text x="${x(v * f)}" y="${H - 6}" text-anchor="middle" class="pt">${Math.round(v)}</text>`;
  }
  g += `<text x="${W - R}" y="${H - 6}" text-anchor="end" class="pt">${esc(U.dist(P.nm))}</text>`;

  P.wpts.forEach(w => { g += `<line x1="${x(w.d)}" x2="${x(w.d)}" y1="${T}" y2="${T + ih}" class="pw"/>`; });   // waypoints
  let lastX = -1e9;
  P.wpts.forEach((w, i) => {
    const wx = x(w.d), anchor = i === 0 ? 'start' : i === P.wpts.length - 1 ? 'end' : 'middle';
    if (wx - lastX < 38 && i !== P.wpts.length - 1) return;
    lastX = wx;
    g += `<text x="${wx}" y="${T - 6}" text-anchor="${anchor}" class="pn">${esc(w.id)}</text>`;
  });

  (P.asp || []).forEach(a => {   // airspaces crossed: bands from their lower to their upper limit, under the terrain
    const [c, dash] = profAspStyle(a), x0 = x(a.d0), x1 = Math.max(x(a.d1), x0 + 2);
    const y0 = y(Math.min(a.hi_ft, ymax)), y1 = y(a.lo_ft);
    if (y1 - y0 < 1) return;
    g += `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${(x1 - x0).toFixed(1)}" height="${(y1 - y0).toFixed(1)}" fill="${c}" fill-opacity="0.07"
      stroke="${c}" stroke-opacity="0.8" stroke-width="1.2"${dash ? ` stroke-dasharray="${dash}"` : ''}/>`;
    const room = Math.floor((x1 - x0 - 6) / 6.2);
    if (room >= 4 && y1 - y0 > 14) {
      g += `<text x="${(x0 + 3).toFixed(1)}" y="${(y0 + 11).toFixed(1)}" class="pa" fill="${c}">${esc(a.name.length > room ? a.name.slice(0, room - 1) + '…' : a.name)}</text>`;
    }
  });
  if (P.terrain) {   // terrain: filled area
    const tp = P.pts.filter(p => p[1] != null).map(p => `${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`);
    g += `<polygon points="${x(P.pts[0][0])},${T + ih} ${tp.join(' ')} ${x(P.pts[P.pts.length - 1][0])},${T + ih}" fill="${PROF_C.terrain}" fill-opacity="0.55"/>
      <polyline points="${tp.join(' ')}" fill="none" stroke="${PROF_C.terrainLine}" stroke-width="1.2"/>`;
    let lx = -1e9;
    P.legs.forEach(l => {   // highest terrain of each leg
      if (l.max == null || x(l.at) - lx < 44) return;
      lx = x(l.at);
      g += `<path d="M${lx - 4},${y(l.max) - 3} L${lx + 4},${y(l.max) - 3} L${lx},${y(l.max) + 2}Z" class="pm"/>
        <text x="${lx}" y="${y(l.max) - 6}" text-anchor="middle" class="pt">${esc(U.alt(l.max, true))}</text>`;
    });
  }
  P.legs.forEach(l => {   // safe level of each leg: a dashed step
    if (l.safe == null) return;
    g += `<line x1="${x(l.d0).toFixed(1)}" x2="${x(l.d1).toFixed(1)}" y1="${y(l.safe).toFixed(1)}" y2="${y(l.safe).toFixed(1)}" class="ps"/>`;
  });
  const pl = P.pts.filter(p => p[2] != null).map(p => `${x(p[0]).toFixed(1)},${y(p[2]).toFixed(1)}`);
  if (pl.length) g += `<polyline points="${pl.join(' ')}" fill="none" stroke="${PROF_C.route}" stroke-width="2.5"/>`;
  P.low.forEach(([d0, d1]) => {   // planned altitude too close to the terrain
    const seg = P.pts.filter(p => p[0] >= d0 && p[0] <= d1 && p[2] != null).map(p => `${x(p[0]).toFixed(1)},${y(p[2]).toFixed(1)}`);
    if (seg.length > 1) g += `<polyline points="${seg.join(' ')}" fill="none" stroke="var(--bad)" stroke-width="4"/>`;
    else if (seg.length) g += `<circle cx="${seg[0].split(',')[0]}" cy="${seg[0].split(',')[1]}" r="3" fill="var(--bad)"/>`;
  });
  [['toc', 'TOC'], ['tod', 'TOD']].forEach(([k, txt]) => {   // top of climb / descent on the planned line
    const m = P[k];
    if (!m) return;
    g += `<circle cx="${x(m.d).toFixed(1)}" cy="${y(m.alt).toFixed(1)}" r="4" fill="var(--panel)" stroke="${PROF_C.route}" stroke-width="2"/>
      <text x="${x(m.d).toFixed(1)}" y="${(y(m.alt) - 8).toFixed(1)}" text-anchor="middle" class="pk">${txt}</text>`;
  });
  g += `<line class="pc" x1="0" x2="0" y1="${T}" y2="${T + ih}" style="display:none"/>`;
  box.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" class="profsvg">${g}</svg>`;
  box.dataset.w = W;
  const svg = $('svg', box);
  svg.addEventListener('click', e => {   // tap: the values at that point (and, on the map, the point on the route)
    const d = Math.max(0, Math.min(P.nm, (e.clientX - svg.getBoundingClientRect().left - L) / iw * P.nm));
    const i = profNearest(d);
    profCursor(root, i);
    if (o.onPick) o.onPick(i);
  });
  if (root._cur != null && root._cur < P.pts.length) profCursor(root, root._cur);
  else profInfo(root, null);
  profLiveDraw(root);
}

// ------------------------------------------------------------ the live aircraft on the profile (module Live)
// The aircraft is projected on the route (nearest sample, preferring the part near its last position, for routes
// that cross themselves); more than PROF_OFF_NM away it is "off route" and not drawn. The altitude flown is kept as a
// trail of [distance, altitude] for this plan.
const PROF_OFF_NM = 5, PROF_AHEAD_NM = 10;
const PL = {sig: null, trail: [], d: null};
function profProject(lat, lon) {
  const P = S.prof, k = Math.cos(lat * Math.PI / 180);
  const near = (from, to) => {
    let best = -1, bd = Infinity;
    for (let i = from; i < to; i++) {
      const q = P.ll[i], d = ((q[0] - lat) ** 2 + ((q[1] - lon) * k) ** 2);
      if (d < bd) { bd = d; best = i; }
    }
    return [best, Math.sqrt(bd) * 60];
  };
  let [i, off] = near(0, P.ll.length);
  if (PL.d != null) {   // keep to the part of the route near the last position when it is close enough
    const lo = P.pts.findIndex(p => p[0] >= PL.d - 30), hi = P.pts.findIndex(p => p[0] > PL.d + 30);
    const [j, offj] = near(Math.max(0, lo), hi < 0 ? P.pts.length : hi);
    if (j >= 0 && offj <= PROF_OFF_NM) [i, off] = [j, offj];
  }
  return {i, d: P.pts[i][0], off};
}
function profLive() {   // called by live.js at each state
  const P = S.prof, st = LV.st;
  if (!P || !P.ll) return;
  if (PL.sig !== P.sig) { PL.sig = P.sig; PL.trail = []; PL.d = null; }
  if (st) {
    const pr = profProject(st.lat, st.lon);
    PL.now = Object.assign(pr, {st});
    if (pr.off <= PROF_OFF_NM && !st.on_ground) {
      PL.d = pr.d;
      const last = PL.trail[PL.trail.length - 1];
      if (!last || Math.abs(last[0] - pr.d) > 0.2 || Math.abs(last[1] - st.alt) > 50) PL.trail.push([pr.d, st.alt]);
      if (PL.trail.length > 3000) PL.trail.splice(0, PL.trail.length - 3000);
    }
  } else PL.now = null;
  $$('.profroot').forEach(profLiveDraw);
}
function profLiveDraw(root) {
  const svg = $('.profbox svg', root), line = $('.proflive', root), P = S.prof, now = PL.now;
  if (!svg || !root._x || !P) return;
  if (root.id === 'mprof') setTimeout(mapProfHeight, 0);
  const old = $('.plive', svg);
  if (old) old.remove();
  if (line) line.hidden = !now;
  if (!now) return;
  const NS = 'http://www.w3.org/2000/svg', g = document.createElementNS(NS, 'g'), x = root._x, y = root._y;
  g.setAttribute('class', 'plive');
  const el = (tag, attrs) => { const e = document.createElementNS(NS, tag); Object.keys(attrs).forEach(k => e.setAttribute(k, attrs[k])); g.appendChild(e); return e; };
  if (PL.trail.length > 1) el('polyline', {points: PL.trail.map(p => x(p[0]).toFixed(1) + ',' + y(p[1]).toFixed(1)).join(' '), class: 'plt'});
  const st = now.st, on = now.off <= PROF_OFF_NM;
  if (on) {
    const ax = x(now.d), ay = y(st.alt);
    el('line', {x1: ax, x2: ax, y1: ay, y2: y(0), class: 'pld'});
    el('path', {d: `M${ax - 9},${ay - 5} L${ax + 9},${ay} L${ax - 9},${ay + 5} L${ax - 5},${ay}Z`, class: 'pla'});
  }
  svg.appendChild(g);
  if (!line) return;
  const ground = st.agl != null ? st.alt - st.agl : (on ? P.pts[now.i][1] : null);
  const ahead = on ? P.pts.filter(p => p[0] >= now.d && p[0] <= now.d + PROF_AHEAD_NM && p[1] != null).map(p => p[1]) : [];
  const hiAhead = ahead.length ? Math.max(...ahead) : null;
  const leg = on ? P.legs.find(l => l.d0 <= now.d && now.d <= l.d1) : null;
  const warn = v => v != null && st.alt - v < P.margin && !st.on_ground;
  line.innerHTML = `<b>✈</b> ${esc(U.alt(st.alt))}`
    + (on ? ` · ${esc(U.dist(now.d))} / ${esc(U.dist(P.nm))}` : ` · <span class="chip warn">${esc(t('Off route ({d})', {d: U.dist(now.off)}))}</span>`)
    + (ground != null ? ` · ${esc(t('Above ground'))} <b${warn(ground) ? ' style="color:var(--bad)"' : ''}>${esc(U.alt(st.alt - ground))}</b>` : '')
    + (hiAhead != null ? ` · ${esc(t('Terrain next {n}', {n: U.dist(PROF_AHEAD_NM)}))} <b${warn(hiAhead) ? ' style="color:var(--bad)"' : ''}>${esc(U.alt(hiAhead))}</b>` : '')
    + (leg && leg.safe != null ? ` · ${esc(t('Safe'))} <b${st.alt < leg.safe && !st.on_ground ? ' style="color:var(--warn)"' : ''}>${esc(U.alt(leg.safe))}</b>` : '');
}

function profNearest(d) {   // index of the sample closest to distance d
  const pts = S.prof.pts;
  let best = 0;
  for (let i = 1; i < pts.length; i++) if (Math.abs(pts[i][0] - d) < Math.abs(pts[best][0] - d)) best = i;
  return best;
}

function profCursor(root, i) {   // show sample i on the drawing (i null: hide)
  const c = root && $('.profbox .pc', root);
  root._cur = i;
  if (!c || !root._x) return;
  if (i == null) { c.style.display = 'none'; profInfo(root, null); return; }
  const cx = root._x(S.prof.pts[i][0]);
  c.setAttribute('x1', cx); c.setAttribute('x2', cx); c.style.display = '';
  profInfo(root, S.prof.pts[i]);
}

function profInfo(root, p) {
  const P = S.prof, el = $('.profinfo', root);
  if (!el) return;
  if (p) {
    const here = (P.asp || []).filter(a => a.d0 <= p[0] && p[0] <= a.d1);
    const leg = P.legs.find(l => l.d0 <= p[0] && p[0] <= l.d1);
    el.innerHTML = `${esc(U.dist(p[0], 1))} · ${esc(t('Terrain'))} <b>${esc(U.alt(p[1]))}</b> · ${esc(t('Plan'))} <b>${esc(U.alt(p[2]))}</b>`
      + (p[1] != null && p[2] != null ? ` · ${esc(t('Clearance'))} <b>${esc(U.alt(p[2] - p[1]))}</b>` : '')
      + (leg && leg.safe != null ? ` · ${esc(t('Safe'))} <b>${esc(U.alt(leg.safe))}</b>` : '')
      + (here.length ? '<div class="profasp">' + here.map(a => `<span style="color:${profAspStyle(a)[0]}">${esc(a.kind)}</span> ${esc(a.name)}
          <span class="mono">${esc(a.lo || '?')} – ${esc(a.hi || '?')}</span>`).join(' · ') + '</div>' : '');
    return;
  }
  const hi = Math.max(...P.legs.map(l => l.max == null ? -1e9 : l.max)), g = P.perf || {defaults: []};
  const climb = t('Climb {v} ft/min', {v: g.climb_fpm}) + ' @ ' + U.spd(g.climb_kt);
  const desc = g.descent_fpm ? t('descent {v} ft/min', {v: g.descent_fpm}) + ' @ ' + U.spd(g.descent_kt) : t('descent 3°');
  el.innerHTML = [!P.terrain ? esc(t('No terrain source: switch one on in the configuration (Terrain).')) : '',
    hi > -1e9 ? `${esc(t('Highest terrain'))} <b>${esc(U.alt(hi))}</b>` : '',
    P.legs.some(l => l.safe != null) ? `<span class="psafe">- -</span> ${esc(t('Safe level ({n} each side + {m})', {n: U.dist(P.corridor), m: U.alt(P.margin)}))}` : '',
    P.low.length ? `<span style="color:var(--bad)">${esc(t('Less than {m} above the terrain', {m: U.alt(P.margin)}))}</span>` : '',
    esc(climb + ', ' + desc) + (g.defaults.length ? ` <span class="chip warn" title="${esc(t('Set climb and descent in the aircraft profile (configuration → Content).'))}">${esc(t('generic'))}</span>` : ''),
    esc(t('Tap the profile for the values at a point.'))].filter(Boolean).join(' · ');
}

window.addEventListener('resize', () => {
  $$('.profroot').forEach(root => {
    const box = $('.profbox', root);
    if (box && S.prof && root._x && Math.abs(box.clientWidth - (+box.dataset.w || 0)) > 20) profDraw(root);
  });
});
