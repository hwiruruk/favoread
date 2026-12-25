// 최애의 서점 — 스타별 책장을 걸어 다니며 책을 꺼내 보는 3D 서점 시안.
// 책 자리와 그림은 tools/build_bookstore.py 가 만든 books.json, img/ 에서 읽는다.
import * as T from './vendor/three-0.188.min.js';

const $ = id => document.getElementById(id);
const root = document.documentElement;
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
const PALETTE = {
  day:   { wall: '#fbfaf6', floor: '#f3f0e7', wood: '#ffffff', back: '#efece2', line: '#2a2925', table: '#ffffff', hemi: 2.62, sun: .95, lamp: 0 },
  night: { wall: '#1b1916', floor: '#151310', wood: '#2a2722', back: '#1f1c18', line: '#8d8676', table: '#2f2b25', hemi: 1, sun: 0, lamp: 1 },
};

/* ── 장면 ── */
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
const lamps = [[-2.2, 2.2, 1.7], [.9, 2.2, 1.7], [1.9, 2.2, 2.2], [-.1, 1.95, 3.9]].map(p => {
  const l = new T.PointLight('#ffdf9e', 0, 7, 1.6);
  l.position.set(...p); scene.add(l); return l;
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

/* 글자판. 밝게/어둡게가 바뀌면 다시 그린다 */
const signs = [];
function sign(parent, w, h, x, y, z, draw, transparent) {
  const c = document.createElement('canvas'), px = 560;
  c.width = w * px; c.height = h * px;
  const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
  const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ map: tex, transparent: !!transparent }));
  m.position.set(x, y, z); parent.add(m);
  signs.push(() => {
    const g = c.getContext('2d'), p = night
      ? { bg: '#131210', ink: '#f3f0e8', soft: '#b9b3a5' } : { bg: '#ffffff', ink: '#111111', soft: '#555555' };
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
const L = -4.1, R = 3.75, B = -.36, F = 9, H = 3.9;
const shop = new T.Group(); scene.add(shop);
function buildRoom() {
  slab(shop, mat.floor, R - L, .1, F - B, (L + R) / 2, -.05, (F + B) / 2, { cast: false });
  slab(shop, mat.wall, R - L, H, .1, (L + R) / 2, H / 2, B - .05, { cast: false });
  slab(shop, mat.wall, .1, H, F - B, R + .05, H / 2, (F + B) / 2, { cast: false });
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
  // 창밖 나무 (선화)
  const tree = [];
  let seed = 7; const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const branch = (y, z, a, len, n) => {
    const y2 = y + Math.cos(a) * len, z2 = z + Math.sin(a) * len;
    tree.push(L - 1.4, y, z, L - 1.4, y2, z2);
    if (n) for (const s of [-1, 1]) branch(y2, z2, a + s * (.25 + rnd() * .4), len * (.68 + rnd() * .16), n - 1);
    else for (let i = 0; i < 5; i++) { const b = rnd() * 6.3, r = .05 + rnd() * .06; tree.push(L - 1.4, y2, z2, L - 1.4, y2 + Math.cos(b) * r, z2 + Math.sin(b) * r); }
  };
  for (const z of [.4, 2.9, 5.2]) branch(-.2, z, (rnd() - .5) * .2, 1.25, 6);
  lines(shop, tree, new T.LineBasicMaterial({ color: '#9b9684', transparent: true, opacity: .6 }));
  // 벽 간판
  sign(shop, 2.6, .62, -.8, 3.32, B + .02, (g, w, h, p) => {
    const tw = text(g, '최애의 서점', w / 2 + .12, h / 2, .36, { weight: 500, color: p.ink });
    g.beginPath(); g.arc(w / 2 + .12 - tw / 2 - .17, h / 2, .075, 0, 7);
    g.fillStyle = '#fde047'; g.fill(); g.strokeStyle = p.ink; g.lineWidth = .007; g.stroke();
  }, true);
  // 매대 위 전등
  for (const x of [-.85, .65]) {
    const shade = new T.Mesh(new T.CylinderGeometry(.06, .24, .19, 28, 1), mat.yellow);
    shade.position.set(x, 2.62, 3.75); shop.add(shade);
    const e = new T.LineSegments(new T.EdgesGeometry(shade.geometry, 40), mat.line); e.position.copy(shade.position); shop.add(e);
    lines(shop, [x, 2.71, 3.75, x, 6, 3.75]);
  }
  // 창가 긴 의자와 노란 방석
  slab(shop, mat.wood, .5, .06, 1.7, L + .5, .43, 1.5);
  for (const z of [.8, 2.2]) slab(shop, mat.wood, .42, .4, .06, L + .5, .2, z);
  slab(shop, mat.yellow, .42, .06, .44, L + .5, .49, 1.15);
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
    text(g, '최애들이 가장 많이 읽은 책', w / 2, .105, .062, { color: p.ink });
    text(g, `스타 ${DB.stars}명의 책장에서 가장 자주 만난 18권`, w / 2, .19, .031, { font: '"KoPubWorld Dotum"', weight: 500, color: p.soft });
  });
}

