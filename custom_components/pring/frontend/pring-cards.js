/* Pring cards for Home Assistant dashboards: a live map and a list of people. Loaded by the integration; nothing to install. */
const FILES = new URL('.', import.meta.url).href;
const PIN = 38, STACK_PX = 26;
const PLACE_ICONS = { home: 'home', school: 'school', work: 'briefcase', friends: 'account-heart', shop: 'cart', gym: 'dumbbell', park: 'tree', doctor: 'medical-bag', food: 'silverware-fork-knife', church: 'church', star: 'star',
  tooth: 'tooth', stethoscope: 'stethoscope', pill: 'pill', hospital: 'hospital-building', 'first-aid': 'medical-bag', 'shopping-cart': 'cart', 'shopping-bag': 'shopping', basket: 'basket', storefront: 'storefront', 't-shirt': 'tshirt-crew', 'fork-knife': 'silverware-fork-knife', coffee: 'coffee', pizza: 'pizza', hamburger: 'hamburger', 'ice-cream': 'ice-cream', 'graduation-cap': 'school', books: 'bookshelf', backpack: 'bag-personal', baby: 'baby', 'baby-carriage': 'baby-carriage', briefcase: 'briefcase', desktop: 'desktop-classic', warehouse: 'warehouse', factory: 'factory', barbell: 'dumbbell', 'soccer-ball': 'soccer', basketball: 'basketball', football: 'football', baseball: 'baseball', golf: 'golf', 'swimming-pool': 'pool', 'gas-pump': 'gas-station', 'charging-station': 'ev-station', airplane: 'airplane', train: 'train', bus: 'bus', car: 'car', bank: 'bank', scissors: 'content-cut', wrench: 'wrench', 'washing-machine': 'washing-machine', bed: 'bed', 'film-slate': 'movie', 'paw-print': 'paw', heart: 'heart', campfire: 'campfire', tent: 'tent', cross: 'cross', mosque: 'mosque', synagogue: 'synagogue', boat: 'sail-boat', fish: 'fish', horse: 'horse', gift: 'gift', cake: 'cake', flag: 'flag', key: 'key' };
/* Any other drawing: what kind of place it is. */
const CATEGORY_ICONS = { home: 'home', family: 'home-heart', health: 'medical-bag', school: 'school', work: 'briefcase', store: 'cart', food: 'silverware-fork-knife', outdoors: 'tree', fun: 'party-popper', worship: 'hands-pray', fitness: 'dumbbell', services: 'wrench', travel: 'car' };
const placeIcon = p => PLACE_ICONS[p.icon] || CATEGORY_ICONS[p.category] || 'map-marker';
const LAYERS = { street: 'Street', photo: 'Satellite', hybrid: 'Hybrid' };

let leaflet;
/* Our own copy, handed back at once so other cards that bring Leaflet keep theirs. */
const loadLeaflet = () => leaflet ??= Promise.all([
  new Promise((ok, no) => { const s = document.createElement('script'); s.src = FILES + 'leaflet.js'; s.onload = () => ok(window.L.noConflict()); s.onerror = no; document.head.append(s); }),
  fetch(FILES + 'leaflet.css').then(r => r.text()),
]).catch(e => { leaflet = null; throw e; });

function h(tag, props = {}, ...kids) {
  const [name, ...cls] = tag.split('.'), el = document.createElement(name || 'div');
  if (cls.length) el.className = cls.join(' ');
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v); else if (k === 'style') for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x); else el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter(x => x != null && x !== false)); return el;
}
const icon = n => h('ha-icon', { icon: 'mdi:' + n });
const clock = ts => new Date(ts).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
function span(ms) { const m = Math.max(0, Math.round(ms / 60000)); if (m < 1) return 'under a minute'; if (m < 60) return `${m} min`; const x = Math.floor(m / 60); return x < 48 ? `${x} h ${m % 60} min` : `${Math.floor(x / 24)} days ${x % 24} h`; }

