// 최애의 책방 — 스타별 책장을 걸어 다니며 책을 꺼내 보는 3D 책방 시안.
// 책 자리와 그림은 tools/build_bookstore.py 가 만든 books.json, img/ 에서 읽는다.
import * as T from './vendor/three-0.188.min.js';

const $ = id => document.getElementById(id);
const root = document.documentElement;
// 영문판(en/bookstore/)도 이 파일을 쓴다. 화면 글은 tr(한국어, 영어)로 적고, 그림과 데이터는 이 파일 자리를 기준으로 찾는다
const EN = root.lang === 'en', tr = (ko, en) => EN ? en : ko;
const HERE = new URL('.', import.meta.url).href, SITE = new URL('..', import.meta.url).href;
const names = {};                                      // 한국어 이름 → 영어 이름
const nm = n => EN && names[n] || n;
const tt = b => EN && b.te?.replace(/\s*\*$/, '') || b.t, au = b => EN && b.ae || b.a, about = b => EN ? b.be : b.b;
const shelfOf = n => tr(`${n}의 책장`, `${n}’s shelf`), copies = n => tr(`${n}권`, `${n} book${n === 1 ? '' : 's'}`);
const split = full => { const m = /^(.+?) ?\((.+)\)$/.exec(full); return { name: m ? m[1] : full, group: m ? m[2].replace(/\)\s*\(/g, ', ') : '' }; };
const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
// 받침이 있으면 '과', 없으면 '와' (영문 이름은 끝 글자를 읽는 소리로)
const withJosa = s => {
  const c = s.at(-1), n = c.charCodeAt(0) - 0xac00;
  return s + ((n >= 0 && n < 11172 ? n % 28 : /[lmnr]/i.test(c)) ? '과' : '와');
};
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const ease = t => t < .5 ? 4 * t ** 3 : 1 - ((-2 * t + 2) ** 3) / 2;

/* ── 밝게 / 어둡게 (사이트와 같은 저장값을 쓴다) ── */
const KEY = 'favorbook-theme';
let night = false;
try { night = localStorage.getItem(KEY) === 'dark'; } catch {}
// 밤에도 벽과 가구의 색은 그대로 두고 빛만 바꾼다. 불을 끄고 등불만 켜 둔 심야 책방.
const PAINT = { wall: '#fbfaf6', floor: '#f3f0e7', wood: '#ffffff', back: '#efece2', table: '#ffffff', line: '#2a2925', faint: '#2a2925' };

/* ── 장면 ── */
const L = -4.1, R = 3.75, B = -.36, F = 9, H = 3.9, W = 1.46, D = .34;      // 가게와 책장 치수(m)
const renderer = new T.WebGLRenderer({ canvas: $('room'), antialias: true, preserveDrawingBuffer: true });
const hand = new T.WebGLRenderer({ canvas: $('hand'), antialias: true, alpha: true, preserveDrawingBuffer: true });
for (const r of [renderer, hand]) r.toneMapping = T.NoToneMapping;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = T.PCFShadowMap;
renderer.shadowMap.autoUpdate = false;
const scene = new T.Scene(), palm = new T.Scene();
const camera = new T.PerspectiveCamera(40, 1, .05, 40);
const mat = {};
for (const k of ['wall', 'floor', 'wood', 'back', 'table'])
  mat[k] = new T.MeshLambertMaterial({ polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
mat.yellow = new T.MeshLambertMaterial({ color: '#fde047' });
mat.line = new T.LineBasicMaterial();
mat.faint = new T.LineBasicMaterial({ transparent: true, opacity: .22 });
const rest = new T.MeshLambertMaterial({ vertexColors: true });
const hemi = new T.HemisphereLight('#ffffff', '#f4efe2');
const sun = new T.DirectionalLight('#fff6e0');
sun.position.set(-7, 6.2, 6.4); sun.target.position.set(0, .4, 2);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -7, right: 7, top: 6, bottom: -6, near: 1, far: 22 });
sun.shadow.bias = -.0006; sun.shadow.normalBias = .012;
scene.add(hemi, sun, sun.target);
const lamps = [
  [-2.72, 2.5, .95, 1.7], [-1.16, 2.5, .95, 1.7], [.4, 2.5, .95, 1.7], [1.96, 2.5, .95, 1.7],   // 책장 등
  [R - D - .95, 2.5, 2.1, 3], [-.1, 2.35, 3.8, 5.2],                                             // 옆 책장, 매대 위 전등
  [L - .45, 1.9, 3.1, 1.5],                                                                      // 창밖으로 새어 나가는 불빛
].map(([x, y, z, k]) => {
  const l = new T.PointLight('#ffc877', 0, 6, 1.7);
  l.position.set(x, y, z); l.userData.k = k; scene.add(l); return l;
});
const palmLight = new T.DirectionalLight('#ffffff', 1.1), palmFill = new T.AmbientLight('#ffffff', 2.3);
palmLight.position.set(-1, 1.5, 2);
palm.add(palmFill, palmLight);

/* 종이에 그린 듯한 상자: 면은 옅게, 모서리는 가는 선으로 */
const box = new T.BoxGeometry(1, 1, 1), boxEdge = new T.EdgesGeometry(box);
function slab(parent, m, w, h, d, x, y, z, { line = mat.line, cast = true } = {}) {
  const g = new T.Mesh(box, m);
  g.scale.set(w, h, d); g.position.set(x, y, z);
  g.castShadow = cast; g.receiveShadow = true;
  parent.add(g);
  if (line) { const e = new T.LineSegments(boxEdge, line); e.scale.copy(g.scale); e.position.copy(g.position); parent.add(e); }
  return g;
}
function lines(parent, pts, m = mat.line) {
  const g = new T.BufferGeometry();
  g.setAttribute('position', new T.Float32BufferAttribute(pts, 3));
  const l = new T.LineSegments(g, m); parent.add(l); return l;
}

/* 글자판 */
const signs = [];
function sign(parent, w, h, x, y, z, draw, transparent) {
  const c = document.createElement('canvas'), px = 560;
  c.width = w * px; c.height = h * px;
  const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
  const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshLambertMaterial({ map: tex, transparent: !!transparent }));
  m.position.set(x, y, z); parent.add(m);
  signs.push(() => {
    const g = c.getContext('2d'), p = { bg: '#ffffff', ink: '#111111', soft: '#555555' };
    g.setTransform(px, 0, 0, px, 0, 0);
    g.clearRect(0, 0, w, h);
    if (!transparent) { g.fillStyle = p.bg; g.fillRect(0, 0, w, h); }
    g.textAlign = 'center'; g.textBaseline = 'middle';
    draw(g, w, h, p); tex.needsUpdate = true;
  });
  return m;
}
// 캔버스 글꼴은 1px 미만을 못 그리므로 100배로 키워 놓고 줄여 그린다
function text(g, s, x, y, size, { font = '"KoPubWorld Batang"', weight = 700, color, max = 0 } = {}) {
  g.save(); g.translate(x, y); g.scale(size / 100, size / 100);
  g.font = `${weight} 100px ${font},"KoPubWorld Dotum",serif`;
  if (color) g.fillStyle = color;
  const w = g.measureText(s).width;
  if (max && w * size / 100 > max) g.scale(max / (w * size / 100), max / (w * size / 100));
  g.fillText(s, 0, 0); g.restore();
  return w * size / 100;
}

/* ── 가게 짓기 ── */
const shop = new T.Group(); scene.add(shop);
// 등불 둘레의 번짐. 밤에만 보인다
const halo = (() => {
  const c = document.createElement('canvas'); c.width = c.height = 128;
  const g = c.getContext('2d'), a = g.createRadialGradient(64, 64, 2, 64, 64, 64);
  a.addColorStop(0, 'rgba(255,214,130,.75)'); a.addColorStop(.3, 'rgba(255,196,100,.25)'); a.addColorStop(1, 'rgba(255,190,90,0)');
  g.fillStyle = a; g.fillRect(0, 0, 128, 128);
  const map = new T.CanvasTexture(c); map.colorSpace = T.SRGBColorSpace;
  return new T.SpriteMaterial({ map, blending: T.AdditiveBlending, depthWrite: false, transparent: true });
})();
const glows = [];
function glow(parent, x, y, z, size) {
  const o = new T.Sprite(halo); o.position.set(x, y, z); o.scale.setScalar(size);
  o.raycast = () => {}; parent.add(o); glows.push(o);
}
const bench = new T.Group();
function buildRoom() {
  slab(shop, mat.floor, R - L, .1, F - B, (L + R) / 2, -.05, (F + B) / 2, { cast: false });
  slab(shop, mat.wall, R - L, H, .1, (L + R) / 2, H / 2, B - .05, { cast: false });
  slab(shop, mat.wall, .1, H, F - B, R + .05, H / 2, (F + B) / 2, { cast: false });
  // 천장 쪽 높은 벽(햇빛은 막지 않는다)
  slab(shop, mat.wall, R - L, 4, .1, (L + R) / 2, H + 2, B - .05, { cast: false, line: null });
  slab(shop, mat.wall, .1, 4, F - B, R + .05, H + 2, (F + B) / 2, { cast: false, line: null });
  slab(shop, mat.wall, .12, 4, F - B, L, H + 2, (F + B) / 2, { cast: false, line: null });
  const planks = [];                                   // 마룻널
  for (let i = 1, x = L; (x += .42) < R; i++) {
    planks.push(x, .002, B, x, .002, F);
    for (let z = B + (i % 3) * .8 + .5; z < F; z += 2.4) planks.push(x - .42, .002, z, x, .002, z);
  }
  lines(shop, planks, mat.faint);
  // 왼쪽은 큰 창. 창살 그림자가 바닥에 떨어진다
  slab(shop, mat.wall, .12, .5, F - B, L, .25, (F + B) / 2);
  slab(shop, mat.wall, .12, .45, F - B, L, H - .225, (F + B) / 2);
  for (let z = B + .25; z < F; z += 1.45) slab(shop, mat.wood, .09, H - .95, .07, L, .5 + (H - .95) / 2, z);
  slab(shop, mat.wood, .06, .05, F - B, L, 2.45, (F + B) / 2);
  // 벽 간판
  sign(shop, 2.6, .62, -.8, 3.32, B + .02, (g, w, h, p) => {
    const tw = text(g, tr('최애의 책방', 'My Bias Bookstore'), w / 2 + .12, h / 2, tr(.36, .25), { weight: 500, color: p.ink });
    g.beginPath(); g.arc(w / 2 + .12 - tw / 2 - .17, h / 2, .075, 0, 7);
    g.fillStyle = '#fde047'; g.fill(); g.strokeStyle = p.ink; g.lineWidth = .007; g.stroke();
  }, true);
  // 매대 위 전등
  for (const x of [-.85, .65]) {
    const shade = new T.Mesh(new T.CylinderGeometry(.06, .24, .19, 28, 1), mat.yellow);
    shade.position.set(x, 2.62, 3.75); shop.add(shade);
    const e = new T.LineSegments(new T.EdgesGeometry(shade.geometry, 40), mat.line); e.position.copy(shade.position); shop.add(e);
    lines(shop, [x, 2.71, 3.75, x, 6, 3.75]);
    glow(shop, x, 2.5, 3.75, 1.5);
  }
  // 창가 긴 의자와 노란 방석
  shop.add(bench);
  slab(bench, mat.wood, .5, .06, 1.7, L + .5, .43, 1.5);
  for (const z of [.8, 2.2]) slab(bench, mat.wood, .42, .4, .06, L + .5, .2, z);
  slab(bench, mat.yellow, .42, .06, .44, L + .5, .49, 1.15);
}
const tableAt = new T.Vector3(-.1, .78, 3.85);
const table = new T.Group();
function buildTable() {
  scene.add(table); table.position.copy(tableAt);
  slab(table, mat.table, 1.75, .06, 1.2, 0, -.03, 0);
  slab(table, mat.table, 1.55, .1, 1.02, 0, -.11, 0);
  for (const x of [-.78, .78]) for (const z of [-.5, .5]) slab(table, mat.table, .06, .66, .06, x, -.45, z);
  slab(table, mat.table, 1.5, .03, .95, 0, -.6, 0);
  slab(table, mat.wood, .9, .27, .015, 0, .43, -.5);
  slab(table, mat.wood, .012, .3, .012, 0, .15, -.5, { cast: false });
  sign(table, .9, .27, 0, .43, -.491, (g, w, h, p) => {
    text(g, tr('최애들이 가장 많이 읽은 책', 'Most read by the stars'), w / 2, .105, .062, { color: p.ink });
    text(g, tr(`스타 ${DB.stars}명의 책장에서 가장 자주 만난 18권`, `18 books found on the most shelves of ${DB.stars} stars`), w / 2, .19, .031, { font: '"KoPubWorld Dotum"', weight: 500, color: p.soft });
  });
}

const stops = [], WINDOW = 7;                          // 0 매대, 1~6 책장, 7 창가

