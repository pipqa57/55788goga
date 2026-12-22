import { seeded } from "../shared/random";

/** Metres the hill drops for each metre travelled. */
export const GRADE = 0.3;
/** Half the width of the open run between its two banks. */
export const HALF = 14;
/** The hill is made, and thrown away, in slices this long. */
export const SLICE = 48;
export const GRAVITY = 20;
/** A snow ramp rises over its length and ends in a lip. */
export const RAMP = { length: 8, half: 2.3, height: 1.25 };
/** Nothing stands in the way before this distance. */
const FIRST = 75;

export type Kind = "fir" | "rock";

export interface Obstacle {
  kind: Kind;
  x: number;
  /** Distance down the hill. */
  d: number;
  /** Radius that stops a sled. */
  r: number;
  /** Scale of the model. */
  size: number;
  turn: number;
  /** A sled higher above the snow than this passes over. */
  top: number;
}

export interface Gift {
  x: number;
  d: number;
  /** Height above the snow. */
  lift: number;
  look: number;
  taken: boolean;
}

export interface Ramp {
  x: number;
  /** Distance down the hill of its lip. */
  d: number;
  /** Sideways shift per metre, to line up with the run. */
  lean: number;
}

export interface Slice {
  index: number;
  obstacles: Obstacle[];
  gifts: Gift[];
  ramps: Ramp[];
}

export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
export const mix = (a: number, b: number, t: number) => a + (b - a) * t;
export const smooth = (v: number, lo: number, hi: number) => {
  const t = clamp((v - lo) / (hi - lo), 0, 1);
  return t * t * (3 - 2 * t);
};

/** Speed in metres a second, rising steadily with distance. */
export const speedAt = (d: number) => 13 + 22 * (1 - Math.exp(-Math.max(d, 0) / 1500));
/** How much the course asks of the player, from 0 up toward 1. */
const demand = (d: number) => 1 - Math.exp(-Math.max(d, 0) / 1700);

/** Height of a ramp above the snow, `before` metres short of its lip. */
export function rampHeight(across: number, before: number) {
  if (before < 0 || before > RAMP.length) return 0;
  const t = 1 - before / RAMP.length;
  return RAMP.height * t * t * (1 - smooth(Math.abs(across), RAMP.half - 0.6, RAMP.half + 0.2));
}

/** Open space between a path on the snow and the nearest branches or stone. */
export function clearance(things: Obstacle[], x0: number, d0: number, x1: number, d1: number) {
  const dx = x1 - x0;
  const dd = d1 - d0;
  let least = 9;
  for (const o of things) {
    const t = clamp(((o.x - x0) * dx + (o.d - d0) * dd) / (dx * dx + dd * dd || 1), 0, 1);
    const girth = o.size * (o.kind === "fir" ? 1.95 : 1.1);
    least = Math.min(least, Math.hypot(o.x - x0 - dx * t, o.d - d0 - dd * t) - girth);
  }
  return least;
}

/** One hill, made up as it goes. The same seed always gives the same hill. */
export class Course {
  private readonly rnd: () => number;
  private readonly wave: number[];
  /** Knots of a line kept clear of obstacles: distance, offset from the centre. */
  private readonly line: [number, number][] = [[-400, 0], [FIRST - 5, 0]];
  private readonly slices = new Map<number, Slice>();
  private ramps: Ramp[] = [];
  private made = -2;
  private rampAt = 380;

  constructor(seed: number) {
    this.rnd = seeded(seed);
    this.wave = Array.from({ length: 6 }, () => this.rnd() * Math.PI * 2);
  }

  /** Middle of the run. It winds gently through the forest. */
  centre(d: number) {
    const [a, b] = this.wave;
    return smooth(d, 30, 280) * (11 * Math.sin(d / 76 + a) + 4 * Math.sin(d / 31 + b));
  }

  /** Sideways shift of the run per metre. */
  heading(d: number) {
    return this.centre(d + 0.5) - this.centre(d - 0.5);
  }

