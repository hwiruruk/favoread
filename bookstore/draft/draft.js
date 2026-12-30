// 최애의 책방 새 시안: 책을 팔지 않는 책방. 초록 종이 서가 사이를 걸어 창가 열람 책상까지 간다.
// 책 정보와 표지는 지금 책방의 books.json, img/ 를 같이 쓰고, 도서관은 tools/build_bookstore_draft.py 가 만든 extra.json 을 읽는다.
import * as T from './vendor/three-0.188.min.js';

const $ = id => document.getElementById(id), BASE = document.documentElement.dataset.base;
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};
const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
const json = async u => { const r = await fetch(u); if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); };
const image = src => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
const cached = fn => { const m = new Map(); return k => m.get(k) ?? (m.set(k, fn(k)), m.get(k)); };
const pic = cached(name => image(`${BASE}img/${name}.webp`));
const two = n => String(n).padStart(2, '0');

/* ── 장면과 빛 ── */
const renderer = new T.WebGLRenderer({ canvas: $('room'), antialias: true });
renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap; renderer.shadowMap.autoUpdate = false;
const scene = new T.Scene(), camera = new T.PerspectiveCamera(45, 1, .05, 60);
const hemi = new T.HemisphereLight(), sun = new T.DirectionalLight();
sun.position.set(1.1, 9, 1); sun.target.position.set(0, 0, -3); sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0005; sun.shadow.normalBias = .015; sun.shadow.radius = 5;
Object.assign(sun.shadow.camera, { left: -3, right: 3, top: 7.5, bottom: -7.5, near: 2, far: 14 });
scene.add(hemi, sun, sun.target);
const lamps = [[0, 2.9, 1.2, 5], [0, 2.9, -2.2, 6], [0, 2.9, -5.2, 5], [.78, 1.32, -7.45, 2.2]].map(([x, y, z, k]) => {
  const l = new T.PointLight('#ffd08a', 0, 7, 1.6); l.position.set(x, y, z); l.userData.k = k; scene.add(l); return l;
});
const paint = cached(c => new T.MeshLambertMaterial({ color: c }));
const GREEN = '#28594a', EDGE = '#5d8a76', INSIDE = '#efe5cd', PAPER = '#f6efdf', FLOOR = '#dccfb6', YELLOW = '#fde047', WOOD = '#d9bd8c';
const cube = new T.BoxGeometry(1, 1, 1);
function block(parent, c, w, h, d, x, y, z, cast = true) {
  const m = new T.Mesh(cube, typeof c === 'string' ? paint(c) : c);
  m.scale.set(w, h, d); m.position.set(x, y, z); m.castShadow = cast; m.receiveShadow = true; parent.add(m); return m;
}
function letters(g, s, x, y, size, color, max = 1e9, font = '700', face = '"KoPubWorld Batang",serif') {
  g.fillStyle = color; g.font = `${font} ${size}px ${face}`;
  const w = g.measureText(s).width; if (w > max) g.font = `${font} ${size * max / w}px ${face}`;
  g.fillText(s, x, y);
}
function board(parent, w, h, draw) {
  const c = document.createElement('canvas'); c.width = w * 640; c.height = h * 640;
  const g = c.getContext('2d'); g.textAlign = 'center'; g.textBaseline = 'middle'; draw(g, c.width, c.height);
  const map = new T.CanvasTexture(c); map.colorSpace = T.SRGBColorSpace; map.anisotropy = 8;
  const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshLambertMaterial({ map })); m.receiveShadow = true; parent.add(m); return m;
}

/* ── 방: 긴 길과 끝의 둥근 창 ── */
const HALF = 1.6, WALL = HALF + .38, BACK = -9.4, STEP = 1.62;
function buildRoom() {
  block(scene, FLOOR, WALL * 2, .1, 17, 0, -.05, -1.2, false);
  block(scene, '#e4d8bf', 1.5, .006, 7.2, 0, .003, -2.2, false);                     // 가운데 깔린 긴 종이
  for (const s of [-1, 1]) block(scene, PAPER, .1, 3.6, 17, s * (WALL + .05), 1.8, -1.2, false);
  block(scene, '#faf5e9', WALL * 2, .1, 17, 0, 3.65, -1.2, false);
  for (let z = 1.2; z > BACK; z -= 2.1) block(scene, '#eee3cc', WALL * 2, .16, .2, 0, 3.52, z, false);
  const s = new T.Shape([[-WALL, 0], [WALL, 0], [WALL, 3.7], [-WALL, 3.7]].map(p => new T.Vector2(...p)));
  const hole = new T.Path(); hole.moveTo(-1.45, .82); hole.lineTo(1.45, .82); hole.lineTo(1.45, 1.75); hole.absarc(0, 1.75, 1.45, 0, Math.PI, false); hole.lineTo(-1.45, .82);
  s.holes.push(hole);
  const wall = new T.Mesh(new T.ExtrudeGeometry(s, { depth: .22, bevelEnabled: false, curveSegments: 40 }), paint(PAPER));
  wall.position.z = BACK; wall.receiveShadow = true; scene.add(wall);
  block(scene, EDGE, .05, 2.42, .06, 0, 2.0, BACK + .1, false); block(scene, EDGE, 2.9, .05, .06, 0, 1.75, BACK + .1, false);
  block(scene, WOOD, 3.1, .05, .34, 0, .8, BACK + .28);
}

