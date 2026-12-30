import { face, AVATAR_NAMES, PET_KEYS, PEOPLE_KEYS, TONE_KEYS, TONE_COLOR, PLACE_ICONS, CATEGORIES, SYMBOLS } from './family.js';
import { LIB_PEOPLE, LIB_PICTURES, LIB_SYMBOLS, LIB_PLACES } from './library.js';
const L = window.L;
const $ = (s, r = document) => r.querySelector(s);
const app = $('#app'), dlg = $('#dialog');

/* ---- small helpers ---- */
/* What an element does lives in a list of its own, so patch() can give an element that stays the newest version. */
function listen(el, type, fn) {
  el.does ??= {}; el.wired ??= new Set();
  if (!el.wired.has(type)) { el.wired.add(type); el.addEventListener(type, e => el.does[type]?.call(el, e)); }
  el.does[type] = fn;
}
/* Brings a box up to date by changing only what differs. Nothing that stays the same is taken out and put back, so the list doesn't
   jump, buttons keep their hover and focus, and a tap that is under way still lands. */
function patch(box, ...kids) {
  const olds = [...box.childNodes], used = new Set();
  const same = (a, b) => a.nodeName === b.nodeName && a.dataset?.key === b.dataset?.key && a.classList?.[0] === b.classList?.[0];
  let at = box.firstChild;
  for (let n of kids.flat()) {
    if (n == null || n === false || n === '') continue;
    if (!(n instanceof Node)) n = document.createTextNode(n);
    let el = olds.find(o => !used.has(o) && same(o, n));
    if (el) { used.add(el); renew(el, n); } else el = n;
    if (el === at) at = at.nextSibling; else box.insertBefore(el, at);
  }
  for (const o of olds) if (!used.has(o)) o.remove();
}
function renew(a, b) {
  if (a === b) return;
  if (!(a instanceof Element)) { if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue; return; }
  for (const { name } of [...a.attributes]) if (!b.hasAttribute(name)) a.removeAttribute(name);
  for (const { name, value } of [...b.attributes]) if (a.getAttribute(name) !== value) a.setAttribute(name, value);
  for (const type in a.does) if (!b.does?.[type]) delete a.does[type];
  for (const type in b.does) listen(a, type, b.does[type]);
  patch(a, ...b.childNodes);
}
function h(tag, props = {}, ...kids) {
  const [name, ...cls] = tag.split('.');
  const el = document.createElement(name || 'div');
  if (cls.length) el.className = cls.join(' ');
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) listen(el, k.slice(2), v);
    else if (k === 'style') for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x);
    else if (k in el && k !== 'list' && k !== 'form') el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter(x => x != null && x !== false));
  return el;
}
const COLORS = ['#1769C7', '#D6452F', '#1B7F4C', '#C2347A', '#A35200', '#6A4BC4', '#0E7C86', '#8A5A2B'];
const ICONS = {
  layers: '<path d="M12 3.5l9 5-9 5-9-5zM3.5 13l8.5 4.7 8.5-4.7M3.5 17l8.5 4.7 8.5-4.7"/>',
  chat: '<path d="M4 5h16v11H11l-5 4v-4H4z"/><path d="M8.5 9h7M8.5 12h4"/>', send: '<path d="M4 12l16-8-5 16-3.5-6.5z"/><path d="M11.5 13.5L20 4"/>', flag: '<path d="M6 21V4h12l-3 4 3 4H6"/>',
  loud: '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>', bed: '<path d="M3 19v-13M3 16h18v3M21 16v-3a3 3 0 0 0-3-3h-8v6"/><circle cx="6.5" cy="12" r="1.5"/>',
  back: '<path d="M15 18l-6-6 6-6"/>', bell: '<path d="M6 9a6 6 0 1 1 12 0c0 5 2 6 2 7H4c0-1 2-2 2-7M10 20a2 2 0 0 0 4 0"/>',
  go: '<path d="M3 11l18-8-8 18-2-8z"/>', pin: '<path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
  people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-4 3-6 6.5-6s6 2 6.5 6M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14.5c2 .8 3.2 2.6 3.5 5.5"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>', plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>', clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>', move: '<path d="M6 17l5-5-5-5M13 17l5-5-5-5"/>',
  fit: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>', phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18h2"/>',
  map: '<path d="M9 4L3 6.5V20l6-2.5 6 2.5 6-2.5V4l-6 2.5zM9 4v13.5M15 6.5V20"/>', list: '<path d="M12 4a8.5 8.5 0 1 1-8 5.5M4 4v5.5h5.5M12 8v4.5l3 2"/>', car: '<path d="M4 16v-4l2-5.5h12L20 12v4zM4 12h16M7 16v2.5M17 16v2.5"/>', shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9.5C7.5 20 4 17 4 12V6z"/>', server: '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5v.1M8 16.5v.1"/>', disk: '<path d="M12 3v10M8 9.5l4 4 4-4M4 16v4h16v-4"/>', lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>', next: '<path d="M9 6l6 6-6 6"/>', camera: '<path d="M4 8h3.5L9 5.5h6L16.5 8H20v11H4z"/><circle cx="12" cy="13" r="3.5"/>', search: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/>', alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16.2v.1"/>', exit: '<path d="M13 4h6v16h-6M10 8l-4 4 4 4M6 12h9"/>', save: '<path d="M6 4h12v16l-6-4-6 4z"/>',
  home: '<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/>', smile: '<circle cx="12" cy="12" r="9"/><path d="M8.5 14c1.5 2.5 5.5 2.5 7 0M9 9.5v.1M15 9.5v.1"/>', check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', help: '<path d="M12 3l10 17.5H2z"/><path d="M12 10v4.5M12 17.5v.1"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>', key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8-8M16 7l3 3"/>', target: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>', belloff: '<path d="M6 9a6 6 0 0 1 9.5-4.9M18 10c.2 4 2 5.300 2 6H9M10 20a2 2 0 0 0 4 0M4 16c0-1 2-2 2-7M4 3l16 18"/>', stop: '<circle cx="12" cy="12" r="3.5"/><circle cx="12" cy="12" r="8.5"/>',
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
  else if (m.live) { S.live = true; receive(m.live); if (m.live.type !== 'message') sendFaces(); }
  else if (m.open) { const [v, id] = [].concat(m.open); if (v === 'suggest') run(() => openSuggestion(id))(); else if (v !== 'person' || who(id)) go(v, v === 'messages' && id == null ? 'all' : id); }
  else if (m.conversationSync) syncConversation();
  else if (m.back) goBack();
  else if (m.status) { const was = S.phone?.hide_ok; S.phone = m.status; drawHeader(); if (was !== undefined && was !== m.status.hide_ok && S.view === 'settings' && S.section === 'phone') drawPanel(); } // back from Android's settings
  else if (m.local) receive({ type: 'person', person: m.local });
  else if (m.online === false && S.live) { S.live = false; S.asOf = Date.now(); offline(); }
};
const askNative = (path, method, body) => new Promise(ok => { const id = ++calls; waiting.set(id, ok); native.postMessage(JSON.stringify({ id, path, method, body })); });
async function api(path, method = 'GET', body) {
  if (native) {
    const m = await askNative(path, method, body);
    if (m.locked) S.me.admin = false;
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
const S = { me: null, people: [], places: [], sos: [], config: {}, skew: 0, view: 'people', sel: null, hist: null, scrub: null, pings: {}, live: false, asOf: 0, unread: 0 };
const who = id => S.people.find(p => p.id === id);
const isStale = p => !p.local && (!p.last_seen || ref() - p.last_seen > S.config.offline_after_s * 1000);
const about = t => (t.eta_from === 'navigation' ? '' : 'about ') + clock(t.eta);
const tripText = t => `On the way${t.name ? ` to ${t.name}` : ''}${t.eta ? `, arrives ${about(t)}` : ''}`;
const offText = p => p.off_until && `Off ${p.off_until === localInput(now()).slice(0, 10) ? 'today' : `until ${new Date(p.off_until + 'T12:00').toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}`}`;
const atHome = p => p.spot?.kind === 'place' && S.places.find(x => x.id === p.spot.place_id)?.category === 'home';
function whereText(p) {
  if (!p.paired && !p.fix) return 'No phone connected';
  if (p.gps === 'no_permission') return "The app isn't allowed to use location";
  if (p.gps === 'off') return 'Location is turned off on their phone';
  if (!p.fix) return 'Waiting for a first location';
  if (!p.spot) return p.fix.speed > 1 ? `On the move at ${speed(p.fix.speed)}` : 'Away from saved places';
  const t = span((p.local ? now() : ref()) - p.spot.since);
  if (p.spot?.kind === 'place') return atHome(p) && (p.local ? now() : ref()) - p.spot.since >= 36e5 ? p.spot.name : `${p.spot.name} for ${t}`; // hours at home are no news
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
const freshText = p => p.local ? 'Live from this phone' : !p.last_seen ? '' : !S.live && S.asOf ? `As of ${now() - p.last_seen < 72e6 ? clock(p.last_seen) : dayClock(p.last_seen)}` : isStale(p) ? `No signal, last seen ${ago(p.last_seen)}` : ref() - p.last_seen < 9e4 ? 'Updated just now' : `Updated ${ago(p.last_seen)}`;

/* ---- live connection ---- */
let sock, lost, retry = 1000;
function connect() {
  if (native) return native.postMessage(JSON.stringify({ watch: true }));
  sock = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/ws`);
  sock.onmessage = e => { const m = JSON.parse(e.data); receive(m); if (m.type === 'state' || m.type === 'person') sendFaces(); };
  sock.onclose = e => {
    if (e.code === 4401) return location.reload();
    S.redo = true; // something may have been missed
    if (S.live && !lost) { const at = Date.now(); lost = setTimeout(() => { S.live = false; S.asOf = at; offline(); }, 4000); } // most drops are over in a second
    setTimeout(connect, retry); retry = Math.min(retry * 2, 20000);
  };
}
function offline() { drawAlerts(); drawPins(); if (S.view === 'people') drawPanel(); if (S.view === 'person') drawHead(); }
function receive(m) {
  if (m.type === 'state') {
    clearTimeout(lost); lost = null;
    const back = !S.live || S.redo; S.redo = false;
    const first = !S.people.length;
    Object.assign(S, { people: m.people, places: m.places, sos: m.sos, config: m.config, role: m.role || 'family', mayAdmin: !!m.may_admin, grown: m.grown !== false, unread: m.unread || 0, live: !m.saved });
    drawBadge(); if (back) S.messagesStale = true;
    if (m.saved) { S.asOf = m.now; S.redo = true; } else S.skew = m.now - Date.now();
    if (back && !m.saved) tiles?.redraw();
    retry = 1000;
    if (S.view === 'person' && S.sel && !who(S.sel)) go('people');
    drawPlaces(); drawAlerts();
    if (first) fitAll();
    if (['people', 'places', 'person', 'messages'].includes(S.view)) drawPanel();
    if (S.view === 'person') loadHistory();
  } else if (m.type === 'person') {
    if (m.person.local) { // our own position, straight from this phone's GPS while the server is out of reach
      const old = who(m.person.id), f = m.person.fix, at = S.places.find(p => map.distance([p.lat, p.lon], [f.lat, f.lon]) <= p.radius);
      m.person.spot = at ? { kind: 'place', place_id: at.id, name: at.name, since: old?.spot?.place_id === at.id ? old.spot.since : now() } : null;
    }
    const i = S.people.findIndex(p => p.id === m.person.id);
    if (i < 0) S.people.push(m.person); else S.people[i] = m.person;
    drawPins();
    if (S.view === 'people') drawPanel();
    if (S.sel === m.person.id && S.view === 'person') { drawHead(); follow(m.person); keepInView(m.person); }
    const box = $('.devicebox'); if (dlg.open && box?.uid === m.person.id) box.refresh();
  } else if (m.type === 'ping_update') {
    const p = m.ping;
    if (S.pings[p.to_user] === undefined && p.from_user !== S.me.id) return;
    if (p.stopped && !p.answered) delete S.pings[p.to_user]; else S.pings[p.to_user] = p; drawPins();
    if (p.answered && who(p.to_user)) toast(`${who(p.to_user).name} answered your ping`);
    if (S.view === 'people') drawPanel();
    if (S.sel === p.to_user) drawHead();
    setTimeout(() => { if (S.pings[p.to_user]?.id === p.id) { delete S.pings[p.to_user]; drawPins(); if (S.view === 'people') drawPanel(); if (S.sel === p.to_user && S.view === 'person') drawHead(); } }, p.answered ? 15000 : p.loud ? 150000 : 60000);
  } else if (m.type === 'suggest') { loadSuggestions();
  } else if (m.type === 'message') {
    S.unread = m.unread; drawBadge();
    mergeMessages([m.message]);
    if (S.view === 'messages' && inConversation(m.message)) drawThread(); else if (m.message.from_user !== S.me.id && !m.message.read.includes(S.me.id) && now() - m.message.ts < 60000) toast(`${m.message.from_name}: ${m.message.text}`);
  } else if (m.type === 'event') {
    if (S.view === 'activity' && S.feed) { S.feed.unshift(m.event); drawFeed(); }
  } else if (m.type === 'sos') {
    S.sos = S.sos.filter(s => s.id !== m.sos.id);
    if (!m.sos.ended) S.sos.push(m.sos); else toast(`${m.sos.name}'s call for help was ended by ${m.sos.ended_by}.`);
    drawAlerts(); drawPins();
  }
}

/* ---- map ---- */
let map, tiles, pins = {}, placeLayer, tripLayer, trail, ghost, halo, draft;
const phoneSize = matchMedia('(max-width:760px)');
/* The panel, sheet and time bar float over the map: keep what matters in the part you can see. */
function clear() {
  const m = $('#map').getBoundingClientRect(), p = $('.panel').getBoundingClientRect(), d = $('.shell > .ribbon')?.getBoundingClientRect();
  if (phoneSize.matches) return { paddingTopLeft: [40, 70], paddingBottomRight: [40, Math.min(m.bottom - p.top, m.height * .7) + 30] };
  return { paddingTopLeft: [Math.min(p.right - m.left, m.width * .6) + 50, 70], paddingBottomRight: [70, (d ? m.bottom - d.top : 0) + 50] };
}
const look = (at, zoom, animate = true) => map.fitBounds([at, at], { ...clear(), maxZoom: zoom, animate });
function visibleCenter() { const c = clear(), z = map.getSize(); return map.containerPointToLatLng([(c.paddingTopLeft[0] + z.x - c.paddingBottomRight[0]) / 2, (c.paddingTopLeft[1] + z.y - c.paddingBottomRight[1]) / 2]); }
/* Street map, aerial photos, or photos with street names. Remembered on this device. */
const LAYERS = { street: ['Street', 'Roads, names and most buildings'], photo: ['Satellite', 'Photos from the air'], hybrid: ['Hybrid', 'Photos with roads and names'] };
const layersOk = () => S.config.map_layers?.length > 1 && (!native || !!S.phone?.layers);
function remembered() { try { const k = localStorage.getItem('layer'); return LAYERS[k] ? k : 'street'; } catch { return 'street'; } }
function setLayer(k) {
  if (native && !S.phone) S.wantLayer = k; // an app from before 1.10 can only show streets; it hasn't said yet
  if (!layersOk()) k = 'street';
  if (tiles && S.layer === k) return;
  S.layer = k; tiles?.remove(); map.getContainer().classList.toggle('photo', k !== 'street');
  const credit = [k !== 'photo' && S.config.tile_attribution, k !== 'street' && S.config.photo_attribution].filter(Boolean).join(' | ');
  tiles = L.tileLayer(`/tiles/${k === 'street' ? '' : k + '/'}{z}/{x}/{y}.png`, { maxZoom: 19, attribution: credit }).addTo(map);
  document.querySelectorAll('.layers button').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === k));
}
function pickLayer(k) { setLayer(k); try { localStorage.setItem('layer', k); } catch { /* then it starts with streets next time */ } showLayers(false); }
function showLayers(on) { $('.layers').hidden = !on; $('#layerbtn').setAttribute('aria-expanded', on); if (on) $(`.layers [data-v=${S.layer}]`)?.focus(); }
function layerButton() { const b = $('#layerbtn'); if (b) b.hidden = !layersOk(); if (S.wantLayer && layersOk()) { setLayer(S.wantLayer); } }
function makeMap(el) {
  map = L.map(el, { zoomControl: false, maxZoom: 19 }).setView([39.5, -98.35], 4);
  map.attributionControl.setPrefix(false).setPosition('topright');
  setLayer(remembered());
  placeLayer = L.layerGroup().addTo(map); tripLayer = L.layerGroup().addTo(map); trail = L.layerGroup().addTo(map);
  new ResizeObserver(() => map.invalidateSize()).observe(el);
  const names = () => el.classList.toggle('far', map.getZoom() < 13);
  map.on('dragstart', () => { if (S.follow) setFollow(false); });
  map.on('zoomstart', () => whoPopup?.remove());
  map.on('zoomend', () => { drawPins(); names(); }); names();
  map.on('click movestart', () => { if (!$('.layers').hidden) showLayers(false); });
  map.on('click', e => { if (draft) { draft.at = e.latlng; drawDraft(); } });
}
/* Every icon sits exactly where its person is. People whose icons would cover each other share one stack. */
const PIN = 38, STACK_PX = 26, PEEK = 7;
function stacks() {
  const out = [], first = p => S.sos.some(s => s.user_id === p.id) ? 0 : S.sel === p.id ? 1 : 2;
  for (const p of S.people.filter(p => p.fix).sort((a, b) => first(a) - first(b))) {
    const px = map.latLngToLayerPoint([p.fix.lat, p.fix.lon]), g = out.find(g => g.px.distanceTo(px) < STACK_PX);
    if (g) g.people.push(p); else out.push({ px, people: [p] });
  }
  return out;
}
let whoPopup;
function choose(people) {
  const at = [people[0].fix.lat, people[0].fix.lon];
  whoPopup = L.popup({ className: 'whopop', closeButton: false, offset: [0, -14], minWidth: 200, maxWidth: 280, autoPanPaddingTopLeft: clear().paddingTopLeft }).setLatLng(at)
    .setContent(h('.whos', {}, people.map(p => h('button', { onclick: () => { whoPopup?.remove(); go('person', p.id); } }, avatar(p), h('span', {}, h('strong', {}, p.name), h('small', {}, whereText(p))))))).openOn(map);
}
function drawPins() {
  if (!map) return;
  const seen = new Set(), groups = stacks();
  for (const { people } of groups) {
    const p = people[0], some = f => people.some(f), id = String(p.id);
    seen.add(id);
    const help = S.sos.some(s => s.user_id === p.id), ringing = some(q => S.pings[q.id] && !S.pings[q.id].answered);
    const heading = people.length === 1 && !isStale(p) && p.fix.speed > 1 && p.fix.bearing != null;
    const at = [p.fix.lat, p.fix.lon], behind = people.slice(1, 3), names = people.map(q => q.trip?.eta ? `${q.name}, ${clock(q.trip.eta)}` : q.name);
    const el = h('.pin' + (help ? '.help' : '') + (help || ringing ? '.rings' : '') + (S.sel === p.id ? '.chosen' : ''), { style: { '--c': p.color } },
      heading && h('.heading', { style: { rotate: `${Math.round(p.fix.bearing / 5) * 5}deg` } }),
      behind.map((q, i) => h('.under', { style: { translate: `${(i + 1) * PEEK}px ${(i + 1) * -PEEK / 2}px`, zIndex: -1 - i } }, avatar(q))).reverse(),
      avatar(p), people.length > 1 && h('span.count', {}, people.length), h('span.tag', {}, names.length > 3 ? `${names[0]} and ${names.length - 1} others` : names.join(', ')));
    const mark = L.divIcon({ className: 'pinbox', html: el, iconSize: [PIN, PIN], iconAnchor: [PIN / 2, PIN / 2] });
    const key = el.outerHTML, title = names.join(', '); let pin = pins[id];
    if (!pin) pin = pins[id] = L.marker(at, { icon: mark, title, alt: title, zIndexOffset: 500 }).addTo(map).on('click', () => pin.people.length > 1 ? choose(pin.people) : go('person', p.id));
    else {
      if (pin.key !== key) { pin.options.title = pin.options.alt = title; pin.setIcon(mark); }
      if (!pin.getLatLng().equals(at)) { const m = pin.getElement(); m?.classList.add('glide'); pin.setLatLng(at); setTimeout(() => m?.classList.remove('glide'), 900); }
    }
    pin.key = key; pin.people = people;
  }
  for (const id in pins) if (!seen.has(id)) { pins[id].remove(); delete pins[id]; }
  tripLayer.clearLayers();
  for (const p of S.people) if (p.trip?.lat != null && p.fix) {
    L.polyline([[p.fix.lat, p.fix.lon], [p.trip.lat, p.trip.lon]], { color: p.color, weight: 3, dashArray: '2 8', interactive: false }).addTo(tripLayer);
    if (!p.trip.place_id) L.marker([p.trip.lat, p.trip.lon], { icon: L.divIcon({ className: 'spotbox', html: h('.spot.goal', { style: { '--c': p.color } }, h('span', {}, icon('flag')), h('b', {}, p.trip.name || 'Destination')), iconSize: [26, 26], iconAnchor: [13, 13] }), interactive: false, keyboard: false }).addTo(tripLayer);
  }
  // A place with people on it moves up just enough to stay readable.
  placeLayer.eachLayer(m => m.spot && m.spot.classList.toggle('lift', groups.some(g => g.px.distanceTo(map.latLngToLayerPoint(m.getLatLng())) < 30)));
  halo?.remove(); halo = null;
  const s = S.view === 'person' && who(S.sel);
  if (s?.fix?.acc > 10) halo = L.circle([s.fix.lat, s.fix.lon], { radius: s.fix.acc, color: s.color, weight: 1, fillOpacity: .12, interactive: false }).addTo(map);
}
function drawPlaces() {
  if (!map) return;
  placeLayer.clearLayers();
  for (const p of S.places) {
    L.circle([p.lat, p.lon], { radius: p.radius, color: '#1B7F4C', weight: 2, fillColor: '#4CC38A', fillOpacity: .18, interactive: false }).addTo(placeLayer);
    const spot = h('.spot', {}, h('span', {}, placeIcon(p.icon)), h('b', {}, p.name));
    L.marker([p.lat, p.lon], { icon: L.divIcon({ className: 'spotbox', html: spot, iconSize: [26, 26], iconAnchor: [13, 13] }), interactive: false, keyboard: false }).addTo(placeLayer).spot = spot;
  }
  drawPins();
}
function fitAll() {
  const pts = S.people.filter(p => p.fix).map(p => [p.fix.lat, p.fix.lon]).concat(S.places.map(p => [p.lat, p.lon]));
  if (pts.length) map.fitBounds(pts, { ...clear(), maxZoom: 16 });
}