  /** Height of the snow, without ramps. */
  ground(x: number, d: number) {
    const [, , c, e, f, g] = this.wave;
    const off = Math.abs(x - this.centre(d));
    // Level at the top, then over the brow and down
    const fall = GRADE * 0.5 * (Math.sqrt(d * d + 400) + d);
    const t = Math.max(0, off - HALF + 2) / 11;
    const bank = 4.5 * (Math.sqrt(1 + t * t) - 1);
    // Short waves flatten as speed builds, so hops stay small
    const short = mix(0.42, 0.2, demand(d));
    const roll = smooth(d, 25, 130) * (0.95 * Math.sin(d / 11.8 + c) + short * Math.sin(d / 5.1 + e + x * 0.05));
    const lumps = 0.07 * Math.sin(x * 0.55 + f) * Math.sin(d * 0.47 + g) + 0.03 * Math.sin(x * 1.1 + d * 0.8);
    const wild = smooth(off, HALF, HALF + 20) * 1.5 * Math.sin(x * 0.21 + e) * Math.sin(d * 0.13 + f);
    return bank + roll + lumps + wild - fall;
  }

  /** Height of whatever the runners touch, ramps included. */
  surface(x: number, d: number) {
    let h = this.ground(x, d);
    for (const r of this.ramps) {
      const before = r.d - d;
      if (before >= 0 && before <= RAMP.length) h += rampHeight(x - r.x + r.lean * before, before);
    }
    return h;
  }

  /** The slice with this index. Slices are made in order, as they are needed. */
  slice(index: number) {
    while (this.made <= index) this.make(this.made++);
    return this.slices.get(index);
  }

  /** Trees and rocks within reach of a point. */
  near(x: number, d: number, reach: number) {
    const at = Math.floor(d / SLICE);
    return [at - 1, at, at + 1]
      .flatMap((i) => this.slice(i)?.obstacles ?? [])
      .filter((o) => Math.hypot(o.x - x, o.d - d) < reach);
  }

  /** Lets go of everything uphill of a slice. */
  forget(index: number) {
    for (const key of this.slices.keys()) if (key < index) this.slices.delete(key);
    this.ramps = this.ramps.filter((r) => r.d > (index - 1) * SLICE);
  }

  /** Offset of the clear line from the centre of the run. */
  clearLine(d: number) {
    const { line } = this;
    let i = line.length - 1;
    while (i > 1 && line[i - 1][0] > d) i--;
    return mix(line[i - 1][1], line[i][1], smooth(d, line[i - 1][0], line[i][0]));
  }

  private extendLine(to: number) {
    const { line, rnd } = this;
    while (line[line.length - 1][0] < to) {
      const [d, u] = line[line.length - 1];
      const v = speedAt(d);
      if (d > this.rampAt) {
        // Straight on over a ramp, through the flight and past the landing
        const lip = d + RAMP.length + 3;
        this.ramps.push({ x: this.centre(lip) + u, d: lip, lean: this.heading(lip) });
        line.push([lip + v * 1.9, u]);
        this.rampAt = lip + 260 + rnd() * 240;
        continue;
      }
      const gap = v * (1.2 + rnd() * 0.7);
      const goal = (rnd() * 2 - 1) * (HALF - 3.5);
      line.push([d + gap, u + clamp(goal - u, -gap * 0.3, gap * 0.3)]);
    }
  }

  /** Half the width kept free around the clear line. */
  private room(d: number) {
    const inFlight = this.ramps.some((r) => d > r.d - RAMP.length - 5 && d < r.d + speedAt(r.d) * 1.6);
    return inFlight ? 4.4 : mix(4, 2.1, demand(d - 60));
  }

  private fits(o: Obstacle, slice: Slice) {
    const u = o.x - this.centre(o.d);
    const room = this.room(o.d) + o.r;
    for (const step of [-4, 0, 4]) {
      if (Math.abs(u - this.clearLine(o.d + step)) < room - (step ? 0.6 : 0)) return false;
    }
    const far = (p: { x: number; d: number }, gap: number) => Math.hypot(o.x - p.x, o.d - p.d) > gap;
    for (const s of [this.slices.get(slice.index - 1), slice]) {
      if (!s) continue;
      if (!s.obstacles.every((p) => far(p, o.r + p.r + 3.2))) return false;
      if (!s.gifts.every((g) => far(g, o.r + 2))) return false;
    }
    return true;
  }