/* ── 서가 ── */
const ROWS = [.36, .88, 1.4], TOP = 1.92, bays = [];
function buildBay(i, title, sub) {
  const left = i % 2 === 0, z = -Math.floor(i / 2) * STEP, g = new T.Group();
  g.position.set(left ? -HALF : HALF, 0, z); g.rotation.y = left ? Math.PI / 2 : -Math.PI / 2; scene.add(g);
  block(g, INSIDE, 1.5, TOP, .02, 0, TOP / 2, -.34);
  for (const x of [-.765, .765]) { block(g, GREEN, .05, TOP + .3, .36, x, (TOP + .3) / 2, -.18); block(g, EDGE, .05, TOP + .3, .006, x, (TOP + .3) / 2, .003, false); }
  for (const y of [...ROWS, TOP]) { block(g, GREEN, 1.48, .035, .34, 0, y - .0175, -.18); block(g, EDGE, 1.48, .035, .006, 0, y - .0175, -.006, false); }
  block(g, GREEN, 1.48, .325, .3, 0, .1625, -.19);
  block(g, GREEN, 1.58, .3, .03, 0, TOP + .15, .0);
  board(g, 1.3, .22, (c, w, h) => { c.fillStyle = '#fffaf0'; c.fillRect(0, 0, w, h); c.fillStyle = YELLOW; c.fillRect(0, 0, h, h);
    letters(c, i + 1, h / 2, h * .54, h * .66, '#1d2b25'); letters(c, title, h + (w - h) / 2, h * .4, h * .44, '#1d2b25', w * .74); letters(c, sub, h + (w - h) / 2, h * .8, h * .22, '#59655e', w * .74, '500', '"KoPubWorld Dotum",sans-serif'); }).position.set(0, TOP + .15, .017);
  // 길 쪽으로 내민 서가 번호표. 입구에서도 누구의 책장인지 읽힌다
  const blade = new T.Group(); blade.position.set((left ? -1 : 1) * .74, 2.4, .3); blade.rotation.y = left ? -Math.PI / 2 : Math.PI / 2; g.add(blade);
  block(blade, YELLOW, .6, .26, .02, 0, 0, 0);
  const short = title.replace(/의 책장$|만 고른 책$/, '');
  board(blade, .6, .26, (c, w, h) => { c.fillStyle = YELLOW; c.fillRect(0, 0, w, h); letters(c, `${i + 1}`, w * .16, h * .53, h * .56, '#1d2b25'); c.fillRect(w * .3, h * .2, 3, h * .6); letters(c, short, w * .65, h * .53, h * .4, '#1d2b25', w * .6); }).position.z = .012;
  const bay = { i, g, left, z, title, sub, page: 0, shelf: new T.Group(), books: [] }; g.add(bay.shelf); bays.push(bay); return bay;
}
function buildBoard() {                                 // 오른쪽 마지막 자리: 책방 소개판
  const g = new T.Group(); g.position.set(WALL - .02, 0, -3 * STEP); g.rotation.y = -Math.PI / 2; scene.add(g);
  block(g, GREEN, 1.3, 1.5, .04, 0, 1.5, .02);
  board(g, 1.18, 1.38, (c, w, h) => { c.fillStyle = '#fffaf0'; c.fillRect(0, 0, w, h);
    letters(c, '계산대는', w / 2, h * .2, 92, '#1d2b25'); letters(c, '없어요', w / 2, h * .32, 92, '#1d2b25');
    ['마음에 드는 책은', '우리 동네 도서관에서', '찾아보세요'].forEach((t, k) => letters(c, t, w / 2, h * (.53 + k * .1), 46, '#3d4b44', w * .9, '500', '"KoPubWorld Dotum",sans-serif'));
    c.fillStyle = YELLOW; c.fillRect(w * .3, h * .85, w * .4, 14); }).position.set(0, 1.5, .042);
}

/* ── 책 ── */
let DB, EXTRA, WHERE;                                   // WHERE: 책 번호 → 표지가 든 그림과 자리
const page = new T.Color('#f3ead4');
const spines = cached(id => {                           // 책등 한 줄. 책등 사진이 없으면 표지 색 위에 제목을 적는다
  const m = new T.MeshLambertMaterial({ color: '#ddd3bd' }), row = SHEETS.get(id);
  pic('s' + two(id)).then(img => {
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0); g.textBaseline = 'middle';
    row.forEach((n, j) => { const b = DB.books[n]; if (b.s) return;
      const v = [1, 3, 5].map(k => parseInt(b.c.slice(k, k + 2), 16));
      g.save(); g.translate(j * 56 + 28, 50); g.scale(56 / b.k / (760 / b.h), 1); g.rotate(Math.PI / 2);
      letters(g, b.t, 0, 0, 34, v[0] * .3 + v[1] * .59 + v[2] * .11 > 140 ? '#1a1a1a' : '#fbfaf6', 640); g.restore(); });
    m.map = new T.CanvasTexture(c); m.map.colorSpace = T.SRGBColorSpace; m.map.anisotropy = 8; m.color.set('#fff'); m.needsUpdate = true; dirty = true;
  }).catch(() => {});
  return m;
});
async function coverCanvas(id) {
  const { sheet, j } = WHERE.get(id), img = await pic('c' + two(sheet.id)), c = document.createElement('canvas'); c.width = 275; c.height = 400;
  c.getContext('2d').drawImage(img, j % sheet.cols * 275, Math.floor(j / sheet.cols) * 400, 275, 400, 0, 0, 275, 400); return c;
}
const covers = cached(id => { const m = new T.MeshLambertMaterial({ color: DB.books[id].c });
  coverCanvas(id).then(c => { m.map = new T.CanvasTexture(c); m.map.colorSpace = T.SRGBColorSpace; m.map.anisotropy = 8; m.color.set('#fff'); m.needsUpdate = true; dirty = true; }).catch(() => {}); return m; });
