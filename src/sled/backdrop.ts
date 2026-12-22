import * as THREE from "three";
import { ImprovedNoise } from "three/examples/jsm/math/ImprovedNoise.js";
import { rgb } from "../shared/glsl";
import { clamp, mix, smooth } from "./course";
import { AIR, PAINT, matte } from "./look";

const { degToRad } = THREE.MathUtils;

/** Peaks: degrees right of straight ahead, distance, height above the camera, spread, spurs. */
const PEAKS: [number, number, number, number, number][] = [
  [15.5, 800, 158, 310, 5], [-10, 880, 118, 270, 4], [-33, 820, 150, 310, 5], [40, 830, 168, 320, 4],
  [63, 780, 146, 300, 5], [-60, 790, 178, 320, 4], [2, 950, 122, 250, 5], [27, 950, 150, 260, 4],
  [-88, 800, 160, 330, 5], [90, 800, 172, 330, 4],
  // Foothills, half sunk in the mist
  [-24, 545, -8, 210, 3], [30, 560, 2, 220, 4], [4, 590, -34, 200, 3], [-52, 520, 26, 220, 4], [57, 530, 22, 220, 3],
];
const FLOOR = -170;

function mountains() {
  const noise = new ImprovedNoise();
  const peaks = PEAKS.map(([deg, far, high, wide, spurs], i) => ({
    x: Math.sin(degToRad(deg)) * far, z: -Math.cos(degToRad(deg)) * far, high, wide, spurs, twist: i * 1.9,
  }));
  const ridged = (x: number, z: number) => {
    let sum = 0;
    let weight = 1;
    let scale = 1 / 150;
    for (let o = 0; o < 4; o++, weight *= 0.5, scale *= 2.07) {
      sum += weight * (1 - 2.6 * Math.abs(noise.noise(x * scale, o * 7.3, z * scale)));
    }
    return sum;
  };
  const height = (x: number, z: number) => {
    let best = FLOOR;
    for (const p of peaks) {
      const dx = x - p.x;
      const dz = z - p.z;
      const spur = Math.abs(Math.sin((Math.atan2(dz, dx) * p.spurs) / 2 + p.twist));
      const q = (Math.hypot(dx, dz) / p.wide) * (1.28 - 0.42 * spur);
      if (q < 1) best = Math.max(best, FLOOR + (p.high - FLOOR) * (1 - q) ** 1.12);
    }
    return best + ridged(x, z) * 24 * smooth(best, FLOOR, FLOOR + 130);
  };

  const ACROSS = 330;
  const DEEP = 62;
  const pos: number[] = [];
  const index: number[] = [];
  for (let i = 0; i <= DEEP; i++) {
    const r = mix(410, 1010, i / DEEP);
    for (let j = 0; j <= ACROSS; j++) {
      const a = degToRad(mix(-112, 112, j / ACROSS));
      const x = Math.sin(a) * r;
      const z = -Math.cos(a) * r;
      pos.push(x, height(x, z), z);
      if (i === DEEP || j === ACROSS) continue;
      const p = i * (ACROSS + 1) + j;
      const q = p + ACROSS + 1;
      index.push(p, p + 1, q, p + 1, q + 1, q);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(index);
  g.computeVertexNormals();

  const snow = new THREE.Color("#f4f3f5");
  const rock = new THREE.Color("#6f7689");
  const wood = new THREE.Color("#7c9db3");
  const c = new THREE.Color();
  const p = g.attributes.position;
  const n = g.attributes.normal;
  const col = new Float32Array(p.count * 3);
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i);
    const z = p.getZ(i);
    const patch = noise.noise(x / 26, 4, z / 26) * 0.5;
    c.copy(snow).lerp(rock, clamp((0.72 + patch * 0.3 - n.getY(i)) * 5, 0, 0.85));
    c.lerp(wood, smooth(p.getY(i) + patch * 60, 22, -14) * 0.9);
    c.toArray(col, i * 3);
  }
  g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  return new THREE.Mesh(g, matte({ reach: 1050, mist: [-88, 12], name: "peaks" }));
}