const STYLE = `
:host{display:block;height:100%}ha-card{height:100%;overflow:hidden;display:flex;flex-direction:column;--sun:#FFC93C;--on-sun:#3A2A00}
.dot{width:40px;height:40px;border-radius:50%;background:var(--c);color:#fff;display:grid;place-items:center;font-weight:700;overflow:hidden;flex:none}.dot img{width:100%;height:100%;display:block}.stale{filter:grayscale(1);opacity:.7}
.note{padding:16px;color:var(--secondary-text-color)}.help{color:#fff;background:#CF2438;padding:10px 16px;font-weight:700;display:flex;gap:8px;align-items:center}
button{font:inherit;cursor:pointer;border:0;border-radius:99px;min-height:40px;padding:0 14px;display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--secondary-background-color);color:var(--primary-text-color)}button.sun{background:var(--sun);color:var(--on-sun);font-weight:700}button:disabled{opacity:.55;cursor:default}button ha-icon{--mdc-icon-size:20px}
button:focus-visible,.row:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}`;

/* Shared by both cards: settings, live data and what people's rows say. */
class PringCard extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: 'open' }); this.servers = null; this.busy = {}; }
  setConfig(c) { if (c.people && !Array.isArray(c.people)) throw new Error('people must be a list of names'); this.config = { ...c }; if (this.box) { this.build(); this.draw(); } }
  set hass(x) { const dark = this._hass?.themes?.darkMode; this._hass = x; if (this.isConnected) this.listen(); if (dark !== x.themes?.darkMode) this.classList.toggle('dark', !!x.themes?.darkMode); }
  get hass() { return this._hass; }
  connectedCallback() { if (!this.box) this.build(); this.listen(); this.timer = setInterval(() => this.draw(), 30000); }
  disconnectedCallback() { clearInterval(this.timer); this.stop?.then(f => f?.()).catch(() => {}); this.stop = null; }
  listen() {
    if (this.stop || !this._hass) return;
    this.stop = this._hass.connection.subscribeMessage(m => { this.servers = m.servers; this.draw(); }, { type: 'pring/subscribe' }).catch(e => { this.stop = null; this.fail = e.message || 'Pring is not set up'; this.draw(); });
  }
  people() {
    const only = this.config?.people?.map(n => String(n).toLowerCase());
    return (this.servers || []).flatMap(s => s.people.filter(p => !only?.length || only.includes(p.name.toLowerCase())).map(p => ({ ...p, server: s, stale: !p.last_seen || Date.now() - p.last_seen > s.config.offline_after_s * 1000 })));
  }
  problem() { return this.fail && !this.servers ? this.fail : !this.servers ? 'Loading…' : !this.servers.length ? 'Add the Pring integration first, under Settings, Devices & services.' : this.servers.some(s => !s.ok) ? 'Not connected to the Pring server. Positions may be out of date.' : ''; }
  face(p) { const src = p.face && `/api/pring/${p.server.id}/face/${p.id}/${p.face}?key=${encodeURIComponent(p.server.key)}`; return h('.dot' + (p.stale ? '.stale' : ''), { style: { '--c': p.color } }, src ? h('img', { src, alt: '' }) : p.name.slice(0, 1).toUpperCase()); }
  where(p) {
    if (!p.paired && !p.fix) return 'No phone connected';
    if (p.gps === 'off' || p.gps === 'no_permission') return 'Location is off on their phone';
    if (!p.fix) return 'Waiting for a first location';
    if (p.stale) return `No signal for ${span(Date.now() - p.last_seen)}`;
    if (p.trip) return `On the way${p.trip.name ? ` to ${p.trip.name}` : ''}${p.trip.eta ? `, arrives ${p.trip.eta_from === 'navigation' ? '' : 'about '}${clock(p.trip.eta)}` : ''}`;
    const s = p.spot; if (!s) return 'Away from saved places';
    if (s.kind === 'moving') { const v = p.fix.speed; return `On the move${v > 1 ? ` at ${p.server.config.units === 'metric' ? Math.round(v * 3.6) + ' km/h' : Math.round(v * 2.23694) + ' mph'}` : ''}`; }
    const home = s.kind === 'place' && p.server.places?.find(x => x.id === s.place_id)?.category === 'home';
    return home && Date.now() - s.since >= 36e5 ? s.name : `${s.kind === 'place' ? s.name : 'Stopped'} for ${span(Date.now() - s.since)}`;
  }
  async ping(p, loud) {
    const k = `${p.server.id}/${p.id}`; this.busy[k] = loud ? 'Ringing' : 'Sent'; this.draw();
    try { await this._hass.callWS({ type: 'pring/ping', server: p.server.id, person: p.id, loud: !!loud }); }
    catch (e) { this.busy[k] = null; this.dispatchEvent(new CustomEvent('hass-notification', { detail: { message: e.message }, bubbles: true, composed: true })); }
    setTimeout(() => { delete this.busy[k]; this.draw(); }, 6000); this.draw();
  }
  buttons(p) { const b = this.busy[`${p.server.id}/${p.id}`]; return p.paired && h('.buttons', {}, h('button.sun', { disabled: !!b, onclick: e => { e.stopPropagation(); this.ping(p); } }, icon('bell'), b || 'Ping'), h('button', { disabled: !!b, title: 'Rings at full volume, even on silent', 'aria-label': `Ring ${p.name}'s phone on silent`, onclick: e => { e.stopPropagation(); if (confirm(`Ring ${p.name}'s phone at full volume?`)) this.ping(p, true); } }, icon('phone-ring'))); }
  alarms() { return (this.servers || []).flatMap(s => s.sos.map(a => h('.help', { role: 'alert' }, icon('alarm-light'), `${a.name} ${a.reason === 'crash' ? 'may have crashed' : 'needs help'}`))); }
}

