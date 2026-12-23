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
async function api(path, method = 'GET', body) {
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
const ago = ts => { const s = (now() - ts) / 1000; return s < 5 ? 'just now' : s < 60 ? `${Math.round(s)} s ago` : `${span(s * 1000)} ago`; };
const imperial = () => S.config.units === 'imperial';
const speed = v => imperial() ? `${Math.round(v * 2.23694)} mph` : `${Math.round(v * 3.6)} km/h`;
const far = m => imperial() ? (m < 160 ? `${Math.round(m * 3.28084)} ft` : `${(m / 1609.34).toFixed(1)} mi`) : (m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`);
const initials = n => n.split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase();
const localInput = ts => { const d = new Date(ts - new Date(ts).getTimezoneOffset() * 60000); return d.toISOString().slice(0, 16); };

/* ---- state ---- */
const S = { me: null, people: [], places: [], sos: [], config: {}, skew: 0, view: 'people', sel: null, hist: null, scrub: null, pings: {}, live: false };
const who = id => S.people.find(p => p.id === id);
const isStale = p => !p.last_seen || now() - p.last_seen > S.config.offline_after_s * 1000;
function whereText(p) {
  if (!p.paired && !p.fix) return 'No phone connected';
  if (p.gps === 'no_permission') return "The app isn't allowed to use location";
  if (p.gps === 'off') return 'Location is turned off on their phone';
  if (!p.fix) return 'Waiting for a first location';
  const t = p.spot ? span(now() - p.spot.since) : '';
  if (p.spot?.kind === 'place') return `${p.spot.name} for ${t}`;
  if (p.spot?.kind === 'stop') return `Stopped for ${t}`;
  const v = p.fix.speed > 1 && !isStale(p) ? ` at ${speed(p.fix.speed)}` : '';
  return `On the move${v}`;
}
const freshText = p => !p.last_seen ? '' : isStale(p) ? `No signal, last seen ${ago(p.last_seen)}` : `Updated ${ago(p.last_seen)}`;

/* ---- live connection ---- */
let sock, retry = 1000;
function connect() {
  sock = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/ws`);
  sock.onmessage = e => { const m = JSON.parse(e.data); receive(m); };
  sock.onclose = e => {
    S.live = false; drawAlerts();
    if (e.code === 4401) return location.reload();
    setTimeout(connect, retry); retry = Math.min(retry * 2, 20000);
  };
}
function receive(m) {
  if (m.type === 'state') {
    const first = !S.people.length;
    Object.assign(S, { people: m.people, places: m.places, sos: m.sos, config: m.config, skew: m.now - Date.now(), live: true });
    retry = 1000;
    if (S.sel && !who(S.sel)) go('people');
    drawPlaces(); drawPins(); drawAlerts();
    if (first) fitAll();
    if (['people', 'places', 'person'].includes(S.view)) drawPanel();
    if (S.view === 'person') loadHistory();
  } else if (m.type === 'person') {
    const i = S.people.findIndex(p => p.id === m.person.id);
    if (i < 0) S.people.push(m.person); else S.people[i] = m.person;
    drawPins();
    if (S.view === 'people') drawPanel();
    if (S.sel === m.person.id && S.view === 'person') { drawHead(); follow(m.person); }
  } else if (m.type === 'ping_update') {
    const p = m.ping;
    if (S.pings[p.to_user] === undefined && p.from_user !== S.me.id) return;
    S.pings[p.to_user] = p; drawPins();
    if (S.sel === p.to_user) drawHead();
    setTimeout(() => { if (S.pings[p.to_user]?.id === p.id) { delete S.pings[p.to_user]; drawPins(); if (S.sel === p.to_user && S.view === 'person') drawHead(); } }, p.answered ? 15000 : 60000);
  } else if (m.type === 'sos') {
    S.sos = S.sos.filter(s => s.id !== m.sos.id);
    if (!m.sos.ended) S.sos.push(m.sos); else toast(`${m.sos.name}'s call for help was ended by ${m.sos.ended_by}.`);
    drawAlerts(); drawPins();
  }
}