const SHEETS = new Map(), pages = new T.MeshLambertMaterial({ color: page });
// 표지가 +z 를 보는 책(face)과 책등이 +z 를 보는 책
function makeBook(id, face) {
  const b = DB.books[id], { sheet, j } = WHERE.get(id), side = paint(b.c), g = new T.BoxGeometry(face ? b.w : b.k, b.h, face ? b.k : b.w);
  if (!face) { const uv = g.attributes.uv; for (let v = 16; v < 20; v++) uv.setX(v, (j + .04 + uv.getX(v) * .92) / sheet.n); }
  const o = new T.Mesh(g, face ? [pages, side, pages, pages, covers(id), side] : [side, side, pages, pages, spines(sheet.id), pages]);
  o.castShadow = o.receiveShadow = true; o.userData = { id, face, k: 0, to: 0, out: new T.Vector3(0, 0, .13) };
  const w = face ? .085 : b.k, t = new T.Mesh(cube, paint(YELLOW));     // 우리 동네 도서관에 있다는 노란 띠
  t.scale.set(w + .002, face ? .11 : .05, .004); t.position.set(face ? b.w / 2 - .06 : 0, face ? -b.h / 2 + .055 : -b.h / 2 + .055, (face ? b.k : b.w) / 2 + .002);
  t.visible = false; o.add(t); o.userData.tag = t; return o;
}
const put = (o, x, y, z) => { o.position.set(x, y, z); o.userData.at = o.position.clone(); };
function fill(bay) {
  bay.shelf.children.slice().forEach(o => { bay.shelf.remove(o); o.geometry.dispose(); }); bay.books = [];
  bay.rows[bay.page].forEach((row, r) => row.forEach(([id, x, face]) => {
    const b = DB.books[id], o = makeBook(id, face); put(o, x, ROWS[r] + b.h / 2, face ? -.05 - b.k / 2 : -.03 - b.w / 2 - id * 7 % 5 * .003);
    bay.shelf.add(o); bay.books.push(o);
  }));
  tag(); shade();
}
const desk = { books: [] }, sill = {};
function buildDesk() {
  const g = new T.Group(); g.position.set(0, 0, -7.35); scene.add(g);
  block(g, WOOD, 2.5, .06, 1.05, 0, .75, 0); for (const x of [-1.1, 1.1]) block(g, GREEN, .07, .72, .9, x, .36, 0);
  DB.table[0].b.forEach((id, j) => {                    // 많이 읽은 책 여섯 권을 한 권씩 펼쳐 놓듯 눕힌다
    const b = DB.books[id], o = makeBook(id, 1), h = new T.Group(); h.position.set(-.82 + (j % 3) * .47, .78 + b.k / 2, j < 3 ? -.25 : .25); h.rotation.set(-Math.PI / 2, 0, (id * 13 % 7 - 3) * .025);
    h.add(o); put(o, 0, 0, 0); g.add(h); desk.books.push(o);
  });
  // 책상 등
  const x = .86; block(g, GREEN, .24, .025, .16, x, .79, -.1); block(g, YELLOW, .018, .4, .018, x, 1, -.1);
  const shade = new T.Mesh(new T.CylinderGeometry(.1, .1, .42, 24, 1, false, 0, Math.PI), new T.MeshLambertMaterial({ color: GREEN, side: T.DoubleSide }));
  shade.rotation.set(0, 0, Math.PI / 2); shade.position.set(x, 1.2, -.1); shade.castShadow = true; g.add(shade);
  bulb.position.set(x, 1.2, -.1); g.add(bulb);
  for (const s of [-.5, .5]) { block(g, GREEN, .42, .05, .38, s, .46, .82); for (const a of [-.17, .17]) block(g, GREEN, .04, .44, .34, s + a, .22, .82); }
}
const bulb = new T.Mesh(new T.CylinderGeometry(.035, .035, .34, 16), new T.MeshBasicMaterial({ color: '#fff6d8' })); bulb.rotation.z = Math.PI / 2;