class PringMapCard extends PringCard {
  static getStubConfig() { return { height: 420 }; }
  static getConfigForm() { return { schema: [{ name: 'title', selector: { text: {} } }, { name: 'height', selector: { number: { min: 200, max: 1200, step: 10, unit_of_measurement: 'px', mode: 'box' } } }, { name: 'people', selector: { text: { multiple: true } } }, { name: 'layer', default: 'street', selector: { select: { mode: 'dropdown', options: Object.entries(LAYERS).map(([value, label]) => ({ value, label })) } } }, { name: 'follow', selector: { boolean: {} }, default: false }, { name: 'places', selector: { boolean: {} }, default: true }, { name: 'controls', selector: { boolean: {} }, default: true }],
    computeLabel: s => ({ title: 'Title', height: 'Height', people: 'Only these people (names)', layer: 'Map to start with', follow: 'Keep everyone in view as they move', places: 'Show places', controls: 'Show the map buttons' })[s.name] }; }
  setConfig(c) { if (c.layer && !LAYERS[c.layer]) throw new Error(`layer must be one of ${Object.keys(LAYERS).join(', ')}`); super.setConfig(c); }
  getCardSize() { return Math.ceil((this.config?.height || 420) / 50); }
  getGridOptions() { return { columns: 12, rows: 8, min_columns: 6, min_rows: 4 }; }
  build() {
    this.map?.remove(); this.map = null; this.pins = {}; this.fitted = false; this.tiles = null; this.layer = LAYERS[this.config?.layer] ? this.config.layer : 'street';
    this.box = h('ha-card', { header: this.config?.title }, this.top = h('.top'), h('.frame', { style: { '--h': `${this.config?.height || 420}px` } }, this.el = h('.map'), this.config?.controls !== false && (this.tools = h('.tools', {},
      h('button', { title: 'Show everyone', 'aria-label': 'Show everyone', onclick: () => this.fit() }, icon('fit-to-screen-outline')),
      this.switcher = h('.layers', { role: 'group', 'aria-label': 'Kind of map' }, Object.entries(LAYERS).map(([k, t]) => h('button', { 'data-v': k, onclick: () => { this.layer = k; this.drawTiles(); } }, t)))))));
    this.shadowRoot.replaceChildren(h('style', {}, STYLE + `
.frame{flex:1;min-height:var(--h);position:relative;display:flex}:host([data-grid]) .frame{min-height:0}
.tools{position:absolute;z-index:1;right:10px;top:10px;display:grid;gap:8px;justify-items:end}.tools button{min-height:36px;padding:0 12px;background:var(--card-background-color,#fff);font-size:13px;font-weight:600}.tools>button{width:36px;padding:0;box-shadow:0 1px 5px #24305e66}
.layers{display:flex;border-radius:99px;box-shadow:0 1px 5px #24305e66;background:var(--card-background-color,#fff)}.layers button{border-radius:99px}.layers button[aria-pressed=true]{background:var(--primary-color);color:var(--text-primary-color,#fff)}
.leaflet-bottom{z-index:400}.map{flex:1;z-index:0;isolation:isolate;background:var(--secondary-background-color);font:inherit}
:host(.dark) .map:not(.photo) .leaflet-tile-pane{filter:invert(1) hue-rotate(185deg) brightness(.92) contrast(.88) saturate(.55)}
.pin{position:relative;width:38px;height:38px}.pin .dot{width:38px;height:38px;box-shadow:0 0 0 2px #fff,0 3px 8px 1px #24305e80}.under{position:absolute;inset:0}.pin>.dot{position:relative}
.tag{position:absolute;top:41px;left:50%;transform:translateX(-50%);white-space:nowrap;background:var(--card-background-color,#fff);color:var(--primary-text-color);font-weight:600;font-size:13px;line-height:1.2;padding:2px 8px;border-radius:99px;box-shadow:0 1px 4px #24305e59}
.count{position:absolute;top:-8px;left:-8px;min-width:16px;height:16px;line-height:16px;padding:0 2px;text-align:center;border-radius:99px;background:var(--sun);color:var(--on-sun);border:2px solid #fff;font-weight:700;font-size:12px;z-index:2}
.map .dot img{width:100%!important;height:100%!important;max-width:none!important;max-height:none!important}.leaflet-control-attribution{font-size:11px}.pin.sos .dot{box-shadow:0 0 0 4px #CF2438}.place{width:26px;height:26px;border-radius:9px;background:#1B7F4C;color:#fff;border:2px solid #fff;box-sizing:border-box;display:grid;place-items:center;box-shadow:0 2px 6px #24305e66;transition:translate .2s}.place ha-icon{--mdc-icon-size:16px}.place.lift{translate:0 -36px}.goal{background:var(--c)}
.leaflet-popup-content-wrapper,.leaflet-popup-tip{background:var(--card-background-color,#fff)!important;color:var(--primary-text-color)!important}.leaflet-popup-content{margin:12px;font:inherit;display:grid;gap:12px}.who{display:flex;gap:10px;align-items:center}.who small{display:block;color:var(--secondary-text-color);font-size:13px}.who .buttons{display:flex;gap:6px;margin-top:6px}
.leaflet-container a{color:var(--primary-color)}`), this.box);
    loadLeaflet().then(([L, css]) => {
      if (!this.isConnected || this.map) return;
      this.L = L; this.shadowRoot.prepend(h('style', {}, css.replaceAll('url(images/', `url(${FILES}images/`)));
      this.map = L.map(this.el, { zoomControl: this.config?.controls !== false, maxZoom: 19, attributionControl: true }).setView([39.5, -98.35], 4); this.map.attributionControl.setPrefix(false);
      this.places = L.layerGroup().addTo(this.map); this.trips = L.layerGroup().addTo(this.map); this.map.on('zoomend', () => this.draw());
      new ResizeObserver(() => { this.map?.invalidateSize(); if (!this.fitted) this.fit(); }).observe(this.el); this.draw();
    }).catch(() => { this.fail = 'The map could not be loaded.'; this.draw(); });
  }
  set layout(v) { this.toggleAttribute('data-grid', v === 'grid'); }
  disconnectedCallback() { super.disconnectedCallback(); this.map?.remove(); this.map = null; this.box = null; }
  fit() {
    const pts = this.people().filter(p => p.fix).map(p => [p.fix.lat, p.fix.lon]);
    if (!pts.length || !this.el.clientHeight) return; this.map.fitBounds(pts, { padding: [50, 60], maxZoom: 16 }); this.fitted = true;
  }
  /* Someone went off the edge of the card. */
  moved() { const b = this.map.getBounds().pad(-.05); return this.people().some(p => p.fix && !p.stale && !b.contains([p.fix.lat, p.fix.lon])); }
  drawTiles() {
    const s = this.servers?.[0]; if (!s || !this.map) return; const c = s.config, can = c.map_layers?.length > 1, k = can ? this.layer : 'street';
    const url = `/api/pring/${s.id}/tiles/${k === 'street' ? '' : k + '/'}{z}/{x}/{y}.png?key=${encodeURIComponent(s.key)}`, credit = [k !== 'photo' && (c.tile_attribution || '© OpenStreetMap contributors'), k !== 'street' && c.photo_attribution].filter(Boolean).join(' | ');
    if (this.switcher) { this.switcher.style.display = can ? '' : 'none'; for (const b of this.switcher.children) b.setAttribute('aria-pressed', b.dataset.v === k); }
    if (this.tiles?.url === url && this.tiles.credit === credit) return;
    this.tiles?.remove(); this.el.classList.toggle('photo', k !== 'street');
    this.tiles = Object.assign(this.L.tileLayer(url, { maxZoom: 19, attribution: credit }), { url, credit }).addTo(this.map);
  }
  card(p) { return h('.who', {}, this.face(p), h('div', {}, h('strong', {}, p.name), h('small', {}, this.where(p) + (p.battery != null ? `. Battery ${p.battery}%` : '')), this.buttons(p))); }
  draw() {
    if (!this.box) return; const note = this.problem();
    this.top.replaceChildren(...this.alarms(), ...(note ? [h('.note', {}, note)] : [])); if (!this.map || !this.servers) return;
    const L = this.L, s0 = this.servers[0], help = new Set(this.servers.flatMap(s => s.sos.map(a => `${s.id}/${a.user_id}`)));
    if (s0) this.drawTiles();
    if (!this.fitted || (this.config?.follow && this.moved())) this.fit();
    /* Same rule as in Pring: everyone at their true spot, and people who would cover each other share one stack. */
    const id = p => `${p.server.id}/${p.id}`, groups = [];
    for (const p of this.people().filter(p => p.fix).sort((a, b) => help.has(id(b)) - help.has(id(a)))) {
      const px = this.map.latLngToLayerPoint([p.fix.lat, p.fix.lon]), g = groups.find(g => g.px.distanceTo(px) < STACK_PX); if (g) g.people.push(p); else groups.push({ px, people: [p] });
    }
    const seen = new Set();
    for (const { people } of groups) {
      const p = people[0], at = [p.fix.lat, p.fix.lon], names = people.map(q => q.trip?.eta ? `${q.name}, ${clock(q.trip.eta)}` : q.name); seen.add(id(p));
      const el = h('.pin' + (help.has(id(p)) ? '.sos' : ''), {}, people.slice(1, 3).map((q, i) => h('.under', { style: { transform: `translate(${(i + 1) * 7}px,${(i + 1) * -3.5}px)` } }, this.face(q))).reverse(), this.face(p), people.length > 1 && h('span.count', {}, people.length), h('span.tag', {}, names.length > 3 ? `${names[0]} and ${names.length - 1} others` : names.join(', ')));
      let pin = this.pins[id(p)]; const key = el.outerHTML, mark = () => L.divIcon({ className: '', html: el, iconSize: [PIN, PIN], iconAnchor: [PIN / 2, PIN / 2] });
      if (!pin) pin = this.pins[id(p)] = L.marker(at, { icon: mark(), title: names.join(', '), zIndexOffset: 500 }).addTo(this.map).bindPopup(() => h('div', { style: { display: 'grid', gap: '12px' } }, pin.people.map(q => this.card(q))), { minWidth: 210, offset: [0, -12] });
      else { if (pin.key !== key) pin.setIcon(mark()); pin.setLatLng(at); }
      pin.key = key; pin.people = people;
    }
    for (const k in this.pins) if (!seen.has(k)) { this.pins[k].remove(); delete this.pins[k]; }
    const spot = (at, el) => L.marker(at, { icon: L.divIcon({ className: '', html: el, iconSize: [26, 26], iconAnchor: [13, 13] }), interactive: false, keyboard: false });
    this.places.clearLayers(); this.trips.clearLayers();
    if (this.config?.places !== false) for (const p of this.servers.flatMap(s => s.places)) {
      const near = groups.some(g => g.px.distanceTo(this.map.latLngToLayerPoint([p.lat, p.lon])) < 30);
      L.circle([p.lat, p.lon], { radius: p.radius, color: '#1B7F4C', weight: 2, fillColor: '#4CC38A', fillOpacity: .18, interactive: false }).addTo(this.places);
      spot([p.lat, p.lon], h('.place' + (near ? '.lift' : ''), { title: p.name }, icon(placeIcon(p)))).addTo(this.places);
    }
    for (const p of this.people()) if (p.trip?.lat != null && p.fix) {
      L.polyline([[p.fix.lat, p.fix.lon], [p.trip.lat, p.trip.lon]], { color: p.color, weight: 3, dashArray: '2 8', interactive: false }).addTo(this.trips);
      if (!p.trip.place_id) spot([p.trip.lat, p.trip.lon], h('.place.goal', { style: { '--c': p.color } }, icon('flag-checkered'))).addTo(this.trips);
    }
  }
}