function dome(clouds: THREE.Texture, time: { value: number }) {
  const sky = new THREE.Mesh(
    new THREE.SphereGeometry(1300, 32, 20),
    new THREE.ShaderMaterial({
      side: THREE.BackSide, depthWrite: false, uniforms: { tNoise: { value: clouds }, uTime: time },
      vertexShader: "varying vec3 vDir; void main() { vDir = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: /* glsl */ `
        ${AIR}
        uniform sampler2D tNoise; uniform float uTime;
        varying vec3 vDir;
        void main() {
          vec3 d = normalize(vDir);
          vec3 c = air(d);
          // High thin cloud, warm toward the sun
          vec2 p = d.xz / (max(d.y, 0.0) + 0.16) * vec2(0.1, 0.24) + vec2(uTime * 0.0009, 0.0);
          float n = texture2D(tNoise, p).r * 0.6 + texture2D(tNoise, p * 2.3 + 0.4).r * 0.28 + texture2D(tNoise, p * 6.0).r * 0.12;
          float s = max(dot(d, SUN), 0.0);
          vec3 cloud = mix(${rgb("#dfe8f1")}, ${rgb("#fff0da")}, pow(s, 3.0));
          c = mix(c, cloud, smoothstep(0.42, 0.74, n) * smoothstep(0.03, 0.2, d.y) * 0.62);
          gl_FragColor = vec4(c, 1.0);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
          gl_FragColor.rgb += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
        }`,
    }),
  );
  sky.renderOrder = -1;
  sky.frustumCulled = false;
  return sky;
}

/** The game's name as a texture, sinking into haze at the foot of the letters. */
function lettering(text: string) {
  const size = 420;
  const font = `800 ${size}px "Jost Variable", Futura, "Century Gothic", sans-serif`;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d")!;
  ctx.font = font;
  const box = ctx.measureText(text);
  canvas.width = Math.ceil(box.actualBoundingBoxLeft + box.actualBoundingBoxRight) + 16;
  canvas.height = Math.ceil(box.actualBoundingBoxAscent + box.actualBoundingBoxDescent) + 16;
  ctx.font = font;
  ctx.fillStyle = PAINT.lacquer;
  ctx.fillText(text, box.actualBoundingBoxLeft + 8, box.actualBoundingBoxAscent + 8);
  ctx.globalCompositeOperation = "source-atop";
  const haze = ctx.createLinearGradient(0, canvas.height * 0.35, 0, canvas.height);
  haze.addColorStop(0, "rgba(233, 208, 196, 0)");
  haze.addColorStop(1, "rgba(233, 208, 196, 0.42)");
  ctx.fillStyle = haze;
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return { texture, ratio: canvas.width / canvas.height };
}

/** Sky, mountains and the title that stands behind them. It all moves with the camera. */
export function createBackdrop(clouds: THREE.Texture, text: string) {
  const group = new THREE.Group();
  const time = { value: 0 };
  group.add(dome(clouds, time), mountains());

  const paint = new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, toneMapped: false });
  const title = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), paint);
  title.visible = false;
  title.renderOrder = 0;
  group.add(title);
  const FAR = 1090;
  let ratio = 5;
  let gone = false;
  document.fonts.load('800 100px "Jost Variable"').catch(() => undefined).then(() => {
    if (gone) return;
    const l = lettering(text);
    ratio = l.ratio;
    paint.map = l.texture;
    paint.needsUpdate = true;
    title.visible = true;
  });

  return {
    group,
    /** `sunk` runs from 0, title in full view, to 1, set behind the peaks. */
    update(camera: THREE.PerspectiveCamera, t: number, sunk: number, still: boolean) {
      group.position.copy(camera.position);
      time.value = t;
      const tall = 2 * FAR * Math.tan(degToRad(camera.fov / 2));
      const wide = Math.min(tall * camera.aspect * 0.88, tall * 0.23 * ratio);
      const high = wide / ratio;
      title.scale.set(wide, high, 1);
      // Rests with its feet behind the ridge
      const foot = FAR * mix(0.205, 0.15, smooth(camera.aspect, 0.6, 1.5));
      title.position.set(FAR * 0.03, foot + high / 2 - (still ? 0 : sunk * sunk * (high + FAR * 0.16)), -FAR);
      paint.opacity = still ? 1 - sunk : 1;
      title.visible = sunk < 1 && paint.map !== null;
    },
    dispose() {
      gone = true;
      paint.map?.dispose();
    },
  };
}