/* ---- navigation ---- */
function go(view, id = null) {
  if (view !== 'settings') S.section = null; else if (S.view === 'settings' && !id) S.section = null;
  if (view === 'settings') { S.section = id; id = null; }
  clearTimeout(histTimer); // or it would soon ask for the history of nobody
  whoPopup?.remove();
  if (view === 'messages') S.chatTarget = id == null ? null : String(id);
  S.view = view; syncConversation(); S.sel = id; S.hist = null; S.scrub = null; win = null; stopDraft();
  trail.clearLayers(); ghost?.remove(); ghost = null;
  $('.shell').className = 'shell v-' + view;
  $('.ribbon')?.remove();
  drawPanel(); drawPins(); $('.scroll').scrollTop = 0;
  drawHeader();
  if (phoneSize.matches) snap(1);
  if (view === 'people') fitAll();
  if (view === 'person') {
    const p = who(id);
    if (p.fix) look([p.fix.lat, p.fix.lon], Math.max(map.getZoom(), 15));
    loadHistory();
  }
  setFollow(view === 'person');
}

/* Android's back button: closes what is open, then returns to the map, then leaves the app. */
function goBack() {
  if (dlg.open) { dlg.dispatchEvent(new Event('cancel')); dlg.close(); }
  else if (draft) { stopDraft(); drawPanel(); }
  else if (S.view === 'settings' && S.section) go('settings');
  else if (S.view !== 'people') go('people');
  else api('app/background', 'POST');
}