/* ── 창밖의 서울 ── */
const SEASON = { spring: '봄', summer: '여름', autumn: '가을', winter: '겨울' }, WEATHER = { clear: '맑음', cloud: '흐림', rain: '비', snow: '눈' };
const seoul = () => { const p = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Seoul', month: 'numeric', hour: 'numeric', hourCycle: 'h23' }).formatToParts(new Date()), n = t => +p.find(x => x.type === t).value; return { month: n('month'), hour: n('hour') }; };
const clock = seoul(); let live = null, picked = {}, night = clock.hour < 7 || clock.hour >= 18, chose = false;
const sky = () => { const season = picked.season ?? ['winter', 'spring', 'summer', 'autumn'][Math.floor(clock.month % 12 / 3)], w = picked.weather ?? live ?? 'clear'; return { season, weather: w === 'snow' && season !== 'winter' ? 'cloud' : w }; };
// 편집자가 날씨마다 창가에 둘 책 (시안에서는 예시로 골랐다)
const PICK = { clear: '바깥은 여름', cloud: '모순', rain: '노르웨이의 숲', snow: '데미안' };
const view = new T.Group(); let drops = null;
function buildView() {
  view.traverse(o => { if (o.isMesh || o.isPoints || o.isLineSegments) { o.geometry !== cube && o.geometry.dispose(); o.material.dispose(); } }); view.clear();
  const { season, weather } = sky(), dull = weather !== 'clear';
  const C = night ? { sky: dull ? '#2b3a48' : '#1c3047', far: '#2c4454', mid: '#243b43', town: '#38505a', roof: '#1b2b31', lit: '#ffd76e', ground: '#22373a' }
    : { sky: dull ? '#c9d3d3' : { spring: '#bfe0ea', summer: '#8fcdea', autumn: '#bcdcea', winter: '#cfe4ec' }[season], far: dull ? '#aebdbd' : '#9fc3c4', mid: { spring: '#8db58a', summer: '#5f9a6b', autumn: '#c98d4f', winter: '#a9bcb6' }[season], town: '#f3e8d6', roof: '#5b6b70', lit: '#b9cfd3', ground: { spring: '#c4d59b', summer: '#9dc27f', autumn: '#e0c083', winter: '#f3f3ec' }[season] };
  scene.background = new T.Color(C.sky);
  const flat = (c, geo, x, y, z) => { const m = new T.Mesh(geo, new T.MeshBasicMaterial({ color: c })); m.position.set(x, y, z); view.add(m); return m; };
  const box = (c, w, h, x, y, z) => flat(c, new T.PlaneGeometry(w, h), x, y, z);
  const hill = (c, pts, z) => { const s = new T.Shape(); s.moveTo(-18, -3); s.lineTo(-18, pts[0][1]); s.splineThru(pts.map(p => new T.Vector2(...p))); s.lineTo(18, -3); flat(c, new T.ShapeGeometry(s, 24), 0, 0, z); };
  if (!dull) flat(night ? '#fff0b8' : YELLOW, new T.CircleGeometry(.42, 40), 1.75, 4.1, -21);
  if (dull) for (const [x, y, w] of [[-2.6, 4.2, 3], [1.6, 4.5, 3.6], [4.6, 3.8, 2.6], [-6, 3.7, 3]]) { const s = new T.Shape(); s.moveTo(-w / 2, 0); s.absarc(-w / 4, .1, w / 5, Math.PI, 0, true); s.absarc(w / 6, .1, w / 4.2, Math.PI, 0, true); s.lineTo(w / 2, 0); flat(night ? '#465866' : '#eef0ea', new T.ShapeGeometry(s, 20), x, y, -20.5); }
  hill(C.far, [[-18, 1.4], [-9, 2.5], [-6, 1.9], [-3.2, 3.1], [-1.4, 2.3], [2, 2.6], [6, 1.9], [10, 2.8], [18, 1.5]], -20);
  hill(C.mid, [[-18, .4], [-6, .6], [-2.6, 1.6], [-1.1, 2.15], [.6, 1.6], [4, .7], [18, .5]], -18);
  // 남산 위의 탑
  for (const [w, h, y] of [[.1, 1, 2.5], [.34, .2, 3.02], [.22, .12, 3.18], [.04, .75, 3.6]]) box(night ? '#e8e0c8' : '#fffaf0', w, h, -1.1, y, -17.9);
  [[-6.4, 1.6, 1.2], [-4.9, 1.1, 1.5], [-3.2, 1.7, 1], [2, 1.5, 1.3], [3.6, 2.1, 1.1], [5, 1.4, 1.5], [6.8, 1.9, 1.2]].forEach(([x, h, w], i) => {
    box(C.town, w, h + 1, x, (h + 1) / 2 - .6, -16.5);
    for (let y = .3; y < h; y += .34) for (let k = -1; k < 2; k++) if (!night || (i * 5 + k * 3 + y * 10 | 0) % 3) box(C.lit, .15, .17, x + k * w * .29, y, -16.45);
  });
  for (const x of [-4.4, -1.7, 1, 3.8]) {               // 앞줄의 한옥 지붕
    box(night ? '#4b5b5e' : '#fff6e4', 2, .8, x, .4, -14.6); box(night ? '#ffd76e' : '#c7a573', .5, .42, x - .3, .4, -14.55); box(night ? '#ffd76e' : '#c7a573', .3, .3, x + .5, .46, -14.55);
    const s = new T.Shape(); s.moveTo(-1.35, .06); s.quadraticCurveTo(-.95, -.04, -.8, .42); s.lineTo(.8, .42); s.quadraticCurveTo(.95, -.04, 1.35, .06); s.quadraticCurveTo(0, -.18, -1.35, .06);
    flat(season === 'winter' && weather === 'snow' ? '#ffffff' : C.roof, new T.ShapeGeometry(s, 20), x, .85, -14.5);
  }
  box(C.ground, 30, 3, 0, -1.4, -14);
  const leaf = { spring: '#f6bccb', summer: '#5d9c62', autumn: '#e78b3b', winter: null }[season];
  for (const [x, k] of [[-3.1, 1.15], [2.6, 1], [5.6, 1.2]]) {
    box(night ? '#2c2a26' : '#7a5f49', .1 * k, 1.5 * k, x, .7 * k, -12.6);
    if (leaf) for (const [a, b, r] of [[0, 1.75, .55], [-.42, 1.4, .4], [.42, 1.42, .42]]) { const m = flat(leaf, new T.CircleGeometry(r * k, 32), x + a * k, b * k, -12.5 + a * .01); if (night) m.material.color.multiplyScalar(.45); if (b < 1.5) m.material.color.multiplyScalar(.93); }
    else for (const a of [-.6, -.25, .3, .65]) { const m = box(night ? '#2c2a26' : '#7a5f49', .045, .8 * k, x + a * .45, 1.5 * k, -12.58); m.rotation.z = -a; }
  }
  drops = null;
  const n = { snow: 260, rain: 260 }[weather]; if (!n) return;
  const rain = weather === 'rain', w = rain ? 6 : 3, list = Array.from({ length: n }, () => [Math.random() * 9 - 4.5, Math.random() * 5.5, -10 - Math.random() * 2.3]);
  const p = new Float32Array(list.flatMap(([x, y, z]) => rain ? [x, y, z, x + .02, y + .2, z] : [x, y, z])), g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(p, 3));
  const o = rain ? new T.LineSegments(g, new T.LineBasicMaterial({ color: night ? '#a9c1d1' : '#6b8896' })) : new T.Points(g, new T.PointsMaterial({ color: '#fff', size: .07 }));
  o.frustumCulled = false; view.add(o); drops = { p, g, w, v: rain ? 5 : .5 };
}
function mood() {                                       // 빛, 창밖, 창가의 책을 한 번에 맞춘다
  const { weather } = sky(), dull = weather !== 'clear'; buildView();
  hemi.color.set(night ? '#7f93b8' : '#fffdf6'); hemi.groundColor.set(night ? '#4e4436' : '#efe2c6'); hemi.intensity = night ? .75 : dull ? 2.9 : 2.75;
  sun.color.set(night ? '#93a9d8' : '#fff3d6'); sun.intensity = night ? .15 : dull ? .8 : 1.5;
  lamps.forEach(l => { l.intensity = night ? l.userData.k : 0; }); bulb.material.color.set(night ? '#ffe39a' : '#fff6d8');
  $('night').setAttribute('aria-pressed', night); $('night').textContent = night ? '낮으로' : '심야';
  if (sill.o) { sill.o.parent.remove(sill.o); sill.o.geometry.dispose(); }
  const id = DB.books.findIndex(b => b.t === PICK[weather]); sill.o = makeBook(id, 1); put(sill.o, .72, .825 + DB.books[id].h / 2, BACK + .34); sill.o.rotation.x = -.1; scene.add(sill.o);
  tag(); shade(); if (at === SILL) label();
}
async function weatherNow() {
  try { const r = await fetch('https://api.open-meteo.com/v1/forecast?latitude=37.57&longitude=126.98&current=weather_code,is_day', { signal: AbortSignal.timeout(5000) }), d = (await r.json()).current, c = d.weather_code;
    live = c < 3 ? 'clear' : c < 50 ? 'cloud' : c >= 71 && c <= 77 || c === 85 || c === 86 ? 'snow' : 'rain'; if (!chose) night = !d.is_day; mood(); } catch {}
}

