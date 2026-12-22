import * as THREE from "three";
import { seeded, smooth } from "../shared/three-utils";

const BASE = 1.15;
const HEIGHT = 9.6;
const radiusAt = (t: number) => 3.95 * Math.pow(1 - t, 0.92) + 0.12;

export function createTree() {
  const group = new THREE.Group();
  const rnd = seeded(77);
  const o = new THREE.Object3D();
  const up = new THREE.Vector3(0, 1, 0);
  const color = new THREE.Color();

  const trunk = new THREE.Mesh(
    new THREE.CylinderGeometry(0.3, 0.48, 2.6, 12),
    new THREE.MeshStandardMaterial({ color: "#4b332b", roughness: 1 }),
  );
  trunk.position.y = 1;
  trunk.castShadow = true;
  const core = new THREE.Mesh(
    new THREE.ConeGeometry(2.7, HEIGHT - 0.6, 20),
    new THREE.MeshStandardMaterial({ color: "#0d2420", roughness: 1 }),
  );
  core.position.y = BASE + HEIGHT / 2 - 0.1;
  group.add(trunk, core);

  // Thousands of small needle sprigs arranged in drooping tiers
  const sprig = new THREE.ConeGeometry(0.15, 1, 5, 2, true);
  sprig.translate(0, 0.5, 0);
  const shade = new Float32Array(sprig.attributes.position.count * 3);
  for (let i = 0; i < shade.length / 3; i++) {
    shade.fill(0.35 + 0.75 * sprig.attributes.position.getY(i), i * 3, i * 3 + 3);
  }
  sprig.setAttribute("color", new THREE.BufferAttribute(shade, 3));
  const COUNT = 5600;
  const needles = new THREE.InstancedMesh(
    sprig,
    new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.85, side: THREE.DoubleSide }),
    COUNT,
  );
  const dir = new THREE.Vector3();
  const TIERS = 9;
  for (let i = 0; i < COUNT; i++) {
    const t = 1 - Math.sqrt(1 - rnd() * 0.998);
    const f = (t * TIERS) % 1;
    const a = rnd() * Math.PI * 2;
    const r = radiusAt(t) * (1.02 - 0.24 * f);
    const len = (0.6 + rnd() * 0.45) * (0.55 + 0.5 * (1 - t));
    dir.set(Math.sin(a), -0.38 + f * 0.5 + (rnd() - 0.5) * 0.35, Math.cos(a));
    dir.x += (rnd() - 0.5) * 0.5;
    dir.z += (rnd() - 0.5) * 0.5;
    dir.normalize();
    const inner = Math.max(0, r - len * 0.85);
    o.position.set(Math.sin(a) * inner, BASE + t * HEIGHT, Math.cos(a) * inner);
    o.quaternion.setFromUnitVectors(up, dir);
    o.scale.set(0.8 + rnd() * 0.5, len, 0.8 + rnd() * 0.5);
    o.updateMatrix();
    needles.setMatrixAt(i, o.matrix);
    if (rnd() < 0.1 + f * 0.16) color.set("#dfeaf8");
    else color.setHSL(0.4 + rnd() * 0.04, 0.42, 0.17 + rnd() * 0.1);
    needles.setColorAt(i, color);
  }
  needles.castShadow = needles.receiveShadow = true;
  group.add(needles);

  // Glass baubles
  const baubleColors = ["#c62f3b", "#e4b04f", "#d9dfec", "#b8475a", "#2f7f8c"];
  const baubles = new THREE.InstancedMesh(
    new THREE.SphereGeometry(1, 20, 14),
    new THREE.MeshStandardMaterial({ roughness: 0.18, metalness: 0.65 }),
    110,
  );
  for (let i = 0; i < 110; i++) {
    const t = 0.02 + 0.9 * (1 - Math.sqrt(1 - (i + 0.5) / 110));
    const a = i * 2.39996;
    const r = radiusAt(t) + 0.02;
    o.position.set(Math.sin(a) * r, BASE + t * HEIGHT - 0.22, Math.cos(a) * r);
    o.quaternion.identity();
    o.scale.setScalar((0.13 + rnd() * 0.075) * (1 - t * 0.3));
    o.updateMatrix();
    baubles.setMatrixAt(i, o.matrix);
    baubles.setColorAt(i, color.set(baubleColors[i % 5]));
  }
  group.add(baubles);

  // Garland: a spiral wire carrying evenly spaced bulbs
  const pts: THREE.Vector3[] = [];
  const TURNS = 8;
  for (let i = 0; i <= 420; i++) {
    const t = (i / 420) * 0.955;
    // Even spacing between turns, with a gentle swag
    const a = t * TURNS * Math.PI * 2;
    const swag = Math.abs(Math.sin(a * 2.5)) * 0.16 * (1 - t);
    const r = radiusAt(t) + 0.1;
    pts.push(new THREE.Vector3(Math.sin(a) * r, BASE + 0.12 + t * HEIGHT - swag, Math.cos(a) * r));
  }
  const curve = new THREE.CatmullRomCurve3(pts);
  curve.arcLengthDivisions = 1600;
  group.add(
    new THREE.Mesh(
      new THREE.TubeGeometry(curve, 900, 0.018, 4),
      new THREE.MeshStandardMaterial({ color: "#17332b", roughness: 0.8 }),
    ),
  );

  const palette = ["#ff1f1f", "#ff9d12", "#12d95c", "#1f7bff", "#ff3a96"].map((c) => new THREE.Color(c));
  const BULBS = 300;
  const FAIRY = 520;
  const heights = new Float32Array(BULBS + FAIRY);
  const bulbs = new THREE.InstancedMesh(new THREE.SphereGeometry(0.085, 10, 8), new THREE.MeshBasicMaterial(), BULBS);
  curve.getSpacedPoints(BULBS - 1).forEach((p, i) => {
    o.position.copy(p);
    o.position.y -= 0.07;
    o.scale.set(1, 1.3, 1);
    o.updateMatrix();
    bulbs.setMatrixAt(i, o.matrix);
    heights[i] = (p.y - BASE) / HEIGHT;
    bulbs.setColorAt(i, color.set(0));
  });
  const fairy = new THREE.InstancedMesh(new THREE.SphereGeometry(0.034, 6, 5), new THREE.MeshBasicMaterial(), FAIRY);
  const fairyColor = new THREE.Color("#ffc878");
  for (let i = 0; i < FAIRY; i++) {
    const t = 0.97 * (1 - Math.sqrt(1 - rnd()));
    const a = rnd() * Math.PI * 2;
    const r = radiusAt(t) * (0.96 + rnd() * 0.07);
    o.position.set(Math.sin(a) * r, BASE + t * HEIGHT, Math.cos(a) * r);
    o.scale.setScalar(1);
    o.updateMatrix();
    fairy.setMatrixAt(i, o.matrix);
    heights[BULBS + i] = t;
    fairy.setColorAt(i, color.set(0));
  }
  group.add(bulbs, fairy);

  // Star
  const shape = new THREE.Shape();
  for (let i = 0; i < 10; i++) {
    const a = (i / 10) * Math.PI * 2 + Math.PI / 2;
    const r = i % 2 ? 0.25 : 0.62;
    if (i) shape.lineTo(Math.cos(a) * r, Math.sin(a) * r);
    else shape.moveTo(Math.cos(a) * r, Math.sin(a) * r);
  }
  shape.closePath();
  const starMat = new THREE.MeshStandardMaterial({
    color: "#e8b54d", metalness: 0.6, roughness: 0.3, emissive: "#ffb13d", emissiveIntensity: 0.12,
  });
  const star = new THREE.Mesh(
    new THREE.ExtrudeGeometry(shape, {
      depth: 0.08, bevelEnabled: true, bevelThickness: 0.12, bevelSize: 0.09, bevelSegments: 1,
    }).translate(0, 0, -0.04),
    starMat,
  );
  star.position.y = BASE + HEIGHT + 0.5;
  star.castShadow = true;
  group.add(star);

  // Glow cast on the square: one light low in front of the branches, one at the star
  const glow = new THREE.PointLight("#ffa04d", 0, 30, 1.3);
  glow.position.set(0, 4.6, 5.6);
  const glowBack = glow.clone();
  glowBack.position.set(0, 4.6, -5.6);
  const starLight = new THREE.PointLight("#ffc266", 0, 14, 1.6);
  starLight.position.set(0, BASE + HEIGHT + 0.6, 0.9);
  group.add(glow, glowBack, starLight);

  // Generous invisible target for clicks and taps (raycasting ignores `visible`)
  const hit = new THREE.Mesh(new THREE.ConeGeometry(4.5, HEIGHT + 2.6, 16), new THREE.MeshBasicMaterial());
  hit.position.y = (HEIGHT + 2.6) / 2 + 0.2;
  hit.visible = false;
  group.add(hit);

  let progress = 0;
  let hover = 0;
  return {
    group,
    hit,
    update(t: number, dt: number, on: boolean, hovered: boolean, calm: boolean) {
      progress = THREE.MathUtils.clamp(progress + (on ? dt / 2.3 : -dt / 0.8), 0, 1);
      hover += ((hovered && !on ? 1 : 0) - hover) * Math.min(1, dt * 6);
      const speed = calm ? 0.35 : 1;
      for (let i = 0; i < BULBS; i++) {
        const p = smooth(progress * 1.25 - heights[i], 0, 0.12);
        const chase = 0.62 + 0.38 * Math.sin(t * 2.6 * speed - i * 0.42);
        color.copy(palette[i % 5]).multiplyScalar(0.16 + p * (0.5 + chase * 1.5) + hover * 0.35);
        bulbs.setColorAt(i, color);
      }
      for (let i = 0; i < FAIRY; i++) {
        const p = smooth(progress * 1.25 - heights[BULBS + i], 0, 0.12);
        const tw = 0.5 + 0.5 * Math.sin(t * (1.2 + (i % 7) * 0.3) * speed + i * 1.7);
        color.copy(fairyColor).multiplyScalar(0.06 + p * (0.6 + tw * 2) + hover * tw * 1.1);
        fairy.setColorAt(i, color);
      }
      bulbs.instanceColor!.needsUpdate = true;
      fairy.instanceColor!.needsUpdate = true;

      const s = smooth(progress, 0.82, 1);
      starMat.emissiveIntensity = 0.12 + s * (2 + Math.sin(t * 1.8) * 0.25) + hover * 0.25;
      star.rotation.y = calm ? 0.2 : Math.sin(t * 0.45) * 0.55;
      star.scale.setScalar(1 + Math.sin(s * Math.PI) * 0.35);
      const g = smooth(progress, 0, 0.9);
      glow.intensity = glowBack.intensity = g * (18 + Math.sin(t * 1.7) * 0.8);
      starLight.intensity = s * 9;
      if (!calm) {
        group.rotation.z = Math.sin(t * 0.7) * 0.005;
        group.rotation.x = Math.cos(t * 0.53) * 0.004;
      }
    },
  };
}
