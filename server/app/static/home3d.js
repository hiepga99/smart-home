// Ban do 3D can PENTHOUSE (three.js): xoay/phong to bang chuot, bam vao thiet bi de xem trang thai va dieu khien.
// Trang thai that lay tu /api/state (ESP32 qua MQTT) va /api/console/overview (robo tro ly).
//
// Mat bang (met), camera nhin tu phia san thuong:
//   z -8..0  : Phong ngu master | Sanh vao (cua chinh) | Phong lam viec | Phong tam
//   z  0..8  : Phong khach (trai) + Bep & ban an (phai) - khong gian mo, kinh tran-san nhin ra san thuong
//   z  8..13 : San thuong go, ho boi, ghe tam nang, cay xanh, lan can kinh
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { RoomEnvironment } from "three/addons/RoomEnvironment.js";

const H = 3.0;            // chieu cao tran
const LOW = 0.45;         // tuong cat (phia camera) kieu nha bup be
const MID = 1.25;         // vach ngan phong ben trong
const T = 0.14;           // do day tuong

const DEVICES = {
  light: { name: "💡 Đèn chùm phòng khách", room: "Phòng khách", control: [["Bật", "on"], ["Tắt", "off"]] },
  fan: { name: "🌀 Quạt phòng ngủ", room: "Phòng ngủ master", control: [["Bật", "on"], ["Tắt", "off"]] },
  door: { name: "🚪 Cửa chính", room: "Sảnh vào", control: [["Mở", "open"], ["Đóng", "close"], ["Tự động (PIR)", "auto"]] },
  esp32: { name: "📟 Bộ điều khiển ESP32", room: "Phòng làm việc" },
  robo: { name: "🤖 Robo trợ lý", room: "Phòng khách" },
  server: { name: "🖥️ Máy chủ AI (Mac)", room: "Phòng làm việc" },
};

// ---------------- texture ve bang canvas (khong can tai anh)
function canvasTex(w, h, draw, repeat = [1, 1]) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(...repeat);
  t.anisotropy = 8;
  return t;
}
const rnd = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();   // ngau nhien co dinh

const woodTex = (base, rep) => canvasTex(512, 512, (g, w, h) => {
  const rows = 8;
  for (let r = 0; r < rows; r++) {
    let x = -rnd() * 200;
    while (x < w) {
      const len = 180 + rnd() * 160, l = 0.85 + rnd() * 0.3;
      g.fillStyle = `rgb(${base[0] * l | 0},${base[1] * l | 0},${base[2] * l | 0})`;
      g.fillRect(x, r * h / rows, len, h / rows);
      g.strokeStyle = "rgba(0,0,0,.25)"; g.lineWidth = 2; g.strokeRect(x, r * h / rows, len, h / rows);
      for (let i = 0; i < 5; i++) {   // van go
        g.strokeStyle = `rgba(0,0,0,${0.05 + rnd() * 0.07})`; g.lineWidth = 1;
        const y = r * h / rows + rnd() * h / rows;
        g.beginPath(); g.moveTo(x, y); g.bezierCurveTo(x + len / 3, y + 4, x + len * 2 / 3, y - 4, x + len, y); g.stroke();
      }
      x += len;
    }
  }
}, rep);

const marbleTex = canvasTex(512, 512, (g, w, h) => {
  g.fillStyle = "#eeeae4"; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 26; i++) {
    g.strokeStyle = `rgba(120,115,110,${0.08 + rnd() * 0.18})`; g.lineWidth = 0.5 + rnd() * 2;
    let x = rnd() * w, y = rnd() * h; g.beginPath(); g.moveTo(x, y);
    for (let k = 0; k < 8; k++) { x += (rnd() - 0.3) * 90; y += (rnd() - 0.5) * 90; g.lineTo(x, y); }
    g.stroke();
  }
}, [2, 2]);

const rugTex = canvasTex(256, 256, (g, w, h) => {
  g.fillStyle = "#cfc6b8"; g.fillRect(0, 0, w, h);
  g.strokeStyle = "#8d7f6c"; g.lineWidth = 6; g.strokeRect(14, 14, w - 28, h - 28);
  g.lineWidth = 2; g.strokeRect(30, 30, w - 60, h - 60);
  for (let i = 0; i < 1500; i++) { g.fillStyle = `rgba(0,0,0,${rnd() * 0.05})`; g.fillRect(rnd() * w, rnd() * h, 2, 2); }
});

const tileTex = canvasTex(256, 256, (g, w, h) => {
  g.fillStyle = "#d8dde2"; g.fillRect(0, 0, w, h);
  g.strokeStyle = "#b8bfc6"; g.lineWidth = 3;
  for (let i = 0; i <= 4; i++) { g.beginPath(); g.moveTo(i * w / 4, 0); g.lineTo(i * w / 4, h); g.moveTo(0, i * h / 4); g.lineTo(w, i * h / 4); g.stroke(); }
}, [3, 3]);

const poolTex = canvasTex(256, 256, (g, w, h) => {
  g.fillStyle = "#2a9fd6"; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 60; i++) {
    g.strokeStyle = `rgba(255,255,255,${0.08 + rnd() * 0.15})`; g.lineWidth = 1 + rnd() * 2;
    const x = rnd() * w, y = rnd() * h;
    g.beginPath(); g.ellipse(x, y, 10 + rnd() * 20, 4 + rnd() * 6, rnd() * 3, 0, Math.PI * 2); g.stroke();
  }
}, [2, 1]);

// cua so toa nha: ban ngay = kinh, ban dem = phong sang ngau nhien
function windowsTex(night) {
  return canvasTex(128, 256, (g, w, h) => {
    g.fillStyle = night ? "#0d1420" : "#5d7389"; g.fillRect(0, 0, w, h);
    for (let y = 4; y < h; y += 12) for (let x = 4; x < w; x += 10) {
      const lit = night && rnd() < 0.38;
      g.fillStyle = lit ? `hsl(${38 + rnd() * 15},${70 + rnd() * 20}%,${55 + rnd() * 20}%)`
                        : night ? "#141c28" : `rgba(190,215,235,${0.35 + rnd() * 0.4})`;
      g.fillRect(x, y, 6, 8);
    }
  });
}

function skyTex(night) {
  return canvasTex(16, 512, (g, w, h) => {
    const gr = g.createLinearGradient(0, 0, 0, h);
    if (night) { gr.addColorStop(0, "#05070d"); gr.addColorStop(0.55, "#0e1a33"); gr.addColorStop(1, "#33284a"); }
    else { gr.addColorStop(0, "#3d7cc9"); gr.addColorStop(0.6, "#9fc6ea"); gr.addColorStop(1, "#f3d9b8"); }
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
  });
}

