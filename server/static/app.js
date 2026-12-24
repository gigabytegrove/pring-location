import { face, AVATAR_NAMES, PET_KEYS, PEOPLE_KEYS, TONE_KEYS, TONE_COLOR, PLACE_ICONS, SYMBOLS } from './family.js';
import { LIB_PEOPLE, LIB_PICTURES, LIB_SYMBOLS, LIB_PLACES } from './library.js';
const L = window.L;
const $ = (s, r = document) => r.querySelector(s);
const app = $('#app'), dlg = $('#dialog');

/* ---- small helpers ---- */
function h(tag, props = {}, ...kids) {
  const [name, ...cls] = tag.split('.');
  const el = document.createElement(name || 'div');
  if (cls.length) el.className = cls.join(' ');
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'style') for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x);
    else if (k in el && k !== 'list' && k !== 'form') el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter(x => x != null && x !== false));
  return el;
}
const COLORS = ['#1769C7', '#D6452F', '#1B7F4C', '#C2347A', '#A35200', '#6A4BC4', '#0E7C86', '#8A5A2B'];
const ICONS = {
  back: '<path d="M15 18l-6-6 6-6"/>', bell: '<path d="M6 9a6 6 0 1 1 12 0c0 5 2 6 2 7H4c0-1 2-2 2-7M10 20a2 2 0 0 0 4 0"/>',
  go: '<path d="M3 11l18-8-8 18-2-8z"/>', pin: '<path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
  people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-4 3-6 6.5-6s6 2 6.5 6M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14.5c2 .8 3.2 2.6 3.5 5.5"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>', plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>', clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>', move: '<path d="M6 17l5-5-5-5M13 17l5-5-5-5"/>',
  fit: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>', phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18h2"/>',
  camera: '<path d="M4 8h3.5L9 5.5h6L16.5 8H20v11H4z"/><circle cx="12" cy="13" r="3.5"/>', search: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/>', alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16.2v.1"/>', exit: '<path d="M13 4h6v16h-6M10 8l-4 4 4 4M6 12h9"/>', save: '<path d="M6 4h12v16l-6-4-6 4z"/>',
  home: '<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/>', smile: '<circle cx="12" cy="12" r="9"/><path d="M8.5 14c1.5 2.5 5.5 2.5 7 0M9 9.5v.1M15 9.5v.1"/>', check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', help: '<path d="M12 3l10 17.5H2z"/><path d="M12 10v4.5M12 17.5v.1"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>', key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8-8M16 7l3 3"/>', stop: '<circle cx="12" cy="12" r="3.5"/><circle cx="12" cy="12" r="8.5"/>',
};
function icon(name) { const t = document.createElement('template'); t.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`; return t.content.firstChild; }
/* These two take only drawings that ship with the app, never text from a person. */
function draw(svg, box, cls) { const t = document.createElement('template'); t.innerHTML = `<svg class="${cls}" viewBox="0 0 ${box} ${box}" aria-hidden="true">${svg}</svg>`; return t.content.firstChild; }
const placeIcon = key => LIB_PLACES[key] ? draw(LIB_PLACES[key][1], 256, 'glyph') : draw((PLACE_ICONS[key] || PLACE_ICONS.star)[1], 24, 'glyph');
const TONE_WORDS = ['light', 'medium-light', 'medium', 'medium-dark', 'dark'];
const ALL_PICTURES = Object.assign({}, ...Object.values(LIB_PICTURES));
function picture(name) {
  if (ALL_PICTURES[name]) return ALL_PICTURES[name][1];
  for (let t = 0; t < 5; t++) { const base = name.slice(0, -TONE_WORDS[t].length - 1); if (name === `${base}-${TONE_WORDS[t]}` && LIB_PEOPLE[base]) return LIB_PEOPLE[base][t + 1]; }
}
/* Inside the Android app this page comes from the phone itself, and the app fetches, saves and replays data for it. */
const native = window.pringNative, waiting = new Map();
let calls = 0;
if (native) native.onmessage = e => {
  const m = JSON.parse(e.data);
  if (m.id) { const w = waiting.get(m.id); waiting.delete(m.id); w?.(m); }
  else if (m.live) { S.live = true; receive(m.live); }
  else if (m.local) receive({ type: 'person', person: m.local });
  else if (m.online === false && S.live) { S.live = false; S.asOf = Date.now(); offline(); }
};
const askNative = (path, method, body) => new Promise(ok => { const id = ++calls; waiting.set(id, ok); native.postMessage(JSON.stringify({ id, path, method, body })); });
async function api(path, method = 'GET', body) {
  if (native) {
    const m = await askNative(path, method, body);
    if (m.error) throw new Error(m.error);
    return m.saved ? { ...m.data, saved: m.saved } : m.data;
  }
  let r;
  try {
    r = await fetch('/api/' + path, { method, headers: { 'X-Pring': '1', ...(body && { 'Content-Type': 'application/json' }) }, body: body && JSON.stringify(body) });
  } catch { throw new Error("Can't reach the server. Check your connection and try again."); }
  const d = await r.json().catch(() => ({}));
  if (r.ok) return d;
  if (r.status === 401 && S.me) { location.reload(); }
  let m = d.detail;
  if (Array.isArray(m)) m = m.map(e => `${e.loc.at(-1)}: ${e.msg}`).join('. ');
  throw new Error(m || `The server answered with an error (${r.status}).`);
}
let toastTimer;
function toast(t) { $('#toast').textContent = t; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('#toast').textContent = '', 5000); }
const run = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };

const now = () => Date.now() + S.skew;
const clock = ts => new Date(ts).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
const dayClock = ts => new Date(ts).toLocaleString([], { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
function span(ms) {
  const m = Math.max(0, Math.round(ms / 60000));
  if (m < 1) return 'under a minute';
  if (m < 60) return `${m} min`;
  const hr = Math.floor(m / 60);
  return hr < 48 ? `${hr} h ${m % 60} min` : `${Math.floor(hr / 24)} days ${hr % 24} h`;
}
/* While disconnected, times are measured from the last moment we know about, not from now. */
const ref = () => S.live || !S.asOf ? now() : S.asOf;
const ago = ts => { const s = (now() - ts) / 1000; return s < 5 ? 'just now' : s < 60 ? `${Math.round(s)} s ago` : `${span(s * 1000)} ago`; };
const imperial = () => S.config.units === 'imperial';
const speed = v => imperial() ? `${Math.round(v * 2.23694)} mph` : `${Math.round(v * 3.6)} km/h`;
const far = m => imperial() ? (m < 160 ? `${Math.round(m * 3.28084)} ft` : `${(m / 1609.34).toFixed(1)} mi`) : (m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`);
const localInput = ts => { const d = new Date(ts - new Date(ts).getTimezoneOffset() * 60000); return d.toISOString().slice(0, 16); };

/* ---- state ---- */
const S = { me: null, people: [], places: [], sos: [], config: {}, skew: 0, view: 'people', sel: null, hist: null, scrub: null, pings: {}, live: false, asOf: 0 };
const who = id => S.people.find(p => p.id === id);
const isStale = p => !p.local && (!p.last_seen || ref() - p.last_seen > S.config.offline_after_s * 1000);
function whereText(p) {
  if (!p.paired && !p.fix) return 'No phone connected';
  if (p.gps === 'no_permission') return "The app isn't allowed to use location";
  if (p.gps === 'off') return 'Location is turned off on their phone';
  if (!p.fix) return 'Waiting for a first location';
  if (!p.spot) return p.fix.speed > 1 ? `On the move at ${speed(p.fix.speed)}` : 'Away from saved places';
  const t = span((p.local ? now() : ref()) - p.spot.since);
  if (p.spot?.kind === 'place') return `${p.spot.name} for ${t}`;
  if (p.spot?.kind === 'stop') return `Stopped for ${t}`;
  const v = p.fix.speed > 1 && !isStale(p) ? ` at ${speed(p.fix.speed)}` : '';
  return `On the move${v}`;
}
const whereIcon = p => p.gps === 'off' || p.gps === 'no_permission' ? 'alert' : !p.fix ? 'phone' : p.spot?.kind === 'place' ? 'pin' : p.spot?.kind === 'stop' ? 'stop' : 'move';
const avatar = (p, cls = '') => h('.dot' + cls + (p.last_seen && isStale(p) ? '.stale' : ''), { style: { '--c': p.color }, 'aria-hidden': 'true' }, portrait(p));
/* A photo, a drawn face, a symbol, or initials. */
function portrait(p) {
  const [, kind, rest] = /^([a-z]+)-?(.*)$/.exec(p.avatar || '') || [];
  if (kind === 'photo') return h('img.face', { src: p.preview || `/api/people/${p.id}/photo/${rest}`, alt: '' });
  if (kind === 'pic' && picture(rest)) return h('span.picture', {}, draw(picture(rest), 32, 'art'));
  if (kind === 'sym' && LIB_SYMBOLS[rest]) return h('span.solid', {}, draw(LIB_SYMBOLS[rest][1], 256, 'glyph'));
  if (kind === 'sym' && SYMBOLS[rest]) return h('span.solid', {}, draw(SYMBOLS[rest][1], 24, 'glyph'));
  if (kind === 'initials') return h('span.solid', {}, initials(p.name));
  return draw(face(p.avatar), 64, 'face');
}
const initials = n => (n || '?').trim().split(/\s+/).map(w => [...w][0]).slice(0, 2).join('').toUpperCase();
const freshText = p => p.local ? 'Live from this phone' : !p.last_seen ? '' : !S.live && S.asOf ? `As of ${now() - p.last_seen < 72e6 ? clock(p.last_seen) : dayClock(p.last_seen)}` : isStale(p) ? `No signal, last seen ${ago(p.last_seen)}` : `Updated ${ago(p.last_seen)}`;

