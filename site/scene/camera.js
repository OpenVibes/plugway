// Where the camera stands at each rest of the story, worked out from the window and the room the words leave.
import { Vector3 } from "../vendor/three.js";
import { lerp } from "./kit.js";
import { socketAt } from "./board.js";

// from, to: the scroll positions it rests between. at: the point it looks at. az, el: from where, in degrees.
// fit: the width and height that must be in the picture. box: the part of the window it may use (left, top, right, bottom).
const plan = {
  wide: (room) => [
    { from: 0, to: 0.18, at: [0.1, 0.2, 0], az: -9, el: 50, fit: [6.7, 3.6], box: room.board },
    { from: 1.0, to: 1.5, at: [0, 0, 14], az: 0, el: 63, fit: [12.6, 7.1], box: [0.02, 0.29, 0.98, 1.0] },
    { from: 2.55, to: 2.8, at: [2.75, 0.2, 0], az: 0, el: 58, fit: [11.9, 3.9], box: [0.04, 0.36, 0.96, 0.98] },
    { from: 3.35, to: 4.15, at: [-0.9, 0.2, -0.1], az: 20, el: 47, fit: [4.7, 3.6], box: [0.42, 0.04, 1.04, 1.0] },
    { from: 4.85, to: 5.25, at: [0.1, 1.75, -0.5], az: -4, el: 40, fit: [7.1, 6.2], box: [0.4, 0.05, 0.99, 0.98], away: 6 },
    { from: 5.6, to: 6.1, at: [0, 0.75, 0], az: -4, el: 47, fit: [6.4, 4.2], box: [0.4, 0.05, 0.99, 0.95], away: 6 },
    { from: 6.45, to: 6.8, at: [0, 0.45, 0.45], az: -4, el: 44, fit: [6.4, 4.6], box: [0.4, 0.03, 0.99, 0.98], away: 6 },
    { from: 7.3, to: 7.32, at: [0, 0.2, 0], az: 0, el: 62, fit: [6.6, 4], box: [0.1, 0.08, 0.9, 0.92] },
    { from: 7.85, to: 99, at: forehead, az: 0, el: 86, fit: [0.34, 0.1], box: [0, 0, 1, 1] },
  ],
  tall: (room) => [
    { from: 0, to: 0.18, at: [0.95, 0.2, 0], az: -14, el: 50, fit: [4.0, 3.9], box: room.board },
    { from: 1.0, to: 1.5, at: [0, 0, 13.75], az: 0, el: 64, fit: [5.9, 8.9], box: [0.0, 0.3, 1.0, 0.99] },
    { from: 2.55, to: 2.8, at: [0, 0.2, 2.1], az: 0, el: 62, fit: [6.4, 7.4], box: [0.0, 0.34, 1.0, 0.99] },
    { from: 3.35, to: 4.15, at: [0, 0.2, -0.2], az: 16, el: 48, fit: [3.7, 3.6], box: [0.0, 0.42, 1.0, 1.0] },
    { from: 4.85, to: 5.25, at: [0, 1.7, -0.5], az: -4, el: 42, fit: [6.6, 6], box: [0.0, 0.38, 1.0, 0.98], away: 11 },
    { from: 5.6, to: 6.1, at: [0, 0.7, 0], az: -4, el: 52, fit: [6.4, 3.8], box: [0.0, 0.62, 1.0, 0.98], away: 19 },
    { from: 6.45, to: 6.8, at: [0, 0.45, 0.45], az: -4, el: 52, fit: [6.4, 4.6], box: [0.0, 0.4, 1.0, 0.98], away: 11 },
    { from: 7.3, to: 7.32, at: [0, 0.2, 0], az: 0, el: 62, fit: [6.6, 4], box: [0.02, 0.1, 0.98, 0.9] },
    { from: 7.85, to: 99, at: forehead, az: 0, el: 86, fit: [0.16, 0.2], box: [0, 0, 1, 1] },
  ],
  low: (room) => [
    { from: 0, to: 0.18, at: [0.2, 0.2, 0], az: -9, el: 52, fit: [6.2, 3.6], box: room.board },
    { from: 1.0, to: 1.5, at: [0, 0, 14], az: 0, el: 64, fit: [12.8, 7.4], box: [0.42, 0.02, 1.0, 0.98] },
    { from: 2.55, to: 2.8, at: [2.75, 0.2, 0], az: 0, el: 58, fit: [12.2, 3.9], box: [0.43, 0.1, 0.99, 0.95] },
    { from: 3.35, to: 4.15, at: [-0.7, 0.2, -0.2], az: 20, el: 48, fit: [5.0, 3.6], box: [0.46, 0.0, 1.04, 1.0] },
    { from: 4.85, to: 5.25, at: [0, 1.7, -0.5], az: -4, el: 42, fit: [6.6, 6], box: [0.42, 0.02, 0.99, 0.98], away: 6 },
    { from: 5.6, to: 6.1, at: [0, 0.7, 0], az: -4, el: 50, fit: [6.4, 4.2], box: [0.42, 0.02, 0.99, 0.98], away: 6 },
    { from: 6.45, to: 6.8, at: [0, 0.45, 0.45], az: -4, el: 46, fit: [6.4, 4.6], box: [0.42, 0.02, 0.99, 0.98], away: 6 },
    { from: 7.3, to: 7.32, at: [0, 0.2, 0], az: 0, el: 62, fit: [6.6, 4], box: [0.1, 0.05, 0.9, 0.95] },
    { from: 7.85, to: 99, at: forehead, az: 0, el: 86, fit: [0.34, 0.1], box: [0, 0, 1, 1] },
  ],
};
const mid = socketAt(2), forehead = [mid.x - 0.06, 0.6, -(mid.y + 0.27)];   // blank ivory above one socket's eyes

export function shots(layout, room, fov, aspect) {
  const tan = Math.tan((fov * Math.PI) / 360);
  const list = plan[layout](room).map((s) => {
    const w = s.box[2] - s.box[0], h = s.box[3] - s.box[1];
    return { ...s, at: new Vector3(...s.at), d: Math.max(s.fit[0] / (w * 2 * tan * aspect), s.fit[1] / (h * 2 * tan)), x: (s.box[0] + s.box[2]) / 2 - 0.5, y: (s.box[1] + s.box[3]) / 2 - 0.5, away: s.away || 6 };
  });
  const target = new Vector3();
  return {
    target, away: 6,
    aim(camera, u, view) {
      let i = list.findIndex((s) => u <= s.to); if (i < 0) i = list.length - 1;
      const b = list[i], a = list[Math.max(0, i - 1)];
      let t = i === 0 || u >= b.from ? 1 : (u - a.to) / (b.from - a.to); t = t * t * t * (t * (t * 6 - 15) + 10);
      const az = (lerp(a.az, b.az, t) * Math.PI) / 180, el = (lerp(a.el, b.el, t) * Math.PI) / 180, d = Math.exp(lerp(Math.log(a.d), Math.log(b.d), t));
      target.lerpVectors(a.at, b.at, t); this.away = lerp(a.away, b.away, t);
      camera.position.set(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).multiplyScalar(d).add(target);
      camera.near = Math.min(1.5, Math.max(0.05, d * 0.06));      // thin layers flicker when the near plane is closer than it has to be
      camera.setViewOffset(view.w, view.h, -lerp(a.x, b.x, t) * view.w, -lerp(a.y, b.y, t) * view.h, view.w, view.h);
      camera.lookAt(target); camera.updateMatrixWorld();
    },
  };
}