/* ── 걷기 ── */
const DESK = 8, SILL = 9, NAMES = ['입구', '1', '2', '3', '4', '5', '6', '7', '책상', '창가'];
let at = 0, fly = null, dirty = true, opened = null; const pos = new T.Vector3(), aim = new T.Vector3();
function spot(n) {                                      // 서는 곳과 보는 곳, 화면에 다 들어와야 하는 너비와 높이
  const tall = innerWidth < 720 || innerHeight > innerWidth;
  if (!n) return { p: [0, 1.62, tall ? 7 : 4.3], t: [0, tall ? .9 : 1.12, -4], fov: tall ? 50 : 44 };
  if (n === DESK) return { p: [tall ? -.35 : -.15, 2.3, -6.25], t: [tall ? -.35 : -.15, tall ? .62 : .7, -7.3], w: 1.6, h: 1.5 };
  if (n === SILL) return { p: [0, 1.62, -6.75], t: [0, tall ? 1.3 : 1.42, BACK], w: tall ? 2.1 : 3, h: 2.3 };
  const b = bays[n - 1], s = b.left ? -1 : 1; return { p: [-s * 1.5, 1.28, b.z], t: [s * HALF, tall ? .86 : .98, b.z], w: 1.68, h: tall ? 2.5 : 2.75 };
}
function lens(s) {
  if (s.fov) return s.fov;
  const d = Math.hypot(...s.p.map((v, i) => v - s.t[i])); return Math.min(84, 2 * Math.atan(Math.max(s.h, s.w / camera.aspect) / 2 / d) * 180 / Math.PI);
}
function go(n, quick) {
  n = Math.max(0, Math.min(SILL, n)); if (n === at && !quick) return; shut(); at = n; const s = spot(n);
  fly = { k: quick || still ? 1 : 0, p0: pos.clone(), t0: aim.clone(), f0: camera.fov, p: new T.Vector3(...s.p), t: new T.Vector3(...s.t), f: lens(s) }; dirty = true; label();
}
const here = () => at === DESK ? desk.books : at === SILL ? [sill.o] : at ? bays[at - 1].books : [];
function label() {
  $('hello').hidden = at > 0; document.querySelector('.now').hidden = !at;
  $('rail').innerHTML = NAMES.map((t, i) => `<button type="button" data-n="${i}"${i === at ? ' aria-current="true"' : ''}${i > 0 && i < 8 ? ` aria-label="${i}번 ${esc(bays[i - 1].title)}"` : ''}>${t}</button>`).join('');
  const { season, weather } = sky(), b = bays[at - 1], more = $('more');
  const [t, s] = at === DESK ? ['최애들이 가장 많이 읽은 책', '가운데 책상에 여섯 권을 올려 두었어요'] : at === SILL ? [`${{ clear: '맑은', cloud: '흐린', rain: '비 오는', snow: '눈 오는' }[weather]} 서울, 창가에 둔 책 한 권`, `${SEASON[season]} · ${Object.keys(picked).length ? '골라 본 풍경' : live ? '서울의 지금 날씨' : '계절에 맞춘 풍경'}`] : b ? [b.title, b.sub] : ['', ''];
  $('where').innerHTML = `${esc(t)}<small>${esc(s)}</small>`;
  more.hidden = !(at === SILL || b?.rows.length > 1); more.textContent = at === SILL ? '풍경 고르기' : b ? `다른 책 ${b.page + 1}/${b.rows.length}` : '';
  $('books').innerHTML = here().map((o, i) => `<li><button type="button" data-b="${i}">${esc(DB.books[o.userData.id].t)}</button></li>`).join('');
}
function shade() { renderer.shadowMap.needsUpdate = true; dirty = true; }
function size() { camera.aspect = innerWidth / innerHeight; renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(innerWidth, innerHeight, false); if (bays.length) { go(at, true); } }
let last = 0; const moving = new Set();
function pull(o, on) { if (!o) return; o.userData.to = on; moving.add(o); }
function frame(ms) {
  requestAnimationFrame(frame); const dt = Math.min(.05, (ms - last) / 1000); last = ms;
  if (fly) { fly.k = Math.min(1, fly.k + dt / 1.1); const k = fly.k, e = k * k * (3 - 2 * k); pos.lerpVectors(fly.p0, fly.p, e); aim.lerpVectors(fly.t0, fly.t, e); camera.fov = fly.f0 + (fly.f - fly.f0) * e; if (k === 1) fly = null; dirty = true; }
  for (const o of moving) { const u = o.userData, d = u.to - u.k; u.k = still || Math.abs(d) < dt * 5 ? u.to : u.k + Math.sign(d) * dt * 5; o.position.copy(u.at).addScaledVector(u.out, u.k); if (u.k === u.to) moving.delete(o); shade(); }
  if (drops && !still && !document.hidden && (at === 0 || at >= DESK || fly)) { const { p, g, w, v } = drops; for (let i = 0; i < p.length; i += w) { const d = v * dt * (1 + i % 7 * .06) - (p[i + 1] < 0 ? 5.5 : 0); for (let k = 1; k < w; k += 3) p[i + k] -= d; } g.attributes.position.needsUpdate = true; dirty = true; }
  if (!dirty) return; dirty = false;
  camera.position.copy(pos); camera.updateProjectionMatrix(); camera.lookAt(aim);
  const side = opened && innerWidth > 720 ? 450 : 0, up = !$('sheet').hidden && innerWidth <= 720 ? innerHeight * .3 : 0;       // 종이가 가린 만큼 화면을 옆으로
  if (side || up) camera.setViewOffset(innerWidth, innerHeight, side / 2, up, innerWidth, innerHeight); else camera.clearViewOffset();
  renderer.render(scene, camera);
}

