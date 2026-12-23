// The extension board, the plugs that go into it, the agents on the other end and the one cable between them.
import { Group, MeshStandardMaterial, MeshPhysicalMaterial, CylinderGeometry, ExtrudeGeometry, Shape } from "../vendor/three.js";
import { add, flat, label, rounded, slab, INK, IVORY, RIM } from "./kit.js";
import { faceGeometry, faceMaterial, PLATE } from "./sock.js";

export const COLS = 5, CELL_W = 1.06, CELL_H = 1.5;
export const BOARD = { w: COLS * CELL_W + 0.46, h: CELL_H * 2 + 0.46, base: 0.2, lid: 0.27 };
const FACE_UP = 0.27, ROCKER_AT = -0.565;
/** The middle of socket i on the board. */
const cell = (i) => ({ x: ((i % COLS) - (COLS - 1) / 2) * CELL_W, y: (i < COLS ? 0.5 : -0.5) * CELL_H + 0.06 });
export const socketAt = (i) => { const c = cell(i); return { x: c.x, y: c.y + FACE_UP }; };
export const rockerAt = (i) => { const c = cell(i); return { x: c.x, y: c.y + ROCKER_AT }; };

export const paint = {
  ivory: new MeshPhysicalMaterial({ color: "#efe1c9", roughness: 0.4, clearcoat: 0.25, clearcoatRoughness: 0.5 }),
  rim: new MeshStandardMaterial({ color: RIM, roughness: 0.6 }),
  dark: new MeshStandardMaterial({ color: "#1c060b", roughness: 0.5, metalness: 0.1 }),
  tray: new MeshStandardMaterial({ color: "#5d1522", roughness: 0.55, metalness: 0.15 }),
  brass: new MeshStandardMaterial({ color: "#e9b979", roughness: 0.32, metalness: 0.62 }),
  rocker: new MeshPhysicalMaterial({ color: "#7d1a2c", roughness: 0.35, clearcoat: 0.5, clearcoatRoughness: 0.3 }),
};

function rockerGeometry() {
  const s = new Shape(); s.moveTo(-0.215, -0.05); s.lineTo(0.215, -0.05); s.lineTo(0.215, 0.045); s.lineTo(0, 0.1); s.lineTo(-0.215, 0.045); s.closePath();
  const g = new ExtrudeGeometry(s, { depth: 0.16, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012, bevelSegments: 2, curveSegments: 1 });
  return g.translate(0, 0, -0.08).rotateX(Math.PI / 2);
}

export function makeBoard() {
  const board = new Group(), lid = new Group(), base = new Group();
  board.rotation.x = -Math.PI / 2;            // built standing, laid on its back
  board.add(base, lid);
  add(base, slab(BOARD.w, BOARD.h, BOARD.base, 0.36, 0.05), paint.ivory);
  add(base, flat(BOARD.w - 0.24, BOARD.h - 0.24, 0.28), paint.dark, 0, 0, BOARD.base + 0.001, false);
  add(lid, slab(BOARD.w, BOARD.h, BOARD.lid, 0.36, 0.07), paint.ivory);
  // the seam between the halves, and the ring the cable comes out of
  add(lid, slab(BOARD.w - 0.03, BOARD.h - 0.03, 0.03, 0.34, 0.01), paint.rim, 0, 0, -0.012);
  const relief = add(base, new CylinderGeometry(0.13, 0.17, 0.34, 28).rotateZ(-Math.PI / 2), paint.ivory, BOARD.w / 2 + 0.14, 0, 0.2);
  relief.castShadow = true;

  const faces = faceGeometry(), plate = slab(PLATE, PLATE, 0.05, 0.19, 0.02), well = flat(PLATE + 0.045, PLATE + 0.045, 0.21);
  const frame = flat(0.52, 0.245, 0.06), tip = rockerGeometry(), top = BOARD.lid;
  const wellPaint = new MeshStandardMaterial({ color: "#d8c5a4", roughness: 0.7 });
  const sockets = Array.from({ length: COLS * 2 }, (_, i) => {
    const at = socketAt(i), r = rockerAt(i), face = faceMaterial();
    add(lid, well, wellPaint, at.x, at.y, top + 0.001, false);
    add(lid, plate, paint.ivory, at.x, at.y, top);
    add(lid, faces, face, at.x, at.y, top + 0.0515, false);
    add(lid, frame, paint.dark, r.x, r.y, top + 0.001, false);
    const rocker = add(lid, tip, paint.rocker, r.x, r.y, top + 0.035);
    return { face, rocker, tip: -1 };
  });
  const word = label("Plugway", { w: 1.2, h: 0.2, size: 0.15, ink: "#b39a76", weight: 750 });
  add(lid, flat(1.2, 0.2, 0.02), new MeshStandardMaterial({ map: word, transparent: true, roughness: 0.5 }), -BOARD.w / 2 + 0.85, -BOARD.h / 2 + 0.17, top + 0.002, false);
  return { board, lid, base, sockets };
}

