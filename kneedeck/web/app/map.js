/* MAP view (Leaflet). Objects from the navdata sources, backgrounds through the server cache. */
'use strict';

const MAP_LAYERS = [['apt', 'Airports'], ['vor', 'VOR/DME'], ['ndb', 'NDB'], ['vfr', 'VFR points'], ['wpt', 'Waypoints'],
  ['atc', 'ATC sectors'], ['ctl', 'Class A–G'], ['sua', 'Restricted / danger'], ['ring', '10 nm rings'], ['route', 'Flight plan'],
  ['lay', 'Airport layout'], ['tour', 'Tour']];
const MAP_MINZ = {ring: 9, vor: 6, ndb: 7, vfr: 8, wpt: 10, atc: 5, ctl: 7, sua: 7, lay: 13};
S.map = Object.assign({layers: ['apt', 'vor', 'ndb', 'vfr', 'atc', 'route', 'lay', 'tour'], theme: 'dark', base: 'carto', panel: true}, store.get('map', {}));
// new layers: switched on for everyone once (P4c airport layout, then the tour)
if ((S.map.layV || 0) < 2) { ['lay', 'tour'].forEach(k => { if (!S.map.layers.includes(k)) S.map.layers.push(k); }); S.map.layV = 2; }
const M = {map: null, timer: null, asp: [], styles: null, layouts: {}};
function mapSave() { store.set('map', S.map); }
function loadLeaflet() {
  if (window.L) return Promise.resolve();
  return new Promise((ok, ko) => {
    const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = '/vendor/leaflet/leaflet.min.css';
    document.head.insertBefore(css, document.querySelector('link[rel=stylesheet]'));   // before app.css: ours must win
    window.L_DISABLE_3D = true;   // old PowerVR drivers corrupt/crash with Leaflet's translate3d layers
    const js = document.createElement('script'); js.src = '/vendor/leaflet/leaflet.min.js';
    js.onload = ok; js.onerror = () => ko(new Error(t('cannot load the map library')));
    document.head.appendChild(js);
  });
}
// which background style to use, given theme + preferred base and what the server offers
function mapStyle() {
  const st = M.styles || [], dark = S.map.theme === 'dark';
  const pick = base => st.find(s => s.id.startsWith(base) && s.dark === dark);
  return pick(S.map.base) || pick('osm') || st.find(s => s.dark === dark) || st[0] || null;
}
function mapPanel() {
  const on = k => S.map.layers.includes(k);
  const bases = [...new Set((M.styles || []).map(s => s.id.split('-')[0]))];
  return `<button class="btn small" data-mp="panel">${S.map.panel ? '✕' : '☰ ' + esc(t('Layers'))}</button>
    ${S.map.panel ? `<div class="mp-body">
      ${MAP_LAYERS.filter(([k]) => (k !== 'route' || plan()) && (k !== 'tour' || mod('tour'))).map(([k, txt]) => `<button class="tg ${on(k) ? 'on' : ''}" data-ml="${k}">${esc(t(txt))}${MAP_MINZ[k] ? `<small> z${MAP_MINZ[k]}+</small>` : ''}</button>`).join('')}
      <div class="mp-row"><span class="mut">${esc(t('Theme'))}</span>${['light', 'dark'].map(x => `<button class="tg ${S.map.theme === x ? 'on' : ''}" data-mt="${x}">${x === 'light' ? '☀ ' + esc(t('Light')) : '☾ ' + esc(t('Dark'))}</button>`).join('')}</div>
      ${bases.length > 1 ? `<div class="mp-row"><span class="mut">${esc(t('Background'))}</span>${bases.map(b => `<button class="tg ${S.map.base === b ? 'on' : ''}" data-mb="${b}">${b === 'osm' ? 'OpenStreetMap' : esc(b.toUpperCase())}</button>`).join('')}</div>` : ''}
      ${!(M.styles || []).length ? `<div class="mut" style="font-size:12px">${esc(t('No map background source is switched on (configuration → Map backgrounds).'))}</div>` : ''}
      <div class="mp-row"><button class="tg ${S.map.legend ? 'on' : ''}" data-mp="legend">${esc(t('Legend'))} ${S.map.legend ? '▾' : '▸'}</button></div>
      ${S.map.legend ? mapLegend() : ''}
      <div class="mut" style="font-size:12px">${esc(t('Tap an object for details · tap empty space for the airspaces there · hold for radial/DME'))}</div>
    </div>` : ''}`;
}
function mapLegend() {
  const svg = k => `<svg viewBox="0 0 18 18" width="16" height="16">${SYM_SVG[k]}</svg>`;
  const dot = (c, fill) => `<svg viewBox="0 0 18 18" width="14" height="14"><circle cx="9" cy="9" r="6" fill="${fill ? c : 'none'}" stroke="${c}" stroke-width="2"/></svg>`;
  const line = (c, dash, w, op) => `<svg viewBox="0 0 24 10" width="22" height="10"><line x1="1" y1="5" x2="23" y2="5" stroke="${c}" stroke-width="${w || 2.5}" ${dash ? `stroke-dasharray="${dash}"` : ''} ${op ? `stroke-opacity="${op}"` : ''}/></svg>`;
  const items = [[dot(APT_CTL, 1), t('Airport with tower')], [dot(APT_UNCTL, 1), t('Airport without tower')],
    [dot('#8b98a5'), t('Soft runway (hollow)')], [svg('VOR'), 'VOR'], [svg('VOR-DME'), 'VOR-DME'], [svg('DME'), 'DME'],
    [svg('VORTAC'), 'VORTAC / TACAN'], [svg('NDB'), 'NDB'], [svg('WPT'), t('Waypoint (IFR)')],
    [svg('VFR'), t('VFR reporting point')], [line(SYM_C.route, 0, 4), t('Active plan')],
    [line(SYM_C.nav, 0, 2.5), t('Class B')], [line('#c0457f', 0, 2.5), t('Class C')], [line(SYM_C.nav, '5 3', 2), t('Class D')],
    [line('#c0457f', 0, 5, 0.35), t('Class E')], [line('#f85149', 0, 2), t('Prohibited / restricted / danger')],
    [line('#22b8cf', '5 3', 1.5), t('ATC sector')], [line(SYM_C.flown, 0, 3), t('Tour: flown')], [line(SYM_C.next, 0, 4), t('Tour: next leg')]];
  return `<div class="mlegend">${items.map(([i, l]) => `<span><i>${i}</i>${esc(l)}</span>`).join('')}</div>
    <div class="mut" style="font-size:11px;margin-top:4px">${esc(t('VFR points: near the route and its airports from zoom 8, all of them from zoom 11.'))}</div>`;
}
function viewMap() {
  return `<div id="map" class="${S.map.theme}"></div><div id="mpanel" class="mpanel">${mapPanel()}</div>
    <button id="mfollow" class="btn small mfollow" hidden></button>
    ${mapProfHtml()}
    ${M.show ? showBar() : ''}
    <div id="mbusy" class="mbusy" hidden>${esc(t('Loading…'))}</div>`;
}
function mapTiles() {
  if (M.tiles) M.map.removeLayer(M.tiles);
  M.tiles = null;
  const s = mapStyle();
  $('#map').className = S.map.theme + (s && s.id.startsWith('carto') ? ' carto' : '');
  if (!s) return;
  M.tiles = L.tileLayer(`/tiles/${s.id}/{z}/{x}/{y}.png`, {maxZoom: 16, minZoom: 4,
    updateWhenIdle: true, updateWhenZooming: false, keepBuffer: 1, attribution: esc(s.attribution || '')}).addTo(M.map);
}
async function mapInit() {
  await loadLeaflet();
  if (!M.styles) M.styles = await api('/api/map/styles').catch(() => []);
  if ($('#mpanel')) $('#mpanel').innerHTML = mapPanel();
  if (M.map) { M.map.remove(); M.map = null; }
  // light for old tablets: one canvas, no animations; touch zoom is ours (mapPinch)
  M.map = L.map('map', {preferCanvas: true, renderer: L.canvas({padding: 0.1, tolerance: 6}), zoomControl: true, minZoom: 4,
                        touchZoom: false, zoomAnimation: false, fadeAnimation: false, markerZoomAnimation: false,
                        inertia: false, bounceAtZoomLimits: false, worldCopyJump: false});
  M.tiles = null; M.tour = null; mapTiles();
  M.lay = L.layerGroup().addTo(M.map);    // airport layouts (under everything else)
  M.vec = L.layerGroup().addTo(M.map);    // airspaces + routes (under the points)
  M.pts = L.layerGroup().addTo(M.map);
  const A = S.data && S.data.apts;
  const sb = M.show && M.show.fit && showBounds();
  const mp = $('#mpanel .mp-body') || (S.map.panel && $('#mpanel'));   // keep the shown route clear of the open layer panel
  if (sb) { M.map.fitBounds(sb, {paddingTopLeft: [50, 60], paddingBottomRight: [50 + (mp ? mp.offsetWidth : 0), 50], maxZoom: 12}); M.show.fit = false; }
  else if (S.map.view) M.map.setView(S.map.view.c, S.map.view.z);
  else if (A && A.dep.lat != null && A.arr.lat != null) M.map.fitBounds([[A.dep.lat, A.dep.lon], [A.arr.lat, A.arr.lon]], {padding: [60, 60]});
  else M.map.setView([45, 10], 6);
  M.map.on('movestart zoomstart', () => { clearTimeout(M.timer); if (M.ctl) M.ctl.abort(); });
  M.map.on('moveend', () => { S.map.view = {c: M.map.getCenter(), z: M.map.getZoom()}; mapSave(); clearTimeout(M.timer); M.timer = setTimeout(mapLoad, 400); });
  M.map.on('popupclose', () => { M.popClosed = Date.now(); });
  M.map.on('click', mapClickAirspace);
  M.map.on('contextmenu', e => mapRadial(e.latlng));   // right click on desktop
  mapPinch();
  liveMapAttach();
  M.profMk = null;
  if (S.map.prof && $('#mprof')) mapProfOpen();
  mapLoad();
}
// Pinch: while the fingers move, the whole map pane is scaled as ONE 2D-transformed element (cheap for old GPUs);
// on release the map jumps to the nearest whole zoom, keeping the point under the fingers where it is.
function mapPinch() {
  const box = M.map.getContainer(), pane = M.map.getPane('mapPane');
  let P = null;
  const pt = e => { const r = box.getBoundingClientRect(); return L.point(e.clientX - r.left, e.clientY - r.top); };
  const mid = e => pt(e.touches[0]).add(pt(e.touches[1])).divideBy(2);
  const dist = e => pt(e.touches[0]).distanceTo(pt(e.touches[1]));
  let lp = null;   // long press -> radial/DME
  box.addEventListener('touchstart', e => {
    clearTimeout(lp && lp.t); lp = null;
    if (e.touches.length === 1 && !e.target.closest('.leaflet-popup, .leaflet-control')) {
      const p0 = pt(e.touches[0]);
      lp = {p0, t: setTimeout(() => { if (lp) mapRadial(M.map.containerPointToLatLng(lp.p0)); lp = null; }, 650)};
    }
    if (e.touches.length !== 2) return;
    e.preventDefault(); e.stopPropagation();
    M.map.dragging.disable();
    const f = mid(e);
    P = {d0: Math.max(10, dist(e)), f0: f, f: f, s: 1, z0: M.map.getZoom(), ll: M.map.containerPointToLatLng(f)};
    const off = L.DomUtil.getPosition(pane);
    pane.style.transformOrigin = `${f.x - off.x}px ${f.y - off.y}px`;
  }, {capture: true, passive: false});
  box.addEventListener('touchmove', e => {
    if (lp && pt(e.touches[0]).distanceTo(lp.p0) > 12) { clearTimeout(lp.t); lp = null; }
    if (!P || e.touches.length < 2) return;
    e.preventDefault(); e.stopPropagation();
    P.f = mid(e);
    const zmax = M.map.getMaxZoom(), zmin = M.map.getMinZoom();
    P.s = Math.min(2 ** (zmax - P.z0), Math.max(2 ** (zmin - P.z0), dist(e) / P.d0));
    pane.style.transform = `translate(${P.f.x - P.f0.x}px,${P.f.y - P.f0.y}px) scale(${P.s})`;
  }, {capture: true, passive: false});
  const end = e => {
    if (lp) { clearTimeout(lp.t); lp = null; }
    if (!P || (e.touches && e.touches.length >= 2)) return;
    const p = P; P = null;
    pane.style.transform = ''; pane.style.transformOrigin = '';
    M.map.dragging.enable();
    const z = Math.round(p.z0 + Math.log2(p.s));
    const c = M.map.project(p.ll, z).subtract(p.f).add(M.map.getSize().divideBy(2));
    M.map.setView(M.map.unproject(c, z), z, {animate: false});
  };
  box.addEventListener('touchend', end, {capture: true});
  box.addEventListener('touchcancel', end, {capture: true});
}
function mapBusy(on) { const b = $('#mbusy'); if (b) b.hidden = !on; }
function mapPopup(ll, html) { L.popup({maxWidth: 320}).setLatLng(ll).setContent(html).openOn(M.map); }
const darkMap = () => S.map.theme === 'dark';

