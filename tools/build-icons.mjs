/* Rebuilds server/static/library.js from two MIT-licensed icon sets. Only needed when changing the lists below:
     cd tools && npm install --no-save @phosphor-icons/core@2.1.1 @iconify-json/fluent-emoji-flat@1.2.6 && node build-icons.mjs */
import fs from 'node:fs';
const at = process.env.ICONS || new URL('./node_modules/', import.meta.url).pathname;
const emoji = JSON.parse(fs.readFileSync(at + '@iconify-json/fluent-emoji-flat/icons.json')).icons;
const list = s => s.trim().split(/\s+/);
const title = n => { const t = n.replace(/-/g, ' '); return t[0].toUpperCase() + t.slice(1); };

const PEOPLE = list(`woman man person girl boy child baby old-woman old-man woman-curly-hair man-curly-hair woman-red-hair man-red-hair
  woman-blonde-hair man-blonde-hair woman-white-hair man-white-hair man-beard man-bald woman-with-headscarf man-wearing-turban
  woman-health-worker man-health-worker woman-student man-student woman-teacher man-teacher woman-cook man-cook woman-farmer man-farmer
  woman-mechanic man-mechanic woman-firefighter man-firefighter woman-police-officer man-police-officer woman-astronaut man-astronaut
  woman-artist man-artist woman-singer man-singer woman-technologist man-technologist woman-superhero man-superhero princess prince`);
const PICTURES = {
  Animals: list(`dog-face cat-face black-cat rabbit-face hamster mouse-face fox bear panda koala tiger-face lion cow-face pig-face frog monkey-face horse-face
    unicorn wolf raccoon sloth otter hedgehog chipmunk bat owl penguin duck eagle parrot flamingo peacock front-facing-baby-chick chicken turtle lizard snake
    sauropod t-rex dragon-face dolphin whale shark octopus tropical-fish crab butterfly lady-beetle honeybee snail elephant giraffe zebra kangaroo llama gorilla paw-prints`),
  Nature: list(`sun-with-face rainbow star glowing-star crescent-moon cloud snowflake snowman-without-snow fire high-voltage ocean-wave-missing sunflower tulip rose cherry-blossom
    four-leaf-clover maple-leaf mushroom cactus palm-tree evergreen-tree deciduous-tree mountain volcano`),
  Food: list(`red-apple banana strawberry watermelon grapes peach pineapple avocado pizza hamburger taco french-fries popcorn doughnut cookie cupcake birthday-cake ice-cream
    chocolate-bar hot-beverage bubble-tea pretzel sushi cheese-wedge`),
  Fun: list(`soccer-ball basketball american-football baseball tennis volleyball bowling ice-hockey skateboard roller-skate bicycle motorcycle racing-car sport-utility-vehicle pickup-truck
    tractor fire-engine helicopter airplane rocket sailboat canoe fishing-pole camping guitar drum trumpet violin musical-note headphone microphone artist-palette books video-game
    joystick puzzle-piece teddy-bear kite balloon party-popper crown gem-stone trophy magic-wand robot alien ghost ninja mage top-hat billed-cap sunglasses camera
    heart-with-ribbon red-heart sparkling-heart`),
};
const SYMBOLS = list(`user users baby heart star crown lightning paw-print leaf flower flower-lotus tree plant sun moon cloud snowflake drop fire mountains waves
  cat dog bird fish butterfly horse rabbit bug car motorcycle bicycle truck airplane rocket boat train sailboat scooter
  soccer-ball basketball football baseball tennis-ball volleyball golf bowling-ball hockey barbell person-simple-run person-simple-bike person-simple-swim person-simple-hike
  music-note guitar headphones microphone paint-brush palette camera film-slate book-open graduation-cap game-controller puzzle-piece dice-five
  coffee pizza cookie ice-cream cake hamburger wrench hammer gear lightbulb key anchor compass flag globe shield sword skull robot ghost alien smiley
  peace hand-heart handshake diamond medal trophy umbrella watch eyeglasses backpack briefcase first-aid fingerprint code cpu radio broadcast planet`);
const PLACES = list(`house house-line building-apartment buildings farm barn garage warehouse factory building-office briefcase desktop storefront shopping-cart shopping-bag basket t-shirt
  graduation-cap student chalkboard-teacher books backpack baby baby-carriage hospital first-aid tooth stethoscope pill paw-print
  fork-knife coffee pizza hamburger ice-cream beer-stein wine bread church mosque synagogue cross star-of-david star-and-crescent
  barbell soccer-ball basketball football baseball tennis-ball golf swimming-pool person-simple-swim bowling-ball boxing-glove skate-missing
  park tree tree-evergreen tree-palm mountains campfire tent waves island binoculars boat anchor fish horse
  airplane airplane-tilt train bus taxi car car-profile gas-pump charging-station parking bicycle motorcycle road-horizon
  bank police-car gavel post-office mailbox scissors wrench hammer washing-machine bed ticket film-slate music-notes guitar mask-happy game-controller museum
  library users-three heart star flag map-pin gift cake key`);

const pick = n => { const i = emoji[n]; if (!i || /id="|url\(/.test(i.body)) { console.warn('skipped', n); return null; } return i.body; };
const people = {}, pictures = {}, symbols = {}, places = {};
const tones = ['light', 'medium-light', 'medium', 'medium-dark', 'dark'];
for (const n of PEOPLE) { const all = tones.map(t => pick(`${n}-${t}`)); if (all.every(Boolean)) people[n] = [title(n), ...all]; }
for (const [group, names] of Object.entries(PICTURES)) { pictures[group] = {}; for (const n of new Set(names)) { const b = pick(n); if (b) pictures[group][n] = [title(n), b]; } }
const solid = n => { try { return fs.readFileSync(`${at}@phosphor-icons/core/assets/fill/${n}-fill.svg`, 'utf8').replace(/^<svg[^>]*>|<\/svg>\s*$/g, ''); } catch { console.warn('skipped', n); return null; } };
for (const n of new Set(SYMBOLS)) { const b = solid(n); if (b) symbols[n] = [title(n), b]; }
for (const n of new Set(PLACES)) { const b = solid(n); if (b) places[n] = [title(n), b]; }

const out = `/* Made by tools/build-icons.mjs. People and pictures: Fluent Emoji, (c) Microsoft, MIT. Symbols: Phosphor Icons, (c) Phosphor, MIT. */
export const LIB_PEOPLE = ${JSON.stringify(people)};\nexport const LIB_PICTURES = ${JSON.stringify(pictures)};\nexport const LIB_SYMBOLS = ${JSON.stringify(symbols)};\nexport const LIB_PLACES = ${JSON.stringify(places)};\n`;
fs.writeFileSync(new URL('../server/static/library.js', import.meta.url), out);
console.log(Object.keys(people).length, 'people,', Object.values(pictures).map(g => Object.keys(g).length).join('+'), 'pictures,', Object.keys(symbols).length, 'symbols,', Object.keys(places).length, 'places,', (out.length / 1024 | 0) + ' KB');
