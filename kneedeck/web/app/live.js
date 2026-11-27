/* LIVE link (module "live", P4a): aircraft state from the server as Server-Sent Events.
   Top bar: GS / altitude / heading. Map: aircraft symbol, trail, follow mode. */
'use strict';

const LV = {es: null, st: null, last: 0, trail: [], src: null, mk: null, line: null};
S.map.follow = S.map.follow !== false;

function liveStart() {
  if (!mod('live') || LV.es || !window.EventSource) return;
  LV.es = new EventSource('/api/live/stream');
  LV.es.onmessage = e => {
    let st = null;
    try { st = JSON.parse(e.data); } catch (err) { return; }
    LV.last = Date.now();
    liveSet(st);
  };
  setInterval(() => { if (LV.st && Date.now() - LV.last > 25000) liveSet(null); }, 5000);   // connection lost
}
function liveSet(st) {
  if (st && LV.st && (st.src !== LV.src || liveJump(LV.st, st))) LV.trail = [];   // new source or a jump: new trail
  LV.st = st;
  if (st) {
    LV.src = st.src;
    const p = LV.trail[LV.trail.length - 1];
    if (!p || p[0] !== st.lat || p[1] !== st.lon) LV.trail.push([st.lat, st.lon]);
    if (LV.trail.length > 1500) LV.trail.splice(0, LV.trail.length - 1500);
  }
  liveBar();
  liveMap();
  profLive();
}
function liveJump(a, b) { return Math.abs(a.lat - b.lat) > 1 || Math.abs(a.lon - b.lon) > 1; }   // ~60 nm between two updates

function liveBar() {
  const el = $('#live');
  if (!el) return;
  const st = LV.st;
  el.hidden = !st;
  if (!st) return;
  el.className = 'live' + (st.src === 'replay' ? ' replay' : '');
  el.innerHTML = `<span class="dot"></span>${st.src === 'replay' ? `<b>${esc(t('REPLAY'))}</b> ` : ''}` +
    `${esc(U.spd(st.gs))} · ${esc(U.alt(st.alt))} · ${String(Math.round(st.hdg || 0)).padStart(3, '0')}°` +
    (st.on_ground ? ` · <span class="mut">${esc(t('on ground'))}</span>` : '');
}

function liveIcon(hdg) {
  const c = darkMap() ? '#ffd166' : '#d63384';
  return L.divIcon({className: 'lv-ac', iconSize: [36, 36], iconAnchor: [18, 18],
    html: `<svg viewBox="-18 -18 36 36" width="36" height="36" style="transform:rotate(${Math.round(hdg || 0)}deg)">
      <path d="M0-16 L3-5 L15 2 L15 5 L3 2 L2 11 L6 14 L6 16 L0 14.5 L-6 16 L-6 14 L-2 11 L-3 2 L-15 5 L-15 2 L-3-5 Z"
        fill="${c}" stroke="#000" stroke-width="1.2" stroke-linejoin="round"/></svg>`});
}
function liveMap() {
  if (!M.map) { LV.mk = LV.line = null; return; }
  const st = LV.st;
  if (!st) {
    if (LV.mk) { M.map.removeLayer(LV.mk); LV.mk = null; }
    if (LV.line) { M.map.removeLayer(LV.line); LV.line = null; }
    liveFollowBtn();
    return;
  }
  const ll = [st.lat, st.lon];
  if (!LV.line) LV.line = L.polyline(LV.trail, {color: darkMap() ? '#ffd166' : '#d63384', weight: 3, opacity: 0.7, interactive: false}).addTo(M.map);
  else LV.line.setLatLngs(LV.trail);
  if (!LV.mk) LV.mk = L.marker(ll, {icon: liveIcon(st.hdg), interactive: false, keyboard: false, zIndexOffset: 1000}).addTo(M.map);
  else {
    LV.mk.setLatLng(ll);
    const svg = LV.mk.getElement() && LV.mk.getElement().querySelector('svg');
    if (svg) svg.style.transform = `rotate(${Math.round(st.hdg || 0)}deg)`;
  }
  // follow: re-centre only when the aircraft leaves the middle of the screen (each move reloads the map objects)
  if (S.map.follow && !M.map.getBounds().pad(-0.3).contains(ll)) M.map.panTo(ll, {animate: false});
  liveFollowBtn();
}
// called by mapInit: the map was rebuilt
function liveMapAttach() {
  LV.mk = LV.line = null;
  if (!mod('live')) return;
  M.map.on('dragstart', () => { if (S.map.follow) { S.map.follow = false; mapSave(); liveFollowBtn(); } });
  if (LV.st && S.map.follow) M.map.setView([LV.st.lat, LV.st.lon], Math.max(M.map.getZoom(), 9), {animate: false});
  liveMap();
}
function liveFollowBtn() {
  const b = $('#mfollow');
  if (!b) return;
  b.hidden = !LV.st;
  b.className = 'btn small mfollow' + (S.map.follow ? ' pri' : '');
  b.textContent = '⌖ ' + t(S.map.follow ? 'Following' : 'Follow aircraft');
}
function liveClick(x) {
  if (x.id !== 'mfollow') return false;
  S.map.follow = !S.map.follow; mapSave();
  if (S.map.follow && LV.st && M.map) M.map.setView([LV.st.lat, LV.st.lon], Math.max(M.map.getZoom(), 9), {animate: false});
  liveFollowBtn();
  return true;
}