/* ── 우리 동네 도서관 ── */
const home = store.get('favorbook-store-town', { a: '', b: '' }), AREAS = '서울 경기 인천 강원 대전 세종 충북 충남 부산 대구 울산 경북 경남 광주 전북 전남 제주'.split(' ');
const settled = () => home.a && (home.b || home.a === '세종'), place = () => home.b && home.b !== '*' ? `${home.a} ${home.b}` : home.a;
const near = id => settled() ? EXTRA.have[id].map(i => EXTRA.libs[i]).filter(l => l[1] === home.a && (home.a === '세종' || home.b === '*' || l[2] === home.b)) : [];
function tag() { for (const o of [...bays.flatMap(b => b.books), ...desk.books, sill.o].filter(Boolean)) o.userData.tag.visible = near(o.userData.id).length > 0; $('town').textContent = settled() ? (home.b && home.b !== '*' ? home.b : home.a) : '우리 동네'; dirty = true; }
let back = null;                                        // 동네를 고른 뒤 돌아갈 책
function townSheet() {
  const names = home.a ? [...new Set(EXTRA.libs.filter(l => l[1] === home.a).map(l => l[2]))].sort((a, b) => a.localeCompare(b, 'ko')) : [];
  const chip = (k, v, t) => `<button type="button" data-${k}="${esc(v)}" aria-pressed="${home[k] === v}">${esc(t)}</button>`;
  show(`<h2>우리 동네를 골라 주세요</h2><p class="soft">그 동네 도서관에 있는 책에 노란 띠를 붙여 드려요. 고른 동네는 이 브라우저에만 남아요.</p>
    <h3>시·도</h3><div class="chips">${AREAS.map(a => chip('a', a, a)).join('')}</div>
    ${home.a && home.a !== '세종' ? `<h3>시·군·구</h3><div class="chips">${chip('b', '*', '전체')}${names.map(n => chip('b', n, n)).join('')}</div>` : ''}
    ${settled() ? `<p class="town">지금 책방에 꽂힌 책 ${count()}권이 ${esc(place())} 도서관에 있어요</p><button class="go" type="button" data-done>${back !== null ? '책으로 돌아가기' : '노란 띠 보러 가기'}</button>` : ''}`);
}
const count = () => new Set([...bays.flatMap(b => b.books), ...desk.books].map(o => o.userData.id).filter(id => near(id).length)).size;

/* ── 책 한 권: 소개, 독서 카드, 도서관 ── */
let slip = store.get('favorbook-draft-slip', []);
const yes = b => b.g ? `https://www.yes24.com/product/goods/${b.g}` : `https://www.yes24.com/product/search?query=${encodeURIComponent(b.t)}`;
const kolis = b => 'https://www.nl.go.kr/kolisnet/search/searchResultAllList.do?' + new URLSearchParams({ tab: 'ALL', keywordType1: 'title', keyword1: b.t.split(/\s*[:;]\s*/)[0] });
const libRow = l => `<li><span>${esc(l[0])}</span>${/^https?:/.test(l[3]) ? `<a href="${esc(l[3])}" target="_blank" rel="noopener" aria-label="${esc(l[0])} 홈페이지">홈페이지</a>` : ''}</li>`;
function bookSheet(o) {
  if (!o) return; const id = o.userData.id, b = DB.books[id], note = bays[at - 1]?.notes?.[id], libs = near(id), all = EXTRA.have[id].length;
  if (opened && opened !== o) pull(opened, 0); opened = o; pull(o, 1);
  const rest = b.n - b.r.length;
  show(`<div class="top"><canvas width="275" height="400" role="img" aria-label="표지"></canvas><div><h2>${esc(b.t)}</h2><p class="soft">${esc(b.a)}<br>${esc([b.p, b.d].filter(Boolean).join(' · '))}</p></div></div>
    ${b.b ? `<p>${esc(b.b)}</p>` : ''}${note ? `<p class="say">${esc(note.k)}${/^https?:/.test(note.u) ? ` <a href="${esc(note.u)}" target="_blank" rel="noopener">출처 보기</a>` : ''}</p>` : ''}
    <div class="slip"><strong><span>독서 카드</span><span>${b.n}명</span></strong><ul>${b.r.map(n => `<li>${esc(n)}</li>`).join('')}</ul><p>이 책을 읽은 최애${rest > 0 ? ` · 외 ${rest}명` : ''}</p></div>
    ${!settled() ? `<p>전국 공공도서관 <b>${all}곳</b>에 있어요.</p><button class="go" type="button" data-town>우리 동네 도서관에서 찾기</button>`
      : libs.length ? `<p class="town">${esc(place())} 도서관 ${libs.length}곳에 있어요</p><ul class="list">${libs.slice(0, 6).map(libRow).join('')}</ul>${libs.length > 6 ? `<details><summary>나머지 ${libs.length - 6}곳 보기</summary><ul class="list">${libs.slice(6).map(libRow).join('')}</ul></details>` : ''}`
        : `<p class="say"><b>${esc(place())} 도서관에서는 찾지 못했어요.</b><br>${all ? `전국 ${all}곳에는 있어요. ` : ''}도서관 홈페이지에서 희망도서로 신청할 수 있는지 확인해 보세요.</p>`}
    <div class="row" style="margin-top:14px"><button class="go two" type="button" data-slip="${id}">${slip.includes(b.t) ? '쪽지에서 빼기' : '도서관 가는 쪽지에 담기'}</button>${settled() ? '<button class="go two" type="button" data-town>동네 바꾸기</button>' : ''}</div>
    <p class="soft" style="margin-top:16px">국립중앙도서관 국가자료종합목록(KOLIS-NET)을 이용했어요. 다른 출판사의 책은 빠져 있을 수 있고, 지금 빌릴 수 있는지는 도서관 홈페이지에서 확인해 주세요.<br><a href="${esc(kolis(b))}" target="_blank" rel="noopener">국립중앙도서관에서 직접 찾기</a> · <a href="${esc(yes(b))}" target="_blank" rel="noopener">도서 정보(예스24)</a></p>`);
  const c = $('in').querySelector('canvas'); coverCanvas(id).then(i => c.getContext('2d').drawImage(i, 0, 0)).catch(() => {});
}

