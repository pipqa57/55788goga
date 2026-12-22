import * as THREE from "three";
import type { Vec3 } from "../shared/three-utils";
import { clamp, clearance, mix, type Course, type Obstacle } from "./course";
import { PAINT, matte } from "./look";
import { riderGeometries, sledGeometry } from "./props";
import type { Run } from "./run";

/** Where collected gifts are stacked. Kept low, so the rider stays in view. */
const STACK: Vec3[] = [
  [-0.15, 0.385, 0.34], [0.15, 0.385, 0.35], [-0.15, 0.385, 0.64], [0.16, 0.385, 0.63],
  [0.02, 0.655, 0.36], [-0.14, 0.655, 0.62], [0.15, 0.655, 0.64],
];
const PACKED = 0.46;
const HIPS = new THREE.Vector3(0, 0.42, -0.06);
const SCARF = 9;
/** Tumbling is slower than riding, to keep it light-hearted. */
const FLOAT = 13;

/** Something thrown off the sled in a crash. */
interface Loose {
  what: THREE.Object3D;
  v: THREE.Vector3;
  spin: THREE.Vector3;
  resting: boolean;
}

export function createRider(wraps: THREE.BufferGeometry[]) {
  const group = new THREE.Group();
  const paint = matte({ name: "rider" });
  paint.side = THREE.DoubleSide;
  const mesh = (g: THREE.BufferGeometry) => {
    const m = new THREE.Mesh(g, paint);
    m.castShadow = m.receiveShadow = true;
    return m;
  };

  const sled = new THREE.Group();
  sled.rotation.order = "YXZ";
  const frame = mesh(sledGeometry());
  sled.add(frame);
  group.add(sled);

  const parts = riderGeometries();
  const person = new THREE.Group();
  person.rotation.order = "YXZ";
  const torso = mesh(parts.torso);
  const head = mesh(parts.head);
  head.position.y = 0.47;
  torso.add(head);
  const arms = [-1, 1].map((s) => {
    const arm = mesh(parts.arm);
    arm.position.set(s * 0.2, 0.36, 0);
    torso.add(arm);
    return arm;
  });
  const legs = [-1, 1].map((s) => {
    const leg = mesh(parts.leg);
    leg.position.set(s * 0.11, 0.02, 0);
    person.add(leg);
    return leg;
  });
  person.add(torso);

  // Scarf: a striped ribbon that streams out behind
  const scarf = new THREE.BufferGeometry();
  const cloth = new Float32Array(SCARF * 12);
  const stripes = new Float32Array(SCARF * 12);
  const weave: number[] = [];
  for (let i = 0; i < SCARF; i++) {
    const c = new THREE.Color(i % 3 === 1 ? PAINT.cream : PAINT.lacquer);
    for (let k = 0; k < 4; k++) c.toArray(stripes, (i * 4 + k) * 3);
    weave.push(i * 4, i * 4 + 1, i * 4 + 2, i * 4 + 1, i * 4 + 3, i * 4 + 2);
  }
  scarf.setAttribute("position", new THREE.BufferAttribute(cloth, 3).setUsage(THREE.DynamicDrawUsage));
  scarf.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(SCARF * 12).fill(0.577), 3));
  scarf.setAttribute("color", new THREE.BufferAttribute(stripes, 3));
  scarf.setIndex(weave);
  const ribbon = mesh(scarf);
  ribbon.frustumCulled = false;
  torso.add(ribbon);

  const pile = STACK.map(() => {
    const m = mesh(wraps[0]);
    m.visible = false;
    return m;
  });

  // Soft shade straight below, so jumps are easy to judge
  const shade = new THREE.Mesh(
    new THREE.CircleGeometry(1, 28).rotateX(-Math.PI / 2),
    new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
      uniforms: { uStrength: { value: 0 } },
      vertexShader: "varying vec2 vAt; void main() { vAt = position.xz; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: /* glsl */ `
        varying vec2 vAt; uniform float uStrength;
        void main() {
          gl_FragColor = vec4(0.13, 0.25, 0.52, uStrength * smoothstep(1.0, 0.15, length(vAt)));
          #include <colorspace_fragment>
        }`,
    }),
  );
  shade.rotation.order = "YXZ";
  group.add(shade);

  const loose: Loose[] = [];
  let held = 0;
  let settle = 1;
  let turn = 0;
  let sway = 0;
  let cheer = 0;
  let squash = 0;
  let fallen = 0;
  let flight = 1;
  let lying = 0;

  function drape(t: number, flow: number, bend: number) {
    let x = 0.05;
    let y = 0.45;
    let z = 0.13;
    for (let i = 0; i <= SCARF; i++) {
      const wave = i * 0.028 * (0.35 + flow);
      const px = x + Math.sin(t * (6 + flow * 7) - i * 0.95) * wave;
      const py = y + Math.cos(t * (5 + flow * 6) - i * 0.8) * wave * 0.6;
      // Twisting shows its broad side to the camera behind
      const twist = 0.15 + flow * (0.45 + 0.4 * Math.sin(t * 5 - i * 0.7));
      const w = Math.cos(twist) * 0.08;
      const h = Math.sin(twist) * 0.08;
      // The end of one stripe and the start of the next
      for (const row of [i * 4 - 2, i * 4]) {
        if (row < 0 || row >= SCARF * 4) continue;
        cloth.set([px - w, py - h, z, px + w, py + h, z], row * 3);
      }
      x += bend * 0.05 * (i / SCARF);
      y += mix(-0.075, 0.055, flow);
      z += mix(0.02, 0.085, flow);
    }
    scarf.attributes.position.needsUpdate = true;
  }

  function followGround(target: THREE.Object3D, course: Course, x: number, d: number, yaw: number, reach: number) {
    const sin = Math.sin(yaw);
    const cos = Math.cos(yaw);
    const h = (along: number, across: number) =>
      course.surface(x + sin * along + cos * across, d + cos * along - sin * across);
    target.rotation.set(
      Math.atan2(h(reach, 0) - h(-reach, 0), reach * 2), -yaw,
      Math.atan2(h(0, reach * 0.6) - h(0, -reach * 0.6), reach * 1.2),
    );
  }
  const level = new THREE.Object3D();
  level.rotation.order = "YXZ";

  return {
    group,
    /** Where the rider is, on the sled or off it. */
    where: (out: THREE.Vector3) => person.getWorldPosition(out),
    /** True once the rider has come to rest after a crash. */
    get landed() {
      return lying > 0;
    },
    reset() {
      loose.length = 0;
      held = turn = sway = cheer = squash = fallen = lying = 0;
      sled.add(person);
      person.position.copy(HIPS);
      person.rotation.set(0, 0, 0);
      person.scale.setScalar(1);
      pile.forEach((m) => {
        m.visible = false;
        sled.add(m);
      });
      sled.rotation.set(0, 0, 0);
      frame.rotation.set(0, 0, 0);
      group.add(sled);
    },
    /** Adds a gift to the stack. When the stack is full, it only bounces. */
    stack(look: number) {
      if (held < STACK.length) {
        const m = pile[held++];
        m.geometry = wraps[look];
        m.visible = true;
      }
      settle = 0;
    },
    bump(force: number) {
      squash = Math.max(squash, force);
    },
    ride(run: Run, dt: number, t: number) {
      const ease = (rate: number) => 1 - Math.exp(-dt * rate);
      const { course } = run;
      sled.position.set(run.x, run.y, -run.d);
      followGround(level, course, run.x, run.d, run.yaw, 0.7);
      const lean = run.yaw - Math.atan(course.heading(run.d));
      turn += (clamp(lean / 0.5, -1, 1) - turn) * ease(9);
      sway += (turn - sway) * ease(5);
      const firm = ease(run.flying ? 2 : 16);
      sled.rotation.y = -run.yaw;
      sled.rotation.x += ((run.flying ? -0.06 : level.rotation.x) - sled.rotation.x) * firm;
      sled.rotation.z += (level.rotation.z - turn * 0.13 - sled.rotation.z) * firm;

      // Arms go up in the air. In a turn the rider leans in and lifts the outer arm.
      cheer += ((run.air > 0.16 ? 1 : 0) - cheer) * ease(run.air > 0.16 ? 13 : 7);
      squash *= Math.exp(-dt * 9);
      const pace = clamp(run.speed / 30, 0, 1);
      person.position.set(HIPS.x + turn * 0.05, HIPS.y - squash * 0.06, HIPS.z);
      torso.rotation.set(-0.16 - pace * 0.2 + cheer * 0.35 - squash * 0.25, 0, -turn * 0.42);
      torso.scale.set(1 + squash * 0.08, 1 - squash * 0.14, 1 + squash * 0.08);
      head.rotation.set(0.12 + pace * 0.12, -turn * 0.35, turn * 0.2);
      arms.forEach((arm, i) => {
        const side = i ? 1 : -1;
        const outer = clamp(-turn * side, 0, 1);
        arm.rotation.set(mix(1.12, 2.75, cheer) - outer * 0.35, 0, side * mix(-0.12 + outer * 1.05, 0.5, cheer));
      });
      legs.forEach((leg, i) => leg.rotation.set(1.42 + cheer * 0.18, 0, (i ? 1 : -1) * (0.05 + cheer * 0.16)));
      drape(t, clamp(run.speed / 15, 0.05, 1), -turn * 2.2);

      // The stack lags behind the sled and wobbles
      settle = Math.min(1, settle + dt / 0.34);
      pile.forEach((m, i) => {
        if (!m.visible) return;
        const [x, y, z] = STACK[i];
        const layer = y - 0.3;
        const drop = i === held - 1 ? 1 - settle : 0;
        const spring = 1 + Math.sin(settle * Math.PI) * 0.1;
        m.position.set(x - (turn - sway) * layer * 0.5, y + drop * drop * 0.6 + cheer * layer * 0.1, z);
        m.rotation.set(0, i * 1.7, (turn - sway) * layer * 0.35);
        m.scale.setScalar(PACKED * (1 + drop * 0.45) * spring);
      });

      const h = run.y - course.surface(run.x, run.d);
      shade.position.set(run.x, course.surface(run.x, run.d) + 0.05, -run.d);
      shade.rotation.copy(level.rotation);
      shade.scale.set(0.7 + h * 0.1, 1, 1.25 + h * 0.1);
      (shade.material as THREE.ShaderMaterial).uniforms.uStrength.value = 0.46 / (1 + h * 0.25);
    },
    /** Throws rider and gifts off the sled. Returns where the rider will land. */
    spill(run: Run, into: Obstacle) {
      const { course } = run;
      const side = Math.sign(run.x - into.x) || 1;
      // Look around for open snow, close by and away from the obstacle
      const things = course.near(run.x, run.d, 14);
      let goal = { x: run.x + side * 3, d: run.d };
      let best = -99;
      for (let a = 0; a < Math.PI * 2; a += 0.26) {
        for (const far of [2.6, 3.4, 4.4]) {
          const x = run.x + Math.sin(a) * far;
          const d = run.d + Math.cos(a) * far;
          const open = clearance(things, x, d, x, d);
          const way = clearance(things, mix(run.x, x, 0.4), mix(run.d, d, 0.4), x, d);
          const score = Math.min(open, 1.6) * 2 + Math.min(way, 0.4) * 3 - far * 0.2;
          if (score > best) {
            best = score;
            goal = { x, d };
          }
        }
      }
      const toss = (what: THREE.Object3D, v: THREE.Vector3, spin: THREE.Vector3) => {
        group.attach(what);
        loose.push({ what, v, spin, resting: false });
      };
      const r = (n: number) => (Math.random() - 0.5) * 2 * n;
      const lift = 6.4;
      const drop = run.y + HIPS.y - course.surface(goal.x, goal.d) - 0.17;
      flight = (lift + Math.sqrt(Math.max(0, lift * lift + 2 * FLOAT * drop))) / FLOAT;
      toss(person, new THREE.Vector3((goal.x - run.x) / flight, lift, (run.d - goal.d) / flight), new THREE.Vector3());
      pile.forEach((m) => {
        if (!m.visible) return;
        toss(m, new THREE.Vector3(side * 1.6 + r(3.2), 3.5 + Math.random() * 4.5, -1.5 + r(3)), new THREE.Vector3(r(7), r(5), r(7)));
      });
      fallen = 0;
      shade.visible = false;
      return goal;
    },
    /** After a crash: everything lands, and the rider makes a snow angel. */
    tumble(run: Run, dt: number, t: number, onLand: (at: THREE.Vector3, rider: boolean) => void) {
      const { course } = run;
      fallen += dt;
      // The sled rears up, then drops back
      const jolt = Math.exp(-fallen * 4);
      frame.rotation.x = Math.sin(Math.min(fallen * 9, Math.PI)) * 0.5 * jolt;
      frame.rotation.z = Math.sin(fallen * 11) * 0.22 * jolt;
      for (const l of loose) {
        if (l.resting) continue;
        const p = l.what.position;
        l.v.y -= FLOAT * dt;
        p.addScaledVector(l.v, dt);
        const floor = course.surface(p.x, -p.z) + (l.what === person ? 0.17 : 0.02);
        if (l.what === person) {
          // One somersault, ending flat on the back with the feet downhill
          const share = clamp(fallen / (flight * 0.96), 0, 1);
          person.rotation.set(mix(0, Math.PI * 2.5 - 0.29, share), 0, 0);
          torso.rotation.set(0, 0, 0);
          torso.scale.setScalar(1);
          head.rotation.set(0, 0, 0);
          arms.forEach((arm, i) => arm.rotation.set(0.2, 0, (i ? 1 : -1) * (1.2 + Math.sin(fallen * 14) * 0.5)));
          legs.forEach((leg, i) => leg.rotation.set(mix(1.4, 0, share), 0, (i ? 1 : -1) * 0.2));
        } else {
          l.what.rotation.x += l.spin.x * dt;
          l.what.rotation.y += l.spin.y * dt;
          l.what.rotation.z += l.spin.z * dt;
        }
        if (p.y > floor || l.v.y > 0) continue;
        p.y = floor;
        onLand(p, l.what === person);
        if (l.what === person || l.v.y > -3.5) {
          l.resting = true;
          if (l.what !== person) l.what.rotation.set(-0.29, l.what.rotation.y, 0);
        } else {
          l.v.set(l.v.x * 0.5, -l.v.y * 0.32, l.v.z * 0.5);
          l.spin.multiplyScalar(0.5);
        }
      }
      if (loose[0]?.resting) {
        lying += dt;
        const start = clamp((lying - 0.5) / 0.5, 0, 1);
        const swing = 0.5 - 0.5 * Math.cos(Math.max(0, lying - 0.5) * 3.1);
        person.rotation.x = Math.PI * 2.5 - 0.29;
        arms.forEach((arm, i) => arm.rotation.set(0, 0, (i ? 1 : -1) * mix(1.2, 0.45 + swing * 1.95, start)));
        legs.forEach((leg, i) => leg.rotation.set(0, 0, (i ? 1 : -1) * mix(0.2, 0.06 + swing * 0.42, start)));
      }
      drape(t, 0, 0.6);
    },
    show() {
      shade.visible = true;
    },
  };
}
