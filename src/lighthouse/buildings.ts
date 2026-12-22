import * as THREE from "three";
import { Batch, seeded, type Vec3 } from "../shared/three-utils";
import { COTTAGE, PATH, type Distance } from "./island";
import { LAMP, PLATEAU, TOWER, type World } from "./world";

const WHITE = "#cdcabd";
const RED = "#8a2d29";
const IRON = "#20272b";
const SLATE = "#2b343a";
const STONE = "#6b6d68";
const DOOR = "#2f5157";
const WARM = "#ffb765";

/** Outer radius of the masonry at a share of its height. */
const radiusAt = (t: number) => 1.28 + 0.62 * (1 - t) ** 1.7 + 0.3 * Math.exp(-t * 22);
const BANDS = [[0.2, 0.38], [0.56, 0.74]];
/** Stair windows climbing in a spiral: share of the height, angle in degrees. */
const WINDOWS = [[0.17, -72], [0.29, 4], [0.4, 82], [0.51, 156], [0.62, 230], [0.72, -52], [0.83, 24]];
const DOOR_ANGLE = 48;

const rad = THREE.MathUtils.degToRad;

function texture(size: [number, number], draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void, colour: boolean) {
  const c = document.createElement("canvas");
  [c.width, c.height] = size;
  draw(c.getContext("2d")!, ...size);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = THREE.RepeatWrapping;
  t.anisotropy = 8;
  if (colour) t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** Limewash and red bands, stained by salt, rust and damp. */
function towerPaint() {
  const rnd = seeded(3);
  return texture([1024, 1024], (ctx, w, h) => {
    ctx.fillStyle = "#d3d0c4";
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "#8f302b";
    for (const [from, to] of BANDS) ctx.fillRect(0, h * (1 - to), w, h * (to - from));
    for (let i = 0; i < 1500; i++) {
      const x = rnd() * w;
      const y = rnd() * h;
      const r = 6 + rnd() * 46;
      const tone = rnd() < 0.6 ? "58,57,50" : "255,250,236";
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, `rgba(${tone},${0.03 + rnd() * 0.06})`);
      g.addColorStop(1, `rgba(${tone},0)`);
      ctx.fillStyle = g;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    }
    const streak = (x: number, y: number, long: number, wide: number, strength: number) => {
      const g = ctx.createLinearGradient(0, y, 0, y + long);
      g.addColorStop(0, `rgba(82,54,34,${strength})`);
      g.addColorStop(1, "rgba(82,54,34,0)");
      ctx.fillStyle = g;
      ctx.fillRect(x, y, wide, long);
    };
    for (let i = 0; i < 90; i++) streak(rnd() * w, 0, 50 + rnd() * 230, 1 + rnd() * 5, 0.12 + rnd() * 0.25);
    for (const [t, deg] of WINDOWS) {
      const x = (((deg + 360) % 360) / 360) * w;
      for (let i = 0; i < 7; i++) streak(x - 24 + rnd() * 48, h * (1 - t) + 38, 50 + rnd() * 150, 2 + rnd() * 5, 0.15 + rnd() * 0.25);
    }
    const damp = ctx.createLinearGradient(0, h, 0, h * 0.8);
    damp.addColorStop(0, "rgba(38,48,36,.6)");
    damp.addColorStop(1, "rgba(38,48,36,0)");
    ctx.fillStyle = damp;
    ctx.fillRect(0, h * 0.8, w, h * 0.2);
  }, true);
}

/** Stone courses for the bump map. */
function towerStone() {
  const rnd = seeded(4);
  return texture([1024, 1024], (ctx, w, h) => {
    ctx.fillStyle = "#565656";
    ctx.fillRect(0, 0, w, h);
    const ROWS = 40;
    const ACROSS = 24;
    const bw = w / ACROSS;
    const bh = h / ROWS;
    for (let y = 0; y < ROWS; y++) {
      for (let x = 0; x <= ACROSS; x++) {
        const s = 150 + rnd() * 45;
        ctx.fillStyle = `rgb(${s},${s},${s})`;
        ctx.fillRect((x - (y % 2) / 2) * bw + 1.6, y * bh + 1.6, bw - 3.2, bh - 3.2);
      }
    }
  }, false);
}

