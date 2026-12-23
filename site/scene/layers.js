// What is inside the board: the vault with a key per app, the rules, and the log on a roll of paper.
import { Group, Mesh, MeshStandardMaterial, CylinderGeometry, ExtrudeGeometry, BufferGeometry, BufferAttribute, Shape, Path, CanvasTexture, SRGBColorSpace, DoubleSide } from "../vendor/three.js";
import { add, canvas2d, damp, flat, slab, texture, INK } from "./kit.js";
import { BOARD, CELL_W, COLS, paint } from "./board.js";

const W = BOARD.w - 0.34, H = BOARD.h - 0.34, SANS = "Archivo, sans-serif", MONO = "ui-monospace, Menlo, Consolas, monospace";

function keyShape() {
  const s = new Shape();
  s.absarc(0, 0.27, 0.17, -Math.PI * 0.36, Math.PI * 1.36, false);
  s.lineTo(-0.05, -0.42); s.lineTo(0.05, -0.47); s.lineTo(0.17, -0.42); s.lineTo(0.17, -0.34); s.lineTo(0.1, -0.31); s.lineTo(0.17, -0.27); s.lineTo(0.17, -0.18); s.lineTo(0.055, -0.15);
  const hole = new Path(); hole.absarc(0, 0.31, 0.065, 0, Math.PI * 2, true); s.holes.push(hole);
  return new ExtrudeGeometry(s, { depth: 0.035, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012, bevelSegments: 2, curveSegments: 18 });
}

export function makeVault(apps) {
  const g = new Group();
  add(g, slab(W, H, 0.17, 0.26, 0.03), paint.tray);
  const bed = flat(0.86, 1.26, 0.12), key = keyShape();
  const keys = apps.map((app, i) => {
    const x = ((i % COLS) - 2) * (CELL_W - 0.03), y = i < COLS ? 0.7 : -0.7;
    add(g, bed, new MeshStandardMaterial({ color: app.color, roughness: 0.75 }), x, y, 0.172, false);
    const k = add(g, key, paint.brass, x, y + 0.04, 0.186);
    k.rotation.z = (((i * 47) % 13) / 13 - 0.5) * 0.34;
    return k;
  });
  return { g, keys };
}

const ROW = [0.72, 0, -0.72], LEFT = 0.95;   // Allow, Ask, Block
const column = (i) => -W / 2 + LEFT + 0.32 + i * ((W - LEFT - 0.62) / 9);
export function makeRules(apps) {
  const g = new Group(), S = 260, c = canvas2d(Math.round((W - 0.2) * S), Math.round((H - 0.2) * S)), x = c.getContext("2d");
  const px = (v) => (v + (W - 0.2) / 2) * S, py = (v) => ((H - 0.2) / 2 - v) * S;
  x.fillStyle = "#f3e7d0"; x.fillRect(0, 0, c.width, c.height);
  x.textBaseline = "middle"; x.fillStyle = INK; x.font = `740 ${0.23 * S}px ${SANS}`;
  ["Allow", "Ask", "Block"].forEach((t, k) => {
    x.fillStyle = INK; x.fillText(t, px(-W / 2 + 0.3), py(ROW[k]));
    x.fillStyle = "#dccbad"; x.fillRect(px(-W / 2 + LEFT + 0.1), py(ROW[k]) - 2, px(W / 2 - 0.2) - px(-W / 2 + LEFT + 0.1), 4);
  });
  apps.forEach((app, i) => { x.fillStyle = INK; x.beginPath(); x.roundRect(px(column(i)) - 0.045 * S, py(ROW[0] + 0.12), 0.09 * S, (ROW[0] - ROW[2] + 0.24) * S, 0.045 * S); x.fill(); });
  add(g, slab(W, H, 0.17, 0.26, 0.03), paint.tray);
  add(g, flat(W - 0.2, H - 0.2, 0.18), new MeshStandardMaterial({ map: texture(c), roughness: 0.55 }), 0, 0, 0.172, false);
  const disc = new CylinderGeometry(0.155, 0.175, 0.15, 36).rotateX(Math.PI / 2), cap = new CylinderGeometry(0.07, 0.07, 0.02, 24).rotateX(Math.PI / 2);
  const knobs = apps.map((app, i) => {
    const k = new Group(); k.position.set(column(i), ROW[app.rule], 0.24); g.add(k);
    add(k, disc, new MeshStandardMaterial({ color: app.color, roughness: 0.4 })); add(k, cap, paint.dark, 0, 0, 0.08);
    return { k, y: ROW[app.rule], rule: app.rule, lift: 0 };
  });
  return {
    g, knobs,
    update(dt, asked, answer) {
      knobs.forEach((n, i) => {
        const rule = i === asked && answer ? (answer === "allow" ? 0 : 2) : n.rule;
        n.y = damp(n.y, ROW[rule], 11, dt); n.lift = damp(n.lift, i === asked ? 1 : 0, 9, dt);
        n.k.position.y = n.y; n.k.position.z = 0.24 + n.lift * 0.07; n.k.scale.setScalar(1 + n.lift * 0.32);
      });
    },
  };
}

