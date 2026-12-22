import * as THREE from "three";
import { WORLD, rgb } from "./glsl";
import type { Surf } from "./island";
import { seaHeight } from "./sea";
import { WIND, type World } from "./world";

/** Streaks of rain that wrap around the camera and thin out as the storm fades. */
export function createRain(world: World, uScale: { value: number }) {
  const COUNT = 5200;
  const g = new THREE.InstancedBufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute([-0.5, 0, 0, 0.5, 0, 0, 0.5, 1, 0, -0.5, 1, 0], 3));
  g.setIndex([0, 1, 2, 0, 2, 3]);
  g.setAttribute(
    "seed",
    new THREE.InstancedBufferAttribute(Float32Array.from({ length: COUNT * 4 }, () => Math.random()), 4),
  );
  g.instanceCount = COUNT;
  const rain = new THREE.Mesh(
    g,
    new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, side: THREE.DoubleSide, uniforms: { ...world, uScale },
      vertexShader: /* glsl */ `
        ${WORLD}
        attribute vec4 seed;
        uniform float uScale;
        varying float vAlpha, vLit, vAcross;
        const vec3 BOX = vec3(48.0, 32.0, 48.0);
        void main() {
          vec3 fall = vec3(WIND.x * 10.0, -25.0 - fract(seed.w * 7.0) * 8.0, WIND.y * 10.0);
          vec3 p = seed.xyz * BOX + fall * uTime;
          p = mod(p - cameraPosition + BOX * 0.5, BOX) - BOX * 0.5 + cameraPosition;
          float d = distance(p, cameraPosition);
          vec3 dir = normalize(fall);
          vec3 side = normalize(cross(dir, p - cameraPosition));
          vec3 q = p + dir * position.y * (0.5 + seed.w * 0.7) + side * position.x * max(0.015, 2.3 * d / uScale);
          vAcross = position.x * 2.0;
          vLit = beamSpot(p) * uPower;
          vAlpha = smoothstep(2.0, 6.0, d) * (1.0 - smoothstep(13.0, 23.0, d));
          vAlpha *= smoothstep(seed.w, seed.w + 0.15, uStorm * 1.15) * step(0.0, p.y);
          gl_Position = projectionMatrix * viewMatrix * vec4(q, 1.0);
        }`,
      fragmentShader: /* glsl */ `
        ${WORLD}
        varying float vAlpha, vLit, vAcross;
        void main() {
          vec3 c = ${rgb("#a5b8bb")} * 0.55 + FLASHLIGHT * uFlash * 0.5 + LAMPLIGHT * vLit * 2.0;
          gl_FragColor = vec4(c, vAlpha * 0.21 * (1.0 - vAcross * vAcross));
        }`,
    }),
  );
  rain.frustumCulled = false;
  rain.renderOrder = 4;
  return rain;
}

