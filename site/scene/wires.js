// Every cable in the scene. A cable is a curve through six points plus some slack; the graphics card bends the tube,
// so fifty of them can be pulled tight, let go and rolled up at once.
import { InstancedBufferGeometry, InstancedBufferAttribute, BufferAttribute, Mesh, MeshStandardMaterial, MeshDepthMaterial, RGBADepthPacking, DynamicDrawUsage, Color } from "../vendor/three.js";

const CURVE = /* glsl */ `
attribute vec3 a0; attribute vec3 a1; attribute vec3 a2; attribute vec3 a3; attribute vec3 a4; attribute vec3 a5;
attribute vec4 slack; attribute vec4 span;   // slack: size, turns, start, radius; span: from, to, swallow at, swallow size
vec3 along(float t) {
  float s = 1.0 - t, s2 = s * s, t2 = t * t;
  vec3 p = a0 * s2 * s2 * s + a1 * 5.0 * s2 * s2 * t + a2 * 10.0 * s2 * s * t2 + a3 * 10.0 * s2 * t2 * t + a4 * 5.0 * s * t2 * t2 + a5 * t2 * t2 * t;
  float w = smoothstep(0.02, 0.3, t) * smoothstep(0.98, 0.7, t) * slack.x, f = slack.y * t * 6.283 + slack.z;
  return p + vec3(sin(f), 0.32 * sin(f * 1.7 + 1.0) + 0.3, cos(f * 1.13)) * w;
}`;
const BEND = /* glsl */ `
float wt = mix(span.x, span.y, position.x);
vec3 at = along(wt), ahead = normalize(along(min(wt + 0.004, 1.0)) - along(max(wt - 0.004, 0.0)) + vec3(0.00001));
vec3 side = normalize(cross(ahead, vec3(0.02, 1.0, 0.013))), top = cross(side, ahead);
vec3 out1 = side * position.y + top * position.z;
float fat = slack.w * (1.0 + span.w * exp(-pow((wt - span.z) / 0.035, 2.0))) * step(0.0005, span.y - span.x);`;

function bend(shader, lit) {
  shader.vertexShader = CURVE + "\n" + shader.vertexShader;
  if (lit) shader.vertexShader = shader.vertexShader.replace("#include <beginnormal_vertex>", BEND + "\nvec3 objectNormal = out1;");
  shader.vertexShader = shader.vertexShader.replace("#include <begin_vertex>", (lit ? "" : BEND) + "\nvec3 transformed = at + out1 * fat;");
}

export class Wires {
  constructor(count, { segments = 56, sides = 7, striped = false, colors = [] } = {}) {
    const g = new InstancedBufferGeometry(), pos = [], index = [];
    for (let i = 0; i <= segments; i++) for (let k = 0; k <= sides; k++) { const a = (k / sides) * Math.PI * 2; pos.push(i / segments, Math.cos(a), Math.sin(a)); }
    for (let i = 0; i < segments; i++) for (let k = 0; k < sides; k++) { const a = i * (sides + 1) + k, b = a + sides + 1; index.push(a, b, a + 1, b, b + 1, a + 1); }
    g.setAttribute("position", new BufferAttribute(new Float32Array(pos), 3));
    g.setAttribute("normal", new BufferAttribute(new Float32Array(pos), 3));
    g.setIndex(index); g.instanceCount = count;
    const own = (name, n) => { const a = new InstancedBufferAttribute(new Float32Array(count * n), n); a.setUsage(DynamicDrawUsage); g.setAttribute(name, a); return a; };
    this.points = [0, 1, 2, 3, 4, 5].map((k) => own("a" + k, 3));
    this.slack = own("slack", 4); this.span = own("span", 4);
    const tint = own("tint", 3), c = new Color();
    for (let i = 0; i < count; i++) { c.set(colors[i % colors.length] || "#c98255"); tint.setXYZ(i, c.r, c.g, c.b); }
    const m = new MeshStandardMaterial(striped ? { roughness: 0.55, metalness: 0.1 } : { roughness: 0.34, metalness: 0.75 });
    m.onBeforeCompile = (s) => {
      bend(s, true);
      s.vertexShader = "attribute vec3 tint; varying vec3 vTint; varying vec2 vRound;\n" + s.vertexShader.replace("#include <fog_vertex>", "vTint = tint; vRound = vec2(wt, position.y);");
      s.fragmentShader = "varying vec3 vTint; varying vec2 vRound;\n" + s.fragmentShader.replace("#include <color_fragment>", striped
        ? "float turn = fract(vRound.x * 58.0 + asin(clamp(vRound.y, -1.0, 1.0)) * 0.22); float w = fwidth(vRound.x * 58.0) + 0.02; float cu = smoothstep(0.62 - w, 0.62 + w, turn) * smoothstep(1.0, 1.0 - w, turn); diffuseColor.rgb = mix(vec3(0.92, 0.83, 0.70), vec3(0.58, 0.223, 0.09), cu);"
        : "diffuseColor.rgb = vTint;");
    };
    m.customProgramCacheKey = () => (striped ? "cable" : "wire");
    this.mesh = new Mesh(g, m);
    this.mesh.frustumCulled = false; this.mesh.castShadow = true; this.mesh.receiveShadow = !striped;
    const depth = new MeshDepthMaterial({ depthPacking: RGBADepthPacking });
    depth.onBeforeCompile = (s) => bend(s, false); depth.customProgramCacheKey = () => "wire-depth";
    this.mesh.customDepthMaterial = depth;
  }
  point(i, k, v) { this.points[k].setXYZ(i, v.x, v.y, v.z); }
  set(i, slack, turns, start, radius, from, to, swallow = 0, size = 0) { this.slack.setXYZW(i, slack, turns, start, radius); this.span.setXYZW(i, from, to, swallow, size); }
  flush() { for (const a of [...this.points, this.slack, this.span]) a.needsUpdate = true; }
}