// ---- chart symbology (ICAO Annex 4 / FAA chart conventions, as in Little Navmap) --------------------------------
const SYM_C = {nav: '#3d8bff', ndb: '#a8325e', wpt: '#7fa7c9', vfr: '#c0457f', route: '#ff2bd6',
               flown: '#3fb950', next: '#22d3ee', todo: () => darkMap() ? '#ffffffb0' : '#555'};
const HEX = '9,2 15,5.5 15,12.5 9,16 3,12.5 3,5.5';
const SYM_SVG = {
  'VOR': `<polygon points="${HEX}" fill="none" stroke="${SYM_C.nav}" stroke-width="1.8"/><circle cx="9" cy="9" r="1.4" fill="${SYM_C.nav}"/>`,
  'VOR-DME': `<rect x="1.5" y="1.5" width="15" height="15" fill="none" stroke="${SYM_C.nav}" stroke-width="1.4"/><polygon points="${HEX}" fill="none" stroke="${SYM_C.nav}" stroke-width="1.6"/><circle cx="9" cy="9" r="1.3" fill="${SYM_C.nav}"/>`,
  'DME': `<rect x="3" y="3" width="12" height="12" fill="none" stroke="${SYM_C.nav}" stroke-width="1.8"/><circle cx="9" cy="9" r="1.3" fill="${SYM_C.nav}"/>`,
  'VORTAC': `<polygon points="${HEX}" fill="none" stroke="${SYM_C.nav}" stroke-width="1.6"/><path d="M9 2 L9 0 M15 12.5 L17 13.6 M3 12.5 L1 13.6" stroke="${SYM_C.nav}" stroke-width="3"/><circle cx="9" cy="9" r="1.3" fill="${SYM_C.nav}"/>`,
  'TACAN': `<polygon points="${HEX}" fill="none" stroke="${SYM_C.nav}" stroke-width="1.2" stroke-dasharray="2 1.5"/><path d="M9 2 L9 0 M15 12.5 L17 13.6 M3 12.5 L1 13.6" stroke="${SYM_C.nav}" stroke-width="3"/>`,
  'NDB': `<circle cx="9" cy="9" r="7" fill="none" stroke="${SYM_C.ndb}" stroke-width="2" stroke-dasharray="1.2 1.8"/><circle cx="9" cy="9" r="3.5" fill="none" stroke="${SYM_C.ndb}" stroke-width="1.2" stroke-dasharray="1 1.5"/><circle cx="9" cy="9" r="1.5" fill="${SYM_C.ndb}"/>`,
  'WPT': `<polygon points="9,4 14,13 4,13" fill="none" stroke="${SYM_C.wpt}" stroke-width="1.6"/>`,
  'VFR': `<polygon points="9,3 15.5,14 2.5,14" fill="${SYM_C.vfr}" stroke="#000" stroke-opacity=".5" stroke-width=".8"/>`,
};
const SYM_ICON = {};
function symIcon(kind, size) {
  const k = kind + (size || 18);
  return SYM_ICON[k] || (SYM_ICON[k] = L.divIcon({className: 'msym', iconSize: [size || 18, size || 18], iconAnchor: [(size || 18) / 2, (size || 18) / 2],
    html: `<svg viewBox="0 0 18 18" width="${size || 18}" height="${size || 18}">${SYM_SVG[kind] || SYM_SVG.VOR}</svg>`}));
}
// airspace classes (FAA colours: B blue, C magenta, D blue dashed, E magenta faded) and special use (P / R / D red)
function aspStyle(a, z) {
  if (a.group === 'atc') return {color: '#22b8cf', weight: 1.5, dashArray: '6 5', fill: false};
  if (a.group === 'ctl') return ({
    CA: {color: '#1f4fb8', weight: 1, fill: false}, CB: {color: SYM_C.nav, weight: 2.5, fill: false},
    CC: {color: '#c0457f', weight: 2.5, fill: false}, CD: {color: SYM_C.nav, weight: 1.8, dashArray: '7 5', fill: false},
    CE: {color: '#c0457f', weight: 5, opacity: 0.3, fill: false}}[a.type] || {color: '#8b98a5', weight: 1, dashArray: '2 4', fill: false});
  const red = ['P', 'R', 'D', 'DA'].includes(a.type);
  return {color: red ? '#f85149' : '#f0883e', weight: 1.2, dashArray: red ? null : '5 4', fill: z >= 10, fillOpacity: 0.06};
}
// VFR reporting points: near the active route / its airports from zoom 8, every one only from zoom 11 (less clutter)
const VFR_ALL_Z = 11, VFR_ROUTE_NM = 10, VFR_APT_NM = 15;
function nmTo(lat, lon, a, b) {          // distance in nm from a point to the segment a-b (flat earth: fine at these ranges)
  const k = Math.cos(lat * Math.PI / 180), px = lon * k, py = lat, ax = a.lon * k, ay = a.lat, bx = b.lon * k, by = b.lat;
  const dx = bx - ax, dy = by - ay, l = dx * dx + dy * dy, u = l ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / l)) : 0;
  return Math.hypot(px - ax - u * dx, py - ay - u * dy) * 60;
}
function vfrRelevant(w) {
  const p = plan();
  if (!p) return false;
  const apts = rolesOf(S.data).map(r => S.data.apts[r]).filter(a => a && a.lat != null);
  if (apts.some(a => nmTo(w.lat, w.lon, a, a) <= VFR_APT_NM)) return true;
  for (let i = 1; i < p.wpts.length; i++) if (nmTo(w.lat, w.lon, p.wpts[i - 1], p.wpts[i]) <= VFR_ROUTE_NM) return true;
  return false;
}
async function mapLoad() {
  if (!M.map) return;
  const b = M.map.getBounds(), z = M.map.getZoom();
  const want = S.map.layers.filter(k => !['route', 'ring', 'lay', 'tour'].includes(k));
  if (S.map.layers.includes('ring') && !want.includes('apt')) want.push('apt');
  const q = `/api/map?bbox=${b.getSouth().toFixed(3)},${b.getWest().toFixed(3)},${b.getNorth().toFixed(3)},${b.getEast().toFixed(3)}&z=${z}&layers=${want.join(',')}`;
  if (M.ctl) M.ctl.abort();                  // a newer view replaces the request still in flight
  const ctl = M.ctl = new AbortController(), seq = M.seq = (M.seq || 0) + 1;
  mapBusy(true);
  const d = await api(q, {signal: ctl.signal}).catch(e => { if (e.name !== 'AbortError') toast(t('Map') + ': ' + e.message, true); return null; });
  if (d && mod('tour') && S.map.layers.includes('tour') && !M.tour) M.tour = await api('/api/tour/map').catch(() => []);
  if (seq === M.seq) mapBusy(false);
  if (!d || !M.map || seq !== M.seq) return;
  mapDraw(d, z);
}
function mapDraw(d, z) {
  M.vec.clearLayers(); M.pts.clearLayers(); M.asp = d.asp || [];
  layDraw(d, z);
  M.asp.forEach(a => L.polygon(a.pts, Object.assign({interactive: false, smoothFactor: 1.5}, aspStyle(a, z))).addTo(M.vec));
  if (d.capped) toast(t('Too many airspaces here: zoom in to see them all'));
  if (S.map.layers.includes('ring')) {   // 10 nm = 18 520 m around the airports
    const ringC = darkMap() ? '#ffd166' : '#b7791f';
    const legApts = rolesOf(S.data).map(r => S.data.apts[r]).filter(a => a.lat != null);
    legApts.forEach(a => L.circle([a.lat, a.lon], {radius: 18520, color: ringC, weight: 2, fill: false, interactive: false}).addTo(M.vec));
    if (z >= 9) (d.apt || []).filter(a => !legApts.some(x => x.icao === a.id))
      .forEach(a => L.circle([a.lat, a.lon], {radius: 18520, color: ringC, weight: 1, opacity: 0.6, dashArray: '4 6', fill: false, interactive: false}).addTo(M.vec));
  }
  if (S.map.layers.includes('tour') && M.tour && mod('tour') && !M.show) {   // hidden while a plan/leg is shown   // the tour's legs, as in the old EFB
    const C = {flown: SYM_C.flown, next: SYM_C.next, todo: SYM_C.todo()};
    M.tour.forEach(l => L.polyline(l.pts, {color: C[l.st], weight: l.st === 'next' ? 5 : 2.5, bubblingMouseEvents: false})
      .bindPopup(pp(l.dep + ' → ' + l.arr, t('Leg {n}', {n: l.n}), {flown: 'ok', next: 'acc', todo: ''}[l.st],
        t({flown: 'Flown', next: 'Next leg', todo: 'To fly'}[l.st]), [],
        `<button class="btn small" data-show="leg:${esc(l.n)}">◈ ${esc(t('View on the map'))}</button> ` +
        `<button class="btn small ${l.st === 'flown' ? '' : 'pri'}" data-tfly="${esc(l.n)}">${esc(t('Fly this leg'))} →</button>`)).addTo(M.vec));
  }
  const p = plan();
  if (p && !M.show && S.map.layers.includes('route')) {   // a shown plan/leg replaces the active route
    L.polyline(p.wpts.map(w => [w.lat, w.lon]), {color: SYM_C.route, weight: 4, bubblingMouseEvents: false})
      .on('click', e => mapRouteTap(e.latlng)).addTo(M.vec);   // the "magenta line"; a tap shows that point on the profile
    p.wpts.forEach(w => L.circleMarker([w.lat, w.lon], {radius: 5, color: SYM_C.route, fillColor: '#fff', fillOpacity: 1, weight: 2, bubblingMouseEvents: false})
      .bindTooltip(esc(w.id), {permanent: z >= 7 && p.wpts.length <= 40, direction: 'right', className: 'mlbl'})
      .bindPopup(pp(w.id, t('Flight plan'), 'acc', w.comment || w.name, [[t('Altitude'), w.alt ? U.alt(w.alt) : ''], ['MC', w.crs ? w.crs + '°' : ''],
        [t('Leg'), w.dist ? U.dist(w.dist) : ''], [t('Total'), w.total ? U.dist(w.total) : '']])).addTo(M.pts));
  }
  if (M.show) {   // "View on the map": a plan, a tour leg or a logbook flight, over everything else
    const s = M.show, on = showOn(), tracks = s.tracks.filter(tr => on[tr.src]);
    tracks.forEach(tr => L.polyline(tr.pts, {color: SHOW_C[tr.src], weight: 4, opacity: 0.95, interactive: false}).addTo(M.vec));
    if (on.plan && s.wpts.length >= 2) L.polyline(s.wpts.map(w => [w.lat, w.lon]), {color: SHOW_C.plan, weight: 3, dashArray: tracks.length ? '6 6' : null, interactive: false}).addTo(M.vec);
    if (on.plan) s.wpts.forEach(w => L.circleMarker([w.lat, w.lon], {radius: 5, color: '#00b7ff', fillColor: '#fff', fillOpacity: 1, weight: 2, interactive: false})
      .bindTooltip(esc(w.id), {permanent: s.wpts.length <= 40, direction: 'right', className: 'mlbl'}).addTo(M.pts));
  }
  const cap = {};   // max permanent labels per type
  const lbl = (m, text, show, type, max) => {
    if (!show || (cap[type] = (cap[type] || 0) + 1) > max) return m.bindTooltip(esc(text), {direction: 'right', className: 'mlbl'});
    return m.bindTooltip(esc(text), {permanent: true, direction: 'right', className: 'mlbl'});
  };
  // VFR reporting points: filled magenta triangles; IFR waypoints: open triangles. VFR points far from the route only close up
  (d.wpt || []).filter(w => w.type !== 'VFR' || z >= VFR_ALL_Z || vfrRelevant(w))
    .forEach(w => lbl(L.marker([w.lat, w.lon], {icon: symIcon(w.type === 'VFR' ? 'VFR' : 'WPT', w.type === 'VFR' ? 14 : 12), bubblingMouseEvents: false}),
      w.id, w.type === 'VFR' && z >= VFR_ALL_Z, 'wpt', 30)
    .bindPopup(pp(w.id, w.type === 'VFR' ? t('VFR point') : 'Waypoint', w.type === 'VFR' ? 'bad' : '', w.name,
      [[t('Position'), `<span class="mono">${w.lat.toFixed(4)}, ${w.lon.toFixed(4)}</span>`]])).addTo(M.pts));
  (d.ndb || []).forEach(n => lbl(L.marker([n.lat, n.lon], {icon: symIcon('NDB'), bubblingMouseEvents: false}), n.id, z >= 10, 'ndb', 20)
    .bindPopup(pp(n.id, 'NDB', 'warn', n.name, [[t('Frequency'), fq(n.freq, 'kHz')]])).addTo(M.pts));
  (d.vor || []).forEach(v => lbl(L.marker([v.lat, v.lon], {icon: symIcon(v.kind), bubblingMouseEvents: false}), v.id, z >= 8, 'vor', 30)
    .bindPopup(pp(v.id, v.kind, 'ok', v.name, [[t('Frequency'), fq(v.freq, 'MHz')]])).addTo(M.pts));
  (S.map.layers.includes('apt') ? d.apt || [] : []).forEach(a => lbl(L.circleMarker([a.lat, a.lon], {radius: a.rwy >= 8000 ? 7 : 5, color: a.twr ? APT_CTL : APT_UNCTL, fillColor: a.twr ? APT_CTL : APT_UNCTL,
      fillOpacity: a.hard ? 0.85 : 0.1, weight: a.hard ? 1 : 2, bubblingMouseEvents: false}), a.id, z >= 8 || a.rwy >= 8000, 'apt', 40)
    .bindPopup(pp(a.id, a.twr ? t('Airport') + ' · TWR' : t('Airport') + ' · ' + t('uncontrolled'), a.twr ? 'ctl' : 'unctl', a.name, [[t('Elevation'), U.alt(a.elev)],
        [t('Longest RWY'), U.alt(a.rwy) + (a.hard ? '' : ` <span class="chip warn">${esc(t('soft'))}</span>`)],
        ['TWR', a.twr ? fq(a.twr) : ''], ['ATIS', a.atis ? fq(a.atis) : '']],
      `<a class="btn small pri" href="#/search/apt/${esc(a.id)}">${esc(t('Open airport'))} →</a>`)).addTo(M.pts));
}
// popup in the app's own style: big code + type chip, label/value rows, app buttons
function pp(code, chip, chipCls, sub, rows, actions) {
  return `<div class="pp"><div class="pp-h"><b class="pp-id">${esc(code)}</b>${chip ? `<span class="chip ${chipCls || ''}">${esc(chip)}</span>` : ''}</div>
    ${sub ? `<div class="pp-sub">${esc(sub)}</div>` : ''}
    ${rows.filter(r => r && r[1] !== '' && r[1] != null).map(([k, v]) => `<div class="kv"><span class="k">${esc(k)}</span><span>${v}</span></div>`).join('')}
    ${actions ? `<div class="pp-act">${actions}</div>` : ''}</div>`;
}
function inPoly(lat, lon, pts) {
  let ins = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [yi, xi] = pts[i], [yj, xj] = pts[j];
    if ((yi > lat) !== (yj > lat) && lon < (xj - xi) * (lat - yi) / ((yj - yi) || 1e-12) + xi) ins = !ins;
  }
  return ins;
}
function mapClickAirspace(e) {   // airspaces overlap: list all those under the tap
  if (Date.now() - (M.popClosed || 0) < 400) return;   // this tap just closed a popup: don't open another one
  const hit = M.asp.filter(a => inPoly(e.latlng.lat, e.latlng.lng, a.pts));
  if (!hit.length) return;
  const order = {sua: 0, ctl: 1, atc: 2};
  hit.sort((a, b) => order[a.group] - order[b.group]);
  const cls = {sua: 'bad', ctl: 'acc', atc: 'ok'};
  mapPopup(e.latlng, `<div class="pp"><div class="pp-h"><b class="pp-id pp-t">${esc(t('Airspaces here'))}</b><span class="chip">${hit.length}</span></div>
    ${hit.slice(0, 8).map(a => `<div class="pp-asp"><div class="pp-h2"><span class="chip ${cls[a.group]}">${esc(a.kind)}</span><b>${esc(a.name)}</b></div>
      <div class="kv"><span class="k">${esc(t('Limits'))}</span><span class="mono">${esc(a.lo || '?')} – ${esc(a.hi || '?')}</span></div>
      ${a.freq ? `<div class="kv"><span class="k">${esc(a.com || 'Freq')}</span><span>${fq(a.freq)}</span></div>` : ''}</div>`).join('')}</div>`);
}
function mapPanelClick(tg) {
  if (tg.dataset.mp === 'prof') return mapProfToggle(!S.map.prof);
  if (tg.dataset.mp === 'legend') { S.map.legend = !S.map.legend; mapSave(); $('#mpanel').innerHTML = mapPanel(); return; }
  if (tg.dataset.mp) { S.map.panel = !S.map.panel; mapSave(); $('#mpanel').innerHTML = mapPanel(); return; }
  if (tg.dataset.ml) { const k = tg.dataset.ml, i = S.map.layers.indexOf(k); if (i >= 0) S.map.layers.splice(i, 1); else S.map.layers.push(k); }
  if (tg.dataset.mt) { S.map.theme = tg.dataset.mt; mapTiles(); }
  if (tg.dataset.mb) { S.map.base = tg.dataset.mb; mapTiles(); }
  mapSave(); $('#mpanel').innerHTML = mapPanel(); mapLoad();
}
async function mapRadial(ll) {
  mapPopup(ll, `<div class="pp"><div class="pp-sub">${esc(t('Computing…'))}</div></div>`);
  const dest = plan() ? plan().arr : '';
  const r = await api(`/api/radial?lat=${ll.lat.toFixed(5)}&lon=${ll.lng.toFixed(5)}&dest=${encodeURIComponent(dest)}`).catch(e => ({error: e.message}));
  mapPopup(ll, `<div class="pp"><div class="pp-h"><b class="pp-id pp-t">${esc(t('Radial / DME'))}</b><span class="chip acc">T2</span></div>${radialHtml(r)}</div>`);
}