function buildTower(b: Batch) {
  const at = (deg: number, r: number, y: number) => {
    const a = rad(deg);
    b.frame.makeRotationY(a).setPosition(Math.sin(a) * r, y, Math.cos(a) * r);
  };

  b.add(new THREE.CylinderGeometry(2.5, 2.72, 0.9, 56), STONE, [0, -0.22, 0]);
  b.add(new THREE.TorusGeometry(2.46, 0.07, 8, 56), STONE, [0, 0.23, 0], [Math.PI / 2, 0, 0]);
  const corbel = [[1.26, -0.8], [1.33, -0.62], [1.5, -0.42], [1.78, -0.2], [2, -0.05], [2, 0.01]];
  b.add(new THREE.LatheGeometry(corbel.map(([x, y]) => new THREE.Vector2(x, TOWER + y)), 56), WHITE);

  for (const [t, deg] of WINDOWS) {
    at(deg, radiusAt(t), t * TOWER);
    const arch = (r: number, depth: number, y: number, z: number, c: string, glow = 0) =>
      b.add(new THREE.CylinderGeometry(r, r, depth, 20), c, [0, y, z], [Math.PI / 2, 0, 0], glow);
    b.box([0.6, 0.72, 0.3], STONE, [0, -0.04, -0.05]);
    arch(0.3, 0.3, 0.32, -0.05, STONE);
    b.box([0.32, 0.56, 0.04], WARM, [0, -0.02, 0.09], undefined, 1.5);
    arch(0.16, 0.04, 0.26, 0.09, WARM, 1.5);
    b.box([0.035, 0.74, 0.05], IRON, [0, 0.05, 0.11]);
    b.box([0.32, 0.035, 0.05], IRON, [0, 0.08, 0.11]);
    b.box([0.72, 0.1, 0.42], STONE, [0, -0.45, -0.02]);
  }

  // Porch and door
  at(DOOR_ANGLE, 1.78, 0.2);
  b.box([1.3, 2.1, 0.8], WHITE, [0, 1.05, 0]);
  const pediment = new THREE.Shape([new THREE.Vector2(-0.82, 0), new THREE.Vector2(0.82, 0), new THREE.Vector2(0, 0.55)]);
  b.add(new THREE.ExtrudeGeometry(pediment, { depth: 1, bevelEnabled: false }), SLATE, [0, 2.08, -0.5]);
  b.box([0.94, 1.78, 0.06], STONE, [0, 0.9, 0.4]);
  b.box([0.76, 1.66, 0.08], DOOR, [0, 0.84, 0.42]);
  b.box([0.5, 0.36, 0.04], WARM, [0, 1.32, 0.46], undefined, 1.1);
  b.add(new THREE.SphereGeometry(0.045, 8, 6), "#b98e4a", [0.26, 0.8, 0.49]);
  b.box([1.4, 0.2, 0.55], STONE, [0, -0.06, 0.66]);
  b.box([1.6, 0.2, 0.55], STONE, [0, -0.2, 1.02]);
  b.frame.identity();

  // Parapet and red cap of the lantern room
  b.add(new THREE.CylinderGeometry(1.14, 1.18, 0.6, 40), WHITE, [0, TOWER + 0.44, 0]);
  b.add(new THREE.CylinderGeometry(1.2, 1.2, 0.07, 40), IRON, [0, TOWER + 0.76, 0]);
  const cap = [[1.02, -0.04], [1.38, -0.04], [1.38, 0.07], [1.24, 0.2], [1.02, 0.46], [0.7, 0.72], [0.36, 0.88], [0.2, 0.93], [0.2, 1.12], [0, 1.12]];
  b.add(new THREE.LatheGeometry(cap.map(([x, y]) => new THREE.Vector2(x, TOWER + 2.5 + y)), 48), RED);
}

function buildIronwork(b: Batch) {
  b.add(new THREE.CylinderGeometry(2.14, 2.14, 0.14, 56), IRON, [0, TOWER + 0.07, 0]);
  const RAIL = 2.04;
  const POSTS = 24;
  for (let i = 0; i < POSTS; i++) {
    const a = (i / POSTS) * Math.PI * 2;
    const x = Math.sin(a) * RAIL;
    const z = Math.cos(a) * RAIL;
    b.rod([x, TOWER + 0.14, z], [x, TOWER + 1.14, z], 0.026, IRON);
    b.add(new THREE.SphereGeometry(0.052, 8, 6), IRON, [x, TOWER + 1.18, z]);
  }
  for (const [y, r] of [[0.47, 0.018], [0.8, 0.018], [1.14, 0.034]]) {
    b.add(new THREE.TorusGeometry(RAIL, r, 6, 72), IRON, [0, TOWER + y, 0], [Math.PI / 2, 0, 0]);
  }

  // Diamond lattice around the glass
  const PANES = 12;
  const step = (Math.PI * 2) / PANES;
  const y0 = TOWER + 0.78;
  const half = 0.85;
  const on = (a: number, y: number): Vec3 => [Math.sin(a) * 1.06, y, Math.cos(a) * 1.06];
  for (let i = 0; i < PANES; i++) {
    for (const s of [-1, 1]) {
      const a = i * step;
      b.rod(on(a, y0), on(a + s * step, y0 + half), 0.021, IRON, 5);
      b.rod(on(a + s * step, y0 + half), on(a + s * step * 2, y0 + half * 2), 0.021, IRON, 5);
    }
  }
  b.add(new THREE.TorusGeometry(1.06, 0.03, 6, 48), IRON, [0, y0 + half, 0], [Math.PI / 2, 0, 0]);
  b.add(new THREE.SphereGeometry(0.21, 16, 12), IRON, [0, TOWER + 3.74, 0]);
  b.rod([0, TOWER + 3.8, 0], [0, TOWER + 5, 0], 0.022, IRON);
}

