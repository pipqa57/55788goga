import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

export { seeded } from "./random";

export const smooth = THREE.MathUtils.smoothstep;

export type Vec3 = [number, number, number];

/** Collects many coloured primitives and merges them into two draw calls. */
export class Batch {
  private matte: THREE.BufferGeometry[] = [];
  private glow: THREE.BufferGeometry[] = [];
  /** Parent transform applied to everything added. */
  frame = new THREE.Matrix4();

  add(
    geo: THREE.BufferGeometry,
    color: THREE.ColorRepresentation,
    pos: Vec3 = [0, 0, 0],
    rot: Vec3 = [0, 0, 0],
    glow = 0,
  ) {
    const g = geo.index ? geo.toNonIndexed() : geo.clone();
    geo.dispose();
    g.applyMatrix4(
      new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...rot)).setPosition(...pos),
    );
    g.applyMatrix4(this.frame);
    const c = new THREE.Color(color);
    if (glow) c.multiplyScalar(glow);
    const n = g.attributes.position.count;
    const colors = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) c.toArray(colors, i * 3);
    g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    (glow ? this.glow : this.matte).push(g);
  }

  box(size: Vec3, color: THREE.ColorRepresentation, pos: Vec3, rot?: Vec3, glow = 0) {
    this.add(new THREE.BoxGeometry(...size), color, pos, rot, glow);
  }

  /** Thin cylinder between two points. */
  rod(from: Vec3, to: Vec3, radius: number, color: THREE.ColorRepresentation, sides = 6) {
    const start = new THREE.Vector3(...from);
    const along = new THREE.Vector3(...to).sub(start);
    const geo = new THREE.CylinderGeometry(radius, radius, along.length(), sides);
    const turn = new THREE.Quaternion().setFromUnitVectors(
      new THREE.Vector3(0, 1, 0),
      along.clone().normalize(),
    );
    const e = new THREE.Euler().setFromQuaternion(turn);
    const mid = start.addScaledVector(along, 0.5);
    this.add(geo, color, [mid.x, mid.y, mid.z], [e.x, e.y, e.z]);
  }

  /** Merged geometry of the matte parts, for use with a material of your own. */
  merge() {
    const g = mergeGeometries(this.matte);
    this.matte.forEach((part) => part.dispose());
    this.matte = [];
    return g;
  }

  build(surface: THREE.MeshStandardMaterialParameters = {}) {
    const group = new THREE.Group();
    if (this.matte.length) {
      const mesh = new THREE.Mesh(
        mergeGeometries(this.matte),
        new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.88, ...surface }),
      );
      mesh.castShadow = mesh.receiveShadow = true;
      group.add(mesh);
    }
    if (this.glow.length) {
      group.add(
        new THREE.Mesh(
          mergeGeometries(this.glow),
          new THREE.MeshBasicMaterial({ vertexColors: true }),
        ),
      );
    }
    [...this.matte, ...this.glow].forEach((g) => g.dispose());
    return group;
  }
}