/* ── 창밖 풍경: 계절은 달력, 날씨는 서울의 지금 날씨를 따른다 ── */
const SEASON = tr({ spring: '봄', summer: '여름', autumn: '가을', winter: '겨울' }, { spring: 'Spring', summer: 'Summer', autumn: 'Autumn', winter: 'Winter' });
const WEATHER = tr({ clear: '맑음', cloud: '흐림', rain: '비', snow: '눈' }, { clear: 'Clear', cloud: 'Cloudy', rain: 'Rain', snow: 'Snow' });
const monthSeason = () => ['winter', 'spring', 'summer', 'autumn'][Math.floor((new Date().getMonth() + 1) % 12 / 3)];
let live = null, picked = {};
const scenery = {};
function setScenery() {
  const season = picked.season ?? monthSeason();
  scenery.season = season;
  const sky = picked.weather ?? live ?? (season === 'winter' ? 'snow' : 'clear');
  scenery.weather = sky === 'snow' && season !== 'winter' ? 'cloud' : sky;     // 눈은 겨울에만 내린다
  if (stops.length) { paint(); paintSky(); }
}
const sceneName = () => `${SEASON[scenery.season]} · ${WEATHER[scenery.weather]}`;
async function liveWeather() {                         // 못 받아 오면 계절에 맞는 기본 날씨로 둔다
  try {
    const r = await fetch('https://api.open-meteo.com/v1/forecast?latitude=37.57&longitude=126.98&current=weather_code', { signal: AbortSignal.timeout(5000) });
    const c = (await r.json()).current.weather_code;
    live = c < 3 ? 'clear' : c < 50 ? 'cloud' : c >= 71 && c <= 77 || c === 85 || c === 86 ? 'snow' : 'rain';
    setScenery();
  } catch {}
}
function paintSky() {
  const own = Object.keys(picked).length, chip = (k, v, t, on) => `<button type="button" data-${k}="${v}" aria-pressed="${on}">${t}</button>`;
  $('sky').innerHTML = `<div>${chip('now', 1, tr('지금', 'Now'), !own)}${Object.entries(SEASON).map(([k, t]) => chip('season', k, t, scenery.season === k)).join('')}</div>
    <div>${Object.entries(WEATHER).filter(([k]) => k !== 'snow' || scenery.season === 'winter').map(([k, t]) => chip('weather', k, t, scenery.weather === k)).join('')}</div>
    <p>${own ? tr('골라 본 풍경', 'The view you picked') : live ? tr('서울의 지금 날씨', 'Seoul weather right now') : tr('계절에 맞춘 풍경', 'A view for the season')}</p>`;
}
const outside = new T.Group();
const ball = new T.SphereGeometry(1, 24, 16), hull = new T.MeshBasicMaterial({ color: '#2a2925', side: T.BackSide });
const paints = new Map();
const flat = c => paints.get(c) ?? (paints.set(c, new T.MeshLambertMaterial({ color: c })), paints.get(c));
// 둥근 것: 조금 큰 검은 껍질을 뒤집어 씌워 펜 선처럼 보이게 한다
function round(c, x, y, z, rx, ry = rx, rz = rx, geo = ball, turn) {
  for (const [m, e] of [[flat(c), 0], [hull, .009]]) {
    const o = new T.Mesh(geo, m); o.position.set(x, y, z); o.scale.set(rx + e, ry + e, rz + e);
    if (turn) o.rotation.set(...turn);
    outside.add(o);
  }
}
const cyl = new T.CylinderGeometry(1, 1, 1, 24), cone = new T.ConeGeometry(1, 1, 16);
let drops = null;
function buildScenery() {
  outside.traverse(o => { if (o.userData.own) { o.geometry.dispose(); o.material.map?.dispose(); o.material.dispose(); } });
  outside.clear(); drops = null;
  const { season, weather } = scenery, white = season === 'winter' || weather === 'snow';
  let seed = 11; const rnd = (a = 0, b = 1) => a + (b - a) * ((seed = seed * 16807 % 2147483647) / 2147483647);
  const own = o => { o.userData.own = true; outside.add(o); return o; };
  skyBoard(own, rnd);
  const ground = own(new T.Mesh(new T.PlaneGeometry(12, 44), new T.MeshLambertMaterial({ color: white ? '#ffffff' : { spring: '#dbe8b8', summer: '#b9d68c', autumn: '#ecd8a8' }[season] })));
  ground.rotation.x = -Math.PI / 2; ground.position.set(L - 6.1, -.02, 6.2);
  // 건너편 집들
  [[-13.6, 2.7, 2.2], [-10.6, 2, 2.4], [-7.5, 2.6, 2.1], [-4.4, 1.9, 2.6], [-1.2, 3, 1.9], [1.6, 2.2, 2.3], [4.6, 2.8, 2.2], [7.6, 2, 2.6], [10.6, 2.9, 2.2]].forEach(([z, h, w], i) => {
    const x = L - 8.2;
    slab(outside, flat(['#f7efe0', '#f3e3d6', '#e9ebe4'][i % 3]), 1.4, h, w, x, h / 2, z, { cast: false });
    slab(outside, flat(white ? '#ffffff' : ['#d98b6a', '#8fa0a8', '#c9a45e'][i % 3]), 1.6, .16, w + .2, x, h + .08, z, { cast: false });
    for (let y = .75; y < h - .3; y += .75) for (const dz of [-.5, .5]) {
      const lit = night && (i * 7 + y * 4 + dz * 6 | 0) % 3;
      const m = lit ? glass : flat(night ? '#7d86a8' : '#cfdde2');
      slab(outside, m, .04, .4, .36, x + .71, y, z + dz * w * .5, { cast: false });
    }
  });
  // 나무: 갈래마다 가늘어지는 가지, 끝에는 계절의 잎이나 꽃
  const pos = [], col = [], tri = (c, ...p) => { pos.push(...p); const k = new T.Color(c); for (let i = 0; i < 3; i++) col.push(k.r, k.g, k.b); };
  const quad = (c, x, a, b, w1, w2, up = 0) => {
    const dy = b[0] - a[0], dz = b[1] - a[1], l = Math.hypot(dy, dz), ny = dz / l, nz = -dy / l;
    const p = (q, w) => [x, q[0] + up + ny * w, q[1] + nz * w];
    tri(c, ...p(a, w1), ...p(a, -w1), ...p(b, w2)); tri(c, ...p(a, -w1), ...p(b, -w2), ...p(b, w2));
  };
  const LEAF = { spring: ['#f9c6d4', '#fbdbe3', '#f4a9bf', '#ffffff'], summer: ['#7fb069', '#98c379', '#689a55'], autumn: ['#f0a63c', '#e27b3a', '#f7cf4d', '#cf5b36'] }[season];
  const disc = (c, x, y, z, r) => { for (let i = 0; i < 14; i++) { const a = i / 14 * 6.2832, b = (i + 1) / 14 * 6.2832; tri(c, x, y, z, x, y + Math.sin(a) * r, z + Math.cos(a) * r, x, y + Math.sin(b) * r, z + Math.cos(b) * r); } };
  const grow = (x, y, z, a, len, n, w) => {
    const e = [y + Math.cos(a) * len, z + Math.sin(a) * len];
    quad('#6e5f50', x, [y, z], e, w, w * .68);
    if (white && n < 6 && Math.abs(Math.sin(a)) > .2) quad('#ffffff', x + .012, [y, z], e, .014 + w * .5, .01 + w * .3, w * .8 + .012);
    if (LEAF && n < 3) for (let i = 0; i < (n ? 1 : 3); i++) disc(LEAF[rnd() * LEAF.length | 0], x + rnd(-.25, .25), e[0] + rnd(-.16, .16), e[1] + rnd(-.16, .16), rnd(.07, season === 'summer' ? .2 : .15));
    if (n) for (const s of [-1, 1]) grow(x, e[0], e[1], a + s * rnd(.22, .62), len * rnd(.68, .84), n - 1, w * .66);
  };
  for (const [x, z, k] of [[L - 2.9, .55, 1], [L - 3.6, 4.3, 1.1], [L - 2.7, 7.2, 1], [L - 4.6, -2.6, 1.15]]) grow(x, -.1, z, rnd(-.1, .1), 1.05 * k, 6, .085 * k);
  if (LEAF) for (let i = 0; i < (season === 'summer' ? 0 : 130); i++) {                   // 바닥에 진 꽃잎과 낙엽
    const x = L - rnd(.4, 5), z = rnd(-3, 9), r = rnd(.03, .065), a = rnd(0, 6), c = LEAF[rnd() * 3 | 0];
    const p = k => [x + Math.cos(a + k) * r, .004, z + Math.sin(a + k) * r * 1.4];
    tri(c, ...p(0), ...p(2.1), ...p(4.2));
  }
  const g = new T.BufferGeometry();
  g.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g.setAttribute('color', new T.Float32BufferAttribute(col, 3));
  own(new T.Mesh(g, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide, color: night ? '#8f95c4' : weather === 'clear' ? '#ffffff' : '#e9ecee' })));
  ({ spring: tulips, summer: hydrangea, autumn: pumpkins, winter: snowman })[season](rnd);
  if (white) slab(outside, flat('#ffffff'), .16, .05, F - B, L - .14, .52, (F + B) / 2, { cast: false });   // 창턱에 쌓인 눈
  makeFall(own, rnd);
}
const glass = new T.MeshBasicMaterial({ color: '#ffd978' });
function snowman() {
  const x = L - 1.75, z = 2.2;
  round('#ffffff', x, .36, z, .46, .42, .46); round('#ffffff', x, .98, z, .32); round('#ffffff', x, 1.42, z, .225);
  round('#fde047', x, 1.215, z, .235, .055, .235, cyl); round('#fde047', x + .2, 1.05, z + .13, .035, .3, .06, cyl, [.12, 0, .18]);
  round('#f08a3c', x + .3, 1.41, z, .035, .2, .035, cone, [0, 0, -Math.PI / 2]);
  round('#3a3835', x, 1.6, z, .27, .025, .27, cyl); round('#3a3835', x, 1.73, z, .17, .24, .17, cyl); round('#fde047', x, 1.645, z, .178, .05, .178, cyl);
  for (const s of [-1, 1]) round('#2a2925', x + .195, 1.48, z + s * .08, .02);
  for (const y of [.88, 1.02]) round('#2a2925', x + .315, y, z, .022);
  for (const s of [-1, 1]) lines(outside, [x, 1.02, z + s * .3, x + .05, 1.3, z + s * .72, x + .04, 1.2, z + s * .57, x + .05, 1.36, z + s * .58]);
  // 작은 친구
  round('#ffffff', x + .35, .2, z + 1.15, .25, .22, .25); round('#ffffff', x + .35, .53, z + 1.15, .165);
  round('#f08a3c', x + .54, .53, z + 1.15, .02, .1, .02, cone, [0, 0, -Math.PI / 2]);
  for (const s of [-1, 1]) round('#2a2925', x + .495, .575, z + 1.15 + s * .055, .014);
}
function tulips(rnd) {
  const stem = [];
  for (let i = 0; i < 46; i++) {
    const x = L - rnd(.55, 1.7), z = rnd(-.2, 6.5), h = rnd(.42, .74), c = ['#fde047', '#f48fb1', '#ef6a5a', '#ffffff', '#c39be0'][rnd() * 5 | 0];
    stem.push(x, 0, z, x, h, z, x, .02, z, x, h * .6, z + .09, x, .02, z, x, h * .5, z - .1);
    round(c, x, h + .05, z, .055, .085, .055);
  }
  lines(outside, stem, new T.LineBasicMaterial({ color: '#4d7a3a' }));
}
function hydrangea(rnd) {
  for (let i = 0; i < 7; i++) {
    const z = i * .95 - .1, x = L - rnd(1, 1.5), r = rnd(.36, .48);
    round('#79ab62', x, r * .7, z, r * .9, r, r);
    for (let k = 0; k < 6; k++) { const a = rnd(-1.3, 1.3), b = rnd(.1, 1.2); round(['#9db8f0', '#c5a8ea', '#f3b3d0', '#ffffff'][(i + (k > 3)) % 4], x + r * .75 * Math.cos(a) * Math.cos(b), r * .7 + r * .9 * Math.sin(b), z + r * .85 * Math.sin(a) * Math.cos(b), .1); }
  }
}
function pumpkins() {
  for (const [dx, z, r] of [[1.3, .3, .34], [1.05, .95, .22], [2.9, 2.45, .4], [2.6, 1.75, .27], [1.5, 3.5, .36], [1.2, 4.3, .24], [1.1, 6, .3]]) {
    const x = L - dx;
    for (let i = 0; i < 6; i++) { const a = i / 6 * 6.283; round('#ee8f35', x + Math.cos(a) * r * .5, r * .75, z + Math.sin(a) * r * .5, r * .6, r * .75, r * .6); }
    round('#7a8a4a', x, r * 1.55, z, .03, .16, .03, cyl);
  }
}
function skyBoard(own, rnd) {
  const c = document.createElement('canvas'); c.width = 2048; c.height = 768;
  const g = c.getContext('2d'), { season, weather } = scenery, dull = weather !== 'clear';
  const [a, b] = night ? (dull ? ['#2c3555', '#5a6283'] : ['#1c2750', '#5b659b'])
    : dull ? (weather === 'snow' ? ['#a3b7c7', '#cfdbe4'] : ['#aebbc4', '#dde2e2'])
      : { spring: ['#a9d5ef', '#f7ecec'], summer: ['#6fc0ee', '#dff2f7'], autumn: ['#8fc4e6', '#f8ecd2'], winter: ['#a8cfe8', '#eef5f8'] }[season];
  const f = g.createLinearGradient(0, 0, 0, 768); f.addColorStop(0, a); f.addColorStop(.85, b);
  g.fillStyle = f; g.fillRect(0, 0, 2048, 768);
  if (night && !dull) for (let i = 0; i < 150; i++) { g.fillStyle = `rgba(255,250,225,${rnd(.4, 1)})`; g.beginPath(); g.arc(rnd(0, 2048), rnd(0, 480), rnd(.8, 2.4), 0, 7); g.fill(); }
  g.lineWidth = 2.5; g.strokeStyle = '#2a2925';
  if (!dull) { g.fillStyle = night ? '#fff0b8' : '#fde047'; g.beginPath(); g.arc(1010, 300, 38, 0, 7); g.fill(); g.stroke(); }
  if (!night || dull) for (let i = 0; i < (dull ? 11 : 5); i++) {
    const x = (i + rnd(.2, .8)) * 2048 / (dull ? 11 : 5), y = rnd(170, 400), k = rnd(.8, 1.5);
    const blob = e => { g.beginPath(); for (const [dx, dy, r] of [[-52, 8, 22], [-18, -10, 32], [24, -4, 28], [56, 10, 18]]) { g.moveTo(x + dx * k + r * k + e, y + dy * k); g.arc(x + dx * k, y + dy * k, r * k + e, 0, 7); } g.rect(x - 52 * k - e, y + 4 * k, 108 * k + e * 2, 24 * k + e); g.fill(); };
    g.fillStyle = night ? '#232b47' : '#2a2925'; blob(2.2); g.fillStyle = night ? '#6a7398' : weather === 'rain' ? '#c9d1d6' : '#ffffff'; blob(0);
  }
  const map = new T.CanvasTexture(c); map.colorSpace = T.SRGBColorSpace;
  const o = own(new T.Mesh(new T.PlaneGeometry(36, 13.5), new T.MeshBasicMaterial({ map })));
  o.rotation.y = Math.PI / 2; o.position.set(L - 11, 4.6, 2.2);
  // 비스듬히 볼 때 보이는 옆 하늘. 같은 그림을 거울처럼 이어 붙인다
  const side = own(new T.Mesh(new T.PlaneGeometry(12, 13.5), new T.MeshBasicMaterial({ map })));
  side.position.set(L - 5, 4.6, -15.8);
  const uv = side.geometry.attributes.uv; for (let i = 0; i < 4; i++) uv.setX(i, 1 - uv.getX(i) / 3);
  scene.background = new T.Color(b);
}
/* 내리는 것: 눈, 비, 꽃잎, 낙엽, 여름밤 반딧불이 */
const speck = memo2(kind => {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
  g.translate(32, 32); g.fillStyle = '#fff';
  if (kind === 'leaf') { g.rotate(.7); g.beginPath(); g.ellipse(0, 0, 28, 14, 0, 0, 7); g.fill(); }
  else { const a = g.createRadialGradient(0, 0, 0, 0, 0, 30); a.addColorStop(0, '#fff'); a.addColorStop(kind === 'fly' ? .15 : .7, '#fff'); a.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = a; g.fillRect(-32, -32, 64, 64); }
  return new T.CanvasTexture(c);
});
function memo2(fn) { const m = {}; return k => m[k] ??= fn(k); }
function makeFall(own, rnd) {
  const { season, weather } = scenery;
  const kind = weather === 'snow' ? 'snow' : weather === 'rain' ? 'rain' : season === 'spring' || season === 'autumn' ? 'leaf' : season === 'summer' && night ? 'fly' : null;
  if (!kind) return;
  const n = { snow: 520, rain: 420, leaf: 80, fly: 34 }[kind], list = [];
  for (let i = 0; i < n; i++) list.push({ x: L - rnd(.35, 6.5), y: rnd(0, 5.5), z: rnd(-4, 10), v: rnd(.7, 1.3), a: rnd(0, 6.3) });
  const line = kind === 'rain', g = new T.BufferGeometry();
  g.setAttribute('position', new T.Float32BufferAttribute(new Float32Array(n * (line ? 6 : 3)), 3));
  let m;
  if (line) m = new T.LineBasicMaterial({ color: night ? '#b9c6e6' : '#6f8796', transparent: true, opacity: .6 });
  else {
    const tone = season === 'spring' ? ['#f9c6d4', '#f4a9bf'] : ['#f0a63c', '#d9683a', '#f7cf4d'], col = [];
    list.forEach((_, i) => { const c = new T.Color(kind === 'snow' ? '#ffffff' : kind === 'fly' ? '#fff08a' : tone[i % tone.length]); col.push(c.r, c.g, c.b); });
    g.setAttribute('color', new T.Float32BufferAttribute(col, 3));
    m = new T.PointsMaterial({ map: speck(kind).clone(), vertexColors: true, transparent: true, depthWrite: false, size: { snow: .085, leaf: .1, fly: .1 }[kind] });
  }
  const o = own(line ? new T.LineSegments(g, m) : new T.Points(g, m)); o.frustumCulled = false;
  drops = { kind, list, o, t: 0, wait: 0 }; step(0);
}
function step(dt) {
  const { kind, list, o } = drops, p = o.geometry.attributes.position; drops.t += dt;
  const speed = { snow: .55, rain: 7, leaf: .42, fly: 0 }[kind], t = drops.t;
  list.forEach((d, i) => {
    d.y -= speed * d.v * dt; if (d.y < 0) d.y += 5.5;
    const sway = kind === 'rain' ? 0 : Math.sin(t * d.v + d.a) * (kind === 'snow' ? .12 : .28);
    if (kind === 'rain') { p.setXYZ(i * 2, d.x, d.y, d.z); p.setXYZ(i * 2 + 1, d.x, d.y + .2, d.z + .02); }
    else if (kind === 'fly') p.setXYZ(i, d.x, .4 + d.y * .35 + Math.sin(t * .7 * d.v + d.a) * .2, d.z + sway);
    else p.setXYZ(i, d.x, d.y, d.z + sway);
  });
  p.needsUpdate = true;
}
const eye = new T.Vector3();
function fall(dt) {                                    // 창이 화면에 보일 때만 움직인다(휴대폰 배터리)
  if (!drops || still || opened || document.hidden) return;
  drops.wait += dt; if (drops.wait < 1 / 32) return;
  const seen = at === WINDOW || fly || [0, 1.5, 3, 5].some(z => { eye.set(L, 1.7, z).project(camera); return eye.z < 1 && Math.abs(eye.x) < 1.05; });
  if (seen) { step(drops.wait); dirty = true; }
  drops.wait = 0;
}
setScenery();

