import { GRAVITY, HALF, SLICE, clamp, mix, speedAt, type Course, type Gift, type Obstacle } from "./course";

export const GIFT_POINTS = 50;
/** Radius of the sled at its nose and tail. */
const SLED = 0.34;

export interface RunEvents {
  gift(gift: Gift): void;
  /** The sled brushed the outer branches of a fir. */
  brush(tree: Obstacle): void;
  /** The sled came down after this many seconds in the air. */
  land(seconds: number): void;
  crash(into: Obstacle): void;
}

/** One trip down the hill: how the sled moves, and what it touches. */
export class Run {
  x = 0;
  /** Distance down the hill. */
  d = 0;
  y: number;
  /** Heading, positive to the right of straight downhill. */
  yaw = 0;
  speed = 0;
  /** Sideways and upward speed. */
  vx = 0;
  vy = 0;
  /** How hard the runners scrape sideways, from 0 to 1. */
  carve = 0;
  /** Seconds since the runners left the snow. */
  air = 0;
  gifts = 0;
  over = false;
  private readonly brushed = new Set<Obstacle>();

  constructor(readonly course: Course, private readonly events: RunEvents) {
    this.y = course.surface(0, 0);
  }

  get score() {
    return Math.floor(this.d) + this.gifts * GIFT_POINTS;
  }

  get flying() {
    return this.air > 0.1;
  }

  /** Moves on by a short time. `steer` runs from -1 for left to 1 for right. */
  step(dt: number, steer: number) {
    const { course, flying } = this;
    const ease = (rate: number) => 1 - Math.exp(-dt * rate);
    const fall = Math.atan(course.heading(this.d));

    // Steering outward fades on the bank, and the sled slides back down it
    const off = this.x - course.centre(this.d);
    const climb = clamp((Math.abs(off) - HALF + 2.5) / 4, 0, 1);
    let aim = steer * mix(0.62, 0.42, clamp((this.speed - 13) / 22, 0, 1));
    if (aim * off > 0) aim *= 1 - climb;
    aim -= Math.sign(off) * climb * climb * 0.3;
    this.yaw += (fall + aim - this.yaw) * ease(flying ? 5 : 7.5);

    // Turning hard scrubs off a little speed
    const lean = Math.abs(this.yaw - fall);
    this.speed += clamp(speedAt(this.d) * (1 - 0.18 * lean) - this.speed, -12 * dt, 10 * dt);
    const slide = this.speed * Math.sin(this.yaw) - this.vx;
    this.vx += slide * ease(flying ? 4.5 : 8);
    this.carve = flying ? 0 : clamp(Math.abs(slide) / 5 + lean * 0.5, 0, 1);

    const before = course.surface(this.x, this.d);
    this.x += this.vx * dt;
    this.d += Math.sqrt(Math.max(0, this.speed ** 2 - this.vx ** 2)) * dt;
    const here = course.surface(this.x, this.d);

    // The sled leaves the snow whenever the ground drops faster than it can fall
    this.vy -= GRAVITY * dt;
    this.y += this.vy * dt;
    if (this.y <= here) {
      if (this.air > 0.2) this.events.land(this.air);
      // Capped, so clipping the side of a ramp never throws the sled skyward
      this.vy = Math.min((here - before) / dt, this.speed * 0.09);
      this.y = here;
      this.air = 0;
    } else if (this.y - here > 0.03) {
      this.air += dt;
    }
    this.touch();
  }

  private touch() {
    const { course, x, y, d } = this;
    const sin = Math.sin(this.yaw);
    const cos = Math.cos(this.yaw);
    const slice = Math.floor(d / SLICE);
    for (let i = slice - 1; i <= slice + 1; i++) {
      const s = course.slice(i);
      if (!s) continue;
      for (const g of s.gifts) {
        if (g.taken || Math.abs(g.d - d) > 1.5 || Math.abs(g.x - x) > 1.35) continue;
        if (Math.abs(y - course.ground(g.x, g.d) - g.lift) > 1.9) continue;
        g.taken = true;
        this.gifts++;
        this.events.gift(g);
      }
      for (const o of s.obstacles) {
        if (Math.abs(o.d - d) > 4 || Math.abs(o.x - x) > 4) continue;
        const high = y - course.ground(o.x, o.d);
        if (high > o.top) continue;
        for (const at of [0.55, -0.45]) {
          if (Math.hypot(o.x - x - sin * at, o.d - d - cos * at) > o.r + SLED) continue;
          this.over = true;
          this.events.crash(o);
          return;
        }
        if (o.kind === "fir" && high < 2 && Math.hypot(o.x - x, o.d - d) < o.size * 1.9 && !this.brushed.has(o)) {
          this.brushed.add(o);
          this.events.brush(o);
        }
      }
    }
  }
}
