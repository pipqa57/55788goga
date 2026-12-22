import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { HOUSES, type HouseSpec } from "./layout";
import { POND, groundHeight } from "./terrain";
import { Batch, seeded } from "../shared/three-utils";

const SNOW = "#edf3ff";
const TIMBER = "#49312c";
const WARM = "#ffb45c";
const BULBS = ["#ff5a4d", "#ffc04d", "#58d68d", "#5aa9ff"];

function window_(b: Batch, x: number, y: number, z: number, side = 0, w = 0.75, h = 0.95) {
  // side 0: facing +z, ±1: facing ±x
  const rot: [number, number, number] = [0, (side * Math.PI) / 2, 0];
  const at = (lx: number, ly: number, lz: number): [number, number, number] =>
    side === 0 ? [x + lx, y + ly, z + lz] : [x + lz * side, y + ly, z - lx * side];
  b.box([w + 0.2, h + 0.2, 0.1], "#f0e6d6", at(0, 0, 0.02), rot);
  b.box([w, h, 0.04], WARM, at(0, 0, 0.07), rot, 1.7);
  b.box([0.06, h, 0.05], "#f0e6d6", at(0, 0, 0.1), rot);
  b.box([w, 0.06, 0.05], "#f0e6d6", at(0, 0.08, 0.1), rot);
  b.add(new RoundedBoxGeometry(w + 0.35, 0.14, 0.26, 2, 0.06), SNOW, at(0, -h / 2 - 0.08, 0.12), rot);
}

function gable(w: number, rise: number, depth: number) {
  const s = new THREE.Shape();
  s.moveTo(-w / 2, 0);
  s.lineTo(w / 2, 0);
  s.lineTo(0, rise);
  s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth, bevelEnabled: false });
  g.translate(0, 0, -depth / 2);
  return g;
}