/* ── 책장 ── */
const ROW = [.62, 1.17, 1.72], TOP = 2.27;
const bays = [];
function buildBay(s, i) {
  const g = new T.Group(), bay = { s, g, page: 0, books: [], shelf: new T.Group() };
  if (i < 4) g.position.set([-2.72, -1.16, .4, 1.96][i], 0, 0);
  else { g.position.set(R - D, 0, [1.3, 2.86][i - 4]); g.rotation.y = -Math.PI / 2; }
  shop.add(g);
  slab(g, mat.back, W, TOP - .6, .02, 0, (TOP + .6) / 2, -D + .01, { line: null });
  for (const x of [-1, 1]) slab(g, mat.wood, .04, 2.66, D, x * (W / 2 + .02), 1.33, -D / 2);
  for (const y of [...ROW, TOP]) slab(g, mat.wood, W, .03, D, 0, y - .015, -D / 2);
  slab(g, mat.wood, W, .59, D - .02, 0, .295, -D / 2 - .01);
  lines(g, [0, .06, -.018, 0, .56, -.018, -.06, .28, -.018, -.06, .36, -.018, .06, .28, -.018, .06, .36, -.018]);
  slab(g, mat.wood, W, .39, .03, 0, TOP + .195, -.02);
  slab(g, mat.wood, W + .12, .05, D + .05, 0, 2.685, -D / 2 + .02);
  slab(g, mat.wood, .98, .25, .02, 0, TOP + .2, .005);
  sign(g, .98, .25, 0, TOP + .2, .0165, (c, w, h, p) => {
    text(c, shelfOf(bay.s.name), w / 2, .1, .1, { color: p.ink, max: .86 });
    text(c, [bay.s.group, copies(bay.s.count)].filter(Boolean).join('  ·  '), w / 2, .198, .044, { font: '"Space Grotesk"', weight: 700, color: p.soft, max: .86 });
  });
  // 간판을 비추는 작은 등
  slab(g, mat.yellow, .5, .035, .05, 0, 2.64, .13);
  lines(g, [-.12, 2.66, .02, -.12, 2.66, .11, .12, 2.66, .02, .12, 2.66, .11]);
  glow(g, 0, 2.63, .16, .55);
  g.add(bay.shelf); bays.push(bay);
}

/* ── 책 ── */
let DB;
const image = src => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
const memo = fn => { const m = new Map(); return k => m.get(k) ?? (m.set(k, fn(k)), m.get(k)); };
const file = (k, n) => `${HERE}img/${k}${String(n).padStart(2, '0')}.webp`;
const coverSheet = memo(n => image(file('c', n)));
const rowMat = new Map();
// 책등 한 줄을 그림 한 장으로. 책등 사진이 없는 책은 표지 색 위에 제목을 세로로 적는다
function spineMat(sheet, ids) {
  if (rowMat.has(sheet.id)) return rowMat.get(sheet.id);
  const m = new T.MeshLambertMaterial({ color: '#e8e4d8' });
  rowMat.set(sheet.id, m);
  m.ready = (sheet.live ? liveSpines(sheet, ids) : image(file('s', sheet.id))).then(img => {
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0);
    ids.forEach((id, j) => {
      const b = DB.books[id]; if (sheet.live ? sheet.ok[j] : b.s) return;
      const [r, gg, bb] = [1, 3, 5].map(k => parseInt(b.c.slice(k, k + 2), 16));
      g.save(); g.translate(j * 56 + 28, 40); g.scale((56 / b.k) / (760 / b.h), 1); g.rotate(Math.PI / 2);
      g.fillStyle = r * .3 + gg * .59 + bb * .11 > 140 ? '#1a1a1a' : '#fbfaf6';
      g.font = '700 34px "KoPubWorld Batang",serif'; g.textBaseline = 'middle';
      let t = tt(b); while (g.measureText(t).width > 650) t = t.replace(/…?$/, '').slice(0, -1) + '…';
      g.fillText(t, 0, 0); g.restore();
    });
    const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
    m.map = tex; m.color.set('#fff'); m.needsUpdate = true; dirty = true;
  }).catch(() => {});
  return m;
}
const coverMats = new Map();
function coverMat(id, sheet, j) {
  if (sheet.live && !coverMats.has(id)) coverMats.set(id, soon(remote(DB.books[id].cu), 8000).then(img => {
    const b = DB.books[id], c = document.createElement('canvas'); c.width = 275; c.height = 400;
    const g = c.getContext('2d');
    if (img) g.drawImage(img, 0, 0, 275, 400);
    else {                                             // 표지를 못 받으면 표지 색 위에 제목을 적는다
      g.fillStyle = b.c; g.fillRect(0, 0, 275, 400); g.fillStyle = '#fbfaf6'; g.fillRect(24, 60, 227, 190);
      g.fillStyle = '#111'; g.textAlign = 'center'; g.font = '700 27px "KoPubWorld Batang",serif';
      const out = ['']; for (const ch of tt(b)) { if (g.measureText(out.at(-1) + ch).width > 195) out.push(''); out[out.length - 1] += ch; }
      out.slice(0, 4).forEach((l, i, a) => g.fillText(l.trim(), 137, 150 - (a.length - 1) * 18 + i * 37));
      g.font = '500 17px "KoPubWorld Dotum",sans-serif'; g.fillText(au(b).slice(0, 16), 137, 234);
    }
    const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
    return new T.MeshLambertMaterial({ map: tex });
  }));
  if (!coverMats.has(id)) coverMats.set(id, coverSheet(sheet.id).then(img => {
    const c = document.createElement('canvas'); c.width = 275; c.height = 400;
    c.getContext('2d').drawImage(img, j % sheet.cols * 275, Math.floor(j / sheet.cols) * 400, 275, 400, 0, 0, 275, 400);
    const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
    return new T.MeshLambertMaterial({ map: tex });
  }));
  return coverMats.get(id);
}
// 상자 하나가 책 한 권: +z 책등, +x 앞표지, -x 뒤표지, 나머지는 속지
function bookGeo(b, sheet, j) {
  const g = new T.BoxGeometry(b.k, b.h, b.w);
  const tint = new T.Color(b.c), page = new T.Color('#f4efe0'), col = [];
  for (let f = 0; f < 6; f++) for (let v = 0; v < 4; v++) { const c = f < 2 ? tint : page; col.push(c.r, c.g, c.b); }
  g.setAttribute('color', new T.Float32BufferAttribute(col, 3));
  const uv = g.attributes.uv;
  for (let v = 16; v < 20; v++) uv.setX(v, (j + .03 + uv.getX(v) * .94) / sheet.n);
  g.clearGroups(); g.addGroup(24, 6, 0); g.addGroup(0, 24, 1); g.addGroup(30, 6, 1);
  return g;
}
function makeBook(id, sheet, j, m) {
  const b = DB.books[id], o = new T.Mesh(bookGeo(b, sheet, j), [m, rest, rest]);
  o.castShadow = o.receiveShadow = true;
  o.userData = { id, b, sheet, j, k: 0, to: 0 };
  return o;
}
function dress(o) {                                    // 앞표지 입히기
  const u = o.userData;
  return u.dressed ??= coverMat(u.id, u.sheet, u.j).then(m => {
    const g = o.geometry; g.clearGroups();
    g.addGroup(24, 6, 0); g.addGroup(0, 6, 2); g.addGroup(6, 18, 1); g.addGroup(30, 6, 1);
    o.material = [o.material[0], rest, m]; dirty = true;
  }).catch(() => { u.dressed = null; });
}
const FACE = -Math.PI / 2;
function pose(o) {                                     // k: 0 꽂힘 → 1 꺼내 봄
  const u = o.userData, k = u.k;
  if (u.flat) { o.position.set(u.x, u.y + k * .1, u.z); return; }
  if (u.face) { o.position.set(u.x, u.y + k * .012, u.z + k * .14); return; }
  const out = Math.min(1, k * 1.7), turn = clamp((k - .3) / .7, 0, 1);
  o.rotation.y = FACE * .86 * turn;
  o.position.set(u.x + turn * u.b.w * .1, u.y + out * .012, u.z + out * .17 + turn * .06);
}
function fillBay(bay) {
  bay.shelf.clear(); bay.books = [];
  bay.s.pages[bay.page].forEach((row, r) => {
    const m = spineMat(row.sheet, row.b.map(x => x[0]));
    row.b.forEach(([id, x, face], j) => {
      const o = makeBook(id, row.sheet, j, m), u = o.userData, b = u.b;
      Object.assign(u, { bay, face, x, y: ROW[r] + b.h / 2 });
      if (face) { u.z = -.07 - b.k / 2; o.rotation.y = FACE; dress(o); }
      else u.z = -.035 - b.w / 2 - (id * 7 % 5) * .003;
      pose(o); bay.shelf.add(o); bay.books.push(o);
    });
  });
  touch();
}
const stack = { page: 0, books: [], g: new T.Group() };
function fillTable() {
  stack.g.clear(); stack.books = [];
  const { sheet, b: ids } = DB.table[stack.page], m = spineMat(sheet, ids);
  ids.forEach((id, j) => {
    const n = 5 - Math.floor(j / 3) * 2 + (j * 5 % 2), b = DB.books[id];
    const x = (j % 3 - 1) * .47, z = j < 3 ? -.2 : .3;
    for (let i = 0; i < n; i++) {
      const o = makeBook(id, sheet, j, m), u = o.userData, a = ((id * 13 + i * 29) % 11 - 5) * .008;
      o.rotation.set(-Math.PI / 2, 0, Math.PI / 2 + a, 'XYZ');
      // 앞표지(+x)가 위로, 책 머리(+y)가 뒤로 가게 눕힌다
      o.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(
        new T.Vector3(0, 1, 0), new T.Vector3(-Math.sin(a), 0, -Math.cos(a)), new T.Vector3(-Math.cos(a), 0, Math.sin(a))));
      Object.assign(u, { flat: 1, x, y: b.k * (i + .5), z });
      pose(o); stack.g.add(o);
      if (i === n - 1) { dress(o); stack.books.push(o); }
    }
  });
  touch();
}

/* ── 손님 책장: 기본 여섯 명 말고도 홈페이지에 있는 누구든 불러와 꽂는다 ──
   홈의 data.json 을 그대로 읽으므로 새로 올라온 사람과 책도 바로 나온다. 표지는 예스24에서 받는다. */