// ------------------------------------------------------------ airport layout (AMDB data from amdbgen, P4c)
function layColors() {
  return darkMap()
    ? {rwy: '#59616b', rwyL: '#aab4be', twy: '#363c44', apron: '#2b3037', bldg: '#4a4258', guide: '#e3b341', hold: '#f85149'}
    : {rwy: '#7d8590', rwyL: '#3a4048', twy: '#b9c0c8', apron: '#d3d8de', bldg: '#b7a9c9', guide: '#b7791f', hold: '#d1242f'};
}
function layDraw(d, z) {
  M.lay.clearLayers();
  if (!S.map.layers.includes('lay') || z < MAP_MINZ.lay) return;
  const view = M.map.getBounds().pad(0.2);
  const codes = new Set((d.apt || []).map(a => a.id));
  rolesOf(S.data).map(r => S.data.apts[r]).filter(a => a.lat != null && view.contains([a.lat, a.lon])).forEach(a => codes.add(a.icao));
  [...codes].slice(0, 6).forEach(code => {
    const lay = M.layouts[code];
    if (lay === null) return;                                    // known: no AMDB data for this airport (or loading)
    if (lay) return layOne(lay, z);
    M.layouts[code] = null;                                      // ask only once
    api('/api/layout/' + encodeURIComponent(code)).then(x => {
      M.layouts[code] = x;
      if (M.map && M.map.getZoom() >= MAP_MINZ.lay && S.map.layers.includes('lay')) layOne(x, M.map.getZoom());
    }).catch(() => {});
  });
}
function layOne(lay, z) {
  const C = layColors(), g = M.lay, ni = {interactive: false};
  const poly = (list, fill, line, w) => list.forEach(f => L.polygon(f.p, Object.assign({color: line || fill, weight: w || 0.5, fillColor: fill, fillOpacity: 1}, ni)).addTo(g));
  poly(lay.apron, C.apron); poly(lay.twy, C.twy); poly(lay.bldg, C.bldg); poly(lay.rwy, C.rwy, C.rwyL, 1);
  if (z >= 14) lay.guide.forEach(f => L.polyline(f.p, Object.assign({color: C.guide, weight: 1, opacity: 0.8}, ni)).addTo(g));
  lay.hold.forEach(f => L.polyline(f.p, Object.assign({color: C.hold, weight: 3}, ni)).addTo(g));
  const label = (p, text, cls) => L.marker(p, {interactive: false, keyboard: false,
    icon: L.divIcon({className: 'lay-lbl ' + cls, html: esc(text), iconSize: null})}).addTo(g);
  if (z >= 15) {   // taxiway names: once per name, on its longest guidance segment
    const best = {};
    lay.guide.forEach(f => { if (f.n && (!best[f.n] || f.p.length > best[f.n].p.length)) best[f.n] = f; });
    Object.values(best).forEach(f => label(f.p[Math.floor(f.p.length / 2)], f.n, 'twy'));
  }
  if (z >= 14) lay.thr.forEach(f => label(f.p, f.n, 'thr'));
  if (z >= 16) lay.stand.forEach(f => label(f.p, f.n, 'std'));
}
const SHOW_C = {plan: '#00b7ff', lnm: '#ffd400', kd: '#3fb950'};
const SHOW_L = {plan: 'Plan', lnm: 'LNM', kd: 'Kneedeck'};
function showOn() { return Object.assign({plan: true, lnm: true, kd: true}, S.map.showOn); }
function showBar() {   // title (tap: close) + one switch per source the shown item has
  const s = M.show, on = showOn();
  const have = [s.wpts.length ? 'plan' : null, ...['lnm', 'kd'].filter(k => s.tracks.some(tr => tr.src === k))].filter(Boolean);
  return `<div id="mshowbar" class="mshow"><button id="mshow" class="btn small pri">${esc(s.title)} ✕</button>
    ${have.length > 1 ? have.map(k => `<button class="tg ${on[k] ? 'on' : ''}" data-msrc="${k}"><span class="swatch" style="background:${SHOW_C[k]}"></span>${esc(t(SHOW_L[k]))}</button>`).join('') : ''}</div>`;
}
function showBounds() {
  const pts = [...M.show.wpts.map(w => [w.lat, w.lon]), ...M.show.tracks.flatMap(tr => tr.pts)];
  return pts.length ? L.latLngBounds(pts) : null;
}
async function mapShowClick(x) {   // [data-show="plan:<id>" | "leg:<n>" | "lb:<id>"], and the close button on the map
  if (x.id === 'mshow') { M.show = null; $('#mshowbar').remove(); mapLoad(); return true; }
  if (x.dataset.msrc) {
    S.map.showOn = Object.assign(showOn(), {[x.dataset.msrc]: !showOn()[x.dataset.msrc]}); mapSave();
    $('#mshowbar').outerHTML = showBar(); mapLoad();
    return true;
  }
  if (!x.dataset.show) return false;
  const [kind, id] = [x.dataset.show.slice(0, x.dataset.show.indexOf(':')), x.dataset.show.slice(x.dataset.show.indexOf(':') + 1)];
  let s;
  try {
    if (kind === 'plan') {
      const p = await api('/api/plans/' + id.split('/').map(encodeURIComponent).join('/'));
      s = {title: p.wpts.length ? p.wpts[0].id + ' → ' + p.wpts[p.wpts.length - 1].id : id, wpts: p.wpts, tracks: []};
    } else if (kind === 'fl') s = await api('/api/flights/track?key=' + encodeURIComponent(id));
    else if (kind === 'leg') s = await api('/api/tour/leg/' + encodeURIComponent(id) + '/show' + (x.dataset.tour ? '?tour=' + encodeURIComponent(x.dataset.tour) : ''));
    else {
      const f = await api('/api/logbook/' + encodeURIComponent(id));
      s = {title: (f.dep || '?') + ' → ' + (f.arr || '?'), wpts: [], tracks: [{label: f.takeoff || f.block_off, src: 'kd', pts: f.track.map(q => [q[1], q[2]])}]};
    }
  } catch (e) { toast(e.message, true); return true; }
  if (!s.wpts.length && !s.tracks.length) { toast(t('Nothing to show on the map'), true); return true; }
  M.show = Object.assign(s, {fit: true}); S.map.follow = false; mapSave();
  if (location.hash === '#/map') render(); else location.hash = '#/map';
  return true;
}
function aptMap(x) {
  if (!x.dataset.aptmap) return false;
  const [lat, lon] = x.dataset.aptmap.split(',').map(Number);
  S.map.view = {c: {lat, lng: lon}, z: 15}; S.map.follow = false; mapSave();
  location.hash = '#/map';
  return true;
}