/* ---- live connection ---- */
let sock, retry = 1000;
function connect() {
  if (native) return native.postMessage(JSON.stringify({ watch: true }));
  sock = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/ws`);
  sock.onmessage = e => { const m = JSON.parse(e.data); receive(m); };
  sock.onclose = e => {
    if (S.live) S.asOf = Date.now();
    S.live = false; offline();
    if (e.code === 4401) return location.reload();
    setTimeout(connect, retry); retry = Math.min(retry * 2, 20000);
  };
}
function offline() { drawAlerts(); drawPins(); if (S.view === 'people') drawPanel(); if (S.view === 'person') drawHead(); }
function receive(m) {
  if (m.type === 'state') {
    const back = !S.live || S.redo; S.redo = false;
    const first = !S.people.length;
    Object.assign(S, { people: m.people, places: m.places, sos: m.sos, config: m.config, role: m.role || 'family', live: !m.saved });
    if (m.saved) { S.asOf = m.now; S.redo = true; } else S.skew = m.now - Date.now();
    if (back && !m.saved) tiles?.redraw();
    retry = 1000;
    if (S.sel && !who(S.sel)) go('people');
    drawPlaces(); drawPins(); drawAlerts();
    if (first) fitAll();
    if (['people', 'places', 'person'].includes(S.view)) drawPanel();
    if (S.view === 'person') loadHistory();
  } else if (m.type === 'person') {
    if (m.person.local) { // our own position, straight from this phone's GPS while the server is out of reach
      const old = who(m.person.id), f = m.person.fix, at = S.places.find(p => map.distance([p.lat, p.lon], [f.lat, f.lon]) <= p.radius);
      m.person.spot = at ? { kind: 'place', place_id: at.id, name: at.name, since: old?.spot?.place_id === at.id ? old.spot.since : now() } : null;
    }
    const i = S.people.findIndex(p => p.id === m.person.id);
    if (i < 0) S.people.push(m.person); else S.people[i] = m.person;
    drawPins();
    if (S.view === 'people' && !document.activeElement?.closest('.member')?.matches(':active')) drawPanel();
    if (S.sel === m.person.id && S.view === 'person') { drawHead(); follow(m.person); }
  } else if (m.type === 'ping_update') {
    const p = m.ping;
    if (S.pings[p.to_user] === undefined && p.from_user !== S.me.id) return;
    S.pings[p.to_user] = p; drawPins();
    if (p.answered && who(p.to_user)) toast(`${who(p.to_user).name} answered your ping`);
    if (S.view === 'people') drawPanel();
    if (S.sel === p.to_user) drawHead();
    setTimeout(() => { if (S.pings[p.to_user]?.id === p.id) { delete S.pings[p.to_user]; drawPins(); if (S.view === 'people') drawPanel(); if (S.sel === p.to_user && S.view === 'person') drawHead(); } }, p.answered ? 15000 : 60000);
  } else if (m.type === 'sos') {
    S.sos = S.sos.filter(s => s.id !== m.sos.id);
    if (!m.sos.ended) S.sos.push(m.sos); else toast(`${m.sos.name}'s call for help was ended by ${m.sos.ended_by}.`);
    drawAlerts(); drawPins();
  }
}

/* ---- map ---- */
let map, tiles, pins = {}, placeLayer, trail, ghost, halo, draft;
const phoneSize = matchMedia('(max-width:760px)');
/* The panel, sheet and time bar float over the map: keep what matters in the part you can see. */
function clear() {
  const m = $('#map').getBoundingClientRect(), p = $('.panel').getBoundingClientRect(), d = $('.shell > .ribbon')?.getBoundingClientRect();
  if (phoneSize.matches) return { paddingTopLeft: [40, 70], paddingBottomRight: [40, Math.min(m.bottom - p.top, m.height * .7) + 30] };
  return { paddingTopLeft: [Math.min(p.right - m.left, m.width * .6) + 50, 70], paddingBottomRight: [70, (d ? m.bottom - d.top : 0) + 50] };
}
const look = (at, zoom, animate = true) => map.fitBounds([at, at], { ...clear(), maxZoom: zoom, animate });
function visibleCenter() { const c = clear(), z = map.getSize(); return map.containerPointToLatLng([(c.paddingTopLeft[0] + z.x - c.paddingBottomRight[0]) / 2, (c.paddingTopLeft[1] + z.y - c.paddingBottomRight[1]) / 2]); }
function makeMap(el) {
  map = L.map(el, { zoomControl: false, maxZoom: 19 }).setView([39.5, -98.35], 4);
  tiles = L.tileLayer('/tiles/{z}/{x}/{y}.png', { maxZoom: 19, attribution: S.config.tile_attribution }).addTo(map);
  map.attributionControl.setPrefix(false).setPosition('topright');
  placeLayer = L.layerGroup().addTo(map); trail = L.layerGroup().addTo(map);
  new ResizeObserver(() => map.invalidateSize()).observe(el);
  const names = () => el.classList.toggle('far', map.getZoom() < 13);
  map.on('zoomend', () => { drawPins(); names(); }); names();
  map.on('click', e => { if (draft) { draft.at = e.latlng; drawDraft(); } });
}
function drawPins() {
  if (!map) return;
  const seen = new Set(), used = [];
  for (const p of S.people) {
    if (!p.fix) continue;
    seen.add(String(p.id));
    const help = S.sos.some(s => s.user_id === p.id), ringing = S.pings[p.id] && !S.pings[p.id].answered, stale = isStale(p);
    const heading = !stale && p.fix.speed > 1 && p.fix.bearing != null;
    const at = [p.fix.lat, p.fix.lon], px = map.latLngToLayerPoint(at);
    const crowd = used.filter(q => q.distanceTo(px) < 44).length; used.push(px); // side by side, never hidden
    const el = h('.pin' + (help ? '.help' : '') + (help || ringing ? '.rings' : '') + (S.sel === p.id ? '.chosen' : ''), { style: { '--c': p.color } },
      heading && h('.heading', { style: { rotate: `${Math.round(p.fix.bearing / 5) * 5}deg` } }), avatar(p), h('span.tag', {}, p.name));
    const mark = L.divIcon({ className: 'pinbox', html: el, iconSize: [58, 58], iconAnchor: [29 - crowd * 66, 29] });
    const key = el.outerHTML + crowd, old = pins[p.id];
    if (!old) pins[p.id] = L.marker(at, { icon: mark, title: p.name, alt: p.name, zIndexOffset: 500 }).addTo(map).on('click', () => go('person', p.id));
    else {
      if (old.key !== key) old.setIcon(mark);
      if (!old.getLatLng().equals(at)) { const m = old.getElement(); m?.classList.add('glide'); old.setLatLng(at); setTimeout(() => m?.classList.remove('glide'), 900); }
    }
    pins[p.id].key = key;
  }
  for (const id in pins) if (!seen.has(id)) { pins[id].remove(); delete pins[id]; }
  halo?.remove(); halo = null;
  const s = S.view === 'person' && who(S.sel);
  if (s?.fix?.acc > 10) halo = L.circle([s.fix.lat, s.fix.lon], { radius: s.fix.acc, color: s.color, weight: 1, fillOpacity: .12, interactive: false }).addTo(map);
}
function drawPlaces() {
  if (!map) return;
  placeLayer.clearLayers();
  for (const p of S.places) {
    L.circle([p.lat, p.lon], { radius: p.radius, color: '#1B7F4C', weight: 2, fillColor: '#4CC38A', fillOpacity: .18, interactive: false }).addTo(placeLayer);
    L.marker([p.lat, p.lon], { icon: L.divIcon({ className: 'spotbox', html: h('.spot', {}, h('span', {}, placeIcon(p.icon)), h('b', {}, p.name)), iconSize: [36, 36], iconAnchor: [18, 72] }), interactive: false, keyboard: false }).addTo(placeLayer);
  }
}
function fitAll() {
  const pts = S.people.filter(p => p.fix).map(p => [p.fix.lat, p.fix.lon]).concat(S.places.map(p => [p.lat, p.lon]));
  if (pts.length) map.fitBounds(pts, { ...clear(), maxZoom: 16 });
}

/* ---- navigation ---- */
function go(view, id = null) {
  clearTimeout(histTimer); // or it would soon ask for the history of nobody
  S.view = view; S.sel = id; S.hist = null; S.scrub = null; win = null; stopDraft();
  trail.clearLayers(); ghost?.remove(); ghost = null;
  $('.shell').className = 'shell v-' + view;
  $('.ribbon')?.remove();
  drawPanel(); drawPins(); $('.scroll').scrollTop = 0;
  if (phoneSize.matches) snap(view === 'settings' ? 2 : 1);
  if (view === 'people') fitAll();
  if (view === 'person') {
    const p = who(id);
    if (p.fix) look([p.fix.lat, p.fix.lon], Math.max(map.getZoom(), 15));
    loadHistory();
  }
}