const DATA = SITE;
const once = fn => { let p; return () => p ??= fn().catch(e => { p = null; throw e; }); };
const getJSON = async u => { const r = await fetch(u); if (!r.ok) throw new Error(r.status); return r.json(); };
const people = once(async () => {
  const { celebs } = await getJSON(DATA + 'data.json'), readers = new Map(), all = new Map();
  for (const n in celebs) for (const b of celebs[n].books) { names[n] = celebs[n].nameEn; if (!all.has(b.title)) all.set(b.title, { t: b.title, a: b.author || '', te: b.title_en, ae: b.author_en }); const l = readers.get(b.title) || []; if (!l.includes(n)) l.push(n); readers.set(b.title, l); }
  return { celebs, readers, all: [...all.values()] };
});
const extras = once(async () => {
  const [a, b] = await Promise.all(['blurbs', 'bookinfo'].map(f => getJSON(`${DATA}data/${f}.json`).then(d => d.books).catch(() => ({}))));
  return { blurbs: a, info: b };
});
const loadImage = u => new Promise(ok => {
  if (!u) return ok(null);
  const i = new Image(); i.crossOrigin = 'anonymous'; i.referrerPolicy = 'no-referrer';
  i.onload = () => ok(i.naturalWidth > 4 ? i : null); i.onerror = () => ok(null); i.src = u;
});
const remote = memo(loadImage);
const soon = (p, ms) => Promise.race([p, new Promise(ok => setTimeout(ok, ms, null))]);
const thin = i => i && i.naturalWidth >= 8 && i.naturalWidth / i.naturalHeight <= .4 ? i : null;
const rnd = (t, salt = '') => { let h = 2166136261; for (const c of t + salt) h = Math.imul(h ^ c.codePointAt(0), 16777619); h ^= h >>> 15; return ((Math.imul(h, 2246822519) ^ h >>> 13) >>> 0) / 4294967295; };
async function liveSpines(sheet, ids) {
  const imgs = await Promise.all(ids.map(id => soon(remote(DB.books[id].su), 7000).then(thin)));
  const c = document.createElement('canvas'); c.width = 56 * ids.length; c.height = 760;
  const g = c.getContext('2d');
  ids.forEach((id, j) => { g.fillStyle = DB.books[id].c; g.fillRect(j * 56, 0, 56, 760); if (imgs[j]) g.drawImage(imgs[j], j * 56, 0, 56, 760); });
  sheet.ok = imgs.map(Boolean);
  return c;
}
let liveNo = 0;
async function starShelf(full) {
  const [{ celebs, readers }, { blurbs, info }, said] = await Promise.all([people(), extras(),
    detail(full)]);
  const list = [...new Map(celebs[full].books.map(b => [b.title, b])).values()], notes = {};
  const size = await Promise.all(list.map(b => list.length <= 24 ? soon(Promise.all([remote(b.coverUrl), remote(b.spineUrl).then(thin)]), 5000) : null));
  const ids = list.map((b, i) => {
    const t = b.title, [cov, sp] = size[i] || [], x = info[t] || {};
    let id = DB.books.findIndex(o => o.t === t);
    if (id < 0) {
      const h = .4 + .05 * rnd(t), who = readers.get(t);
      id = DB.books.push({ t, a: b.author || '', p: b.publisher || '', h, w: h * clamp(cov ? cov.naturalWidth / cov.naturalHeight : .69, .55, .95),
        k: clamp(sp ? h * sp.naturalWidth / sp.naturalHeight * 1.4 : x.pages ? .016 + x.pages * .00006 : .028 + .014 * rnd(t, 't'), .026, .085),
        c: /^#[0-9a-f]{6}$/i.test(b.spineColor) ? b.spineColor : ['#d9d4c7', '#c8d3cf', '#d8c6b8', '#c5c9d6'][rnd(t, 'c') * 4 | 0], v: 1, te: b.title_en, ae: b.author_en, be: blurbs[t]?.en, r: who.slice(0, 14), n: who.length,
        g: (/yes24\.com\/goods\/(\d+)/.exec(b.coverUrl) || [])[1], b: blurbs[t]?.ko, d: x.publishDate?.slice(0, 4), q: x.pages }) - 1;
    }
    Object.assign(DB.books[id], { cu: b.coverUrl, su: b.spineUrl });
    const say = said[t]?.[tr('comment', 'comment_en')]; if (say) notes[id] = { k: say };
    return id;
  });
  const B = id => DB.books[id], weight = id => (notes[id] ? 6 : 0) + Math.min(B(id).n, 12), INNER = 1.46, ROOM = INNER * .95, GAP = .0015;
  ids.sort((a, b) => weight(b) - weight(a) || B(a).t.localeCompare(B(b).t, 'ko'));
  const wide = id => B(id).w + .02, sum = l => l.reduce((n, id) => n + B(id).k + GAP, 0);
  const pages = Math.max(1, Math.ceil(sum(ids) / (3 * (ROOM - .56)))), rows = Array.from({ length: pages * 3 }, (_, i) => ids.filter((_, k) => k % (pages * 3) === i));
  const out = rows.map((row, ri) => {                  // tools/build_bookstore.py 와 같은 꽂는 법
    const faces = []; let used = sum(row);
    for (const id of row) { const more = wide(id) - B(id).k - GAP; if (faces.length < 4 && used + more <= ROOM) { faces.push(id); used += more; } }
    const rest = row.filter(id => !faces.includes(id)).sort((a, b) => rnd(B(a).t, full) - rnd(B(b).t, full)), order = [];
    const step = rest.length / Math.max(1, faces.length), off = .25 + .5 * rnd(full, String(ri)), cut = faces.map((_, i) => Math.min(rest.length, Math.round(step * (i + off))));
    for (let i = 0; i <= rest.length; i++) { faces.forEach((f, k) => cut[k] === i && order.push(f)); if (i < rest.length) order.push(rest[i]); }
    let x = -used / 2;
    return { sheet: { id: 'live' + liveNo++, live: 1, n: Math.max(1, order.length) }, b: order.map(id => { const f = faces.includes(id), w = f ? wide(id) : B(id).k + GAP, at = x + w / 2; x += w; return [id, at, f ? 1 : 0]; }) };
  });
  return { ...split(nm(full)), full, count: ids.length, notes, pages: Array.from({ length: pages }, (_, p) => out.filter((_, i) => i % pages === p)) };
}
let bringing = 0;
// 그 사람의 최애의 독서 페이지. 영문 주소는 표(en_slugs)에서 찾고, 없으면 한국어 페이지로 보낸다
const slugs = once(() => getJSON(DATA + 'data/en_slugs.json').then(d => d.celeb));
async function linkPage(a, full) {
  a.target = '_blank'; a.rel = 'noopener';             // 책방은 그대로 두고 옆 탭에서 연다
  a.dataset.full = full; a.href = `${SITE}share/${encodeURIComponent(full.replace(/[/\\]/g, '_'))}.html`;
  const slug = EN && (await slugs().catch(() => ({})))[full];
  if (slug && a.dataset.full === full) a.href = `${SITE}en/share/${slug}.html`;
}
function keepPlace() {                                 // 뒤로 가기로 돌아오면 이 책장 앞에서 다시 시작한다
  const s = shelfHere(); if (!s) return;
  const u = new URL(location); u.searchParams.set('star', s.full); try { history.replaceState(null, '', u); } catch { /* 주소를 못 바꾸는 곳 */ }
}
async function bringStar(full, title) {                // 지금 선 자리의 책장을 그 사람 것으로 바꾼다
  closeGuide();
  let i = DB.shelves.findIndex(s => s.full === full);
  if (i < 0) {
    const job = ++bringing, spot = at >= 1 && at <= bays.length ? at : 1;
    if (at !== spot) go(spot);
    $('where').textContent = tr('책장을 채우는 중이에요', 'Filling the shelf…');
    let s; try { s = await starShelf(full); } catch (e) { console.error(e); if (job === bringing) { label(); $('where').textContent = tr('책장을 불러오지 못했어요', 'Could not load this shelf'); } return; }
    if (job !== bringing) return;
    i = spot - 1; const bay = bays[i];
    bay.s.pages.flat().forEach(r => { const m = r.sheet.live && rowMat.get(r.sheet.id); if (m) { m.map?.dispose(); m.dispose(); rowMat.delete(r.sheet.id); } });
    drop(); DB.shelves[i] = bay.s = s; bay.page = 0; stops[spot] = shelfOf(s.name); onPicks = false;
    index(); fillBay(bay); signs.forEach(f => f()); touch();
  }
  const u = new URL(location); u.searchParams.set('star', full); try { history.replaceState(null, '', u); } catch { /* 주소를 못 바꾸는 곳 */ }
  const e = title && every.find(x => x.stop === i + 1 && DB.books[x.id].t === title);
  if (e) fetchBook(e); else if (at !== i + 1) go(i + 1); else { bays[i].books.forEach(dress); label(); }
}

/* ── 그룹 책장: 그룹 이름으로 찾으면 책장을 멤버들 것으로 바꿔 꽂는다 ──
   그룹은 이름 끝 괄호에서 읽는다(산(에이티즈)). 영문 그룹명이 같으면 한 그룹이다(SF9 / 에스에프나인). generate.py 의 그룹 페이지와 같은 기준 */
const SUFFIX = /\(([^)]+)\)\s*$/, NOT_GROUP = new Set(['영화감독', '배우', '가수', '감독', '작가', '모델', '방송인', '셰프']);
const ALIAS = { bts: ['방탄소년단'], 'tomorrowxtogether': ['투모로우바이투게더', 'txt'], itzy: ['있지'], seventeen: ['svt'], snsd: ['girlsgeneration'] };
const groups = once(async () => {
  const { celebs } = await people(), suffix = s => SUFFIX.exec(s || '')?.[1].replace(/^[\s([]+|[\s)\]]+$/g, '');
  const list = Object.keys(celebs).map(n => [n, suffix(n), suffix(celebs[n].nameEn)]).filter(([, ko]) => ko && !NOT_GROUP.has(ko) && !/^\d+$/.test(ko));
  const english = new Map(list.filter(x => x[2]).map(([, ko, en]) => [plain(ko), en])), map = new Map();
  for (const [n, ko, own] of list) {
    const en = own || english.get(plain(ko)), key = plain(en || ko);
    const g = map.get(key) || { key, ko, en, words: new Set([key, ...ALIAS[key] || []]), members: [] };
    if (!/[가-힣]/.test(g.ko) && /[가-힣]/.test(ko)) g.ko = ko;
    g.words.add(plain(ko)); g.members.push(n); map.set(key, g);
  }
  for (const [key, g] of map) {
    if (g.members.length < 2) map.delete(key);
    else g.members.sort((a, b) => celebs[b].books.length - celebs[a].books.length);
  }
  return map;
});
const groupName = g => EN && g.en || g.ko;
async function findGroups(q) {
  const starts = g => [...g.words].some(w => w.startsWith(q));
  return [...(await groups()).values()].filter(g => [...g.words].some(w => w.includes(q))).sort((a, b) => starts(b) - starts(a) || b.members.length - a.members.length).slice(0, 3)
    .map(g => `<li><button type="button" data-group="${esc(g.key)}">${esc(tr(`${groupName(g)} 멤버 책장`, `${groupName(g)} members’ shelves`))}<small>${tr(`${g.members.length}명`, `${g.members.length} members`)}</small></button></li>`).join('');
}
let crew = null, house = [];                           // 지금 꽂은 그룹, 그룹을 꽂기 전의 책장들
function toss(s) {                                     // 치운 책장의 책등 그림을 버린다 (다시 꽂으면 새로 만든다)
  s.pages.flat().forEach(r => { const m = rowMat.get(r.sheet.id); if (m) { m.map?.dispose(); m.dispose(); rowMat.delete(r.sheet.id); } });
}
function setShelf(i, s) {
  const bay = bays[i];
  if (bay.s === s) return;
  DB.shelves[i] = bay.s = s; bay.page = 0; stops[i + 1] = shelfOf(s.name); onPicks = false;
  fillBay(bay);
}
// 멤버를 책장 수만큼(6명씩) 왼쪽부터 꽂는다. 자리가 남으면 처음 책장이 그대로 남는다
async function bringGroup(key, page = 0, walk = true) {
  closeGuide();
  const g = (await groups()).get(key); if (!g) return;
  const job = ++bringing, pages = Math.ceil(g.members.length / bays.length), who = g.members.slice(page * bays.length, (page + 1) * bays.length);
  if (walk) go(1);
  $('where').textContent = tr('책장을 채우는 중이에요', 'Filling the shelves…');
  let next;
  try { next = await Promise.all(who.map(full => [...house, ...DB.shelves].find(s => s.full === full) || starShelf(full))); }
  catch (e) { console.error(e); if (job === bringing) { label(); $('where').textContent = tr('책장을 불러오지 못했어요', 'Could not load these shelves'); } return; }
  if (job !== bringing) return;
  next.push(...house.filter(s => !who.includes(s.full)).slice(0, bays.length - next.length));
  drop();
  const gone = DB.shelves.filter(s => !next.includes(s) && !house.includes(s));
  next.forEach((s, i) => setShelf(i, s));
  gone.forEach(toss);
  crew = { key, page, pages };
  index(); signs.forEach(f => f()); touch();
  const u = new URL(location); u.searchParams.set('group', g.ko); u.searchParams.delete('star'); try { history.replaceState(null, '', u); } catch { /* 주소를 못 바꾸는 곳 */ }
  bays.forEach((b, i) => i + 1 === at && b.books.forEach(dress)); label();
}

/* ── 이어지는 책장: 처음부터 아무나 여섯 명을 꽂고, 마지막 책장을 지나면 또 다른 여섯 명이 이어진다 ── */
const FULL = 8;                                        // 책장이 휑하지 않게 이만큼은 읽은 사람만 뽑는다
const dealt = new Set(), laps = [];                  // 이번에 이미 나온 사람, 지나온 책장 묶음
let lap = 0, ahead = null;                           // 지금 묶음, 미리 받아 두는 다음 묶음
let picks = [], back = null, onPicks = false;        // 핫 책장(books.json), 핫 책장에서 돌아갈 랜덤 책장, 지금 핫 책장인지
async function deal() {
  const { celebs } = await people();
  const all = Object.keys(celebs).filter(n => new Set(celebs[n].books.map(b => b.title)).size >= FULL);
  let pool = all.filter(n => !dealt.has(n));
  if (pool.length < bays.length) { dealt.clear(); pool = all; }          // 다 나왔으면 처음부터 다시 섞는다
  const who = [];
  while (who.length < 6 && pool.length) who.push(...pool.splice(Math.random() * pool.length | 0, 1));
  who.forEach(n => dealt.add(n));
  const next = await Promise.all(who.map(starShelf));
  next.flatMap(s => s.pages[0].flatMap(r => r.b)).forEach(([id]) => remote(DB.books[id].su));
  return next;
}
const dealAhead = () => ahead ??= deal().catch(e => { console.error(e); ahead = null; return null; });
function hang(next) {                                  // 여섯 책장을 통째로 바꿔 꽂는다
  const gone = DB.shelves.filter(s => !next.includes(s));
  drop(); next.forEach((s, i) => setShelf(i, s)); gone.forEach(toss);
  house = [...next]; crew = null; onPicks = false; index(); signs.forEach(f => f()); touch();
  const u = new URL(location); u.searchParams.delete('group'); u.searchParams.delete('star'); try { history.replaceState(null, '', u); } catch { /* 주소를 못 바꾸는 곳 */ }
}
async function turnRound(d) {
  const job = ++bringing;
  go(at);
  let next = laps[lap + d];
  if (!next) {
    $('where').textContent = tr('책장을 채우는 중이에요', 'Filling the shelves…');
    next = await dealAhead();
    if (job !== bringing) return;
    if (!next) { label(); $('where').textContent = tr('책장을 불러오지 못했어요', 'Could not load these shelves'); return; }
    ahead = null;
  }
  laps[lap] = [...DB.shelves]; lap += d;
  hang(next); go(d > 0 ? 1 : bays.length);
  if (!laps[lap + 1]) dealAhead();
}
function togglePicks() {                               // 핫 책장 ↔ 랜덤 책장
  closeGuide();
  if (onPicks && !back) return turnRound(1);
  ++bringing;
  const spot = at >= 1 && at <= bays.length ? at : 1, show = !onPicks;
  if (show) back = [...DB.shelves];
  hang(show ? picks : back); onPicks = show; go(spot);
}
function walk(d) {                                     // 옆으로 한 칸. 핫 책장을 볼 때는 그 안에서만 돈다
  if (onPicks) return go(at + d);
  if (d > 0 && at === bays.length) return crew && crew.page + 1 < crew.pages ? bringGroup(crew.key, crew.page + 1) : turnRound(1);
  if (d < 0 && at === 1 && lap > 0 && !crew) return turnRound(-1);
  go(at + d);
}