function buildHouse(b: Batch, s: HouseSpec, index: number, chimneys: THREE.Vector3[]) {
  const { w, d, h } = s;
  const x = Math.sin(s.angle) * s.r;
  const z = Math.cos(s.angle) * s.r;
  const jitter = ((index * 37) % 11) / 11 - 0.5;
  b.frame
    .makeRotationY(s.angle + Math.PI + jitter * 0.22)
    .setPosition(x, groundHeight(x, z) - 0.05, z);
  const front = d / 2;
  const rise = w * (s.church ? 0.72 : 0.56);

  b.box([w + 0.25, 1.4, d + 0.25], "#666a80", [0, -0.35, 0]);
  b.box([w, h, d], s.wall, [0, h / 2, 0]);
  b.add(gable(w, rise, d), s.wall, [0, h, 0]);

  // Roof with a thick, soft slab of snow on each side
  const a = Math.atan2(rise, w / 2);
  const len = Math.hypot(rise, w / 2) + 0.55;
  for (const side of [-1, 1]) {
    const slab = (off: number, along: number): [number, number, number] => [
      side * (Math.cos(a) * along + Math.sin(a) * off),
      h + rise - Math.sin(a) * along + Math.cos(a) * off,
      0,
    ];
    b.box([len, 0.14, d + 0.9], s.roof, slab(0.07, len / 2), [0, 0, -side * a]);
    b.add(
      new RoundedBoxGeometry(len - 0.08, 0.3, d + 0.82, 3, 0.13),
      SNOW, slab(0.27, len / 2 - 0.02), [0, 0, -side * a],
    );
    // Icicles and a string of lights below the eaves
    const eave = slab(0, len);
    for (let i = 0; i < 11; i++) {
      const iz = -d / 2 + (i / 10) * d;
      const l = 0.16 + ((i * 7 + index * 3) % 5) * 0.06;
      b.add(new THREE.ConeGeometry(0.035, l, 5), "#cfe4ff", [eave[0], eave[1] - l / 2, iz], [Math.PI, 0, 0]);
    }
    if (!s.church) {
      const n = 9;
      for (let i = 0; i <= n; i++) {
        const p = slab(-0.05, 0.15 + (i / n) * (len - 0.25));
        b.add(new THREE.SphereGeometry(0.06, 8, 6), BULBS[(i + index) % 4], [p[0], p[1] - 0.06, d / 2 + 0.47], [0, 0, 0], 1.8);
      }
    }
  }
  b.add(new THREE.CylinderGeometry(0.27, 0.27, d + 0.8, 12), SNOW, [0, h + rise + 0.2, 0], [Math.PI / 2, 0, 0]);

  // Half-timbering
  const beam = (bw: number, bh: number, bx: number, by: number, r = 0) =>
    b.box([bw, bh, 0.1], TIMBER, [bx, by, front + 0.02], [0, 0, r]);
  if (!s.church) {
    for (const e of [-1, 1]) {
      beam(0.18, h, (e * (w - 0.18)) / 2, h / 2);
      for (const k of [-1, 1]) b.box([0.12, h, 0.18], TIMBER, [e * (w / 2 + 0.01), h / 2, k * (d / 2 - 0.09)]);
      b.box([0.1, 0.16, d], TIMBER, [e * (w / 2 + 0.01), h - 0.1, 0]);
    }
    beam(w, 0.18, 0, h);
    beam(0.14, rise * 0.88, 0, h + rise * 0.42);
    beam(rise * 0.7, 0.12, -w * 0.18, h + rise * 0.26, 0.75);
    beam(rise * 0.7, 0.12, w * 0.18, h + rise * 0.26, -0.75);
  }

  // Door, wreath, steps
  b.box([1.15, 1.95, 0.1], "#f0e6d6", [0, 0.98, front + 0.03]);
  b.box([0.92, 1.8, 0.1], s.wall === "#b9534a" ? "#2f5b50" : "#8e3436", [0, 0.92, front + 0.08]);
  b.add(new THREE.TorusGeometry(0.2, 0.075, 7, 18), "#2f6b46", [0, 1.35, front + 0.17]);
  b.add(new THREE.SphereGeometry(0.07, 8, 6), "#d8343f", [0, 1.16, front + 0.25]);
  b.add(new THREE.SphereGeometry(0.045, 8, 6), "#e0b050", [0.33, 0.88, front + 0.16]);
  b.box([1.5, 0.22, 0.7], "#7c8098", [0, 0.06, front + 0.4]);
  b.add(new RoundedBoxGeometry(1.5, 0.35, 0.85, 3, 0.12), SNOW, [0, 2.15, front + 0.3], [0.18, 0, 0]);

  const wx = w / 2 - 0.75;
  const wy = 1.4;
  window_(b, -wx, wy, front);
  window_(b, wx, wy, front);
  for (const side of [-1, 1]) {
    window_(b, (side * w) / 2, wy, -d * 0.24, side);
    window_(b, (side * w) / 2, wy, d * 0.24, side);
  }

  if (s.church) {
    const tz = front - 0.4;
    const th = 8.2;
    b.box([2.1, th, 2.1], s.wall, [0, th / 2, tz]);
    b.box([2.35, 0.2, 2.35], "#8a8598", [0, 5.6, tz]);
    b.box([2.45, 0.25, 2.45], "#8a8598", [0, th, tz]);
    b.box([1.1, 1.9, 0.12], "#7a3a35", [0, 0.95, tz + 1.08]);
    window_(b, 0, 3.3, tz + 1.05, 0, 0.7, 1.4);
    b.add(new THREE.CylinderGeometry(0.62, 0.62, 0.1, 28), "#4a4560", [0, 4.85, tz + 1.07], [Math.PI / 2, 0, 0]);
    b.add(new THREE.CylinderGeometry(0.52, 0.52, 0.08, 28), "#ffe0a8", [0, 4.85, tz + 1.11], [Math.PI / 2, 0, 0], 1.1);
    b.box([0.06, 0.4, 0.04], "#2c2740", [0, 5.0, tz + 1.17]);
    b.box([0.05, 0.3, 0.04], "#2c2740", [0.1, 4.78, tz + 1.17], [0, 0, 1]);
    for (const e of [0, 1, -1]) {
      if (e) window_(b, e * 1.05, 6.8, tz, e, 0.7, 1.2);
      else window_(b, 0, 6.8, tz + 1.05, 0, 0.7, 1.2);
    }
    b.add(new THREE.ConeGeometry(1.75, 4.4, 4), s.roof, [0, th + 2.3, tz], [0, Math.PI / 4, 0]);
    b.add(new THREE.ConeGeometry(1.32, 3.35, 4), SNOW, [0, th + 2.95, tz], [0, Math.PI / 4, 0]);
    b.add(new THREE.SphereGeometry(0.16, 12, 10), "#f2c66d", [0, th + 4.7, tz], [0, 0, 0], 1.1);
  } else {
    const cx = w * 0.27;
    const cy = h + rise * 0.95;
    b.box([0.6, 1.9, 0.6], "#7b4b48", [cx, cy - 0.2, -d * 0.2]);
    b.add(new RoundedBoxGeometry(0.76, 0.24, 0.76, 3, 0.1), SNOW, [cx, cy + 0.82, -d * 0.2]);
    chimneys.push(new THREE.Vector3(cx, cy + 0.95, -d * 0.2).applyMatrix4(b.frame));
  }
  return new THREE.Vector3(0, 0, front + 1.5).applyMatrix4(b.frame);
}

function spillTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d")!;
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "rgba(255,255,255,1)");
  g.addColorStop(0.4, "rgba(255,255,255,.4)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

function skater(coat: string, hat: string) {
  const b = new Batch();
  b.add(new THREE.ConeGeometry(0.27, 0.75, 10), coat, [0, 0.72, 0]);
  b.add(new THREE.CapsuleGeometry(0.16, 0.25, 4, 10), coat, [0, 0.88, 0]);
  b.add(new THREE.SphereGeometry(0.15, 14, 10), "#e9b896", [0, 1.27, 0]);
  b.add(new THREE.SphereGeometry(0.165, 14, 8, 0, 6.3, 0, 1.5), hat, [0, 1.3, 0]);
  b.add(new THREE.SphereGeometry(0.06, 8, 6), SNOW, [0, 1.49, 0]);
  b.add(new THREE.TorusGeometry(0.13, 0.05, 6, 12), hat, [0, 1.12, 0], [Math.PI / 2, 0, 0]);
  for (const s of [-1, 1]) {
    b.add(new THREE.CapsuleGeometry(0.05, 0.38, 3, 7), coat, [s * 0.27, 0.92, 0], [0, 0, s * 0.95]);
    b.add(new THREE.CapsuleGeometry(0.055, 0.3, 3, 7), "#30344f", [s * 0.09, 0.28, s * 0.1], [s * 0.3, 0, 0]);
    b.box([0.07, 0.05, 0.34], "#d5dcec", [s * 0.09, 0.04, s * 0.16]);
  }
  return b.build();
}

export function createVillage() {
  const group = new THREE.Group();
  const b = new Batch();
  const chimneys: THREE.Vector3[] = [];
  const spills: { p: THREE.Vector3; size: number }[] = [];
  HOUSES.forEach((s, i) => spills.push({ p: buildHouse(b, s, i, chimneys), size: 6.5 }));

  // Lamp posts around the square
  const lamps: THREE.Vector3[] = [];
  for (const deg of [38, 88, 140, 215, 270, 322]) {
    const a = THREE.MathUtils.degToRad(deg);
    const x = Math.sin(a) * 8.6;
    const z = Math.cos(a) * 8.6;
    b.frame.makeTranslation(x, 0, z);
    b.add(new THREE.CylinderGeometry(0.16, 0.22, 0.4, 8), "#272b40", [0, 0.2, 0]);
    b.add(new THREE.CylinderGeometry(0.055, 0.075, 2.7, 8), "#272b40", [0, 1.5, 0]);
    b.box([0.4, 0.06, 0.4], "#272b40", [0, 2.86, 0]);
    b.box([0.28, 0.4, 0.28], WARM, [0, 3.09, 0], undefined, 2.4);
    for (const ex of [-1, 1])
      for (const ez of [-1, 1]) b.box([0.04, 0.44, 0.04], "#272b40", [ex * 0.16, 3.1, ez * 0.16]);
    b.add(new THREE.ConeGeometry(0.36, 0.26, 4), "#272b40", [0, 3.43, 0], [0, Math.PI / 4, 0]);
    b.add(new THREE.SphereGeometry(0.21, 12, 6, 0, 6.3, 0, 1.57), SNOW, [0, 3.44, 0]);
    b.add(new THREE.TorusGeometry(0.17, 0.055, 6, 14), "#2f6b46", [0, 2.45, 0.09]);
    b.add(new THREE.SphereGeometry(0.05, 8, 6), "#d8343f", [0, 2.28, 0.15]);
    lamps.push(new THREE.Vector3(x, 3.1, z));
    spills.push({ p: new THREE.Vector3(x, 0, z), size: 7 });
  }

  // Benches facing the tree
  for (const deg of [63, 115, 243, 297]) {
    const a = THREE.MathUtils.degToRad(deg);
    b.frame.makeRotationY(a + Math.PI).setPosition(Math.sin(a) * 8.7, 0, Math.cos(a) * 8.7);
    for (const e of [-0.65, 0.65]) b.box([0.1, 0.5, 0.5], "#272b40", [e, 0.25, 0]);
    b.box([1.7, 0.09, 0.55], "#7d5139", [0, 0.52, 0]);
    b.box([1.7, 0.42, 0.08], "#7d5139", [0, 0.92, -0.27], [-0.15, 0, 0]);
    b.add(new RoundedBoxGeometry(1.6, 0.14, 0.45, 3, 0.06), SNOW, [0, 0.62, 0.02]);
  }

  // Snowman
  b.frame.makeRotationY(0.35).setPosition(8.2, -0.05, 9.2);
  b.add(new THREE.SphereGeometry(0.72, 24, 18), SNOW, [0, 0.62, 0]);
  b.add(new THREE.SphereGeometry(0.52, 24, 18), SNOW, [0, 1.6, 0]);
  b.add(new THREE.SphereGeometry(0.36, 24, 18), SNOW, [0, 2.3, 0]);
  b.add(new THREE.ConeGeometry(0.06, 0.42, 8), "#f0813a", [0, 2.28, 0.52], [Math.PI / 2, 0, 0]);
  for (const s of [-1, 1]) {
    b.add(new THREE.SphereGeometry(0.045, 8, 6), "#20222e", [s * 0.13, 2.41, 0.32]);
    b.add(new THREE.CylinderGeometry(0.025, 0.04, 0.95, 5), TIMBER, [s * 0.85, 1.85, 0], [0, 0, -s * 1.05]);
  }
  for (const y of [1.35, 1.58, 1.8]) b.add(new THREE.SphereGeometry(0.05, 8, 6), "#20222e", [0, y, y > 1.7 ? 0.48 : 0.51]);
  b.add(new THREE.TorusGeometry(0.33, 0.09, 8, 20), "#c23a42", [0, 2.02, 0], [Math.PI / 2, 0, 0]);
  b.box([0.18, 0.65, 0.08], "#c23a42", [0.2, 1.72, 0.47], [-0.1, 0, 0.12]);
  b.add(new THREE.CylinderGeometry(0.44, 0.44, 0.05, 20), "#292a3a", [0, 2.6, 0]);
  b.add(new THREE.CylinderGeometry(0.27, 0.29, 0.45, 20), "#292a3a", [0, 2.84, 0]);
  b.add(new THREE.CylinderGeometry(0.295, 0.295, 0.1, 20), "#c23a42", [0, 2.68, 0]);

  // Rail fence beyond the pond
  for (let i = 0; i < 9; i++) {
    const a = THREE.MathUtils.degToRad(-72 + i * 9 - 90);
    const x = POND.x + Math.sin(a) * 6.4;
    const z = POND.z + Math.cos(a) * 6.4;
    b.frame.makeRotationY(a).setPosition(x, groundHeight(x, z), z);
    b.box([0.14, 1, 0.14], TIMBER, [0, 0.45, 0]);
    b.add(new THREE.SphereGeometry(0.13, 8, 5), SNOW, [0, 0.97, 0]);
    if (i < 8) for (const y of [0.42, 0.75]) b.box([1.02, 0.09, 0.07], TIMBER, [0.5, y, -0.04], [0, 0.08, 0]);
  }

  // Presents under the tree
  const rnd = seeded(12);
  const wraps = [["#c23a42", "#f3d28b"], ["#2f6b5a", "#f1e9d8"], ["#e9dfcc", "#c23a42"], ["#35548f", "#f3d28b"]];
  for (let i = 0; i < 15; i++) {
    const a = (i / 15) * Math.PI * 2;
    const r = 2.5 + rnd() * 1.4;
    const s = 0.5 + rnd() * 0.4;
    const h = s * (0.6 + rnd() * 0.6);
    const [paper, ribbon] = wraps[i % 4];
    b.frame.makeRotationY(rnd() * 6).setPosition(Math.sin(a) * r, 0, Math.cos(a) * r);
    b.box([s, h, s], paper, [0, h / 2, 0]);
    b.box([s + 0.02, h + 0.02, s * 0.16], ribbon, [0, h / 2, 0]);
    b.box([s * 0.16, h + 0.02, s + 0.02], ribbon, [0, h / 2, 0]);
    for (const e of [-1, 1])
      b.add(new THREE.TorusGeometry(s * 0.14, s * 0.045, 6, 12), ribbon, [e * s * 0.13, h + s * 0.1, 0], [0, 0.5, 0]);
  }
  group.add(b.build());

  // Warm light spilling from windows and lamps on to the snow
  const spillMat = new THREE.MeshBasicMaterial({
    map: spillTexture(), color: "#ff9a4a", transparent: true, opacity: 0.2,
    blending: THREE.AdditiveBlending, depthWrite: false, fog: false,
  });
  const quad = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
  for (const s of spills) {
    const m = new THREE.Mesh(quad, spillMat);
    m.position.set(s.p.x, groundHeight(s.p.x, s.p.z) + 0.14, s.p.z);
    m.scale.setScalar(s.size);
    group.add(m);
  }

  // Soft light from four of the lamps
  const lampLights = [0, 2, 3, 5].map((i) => {
    const l = new THREE.PointLight("#ffac5e", 13, 15, 1.8);
    l.position.copy(lamps[i]);
    group.add(l);
    return l;
  });

  const skaters = [skater("#c23a42", "#f1e9d8"), skater("#3f7f8c", "#e6a94e")];
  skaters.forEach((s) => group.add(s));

  return {
    group,
    chimneys,
    update(t: number) {
      lampLights.forEach((l, i) => (l.intensity = 13 + Math.sin(t * 2.1 + i * 2) * 0.7));
      skaters.forEach((s, i) => {
        const dir = i ? -1 : 1;
        const a = t * (0.42 + i * 0.1) * dir + i * 2.5;
        const r = i ? 1.4 : 2.9;
        s.position.set(POND.x + Math.cos(a) * r, -0.17, POND.z + Math.sin(a) * r);
        s.rotation.set(0, -a + (dir > 0 ? 0 : Math.PI), dir * 0.1 + Math.sin(t * 2.4 + i) * 0.09);
      });
    },
  };
}
