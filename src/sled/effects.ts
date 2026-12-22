import * as THREE from "three";
import { rgb } from "../shared/glsl";
import { clamp } from "./course";
import { inAir } from "./look";
import type { Run } from "./run";

/** Size of the picture, shared by effects that draw in pixels. */
export interface Lens {
  /** Pixels covered by one metre, one metre away. */
  uScale: { value: number };
  uView: { value: THREE.Vector2 };
}

/** Puffs, spray and sparks. */
export function createPowder(lens: Lens) {
  const MAX = 1500;
  const pos = new Float32Array(MAX * 3).fill(-9999);
  const col = new Float32Array(MAX * 3);
  const look = new Float32Array(MAX * 2); // size, opacity
  const vel = new Float32Array(MAX * 3);
  const life = new Float32Array(MAX);
  const span = new Float32Array(MAX).fill(1);
  const full = new Float32Array(MAX);
  const heavy = new Float32Array(MAX);
  let next = 0;

  const g = new THREE.BufferGeometry();
  const attribute = (name: string, data: Float32Array, size: number) =>
    g.setAttribute(name, new THREE.BufferAttribute(data, size).setUsage(THREE.DynamicDrawUsage));
  attribute("position", pos, 3);
  attribute("color", col, 3);
  attribute("look", look, 2);
  const points = new THREE.Points(g, new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, uniforms: { ...lens },
    vertexShader: /* glsl */ `
      attribute vec3 color; attribute vec2 look;
      uniform float uScale;
      varying vec3 vColor; varying float vAlpha;
      void main() {
        vec4 mv = viewMatrix * vec4(position, 1.0);
        float px = look.x * uScale / max(-mv.z, 0.1);
        gl_PointSize = look.y <= 0.0 ? 0.0 : clamp(px, 1.5, 220.0);
        vAlpha = look.y * smoothstep(0.7, 3.2, -mv.z);
        vColor = color;
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: /* glsl */ `
      varying vec3 vColor; varying float vAlpha;
      void main() {
        float a = smoothstep(1.0, 0.1, length(gl_PointCoord - 0.5) * 2.0) * vAlpha;
        gl_FragColor = vec4(vColor, a);
        #include <colorspace_fragment>
      }`,
  }));
  points.frustumCulled = false;
  points.renderOrder = 3;

  const lit = new THREE.Color("#fffaf2");
  const dim = new THREE.Color("#a3bbe0");
  const gold = new THREE.Color("#ffc94d");
  const c = new THREE.Color();

  function toss(
    p: THREE.Vector3, vx: number, vy: number, vz: number, size: number, seconds: number, weight: number, spark = false,
  ) {
    const i = next;
    next = (next + 1) % MAX;
    pos.set([p.x, p.y, p.z], i * 3);
    vel.set([vx, vy, vz], i * 3);
    if (spark) c.copy(gold).lerp(lit, Math.random() * 0.6);
    else c.copy(dim).lerp(lit, Math.random());
    c.toArray(col, i * 3);
    life[i] = span[i] = seconds;
    full[i] = size;
    heavy[i] = weight;
  }
  const r = (n: number) => (Math.random() - 0.5) * 2 * n;

  return {
    points,
    toss,
    /** A burst in every direction, mostly up. */
    puff(p: THREE.Vector3, count: number, force: number, wide = 0.4) {
      const at = new THREE.Vector3();
      for (let i = 0; i < count; i++) {
        at.set(p.x + r(wide), p.y + r(wide * 0.5), p.z + r(wide));
        const mist = Math.random() < 0.35;
        toss(
          at, r(force), Math.random() * force * 1.1, r(force),
          mist ? 0.5 + Math.random() * 0.7 : 0.07 + Math.random() * 0.14, 0.5 + Math.random() * 0.7, mist ? 1.5 : 9,
        );
      }
    },
    sparkle(p: THREE.Vector3, vz: number) {
      for (let i = 0; i < 26; i++) {
        toss(p, r(3.2), 0.8 + Math.random() * 3.4, vz + r(3), 0.06 + Math.random() * 0.1, 0.4 + Math.random() * 0.4, 6, true);
      }
    },
    update(dt: number) {
      for (let i = 0; i < MAX; i++) {
        if (life[i] <= 0) continue;
        life[i] -= dt;
        const j = i * 3;
        const f = Math.max(0, life[i] / span[i]);
        const mist = heavy[i] < 3;
        const drag = Math.exp(-dt * (mist ? 2.6 : 0.8));
        vel[j] *= drag;
        vel[j + 1] = vel[j + 1] * drag - heavy[i] * dt;
        vel[j + 2] *= drag;
        pos[j] += vel[j] * dt;
        pos[j + 1] += vel[j + 1] * dt;
        pos[j + 2] += vel[j + 2] * dt;
        look[i * 2] = full[i] * (mist ? 2 - f : 1);
        look[i * 2 + 1] = mist ? f * 0.5 : Math.min(1, f * 2.5) * 0.9;
      }
      for (const name of ["position", "color", "look"]) g.attributes[name].needsUpdate = true;
    },
  };
}

/** Two grooves in the snow behind the runners, wider in hard turns. */
export function createTracks() {
  const LONG = 230;
  const PER = 6;
  const pos = new Float32Array(LONG * PER * 3);
  const col = new Float32Array(LONG * PER * 4);
  const depth = new Float32Array(LONG);
  const index: number[] = [];
  for (let i = 0; i < LONG - 1; i++) {
    for (const k of [0, 1, 3, 4]) {
      const a = i * PER + k;
      index.push(a, a + PER, a + 1, a + 1, a + PER, a + PER + 1);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3).setUsage(THREE.DynamicDrawUsage));
  g.setAttribute("color", new THREE.BufferAttribute(col, 4).setUsage(THREE.DynamicDrawUsage));
  g.setIndex(index);
  // The sun side of a groove lies in shade, the far side catches the light
  const shades = ["#7f97c0", "#93a9cd", "#fdf6ec"].map((c) => new THREE.Color(c));
  for (let i = 0; i < LONG * PER; i++) shades[i % 3].toArray(col, i * 4);

  const material = inAir(new THREE.MeshBasicMaterial({
    vertexColors: true, transparent: true, depthWrite: false, side: THREE.DoubleSide,
    polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1,
  }), { name: "tracks" });
  const mesh = new THREE.Mesh(g, material);
  mesh.frustumCulled = false;
  mesh.renderOrder = 1;
  let lastX = 0;
  let lastD = 0;
  let empty = true;

  return {
    mesh,
    reset() {
      depth.fill(0);
      empty = true;
    },
    update(run: Run) {
      if (Math.hypot(run.x - lastX, run.d - lastD) > 0.45) {
        pos.copyWithin(PER * 3, 0, (LONG - 1) * PER * 3);
        depth.copyWithin(1, 0, LONG - 1);
        lastX = run.x;
        lastD = run.d;
      }
      const sin = Math.sin(run.yaw);
      const cos = Math.cos(run.yaw);
      const wide = 0.05 + run.carve * 0.15;
      depth[0] = run.flying ? 0 : 0.8;
      [-1, 1].forEach((side, s) => {
        for (let k = 0; k < 3; k++) {
          const across = side * 0.28 + (k - 1) * wide;
          const x = run.x + cos * across - sin * 0.5;
          const d = run.d - sin * across - cos * 0.5;
          pos.set([x, run.course.surface(x, d) + 0.03, -d], (s * 3 + k) * 3);
        }
      });
      if (empty) {
        // Gather the whole strip at the sled, or it would reach back to the origin
        for (let i = 1; i < LONG; i++) pos.copyWithin(i * PER * 3, 0, PER * 3);
        empty = false;
      }
      for (let i = 0; i < LONG; i++) {
        const a = depth[i] * clamp((LONG - 1 - i) / 50, 0, 1);
        for (let k = 0; k < PER; k++) col[(i * PER + k) * 4 + 3] = k % 3 === 2 ? a * 0.55 : a;
      }
      g.attributes.position.needsUpdate = true;
      g.attributes.color.needsUpdate = true;
    },
  };
}

/** Flakes that wrap around the camera and stretch into streaks at speed. */
export function createSnowfall(lens: Lens) {
  const COUNT = 2400;
  const g = new THREE.InstancedBufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0], 3));
  g.setIndex([0, 1, 2, 0, 2, 3]);
  g.setAttribute("seed", new THREE.InstancedBufferAttribute(Float32Array.from({ length: COUNT * 4 }, () => Math.random()), 4));
  g.instanceCount = COUNT;
  const uniforms = {
    ...lens,
    uTime: { value: 0 },
    uMiddle: { value: new THREE.Vector3() },
    /** How the camera itself is moving. */
    uMotion: { value: new THREE.Vector3() },
  };
  const flakes = new THREE.Mesh(g, new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, uniforms,
    vertexShader: /* glsl */ `
      attribute vec4 seed;
      uniform float uTime, uScale;
      uniform vec2 uView;
      uniform vec3 uMiddle, uMotion;
      varying vec2 vAt; varying float vLong, vAlpha;
      const vec3 BOX = vec3(46.0, 26.0, 60.0);
      void main() {
        vec3 p = seed.xyz * BOX;
        float slow = 0.5 + seed.w * 0.7;
        p.y -= uTime * (0.9 + seed.w * 0.9);
        p.x += uTime * 0.6 + sin(uTime * slow + seed.x * 40.0) * 0.7;
        p.z += cos(uTime * slow * 0.8 + seed.y * 40.0) * 0.6;
        p = mod(p - uMiddle + BOX * 0.5, BOX) - BOX * 0.5 + uMiddle;
        vec4 a = viewMatrix * vec4(p, 1.0);
        if (a.z > -1.6) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
        // Draw from where the flake is to where it seems to be a moment later
        vec4 b = a + vec4(mat3(viewMatrix) * (vec3(0.6, -1.4, 0.0) - uMotion) * 0.014, 0.0);
        vec4 ca = projectionMatrix * a;
        vec4 cb = projectionMatrix * b;
        vec2 sa = ca.xy / ca.w * uView * 0.5;
        vec2 sb = cb.xy / cb.w * uView * 0.5;
        vec2 way = sb - sa;
        float len = min(length(way), uView.y * 0.12);
        way = len > 0.01 ? normalize(way) : vec2(1.0, 0.0);
        float r = max(1.1, (0.016 + 0.03 * seed.w * seed.w) * uScale / -a.z);
        vec2 px = sa + way * (position.x * 0.5 + 0.5) * len + way * position.x * r + vec2(-way.y, way.x) * position.y * r;
        vLong = len * 0.5 / r;
        vAt = vec2(position.x * (vLong + 1.0), position.y);
        vAlpha = smoothstep(1.6, 5.0, -a.z) * (1.0 - smoothstep(28.0, 42.0, -a.z)) * mix(1.0, 1.0 / (1.0 + vLong), 0.6);
        gl_Position = vec4(px / (uView * 0.5) * ca.w, ca.zw);
      }`,
    fragmentShader: /* glsl */ `
      varying vec2 vAt; varying float vLong, vAlpha;
      void main() {
        float d = length(vec2(max(abs(vAt.x) - vLong, 0.0), vAt.y));
        gl_FragColor = vec4(${rgb("#ffffff")}, smoothstep(1.0, 0.25, d) * vAlpha * 0.92);
        #include <colorspace_fragment>
      }`,
  }));
  flakes.frustumCulled = false;
  flakes.renderOrder = 4;

  const ahead = new THREE.Vector3();
  const before = new THREE.Vector3();
  const moved = new THREE.Vector3();
  return {
    flakes,
    /** Call after a cut, so the jump is not mistaken for speed. */
    jump(camera: THREE.Camera) {
      before.copy(camera.position);
    },
    update(camera: THREE.PerspectiveCamera, t: number, dt: number) {
      uniforms.uTime.value = t;
      uniforms.uMiddle.value.copy(camera.position).addScaledVector(camera.getWorldDirection(ahead), 22);
      if (dt > 0) {
        moved.copy(camera.position).sub(before).divideScalar(dt);
        uniforms.uMotion.value.lerp(moved, 0.4);
      }
      before.copy(camera.position);
    },
  };
}