/* ── 걷기 ── */
let at = 0, fly = null, dragX = 0, look = { x: 0, y: 0, tx: 0, ty: 0 };
const now = { p: new T.Vector3(), t: new T.Vector3() };
function view(i) {
  const a = innerWidth / innerHeight, tan = Math.tan(camera.fov * Math.PI / 360);
  if (i === WINDOW) return { p: new T.Vector3(L + (a < .8 ? 3.1 : 3.3), 1.62, 2.25), t: new T.Vector3(L, a < .8 ? 1.5 : 1.62, 2.12) };
  if (!i) {
    const d = Math.max(3.45, 1.02 / (tan * a)), wide = a >= .8;
    return { p: new T.Vector3(tableAt.x + d * .16, wide ? 2.12 : 1.38 + d * .33, tableAt.z + d * .93), t: new T.Vector3(tableAt.x, wide ? 1.32 : 1.36, tableAt.z - .35) };
  }
  const g = bays[i - 1].g;
  const d = clamp(Math.max(.83 / (tan * a), 1.33 / tan), 1.9, 3.7);
  const y = a < .8 ? 1.5 : 1.6;
  return { p: g.localToWorld(new T.Vector3(0, y + .1, d)), t: g.localToWorld(new T.Vector3(0, y, 0)) };
}
function go(i, instant) {
  i = (i + stops.length) % stops.length;
  at = i; drop(); dragX = 0;
  const v = view(i);
  if (instant || still) { now.p.copy(v.p); now.t.copy(v.t); fly = null; }
  else {
    const d = now.p.distanceTo(v.p);
    fly = { p: now.p.clone(), t: now.t.clone(), v, k: 0, s: clamp(.7 + d * .16, .8, 1.5) };
  }
  bays[i - 1]?.books.forEach(dress);
  label(); dirty = true;
}
// 책장 조회(GA): 1초 넘게 머문 책장만, 한 번 방문에 사람당 한 번. 화살표로 지나친 책장은 세지 않는다
const viewed = new Set(); let dwell = 0, dwellOn = '';
function seeShelf(full) {
  if (full === dwellOn) return;                        // 같은 책장 앞에서 쪽만 넘기면 시간을 다시 재지 않는다
  clearTimeout(dwell); dwellOn = full;
  if (full && !viewed.has(full)) dwell = setTimeout(() => { viewed.add(full); track('shelf_view', { star: full }); }, 1000);
}
function label() {
  const bay = bays[at - 1], win = at === WINDOW;
  seeShelf(bay?.s.full);
  const pages = win ? 1 : bay ? bay.s.pages.length : DB.table.length, page = bay ? bay.page : stack.page;
  $('sky').hidden = !win; paintSky();
  $('where').textContent = stops[at];
  if (bay) linkPage($('page'), bay.s.full); else { $('page').removeAttribute('href'); delete $('page').dataset.full; }
  $('crew').hidden = !(crew?.pages > 1);
  const pk = $('picks'), pkName = onPicks ? tr('랜덤 책장 보기', 'Random shelves') : tr('주목받는 셀럽의 책장', 'Stars in the spotlight');
  pk.textContent = onPicks ? pkName : '🔥'; pk.title = pkName; pk.setAttribute('aria-label', pkName); pk.style.textDecoration = onPicks ? '' : 'none';
  if (crew) $('crew').textContent = `${tr('다음 멤버', 'More members')} ${crew.page + 1}/${crew.pages}`;
  $('swap').hidden = pages < 2; $('guest').hidden = $('shot').hidden = !bay; showStamps();
  $('swap').textContent = `${at ? tr('책 바꿔 꽂기', 'More books') : tr('다른 책 보기', 'More books')} ${page + 1}/${pages}`;
  const here = win ? [] : bay ? bay.books : stack.books;
  $('list').innerHTML = here.map((o, i) => `<li><button type="button" data-i="${i}">${esc(tt(o.userData.b))}, ${esc(au(o.userData.b))}</button></li>`).join('');
}
function swap(page) {
  drop();
  if (at === WINDOW) return;
  if (at) { const b = bays[at - 1]; b.page = page ?? (b.page + 1) % b.s.pages.length; fillBay(b); b.books.forEach(dress); }
  else { stack.page = page ?? (stack.page + 1) % DB.table.length; fillTable(); }
  label();
}

/* ── 책 짚기 ── */
const ray = new T.Raycaster(), mouse = new T.Vector2();
let hot = null;
const moving = new Set();
function pick(x, y) {
  mouse.set(x / innerWidth * 2 - 1, 1 - y / innerHeight * 2);
  ray.setFromCamera(mouse, camera);
  const hit = ray.intersectObjects([stack.g, ...bays.map(b => b.shelf)], true)[0];
  if (hit) return hit.object.userData.flat ? stack.books.find(o => o.userData.id === hit.object.userData.id) : hit.object;
  return null;
}
function bayAt() {
  const hit = ray.intersectObjects(bays.map(b => b.g), true).find(h => h.object.isMesh);
  if (!hit) return 0;
  return bays.findIndex(b => { let o = hit.object; while (o && o !== b.g) o = o.parent; return o; }) + 1;
}
function onSign() {                                    // 앞에 선 책장의 이름판을 가리켰는지
  const bay = bays[at - 1]; if (!bay) return false;
  const hit = ray.intersectObject(bay.g, true).find(h => h.object.isMesh); if (!hit) return false;
  const p = bay.g.worldToLocal(hit.point.clone());
  return p.y > TOP + .06 && p.y < TOP + .34 && Math.abs(p.x) < .5;
}
function atWindow() {                                  // 빈 창을 가리켰는지
  const { origin: o, direction: d } = ray.ray, t = (L - o.x) / d.x;
  if (!(t > 0) || ray.intersectObject(table, true).some(h => h.distance < t)) return false;
  const y = o.y + d.y * t, z = o.z + d.z * t;
  return y > .5 && y < H - .45 && z > B && z < F;
}
const mine = o => o && (o.userData.flat ? at === 0 : o.userData.bay === bays[at - 1]);
function hold(o, x, y) {
  if (hot !== o) {
    drop(); hot = o; o.userData.to = 1; moving.add(o); dress(o);
    $('tip').innerHTML = `${esc(tt(o.userData.b))}<small>${esc(au(o.userData.b))}</small>`;
  }
  const t = $('tip'); t.classList.add('on');
  t.style.transform = `translate(${clamp(x + 18, 8, innerWidth - t.offsetWidth - 8)}px,${clamp(y - t.offsetHeight - 14, 70, innerHeight)}px)`;
  dirty = true;
}
function drop() {
  if (hot) { hot.userData.to = 0; moving.add(hot); hot = null; dirty = true; }
  $('tip').classList.remove('on');
}

/* ── 책 펼쳐 보기 ── */
// 읽은 사람 한 줄: 이름(누르면 그 책장으로)과 출처. 출처는 홈과 같은 data/detail/이름.json 에 있다
const reader = (n, here) => `<li data-n="${esc(n)}">${n === here ? `<span>${esc(nm(n))}</span>` : `<button type="button" data-star="${esc(n)}" title="${esc(tr(n + '의 책장으로', 'Go to ' + shelfOf(nm(n))))}">${esc(nm(n))}</button>`}<span class="cite"></span></li>`;
const detail = memo(n => getJSON(`${DATA}data/detail/${encodeURIComponent(n.replace(/[/\\]/g, '_'))}.json`).catch(() => ({})));
const SITES = [[/(^|\.)(youtube\.com|youtu\.be)$/, tr('유튜브', 'YouTube')], [/(^|\.)(x|twitter)\.com$/, 'X'], [/(^|\.)instagram\.com$/, tr('인스타그램', 'Instagram')], [/(^|\.)weverse\.io$/, tr('위버스', 'Weverse')], [/(^|\.)threads\.(net|com)$/, tr('스레드', 'Threads')], [/(^|\.)tiktok\.com$/, tr('틱톡', 'TikTok')], [/(^|\.)blog\.naver\.com$/, tr('네이버 블로그', 'Naver Blog')], [/(^|\.)yes24\.com$/, tr('예스24', 'Yes24')], [/(^|\.)aladin\.co\.kr$/, tr('알라딘', 'Aladin')]];
function cite(src) {
  if (!src) return '';
  let u; try { u = /^https?:\/\/\S+$/.test(src.trim()) && new URL(src.trim()); } catch { /* 주소가 아닌 글 */ }
  if (!u) return tr(`출처: ${esc(src)}`, /^\(?팬 제보/.test(src) ? 'Source: fan tip' : `Source: <span lang="ko">${esc(src)}</span>`);
  const host = u.hostname.replace(/^(www|m)\./, '');
  return `<a href="${esc(u.href)}" target="_blank" rel="noopener">${tr('출처', 'Source')}: ${esc(SITES.find(([re]) => re.test(host))?.[1] || host)} ↗</a>`;
}
function fillSources(title) {
  $('sheet').querySelectorAll('.who li').forEach(li => detail(li.dataset.n).then(d => { li.lastElementChild.innerHTML = cite(d[title]?.source); }));
}
let opened = null;
const marks = new Set(store.get('favorbook-store-marks', []));
// 펼친 채로 옆 책 보기. 같은 책장의 책을 꽂힌 순서대로 넘기고, 끝에 닿으면 다음 책으로 바꿔 꽂는다
let gone = null;                                       // 옆으로 밀려 나가는 책
const roomFor = () => innerWidth > 720 ? innerWidth - Math.min(420, innerWidth * .44) - 24 : innerWidth;
const groupOf = u => u.flat ? stack : u.bay;
function placeOf(o) {                                  // 책장 전체에서 몇 번째 책인지
  const g = groupOf(o.userData), sizes = g === stack ? DB.table.map(p => p.b.length) : g.s.pages.map(p => p.reduce((n, r) => n + r.b.length, 0));
  const sum = l => l.reduce((a, b) => a + b, 0);
  return { n: sum(sizes.slice(0, g.page)) + g.books.indexOf(o) + 1, all: sum(sizes), pages: sizes.length };
}
function turn(dir) {
  if (!opened || !opened.to || fly) return;
  const g = groupOf(opened.o.userData), { all, pages } = placeOf(opened.o);
  if (all < 2) { opened.side = 0; dirty = true; return; }
  let o = g.books[g.books.indexOf(opened.o) + dir];
  opened.o.visible = true;
  if (!o) {
    if (pages > 1) swap((g.page + dir + pages) % pages);
    o = g.books.at(dir > 0 ? 0 : -1);
  }
  openBook(o, dir);
}
// 책장용 표지는 400픽셀이라, 펼친 책에는 큰 표지(1200픽셀)를 받아 갈아 끼운다. 큰 것이 없는 책은 그대로 둔다
async function sharpen(copy, o, b) {
  if (!b.g || !b.v) return;
  const [img] = await Promise.all([loadImage(`https://image.yes24.com/goods/${b.g}/XL`), dress(o)]);
  if (!img || img.naturalHeight < 500 || copy.parent !== palm) return;
  const tex = new T.CanvasTexture(img); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
  copy.userData.sharp = new T.MeshLambertMaterial({ map: tex });
  copy.material = o.material.map((m, i) => i === 2 ? copy.userData.sharp : m); dirty = true;
}
function putAway(copy) {
  palm.remove(copy);
  const m = copy.userData.sharp; if (m) { m.map.dispose(); m.dispose(); }
}
function openBook(o, dir = 0) {
  if (opened && !dir) return;
  const before = opened, far = roomFor();
  if (gone) { putAway(gone.copy); gone = null; }
  if (before) gone = { copy: before.copy, b: before.o.userData.b, side: before.side, to: -dir * far };
  const u = o.userData, b = u.b;
  o.updateWorldMatrix(true, false);
  const copy = new T.Mesh(o.geometry, o.material);
  o.matrixWorld.decompose(copy.position, copy.quaternion, copy.scale);
  drop(); dress(o).then(() => { if (!copy.userData.sharp) copy.material = o.material; dirty = true; });
  sharpen(copy, o, b);
  palm.add(copy); o.visible = false; touch();
  opened = { o, copy, p: copy.position.clone(), q: copy.quaternion.clone(), k: dir ? 1 : 0, to: 1, side: dir * far, focus: before ? before.focus : document.activeElement };
  const g = groupOf(u), i = g.books.indexOf(o), place = placeOf(o);
  [g.books[i - 1], g.books[i + 1]].forEach(x => x && dress(x));       // 옆 책 표지를 미리 받아 둔다
  $('before').hidden = $('after').hidden = place.all < 2;
  const bay = u.bay?.s, note = bay?.notes[u.id];
  const who = [...(bay ? [bay.full] : []), ...b.r.filter(r => r !== bay?.full)].slice(0, 10), more = b.n - who.length;
  $('sheet').firstElementChild.innerHTML = `
    <p class="from">${bay ? `<a>${esc(tr(bay.name + '의 책장에서', 'From ' + shelfOf(bay.name)))}</a>` : tr('최애들이 가장 많이 읽은 책', 'Most read by the stars')}${place.all > 1 ? ` <span>${place.n}/${place.all}</span>` : ''}</p>
    <h2 id="bt">${esc(tt(b))}</h2>${EN && b.te && b.te !== b.t ? `
    <p class="pub"><span lang="ko">${esc(b.t)}</span>${/\*$/.test(b.te) ? ' · English title is machine-translated' : ''}</p>` : ''}
    <p class="au">${esc(au(b))}</p>
    <p class="pub">${esc([tr(b.p, ''), b.d && tr(b.d + '년', b.d), b.q && tr(b.q + '쪽', b.q + ' pages')].filter(Boolean).join(' · '))}</p>
    ${about(b) ? `<h3>${tr('어떤 책인가요', 'About the book')}</h3><p class="tx">${esc(about(b))}</p>` : ''}
    ${note ? `<h3>${esc(tr(withJosa(bay.name) + ' 이 책', bay.name + ' and this book'))}</h3><p class="tx">${esc(note.k)}</p>` : ''}
    <h3>${b.n > 1 ? tr(`이 책을 읽은 최애 ${b.n}명`, `Read by ${b.n} stars`) : tr('이 책을 읽은 최애', 'Read by')}</h3>
    <ul class="who">${who.map(n => reader(n, bay?.full)).join('')}</ul>${more > 0 ? `<button class="pill" id="more" type="button">${tr(`${more}명 더 보기`, `Show ${more} more`)}</button>` : ''}`;
  if (bay) linkPage($('sheet').querySelector('.from a'), bay.full);
  fillSources(b.t);
  if (more > 0) $('more').onclick = async e => {
    const btn = e.target; btn.disabled = true;
    try {
      const { readers } = await people(); if (!btn.isConnected) return;
      btn.previousElementSibling.insertAdjacentHTML('beforeend', (readers.get(b.t) || []).filter(n => !who.includes(n)).map(n => reader(n)).join(''));
      btn.remove(); fillSources(b.t);
    } catch { btn.disabled = false; btn.textContent = tr('불러오지 못했어요. 다시 누르기', 'Could not load. Tap to retry'); }
  };
  $('sheet').firstElementChild.scrollTop = 0;
  track('book_open', { book_title: b.t });
  if (!$('lib').hidden) openLibrary();                 // 도서관을 보다가 옆 책으로 넘기면 그 책의 도서관을 보여 준다
  $('buy').href = b.g ? `https://www.yes24.com/product/goods/${b.g}` : `https://www.yes24.com/product/search?domain=BOOK&query=${encodeURIComponent(b.t)}`;
  paintMark(); closeGuide();
  document.body.classList.add('open');
  if (!dir) $('close').focus({ preventScroll: true });
  else if (!still) $('sheet').firstElementChild.animate([{ opacity: 0, transform: `translateX(${dir * 28}px)` }, { opacity: 1, transform: 'none' }], { duration: 260, easing: 'ease-out' });
}
function closeBook() {
  closeLibrary();
  if (!opened || !opened.to) return;
  opened.to = 0; document.body.classList.remove('open');
  opened.focus?.focus?.({ preventScroll: true }); dirty = true;
}
function heldPose(b = opened.o.userData.b, side = opened.side) {                                  // 화면 빈 곳 한가운데에 책을 든다
  const wide = innerWidth > 720, panel = innerWidth - roomFor();
  const cx = wide ? (innerWidth - panel) / innerWidth - 1 : 0, cy = wide ? 0 : .5;
  const tan = Math.tan(camera.fov * Math.PI / 360), a = innerWidth / innerHeight;
  const fh = wide ? .48 : .31, fw = wide ? .62 * (innerWidth - panel) / innerWidth : .6;
  const d = Math.max(b.h / (2 * tan * fh), b.w / (2 * tan * a * fw));
  const p = new T.Vector3(cx * d * tan * a + side * 2 * d * tan / innerHeight, cy * d * tan, -d).applyMatrix4(camera.matrixWorld);
  const q = camera.quaternion.clone().multiply(new T.Quaternion().setFromEuler(new T.Euler(0, FACE, 0)));       // 앞표지가 화면과 나란히
  return { p, q };
}
function paintMark() {
  const on = opened && marks.has(opened.o.userData.b.t);
  $('mark').textContent = on ? tr('책갈피 빼기', 'Remove bookmark') : tr('책갈피', 'Bookmark');
  $('marks').lastElementChild.textContent = marks.size;
}

/* 구글 애널리틱스: 무엇을 눌렀는지만 센다. 고른 동네와 검색어는 보내지 않는다 */
const track = (name, data) => window.gtag?.('event', 'bookstore_' + name, data);

/* ── 도서관에서 찾기 (한국) ──
   tools/build_library.py 가 국립중앙도서관 국가자료종합목록(KOLIS-NET)에서 모아 둔 library/ 를 읽어, 시·도 → 시·군·구 → 도서관 이름으로 보여 준다.
   대출 중인지는 목록에 없으므로 도서관 홈페이지로 잇는다. */
const shard = t => [...Array(t.length).keys()].reduce((n, i) => n + t.charCodeAt(i), 0) % 128;       // build_library.py 의 shard 와 같아야 한다
const AREAS = '서울 경기 인천 강원 대전 세종 충북 충남 부산 대구 울산 경북 경남 광주 전북 전남 제주'.split(' ');
const libFile = {}, loadLib = f => libFile[f] ||= getJSON(`${HERE}library/${f}.json`).catch(e => { delete libFile[f]; throw e; });
const home = store.get('favorbook-store-town', { a: '', b: '' });
function closeLibrary() { $('lib').hidden = true; $('sheet').classList.remove('lending'); $('borrow').textContent = tr('도서관에서 찾기', 'Find in a library'); $('borrow').setAttribute('aria-expanded', false); }
async function openLibrary() {
  const b = opened.o.userData.b, box = $('lib');
  $('sheet').classList.add('lending'); box.hidden = false; $('borrow').textContent = '책 소개로 돌아가기'; $('borrow').setAttribute('aria-expanded', true);
  const head = `<p class="from">${esc(b.t)}</p><h2 tabindex="-1">이 책이 있는 도서관</h2>`;
  const tail = `<p class="credit">국립중앙도서관 국가자료종합목록(KOLIS-NET)을 이용했습니다. 되도록 같은 출판사의 책을 찾은 결과라 다른 출판사의 책은 빠져 있을 수 있어요. 지금 빌릴 수 있는지는 도서관 홈페이지에서 확인해 주세요. <a target="_blank" rel="noopener" href="${esc(libraryURL(b))}">국립중앙도서관에서 직접 검색</a></p>`;
  box.innerHTML = `${head}<p class="none">도서관을 찾는 중이에요</p>`; box.scrollTop = 0;
  const say = t => { box.innerHTML = `${head}<p class="none">${t}</p><a class="pill y wide" target="_blank" rel="noopener" href="${esc(libraryURL(b))}">국립중앙도서관에서 검색하기</a>${tail}`; };
  let all, ids;
  try { [all, ids] = await Promise.all([loadLib('libs'), loadLib(shard(b.t))]); ids = ids[b.t]; } catch { if (opened?.o.userData.b === b && !box.hidden) say('도서관 목록을 불러오지 못했어요.'); return; }
  if (opened?.o.userData.b !== b || box.hidden) return;
  if (!ids?.length) return say('이 책은 아직 도서관 목록에 없어요. 아래에서 직접 검색해 보세요.');
  const libs = ids.map(i => all.libs[i]).filter(Boolean).sort((x, y) => x[2].localeCompare(y[2], 'ko') || x[0].localeCompare(y[0], 'ko'));              // [이름, 시도, 시군구, 홈페이지]
  const tally = (list, k) => list.reduce((m, l) => m.set(l[k], (m.get(l[k]) || 0) + 1), new Map());
  const chips = (k, names, count) => `<div class="chips" role="group">${names.map(n => `<button type="button" data-${k}="${esc(n)}"${count.get(n) ? '' : ' disabled'}>${n === '*' ? '전체' : esc(n)} <small>${count.get(n) || 0}</small></button>`).join('')}</div>`;
  const draw = () => {
    // 지역 → 시·군·구 → 도서관 이름. 한 번 고른 동네는 기억해서 다음 책부터 이름이 바로 나온다. home.b '*' 는 시·도 전체
    const { a, b: t } = home, inArea = libs.filter(l => l[1] === a), towns = tally(inArea, 2);
    const list = inArea.filter(l => t === '*' || l[2] === t || a === '세종'), some = list.length > 0;
    const row = l => `<li><span>${esc(l[0])}</span>${/^https?:/.test(l[3]) ? `<a href="${esc(l[3])}" target="_blank" rel="noopener" aria-label="${esc(l[0])} 홈페이지">홈페이지</a>` : ''}</li>`;
    const groups = () => [...tally(list, 2)].map(([w, n]) => `${t === '*' ? `<h3>${esc(w)} <small>${n}곳</small></h3>` : ''}<ul>${list.filter(l => l[2] === w).map(row).join('')}</ul>`).join('');
    const back = '<button type="button" data-area="">지역 바꾸기</button>', place = esc(t && t !== '*' ? a + ' ' + t : a);
    box.innerHTML = head + (!a || !inArea.length
      ? `<p class="sum">${a ? `${esc(a)}에는 없고, 전국` : '전국'} 공공도서관 <b>${libs.length}곳</b>에 있어요.<br>어느 지역에서 찾을까요?</p>${chips('area', AREAS, tally(libs, 1))}`
      : some ? `<p class="sum">${place} 도서관 <b>${list.length}곳</b>에 있어요 ${back}</p>${groups()}`
      : `<p class="sum">${t ? `${place}에는 없고, ` : ''}${esc(a)} 도서관 <b>${inArea.length}곳</b>에 있어요 ${back}</p>${chips('town', ['*', ...[...towns.keys()].sort((x, y) => x.localeCompare(y, 'ko'))], new Map(towns).set('*', inArea.length))}`) + tail;
  };
  draw();
  box.onclick = e => {
    const c = e.target.closest('[data-area],[data-town]'); if (!c) return;
    if (c.dataset.town === undefined) { home.a = c.dataset.area; home.b = ''; } else home.b = c.dataset.town;
    box.scrollTop = 0;
    store.set('favorbook-store-town', home); draw();
    box.querySelector('h2').focus({ preventScroll: true });
  };
}
/* 국립중앙도서관에서 직접 찾는 주소. 책 이름과 지은이로 검색한 화면이 열린다.
   부제와 괄호 말, 두 번째 지은이까지 넣으면 결과가 비기 쉬워서 덜어 내고, 지은이는 가장 긴 낱말만 쓴다('하퍼 리' → '하퍼'). */
function libraryURL(b) {
  const title = b.t.split(/\s*[:;]\s*/)[0].replace(/\([^)]*\)|\[[^\]]*\]|초판본|세트/g, ' ').replace(/\s+/g, ' ').trim() || b.t;
  const who = (b.a || '').split(/[,(/;]/)[0].trim().replace(/\s(?:외|편|편집|엮음|등저|저|글|지음)$/, '');
  const word = /^편집[부국]$/.test(who) ? '' : who.split(/[\s.·]+/).reduce((x, y) => y.length > x.length ? y : x, '');
  const q = { tab: 'ALL', keywordType1: 'title', keyword1: title, ...(word && { operator1: 'AND', keywordType2: 'author', keyword2: word }) };
  return 'https://www.nl.go.kr/kolisnet/search/searchResultAllList.do?' + new URLSearchParams(q);
}