function buildCottage(b: Batch) {
  const { x, z, turn, w, d } = COTTAGE;
  b.frame.makeRotationY(turn).setPosition(x, 0, z);
  const h = 1.6;
  const rise = 1.1;
  b.box([w + 0.22, 0.7, d + 0.22], STONE, [0, -0.15, 0]);
  b.box([w, h, d], WHITE, [0, h / 2, 0]);
  const end = new THREE.Shape([new THREE.Vector2(-d / 2, 0), new THREE.Vector2(d / 2, 0), new THREE.Vector2(0, rise)]);
  b.add(
    new THREE.ExtrudeGeometry(end, { depth: w, bevelEnabled: false }).translate(0, 0, -w / 2),
    WHITE, [0, h, 0], [0, Math.PI / 2, 0],
  );
  const slope = Math.atan2(rise, d / 2);
  const long = Math.hypot(rise, d / 2) + 0.28;
  for (const s of [-1, 1]) {
    const mid = long / 2;
    b.box(
      [w + 0.42, 0.1, long], SLATE,
      [0, h + rise - Math.sin(slope) * mid + 0.09, s * Math.cos(slope) * mid], [s * slope, 0, 0],
    );
  }
  b.rod([-w / 2 - 0.22, h + rise + 0.13, 0], [w / 2 + 0.22, h + rise + 0.13, 0], 0.08, SLATE, 8);
  b.box([0.44, 1.25, 0.5], STONE, [w / 2 - 0.3, h + rise - 0.02, 0]);
  b.box([0.54, 0.09, 0.6], STONE, [w / 2 - 0.3, h + rise + 0.6, 0]);
  for (const s of [-1, 1]) {
    b.add(new THREE.CylinderGeometry(0.075, 0.095, 0.26, 10), "#8a4b35", [w / 2 - 0.3, h + rise + 0.76, s * 0.13]);
  }

  const pane = (px: number, pz: number, face: number) => {
    // face 0 looks out of the front, 2 out of the back, 1 and -1 out of the ends
    const r: Vec3 = [0, (face * Math.PI) / 2, 0];
    const put = (lx: number, ly: number, lz: number): Vec3 => [
      px + lx * Math.cos(r[1]) + lz * Math.sin(r[1]), 0.98 + ly, pz - lx * Math.sin(r[1]) + lz * Math.cos(r[1]),
    ];
    b.box([0.64, 0.72, 0.08], STONE, put(0, 0, 0.01), r);
    b.box([0.48, 0.56, 0.04], WARM, put(0, 0, 0.05), r, 1.6);
    b.box([0.035, 0.56, 0.04], WHITE, put(0, 0, 0.07), r);
    b.box([0.48, 0.035, 0.04], WHITE, put(0, 0.04, 0.07), r);
    b.box([0.76, 0.08, 0.2], STONE, put(0, -0.4, 0.06), r);
  };
  pane(-1.08, d / 2, 0);
  pane(0.98, d / 2, 0);
  pane(-0.8, -d / 2, 2);
  pane(0.6, -d / 2, 2);
  pane(-w / 2, 0, -1);
  pane(w / 2, 0.35, 1);
  b.box([0.86, 1.42, 0.08], STONE, [0, 0.76, d / 2 + 0.01]);
  b.box([0.68, 1.3, 0.08], RED, [0, 0.72, d / 2 + 0.04]);
  b.box([1.1, 0.2, 0.5], STONE, [0, 0.02, d / 2 + 0.3]);
  // Water butt and a bench by the wall
  b.add(new THREE.CylinderGeometry(0.24, 0.2, 0.72, 14), "#4a3a2c", [-w / 2 + 0.1, 0.4, d / 2 + 0.32]);
  b.box([0.9, 0.06, 0.3], "#5b4836", [1.05, 0.42, d / 2 + 0.3]);
  for (const s of [-0.36, 0.36]) b.box([0.06, 0.34, 0.26], "#5b4836", [1.05 + s, 0.24, d / 2 + 0.3]);
  b.frame.identity();
}