/* ---- map ---- */
let map, pins = {}, placeLayer, trail, ghost, halo, draft;
function makeMap(el) {
  map = L.map(el, { zoomControl: false, maxZoom: 19 }).setView([39.5, -98.35], 4);
  L.control.zoom({ position: 'topright' }).addTo(map);
  L.tileLayer('/tiles/{z}/{x}/{y}.png', { maxZoom: 19, attribution: S.config.tile_attribution }).addTo(map);
  map.attributionControl.setPrefix(false);
  placeLayer = L.layerGroup().addTo(map); trail = L.layerGroup().addTo(map);
  new ResizeObserver(() => map.invalidateSize()).observe(el);
  map.on('zoomend', drawPins);
  map.on('click', e => { if (draft) { draft.at = e.latlng; drawDraft(); } });
}
function drawPins() {
  if (!map) return;
  const seen = new Set(), used = [];
  for (const p of S.people) {
    if (!p.fix) continue;
    seen.add(String(p.id));
    const help = S.sos.some(s => s.user_id === p.id), ringing = S.pings[p.id] && !S.pings[p.id].answered;
    const el = h('.pin' + (help ? '.help' : '') + (help || ringing ? '.rings' : ''), { style: { '--c': p.color } }, h('.dot' + (isStale(p) && !help ? '.stale' : ''), {}, initials(p.name)));
    const at = [p.fix.lat, p.fix.lon], px = map.latLngToLayerPoint(at);
    const crowd = used.filter(q => q.distanceTo(px) < 30).length; used.push(px); // side by side, never hidden
    const icon = L.divIcon({ className: '', html: el, iconSize: [42, 42], iconAnchor: [21 - crowd * 32, 21] });
    const key = el.outerHTML + crowd;
    if (!pins[p.id]) pins[p.id] = L.marker(at, { icon, title: p.name, alt: p.name, zIndexOffset: 500 }).addTo(map).on('click', () => go('person', p.id));
    else { pins[p.id].setLatLng(at); if (pins[p.id].key !== key) pins[p.id].setIcon(icon); }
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
  for (const p of S.places) L.circle([p.lat, p.lon], { radius: p.radius, color: '#0B7A75', weight: 2, fillOpacity: .08, interactive: S.view !== 'places' || !draft })
    .bindTooltip(h('span', {}, p.name), { direction: 'top' }).addTo(placeLayer);
}
function fitAll() {
  const pts = S.people.filter(p => p.fix).map(p => [p.fix.lat, p.fix.lon]).concat(S.places.map(p => [p.lat, p.lon]));
  if (pts.length) map.fitBounds(pts, { padding: [60, 60], maxZoom: 16 });
}

/* ---- navigation ---- */
function go(view, id = null) {
  S.view = view; S.sel = id; S.hist = null; S.scrub = null; win = null; stopDraft();
  trail.clearLayers(); ghost?.remove(); ghost = null;
  $('.shell').className = 'shell' + (view === 'settings' ? ' solo' : '') + (view === 'person' ? ' person-open' : '');
  $('.ribbon')?.remove();
  drawPanel(); drawPins();
  if (view === 'person') {
    const p = who(id);
    if (p.fix) map.setView([p.fix.lat, p.fix.lon], Math.max(map.getZoom(), 15));
    loadHistory();
  }
}
function drawPanel() {
  const box = $('.scroll'), top = box.scrollTop, had = document.activeElement?.dataset?.key;
  if (S.view === 'people') box.replaceChildren(...peopleView());
  else if (S.view === 'person') { box.replaceChildren(h('.head', { style: { display: 'grid', gap: '.8rem' } }), h('.hist')); drawHead(); drawLog(); }
  else if (S.view === 'places') { if (!draft) box.replaceChildren(...placesView()); }
  else settingsView(box);
  box.scrollTop = top;
  if (had) $(`[data-key="${had}"]`)?.focus({ preventScroll: true });
  document.querySelectorAll('.top nav button').forEach(b => b.setAttribute('aria-current', b.dataset.v === S.view));
}

/* ---- people list ---- */
function battery(p) { return p.battery == null ? null : h('span.batt' + (p.battery <= 20 && !p.charging ? '.low' : ''), {}, `${p.battery}%${p.charging ? ' charging' : ''}`); }
function peopleView() {
  const none = !S.people.some(p => p.paired);
  return [
    ...S.people.map(p => {
      const b = h('button.person', { onclick: () => go('person', p.id) },
        h('.dot' + (isStale(p) ? '.stale' : ''), { style: { '--c': p.color } }, initials(p.name)),
        h('span', {}, h('strong', {}, p.name), h('span.where', {}, whereText(p)), h('span.fresh', {}, freshText(p))), battery(p));
      b.dataset.key = 'p' + p.id; return b;
    }),
    none && h('.group', { style: { display: 'grid', gap: '.6rem' } },
      h('p', {}, 'No phones are connected yet. Connect one to see it on the map.'),
      S.me.kind === 'web' && h('button.primary', { onclick: run(() => connectPhone(who(S.me.id))) }, 'Connect my phone')),
  ].filter(Boolean);
}

/* ---- one person ---- */
function drawHead() {
  const p = who(S.sel), box = $('.head'); if (!p || !box) return;
  const ping = S.pings[p.id];
  const label = !ping ? `Ping ${p.name}` : ping.answered ? `${p.name} answered` : ping.delivered ? `${p.name}'s phone is ringing` : 'Sending ping…';
  box.replaceChildren(
    h('button.plain', { onclick: () => go('people'), style: { 'justify-self': 'start' } }, 'Back to everyone'),
    h('.row', {}, h('.dot' + (isStale(p) ? '.stale' : ''), { style: { '--c': p.color } }, initials(p.name)),
      h('.grow', {}, h('h1', {}, p.name), h('span.where', {}, whereText(p)), h('span.fresh', {}, [freshText(p), p.fix && `accurate to ${far(p.fix.acc ?? 0)}`].filter(Boolean).join(', '))), battery(p)),
    h('.row', {},
      p.id !== S.me.id && p.paired && h('button.primary.grow', { disabled: !!ping && !ping.answered, onclick: run(async () => {
        S.pings[p.id] = { to_user: p.id }; drawHead();
        try { await api(`people/${p.id}/ping`, 'POST'); } catch (e) { delete S.pings[p.id]; drawHead(); throw e; }
      }) }, label),
      p.fix && h('a.btn', { href: `https://www.google.com/maps/dir/?api=1&destination=${p.fix.lat},${p.fix.lon}`, target: '_blank', rel: 'noopener noreferrer' }, 'Directions'),
      p.fix && p.spot?.kind === 'stop' && h('button', { onclick: () => startDraft({ name: '', lat: p.fix.lat, lon: p.fix.lon, radius: 100 }) }, 'Save as a place')));
}

let win = null; // null = the last 24 hours, following live; otherwise [start, end] of a chosen day
let histTimer;
async function loadHistory() {
  clearTimeout(histTimer);
  const id = S.sel, end = win ? win[1] : now(), start = win ? win[0] : end - 864e5, w = win;
  try {
    const d = await api(`people/${id}/history?start=${Math.round(start)}&end=${Math.round(end)}`);
    if (S.sel !== id || w !== win) return;
    S.hist = { ...d, start, end };
    drawTrail(); drawLog(); drawRibbon();
  } catch (e) { toast(e.message); }
  if (!win && S.sel === id) histTimer = setTimeout(loadHistory, 60000);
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
  for (const l of lines) if (l.length > 1) { L.polyline(l, { color: '#fff', weight: 8, opacity: .8, interactive: false }).addTo(trail); L.polyline(l, { color: c, weight: 4, interactive: false }).addTo(trail); }
  for (const s of S.hist.segments) if (s.kind === 'stay') L.circleMarker([s.lat, s.lon], { radius: 8, color: '#fff', weight: 2, fillColor: c, fillOpacity: 1 })
    .bindTooltip(h('span', {}, `${s.name || 'Stop'}, ${span(segEnd(s) - s.start)}`)).on('click', () => scrubTo(s.start)).addTo(trail);
}
const segEnd = s => s.ongoing ? now() : s.end;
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
  box.replaceChildren(h('h2', {}, day), segs.length ? h('ol.log', { style: { '--c': p.color } }, segs.map(s => {
    const li = h('li.' + s.kind, {}, h('button', { onclick: () => scrubTo(Math.max(s.start, S.hist.start)) }, h('time', {}, clock(s.start)), h('i'), h('span', {}, h('strong', {}, segTitle(s)), h('span.soft', {}, segDetail(s)))));
    li.seg = s; return li;
  })) : h('p.soft', {}, `No locations from ${p.name} in this period.`));
  markLog();
}
function markLog() { document.querySelectorAll('.log li').forEach(li => li.classList.toggle('now', S.scrub != null && li.seg === segAt(S.scrub))); }
const segAt = ts => S.hist.segments.findLast(s => s.start <= ts && ts <= segEnd(s));

