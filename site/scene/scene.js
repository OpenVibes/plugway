// The whole story in one scene. The page gives it a scroll position `u` (in screens from the top of the story);
// everything on screen follows from that number, the pointer and the switches.
import {
  WebGLRenderer, Scene, PerspectiveCamera, Mesh, Vector2, Vector3, Quaternion, Euler, Raycaster, Plane, ShadowMaterial, PlaneGeometry,
  DirectionalLight, HemisphereLight, PMREMGenerator, SRGBColorSpace, NeutralToneMapping, PCFShadowMap, RoomEnvironment, MeshBasicMaterial, CanvasTexture,
} from "../vendor/three.js";
import { canvas2d, clamp, damp, lerp, ramp } from "./kit.js";
import { AGENT, BOARD, COLS, makeAgent, makeBoard, makeEnd, makePlug, rockerAt, socketAt } from "./board.js";
import { makeLog, makeRules, makeVault } from "./layers.js";
import { Mood } from "./sock.js";
import { Wires } from "./wires.js";
import { shots } from "./camera.js";

const FOV = 26, SHELF = BOARD.base + BOARD.lid, FAR = 14;   // FAR: how far in front of the board the tangle lies
const REACH = 1.06, HERO_TURN = Math.PI * 0.93;   // the headline's plug: from its cable to the tips of its pins, and which way it points
const CURVES = {
  wide: [[[2.6, 0, -0.1], [6.2, 0, 2.6], [2.2, 1.6, 2.4], [1.3, 0, 0.1]], [[0.8, 0, 0], [0.5, 0, 1.5], [0.5, 0, -1.5], [0.8, 0, 0]]],
  tall: [[[1.6, 0, 0], [2.6, 0, 2.2], [2.4, 0.8, 1.2], [1.0, 0, 0]], [[0.8, 0, 0], [1.6, 0, 2.4], [4.6, 0, -0.9], [1.1, 0, 0]]],
};
const ASKED = 2;   // the app the story is about: Ledger