class PringPeopleCard extends PringCard {
  static getStubConfig() { return {}; }
  static getConfigForm() { return { schema: [{ name: 'title', selector: { text: {} } }, { name: 'people', selector: { text: { multiple: true } } }, { name: 'buttons', selector: { boolean: {} }, default: true }],
    computeLabel: s => ({ title: 'Title', people: 'Only these people (names)', buttons: 'Show the ping buttons' })[s.name] }; }
  getCardSize() { return 1 + this.people().length * 2; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }
  build() {
    this.box = h('ha-card', { header: this.config?.title }, this.top = h('.top'), this.el = h('.list'));
    this.shadowRoot.replaceChildren(h('style', {}, STYLE + `
.list{padding:8px 16px 12px}.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:8px 0;border-top:1px solid var(--divider-color)}.row:first-child{border:0}.text{flex:1 1 150px;min-width:0}.text strong{display:flex;gap:8px;align-items:baseline}.text strong small{font-weight:400;color:var(--secondary-text-color);font-size:13px}.text span{display:block;color:var(--secondary-text-color);overflow-wrap:anywhere}.text .trip{color:var(--primary-color)}.low{color:#CF2438!important}.buttons{display:flex;gap:6px;margin-left:auto}`), this.box);
  }
  draw() {
    if (!this.box) return; const note = this.problem();
    this.top.replaceChildren(...this.alarms(), ...(note ? [h('.note', {}, note)] : []));
    this.el.replaceChildren(...this.people().map(p => h('.row', {}, this.face(p), h('.text', {}, h('strong', {}, p.name, p.battery != null && h('small' + (p.battery <= 20 && !p.charging ? '.low' : ''), {}, `${p.battery}%${p.charging ? ', charging' : ''}`)), h('span' + (p.trip && !p.stale ? '.trip' : ''), {}, [p.off_until && 'Day off', this.where(p)].filter(Boolean).join('. '))), this.config?.buttons !== false && this.buttons(p))));
  }
}

if (!customElements.get('pring-map-card')) {
  customElements.define('pring-map-card', PringMapCard); customElements.define('pring-people-card', PringPeopleCard);
  (window.customCards ??= []).push({ type: 'pring-map-card', name: 'Pring map', description: 'Your family on a live map, with places and arrival times', preview: true, documentationURL: 'https://github.com/gigabytegrove/pring-location' },
    { type: 'pring-people-card', name: 'Pring people', description: 'Where everyone is, with ping buttons', preview: true, documentationURL: 'https://github.com/gigabytegrove/pring-location' });
}
