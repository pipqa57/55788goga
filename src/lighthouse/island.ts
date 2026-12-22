import * as THREE from "three";
import { ImprovedNoise } from "three/examples/jsm/math/ImprovedNoise.js";
import { mergeGeometries, mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { seeded, smooth, type Vec3 } from "../shared/three-utils";
import { PLATEAU, SHORE_SPAN, WIND, type World } from "./world";

/** Where the keeper's cottage stands, and the slabs that lead to it. */
export const COTTAGE = { x: 4.45, z: 0.1, turn: 0.22, w: 3.3, d: 2.3 };
export const PATH: [number, number][] = [
  [2.05, 1.85], [2.75, 2.25], [3.5, 2.4], [4.3, 2.35], [5.05, 2.45], [5.8, 2.75],
];

/** Signed distance to the nearest rock, negative inside. */
export type Distance = (x: number, y: number, z: number) => number;
/** A stretch of shoreline that faces the waves. */
export interface Surf {
  x: number;
  z: number;
  /** Direction out to sea. */
  nx: number;
  nz: number;
}

/** A rock starts as a sphere this much larger than its size, then gets cut. */
const BLANK = 1.3;

interface Cut {
  n: THREE.Vector3;
  d: number;
  /** Turns unit-space distance from this plane into world distance. */
  scale: number;
}

interface Rock {
  centre: THREE.Vector3;
  size: THREE.Vector3;
  turn: THREE.Quaternion;
  back: THREE.Quaternion;
  cuts: Cut[];
  top: number;
  reach: number;
  least: number;
  detail: number;
}

interface RockOptions {
  detail?: number;
  /** Slope of the flat top. */
  tilt?: number;
  /** How far out the flat top extends, as a share of the size. */
  rim?: number;
  spin?: number;
}

function makeRock(rnd: () => number, at: Vec3, size: Vec3, top: number, o: RockOptions = {}): Rock {
  const { detail = 14, tilt = 0.05, rim = 0.64, spin = 0 } = o;
  const h = (top - at[1]) / size[1];
  const s = new THREE.Vector3(...size);
  const cuts: Cut[] = [];
  const cut = (x: number, y: number, z: number, through: number) => {
    const n = new THREE.Vector3(x, y, z);
    const l = n.length();
    n.divideScalar(l);
    cuts.push({ n, d: through / l, scale: 1 / n.clone().divide(s).length() });
  };
  const lean = rnd() * Math.PI * 2;
  cut(Math.cos(lean) * tilt, 1, Math.sin(lean) * tilt, h);
  // Side faces pass through the edge of the flat top, some sheer, some sloping
  const SIDES = 9;
  for (let i = 0; i < SIDES; i++) {
    const a = ((i + rnd() * 0.7) / SIDES) * Math.PI * 2;
    const rise = -0.05 + rnd() * rnd() * 0.85;
    cut(Math.cos(a), rise, Math.sin(a), rim * (0.9 + rnd() * 0.22) + rise * h);
  }
  // Broken upper edges
  for (let i = 0; i < 4; i++) {
    const a = rnd() * Math.PI * 2;
    const rise = 0.9 + rnd() * 1.2;
    cut(Math.cos(a), rise, Math.sin(a), rim * (0.86 + rnd() * 0.1) + rise * h);
  }
  const turn = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), spin);
  return {
    centre: new THREE.Vector3(...at), size: s, turn, back: turn.clone().invert(), cuts, top, detail,
    reach: BLANK * Math.max(...size), least: Math.min(...size),
  };
}