/* ── 책장 ── */
const W = 1.46, D = .34, ROW = [.62, 1.17, 1.72], TOP = 2.27;
const bays = [];
function buildBay(s, i) {
  const g = new T.Group();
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
    text(c, `${s.name}의 책장`, w / 2, .1, .1, { color: p.ink, max: .86 });
    text(c, [s.group, `${s.count}권`].filter(Boolean).join('  ·  '), w / 2, .198, .044, { font: '"Space Grotesk"', weight: 700, color: p.soft, max: .86 });
  });
  const bay = { s, g, page: 0, books: [], shelf: new T.Group() };
  g.add(bay.shelf); bays.push(bay);
}

/* ── 책 ── */
let DB;
const image = src => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
const memo = fn => { const m = new Map(); return k => m.get(k) ?? (m.set(k, fn(k)), m.get(k)); };
const file = (k, n) => `img/${k}${String(n).padStart(2, '0')}.webp`;
const coverSheet = memo(n => image(file('c', n)));
const rowMat = new Map();
// 책등 한 줄을 그림 한 장으로. 책등 사진이 없는 책은 표지 색 위에 제목을 세로로 적는다
function spineMat(sheet, ids) {
  if (rowMat.has(sheet.id)) return rowMat.get(sheet.id);
  const m = new T.MeshLambertMaterial({ color: '#e8e4d8' });
  rowMat.set(sheet.id, m);
  m.ready = image(file('s', sheet.id)).then(img => {
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0);
    ids.forEach((id, j) => {
      const b = DB.books[id]; if (b.s) return;
      const [r, gg, bb] = [1, 3, 5].map(k => parseInt(b.c.slice(k, k + 2), 16));
      g.save(); g.translate(j * 56 + 28, 40); g.scale((56 / b.k) / (760 / b.h), 1); g.rotate(Math.PI / 2);
      g.fillStyle = r * .3 + gg * .59 + bb * .11 > 140 ? '#1a1a1a' : '#fbfaf6';
      g.font = '700 34px "KoPubWorld Batang",serif'; g.textBaseline = 'middle';
      let t = b.t; while (g.measureText(t).width > 650) t = t.replace(/…?$/, '').slice(0, -1) + '…';
      g.fillText(t, 0, 0); g.restore();
    });
    const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
    m.map = tex; m.color.set('#fff'); m.needsUpdate = true; dirty = true;
  }).catch(() => {});
  return m;
}
const coverMats = new Map();
function coverMat(id, sheet, j) {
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

/* ── 걷기 ── */
const stops = [];
let at = 0, fly = null, dragX = 0, look = { x: 0, y: 0, tx: 0, ty: 0 };
const now = { p: new T.Vector3(), t: new T.Vector3() };
function view(i) {
  const a = innerWidth / innerHeight, tan = Math.tan(camera.fov * Math.PI / 360);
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
  if (i) bays[i - 1].books.forEach(dress);
  label(); dirty = true;
}
function label() {
  const s = stops[at], pages = at ? bays[at - 1].s.pages.length : DB.table.length;
  const page = at ? bays[at - 1].page : stack.page;
  $('where').textContent = s;
  $('swap').hidden = pages < 2;
  $('swap').textContent = `${at ? '책 바꿔 꽂기' : '다른 책 보기'} ${page + 1}/${pages}`;
  const here = at ? bays[at - 1].books : stack.books;
  $('list').innerHTML = here.map((o, i) => `<li><button type="button" data-i="${i}">${esc(o.userData.b.t)}, ${esc(o.userData.b.a)}</button></li>`).join('');
}
function swap(page) {
  drop();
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
const mine = o => o && (o.userData.flat ? at === 0 : o.userData.bay === bays[at - 1]);
function hold(o, x, y) {
  if (hot !== o) {
    drop(); hot = o; o.userData.to = 1; moving.add(o); dress(o);
    $('tip').innerHTML = `${esc(o.userData.b.t)}<small>${esc(o.userData.b.a)}</small>`;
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
let opened = null;
const marks = new Set(store.get('favorbook-store-marks', []));
function openBook(o) {
  if (opened) return;
  const u = o.userData, b = u.b;
  o.updateWorldMatrix(true, false);
  const copy = new T.Mesh(o.geometry, o.material);
  o.matrixWorld.decompose(copy.position, copy.quaternion, copy.scale);
  drop(); dress(o).then(() => { copy.material = o.material; dirty = true; });
  palm.add(copy); o.visible = false; touch();
  opened = { o, copy, p: copy.position.clone(), q: copy.quaternion.clone(), k: 0, to: 1, spin: -.32, tilt: .04, focus: document.activeElement };
  const bay = u.bay?.s, note = bay?.notes[u.id];
  const others = b.r.filter(r => r !== bay?.full).slice(0, 10), more = b.n - others.length - (bay ? 1 : 0);
  $('sheet').firstElementChild.innerHTML = `
    <p class="from">${bay ? esc(bay.name) + '의 책장에서' : '최애들이 가장 많이 읽은 책'}</p>
    <h2 id="bt">${esc(b.t)}</h2>
    <p class="au">${esc(b.a)}</p>
    <p class="pub">${esc([b.p, b.d && b.d + '년', b.q && b.q + '쪽'].filter(Boolean).join(' · '))}</p>
    ${b.b ? `<h3>어떤 책인가요</h3><p class="tx">${esc(b.b)}</p>` : ''}
    ${note ? `<h3>${esc(withJosa(bay.name))} 이 책</h3><p class="tx">${esc(note.k)}</p>${/^https?:/.test(note.u) ? `<a class="src" href="${esc(note.u)}" target="_blank" rel="noopener">출처 보기</a>` : ''}` : ''}
    <h3>${b.n > 1 ? `이 책을 읽은 최애 ${b.n}명` : '이 책을 읽은 최애'}</h3>
    <div class="who">${bay ? `<span>${esc(bay.full)}</span>` : ''}${others.map(r => {
      const i = DB.shelves.findIndex(s => s.full === r);
      return i < 0 ? `<span>${esc(r)}</span>` : `<button type="button" data-star="${i}">${esc(r)}의 책장으로</button>`;
    }).join('')}${more > 0 ? `<span>외 ${more}명</span>` : ''}</div>`;
  $('sheet').firstElementChild.scrollTop = 0;
  $('buy').href = b.g ? `https://www.yes24.com/product/goods/${b.g}` : `https://www.yes24.com/product/search?domain=BOOK&query=${encodeURIComponent(b.t)}`;
  paintMark(); closeGuide();
  document.body.classList.add('open'); $('close').focus({ preventScroll: true });
}
function closeBook() {
  if (!opened || !opened.to) return;
  opened.to = 0; document.body.classList.remove('open');
  opened.focus?.focus?.({ preventScroll: true }); dirty = true;
}
function heldPose() {                                  // 화면 빈 곳 한가운데에 책을 든다
  const wide = innerWidth > 720, { b } = opened.o.userData;
  const panel = wide ? Math.min(420, innerWidth * .44) + 24 : 0;
  const cx = wide ? (innerWidth - panel) / innerWidth - 1 : 0, cy = wide ? 0 : .5;
  const tan = Math.tan(camera.fov * Math.PI / 360), a = innerWidth / innerHeight;
  const fh = wide ? .62 : .31, fw = wide ? .62 * (innerWidth - panel) / innerWidth : .6;
  const d = Math.max(b.h / (2 * tan * fh), b.w / (2 * tan * a * fw));
  const p = new T.Vector3(cx * d * tan * a, cy * d * tan, -d).applyMatrix4(camera.matrixWorld);
  const q = camera.quaternion.clone().multiply(new T.Quaternion().setFromEuler(new T.Euler(opened.tilt, opened.spin * -1, 0)))
    .multiply(new T.Quaternion().setFromEuler(new T.Euler(0, FACE, 0)));
  return { p, q };
}
function paintMark() {
  const on = opened && marks.has(opened.o.userData.b.t);
  $('mark').textContent = on ? '책갈피 빼기' : '책갈피 꽂기';
  $('marks').lastElementChild.textContent = marks.size;
}

/* ── 매장 안내 · 책갈피 ── */
let panel = '';
const every = [];                                      // 찾기용: 책 → 있는 곳
function index() {
  DB.table.forEach((p, page) => p.b.forEach(id => every.push({ id, stop: 0, page })));
  DB.shelves.forEach((s, i) => s.pages.forEach((p, page) => p.forEach(r => r.b.forEach(([id]) => every.push({ id, stop: i + 1, page })))));
}
function rows(found) {
  return found.map(e => `<li><button type="button" data-e="${every.indexOf(e)}">${esc(DB.books[e.id].t)}<small>${esc(e.stop ? DB.shelves[e.stop - 1].name + '의 책장' : '매대')}</small></button></li>`).join('');
}
const stopList = () => stops.map((s, i) => `<li><button type="button" data-go="${i}"${i === at ? ' aria-current="true"' : ''}>${esc(s)}<small>${i ? DB.shelves[i - 1].count + '권' : '18권'}</small></button></li>`).join('');
function guide(which) {
  if (panel === which) return closeGuide();
  panel = which; drop();
  $('guide').hidden = false;
  $('map').setAttribute('aria-expanded', which === 'map'); $('marks').setAttribute('aria-expanded', which === 'marks');
  if (which === 'map') {
    $('guide').innerHTML = `<h2>매장 안내</h2><input id="find" type="search" placeholder="책 제목, 작가 찾기" aria-label="책 제목, 작가 찾기" autocomplete="off"><ul>${stopList()}</ul>`;
    $('find').oninput = e => {
      const q = e.target.value.replace(/\s/g, '').toLowerCase();
      const hit = every.filter(x => { const b = DB.books[x.id]; return (b.t + '|' + b.a).replace(/\s/g, '').toLowerCase().includes(q); }).slice(0, 30);
      $('guide').querySelector('ul').innerHTML = !q ? stopList() : rows(hit) || '<li><p class="none">이 매장에는 아직 없는 책이에요.</p></li>';
    };
  } else {
    const list = [...marks].map(t => every.find(e => DB.books[e.id].t === t)).filter(Boolean);
    $('guide').innerHTML = `<h2>책갈피</h2>${list.length ? `<ul>${rows(list)}</ul>` : '<p class="none">마음에 드는 책을 열고 책갈피를 꽂아 보세요. 이 브라우저에 모아 둘게요.</p>'}`;
  }
}
function closeGuide() {
  panel = ''; $('guide').hidden = true;
  $('map').setAttribute('aria-expanded', false); $('marks').setAttribute('aria-expanded', false);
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
  $('night').textContent = night ? '밝게' : '어둡게';
  const p = PALETTE[night ? 'night' : 'day'];
  for (const k of ['wall', 'floor', 'wood', 'back', 'table', 'line']) mat[k].color.set(p[k]);
  mat.faint.color.set(p.line); scene.background = new T.Color(p.wall);
  mat.yellow.emissive.set(night ? '#a8862a' : '#000');
  hemi.intensity = p.hemi; sun.intensity = p.sun; lamps.forEach(l => { l.intensity = p.lamp * 6; });
  signs.forEach(f => f()); touch();
}
function size() {
  const a = innerWidth / innerHeight;
  camera.fov = a < .8 ? 54 : 40; camera.aspect = a; camera.updateProjectionMatrix();
  for (const r of [renderer, hand]) { r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.setSize(innerWidth, innerHeight, false); }
  if (stops.length) { const v = view(at); now.p.copy(v.p); now.t.copy(v.t); fly = null; }
  dirty = true;
}
const right = new T.Vector3(), tp = new T.Vector3(), tt = new T.Vector3();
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
      if (!opened.k) { opened.o.visible = true; palm.remove(opened.copy); opened = null; touch(); }
    }
  }
  if (!dirty) return;
  dirty = false;
  tp.copy(now.p); tt.copy(now.t);
  right.subVectors(tt, tp).cross(camera.up).normalize();
  tp.addScaledVector(right, look.x * .16 - dragX); tp.y += look.y * .08; tt.addScaledVector(right, -dragX);
  camera.position.copy(tp); camera.lookAt(tt); camera.updateMatrixWorld();
  renderer.render(scene, camera);
  if (opened) {
    const h = heldPose(), e = ease(opened.k);
    opened.copy.position.lerpVectors(opened.p, h.p, e);
    opened.copy.quaternion.slerpQuaternions(opened.q, h.q, e);
  }
  if (opened || !hand.idle) hand.render(palm, camera);
  hand.idle = !opened;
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
    room.classList.toggle('point', !!o || bayAt() > 0 && bayAt() !== at);
  });
  const up = e => {
    if (!down) return;
    const d = down; down = null;
    if (d.moved > 8) {
      const dx = e.clientX - d.x; now.p.addScaledVector(right, -dragX); now.t.addScaledVector(right, -dragX);
      return go(Math.abs(dx) > 45 && e.type === 'pointerup' ? at - Math.sign(dx) : at);
    }
    if (e.type !== 'pointerup' || opened) return;
    const o = pick(e.clientX, e.clientY);
    if (mine(o)) return openBook(o);
    if (o?.userData.flat) return go(0);
    const b = bayAt(); if (b && b !== at) go(b);
  };
  room.addEventListener('pointerup', up); room.addEventListener('pointercancel', up);
  room.addEventListener('pointerleave', drop);
  let wheel = 0;
  room.addEventListener('wheel', e => {
    e.preventDefault(); if (fly || opened || ms() - wheel < 700) return;
    const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    if (Math.abs(d) > 12) { wheel = ms(); go(at + Math.sign(d)); }
  }, { passive: false });
  const ms = () => performance.now();
  // 든 책은 끌어서 돌려 보고, 빈 곳을 누르면 내려놓는다
  const h = $('hand'); let turn = null;
  h.addEventListener('pointerdown', e => { turn = { x: e.clientX, y: e.clientY, s: opened?.spin, t: opened?.tilt, m: 0 }; h.setPointerCapture(e.pointerId); });
  h.addEventListener('pointermove', e => {
    if (!turn || !opened) return;
    const dx = e.clientX - turn.x, dy = e.clientY - turn.y; turn.m = Math.max(turn.m, Math.abs(dx), Math.abs(dy));
    opened.spin = turn.s - dx * .009; opened.tilt = clamp(turn.t + dy * .005, -.5, .5); dirty = true;
  });
  h.addEventListener('pointerup', e => {
    if (turn && turn.m < 6 && opened) {
      mouse.set(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2); ray.setFromCamera(mouse, camera);
      if (!ray.intersectObject(opened.copy).length) closeBook();
    }
    turn = null;
  });
  addEventListener('keydown', e => {
    if (e.key === 'Escape') return opened ? closeBook() : closeGuide();
    if (opened || e.target.matches('input')) return;
    if (e.key === 'ArrowLeft') go(at - 1); if (e.key === 'ArrowRight') go(at + 1);
  });
  $('prev').onclick = () => go(at - 1); $('next').onclick = () => go(at + 1);
  $('swap').onclick = () => swap();
  $('close').onclick = closeBook;
  $('map').onclick = () => { if (opened) closeBook(); guide('map'); };
  $('marks').onclick = () => { if (opened) closeBook(); guide('marks'); };
  $('night').onclick = () => { night = !night; try { localStorage.setItem(KEY, night ? 'dark' : 'light'); } catch {} paint(); };
  $('mark').onclick = () => {
    if (!opened) return;
    const t = opened.o.userData.b.t; marks.has(t) ? marks.delete(t) : marks.add(t);
    store.set('favorbook-store-marks', [...marks]); paintMark();
  };
  $('guide').onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.go) { closeGuide(); go(+b.dataset.go); }
    if (b.dataset.e) fetchBook(every[+b.dataset.e]);
  };
  $('sheet').addEventListener('click', e => {
    const b = e.target.closest('[data-star]'); if (!b) return;
    const id = opened.o.userData.id, stop = +b.dataset.star + 1;
    closeBook(); fetchWhenFree(every.find(x => x.id === id && x.stop === stop));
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
function fetchWhenFree(e) { const w = () => opened ? requestAnimationFrame(w) : fetchBook(e); w(); }

/* ── 문 열기 ── */
async function start() {
  const bar = p => $('load').style.setProperty('--p', p + '%');
  DB = await (await fetch('books.json')).json(); bar(30);
  await Promise.all(['500 20px "KoPubWorld Batang"', '700 20px "KoPubWorld Batang"', '500 20px "KoPubWorld Dotum"', '700 20px "KoPubWorld Dotum"', '700 20px "Space Grotesk"']
    .map(f => document.fonts.load(f, '최애의 서점 A').catch(() => {}))); bar(55);
  buildRoom(); buildTable(); table.add(stack.g);
  DB.shelves.forEach(buildBay);
  stops.push('가장 많이 읽은 책', ...DB.shelves.map(s => s.name + '의 책장'));
  index(); size(); paint(); fillTable(); bays.forEach(fillBay); gestures(); paintMark();
  go(0, true);
  let n = 0; const all = [...rowMat.values()].map(m => m.ready.then(() => bar(55 + 45 * ++n / rowMat.size)));
  await Promise.race([Promise.all(all), new Promise(r => setTimeout(r, 6000))]);
  requestAnimationFrame(frame);
  $('load').classList.add('off');
  if (!still) { now.p.add(new T.Vector3(.5, .5, 1.6)); const v = view(0); fly = { p: now.p.clone(), t: now.t.clone(), v, k: 0, s: 1.8 }; }
}
start().catch(e => {
  console.error(e);
  $('load').querySelector('span').textContent = '이 브라우저에서는 서점을 열 수 없어요. 3D(WebGL)를 지원하는 브라우저로 열어 주세요.';
});