  private fir(u: number, d: number, size: number): Obstacle {
    return {
      kind: "fir", x: this.centre(d) + u, d, size,
      r: 0.45 + size * 0.35, turn: this.rnd() * Math.PI * 2, top: size * 7.5,
    };
  }

  private rock(u: number, d: number, size: number): Obstacle {
    return {
      kind: "rock", x: this.centre(d) + u, d, size,
      r: size * 0.85, turn: this.rnd() * Math.PI * 2, top: size * 0.8,
    };
  }

  private make(index: number) {
    const { rnd } = this;
    const from = index * SLICE;
    this.extendLine(from + SLICE + 40);
    const slice: Slice = {
      index, obstacles: [], gifts: [],
      ramps: this.ramps.filter((r) => r.d >= from && r.d < from + SLICE),
    };
    this.slices.set(index, slice);

    // Obstacles on the run, spread evenly downhill
    const count = Math.round(mix(4.5, 15, demand(from - 60)) + rnd() - 0.5);
    for (let n = 0; n < count; n++) {
      for (let tries = 0; tries < 14; tries++) {
        const d = from + ((n + rnd()) / count) * SLICE;
        if (d < FIRST) continue;
        const u = (rnd() * 2 - 1) * (HALF + 0.5);
        const o = rnd() < 0.38 ? this.rock(u, d, mix(0.7, 1.5, rnd())) : this.fir(u, d, mix(0.45, 1, rnd()));
        if (!this.fits(o, slice)) continue;
        slice.obstacles.push(o);
        break;
      }
    }

    // Forest on both banks, thickest along the edge. Around the start it is the
    // same on every hill, which keeps the opening view composed.
    const grow = index < 2 ? seeded(index + 40) : rnd;
    const edge = slice.obstacles.length;
    for (const side of [-1, 1]) {
      for (let n = 0; n < 42; n++) {
        const o = this.fir(
          side * (HALF + 3.2 + 60 * grow() ** 1.7), from + ((n + grow()) / 42) * SLICE, mix(0.75, 1.55, grow()),
        );
        const others = slice.obstacles.slice(edge);
        if (others.every((p) => Math.hypot(o.x - p.x, o.d - p.d) > 2.6)) slice.obstacles.push(o);
      }
    }

    this.addGifts(slice);
  }

  private addGifts(slice: Slice) {
    const { rnd } = this;
    const from = slice.index * SLICE;
    if (from < 0) return;
    const v = speedAt(from);
    const put = (x: number, d: number, lift = 0) =>
      slice.gifts.push({ x, d, lift, look: Math.floor(rnd() * 5), taken: false });

    // Three along the flight path of each ramp
    const climb = v * ((2 * RAMP.height) / RAMP.length);
    const time = (climb + Math.sqrt(climb * climb + 2 * GRAVITY * RAMP.height)) / GRAVITY;
    for (const r of slice.ramps) {
      for (const share of [0.2, 0.48, 0.76]) {
        const t = time * share;
        put(r.x + r.lean * v * t, r.d + v * t, RAMP.height + climb * t - (GRAVITY * t * t) / 2);
      }
    }
    if (slice.ramps.length) return;

    const chance = rnd();
    if (chance < 0.55) {
      // A short trail that shows the clear line
      const step = Math.max(6.5, v * 0.4);
      const start = Math.max(from, 40) + rnd() * Math.max(0, SLICE - 2 * step - 4);
      for (let n = 0; n < 3; n++) {
        const d = start + n * step;
        put(this.centre(d) + this.clearLine(d), d);
      }
    }
    if (chance > 0.4 && from >= SLICE) {
      // One closer to the trees, for the bold
      for (let tries = 0; tries < 12; tries++) {
        const d = from + rnd() * SLICE;
        const u = this.clearLine(d) + (rnd() < 0.5 ? -1 : 1) * (this.room(d) + 0.5 + rnd() * 3.5);
        const x = this.centre(d) + u;
        if (Math.abs(u) > HALF - 1) continue;
        if (slice.obstacles.some((o) => Math.hypot(o.x - x, o.d - d) < o.r + 1.8)) continue;
        put(x, d);
        break;
      }
    }
  }
}