/* ---- time ribbon ---- */
function drawRibbon() {
  const H = S.hist, p = who(S.sel), pct = t => `${Math.min(100, Math.max(0, (t - H.start) / (H.end - H.start) * 100))}%`;
  let r = $('.ribbon');
  if (!r) {
    r = h('.ribbon', {}, h('output', { id: 'at' }), h('.track', {}, h('.bars'), h('input', { type: 'range', step: 5000, 'aria-label': 'Time of day', oninput: e => scrubTo(+e.target.value, false) })), h('.ticks'),
      h('.when', {}, h('label', {}, 'Go to', h('input', { type: 'datetime-local', id: 'goto', onchange: e => jump(new Date(e.target.value).getTime()) })), h('button', { id: 'live', onclick: () => { win = null; S.scrub = null; ghost?.remove(); ghost = null; loadHistory(); } }, 'Last 24 hours')));
    $('.stage').append(r);
  }
  r.style.setProperty('--c', p.color);
  $('.bars').replaceChildren(...H.segments.map(s => h(`span.${s.kind}${s.kind === 'stay' && !s.name ? '.unnamed' : ''}`, { title: segTitle(s), style: { left: pct(s.start), right: `calc(100% - ${pct(segEnd(s))})` } })));
  const i = $('.track input'); i.min = H.start; i.max = H.end;
  $('.ticks').replaceChildren(...[0, .25, .5, .75, 1].map(k => h('span', {}, k === 1 && !win ? 'Now' : clock(H.start + (H.end - H.start) * k))));
  $('#goto').max = localInput(now());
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
    if (pan || !map.getBounds().pad(-.1).contains(at)) map.panTo(at);
  } else { ghost?.remove(); ghost = null; }
  describe(w); markLog();
}
function describe(w) {
  const out = $('#at'); if (!out) return;
  const ts = S.scrub, p = who(S.sel);
  $('#live').hidden = !win && ts == null;
  if (ts == null) { out.textContent = `Now: ${whereText(p)}`; return; }
  const s = segAt(ts);
  let t = !w ? 'no location yet' : w.old ? `last seen here at ${clock(w.at)}` : s?.kind === 'stay' ? `${segTitle(s)}, there ${span(segEnd(s) - s.start)} from ${clock(s.start)}` : w.speed > 1 ? `on the move at ${speed(w.speed)}` : 'on the move';
  out.textContent = `${dayClock(ts)}: ${t}`;
}

