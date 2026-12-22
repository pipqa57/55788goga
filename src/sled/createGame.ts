import * as THREE from "three";
import { createBackdrop } from "./backdrop";
import { Course, clamp, clearance, mix, smooth, type Kind, type Obstacle } from "./course";
import { createPowder, createSnowfall, createTracks, type Lens } from "./effects";
import { createHill } from "./hill";
import { SUN, snowTexture } from "./look";
import { createRider } from "./rider";
import { Run } from "./run";
import { createSound } from "./sound";
import { createSteering } from "./steering";

export type Phase = "ready" | "running" | "paused" | "over";

export interface Result {
  score: number;
  metres: number;
  gifts: number;
  best: number;
  record: boolean;
  hit: Kind;
}

/** What the game tells the page around it. */
export interface Page {
  phase(phase: Phase, result?: Result): void;
  tick(score: number, gifts: number, kmh: number): void;
  /** A gift was caught at this point of the picture, in CSS pixels. */
  caught(x: number, y: number): void;
}

export interface Game {
  /** Starts the first run, or a new one on a new hill. */
  start(): void;
  resume(): void;
  setSound(on: boolean): void;
  dispose(): void;
}

const BEST = "toboggan-best";
export function readBest() {
  try {
    return Number(localStorage.getItem(BEST)) || 0;
  } catch {
    return 0;
  }
}
function saveBest(score: number) {
  try {
    localStorage.setItem(BEST, String(score));
  } catch {
    // Private windows may refuse. The best score then lasts for this visit only.
  }
}

/** Half the size of the area that gets sharp sun shadows. */
const SHADOW = { across: 60, along: 44, pixels: 2048 };

