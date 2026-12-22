import * as THREE from "three";
import { Batch, smooth } from "../shared/three-utils";
import { seaHeight } from "./sea";
import type { World } from "./world";

const LONG = 5;
/** The boat makes slow circles to windward, under the moon. */
const COURSE = { x: -33, z: -13, r: 5 };

const beam = (t: number) =>
  0.92 * (1 - Math.max(0, (t - 0.36) / 0.64) ** 2.4) * (0.78 + 0.22 * smooth(t, 0, 0.36));
const sheer = (t: number) => 0.62 + 0.62 * t ** 2.6 + 0.14 * (1 - t) ** 3;
const keel = (t: number) => -0.55 * (1 - t ** 6);

/** Lofted hull with a deck and a flat stern. The bow points along +z. */
function hull() {
  const ALONG = 22;
  const AROUND = 28;
  const pos: number[] = [];
  const col: number[] = [];
  const index: number[] = [];
  const paint = {
    bottom: new THREE.Color("#5e2620"), side: new THREE.Color("#22505c"),
    stripe: new THREE.Color("#cdcabd"), deck: new THREE.Color("#5a4836"),
  };
  const point = (x: number, y: number, z: number, c: THREE.Color) => {
    pos.push(x, y, z);
    col.push(c.r, c.g, c.b);
    return pos.length / 3 - 1;
  };
  for (let i = 0; i <= ALONG; i++) {
    const t = i / ALONG;
    const top = sheer(t);
    const low = keel(t);
    for (let j = 0; j <= AROUND; j++) {
      const a = (j / AROUND - 0.5) * Math.PI;
      const s = Math.sin(a);
      const y = top + (low - top) * Math.max(0, Math.cos(a)) ** 0.9;
      const rake = 0.45 * t ** 4 * ((y - low) / (top - low + 0.01));
      const c = y < 0.08 ? paint.bottom : y > top - 0.14 ? paint.stripe : paint.side;
      point(Math.sign(s) * Math.abs(s) ** 0.72 * beam(t), y, (t - 0.5) * LONG + rake, c);
      if (i < ALONG && j < AROUND) {
        const p = i * (AROUND + 1) + j;
        const q = p + AROUND + 1;
        index.push(p, q, p + 1, p + 1, q, q + 1);
      }
    }
  }
  const stern = point(0, 0.2, -LONG / 2, paint.side);
  for (let j = 0; j < AROUND; j++) index.push(stern, j, j + 1);
  let left = -1;
  let right = -1;
  for (let i = 0; i <= ALONG; i++) {
    const t = i / ALONG;
    const z = (t - 0.5) * LONG + 0.4 * t ** 4;
    const l = point(-beam(t) * 0.97, sheer(t) - 0.16, z, paint.deck);
    const r = point(beam(t) * 0.97, sheer(t) - 0.16, z, paint.deck);
    if (i) index.push(left, right, l, l, right, r);
    left = l;
    right = r;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(index);
  g.computeVertexNormals();
  return g;
}

export function createBoat(world: World) {
  const group = new THREE.Group();
  group.rotation.order = "YXZ";
  group.add(new THREE.Mesh(
    hull(),
    new THREE.MeshStandardMaterial({ vertexColors: true, side: THREE.DoubleSide, roughness: 0.55 }),
  ));

  const b = new Batch();
  const WARM = "#ffb765";
  b.box([1.05, 1.02, 1.2], "#cdcabd", [0, 1, -0.75]);
  b.box([1.28, 0.08, 1.5], "#8a2d29", [0, 1.55, -0.72], [0.03, 0, 0]);
  b.box([0.8, 0.32, 0.03], WARM, [0, 1.22, -0.14], undefined, 1.8);
  for (const x of [-0.14, 0.14]) b.box([0.04, 0.34, 0.05], "#cdcabd", [x, 1.22, -0.13]);
  for (const s of [-1, 1]) {
    b.box([0.03, 0.32, 0.66], WARM, [s * 0.53, 1.22, -0.72], undefined, 1.8);
    b.box([0.05, 0.34, 0.04], "#cdcabd", [s * 0.53, 1.22, -0.72]);
  }
  // Mast, boom, stays and the masthead lantern
  const wood = "#6b5138";
  b.rod([0, 0.5, 0.5], [0, 3.15, 0.4], 0.045, wood, 8);
  b.rod([0, 1.05, 0.55], [0, 1.95, 1.9], 0.03, wood);
  b.rod([0, 3.1, 0.4], [0, 1.2, LONG / 2 + 0.3], 0.01, "#4c5154", 4);
  b.rod([0, 3.1, 0.4], [0, 1.95, 1.9], 0.008, "#4c5154", 4);
  for (const s of [-1, 1]) b.rod([0, 3.1, 0.4], [s * 0.8, 0.7, -0.2], 0.009, "#4c5154", 4);
  b.add(new THREE.SphereGeometry(0.085, 12, 10), WARM, [0, 3.22, 0.4], undefined, 5);
  b.add(new THREE.SphereGeometry(0.045, 8, 6), "#ff4a3a", [0.6, 1.44, -0.3], undefined, 2.4);
  b.add(new THREE.SphereGeometry(0.045, 8, 6), "#3ce08a", [-0.6, 1.44, -0.3], undefined, 2.4);
  // Fish boxes and a buoy on the foredeck
  b.box([0.5, 0.24, 0.36], "#7a5b3a", [-0.2, 0.72, 0.95]);
  b.box([0.5, 0.22, 0.36], "#43616a", [0.22, 0.7, 1.2], [0, 0.3, 0]);
  group.add(b.build({ roughness: 0.6 }));

  const lantern = new THREE.Vector3();
  const lerp = THREE.MathUtils.lerp;
  let placed = false;
  return {
    group,
    update(dt: number) {
      const a = world.uClock.value * 0.055 + 0.6;
      const x = COURSE.x + Math.cos(a) * COURSE.r;
      const z = COURSE.z + Math.sin(a) * COURSE.r;
      const fx = -Math.sin(a);
      const fz = Math.cos(a);
      const at = (along: number, across: number) =>
        seaHeight(x + fx * along + fz * across, z + fz * along - fx * across, world);
      const bow = at(2, 0);
      const stern = at(-2, 0);
      const k = placed ? 1 - Math.exp(-dt * 5) : 1;
      placed = true;
      group.position.set(x, lerp(group.position.y, (at(0, 0) * 2 + bow + stern) / 4 + 0.06, k), z);
      group.rotation.y = Math.atan2(fx, fz);
      group.rotation.x = lerp(group.rotation.x, -Math.atan2(bow - stern, 4), k);
      group.rotation.z = lerp(group.rotation.z, Math.atan2(at(0, 1) - at(0, -1), 2) * 0.75, k);
      group.updateMatrixWorld();
      world.uBoat.value.copy(lantern.set(0, 3.22, 0.4).applyMatrix4(group.matrixWorld));
    },
  };
}