/* ── 도서관 가는 쪽지 ── */
const saved = () => slip.map(t => DB.books.findIndex(b => b.t === t)).filter(i => i >= 0);
function slipCount() { $('note').innerHTML = `쪽지<b>${saved().length}</b>`; }
function slipSheet() {
  const ids = saved(); if (!ids.length) return show('<h2>도서관 가는 쪽지</h2><p>아직 비어 있어요. 책을 열고 "도서관 가는 쪽지에 담기"를 누르면 여기에 모여요.</p>');
  const c = document.createElement('canvas'), g = c.getContext('2d'), W = 900; c.width = W; c.height = 300 + ids.length * 150; g.textBaseline = 'middle';
  const sans = '"KoPubWorld Dotum",sans-serif'; g.fillStyle = '#fffaf0'; g.fillRect(0, 0, W, c.height); g.fillStyle = YELLOW; g.fillRect(0, 0, W, 26);
  letters(g, '도서관 가는 쪽지', 60, 105, 52, '#1d2b25'); letters(g, settled() ? place() : '우리 동네를 고르면 도서관 이름도 적혀요', 60, 168, 28, '#59655e', 780, '500', sans);
  ids.forEach((id, i) => { const b = DB.books[id], y = 225 + i * 150, l = near(id); g.fillStyle = '#cfd6c8'; g.fillRect(60, y, W - 120, 2); g.strokeStyle = '#1f4a3d'; g.lineWidth = 4; g.strokeRect(62, y + 32, 32, 32);
    letters(g, b.t, 120, y + 48, 34, '#1d2b25', 710); letters(g, b.a, 120, y + 86, 24, '#59655e', 710, '500', sans); if (settled()) letters(g, l.length ? l[0][0] + (l.length > 1 ? ` 외 ${l.length - 1}곳` : '') : '동네 도서관에서는 찾지 못했어요', 120, y + 120, 25, '#1f4a3d', 710, '700', sans); });
  letters(g, '최애의 책방  favorbook.co.kr', 60, c.height - 38, 24, '#59655e', 780, '500', sans);
  show(`<h2>도서관 가는 쪽지</h2><p class="soft">그림을 길게 누르거나 마우스 오른쪽 단추로 저장해 도서관에 가져가세요.</p><img alt="도서관에서 찾을 책 ${ids.length}권: ${esc(ids.map(i => DB.books[i].t).join(', '))}" src="${c.toDataURL('image/png')}"><ul class="list">${ids.map(i => `<li><span>${esc(DB.books[i].t)}</span><button style="flex:none" type="button" data-drop="${i}">빼기</button></li>`).join('')}</ul>`);
}
function skySheet() {
  const s = sky(), chip = (k, v, t) => `<button type="button" data-${k}="${v}" aria-pressed="${s[k] === v}">${t}</button>`;
  show(`<h2>창밖 풍경</h2><p class="soft">그냥 두면 서울의 계절과 날씨, 해 지는 시간을 따라가요.</p><h3>계절</h3><div class="chips">${Object.entries(SEASON).map(([k, t]) => chip('season', k, t)).join('')}</div><h3>날씨</h3><div class="chips">${Object.entries(WEATHER).filter(([k]) => k !== 'snow' || s.season === 'winter').map(([k, t]) => chip('weather', k, t)).join('')}</div><button class="go two" type="button" data-live>지금 서울로 돌아가기</button><p class="soft">날씨마다 창가에 놓이는 책은 시안용 예시예요.</p>`);
}
function infoSheet() {
  show(`<h2>책방 안내</h2><p>이름은 책방이지만 계산대는 없어요 ㅎㅎ</p><p>한국의 독자들이 최애의 책을 가까운 도서관에서 만날 수 있도록, 책이 있는 전국 공공도서관을 알려 드려요.</p>
    <h3>서가</h3><ul class="list">${[...bays.map((b, i) => [i + 1, `${i + 1}. ${b.title}`, b.sub]), [DESK, '가운데 책상', '가장 많이 읽은 책'], [SILL, '창가', '오늘의 풍경과 책 한 권']].map(([n, t, s]) => `<li><button type="button" data-go="${n}">${esc(t)}<small>${esc(s)}</small></button></li>`).join('')}</ul>
    <dl><dt>노란 띠</dt><dd>우리 동네를 고르면 그 동네 도서관에 있는 책에 붙어요.</dd><dt>독서 카드</dt><dd>그 책을 읽은 최애들의 이름이에요. 도서관에서 빌린 기록은 아니에요.</dd><dt>도서관 정보</dt><dd>국립중앙도서관 국가자료종합목록(KOLIS-NET)을 이용했어요. 지금 빌릴 수 있는지는 도서관 홈페이지에서 확인해 주세요.</dd></dl>`);
}
let from = null;
function show(html) { const s = $('sheet'); if (s.hidden) from = document.activeElement; $('in').innerHTML = html; s.hidden = false; $('in').scrollTop = 0; document.querySelector('nav').hidden = innerWidth <= 720; s.focus({ preventScroll: true }); dirty = true; }
function shut() { if ($('sheet').hidden) return; $('sheet').hidden = true; document.querySelector('nav').hidden = false; pull(opened, 0); opened = null; back = null; dirty = true; from?.isConnected && from.focus({ preventScroll: true }); }

