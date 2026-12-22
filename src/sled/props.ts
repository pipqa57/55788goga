import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { seeded } from "../shared/random";
import { Batch, type Vec3 } from "../shared/three-utils";
import { RAMP, mix, type Course, type Ramp } from "./course";
import { PAINT } from "./look";

const TAU = Math.PI * 2;
const SNOW = new THREE.Color("#f5f7fb");
const SNOW_SHADE = new THREE.Color("#c4d3ea");

/** Builds a mesh out of closed rings of coloured points. */
class Mold {
  private readonly pos: number[] = [];
  private readonly col: number[] = [];
  private readonly index: number[] = [];

  point(x: number, y: number, z: number, c: THREE.Color) {
    this.pos.push(x, y, z);
    this.col.push(c.r, c.g, c.b);
    return this.pos.length / 3 - 1;
  }

  /** Joins an upper ring to the one outside or below it. */
  join(a: number[], b: number[]) {
    for (let i = 0; i < a.length; i++) {
      const j = (i + 1) % a.length;
      this.index.push(a[i], b[i], a[j], a[j], b[i], b[j]);
    }
  }

  /** One quad: two points uphill, then the two below them. */
  quad(a: number, b: number, below: number, belowB: number) {
    this.index.push(a, b, below, b, belowB, below);
  }

  finish() {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(this.col, 3));
    g.setIndex(this.index);
    g.computeVertexNormals();
    return g;
  }
}

/** A snow-laden fir, 7.8 metres tall. The coarse one is for the distance. */
export function firGeometry(fine: boolean) {
  const rnd = seeded(14);
  const m = new Mold();
  const deep = new THREE.Color("#12302f");
  const green = new THREE.Color("#23564a");
  const tip = new THREE.Color("#4a8371");
  const bark = new THREE.Color("#4b372c");

  const trunk = (y: number, r: number) =>
    Array.from({ length: 6 }, (_, i) => m.point(Math.sin((i / 6) * TAU) * r, y, Math.cos((i / 6) * TAU) * r, bark));
  m.join(trunk(1.6, 0.14), trunk(-0.8, 0.22));

  const TIERS = 6;
  for (let k = 0; k < TIERS; k++) {
    const t = k / (TIERS - 1);
    const wide = mix(1.95, 0.6, t ** 0.94);
    const rim = mix(0.9, 5.75, t ** 0.95);
    const top = rim + mix(2.1, 1.95, t);
    const count = fine ? [18, 18, 16, 14, 12, 10][k] : 6;
    const spin = rnd() * 6;
    // Branches alternate between long drooping tips and the gaps between them
    const spokes = Array.from({ length: count }, (_, i) => {
      const long = i % 2 === 0;
      const y = rim - (long ? 0.24 * (wide / 1.95) : 0) + (rnd() - 0.5) * 0.14;
      return {
        a: spin + (i / count) * TAU, y, mid: mix(y, top, 0.32),
        r: wide * (long ? 1 : fine ? 0.76 : 0.88) * (0.92 + rnd() * 0.16),
        // Snow lies deep between the tips and thin along them
        cover: (long ? 0.5 : 0.68) + rnd() * 0.18,
      };
    });
    type Spoke = (typeof spokes)[number];
    const surface = (s: Spoke, share: number) =>
      share < 0.5 ? mix(top, s.mid, share / 0.5) : mix(s.mid, s.y, (share - 0.5) / 0.5);
    const ring = (share: number | ((s: Spoke) => number), lift: number, c: THREE.Color) =>
      spokes.map((s) => {
        const at = typeof share === "number" ? share : share(s);
        return m.point(Math.sin(s.a) * s.r * at, surface(s, at) + lift, Math.cos(s.a) * s.r * at, c);
      });
    const chain = (...rings: number[][]) => rings.slice(1).forEach((r, i) => m.join(rings[i], r));

    // Branches start where the snow ends: two skins laid close would flicker
    if (fine) {
      chain(ring(0.03, 0.06, SNOW), ring(0.42, 0.09, SNOW), ring((s) => s.cover, 0.1, SNOW), ring((s) => s.cover + 0.05, -0.05, SNOW_SHADE));
      chain(ring((s) => s.cover - 0.02, -0.03, green), ring(1, 0, tip), ring(0.4, -0.3, deep));
    } else {
      chain(ring(0.03, 0.06, SNOW), ring(0.64, 0.08, SNOW), ring(0.68, -0.02, green), ring(1, 0, tip));
    }
  }
  return m.finish();
}