export function initHome3D(root, api) {
  root.innerHTML = `
    <div class="h3d-wrap">
      <div class="h3d-canvas"></div>
      <div class="h3d-labels"></div>
      <div class="h3d-panel card"><div class="empty">Bấm vào một thiết bị trong nhà để xem trạng thái.</div></div>
      <div class="h3d-hint">🖱️ Kéo để xoay · cuộn để phóng to · chuột phải để di chuyển
        <span class="h3d-tools"><button class="btn ghost h3d-dn"></button><button class="btn ghost h3d-reset">🎯 Góc nhìn ban đầu</button></span></div>
    </div>`;
  const holder = root.querySelector(".h3d-canvas"), labelsEl = root.querySelector(".h3d-labels"),
        panel = root.querySelector(".h3d-panel"), dnBtn = root.querySelector(".h3d-dn");

  // ---------------- renderer, canh, camera
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.0;
  holder.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;   // phan chieu kinh / kim loai
  scene.environmentIntensity = 0.55;

  const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 600);
  const HOME_VIEW = [new THREE.Vector3(13, 21, 27), new THREE.Vector3(0, 0, 1.5)];
  camera.position.copy(HOME_VIEW[0]);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(HOME_VIEW[1]);
  controls.enableDamping = true; controls.maxPolarAngle = Math.PI / 2.1;
  controls.minDistance = 5; controls.maxDistance = 70;

  const hemi = new THREE.HemisphereLight(0xdfeaff, 0x3a3128, 0.7); scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff1dc, 2.2);
  sun.position.set(-14, 22, 16); sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.02;
  Object.assign(sun.shadow.camera, { left: -18, right: 18, top: 18, bottom: -18, near: 1, far: 70 });
  scene.add(sun);

  // ---------------- vat lieu
  const std = o => new THREE.MeshStandardMaterial(o);
  const M = {
    oak: std({ map: woodTex([178, 132, 88], [3, 3]), roughness: 0.55 }),
    deck: std({ map: woodTex([140, 98, 66], [4, 2]), roughness: 0.8 }),
    marble: std({ map: marbleTex, roughness: 0.18, metalness: 0.05 }),
    tile: std({ map: tileTex, roughness: 0.3 }),
    rug: std({ map: rugTex, roughness: 1 }),
    wall: std({ color: 0xf2efe9, roughness: 0.9 }),
    wallCut: std({ color: 0x2b2f36, roughness: 0.8 }),   // mat cat tuong
    glass: new THREE.MeshPhysicalMaterial({ color: 0xbfd9ea, transparent: true, opacity: 0.22, roughness: 0.05,
                                            depthWrite: false, side: THREE.DoubleSide }),
    frame: std({ color: 0x1c1f24, roughness: 0.4, metalness: 0.6 }),
    chrome: std({ color: 0xdfe3e8, roughness: 0.15, metalness: 1 }),
    brass: std({ color: 0xc9a25a, roughness: 0.3, metalness: 1 }),
    sofa: std({ color: 0xb9b2a6, roughness: 0.95 }),
    cushion: std({ color: 0x4f6b5d, roughness: 0.95 }),
    dark: std({ color: 0x23262b, roughness: 0.5 }),
    walnut: std({ map: woodTex([92, 62, 40], [1, 1]), roughness: 0.45 }),
    white: std({ color: 0xf7f7f5, roughness: 0.35 }),
    linen: std({ color: 0xe9e4da, roughness: 1 }),
    blanket: std({ color: 0x5b6f8c, roughness: 1 }),
    leaf: std({ color: 0x3f7d4a, roughness: 0.9 }),
    pot: std({ color: 0xd8cfc2, roughness: 0.8 }),
    water: std({ map: poolTex, color: 0x8fd3ff, roughness: 0.05, metalness: 0.1,
                 transparent: true, opacity: 0.9, emissive: 0x0a3550, emissiveIntensity: 0.4 }),
    tower: std({ color: 0x1b2430, roughness: 0.3, metalness: 0.5 }),
  };

  // ---------------- ham dung hinh
  function add(geo, mat, x, y, z, parent = scene, { cast = true, receive = true } = {}) {
    const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z);
    m.castShadow = cast; m.receiveShadow = receive; parent.add(m); return m;
  }
  const box = (w, h, d, mat, x, y, z, parent, o) => add(new THREE.BoxGeometry(w, h, d), mat, x, y, z, parent, o);
  const cyl = (rt, rb, h, mat, x, y, z, parent, o) => add(new THREE.CylinderGeometry(rt, rb, h, 28), mat, x, y, z, parent, o);
  const sph = (r, mat, x, y, z, parent, o) => add(new THREE.SphereGeometry(r, 24, 16), mat, x, y, z, parent, o);
  function rbox(w, h, d, r, mat, x, y, z, parent, o) {   // hop bo goc (sofa, dem)
    const s = new THREE.Shape(), a = w / 2 - r, b = h / 2 - r;
    s.moveTo(-a, -h / 2); s.lineTo(a, -h / 2); s.quadraticCurveTo(w / 2, -h / 2, w / 2, -b); s.lineTo(w / 2, b);
    s.quadraticCurveTo(w / 2, h / 2, a, h / 2); s.lineTo(-a, h / 2); s.quadraticCurveTo(-w / 2, h / 2, -w / 2, b);
    s.lineTo(-w / 2, -b); s.quadraticCurveTo(-w / 2, -h / 2, -a, -h / 2);
    const bev = Math.min(r * 0.6, d / 4);
    const g = new THREE.ExtrudeGeometry(s, { depth: Math.max(0.01, d - 2 * bev), bevelEnabled: true, bevelSize: bev,
                                            bevelThickness: bev, bevelSegments: 3, curveSegments: 6 });
    g.translate(0, 0, -Math.max(0.01, d - 2 * bev) / 2);
    return add(g, mat, x, y, z, parent, o);
  }
  function wall(x1, z1, x2, z2, h, gaps = [], mat = M.wall) {
    const len = Math.hypot(x2 - x1, z2 - z1), ang = Math.atan2(z2 - z1, x2 - x1);
    const cuts = [0, ...gaps.flat(), len];
    for (let i = 0; i < cuts.length; i += 2) {
      const a = cuts[i], b = cuts[i + 1]; if (b - a < 0.05) continue;
      const mid = (a + b) / 2, cx = x1 + Math.cos(ang) * mid, cz = z1 + Math.sin(ang) * mid;
      box(b - a, h, T, mat, cx, h / 2, cz).rotation.y = -ang;
      if (h < H) box(b - a, 0.02, T + 0.01, M.wallCut, cx, h + 0.01, cz, scene, { cast: false }).rotation.y = -ang;   // mat cat
    }
  }
  function glassWall(x1, z1, x2, z2, h, gaps = []) {   // vach kinh khung den
    const len = Math.hypot(x2 - x1, z2 - z1), ang = Math.atan2(z2 - z1, x2 - x1);
    const at = d => [x1 + Math.cos(ang) * d, z1 + Math.sin(ang) * d];
    const cuts = [0, ...gaps.flat(), len];
    for (let i = 0; i < cuts.length; i += 2) {
      const a = cuts[i], b = cuts[i + 1]; if (b - a < 0.05) continue;
      const [mx, mz] = at((a + b) / 2);
      const g = box(b - a, h, 0.03, M.glass, mx, h / 2, mz, scene, { cast: false, receive: false }); g.rotation.y = -ang; g.renderOrder = 2;
      const n = Math.max(1, Math.round((b - a) / 2));
      for (let k = 0; k <= n; k++) { const [px, pz] = at(a + (b - a) * k / n); box(0.06, h, 0.08, M.frame, px, h / 2, pz).rotation.y = -ang; }
      box(b - a, 0.06, 0.08, M.frame, mx, h, mz).rotation.y = -ang;
      box(b - a, 0.06, 0.08, M.frame, mx, 0.03, mz).rotation.y = -ang;
    }
  }
  function plant(x, z, s = 1) {
    const g = new THREE.Group(); g.position.set(x, 0, z); g.scale.setScalar(s); scene.add(g);
    cyl(0.22, 0.17, 0.45, M.pot, 0, 0.225, 0, g);
    for (let i = 0; i < 7; i++) sph(0.22 + rnd() * 0.12, M.leaf, (rnd() - 0.5) * 0.35, 0.65 + rnd() * 0.6, (rnd() - 0.5) * 0.35, g).scale.set(1, 1.4, 1);
    return g;
  }
  function chair(x, z, rot, leg = M.walnut, seat = M.sofa) {
    const g = new THREE.Group(); g.position.set(x, 0, z); g.rotation.y = rot; scene.add(g);
    rbox(0.46, 0.08, 0.46, 0.03, seat, 0, 0.46, 0, g);
    rbox(0.46, 0.45, 0.06, 0.03, seat, 0, 0.72, -0.21, g);
    for (const [dx, dz] of [[-0.19, -0.19], [0.19, -0.19], [-0.19, 0.19], [0.19, 0.19]]) cyl(0.02, 0.018, 0.44, leg, dx, 0.22, dz, g);
    return g;
  }

  // ---------------- toa thap va thanh pho xung quanh (penthouse tren tang cao)
  box(21.5, 0.3, 22.0, M.dark, 0, -0.15, 2.6);                                     // san be tong
  box(21.0, 60, 21.5, M.tower, 0, -30.3, 2.6, scene, { cast: false });             // than toa thap
  const skyline = new THREE.Group(); scene.add(skyline);
  const winDay = windowsTex(false), winNight = windowsTex(true);
  for (let i = 0; i < 70; i++) {
    const ang = rnd() * Math.PI * 2, dist = 60 + rnd() * 120;
    const w = 6 + rnd() * 12, d = 6 + rnd() * 12, h = 30 + rnd() * 60;
    const top = -28 + rnd() * 26;   // thap hon penthouse (san o y = 0)
    const map = winDay.clone(), em = winNight.clone();
    map.repeat.set(w / 8, h / 16); em.repeat.copy(map.repeat); map.needsUpdate = em.needsUpdate = true;
    const mat = std({ map, emissiveMap: em, emissive: 0x000000, roughness: 0.4, metalness: 0.3 });
    box(w, h, d, mat, Math.cos(ang) * dist, top - h / 2, Math.sin(ang) * dist, skyline, { cast: false, receive: false });
  }
  scene.fog = new THREE.Fog(0x9fc6ea, 90, 260);

  // ---------------- san cac phong
  box(20, 0.06, 16, M.oak, 0, 0.03, 0, scene, { cast: false });                    // san go trong nha
  box(4, 0.065, 8, M.tile, 8, 0.035, -4, scene, { cast: false });                  // phong tam lat da
  box(5, 0.065, 8, M.marble, -1, 0.035, -4, scene, { cast: false });               // sanh da marble
  box(20.6, 0.1, 5.2, M.deck, 0, 0.0, 10.6);                                       // san thuong go

  // tuong ngoai: sau va trai cao het tran; phia camera: kinh tran-san (phong khach/bep), tuong cat thap (phong tam)
  wall(-10, -8, 10, -8, H, [[8.4, 9.6]]);                       // tuong sau, cho trong cua chinh (x -1.6..-0.4)
  wall(-10, -8, -10, 8, H);                                     // tuong trai
  wall(10, -8, 10, 0, LOW);                                     // tuong phai phong tam (cat thap)
  glassWall(10, 0, 10, 8, H);                                   // kinh phai (bep)
  glassWall(-10, 8, 10, 8, H, [[7.8, 11.2]]);                   // kinh tran-san ra san thuong, cua lua 3.4 m (x -2.2..1.2)
  // vach ngan ben trong (thap de nhin xuyen)
  wall(-10, 0, 10, 0, MID, [[5.0, 6.4], [8.2, 9.6], [12.6, 13.8], [16.6, 17.6]]);
  wall(-3.5, -8, -3.5, 0, MID);
  wall(1.5, -8, 1.5, 0, MID);
  wall(6, -8, 6, 0, MID);
  box(0.08, 2.6, 5.2, M.walnut, -9.88, 1.4, 3.6);              // tuong TV op go

  // ---------------- PHONG KHACH (x -10..0, z 0..8)
  box(4.6, 0.02, 3.4, M.rug, -5.6, 0.07, 4.4, scene, { cast: false });
  rbox(3.6, 0.42, 1.0, 0.08, M.sofa, -5.4, 0.3, 6.6);           // sofa chu L
  rbox(3.6, 0.5, 0.25, 0.08, M.sofa, -5.4, 0.7, 7.05);
  rbox(1.0, 0.42, 2.0, 0.08, M.sofa, -3.1, 0.3, 5.6);
  rbox(0.25, 0.5, 2.6, 0.08, M.sofa, -2.65, 0.7, 5.9);
  for (const x of [-6.6, -5.2]) rbox(0.6, 0.45, 0.16, 0.06, M.cushion, x, 0.75, 6.85).rotation.x = -0.25;
  cyl(0.75, 0.75, 0.06, M.marble, -5.6, 0.42, 4.6); cyl(0.5, 0.55, 0.38, M.walnut, -5.6, 0.2, 4.6);   // ban tra
  box(3.2, 0.35, 0.45, M.walnut, -9.55, 0.25, 3.6);             // ke TV + TV
  box(0.06, 1.0, 1.8, M.dark, -9.7, 1.45, 3.6);
  box(0.02, 0.92, 1.72, std({ color: 0x0a0d12, roughness: 0.1, metalness: 0.5 }), -9.66, 1.45, 3.6);
  const lounge = chair(-8.3, 6.6, Math.PI * 0.75, M.walnut, M.cushion); lounge.scale.set(1.5, 1.1, 1.4);
  cyl(0.015, 0.015, 1.6, M.brass, -9.2, 0.8, 7.3); cyl(0.12, 0.22, 0.25, M.linen, -9.2, 1.65, 7.3);   // den cay
  plant(-9.3, 1.0, 1.3); plant(1.7, 7.4, 1.0);
  box(0.35, 1.9, 2.4, M.walnut, -0.2, 0.95, 2.0);               // ke trang tri giua phong khach va bep
  for (let i = 0; i < 4; i++) box(0.36, 0.03, 2.4, M.dark, -0.2, 0.4 + i * 0.45, 2.0);

  // ---------------- BEP + BAN AN (x 0..10, z 0..8)
  box(4.5, 0.9, 0.62, M.walnut, 6.4, 0.45, 0.4); box(4.5, 0.04, 0.66, M.marble, 6.4, 0.92, 0.4);   // tu bep doc vach
  box(4.5, 0.8, 0.4, M.white, 6.4, 2.1, 0.25);                                                     // tu treo
  box(0.8, 2.1, 0.75, M.chrome, 9.4, 1.05, 0.5);                                                    // tu lanh inox
  box(0.6, 0.02, 0.45, M.dark, 7.4, 0.95, 0.4); cyl(0.02, 0.02, 0.35, M.chrome, 5.4, 1.1, 0.25);   // bep tu + voi nuoc
  box(2.8, 0.9, 1.0, M.white, 6.6, 0.45, 3.4); box(3.0, 0.05, 1.15, M.marble, 6.6, 0.93, 3.4);     // dao bep
  for (const x of [5.6, 6.6, 7.6]) {   // ghe bar
    cyl(0.2, 0.2, 0.06, M.dark, x, 0.72, 4.3); cyl(0.025, 0.025, 0.7, M.chrome, x, 0.36, 4.3); cyl(0.18, 0.2, 0.03, M.chrome, x, 0.02, 4.3);
  }
  box(2.4, 0.06, 1.1, M.walnut, 3.4, 0.76, 5.9); box(0.12, 0.73, 0.8, M.dark, 2.5, 0.37, 5.9); box(0.12, 0.73, 0.8, M.dark, 4.3, 0.37, 5.9);
  for (const x of [2.6, 3.4, 4.2]) { chair(x, 5.1, 0); chair(x, 6.7, Math.PI); }   // ban an 6 ghe
  cyl(0.08, 0.06, 0.25, M.white, 3.4, 0.92, 5.9); sph(0.1, M.leaf, 3.4, 1.1, 5.9);
  plant(9.3, 7.3, 1.2);

  // ---------------- PHONG NGU MASTER (x -10..-3.5, z -8..0)
  box(3.4, 0.02, 2.6, M.rug, -6.6, 0.07, -4.2, scene, { cast: false });
  box(2.0, 1.2, 0.12, M.walnut, -6.6, 0.6, -7.85);                                    // dau giuong
  rbox(2.0, 0.35, 2.2, 0.05, M.dark, -6.6, 0.2, -6.7);
  rbox(1.9, 0.25, 2.1, 0.08, M.linen, -6.6, 0.48, -6.7);
  rbox(1.95, 0.08, 1.3, 0.04, M.blanket, -6.6, 0.62, -6.2);
  for (const x of [-7.1, -6.1]) rbox(0.6, 0.15, 0.35, 0.06, M.white, x, 0.66, -7.55);
  for (const x of [-8.0, -5.2]) { box(0.5, 0.5, 0.42, M.walnut, x, 0.25, -7.6); cyl(0.12, 0.14, 0.3, M.linen, x, 0.7, -7.6); }
  box(0.6, 2.3, 3.0, M.walnut, -9.65, 1.15, -2.2);                                    // tu quan ao
  plant(-4.2, -7.4, 1.0);

  // ---------------- SANH VAO (x -3.5..1.5, z -8..0) - cua chinh tren tuong sau
  box(1.6, 0.8, 0.4, M.walnut, 0.4, 0.4, -7.6); cyl(0.15, 0.1, 0.35, M.brass, 0.4, 0.98, -7.6);
  box(0.7, 1.0, 0.03, M.chrome, 0.4, 1.7, -7.9);                                       // guong
  plant(-3.0, -0.6, 0.9);
  box(1.4, 2.6, 0.1, M.chrome, -2.6, 1.3, -7.9); box(0.02, 2.6, 0.12, M.dark, -2.6, 1.3, -7.88);   // cua thang may rieng

  // ---------------- PHONG LAM VIEC (x 1.5..6, z -8..0)
  box(2.2, 0.05, 0.85, M.walnut, 3.8, 0.75, -7.3); box(0.06, 0.72, 0.8, M.dark, 2.75, 0.37, -7.3); box(0.06, 0.72, 0.8, M.dark, 4.85, 0.37, -7.3);
  chair(3.8, -6.4, Math.PI, M.dark, M.dark);
  box(0.4, 2.2, 2.6, M.walnut, 5.75, 1.1, -3.5);                                       // ke sach
  for (let i = 0; i < 5; i++) for (let k = 0; k < 9; k++)
    box(0.25, 0.28 + rnd() * 0.08, 0.07, std({ color: new THREE.Color().setHSL(rnd(), 0.35, 0.4), roughness: 0.8 }),
        5.65, 0.35 + i * 0.42, -4.6 + k * 0.27, scene, { cast: false });
  plant(2.0, -0.7, 0.9);

  // ---------------- PHONG TAM (x 6..10, z -8..0)
  rbox(1.7, 0.55, 0.8, 0.12, M.white, 8.5, 0.3, -7.3);                                 // bon tam
  box(0.5, 0.06, 1.4, M.marble, 9.65, 0.85, -3.5); box(0.48, 0.5, 1.4, M.walnut, 9.65, 0.55, -3.5);   // lavabo
  box(0.03, 0.9, 1.0, M.chrome, 9.92, 1.6, -3.5);
  box(1.2, 2.2, 0.02, M.glass, 6.8, 1.1, -1.4, scene, { cast: false }).renderOrder = 2;   // vach kinh tam dung
  cyl(0.12, 0.12, 0.02, M.chrome, 6.7, 2.2, -0.8);

  // ---------------- SAN THUONG (z 8..13)
  box(6.0, 0.04, 2.6, M.water, -5.0, 0.07, 10.7, scene, { cast: false });               // ho boi
  box(6.3, 0.12, 0.15, M.marble, -5.0, 0.06, 9.32); box(6.3, 0.12, 0.15, M.marble, -5.0, 0.06, 12.08);
  box(0.15, 0.12, 2.9, M.marble, -8.08, 0.06, 10.7); box(0.15, 0.12, 2.9, M.marble, -1.92, 0.06, 10.7);
  for (const x of [1.2, 2.6]) {   // ghe tam nang
    const g = new THREE.Group(); g.position.set(x, 0, 10.8); scene.add(g);
    box(0.7, 0.12, 1.9, M.white, 0, 0.3, 0, g); box(0.7, 0.1, 0.7, M.white, 0, 0.55, -0.85, g).rotation.x = -0.6;
    rbox(0.62, 0.06, 1.3, 0.03, M.cushion, 0, 0.39, 0.25, g);
  }
  cyl(0.02, 0.02, 2.2, M.dark, 1.9, 1.1, 12.2);                                          // du
  add(new THREE.ConeGeometry(1.4, 0.5, 8, 1, true), std({ color: 0xe9e4da, roughness: 1, side: THREE.DoubleSide }), 1.9, 2.2, 12.2);
  plant(5.5, 12.4, 1.4); plant(9.3, 12.4, 1.3); plant(-9.4, 12.4, 1.2); plant(9.3, 9.0, 1.0);
  cyl(0.55, 0.55, 0.05, M.white, 7.4, 0.74, 10.6); cyl(0.04, 0.04, 0.72, M.chrome, 7.4, 0.36, 10.6);   // ban an ngoai troi
  for (let i = 0; i < 4; i++) chair(7.4 + Math.cos(i * Math.PI / 2) * 0.9, 10.6 + Math.sin(i * Math.PI / 2) * 0.9,
                                    -i * Math.PI / 2 - Math.PI / 2, M.chrome, M.white);
  for (const [x1, z1, x2, z2] of [[-10.3, 13.2, 10.3, 13.2], [-10.3, 8, -10.3, 13.2], [10.3, 8, 10.3, 13.2]]) {   // lan can kinh
    const len = Math.hypot(x2 - x1, z2 - z1), ang = Math.atan2(z2 - z1, x2 - x1), mx = (x1 + x2) / 2, mz = (z1 + z2) / 2;
    const g = box(len, 1.05, 0.03, M.glass, mx, 0.55, mz, scene, { cast: false, receive: false }); g.rotation.y = -ang; g.renderOrder = 2;
    box(len, 0.05, 0.08, M.chrome, mx, 1.08, mz, scene, { cast: false }).rotation.y = -ang;
  }

  // ---------------- ten phong
  const rooms = [["Phòng khách", -6.2, 2.2], ["Bếp & bàn ăn", 5.4, 7.2], ["Phòng ngủ master", -6.7, -2.6],
                 ["Sảnh vào", -1.0, -4.5], ["Phòng làm việc", 3.6, -3.2], ["Phòng tắm", 8.0, -5.2], ["Sân thượng · Hồ bơi", -5.0, 12.6]];
  const roomLabels = rooms.map(([name, x, z]) => {
    const el = document.createElement("div"); el.className = "h3d-room-label"; el.textContent = name;
    labelsEl.appendChild(el); return { el, pos: [x, 0.1, z] };
  });

  // ---------------- THIET BI
  const pickables = [], dev = {};
  function device(key, group, labelPos) {
    group.traverse(o => { if (o.isMesh) { o.userData.key = key; pickables.push(o); } });
    const el = document.createElement("div");
    el.className = "h3d-label"; el.onclick = () => select(key);
    labelsEl.appendChild(el);
    dev[key] = { group, labelPos, el };
    scene.add(group);
  }
  // vong sang nhap nhay duoi thiet bi dang chon
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.55, 0.68, 48),
                              new THREE.MeshBasicMaterial({ color: 0x3fb6ff, transparent: true, opacity: 0.85, side: THREE.DoubleSide }));
  ring.rotation.x = -Math.PI / 2; ring.visible = false; scene.add(ring);

  // Den chum phong khach (vong tron phat sang + vien dong)
  const lamp = new THREE.Group(); lamp.position.set(-5.6, 0, 4.6);
  for (const a of [0, 2.1, 4.2]) cyl(0.004, 0.004, 0.9, M.dark, Math.cos(a) * 0.55, H - 0.45, Math.sin(a) * 0.55, lamp, { cast: false });
  const ringMat = std({ color: 0xfff3dc, emissive: 0xffc46b, emissiveIntensity: 0, roughness: 0.3 });
  add(new THREE.TorusGeometry(0.6, 0.04, 12, 64), ringMat, 0, H - 0.9, 0, lamp).rotation.x = Math.PI / 2;
  add(new THREE.TorusGeometry(0.62, 0.015, 8, 64), M.brass, 0, H - 0.86, 0, lamp).rotation.x = Math.PI / 2;
  const lampLight = new THREE.PointLight(0xffc98a, 0, 14, 1.5); lampLight.position.y = H - 1.0; lampLight.castShadow = true;
  lampLight.shadow.mapSize.set(512, 512); lamp.add(lampLight);
  const lampGlow = new THREE.Mesh(new THREE.CircleGeometry(2.6, 48), new THREE.MeshBasicMaterial({ color: 0xffc070, transparent: true, opacity: 0, depthWrite: false }));
  lampGlow.rotation.x = -Math.PI / 2; lampGlow.position.y = 0.09; lamp.add(lampGlow);
  device("light", lamp, [-6.9, H + 0.3, 4.2]);

  // Quat cay phong ngu
  const fan = new THREE.Group(); fan.position.set(-4.4, 0, -2.0); fan.rotation.y = -Math.PI * 0.8;
  cyl(0.26, 0.3, 0.05, M.dark, 0, 0.03, 0, fan); cyl(0.025, 0.025, 1.05, M.chrome, 0, 0.58, 0, fan);
  const fanHead = new THREE.Group(); fanHead.position.set(0, 1.15, 0.04); fan.add(fanHead);
  cyl(0.1, 0.11, 0.2, M.white, 0, 0, -0.06, fanHead).rotation.x = Math.PI / 2;
  const blades = new THREE.Group(); blades.position.z = 0.08; fanHead.add(blades);
  const bladeMat = std({ color: 0x9fd0f5, transparent: true, opacity: 0.85, roughness: 0.2 });
  for (let i = 0; i < 4; i++) {
    const g = new THREE.Group(); g.rotation.z = i * Math.PI / 2; blades.add(g);
    add(new THREE.SphereGeometry(0.17, 16, 8), bladeMat, 0, 0.2, 0, g).scale.set(0.55, 1, 0.08);
  }
  add(new THREE.TorusGeometry(0.42, 0.012, 8, 48), M.chrome, 0, 0, 0.16, fanHead);
  add(new THREE.TorusGeometry(0.42, 0.012, 8, 48), M.chrome, 0, 0, 0.0, fanHead);
  device("fan", fan, [-4.4, 1.9, -2.0]);

  // Cua chinh (go oc cho, ban le ben trai, mo vao trong)
  const door = new THREE.Group(); door.position.set(-1.6, 0, -8);
  const doorMat = std({ map: woodTex([70, 48, 34], [1, 2]), roughness: 0.5 });
  box(1.2, 2.3, 0.07, doorMat, 0.6, 1.15, 0, door);
  for (const y of [0.5, 1.2, 1.9]) box(0.9, 0.02, 0.08, M.brass, 0.6, y, 0.02, door);
  box(0.03, 0.45, 0.05, M.brass, 1.05, 1.05, 0.07, door);
  door.userData.base = 0;
  const pir = sph(0.06, std({ color: 0xffffff, emissive: 0x000000 }), -1.0, 2.55, -7.85, scene, { cast: false });
  pir.userData.key = "door"; pickables.push(pir);
  device("door", door, [-1.6, 3.2, -7.8]);

  // Robo tro ly tren ban tra
  const robo = new THREE.Group(); robo.position.set(-5.6, 0.45, 4.6); robo.rotation.y = 0.4;
  rbox(0.34, 0.28, 0.26, 0.06, M.white, 0, 0.16, 0, robo);
  const face = box(0.26, 0.17, 0.01, std({ color: 0x0a0c10, emissive: 0x000000, roughness: 0.2 }), 0, 0.17, 0.135, robo);
  const eyes = [-0.055, 0.055].map(dx => sph(0.022, std({ color: 0xffffff, emissive: 0x3fb6ff, emissiveIntensity: 0 }), dx, 0.18, 0.143, robo));
  cyl(0.007, 0.007, 0.12, M.chrome, 0, 0.36, 0, robo);
  const antenna = sph(0.028, std({ color: 0xffffff, emissive: 0x5b6570 }), 0, 0.43, 0, robo);
  device("robo", robo, [-4.6, 0.9, 5.6]);

  // ESP32 + relay tren vach phong lam viec
  const esp = new THREE.Group(); esp.position.set(1.62, 0.85, -3.6); esp.rotation.y = Math.PI / 2;
  box(0.55, 0.38, 0.06, std({ color: 0x1f6b42, roughness: 0.5 }), 0, 0, 0, esp);
  box(0.2, 0.12, 0.03, M.dark, -0.12, 0.05, 0.04, esp);
  for (let i = 0; i < 3; i++) box(0.08, 0.1, 0.06, std({ color: 0x2a6fd6 }), 0.06 + i * 0.1, -0.07, 0.05, esp);
  const espLed = sph(0.025, std({ color: 0xffffff, emissive: 0x5b6570 }), 0.2, 0.12, 0.05, esp, { cast: false });
  device("esp32", esp, [1.9, 1.4, -2.2]);

  // May chu Mac + man hinh tren ban lam viec
  const mac = new THREE.Group(); mac.position.set(3.8, 0.78, -7.45);
  box(1.0, 0.58, 0.03, M.chrome, 0, 0.52, 0, mac);
  const screen = box(0.94, 0.52, 0.01, std({ color: 0x0b1a2a, emissive: 0x2a6ab0, emissiveIntensity: 0.7 }), 0, 0.52, 0.02, mac);
  box(0.06, 0.22, 0.06, M.chrome, 0, 0.12, -0.04, mac); box(0.3, 0.01, 0.2, M.chrome, 0, 0.005, -0.04, mac);
  rbox(0.2, 0.1, 0.2, 0.03, M.chrome, 0.7, 0.05, 0.05, mac);
  device("server", mac, [4.4, 2.2, -7.4]);


  // ---------------- NGUOI DI LAI TRONG NHA (minh hoa)
  // moi nguoi di qua lai theo lo trinh tranh do dac, dung lai vai giay o hai dau
  function person(shirt, pants, hair, skin = 0xe8c4a0, scale = 1) {
    const p = new THREE.Group(); p.scale.setScalar(scale);
    const sk = std({ color: skin, roughness: 0.8 }), sh = std({ color: shirt, roughness: 0.9 }),
          pa = std({ color: pants, roughness: 0.9 }), ha = std({ color: hair, roughness: 0.9 });
    const legs = [-0.09, 0.09].map(dx => {
      const hip = new THREE.Group(); hip.position.set(dx, 0.85, 0); p.add(hip);
      cyl(0.065, 0.055, 0.8, pa, 0, -0.4, 0, hip);
      box(0.11, 0.07, 0.22, M.dark, 0, -0.81, 0.04, hip);
      return hip;
    });
    rbox(0.38, 0.6, 0.22, 0.08, sh, 0, 1.15, 0, p);
    const arms = [-0.24, 0.24].map(dx => {
      const sho = new THREE.Group(); sho.position.set(dx, 1.4, 0); p.add(sho);
      cyl(0.05, 0.045, 0.55, sh, 0, -0.27, 0, sho);
      sph(0.05, sk, 0, -0.57, 0, sho);
      return sho;
    });
    cyl(0.05, 0.05, 0.1, sk, 0, 1.5, 0, p);
    sph(0.13, sk, 0, 1.66, 0, p).scale.set(1, 1.12, 1);
    sph(0.135, ha, 0, 1.71, -0.02, p).scale.set(1.02, 0.85, 1.02);
    scene.add(p);
    return { g: p, legs, arms };
  }
  const people = [
    { ...person(0xc0392b, 0x2c3e50, 0x2b1d14), path: [[-3.2, 3.4], [-1.6, 5.8], [-0.5, 9.0], [-0.9, 12.3], [3.6, 12.4]], speed: 1.0 },
    { ...person(0xf3f0e8, 0x34495e, 0x111111, 0xd9b08c, 0.95), path: [[6.6, 4.65], [2.0, 4.6], [3.2, 1.6], [3.2, -1.0], [2.6, -5.5]], speed: 0.9 },
    { ...person(0x7d5ba6, 0x3d3d3d, 0x5a3a22, 0xf0cfb0, 0.92), path: [[-1.1, -6.6], [-1.1, -0.2], [-2.8, 1.2], [-4.3, 0.8], [-4.3, -0.8], [-5.6, -3.4]], speed: 0.8 },
  ];
  for (const P of people) {
    P.seg = 0; P.dir = 1; P.t = 0; P.wait = 1 + rnd() * 2; P.phase = rnd() * 6;
    P.g.position.set(P.path[0][0], 0.07, P.path[0][1]);
  }
  function walk(P, dt, time) {
    if (P.wait > 0) {                         // dung lai: dung yen, tay chan ve vi tri
      P.wait -= dt;
      P.legs.forEach(l => l.rotation.x *= 0.85); P.arms.forEach(a => a.rotation.x *= 0.85);
      return;
    }
    const a = P.path[P.seg], b = P.path[P.seg + P.dir];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    P.t += (P.speed * dt) / len;
    const k = Math.min(1, P.t);
    P.g.position.x = a[0] + (b[0] - a[0]) * k; P.g.position.z = a[1] + (b[1] - a[1]) * k;
    const want = Math.atan2(b[0] - a[0], b[1] - a[1]);
    let dr = want - P.g.rotation.y; dr = Math.atan2(Math.sin(dr), Math.cos(dr));
    P.g.rotation.y += dr * Math.min(1, dt * 8);
    const sw = Math.sin((time + P.phase) * P.speed * 7) * 0.5;   // vung tay chan
    P.legs[0].rotation.x = sw; P.legs[1].rotation.x = -sw;
    P.arms[0].rotation.x = -sw * 0.8; P.arms[1].rotation.x = sw * 0.8;
    P.g.position.y = 0.07 + Math.abs(Math.cos((time + P.phase) * P.speed * 7)) * 0.03;
    if (k >= 1) {
      P.seg += P.dir; P.t = 0;
      const end = P.seg === 0 || P.seg === P.path.length - 1;
      if (end) { P.dir = -P.dir; P.wait = 2 + rnd() * 3; }
    }
  }

  // ---------------- ngay / dem (mac dinh theo gio may)
  let night = (() => { const h = new Date().getHours(); return h >= 18 || h < 6; })();
  const skyDay = skyTex(false), skyNight = skyTex(true);
  function applyDayNight() {
    scene.background = night ? skyNight : skyDay;
    scene.fog.color.set(night ? 0x0e1a33 : 0x9fc6ea);
    sun.intensity = night ? 0.25 : 2.2; sun.color.set(night ? 0x8fa8ff : 0xfff1dc);
    hemi.intensity = night ? 0.18 : 0.7;
    scene.environmentIntensity = night ? 0.15 : 0.55;
    skyline.children.forEach(b => { b.material.emissive.set(night ? 0xffffff : 0x000000); b.material.emissiveIntensity = night ? 0.9 : 0; });
    M.water.emissiveIntensity = night ? 1.2 : 0.4;
    dnBtn.textContent = night ? "☀️ Ban ngày" : "🌙 Ban đêm";
    applyState();
  }
  dnBtn.onclick = () => { night = !night; applyDayNight(); };
  root.querySelector(".h3d-reset").onclick = () => { camera.position.copy(HOME_VIEW[0]); controls.target.copy(HOME_VIEW[1]); };

  // ---------------- trang thai that
  let state = {}, online = false, broker = false, updated = 0, robots = [], lastErr = "";
  let selected = null;

  function info(key) {
    const s = state;
    const unknown = !online ? { text: broker ? "Không rõ (ESP32 offline)" : "Không rõ (chưa kết nối MQTT)", cls: "warn" } : null;
    switch (key) {
      case "light": return unknown || (s.light === "on" ? { text: "Đang BẬT", cls: "ok" } : { text: "Đang TẮT", cls: "off" });
      case "fan": return unknown || (s.fan === "on" ? { text: "Đang CHẠY", cls: "ok" } : { text: "Đang TẮT", cls: "off" });
      case "door":
        if (unknown) return unknown;
        if (!("door" in s)) return { text: "Chưa lắp module cửa", cls: "off" };
        return { text: (s.door === "open" ? "Đang MỞ" : "Đang ĐÓNG") + (s.door_mode === "auto" ? " · tự động PIR" : ""),
                 cls: s.door === "open" ? "ok" : "off" };
      case "esp32": return online ? { text: `Online · WiFi ${s.rssi ?? "?"} dBm`, cls: "ok" }
                                  : { text: broker ? "Offline" : "Chưa kết nối MQTT", cls: "bad" };
      case "robo": {
        const on = robots.filter(r => r.online);
        return on.length ? { text: `Online · ${on.length} robo`, cls: "ok" }
                         : { text: robots.length ? "Đang nghỉ (chưa kết nối)" : "Chưa từng kết nối", cls: "off" };
      }
      case "server": return lastErr ? { text: "Mất kết nối tới máy chủ", cls: "bad" } : { text: "Đang hoạt động", cls: "ok" };
    }
  }

  function details(key) {
    const s = state, rows = [];
    const ago = t => t ? `${Math.max(0, Math.round(Date.now() / 1000 - t))} giây trước` : "–";
    if (["light", "fan", "door", "esp32"].includes(key)) rows.push(["Cập nhật từ ESP32", ago(updated)]);
    if (key === "esp32") rows.push(["Thời gian chạy", s.uptime != null ? `${Math.floor(s.uptime / 3600)} giờ ${Math.floor(s.uptime % 3600 / 60)} phút` : "–"],
                                   ["MQTT broker", broker ? "Đã kết nối" : "Chưa kết nối"]);
    if (key === "door" && "door_mode" in s) rows.push(["Chế độ", s.door_mode === "auto" ? "Tự động theo cảm biến PIR" : "Điều khiển tay"]);
    if (key === "robo") for (const r of robots) rows.push([r.device_id, `${r.online ? "🟢 online" : "⚪ nghỉ"} · ${r.turns} lượt nói`]);
    return rows;
  }

  function renderPanel() {
    if (!selected) return;
    const d = DEVICES[selected], st = info(selected);
    panel.innerHTML = `
      <div class="h3d-title">${d.name}</div>
      <div class="h3d-room">${d.room}</div>
      <div class="h3d-state ${st.cls}"><span class="dot ${st.cls === "ok" ? "ok" : ""}"></span>${st.text}</div>
      <table class="h3d-tbl">${details(selected).map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("")}</table>
      ${d.control ? `<div class="row h3d-btns">${d.control.map(([t, v]) => `<button class="btn ghost" data-cmd="${v}">${t}</button>`).join("")}</div>
                     <div class="h3d-msg"></div>` : ""}`;
    panel.querySelectorAll("[data-cmd]").forEach(b => b.onclick = async () => {
      const msg = panel.querySelector(".h3d-msg");
      msg.textContent = "⏳ Đang gửi lệnh…";
      try {
        const r = await api("/api/cmd", "POST", { device: selected, state: b.dataset.cmd });
        msg.textContent = r.reply; await poll();
      } catch (e) { msg.textContent = "Lỗi: " + e.message; }
    });
  }

  function select(key) {
    selected = key;
    for (const [k, v] of Object.entries(dev)) v.el.classList.toggle("sel", k === key);
    const p = new THREE.Vector3(); dev[key].group.getWorldPosition(p);
    ring.position.set(p.x, 0.1, p.z); ring.visible = true;
    renderPanel();
  }

  function applyState() {
    const lightOn = online && state.light === "on";
    ringMat.emissiveIntensity = lightOn ? 3 : 0;
    lampLight.intensity = lightOn ? (night ? 45 : 25) : 0;
    lampGlow.material.opacity = lightOn ? (night ? 0.18 : 0.08) : 0;
    door.userData.target = door.userData.base + (online && state.door === "open" ? Math.PI / 2.2 : 0);
    pir.material.emissive.setHex(online && state.door_mode === "auto" ? 0xff3b3b : 0x000000);
    espLed.material.emissive.setHex(online ? 0x3fb950 : 0xf85149);
    const roboOn = robots.some(r => r.online);
    face.material.emissive.setHex(roboOn ? 0x0b2236 : 0x000000);
    eyes.forEach(e => e.material.emissiveIntensity = roboOn ? 2 : 0);
    antenna.material.emissive.setHex(roboOn ? 0x3fb950 : 0x5b6570);
    screen.material.emissiveIntensity = lastErr ? 0 : 0.7;
    for (const [k, v] of Object.entries(dev)) {
      const st = info(k);
      v.el.innerHTML = `<b>${DEVICES[k].name}</b><span class="${st.cls}">${st.text}</span>`;
    }
    renderPanel();
  }

  async function poll() {
    try {
      const r = await api("/api/state");
      ({ state = {}, online = false, broker = false } = r); updated = r.updated_at || 0;
      lastErr = "";
    } catch (e) { lastErr = e.message; online = false; }
    applyState();
  }
  async function pollRobots() {
    try { robots = (await api("/api/console/overview")).devices || []; } catch { /* giu ket qua cu */ }
    applyState();
  }

  // ---------------- bam chon thiet bi
  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
  let downAt = null;
  renderer.domElement.addEventListener("pointerdown", e => downAt = [e.clientX, e.clientY]);
  renderer.domElement.addEventListener("pointerup", e => {
    if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5) return;   // keo xoay, khong phai bam
    const hit = pick(e);
    if (hit) select(hit);
  });
  renderer.domElement.addEventListener("pointermove", e => { renderer.domElement.style.cursor = pick(e) ? "pointer" : "grab"; });
  function pick(e) {
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(mouse, camera);
    return ray.intersectObjects(pickables, false)[0]?.object.userData.key || null;
  }

  // ---------------- ve
  function resize() {
    const w = holder.clientWidth, h = holder.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(holder);
  const v = new THREE.Vector3(), clock = new THREE.Clock();
  let visible = false;
  function frame() {
    requestAnimationFrame(frame);
    if (!visible) return;
    const raw = clock.getDelta(), dt = Math.min(raw, 0.05), t = clock.elapsedTime;
    controls.update();
    const fanOn = online && state.fan === "on";
    if (fanOn) blades.rotation.z -= dt * 20;
    fanHead.rotation.y = fanOn ? Math.sin(t * 0.6) * 0.6 : fanHead.rotation.y * 0.95;
    door.rotation.y += ((door.userData.target ?? 0) - door.rotation.y) * Math.min(1, dt * 4);
    if (robots.some(r => r.online)) robo.position.y = 0.45 + Math.abs(Math.sin(t * 2)) * 0.02;
    M.water.map.offset.set(t * 0.02, Math.sin(t * 0.5) * 0.02);
    for (const P of people) walk(P, Math.min(raw, 0.3), t);   // theo thoi gian that, may yeu van di dung toc do
    ring.material.opacity = 0.55 + Math.sin(t * 4) * 0.3;
    renderer.render(scene, camera);
    const w = holder.clientWidth, h = holder.clientHeight;
    const place = (el, pos, anchor) => {
      v.set(...pos).project(camera);
      const show = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
      el.style.display = show ? "" : "none";
      if (show) el.style.transform = `${anchor} translate(${(v.x + 1) / 2 * w}px,${(1 - v.y) / 2 * h}px)`;
    };
    for (const r of roomLabels) place(r.el, r.pos, "translate(-50%,-50%)");
    for (const d of Object.values(dev)) place(d.el, d.labelPos, "translate(-50%,-100%)");
  }
  applyDayNight();
  frame();

  let timers = [];
  return {
    show() {
      visible = true; resize(); clock.getDelta();
      poll(); pollRobots();
      timers = [setInterval(poll, 2000), setInterval(pollRobots, 5000)];
    },
    hide() { visible = false; timers.forEach(clearInterval); timers = []; },
  };
}