export async function createScene({ canvas, apps, agents }) {
  const renderer = new WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "high-performance" });
  renderer.outputColorSpace = SRGBColorSpace; renderer.toneMapping = NeutralToneMapping;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = PCFShadowMap;
  const small = Math.min(screen.width, screen.height) < 700;
  let dpr = Math.min(devicePixelRatio || 1, small ? 1.75 : 2);

  const scene = new Scene(), camera = new PerspectiveCamera(FOV, 1, 0.05, 200);
  const pm = new PMREMGenerator(renderer);
  scene.environment = pm.fromScene(new RoomEnvironment(), 0.03).texture; pm.dispose();
  const sun = new DirectionalLight("#fff1dd", 2.5), sky = new HemisphereLight("#ffe9dc", "#3a0912", 0.5);
  sun.castShadow = true; sun.shadow.mapSize.setScalar(small ? 1024 : 2048); sun.shadow.radius = 4; sun.shadow.bias = -0.0005; sun.shadow.normalBias = 0.025;
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 8, bottom: -8, near: 1, far: 34 });
  scene.add(sun, sun.target, sky);

  const { board, lid, base, sockets } = makeBoard(); scene.add(board);
  const plugs = apps.map((a) => { const p = makePlug(a); scene.add(p.g); return p; });
  const people = agents.map((n) => { const a = makeAgent(n); scene.add(a.g); return a; });
  const end = makeEnd(); scene.add(end);
  const vault = makeVault(apps), rules = makeRules(apps), log = makeLog();
  board.add(vault.g, rules.g, log.g);
  const moods = apps.map((_, i) => new Mood(i)), wanted = apps.map(() => true);

  const N = apps.length * agents.length;
  const wires = new Wires(N, { segments: small ? 40 : 60, sides: small ? 6 : 7, colors: ["#c98255", "#d2905f", "#b8713f", "#d99a70", "#c07a4b"] });
  const cable = new Wires(1, { segments: 260, sides: 14, striped: true });
  scene.add(wires.mesh, cable.mesh);
  let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const loose = Array.from({ length: N }, () => ({ size: 0.35 + rnd() * 0.75, turns: 0.9 + rnd() * 1.5, start: rnd() * 6.3, a: rnd() - 0.5, b: rnd() - 0.5, c: rnd() - 0.5, d: rnd() - 0.5, h: rnd() }));

  let floor = new Mesh(new PlaneGeometry(90, 90).rotateX(-Math.PI / 2), new ShadowMaterial({ color: "#14020a", opacity: 0.55 }));
  floor.receiveShadow = true; scene.add(floor);
  if (!shadowsWork()) {        // seen in Safari on iPhone: every shadow lookup says "dark"
    renderer.shadowMap.enabled = false; sun.castShadow = false; scene.remove(floor);
    const c = canvas2d(512, 384), x = c.getContext("2d");
    x.shadowColor = "#14020a"; x.shadowBlur = 40; x.shadowOffsetX = 1000; x.beginPath(); x.roundRect(70 - 1000, 60, 372, 264, 40); x.fill();
    floor = new Mesh(new PlaneGeometry(BOARD.w * 1.42, BOARD.h * 1.5).rotateX(-Math.PI / 2), new MeshBasicMaterial({ map: new CanvasTexture(c), transparent: true, opacity: 0.8, depthWrite: false }));
    floor.position.set(0.16, 0.004, 0.16); scene.add(floor);
  }
  /** Draw nothing but the empty floor: it must come out clear. */
  function shadowsWork() {
    const seen = scene.children.filter((o) => o !== floor && !o.isLight && o.visible), gl = renderer.getContext(), px = new Uint8Array(4);
    for (const o of seen) o.visible = false;
    renderer.setSize(16, 16, false); camera.position.set(0, 9, 0.01); camera.lookAt(0, 0, 0);
    renderer.render(scene, camera); gl.readPixels(8, 8, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
    for (const o of seen) o.visible = true;
    return px[3] < 12;
  }

  // ------------------------------------------------------------------ state
  const view = { w: 1, h: 1, layout: "wide" }, ptr = { x: 0, y: 0, sx: 0, sy: 0, inside: false };
  let path = null, age = 0, u = 0, uS = 0, running = false, raf = 0, last = 0, frames = 0, slow = 0, answer = "", onFrame = () => {};
  const v = new Vector3(), v1 = new Vector3(), q = new Quaternion(), q1 = new Quaternion(), e = new Euler(), v2 = new Vector2(), ray = new Raycaster(), plane = new Plane(), up = new Vector3(), eye = new Vector3();
  const heroEnd = new Vector3(1, 0.24, 4), six = Array.from({ length: 6 }, () => new Vector3());
  const flatOnBack = new Quaternion().setFromEuler(new Euler(-Math.PI / 2, 0, 0));

  function resize(w, h, layout, room) {
    Object.assign(view, { w, h, layout });
    renderer.setPixelRatio(dpr); renderer.setSize(w, h, false);
    camera.aspect = w / h;
    path = shots(layout, room, FOV, w / h);
    path.aim(camera, 0, view);                      // where the headline's plug lies on the floor
    v2.set((room.plug.x / w) * 2 - 1, 1 - (room.plug.y / h) * 2); ray.setFromCamera(v2, camera);
    plane.set(up.set(0, 1, 0), -0.26); ray.ray.intersectPlane(plane, heroEnd);
    heroEnd.x += Math.cos(HERO_TURN - Math.PI) * REACH; heroEnd.z += Math.sin(HERO_TURN - Math.PI) * -REACH;
  }

  const place = path3();
  /** Where things lie in the tangle and at the board, for a wide and for a narrow window. */
  function path3() {
    const tall = () => view.layout === "tall";
    return {
      appLoose(i, out) { const c = i % COLS, r = Math.floor(i / COLS); return tall() ? out.set((c - 2) * 1.08, r ? 0.36 : 1.3, FAR + (r ? 3.44 : 2.45)) : out.set(-5.15 + r * 1.34 + (c % 2) * 0.24, r ? 0.75 : 0.36, FAR + (c - 2) * 1.32); },
      agentLoose(k, out) { return tall() ? out.set([-1.45, 1.45, 0, -1.45, 1.45][k], k < 2 ? 0 : 1.8, FAR + [-3.7, -3.7, -1.95, -1.1, -1.1][k]) : out.set(4.7 + (k % 2) * 0.3, 0, FAR + (k - 2) * 1.32); },
      agentHome(k, out) { return tall() ? out.set(0.55, 0, 3.3 + k * AGENT.pitch) : out.set(7.35, 0, (k - 2) * AGENT.pitch); },
      endHome(out) { return tall() ? out.set(-1.85, 0.26, 3.3 + 2 * AGENT.pitch) : out.set(5.0, 0.26, 0); },
    };
  }

  function gaze(i, hit, seen) {
    if (!seen) return v2.set(ptr.sx * 0.6, -ptr.sy * 0.6);
    const s = socketAt(i), dx = hit.x - s.x, dy = hit.y - s.y, m = Math.hypot(dx, dy) || 1, k = clamp(m / 1.1) / m;
    return v2.set(dx * k, dy * k);
  }

  function pose(dt, time) {
    const tall = view.layout === "tall";
    const open = ramp(4.35, 4.85, uS) * (1 - ramp(6.95, 7.35, uS)), toRules = ramp(5.2, 5.6, uS) * (1 - ramp(6.9, 7.15, uS)), toLog = ramp(6.05, 6.45, uS) * (1 - ramp(6.8, 7.1, uS));
    const calm = 1 - ramp(0.05, 0.6, uS);
    path.aim(camera, uS, view);
    if (calm > 0) { camera.position.x += ptr.sx * 0.5 * calm; camera.position.y -= ptr.sy * 0.35 * calm; camera.lookAt(path.target); }
    camera.updateMatrixWorld();

    // the board, and what is in it
    const away = path.away;
    const side = open * (tall ? 0.25 : 0.42);
    board.rotation.set(-Math.PI / 2 + open * 0.12, 0, side * -1);
    lid.position.z = BOARD.base + open * 2.5 + (toRules + toLog) * away; lid.position.y = open * 1.5; lid.rotation.x = open * 0.42;
    vault.g.position.z = 0.03 + open * 0.6 + toRules * away; vault.g.visible = open > 0.002 && toRules < 0.999;
    rules.g.position.z = 0.03 + open * toRules * 0.5 + toLog * away; rules.g.visible = toRules > 0.002 && toLog < 0.999;
    log.g.position.z = 0.03 + toLog * 0.5; log.g.visible = toLog > 0.002;
    for (const t of [vault.g, rules.g, log.g]) t.scale.setScalar(0.985);
    vault.keys.forEach((k, i) => { k.position.z = 0.186 + 0.12 * Math.max(0, Math.sin(clamp((uS - 4.6 - i * 0.03) / 0.35) * Math.PI)); });
    log.feed(clamp(0.16 + ramp(6.1, 6.62, uS) * 0.84));
    const ask = ramp(5.45, 5.7, uS) * (1 - ramp(6.1, 6.3, uS)) > 0.5;
    rules.update(dt, ask ? ASKED : -1, answer);
    board.updateMatrixWorld(true);

    // where the pointer touches the board's plane, so that every face looks at the same spot
    const looking = ptr.inside && open < 0.2;
    if (looking) {
      v2.set(ptr.sx, -ptr.sy); ray.setFromCamera(v2, camera);
      plane.setFromNormalAndCoplanarPoint(up.set(0, 0, 1).applyQuaternion(board.quaternion), v.set(0, 0, SHELF).applyMatrix4(board.matrixWorld));
      if (ray.ray.intersectPlane(plane, eye)) board.worldToLocal(eye); else eye.set(ptr.sx * 4, -ptr.sy * 4, 0);
    }

    const plugged = Array(apps.length), ringing = uS > 3.5 && uS < 3.68, awake = uS >= 3.68 && uS < 4.12;
    for (let i = 0; i < apps.length; i++) {
      const start = 1.52 + i * 0.062, fly = clamp((uS - start - 0.2) / 0.36), p = fly * fly * (3 - 2 * fly);
      plugged[i] = p; const s = sockets[i], plug = plugs[i], at = socketAt(i);
      place.appLoose(i, v); q.copy(flatOnBack);
      lid.localToWorld(v1.set(at.x, at.y, BOARD.lid + 0.052)); q1.setFromRotationMatrix(lid.matrixWorld);
      const arc = Math.sin(p * Math.PI);
      v.lerp(v1, p); v.y += arc * 2.4; v.x += arc * (i % 2 ? 0.5 : -0.5);
      q.slerp(q1, p); e.set(arc * 0.75, arc * (i % 2 ? 0.5 : -0.5), 0); q.multiply(q1.setFromEuler(e));
      plug.g.position.copy(v); plug.g.quaternion.copy(q); plug.g.visible = uS > 0.3;

      // moods: everything runs until the story switches it off
      const m = moods[i], sleepy = uS > 3.02 + ((i * 7) % 10) * 0.032, keep = i === 6;   // Chores stays on: something always does
      m.waking = i === ASKED && ringing ? 1 : 0;
      const switched = wanted[i] && (age > 0.55 + ((i % COLS) + Math.floor(i / COLS) * 1.5) * 0.11 || uS > 0.4);   // at the start they go on one by one
      m.on = uS < 1.2 ? (switched ? 1 : 0) : keep || !sleepy || (i === ASKED && awake) ? 1 : 0;
      const g = gaze(i, eye, looking && uS < 0.9 || looking && p > 0.99);
      m.update(dt, time + i, g.x, g.y);
      m.show(s.face.face); m.show(plug.face.face);
      s.tip = damp(s.tip, uS < 1.2 && !switched ? -1 : 1, 16, dt); s.rocker.rotation.y = s.tip * -0.2;
    }

    // the tangle: fifty wires grow, are pulled tight, let go of the agent and roll up into the app's plug
    wires.mesh.visible = uS > 0.45 && uS < 2.75;
    if (wires.mesh.visible) {
      for (let i = 0; i < N; i++) {
        const a = Math.floor(i / agents.length), k = i % agents.length, w = loose[i], start = 1.47 + a * 0.062 + k * 0.008;
        const grow = ramp(0.55 + w.h * 0.3, 0.98 + w.h * 0.12, uS), tight = ramp(start, start + 0.14, uS), gone = ramp(start + 0.12, start + 0.3, uS);
        place.appLoose(a, v); place.agentLoose(k, v1);
        const slackness = 1 - tight, h = 0.12 + w.h * 1.0;
        if (tall) { v.z -= 0.58; v.x += (k - 2) * 0.14; v.y = 0.09; v1.x += (a % COLS - 2) * 0.36; v1.z += AGENT.h / 2; v1.y += 0.1; }
        else { v.x += 0.47; v.z += 0.1 + (k - 2) * 0.17; v.y = 0.09; v1.x -= AGENT.w / 2 + 0.1; v1.z += (a - 4.5) * 0.055; v1.y = 0.14; }
        const dx = v1.x - v.x, dz = v1.z - v.z;
        const swing = (n, d) => n * d * slackness;
        six[0].copy(v); six[5].copy(v1);
        if (tall) {
          six[1].set(v.x, 0.09, v.z - 0.7); six[4].set(v1.x, v1.y, v1.z + 0.7);
          six[2].set(v.x + dx * 0.3 + swing(w.a, 5), h * slackness + 0.2, v.z + dz * 0.35 + swing(w.b, 3)); six[3].set(v.x + dx * 0.7 + swing(w.c, 5), (1.2 - h) * slackness + 0.2, v.z + dz * 0.65 + swing(w.d, 3));
        } else {
          six[1].set(v.x + 1.1, 0.09, v.z); six[4].set(v1.x - 1.1, 0.14, v1.z);
          six[2].set(v.x + dx * 0.35 + swing(w.b, 3.4), h * slackness + 0.2, v.z + dz * 0.3 + swing(w.a, 6) + 0.3 * slackness); six[3].set(v.x + dx * 0.65 + swing(w.d, 3.4), (1.2 - h) * slackness + 0.2, v.z + dz * 0.7 + swing(w.c, 6) + 0.3 * slackness);
        }
        for (let n = 0; n < 6; n++) wires.point(i, n, six[n]);
        wires.set(i, w.size * slackness * (tall ? 0.6 : 0.8), w.turns, w.start, 0.03, 0, grow * (1 - gone));
      }
      wires.flush();
    }

    // agents move from the tangle to the one cable
    people.forEach((a, k) => {
      const p = ramp(1.95 + k * 0.05, 2.5 + k * 0.04, uS);
      place.agentLoose(k, v); place.agentHome(k, v1); v.lerp(v1, p); v.y += Math.sin(p * Math.PI) * 0.5;
      a.g.position.copy(v); a.g.quaternion.copy(flatOnBack); a.g.visible = uS > 0.3; a.bar.visible = p > 0.98;
    });

    // the one cable
    const home = ramp(1.95, 2.6, uS), gulpIn = clamp((uS - 3.42) / 0.12), gulpOut = clamp((uS - 3.86) / 0.18);
    place.endHome(v1); end.position.lerpVectors(heroEnd, v1, home); end.position.y += Math.sin(home * Math.PI) * 1.1;
    const turn = lerp(HERO_TURN, 0, home); end.rotation.set(0, turn, 0);
    board.localToWorld(six[0].set(BOARD.w / 2 + 0.25, 0, 0.2));
    six[5].copy(end.position);
    // it leaves the board to the right and the plug to the back, whichever way the plug is turned; [out, x, z] for each point between
    const [hero, dock] = tall ? CURVES.tall : CURVES.wide;
    for (let n = 1; n < 5; n++) {
      const near = n < 3 ? six[0] : six[5], [out, x, z] = hero[n - 1].map((h, j) => lerp(h, dock[n - 1][j], home));
      six[n].set(near.x + x + out * (n < 3 ? 1 : -Math.cos(turn)), n === 2 || n === 3 ? 0.22 : 0.17, near.z + z + out * (n < 3 ? 0 : Math.sin(turn)));
    }
    for (let n = 0; n < 6; n++) cable.point(0, n, six[n]);
    const gulp = gulpIn > 0 && gulpIn < 1 ? 1 - gulpIn : gulpOut > 0 && gulpOut < 1 ? gulpOut : answer && ask ? 1 - clamp((time - answeredAt) / 0.7) : -1;
    cable.set(0, 0, 0, 0, 0.092, 0, 1, gulp, gulp > 0 && gulp < 1 ? 0.75 : 0); cable.flush();
    const shown = open < 0.5; cable.mesh.visible = end.visible = shown; if (!shown) for (const a of people) a.g.visible = false;

    // light
    floor.material.opacity = 0.55 * (1 - ramp(4.4, 4.8, uS)); floor.visible = floor.material.opacity > 0.01;
    sun.target.position.copy(path.target); sun.position.copy(path.target).add(v.set(-6, 12.5, 5)); sun.target.updateMatrixWorld();
    const night = ramp(3.0, 3.4, uS) * (1 - ramp(7, 7.4, uS));
    sun.intensity = lerp(2.5, 2.15, night); sky.intensity = lerp(0.45, 0.3, night); scene.environmentIntensity = lerp(0.5, 0.42, night);
    return { plugged, ringing, awake, ask, open };
  }
  let answeredAt = 0;

  function frame(now) {
    if (!running) return;
    raf = requestAnimationFrame(frame);
    const t = now / 1000, dt = Math.min(0.05, t - last || 0.016), real = t - last; last = t;

    age += dt; uS = Math.abs(u - uS) < 0.0004 ? u : damp(uS, u, 9, dt);
    ptr.sx = damp(ptr.sx, ptr.x, 5, dt); ptr.sy = damp(ptr.sy, ptr.y, 5, dt);
    const state = pose(dt, t);
    renderer.render(scene, camera);
    onFrame(uS, state);
    // too slow for this device: draw fewer pixels
    if (++frames > 40 && real < 0.2) { slow = slow * 0.95 + (real > 0.026 ? 0.05 : 0); if (slow > 0.6 && dpr > 1) { dpr = Math.max(1, dpr * 0.75); slow = 0; frames = 0; renderer.setPixelRatio(dpr); renderer.setSize(view.w, view.h, false); } }
  }

  const toScreen = (p) => { p.project(camera); return { x: (p.x * 0.5 + 0.5) * view.w, y: (0.5 - p.y * 0.5) * view.h }; };
  return {
    resize,
    set onFrame(f) { onFrame = f; },
    setScroll(x, jump) { u = x; if (jump) uS = x; },
    pointer(x, y, inside) { ptr.x = (x / view.w) * 2 - 1; ptr.y = (y / view.h) * 2 - 1; ptr.inside = inside; if (!inside) ptr.x = ptr.y = 0; },
    toggle(i) { wanted[i] = !wanted[i]; return wanted[i]; },
    answer(a, line) { answer = a; answeredAt = last; if (line) log.write(line); },
    /** The four corners of rocker i on screen, as a box. */
    rockerBox(i) {
      const r = rockerAt(i), a = toScreen(lid.localToWorld(v.set(r.x - 0.34, r.y + 0.2, BOARD.lid))), b = toScreen(lid.localToWorld(v1.set(r.x + 0.34, r.y - 0.2, BOARD.lid)));
      const c = toScreen(lid.localToWorld(v.set(r.x + 0.34, r.y + 0.2, BOARD.lid))), d = toScreen(lid.localToWorld(v1.set(r.x - 0.34, r.y - 0.2, BOARD.lid)));
      const x0 = Math.min(a.x, d.x), x1 = Math.max(b.x, c.x), y0 = Math.min(a.y, c.y), y1 = Math.max(b.y, d.y);
      return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
    },

    start() { if (!running) { running = true; last = performance.now() / 1000; raf = requestAnimationFrame(frame); } },
    stop() { running = false; cancelAnimationFrame(raf); },
  };
}
