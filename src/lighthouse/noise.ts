import { SIZE, layered, pack, slopes, type Field } from "../shared/noise";
import { seeded } from "../shared/random";

/** Cell borders (the lace of sea foam) and cell centres (bubbles). */
function lace(rnd: () => number, count: number): [Field, Field] {
  const px = Float32Array.from({ length: count * count }, () => rnd());
  const py = Float32Array.from({ length: count * count }, () => rnd());
  const border = new Float32Array(SIZE * SIZE);
  const centre = new Float32Array(SIZE * SIZE);
  for (let i = 0; i < border.length; i++) {
    const u = ((i % SIZE) / SIZE) * count;
    const v = (Math.floor(i / SIZE) / SIZE) * count;
    const cx = Math.floor(u);
    const cy = Math.floor(v);
    let a = 9;
    let b = 9;
    for (let y = -1; y <= 1; y++) {
      for (let x = -1; x <= 1; x++) {
        const k = ((cy + y + count) % count) * count + ((cx + x + count) % count);
        const dx = cx + x + px[k] - u;
        const dy = cy + y + py[k] - v;
        const d = Math.sqrt(dx * dx + dy * dy);
        if (d < a) {
          b = a;
          a = d;
        } else if (d < b) b = d;
      }
    }
    border[i] = 1 - Math.min(1, (b - a) * 1.7);
    centre[i] = 1 - Math.min(1, a * 1.1);
  }
  return [border, centre];
}

/** Red and green: two cloudy noises. Blue: foam lace. Alpha: bubbles. */
export function createNoise() {
  const rnd = seeded(31);
  const [border, centre] = lace(rnd, 10);
  return pack([layered(rnd, 4, 6, 0.5), layered(rnd, 3, 6, 0.55), border, centre]);
}

/** Red: height of small wind ripples. Green and blue: their slope. */
export function createRipples() {
  const height = layered(seeded(7), 7, 4, 0.52, (v) => 1 - Math.sqrt(v * v + 0.004) * 1.6);
  return pack([height, ...slopes(height)]);
}

/** Red: height of rough stone. Green and blue: its slope. Alpha: a second tone. */
export function createRelief() {
  const rnd = seeded(58);
  const height = layered(rnd, 4, 6, 0.5, (v) => v - Math.max(0, 0.1 - Math.abs(v)) * 1.6);
  return pack([height, ...slopes(height), layered(rnd, 3, 6, 0.55)]);
}