/** An app is a plug you can plug into: pins below, and on its back the same three holes. */
export function makePlug(app) {
  const g = new Group(), color = new MeshPhysicalMaterial({ color: app.color, roughness: 0.42, clearcoat: 0.3, clearcoatRoughness: 0.45 });
  add(g, plugBody, color, 0, -0.1, 0);
  add(g, plugPlate, paint.ivory, 0, 0, 0.162);
  const face = faceMaterial();
  add(g, plugFace, face, 0, 0, 0.1935, false);
  const name = label(app.name, { w: 0.86, h: 0.2, size: 0.152, ink: INK, weight: 760 });
  add(g, nameSheet, new MeshStandardMaterial({ map: name, transparent: true, roughness: 0.5 }), 0, -0.525, 0.1615, false);
  for (const [x, y, r] of [[-0.177, 0.045, 0.045], [0.177, 0.045, 0.045], [0, -0.155, 0.065]]) add(g, new CylinderGeometry(r, r, 0.34, 16).rotateX(Math.PI / 2), paint.brass, x, y, -0.15);
  return { g, face };
}
const plugBody = slab(0.94, 1.12, 0.16, 0.2, 0.035), plugPlate = slab(PLATE, PLATE, 0.03, 0.19, 0.012), plugFace = faceGeometry(), nameSheet = flat(0.86, 0.2, 0.02);

export const AGENT = { w: 2.15, h: 0.6, pitch: 0.64 };
const agentBody = slab(AGENT.w, AGENT.h, 0.3, 0.13, 0.04), agentSheet = flat(AGENT.w - 0.12, AGENT.h - 0.12, 0.06), agentBar = slab(0.2, AGENT.pitch + 0.02, 0.24, 0.02, 0.012);
export function makeAgent(name) {
  const g = new Group();
  add(g, agentBody, paint.dark);
  const map = label(name, { w: AGENT.w - 0.12, h: AGENT.h - 0.12, size: 0.235, ink: IVORY, weight: 640 });
  add(g, agentSheet, new MeshStandardMaterial({ map, transparent: true, roughness: 0.6 }), 0, 0, 0.3015, false);
  const bar = add(g, agentBar, paint.brass, -AGENT.w / 2 - 0.02, 0, 0.02);
  return { g, bar };
}

/** The plug at the end of the board's own cable. It points along +x; its cable comes in at the origin. */
export function makeEnd() {
  const g = new Group();
  add(g, new CylinderGeometry(0.17, 0.1, 0.3, 24).rotateZ(-Math.PI / 2), paint.ivory, 0.13, 0, 0);
  add(g, new ExtrudeGeometry(rounded(0.36, 0.52, 0.15), { depth: 0.36, bevelEnabled: true, bevelSize: 0.05, bevelThickness: 0.05, bevelSegments: 5, curveSegments: 10 }).rotateY(Math.PI / 2).rotateX(Math.PI / 2), paint.ivory, 0.3, 0, 0);
  for (const [y, z, r] of [[-0.13, -0.06, 0.04], [0.13, -0.06, 0.04], [0, 0.09, 0.055]]) add(g, new CylinderGeometry(r, r, 0.34, 16).rotateZ(Math.PI / 2), paint.brass, 0.86, y, z);
  return g;
}
