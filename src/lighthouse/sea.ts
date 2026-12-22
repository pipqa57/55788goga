import * as THREE from "three";
import { smooth } from "../shared/three-utils";
import { WORLD, num, rgb } from "./glsl";
import { CALM_EDGE, SHORE_SPAN, WIND, type World } from "./world";

const GRAVITY = 6.5;
/** How far crests are drawn together. Higher is sharper. */
const CHOP = 0.78;

const WAVES = [
  // length, height, degrees off the wind, share left when calm
  [47, 1.2, 4, 0.24],
  [31, 0.86, -19, 0.2],
  [20.5, 0.6, 27, 0.16],
  [13.6, 0.4, -41, 0.13],
  [9.1, 0.25, 15, 0.13],
  [6.1, 0.145, 58, 0.14],
  [4.2, 0.085, -33, 0.17],
  [2.9, 0.05, 76, 0.2],
].map(([length, height, off, calm], i) => {
  const a = Math.atan2(WIND.y, WIND.x) + THREE.MathUtils.degToRad(off);
  const k = (Math.PI * 2) / length;
  return { x: Math.cos(a), z: Math.sin(a), k, height, calm, speed: Math.sqrt(GRAVITY * k), phase: i * 1.7 };
});

/** Height of the open sea at a point. Mirrors the vertex shader. */
export function seaHeight(x: number, z: number, world: World) {
  const clock = world.uClock.value;
  const calm = world.uCalm.value;
  const rough = smooth(Math.hypot(x, z), calm, calm + CALM_EDGE);
  let px = x;
  let pz = z;
  let y = 0;
  // Crests also move sideways, so step back to the point that lands on (x, z)
  for (let pass = 0; pass < 3; pass++) {
    let dx = 0;
    let dz = 0;
    y = 0;
    for (const w of WAVES) {
      const a = w.height * (w.calm + (1 - w.calm) * rough) * world.uSwell.value;
      const th = w.k * (w.x * px + w.z * pz) - w.speed * clock + w.phase;
      y += a * Math.sin(th);
      dx += w.x * CHOP * a * Math.cos(th);
      dz += w.z * CHOP * a * Math.cos(th);
    }
    px = x - dx;
    pz = z - dz;
  }
  return y;
}

const SWELL = /* glsl */ `
#define WAVES ${WAVES.length}
const float CHOP = ${num(CHOP)};
uniform vec4 uWaves[WAVES];  // direction, wavenumber, height
uniform vec3 uMotion[WAVES]; // speed, phase, share left when calm
uniform float uClock, uCalm, uSwell;
uniform sampler2D tShore;

float shoreAt(vec2 p) { return texture2D(tShore, p / ${num(SHORE_SPAN)} + 0.5).r; }
float waveHeight(int i, float rough) { return uWaves[i].w * mix(uMotion[i].z, 1.0, rough) * uSwell; }
float wavePhase(int i, vec2 p) {
  return uWaves[i].z * dot(uWaves[i].xy, p) - uMotion[i].x * uClock + uMotion[i].y;
}
`;

