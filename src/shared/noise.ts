import * as THREE from "three";

export const SIZE = 256;

export type Field = Float32Array;

/** Tileable gradient noise with `cells` cells across the texture. */
function gradientNoise(cells: number, rnd: () => number) {
  const g = new Float32Array(cells * cells * 2);
  for (let i = 0; i < cells * cells; i++) {
    const a = rnd() * Math.PI * 2;
    g[i * 2] = Math.cos(a);
    g[i * 2 + 1] = Math.sin(a);
  }
  const corner = (ix: number, iy: number, dx: number, dy: number) => {
    const i = ((iy % cells) * cells + (ix % cells)) * 2;
    return g[i] * dx + g[i + 1] * dy;
  };
  const ease = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
  return (u: number, v: number) => {
    const x = u * cells;
    const y = v * cells;
    const ix = Math.floor(x);
    const iy = Math.floor(y);
    const fx = x - ix;
    const fy = y - iy;
    const sx = ease(fx);
    const near = corner(ix, iy, fx, fy) * (1 - sx) + corner(ix + 1, iy, fx - 1, fy) * sx;
    const far = corner(ix, iy + 1, fx, fy - 1) * (1 - sx) + corner(ix + 1, iy + 1, fx - 1, fy - 1) * sx;
    const sy = ease(fy);
    return near * (1 - sy) + far * sy;
  };
}

function normalise(f: Field) {
  let lo = Infinity;
  let hi = -Infinity;
  for (const v of f) {
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  return f.map((v) => (v - lo) / (hi - lo));
}

export function layered(
  rnd: () => number, first: number, octaves: number, gain: number,
  shape = (v: number) => v,
): Field {
  const out = new Float32Array(SIZE * SIZE);
  let weight = 1;
  for (let o = 0; o < octaves; o++, weight *= gain) {
    const noise = gradientNoise(first << o, rnd);
    for (let i = 0; i < out.length; i++) {
      out[i] += weight * shape(noise((i % SIZE) / SIZE, Math.floor(i / SIZE) / SIZE));
    }
  }
  return normalise(out);
}

/** Slope of a height field in both directions, scaled to average 1. */
export function slopes(height: Field): [Field, Field] {
  const dx = new Float32Array(SIZE * SIZE);
  const dy = new Float32Array(SIZE * SIZE);
  let power = 0;
  for (let y = 0; y < SIZE; y++) {
    for (let x = 0; x < SIZE; x++) {
      const at = (i: number, j: number) => height[((j + SIZE) % SIZE) * SIZE + ((i + SIZE) % SIZE)];
      const i = y * SIZE + x;
      dx[i] = at(x + 1, y) - at(x - 1, y);
      dy[i] = at(x, y + 1) - at(x, y - 1);
      power += dx[i] * dx[i] + dy[i] * dy[i];
    }
  }
  const scale = 1 / Math.sqrt(power / (SIZE * SIZE));
  return [dx.map((v) => v * scale), dy.map((v) => v * scale)];
}

/** Half floats keep slow gradients in the clouds free of steps. */
export function pack(channels: Field[]) {
  const data = new Uint16Array(SIZE * SIZE * 4);
  for (let i = 0; i < SIZE * SIZE; i++) {
    for (let c = 0; c < 4; c++) {
      data[i * 4 + c] = THREE.DataUtils.toHalfFloat(channels[c]?.[i] ?? 0);
    }
  }
  const t = new THREE.DataTexture(data, SIZE, SIZE, THREE.RGBAFormat, THREE.HalfFloatType);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = 8;
  t.needsUpdate = true;
  return t;
}
