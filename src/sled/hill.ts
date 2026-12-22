import * as THREE from "three";
import { GRADE, HALF, SLICE, type Course, type Gift, type Obstacle, type Slice } from "./course";
import { matte, snow, snowTexture } from "./look";
import { firGeometry, flagGeometry, giftGeometries, rampGeometry, rockGeometry } from "./props";

/** Slices kept in view ahead of the sled, and behind it. */
const AHEAD = 8;
const BEHIND = 1;
const ROWS = 40;
const STEP = SLICE / ROWS;
/** Trees and rocks per slice, at most. */
const MOST = 110;

/** Offsets of the ground's columns: fine on the run, coarse in the forest. */
const COLUMNS = (() => {
  const half = [0];
  for (let u = 0; u < 82; half.push(u)) u += u < HALF + 5 ? 1.15 : Math.min(7, 1.15 + (u - HALF - 5) * 0.16);
  return [...half.slice(1).reverse().map((u) => -u), ...half];
})();
const WIDE = COLUMNS.length;

function groundGeometry() {
  const g = new THREE.BufferGeometry();
  const count = (ROWS + 1) * WIDE;
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  g.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  g.setAttribute("uv", new THREE.BufferAttribute(new Float32Array(count * 2), 2));
  const index: number[] = [];
  for (let i = 0; i < ROWS; i++) {
    for (let j = 0; j < WIDE - 1; j++) {
      const a = i * WIDE + j;
      index.push(a, a + 1, a + WIDE, a + 1, a + WIDE + 1, a + WIDE);
    }
  }
  g.setIndex(index);
  return g;
}

interface View {
  index: number;
  group: THREE.Group;
  ground: THREE.Mesh<THREE.BufferGeometry>;
  firs: THREE.InstancedMesh;
  rocks: THREE.InstancedMesh;
  gifts: { gift: Gift; mesh: THREE.Mesh; base: number }[];
  ramps: THREE.Object3D[];
}