/* ---- places ---- */
function placesView() {
  return [h('h1', {}, 'Places'), h('p.soft', {}, 'Places give stops a name and drive arrivals and departures in Home Assistant.'),
    h('button.primary', { onclick: () => { const c = map.getCenter(); startDraft({ name: '', lat: c.lat, lon: c.lng, radius: 100 }); } }, 'Add a place'),
    h('div', {}, S.places.map(p => h('.item', {}, h('.grow', {}, h('strong', {}, p.name), h('span.fresh', {}, `Within ${far(p.radius)}`)),
      h('button', { onclick: () => startDraft(p) }, 'Edit'))))];
}
function startDraft(p) {
  if (S.view !== 'places') go('places');
  draft = { ...p, at: L.latLng(p.lat, p.lon) };
  map.setView(draft.at, Math.max(map.getZoom(), 16)); drawDraft();
  const err = h('p.err'), size = h('small', {}, far(p.radius));
  const done = () => { stopDraft(); drawPanel(); };
  $('.scroll').replaceChildren(h('h1', {}, p.id ? `Edit ${p.name}` : 'Add a place'), h('p.soft', {}, 'Tap the map to move the circle.'),
    h('form', { onsubmit: async e => {
      e.preventDefault();
      try {
        await api('places' + (p.id ? '/' + p.id : ''), p.id ? 'PUT' : 'POST', { name: e.target.name.value, lat: draft.at.lat, lon: L.Util.wrapNum(draft.at.lng, [-180, 180], true), radius: draft.radius });
        done(); toast('Place saved');
      } catch (x) { err.textContent = x.message; }
    } }, h('label', {}, 'Name', h('input', { name: 'name', required: true, maxLength: 40, value: p.name, autocomplete: 'off', placeholder: 'Home, School, Work' })),
      h('label', {}, 'Size', h('input', { type: 'range', min: 30, max: Math.max(1000, p.radius), step: 10, value: p.radius, oninput: e => { draft.radius = +e.target.value; size.textContent = far(draft.radius); drawDraft(); } }), size), err,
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
    const end = v => { dlg.close(); ok(v); };
    dlg.oncancel = () => ok(false);
    open(h('.pair', {}, h('h1', {}, title), h('p', {}, text), h('.row', {}, h('button', { onclick: () => end(false) }, 'Cancel'), h('button.danger', { onclick: () => end(true) }, yes))));
  });
}
async function connectPhone(p) {
  const c = await api(`people/${p.id}/pair-code`, 'POST', { origin: location.origin });
  const local = /\/\/(localhost|127\.)/.test(c.server);
  open(h('.pair', {}, h('h1', {}, `Connect ${p.name}'s phone`),
    local ? h('p.err', {}, `A phone can't open ${c.server}. Open this page using your server's own address, or set PRING_PUBLIC_URL, and try again.`)
      : h('p', {}, "Point the phone's camera at this code. It installs the app and connects it."),
    !local && h('img.qr', { src: c.qr, alt: 'QR code to connect a phone' }),
    h('p.soft', {}, `Or type these into the app. The code works once, for ${c.minutes} minutes.`),
    h('p', {}, 'Server: ', h('code', {}, c.server)), h('p', {}, 'Code: ', h('code', {}, c.code)),
    p.paired && h('p', {}, `This replaces the phone ${p.name} has connected now.`),
    h('.row', {}, h('button.primary', { onclick: () => dlg.close() }, 'Done'))));
}
function personForm(u) {
  const err = h('p.err');
  open(h('.pair', {}, h('h1', {}, u ? `Edit ${u.name}` : 'Add a person'), h('form', { onsubmit: async e => {
    e.preventDefault(); const f = e.target, b = { name: f.name.value, username: f.username.value || null, password: f.password.value || null, admin: f.admin.checked };
    if (u) b.color = f.color.value;
    try { const r = await api('people' + (u ? '/' + u.id : ''), u ? 'PUT' : 'POST', b); dlg.close(); drawPanel(); if (!u) await connectPhone({ id: r.id, name: b.name }); } catch (x) { err.textContent = x.message; }
  } }, h('label', {}, 'Name', h('input', { name: 'name', required: true, maxLength: 40, value: u?.name || '', autocomplete: 'off' })),
    u && h('label', {}, 'Color', h('input', { type: 'color', name: 'color', value: u.color })),
    h('p.soft', {}, 'The phone app needs no password. Fill these in only if this person should also sign in from a browser.'),
    h('label', {}, 'Username', h('input', { name: 'username', value: u?.username || '', autocomplete: 'off', minLength: 2 })),
    h('label', {}, 'Password', h('input', { name: 'password', type: 'password', minLength: 10, autocomplete: 'new-password' }), h('small', {}, u?.can_sign_in ? 'Leave empty to keep the current one.' : 'At least 10 characters.')),
    h('label.check', {}, h('input', { type: 'checkbox', name: 'admin', checked: !!u?.admin }), 'Admin: can manage people and settings'), err,
    h('.row', {}, h('button', { type: 'button', onclick: () => dlg.close() }, 'Cancel'), h('button.primary', { type: 'submit' }, u ? 'Save' : 'Add person')))));
}

