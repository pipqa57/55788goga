/** Notes for gifts caught in a row, climbing a pentatonic scale. */
const NOTES = [659.3, 740, 880, 987.8, 1108.7, 1318.5, 1480, 1760];

/** Everything heard on the hill, made from filtered noise and sine waves. */
export function createSound(enabled: boolean) {
  let on = enabled;
  let ctx: AudioContext | null = null;
  let out: GainNode;
  let noise: AudioBuffer;
  let snow: { tone: BiquadFilterNode; level: GainNode };
  let edge: { level: GainNode };
  let last = -9;
  let row = 0;

  function filter(type: BiquadFilterType, frequency: number, q = 0.7) {
    const f = ctx!.createBiquadFilter();
    f.type = type;
    f.frequency.value = frequency;
    f.Q.value = q;
    return f;
  }

  function hiss(...chain: BiquadFilterNode[]) {
    const source = ctx!.createBufferSource();
    source.buffer = noise;
    source.loop = true;
    const level = ctx!.createGain();
    level.gain.value = 0;
    const nodes: AudioNode[] = [source, ...chain, level, out];
    nodes.slice(1).forEach((n, i) => nodes[i].connect(n));
    source.start();
    return level;
  }

  function build() {
    ctx = new AudioContext();
    out = ctx.createGain();
    out.gain.value = on ? 0.8 : 0;
    out.connect(ctx.destination);
    // Softened noise, two seconds long, looped
    noise = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const data = noise.getChannelData(0);
    let low = 0;
    for (let i = 0; i < data.length; i++) {
      low = low * 0.86 + (Math.random() * 2 - 1) * 0.14;
      data[i] = low * 2.6;
    }
    const tone = filter("lowpass", 500);
    snow = { tone, level: hiss(filter("highpass", 140), tone) };
    edge = { level: hiss(filter("bandpass", 2400, 0.6)) };
  }

  /** A sine that slides in pitch and dies away. */
  function thud(from: number, to: number, seconds: number, loud: number, delay = 0) {
    if (!ctx) return;
    const t = ctx.currentTime + delay;
    const wave = ctx.createOscillator();
    const level = ctx.createGain();
    wave.frequency.setValueAtTime(from, t);
    wave.frequency.exponentialRampToValueAtTime(to, t + seconds);
    level.gain.setValueAtTime(0.0001, t);
    level.gain.exponentialRampToValueAtTime(loud, t + 0.006);
    level.gain.exponentialRampToValueAtTime(0.0001, t + seconds);
    wave.connect(level).connect(out);
    wave.start(t);
    wave.stop(t + seconds + 0.02);
  }

  /** A short burst of noise through a closing filter. */
  function whoosh(from: number, to: number, seconds: number, loud: number) {
    if (!ctx) return;
    const t = ctx.currentTime;
    const source = ctx.createBufferSource();
    source.buffer = noise;
    const tone = filter("lowpass", from);
    tone.frequency.setValueAtTime(from, t);
    tone.frequency.exponentialRampToValueAtTime(to, t + seconds);
    const level = ctx.createGain();
    level.gain.setValueAtTime(loud, t);
    level.gain.exponentialRampToValueAtTime(0.0001, t + seconds);
    source.connect(tone).connect(level).connect(out);
    source.start(t, Math.random());
    source.stop(t + seconds + 0.02);
  }

  return {
    /** Browsers only allow sound after a click, tap or key press. */
    wake() {
      try {
        if (!ctx) build();
        void ctx?.resume();
      } catch {
        ctx = null;
      }
    },
    set(value: boolean) {
      on = value;
      if (ctx) out.gain.setTargetAtTime(on ? 0.8 : 0, ctx.currentTime, 0.03);
    },
    /** Runners on snow: brighter with speed, sharper in turns, quiet in the air. */
    glide(speed: number, carve: number, flying: boolean) {
      if (!ctx) return;
      const t = ctx.currentTime;
      const pace = Math.min(1, speed / 35);
      snow.tone.frequency.setTargetAtTime(380 + pace * 1500, t, 0.08);
      snow.level.gain.setTargetAtTime(flying ? 0.025 * pace : 0.045 + 0.07 * pace, t, flying ? 0.05 : 0.09);
      edge.level.gain.setTargetAtTime(flying ? 0 : carve * carve * (0.045 + 0.1 * pace), t, 0.06);
    },
    hush() {
      if (!ctx) return;
      for (const l of [snow.level, edge.level]) l.gain.setTargetAtTime(0, ctx.currentTime, 0.08);
    },
    gift() {
      if (!ctx) return;
      row = ctx.currentTime - last < 2.6 ? Math.min(row + 1, NOTES.length - 1) : 0;
      last = ctx.currentTime;
      thud(NOTES[row], NOTES[row], 0.6, 0.2);
      thud(NOTES[row] * 2.76, NOTES[row] * 2.76, 0.18, 0.05);
      thud(NOTES[row] * 1.5, NOTES[row] * 1.5, 0.55, 0.12, 0.07);
    },
    brush() {
      whoosh(5200, 1800, 0.22, 0.12);
    },
    land(force: number) {
      thud(120, 46, 0.18, 0.12 + force * 0.2);
      whoosh(1500, 260, 0.24, 0.08 + force * 0.12);
    },
    crash() {
      thud(105, 36, 0.34, 0.34);
      whoosh(3200, 180, 0.75, 0.34);
    },
    dispose() {
      void ctx?.close();
      ctx = null;
    },
  };
}