export function createGame(stage: HTMLElement, page: Page, sounds: boolean): Game {
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const small = Math.min(window.innerWidth, window.innerHeight) < 600;
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1.06;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  const canvas = renderer.domElement;
  canvas.style.cssText = "display:block;width:100%;height:100%;touch-action:none";
  canvas.setAttribute("aria-hidden", "true");
  stage.appendChild(canvas);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 1, 0.2, 1500);
  const lens: Lens = { uScale: { value: 800 }, uView: { value: new THREE.Vector2(1, 1) } };

  scene.add(new THREE.HemisphereLight("#a8c3ee", "#c9d3e8", 2.35));
  const sun = new THREE.DirectionalLight("#ffdba6", 4.5);
  sun.castShadow = true;
  sun.shadow.mapSize.set(SHADOW.pixels, SHADOW.pixels * 0.75);
  if (small) sun.shadow.mapSize.multiplyScalar(0.625);
  sun.shadow.radius = 1.35;
  sun.shadow.normalBias = 0.05;
  sun.shadow.bias = -0.0006;
  Object.assign(sun.shadow.camera, {
    left: -SHADOW.across, right: SHADOW.across, top: SHADOW.along, bottom: -SHADOW.along, near: 1, far: 260,
  });
  scene.add(sun, sun.target);

  const clouds = snowTexture();
  const hill = createHill(small ? 0 : 1);
  const rider = createRider(hill.wraps);
  const powder = createPowder(lens);
  const tracks = createTracks();
  const snowfall = createSnowfall(lens);
  const backdrop = createBackdrop(clouds, "TOBOGGAN");
  scene.add(hill.group, rider.group, powder.points, tracks.mesh, snowfall.flakes, backdrop.group);

  const sound = createSound(sounds);
  const steering = createSteering(canvas);

  let phase: Phase = "ready";
  /** Between the crash and the result, while the rider tumbles. */
  let falling = false;
  let fresh = true;
  let best = readBest();
  let hit: Kind = "fir";
  let time = 0;
  /** Drops briefly on impact, to let the moment land. */
  let pace = 1;
  let shake = 0;
  let intro = 1;
  let outro = 0;
  let sunk = 0;
  /** Side from which the fallen rider is seen. 0 is straight uphill. */
  let gaze = 0;

  /** Distance of the camera from the fallen rider. */
  const apart = () => (camera.aspect < 1 ? 7.4 : 5.6);
  function openSide(x: number, d: number) {
    const things = run.course.near(x, d, 18);
    let side = 0;
    let best = -99;
    for (let k = 0; k < 17; k++) {
      const a = 0.35 + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * 0.36;
      const open = Math.min(...[-0.3, 0, 0.3].map((swing) => clearance(
        things, x + Math.sin(a + swing) * apart(), d - Math.cos(a + swing) * apart(), x, d,
      )));
      const score = Math.min(open, 0.5) - k * 0.03;
      if (score > best) {
        best = score;
        side = a;
      }
    }
    return side;
  }

  const spot = new THREE.Vector3();
  const events = {
    gift(g: { x: number; d: number; lift: number; look: number }) {
      rider.stack(g.look);
      sound.gift();
      spot.set(g.x, run.course.ground(g.x, g.d) + g.lift + 0.7, -g.d);
      powder.sparkle(spot, -run.speed * 0.75);
      spot.project(camera);
      page.caught((spot.x * 0.5 + 0.5) * canvas.clientWidth, (0.5 - spot.y * 0.5) * canvas.clientHeight);
    },
    brush(tree: Obstacle) {
      sound.brush();
      hill.shake(tree, 1);
      const y = run.course.ground(tree.x, tree.d);
      for (const high of [1.6, 3.2]) powder.puff(spot.set(tree.x, y + high * tree.size, -tree.d), 22, 1.6, tree.size * 1.1);
    },
    land(seconds: number) {
      const force = clamp(seconds / 1.2, 0.2, 1);
      sound.land(force);
      rider.bump(force);
      if (!still) shake = Math.max(shake, force * 0.16);
      powder.puff(spot.set(run.x, run.y + 0.1, -run.d), Math.round(20 + force * 50), 1.6 + force * 2.6, 0.7);
    },
    crash(into: Obstacle) {
      hit = into.kind;
      falling = true;
      pace = 0.16;
      if (!still) shake = 0.34;
      sound.hush();
      sound.crash();
      hill.shake(into, 2.6);
      const goal = rider.spill(run, into);
      gaze = openSide(goal.x, goal.d);
      page.tick(run.score, run.gifts, 0);
      const y = run.course.ground(into.x, into.d);
      powder.puff(spot.set(run.x, run.y + 0.5, -run.d), 170, 5, 0.6);
      if (into.kind === "fir") {
        for (const high of [2, 3.6, 5.2]) powder.puff(spot.set(into.x, y + high * into.size, -into.d), 50, 2, into.size * 1.2);
      }
    },
  };

  const seed = () => Math.floor(Math.random() * 1e9);
  let run = new Run(new Course(seed()), events);
  hill.reset(run.course);
  rider.reset();

  const follow = { yaw: 0, x: 0, y: run.y };
  const eye = new THREE.Vector3();
  const look = new THREE.Vector3();
  const from = new THREE.Vector3();
  const to = new THREE.Vector3();
  const lying = new THREE.Vector3();

  function aim(dt: number) {
    const ease = (rate: number) => 1 - Math.exp(-dt * rate);
    const { course } = run;
    const tall = camera.aspect < 1;
    const quick = clamp((run.speed - 13) / 22, 0, 1);

    // Ride behind and above, swinging a little less than the sled does
    const fall = Math.atan(course.heading(run.d));
    follow.yaw += (mix(fall, run.yaw, 0.3) - follow.yaw) * ease(3.4);
    follow.x += (run.x - follow.x) * ease(10);
    follow.y += (mix(course.ground(run.x, run.d), run.y, 0.6) - follow.y) * ease(12);
    const sin = Math.sin(follow.yaw);
    const cos = Math.cos(follow.yaw);
    const back = tall ? 7.2 : 6.3;
    eye.set(follow.x - sin * back, follow.y + (tall ? 4.7 : 4.2), -run.d + cos * back);
    look.set(follow.x + sin * 11, follow.y - (tall ? 2.5 : 2), -run.d - cos * 11);
    let fov = (tall ? 70 : 55) + (still ? 0 : quick * 11);

    // Before the start: low beside the sled, looking out over the valley
    if (intro > 0) {
      const k = smooth(intro, 0, 1);
      const aside = 1.75 * clamp(camera.aspect / 1.6, 0.22, 1);
      from.set(-aside + (still ? 0 : Math.sin(time * 0.35) * 0.16), run.y + 1.75, -run.d + (tall ? 5.6 : 4.7));
      to.set(-aside * 0.35, run.y + (tall ? 0.85 : 1.9), -run.d - 14);
      eye.lerp(from, k);
      look.lerp(to, k);
      fov = mix(fov, tall ? 62 : 48, k);
    }

    // After a crash: over to the rider, leaving room for the result above or to the left
    if (outro > 0) {
      const k = smooth(outro, 0, 1);
      rider.where(lying);
      const turn = gaze + (still ? 0 : Math.sin(time * 0.22) * 0.3);
      from.set(lying.x + Math.sin(turn) * apart(), 0, lying.z + Math.cos(turn) * apart());
      from.y = Math.max(lying.y + 3.9, course.ground(from.x, -from.z) + 1.4);
      const aside = tall ? 0 : 1.55;
      to.set(lying.x - Math.cos(turn) * aside, lying.y + (tall ? 1.8 : 0.55), lying.z + Math.sin(turn) * aside);
      eye.lerp(from, k);
      look.lerp(to, k);
      fov = mix(fov, tall ? 56 : 46, k);
    }

    eye.y = Math.max(eye.y, course.surface(eye.x, -eye.z) + 0.9);
    shake *= Math.exp(-dt * 7);
    eye.y += Math.sin(time * 61) * shake;
    eye.x += Math.sin(time * 47) * shake * 0.5;
    camera.position.copy(eye);
    camera.lookAt(look);
    if (!still) camera.rotateZ(-(run.yaw - fall) * 0.07 * (1 - intro) * (1 - outro));
    if (Math.abs(camera.fov - fov) > 0.01) {
      camera.fov = fov;
      camera.updateProjectionMatrix();
    }
    camera.updateMatrixWorld();
    lens.uScale.value = lens.uView.value.y / (2 * Math.tan(THREE.MathUtils.degToRad(fov / 2)));
  }

  // The shadow area moves in whole shadow pixels, which keeps edges from crawling
  const right = new THREE.Vector3(0, 1, 0).cross(SUN).normalize();
  const up = SUN.clone().cross(right);
  function lightSled() {
    const pixel = (SHADOW.across * 2) / sun.shadow.mapSize.x;
    spot.set(follow.x + Math.sin(follow.yaw) * 44, run.y - 13, -run.d - Math.cos(follow.yaw) * 44);
    const a = Math.round(spot.dot(right) / pixel) * pixel;
    const b = Math.round(spot.dot(up) / pixel) * pixel;
    const c = spot.dot(SUN);
    sun.target.position.set(0, 0, 0).addScaledVector(right, a).addScaledVector(up, b).addScaledVector(SUN, c);
    sun.position.copy(sun.target.position).addScaledVector(SUN, 130);
  }

  function spray(dt: number) {
    if (run.flying || run.over || run.speed < 3) return;
    const lean = run.yaw - Math.atan(run.course.heading(run.d));
    const out = -Math.sign(lean);
    const amount = (10 + run.carve ** 1.5 * 430) * (run.speed / 24) * dt;
    const sin = Math.sin(run.yaw);
    const cos = Math.cos(run.yaw);
    for (let i = Math.random(); i < amount; i++) {
      const along = 0.3 - Math.random() * 1.1;
      const across = out * 0.3 * (Math.random() < 0.8 ? 1 : -1);
      spot.set(run.x + sin * along + cos * across, run.y + 0.05, -(run.d + cos * along - sin * across));
      const fling = run.carve * (1.5 + Math.random() * 4.5) * out;
      const drift = run.speed * (0.25 + Math.random() * 0.35);
      const mist = Math.random() < 0.3;
      powder.toss(
        spot, cos * fling + sin * drift, 0.7 + run.carve * (1 + Math.random() * 3.6), -cos * drift + sin * fling,
        mist ? 0.35 + run.carve * 0.8 : 0.05 + Math.random() * 0.16, 0.35 + Math.random() * 0.5, mist ? 1.2 : 9,
      );
    }
  }

  const resize = () => {
    const w = Math.max(1, stage.clientWidth);
    const h = Math.max(1, stage.clientHeight);
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    lens.uView.value.set(w * ratio, h * ratio);
  };
  let ratio = Math.min(window.devicePixelRatio, 2);
  const observer = new ResizeObserver(resize);
  observer.observe(stage);
  resize();

  function set(next: Phase, result?: Result) {
    phase = next;
    page.phase(next, result);
  }

  function finish() {
    falling = false;
    const { score } = run;
    const record = score > best;
    if (record) saveBest((best = score));
    set("over", { score, metres: Math.floor(run.d), gifts: run.gifts, best, record, hit });
  }

  function start() {
    sound.wake();
    if (!fresh) {
      run = new Run(new Course(seed()), events);
      hill.reset(run.course);
      rider.reset();
      rider.show();
      tracks.reset();
      Object.assign(follow, { yaw: 0, x: 0, y: run.y });
      intro = outro = shake = 0;
      sunk = pace = 1;
      falling = false;
      aim(1);
      snowfall.jump(camera);
    }
    fresh = false;
    page.tick(0, 0, 0);
    set("running");
  }
  function pause() {
    if (phase !== "running" || falling) return;
    sound.hush();
    steering.clear();
    set("paused");
  }
  function resume() {
    if (phase === "paused") set("running");
  }

  const onKey = (e: KeyboardEvent) => {
    if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
    // A focused button already answers to Enter and Space
    const go = (e.code === "Enter" || e.code === "Space") && !(e.target instanceof HTMLButtonElement);
    if (e.code === "KeyR" && phase !== "ready") start();
    else if (e.code === "Escape" || e.code === "KeyP") (phase === "paused" ? resume : pause)();
    else if (phase === "ready" && (go || e.code === "ArrowLeft" || e.code === "ArrowRight")) start();
    else if (go && phase === "over") start();
    else if (go && phase === "paused") resume();
  };
  const onHide = () => document.hidden && pause();
  window.addEventListener("keydown", onKey);
  document.addEventListener("visibilitychange", onHide);

  let last = performance.now();
  let frames = 0;
  let spent = 0;
  renderer.setAnimationLoop(() => {
    const now = performance.now();
    const real = (now - last) / 1000;
    last = now;

    // Trade resolution for smoothness on slower graphics hardware
    if (real < 0.25) {
      frames++;
      spent += real;
    }
    if (frames === 45) {
      if (spent / frames > 1 / 46 && ratio > 0.7) {
        ratio = Math.max(0.7, ratio * 0.84);
        resize();
      }
      frames = spent = 0;
    }

    pace = Math.min(1, pace + real * 1.9);
    const dt = phase === "paused" ? 0 : Math.min(real, 0.05) * pace;
    time += dt;
    if (phase === "running") {
      intro = Math.max(0, intro - dt / 1.5);
      sunk = Math.min(1, sunk + dt / 1.6);
      if (!run.over) {
        const steps = Math.ceil(dt * 90);
        const steer = steering.read();
        for (let i = 0; i < steps && !run.over; i++) run.step(dt / steps, steer);
        page.tick(run.score, run.gifts, run.speed * 3.6);
        if (!run.over) sound.glide(run.speed, run.carve, run.flying);
      }
    }
    if (run.over) {
      rider.tumble(run, dt, time, (at, who) => powder.puff(at, who ? 60 : 6, who ? 2.6 : 1.1, who ? 0.6 : 0.2));
      outro = Math.min(1, outro + dt / 1.7);
      if (falling && rider.landed) finish();
    } else {
      rider.ride(run, dt, time);
      tracks.update(run);
    }
    spray(dt);
    hill.update(run.course, run.d, time, dt);
    powder.update(dt);
    aim(dt);
    lightSled();
    snowfall.update(camera, time, dt);
    backdrop.update(camera, time, sunk, still);
    renderer.render(scene, camera);
  });

  return {
    start,
    resume,
    setSound: (on) => sound.set(on),
    dispose() {
      renderer.setAnimationLoop(null);
      observer.disconnect();
      steering.dispose();
      sound.dispose();
      backdrop.dispose();
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("visibilitychange", onHide);
      const seen = new Set<{ dispose(): void }>();
      scene.traverse((o) => {
        if (o instanceof THREE.InstancedMesh || o instanceof THREE.DirectionalLight) o.dispose();
        if (o instanceof THREE.Mesh || o instanceof THREE.Points) {
          seen.add(o.geometry);
          seen.add(o.material as THREE.Material);
        }
      });
      seen.forEach((s) => s.dispose());
      clouds.dispose();
      renderer.dispose();
      canvas.remove();
    },
  };
}