function layout(rnd: () => number) {
  const r: Rock[] = [
    // The headland the lighthouse stands on
    makeRock(rnd, [0.6, -2.6, -0.2], [11.6, 9, 9.6], PLATEAU, { detail: 34, tilt: 0.01, rim: 0.62 }),
    // Crags and shelves around it
    makeRock(rnd, [-6.5, -2.2, -3.8], [5.2, 9.4, 4.8], 6.3, { detail: 20, tilt: 0.32, rim: 0.5 }),
    makeRock(rnd, [-6.6, -2.6, 3.7], [5, 5.8, 4.4], 2.7, { detail: 18, tilt: 0.16 }),
    makeRock(rnd, [8.7, -2.6, 4.5], [4.8, 5.4, 4.4], 2.1, { detail: 18, tilt: 0.04 }),
    makeRock(rnd, [6.8, -2.4, -5], [5.2, 7.4, 4.4], 4.1, { detail: 18, tilt: 0.2 }),
    makeRock(rnd, [1.2, -3, 6.9], [4.8, 5.2, 3.4], 1.7, { detail: 16, tilt: 0.14 }),
    makeRock(rnd, [-3, -3, 7.4], [3.2, 4.4, 2.8], 0.9, { tilt: 0.2 }),
    makeRock(rnd, [11.8, -2.6, -0.8], [3.6, 4.6, 3.2], 1.5, { tilt: 0.22 }),
    makeRock(rnd, [-10.9, -2.6, 0.2], [3.4, 4.6, 3.2], 1.7, { tilt: 0.24 }),
    makeRock(rnd, [0.4, -2.8, -8], [4.4, 5.4, 3.2], 2.2, { tilt: 0.2 }),
    // Skerries to windward
    makeRock(rnd, [-15.6, -1.8, 9.2], [3, 3.8, 2.2], 1.7, { tilt: 0.3, spin: 0.5 }),
    makeRock(rnd, [-18.8, -1.7, 6.4], [1.7, 2.8, 1.4], 0.8, { detail: 9, tilt: 0.3 }),
    makeRock(rnd, [-12.6, -1.7, 12], [1.4, 2.5, 1.2], 0.6, { detail: 9, tilt: 0.3 }),
    // A tall stack to leeward
    makeRock(rnd, [17.6, -2.2, -8.2], [2.7, 8.8, 2.4], 5.7, { tilt: 0.4, rim: 0.52, spin: 0.3 }),
    makeRock(rnd, [20.6, -2, -5.8], [1.8, 4.2, 1.6], 1.7, { detail: 9, tilt: 0.35 }),
    makeRock(rnd, [15, -2, -11.2], [1.7, 3.6, 1.5], 0.9, { detail: 9, tilt: 0.3 }),
    makeRock(rnd, [13.8, -1.8, 13.6], [2.2, 3, 1.7], 0.9, { detail: 9, tilt: 0.3, spin: 0.8 }),
  ];
  // Boulders fallen around the foot of the cliffs
  for (let i = 0; i < 28; i++) {
    const a = (i / 28) * Math.PI * 2 + rnd() * 0.2;
    const far = 9.4 + rnd() * 3.6;
    const s = 0.75 + rnd() * rnd() * 1.6;
    r.push(makeRock(
      rnd, [0.6 + Math.sin(a) * far * 1.1, -0.7, Math.cos(a) * far * 0.92],
      [s * 1.25, s * 1.3, s], s * 0.5 + rnd() * 0.4,
      { detail: 7, tilt: 0.45, rim: 0.7, spin: rnd() * 6 },
    ));
  }
  return r;
}

function distanceTo(rocks: Rock[]): Distance {
  const p = new THREE.Vector3();
  return (x, y, z) => {
    let best = 40;
    for (const r of rocks) {
      p.set(x, y, z).sub(r.centre);
      if (p.length() - r.reach > best) continue;
      p.applyQuaternion(r.back).divide(r.size);
      let d = (p.length() - BLANK) * r.least;
      for (const c of r.cuts) d = Math.max(d, (c.n.dot(p) - c.d) * c.scale);
      best = Math.min(best, d);
    }
    return best;
  };
}