/** `detail` is how many slices ahead of the sled get the finer firs. */
export function createHill(detail: number) {
  const group = new THREE.Group();
  const ice = snow(snowTexture());
  const wood = matte({ clear: true, name: "wood" });
  const paint = matte();
  const near = firGeometry(true);
  const far = firGeometry(false);
  const boulders = [3, 8, 15].map(rockGeometry);
  const wraps = giftGeometries();
  const flag = flagGeometry();

  const o = new THREE.Object3D();
  const tint = new THREE.Color();
  /** Where each obstacle is drawn, for shaking firs. */
  const drawn = new WeakMap<Obstacle, { mesh: THREE.InstancedMesh; at: number }>();
  const shaking: { tree: Obstacle; still: THREE.Matrix4; t: number; force: number }[] = [];
  const spare: THREE.Mesh[] = [];

  const views: View[] = Array.from({ length: AHEAD + BEHIND + 1 }, () => {
    const ground = new THREE.Mesh(groundGeometry(), ice);
    const firs = new THREE.InstancedMesh(far, wood, MOST);
    const rocks = new THREE.InstancedMesh(boulders[0], wood, 24);
    firs.setColorAt(0, tint.set("#ffffff"));
    ground.receiveShadow = firs.receiveShadow = rocks.castShadow = rocks.receiveShadow = true;
    const slice = new THREE.Group().add(ground, firs, rocks);
    group.add(slice);
    return { index: -99, group: slice, ground, firs, rocks, gifts: [], ramps: [] };
  });

  // Heights with one extra row at each end, so normals match across slices
  const heights = new Float32Array((ROWS + 3) * WIDE);

  function shapeGround(view: View, course: Course, slice: Slice, drop: number) {
    const from = slice.index * SLICE;
    const { position, normal, color, uv } = view.ground.geometry.attributes;
    const centre = Array.from({ length: ROWS + 3 }, (_, i) => course.centre(from + (i - 1) * STEP));
    for (let i = 0; i < ROWS + 3; i++) {
      for (let j = 0; j < WIDE; j++) {
        heights[i * WIDE + j] = course.ground(centre[i] + COLUMNS[j], from + (i - 1) * STEP) + drop;
      }
    }
    const n = new THREE.Vector3();
    for (let i = 0; i <= ROWS; i++) {
      for (let j = 0; j < WIDE; j++) {
        const at = i * WIDE + j;
        const k = (i + 1) * WIDE + j;
        const x = centre[i + 1] + COLUMNS[j];
        position.setXYZ(at, x, heights[k], -i * STEP);
        uv.setXY(at, x / 8, (i * STEP) / 8);
        color.setXYZ(at, 1, 1, 1);
        const l = Math.max(j - 1, 0);
        const r = Math.min(j + 1, WIDE - 1);
        const dx = COLUMNS[r] - COLUMNS[l];
        const dy = heights[k + r - j] - heights[k + l - j];
        const sx = centre[i + 2] - centre[i];
        const sy = heights[k + WIDE] - heights[k - WIDE];
        n.set(-2 * STEP * dy, 2 * STEP * dx, dx * sy - dy * sx).normalize();
        normal.setXYZ(at, n.x, n.y, n.z);
      }
    }
    // Soft shade gathers in the snow around every tree and rock
    for (const p of slice.obstacles) {
      const wide = p.kind === "fir" ? p.size * 1.7 : p.size * 1.25;
      const first = Math.max(0, Math.floor((p.d - from - wide * 1.6) / STEP));
      const last = Math.min(ROWS, Math.ceil((p.d - from + wide * 1.6) / STEP));
      for (let i = first; i <= last; i++) {
        for (let j = 0; j < WIDE; j++) {
          const at = i * WIDE + j;
          const off = Math.abs(position.getX(at) - p.x);
          if (off > wide * 1.6) continue;
          const q = (off ** 2 + (from + i * STEP - p.d) ** 2) / (wide * wide);
          const shade = Math.exp(-q * 1.3);
          color.setXYZ(at, color.getX(at) * (1 - shade * 0.34), color.getY(at) * (1 - shade * 0.25), color.getZ(at) * (1 - shade * 0.13));
        }
      }
    }
    for (const a of [position, normal, color, uv]) a.needsUpdate = true;
    view.ground.geometry.computeBoundingSphere();
  }

  function fill(view: View, course: Course, index: number) {
    const slice = course.slice(index);
    if (!slice) return;
    const from = index * SLICE;
    const drop = GRADE * from;
    for (let i = shaking.length - 1; i >= 0; i--) {
      if (drawn.get(shaking[i].tree)?.mesh === view.firs) shaking.splice(i, 1);
    }
    view.index = index;
    view.group.position.set(0, -drop, -from);
    shapeGround(view, course, slice, drop);

    let firs = 0;
    let rocks = 0;
    for (const p of slice.obstacles) {
      const vary = (p.turn * 7.31) % 1;
      const y = course.ground(p.x, p.d) + drop;
      const isFir = p.kind === "fir";
      const mesh = isFir ? view.firs : view.rocks;
      const at = isFir ? firs++ : rocks++;
      if (at >= mesh.instanceMatrix.count) continue;
      o.position.set(p.x, y + (isFir ? -0.15 : p.size * 0.12), from - p.d);
      o.rotation.set((vary - 0.5) * 0.07, p.turn, (((vary * 13) % 1) - 0.5) * 0.07);
      if (isFir) o.scale.set(p.size, p.size * (0.9 + vary * 0.28), p.size);
      else o.scale.set(p.size * (0.95 + vary * 0.2), p.size, p.size * (1.1 - vary * 0.2));
      o.updateMatrix();
      mesh.setMatrixAt(at, o.matrix);
      if (isFir) mesh.setColorAt(at, tint.setHSL(0.1 + vary * 0.4, 0.12, 0.86 + ((vary * 5) % 1) * 0.12));
      drawn.set(p, { mesh, at });
    }
    view.rocks.geometry = boulders[((index % 3) + 3) % 3];
    for (const [mesh, count] of [[view.firs, firs], [view.rocks, rocks]] as const) {
      mesh.count = Math.min(count, mesh.instanceMatrix.count);
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
      mesh.computeBoundingSphere();
    }

    for (const g of view.gifts) {
      g.mesh.removeFromParent();
      spare.push(g.mesh);
    }
    view.gifts = slice.gifts.filter((g) => !g.taken).map((gift) => {
      const mesh = spare.pop() ?? new THREE.Mesh(wraps[0], paint);
      mesh.geometry = wraps[gift.look];
      mesh.castShadow = true;
      mesh.scale.setScalar(1.3);
      const base = course.ground(gift.x, gift.d) + drop + gift.lift;
      mesh.position.set(gift.x, base, from - gift.d);
      view.group.add(mesh);
      return { gift, mesh, base };
    });

    for (const r of view.ramps) {
      r.removeFromParent();
      r.traverse((c) => c instanceof THREE.Mesh && c.geometry !== flag && c.geometry.dispose());
    }
    view.ramps = slice.ramps.map((ramp) => {
      const model = new THREE.Group();
      const mesh = new THREE.Mesh(rampGeometry(course, ramp), ice);
      mesh.receiveShadow = mesh.castShadow = true;
      model.add(mesh);
      const base = course.ground(ramp.x, ramp.d);
      for (const side of [-1, 1]) {
        const pole = new THREE.Mesh(flag, paint);
        const x = ramp.x + side * 2.9;
        pole.position.set(side * 2.9, course.ground(x, ramp.d) - base, 0);
        pole.castShadow = true;
        model.add(pole);
      }
      model.position.set(ramp.x, base + drop, from - ramp.d);
      view.group.add(model);
      return model;
    });
  }

  let first = 0;
  return {
    group,
    wraps,
    paint,
    /** Lays out a new hill around its start. */
    reset(course: Course) {
      shaking.length = 0;
      first = -BEHIND;
      views.forEach((v, i) => fill(v, course, first + i));
    },
    /** Follows the sled, moving slices from behind it to the far end. */
    update(course: Course, d: number, t: number, dt: number) {
      const here = Math.floor(d / SLICE);
      while (first < here - BEHIND) {
        const view = views.find((v) => v.index === first);
        if (view) fill(view, course, first + views.length);
        first++;
        course.forget(first);
      }
      for (const v of views) {
        v.firs.geometry = v.index <= here + detail ? near : far;
        v.firs.castShadow = v.index <= here + 2;
        for (const { gift, mesh, base } of v.gifts) {
          mesh.visible = !gift.taken;
          mesh.position.y = base + 0.3 + Math.sin(t * 2.6 + gift.d) * 0.1;
          mesh.rotation.y = t * 1.3 + gift.d;
        }
      }
      for (let i = shaking.length - 1; i >= 0; i--) {
        const s = shaking[i];
        const at = drawn.get(s.tree);
        s.t += dt;
        if (!at || s.t > 1.4) {
          if (at) at.mesh.setMatrixAt(at.at, s.still);
          shaking.splice(i, 1);
        } else {
          const lean = Math.sin(s.t * 19) * Math.exp(-s.t * 3.4) * 0.1 * s.force;
          o.rotation.set(lean * 0.6, 0, lean);
          o.position.set(0, 0, 0);
          o.scale.setScalar(1);
          o.updateMatrix();
          at.mesh.setMatrixAt(at.at, o.matrix.premultiply(s.still));
        }
        if (at) at.mesh.instanceMatrix.needsUpdate = true;
      }
    },
    /** Makes a fir sway, as when a sled brushes or hits it. */
    shake(tree: Obstacle, force: number) {
      const at = drawn.get(tree);
      if (!at || tree.kind !== "fir" || shaking.some((s) => s.tree === tree)) return;
      const still = new THREE.Matrix4();
      at.mesh.getMatrixAt(at.at, still);
      shaking.push({ tree, still, t: 0, force });
    },
  };
}