/* ── 방명록: 책장마다 도장을 찍는다 ──
   글을 직접 쓰는 칸은 없다. 서버는 하트와 같은 tools/hearts-worker/ 이고, 키는 "s:이름|도장|책 제목"(책을 안 고르면 제목은 빈칸).
   새 worker.js 를 배포하기 전에는 /guestbook 이 404라서 방명록 단추가 나오지 않는다. */
const API = window.FAVOR_HEARTS_API || 'https://favorbook-hearts.twinwhee.workers.dev';
const STAMPS = { want: ['💛', tr('읽고 싶어요', 'Want to read')], read: ['📖', tr('저도 읽었어요', 'I read it too')], ask: ['👀', tr('궁금해요', 'I’m curious')], love: ['👏', tr('취향이 좋아요', 'Great taste')] };
const stamped = new Set(store.get('favorbook-store-stamps', [])), books = new Map();
let guestOn = null, forBook = '';                       // 서버가 받는지, 고른 책
const ago = t => {
  const m = (Date.now() - t) / 6e4, r = new Intl.RelativeTimeFormat(tr('ko', 'en'), { numeric: 'auto' });
  return m < 1 ? tr('방금', 'just now') : m < 60 ? r.format(-Math.floor(m), 'minute') : m < 1440 ? r.format(-Math.floor(m / 60), 'hour') : m < 43200 ? r.format(-Math.floor(m / 1440), 'day') : new Date(t).toLocaleDateString(tr('ko', 'en'));
};
const shelfHere = () => bays[at - 1]?.s;
const keyOf = k => `s:${shelfHere().full}|${k}|${forBook}`;
async function readBook(who) {
  if (guestOn === false) return null;
  if (!books.has(who)) books.set(who, fetch(`${API}/guestbook?who=${encodeURIComponent(who)}`).then(async r => {
    if (r.status === 404 && guestOn === null) guestOn = false;
    if (!r.ok) throw new Error(r.status);
    guestOn = true; return r.json();
  }));
  try { return await books.get(who); } catch { books.delete(who); return null; }
}
async function showStamps() {                          // 책장 앞에 서면 보이는 단추
  const s = shelfHere(), el = $('stamps');
  if (!s || el.dataset.who !== s.full) el.hidden = true;
  if (!s || !DB.shelves.includes(s)) return;
  const d = await readBook(s.full);
  if (!d || shelfHere() !== s) return;
  const got = Object.entries(STAMPS).filter(([k]) => d.counts[k]).map(([k, [e]]) => `<span>${e} ${d.counts[k]}</span>`).join('');
  el.innerHTML = `${tr('방명록', 'Guestbook')} ${got || `<span>${tr('첫 도장을 찍어 주세요', 'Leave the first stamp')}</span>`}`;
  el.dataset.who = s.full; el.hidden = false;
}
async function guestbook() {
  const s = shelfHere(), d = s && await readBook(s.full);
  if (!d || panel !== 'book') return closeGuide();
  const mineHere = s.pages.flat().flatMap(r => r.b.map(x => DB.books[x[0]])).sort((a, b) => tt(a).localeCompare(tt(b), tr('ko', 'en')));
  forBook = '';
  $('guide').innerHTML = `<h2>${esc(tr(`${s.name}의 책장 방명록`, `${s.name}’s guestbook`))}</h2>
    <label class="hint" for="which">${tr('어떤 책에 남길까요?', 'Which book is it about?')}</label>
    <select id="which"><option value="">${tr('책장 전체', 'The whole shelf')}</option>${mineHere.map(b => `<option value="${esc(b.t)}">${esc(tt(b))}</option>`).join('')}</select>
    <div class="stamps">${Object.entries(STAMPS).map(([k, [e, t]]) => `<button type="button" data-k="${k}"><i>${e}</i><span>${t}</span><b></b></button>`).join('')}</div>
    <p class="none" id="said" role="status"></p><h3>${tr('최근에 찍힌 도장', 'Latest stamps')}</h3><ul class="log"></ul>`;
  $('which').onchange = e => { forBook = e.target.value; drawStamps(); };
  drawStamps();
}
async function drawStamps() {
  const s = shelfHere(), d = s && await readBook(s.full), box = $('guide');
  if (!d || panel !== 'book') return;
  box.querySelectorAll('[data-k]').forEach(b => { b.setAttribute('aria-pressed', stamped.has(keyOf(b.dataset.k))); b.lastElementChild.textContent = d.counts[b.dataset.k] || 0; });
  const title = t => { const b = DB.books.find(x => x.t === t); return b ? tt(b) : t; };
  box.querySelector('.log').innerHTML = d.recent.filter(r => STAMPS[r.k]).map(r => `<li><span>${STAMPS[r.k].join(' ')}${r.b ? `<small>${esc(title(r.b))}</small>` : ''}</span><time>${ago(r.t)}</time></li>`).join('')
    || `<li><p class="none">${tr('아직 비어 있어요. 첫 도장을 찍어 주세요.', 'Nothing here yet. Leave the first stamp.')}</p></li>`;
}
let voter = '';
function voterId() {                                   // 하트와 같은 브라우저 번호
  try { voter ||= localStorage.getItem('favorbook-voter') || ''; } catch {}
  if (!/^[A-Za-z0-9-]{16,64}$/.test(voter)) { voter = crypto.randomUUID?.() || [...crypto.getRandomValues(new Uint8Array(16))].map(x => x.toString(16).padStart(2, '0')).join(''); try { localStorage.setItem('favorbook-voter', voter); } catch {} }
  return voter;
}
const sending = new Set();
async function stamp(k) {
  const s = shelfHere(), key = keyOf(k), b = forBook, on = !stamped.has(key);
  if (sending.has(key)) return;
  sending.add(key); $('said').textContent = '';
  try {
    const d = await readBook(s.full);
    const r = await fetch(API + '/heart', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key, voter: voterId(), on }) });
    if (!r.ok) throw new Error(r.status);
    on ? stamped.add(key) : stamped.delete(key); store.set('favorbook-store-stamps', [...stamped]);
    d.counts[k] = Math.max(0, (d.counts[k] || 0) + (on ? 1 : -1));
    if (on) d.recent.unshift({ k, b, t: Date.now() });
    else { const i = d.recent.findIndex(x => x.k === k && x.b === b); if (i >= 0) d.recent.splice(i, 1); }
    drawStamps(); showStamps();
  } catch (e) {
    if ($('said')) $('said').textContent = e.message === '429' ? tr('오늘은 도장을 많이 찍으셨어요. 잠시 뒤에 다시 찍어 주세요.', 'That’s a lot of stamps. Please try again later.') : tr('도장을 찍지 못했어요. 다시 눌러 주세요.', 'The stamp did not go through. Please try again.');
  } finally { sending.delete(key); }
}