// ------------------------------------------------------------ vertical profile drawer (DESIGN.md §10)
// The profile of the active plan at the bottom of the map. A tap on the profile marks that point on the route; a tap on
// the route moves the profile's cursor there.
function mapProfHtml() {
  if (!plan() || M.show) return '';
  return `<button class="btn small mprofbtn ${S.map.prof ? 'on' : ''}" data-mp="prof">${S.map.prof ? '✕' : '⛰'} ${esc(t('Profile'))}</button>
    <div id="mprof" class="mprof profroot" ${S.map.prof ? '' : 'hidden'}><div class="profbox"><div class="empty">${esc(t('Loading…'))}</div></div><div class="proflive" hidden></div><div class="profinfo mut"></div></div>`;
}
function mapProfToggle(open) {
  S.map.prof = open; mapSave();
  const d = $('#mprof'), b = $('.mprofbtn');
  if (!d) return;
  d.hidden = !open;
  $('#view').classList.toggle('profopen', open);
  b.classList.toggle('on', open);
  b.textContent = (open ? '✕ ' : '⛰ ') + t('Profile');
  if (open) mapProfOpen();
  else if (M.profMk) { M.map.removeLayer(M.profMk); M.profMk = null; }
}
function mapProfOpen() {
  $('#view').classList.add('profopen');
  profMount($('#mprof'), {height: 150, onPick: i => mapProfMark(i, true)});
}
function mapProfHeight() {   // the drawer grows with the live line: keep the buttons and the attribution above it
  const d = $('#mprof'), v = $('#view');
  if (d && v && !d.hidden) v.style.setProperty('--mprofh', d.offsetHeight + 'px');
}
function mapProfMark(i, pan) {   // sample i of the profile on the map
  if (!M.map || !S.prof || !S.prof.ll || !S.prof.ll[i]) return;
  const ll = S.prof.ll[i];
  if (!M.profMk) M.profMk = L.circleMarker(ll, {radius: 7, color: '#fff', weight: 3, fillColor: SYM_C.route, fillOpacity: 1, interactive: false}).addTo(M.map);
  else M.profMk.setLatLng(ll);
  if (pan && !M.map.getBounds().pad(-0.1).contains(ll)) M.map.panTo(ll, {animate: false});
}
async function mapRouteTap(ll) {
  if (!S.map.prof) mapProfToggle(true);
  try { await profLoad(); } catch (e) { return; }
  const P = S.prof;
  if (!P || !P.ll || !P.ll.length) return;
  const k = Math.cos(ll.lat * Math.PI / 180);
  let best = 0, bd = Infinity;
  P.ll.forEach((q, i) => {
    const d = (q[0] - ll.lat) ** 2 + ((q[1] - ll.lng) * k) ** 2;
    if (d < bd) { bd = d; best = i; }
  });
  const root = $('#mprof');
  if (root && root._x) profCursor(root, best); else if (root) root._cur = best;
  mapProfMark(best, false);
}
