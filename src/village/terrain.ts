import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { HOUSES } from "./layout";
import { seeded, smooth } from "../shared/three-utils";

export const POND = { x: -6.5, z: 14, r: 4.2 };

const wave = (x: number, z: number) =>
  Math.sin(x * 0.13 + 1.3) * Math.cos(z * 0.11) * 0.5 +
  Math.sin(x * 0.27 + z * 0.19) * 0.3 +
  Math.cos(z * 0.41 - x * 0.23) * 0.2;

export function groundHeight(x: number, z: number) {
  const r = Math.hypot(x, z);
  const hills = smooth(r, 21, 58) * (5 + wave(x, z) * 4);
  const a = Math.atan2(z, x);
  const ridge =
    0.55 +
    0.25 * Math.sin(a * 5 + 1) +
    0.2 * Math.abs(Math.sin(a * 11 + r * 0.06)) +
    0.12 * Math.sin(a * 27 + r * 0.17);
  const peaks = smooth(r, 58, 98) * ridge * 25;
  const pond = Math.hypot(x - POND.x, z - POND.z);
  const dip = (1 - smooth(pond, POND.r - 0.7, POND.r + 0.9)) * 0.4;
  const lumps = wave(x * 4, z * 4) * 0.09 * smooth(r, 7, 12) * smooth(pond, 4, 6);
  return hills + peaks + lumps - dip;
}

/** 0..1: how trodden the snow is at a point (paths and the square). */
function trodden(x: number, z: number) {
  let v = 1 - smooth(Math.abs(Math.hypot(x, z) - 6.4), 0.7, 1.7);
  for (const h of HOUSES) {
    const hx = Math.sin(h.angle) * h.r;
    const hz = Math.cos(h.angle) * h.r;
    const t = THREE.MathUtils.clamp((x * hx + z * hz) / (h.r * h.r), 6 / h.r, 1);
    const wobble = Math.sin(t * 9 + h.angle * 4) * 0.35;
    const d = Math.hypot(x - hx * t + wobble, z - hz * t);
    v = Math.max(v, 1 - smooth(d, 0.35, 1.2));
  }
  return v;
}

function snowBump() {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const ctx = c.getContext("2d")!;
  const img = ctx.createImageData(256, 256);
  const rnd = seeded(8);
  for (let i = 0; i < img.data.length; i += 4) {
    const v = 110 + rnd() * 90;
    img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
    img.data[i + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(70, 70);
  return t;
}

function pineGeometry() {
  const parts: THREE.BufferGeometry[] = [];
  const paint = (g: THREE.BufferGeometry, fn: (y: number) => THREE.Color) => {
    const p = g.attributes.position;
    const colors = new Float32Array(p.count * 3);
    for (let i = 0; i < p.count; i++) fn(p.getY(i)).toArray(colors, i * 3);
    g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    return g;
  };
  const green = new THREE.Color("#1d3b3a");
  const snow = new THREE.Color("#dbe6f7");
  const bark = new THREE.Color("#33272a");
  const trunk = new THREE.CylinderGeometry(0.12, 0.17, 1, 6);
  trunk.translate(0, 0.3, 0);
  parts.push(paint(trunk, () => bark));
  for (let i = 0; i < 5; i++) {
    const h = 1.55 - i * 0.12;
    const cone = new THREE.ConeGeometry(1.3 - i * 0.23, h, 9, 4);
    const p = cone.attributes.position;
    for (let k = 0; k < p.count; k++) {
      // Drooping, uneven skirts
      const a = Math.atan2(p.getZ(k), p.getX(k));
      const edge = 0.5 - p.getY(k) / h;
      p.setY(k, p.getY(k) + Math.sin(a * 4 + i * 2) * 0.13 * edge);
    }
    cone.translate(0, 1.35 + i * 0.77, 0);
    cone.computeVertexNormals();
    const top = 1.35 + i * 0.77 + h / 2;
    parts.push(
      paint(cone, (y) => green.clone().lerp(snow, 0.85 * smooth(y, top - h * 0.8, top - h * 0.3))),
    );
  }
  return mergeGeometries(parts);
}

export function createTerrain() {
  const group = new THREE.Group();

  const geo = new THREE.PlaneGeometry(240, 240, 300, 300);
  geo.rotateX(-Math.PI / 2);
  const p = geo.attributes.position;
  const colors = new Float32Array(p.count * 3);
  const snow = new THREE.Color("#e9f0ff");
  const path = new THREE.Color("#a9b2cf");
  const rock = new THREE.Color("#59628a");
  const c = new THREE.Color();
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i);
    const z = p.getZ(i);
    const r = Math.hypot(x, z);
    const t = r < 30 ? trodden(x, z) : 0;
    p.setY(i, groundHeight(x, z) - t * 0.08);
    c.copy(snow).lerp(path, t * 0.7);
    if (r > 60) {
      c.lerp(rock, smooth(Math.sin(x * 0.7) * Math.cos(z * 0.55 + x * 0.2), 0.1, 0.7) * 0.6);
    }
    c.toArray(colors, i * 3);
  }
  geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  geo.computeVertexNormals();
  const ground = new THREE.Mesh(
    geo,
    new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.92,
      bumpMap: snowBump(),
      bumpScale: 0.6,
    }),
  );
  ground.receiveShadow = true;
  group.add(ground);

  const ice = new THREE.Mesh(
    new THREE.CircleGeometry(POND.r + 0.8, 64),
    new THREE.MeshStandardMaterial({ color: "#7fa5cf", roughness: 0.16, metalness: 0.35 }),
  );
  ice.rotation.x = -Math.PI / 2;
  ice.position.set(POND.x, -0.17, POND.z);
  ice.receiveShadow = true;
  group.add(ice);

  // Pine forest: dense ring outside the village, a few between the back houses
  const rnd = seeded(42);
  const spots: [number, number, number][] = [];
  while (spots.length < 460) {
    const a = rnd() * Math.PI * 2;
    const r = 37 + Math.pow(rnd(), 1.3) * 36;
    spots.push([Math.sin(a) * r, Math.cos(a) * r, 1 + rnd() * 0.9]);
  }
  for (const [deg, r, s] of [
    [76, 19.5, 0.9], [108, 20, 1.1], [139, 21, 1], [165, 17.5, 0.75], [167, 25, 1.3],
    [191, 26, 1.3], [221, 21, 1.1], [250, 19.5, 0.95], [282, 20, 1], [44, 19, 0.8],
    [314, 21, 0.85], [191, 18, 0.65],
  ]) {
    const a = THREE.MathUtils.degToRad(deg);
    spots.push([Math.sin(a) * r, Math.cos(a) * r, s]);
  }
  const forest = new THREE.InstancedMesh(
    pineGeometry(),
    new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95 }),
    spots.length,
  );
  const o = new THREE.Object3D();
  spots.forEach(([x, z, s], i) => {
    o.position.set(x, groundHeight(x, z) - 0.15, z);
    o.rotation.set((rnd() - 0.5) * 0.06, rnd() * 6.28, (rnd() - 0.5) * 0.06);
    o.scale.set(s, s * (0.9 + rnd() * 0.35), s);
    o.updateMatrix();
    forest.setMatrixAt(i, o.matrix);
  });
  forest.castShadow = true;
  group.add(forest);
  return group;
}