/* ── 매장 안내 · 책갈피 ── */
const INFO = tr([
  ['둘러보기', '화면을 옆으로 밀거나 아래 화살표를 누르면 다음 책장으로 가요. 마지막 책장을 지나면 다른 최애들의 책장이 계속 이어져요. 🔥를 누르면 요즘 주목받는 셀럽의 책장을 볼 수 있어요.'],
  ['독서 기록 보기', '책장 이름을 누르면 최애의 독서에 있는 그 사람의 페이지로 가요.'],
  ['책 꺼내 보기', '책을 누르면 소개와 이 책을 읽은 최애, 출처가 나와요. 옆으로 밀면 옆에 꽂힌 책으로 넘어가요.'],
  ['도서관에서 찾기', '책을 펼치고 누르면 우리 동네 어느 도서관에 그 책이 있는지 나와요. 국립중앙도서관 국가자료종합목록(KOLIS-NET)을 이용했습니다.'],
  ['방명록', '책장 앞에서 도장으로 마음을 남겨요. 이름은 남지 않고, 다시 누르면 지워져요.', 1],
  ['책장 캡처', '책장 앞에서 카메라 단추를 누르면 지금 꽂힌 모습 그대로 그림으로 저장할 수 있어요.'],
  ['책갈피', '마음에 드는 책을 모아 둬요. 지금 쓰는 브라우저에만 저장돼요.'],
  ['창가 자리', '창밖 풍경은 서울의 계절과 날씨를 따라가요. 직접 골라 볼 수도 있어요.'],
], [
  ['Looking around', 'Swipe sideways or use the arrows below to walk to the next shelf. Past the last one, more stars’ shelves keep coming. Tap 🔥 to see the shelves of stars in the spotlight.'],
  ['Reading list', 'Tap the shelf name to open that star’s page on My Bias Book.'],
  ['Opening a book', 'Tap a book for a short intro, the stars who read it, and where we found out. Swipe to see the next book.'],
  ['Guestbook', 'Leave a stamp at any shelf. No name is kept, and tapping again removes it.', 1],
  ['Shelf photo', 'Tap the camera button at any shelf to save it as an image, just as it looks now.'],
  ['Bookmarks', 'Keep the books you like. They are saved only in this browser.'],
  ['Window seat', 'The view follows the season and weather in Seoul, or pick your own.'],
  ['Library search <em>Coming soon</em>', 'We plan to show which libraries in Korea have each book.'],
]);
let panel = '';
const every = [];                                      // 찾기용: 책 → 있는 곳
function index() {
  every.length = 0;
  DB.table.forEach((p, page) => p.b.forEach(id => every.push({ id, stop: 0, page })));
  DB.shelves.forEach((s, i) => s.pages.forEach((p, page) => p.forEach(r => r.b.forEach(([id]) => every.push({ id, stop: i + 1, page })))));
}
function rows(found) {
  return found.map(e => `<li><button type="button" data-e="${every.indexOf(e)}">${esc(tt(DB.books[e.id]))}<small>${esc(e.stop ? shelfOf(DB.shelves[e.stop - 1].name) : tr('매대', 'Front table'))}</small></button></li>`).join('');
}
const stopList = () => stops.map((s, i) => `<li><button type="button" data-go="${i}"${i === at ? ' aria-current="true"' : ''}>${esc(s)}<small>${i === WINDOW ? sceneName() : copies(i ? DB.shelves[i - 1].count : 18)}</small></button></li>`).join('');
const plain = t => t.replace(/\s/g, '').toLowerCase();
async function findStars(q) {
  const { celebs } = await people();
  return Object.keys(celebs).filter(n => plain(n + '|' + (celebs[n].nameEn || '') + '|' + (celebs[n].aka || []).join('|')).includes(q)).sort((a, b) => !plain(nm(a)).startsWith(q) - !plain(nm(b)).startsWith(q) || celebs[b].books.length - celebs[a].books.length).slice(0, 12)
    .map(n => `<li><button type="button" data-who="${esc(n)}">${esc(shelfOf(nm(n)))}<small>${copies(celebs[n].books.length)}</small></button></li>`).join('');
}
// 위쪽 검색창: 적는 대로 바로 아래에 최애의 책장과 책을 보여 준다
async function search() {
  const box = $('find'), q = plain(box.value);
  if (!q) { if (panel === 'find') closeGuide(); return; }
  const who = (await findGroups(q).catch(() => '')) + await findStars(q).catch(() => '');
  const has = b => plain([b.t, b.a, b.te, b.ae].join('|')).includes(q);
  const here = every.filter(x => has(DB.books[x.id])).slice(0, 30), shown = new Set(here.map(x => DB.books[x.id].t));
  // 지금 꽂혀 있지 않은 책은 읽은 사람의 책장을 불러와 보여 준다
  const { all, readers } = await people().catch(() => ({ all: [] }));
  const away = all.filter(b => !shown.has(b.t) && has(b)).sort((a, b) => readers.get(b.t).length - readers.get(a.t).length).slice(0, 30);
  const hit = rows(here) + away.map(b => { const n = readers.get(b.t)[0]; return `<li><button type="button" data-who="${esc(n)}" data-t="${esc(b.t)}">${esc(tt(b))}<small>${esc(shelfOf(split(nm(n)).name))}</small></button></li>`; }).join('');
  if (plain(box.value) !== q || document.activeElement !== box) return;
  if (panel !== 'find') { closeGuide(); panel = 'find'; drop(); }
  const r = box.getBoundingClientRect(), g = $('guide');
  g.innerHTML = `<ul>${who + hit || `<li><p class="none">${tr('찾는 최애나 책이 아직 없어요.', 'No star or book found yet.')}</p></li>`}</ul>`;
  g.classList.add('found'); g.style.left = r.left + 'px'; g.style.top = r.bottom + 8 + 'px'; g.style.width = Math.max(r.width, Math.min(340, innerWidth - 24)) + 'px';
  g.hidden = false; g.scrollTop = 0; box.setAttribute('aria-expanded', true);
}
function guide(which) {
  if (panel === which) return closeGuide();
  closeGuide(); panel = which; drop();
  $('guide').hidden = false;
  $('map').setAttribute('aria-expanded', which === 'map'); $('marks').setAttribute('aria-expanded', which === 'marks'); $('stamps').setAttribute('aria-expanded', which === 'book'); $('shot').setAttribute('aria-expanded', which === 'shot');
  if (which === 'shot') return showShot();
  if (which === 'book') return guestbook();
  if (which === 'map') {
    $('guide').innerHTML = `<h2>${tr('매장 안내', 'Store guide')}</h2><p class="hint">${tr(`위 검색창에 이름을 적으면 ${DB.stars}명 누구의 책장이든 꽂아 드려요.`, `Type a name in the search box to bring in the shelf of any of our ${DB.stars} stars.`)}</p><ul>${stopList()}</ul>
      <section id="info"><h3>${tr('이용 안내', 'How it works')}</h3><dl>${INFO.filter(([, , book]) => !book || guestOn).map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>
      <a href="${SITE}${tr('en/', '')}bookstore/${esc(location.search)}" hreflang="${tr('en', 'ko')}" lang="${tr('en', 'ko')}">${tr('Read this in English', '한국어로 보기')}</a></section>`;
  } else {
    const list = [...marks].map(t => every.find(e => DB.books[e.id].t === t)).filter(Boolean);
    $('guide').innerHTML = `<h2>${tr('책갈피', 'Bookmarks')}</h2>${list.length ? `<ul>${rows(list)}</ul>` : `<p class="none">${tr('마음에 드는 책을 열고 책갈피를 꽂아 보세요. 이 브라우저에 모아 둘게요.', 'Open a book you like and bookmark it. Bookmarks stay in this browser.')}</p>`}`;
  }
}
// 좁은 화면에서는 검색창이 책장을 가리지 않게 돋보기로 접어 두고, 누르면 위쪽 줄을 검색창으로 바꾼다
function openFind() { closeGuide(); document.querySelector('header').classList.add('finding'); $('find').focus(); }
function closeFind() { $('find').value = ''; $('find').blur(); if (panel === 'find') closeGuide(); document.querySelector('header').classList.remove('finding'); }
function closeGuide() {
  panel = ''; const g = $('guide'); g.hidden = true; g.classList.remove('found'); g.removeAttribute('style'); $('find').setAttribute('aria-expanded', false);
  $('map').setAttribute('aria-expanded', false); $('marks').setAttribute('aria-expanded', false); $('stamps').setAttribute('aria-expanded', false); $('shot').setAttribute('aria-expanded', false);
}
function fetchBook(e) {                                // 그 책장까지 걸어가서 꺼낸다
  closeGuide(); go(e.stop);
  const group = e.stop ? bays[e.stop - 1] : stack;
  if (group.page !== e.page) swap(e.page);
  const o = group.books.find(x => x.userData.id === e.id);
  const wait = () => fly ? requestAnimationFrame(wait) : at === e.stop && openBook(o);
  wait();
}

/* ── 그리기 ── */
let dirty = true, last = 0;
function touch() { renderer.shadowMap.needsUpdate = true; dirty = true; }
function paint() {
  root.dataset.theme = night ? 'dark' : 'light';
  const mode = night ? tr('낮 책방', 'Day') : tr('심야 책방', 'Night');
  $('night').innerHTML = `<i aria-hidden="true">${night ? '☀' : '☾'}</i><span>${mode}</span>`; $('night').setAttribute('aria-label', mode);
  const dull = scenery.weather !== 'clear';            // 흐린 날은 햇빛이 약하다
  for (const k in PAINT) mat[k].color.set(PAINT[k]);
  mat.yellow.emissive.set(night ? '#c98f1c' : '#000');
  hemi.color.set(night ? '#8f9ad0' : '#ffffff'); hemi.groundColor.set(night ? '#6d5a58' : '#f4efe2');
  hemi.intensity = night ? .68 : dull ? 2.72 : 2.62;
  sun.color.set(night ? '#a9b8ff' : '#fff6e0');        // 밤에는 창으로 드는 달빛
  sun.intensity = night ? (dull ? .1 : .3) : dull ? .4 : .95;
  lamps.forEach(l => { l.intensity = night ? l.userData.k : 0; });
  glows.forEach(o => { o.visible = night; });
  palmFill.color.set(night ? '#ffe9c4' : '#ffffff'); palmFill.intensity = night ? 1.9 : 2.3;
  buildScenery();
  signs.forEach(f => f()); touch();
}
function size() {
  const a = innerWidth / innerHeight;
  camera.fov = a < .8 ? 54 : 40; camera.aspect = a; camera.updateProjectionMatrix();
  for (const r of [renderer, hand]) { r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.setSize(innerWidth, innerHeight, false); }
  if (stops.length) { const v = view(at); now.p.copy(v.p); now.t.copy(v.t); fly = null; }
  dirty = true;
}
const right = new T.Vector3(), tp = new T.Vector3(), tv = new T.Vector3();
function frame(ms) {
  requestAnimationFrame(frame);
  const dt = Math.min(.05, (ms - last) / 1000); last = ms;
  if (fly) {
    fly.k = Math.min(1, fly.k + dt / fly.s); const e = ease(fly.k);
    now.p.lerpVectors(fly.p, fly.v.p, e); now.t.lerpVectors(fly.t, fly.v.t, e);
    if (fly.k === 1) fly = null; dirty = true;
  }
  for (const c of ['x', 'y']) {
    const d = look['t' + c] - look[c];
    if (Math.abs(d) > .0008) { look[c] += d * Math.min(1, dt * 5); dirty = true; }
  }
  for (const o of moving) {
    const u = o.userData, d = u.to - u.k, step = dt * 4.2;
    u.k = still || Math.abs(d) <= step ? u.to : u.k + Math.sign(d) * step;
    pose(o); if (u.k === u.to) moving.delete(o); touch();
  }
  if (opened) {
    const d = opened.to - opened.k;
    if (d) {
      opened.k = still ? opened.to : clamp(opened.k + Math.sign(d) * dt * 1.7, 0, 1); dirty = true;
      if (!opened.k) { opened.o.visible = true; putAway(opened.copy); opened = null; touch(); }
    }
  }
  if (opened?.side && !opened.drag) {                  // 옆에서 들어오거나, 끌다 놓은 책이 제자리로
    opened.side = still || Math.abs(opened.side) < .5 ? 0 : opened.side * Math.exp(-dt * 11); dirty = true;
  }
  if (gone) {
    gone.side += (gone.to - gone.side) * (1 - Math.exp(-dt * 11)); dirty = true;
    if (still || !opened || Math.abs(gone.to - gone.side) < 4) { putAway(gone.copy); gone = null; }
  }
  fall(dt);
  if (!dirty) return;
  dirty = false;
  tp.copy(now.p); tv.copy(now.t);
  right.subVectors(tv, tp).cross(camera.up).normalize();
  tp.addScaledVector(right, look.x * .16 - dragX); tp.y += look.y * .08; tv.addScaledVector(right, -dragX);
  camera.position.copy(tp); camera.lookAt(tv); camera.updateMatrixWorld();
  renderer.render(scene, camera);
  if (opened) {
    const h = heldPose(), e = ease(opened.k);
    opened.copy.position.lerpVectors(opened.p, h.p, e);
    opened.copy.quaternion.slerpQuaternions(opened.q, h.q, e);
    opened.copy.scale.x = 1 - .98 * e;                 // 다 꺼내면 두께 없이 앞표지만 남는다
    if (gone) { const s = heldPose(gone.b, gone.side); gone.copy.position.copy(s.p); gone.copy.quaternion.copy(s.q); gone.copy.scale.x = .02; }
  }
  if (opened || !hand.idle) hand.render(palm, camera);
  hand.idle = !opened;
}

/* ── 책장 캡처 ──
   지금 선 책장을 정면에서 다시 그려 세로 그림(2160×2700)으로 만든다. 화면 크기나 단추, 앞에 놓인 매대나 의자와는 상관없다. */