function buildGrounds(b: Batch, iron: Batch, distance: Distance) {
  const rnd = seeded(9);
  for (const [x, z] of PATH) {
    b.add(new THREE.CylinderGeometry(0.4 + rnd() * 0.08, 0.44, 0.16, 7), STONE, [x, -0.03, z], [0, rnd() * 6, 0]);
  }

  // Steps down to the landing shelf, with a rope handrail
  const from = new THREE.Vector3(6.3, -0.12, 3.1);
  const to = new THREE.Vector3(8.6, -2.42, 5);
  const heading = Math.atan2(to.x - from.x, to.z - from.z);
  const STEPS = 10;
  const p = new THREE.Vector3();
  let last: Vec3 | null = null;
  for (let i = 0; i <= STEPS; i++) {
    p.lerpVectors(from, to, i / STEPS);
    b.box([1.2, 0.5, 0.46], STONE, [p.x, p.y - 0.2, p.z], [0, heading, 0]);
    if (i % 3) continue;
    const post: Vec3 = [p.x + Math.cos(heading) * 0.62, p.y + 0.85, p.z - Math.sin(heading) * 0.62];
    iron.rod([post[0], p.y - 0.3, post[2]], post, 0.03, IRON);
    if (last) iron.rod(last, post, 0.018, "#8a7a5c", 5);
    last = post;
  }

  // Railing along the cliff edge, wherever the ground is level enough
  let previous: Vec3 | null = null;
  for (let deg = -152; deg <= 158; deg += 13) {
    if (deg > 52 && deg < 78) {
      previous = null;
      continue;
    }
    const a = rad(deg);
    let edge = 0;
    for (let r = 2.8; r < 9; r += 0.1) {
      const x = Math.sin(a) * r;
      const z = Math.cos(a) * r;
      if (distance(x, PLATEAU - 0.45, z) > -0.4) break;
      if (distance(x, PLATEAU + 0.4, z) < 0.25) break;
      edge = r;
    }
    const near = Math.hypot(Math.sin(a) * edge - COTTAGE.x, Math.cos(a) * edge - COTTAGE.z) < 2.1;
    if (edge < 3.2 || near) {
      previous = null;
      continue;
    }
    const top: Vec3 = [Math.sin(a) * edge, 0.82, Math.cos(a) * edge];
    iron.rod([top[0], -0.3, top[2]], top, 0.032, IRON);
    if (previous) {
      for (const drop of [0.06, 0.42]) {
        iron.rod([previous[0], previous[1] - drop, previous[2]], [top[0], top[1] - drop, top[2]], 0.014, IRON, 4);
      }
    }
    previous = top;
  }
}

