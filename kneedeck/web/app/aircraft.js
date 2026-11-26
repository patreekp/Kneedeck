/* AIRCRAFT profile (P7c): the profile whose keywords appear in the aircraft name of the simulator or of the plan,
   or the one chosen by hand on this tablet. Used by the fuel tool, the kneeboard, the checklists and the runways. */
'use strict';

S.acs = [];
S.acsAt = 0;
async function acLoad() {
  try { S.acs = (await api('/api/aircraft')).profiles; S.acsAt = Date.now(); } catch (e) { /* keep the last list */ }
}
function acMatch(p, name) {
  const n = (name || '').toLowerCase();
  return !!n && (p.match || '').split(',').map(k => k.trim().toLowerCase()).filter(Boolean).some(k => n.includes(k));
}
function acAuto() {   // the simulator first (it is what is flying), then the plan
  for (const n of [LV.st && LV.st.aircraft, plan() && plan().aircraft]) {
    const p = S.acs.find(x => acMatch(x, n));
    if (p) return p;
  }
  return null;
}
function profile() {
  const pick = store.get('ac.pick', 'auto');
  if (pick !== 'auto') { const p = S.acs.find(x => x.id === pick); if (p) return p; }
  return acAuto();
}
function acPicker() {
  const pick = store.get('ac.pick', 'auto'), auto = acAuto();
  const sim = LV.st && LV.st.aircraft;
  return `<select id="acpick" class="acpick" title="${esc(sim ? t('Simulator: {a}', {a: sim}) : '')}">
    <option value="auto"${pick === 'auto' ? ' selected' : ''}>${esc(t('Auto'))}: ${esc(auto ? auto.name : t('no profile'))}</option>
    ${S.acs.map(p => `<option value="${esc(p.id)}"${pick === p.id ? ' selected' : ''}>${esc(p.name)}</option>`).join('')}</select>`;
}
// a runway too short for the profile (min_rwy in ft, runway length in ft)
function acShort(lenFt) { const p = profile(); return !!(p && p.min_rwy && lenFt && lenFt < p.min_rwy); }

document.addEventListener('change', e => {
  if (e.target.id !== 'acpick') return;
  store.set('ac.pick', e.target.value);
  render();
});
setInterval(() => { if (!document.hidden) acLoad(); }, 60000);   // profiles changed in /config