function rockGeometry(rocks: Rock[], distance: Distance) {
  const spheres = new Map<number, THREE.BufferGeometry>();
  const sphere = (detail: number) => {
    let g = spheres.get(detail);
    if (!g) {
      const raw = new THREE.IcosahedronGeometry(1, detail);
      raw.deleteAttribute("uv");
      raw.deleteAttribute("normal");
      g = mergeVertices(raw, 1e-4);
      raw.dispose();
      spheres.set(detail, g);
    }
    return g.clone();
  };

  const noise = new ImprovedNoise();
  const v = new THREE.Vector3();
  const out = new THREE.Vector3();
  const parts = rocks.map((r) => {
    const g = sphere(r.detail);
    const p = g.attributes.position;
    const amount = Math.min(1, Math.min(r.size.x, r.size.z) / 8);
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i);
      let reach = BLANK;
      for (const c of r.cuts) {
        const facing = c.n.dot(v);
        if (facing > 1e-4) reach = Math.min(reach, c.d / facing);
      }
      v.multiplyScalar(reach).multiply(r.size).applyQuaternion(r.turn);
      out.copy(v).normalize();
      v.add(r.centre);
      // Weathering: broad swells, worn layers and cracks, but level ground on top
      const level = smooth(v.y, r.top - 0.5, r.top - 0.1);
      const swell =
        noise.noise(v.x * 0.21, v.y * 0.34, v.z * 0.21) * 0.8 +
        noise.noise(v.x * 0.6, v.y * 0.7, v.z * 0.6) * 0.36 +
        noise.noise(v.x * 1.7, v.y * 1.7, v.z * 1.7) * 0.14;
      const layers = Math.sin(v.y * 3.3 + swell * 4) * 0.12;
      const crack = Math.pow(1 - Math.abs(noise.noise(v.x * 0.36 + 9, v.y * 0.13, v.z * 0.36)), 9) * 0.6;
      v.addScaledVector(out, (swell + layers - crack) * amount * (1 - level * 0.85));
      p.setXYZ(i, v.x, v.y, v.z);
    }
    g.computeVertexNormals();
    // Darken crevices, using the free space in front of each point
    const n = g.attributes.normal;
    const shade = new Float32Array(p.count);
    for (let i = 0; i < p.count; i++) {
      const open = (far: number) => THREE.MathUtils.clamp(
        distance(
          p.getX(i) + n.getX(i) * far, p.getY(i) + n.getY(i) * far, p.getZ(i) + n.getZ(i) * far,
        ) / far, 0, 1,
      );
      const foot = p.getY(i) > 3.6 ? smooth(Math.hypot(p.getX(i), p.getZ(i)), 2.2, 3.4) : 1;
      shade[i] = (0.25 + 0.75 * open(0.9)) * (0.45 + 0.55 * open(2.6)) * (0.55 + 0.45 * foot);
    }
    g.setAttribute("shade", new THREE.BufferAttribute(shade, 1));
    return g;
  });
  spheres.forEach((g) => g.dispose());

  const merged = mergeGeometries(parts);
  parts.forEach((g) => g.dispose());
  // Nothing far below the waves is ever seen
  const y = merged.attributes.position;
  const all = merged.index!.array;
  const kept: number[] = [];
  for (let i = 0; i < all.length; i += 3) {
    if (Math.max(y.getY(all[i]), y.getY(all[i + 1]), y.getY(all[i + 2])) > -3.6) {
      kept.push(all[i], all[i + 1], all[i + 2]);
    }
  }
  merged.setIndex(kept);
  return merged;
}