/** A boulder about a metre in radius, cut by flat planes, with a cap of snow. */
export function rockGeometry(seed: number) {
  const rnd = seeded(seed);
  const cuts = Array.from({ length: 13 }, () => {
    const n = new THREE.Vector3(rnd() * 2 - 1, rnd() * 1.3 - 0.35, rnd() * 2 - 1).normalize();
    return { n, d: 0.72 + rnd() * 0.27, tone: 0.75 + rnd() * 0.45 };
  });
  const v = new THREE.Vector3();
  const reach = () => {
    let r = 1.12;
    let tone = 1;
    for (const c of cuts) {
      const facing = c.n.dot(v);
      if (facing > 0.01 && c.d / facing < r) {
        r = c.d / facing;
        tone = c.tone;
      }
    }
    return { r, tone };
  };

  const body = new THREE.IcosahedronGeometry(1, 5);
  body.deleteAttribute("uv");
  const p = body.attributes.position;
  const col = new Float32Array(p.count * 3);
  const stone = new THREE.Color("#7c8190");
  const c = new THREE.Color();
  for (let i = 0; i < p.count; i += 3) {
    let tone = 0;
    for (let k = i; k < i + 3; k++) {
      v.fromBufferAttribute(p, k).normalize();
      const hit = reach();
      tone += hit.tone / 3;
      v.multiplyScalar(hit.r);
      p.setXYZ(k, v.x, v.y * 0.86, v.z);
    }
    c.copy(stone).multiplyScalar(tone * mix(0.6, 1.1, (p.getY(i) + 0.9) / 1.8));
    for (let k = i; k < i + 3; k++) c.toArray(col, k * 3);
  }
  body.setAttribute("color", new THREE.BufferAttribute(col, 3));
  body.computeVertexNormals();

  // The cap follows the stone, thickest on top, and tucks in at its edge
  const m = new Mold();
  const AROUND = 20;
  const edge = Array.from({ length: AROUND }, (_, i) => 0.98 + 0.2 * Math.sin((i / AROUND) * TAU * 2 + seed) + rnd() * 0.16);
  const rings = [0.02, 0.35, 0.65, 0.88, 1].map((share) => edge.map((limit, i) => {
    const a = (i / AROUND) * TAU;
    v.setFromSphericalCoords(1, limit * share, a);
    const thick = share === 1 ? -0.05 : 0.13 * (1 - share ** 4);
    v.multiplyScalar(reach().r + thick);
    return m.point(v.x, v.y * 0.86 + (share === 1 ? 0 : 0.04), v.z, share === 1 ? SNOW_SHADE : SNOW);
  }));
  rings.slice(1).forEach((r, i) => m.join(rings[i], r));
  const cap = m.finish().toNonIndexed();
  const g = mergeGeometries([body, cap]);
  body.dispose();
  cap.dispose();
  return g;
}

/** Wrapped boxes in five sizes and papers, resting on the ground. */
export function giftGeometries() {
  const kinds: [Vec3, string, string][] = [
    [[0.62, 0.5, 0.62], "#cf3a30", "#ffeccb"],
    [[0.52, 0.64, 0.52], "#2069b3", "#ffd05a"],
    [[0.72, 0.42, 0.56], "#26895f", "#ffeccb"],
    [[0.58, 0.56, 0.58], "#eca520", "#c5352c"],
    [[0.64, 0.38, 0.5], "#8a3f86", "#ffd05a"],
  ];
  return kinds.map(([[w, h, d], paper, ribbon]) => {
    const b = new Batch();
    b.box([w, h, d], paper, [0, h / 2, 0]);
    b.box([w + 0.05, h * 0.2, d + 0.05], paper, [0, h * 0.9, 0]);
    b.box([w + 0.07, h + 0.03, w * 0.17], ribbon, [0, h / 2 + 0.01, 0]);
    b.box([w * 0.17, h + 0.03, d + 0.07], ribbon, [0, h / 2 + 0.01, 0]);
    for (const s of [-1, 1]) {
      b.add(new THREE.TorusGeometry(0.1, 0.034, 6, 12), ribbon, [s * 0.1, h + 0.09, 0], [0, 0.5, s * 0.5]);
      b.box([0.07, 0.02, 0.2], ribbon, [s * 0.09, h + 0.04, 0.1], [0.25, s * 0.6, 0]);
    }
    b.add(new THREE.SphereGeometry(0.05, 8, 6), ribbon, [0, h + 0.06, 0]);
    return b.merge();
  });
}