/* The sheet on phones: drag or tap the handle between low, half and full height. */
let level = 1;
function snap(n) { level = Math.max(0, Math.min(2, n)); const s = $('.shell'); s.style.setProperty('--sheet', [`${$('.top').offsetHeight + 12}px`, S.view === 'people' ? '282px' : '50%', '92%'][level]); s.dataset.level = level; }
function makeSheet(grab, panel) {
  let from = null, moved = false;
  grab.addEventListener('pointerdown', e => { if (!phoneSize.matches || (e.target.closest('button') && !e.target.closest('.handle'))) return; from = { y: e.clientY, h: panel.offsetHeight }; moved = false; grab.setPointerCapture(e.pointerId); });
  grab.addEventListener('pointermove', e => { if (!from) return; const d = from.y - e.clientY; if (Math.abs(d) < 5 && !moved) return; moved = true; panel.classList.add('drag'); $('.shell').style.setProperty('--sheet', `${Math.max(70, Math.min(innerHeight * .92, from.h + d))}px`); });
  const end = e => {
    if (!from) return; const d = from.y - e.clientY; from = null; panel.classList.remove('drag');
    if (!moved) return snap(level === 2 ? 0 : level + 1);
    const at = panel.offsetHeight / panel.parentElement.offsetHeight;
    snap(Math.abs(d) > 40 && Math.abs(d) < 160 ? level + Math.sign(d) : at > .7 ? 2 : at > .2 ? 1 : 0);
  };
  grab.addEventListener('pointerup', end); grab.addEventListener('pointercancel', end);
  $('.handle', grab).addEventListener('keydown', e => { const k = { ArrowUp: 1, ArrowDown: -1 }[e.key]; if (k) { e.preventDefault(); snap(level + k); } else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); snap(level === 2 ? 0 : level + 1); } });
}
function drawPanel() {
  const box = $('.scroll'), top = box.scrollTop, had = document.activeElement?.dataset?.key;
  if (S.view === 'people') box.replaceChildren(...peopleView());
  else if (S.view === 'person') { const dock = $('.dockslot .ribbon'); box.replaceChildren(h('.head'), h('.dockslot', {}, dock), h('.hist')); drawHead(); drawLog(); }
  else if (S.view === 'places') { if (!draft) box.replaceChildren(...placesView()); }
  else settingsView(box);
  box.scrollTop = top;
  if (had) $(`[data-key="${had}"]`)?.focus({ preventScroll: true });
  document.querySelectorAll('.top nav button').forEach(b => b.setAttribute('aria-current', b.dataset.v === (S.view === 'person' ? 'people' : S.view)));
}