/** Rings of points, tight around the island and wider toward the horizon. */
function rings() {
  const AROUND = 288;
  const radii = [5];
  while (radii[radii.length - 1] < 470) {
    const r = radii[radii.length - 1];
    radii.push(r + Math.max(0.4, r * 0.017));
  }
  const pos = new Float32Array(radii.length * AROUND * 3);
  const index: number[] = [];
  radii.forEach((r, j) => {
    for (let i = 0; i < AROUND; i++) {
      const a = (i / AROUND) * Math.PI * 2;
      pos.set([Math.sin(a) * r, 0, Math.cos(a) * r], (j * AROUND + i) * 3);
      if (j === radii.length - 1) continue;
      const n = (i + 1) % AROUND;
      const p = j * AROUND;
      const q = p + AROUND;
      index.push(p + i, q + i, p + n, p + n, q + i, q + n);
    }
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setIndex(index);
  return g;
}

export function createSea(world: World) {
  const sea = new THREE.Mesh(
    rings(),
    new THREE.ShaderMaterial({
      uniforms: {
        ...world,
        uWaves: { value: WAVES.map((w) => new THREE.Vector4(w.x, w.z, w.k, w.height)) },
        uMotion: { value: WAVES.map((w) => new THREE.Vector3(w.speed, w.phase, w.calm)) },
      },
      vertexShader: /* glsl */ `
        ${SWELL}
        varying vec3 vWorld;
        varying vec2 vRest;
        varying float vLee, vRough;
        void main() {
          vec2 p = position.xz;
          float r = length(p);
          vRest = p;
          vRough = smoothstep(uCalm, uCalm + ${num(CALM_EDGE)}, r);
          // Waves lose their height as they reach the rocks
          vLee = mix(0.38, 1.0, smoothstep(0.0, 11.0, shoreAt(p)));
          vec3 w = vec3(p.x, 0.0, p.y);
          for (int i = 0; i < WAVES; i++) {
            float len = 6.28318 / uWaves[i].z;
            float a = waveHeight(i, vRough) * vLee * (1.0 - smoothstep(len * 7.0, len * 14.0, r));
            float th = wavePhase(i, p);
            w.xz += uWaves[i].xy * CHOP * a * cos(th);
            w.y += a * sin(th);
          }
          vWorld = w;
          gl_Position = projectionMatrix * viewMatrix * vec4(w, 1.0);
        }`,
      fragmentShader: /* glsl */ `
        ${WORLD}
        ${SWELL}
        uniform sampler2D tRipple;
        uniform vec3 uBoat, uHome;
        varying vec3 vWorld;
        varying vec2 vRest;
        varying float vLee, vRough;

        const mat2 TURN = mat2(0.8, 0.6, -0.6, 0.8);

        // Glitter from a small light at a known place
        float glint(vec3 n, vec3 v, vec3 to, float tight) {
          float d2 = dot(to, to);
          vec3 h = normalize(v + to / sqrt(d2));
          return pow(max(dot(n, h), 0.0), tight) * tight / (d2 + 40.0);
        }

        void main() {
          vec3 v = cameraPosition - vWorld;
          float dist = length(v);
          v /= dist;

          // Slope of the big waves, worked out per pixel to keep crests crisp
          vec2 slope = vec2(0.0);
          float fold = 0.0;
          for (int i = 0; i < WAVES; i++) {
            float len = 6.28318 / uWaves[i].z;
            float ka = uWaves[i].z * waveHeight(i, vRough) * vLee * (1.0 - smoothstep(len * 16.0, len * 40.0, dist));
            float th = wavePhase(i, vRest);
            slope += uWaves[i].xy * ka * cos(th);
            fold += CHOP * ka * sin(th);
          }

          // Wind ripples on top
          vec2 p = vRest;
          vec2 ripple = texture2D(tRipple, p * 0.083 - WIND * uClock * 0.045).yz * 0.1;
          ripple += texture2D(tRipple, TURN * p * 0.19 - WIND.yx * uClock * 0.07).yz * TURN * 0.085;
          ripple += texture2D(tRipple, p * 0.47 - WIND * uClock * 0.17).yz * 0.06;
          slope += ripple * mix(0.55, 1.35, vRough);

          vec3 n = normalize(vec3(-slope.x, max(1.0 - fold, 0.3), -slope.y));
          n = normalize(n + v * max(0.0, 0.05 - dot(n, v)));
          float nv = max(dot(n, v), 0.0);

          // A rough sea hides its flattest facets, so it mirrors less at a distance
          float sigma = mix(0.1, 0.23, vRough) + 0.07 * smoothstep(40.0, 220.0, dist);
          float mirror = 0.02 + 0.98 * pow(1.0 - nv, 5.0 * exp(-2.69 * sigma)) / (1.0 + 22.7 * pow(sigma, 1.5));

          vec3 r = reflect(-v, n);
          r = normalize(vec3(r.x, abs(r.y) + 0.02, r.z));
          vec3 above = air(r);
          float cloud = texture2D(tNoise, r.xz / (r.y + 0.14) * 0.11 - WIND * uTime * 0.0022).r;
          above *= 0.62 + 0.7 * cloud;

          // Water colour: dark in the troughs, glowing green where crests are thin
          float lift = smoothstep(-0.6, 3.0, vWorld.y);
          float back = pow(max(dot(-v.xz, normalize(uMoon.xz)), 0.0), 2.0);
          vec3 body = mix(${rgb("#04131c")}, ${rgb("#0a1c1f")}, vRough);
          body += mix(${rgb("#12475a")}, ${rgb("#3a716a")}, vRough) * (lift * (0.3 + 0.5 * back) + max(fold, 0.0) * 0.25);

          // Foam: breaking crests, wind streaks, and surf around the rocks
          vec4 broad = texture2D(tNoise, p * 0.024 + uClock * 0.003);
          vec2 fp = p * 0.13 + (broad.rg - 0.5) * 0.9 - slope * 0.05;
          vec4 wide = texture2D(tNoise, fp);
          vec4 fine = texture2D(tNoise, fp * 2.7 + 0.4 - WIND * uClock * 0.006);
          float web = wide.b * 0.5 + fine.b * 0.32 + wide.r * 0.3;
          float crest = smoothstep(0.24, 0.74, fold + (broad.g - 0.5) * 0.55) * vRough;
          vec2 along = vec2(dot(p, WIND), dot(p, vec2(-WIND.y, WIND.x)));
          float streak = smoothstep(0.5, 0.85, texture2D(tNoise, along * vec2(0.008, 0.07)).g) * vRough;
          // Surf is thick against the rock, then trails off in lines that run ashore
          float sd = max(shoreAt(vWorld.xz) + (broad.r - 0.5) * 2.2 + (wide.g - 0.5) * 1.2, 0.0);
          float belt = 0.92 * exp(-sd * mix(1.7, 0.62, vRough));
          float wash = smoothstep(0.1, 1.0, sin(sd * 1.5 + uClock * 1.2 + broad.g * 5.0));
          wash *= exp(-sd * mix(0.5, 0.24, vRough)) * mix(0.3, 0.42, vRough);
          float cover = clamp(crest * 0.85 + streak * 0.26 + belt + wash, 0.0, 0.94);
          float foam = smoothstep(1.02 - cover, 1.4 - cover, web);
          body = mix(body, mix(${rgb("#1c5566")}, ${rgb("#4a7d78")}, vRough), cover * 0.32);

          vec3 toLamp = uLamp - vWorld;
          float lampFall = 1.0 / (1.0 + dot(toLamp, toLamp) * 0.006);
          float spot = beamSpot(vWorld) * uPower;
          vec3 light = mix(${rgb("#5d7688")}, ${rgb("#87999a")}, uStorm) * 0.42;
          light += MOONLIGHT * max(dot(n, uMoon), 0.0) * mix(0.6, 0.12, uStorm);
          light += LAMPLIGHT * uPower * lampFall * 0.5 * max(dot(n, normalize(toLamp)), 0.0);
          light += LAMPLIGHT * spot * 0.9 + FLASHLIGHT * uFlash * 0.35;
          light *= 0.5 + 0.75 * web;

          vec3 c = mix(body, above, mirror);
          c += body * spot * 5.0;

          // Moon path
          vec3 h = normalize(v + uMoon);
          float far = smoothstep(20.0, 170.0, dist);
          float tight = mix(420.0, 70.0, far);
          float sparkle = pow(max(dot(n, h), 0.0), tight) * tight * mix(0.013, 0.027, far);
          sparkle *= 0.02 + 0.98 * pow(1.0 - max(dot(v, h), 0.0), 5.0);
          c += MOONLIGHT * sparkle * mix(1.1, 0.025, uStorm);

          // Lamp, beam, boat and cottage on the water
          c += LAMPLIGHT * uPower * (glint(n, v, toLamp, 90.0) * 2.4 + beamGlow(vWorld, r, 1.6) * mirror * 1.7);
          c += BEAMLIGHT * spot * 0.07 * (0.3 + max(dot(n, normalize(toLamp)), 0.0));
          c += ${rgb("#ffb25e")} * (glint(n, v, uBoat - vWorld, 150.0) * 0.22 + glint(n, v, uHome - vWorld, 150.0) * 0.2);

          c = mix(c, light, foam * 0.88);

          float haze = dist * mix(0.0042, 0.0085, uStorm);
          c = mix(c, air(normalize(vec3(-v.x, 0.012, -v.z))), 1.0 - exp(-haze * haze));
          gl_FragColor = vec4(c, 1.0);
        }`,
    }),
  );
  sea.frustumCulled = false;
  return sea;
}