/** Packed snow with a blue-dyed lip, as in snow parks. Follows the real ground. */
export function rampGeometry(course: Course, ramp: Ramp) {
  const m = new Mold();
  const white = new THREE.Color("#eef2f9");
  const dye = new THREE.Color("#3f86cf");
  const flank = new THREE.Color("#b5c9e6");
  const ACROSS = 14;
  const ALONG = 12;
  const wide = RAMP.half + 0.3;
  const base = course.ground(ramp.x, ramp.d);
  const at = (before: number, across: number, c: THREE.Color, sunk = 0) => {
    const x = ramp.x - ramp.lean * before + across;
    const d = ramp.d - before;
    const y = sunk ? course.ground(x, d) - sunk : course.surface(x, d) + 0.02;
    return m.point(x - ramp.x, y - base, before, c);
  };
  const row = (before: number, c: (side: number) => THREE.Color, sunk = 0) =>
    Array.from({ length: ACROSS + 1 }, (_, i) => {
      const across = (i / ACROSS) * 2 * wide - wide;
      return at(before, across, c(Math.abs(across) / wide), sunk);
    });
  const strip = (a: number[], b: number[]) => {
    for (let i = 0; i < ACROSS; i++) m.quad(a[i], a[i + 1], b[i], b[i + 1]);
  };
  const BAND = 1.1;
  const top = (side: number) => (side > 0.84 ? flank : white);
  const rows = Array.from({ length: ALONG + 1 }, (_, j) => row(mix(RAMP.length, BAND, j / ALONG), top));
  rows.slice(1).forEach((r, j) => strip(rows[j], r));
  // A band of dye along the lip, then the drop
  const band = [BAND, BAND / 2, 0].map((before) => row(before, () => dye));
  strip(band[0], band[1]);
  strip(band[1], band[2]);
  strip(row(0, () => flank), row(-0.12, () => SNOW_SHADE, 0.3));
  const g = m.finish();
  const p = g.attributes.position;
  g.setAttribute("uv", new THREE.Float32BufferAttribute(
    Array.from({ length: p.count }, (_, i) => [p.getX(i) / 8, p.getZ(i) / 8]).flat(), 2,
  ));
  return g;
}

/** Short pole with a red pennant, for the sides of a ramp. */
export function flagGeometry() {
  const b = new Batch();
  b.add(new THREE.CylinderGeometry(0.03, 0.035, 2.3, 6), "#e8edf4", [0, 0.95, 0]);
  const cloth = new THREE.Shape([new THREE.Vector2(0, 0), new THREE.Vector2(0, 0.46), new THREE.Vector2(0.72, 0.2)]);
  b.add(new THREE.ExtrudeGeometry(cloth, { depth: 0.02, bevelEnabled: false }), PAINT.lacquer, [0.02, 1.6, -0.01]);
  return b.merge();
}