let shot = null;                                       // { url, file } 마지막으로 찍은 그림
async function takeShot(bay) {
  await Promise.race([Promise.all([...bay.books.map(dress), ...bay.s.pages[bay.page].map(r => rowMat.get(r.sheet.id)?.ready)]), new Promise(ok => setTimeout(ok, 8000))]);
  const w = 2160, h = 2540, foot = 160, c = document.createElement('canvas'), g = c.getContext('2d');
  c.width = w; c.height = h + foot;
  const cam = new T.PerspectiveCamera(40, w / h, .05, 40), up = new T.Vector3();
  bay.g.localToWorld(cam.position.set(0, 1.5, 3.75)); cam.lookAt(bay.g.localToWorld(up.set(0, 1.42, 0)));
  try {                                                // 그리고 되돌리는 일을 한 번에 끝내 화면은 깜박이지 않는다
    table.visible = bench.visible = false;
    renderer.setPixelRatio(1); renderer.setSize(w, h, false); renderer.render(scene, cam);
    g.drawImage(renderer.domElement, 0, 0, w, h);
  } finally {
    table.visible = bench.visible = true;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(innerWidth, innerHeight, false); renderer.render(scene, camera); dirty = true;
  }
  g.fillStyle = night ? '#fff4dc' : '#ffffff'; g.fillRect(0, h, w, foot);
  g.fillStyle = '#fde047'; g.beginPath(); g.arc(96, h + foot / 2, 20, 0, 7); g.fill(); g.lineWidth = 3; g.strokeStyle = '#111'; g.stroke();
  g.fillStyle = '#111'; g.textBaseline = 'middle'; g.font = '700 58px "KoPubWorld Batang",serif'; g.fillText(tr('최애의 책방', 'My Bias Bookstore'), 138, h + foot / 2);
  g.textAlign = 'right'; g.font = '700 42px "Space Grotesk",sans-serif'; g.fillText('favorbook.co.kr/bookstore', w - 76, h + foot / 2);
  const blob = await new Promise(ok => c.toBlob(ok, 'image/jpeg', .92));
  if (!blob) throw new Error('toBlob');
  return new File([blob], `${tr('최애의책방', 'bookstore')}_${nm(bay.s.full).replace(/[\\/:*?"<>|\s]+/g, '_')}.jpg`, { type: 'image/jpeg' });
}
async function showShot() {
  const bay = bays[at - 1], s = bay?.s, box = $('guide'); if (!bay) return closeGuide();
  const head = `<h2>${esc(tr(`${s.name}의 책장 캡처`, `Photo of ${shelfOf(s.name)}`))}</h2>`, mine = () => panel === 'shot' && bays[at - 1] === bay && bay.s === s;
  box.innerHTML = `${head}<p class="none" role="status">${tr('책장을 찍는 중이에요', 'Taking the photo…')}</p>`;
  let file; try { file = await takeShot(bay); } catch (e) { console.error(e); if (mine()) box.innerHTML = `${head}<p class="none" role="status">${tr('그림을 만들지 못했어요. 잠시 뒤 다시 눌러 주세요.', 'Could not make the image. Please try again.')}</p>`; return; }
  if (!mine()) return;
  if (shot) URL.revokeObjectURL(shot.url);
  shot = { file, url: URL.createObjectURL(file), star: s.full };
  const share = navigator.canShare?.({ files: [file] });
  box.innerHTML = `${head}<img class="shot" src="${shot.url}" width="2160" height="2700" alt="${esc(shelfOf(s.name))}">
    <div class="send"><button type="button" class="pill y" data-shot="save">${tr('그림 저장', 'Save image')}</button>${share ? `<button type="button" class="pill" data-shot="share">${tr('공유', 'Share')}</button>` : ''}</div>
    <p class="hint">${tr('저장이 안 되면 그림을 길게 눌러 저장해 주세요.', 'If saving does not work, press and hold the image.')}${bay.s.pages.length > 1 ? tr(' 다른 책도 찍으려면 책 바꿔 꽂기를 누른 뒤 다시 찍어 주세요.', ' To capture the other books, tap More books and take another photo.') : ''}</p>`;
}
function sendShot(how) {
  if (!shot) return;
  track('shelf_capture', { star: shot.star, how });
  if (how === 'share') return navigator.share({ files: [shot.file] }).catch(() => {});
  const a = document.createElement('a'); a.href = shot.url; a.download = shot.file.name; document.body.append(a); a.click(); a.remove();
}

/* ── 손짓 ── */
function gestures() {
  const room = $('room'); let down = null;
  room.addEventListener('pointerdown', e => {
    if (panel) { closeGuide(); return; }
    down = { x: e.clientX, y: e.clientY, moved: 0 }; room.setPointerCapture(e.pointerId);
  });
  room.addEventListener('pointermove', e => {
    if (opened) return;
    if (down) {
      const dx = e.clientX - down.x;
      down.moved = Math.max(down.moved, Math.abs(dx), Math.abs(e.clientY - down.y));
      if (down.moved > 8) { drop(); dragX = dx / innerWidth * 1.1; dirty = true; }
      return;
    }
    if (e.pointerType !== 'mouse') return;
    if (!still) { look.tx = e.clientX / innerWidth * 2 - 1; look.ty = 1 - e.clientY / innerHeight * 2; }
    if (fly || panel) return;
    const o = pick(e.clientX, e.clientY);
    // 꺼낸 책이 돌면서 손끝을 비켜 가도 같은 자리면 계속 들고 있는다
    if (mine(o)) hold(o, e.clientX, e.clientY); else drop();
    room.classList.toggle('point', !!o || bayAt() > 0 && bayAt() !== at || onSign() || at !== WINDOW && !bayAt() && atWindow());
  });
  const up = e => {
    if (!down) return;
    const d = down; down = null;
    if (d.moved > 8) {
      const dx = e.clientX - d.x; now.p.addScaledVector(right, -dragX); now.t.addScaledVector(right, -dragX);
      return Math.abs(dx) > 45 && e.type === 'pointerup' ? walk(-Math.sign(dx)) : go(at);
    }
    if (e.type !== 'pointerup' || opened) return;
    const o = pick(e.clientX, e.clientY);
    if (mine(o)) return openBook(o);
    if (o?.userData.flat) return go(0);
    const b = bayAt(); if (b && b !== at) return go(b);
    if (onSign()) return $('page').click();
    if (!b && atWindow()) go(WINDOW);
  };
  room.addEventListener('pointerup', up); room.addEventListener('pointercancel', up);
  room.addEventListener('pointerleave', drop);
  let wheel = 0;
  room.addEventListener('wheel', e => {
    e.preventDefault(); if (fly || opened || ms() - wheel < 700) return;
    const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    if (Math.abs(d) > 12) { wheel = ms(); walk(Math.sign(d)); }
  }, { passive: false });
  const ms = () => performance.now();
  // 든 책은 옆으로 밀어 넘기고, 빈 곳을 누르면 내려놓는다
  const h = $('hand'); let held = null;
  h.addEventListener('pointerdown', e => { held = { x: e.clientX, y: e.clientY, m: 0 }; h.setPointerCapture(e.pointerId); });
  h.addEventListener('pointermove', e => {
    if (!held || !opened?.to) return;
    held.m = Math.max(held.m, Math.abs(e.clientX - held.x), Math.abs(e.clientY - held.y));
    if (held.m >= 6 && opened.k === 1) { opened.drag = true; opened.side = e.clientX - held.x; dirty = true; }
  });
  h.addEventListener('pointerup', e => {
    const dx = held ? e.clientX - held.x : 0;
    if (opened) opened.drag = false;
    if (held && held.m >= 6 && Math.abs(dx) > 45) turn(-Math.sign(dx));
    if (held && held.m < 6 && opened) {
      mouse.set(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2); ray.setFromCamera(mouse, camera);
      if (!ray.intersectObject(opened.copy).length) closeBook();
    }
    held = null;
  });
  h.addEventListener('pointercancel', () => { held = null; if (opened) opened.drag = false; });
  const text = $('sheet').firstElementChild; let from = null;       // 글 쪽을 옆으로 밀어도 넘어간다
  text.addEventListener('touchstart', e => { from = e.touches.length === 1 && !e.target.closest('select') ? e.touches[0] : null; }, { passive: true });
  text.addEventListener('touchend', e => {
    if (!from) return;
    const dx = e.changedTouches[0].clientX - from.clientX, dy = e.changedTouches[0].clientY - from.clientY; from = null;
    if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.8) turn(-Math.sign(dx));
  }, { passive: true });
  $('before').onclick = () => turn(-1); $('after').onclick = () => turn(1);
  addEventListener('keydown', e => {
    if (e.key === 'Escape') return opened ? closeBook() : panel === 'find' || document.activeElement === $('find') ? closeFind() : closeGuide();
    if (e.target.matches('input,select')) return;
    if (opened) { if (e.key === 'ArrowLeft') turn(-1); if (e.key === 'ArrowRight') turn(1); return; }
    if (e.key === 'ArrowLeft') walk(-1); if (e.key === 'ArrowRight') walk(1);
  });
  $('prev').onclick = () => walk(-1); $('next').onclick = () => walk(1);
  $('swap').onclick = () => swap();
  $('picks').onclick = togglePicks;
  // 아래 이동 막대는 줄 수에 따라 높이가 달라서, 그 위의 단추들이 따라 올라가게 한다
  new ResizeObserver(() => root.style.setProperty('--stop', $('stop').offsetHeight + 'px')).observe($('stop'));
  $('crew').onclick = () => crew && bringGroup(crew.key, (crew.page + 1) % crew.pages);
  $('close').onclick = closeBook;
  $('sky').onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.now) picked = {}; else Object.assign(picked, b.dataset.season ? { season: b.dataset.season } : { weather: b.dataset.weather });
    // 계절만 바꾸면 그 계절다운 날씨로
    if (b.dataset.season) picked.weather = b.dataset.season === 'winter' ? 'snow' : 'clear';
    setScenery();
  };
  $('map').onclick = () => { if (opened) closeBook(); guide('map'); };
  $('marks').onclick = () => { if (opened) closeBook(); guide('marks'); };
  $('night').onclick = () => { night = !night; try { localStorage.setItem(KEY, night ? 'dark' : 'light'); } catch {} paint(); };
  $('borrow').onclick = () => { if (!opened) return; if ($('lib').hidden) { openLibrary(); track('library_open', { book_title: opened.o.userData.b.t }); } else closeLibrary(); };
  $('borrow').hidden = EN;                               // 한국 도서관 검색이라 한국어판에만 둔다
  if (EN) $('buy').textContent = 'Book info (Yes24, Korean)';
  $('mark').onclick = () => {
    if (!opened) return;
    const t = opened.o.userData.b.t; marks.has(t) ? marks.delete(t) : marks.add(t);
    store.set('favorbook-store-marks', [...marks]); paintMark();
  };
  $('page').addEventListener('click', () => { track('reading_list_click', { star: shelfHere()?.full }); keepPlace(); });
  $('buy').addEventListener('click', () => opened && track('yes24_click', { book_title: opened.o.userData.b.t }));
  $('sheet').addEventListener('click', e => { if (e.target.closest('.from a')) keepPlace(); });
  $('stamps').onclick = () => guide('book'); $('shot').onclick = () => guide('shot');
  $('guest').onclick = $('lens').onclick = openFind;
  $('unfind').onclick = () => { closeFind(); $('lens').focus(); };
  $('find').onblur = () => { if (!$('find').value) setTimeout(() => { if (document.activeElement !== $('find') && !$('find').value) document.querySelector('header').classList.remove('finding'); }, 150); };
  $('find').oninput = search;
  $('find').onfocus = () => { people().catch(() => {}); search(); };
  $('search').onsubmit = async e => {                  // 엔터는 맨 위 결과로
    e.preventDefault(); await search();
    if (panel === 'find') $('guide').querySelector('button')?.click();
  };
  $('guide').onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (panel === 'find') closeFind();
    if (b.dataset.k) stamp(b.dataset.k);
    if (b.dataset.shot) sendShot(b.dataset.shot);
    if (b.dataset.go) { closeGuide(); go(+b.dataset.go); }
    if (b.dataset.e) fetchBook(every[+b.dataset.e]);
    if (b.dataset.group) { track('bring_group', { group: b.dataset.group }); bringGroup(b.dataset.group); }
    if (b.dataset.who) { track('bring_shelf', { star: b.dataset.who }); bringStar(b.dataset.who, b.dataset.t); }
  };
  $('sheet').addEventListener('click', e => {
    const b = e.target.closest('[data-star]'); if (!b) return;
    const t = opened.o.userData.b.t, who = b.dataset.star;
    closeBook(); whenFree(() => bringStar(who, t));
  });
  const list = $('list');
  list.onclick = e => { const b = e.target.closest('button'); if (b) openBook((at ? bays[at - 1] : stack).books[+b.dataset.i]); };
  list.addEventListener('focusin', e => {
    const o = (at ? bays[at - 1] : stack).books[+e.target.dataset.i];
    o.updateWorldMatrix(true, false); tp.setFromMatrixPosition(o.matrixWorld).project(camera);
    hold(o, (tp.x + 1) / 2 * innerWidth, (1 - tp.y) / 2 * innerHeight);
  });
  list.addEventListener('focusout', drop);
  addEventListener('resize', size);
}
function whenFree(f) { const w = () => opened ? requestAnimationFrame(w) : f(); w(); }

/* ── 문 열기 ── */
async function start() {
  const bar = p => $('load').style.setProperty('--p', p + '%');
  DB = await getJSON(HERE + 'books.json');
  if (EN) {                                            // 영어 제목·소개를 덧씌운다
    const en = await getJSON(HERE + 'books-en.json');
    Object.assign(names, en.names);
    DB.books.forEach((b, i) => { [b.te, b.ae, b.be] = en.books[i]; });
    DB.shelves.forEach((s, i) => Object.assign(s, split(nm(s.full)), { notes: Object.fromEntries(Object.entries(en.notes[i]).map(([id, k]) => [id, { k }])) }));
  }
  bar(30);
  await Promise.all(['500 20px "KoPubWorld Batang"', '700 20px "KoPubWorld Batang"', '500 20px "KoPubWorld Dotum"', '700 20px "KoPubWorld Dotum"', '700 20px "Space Grotesk"']
    .map(f => document.fonts.load(f, '최애의 책방 A').catch(() => {}))); bar(55);
  buildRoom(); buildTable(); table.add(stack.g);
  picks = [...DB.shelves];
  const first = await soon(dealAhead(), 9000);
  if (first) { DB.shelves = first; ahead = null; }
  bar(70);
  onPicks = !first;
  DB.shelves.forEach(buildBay); scene.add(outside);
  stops.push(tr('가장 많이 읽은 책', 'Most read books'), ...DB.shelves.map(s => shelfOf(s.name)), tr('창가 자리', 'Window seat'));
  index(); size(); paint(); fillTable(); bays.forEach(fillBay); gestures(); paintMark();
  go(0, true);
  let n = 0; const all = [...rowMat.values()].map(m => m.ready.then(() => bar(70 + 30 * ++n / rowMat.size)));
  await Promise.race([Promise.all(all), new Promise(r => setTimeout(r, 6000))]);
  liveWeather();
  requestAnimationFrame(frame);
  $('load').classList.add('off');
  house = [...DB.shelves];
  if (first) dealAhead();                              // 늦어진 첫 묶음은 다음 책장으로 쓴다
  const asked = new URLSearchParams(location.search), star = asked.get('star'), group = asked.get('group');
  if (star || group) (async () => {
    // 그룹 주소로 들어왔으면 멤버를 먼저 꽂고, 보던 책장이 있으면 그 앞으로 간다
    if (group) {
      const g = [...(await groups()).values()].find(g => g.words.has(plain(group)));
      if (g) await bringGroup(g.key, star ? Math.max(0, Math.floor(g.members.indexOf(star) / bays.length)) : 0);
    }
    if (star && (await people()).celebs[star]) { await bringStar(star); const u = new URL(location); if (group) { u.searchParams.set('group', group); history.replaceState(null, '', u); } }
  })().catch(e => console.error(e));
  if (!still) { now.p.add(new T.Vector3(.5, .5, 1.6)); const v = view(0); fly = { p: now.p.clone(), t: now.t.clone(), v, k: 0, s: 1.8 }; }
}
start().catch(e => {
  console.error(e);
  $('load').querySelector('span').textContent = tr('이 브라우저에서는 책방을 열 수 없어요. 3D(WebGL)를 지원하는 브라우저로 열어 주세요.', 'The bookstore cannot open here. Please try a browser that supports 3D (WebGL).');
});