const LINES = [
  ["18:42", "Claude Code", "ledger.get_month", "28 ms", "ok"], ["18:42", "Claude Code", "postbox.search_mail", "22 ms", "ok"],
  ["18:40", "Codex", "workbench.run_tests", "1,040 ms", "ok"], ["18:37", "Codex", "workbench.deploy", "", "refused"],
  ["18:31", "Gemini CLI", "recipes.get_recipe", "12 ms", "ok"], ["18:31", "Gemini CLI", "garden.what_to_water", "9 ms", "ok"],
  ["18:25", "OpenCode", "weather.forecast", "21 ms", "ok"], ["18:24", "OpenCode", "trips.train_times", "31 ms", "error"],
  ["18:20", "Claude Code", "photos.search_photos", "19 ms", "ok"], ["18:12", "Antigravity", "library.search_books", "11 ms", "ok"],
  ["18:11", "Antigravity", "chores.list_chores", "9 ms", "ok"], ["18:02", "Codex", "workbench.build", "640 ms", "ok"],
];
export function makeLog() {
  const g = new Group(), PW = 4.7, PL = 4.6, S = 230, c = canvas2d(PW * S, PL * S), x = c.getContext("2d"), map = new CanvasTexture(c);
  map.colorSpace = SRGBColorSpace; map.anisotropy = 8;
  add(g, slab(W, H, 0.17, 0.26, 0.03), paint.tray);
  const roll = add(g, new CylinderGeometry(0.33, 0.33, PW, 40).rotateZ(Math.PI / 2), new MeshStandardMaterial({ color: "#efe2ca", roughness: 0.85 }), 0, 1.02, 0.5);
  for (const s of [-1, 1]) { add(g, slab(0.1, 0.34, 0.62, 0.05, 0.02), paint.brass, s * (PW / 2 + 0.13), 1.02, 0.14); add(g, new CylinderGeometry(0.1, 0.1, 0.16, 20).rotateZ(Math.PI / 2), paint.dark, s * (PW / 2 + 0.02), 1.02, 0.5); }
  // the paper leaves the roll, lies on the tray and hangs over its front edge
  const N = 90, step = PL / N, pos = [], uv = [], index = [];
  let y = 1.02, z = 0.835, dir = Math.PI;
  for (let i = 0; i <= N; i++) {
    for (const e of [-1, 1]) { pos.push(e * PW / 2, y, z); uv.push(e * 0.5 + 0.5, 1 - i / N); }
    if (i < N) { const a = i * 2; index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); }
    if (i * step < 0.44) dir += step / 0.335;                                   // round the roll
    else dir += ((y > -1.6 ? Math.PI : Math.PI * 1.24) - dir) * 0.2;            // flat on the tray, then over the edge
    y += Math.cos(dir) * step; z += Math.sin(dir) * step;
    if (y > -1.6) z = Math.max(z, 0.186);
  }
  const paper = new BufferGeometry();
  paper.setAttribute("position", new BufferAttribute(new Float32Array(pos), 3)); paper.setAttribute("uv", new BufferAttribute(new Float32Array(uv), 2)); paper.setIndex(index); paper.computeVertexNormals();
  const sheet = new Mesh(paper, new MeshStandardMaterial({ map, roughness: 0.85, side: DoubleSide })); sheet.castShadow = sheet.receiveShadow = true; g.add(sheet);
  let first = null;
  const draw = () => {
    x.fillStyle = "#fbf4e6"; x.fillRect(0, 0, c.width, c.height); x.textBaseline = "middle";
    const lines = [...(first ? [first] : []), ...LINES];
    for (let i = 0; i < 12; i++) {
      const l = lines[i], yy = (0.98 + i * 0.29) * S; if (!l) break;
      const bad = l[4] !== "ok" && l[4] !== "allowed once";
      x.font = `500 ${0.125 * S}px ${MONO}`; x.fillStyle = "#8a7568"; x.textAlign = "left"; x.fillText(l[0], 0.22 * S, yy);
      x.fillStyle = INK; x.fillText(l[2], 1.74 * S, yy); x.font = `620 ${0.135 * S}px ${SANS}`; x.fillText(l[1], 0.78 * S, yy);
      x.textAlign = "right"; x.font = `500 ${0.125 * S}px ${MONO}`; x.fillStyle = "#8a7568"; x.fillText(l[3], 4.02 * S, yy);
      x.fillStyle = bad ? "#b3261c" : INK; x.fillText(l[4] === "allowed once" ? "ok" : l[4], (PW - 0.14) * S, yy);
      x.fillStyle = "#e9dcc4"; x.fillRect(0.22 * S, yy + 0.145 * S, (PW - 0.36) * S, 2);
    }
    map.needsUpdate = true;
  };
  draw();
  return { g, roll, feed(k) { const rows = Math.max(1, Math.round(N * k)); paper.setDrawRange(0, rows * 6); roll.rotation.x = k * 7; }, write(line) { first = line; draw(); } };
}