/* The sheet on phones: drag or tap the handle between low, half and full height. */
let level = 1;
function snap(n) { level = Math.max(0, Math.min(2, n)); const s = $('.shell'); s.style.setProperty('--sheet', [`${$('.top').offsetHeight + 8}px`, S.view === 'people' ? '47%' : '54%', '96%'][level]); s.dataset.level = level; }
function makeSheet(grab, panel) {
  let from = null, moved = false;
  grab.addEventListener('pointerdown', e => { if (!phoneSize.matches || (e.target.closest('button') && !e.target.closest('.handle'))) return; from = { y: e.clientY, h: panel.offsetHeight }; moved = false; grab.setPointerCapture(e.pointerId); });
  grab.addEventListener('pointermove', e => { if (!from) return; const d = from.y - e.clientY; if (Math.abs(d) < 5 && !moved) return; moved = true; panel.classList.add('drag'); $('.shell').style.setProperty('--sheet', `${Math.max(30, Math.min(panel.parentElement.offsetHeight * .96, from.h + d))}px`); });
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
  const shown = `${S.view}/${S.view === 'person' ? S.sel : ''}`, still = box.shown === shown; box.shown = shown; // only refreshing what is on screen?
  const fill = kids => still ? patch(box, ...kids) : box.replaceChildren(...kids.flat().filter(x => x != null && x !== false));
  if (S.view === 'people') fill(peopleView());
  else if (S.view === 'person' && still) { drawHead(); drawLog(); }
  else if (S.view === 'person') { const dock = $('.dockslot .ribbon'); const drive = $('.drive', box); box.replaceChildren(h('.head'), h('.dockslot', {}, dock), h('.hist'), drive?.dataset.who == S.sel ? drive : driveBox()); drawHead(); drawLog(); }
  else if (S.view === 'places') { if (!draft) fill(placesView()); }
  else if (S.view === 'activity') activityView(box);
  else if (S.view === 'messages') messagesView(box);
  else settingsView(box);
  box.scrollTop = top;
  if (had) $(`[data-key="${had}"]`)?.focus({ preventScroll: true });
  document.querySelectorAll('.tabsbar button').forEach(b => b.setAttribute('aria-current', b.dataset.v === (S.view === 'person' ? 'people' : S.view)));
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
  if (waiting && x.loud && x.id) { const b = h('button.ping.busy', { onclick: run(() => api(`pings/${x.id}/stop`, 'POST')) }, icon('loud'), 'Stop ringing'); b.dataset.key = 'ping' + p.id; return b; }
  const b = h('button.ping' + (waiting ? '.busy' : ''), { disabled: !!waiting || !S.live, onclick: run(() => sendPing(p)) }, icon(x?.answered ? 'check' : 'bell'), S.live ? label || PING.of(p.id) : 'Offline');
  b.dataset.key = 'ping' + p.id; return b;
}
const canConnect = p => (S.me.kind === 'web' || S.me.admin) && (S.me.admin || p.id === S.me.id);
function peopleView() {
  const alone = S.people.length < 2;
  const people = [...S.people].sort((a, b) => (a.id === S.me.id) - (b.id === S.me.id)); // me last: I know where I am
  const me = who(S.me.id);
  return [
    me && h('.quick', {}, keyed(h('button', { disabled: !S.live, onclick: checkIn }, icon('check'), 'Check in'), 'checkin'),
      keyed(me.trip ? h('button.on', { onclick: tripForm }, icon('go'), me.trip.eta ? `Arriving ${clock(me.trip.eta)}` : 'On my way') : h('button', { disabled: !S.live, onclick: tripForm }, icon('go'), 'On my way'), 'trip')),
    h('.family', {}, people.map(p => {
      const open = h('button.person', { onclick: () => go('person', p.id) }, avatar(p),
        h('span.who', {}, h('strong', {}, h('span.name', {}, p.name), p.id === S.me.id ? h('span.badge', {}, 'You') : p.role === 'friend' && S.role !== 'friend' && h('span.badge', {}, 'Friend'), battery(p)), h('span.where' + (p.trip ? '.trip' : ''), {}, icon(p.trip ? 'go' : whereIcon(p)), h('span', {}, p.trip ? `${p.trip.name ? `To ${p.trip.name}` : 'On the way'}${p.trip.eta ? `, ${about(p.trip)}` : ''}` : whereText(p))), h('span.fresh', {}, [offText(p), freshText(p)].filter(Boolean).join('. '))));
      open.dataset.key = 'p' + p.id;
      const day = h('button.past', { onclick: () => go('person', p.id) }, icon('clock'), 'Past day'); day.dataset.key = 'day' + p.id;
      return keyed(h('.member', { style: { '--c': p.color } }, open, h('.actions', {},
        p.id === S.me.id ? h('button.mine', { onclick: lookForm }, icon('smile'), 'My icon') : p.paired && pingButton(p),
        !p.paired && canConnect(p) && h('button.ping', { onclick: run(() => connectPhone(p)), title: `Connect ${p.name}'s phone` }, icon('phone'), 'Connect'), day)), 'm' + p.id);
    }), alone && h('.member.invite', {}, h('strong', {}, 'Add your family'), h('p', {}, 'Pings, live places and calls for help start working once someone else has the app.'),
      S.me.admin ? h('button.ping', { onclick: run(async () => personForm(null, await api('people'))) }, icon('plus'), 'Add a person') : h('p.soft', {}, 'An admin can add people from a browser.'))),
  ];
}
const keyed = (el, k) => { el.dataset.key = k; return el; };
/* ---- check in, on my way, getting someone's attention ---- */
function checkIn() {
  const err = h('p.err');
  open(h('.pair', {}, h('h1', {}, 'Check in'), h('p', {}, "Tells everyone who can see you that you're OK, and where you are."), h('form', { onsubmit: async e => {
    e.preventDefault(); try { await api('checkin', 'POST', { message: e.target.message.value.trim() }); dlg.close(); toast("Your family knows you're OK"); } catch (x) { err.textContent = x.message; }
  } }, h('label', {}, 'Add a note', h('input', { name: 'message', maxLength: 140, autocomplete: 'off', placeholder: 'Optional' })), err, h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.primary', { type: 'submit' }, "I'm here and I'm OK")))));
}
/* A search box that answers while you type, closest first. It looks around where you are, unless the map shows somewhere far away. */
function placeSearch(label, placeholder, use, special) {
  const list = h('.found', { 'aria-live': 'polite' }), me = who(S.me.id); let turn = 0, timer;
  const elsewhere = () => { const c = visibleCenter(); return map.getZoom() >= 13 && me?.fix && map.distance(c, [me.fix.lat, me.fix.lon]) > 5e4 ? `&lat=${c.lat.toFixed(1)}&lon=${c.lng.toFixed(1)}` : ''; };
  const pick = r => { turn++; clearTimeout(timer); list.replaceChildren(); use(r, list); };
  const find = async (q, typing) => {
    const mine = ++turn; clearTimeout(timer);
    if (!typing) list.replaceChildren(h('p.soft', {}, 'Searching…'));
    try {
      const found = await api(`search?q=${encodeURIComponent(q)}${typing ? '&typing=1' : ''}${elsewhere()}`);
      if (mine !== turn || (typing && !found.length)) return; // something newer was typed, or there is no better answer yet
      patch(list, found.length ? found.map(r => keyed(h('button', { type: 'button', onclick: () => pick(r) }, placeIcon(r.icon || CATEGORIES[r.category]?.[1] || 'star'), h('span', {}, h('strong', {}, r.name), h('span.fresh', {}, [r.away_m != null && far(r.away_m), r.detail].filter(Boolean).join(', ')))), `${r.lat},${r.lon}`)) : h('p.soft', {}, 'Nothing found. Try the street address with the town.'));
    } catch (x) { if (mine === turn) list.replaceChildren(typing ? h('p.soft', {}, 'Press Search to look it up.') : h('p.err', {}, x.message)); }
  };
  const box = h('input', { name: 'q', type: 'search', autocomplete: 'off', enterKeyHint: 'search', maxLength: 200, placeholder, oninput: e => {
    const q = e.target.value.trim(); clearTimeout(timer);
    if (q.length < 3) { turn++; list.replaceChildren(); } else if (S.config.suggest) timer = setTimeout(() => find(q, true), 300);
  } });
  return h('form.finder', { onsubmit: e => { e.preventDefault(); const q = box.value.trim(), done = q && special?.(q); if (done) pick(done); else if (q.length >= 3) find(q); } },
    h('label', {}, label, h('.searchbox', {}, box, h('button.primary', { type: 'submit', 'aria-label': 'Search' }, icon('search')))), list);
}
async function tripForm() {
  const me = who(S.me.id), err = h('p.err');
  if (me.trip) return open(h('.pair', {}, h('h1', {}, 'On my way'), h('p', {}, `${tripText(me.trip)}.`), h('p.soft', {}, me.trip.eta_from === 'navigation' ? `The arrival time comes from ${me.trip.app || 'your navigation app'}.` : 'The arrival time is an estimate from your distance and speed.'),
    h('.row', {}, h('button', { onclick: () => dlg.close() }, 'Close'), h('button.danger', { onclick: run(async () => { await api('trip/end', 'POST'); dlg.close(); }) }, 'End trip'))));
  const begin = async b => {
    try {
      const t = await api('trip', 'POST', b), at = `${t.lat},${t.lon}`, link = (href, text) => h('a.btn', { href, target: '_blank', rel: 'noopener noreferrer', onclick: () => dlg.close() }, icon('go'), text);
      open(h('.pair', {}, h('h1', {}, `On the way to ${t.name || 'there'}`), h('p', {}, `Your family sees that you arrive ${t.eta ? about(t) : 'soon'}, and is told when you get there.`), h('p.soft', {}, 'Want directions too?'),
        h('.row.wrap', {}, link(`https://www.google.com/maps/dir/?api=1&destination=${at}&dir_action=navigate`, 'Google Maps'), link(`https://waze.com/ul?ll=${at}&navigate=yes`, 'Waze')), h('.row', {}, h('button.primary', { onclick: () => dlg.close() }, 'Done'))));
    } catch (x) { err.textContent = x.message; }
  };
  const here = me.spot?.place_id;
  open(h('.pair', {}, h('h1', {}, 'On my way to'), h('.found.goals', {}, S.places.filter(p => p.id !== here).map(p => h('button', { onclick: () => begin({ place_id: p.id }) }, placeIcon(p.icon), h('strong', {}, p.name)))),
    S.config.place_search !== false && placeSearch('Somewhere else', 'Address or place', r => begin({ name: r.name, lat: r.lat, lon: r.lon })), err,
    h('.row', {}, h('button', { onclick: () => dlg.close() }, 'Cancel'))));
}
function ringForm(p) {
  const mine = p.id === S.me.id, err = h('p.err');
  open(h('.pair', {}, h('h1', {}, mine ? 'Find my phone' : `Ring ${p.name}'s phone`), h('p', {}, `${mine ? 'It' : 'The phone'} rings at full volume for up to 2 minutes, even on silent.`), h('form', { onsubmit: async e => {
    e.preventDefault(); const message = mine ? '' : e.target.message.value.trim();
    try { const r = await api(`people/${p.id}/ping`, 'POST', { loud: true, message }); S.pings[p.id] ??= { id: r.id, to_user: p.id, loud: 1 }; dlg.close(); toast(mine ? 'Your phone is ringing' : `Ringing ${p.name}'s phone`); drawPanel(); drawPins(); } catch (x) { err.textContent = x.message; }
  } }, !mine && h('label', {}, 'Message', h('input', { name: 'message', maxLength: 140, autocomplete: 'off', placeholder: 'Call me right away' }), h('small', {}, 'Shown on the screen while it rings. Leave it empty if you are only looking for the phone.')), err,
    h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.ping', { type: 'submit' }, icon('loud'), 'Ring now')))));
}
/* Home sick or on vacation: nobody is told that they didn't arrive. */
function offForm(p) {
  const day = localInput(now()).slice(0, 10), set = run(async until => { await api(`people/${p.id}/off`, 'PUT', { until }); dlg.close(); toast(until ? `No "didn't arrive" alerts for ${p.name}` : `Alerts for ${p.name} are back on`); });
  const date = h('input', { type: 'date', min: day, value: p.off_until || day });
  open(h('.pair', {}, h('h1', {}, p.off_until ? `${p.name} is off` : `${p.name} is off today`), h('p', {}, `Sick, a day off or a vacation: nobody is told that ${p.name} didn't arrive. It ends by itself.`), h('label', {}, 'Last day off', date),
    h('.row', {}, h('button', { onclick: () => dlg.close() }, 'Cancel'), p.off_until && h('button', { onclick: () => set('') }, 'Back to normal'), h('button.primary', { onclick: () => set(date.value || day) }, 'Save'))));
}

/* ---- messages ---- */
function drawBadge() { document.querySelectorAll('.tabsbar [data-v=messages]').forEach(b => { b.dataset.n = S.unread > 99 ? '99+' : S.unread || ''; b.setAttribute('aria-label', S.unread ? `Messages, ${S.unread} new` : 'Messages'); }); }
function mergeMessages(rows) {
  const byId = new Map((S.messages || []).map(m => [m.id, m]));
  for (const m of rows) {
    const old = byId.get(m.id);
    byId.set(m.id, old ? { ...m, read: [...new Set([...old.read, ...m.read])] } : m);
  }
  S.messages = [...byId.values()].sort((a, b) => a.id - b.id);
}
function inConversation(m) {
  if (S.chatTarget === 'all') return m.to_user == null;
  if (!S.chatTarget || m.to_user == null) return false;
  return m.from_user === S.me.id ? String(m.to_user) === S.chatTarget :
    m.to_user === S.me.id && String(m.from_user) === S.chatTarget;
}
function syncConversation() {
  if (native) api('app/conversation', 'POST', { target: S.view === 'messages' && !document.hidden ? S.chatTarget : null }).catch(() => {});
}
function openConversation(id) {
  S.chatTarget = id;
  syncConversation();
  messagesView($('.scroll'));
  $('.compose input[name=text]')?.focus();
}
async function messagesView(box) {
  const target = S.chatTarget, friend = S.role === 'friend';
  if (!$('.chat', box) || box.chatTarget !== target) {
    box.chatTarget = target;
    const peer = S.people.find(p => String(p.id) === target && p.id !== S.me.id);
    const valid = target === 'all' ? !friend : !!peer;
    if (target == null) {
      box.replaceChildren(h('.conversation-list', {}, h('h2', {}, 'Messages'),
        !friend && h('button.conversation-row', { type: 'button', onclick: () => openConversation('all') }, icon('people'), h('span', {}, 'Family chat')),
        ...S.people.filter(p => p.id !== S.me.id).map(p => h('button.conversation-row', { type: 'button', onclick: () => openConversation(String(p.id)) }, avatar(p, '.tiny'), h('span', {}, p.name)))));
      return;
    }
    const text = h('input', { name: 'text', maxLength: 500, autocomplete: 'off', placeholder: 'Message', 'aria-label': 'Message', enterKeyHint: 'send', disabled: !valid });
    const submit = h('button.primary', { type: 'submit', 'aria-label': 'Send', disabled: !valid }, icon('send'));
    let sending = false;
    const send = async t => {
      if (sending || !t) return;
      if (!valid || S.chatTarget !== target || (target !== 'all' && !S.people.some(p => String(p.id) === target && p.id !== S.me.id))) throw new Error('Recipient is unavailable');
      sending = true; submit.disabled = true; text.disabled = true;
      try {
        const m = await api('messages', 'POST', { text: t, to: target === 'all' ? null : Number(target) });
        mergeMessages([m]); if (S.view === 'messages') drawThread(true);
        if (text.value.trim() === t) text.value = '';
      } finally { sending = false; submit.disabled = !valid; text.disabled = !valid; }
    };
    box.replaceChildren(h('.chat', {}, h('.conversation-header', {}, h('button', { type: 'button', 'aria-label': 'All conversations', onclick: () => openConversation(null) }, icon('back')), h('h2', {}, target === 'all' ? 'Family chat' : peer ? peer.name : 'Recipient unavailable')),
      h('.thread', { role: 'log', 'aria-label': 'Messages' }, h('p.soft', {}, 'Loading…')),
      h('form.compose', { onsubmit: run(async e => { e.preventDefault(); await send(text.value.trim()); }) },
        h('.chips', {}, (S.config.quick_messages || []).map(t => h('button.chip', { type: 'button', disabled: !valid, onclick: run(() => send(t)) }, t))),
        h('.searchbox', {}, text, submit))));
  }
  if (!S.messagesLoaded || S.messagesStale) {
    if (!S.messagesLoading) {
      S.messagesLoading = api('messages').then(rows => { mergeMessages(rows); S.older = rows.length >= 60; S.messagesLoaded = true; S.messagesStale = false; }).finally(() => { S.messagesLoading = null; });
    }
    try { await S.messagesLoading; } catch (x) { if (S.view === 'messages') $('.thread')?.replaceChildren(h('p.soft', {}, x.message)); return; }
  }
  if (S.view === 'messages') drawThread(true);
}
function drawThread(down) {
  const box = $('.thread'); if (!box || !S.messages) return;
  const stuck = down || box.scrollHeight - box.scrollTop - box.clientHeight < 60, out = []; let day = '';
  for (const m of S.messages.filter(inConversation)) {
    const mine = m.from_user === S.me.id, p = who(m.from_user), d = new Date(m.ts).toDateString();
    if (d !== day) { day = d; out.push(h('h2.dayhead', {}, d === new Date(now()).toDateString() ? 'Today' : new Date(m.ts).toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' }))); }
    const seen = m.read.map(i => who(i)?.name).filter(Boolean), sent = m.to_user == null ? 'to everyone' : `to ${mine ? who(m.to_user)?.name || 'someone' : 'you'}`;
    out.push(h('.msg' + (mine ? '.mine' : ''), {}, !mine && (p ? avatar(p, '.tiny') : h('.dot.tiny.place', {}, placeIcon('home'))), h('.bubble', {}, h('small', {}, mine ? `You ${sent}` : `${m.from_name} ${sent}`), h('p', { onclick: () => { if (m.to_user == null && !mine && p) openConversation(String(m.from_user)); else $('.compose input[name=text]')?.focus(); } }, m.text), m.to_user == null && !mine && m.from_user != null && p && h('button.chip', { type: 'button', onclick: () => openConversation(String(m.from_user)) }, 'Message ' + p.name), h('small', {}, clock(m.ts) + (mine && seen.length ? `, seen${m.to_user == null ? ` by ${seen.join(', ')}` : ''}` : '')))));
  }
  box.replaceChildren(S.older ? h('button', { onclick: run(async () => { const l = await api(`messages?before=${S.messages[0].id}`); S.older = l.length >= 60; mergeMessages(l); drawThread(); }) }, 'Show older') : '', ...(out.length ? out : [h('.empty', {}, icon('chat'), h('h2', {}, 'No messages yet'), h('p.soft', {}, 'Send a quick note to everyone or to one person.'))]));
  if (stuck) box.scrollTop = box.scrollHeight;
  const fresh = S.messages.filter(m => inConversation(m) && m.from_user !== S.me.id && !m.read.includes(S.me.id)).map(m => m.id);
  if (fresh.length && S.live && !document.hidden) { fresh.forEach(i => S.messages.find(m => m.id === i).read.push(S.me.id)); api('messages/seen', 'POST', { ids: fresh, read: true }).then(r => { S.unread = r.unread; drawBadge(); }).catch(() => {}); }
}
document.addEventListener('visibilitychange', () => { syncConversation(); if (!document.hidden && S.view === 'messages') drawThread(); });

/* The home screen widget and Home Assistant can't draw these icons themselves, so each is kept as a small picture. */
const faces = new Map();
async function sendFaces() {
  for (const p of S.people) {
    const upload = !p.local && S.live && !p.face && (p.id === S.me.id || S.me.admin); if (!native && !upload) continue;
    const key = p.avatar + p.color + p.name + upload; if (faces.get(p.id) === key) continue; faces.set(p.id, key);
    try {
      const N = 128, cv = h('canvas', { width: N, height: N }), g = cv.getContext('2d'), el = portrait(p), svg = el.matches('svg') ? el : $('svg', el), solid = el.matches('.solid');
      g.beginPath(); g.arc(N / 2, N / 2, N / 2, 0, 7); g.clip(); g.fillStyle = solid ? p.color : '#fff'; g.fillRect(0, 0, N, N);
      if (!solid) { g.globalAlpha = .28; g.fillStyle = p.color; g.fillRect(0, 0, N, N); g.globalAlpha = 1; }
      if (svg || el.src) {
        const img = new Image();
        if (svg) { const c = svg.cloneNode(true); c.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); c.setAttribute('width', N); c.setAttribute('height', N); if (solid) c.setAttribute('style', 'color:#fff;fill:#fff'); img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(c)); } else img.src = el.src;
        await img.decode(); const pad = solid ? N * .24 : el.matches('.picture') ? N * .12 : 0; g.drawImage(img, pad, pad, N - 2 * pad, N - 2 * pad);
      } else { g.fillStyle = '#fff'; g.font = '600 52px Fredoka, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(initials(p.name), N / 2, N / 2 + 3); }
      g.beginPath(); g.arc(N / 2, N / 2, N / 2 - 3, 0, 7); g.lineWidth = 6; g.strokeStyle = p.color; g.stroke();
      const png = cv.toDataURL('image/png').split(',')[1];
      if (native) await usesPhone('face', { person: p.id, png });
      if (upload) await api(`people/${p.id}/face`, 'PUT', { png });
    } catch { faces.delete(p.id); }
  }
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
  patch(box,
    h('.ident', {}, key(h('button.round', { onclick: () => go('people'), 'aria-label': 'Back to everyone' }, icon('back')), 'back'), avatar(p, '.big'),
      h('.grow', {}, h('h1', {}, p.name), h('span.fresh', {}, freshText(p) || 'No phone connected'))),
    h('.actions', {},
      p.id !== S.me.id && p.paired && pingButton(p, S.pings[p.id] ? null : `Ping ${p.name}`),
      p.paired && S.live && S.role !== 'friend' && p.role !== 'friend' && !S.pings[p.id] && (p.id !== S.me.id || S.me.kind === 'web') && key(h('button', { onclick: () => ringForm(p) }, icon('loud'), p.id === S.me.id ? 'Find my phone' : 'Ring on silent'), 'ring'),
      p.id === S.me.id && S.pings[p.id] && pingButton(p),
      p.id !== S.me.id && key(h('button', { onclick: () => { go('messages', p.id); } }, icon('chat'), 'Message'), 'write'),
      S.grown && p.role !== 'friend' && key(h('button' + (p.off_until ? '.on' : ''), { onclick: () => offForm(p) }, icon('bed'), offText(p) || 'Off today'), 'off'),
      p.id === S.me.id && key(h('button', { onclick: lookForm }, icon('smile'), 'My icon'), 'look'),
      !p.paired && canConnect(p) && key(h('button.ping', { onclick: run(() => connectPhone(p)) }, icon('phone'), 'Connect phone'), 'connect'),
      p.fix && key(h('a.btn.go', { href: `https://www.google.com/maps/dir/?api=1&destination=${p.fix.lat},${p.fix.lon}`, target: '_blank', rel: 'noopener noreferrer' }, icon('go'), 'Directions'), 'dir'),
      p.fix && p.spot?.kind === 'stop' && S.role !== 'friend' && key(h('button', { onclick: () => startDraft({ name: '', lat: p.fix.lat, lon: p.fix.lon, radius: 100 }) }, icon('save'), 'Save as a place'), 'save')),
    !p.trip ? '' : h('.tripbox', { style: { '--c': p.color } }, icon('go'), h('span', {}, h('strong', {}, tripText(p.trip)), h('small', {}, [p.trip.left_m && `${far(p.trip.left_m)} to go`, p.trip.eta_from === 'navigation' ? `from ${p.trip.app || 'navigation'}` : p.trip.eta && 'estimated from distance and speed'].filter(Boolean).join(', ')))),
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
/* The map stays on the person you opened, until you drag it away. The button brings it back. */
function setFollow(on) {
  S.follow = on; const b = $('#follow'), p = S.view === 'person' && who(S.sel); if (!b) return;
  b.hidden = !p?.fix; b.setAttribute('aria-pressed', !!on); b.title = p ? on ? `Following ${p.name}` : `Follow ${p.name}` : ''; b.setAttribute('aria-label', b.title);
}
function keepInView(p) {
  if (!S.follow || S.view !== 'person' || p.id !== S.sel || !p.fix || win || S.scrub != null || draft) return;
  const at = L.latLng(p.fix.lat, p.fix.lon), off = map.latLngToContainerPoint(at).distanceTo(map.latLngToContainerPoint(visibleCenter()));
  if (off > 12) look(at, map.getZoom()); // at the zoom you chose, and not for every wobble of someone standing still
}
function follow(p) {
  if (!S.hist || win || !p.fix) return;
  const last = S.hist.points.at(-1);
  if (!last || p.fix.ts > last[0]) { S.hist.points.push([p.fix.ts, p.fix.lat, p.fix.lon, p.fix.acc, p.fix.speed]); drawTrail(); }
}
function drawTrail() {
  trail.clearLayers();
  const p = who(S.sel), c = p.color; let run = [], lines = [run], prev;
  /* GPS wanders a little while someone stays put. That is not movement, so a stay is one point and only trips are lines. */
  const stays = S.hist.segments.filter(s => s.kind === 'stay'); let i = 0, at = null;
  for (const [t, la, lo] of S.hist.points) {
    while (i < stays.length && segEnd(stays[i]) < t) i++;
    const s = stays[i]?.start <= t ? stays[i] : null;
    if (prev && t - prev > 6e5 && !(s && s === at)) lines.push(run = []);
    if (!s) run.push([la, lo]); else if (s !== at || !run.length) run.push([s.lat, s.lon]);
    at = s; prev = t;
  }
  for (const l of lines) if (l.length > 1) { L.polyline(l, { color: '#fff', weight: 9, opacity: .9, interactive: false }).addTo(trail); L.polyline(l, { color: c, weight: 4, interactive: false }).addTo(trail); }
  for (const s of S.hist.segments) if (s.kind === 'stay') L.circleMarker([s.lat, s.lon], { radius: 8, color: '#fff', weight: 3, fillColor: c, fillOpacity: 1 })
    .bindTooltip(h('span', {}, `${s.name || 'Stop'}, ${span(segEnd(s) - s.start)}`)).on('click', () => scrubTo(s.start)).addTo(trail);
}
const segEnd = s => s.ongoing && !S.hist?.saved ? now() : s.end;
const segTitle = s => s.kind === 'stay' ? s.name || s.address || 'Unnamed stop' : s.kind === 'trip' ? 'On the move' : 'No location received';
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
  patch(box, h('.day', {}, h('h2', {}, day), segs.length > 0 && h('span.soft', {}, `${stops} ${stops === 1 ? 'stop' : 'stops'}, ${far(miles)}`)), segs.length ? h('ol.log', { style: { '--c': p.color } }, segs.map(s => {
    const li = h('li.' + s.kind, {}, h('button', { onclick: () => scrubTo(Math.max(s.start, S.hist.start)) }, h('time', {}, clock(s.start)), h('i', {}, s.kind === 'stay' && s.name && placeIcon(S.places.find(x => x.id === s.place_id)?.icon)), h('span', {}, h('strong', {}, segTitle(s)), h('span.soft', {}, segDetail(s)))));
    if (s.kind === 'stay' && !s.name && !s.address && S.config.place_search !== false && S.live) li.append(h('button.findaddr', { onclick: run(() => findAddress(s)) }, 'Find address'));
    li.seg = s; return li;
  })) : h('p.soft', {}, `No locations from ${p.name} in this period.`),
    ...(S.hist.saved ? [h('p.soft', {}, `Saved on this phone ${dayClock(S.hist.saved)}.`)] : []));
  markLog();
  if (S.config.auto_addresses && S.live && !S.finding) { const s = segs.find(s => s.kind === 'stay' && !s.name && !s.address && !s.tried); if (s) { s.tried = S.finding = true; findAddress(s).catch(() => {}).finally(() => { S.finding = false; if (S.view === 'person') drawLog(); }); } }
}
async function findAddress(s) { s.address = (await api('address', 'POST', { lat: s.lat, lon: s.lon })).address; if (S.view === 'person') drawLog(); }

/* ---- driving ---- */
function driveBox() {
  const id = S.sel, body = h('.drivebody'), d = h('details.drive', { ontoggle: run(async () => {
    if (!d.open || body.childElementCount) return;
    body.replaceChildren(h('p.soft', {}, 'Working it out…'));
    let r; try { r = await api(`people/${id}/driving?days=7`); } catch (e) { return body.replaceChildren(h('p.soft', {}, e.message)); }
    const mins = s => s < 60 ? `${s} s` : `${Math.round(s / 60)} min`;
    body.replaceChildren(...(r.trips.length ? [h('dl.facts', {}, ...[['Driven', far(r.distance_m)], ['Time', span(r.minutes * 6e4)], ['Top speed', speed(r.max_speed)], ['Hard brakes', r.brakes], ['Fast starts', r.accels], ['Screen in use', mins(r.phone_s)]].map(([a, b]) => h('', {}, h('dt', {}, a), h('dd', {}, b)))),
      h('ul.trips', {}, r.trips.map(t => h('li', {}, h('button', { onclick: () => jump(t.start) }, h('strong', {}, `${dayClock(t.start)}`), h('span', {}, [t.from && `from ${t.from}`, t.to && `to ${t.to}`].filter(Boolean).join(' ') || 'Trip'), h('span.soft', {}, [far(t.distance_m), `top ${speed(t.max_speed)}`, t.brakes && `${t.brakes} hard ${t.brakes === 1 ? 'brake' : 'brakes'}`, t.phone_s && `screen ${mins(t.phone_s)}`].filter(Boolean).join(', ')))))),
      h('p.soft', {}, 'The phone can’t tell who is driving, so passengers get reports too. Screen time includes navigation.')] : [h('p.soft', {}, 'No drives in the last 7 days.')]));
  }) }, h('summary', {}, icon('car'), 'Driving, last 7 days'), body);
  d.dataset.who = id; d.hidden = S.config.driving_reports === false || S.role === 'friend' || who(id)?.role === 'friend'; return d;
}

/* ---- activity ---- */
const placed = e => e.place || e.note;
const EVENTS = {
  missing: ['alert', e => `${e.name} hasn't arrived at ${e.place || 'the usual place'} by ${clock(+e.value)}`], there: ['check', e => `${e.name} arrived at ${e.place || 'the usual place'}`],
  checkin: ['check', e => `${e.name} checked in${e.place ? ` from ${e.place}` : ''}${e.note ? `: ${e.note}` : ', all OK'}`],
  trip: ['go', e => `${e.name} is on the way${placed(e) ? ` to ${placed(e)}` : ''}${e.value ? `, arriving ${clock(+e.value)}` : ''}`], trip_end: ['flag', e => `${e.name} arrived${placed(e) ? ` at ${placed(e)}` : ''}`],
  speed: ['alert', e => `${e.name} was going ${speed(+e.value)}`],
  arrive: ['pin', e => `${e.name} arrived at ${e.place}`], leave: ['move', e => `${e.name} left ${e.place}`],
  low_battery: ['alert', e => `${e.name}'s phone is at ${e.value}%`], quiet: ['alert', e => `No signal from ${e.name}'s phone since ${clock(+e.value)}`],
  back: ['check', e => `${e.name}'s phone is reporting again`], location_off: ['alert', e => `Location was turned off on ${e.name}'s phone`],
  sos: ['help', e => e.value === 'crash' ? `${e.name} may have crashed` : `${e.name} called for help`], sos_over: ['check', e => `${e.name}'s call for help was ended by ${e.value}`],
};
async function activityView(box) {
  if (!S.feed) { box.replaceChildren(h('h1.pagetitle', {}, 'Activity'), h('p.soft', {}, 'Loading…')); try { S.feed = await api('activity'); } catch (e) { return box.replaceChildren(h('h1.pagetitle', {}, 'Activity'), h('p.soft', {}, e.message)); } S.more = S.feed.length >= 60; }
  if (S.view === 'activity') drawFeed();
}
/* People who came or went together are one line, as on the phones. */
function together(feed) {
  const out = [];
  for (const e of feed) {
    const g = ['arrive', 'leave'].includes(e.kind) && out.find(x => x.kind === e.kind && x.place === e.place && Math.abs(x.ts - e.ts) <= 3e5 && !x.all.includes(e.name));
    if (g) g.all.unshift(e.name); else out.push({ ...e, all: [e.name] });
  }
  for (const x of out) x.name = x.all.length > 1 ? `${x.all.slice(0, -1).join(', ')} and ${x.all.at(-1)}` : x.name;
  return out;
}
function drawFeed() {
  const box = $('.scroll'), out = []; let day = '';
  for (const e of together(S.feed)) {
    const d = new Date(e.ts).toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' }), known = EVENTS[e.kind], p = who(e.user_id);
    if (!known) continue;
    if (d !== day) { day = d; out.push(h('h2.dayhead', {}, new Date(now()).toDateString() === new Date(e.ts).toDateString() ? 'Today' : d)); }
    out.push(h('button.event' + (['sos', 'missing'].includes(e.kind) ? '.urgent' : ''), { onclick: () => p && go('person', p.id) }, p ? avatar(p) : icon(known[0]), h('span', {}, h('strong', {}, known[1](e)), h('span.fresh', {}, clock(e.ts))), h('i', {}, icon(known[0]))));
  }
  const top = box.scrollTop;
  box.replaceChildren(h('h1.pagetitle', {}, 'Activity'), ...(out.length ? out : [h('.empty', {}, icon('list'), h('h2', {}, 'Nothing yet'), h('p.soft', {}, 'Arrivals, check-ins, trips and phone alerts show up here.'))]),
    ...(S.more ? [h('button', { onclick: run(async () => { const m = await api(`activity?before=${S.feed.at(-1).ts}`); S.more = m.length >= 60; S.feed.push(...m); drawFeed(); }) }, 'Show older')] : []));
  box.scrollTop = top;
}
async function placeAlerts(place) {
  const known = S.places.find(x => x.id === place.id);
  if (known && isMarker(known)) {
    if (!mayEdit(known)) return toast(`${known.name} is just a marker. An admin or the person who added it can turn alerts on.`);
    if (await ask(`Turn on alerts for ${known.name}?`, 'It is just a marker now: nobody is told when someone comes or goes.', 'Turn on alerts', true)) await setMarker(known, false); else return;
  }
  const fixed = p => S.role !== 'friend' && p.role !== 'friend' && S.places.find(x => x.id === place.id)?.category === 'home';
  const mine = await api('alerts'), others = S.people.filter(p => p.id !== S.me.id), has = (p, k) => !!mine.watches.find(w => w.place_id === place.id && w.target === p.id)?.[k], err = h('p.err');
  const shut = (p, k) => !!mine.closed?.find(w => w.place_id === place.id && w.target === p.id)?.[k];
  open(h('.pair', {}, h('h1', {}, `Your alerts for ${place.name}`), h('p.soft', {}, others.some(fixed) ? 'Coming and going at Home is always told within the family.' : `Get a notification on your phone.${others.some(p => shut(p, 'arrive') || shut(p, 'leave')) ? ' Gray ones were turned off by an admin.' : ''}`), h('form', { onsubmit: async e => {
    e.preventDefault(); const f = e.target;
    try { await api(`places/${place.id}/alerts`, 'PUT', others.map(p => ({ target: p.id, arrive: f[`a${p.id}`].checked, leave: f[`l${p.id}`].checked }))); dlg.close(); toast('Alerts saved'); if (S.view === 'settings') drawPanel(); } catch (x) { err.textContent = x.message; }
  } }, others.length ? h('.watch', {}, h('span'), h('b', {}, 'Arrives'), h('b', {}, 'Leaves'), ...others.flatMap(p => [h('span.row', {}, h('.dot.tiny', { style: { '--c': p.color } }, portrait(p)), p.name), ...[['a', 'arrive', 'arrives'], ['l', 'leave', 'leaves']].map(([n, k, t]) => h('input', { type: 'checkbox', name: n + p.id, checked: has(p, k), disabled: fixed(p) || shut(p, k), 'aria-label': `When ${p.name} ${t}` }))])) : h('p', {}, 'Add family first.'),
    S.me.admin && h('button', { type: 'button', onclick: () => { dlg.close(); go('settings', 'told'); } }, icon('people'), 'Choose for other people'),
    known && mayEdit(known) && known.category !== 'home' && h('button', { type: 'button', onclick: run(async () => { await setMarker(known, true); dlg.close(); }) }, icon('belloff'), 'No alerts here, just a marker'),
    err, h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), others.length > 0 && h('button.primary', { type: 'submit' }, 'Save')))));
}
function routineForm(r) {
  const err = h('p.err'), names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], hm = m => `${String(m / 60 | 0).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
  const people = S.people.filter(p => p.role !== 'friend');
  if (!S.places.length) return toast('Add the place first, under Places');
  open(h('.pair', {}, h('h1', {}, r ? 'Edit alert' : 'Alert if someone didn’t arrive'), h('form', { onsubmit: async e => {
    e.preventDefault(); const f = e.target, [a, b] = f.by.value.split(':');
    const body = { user_id: +f.person.value, place_id: +f.place.value, by_min: +a * 60 + +b, days: [...f.querySelectorAll('[name=day]:checked')].map(x => +x.value) };
    if (!body.days.length) return err.textContent = 'Choose at least one day.';
    try { await api('routines' + (r ? '/' + r.id : ''), r ? 'PUT' : 'POST', body); dlg.close(); toast('Alert saved'); drawPanel(); } catch (x) { err.textContent = x.message; }
  } }, h('label', {}, 'Who', h('select', { name: 'person' }, people.map(p => h('option', { value: p.id, selected: p.id === r?.user_id }, p.name)))), h('label', {}, 'Should be at', h('select', { name: 'place' }, S.places.map(p => h('option', { value: p.id, selected: p.id === r?.place_id }, p.name)))),
    h('label', {}, 'By', h('input', { name: 'by', type: 'time', required: true, value: hm(r?.by_min ?? 495) })), h('fieldset.days', {}, h('legend', {}, 'On'), names.map((n, i) => h('label', {}, h('input', { type: 'checkbox', name: 'day', value: i, checked: r ? r.days.includes(i) : i < 5 }), h('span', {}, n)))),
    err, h('.row', {}, r && h('button.danger', { type: 'button', onclick: run(async () => { await api('routines/' + r.id, 'DELETE'); dlg.close(); drawPanel(); }) }, 'Delete'), h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.primary', { type: 'submit' }, 'Save')))));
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
  const a = pts[lo - 1], b = pts[lo], s = segAt(ts);
  if (!a) return null;
  if (s?.kind === 'stay') return { lat: s.lat, lon: s.lon, at: ts, speed: 0 };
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
/* A new place starts where you are, unless you have zoomed in somewhere else. The middle of a map that shows everyone is nowhere. */
function startPoint() {
  const c = visibleCenter(), at = who(S.me.id)?.fix || inCategory('home')[0];
  return at && map.getZoom() < 13 ? { lat: at.lat, lon: at.lon } : { lat: c.lat, lon: c.lng };
}
const mayEdit = p => S.role !== 'friend' && (S.me.admin || (p.owner === S.me.id && (p.category !== 'home' || S.mayAdmin)));
const isMarker = p => p.alerts === 0;
async function setMarker(p, marker) {
  await api('places/' + p.id, 'PUT', { name: p.name, lat: p.lat, lon: p.lon, radius: p.radius, icon: p.icon, category: p.category, friends: !!p.friends, alerts: !marker });
  p.alerts = marker ? 0 : 1; toast(marker ? `${p.name} is just a marker now` : `Alerts for ${p.name} are on`); drawPanel();
}
const inCategory = k => S.places.filter(p => (CATEGORIES[p.category] ? p.category : 'other') === k);
let onlyCategory = '';
/* Spots someone keeps coming back to that have no name yet. Only their own. */
async function loadSuggestions() {
  if (S.role === 'friend') return;
  try { S.suggestions = await api('suggestions'); } catch { return; } // offline, or an older server
  if (S.view === 'places') drawPanel();
  if (S.config.auto_addresses) for (const g of S.suggestions.filter(g => !g.address)) api('address', 'POST', { lat: g.lat, lon: g.lon }).then(r => { g.address = r.address; if (S.view === 'places') drawPanel(); }).catch(() => {});
}
async function openSuggestion(id) { await loadSuggestions(); const g = S.suggestions?.find(x => x.id === id); if (g) nameSpot(g); else go('places'); }
const nameSpot = g => { startDraft({ name: '', lat: g.lat, lon: g.lon, radius: 100 }); if (phoneSize.matches) snap(1); };
const suggestionRow = g => keyed(h('.person.wraps', {}, h('.dot.place', {}, icon('pin')),
  h('button.who', { onclick: () => look([g.lat, g.lon], 17), title: 'Show on the map' }, h('strong', {}, g.address || 'A spot without a name'), h('span.fresh', {}, `You stopped here ${g.visits} times`)),
  h('.row', {}, h('button.primary', { onclick: () => nameSpot(g) }, icon('plus'), 'Name it'), h('button', { onclick: run(async () => { await api('suggestions/' + g.id, 'POST', { answer: 'no' }); S.suggestions = S.suggestions.filter(x => x !== g); drawPanel(); toast("Pring won't ask about this spot again"); }) }, 'No thanks'))), 'suggest' + g.id);
function placesView() {
  const used = Object.keys(CATEGORIES).filter(k => inCategory(k).length), shown = used.includes(onlyCategory) ? [onlyCategory] : used;
  const row = p => keyed(h('.person', {}, h('.dot.place', {}, placeIcon(p.icon)),
    h('button.who', { onclick: () => look([p.lat, p.lon], 16), title: 'Show on the map' }, h('strong', {}, p.name), h('span.fresh', {}, [isMarker(p) && 'Just a marker', `${isMarker(p) ? 'within' : 'Within'} ${far(p.radius)}`, p.friends && S.role !== 'friend' && 'friends see the name'].filter(Boolean).join(', ')), hereText(p)),
    h('.row.tight', {}, h('button.round', { onclick: run(() => placeAlerts(p)), 'aria-label': `Alerts for ${p.name}${isMarker(p) ? ': off' : ''}` }, icon(isMarker(p) ? 'belloff' : 'bell')), mayEdit(p) && h('button.round', { onclick: () => startDraft(p), 'aria-label': `Edit ${p.name}` }, icon('edit')))), 'place' + p.id);
  return [h('.title', {}, h('h1', {}, 'Places'), S.role !== 'friend' && h('button.primary', { onclick: () => startDraft({ name: '', ...startPoint(), radius: 100 }) }, icon('plus'), 'Add a place')),
    S.suggestions?.length > 0 && keyed(h('section.placegroup', {}, h('h2', {}, 'Places you visit often'), h('.people', {}, S.suggestions.map(suggestionRow))), 'suggestions'),
    S.places.length > 0 && S.role !== 'friend' && !inCategory('home').length && h('.warn', {}, S.me.admin ? 'Which place is your family’s home? Edit it and choose the category Home.' : 'An admin still has to choose which place is Home.'),
    used.length > 1 && keyed(h('label.pick', {}, h('span', {}, 'Show'), h('select', { onchange: e => { onlyCategory = e.target.value; drawPanel(); } }, h('option', { value: '' }, 'All categories'), used.map(k => h('option', { value: k, selected: k === onlyCategory }, `${CATEGORIES[k][0]} (${inCategory(k).length})`)))), 'pickcat'),
    ...shown.map(k => keyed(h('section.placegroup', {}, h('h2', {}, CATEGORIES[k][0]), h('.people', {}, inCategory(k).map(row))), 'cat-' + k)),
    !S.places.length && h('.empty', {}, placeIcon('home'), h('h2', {}, 'No places yet'), h('p.soft', {}, S.role === 'friend' ? 'Places the family shares with friends show up here.' : 'Start with Home. Then add School, Work, doctors and stores, so stops show by name.'))];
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
    const b = h('button', { type: 'button', title: name, 'aria-label': name, onclick: () => { draft.icon = k; ownIcon = true; showIcons(); iconGrid.querySelector(`[data-k="${k}"]`)?.focus({ preventScroll: true }); } }, placeIcon(k)); b.dataset.k = k; b.setAttribute('aria-pressed', draft.icon === k); return b;
  })); iconGrid.scrollTop = top; };
  /* The icon follows the category until someone picks one. The family's one Home stays Home. */
  const isHome = p.id && p.category === 'home', other = inCategory('home').find(x => x.id !== p.id); let ownIcon = !!p.id;
  draft.category = p.category || (S.me.admin && !other ? 'home' : 'other');
  const catBox = h('select', { name: 'category', disabled: isHome, onchange: e => { draft.category = e.target.value; if (!ownIcon) draft.icon = CATEGORIES[draft.category][1]; showIcons(); note(); } }, Object.entries(CATEGORIES).filter(([k]) => k !== 'home' || S.me.admin || isHome).map(([k, [name]]) => h('option', { value: k, selected: k === draft.category }, name)));
  const MARKERS = ['store', 'food', 'outdoors', 'services', 'travel', 'fun']; let ownAlerts = !!p.id; // the same list as in db.py
  const tellBox = h('input', { type: 'checkbox', name: 'alerts', onchange: () => { ownAlerts = true; } });
  const catNote = h('small', {}), note = () => {
    tellBox.disabled = draft.category === 'home'; if (tellBox.disabled) tellBox.checked = true; else if (!ownAlerts) tellBox.checked = !MARKERS.includes(draft.category);
    catNote.textContent = isHome ? 'Your family’s home. To move this to another place, edit that place and choose Home there.' : draft.category === 'home' ? `The family always hears when someone comes home or leaves.${other ? ` ${other.name} stops being Home.` : ''}` : ''; };
  if (!draft.icon) draft.icon = CATEGORIES[draft.category][1];
  if (p.id) tellBox.checked = !!(p.alerts ?? 1);
  showIcons(); note();
  const nameBox = h('input', { name: 'name', required: true, maxLength: 40, value: p.name, autocomplete: 'off', placeholder: 'Home, School, Dr. Patel' }); let sizeBox, named = p.name;
  function finder() {
    if (S.config.place_search === false) return '';
    const use = (r, list) => {
      draft.at = L.latLng(r.lat, r.lon); draft.radius = r.radius; sizeBox.value = r.radius; size.textContent = far(r.radius);
      if (!nameBox.value || nameBox.value === named) nameBox.value = named = r.name;
      if (r.category && !isHome && !(draft.category === 'home' && r.category === 'family')) { draft.category = catBox.value = r.category; note(); }
      if (!isHome) { draft.icon = draft.category === 'home' ? 'home' : r.icon || CATEGORIES[draft.category][1]; ownIcon = false; showIcons(); }
      list.replaceChildren(h('p.picked', {}, icon('check'), h('span', {}, r.detail))); look(draft.at, 17); drawDraft();
    };
    return placeSearch('Find an address or place', 'Walmart, or 12 Elm St', use, q => {
      const xy = q.match(/^(-?\d{1,2}\.\d+)[,\s]+(-?\d{1,3}\.\d+)$/); // coordinates pasted from another map
      return xy && Math.abs(xy[1]) <= 85 && Math.abs(xy[2]) <= 180 && { lat: +xy[1], lon: +xy[2], radius: draft.radius, name: '', detail: q };
    });
  }
  $('.scroll').shown = null;
  $('.scroll').replaceChildren(h('h1', {}, p.id ? `Edit ${p.name}` : 'Add a place'), finder(), h('p.soft', {}, S.config.place_search === false ? 'Tap the map to move the circle.' : 'Or tap the map to move the circle.'),
    h('form.sheetform', { onsubmit: async e => {
      e.preventDefault();
      try {
        const made = await api('places' + (p.id ? '/' + p.id : ''), p.id ? 'PUT' : 'POST', { name: e.target.name.value, lat: draft.at.lat, lon: L.Util.wrapNum(draft.at.lng, [-180, 180], true), radius: draft.radius, icon: draft.icon || null, category: draft.category, alerts: tellBox.checked, friends: e.target.friends.checked });
        const name = e.target.name.value.trim(), draftedAlerts = draft.category !== 'home' && tellBox.checked; done(); loadSuggestions(); toast('Place saved'); if (!p.id && draftedAlerts && S.people.length > 1) await placeAlerts({ id: made.id, name });
      } catch (x) { err.textContent = x.message; }
    } }, h('label', {}, 'Name', nameBox), h('label', {}, 'Category', catBox, catNote),
      icons, iconGrid, h('label', {}, h('.day', {}, 'Size', size), sizeBox = h('input', { type: 'range', min: 30, max: Math.max(1000, p.radius), step: 10, value: p.radius, oninput: e => { draft.radius = +e.target.value; size.textContent = far(draft.radius); drawDraft(); } })),
      h('label.check', {}, tellBox, h('span', {}, 'Alerts when family arrives or leaves', h('small', {}, 'Turn this off for places that are just markers on the map.'))),
      h('label.check', {}, h('input', { type: 'checkbox', name: 'friends', checked: !!p.friends }), h('span', {}, 'Friends can see this place', h('small', {}, 'Otherwise friends only see that someone has stopped, not where that is called.'))), err,
      h('.row', {}, h('button.primary', { type: 'submit' }, 'Save place'), h('button', { type: 'button', onclick: done }, 'Cancel'),
        p.id && !isHome && h('button.danger', { type: 'button', onclick: async () => { if (await ask(`Delete ${p.name}?`, 'Past visits will show as unnamed stops.', 'Delete place')) run(async () => { await api('places/' + p.id, 'DELETE'); done(); })(); } }, 'Delete'))));
}
let draftCircle;
function drawDraft() { draftCircle?.remove(); draftCircle = L.circle(draft.at, { radius: draft.radius, color: '#F2A541', weight: 3, interactive: false }).addTo(map); }
function stopDraft() { draft = null; draftCircle?.remove(); draftCircle = null; }

/* ---- dialogs ---- */
function open(...kids) { dlg.replaceChildren(...kids); if (!dlg.open) dlg.showModal(); }
function ask(title, text, yes, harmless) {
  return new Promise(ok => {
    dlg.className = '';
    const end = v => { dlg.close(); ok(v); };
    dlg.oncancel = () => ok(false);
    open(h('.pair', {}, h('h1', {}, title), h('p', {}, text), h('.row', {}, h('button', { onclick: () => end(false) }, 'Cancel'), h(harmless ? 'button.primary' : 'button.danger', { onclick: () => end(true) }, yes))));
  });
}
const codes = c => h('dl.codes', {}, h('dt', {}, 'Server'), h('dd', {}, h('code', {}, c.server)), h('dt', {}, 'Code'), h('dd', {}, h('code', {}, c.code)));
const origin = () => native ? S.phone?.server || S.config.public_url : location.origin;
async function dropPhone(u) { if (await ask(`Disconnect ${u.name}'s phone?`, 'It stops sharing until you connect it again. History is kept.', 'Disconnect')) { await api(`people/${u.id}/phone`, 'DELETE'); setTimeout(drawPanel, 300); } }
async function dropPerson(u) { if (await ask(`Delete ${u.name}?`, 'Their whole location history is deleted too. This cannot be undone.', 'Delete person')) { await api('people/' + u.id, 'DELETE'); drawPanel(); } }
async function connectPhone(p, invite = false, title = null) {
  const c = await api(`people/${p.id}/pair-code`, 'POST', { origin: origin(), invite });
  const local = /\/\/(localhost|127\.)/.test(c.server), home = /\/\/(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|[^./:]+(:|$))/.test(c.server);
  const lasts = c.minutes >= 1440 ? `${c.minutes / 1440} days` : `${c.minutes} minutes`;
  const link = h('input', { readOnly: true, value: c.link, 'aria-label': 'Invitation link', onclick: e => e.target.select() });
  const share = async () => {
    const text = `Join me on ${S.config.app_name}. Open this link on your Android phone:`;
    if (navigator.share) { try { await navigator.share({ text, url: c.link }); } catch { /* closed without sharing */ } return; }
    link.select(); let ok = false; try { await navigator.clipboard.writeText(c.link); ok = true; } catch { ok = document.execCommand('copy'); }
    toast(ok ? 'Link copied' : 'Copy the selected link');
  };
  open(h('.pair', {}, h('h1', {}, title || (invite ? `Invite ${p.name}` : `Connect ${p.name}'s phone`)),
    local ? h('p.err', {}, `A phone can't open ${c.server}. Set the address for phones under Settings, Server, and try again.`)
      : h('p', {}, invite ? `${title ? 'Open this link on the phone, or scan the code' : 'Send this link'}. It installs the app and connects it.${title ? ' Then uninstall the old Pring.' : ''}` : "Point the phone's camera at this code. It installs the app and connects it."),
    invite && home && !local && h('p.err', {}, `This link only works on your home network. Set the address for phones under Settings, Server, then make a new invitation.`),
    !local && invite && h('.searchbox', {}, link, h('button.primary.wide', { type: 'button', onclick: share }, navigator.share ? 'Share' : 'Copy')),
    !local && h('img.qr', { src: c.qr, alt: 'QR code to connect a phone' }),
    h('p.soft', {}, `Or type these into the app. The code works once, for ${lasts}.`), codes(c),
    p.paired && h('p', {}, `This replaces the phone ${p.name} has connected now.`),
    h('.row', {}, h('button.primary', { onclick: () => dlg.close() }, 'Done'))));
}
const KMH = 3.6, MPH = 2.23694, perUnit = () => imperial() ? MPH : KMH;
function personForm(u, users = [], friend = u?.role === 'friend') {
  const err = h('p.err'), look = { avatar: u?.avatar || PET_KEYS[S.people.length % PET_KEYS.length], color: u?.color || COLORS[S.people.length % COLORS.length] };
  const others = users.filter(x => x.id !== u?.id), first = u?.name || 'they';
  /* Who sees whom, one direction at a time. Family starts with everyone in the family, a friend only with you. */
  const links = h('fieldset.links'), start = () => new Map(others.map(x => { const same = u && (u.role === 'friend') === friend, on = friend ? x.id === S.me.id : x.role !== 'friend'; return [x.id, same ? [u.sees.includes(x.id), u.seen_by.includes(x.id)] : [on, on]]; }));
  let pairs;
  const drawLinks = () => links.replaceChildren(h('legend', {}, 'Who sees whom'), h('.watch', {}, h('span'), h('b', {}, u ? `${first} sees` : 'They see'), h('b', {}, u ? `Sees ${first}` : 'Sees them'), ...others.flatMap(x => [h('span.row', {}, h('.dot.tiny', { style: { '--c': x.color } }, portrait(x)), h('span', {}, x.name, (x.child || x.role === 'friend') && h('small', {}, x.child ? 'Child' : 'Friend'))),
    ...[0, 1].map(i => h('input', { type: 'checkbox', checked: pairs.get(x.id)[i], 'aria-label': i ? `${x.name} sees ${first}` : `${first} sees ${x.name}`, onchange: e => { pairs.get(x.id)[i] = e.target.checked; } }))])), h('small.soft', {}, "People who can't see someone don't get their calls for help either."));
  const childBox = h('label.check', {}, h('input', { type: 'checkbox', name: 'child', checked: !!u?.child, onchange: e => { if (!u) $('input', suggestBox).checked = !e.target.checked; if (e.target.checked) { for (const x of others) if (x.role === 'friend') pairs.set(x.id, [false, false]); drawLinks(); } } }), h('span', {}, 'This is a child', h('small', {}, 'Ticking this hides them from every friend. You can still allow one below.')));
  const login = h('details', { open: !!u?.username }, h('summary', {}, 'Browser sign-in'), h('.pair', {}, h('p.soft', {}, 'The phone app needs no password. Fill these in only if this person should also sign in from a browser.'),
    h('label', {}, 'Username', h('input', { name: 'username', value: u?.username || '', autocomplete: 'off', minLength: 2 })),
    h('label', {}, 'Password', h('input', { name: 'password', type: 'password', minLength: 10, autocomplete: 'new-password' }), h('small', {}, u?.can_sign_in ? 'Leave empty to keep the current one.' : 'At least 10 characters.'))));
  const adminBox = h('label.check', {}, h('input', { type: 'checkbox', name: 'admin', checked: !!u?.admin }), 'Admin: can manage people and settings');
  const suggestBox = h('label.check', {}, h('input', { type: 'checkbox', name: 'suggest', checked: u ? !!u.suggest : true }), h('span', {}, 'Suggest places they visit often', h('small', {}, 'Asks them on their phone to name a spot they keep coming back to.')));
  const limit = h('label', {}, `Speed alert (${imperial() ? 'mph' : 'km/h'})`, h('input', { name: 'limit', type: 'number', min: 0, max: imperial() ? 220 : 350, value: u?.speed_limit ? Math.round(u.speed_limit * perUnit()) : '', placeholder: 'Off' }), h('small', {}, 'Adults in the family are told when this person goes faster. Leave empty for no alert.'));
  const kind = v => { friend = v; pairs = start(); drawLinks(); limit.hidden = v; links.hidden = !others.length; childBox.hidden = v; adminBox.hidden = v; suggestBox.hidden = v; tabs.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', (b.dataset.v === 'friend') === v)); };
  const tabs = h('.tabs', { role: 'group', 'aria-label': 'Family or friend' }, [['family', 'Family'], ['friend', 'Friend']].map(([v, t]) => { const b = h('button.tab', { type: 'button', onclick: () => kind(v === 'friend') }, t); b.dataset.v = v; return b; }));
  open(h('.pair', {}, h('h1', {}, u ? `Edit ${u.name}` : friend ? 'Invite a friend' : 'Add a person'), h('form', { onsubmit: async e => {
    e.preventDefault(); const f = e.target, b = { name: f.name.value, username: f.username.value || null, password: f.password.value || null, admin: !friend && f.admin.checked, number: f.number.value.trim(), role: friend ? 'friend' : 'family', child: !friend && f.child.checked, suggest: friend ? null : f.suggest.checked, speed_limit: friend ? 0 : (+f.limit.value || 0) / perUnit() };
    b.sees = others.filter(x => pairs.get(x.id)[0]).map(x => x.id); b.seen_by = others.filter(x => pairs.get(x.id)[1]).map(x => x.id);
    b.color = look.color; const fresh = look.avatar.startsWith('photo') && look.photo; if (!fresh) b.avatar = look.avatar;
    try { const r = await api('people' + (u ? '/' + u.id : ''), u ? 'PUT' : 'POST', b); if (fresh) await sendPhoto(u ? u.id : r.id, look); dlg.close(); drawPanel(); if (!u) await connectPhone({ id: r.id, name: b.name }, friend); } catch (x) { err.textContent = x.message; }
  } }, h('label', {}, 'Name', h('input', { name: 'name', required: true, maxLength: 40, value: u?.name || '', autocomplete: 'off' })),
    h('label', {}, 'Mobile number', h('input', { name: 'number', type: 'tel', value: u?.number || '', maxLength: 24, pattern: '\\+?[0-9 ().\\-]*', autocomplete: 'off' }), h('small', {}, 'So the family can text them with one tap if the server can’t be reached.')),
    u?.id !== S.me.id && tabs, childBox, limit, suggestBox, links, u && h('button', { type: 'button', onclick: () => { dlg.close(); showTold(u.id); } }, icon('bell'), `Who gets alerts about ${u.name}`), lookPicker(u || {}, look), login, adminBox, err,
    h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.primary', { type: 'submit' }, u ? 'Save' : friend ? 'Create invitation' : 'Add person'))),
    u && (u.id !== S.me.id || who(u.id)?.paired) && h('.row.risky', {}, who(u.id)?.paired && h('button.danger', { onclick: run(() => dropPhone(u)) }, 'Disconnect phone'), u.id !== S.me.id && !!u.two_step && h('button', { onclick: run(async () => { if (await ask(`Turn off two-step sign-in for ${u.name}?`, 'For when they lost their authenticator app and recovery codes. They then sign in with just the password.', 'Turn off')) { await api(`people/${u.id}/two-step`, 'DELETE'); toast('Two-step sign-in is off for them'); drawPanel(); } }) }, 'Reset two-step'), u.id !== S.me.id && h('button.danger', { onclick: run(() => dropPerson(u)) }, 'Delete person'))));
  kind(friend);
}

/* ---- settings ---- */
/* Phones report "1.3.0 (29909000)": the name people read and the build number that decides. */
/* What a phone says about a newer build, in words. */
const UPDATE_STATE = {
  policy: "Android or parental management blocks APK installation. Interface updates can still install. A parent or administrator must authorize native updates.",
  permission: "This phone doesn't let Pring install updates. On the phone, open Pring, Settings, This phone, Permissions, and allow Update by itself. The update then starts by itself.",
  confirm: 'Android wants someone to approve it. On the phone, tap the notification "An update is ready".',
  sos: 'Waiting for a call for help to end.', off: 'Automatic updates are turned off.', open: 'The rest installs once the app is closed.',
  wifi: 'Waiting for Wi-Fi, for up to a day.', soon: 'Starts within a minute.', downloading: 'Downloading the update.', installing: 'Installing the update.',
};
const updateText = (state, note) => state === 'failed' ? `The last try failed. ${note || 'No reason was given'}.` : UPDATE_STATE[state] || '';
function deviceStatus(d) {
  if (!d.latest) return ['', "The app hasn't been built on this server yet. Run ./update.sh there."];
  if (d.moved) return ['.warn', 'This phone has the old Pring app. The new one has a different name inside Android, so it has to be installed once by hand. After that, updates are automatic again. History, places and alerts are kept, but Android asks for the permissions again.'];
  if (!d.behind) return ['.good', 'This phone has the newest version.'];
  if (!d.asked) return ['', `An update is waiting. ${d.reports ? updateText(d.state, d.note) : 'It installs once the app is closed and the phone is on Wi-Fi.'}`];
  if (now() - d.last_seen > 12e4) return ['.warn', `Update requested. The phone was last heard from ${ago(d.last_seen)}, and gets the request when it's back online.`];
  if (!d.reports) return ['.warn', 'Update requested. This older app version can\'t say how it\'s going. It needs the app closed, Wi-Fi, and "Update by itself" allowed in its permissions.'];
  return d.state_at < d.asked ? ['.warn', 'Update requested. Waiting for the phone to answer.'] : [d.state === 'failed' ? '.err' : '.warn', updateText(d.state, d.note)];
}
/* What the phone is doing to save power, and what it used up with each version of the app. Everything on the phone counts, not only Pring. */
const POWER = { moving: 'On the move, GPS on', seated: 'In one spot, GPS off', still: 'Lying still, GPS off', asleep: 'Lying still, asleep between reports' };
function batteryUse(d) {
  if (!d.use?.length) return 'Not known yet. It takes a few hours without the charger.';
  return d.use.slice(0, 3).map((u, i) => `${u.per_hour}% an hour ${u.version ? `with ${u.version}` : 'before 1.11'}${i ? '' : ` (${u.hours} h measured)`}`).join(', ');
}
/* One person's phone. Stays current while it is open. */
async function openDevice(u) {
  const box = h('.pair.devicebox'); box.uid = u.id;
  const draw = d => {
    const [look, text] = deviceStatus(d), build = (name, code) => name ? `${name}, build ${code}` : 'Unknown';
    const url = `${S.config.public_url || origin()}/download/pring.apk`;
    box.replaceChildren(h('h1', {}, `${u.name}'s phone`),
      h('dl.codes.status', {}, ...[['Phone', d.model || 'Unknown'], ['App', build(d.version, d.code)], ['Newest', d.latest ? build(d.latest, d.latest_code) : 'Not built yet'], ['Last heard from', d.last_seen ? ago(d.last_seen) : 'Never'], ['Battery', d.battery == null ? 'Unknown' : `${d.battery}%${d.charging ? ', charging' : ''}`], ['Battery use', batteryUse(d)], ...(POWER[d.power] ? [['Right now', POWER[d.power]]] : [])].flatMap(([a, b]) => [h('dt', {}, a), h('dd', {}, b)])),
      h('p' + look, { role: 'status' }, text),
      ...(d.behind && !d.moved && d.asked && (!d.reports || d.state === 'failed') ? [h('p.soft', {}, "Still on the old version after a few minutes? Open this address in the phone's browser and install the app over the old one. Don't uninstall it first."), h('p', {}, h('code', {}, url))] : []),
      h('.row', {}, h('button', { onclick: () => dlg.close() }, 'Close'), d.moved && h('button.primary', { onclick: run(() => connectPhone(who(u.id) || u, true, `Move ${u.name}'s phone`)) }, 'Move to the new app'), d.behind && !d.moved && h('button.primary', { onclick: run(async () => { draw(await api(`people/${u.id}/phone/update`, 'POST')); toast('Update requested'); }) }, d.asked ? 'Try again now' : 'Force update')));
  };
  box.refresh = async () => { try { const d = await api(`people/${u.id}/phone`); if (box.isConnected) draw(d); } catch { /* the next report tries again */ } };
  draw(await api(`people/${u.id}/phone`)); open(box);
  dlg.addEventListener('close', () => { if (S.view === 'settings' && S.section === 'family') drawPanel(); }, { once: true });
}
const FIELDS = [
  ['ping_interval_s', 'Send location every', 'seconds', 5, 3600, 'Applies to every phone within moments. Shorter is more exact and uses more battery.'],
  ['rest_interval_s', 'When lying still, check in every', 'seconds', 15, 60, 'For a phone on a table or a nightstand. It lets the phone sleep in between. Picking it up or leaving brings back the interval above.'],
  ['stationary_interval_s', 'When staying put, send every', 'seconds', 5, 3600, 'For a phone that is in use or in a pocket, but in one spot. Set higher than the first line to save more battery.'],
  ['stationary_after_s', 'Count as staying put after', 'seconds', 60, 3600],
  ['sos_interval_s', 'During a call for help, send every', 'seconds', 5, 60],
  ['max_accuracy_m', 'Ignore locations less exact than', 'meters', 10, 2000],
  ['stay_radius_m', 'A stop is staying within', 'meters', 25, 500],
  ['min_stay_s', 'A stop lasts at least', 'seconds', 60, 3600],
  ['offline_after_s', 'Show "no signal" after', 'seconds', 60, 86400],
  ['retention_days', 'Keep history for', 'days', 1, 3650],
  ['low_battery_pct', 'Low battery alert at', 'percent', 5, 50],
  ['quiet_alert_min', 'Alert when a phone is silent for', 'minutes', 10, 1440],
  ['suggest_visits', 'Suggest naming a place after', 'visits', 2, 20, 'Stops of 10 minutes or more at the same unnamed spot. Choose who gets these under Family and friends.'],
  ['backup_hour', 'Nightly backup at', 'hour, 0-23', 0, 23],
  ['backup_keep', 'Keep this many backups', 'copies', 1, 365],
];
const TOGGLES = [
  ['auto_update', 'Update the app on phones automatically', 'Phones install each new build from this server when the app is closed.'],
  ['driving_reports', 'Driving reports', 'Trips, top speed, hard braking and screen use while driving.'],
  ['auto_addresses', 'Look up stop addresses automatically', 'Shows a street address for unnamed stops. Your server sends the position of each one to the address service (OpenStreetMap), without names. When off, only stops where someone presses Find address are sent.'],
];
const bytes = n => n < 1e6 ? `${Math.ceil(n / 1e3)} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(2)} GB`;
const field = (label, help, control, unit) => h('label.field', {}, h('span', {}, label, help && h('small', {}, help)), h('span.ctl', {}, control, unit && h('em', {}, unit)));
const toggle = (label, help, on, change) => h('label.check.field', {}, h('input', { type: 'checkbox', checked: on, onchange: async e => { const b = e.target; try { await change(b.checked); } catch (x) { b.checked = !b.checked; toast(x.message); } } }), h('span', {}, label, help && h('small', {}, help)));
const line = (label, value, ...act) => h('.field.line', {}, h('span', {}, label, value != null && h('small', {}, value)), h('span.ctl', {}, act));
const usesPhone = (path, body) => api('app/' + path, 'POST', body);

/* Each section: name, icon, one line about it, who sees it, and what it shows. */
/* Who is told about one person: words for a row, and the form behind Change. */
const TOLD = { trips: ['Trips', 'On the way somewhere, and got there', 'car'], checkins: ['Check-ins', 'Said they are OK', 'check'], battery: ['Low battery', null, 'phone'], quiet: ['Silent phone', 'No signal for a while, or location turned off', 'help'], routines: ["Didn't arrive", 'Not where they should be by a set time', 'clock'], speed: ['Speeding', 'Above the limit set for them under Family and friends', 'move'] };
const toldLabel = (t, own) => t.topic !== 'place' ? TOLD[t.topic] : t.always ? [t.name, 'Always on for the family'] : t.place_id ? [t.name, t.own && 'Its own choice'] : ['All other places', `New places too${own ? `. ${own} ${own === 1 ? 'place has its' : 'places have their'} own choice below` : ''}`, 'pin'];
function toldText(t, people) {
  const heard = l => { const on = l.filter(i => !t.muted.includes(i)), n = on.map(i => people.find(p => p.id === i)?.name).filter(Boolean); return !n.length ? 'Nobody' : n.length === t.can.length && n.length > 1 ? 'Everyone' : n.length === 1 ? `Only ${n[0]}` : n.join(', '); };
  if (t.topic !== 'place') return heard(t.who);
  if (t.place_id && !t.own && !t.always) return 'Same as all other places';
  const a = heard(t.arrive), l = heard(t.leave); return a === l ? a : `Arrives: ${a}. Leaves: ${l}`;
}
function showTold(uid) { S.toldFor = uid; go('settings', 'told'); }
function toldForm(p, t, people) {
  const err = h('p.err'), place = t.topic === 'place', cols = place ? [['arrive', 'Arrives'], ['leave', 'Leaves']] : [['who', 'Told']], [name] = toldLabel(t), can = people.filter(x => t.can.includes(x.id));
  const save = async b => { try { await api(`people/${p.id}/told`, 'PUT', { topic: t.topic, place_id: t.place_id, ...b }); dlg.close(); toast('Saved'); drawPanel(); } catch (x) { err.textContent = x.message; } };
  open(h('.pair', {}, h('h1', {}, place ? `${p.name} at ${t.place_id ? name : 'all other places'}` : `${name}: ${p.name}`), h('p.soft', {}, 'Tick who gets a notification.'), h('form', { onsubmit: e => { e.preventDefault(); const f = e.target; save(Object.fromEntries(cols.map(([k]) => [k, can.filter(x => f[k + x.id].checked).map(x => x.id)]))); } },
    can.length ? h('.watch' + (place ? '' : '.one'), {}, h('span'), ...cols.map(([, l]) => h('b', {}, l)), ...can.flatMap(x => [h('span.row', {}, h('.dot.tiny', { style: { '--c': who(x.id)?.color } }, portrait(who(x.id) || x)), h('span', {}, x.name, t.muted.includes(x.id) && h('small.soft', {}, 'Turned these off for themselves'))),
      ...cols.map(([k, l]) => h('input', { type: 'checkbox', name: k + x.id, checked: t[k].includes(x.id), 'aria-label': `${x.name}: ${l}` }))])) : h('p', {}, 'Nobody can see this yet.'),
    t.place_id > 0 && t.own && h('button', { type: 'button', onclick: () => save({ same: true }) }, 'Same as all other places'),
    err, h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), can.length > 0 && h('button.primary', { type: 'submit' }, 'Save')))));
}
const SECTIONS = {
  phone: { title: 'This phone', icon: 'phone', about: 'Server address, permissions, updates', when: () => native, async view() {
    const st = S.phone = await usesPhone('status'), err = h('p.err');
    return [h('form', { onsubmit: async e => { e.preventDefault(); const b = $('button', e.target); b.disabled = true; err.className = 'soft'; err.textContent = 'Checking that address…';
      try { const r = await usesPhone('server', { url: e.target.url.value }); e.target.url.value = r.server; err.className = 'good'; err.textContent = 'This phone now uses that address.'; } catch (x) { err.className = 'err'; err.textContent = x.message; } b.disabled = false; } },
      h('label', {}, 'Server address', h('.searchbox', {}, h('input', { name: 'url', value: st.server, required: true, autocomplete: 'off', inputMode: 'url' }), h('button.primary.wide', { type: 'submit' }, 'Save')), h('small', {}, 'Saved only if it leads to the same server. You stay connected and keep everything.')), err),
      line('Connection', st.text), line('Permissions', st.missing ? `${st.missing} still to allow` : 'Everything is allowed', h('button' + (st.missing ? '.ping' : ''), { onclick: run(() => usesPhone('permissions')) }, st.missing ? 'Finish setup' : 'Review')),
      toggle('Hide the "Sharing your location" notification', st.hide_ok ? 'Hidden. Your location is still shared.' : 'Android lets only you do this. Turn this on, then turn off the switch at the top of the screen that opens. Choosing "Silent" there only mutes it.', st.hide_ok, async v => { const r = await usesPhone('hide', { on: v }); if (r.settings) toast(v ? 'Turn off the switch at the top' : 'Turn the switch back on to see it again'); }),
      line('App version', st.version + (st.update ? `. A newer version is on its way. ${updateText(st.updating?.state, st.updating?.note)}` : ''), st.update && h('button', { onclick: run(async () => { const r = await usesPhone('update'); toast(r.allowed ? 'Updating…' : 'Allow "Update by itself", then try again'); }) }, 'Update now')),
      st.widgets && line('Home screen widget', 'Shows where everyone is without opening the app', h('button', { onclick: run(() => usesPhone('widget')) }, 'Add')),
      line('Saved maps', `${bytes(st.maps)} for use offline`, h('button', { onclick: run(async () => { if (await ask('Clear saved maps?', 'Map areas load again the next time you look at them.', 'Clear maps')) { await usesPhone('clear-maps'); drawPanel(); } }) }, 'Clear')),
      line('Disconnect', 'Stops sharing from this phone', h('button.danger', { onclick: run(async () => { if (await ask('Disconnect this phone?', "It stops sharing your location, and you won't get pings or calls for help. You need a new code to connect again.", 'Disconnect')) await usesPhone('disconnect'); }) }, 'Disconnect'))];
  } },
  me: { title: 'Me', icon: 'smile', about: 'Icon and mobile number', when: () => true, async view() {
    const p = who(S.me.id), mine = await api('alerts'), err = h('p.err');
    return [line('My icon', null, h('.dot', { style: { '--c': p.color } }, portrait(p)), h('button', { onclick: lookForm }, 'Change')),
      h('form.fields', { onsubmit: async e => { e.preventDefault(); try { await api('alerts', 'PUT', { number: e.target.number.value.trim() }); err.textContent = ''; toast('Number saved'); } catch (x) { err.textContent = x.message; } } },
        field('My mobile number', 'So your family can text you with one tap if they need help and the server can’t be reached.', h('input', { name: 'number', type: 'tel', value: mine.number, maxLength: 24, pattern: '\\+?[0-9 ().\\-]*', autocomplete: 'tel' })), err, h('.savebar', {}, h('button', { type: 'submit' }, 'Save number')))];
  } },
  alerts: { title: 'Alerts', icon: 'bell', about: 'Arrivals, trips, speed, batteries', when: () => true, async view() {
    const mine = await api('alerts'), list = S.grown ? await api('routines') : [], pref = k => v => api('alerts', 'PUT', { [k]: v });
    const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], dayText = d => d.length === 7 ? 'Every day' : d.join() === '0,1,2,3,4' ? 'Monday to Friday' : d.join() === '5,6' ? 'Weekends' : d.map(i => DAYS[i]).join(', ');
    const at = m => new Date(2020, 0, 1, 0, m).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    return [S.grown && h('.title', {}, h('h2', {}, "Didn't arrive"), h('button', { onclick: () => routineForm(null) }, icon('plus'), 'Add')),
      S.grown && h('p.soft', {}, 'Be told when someone is not where they should be by a set time, such as school at 8:15.'),
      S.grown && list.length > 0 && h('.people', {}, list.map(r => { const p = who(r.user_id), place = S.places.find(x => x.id === r.place_id); return p && place && h('.person', {}, avatar(p), h('span.who', {}, h('strong', {}, `${p.name} at ${place.name} by ${at(r.by_min)}`), h('span.fresh', {}, [dayText(r.days), offText(p)].filter(Boolean).join('. '))), h('.row', {}, h('button', { onclick: () => offForm(p) }, icon('bed'), offText(p) || 'Off today'), r.mine && h('button.round', { onclick: () => routineForm(r), 'aria-label': `Edit ${p.name} at ${place.name}` }, icon('edit')))); })),
      h('h2', {}, 'Tell me about'), toggle('Arrivals and departures', 'When family comes and goes at your places. Choose who and where below. Home is always on for family.', mine.prefs.places, pref('places')), S.grown && toggle("People who didn't arrive", null, mine.prefs.routines, pref('routines')), toggle('Check-ins', 'When someone says they are OK', mine.prefs.checkins, pref('checkins')), toggle('Trips', 'When someone is on the way, and when they get there', mine.prefs.trips, pref('trips')),
      S.grown && toggle('Speeding', 'Only for people with a speed alert set by an admin, under Family and friends', mine.prefs.speed, pref('speed')), toggle('Low battery', `When a phone drops to ${S.config.low_battery_pct ?? 15}%`, mine.prefs.battery, pref('battery')), toggle('Silent phones', `When a phone hasn't reported for ${span((S.config.quiet_alert_min ?? 60) * 6e4)}, or location is turned off on it`, mine.prefs.quiet, pref('quiet')),
      native && line('Sounds', 'A sound for each kind of alert', h('button', { onclick: run(() => S.phone?.tones ? go('settings', 'sounds') : usesPhone('sounds')) }, 'Choose')),
      h('h2', {}, 'Arrivals and departures'), h('p.soft', {}, `These are your own alerts. An admin chooses who may get which.`), S.me.admin && h('button', { onclick: () => go('settings', 'told') }, icon('people'), 'Choose for other people'),
      h('.people', {}, S.places.filter(p => !isMarker(p)).map(p => { const n = mine.watches.filter(w => w.place_id === p.id).map(w => who(w.target)?.name).filter(Boolean); return h('.person', {}, h('.dot.place', {}, placeIcon(p.icon)), h('span.who', {}, h('strong', {}, p.name), h('span.fresh', {}, n.length ? n.join(', ') : 'No alerts')), h('button', { onclick: run(() => placeAlerts(p)) }, 'Choose')); })),
      S.places.some(isMarker) && h('p.soft', {}, `Just markers, without alerts: ${S.places.filter(isMarker).map(p => p.name).join(', ')}.`), !S.places.length && h('p.soft', {}, 'No places yet. Add one under Places.')];
  } },
  sounds: { title: 'Sounds', icon: 'loud', about: 'Pings, rings, messages, alarms', when: () => native && S.phone?.tones, async view() { return soundRows(await usesPhone('tones')); } },
  safety: { title: 'Safety and trips', icon: 'shield', about: 'Crash detection, automatic trip mode', when: () => native, async view() {
    const st = S.phone = await usesPhone('status');
    return [toggle('Automatic trip mode', 'Shares your arrival time by itself when Google Maps is guiding you. Off unless you want it: Android can only do this with notification access, and warns about that. On my way does the same without it.', st.nav, async v => { const r = await usesPhone('navigation', { on: v }); if (r.settings) toast('Turn on Pring in the list that opened'); }),
      toggle('Crash detection (experimental)', 'While driving, watches for a hard impact followed by a stop. The phone then sounds an alarm for 30 seconds, and calls your family for help unless you say you’re OK.', st.crash, v => usesPhone('crash', { on: v })),
      h('p.warn', {}, 'Crash detection can miss real crashes and react to a dropped phone. It never contacts emergency services. Don’t rely on it.'),
      !st.motion && h('p.err', {}, 'This phone has no motion sensor, so crash detection can’t work on it.')];
  } },
  family: { title: 'Family and friends', icon: 'people', about: 'People, phones, invitations', admin: true, async view() {
    const users = await api('people'), nameList = l => l.map(i => users.find(x => x.id === i)?.name).filter(Boolean).join(', ') || 'nobody';
    return [h('.row', {}, h('button.primary', { onclick: () => personForm(null, users) }, icon('plus'), 'Add family'), h('button', { onclick: () => personForm(null, users, true) }, icon('plus'), 'Invite a friend')),
      h('.people', {}, users.map(u => { const p = who(u.id) || u, d = u.device; return h('.person', {}, avatar(p),
        h('span.who', {}, h('strong', {}, u.name, !!u.admin && h('span.badge', {}, 'Admin'), !!u.child && h('span.badge', {}, 'Child'), u.role === 'friend' && h('span.badge.friend', {}, 'Friend')),
          h('span.fresh', {}, [u.role === 'friend' && `Sees ${nameList(u.sees)}. Seen by ${nameList(u.seen_by)}.`, !d && 'No phone connected'].filter(Boolean).join(' ')),
          d && h('button.device', { onclick: run(() => openDevice(u)), 'aria-label': `${u.name}'s phone: ${d.model || 'phone'}, app ${d.version}${d.behind ? ', update waiting' : ''}` }, icon('phone'), h('span', {}, d.model || 'Phone', h('small', {}, `App ${d.version || 'unknown'}${d.moved ? ', move to the new app' : d.asked ? ', update requested' : d.behind ? ', update waiting' : ''}`)), icon('next'))),
        h('.row.snug', {}, h('button' + (p.paired ? '' : '.primary'), { onclick: run(() => connectPhone(p, u.role === 'friend' && !p.paired)) }, icon('phone'), p.paired ? 'Replace phone' : u.role === 'friend' ? 'Get link' : 'Connect phone'), h('button.round', { onclick: () => showTold(u.id), 'aria-label': `Who gets alerts about ${u.name}`, title: `Who gets alerts about ${u.name}` }, icon('bell')), h('button.round', { onclick: () => personForm(u, users), 'aria-label': `Edit ${u.name}` }, icon('edit')))); }))];
  } },
  told: { title: 'Who gets which alerts', icon: 'bell', about: 'Choose who is told about whom', admin: true, async view() {
    const people = S.people.filter(p => p.id); if (!who(S.toldFor)) S.toldFor = who(S.me.id) ? S.me.id : people[0]?.id;
    if (people.length < 2) return [h('p.soft', {}, 'Add family first, under Family and friends.')];
    const p = who(S.toldFor), r = await api(`people/${p.id}/told`), own = r.topics.filter(t => t.place_id && t.own && !t.always).length;
    const row = t => { const [name, about, pic] = toldLabel(t, own); return h('.person.inline', {}, h('.dot.place', {}, t.place_id ? placeIcon(t.icon) : icon(pic)), h('span.who', {}, h('strong', {}, name), h('span.fresh', {}, toldText(t, r.people)), about && h('span.fresh', {}, about)), !t.always && h('button', { onclick: () => toldForm(p, t, r.people), 'aria-label': `Change ${name}` }, 'Change')); };
    return [h('label.pick', {}, h('span', {}, 'Alerts about'), h('select', { onchange: e => { S.toldFor = +e.target.value; drawPanel(); } }, people.map(x => h('option', { value: x.id, selected: x.id === p.id }, x.name)))),
      h('h2', {}, `When ${p.name} arrives or leaves`), h('.people', {}, r.topics.filter(t => t.topic === 'place').map(row)),
      r.markers.length > 0 && h('p.soft', {}, `Just markers, without alerts: ${r.markers.join(', ')}.`),
      h('h2', {}, 'Everything else'), h('.people', {}, r.topics.filter(t => t.topic !== 'place').map(row)),
      h('p.soft', {}, 'Calls for help always reach everyone who can see this person.')];
  } },
  maps: { title: 'Maps', icon: 'map', about: 'Street map and satellite photos', admin: true, async view() {
    const m = await api('maps'), note = h('p.soft'), own = m.own;
    const box = (name, value, hint, extra) => h('input', { name, value: value || '', placeholder: hint, autocomplete: 'off', maxLength: 400, ...extra });
    return [h('p.soft', {}, 'Your server fetches the map pictures and keeps copies, so no map company sees your family’s phones. Leave a box empty to use the built-in source.'),
      h('form.fields', { onsubmit: async e => { e.preventDefault(); const f = e.target, b = $('button', f); b.disabled = true; note.className = 'soft'; note.textContent = 'Testing…';
        try { await api('maps', 'PUT', Object.fromEntries(['street', 'street_credit', 'photo', 'photo_credit'].map(k => [k, f[k].value.trim()]))); note.className = 'good'; note.textContent = 'Saved. New pictures load as you move the map.'; tiles.redraw(); } catch (x) { note.className = 'err'; note.textContent = x.message; } b.disabled = false; } },
        h('label', {}, 'Satellite photos', box('photo', own.photo, 'Built in: USGS, United States only'), h('small', {}, 'For other countries or newer photos, paste an address with {z}, {x} and {y} from a provider you have an account with.')),
        h('label', {}, 'Credit shown for the photos', box('photo_credit', own.photo_credit, 'Photos: USGS, USDA', { maxLength: 200 })),
        h('label', {}, 'Street map', box('street', own.street, 'Built in: OpenStreetMap'), h('small', {}, 'Volunteers draw OpenStreetMap, so some buildings are missing. Satellite and Hybrid show every one.')),
        h('label', {}, 'Credit shown for the street map', box('street_credit', own.street_credit, '© OpenStreetMap contributors', { maxLength: 200 })),
        note, h('.savebar', {}, h('button.primary', { type: 'submit' }, 'Save and test')))];
  } },
  tracking: { title: 'Tracking', icon: 'sliders', about: 'Update interval, stops, history, units', admin: true, view() {
    const c = S.config, err = h('p.err');
    return [h('form.fields', { onsubmit: async e => {
      e.preventDefault(); const f = e.target, b = { units: f.units.value, emergency_number: f.emergency_number.value, quick_messages: f.quick.value.split('\n').map(x => x.trim()).filter(Boolean) };
      for (const [k] of FIELDS) b[k] = +f[k].value;
      for (const [k] of TOGGLES) b[k] = f[k].checked;
      try { await api('config', 'PUT', b); err.textContent = ''; toast('Settings saved and sent to every phone'); } catch (x) { err.textContent = x.message; }
    } }, FIELDS.map(([k, l, unit, min, max, help]) => field(l, help, h('input', { type: 'number', name: k, min, max, required: true, value: c[k] }), unit)),
      field('Units', null, h('select', { name: 'units' }, h('option', { value: 'imperial', selected: c.units === 'imperial' }, 'Miles and feet'), h('option', { value: 'metric', selected: c.units === 'metric' }, 'Kilometers and meters'))),
      field('Emergency number', 'Offered as a call button after someone calls for help. Leave empty to hide it.', h('input', { name: 'emergency_number', value: c.emergency_number, pattern: '[0-9+*#]{0,15}', inputMode: 'tel' })),
      field('Quick messages', 'One on each line, up to 12.', h('textarea', { name: 'quick', rows: 6, value: (c.quick_messages || []).join('\n') })),
      TOGGLES.map(([k, l, help]) => h('label.check.field', {}, h('input', { type: 'checkbox', name: k, checked: !!c[k] }), h('span', {}, l, h('small', {}, help)))),
      err, h('.savebar', {}, h('button.primary', { type: 'submit' }, 'Save tracking settings')))];
  } },
  ha: { title: 'Home Assistant', icon: 'home', about: 'Connect or disconnect', admin: true, async view() {
    const has = await api('ha/connections');
    return [has.length ? h('.people', {}, has.map(x => h('.person', {}, h('.dot.place', {}, placeIcon('home')), h('span.who', {}, h('strong', {}, x.label), h('span.fresh', {}, `Last used ${ago(x.last_used)}`)), h('button.danger', { onclick: run(async () => { if (await ask(`Disconnect ${x.label}?`, 'It stops getting locations and calls for help until you connect it again.', 'Disconnect')) { await api('ha/connections/' + x.id, 'DELETE'); drawPanel(); } }) }, 'Disconnect')))) : h('p.soft', {}, 'Not connected.'),
      h('button.primary', { onclick: run(async () => { const k = await api('ha/pair-code', 'POST', { origin: origin() }); open(h('.pair', {}, h('h1', {}, 'Connect Home Assistant'), h('p', {}, 'In Home Assistant, open Settings, Devices & services, Add integration, choose Pring, and enter:'), codes(k), h('p.soft', {}, `The code works once, for ${k.minutes} minutes.`), h('.row', {}, h('button.primary', { onclick: () => { dlg.close(); drawPanel(); } }, 'Done')))); }) }, icon('plus'), 'Connect Home Assistant')];
  } },
  server: { title: 'Server', icon: 'server', about: 'Public address, version, disk space', admin: true, async view() {
    const srv = await api('server'), note = h('p.soft');
    return [h('form.fields', { onsubmit: async e => { e.preventDefault(); const b = $('button', e.target); b.disabled = true; note.className = 'soft'; note.textContent = 'Saving and testing…';
        try { const r = await api('server/public-url', 'PUT', { url: e.target.url.value }); e.target.url.value = r.url || ''; note.className = r.ok ? 'good' : 'warn'; note.textContent = r.message; } catch (x) { note.className = 'err'; note.textContent = x.message; } b.disabled = false; } },
        h('label', {}, 'Address for all phones', h('.searchbox', {}, h('input', { name: 'url', value: srv.public_url || '', placeholder: 'https://pring.example.com', autocomplete: 'off', inputMode: 'url' }), h('button.primary.wide', { type: 'submit' }, 'Save and test')), h('small', {}, 'The address that works from anywhere. Phones already connected move to it by themselves.')), note),
      ...proxyFields(srv),
      h('dl.codes.status', {}, h('dt', {}, 'Version'), h('dd', {}, srv.version),
        h('dt', {}, 'Android app'), h('dd', {}, srv.apk_built ? !native && h('a', { href: '/download/pring.apk' }, 'Download') : 'Not built yet. Run: ./update.sh', srv.app && ` ${srv.app.name}`, srv.apk_built && `, built ${dayClock(srv.apk_built)}`),
        h('dt', {}, 'Stored positions'), h('dd', {}, srv.positions.toLocaleString(), srv.oldest && ` since ${new Date(srv.oldest).toLocaleDateString()}`),
        h('dt', {}, 'Disk space'), h('dd', {}, `${bytes(srv.database_bytes)} of history, ${bytes(srv.map_bytes)} of maps`))];
  } },
  security: { title: 'Security', icon: 'shield', about: 'Who is signed in, and who tried', admin: true, async view() {
    const s = await api('security'), safe = s.https && !s.untrusted_proxy, none = s.no_two_step;
    return [h('.checkups', {},
        check(safe, safe ? 'This connection is encrypted' : s.untrusted_proxy ? 'Your proxy isn’t trusted yet' : 'You opened this page without encryption', safe ? null : s.untrusted_proxy ? 'Fix it with one click under Server.' : s.public_url ? `Use ${s.public_url} instead.` : 'Set an https address under Server.', s.untrusted_proxy && h('button', { onclick: () => go('settings', 'server') }, 'Open Server')),
        check(!none.length, none.length ? 'Two-step sign-in is off' : 'Every admin uses two-step sign-in', none.length ? `For ${none.join(', ')}. Admins can see and change everything, so each should turn it on under My sign-in.` : null, none.length && S.me.kind === 'web' && h('button', { onclick: () => go('settings', 'signin') }, 'Open My sign-in')),
        check(s.https_only, s.https_only ? 'Passwords are only accepted over https' : 'Passwords are also accepted without https', s.https_only ? null : s.https ? 'Turn this on now that https works. Phones and Home Assistant keep working either way.' : 'Open this page over https to turn it on.',
          (s.https_only || s.https) && h('button', { onclick: run(async () => { await api('server/https-only', 'PUT', { on: !s.https_only }); drawPanel(); }) }, s.https_only ? 'Turn off' : 'Turn on'))),
      h('h2', {}, 'Signed-in browsers'), h('p.soft', {}, 'Browsers are signed out after 30 days without use. Phones are listed under Family and friends.'), h('.people', {}, s.sessions.map(x => sessionRow(x, true))),
      h('h2', {}, 'Recent activity'), h('p.soft', {}, `You are visiting from ${s.you}. Kept for 90 days.`),
      s.log.length ? h('ul.access', {}, s.log.map(l => { const [i, t] = LOG[l.what] || ['list', l.what]; return h('li', { className: ['wrong', 'wrong_code', 'blocked'].includes(l.what) ? 'bad' : '' }, icon(i), h('span', {}, h('strong', {}, l.name ? `${l.name}: ${t}` : t), h('small', {}, [dayClock(l.ts), l.ip, l.agent, l.note].filter(Boolean).join(', ')))); })) : h('p.soft', {}, 'Nothing yet.')];
  } },
  backups: { title: 'Backups', icon: 'disk', about: 'Nightly copies of everything', admin: true, async view() {
    const l = await api('backups'), c = S.config;
    return [h('p.soft', {}, `The database is copied every night at ${new Date(2020, 0, 1, c.backup_hour).toLocaleTimeString([], { hour: 'numeric' })}, and the last ${c.backup_keep} copies are kept.`),
      h('button.primary', { onclick: run(async () => { toast('Backing up…'); await api('backups', 'POST'); toast('Backup finished'); drawPanel(); }) }, 'Back up now'),
      l.length ? h('.people', {}, l.map(b => h('.person.plain', {}, h('span.who', {}, h('strong', {}, dayClock(b.made)), h('span.fresh', {}, `${b.name}, ${bytes(b.size)}`)), !native && h('a.btn', { href: `/api/backups/${b.name}`, download: b.name }, 'Download')))) : h('p.soft', {}, 'No backups yet.'),
      h('p.soft', {}, 'To put one back, see Updating and backup in the README. Backups contain everyone’s history, so store them somewhere private. The signing folder is not included.')];
  } },
  signin: { title: 'My sign-in', icon: 'key', about: 'Password, two-step, browsers', when: () => S.me.kind === 'web', async view() {
    const err = h('p.err'), a = await api('me/access'), others = a.sessions.length > 1;
    return [h('form.fields', { onsubmit: async e => { e.preventDefault(); const f = e.target; try { await api('me/password', 'POST', { current: f.current.value, new: f.new.value }); f.reset(); err.textContent = ''; toast('Password changed. Other browsers were signed out.'); } catch (x) { err.textContent = x.message; } } },
      h('input', { type: 'text', autocomplete: 'username', value: S.me.username || '', hidden: true }),
      field('Current password', null, h('input', { type: 'password', name: 'current', required: true, autocomplete: 'current-password' })), field('New password', 'At least 10 characters.', h('input', { type: 'password', name: 'new', required: true, minLength: 10, autocomplete: 'new-password' })), err, h('.savebar', {}, h('button', { type: 'submit' }, 'Change password'))),
      h('h2', {}, 'Two-step sign-in'), check(a.two_step, a.two_step ? 'On' : 'Off', a.two_step ? `${a.recovery_left} recovery ${a.recovery_left === 1 ? 'code' : 'codes'} left.${a.recovery_left < 3 ? ' Turn it off and on again to get new ones.' : ''}` : 'Asks for a code from your phone after the password, so a stolen password is not enough.',
        a.two_step ? h('button', { onclick: twoStepOff }, 'Turn off') : h('button.primary', { onclick: twoStepForm }, 'Turn on')),
      h('h2', {}, 'Where you’re signed in'), h('.people', {}, a.sessions.map(x => sessionRow(x))), others && h('p.soft', {}, 'Don’t recognize one? Sign it out, then change your password.'),
      h('button', { onclick: run(async () => { await api('logout', 'POST'); location.reload(); }) }, icon('exit'), 'Sign out')];
  } },
};
/* Which proxies may tell us who is really visiting. */
function proxyFields(srv) {
  const err = h('p.err'), save = async list => { await api('server/proxies', 'PUT', { proxies: list }); await api('me'); toast('Saved. No restart needed.'); drawPanel(); };
  return [srv.untrusted_proxy && h('.warn.stack', {}, h('p', {}, `This page came through a proxy at ${srv.untrusted_proxy} that isn't trusted yet. Until it is, sign-ins aren't marked secure and every visitor looks like the same one.`),
      h('button.primary', { onclick: run(() => save([...srv.proxies, srv.untrusted_proxy])) }, icon('shield'), `Trust ${srv.untrusted_proxy}`)),
    h('form.fields', { onsubmit: async e => { e.preventDefault(); try { await save(e.target.proxies.value.split(/[\s,]+/).filter(Boolean)); } catch (x) { err.textContent = x.message; } } },
      h('label', {}, 'Trusted proxies', h('.searchbox', {}, h('input', { name: 'proxies', value: srv.proxies.join(', '), placeholder: '192.168.1.20', autocomplete: 'off', spellcheck: false }), h('button.wide', { type: 'submit' }, 'Save')), h('small', {}, 'Addresses of your reverse proxy, separated by commas. Only these are believed about who is visiting.')), err)];
}
/* Every kind of alert has its own sound on this phone. */
function soundRows(st) {
  const redraw = r => { if (S.view === 'settings' && S.section === 'sounds') $('.sectionbody').replaceChildren(...soundRows(r)); };
  const change = k => {
    const err = h('p.err'); let pick = k.tone;
    const own = st.tones.some(t => t.id === k.tone) || k.tone === 'silent';
    const row = (id, name) => h('label.tone', {}, h('input', { type: 'radio', name: 'tone', value: id, checked: id === k.tone, onclick: () => { pick = id; usesPhone(id === 'silent' ? 'tone-stop' : 'tone-play', { tone: id }); } }), h('span', {}, name, id === k.usual && h('small', {}, 'Usual')), id !== 'silent' && icon('loud'));
    const done = r => { dlg.close(); redraw(r); toast(`${k.title}: ${r.kinds.find(x => x.id === k.id).name}`); };
    open(h('form', { onsubmit: async e => { e.preventDefault(); usesPhone('tone-stop'); if (pick === k.tone) return dlg.close(); try { done(await usesPhone('tone-set', { kind: k.id, tone: pick })); } catch (x) { err.textContent = x.message; } } },
      h('h1', {}, k.title), h('p.soft', {}, 'Tap one to hear it at your media volume.'), h('.tones', { role: 'radiogroup', 'aria-label': 'Sound' }, !own && row(k.tone, k.name), ...st.tones.map(t => row(t.id, t.name)), k.silent && row('silent', 'Silent')),
      h('button', { type: 'button', onclick: async () => { try { const r = await usesPhone('tone-pick', { kind: k.id }); if (r.kinds.find(x => x.id === k.id).tone !== k.tone) done(r); } catch (x) { err.textContent = x.message; } } }, icon('phone'), 'Choose from this phone'), err,
      h('.row', {}, h('button', { type: 'button', onclick: () => { usesPhone('tone-stop'); dlg.close(); } }, 'Cancel'), h('button.primary', { type: 'submit' }, 'Use this sound'))));
  };
  return [h('p.soft', {}, 'These are for this phone only.'), h('.soundlist', {}, st.kinds.map(k => line(k.title, k.about, h('button', { onclick: () => change(k), 'aria-label': `Sound for ${k.title}: ${k.name}` }, icon(k.off ? 'alert' : 'loud'), k.off ? 'Turned off' : k.name)))),
    line('Vibration, pop-ups and turned-off alerts', 'In Android’s own settings for Pring', h('button', { onclick: run(() => usesPhone('sounds')) }, 'Open'))];
}
/* ---- security ---- */
const LOG = { signed_in: ['key', 'Signed in'], unlocked: ['lock', 'Opened server settings in the app'], wrong: ['alert', 'Wrong password'], wrong_code: ['alert', 'Wrong two-step code'], blocked: ['alert', 'Too many attempts, kept out'],
  password: ['key', 'Changed a password'], two_step_on: ['shield', 'Turned on two-step sign-in'], two_step_off: ['alert', 'Turned off two-step sign-in'], admin: ['shield', 'Made someone an admin'], proxies: ['server', 'Changed the trusted proxies'],
  https_on: ['lock', 'Passwords only over https: on'], https_off: ['alert', 'Passwords only over https: off'], phone: ['phone', 'Connected a phone'], ha: ['home', 'Connected Home Assistant'], backup: ['disk', 'Downloaded a backup'] };
const sessionRow = (x, named) => h('.person.plain', {}, h('span.who', {}, h('strong', {}, named ? `${x.name}: ${x.label}` : x.label), h('span.fresh', {}, `${x.current ? 'This browser' : `Last used ${ago(x.last_used)}`}, signed in ${dayClock(x.created)}${x.ip && ` from ${x.ip}`}`)),
  x.current ? h('span') : h('button.danger', { onclick: run(async () => { await api('sessions/' + x.id, 'DELETE'); toast('Signed out'); drawPanel(); }) }, 'Sign out'));
const check = (ok, title, text, act) => h('.checkup', { className: 'checkup ' + (ok ? 'ok' : 'todo') }, icon(ok ? 'check' : 'alert'), h('span', {}, h('strong', {}, title), text && h('small', {}, text)), act || h('span'));
function twoStepForm() {
  const err = h('p.err'), pw = h('input', { type: 'password', name: 'password', required: true, autocomplete: 'current-password' });
  open(h('form', { onsubmit: async e => { e.preventDefault(); try { scan(await api('me/two-step', 'POST', { password: pw.value })); } catch (x) { err.textContent = x.message; } } },
    h('h1', {}, 'Two-step sign-in'), h('p', {}, 'After your password, Pring asks for a code from an authenticator app such as Google Authenticator, Aegis or 1Password. A stolen password is then not enough.'),
    h('label', {}, 'Your Pring password', pw), err, h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.primary', { type: 'submit' }, 'Continue'))));
  const scan = k => { const bad = h('p.err'), box = h('input', { name: 'code', required: true, inputMode: 'numeric', autocomplete: 'one-time-code', maxLength: 10 });
    open(h('form.pair', { onsubmit: async e => { e.preventDefault(); try { done((await api('me/two-step/confirm', 'POST', { code: box.value })).codes); } catch (x) { bad.textContent = x.message; } } },
      h('h1', {}, 'Scan this with the app'), h('img', { src: k.qr, alt: 'Code for your authenticator app' }), h('p.soft', {}, 'Or enter this key by hand: ', h('code', {}, k.secret)), h('label', {}, 'The code it shows now', box), bad,
      h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.primary', { type: 'submit' }, 'Turn on')))); box.focus(); };
  const done = codes => { open(h('.pair', {}, h('h1', {}, 'Two-step sign-in is on'), h('p', {}, 'Save these recovery codes somewhere safe, away from your phone. Each works once if you lose the authenticator app. They are not shown again.'),
    h('pre.recovery', {}, codes.join('\n')), h('.row', {}, h('button', { onclick: run(async () => { await navigator.clipboard.writeText(codes.join('\n')); toast('Copied'); }) }, 'Copy'), h('button.primary', { onclick: () => { dlg.close(); drawPanel(); } }, 'I saved them')))); };
}
function twoStepOff() {
  const err = h('p.err'), pw = h('input', { type: 'password', required: true, autocomplete: 'current-password' });
  open(h('form', { onsubmit: async e => { e.preventDefault(); try { await api('me/two-step/off', 'POST', { password: pw.value }); dlg.close(); toast('Two-step sign-in is off'); drawPanel(); } catch (x) { err.textContent = x.message; } } },
    h('h1', {}, 'Turn off two-step sign-in?'), h('p', {}, 'Your password alone will be enough to sign in.'), h('label', {}, 'Your Pring password', pw), err,
    h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.danger', { type: 'submit' }, 'Turn off'))));
}
const canSee = x => x.admin ? S.me.admin : x.when();
function unlockForm() {
  const err = h('p.err');
  return h('form.unlock', { onsubmit: async e => { e.preventDefault(); try { await usesPhone('unlock', { password: e.target.password.value }); S.me.admin = true; drawPanel(); toast('Server settings are open for 30 minutes'); } catch (x) { err.textContent = x.message; } } },
    h('h2', {}, 'Server settings'), h('p.soft', {}, 'Enter your Pring password to manage people, tracking, the server and backups from this phone.'),
    h('.searchbox', {}, h('input', { type: 'password', name: 'password', required: true, autocomplete: 'current-password', 'aria-label': 'Password', placeholder: 'Password' }), h('button.primary.wide', { type: 'submit' }, icon('lock'), 'Unlock')), err);
}
async function settingsView(box) {
  const wide = !phoneSize.matches, all = Object.entries(SECTIONS).filter(([, x]) => canSee(x));
  if (S.section && !all.some(([k]) => k === S.section)) S.section = null;
  const open = S.section || (wide ? all[0][0] : null);
  const row = ([k, x]) => { const b = h('button.section', { onclick: () => go('settings', k) }, h('i', {}, icon(x.icon)), h('span', {}, h('strong', {}, x.title), h('span.fresh', {}, x.about)), icon('next')); b.setAttribute('aria-current', k === open); return b; };
  const menu = h('.menu', {}, h('h1.pagetitle', {}, 'Settings'), all.filter(([, x]) => !x.admin).map(row), all.some(([, x]) => x.admin) && h('h2', {}, 'For everyone on this server'), all.filter(([, x]) => x.admin).map(row), native && S.mayAdmin && !S.me.admin && unlockForm());
  if (!open) return box.replaceChildren(menu);
  const x = SECTIONS[open], body = h('.sectionbody', {}, h('p.soft', {}, 'Loading…')), page = h('section.settings', {}, h('.ident', {}, !wide && h('button.round', { onclick: () => go('settings'), 'aria-label': 'Back to settings' }, icon('back')), h('h1', {}, x.title)), body);
  box.replaceChildren(...(wide ? [h('.two', {}, menu, page)] : [page]));
  try { const kids = await x.view(); if (S.view === 'settings' && body.isConnected) body.replaceChildren(...kids.flat().filter(Boolean)); } catch (e) { body.replaceChildren(h('p.err', {}, e.message)); }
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
  if (native) return usesPhone('help'); // the phone's own version keeps trying, and can text
  if (S.sos.some(s => s.user_id === S.me.id)) return;
  if (!await holdToConfirm('Call for help?', "This sounds an alarm on everyone's phone and shows them where your phone is. It does not contact emergency services.", 'Hold to call for help')) return;
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
  for (let n = 0; ; n++) {
    try { await api('sos', 'POST', { id }); return; }
    catch (e) { toast(`Not sent yet. ${e.message} Trying again.`); if (n > 60) throw e; await new Promise(r => setTimeout(r, 3000)); }
  }
}
function drawHeader() {
  const box = $('.header'); if (!box) return;
  const st = S.phone, me = who(S.me.id), bad = st ? st.problem : !S.live;
  const text = S.view === 'settings' && S.section ? 'Settings' : { person: who(S.sel)?.name, places: 'Places', messages: 'Messages', activity: 'Activity', settings: 'Settings' }[S.view] || S.config.app_name;
  const sub = st ? st.missing ? 'Finish setting up this phone' : st.text : S.live ? 'Live' : 'Offline';
  patch(box, h('img', { src: '/static/icon.svg', alt: '' }), h('button.state' + (bad || st?.missing ? '.bad' : ''), { onclick: () => st?.missing ? run(() => usesPhone('permissions'))() : go('settings', native ? 'phone' : null) }, h('strong', {}, text), h('span', {}, sub)),
    h('button.sosbtn', { onclick: run(callForHelp), 'aria-label': 'Call for help', title: 'Call for help' }, 'SOS'), me && h('button.round.meicon', { onclick: () => go('settings', 'me'), 'aria-label': 'Me' }, avatar(me)));
}
function drawAlerts() {
  const kids = S.sos.map(s => {
    const p = who(s.user_id), mine = s.user_id === S.me.id, went = s.people.filter(x => x.responding).map(x => x.name), got = s.people.filter(x => x.delivered).length;
    return h('.sosbar', { role: 'alert' }, icon('alert'), h('.grow', {}, h('strong', {}, mine ? 'You called for help' : s.reason === 'crash' ? `${s.name} may have crashed` : `${s.name} needs help`), h('span', {}, `Since ${clock(s.started)}${p?.fix ? `, ${whereText(p)}` : ''}. ${went.length ? `${went.join(', ')} responding.` : s.people.length ? `Reached ${got} of ${s.people.length} phones.` : 'No other phones are connected.'}`)),
      h('.row', {}, p?.fix && h('button', { onclick: () => go('person', p.id) }, 'Show on map'),
        !mine && !s.people.some(x => x.user_id === S.me.id && x.responding) && h('button', { onclick: run(() => api(`sos/${s.id}/reply`, 'POST', { state: 'responding' })) }, "I'm responding"),
        (mine || S.me.admin) && h('button.ghosted', { onclick: run(async () => { if (await ask('End this call for help?', 'Every phone stops alerting.', 'End it')) await api(`sos/${s.id}/end`, 'POST'); }) }, 'End')));
  });
  if (!S.live && S.people.length) kids.unshift(h('.offline', {}, icon('alert'), native ? `Offline. Showing what this phone saved${S.asOf ? ` ${now() - S.asOf < 72e6 ? `at ${clock(S.asOf)}` : dayClock(S.asOf)}` : ''}.` : 'Not connected to the server. Trying again. Positions may be out of date.'));
  // Apps from before 1.2 show this page straight from the server and can't update themselves yet.
  if (S.me?.kind === 'app' && !native) kids.push(h('.offline', {}, icon('phone'), `One last update by hand: open ${S.config.public_url || location.origin}/download/pring.apk in this phone's browser and install it. After that the app updates itself.`));
  patch($('#alerts'), ...kids);
  document.querySelectorAll('.sosbtn').forEach(b => b.hidden = !native && S.sos.some(s => s.user_id === S.me.id));
  drawHeader();
  document.title = S.sos.length ? `HELP: ${S.sos.map(s => s.name).join(', ')}` : S.config.app_name || 'Pring';
}

/* ---- sign-in, setup, pairing page ---- */
function gate(title, ...kids) {
  document.body.classList.add('gated');
  app.replaceChildren(h('main.gate', {}, h('header', {}, h('img', { src: '/static/icon.svg', alt: '' }), h('h1', {}, title)), ...kids));
}
function authForm(fields, button, path) {
  const err = h('p.err');
  return h('form', { onsubmit: async e => { e.preventDefault(); const b = Object.fromEntries(new FormData(e.target)); try { const r = await api(path, 'POST', b); if (r.need_code) { err.textContent = ''; const c = codeField(); e.target.querySelector('button').before(c); $('input', c).focus(); return; } if (self !== top && !(await api('me').catch(() => null))) { err.replaceChildren('Signed in, but this browser doesn’t keep the sign-in inside Home Assistant. ', h('a', { href: location.origin, target: '_blank', rel: 'noopener' }, 'Open Pring in its own tab')); return; } location.pathname === '/manage' ? location.reload() : location.replace('/'); } catch (x) { err.textContent = x.message; } } },
    fields.map(([name, label, help, extra]) => h('label', {}, label, h('input', { name, required: true, ...extra }), help && h('small', {}, help))), err, h('button.primary', { type: 'submit' }, button));
}
const codeField = () => h('label', {}, 'Code from your authenticator app', h('input', { name: 'code', required: true, autocomplete: 'one-time-code', autocapitalize: 'none', maxLength: 20 }), h('small', {}, 'Lost it? A recovery code works too.'));
function pairPage(info) {
  const code = decodeURIComponent(location.hash.slice(1));
  if (!code) return gate(info.name, h('p', {}, 'Scan the code shown on the server again. This link is missing its code.'));
  gate(`Connect this phone to ${info.name}`,
    info.apk ? h('a.btn', { href: '/download/pring.apk' }, '1. Install the app') : h('p.err', {}, "The Android app hasn't been built on this server yet."),
    h('p.soft', {}, 'Open the download when it finishes and allow the install. Then come back to this page.'),
    h('a.btn.primary', { href: `intent://pair?server=${encodeURIComponent(location.origin)}&code=${encodeURIComponent(code)}#Intent;scheme=pring;package=com.gigabytegrove.pring;end` }, '2. Connect this phone'),
    h('p', {}, 'Once connected, this phone shares its location with the people on this server that its admin allows, and a notification shows the whole time it does.'),
    h('p.soft', {}, 'If this phone already had Pring from before version 1.6, uninstall that one after connecting. You will see two for a moment.'),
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
  const bar = h('nav.tabsbar', { 'aria-label': 'Main' }, nav('people', 'Map', 'map'), nav('places', 'Places', 'pin'), nav('messages', 'Messages', 'chat'), nav('activity', 'Activity', 'list'), nav('settings', 'Settings', 'sliders'));
  const top = h('.top', {}, h('button.handle', { 'aria-label': 'Resize the panel' }), h('.brand', {}, h('img', { src: '/static/icon.svg', alt: '' }), h('span', {}, S.config.app_name)));
  const panel = h('aside.panel', {}, top, h('.scroll'));
  document.body.classList.toggle('in-app', inApp);
  app.replaceChildren(h('header.header'), h('.shell.v-people', {}, h('main', { id: 'map' }), h('.tools', {}, h('button', { onclick: () => { setFollow(false); fitAll(); }, 'aria-label': 'Show everyone', title: 'Show everyone' }, icon('fit')), h('button', { id: 'layerbtn', hidden: true, 'aria-expanded': 'false', 'aria-label': 'Street, satellite or hybrid map', title: 'Street, satellite or hybrid map', onclick: () => showLayers($('.layers').hidden) }, icon('layers')),
    h('.layers', { hidden: true, onkeydown: e => { if (e.key === 'Escape') { e.stopPropagation(); showLayers(false); $('#layerbtn').focus(); } } }, Object.entries(LAYERS).map(([k, [t, about]]) => { const b = h('button', { onclick: () => pickLayer(k) }, h('strong', {}, t), h('small', {}, about)); b.dataset.v = k; return b; })), h('button', { id: 'follow', hidden: true, onclick: () => { setFollow(!S.follow); const p = who(S.sel); if (S.follow && p) { if (win || S.scrub != null) { win = null; S.scrub = null; ghost?.remove(); ghost = null; loadHistory(); } look([p.fix.lat, p.fix.lon], Math.max(map.getZoom(), 15)); } } }, icon('target')),
    h('.zoom', {}, h('button', { onclick: () => map.zoomIn(), 'aria-label': 'Zoom in' }, icon('plus')), h('button', { onclick: () => map.zoomOut(), 'aria-label': 'Zoom out' }, h('span.minus'))), h('button.sosbtn', { onclick: run(callForHelp), 'aria-label': 'Call for help', title: 'Call for help' }, 'SOS')), panel));
  const placeBar = () => phoneSize.matches ? app.append(bar) : top.append(bar);
  placeBar(); phoneSize.addEventListener('change', () => { placeBar(); drawPanel(); });
  if (native) usesPhone('status').then(st => { S.phone = st; drawHeader(); layerButton(); }).catch(() => {});
  if (inApp && !native) bar.lastChild.remove(); // very old apps can't use settings here
  makeSheet(top, panel); snap(1);
  makeMap($('#map')); receive({ type: 'state', ...st }); drawHeader(); drawPanel(); connect(); layerButton(); loadSuggestions();
  if (location.pathname === '/manage' && S.me.kind === 'web') go('settings');
  setInterval(() => { if (S.view === 'people') drawPanel(); if (S.view === 'person') { drawHead(); if (S.scrub == null) describe(); } drawPins(); }, 10000);
}
start().catch(e => gate('Something went wrong', h('p', {}, e.message), h('button', { onclick: () => location.reload() }, 'Try again')));