/* ── 손 ── */
const ray = new T.Raycaster(), dot = new T.Vector2();
function hit(e) { dot.set(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2); ray.setFromCamera(dot, camera); return ray.intersectObjects(here(), false)[0]?.object; }
function hitBay(e) { hit(e); const f = ray.intersectObjects(bays.map(b => b.g), true)[0]; let o = f?.object; while (o && !bays.some(b => b.g === o)) o = o.parent; return bays.findIndex(b => b.g === o) + 1; }
let down = null, over = null;
const room = $('room');
room.onpointerdown = e => { down = { x: e.clientX, y: e.clientY }; try { room.setPointerCapture(e.pointerId); } catch {} };
room.onpointerup = e => { if (!down) return; const dx = e.clientX - down.x, dy = e.clientY - down.y; down = null;
  if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy)) return go(at + (dx < 0 ? 1 : -1));
  if (Math.hypot(dx, dy) > 10) return;
  if (!at) { const n = hitBay(e); return go(n || 1); }
  const o = hit(e); o ? (back = null, bookSheet(o)) : shut(); };
room.onpointercancel = () => { down = null; };
room.onpointermove = e => { if (e.pointerType !== 'mouse' || down || !at) return; const o = hit(e); if (o === over) return; if (over && over !== opened) pull(over, 0); over = o; if (o && o !== opened) pull(o, .35); room.style.cursor = o ? 'pointer' : 'grab'; };
addEventListener('keydown', e => { if (e.key === 'Escape') shut(); if ($('sheet').contains(document.activeElement)) return; if (e.key === 'ArrowRight') go(at + 1); if (e.key === 'ArrowLeft') go(at - 1); });
$('rail').onclick = e => { const b = e.target.closest('[data-n]'); if (b) { go(+b.dataset.n); $('rail').querySelector('[aria-current]').focus({ preventScroll: true }); } };
$('books').onclick = e => { const b = e.target.closest('[data-b]'); if (b) bookSheet(here()[b.dataset.b]); };
$('enter').onclick = () => go(1); $('close').onclick = shut;
$('pick').onclick = $('town').onclick = () => { pull(opened, 0); opened = null; back = null; townSheet(); };
$('note').onclick = () => { pull(opened, 0); opened = null; slipSheet(); }; $('info').onclick = () => { pull(opened, 0); opened = null; infoSheet(); };
$('night').onclick = () => { night = !night; chose = true; mood(); };
$('more').onclick = () => { if (at === SILL) return skySheet(); const b = bays[at - 1]; shut(); over = null; b.page = (b.page + 1) % b.rows.length; fill(b); label(); };
$('in').onclick = e => {
  const b = e.target.closest('button'); if (!b) return; const d = b.dataset;
  if ('a' in d) { home.a = d.a; home.b = ''; store.set('favorbook-store-town', home); tag(); townSheet(); }
  else if ('b' in d) { home.b = d.b; store.set('favorbook-store-town', home); tag(); townSheet(); $('in').querySelector('[data-done]').scrollIntoView({ block: 'nearest' }); }
  else if ('town' in d) { back = opened; townSheet(); }
  else if ('done' in d) { const o = back; back = null; if (o) bookSheet(o); else { shut(); if (!at) go(1); } }
  else if ('slip' in d || 'drop' in d) { const t = DB.books[d.slip ?? d.drop].t; slip = slip.includes(t) ? slip.filter(x => x !== t) : [...slip, t]; store.set('favorbook-draft-slip', slip); slipCount(); if ('drop' in d) slipSheet(); else b.textContent = slip.includes(t) ? '쪽지에서 빼기' : '도서관 가는 쪽지에 담기'; }
  else if ('season' in d) { picked = { season: d.season, weather: d.season === 'winter' ? 'snow' : 'clear' }; mood(); skySheet(); }
  else if ('weather' in d) { picked = { ...sky(), weather: d.weather }; mood(); skySheet(); }
  else if ('live' in d) { picked = {}; mood(); skySheet(); }
  else if ('go' in d) { shut(); go(+d.go); }
};

/* ── 문 열기 ── */
const bar = n => $('load').style.setProperty('--p', n + '%');
try {
  [DB, EXTRA] = await Promise.all([json(BASE + 'books.json'), json('extra.json')]); bar(35);
  await Promise.all(['700 40px "KoPubWorld Batang"', '500 40px "KoPubWorld Dotum"', '700 40px "KoPubWorld Dotum"'].map(f => document.fonts.load(f, '최애의 책방').catch(() => {}))); bar(55);
  WHERE = new Map();
  for (const s of DB.shelves) for (const p of s.pages) for (const r of p) { const ids = r.b.map(x => x[0]); SHEETS.set(r.sheet.id, ids); ids.forEach((id, j) => WHERE.has(id) || WHERE.set(id, { sheet: r.sheet, j })); }
  for (const t of DB.table) { SHEETS.set(t.sheet.id, t.b); t.b.forEach((id, j) => WHERE.has(id) || WHERE.set(id, { sheet: t.sheet, j })); }
  buildRoom(); scene.add(view);
  DB.shelves.forEach((s, i) => { const b = buildBay(i, `${s.name}의 책장`, [s.group, `${s.count}권`].filter(Boolean).join(' · ')); b.notes = s.notes; b.rows = s.pages.map(p => p.map(r => r.b)); });
  const solo = buildBay(6, '한 사람만 고른 책', '최애 한 명의 책장에서만 만난 책'); solo.rows = [[0, 1, 2].map(r => EXTRA.solo.slice(r * 4, r * 4 + 4).map((id, k) => [id, (k - 1.5) * .35, 1]))];
  buildBoard(); buildDesk(); bays.forEach(fill); mood(); size(); slipCount(); addEventListener('resize', size); bar(75);
  await Promise.race([Promise.all([...new Set(bays.flatMap(b => b.books).filter(o => o.userData.face).map(o => 'c' + two(WHERE.get(o.userData.id).sheet.id)))].map(n => pic(n).catch(() => {}))), new Promise(ok => setTimeout(ok, 6000))]); bar(100);
  shade(); requestAnimationFrame(frame); $('load').style.opacity = 0; setTimeout(() => $('load').remove(), 500); weatherNow();
} catch (e) { console.error(e); $('load').querySelector('span').textContent = '책방을 열지 못했어요. 3D(WebGL)를 지원하는 브라우저에서 새로고침해 주세요.'; }