function rockMaterial(world: World) {
  const m = new THREE.MeshStandardMaterial();
  m.onBeforeCompile = (s) => {
    s.uniforms.tRelief = world.tRelief;
    s.vertexShader = s.vertexShader
      .replace("#include <common>", /* glsl */ `#include <common>
        attribute float shade;
        varying float vShade;
        varying vec3 vAt, vUpright;`)
      .replace("#include <begin_vertex>", /* glsl */ `#include <begin_vertex>
        vShade = shade; vAt = position; vUpright = normal;`);
    s.fragmentShader = s.fragmentShader
      .replace("#include <common>", /* glsl */ `#include <common>
        uniform sampler2D tRelief;
        varying float vShade;
        varying vec3 vAt, vUpright;
        // Stone seen from three sides at one scale, adding its slope as it goes
        vec4 stone(float s, vec3 w, float steep, inout vec3 slope) {
          vec4 a = texture2D(tRelief, vAt.zy * s);
          vec4 b = texture2D(tRelief, vAt.xz * s + 0.37);
          vec4 c = texture2D(tRelief, vAt.xy * s + 0.71);
          slope += steep * (w.x * vec3(0.0, a.z, a.y) + w.y * vec3(b.y, 0.0, b.z) + w.z * vec3(c.y, c.z, 0.0));
          return a * w.x + b * w.y + c * w.z;
        }`)
      .replace("#include <color_fragment>", /* glsl */ `
        vec3 upright = normalize(vUpright);
        vec3 sides = pow(abs(upright), vec3(4.0));
        sides /= sides.x + sides.y + sides.z;
        vec3 slope = vec3(0.0);
        vec4 g1 = stone(0.07, sides, 0.34, slope);
        vec4 g2 = stone(0.27, sides, 0.36, slope);
        vec4 g3 = stone(1.1, sides, 0.22, slope);
        float layer = texture2D(tRelief, vec2(vAt.y * 0.14 + g1.r * 0.16, 0.3)).a;
        vec3 rock = mix(vec3(0.030, 0.034, 0.037), vec3(0.150, 0.152, 0.146), smoothstep(0.25, 0.78, g1.r * 0.45 + g2.r * 0.55));
        rock = mix(rock, vec3(0.120, 0.092, 0.064), smoothstep(0.45, 0.72, g1.a) * 0.45);
        rock *= mix(0.65, 1.25, layer) * mix(0.75, 1.25, g3.r);
        // Turf where the ground is high and level, and a dark wet band by the sea
        float turf = smoothstep(0.72, 0.93, upright.y + (g2.a - 0.5) * 0.35) * smoothstep(3.2, 4.4, vAt.y);
        rock = mix(rock, mix(vec3(0.026, 0.036, 0.015), vec3(0.070, 0.076, 0.030), g3.r), turf * 0.88);
        float wet = 1.0 - smoothstep(0.7, 3.3, vAt.y + (g1.a - 0.5) * 2.4);
        rock *= mix(vec3(1.0), vec3(0.34, 0.40, 0.38), wet);
        diffuseColor.rgb = rock * vShade;`)
      .replace("#include <roughnessmap_fragment>", /* glsl */ `
        float roughnessFactor = mix(0.93, 0.36, wet * (1.0 - g2.r * 0.5));`)
      .replace("#include <normal_fragment_maps>", /* glsl */ `
        slope *= 1.0 - turf * 0.5;
        slope -= upright * dot(slope, upright);
        normal = normalize(mat3(viewMatrix) * (upright - slope));`);
  };
  return m;
}

/** Distance from every patch of sea to the nearest rock. */
function shoreTexture(distance: Distance) {
  const N = 192;
  const data = new Uint16Array(N * N);
  for (let j = 0; j < N; j++) {
    for (let i = 0; i < N; i++) {
      const x = ((i + 0.5) / N - 0.5) * SHORE_SPAN;
      const z = ((j + 0.5) / N - 0.5) * SHORE_SPAN;
      data[j * N + i] = THREE.DataUtils.toHalfFloat(distance(x, 0, z));
    }
  }
  const t = new THREE.DataTexture(data, N, N, THREE.RedFormat, THREE.HalfFloatType);
  t.magFilter = t.minFilter = THREE.LinearFilter;
  t.needsUpdate = true;
  return t;
}

function findSurf(distance: Distance) {
  const sites: Surf[] = [];
  for (let z = -24; z <= 24; z += 0.7) {
    for (let x = -24; x <= 24; x += 0.7) {
      if (Math.abs(distance(x, 0, z)) > 0.4) continue;
      let nx = distance(x + 0.5, 0, z) - distance(x - 0.5, 0, z);
      let nz = distance(x, 0, z + 0.5) - distance(x, 0, z - 0.5);
      const l = Math.hypot(nx, nz) || 1;
      nx /= l;
      nz /= l;
      if (nx * WIND.x + nz * WIND.y > -0.2) continue;
      if (sites.some((s) => Math.hypot(s.x - x, s.z - z) < 2.4)) continue;
      sites.push({ x, z, nx, nz });
    }
  }
  return sites;
}