/** Wooden sled with steel runners. It points along -z and rests on y = 0. */
export function sledGeometry() {
  const b = new Batch();
  for (const s of [-1, 1]) {
    const path = [
      [0.86, 0.05], [0.8, 0.03], [0.3, 0.028], [-0.3, 0.028], [-0.66, 0.05],
      [-0.9, 0.17], [-0.97, 0.34], [-0.87, 0.47], [-0.7, 0.45],
    ].map(([z, y]) => new THREE.Vector3(s * 0.28, y, z));
    b.add(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(path), 36, 0.03, 6), PAINT.steel);
    for (const z of [0.66, 0.06, -0.52]) b.rod([s * 0.28, 0.04, z], [s * 0.23, 0.33, z], 0.026, PAINT.wood);
    b.rod([s * 0.28, 0.45, -0.88], [s * 0.1, 0.62, -0.42], 0.011, PAINT.cream, 5);
  }
  for (const z of [0.66, 0.06, -0.52]) b.box([0.62, 0.045, 0.07], PAINT.wood, [0, 0.33, z]);
  for (let i = -2; i <= 2; i++) {
    b.box([0.105, 0.03, 1.62], i ? PAINT.lacquer : PAINT.cream, [i * 0.121, 0.368, 0.04]);
  }
  return b.merge();
}

/** The rider in parts, each hanging from the joint it turns about. */
export function riderGeometries() {
  const torso = new Batch();
  torso.add(new THREE.CapsuleGeometry(0.185, 0.2, 5, 14), PAINT.coat, [0, 0.24, 0]);
  torso.add(new THREE.CylinderGeometry(0.19, 0.25, 0.2, 14), PAINT.coat, [0, 0.07, 0]);
  torso.add(new THREE.CylinderGeometry(0.255, 0.255, 0.05, 14), "#b97c17", [0, -0.02, 0]);
  torso.box([0.035, 0.36, 0.02], "#b97c17", [0, 0.22, -0.185]);
  torso.add(new THREE.TorusGeometry(0.115, 0.055, 7, 16), PAINT.lacquer, [0, 0.46, 0], [Math.PI / 2, 0, 0]);

  const head = new Batch();
  head.add(new THREE.SphereGeometry(0.18, 18, 14), PAINT.skin, [0, 0.16, 0]);
  head.add(new THREE.SphereGeometry(0.028, 8, 6), "#e59f7c", [0, 0.14, -0.18]);
  for (const s of [-1, 1]) {
    head.add(new THREE.SphereGeometry(0.02, 8, 6), "#26303f", [s * 0.065, 0.185, -0.165]);
    head.add(new THREE.SphereGeometry(0.035, 8, 6), "#ee9d86", [s * 0.1, 0.12, -0.135]);
  }
  head.add(new THREE.SphereGeometry(0.186, 18, 12), PAINT.hair, [0, 0.17, 0.022]);
  for (const s of [-1, 1]) head.add(new THREE.CapsuleGeometry(0.042, 0.1, 4, 8), PAINT.hair, [s * 0.13, 0.03, 0.09], [0.2, 0, s * 0.25]);
  head.add(new THREE.SphereGeometry(0.2, 18, 10, 0, TAU, 0, 1.5), PAINT.hat, [0, 0.2, 0.012], [0.12, 0, 0]);
  head.add(new THREE.TorusGeometry(0.187, 0.04, 8, 20), PAINT.cream, [0, 0.215, 0.01], [Math.PI / 2 + 0.12, 0, 0]);
  head.add(new THREE.SphereGeometry(0.075, 10, 8), PAINT.cream, [0, 0.43, 0.04]);

  const arm = new Batch();
  arm.add(new THREE.CapsuleGeometry(0.068, 0.27, 4, 9), PAINT.coat, [0, -0.16, 0]);
  arm.add(new THREE.SphereGeometry(0.078, 10, 8), PAINT.lacquer, [0, -0.37, 0]);

  const leg = new Batch();
  leg.add(new THREE.CapsuleGeometry(0.085, 0.36, 4, 9), PAINT.trousers, [0, -0.22, 0]);
  leg.add(new THREE.CapsuleGeometry(0.09, 0.1, 4, 9), PAINT.boots, [0, -0.52, 0]);
  leg.add(new THREE.CapsuleGeometry(0.075, 0.1, 4, 9), PAINT.boots, [0, -0.57, -0.07], [Math.PI / 2, 0, 0]);
  return { torso: torso.merge(), head: head.merge(), arm: arm.merge(), leg: leg.merge() };
}
