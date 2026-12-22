import * as THREE from "three";

/** Number as a GLSL float constant. */
export const num = (n: number) => n.toFixed(5);

/** Hex colour as a linear GLSL constant. */
export const rgb = (hex: string) => {
  const c = new THREE.Color(hex);
  return `vec3(${num(c.r)}, ${num(c.g)}, ${num(c.b)})`;
};