/* ---- people list ---- */
function battery(p) {
  if (p.battery == null) return null;
  return h('span.batt' + (p.battery <= 20 && !p.charging ? '.low' : ''), { title: p.charging ? 'Charging' : 'Battery' }, p.charging && draw(SYMBOLS.bolt[1], 24, 'glyph bolt'), h('i' + (p.charging ? '.on' : ''), {}, h('b', { style: { width: `${Math.max(8, p.battery)}%` } })), `${p.battery}%`, p.charging && h('span.sr', {}, ' charging'));
}
const PING = { of: id => { const x = S.pings[id]; return !x ? 'Ping' : x.answered ? 'Answered' : x.delivered ? 'Ringing' : 'Sending'; } };
async function sendPing(p) {
  const redraw = () => { S.view === 'person' ? drawHead() : S.view === 'people' && drawPanel(); };
  S.pings[p.id] = { to_user: p.id }; redraw(); drawPins();
  try { await api(`people/${p.id}/ping`, 'POST'); } catch (e) { delete S.pings[p.id]; redraw(); drawPins(); throw e; }
}
function pingButton(p, label) {
  const x = S.pings[p.id], waiting = x && !x.answered;
  const b = h('button.ping' + (waiting ? '.busy' : ''), { disabled: !!waiting || !S.live, onclick: run(() => sendPing(p)) }, icon(x?.answered ? 'check' : 'bell'), S.live ? label || PING.of(p.id) : 'Offline');
  b.dataset.key = 'ping' + p.id; return b;
}
const canConnect = p => S.me.kind === 'web' && (S.me.admin || p.id === S.me.id);
function peopleView() {
  const alone = S.people.length < 2;
  const people = [...S.people].sort((a, b) => (a.id === S.me.id) - (b.id === S.me.id)); // me last: I know where I am
  return [
    h('.family', {}, people.map(p => {
      const open = h('button.person', { onclick: () => go('person', p.id) }, avatar(p),
        h('span.who', {}, h('strong', {}, h('span.name', {}, p.name), p.id === S.me.id ? h('span.badge', {}, 'You') : p.role === 'friend' && S.role !== 'friend' && h('span.badge', {}, 'Friend'), battery(p)), h('span.where', {}, icon(whereIcon(p)), whereText(p)), h('span.fresh', {}, freshText(p))));
      open.dataset.key = 'p' + p.id;
      const day = h('button.past', { onclick: () => go('person', p.id) }, icon('clock'), 'Past day'); day.dataset.key = 'day' + p.id;
      return h('.member', { style: { '--c': p.color } }, open, h('.actions', {},
        p.id === S.me.id ? h('button', { onclick: lookForm }, icon('smile'), 'My icon') : p.paired && pingButton(p),
        !p.paired && canConnect(p) && h('button.ping', { onclick: run(() => connectPhone(p)), title: `Connect ${p.name}'s phone` }, icon('phone'), 'Connect'), day));
    }), alone && h('.member.invite', {}, h('strong', {}, 'Add your family'), h('p', {}, 'Pings, live places and calls for help start working once someone else has the app.'),
      S.me.admin ? h('button.ping', { onclick: run(async () => personForm(null, await api('people'))) }, icon('plus'), 'Add a person') : h('p.soft', {}, 'An admin can add people from a browser.'))),
  ];
}
function lookForm() {
  const p = who(S.me.id), look = { avatar: p.avatar, color: p.color };
  open(h('.pair', {}, h('h1', {}, 'My icon'), lookPicker(p, look), h('.row', {}, h('button', { onclick: () => dlg.close() }, 'Cancel'),
    h('button.primary', { onclick: run(async () => { const avatar = await sendPhoto(p.id, look); await api('me/look', 'PUT', { avatar, color: look.color }); dlg.close(); }) }, 'Save'))));
}
async function sendPhoto(id, look) {
  if (!look.avatar.startsWith('photo') || !look.photo) return look.avatar;
  return (await api(`people/${id}/photo`, 'PUT', { jpeg: look.photo() })).avatar;
}
/* Your own photo, a symbol, initials, or a drawn face. Writes the choice into look. */
function lookPicker(p, look) {
  const key = () => look.avatar.split('-')[0];
  const startTone = () => { const own = /-([1-5])$/.exec(look.avatar); if (PEOPLE_KEYS.includes(key()) && own) return +own[1]; const t = TONE_WORDS.findLastIndex(w => look.avatar.endsWith('-' + w)); return look.avatar.startsWith('pic-') && !ALL_PICTURES[look.avatar.slice(4)] && t >= 0 ? TONE_WORDS.findIndex(w => LIB_PEOPLE[look.avatar.slice(4, -w.length - 1)] && look.avatar.endsWith('-' + w)) + 1 : 2; };
  let tone = startTone() || 2, find = '';
  const isPerson = a => a.startsWith('pic-') && !ALL_PICTURES[a.slice(4)];
  let tab = key() === 'photo' ? 'Photo' : key() === 'sym' ? 'Symbols' : key() === 'initials' ? 'Initials' : key() !== 'pic' ? 'Cartoon' : isPerson(look.avatar) ? 'People' : 'Pictures';
  const box = h('.looks'), name = () => box.closest('dialog')?.querySelector('[name=name]')?.value || p.name || '?';
  const file = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: run(async () => { const f = file.files[0]; file.value = ''; if (f) { crop = await cropper(f); look.photo = crop.jpeg; look.avatar = 'photo-new'; paint(); } }) });
  let crop = null;
  const opt = (cls, id, label, on, set, ...kids) => { const b = h('button.' + cls, { type: 'button', 'aria-label': label, title: label, onclick: () => { set(); paint(); } }, ...kids); b.setAttribute('aria-pressed', on); b.dataset.key = id; return b; };
  const choice = (avatar, label) => opt('faceopt', avatar, label, look.avatar === avatar, () => look.avatar = avatar, h('.dot', {}, portrait({ avatar })));
  const grid = items => h('.faces.many', {}, items);
  const match = label => label.toLowerCase().includes(find);
  const finder = () => { const i = h('input', { type: 'search', placeholder: 'Find an icon', 'aria-label': 'Find an icon', value: find, onkeydown: e => { if (e.key === 'Enter') e.preventDefault(); }, oninput: e => { find = e.target.value.toLowerCase().trim(); body.replaceChildren(...results()); } }); i.dataset.key = 'find'; return i; };
  let results = () => [], body;
  const searchable = fill => { results = () => { const r = fill(); return r.length ? r : [h('p.soft', {}, 'No icon by that name.')]; }; body = h('.library', {}, results()); return [finder(), body]; };
  const tones = set => h('.swatches', { role: 'group', 'aria-label': 'Skin tone' }, TONE_KEYS.map((t, n) => { const b = opt('swatch', 't' + t, `Skin tone ${t}`, n + 1 === tone, () => { tone = n + 1; set(); }); b.style.setProperty('--s', TONE_COLOR(t)); return b; }));
  const bodies = {
    Photo: () => [crop ? crop.el : look.avatar.startsWith('photo') && p.id ? h('.dot.huge', {}, portrait({ ...p, avatar: look.avatar })) : h('.dot.huge.none', {}, icon('camera')),
      h('button', { type: 'button', onclick: () => file.click() }, icon('camera'), crop || look.avatar.startsWith('photo') ? 'Choose another photo' : 'Choose a photo')],
    People: () => [tones(() => { if (isPerson(look.avatar)) { const base = Object.keys(LIB_PEOPLE).find(b => TONE_WORDS.some(w => look.avatar === `pic-${b}-${w}`)); if (base) look.avatar = `pic-${base}-${TONE_WORDS[tone - 1]}`; } }),
      ...searchable(() => { const l = Object.entries(LIB_PEOPLE).filter(([, [t]]) => match(t)).map(([k, [t]]) => choice(`pic-${k}-${TONE_WORDS[tone - 1]}`, t)); return l.length ? [grid(l)] : []; })],
    Pictures: () => searchable(() => Object.entries(LIB_PICTURES).flatMap(([group, all]) => { const l = Object.entries(all).filter(([, [t]]) => match(t) || match(group)).map(([k, [t]]) => choice('pic-' + k, t)); return l.length ? [h('h3', {}, group), grid(l)] : []; })),
    Symbols: () => searchable(() => { const l = Object.entries(LIB_SYMBOLS).filter(([, [t]]) => match(t)).map(([k, [t]]) => choice('sym-' + k, t)); return l.length ? [grid(l)] : []; }),
    Cartoon: () => [tones(() => { if (PEOPLE_KEYS.includes(key())) look.avatar = `${key()}-${tone}`; }), h('.library', {}, grid([...PEOPLE_KEYS.map(k => choice(`${k}-${tone}`, AVATAR_NAMES[k])), ...PET_KEYS.map(k => choice(k, AVATAR_NAMES[k]))]))],
    Initials: () => { look.avatar = 'initials'; return [h('.dot.huge', {}, portrait({ avatar: 'initials', name: name() }))]; },
  };
  const paint = () => {
    const had = box.contains(document.activeElement) && document.activeElement.dataset.key, top = box.querySelector('.library')?.scrollTop, was = box.dataset.tab, strip = box.querySelector('.tabs')?.scrollLeft;
    box.style.setProperty('--c', look.color); box.dataset.tab = tab;
    const colors = [...new Set([...COLORS, look.color])];
    box.replaceChildren(file, h('.tabs', { role: 'group', 'aria-label': 'Kind of icon' }, Object.keys(bodies).map(t => opt('tab', 'tab' + t, t, t === tab, () => { tab = t; find = ''; }, t))),
      ...bodies[tab]().filter(Boolean), h('.swatches', { role: 'group', 'aria-label': 'Color' }, colors.map((c, i) => { const b = opt('swatch', 'c' + c, `Color ${i + 1}`, c === look.color, () => look.color = c); b.style.setProperty('--s', c); return b; })));
    if (was === tab && top && box.querySelector('.library')) box.querySelector('.library').scrollTop = top;
    if (strip) box.querySelector('.tabs').scrollLeft = strip;
    if (had) box.querySelector(`[data-key="${had}"]`)?.focus({ preventScroll: true });
  };
  paint(); return box;
}
/* Drag to position, slide to zoom. The picture is redrawn small, which leaves out its hidden location data. */
async function cropper(f) {
  let img; try { img = await createImageBitmap(f); } catch { throw new Error("That file can't be opened as a picture. Try a JPEG or PNG."); }
  const N = 320, cv = h('canvas', { width: N, height: N }), g = cv.getContext('2d'), base = N / Math.min(img.width, img.height);
  let z = 1, x = 0, y = 0, from = null;
  const paint = () => {
    const w = img.width * base * z, t = img.height * base * z, mx = (w - N) / 2, my = (t - N) / 2;
    x = Math.max(-mx, Math.min(mx, x)); y = Math.max(-my, Math.min(my, y));
    g.fillStyle = '#fff'; g.fillRect(0, 0, N, N); g.drawImage(img, (N - w) / 2 + x, (N - t) / 2 + y, w, t);
  };
  cv.addEventListener('pointerdown', e => { from = [e.clientX, e.clientY]; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener('pointermove', e => { if (from) { const k = N / cv.clientWidth; x += (e.clientX - from[0]) * k; y += (e.clientY - from[1]) * k; from = [e.clientX, e.clientY]; paint(); } });
  cv.addEventListener('pointerup', () => from = null); cv.addEventListener('pointercancel', () => from = null);
  paint();
  return { jpeg: () => cv.toDataURL('image/jpeg', .88).split(',')[1], el: h('.cropper', {}, h('.dot.huge', {}, cv), h('label', {}, 'Zoom', h('input', { type: 'range', min: 1, max: 4, step: .01, value: 1, oninput: e => { z = +e.target.value; paint(); } })), h('small.soft', {}, 'Drag the photo to position it.')) };
}

/* ---- one person ---- */
function drawHead() {
  const p = who(S.sel), box = $('.head'); if (!p || !box) return;
  const had = document.activeElement?.closest('.head') && document.activeElement.dataset.key;
  const key = (el, k) => { el.dataset.key = k; return el; };
  const stay = p.spot && p.spot.kind !== 'moving', place = p.gps === 'off' || p.gps === 'no_permission' || !p.fix ? whereText(p) : stay ? p.spot.name || 'Stopped' : 'On the move';
  box.replaceChildren(
    h('.ident', {}, key(h('button.round', { onclick: () => go('people'), 'aria-label': 'Back to everyone' }, icon('back')), 'back'), avatar(p, '.big'),
      h('.grow', {}, h('h1', {}, p.name), h('span.fresh', {}, freshText(p) || 'No phone connected'))),
    h('.actions', {},
      p.id !== S.me.id && p.paired && pingButton(p, S.pings[p.id] ? null : `Ping ${p.name}`),
      p.id === S.me.id && key(h('button', { onclick: lookForm }, icon('smile'), 'My icon'), 'look'),
      !p.paired && canConnect(p) && key(h('button.ping', { onclick: run(() => connectPhone(p)) }, icon('phone'), 'Connect phone'), 'connect'),
      p.fix && key(h('a.btn.go', { href: `https://www.google.com/maps/dir/?api=1&destination=${p.fix.lat},${p.fix.lon}`, target: '_blank', rel: 'noopener noreferrer' }, icon('go'), 'Directions'), 'dir'),
      p.fix && p.spot?.kind === 'stop' && S.role !== 'friend' && key(h('button', { onclick: () => startDraft({ name: '', lat: p.fix.lat, lon: p.fix.lon, radius: 100 }) }, icon('save'), 'Save as a place'), 'save')),
    h('dl.facts', { style: { '--c': p.color } }, h('.lead', {}, h('dt', {}, stay ? `Since ${now() - p.spot.since < 72e6 ? clock(p.spot.since) : dayClock(p.spot.since)}` : 'Right now'), h('dd', {}, place, stay && h('small', {}, span((p.local ? now() : ref()) - p.spot.since)))),
      p.fix && !stay && p.fix.speed != null && h('', {}, h('dt', {}, 'Speed'), h('dd', {}, speed(isStale(p) ? 0 : p.fix.speed))),
      p.fix && h('', {}, h('dt', {}, 'Accurate to'), h('dd', {}, far(p.fix.acc ?? 0))),
      p.battery != null && h('', {}, h('dt', {}, 'Battery'), h('dd', {}, battery(p)))));
  if (had) $(`.head [data-key="${had}"]`)?.focus({ preventScroll: true });
}

let win = null; // null = the last 24 hours, following live; otherwise [start, end] of a chosen day
let histTimer;
async function loadHistory() {
  clearTimeout(histTimer);
  if (S.view !== 'person' || !who(S.sel)) return;
  const id = S.sel, end = win ? win[1] : now(), start = win ? win[0] : end - 864e5, w = win;
  try {
    const d = await api(`people/${id}/history?start=${Math.round(start)}&end=${Math.round(end)}`);
    if (S.sel !== id || w !== win) return;
    S.hist = { ...d, start, end };
    drawTrail(); drawLog(); drawRibbon();
  } catch (e) { toast(e.message); }
  if (!win && S.sel === id && S.live) histTimer = setTimeout(loadHistory, 60000);
}
function follow(p) {
  if (!S.hist || win || !p.fix) return;
  const last = S.hist.points.at(-1);
  if (!last || p.fix.ts > last[0]) { S.hist.points.push([p.fix.ts, p.fix.lat, p.fix.lon, p.fix.acc, p.fix.speed]); drawTrail(); }
}
function drawTrail() {
  trail.clearLayers();
  const p = who(S.sel), c = p.color; let run = [], lines = [run], prev;
  for (const [t, la, lo] of S.hist.points) { if (prev && t - prev > 6e5) lines.push(run = []); run.push([la, lo]); prev = t; }
  for (const l of lines) if (l.length > 1) { L.polyline(l, { color: '#fff', weight: 9, opacity: .9, interactive: false }).addTo(trail); L.polyline(l, { color: c, weight: 4, interactive: false }).addTo(trail); }
  for (const s of S.hist.segments) if (s.kind === 'stay') L.circleMarker([s.lat, s.lon], { radius: 8, color: '#fff', weight: 3, fillColor: c, fillOpacity: 1 })
    .bindTooltip(h('span', {}, `${s.name || 'Stop'}, ${span(segEnd(s) - s.start)}`)).on('click', () => scrubTo(s.start)).addTo(trail);
}
const segEnd = s => s.ongoing && !S.hist?.saved ? now() : s.end;
const segTitle = s => s.kind === 'stay' ? s.name || 'Unnamed stop' : s.kind === 'trip' ? 'On the move' : 'No location received';
function segDetail(s) {
  const t = span(segEnd(s) - s.start);
  if (s.kind === 'trip') return `${far(s.distance_m)} in ${t}${s.max_speed ? `, top speed ${speed(s.max_speed)}` : ''}`;
  return s.ongoing ? `${t} so far` : t;
}
function drawLog() {
  const box = $('.hist'); if (!box || !S.hist) return;
  const p = who(S.sel), segs = [...S.hist.segments].reverse();
  const day = win ? new Date(win[0]).toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' }) : 'Last 24 hours';
  const miles = segs.reduce((n, s) => n + (s.distance_m || 0), 0), stops = segs.filter(s => s.kind === 'stay').length;
  box.replaceChildren(h('.day', {}, h('h2', {}, day), segs.length > 0 && h('span.soft', {}, `${stops} ${stops === 1 ? 'stop' : 'stops'}, ${far(miles)}`)), segs.length ? h('ol.log', { style: { '--c': p.color } }, segs.map(s => {
    const li = h('li.' + s.kind, {}, h('button', { onclick: () => scrubTo(Math.max(s.start, S.hist.start)) }, h('time', {}, clock(s.start)), h('i', {}, s.kind === 'stay' && s.name && placeIcon(S.places.find(x => x.id === s.place_id)?.icon)), h('span', {}, h('strong', {}, segTitle(s)), h('span.soft', {}, segDetail(s)))));
    li.seg = s; return li;
  })) : h('p.soft', {}, `No locations from ${p.name} in this period.`),
    ...(S.hist.saved ? [h('p.soft', {}, `Saved on this phone ${dayClock(S.hist.saved)}.`)] : []));
  markLog();
}
function markLog() { document.querySelectorAll('.log li').forEach(li => li.classList.toggle('now', S.scrub != null && li.seg === segAt(S.scrub))); }
const segAt = ts => S.hist.segments.findLast(s => s.start <= ts && ts <= segEnd(s));

/* ---- time ribbon ---- */
function placeDock(r) { (phoneSize.matches ? $('.dockslot') : $('.shell')).append(r); }
phoneSize.addEventListener('change', () => { const r = $('.ribbon'); if (r) placeDock(r); if ($('.shell')) snap(1); });
function drawRibbon() {
  const H = S.hist, p = who(S.sel), pct = t => `${Math.min(100, Math.max(0, (t - H.start) / (H.end - H.start) * 100))}%`;
  let r = $('.ribbon');
  if (!r) {
    r = h('.ribbon', {}, h('.now-line', {}, h('output', { id: 'at' }), h('button.chip', { id: 'live', onclick: () => { win = null; S.scrub = null; ghost?.remove(); ghost = null; loadHistory(); } }, 'Last 24 hours'),
        h('label.chip', { title: 'Go to a date and time' }, icon('clock'), h('span', {}, 'Where at'), h('input', { type: 'datetime-local', id: 'goto', onchange: e => jump(new Date(e.target.value).getTime()) }))),
      h('.track', {}, h('.bars'), h('input', { type: 'range', step: 5000, 'aria-label': 'Time of day', oninput: e => scrubTo(+e.target.value, false) })), h('.ticks'));
    placeDock(r);
  }
  r.style.setProperty('--c', p.color);
  $('.bars').replaceChildren(...H.segments.map(s => h(`span.${s.kind}${s.kind === 'stay' && !s.name ? '.unnamed' : ''}`, { title: segTitle(s), style: { left: pct(s.start), right: `calc(100% - ${pct(segEnd(s))})` } })));
  const i = $('.track input'); i.min = H.start; i.max = H.end;
  $('.ticks').replaceChildren(...[0, .25, .5, .75, 1].map(k => h('span', {}, k === 1 && !win ? 'Now' : clock(H.start + (H.end - H.start) * k))));
  const g = $('#goto'); g.max = localInput(now()); if (document.activeElement !== g) g.value = localInput(S.scrub ?? now());
  if (S.scrub != null && S.scrub >= H.start) scrubTo(S.scrub, false); else { i.value = H.end; S.scrub = null; describe(); }
}
function jump(ts) {
  if (!ts) return;
  if (ts > now()) return toast('That time is in the future.');
  const d = new Date(ts); d.setHours(0, 0, 0, 0);
  const e = new Date(d); e.setDate(e.getDate() + 1);
  win = [d.getTime(), Math.min(e.getTime(), now())]; S.scrub = ts; loadHistory();
}
function whereAt(ts) {
  const pts = S.hist.points; let lo = 0, hi = pts.length;
  while (lo < hi) { const m = lo + hi >> 1; pts[m][0] <= ts ? lo = m + 1 : hi = m; }
  const a = pts[lo - 1], b = pts[lo];
  if (!a) return null;
  if (!b || b[0] - a[0] > 6e5) return { lat: a[1], lon: a[2], at: a[0], old: ts - a[0] > 6e4, speed: a[4] };
  const k = (ts - a[0]) / (b[0] - a[0]);
  return { lat: a[1] + (b[1] - a[1]) * k, lon: a[2] + (b[2] - a[2]) * k, at: ts, speed: a[4] };
}
function scrubTo(ts, pan = true) {
  if (!S.hist) return;
  S.scrub = ts; const i = $('.track input'); if (i) i.value = ts;
  const w = whereAt(ts), p = who(S.sel);
  if (w) {
    const at = [w.lat, w.lon];
    if (!ghost) ghost = L.marker(at, { icon: L.divIcon({ className: '', html: h('.ghost', { style: { '--c': p.color } }), iconSize: [22, 22] }), zIndexOffset: 900, interactive: false }).addTo(map); else ghost.setLatLng(at);
    const c = clear(); map.panInside(at, { paddingTopLeft: c.paddingTopLeft, paddingBottomRight: c.paddingBottomRight, animate: pan });
  } else { ghost?.remove(); ghost = null; }
  describe(w); markLog();
}
function describe(w) {
  const out = $('#at'); if (!out) return;
  const ts = S.scrub, p = who(S.sel);
  $('#live').hidden = !win && ts == null;
  if (ts == null) { out.replaceChildren(h('strong', {}, 'Now'), h('span', {}, whereText(p))); return; }
  const s = segAt(ts), g = $('#goto'); if (document.activeElement !== g) g.value = localInput(ts);
  const t = !w ? 'No location yet' : w.old ? `Last seen here at ${clock(w.at)}` : s?.kind === 'stay' ? `${segTitle(s)}, there ${span(segEnd(s) - s.start)} from ${clock(s.start)}` : w.speed > 1 ? `On the move at ${speed(w.speed)}` : 'On the move';
  out.replaceChildren(h('strong', {}, win || new Date(ts).getDate() !== new Date(now()).getDate() ? dayClock(ts) : clock(ts)), h('span', {}, t));
}

/* ---- places ---- */
function placesView() {
  return [h('.title', {}, h('h1', {}, 'Places'), S.role !== 'friend' && h('button.primary', { onclick: () => { const c = visibleCenter(); startDraft({ name: '', lat: c.lat, lon: c.lng, radius: 100 }); } }, icon('plus'), 'Add a place')),
    S.places.length ? h('.people', {}, S.places.map(p => h('.person', {}, h('.dot.place', {}, placeIcon(p.icon)),
      h('button.who', { onclick: () => look([p.lat, p.lon], 16), title: 'Show on the map' }, h('strong', {}, p.name), h('span.fresh', {}, `Within ${far(p.radius)}${p.friends && S.role !== 'friend' ? ', friends see the name' : ''}`), hereText(p)),
      S.role !== 'friend' && (S.me.admin || p.owner === S.me.id) && h('button.round', { onclick: () => startDraft(p), 'aria-label': `Edit ${p.name}` }, icon('edit')))))
      : h('.empty', {}, placeIcon('home'), h('h2', {}, 'No places yet'), h('p.soft', {}, S.role === 'friend' ? 'Places the family shares with friends show up here.' : 'Add Home, School or Work so stops show by name, here and in Home Assistant.'))];
}
function hereText(p) { const n = S.people.filter(x => x.spot?.place_id === p.id).map(x => x.name); return n.length ? h('span.where', {}, `${n.join(', ')} here now`) : null; }
function startDraft(p) {
  if (S.view !== 'places') go('places');
  draft = { ...p, at: L.latLng(p.lat, p.lon) };
  look(draft.at, Math.max(map.getZoom(), 16)); drawDraft();
  const err = h('p.err'), size = h('small', {}, far(p.radius));
  const done = () => { stopDraft(); drawPanel(); };
  const EVERY_PLACE = { ...Object.fromEntries(Object.entries(PLACE_ICONS).map(([k, [t]]) => [k, t])), ...Object.fromEntries(Object.entries(LIB_PLACES).map(([k, [t]]) => [k, t])) };
  let findIcon = '';
  const iconGrid = h('.placeicons', { role: 'group', 'aria-label': 'Icon' });
  const icons = h('label', {}, 'Icon', h('input', { type: 'search', placeholder: 'Find an icon, such as pool or airport', onkeydown: e => { if (e.key === 'Enter') e.preventDefault(); }, oninput: e => { findIcon = e.target.value.toLowerCase().trim(); showIcons(); } }));
  const PLACE_WORDS = { airplane: 'airport', 'swimming-pool': 'pool', 'gas-pump': 'fuel station', barbell: 'gym fitness', stethoscope: 'doctor', tooth: 'dentist', 'paw-print': 'vet pet', scissors: 'hair salon barber', 'baby-carriage': 'daycare', books: 'library', 'film-slate': 'cinema theater movies', bank: 'museum courthouse', gavel: 'court lawyer', pill: 'pharmacy', campfire: 'camping', waves: 'beach lake', 'mask-happy': 'theater', bed: 'hotel sleepover', wrench: 'garage mechanic', mailbox: 'post office', tent: 'camping' };
  const showIcons = () => { const top = iconGrid.scrollTop; iconGrid.replaceChildren(...Object.entries(EVERY_PLACE).filter(([k, t]) => `${t} ${PLACE_WORDS[k] || ''}`.toLowerCase().includes(findIcon)).map(([k, name]) => {
    const b = h('button', { type: 'button', title: name, 'aria-label': name, onclick: () => { draft.icon = k; showIcons(); iconGrid.querySelector(`[data-k="${k}"]`)?.focus({ preventScroll: true }); } }, placeIcon(k)); b.dataset.k = k; b.setAttribute('aria-pressed', draft.icon === k); return b;
  })); iconGrid.scrollTop = top; };
  showIcons();
  const nameBox = h('input', { name: 'name', required: true, maxLength: 40, value: p.name, autocomplete: 'off', placeholder: 'Home, School, Work' }); let sizeBox, named = p.name;
  /* Runs only when asked: the public search service does not allow searching on every keystroke. */
  function finder() {
    if (S.config.place_search === false) return '';
    const list = h('.found', { 'aria-live': 'polite' });
    const use = r => {
      draft.at = L.latLng(r.lat, r.lon); draft.radius = r.radius; sizeBox.value = r.radius; size.textContent = far(r.radius);
      if (!nameBox.value || nameBox.value === named) nameBox.value = named = r.name;
      if (r.icon) { draft.icon = r.icon; showIcons(); }
      list.replaceChildren(h('p.picked', {}, icon('check'), h('span', {}, r.detail))); look(draft.at, 17); drawDraft();
    };
    return h('form.finder', { onsubmit: async e => {
      e.preventDefault(); const q = e.target.q.value.trim(); if (!q) return;
      const xy = q.match(/^(-?\d{1,2}\.\d+)[,\s]+(-?\d{1,3}\.\d+)$/); // coordinates pasted from another map
      if (xy && Math.abs(xy[1]) <= 85 && Math.abs(xy[2]) <= 180) return use({ lat: +xy[1], lon: +xy[2], radius: draft.radius, name: '', detail: q });
      list.replaceChildren(h('p.soft', {}, 'Searching…'));
      try {
        const c = visibleCenter(), near = map.getZoom() > 7 ? `&lat=${c.lat.toFixed(1)}&lon=${c.lng.toFixed(1)}` : '', found = await api(`search?q=${encodeURIComponent(q)}${near}`);
        list.replaceChildren(...found.length ? found.map(r => h('button', { type: 'button', onclick: () => use(r) }, placeIcon(r.icon || 'star'), h('span', {}, h('strong', {}, r.name), h('span.fresh', {}, r.detail)))) : [h('p.soft', {}, 'Nothing found. Try the street address with the town.')]);
      } catch (x) { list.replaceChildren(h('p.err', {}, x.message)); }
    } }, h('label', {}, 'Find an address or place', h('.searchbox', {}, h('input', { name: 'q', type: 'search', autocomplete: 'off', enterKeyHint: 'search', maxLength: 200, placeholder: '12 Elm St, Springfield' }), h('button.primary', { type: 'submit', 'aria-label': 'Search' }, icon('search')))), list);
  }
  $('.scroll').replaceChildren(h('h1', {}, p.id ? `Edit ${p.name}` : 'Add a place'), finder(), h('p.soft', {}, S.config.place_search === false ? 'Tap the map to move the circle.' : 'Or tap the map to move the circle.'),
    h('form.sheetform', { onsubmit: async e => {
      e.preventDefault();
      try {
        await api('places' + (p.id ? '/' + p.id : ''), p.id ? 'PUT' : 'POST', { name: e.target.name.value, lat: draft.at.lat, lon: L.Util.wrapNum(draft.at.lng, [-180, 180], true), radius: draft.radius, icon: draft.icon || null, friends: e.target.friends.checked });
        done(); toast('Place saved');
      } catch (x) { err.textContent = x.message; }
    } }, h('label', {}, 'Name', nameBox),
      icons, iconGrid, h('label', {}, h('.day', {}, 'Size', size), sizeBox = h('input', { type: 'range', min: 30, max: Math.max(1000, p.radius), step: 10, value: p.radius, oninput: e => { draft.radius = +e.target.value; size.textContent = far(draft.radius); drawDraft(); } })),
      h('label.check', {}, h('input', { type: 'checkbox', name: 'friends', checked: !!p.friends }), h('span', {}, 'Friends can see this place', h('small', {}, 'Otherwise friends only see that someone has stopped, not where that is called.'))), err,
      h('.row', {}, h('button.primary', { type: 'submit' }, 'Save place'), h('button', { type: 'button', onclick: done }, 'Cancel'),
        p.id && h('button.danger', { type: 'button', onclick: async () => { if (await ask(`Delete ${p.name}?`, 'Past visits will show as unnamed stops.', 'Delete place')) run(async () => { await api('places/' + p.id, 'DELETE'); done(); })(); } }, 'Delete'))));
}
let draftCircle;
function drawDraft() { draftCircle?.remove(); draftCircle = L.circle(draft.at, { radius: draft.radius, color: '#F2A541', weight: 3, interactive: false }).addTo(map); }
function stopDraft() { draft = null; draftCircle?.remove(); draftCircle = null; }

/* ---- dialogs ---- */
function open(...kids) { dlg.replaceChildren(...kids); if (!dlg.open) dlg.showModal(); }
function ask(title, text, yes) {
  return new Promise(ok => {
    dlg.className = '';
    const end = v => { dlg.close(); ok(v); };
    dlg.oncancel = () => ok(false);
    open(h('.pair', {}, h('h1', {}, title), h('p', {}, text), h('.row', {}, h('button', { onclick: () => end(false) }, 'Cancel'), h('button.danger', { onclick: () => end(true) }, yes))));
  });
}
const codes = c => h('dl.codes', {}, h('dt', {}, 'Server'), h('dd', {}, h('code', {}, c.server)), h('dt', {}, 'Code'), h('dd', {}, h('code', {}, c.code)));
async function dropPhone(u) { if (await ask(`Disconnect ${u.name}'s phone?`, 'It stops sharing until you connect it again. History is kept.', 'Disconnect')) { await api(`people/${u.id}/phone`, 'DELETE'); setTimeout(drawPanel, 300); } }
async function dropPerson(u) { if (await ask(`Delete ${u.name}?`, 'Their whole location history is deleted too. This cannot be undone.', 'Delete person')) { await api('people/' + u.id, 'DELETE'); drawPanel(); } }
async function connectPhone(p, invite = false) {
  const c = await api(`people/${p.id}/pair-code`, 'POST', { origin: location.origin, invite });
  const local = /\/\/(localhost|127\.)/.test(c.server), home = /\/\/(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|[^./:]+(:|$))/.test(c.server);
  const lasts = c.minutes >= 1440 ? `${c.minutes / 1440} days` : `${c.minutes} minutes`;
  const link = h('input', { readOnly: true, value: c.link, 'aria-label': 'Invitation link', onclick: e => e.target.select() });
  const share = async () => {
    const text = `Join me on ${S.config.app_name}. Open this link on your Android phone:`;
    if (navigator.share) { try { await navigator.share({ text, url: c.link }); } catch { /* closed without sharing */ } return; }
    link.select(); let ok = false; try { await navigator.clipboard.writeText(c.link); ok = true; } catch { ok = document.execCommand('copy'); }
    toast(ok ? 'Link copied' : 'Copy the selected link');
  };
  open(h('.pair', {}, h('h1', {}, invite ? `Invite ${p.name}` : `Connect ${p.name}'s phone`),
    local ? h('p.err', {}, `A phone can't open ${c.server}. Set the address for phones under Settings, Server, and try again.`)
      : h('p', {}, invite ? 'Send this link. It installs the app and connects it.' : "Point the phone's camera at this code. It installs the app and connects it."),
    invite && home && !local && h('p.err', {}, `This link only works on your home network. Set the address for phones under Settings, Server, then make a new invitation.`),
    !local && invite && h('.searchbox', {}, link, h('button.primary.wide', { type: 'button', onclick: share }, navigator.share ? 'Share' : 'Copy')),
    !local && h('img.qr', { src: c.qr, alt: 'QR code to connect a phone' }),
    h('p.soft', {}, `Or type these into the app. The code works once, for ${lasts}.`), codes(c),
    p.paired && h('p', {}, `This replaces the phone ${p.name} has connected now.`),
    h('.row', {}, h('button.primary', { onclick: () => dlg.close() }, 'Done'))));
}
function personForm(u, users = [], friend = u?.role === 'friend') {
  const err = h('p.err'), look = { avatar: u?.avatar || PET_KEYS[S.people.length % PET_KEYS.length], color: u?.color || COLORS[S.people.length % COLORS.length] };
  const others = users.filter(x => x.id !== u?.id), usual = x => !x.child && x.role !== 'friend';
  const sees = h('fieldset', {}, h('legend', {}, 'Who they can see'), others.map(x => h('label.check', {}, h('input', { type: 'checkbox', name: 'sees', value: x.id, checked: !!x.admin && !u ? true : u && u.role === 'friend' ? u.sees.includes(x.id) : usual(x) }), h('.dot.tiny', { style: { '--c': x.color } }, portrait(x)), h('span', {}, x.name, x.child ? h('small', {}, 'Child, hidden from friends unless you tick this') : x.role === 'friend' && h('small', {}, 'Friend')))));
  const childBox = h('label.check', {}, h('input', { type: 'checkbox', name: 'child', checked: !!u?.child }), h('span', {}, 'This is a child', h('small', {}, 'Children are hidden from friends unless an admin allows it.')));
  const login = h('details', { open: !!u?.username }, h('summary', {}, 'Browser sign-in'), h('.pair', {}, h('p.soft', {}, 'The phone app needs no password. Fill these in only if this person should also sign in from a browser.'),
    h('label', {}, 'Username', h('input', { name: 'username', value: u?.username || '', autocomplete: 'off', minLength: 2 })),
    h('label', {}, 'Password', h('input', { name: 'password', type: 'password', minLength: 10, autocomplete: 'new-password' }), h('small', {}, u?.can_sign_in ? 'Leave empty to keep the current one.' : 'At least 10 characters.'))));
  const adminBox = h('label.check', {}, h('input', { type: 'checkbox', name: 'admin', checked: !!u?.admin }), 'Admin: sees everyone, and can manage people and settings');
  const kind = v => { friend = v; sees.hidden = !v; childBox.hidden = v; adminBox.hidden = v; tabs.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', (b.dataset.v === 'friend') === v)); };
  const tabs = h('.tabs', { role: 'group', 'aria-label': 'Family or friend' }, [['family', 'Family'], ['friend', 'Friend']].map(([v, t]) => { const b = h('button.tab', { type: 'button', onclick: () => kind(v === 'friend') }, t); b.dataset.v = v; return b; }));
  open(h('.pair', {}, h('h1', {}, u ? `Edit ${u.name}` : friend ? 'Invite a friend' : 'Add a person'), h('form', { onsubmit: async e => {
    e.preventDefault(); const f = e.target, b = { name: f.name.value, username: f.username.value || null, password: f.password.value || null, admin: !friend && f.admin.checked, role: friend ? 'friend' : 'family', child: !friend && f.child.checked };
    if (friend) b.sees = [...f.querySelectorAll('[name=sees]:checked')].map(x => +x.value);
    b.color = look.color; const fresh = look.avatar.startsWith('photo') && look.photo; if (!fresh) b.avatar = look.avatar;
    try { const r = await api('people' + (u ? '/' + u.id : ''), u ? 'PUT' : 'POST', b); if (fresh) await sendPhoto(u ? u.id : r.id, look); dlg.close(); drawPanel(); if (!u) await connectPhone({ id: r.id, name: b.name }, friend); } catch (x) { err.textContent = x.message; }
  } }, h('label', {}, 'Name', h('input', { name: 'name', required: true, maxLength: 40, value: u?.name || '', autocomplete: 'off' })),
    u?.id !== S.me.id && tabs, childBox, sees, lookPicker(u || {}, look), login, adminBox, err,
    h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.primary', { type: 'submit' }, u ? 'Save' : friend ? 'Create invitation' : 'Add person'))),
    u && (u.id !== S.me.id || who(u.id)?.paired) && h('.row.risky', {}, who(u.id)?.paired && h('button.danger', { onclick: run(() => dropPhone(u)) }, 'Disconnect phone'), u.id !== S.me.id && h('button.danger', { onclick: run(() => dropPerson(u)) }, 'Delete person'))));
  kind(friend);
}

/* ---- settings ---- */
/* Phones report "1.3.0 (29909000)": the name people read and the build number that decides. */
const appName = v => (v || '').replace(/ \(.*/, ''), appCode = v => +(/\((\d+)\)/.exec(v || '')?.[1] || 0);
const FIELDS = [
  ['ping_interval_s', 'Send location every', 'seconds', 5, 3600, 'Applies to every phone within moments. Shorter is more exact and uses more battery.'],
  ['stationary_interval_s', 'When staying put, send every', 'seconds', 5, 3600, 'Set higher than the line above, such as 60, to save battery.'],
  ['stationary_after_s', 'Count as staying put after', 'seconds', 60, 3600],
  ['sos_interval_s', 'During a call for help, send every', 'seconds', 5, 60],
  ['max_accuracy_m', 'Ignore locations less exact than', 'meters', 10, 2000],
  ['stay_radius_m', 'A stop is staying within', 'meters', 25, 500],
  ['min_stay_s', 'A stop lasts at least', 'seconds', 60, 3600],
  ['offline_after_s', 'Show "no signal" after', 'seconds', 60, 86400],
  ['retention_days', 'Keep history for', 'days', 1, 3650],
];
async function settingsView(box) {
  if (S.me.kind === 'app') return box.replaceChildren(h('p', {}, 'Open this server in a browser to change settings.'));
  const adm = S.me.admin, [users, has, srv] = adm ? await Promise.all([api('people'), api('ha/connections'), api('server')]) : [[], []];
  const mb = n => n < 1e6 ? `${Math.ceil(n / 1e3)} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(2)} GB`;
  if (S.view !== 'settings') return;
  const c = S.config, me = who(S.me.id), note = h('p.soft'), cErr = h('p.err'), pErr = h('p.err');
  const field = (label, help, control, unit) => h('label.field', {}, h('span', {}, label, help && h('small', {}, help)), h('span.ctl', {}, control, unit && h('em', {}, unit)));
  box.replaceChildren(h('.settings', {},
    h('section.group', {}, h('.title', {}, h('h1', {}, adm ? 'Family' : 'My phone'), adm && h('.row', {}, h('button', { onclick: () => personForm(null, users, true) }, icon('plus'), 'Invite a friend'), h('button.primary', { onclick: () => personForm(null, users) }, icon('plus'), 'Add family'))),
      h('.people', {}, (adm ? users : [me]).map(u => { const p = who(u.id) || u; return h('.person', {}, avatar(p),
        h('span.who', {}, h('strong', {}, u.name, !!u.admin && h('span.badge', {}, 'Admin'), !!u.child && h('span.badge', {}, 'Child'), u.role === 'friend' && h('span.badge.friend', {}, 'Friend')), h('span.fresh', {}, u.role === 'friend' ? `Sees ${u.sees.map(i => users.find(x => x.id === i)?.name).filter(Boolean).join(', ') || 'nobody'}. ${p.paired ? 'Phone connected' : 'No phone connected yet'}` : p.paired ? `${p.phone || 'Phone'} connected${p.app_version ? `, app ${appName(p.app_version)}` : ''}${srv?.app && p.app_version && appCode(p.app_version) < srv.app.code ? ', update waiting' : ''}` : 'No phone connected')),
        h('.row', {}, h('button' + (p.paired ? '' : '.primary'), { onclick: run(() => connectPhone(p, u.role === 'friend' && !p.paired)) }, icon('phone'), p.paired ? 'Replace phone' : u.role === 'friend' ? 'Get link' : 'Connect phone'), adm && h('button.round', { onclick: () => personForm(u, users), 'aria-label': `Edit ${u.name}` }, icon('edit')))); }))),
    adm && h('section.group', {}, h('h1', {}, 'Tracking'), h('form.fields', { onsubmit: async e => {
      e.preventDefault(); const f = e.target, b = { units: f.units.value, emergency_number: f.emergency_number.value, auto_update: f.auto_update.checked };
      for (const [k] of FIELDS) b[k] = +f[k].value;
      try { await api('config', 'PUT', b); cErr.textContent = ''; toast('Settings saved and sent to every phone'); } catch (x) { cErr.textContent = x.message; }
    } }, FIELDS.map(([k, l, unit, min, max, help]) => field(l, help, h('input', { type: 'number', name: k, min, max, required: true, value: c[k] }), unit)),
      field('Units', null, h('select', { name: 'units' }, h('option', { value: 'imperial', selected: c.units === 'imperial' }, 'Miles and feet'), h('option', { value: 'metric', selected: c.units === 'metric' }, 'Kilometers and meters'))),
      field('Emergency number', 'Offered as a call button after someone calls for help. Leave empty to hide it.', h('input', { name: 'emergency_number', value: c.emergency_number, pattern: '[0-9+*#]{0,15}', inputMode: 'tel' })),
      h('label.check.field', {}, h('input', { type: 'checkbox', name: 'auto_update', checked: c.auto_update !== false }), h('span', {}, 'Update the app on phones automatically', h('small', {}, 'Phones install each new build from this server when the app is closed.'))),
      cErr, h('.savebar', {}, h('button.primary', { type: 'submit' }, 'Save tracking settings')))),
    adm && h('section.group', {}, h('.title', {}, h('h1', {}, 'Home Assistant'),
      h('button', { onclick: run(async () => { const k = await api('ha/pair-code', 'POST', { origin: location.origin }); open(h('.pair', {}, h('h1', {}, 'Connect Home Assistant'), h('p', {}, 'In Home Assistant, open Settings, Devices & services, Add integration, choose Pring, and enter:'), codes(k), h('p.soft', {}, `The code works once, for ${k.minutes} minutes.`), h('.row', {}, h('button.primary', { onclick: () => { dlg.close(); drawPanel(); } }, 'Done')))); }) }, icon('plus'), 'Connect')),
      has.length ? h('.people', {}, has.map(x => h('.person', {}, h('.dot.place', {}, placeIcon('home')), h('span.who', {}, h('strong', {}, x.label), h('span.fresh', {}, `Last used ${ago(x.last_used)}`)), h('button.danger', { onclick: run(async () => { if (await ask(`Disconnect ${x.label}?`, 'It stops getting locations and calls for help until you connect it again.', 'Disconnect')) { await api('ha/connections/' + x.id, 'DELETE'); drawPanel(); } }) }, 'Disconnect')))) : h('p.soft', {}, 'Not connected.')),
    adm && h('section.group', {}, h('h1', {}, 'Server'),
      h('form.fields', { onsubmit: async e => { e.preventDefault(); const b = $('button', e.target); b.disabled = true; note.className = 'soft'; note.textContent = 'Saving and testing…';
        try { const r = await api('server/public-url', 'PUT', { url: e.target.url.value }); e.target.url.value = r.url || ''; note.className = r.ok ? 'good' : 'warn'; note.textContent = r.message; } catch (x) { note.className = 'err'; note.textContent = x.message; } b.disabled = false; } },
        h('label', {}, 'Address for phones', h('.searchbox', {}, h('input', { name: 'url', value: srv.public_url || '', placeholder: 'https://pring.example.com', autocomplete: 'off', inputMode: 'url' }), h('button.primary.wide', { type: 'submit' }, 'Save and test')), h('small', {}, 'The address that works from anywhere. Phones already connected move to it by themselves.')), note),
      srv.untrusted_proxy && h('p.warn', {}, `Your proxy at ${srv.untrusted_proxy} isn't trusted yet, so sign-ins aren't marked secure. Add it to PRING_TRUSTED_PROXIES in .env and restart Pring.`),
      h('dl.codes.status', {},
      h('dt', {}, 'Version'), h('dd', {}, srv.version),
      h('dt', {}, 'Android app'), h('dd', {}, srv.apk_built ? h('a', { href: '/download/pring.apk' }, 'Download') : 'Not built yet. Run: ./update.sh', srv.app && ` ${srv.app.name}`, srv.apk_built && `, built ${dayClock(srv.apk_built)}`),
      h('dt', {}, 'Stored positions'), h('dd', {}, srv.positions.toLocaleString(), srv.oldest && ` since ${new Date(srv.oldest).toLocaleDateString()}`),
      h('dt', {}, 'Disk space'), h('dd', {}, `${mb(srv.database_bytes)} of history, ${mb(srv.map_bytes)} of maps`))),
    h('section.group', {}, h('.title', {}, h('h1', {}, 'My sign-in'), h('button', { onclick: run(async () => { await api('logout', 'POST'); location.reload(); }) }, icon('exit'), 'Sign out')),
      h('form.fields', { onsubmit: async e => { e.preventDefault(); const f = e.target; try { await api('me/password', 'POST', { current: f.current.value, new: f.new.value }); f.reset(); pErr.textContent = ''; toast('Password changed. Other browsers were signed out.'); } catch (x) { pErr.textContent = x.message; } } },
        h('input', { type: 'text', autocomplete: 'username', value: S.me.username || '', hidden: true }),
        field('Current password', null, h('input', { type: 'password', name: 'current', required: true, autocomplete: 'current-password' })), field('New password', 'At least 10 characters.', h('input', { type: 'password', name: 'new', required: true, minLength: 10, autocomplete: 'new-password' })), pErr, h('.savebar', {}, h('button', { type: 'submit' }, 'Change password'))))));
}

/* ---- calls for help ---- */
/* One confirmation that a stray tap can't give: the button has to be held for two seconds. */
function holdToConfirm(title, text, label) {
  return new Promise(ok => {
    let timer, held = false;
    const finish = v => { clearTimeout(timer); dlg.close(); ok(v); };
    const down = () => { if (held) return; held = true; btn.classList.add('holding'); timer = setTimeout(() => finish(true), 2000); };
    const up = () => { held = false; clearTimeout(timer); btn.classList.remove('holding'); };
    const isKey = e => e.key === ' ' || e.key === 'Enter';
    let used = false;
    const btn = h('button.hold', { type: 'button', onpointerdown: e => { used = true; if (e.button === 0) down(); }, onpointerup: up, onpointerleave: up, onpointercancel: up, onblur: up, oncontextmenu: e => e.preventDefault(),
      onkeydown: e => { if (isKey(e)) { e.preventDefault(); used = true; down(); } }, onkeyup: e => { if (isKey(e)) { e.preventDefault(); up(); } },
      onclick: () => { if (!used) finish(true); used = false; } }, h('span', {}, label)); // a click with no press comes from a screen reader, which can't hold
    dlg.oncancel = () => { clearTimeout(timer); ok(false); };
    open(h('.pair', {}, h('h1', {}, title), h('p', {}, text), btn, h('button', { onclick: () => finish(false), autofocus: true }, 'Cancel')));
  });
}
async function callForHelp() {
  if (S.sos.some(s => s.user_id === S.me.id)) return;
  if (!await holdToConfirm('Call for help?', "This sounds an alarm on everyone's phone and shows them where your phone is. It does not contact emergency services.", 'Hold to call for help')) return;
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
  for (let n = 0; ; n++) {
    try { await api('sos', 'POST', { id }); return; }
    catch (e) { toast(`Not sent yet. ${e.message} Trying again.`); if (n > 60) throw e; await new Promise(r => setTimeout(r, 3000)); }
  }
}
function drawAlerts() {
  const kids = S.sos.map(s => {
    const p = who(s.user_id), mine = s.user_id === S.me.id, went = s.people.filter(x => x.responding).map(x => x.name), got = s.people.filter(x => x.delivered).length;
    return h('.sosbar', { role: 'alert' }, icon('alert'), h('.grow', {}, h('strong', {}, mine ? 'You called for help' : `${s.name} needs help`), h('span', {}, `Since ${clock(s.started)}${p?.fix ? `, ${whereText(p)}` : ''}. ${went.length ? `${went.join(', ')} responding.` : s.people.length ? `Reached ${got} of ${s.people.length} phones.` : 'No other phones are connected.'}`)),
      h('.row', {}, p?.fix && h('button', { onclick: () => go('person', p.id) }, 'Show on map'),
        !mine && !s.people.some(x => x.user_id === S.me.id && x.responding) && h('button', { onclick: run(() => api(`sos/${s.id}/reply`, 'POST', { state: 'responding' })) }, "I'm responding"),
        (mine || S.me.admin) && h('button.ghosted', { onclick: run(async () => { if (await ask('End this call for help?', 'Every phone stops alerting.', 'End it')) await api(`sos/${s.id}/end`, 'POST'); }) }, 'End')));
  });
  if (!S.live && S.people.length) kids.unshift(h('.offline', {}, icon('alert'), native ? `Offline. Showing what this phone saved${S.asOf ? ` ${now() - S.asOf < 72e6 ? `at ${clock(S.asOf)}` : dayClock(S.asOf)}` : ''}.` : 'Not connected to the server. Trying again. Positions may be out of date.'));
  // Apps from before 1.2 show this page straight from the server and can't update themselves yet.
  if (S.me?.kind === 'app' && !native) kids.push(h('.offline', {}, icon('phone'), `One last update by hand: open ${S.config.public_url || location.origin}/download/pring.apk in this phone's browser and install it. After that the app updates itself.`));
  $('#alerts').replaceChildren(...kids);
  if ($('.sosbtn')) $('.sosbtn').hidden = S.sos.some(s => s.user_id === S.me.id);
  document.title = S.sos.length ? `HELP: ${S.sos.map(s => s.name).join(', ')}` : S.config.app_name || 'Pring';
}

/* ---- sign-in, setup, pairing page ---- */
function gate(title, ...kids) {
  document.body.classList.add('gated');
  app.replaceChildren(h('main.gate', {}, h('header', {}, h('img', { src: '/static/icon.svg', alt: '' }), h('h1', {}, title)), ...kids));
}
function authForm(fields, button, path) {
  const err = h('p.err');
  return h('form', { onsubmit: async e => { e.preventDefault(); const b = Object.fromEntries(new FormData(e.target)); try { await api(path, 'POST', b); location.pathname === '/manage' ? location.reload() : location.replace('/'); } catch (x) { err.textContent = x.message; } } },
    fields.map(([name, label, help, extra]) => h('label', {}, label, h('input', { name, required: true, ...extra }), help && h('small', {}, help))), err, h('button.primary', { type: 'submit' }, button));
}
function pairPage(info) {
  const code = decodeURIComponent(location.hash.slice(1));
  if (!code) return gate(info.name, h('p', {}, 'Scan the code shown on the server again. This link is missing its code.'));
  gate(`Connect this phone to ${info.name}`,
    info.apk ? h('a.btn', { href: '/download/pring.apk' }, '1. Install the app') : h('p.err', {}, "The Android app hasn't been built on this server yet."),
    h('p.soft', {}, 'Open the download when it finishes and allow the install. Then come back to this page.'),
    h('a.btn.primary', { href: `pring://pair?server=${encodeURIComponent(location.origin)}&code=${encodeURIComponent(code)}` }, '2. Connect this phone'),
    h('p', {}, 'Once connected, this phone shares its location with the people on this server that its admin allows, and a notification shows the whole time it does.'),
    h('p.soft', {}, 'Code: ', h('code', {}, code)));
}

async function start() {
  if (native) { S.me = await api('me'); return startMap(); }
  const info = await api('info');
  if (location.pathname === '/pair') return pairPage(info);
  if (info.needs_setup) return gate(`Set up ${info.name}`, h('p', {}, "Enter the setup code from the server's log. You become the first admin."), authForm([
    ['code', 'Setup code', 'Run: docker compose logs pring', { autocomplete: 'off', autocapitalize: 'characters' }], ['name', 'Your name', null, { autocomplete: 'given-name', maxLength: 40 }],
    ['username', 'Username', null, { autocomplete: 'username', minLength: 2 }], ['password', 'Password', 'At least 10 characters.', { type: 'password', autocomplete: 'new-password', minLength: 10 }]], 'Finish setup', 'setup'));
  try { S.me = await api('me'); } catch { return gate(info.name, authForm([['username', 'Username', null, { autocomplete: 'username' }], ['password', 'Password', null, { type: 'password', autocomplete: 'current-password' }]], 'Sign in', 'login')); }
  return startMap();
}
async function startMap() {
  const st = await api('state');
  S.config = st.config; S.skew = st.saved ? 0 : st.now - Date.now();
  const nav = (v, t, i) => { const b = h('button', { onclick: () => go(v) }, icon(i), h('span', {}, t)); b.dataset.v = v; return b; };
  const inApp = S.me.kind === 'app';
  const top = h('.top', {}, h('button.handle', { 'aria-label': 'Resize the panel' }), h('.brand', {}, h('img', { src: '/static/icon.svg', alt: '' }), h('span', {}, S.config.app_name)),
    h('nav', {}, nav('people', 'Family', 'people'), nav('places', 'Places', 'pin'), S.me.kind === 'web' && nav('settings', 'Settings', 'sliders')));
  const panel = h('aside.panel', {}, top, h('.scroll'));
  document.body.classList.toggle('in-app', inApp);
  app.replaceChildren(h('.shell.v-people', {}, h('main', { id: 'map' }), h('.tools', {}, h('button', { onclick: fitAll, 'aria-label': 'Show everyone', title: 'Show everyone' }, icon('fit')),
    h('.zoom', {}, h('button', { onclick: () => map.zoomIn(), 'aria-label': 'Zoom in' }, icon('plus')), h('button', { onclick: () => map.zoomOut(), 'aria-label': 'Zoom out' }, h('span.minus'))), !inApp && h('button.sosbtn', { onclick: run(callForHelp), 'aria-label': 'Call for help', title: 'Call for help' }, 'SOS')), panel));
  makeSheet(top, panel); snap(1);
  makeMap($('#map')); receive({ type: 'state', ...st }); drawPanel(); connect();
  if (location.pathname === '/manage' && S.me.kind === 'web') go('settings');
  setInterval(() => { if (S.view === 'people') drawPanel(); if (S.view === 'person') { drawHead(); if (S.scrub == null) describe(); } drawPins(); }, 10000);
}
start().catch(e => gate('Something went wrong', h('p', {}, e.message), h('button', { onclick: () => location.reload() }, 'Try again')));
