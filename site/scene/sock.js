// Sock's face, drawn by the graphics card: two eyes, a mouth and a lamp, cut into an ivory plate as real holes.
// The numbers are those of brand/README.md, moved so that the plate's middle is 0,0 (88 units across, y up).
import { MeshStandardMaterial, Vector2 } from "../vendor/three.js";
import { flat } from "./kit.js";

export const PLATE = 0.8;
export const faceGeometry = () => flat(PLATE - 0.05, PLATE - 0.05, 0.165);
const UNITS = (88 * (PLATE - 0.05)) / PLATE;

const HEAD = /* glsl */ `
varying vec2 vFace; varying vec3 vLook;
uniform vec2 uEyes; uniform vec2 uGaze; uniform float uMouth; uniform float uLamp;
float box(vec2 p, vec2 b) { float r = min(b.x, b.y); vec2 q = abs(p) - b + r; return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r; }
float holes(vec2 p) {
  vec2 g = uGaze * vec2(3.4, 3.0);
  float l = box(p - vec2(-19.5, 5.0) - g, vec2(9.0 - 0.5 * uEyes.x, mix(2.7, 8.5, uEyes.x)));
  float r = box(p - vec2(19.5, 5.0) - g, vec2(9.0 - 0.5 * uEyes.y, mix(2.7, 8.5, uEyes.y)));
  float m = min(uMouth, 1.0), yawn = max(uMouth - 1.0, 0.0);
  float o = box(p - vec2(0.0, -17.0) - g * 0.6, vec2(mix(4.5, 11.5, m) - 2.5 * yawn, mix(4.5, 11.5, m) + 3.0 * yawn));
  return min(min(l, r), o);
}`;
const BODY = /* glsl */ `
vec2 p = (vFace - 0.5) * ${UNITS.toFixed(2)};
vec3 look = normalize(vLook);
float edge = holes(p), px = max(fwidth(edge), 0.0001);
float inside = smoothstep(px * 0.5, -px * 0.5, edge);
diffuseColor.rgb *= 1.0 - 0.2 * smoothstep(2.6, 0.0, edge) * (1.0 - inside);
if (inside > 0.0) {
  // walk into the hole along the line of sight and see whether the wall or the bottom comes first
  vec2 slope = -look.xy / max(look.z, 0.25) * 11.0; float wall = 1.0;
  for (int i = 1; i <= 8; i++) { float k = float(i) / 8.0; if (holes(p + slope * k) > 0.0) { wall = k; break; } }
  vec3 deep = wall < 1.0 ? mix(vec3(0.150, 0.062, 0.050), vec3(0.020, 0.004, 0.006), smoothstep(0.0, 0.8, wall)) : vec3(0.0095, 0.0018, 0.0030);
  diffuseColor.rgb = mix(diffuseColor.rgb, deep, inside);
}
float d = length(p - vec2(28.0, 28.0)), ap = max(fwidth(d), 0.0001);
float ring = smoothstep(8.25 + ap * 0.5, 8.25 - ap * 0.5, d), lens = smoothstep(6.0 + ap * 0.5, 6.0 - ap * 0.5, d);
diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.023, 0.0024, 0.0052), ring);
diffuseColor.rgb = mix(diffuseColor.rgb, mix(vec3(0.156, 0.070, 0.064), vec3(0.30, 0.12, 0.02), uLamp), lens);
float lit = lens * (0.82 + 0.35 * smoothstep(6.0, 0.0, d)) + (1.0 - ring) * (1.0 - inside) * 0.24 * exp(-(d - 8.0) * 0.17);`;

export function faceMaterial() {
  const uniforms = { uEyes: { value: new Vector2(1, 1) }, uGaze: { value: new Vector2() }, uMouth: { value: 1 }, uLamp: { value: 1 } };
  const m = new MeshStandardMaterial({ color: "#f6ecda", roughness: 0.42, metalness: 0 });
  m.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, uniforms);
    s.vertexShader = "varying vec2 vFace; varying vec3 vLook;\n" + s.vertexShader.replace("#include <begin_vertex>",
      "#include <begin_vertex>\nvFace = uv; vLook = (inverse(modelMatrix) * vec4(cameraPosition, 1.0)).xyz - position;");
    s.fragmentShader = HEAD + "\n" + s.fragmentShader
      .replace("#include <color_fragment>", "#include <color_fragment>\n" + BODY)
      .replace("#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 1.0, inside);")
      .replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\ntotalEmissiveRadiance += vec3(1.0, 0.381, 0.047) * lit * uLamp;");
  };
  m.customProgramCacheKey = () => "sock";
  m.face = uniforms;
  return m;
}

/** The state of one Sock, and the way it gets from one mood to the next. */
export class Mood {
  constructor(i) { Object.assign(this, { on: 0, waking: 0, open: 0, open2: 0, mouth: 0, lamp: 0, gx: 0, gy: 0, wink: 1, next: 1 + i * 0.7 + Math.random() * 5 }); }
  update(dt, time, gazeX, gazeY, pace = 9) {
    const step = (a, b, rate) => a + (b - a) * (1 - Math.exp(-rate * dt));
    this.next -= dt;
    if (this.next < 0) this.next = 4 + Math.random() * 5;
    const lid = this.on > 0.5 && this.next < 0.14 ? Math.abs(this.next - 0.07) / 0.07 : 1;
    this.open = step(this.open, Math.max(this.on, this.waking), pace); this.open2 = step(this.open2, this.on, pace);
    this.mouth = step(this.mouth, this.waking > 0.5 ? 1.8 : this.on, pace);
    this.lamp = step(this.lamp, this.waking > 0.5 ? (Math.sin(time * 9) > 0 ? 1 : 0.05) : this.on, 16);
    this.gx = step(this.gx, gazeX * this.open, 7); this.gy = step(this.gy, gazeY * this.open, 7);
    this.lid = lid;
  }
  show(face) {
    face.uEyes.value.set(this.open * this.lid, this.open2 * this.lid); face.uMouth.value = this.mouth;
    face.uLamp.value = this.lamp; face.uGaze.value.set(this.gx, this.gy);
  }
}