/* ---- settings ---- */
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
  const adm = S.me.admin, [users, has] = adm ? await Promise.all([api('people'), api('ha/connections')]) : [[], []];
  if (S.view !== 'settings') return;
  const c = S.config, me = who(S.me.id), cErr = h('p.err'), pErr = h('p.err');
  box.replaceChildren(
    h('section.group', {}, h('.row', {}, h('h1.grow', {}, 'People'), adm && h('button.primary', { onclick: () => personForm() }, 'Add a person')),
      h('div', {}, (adm ? users : [me]).map(u => { const p = who(u.id) || u; return h('.item', {}, h('.grow', {}, h('strong', {}, u.name), h('span.fresh', {}, p.paired ? `${p.phone || 'Phone'} connected${p.app_version ? `, app ${p.app_version}` : ''}` : 'No phone connected')),
        h('button', { onclick: run(() => connectPhone(p)) }, 'Connect phone'), adm && h('button', { onclick: () => personForm(u) }, 'Edit'),
        adm && p.paired && h('button', { onclick: run(async () => { if (await ask(`Disconnect ${u.name}'s phone?`, 'It stops sharing until you connect it again. History is kept.', 'Disconnect')) { await api(`people/${u.id}/phone`, 'DELETE'); setTimeout(drawPanel, 300); } }) }, 'Disconnect'),
        adm && u.id !== S.me.id && h('button.danger', { onclick: run(async () => { if (await ask(`Delete ${u.name}?`, 'Their whole location history is deleted too. This cannot be undone.', 'Delete person')) { await api('people/' + u.id, 'DELETE'); drawPanel(); } }) }, 'Delete')); }))),
    ...(adm ? [
      h('section.group', {}, h('h1', {}, 'Tracking'), h('form', { onsubmit: async e => {
        e.preventDefault(); const f = e.target, b = { units: f.units.value, emergency_number: f.emergency_number.value };
        for (const [k] of FIELDS) b[k] = +f[k].value;
        try { await api('config', 'PUT', b); cErr.textContent = ''; toast('Settings saved and sent to every phone'); } catch (x) { cErr.textContent = x.message; }
      } }, FIELDS.map(([k, l, unit, min, max, help]) => h('label', {}, `${l} (${unit})`, h('input', { type: 'number', name: k, min, max, required: true, value: c[k] }), help && h('small', {}, help))),
        h('label', {}, 'Units', h('select', { name: 'units' }, h('option', { value: 'imperial', selected: c.units === 'imperial' }, 'Miles and feet'), h('option', { value: 'metric', selected: c.units === 'metric' }, 'Kilometers and meters'))),
        h('label', {}, 'Emergency number', h('input', { name: 'emergency_number', value: c.emergency_number, pattern: '[0-9+*#]{0,15}', inputMode: 'tel' }), h('small', {}, 'Offered as a call button after someone calls for help. Leave empty to hide it.')),
        cErr, h('button.primary', { type: 'submit' }, 'Save tracking settings'))),
      h('section.group', {}, h('h1', {}, 'Home Assistant'), h('div', {}, has.map(x => h('.item', {}, h('.grow', {}, h('strong', {}, x.label), h('span.fresh', {}, `Last used ${ago(x.last_used)}`)), h('button.danger', { onclick: run(async () => { await api('ha/connections/' + x.id, 'DELETE'); drawPanel(); }) }, 'Disconnect')))),
        h('button', { onclick: run(async () => { const k = await api('ha/pair-code', 'POST', { origin: location.origin }); open(h('.pair', {}, h('h1', {}, 'Connect Home Assistant'), h('p', {}, 'In Home Assistant, open Settings, Devices & services, Add integration, choose Pring, and enter:'), h('p', {}, 'Server: ', h('code', {}, k.server)), h('p', {}, 'Code: ', h('code', {}, k.code)), h('p.soft', {}, `The code works once, for ${k.minutes} minutes.`), h('.row', {}, h('button.primary', { onclick: () => { dlg.close(); drawPanel(); } }, 'Done')))); }) }, 'Connect Home Assistant'))] : []),
    h('section.group', {}, h('h1', {}, 'My sign-in'), h('form', { onsubmit: async e => { e.preventDefault(); const f = e.target; try { await api('me/password', 'POST', { current: f.current.value, new: f.new.value }); f.reset(); pErr.textContent = ''; toast('Password changed. Other browsers were signed out.'); } catch (x) { pErr.textContent = x.message; } } },
      h('input', { type: 'text', autocomplete: 'username', value: S.me.username || '', hidden: true }),
      h('label', {}, 'Current password', h('input', { type: 'password', name: 'current', required: true, autocomplete: 'current-password' })), h('label', {}, 'New password', h('input', { type: 'password', name: 'new', required: true, minLength: 10, autocomplete: 'new-password' })), pErr, h('button', { type: 'submit' }, 'Change password')),
      h('button', { onclick: run(async () => { await api('logout', 'POST'); location.reload(); }) }, 'Sign out')));
}

