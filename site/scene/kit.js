// Shapes, textures and small sums that every part of the scene uses.
import { ExtrudeGeometry, ShapeGeometry, Shape, CanvasTexture, SRGBColorSpace, Mesh } from "../vendor/three.js";

export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const lerp = (a, b, t) => a + (b - a) * t;
export const ramp = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
export const damp = (a, b, rate, dt) => lerp(a, b, 1 - Math.exp(-rate * dt));

export const INK = "#2a0810", IVORY = "#f6ecda", RIM = "#c9b08f", COPPER = "#c98255", LAMP = "#ffa63d", OXBLOOD = "#4a0d18";

export function rounded(w, h, r) {
  const s = new Shape(), x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.absarc(x + w - r, y + r, r, -Math.PI / 2, 0);
  s.lineTo(x + w, y + h - r); s.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2);
  s.lineTo(x + r, y + h); s.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
  s.lineTo(x, y + r); s.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5);
  return s;
}

/** A slab with soft edges: w by h in the x-y plane, standing on z = 0 and d thick. */
export function slab(w, h, d, r, bevel = 0.03) {
  const g = new ExtrudeGeometry(rounded(w - bevel * 2, h - bevel * 2, Math.max(0.01, r - bevel)), {
    depth: Math.max(0.001, d - bevel * 2), bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 4, curveSegments: 10,
  });
  return g.translate(0, 0, bevel);
}

/** A flat rounded sheet whose picture fills it from edge to edge. */
export function flat(w, h, r) {
  const g = new ShapeGeometry(rounded(w, h, r), 10), p = g.attributes.position, uv = g.attributes.uv;
  for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / w + 0.5, p.getY(i) / h + 0.5);
  return g;
}

export const canvas2d = (w, h) => Object.assign(document.createElement("canvas"), { width: w, height: h });

export function texture(c, aniso = 8) {
  const t = new CanvasTexture(c);
  t.colorSpace = SRGBColorSpace; t.anisotropy = aniso;
  return t;
}

/** One line of text, as wide as the sheet it goes on. */
export function label(text, { w, h, size, ink, ground, weight = 700, align = "center", stretch = "expanded", scale = 220 }) {
  const c = canvas2d(Math.round(w * scale), Math.round(h * scale)), x = c.getContext("2d");
  if (ground) { x.fillStyle = ground; x.fillRect(0, 0, c.width, c.height); }
  x.font = `${weight} ${size * scale}px Archivo, sans-serif`;
  if ("fontStretch" in x) x.fontStretch = stretch;
  x.fillStyle = ink; x.textBaseline = "middle"; x.textAlign = align;
  x.fillText(text, align === "center" ? c.width / 2 : size * scale * 0.5, c.height * 0.53, c.width * 0.94);
  return texture(c);
}

export function add(parent, geometry, material, x = 0, y = 0, z = 0, shadow = true) {
  const m = new Mesh(geometry, material);
  m.position.set(x, y, z); m.castShadow = shadow; m.receiveShadow = true;
  parent.add(m);
  return m;
}
