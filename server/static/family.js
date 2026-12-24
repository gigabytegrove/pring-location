/* Family avatars and place icons, drawn for Pring. Shirts take the person's own color (--c). */
const TONES = { 1: ['#FFE0C7', '#E0A93B'], 2: ['#F8CBA6', '#7A4527'], 3: ['#DDA374', '#3D2722'], 4: ['#AE7650', '#2B1C1A'], 5: ['#7B5034', '#1C1414'] };
const eyes = (y = 30, l = 26, r = 38) => `<circle cx="${l}" cy="${y}" r="2" fill="#2B2440"/><circle cx="${r}" cy="${y}" r="2" fill="#2B2440"/>`;
const smile = (y = 35) => `<path d="M27 ${y}c2 4 8 4 10 0" fill="none" stroke="#2B2440" stroke-width="2" stroke-linecap="round"/>`;
const blush = '<g fill="#FF6F61" opacity=".35"><circle cx="22.5" cy="35" r="2.6"/><circle cx="41.5" cy="35" r="2.6"/></g>';
const shirt = '<path d="M9 66c1-13 10-18 23-18s22 5 23 18z" fill="var(--c)"/>';
const head = s => `<path d="M27 40h10v9c-2 4-8 4-10 0z" fill="${s}"/>${shirt}<path d="M26 48c1 5 11 5 12 0z" fill="${s}"/><circle cx="18" cy="31" r="3" fill="${s}"/><circle cx="46" cy="31" r="3" fill="${s}"/><circle cx="32" cy="29" r="14" fill="${s}"/>`;
const specs = '<g fill="#fff" fill-opacity=".45" stroke="#2B2440" stroke-width="1.5"><circle cx="26" cy="30" r="5"/><circle cx="38" cy="30" r="5"/><path d="M31 30h2"/></g>';
const PEOPLE = {
  mom: (s, k) => `<path d="M14 50V28a18 18 0 0 1 36 0v22c-5 3-31 3-36 0z" fill="${k}"/>${head(s)}<path d="M17.5 29c0-11 6-16 14.5-16s14.5 5 14.5 16c-6-1-11-4-14-9-3 5-8 8-15 9z" fill="${k}"/>${eyes()}${blush}${smile()}`,
  dad: (s, k) => `${head(s)}<path d="M18 30c0 11 6 15.5 14 15.5S46 41 46 30c-3 3-7 3-14 3s-11 0-14-3z" fill="${k}"/><path d="M17 28c-1-11 6-16 15-16s16 5 15 16c-1-4-4-6-7-7-6 1-11 1-16 0-3 1-6 3-7 7z" fill="${k}"/>${eyes(28)}<path d="M27 37c2 3 8 3 10 0z" fill="#fff"/>`,
  girl: (s, k) => `<circle cx="12" cy="33" r="7" fill="${k}"/><circle cx="52" cy="33" r="7" fill="${k}"/>${head(s)}<path d="M17.5 28c0-10 6-15 14.5-15s14.5 5 14.5 15c-5 0-9-2-11-6-4 4-10 6-18 6z" fill="${k}"/><circle cx="17" cy="28" r="2.5" fill="#FFC93C"/><circle cx="47" cy="28" r="2.5" fill="#FFC93C"/>${eyes()}${blush}${smile()}`,
  boy: (s, k) => `${head(s)}<path d="M17 28c-1-9 3-13 7-15l1 2c3-4 9-5 13-3l-1 2c6 1 11 6 10 14l-4-5-4 3-4-4-5 4-5-4-4 4z" fill="${k}"/>${eyes()}${blush}${smile()}`,
  teen: (s, k) => `<path d="M16 42V28h32v14c-3 2-29 2-32 0z" fill="${k}"/>${head(s)}<path d="M17 26c0-10 6-15 15-15s15 5 15 15z" fill="var(--c)"/><rect x="15" y="22" width="34" height="6" rx="3" fill="#FFC93C"/><circle cx="32" cy="10" r="3" fill="#FFC93C"/>${eyes(32)}${smile(37)}`,
  baby: s => `<path d="M9 66c1-13 10-18 23-18s22 5 23 18z" fill="var(--c)"/><circle cx="16" cy="33" r="3" fill="${s}"/><circle cx="48" cy="33" r="3" fill="${s}"/><circle cx="32" cy="31" r="16" fill="${s}"/><path d="M32 17c-5-1-4-7 0-7 3 0 3 4 0 4" fill="none" stroke="#7A4527" stroke-width="2.5" stroke-linecap="round"/>${eyes(31, 25, 39)}${blush}<circle cx="32" cy="38" r="4.5" fill="#FFC93C"/><circle cx="32" cy="38" r="2" fill="#fff"/>`,
  grandma: s => `<circle cx="32" cy="10" r="7" fill="#D7DBE6"/><path d="M15 36V28a17 17 0 0 1 34 0v8z" fill="#D7DBE6"/>${head(s)}<path d="M18 27c0-9 6-14 14-14s14 5 14 14c-6 0-11-3-14-7-3 4-8 7-14 7z" fill="#D7DBE6"/>${eyes()}${specs}${blush}${smile(37)}`,
  grandpa: s => `<path d="M14 26h6v11c-4 1-7-2-6-11zM50 26h-6v11c4 1 7-2 6-11z" fill="#D7DBE6"/>${head(s)}${eyes(29)}${specs.replaceAll('cy="30"', 'cy="29"').replace('M31 30', 'M31 29')}<path d="M24 38c2-4 6-4 8-2 2-2 6-2 8 2-3 2-6 1-8 0-2 1-5 2-8 0z" fill="#D7DBE6"/>`,
};
const nose = c => `<path d="M29.5 35h5l-2.5 3z" fill="${c}" stroke="${c}" stroke-linejoin="round" stroke-width="1.5"/><path d="M28 40c1 2 3 2 4 0 1 2 3 2 4 0" fill="none" stroke="${c}" stroke-width="1.7" stroke-linecap="round"/>`;
const PETS = {
  bear: `${shirt}<g fill="#A9683A"><circle cx="18" cy="17" r="7"/><circle cx="46" cy="17" r="7"/><circle cx="32" cy="31" r="18"/></g><g fill="#F3C99B"><circle cx="18" cy="17" r="3.5"/><circle cx="46" cy="17" r="3.5"/><ellipse cx="32" cy="38" rx="9" ry="7"/></g>${eyes(28, 24, 40)}${nose('#2B2440')}`,
  bunny: `${shirt}<g fill="#fff" stroke="#D9C9DB" stroke-width="1.5"><ellipse cx="24" cy="13" rx="5" ry="12"/><ellipse cx="40" cy="13" rx="5" ry="12"/><circle cx="32" cy="33" r="16"/></g><g fill="#FFB3C1"><ellipse cx="24" cy="13" rx="2" ry="8"/><ellipse cx="40" cy="13" rx="2" ry="8"/></g>${eyes(31)}${blush}${nose('#E05A78')}`,
  cat: `${shirt}<g fill="#F6A23C"><path d="M15 27l1-17 12 7zM49 27l-1-17-12 7z"/><circle cx="32" cy="31" r="17"/></g><path d="M32 15v7M25 16l1 5M39 16l-1 5" stroke="#C96F14" stroke-width="2.5" stroke-linecap="round"/><ellipse cx="32" cy="38" rx="8" ry="6" fill="#FFF1DC"/>${eyes(30, 24, 40)}<path d="M12 34l8 1M12 40l8-2M52 34l-8 1M52 40l-8-2" stroke="#2B2440" stroke-width="1.2" stroke-linecap="round"/>${nose('#2B2440')}`,
  dog: `${shirt}<circle cx="32" cy="31" r="17" fill="#F7E3C6"/><path d="M19 15c-9-1-11 12-8 21 5 1 8-5 9-12zM45 15c9-1 11 12 8 21-5 1-8-5-9-12z" fill="#8A5A3B"/><circle cx="40" cy="28" r="7" fill="#C98F5E"/>${eyes(29, 24, 40)}<ellipse cx="32" cy="36" rx="4" ry="3" fill="#2B2440"/><path d="M29 41h6v4a3 3 0 0 1-6 0z" fill="#FF7A8A"/><path d="M26 40c2 2 4 2 6 0 2 2 4 2 6 0" fill="none" stroke="#2B2440" stroke-width="1.7" stroke-linecap="round"/>`,
  fox: `${shirt}<g fill="#EE6B2D"><path d="M13 28l1-19 14 9zM51 28l-1-19-14 9z"/><path d="M14 26c4-10 32-10 36 0 1 12-9 22-18 22S13 38 14 26z"/></g><path d="M14 31c7-1 14 3 18 10 4-7 11-11 18-10-1 10-10 17-18 17s-17-7-18-17z" fill="#fff"/>${eyes(29, 24, 40)}<ellipse cx="32" cy="42" rx="3.5" ry="2.6" fill="#2B2440"/>`,
  panda: `${shirt}<g fill="#2B2440"><circle cx="17" cy="17" r="7"/><circle cx="47" cy="17" r="7"/></g><circle cx="32" cy="31" r="18" fill="#fff" stroke="#D5DBE8"/><g fill="#2B2440"><ellipse cx="24" cy="30" rx="5" ry="6.5" transform="rotate(25 24 30)"/><ellipse cx="40" cy="30" rx="5" ry="6.5" transform="rotate(-25 40 30)"/></g><circle cx="25" cy="29" r="1.8" fill="#fff"/><circle cx="39" cy="29" r="1.8" fill="#fff"/>${nose('#2B2440')}`,
};
export const PET_KEYS = Object.keys(PETS), PEOPLE_KEYS = Object.keys(PEOPLE), TONE_KEYS = Object.keys(TONES);
export const TONE_COLOR = t => TONES[t][0];
export const AVATAR_NAMES = { mom: 'Mom', dad: 'Dad', girl: 'Girl', boy: 'Boy', teen: 'Teen', baby: 'Baby', grandma: 'Grandma', grandpa: 'Grandpa', bear: 'Bear', bunny: 'Bunny', cat: 'Cat', dog: 'Dog', fox: 'Fox', panda: 'Panda' };
export function face(key) {
  const [k, t] = (key || 'bear').split('-');
  return PEOPLE[k] ? PEOPLE[k](...(TONES[t] || TONES[2])) : PETS[k] || PETS.bear;
}
/* 24 px, solid shapes in currentColor */
export const PLACE_ICONS = {
  home: ['Home', '<path d="M12 3l10 8.5-1.5 1.7L19 12v8.5H14v-6h-4v6H5V12l-1.5 1.2L2 11.5z"/>'],
  school: ['School', '<path d="M12 4L1 9.5 12 15l8-4v6h2V9.5zM5 13.5V17c2 3 12 3 14 0v-3.5L12 17z"/>'],
  work: ['Work', '<path d="M8 6V4.5C8 3.7 8.7 3 9.5 3h5c.8 0 1.5.7 1.5 1.5V6h4c1 0 2 1 2 2v4l-8 2v-1h-4v1l-8-2V8c0-1 1-2 2-2zm2 0h4V5h-4zM2 14l8 2v1h4v-1l8-2v4c0 1-1 2-2 2H4c-1 0-2-1-2-2z"/>'],
  friends: ['Family or friends', '<circle cx="8" cy="7.5" r="3.5"/><circle cx="16.5" cy="8.5" r="3"/><path d="M1 20c0-5 3-8 7-8s7 3 7 8zM16.5 20H23c0-4.5-3-7-6.5-7-.8 0-1.5.1-2 .4 1.3 1.6 2 3.9 2 6.6z"/>'],
  shop: ['Shop', '<path d="M7 8V7a5 5 0 0 1 10 0v1h3.5l1 13h-19l1-13zm2 0h6V7a3 3 0 0 0-6 0z"/>'],
  food: ['Food', '<path d="M5 2h1.5v6H8V2h1.5v6H11V2h1v7c0 2-1.2 3.2-2.5 3.6V22h-3v-9.400C5.2 12.2 4 11 4 9V2zM19 2v20h-3v-7h-2V8c0-3.5 2.5-6 5-6z"/>'],
  gym: ['Sports', '<path d="M6 6h3v5h6V6h3v2h3v8h-3v2h-3v-5H9v5H6v-2H3V8h3z"/>'],
  park: ['Park', '<path d="M12 2l6 8h-3l5 7h-6.5v5h-3v-5H4l5-7H6z"/>'],
  doctor: ['Doctor', '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z"/>'],
  church: ['Worship', '<path d="M11 1h2v2h2v2h-2v2.5l5 4V21h-4v-4a2 2 0 0 0-4 0v4H6v-9.5l5-4V5H9V3h2zM2 13h3v8H2zM19 13h3v8h-3z"/>'],
  heart: ['Favorite', '<path d="M12 21C5 15.5 2 12 2 8c0-3 2.3-5 5-5 2 0 4 1 5 3 1-2 3-3 5-3 2.7 0 5 2 5 5 0 4-3 7.5-10 13z"/>'],
  star: ['Other', '<path d="M12 2l3 6.7 7.3.8-5.5 4.9 1.6 7.2L12 17.9l-6.4 3.7 1.6-7.2L1.7 9.5 9 8.7z"/>'],
};
/* What a place is for: name, and the icon it gets by itself. The server checks these keys (CATEGORIES in db.py). */
export const CATEGORIES = {
  home: ['Home', 'home'], family: ['Family and friends', 'friends'], health: ['Doctors and health', 'stethoscope'], school: ['School and childcare', 'school'], work: ['Work', 'work'],
  store: ['Stores', 'shopping-cart'], food: ['Food and drink', 'food'], fitness: ['Sports and fitness', 'gym'], outdoors: ['Parks and outdoors', 'park'], worship: ['Worship', 'church'],
  services: ['Banks and services', 'bank'], travel: ['Travel', 'airplane'], fun: ['Fun and entertainment', 'ticket'], other: ['Other', 'star'],
};
/* Plain symbols for people who don't want a character. 24 px, solid. */
export const SYMBOLS = {
  person: ['Person', '<circle cx="12" cy="7.5" r="4.5"/><path d="M3 21c0-5 4-7.5 9-7.5s9 2.5 9 7.5z"/>'],
  heart: ['Heart', PLACE_ICONS.heart[1]], star: ['Star', PLACE_ICONS.star[1]],
  car: ['Car', '<path d="M5.5 5h13L21 11.5c.6.4 1 1 1 1.7V19h-3v-2H5v2H2v-5.800c0-.7.4-1.3 1-1.7zM7 7l-1.3 4h12.6L17 7z"/>'],
  paw: ['Paw', '<ellipse cx="5" cy="11" rx="2.2" ry="3"/><ellipse cx="9.5" cy="6" rx="2.3" ry="3.2"/><ellipse cx="14.5" cy="6" rx="2.3" ry="3.2"/><ellipse cx="19" cy="11" rx="2.2" ry="3"/><path d="M12 11c3.5 0 7 5 6 8-.8 2.2-3.5 1-6 1s-5.2 1.2-6-1c-1-3 2.5-8 6-8z"/>'],
  bolt: ['Lightning', '<path d="M14 1.5L4 14h6.5L9 22.5 20 9.5h-6.5z"/>'], crown: ['Crown', '<path d="M2 7l5 4 5-7 5 7 5-4-2 11H4zM4 19.5h16V22H4z"/>'],
  leaf: ['Leaf', '<path d="M21 3C9 3 3 8 4 16c-1 1.5-1.5 3-2 5h2.5c.3-1.2.7-2.2 1.3-3C15 20 22 13 21 3zM7 16c2-4 5-6.5 9-8-3 2.5-6 5-7.5 8.5z"/>'],
  music: ['Music', '<path d="M9 4l12-2v14.5a3.5 3 0 1 1-2.5-2.9V7L11.5 8.2v10.3A3.5 3 0 1 1 9 15.6z"/>'],
  ball: ['Ball', '<path d="M12 1.5a10.5 10.5 0 1 0 0 21 10.5 10.5 0 0 0 0-21zM12 7l4.5 3.3-1.7 5.2H9.2l-1.7-5.2z" fill-rule="evenodd"/>'],
  book: ['Book', '<path d="M2 4c4-1 7-.5 9 1v15c-2-1.5-5-2-9-1zM22 4c-4-1-7-.5-9 1v15c2-1.5 5-2 9-1z"/>'],
  rocket: ['Rocket', '<path d="M12 1c4 3 5.5 7 5 12l3 3.5V21l-4.5-2.5h-7L4 21v-4.5L7 13c-.5-5 1-9 5-12zm0 6.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM10 20h4l-2 3.5z" fill-rule="evenodd"/>'],
};
