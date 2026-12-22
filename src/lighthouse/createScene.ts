import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { createBoat } from "./boat";
import { createBuildings } from "./buildings";
import { createIsland } from "./island";
import { BeamPass, createFinish } from "./post";
import { createSea } from "./sea";
import { createSky } from "./sky";
import { createLightning, createRain, createSpray } from "./weather";
import { CALM_EDGE, NIGHT, createWorld } from "./world";

export interface SceneApi {
  /** Light the lamp, or put it out and let the storm return. */
  toggle(): void;
  dispose(): void;
}

const { clamp, degToRad, lerp } = THREE.MathUtils;

/** Seconds for one turn of the beam. */
const TURN = 10;
/** The beam points slightly below the horizon. */
const DIP = degToRad(5);
/** Lowest the camera may go, above the tallest crests. */
const FLOOR = 4.8;
/** Space kept between the camera and any rock. */
const CLEARANCE = 1.6;

export function createScene(container: HTMLElement, onChange: (lit: boolean) => void): SceneApi {
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: "high-performance" });
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  // The moon and the island never move, so the shadows are drawn once
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  const canvas = renderer.domElement;
  canvas.style.cssText =
    "display:block;width:100%;height:100%;touch-action:none;cursor:grab;opacity:0;transition:opacity 1.4s ease-out";
  canvas.setAttribute("aria-hidden", "true");
  container.appendChild(canvas);

  const world = createWorld();
  if (still) world.uSwell.value = 0.55;
  const scene = new THREE.Scene();

  // Reflections on wet rock and glass come from the same sky
  const sky = createSky(world);
  const skyOnly = new THREE.Scene().add(sky);
  const pmrem = new THREE.PMREMGenerator(renderer);
  world.uStorm.value = 0.6;
  const env = pmrem.fromScene(skyOnly, 0, 1, 1000);
  world.uStorm.value = 1;
  pmrem.dispose();
  scene.environment = env.texture;
  scene.environmentIntensity = 0.6;

  const island = createIsland(world);
  const buildings = createBuildings(world, island.distance);
  const boat = createBoat(world);
  /** Pixels covered by one unit at a distance of one unit. */
  const uScale = { value: 800 };
  const spray = createSpray(world, island.surf, uScale);
  const lightning = createLightning(world);
  scene.add(sky, createSea(world), island.group, buildings.group, boat.group, createRain(world, uScale), spray.points, lightning.light);

  const fog = new THREE.FogExp2(NIGHT.storm.low, 0.0085);
  scene.fog = fog;
  const ambient = new THREE.HemisphereLight("#93a9b0", "#232c2e", 1);
  const moon = new THREE.DirectionalLight("#c6dae6", 1);
  moon.position.set(-34, 30, -20);
  moon.castShadow = true;
  moon.shadow.mapSize.set(2048, 2048);
  moon.shadow.radius = 4;
  moon.shadow.normalBias = 0.05;
  moon.shadow.bias = -0.0004;
  Object.assign(moon.shadow.camera, { left: -24, right: 24, top: 24, bottom: -24, near: 1, far: 100 });
  // Faint light from the viewer's side keeps the shadowed faces readable
  const fill = new THREE.DirectionalLight("#7f97a3", 0.35);
  fill.position.set(18, 14, 26);
  scene.add(ambient, moon, fill);
  const weatherColors = [new THREE.Color(NIGHT.storm.low), new THREE.Color(NIGHT.calm.low)];

  const camera = new THREE.PerspectiveCamera(40, 1, 0.5, 900);
  const tall = container.clientWidth < container.clientHeight;
  const view = degToRad(tall ? 27 : 17);
  camera.position.set(Math.sin(view) * 42, 8.2, Math.cos(view) * 42);
  const controls = new OrbitControls(camera, canvas);
  controls.target.set(0, 9.3, 0);
  controls.enableDamping = true;
  controls.dampingFactor = 0.05;
  controls.enablePan = false;
  controls.minDistance = 17;
  controls.maxDistance = 64;
  controls.minPolarAngle = 0.55;
  controls.rotateSpeed = 0.55;
  controls.autoRotate = !still;

  const target = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
  target.depthTexture = new THREE.DepthTexture(1, 1);
  const composer = new EffectComposer(renderer, target);
  const passes = [
    new RenderPass(scene, camera),
    new BeamPass(world, camera, still ? 0.3 : 1),
    new UnrealBloomPass(new THREE.Vector2(1, 1), 0.38, 0.55, 1),
    new OutputPass(),
    createFinish(world),
  ];
  passes.forEach((p) => composer.addPass(p));

  let ratio = Math.min(window.devicePixelRatio, 1.75);
  const resize = () => {
    const w = Math.max(1, container.clientWidth);
    const h = Math.max(1, container.clientHeight);
    camera.aspect = w / h;
    camera.fov = w < h ? 58 : 40;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
    composer.setPixelRatio(ratio);
    composer.setSize(w, h);
    uScale.value = (h * ratio) / (2 * Math.tan(degToRad(camera.fov / 2)));
  };
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();

  let lit = false;
  let hovered = false;
  let power = 0;
  let hover = 0;
  /** 0 is full storm, 1 is calm. */
  let calm = 0;
  let angle = 0;
  const toggle = () => {
    lit = !lit;
    // Start out over the sea to the left, so the first sweep crosses the view
    if (lit && power === 0) angle = controls.getAzimuthalAngle() - degToRad(112);
    onChange(lit);
  };

  // A click is a press that barely moves; anything longer is an orbit drag
  const ray = new THREE.Raycaster();
  const point = new THREE.Vector2();
  const overTower = (e: PointerEvent) => {
    const r = canvas.getBoundingClientRect();
    point.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(point, camera);
    return ray.intersectObject(buildings.hit).length > 0;
  };
  let press: { id: number; x: number; y: number; moved: boolean } | null = null;
  const onDown = (e: PointerEvent) => {
    controls.autoRotate = false;
    if (!e.isPrimary) {
      if (press) press.moved = true;
      return;
    }
    if (e.button === 0) press = { id: e.pointerId, x: e.clientX, y: e.clientY, moved: false };
  };
  const onMove = (e: PointerEvent) => {
    if (press && e.pointerId === press.id && Math.hypot(e.clientX - press.x, e.clientY - press.y) > 7) {
      press.moved = true;
    }
    hovered = e.pointerType === "mouse" && !press?.moved && overTower(e);
    canvas.style.cursor = press?.moved ? "grabbing" : hovered ? "pointer" : "grab";
  };
  const onUp = (e: PointerEvent) => {
    if (press?.id !== e.pointerId) return;
    if (!press.moved && overTower(e)) toggle();
    press = null;
  };
  const onLeave = () => {
    press = null;
    hovered = false;
  };
  const onWheel = () => (controls.autoRotate = false);
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onLeave);
  canvas.addEventListener("pointerleave", onLeave);
  canvas.addEventListener("wheel", onWheel, { passive: true });

  function animate(dt: number) {
    power = clamp(power + (lit ? dt / 1.7 : -dt / 0.8), 0, 1);
    // The sea answers once the lamp has caught
    if (lit ? power > 0.6 : power < 0.6) calm = clamp(calm + (lit ? dt / 8 : -dt / 6), 0, 1);
    hover += ((hovered && !lit ? 1 : 0) - hover) * (1 - Math.exp(-dt * 7));
    world.uTime.value += dt;
    world.uClock.value += dt * (still ? 0.5 : 1);
    const t = world.uTime.value;

    // The lamp gutters once before it takes
    const catching = 1 - 0.55 * Math.exp(-(((power - 0.34) / 0.07) ** 2)) * (lit ? 1 : 0);
    const glow = power * power * (3 - 2 * power) * catching;
    world.uPower.value = glow;
    world.uReach.value = 230 * (1 - (1 - power) ** 3);
    angle += dt * ((Math.PI * 2) / TURN) * power * (still ? 0.5 : 1);
    world.uBeam.value.set(Math.sin(angle) * Math.cos(DIP), -Math.sin(DIP), Math.cos(angle) * Math.cos(DIP));

    // Calm spreads from the island to the horizon while the sky clears
    const ease = calm * calm * (3 - 2 * calm);
    world.uStorm.value = 1 - ease;
    world.uCalm.value = lerp(-CALM_EDGE, 430, calm ** 1.9);
    fog.color.lerpColors(weatherColors[0], weatherColors[1], ease);
    fog.density = lerp(0.0085, 0.0042, ease);
    moon.intensity = lerp(0.7, 1.9, ease);
    ambient.intensity = lerp(1.15, 0.85, ease);

    if (!still) lightning.update(dt);
    boat.update(dt);
    spray.update(dt);
    buildings.update(t, angle, glow, hover);
  }

  let last = performance.now();
  let frames = 0;
  let spent = 0;
  renderer.setAnimationLoop(() => {
    const now = performance.now();
    const real = (now - last) / 1000;
    last = now;
    const dt = Math.min(0.05, real);

    // Trade resolution for smoothness on slower graphics hardware
    if (real < 0.25) {
      frames++;
      spent += real;
    }
    if (frames === 50) {
      if (spent / frames > 1 / 40 && ratio > 0.75) {
        ratio = Math.max(0.75, ratio * 0.84);
        resize();
      }
      frames = spent = 0;
    }

    // Drift a few degrees either way, toward the moon first
    controls.autoRotateSpeed = Math.cos(world.uTime.value * 0.09) * -0.11;
    const d = camera.position.distanceTo(controls.target);
    controls.maxPolarAngle = Math.acos(clamp((FLOOR - controls.target.y) / d, -1, 1));
    controls.update(dt);
    // Rise over a rock in the way instead of passing through it
    const { x, z } = camera.position;
    for (let i = 0; i < 8; i++) {
      const gap = island.distance(x, camera.position.y, z);
      if (gap >= CLEARANCE) break;
      camera.position.y += Math.max(0.05, CLEARANCE - gap);
      camera.lookAt(controls.target);
    }
    sky.position.copy(camera.position);
    animate(dt);
    composer.render(dt);
    canvas.style.opacity = "1";
  });

  return {
    toggle,
    dispose() {
      renderer.setAnimationLoop(null);
      observer.disconnect();
      controls.dispose();
      scene.traverse((o) => {
        if (o instanceof THREE.Mesh || o instanceof THREE.Points) {
          o.geometry.dispose();
          const m = o.material as THREE.MeshStandardMaterial;
          m.map?.dispose();
          m.bumpMap?.dispose();
          m.dispose();
        }
        if (o instanceof THREE.DirectionalLight) o.dispose();
      });
      world.tNoise.value.dispose();
      world.tRipple.value.dispose();
      world.tRelief.value.dispose();
      world.tShore.value?.dispose();
      env.dispose();
      passes.forEach((p) => p.dispose());
      composer.dispose();
      renderer.dispose();
      canvas.remove();
    },
  };
}
