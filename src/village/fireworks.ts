import * as THREE from "three";

const MAX = 14000;
const PALETTES = [
  ["#ff4d4d", "#ffd27a"], ["#ffc24d", "#fff1c9"], ["#4ddc9a", "#d8ffe9"],
  ["#5aa9ff", "#e2efff"], ["#ff6fb1", "#ffd9ea"], ["#ff8a3d", "#5ad1e6"],
];

interface Rocket {
  pos: THREE.Vector3;
  vel: THREE.Vector3;
  fuse: number;
  colors: THREE.Color[];
  style: number;
}

export function createFireworks(pixelRatio: number) {
  const pos = new Float32Array(MAX * 3).fill(-999);
  const col = new Float32Array(MAX * 3);
  const size = new Float32Array(MAX);
  const vel = new Float32Array(MAX * 3);
  const base = new Float32Array(MAX * 3);
  const life = new Float32Array(MAX);
  const span = new Float32Array(MAX).fill(1);
  const drag = new Float32Array(MAX);
  const grav = new Float32Array(MAX);
  /** 0 plain, 1 leaves a trail, 2 glitters */
  const kind = new Uint8Array(MAX);
  let cursor = 0;

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3).setUsage(THREE.DynamicDrawUsage));
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3).setUsage(THREE.DynamicDrawUsage));
  geo.setAttribute("size", new THREE.BufferAttribute(size, 1).setUsage(THREE.DynamicDrawUsage));
  const uniforms = { uScale: { value: 500 * pixelRatio } };
  const points = new THREE.Points(
    geo,
    new THREE.ShaderMaterial({
      uniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: `
        attribute vec3 color; attribute float size; uniform float uScale; varying vec3 vC;
        void main() {
          vC = color;
          vec4 mv = modelViewMatrix * vec4(position, 1.);
          gl_PointSize = size <= 0. ? 0. : max(1.5, size * uScale / -mv.z);
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: `
        varying vec3 vC;
        void main() {
          float d = length(gl_PointCoord - .5) * 2.;
          float a = pow(max(0., 1. - d), 1.6);
          gl_FragColor = vec4(vC * a, a);
        }`,
    }),
  );
  points.frustumCulled = false;

  const flash = new THREE.PointLight("#ffffff", 0, 0, 0);
  const group = new THREE.Group();
  group.add(points, flash);

  const spawn = (
    x: number, y: number, z: number, vx: number, vy: number, vz: number,
    c: THREE.Color, gain: number, l: number, s: number, dr: number, gr: number, k: number,
  ) => {
    const i = cursor;
    cursor = (cursor + 1) % MAX;
    pos.set([x, y, z], i * 3);
    vel.set([vx, vy, vz], i * 3);
    base.set([c.r * gain, c.g * gain, c.b * gain], i * 3);
    life[i] = span[i] = l;
    size[i] = s;
    drag[i] = dr;
    grav[i] = gr;
    kind[i] = k;
  };

  const rockets: Rocket[] = [];
  const queue: number[] = [];
  const gold = new THREE.Color("#ffb550");
  const v = new THREE.Vector3();
  const q = new THREE.Quaternion();
  let flashPower = 0;

  function burst(r: Rocket) {
    const { x, y, z } = r.pos;
    const [a, b] = r.colors;
    const emit = (speed: number, c: THREE.Color, l: number, k: number, dr = 1.35, gr = 1.7, s = 0.42) =>
      spawn(x, y, z, v.x * speed, v.y * speed, v.z * speed, c, 2.6, l * (0.75 + Math.random() * 0.45), s, dr, gr, k);
    if (r.style === 0) {
      for (let i = 0; i < 260; i++) { v.randomDirection(); emit(9 + Math.random() * 1.2, a, 2.1, 0); }
      for (let i = 0; i < 90; i++) { v.randomDirection(); emit(4.2, b, 1.7, 2); }
    } else if (r.style === 1) {
      q.random();
      for (let i = 0; i < 130; i++) {
        const t = (i / 130) * Math.PI * 2;
        v.set(Math.cos(t), 0, Math.sin(t)).applyQuaternion(q);
        emit(10, a, 2, 0);
      }
      for (let i = 0; i < 140; i++) { v.randomDirection(); emit(5 + Math.random(), b, 1.9, 2); }
    } else if (r.style === 2) {
      for (let i = 0; i < 95; i++) { v.randomDirection(); emit(7.5 + Math.random() * 1.5, gold, 3, 1, 1.1, 2.4); }
    } else {
      for (let i = 0; i < 320; i++) {
        v.randomDirection();
        emit(3 + Math.random() * 7.5, i % 3 ? a : b, 2.5, 2, 1.4, 1.3, 0.38);
      }
    }
    flash.position.copy(r.pos);
    flash.color.copy(r.style === 2 ? gold : a).lerp(new THREE.Color("#ffffff"), 0.35);
    flashPower = 1;
  }

  function launch(camera: THREE.PerspectiveCamera) {
    // Always launch from beyond the tree as seen by the viewer
    const back = new THREE.Vector3(-camera.position.x, 0, -camera.position.z).normalize();
    const side = new THREE.Vector3(-back.z, 0, back.x);
    const spread = Math.min(18, 13 * camera.aspect);
    const start = back
      .multiplyScalar(17 + Math.random() * 13)
      .addScaledVector(side, (Math.random() * 2 - 1) * spread);
    start.y = 2;
    const fuse = 1.05 + Math.random() * 0.3;
    const height = 14 + Math.random() * 7;
    rockets.push({
      pos: start,
      vel: new THREE.Vector3((Math.random() - 0.5) * 2, height / fuse + 3 * fuse, (Math.random() - 0.5) * 2),
      fuse,
      colors: PALETTES[Math.floor(Math.random() * PALETTES.length)].map((c) => new THREE.Color(c)),
      style: Math.floor(Math.random() * 4),
    });
  }

  return {
    group,
    resize(heightPx: number, fov: number) {
      uniforms.uScale.value = heightPx / (2 * Math.tan(THREE.MathUtils.degToRad(fov / 2)));
    },
    /** Schedule a volley. */
    show(count: number, delay: number, gap: number) {
      for (let i = 0; i < count && queue.length < 36; i++) {
        queue.push(delay + i * gap * (0.75 + Math.random() * 0.5));
      }
    },
    cancel() {
      queue.length = 0;
    },
    update(dt: number, camera: THREE.PerspectiveCamera, calm: boolean) {
      for (let i = queue.length - 1; i >= 0; i--) {
        queue[i] -= dt;
        if (queue[i] <= 0) {
          queue.splice(i, 1);
          launch(camera);
        }
      }
      for (let i = rockets.length - 1; i >= 0; i--) {
        const r = rockets[i];
        r.fuse -= dt;
        r.vel.y -= 6 * dt;
        r.pos.addScaledVector(r.vel, dt);
        for (let k = 0; k < 3; k++) {
          const f = Math.random() * dt;
          spawn(
            r.pos.x - r.vel.x * f, r.pos.y - r.vel.y * f, r.pos.z - r.vel.z * f,
            (Math.random() - 0.5) * 0.7, -1 - Math.random(), (Math.random() - 0.5) * 0.7,
            gold, 1.7, 0.35 + Math.random() * 0.35, 0.28, 1, 1, 0,
          );
        }
        if (r.fuse <= 0) {
          burst(r);
          rockets.splice(i, 1);
        }
      }
      for (let i = 0; i < MAX; i++) {
        if (life[i] <= 0) continue;
        life[i] -= dt;
        const j = i * 3;
        if (life[i] <= 0) {
          size[i] = 0;
          continue;
        }
        const damp = Math.exp(-drag[i] * dt);
        vel[j] *= damp;
        vel[j + 1] = vel[j + 1] * damp - grav[i] * dt;
        vel[j + 2] *= damp;
        pos[j] += vel[j] * dt;
        pos[j + 1] += vel[j + 1] * dt;
        pos[j + 2] += vel[j + 2] * dt;
        const f = life[i] / span[i];
        let g = Math.min(1, f * 1.8) * (0.35 + 0.65 * f);
        if (kind[i] === 2 && f < 0.55 && !calm) g *= Math.random() < 0.4 ? 1.9 : 0.35;
        col[j] = base[j] * g;
        col[j + 1] = base[j + 1] * g;
        col[j + 2] = base[j + 2] * g;
        if (kind[i] === 1 && Math.random() < dt * 24) {
          spawn(pos[j], pos[j + 1], pos[j + 2], 0, -0.2, 0, gold, 1.1 * f + 0.2, 0.9, 0.24, 1, 0.6, 0);
        }
      }
      for (const name of ["position", "color", "size"]) geo.attributes[name].needsUpdate = true;
      flashPower *= Math.exp(-dt * 3.2);
      flash.intensity = flashPower * (calm ? 0.25 : 0.9);
    },
  };
}