/** Spray thrown up wherever a crest meets the rocks. */
export function createSpray(world: World, surf: Surf[], uScale: { value: number }) {
  const MAX = 2400;
  const pos = new Float32Array(MAX * 3).fill(-99);
  const vel = new Float32Array(MAX * 3);
  const life = new Float32Array(MAX);
  const span = new Float32Array(MAX).fill(1);
  const full = new Float32Array(MAX);
  const mist = new Uint8Array(MAX);
  const look = new Float32Array(MAX * 3); // size, opacity, seed
  let next = 0;

  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3).setUsage(THREE.DynamicDrawUsage));
  g.setAttribute("look", new THREE.BufferAttribute(look, 3).setUsage(THREE.DynamicDrawUsage));
  const points = new THREE.Points(
    g,
    new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, uniforms: { ...world, uScale },
      vertexShader: /* glsl */ `
        attribute vec3 look;
        uniform float uScale;
        varying float vAlpha, vSeed;
        void main() {
          vec4 mv = viewMatrix * vec4(position, 1.0);
          float px = look.x * uScale / -mv.z;
          gl_PointSize = look.y <= 0.0 ? 0.0 : max(px, 1.5);
          vAlpha = look.y * min(1.0, px / 1.5);
          vSeed = look.z;
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: /* glsl */ `
        ${WORLD}
        varying float vAlpha, vSeed;
        void main() {
          float d = length(gl_PointCoord - 0.5) * 2.0;
          float puff = texture2D(tNoise, gl_PointCoord * 0.2 + vSeed).r - 0.5;
          float a = smoothstep(1.0, 0.1, d + puff * 1.1 * step(0.0, 0.6 - d)) * vAlpha;
          vec3 c = mix(${rgb("#7f9bac")}, ${rgb("#a3b4b5")}, uStorm) * 0.6;
          c += LAMPLIGHT * uPower * 0.1 + FLASHLIGHT * uFlash * 0.4;
          gl_FragColor = vec4(c, a);
        }`,
    }),
  );
  points.frustumCulled = false;
  points.renderOrder = 3;

  const sites = surf.map((s) => ({ ...s, before: 0, wait: Math.random() * 2, energy: 0 }));

  function toss(s: Surf, y: number, power: number) {
    const i = next;
    next = (next + 1) % MAX;
    const j = i * 3;
    const soft = Math.random() < 0.16;
    const along = (Math.random() - 0.5) * 2.8;
    const out = (0.3 + Math.random() * 1.7) * (soft ? 0.5 : 1);
    pos.set([s.x - s.nz * along, y, s.z + s.nx * along], j);
    vel.set([
      s.nx * out + WIND.x * 0.8 + (Math.random() - 0.5) * 0.8,
      (2.6 + Math.random() ** 1.6 * 7) * power * (soft ? 0.62 : 1),
      s.nz * out + WIND.y * 0.8 + (Math.random() - 0.5) * 0.8,
    ], j);
    life[i] = span[i] = soft ? 1.5 + Math.random() * 1.1 : 0.9 + Math.random();
    full[i] = soft ? 0.9 + Math.random() * 1.4 : 0.045 + Math.random() ** 3 * 0.13;
    mist[i] = soft ? 1 : 0;
    look[j + 2] = Math.random();
  }

  return {
    points,
    update(dt: number) {
      if (dt <= 0) return;
      for (const s of sites) {
        const h = seaHeight(s.x, s.z, world);
        const rising = (h - s.before) / dt;
        s.before = h;
        s.wait -= dt;
        if (s.wait <= 0 && h > 0.35 && rising > 1 && rising < 8) {
          s.energy = Math.min(1, 0.3 + (rising - 1) * 0.28 + h * 0.12);
          s.wait = 1.5 + Math.random() * 1.6;
        }
        if (s.energy < 0.06) continue;
        const count = s.energy * 340 * dt + Math.random();
        for (let k = 1; k < count; k++) toss(s, h * 0.38, 0.45 + s.energy * 0.6);
        s.energy *= Math.exp(-dt * 5);
      }
      for (let i = 0; i < MAX; i++) {
        if (life[i] <= 0) continue;
        const j = i * 3;
        life[i] -= dt;
        if (life[i] <= 0 || (!mist[i] && pos[j + 1] < -0.4)) {
          life[i] = 0;
          look[j + 1] = 0;
          continue;
        }
        const drag = Math.exp(-dt * (mist[i] ? 1.3 : 0.35));
        const blow = dt * (mist[i] ? 3.4 : 1.1);
        vel[j] = vel[j] * drag + WIND.x * blow;
        vel[j + 1] = vel[j + 1] * drag - (mist[i] ? 2.2 : 7.6) * dt;
        vel[j + 2] = vel[j + 2] * drag + WIND.y * blow;
        pos[j] += vel[j] * dt;
        pos[j + 1] += vel[j + 1] * dt;
        pos[j + 2] += vel[j + 2] * dt;
        const f = life[i] / span[i];
        look[j] = mist[i] ? full[i] * (1.9 - f) : full[i];
        look[j + 1] = mist[i] ? f * Math.min(1, (1 - f) * 6) * 0.3 : Math.min(1, f * 2.2) * 0.72;
      }
      g.attributes.position.needsUpdate = true;
      g.attributes.look.needsUpdate = true;
    },
  };
}

/** Sheet lightning inside the clouds: two soft swells of light, never a hard strobe. */
export function createLightning(world: World) {
  const light = new THREE.DirectionalLight("#b9cfe0", 0);
  let wait = 3.5;
  let age = 99;
  const swell = (t: number, rise: number) => (t <= 0 ? 0 : (t / rise) * Math.exp(1 - t / rise));
  return {
    light,
    update(dt: number) {
      age += dt;
      wait -= dt;
      if (wait <= 0 && world.uStorm.value > 0.55) {
        wait = 6 + Math.random() * 8;
        age = 0;
        const a = Math.random() * Math.PI * 2;
        const dir = world.uFlashDir.value.set(Math.sin(a), 0.36, Math.cos(a)).normalize();
        light.position.copy(dir).multiplyScalar(60);
      }
      const flash = swell(age, 0.1) * 0.55 + swell(age - 0.38, 0.14);
      world.uFlash.value = flash * world.uStorm.value;
      light.intensity = world.uFlash.value * 1.5;
    },
  };
}