/* ---- calls for help ---- */
function drawAlerts() {
  const kids = S.sos.map(s => {
    const p = who(s.user_id), mine = s.user_id === S.me.id, went = s.people.filter(x => x.responding).map(x => x.name), got = s.people.filter(x => x.delivered).length;
    return h('.sosbar', { role: 'alert' }, h('.grow', {}, h('strong', {}, mine ? 'You called for help' : `${s.name} needs help`), h('span', {}, `Since ${clock(s.started)}${p?.fix ? `, ${whereText(p)}` : ''}. ${went.length ? `${went.join(', ')} responding.` : s.people.length ? `Reached ${got} of ${s.people.length} phones.` : 'No other phones are connected.'}`)),
      h('.row', {}, p?.fix && h('button', { onclick: () => go('person', p.id) }, 'Show on map'),
        !mine && !s.people.some(x => x.user_id === S.me.id && x.responding) && h('button', { onclick: run(() => api(`sos/${s.id}/reply`, 'POST', { state: 'responding' })) }, "I'm responding"),
        (mine || S.me.admin) && h('button.ghosted', { onclick: run(async () => { if (await ask('End this call for help?', 'Every phone stops alerting.', 'End it')) await api(`sos/${s.id}/end`, 'POST'); }) }, 'End')));
  });
  if (!S.live && S.people.length) kids.unshift(h('.offline', {}, 'Not connected to the server. Trying again. Positions may be out of date.'));
  $('#alerts').replaceChildren(...kids);
  document.title = S.sos.length ? `HELP: ${S.sos.map(s => s.name).join(', ')}` : S.config.app_name || 'Pring';
}