function createGrass(world: World, distance: Distance) {
  const rnd = seeded(5);
  const pos: number[] = [];
  const col: number[] = [];
  const nor: number[] = [];
  const bend: number[] = [];
  const c = new THREE.Color();
  const cos = Math.cos(COTTAGE.turn);
  const sin = Math.sin(COTTAGE.turn);
  let tufts = 0;
  for (let tries = 0; tries < 6000 && tufts < 620; tries++) {
    const x = 0.6 + (rnd() * 2 - 1) * 8;
    const z = (rnd() * 2 - 1) * 6.5;
    if (Math.hypot(x, z) < 2.7) continue;
    const dx = x - COTTAGE.x;
    const dz = z - COTTAGE.z;
    if (Math.abs(dx * cos - dz * sin) < COTTAGE.w / 2 + 0.2 && Math.abs(dx * sin + dz * cos) < COTTAGE.d / 2 + 0.2) continue;
    if (PATH.some(([px, pz]) => Math.hypot(px - x, pz - z) < 0.55)) continue;
    // Only where the ground is level with the plateau
    if (distance(x, PLATEAU - 0.35, z) > -0.15 || distance(x, PLATEAU + 0.4, z) < 0.15) continue;
    tufts++;
    const tall = 0.22 + rnd() * 0.34;
    for (let b = 0; b < 6; b++) {
      const a = rnd() * Math.PI * 2;
      const ox = x + (rnd() - 0.5) * 0.24;
      const oz = z + (rnd() - 0.5) * 0.24;
      const h = tall * (0.6 + rnd() * 0.6);
      const lean = h * 0.45;
      const wx = Math.cos(a) * 0.022;
      const wz = Math.sin(a) * 0.022;
      const y = PLATEAU - 0.1;
      pos.push(ox - wx, y, oz - wz, ox + wx, y, oz + wz, ox - Math.sin(a) * lean, y + h, oz + Math.cos(a) * lean);
      nor.push(0, 1, 0, 0, 1, 0, 0, 1, 0);
      bend.push(0, 0, h);
      c.setHSL(0.17 + rnd() * 0.06, 0.32, 0.13 + rnd() * 0.12);
      col.push(c.r * 0.35, c.g * 0.35, c.b * 0.35, c.r * 0.35, c.g * 0.35, c.b * 0.35, c.r, c.g, c.b);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setAttribute("bend", new THREE.Float32BufferAttribute(bend, 1));
  const m = new THREE.MeshStandardMaterial({ vertexColors: true, side: THREE.DoubleSide, roughness: 1 });
  m.onBeforeCompile = (s) => {
    s.uniforms.uClock = world.uClock;
    s.uniforms.uStorm = world.uStorm;
    s.vertexShader = s.vertexShader
      .replace("#include <common>", "#include <common>\nattribute float bend; uniform float uClock, uStorm;")
      .replace("#include <begin_vertex>", /* glsl */ `#include <begin_vertex>
        float gust = 0.6 + 0.4 * sin(uClock * 2.6 - position.x * 0.9 - position.z * 0.4) + 0.2 * sin(uClock * 7.0 + position.z * 5.0);
        transformed.xz += vec2(${WIND.x.toFixed(4)}, ${WIND.y.toFixed(4)}) * bend * gust * mix(0.25, 0.85, uStorm);`);
  };
  const grass = new THREE.Mesh(g, m);
  grass.receiveShadow = true;
  return grass;
}

export function createIsland(world: World) {
  const rocks = layout(seeded(2024));
  const distance = distanceTo(rocks);
  const group = new THREE.Group();
  const mesh = new THREE.Mesh(rockGeometry(rocks, distance), rockMaterial(world));
  mesh.castShadow = mesh.receiveShadow = true;
  group.add(mesh, createGrass(world, distance));
  world.tShore.value = shoreTexture(distance);
  return { group, distance, surf: findSurf(distance) };
}