export function createBuildings(world: World, distance: Distance) {
  const group = new THREE.Group();
  group.position.y = PLATEAU;

  const profile = Array.from({ length: 49 }, (_, i) => new THREE.Vector2(radiusAt(i / 48), (i / 48) * TOWER));
  const shaft = new THREE.Mesh(
    new THREE.LatheGeometry(profile, 80),
    new THREE.MeshStandardMaterial({ map: towerPaint(), bumpMap: towerStone(), bumpScale: 0.45, roughness: 0.84 }),
  );
  shaft.castShadow = shaft.receiveShadow = true;

  const masonry = new Batch();
  const ironwork = new Batch();
  buildTower(masonry);
  buildCottage(masonry);
  buildIronwork(ironwork);
  buildGrounds(masonry, ironwork, distance);

  const glass = new THREE.Mesh(
    new THREE.CylinderGeometry(1.03, 1.03, 1.7, 12, 1, true).translate(0, TOWER + 1.63, 0),
    new THREE.MeshStandardMaterial({
      color: "#9dbcc2", transparent: true, opacity: 0.13, roughness: 0.06, side: THREE.DoubleSide, depthWrite: false,
    }),
  );
  group.add(shaft, masonry.build({ roughness: 0.86 }), ironwork.build({ roughness: 0.5, metalness: 0.35 }), glass);

  // The optic: eight panels of ridged glass around the lamp, turning together
  const optic = new THREE.Group();
  optic.position.y = LAMP.y - PLATEAU;
  const ridges = Array.from({ length: 27 }, (_, i) => {
    const y = (i / 26 - 0.5) * 1.3;
    return new THREE.Vector2(0.3 + 0.2 * Math.cos(y * 1.9) + (i % 2 ? 0.032 : 0), y);
  });
  const lensMaterial = new THREE.MeshStandardMaterial({
    color: "#a8cdc6", emissive: "#ffcf87", emissiveIntensity: 0, roughness: 0.12, metalness: 0.1,
    transparent: true, opacity: 0.5, flatShading: true, side: THREE.DoubleSide, depthWrite: false,
  });
  const lens = new THREE.Mesh(new THREE.LatheGeometry(ridges, 8), lensMaterial);
  const coreMaterial = new THREE.MeshBasicMaterial();
  const core = new THREE.Mesh(new THREE.SphereGeometry(0.15, 16, 12), coreMaterial);
  const eye = new THREE.Mesh(new THREE.CircleGeometry(0.27, 32).translate(0, 0, 0.55), coreMaterial);
  const brass = new Batch();
  for (const y of [-0.68, 0.68]) brass.add(new THREE.TorusGeometry(0.4, 0.035, 8, 32), "#a27a3c", [0, y, 0], [Math.PI / 2, 0, 0]);
  brass.add(new THREE.TorusGeometry(0.29, 0.03, 8, 32), "#a27a3c", [0, 0, 0.54]);
  brass.add(new THREE.CylinderGeometry(0.2, 0.34, 0.24, 16), "#a27a3c", [0, -0.78, 0]);
  optic.add(lens, core, eye, brass.build({ roughness: 0.35, metalness: 0.7 }));
  group.add(optic);

  // Weather vane
  const vane = new THREE.Group();
  const pointer = new Batch();
  pointer.rod([-0.42, 0, 0], [0.42, 0, 0], 0.02, IRON);
  pointer.add(new THREE.ConeGeometry(0.07, 0.2, 8), IRON, [0.5, 0, 0], [0, 0, -Math.PI / 2]);
  pointer.box([0.26, 0.2, 0.02], IRON, [-0.4, 0, 0]);
  vane.add(pointer.build({ roughness: 0.5, metalness: 0.35 }));
  vane.position.y = TOWER + 4.72;
  group.add(vane);

  // Warm light: the lamp itself, a wide sweep that follows the beam, the cottage and the door
  const lampLight = new THREE.PointLight("#ffd08a", 0, 60, 1.5);
  lampLight.position.y = optic.position.y;
  const sweep = new THREE.SpotLight("#ffd596", 0, 70, 0.85, 1, 1.3);
  sweep.position.y = optic.position.y;
  group.add(lampLight, sweep, sweep.target);
  const local = (lx: number, ly: number, lz: number) => new THREE.Vector3(lx, ly, lz)
    .applyAxisAngle(new THREE.Vector3(0, 1, 0), COTTAGE.turn)
    .add(new THREE.Vector3(COTTAGE.x, 0, COTTAGE.z));
  const homeLight = new THREE.PointLight("#ff9f4a", 7, 9, 1.7);
  homeLight.position.copy(local(-0.2, 1.15, COTTAGE.d / 2 + 1.1));
  const doorLight = new THREE.PointLight("#ff9f4a", 3.4, 6, 1.7);
  doorLight.position.set(Math.sin(rad(DOOR_ANGLE)) * 3.2, 1.7, Math.cos(rad(DOOR_ANGLE)) * 3.2);
  group.add(homeLight, doorLight);
  world.uHome.value.copy(homeLight.position).setY(homeLight.position.y + PLATEAU);

  // Generous target for clicks and taps. Raycasting ignores `visible`.
  const hit = new THREE.Mesh(new THREE.CylinderGeometry(2.5, 2.9, TOWER + 5, 16), new THREE.MeshBasicMaterial());
  hit.position.y = (TOWER + 5) / 2 - 0.3;
  hit.visible = false;
  group.add(hit);

  const wind = Math.atan2(-0.34, 0.94);
  return {
    group,
    hit,
    /** Direction the lamp faces, measured from +z toward +x. */
    update(t: number, angle: number, power: number, hover: number) {
      const storm = world.uStorm.value;
      optic.rotation.y = angle;
      coreMaterial.color.set("#ffdca0").multiplyScalar(0.05 + power * 9 + hover * 1.3);
      lensMaterial.emissiveIntensity = power * 1.5 + hover * 0.3;
      lampLight.intensity = power * 62 + hover * 9;
      sweep.intensity = power * 270;
      sweep.target.position.set(Math.sin(angle) * 12, optic.position.y - 13, Math.cos(angle) * 12);
      homeLight.intensity = 7 + Math.sin(t * 2.3) * 0.25;
      vane.rotation.y = wind + Math.sin(t * 1.3) * 0.12 + Math.sin(t * 3.1) * 0.22 * storm;
    },
  };
}