/* ---- sign-in, setup, pairing page ---- */
function gate(title, ...kids) { app.replaceChildren(h('main.gate', {}, h('header', {}, h('img', { src: '/static/icon.svg', alt: '' }), h('h1', {}, title)), ...kids)); }
function authForm(fields, button, path) {
  const err = h('p.err');
  return h('form', { onsubmit: async e => { e.preventDefault(); const b = Object.fromEntries(new FormData(e.target)); try { await api(path, 'POST', b); location.replace('/'); } catch (x) { err.textContent = x.message; } } },
    fields.map(([name, label, help, extra]) => h('label', {}, label, h('input', { name, required: true, ...extra }), help && h('small', {}, help))), err, h('button.primary', { type: 'submit' }, button));
}
function pairPage(info) {
  const code = decodeURIComponent(location.hash.slice(1));
  if (!code) return gate(info.name, h('p', {}, 'Scan the code shown on the server again. This link is missing its code.'));
  gate(`Connect this phone to ${info.name}`,
    info.apk ? h('a.btn', { href: '/download/pring.apk' }, '1. Install the app') : h('p.err', {}, "The Android app hasn't been built on this server yet."),
    h('p.soft', {}, 'Open the download when it finishes and allow the install. Then come back to this page.'),
    h('a.btn.primary', { href: `pring://pair?server=${encodeURIComponent(location.origin)}&code=${encodeURIComponent(code)}` }, '2. Connect this phone'),
    h('p', {}, 'Once connected, this phone shares its location with everyone on this server, and a notification shows the whole time it does.'),
    h('p.soft', {}, 'Code: ', h('code', {}, code)));
}

async function start() {
  const info = await api('info');
  if (location.pathname === '/pair') return pairPage(info);
  if (info.needs_setup) return gate(`Set up ${info.name}`, h('p', {}, "Enter the setup code from the server's log. You become the first admin."), authForm([
    ['code', 'Setup code', 'Run: docker compose logs pring', { autocomplete: 'off', autocapitalize: 'characters' }], ['name', 'Your name', null, { autocomplete: 'given-name', maxLength: 40 }],
    ['username', 'Username', null, { autocomplete: 'username', minLength: 2 }], ['password', 'Password', 'At least 10 characters.', { type: 'password', autocomplete: 'new-password', minLength: 10 }]], 'Finish setup', 'setup'));
  try { S.me = await api('me'); } catch { return gate(info.name, authForm([['username', 'Username', null, { autocomplete: 'username' }], ['password', 'Password', null, { type: 'password', autocomplete: 'current-password' }]], 'Sign in', 'login')); }
  const st = await api('state');
  S.config = st.config;
  const nav = (v, t) => { const b = h('button.plain', { onclick: () => go(v) }, t); b.dataset.v = v; return b; };
  app.replaceChildren(h('.shell', {}, h('aside.panel', {}, h('.top', {}, S.me.kind !== 'app' && h('img', { src: '/static/icon.svg', alt: '' }), S.me.kind !== 'app' && h('h2', {}, S.config.app_name), h('nav', {}, nav('people', 'Map'), nav('places', 'Places'), S.me.kind === 'web' && nav('settings', 'Settings'))), h('.scroll')), h('main.stage', {}, h('div', { id: 'map' }))));
  makeMap($('#map')); receive(st); drawPanel(); connect();
  setInterval(() => { if (S.view === 'people') drawPanel(); if (S.view === 'person') { drawHead(); if (S.scrub == null) describe(); } drawPins(); }, 10000);
  
}
start().catch(e => gate('Something went wrong', h('p', {}, e.message), h('button', { onclick: () => location.reload() }, 'Try again')));
