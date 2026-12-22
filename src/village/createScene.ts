import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { FOG, createAtmosphere } from "./atmosphere";
import { createFireworks } from "./fireworks";
import { HOUSES } from "./layout";
import { createTerrain, groundHeight } from "./terrain";
import { createTree } from "./tree";
import { smooth } from "../shared/three-utils";
import { createVillage } from "./village";

export interface SceneApi {
  /** Light the garlands (if dark) and launch fireworks. */
  celebrate(): void;
  lightsOff(): void;
  dispose(): void;
}

export function createScene(container: HTMLElement, onLit: (lit: boolean) => void): SceneApi {
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: "high-performance" });
  const pixelRatio = Math.min(window.devicePixelRatio, 1.75);
  renderer.setPixelRatio(pixelRatio);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  // Everything that casts a shadow is static, so the map is drawn once
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  const canvas = renderer.domElement;
  canvas.style.cssText = "display:block;width:100%;height:100%;touch-action:none;cursor:grab";
  canvas.setAttribute("aria-hidden", "true");
  container.appendChild(canvas);

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(FOG, 0.0115);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  const env = pmrem.fromScene(room, 0.04);
  scene.environment = env.texture;
  scene.environmentIntensity = 0.12;
  room.dispose();
  pmrem.dispose();

  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 700);
  camera.position.set(5, 7, 26.5);
  const controls = new OrbitControls(camera, canvas);
  controls.target.set(0, 5.6, 0);
  controls.enableDamping = true;
  controls.dampingFactor = 0.05;
  controls.enablePan = false;
  controls.minDistance = 10;
  controls.maxDistance = 33;
  controls.minPolarAngle = 0.5;
  controls.maxPolarAngle = 1.62;
  controls.rotateSpeed = 0.6;
  controls.autoRotate = !calm;

  const village = createVillage();
  const tree = createTree();
  const fireworks = createFireworks(pixelRatio);
  const air = createAtmosphere(village.chimneys);
  scene.add(createTerrain(), village.group, tree.group, fireworks.group, air.group);

  const target = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
  const composer = new EffectComposer(renderer, target);
  const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.42, 0.45, 1.15);
  const output = new OutputPass();
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(bloom);
  composer.addPass(output);

  const resize = () => {
    const w = Math.max(1, container.clientWidth);
    const h = Math.max(1, container.clientHeight);
    camera.aspect = w / h;
    camera.fov = w < h ? 62 : 45;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    composer.setPixelRatio(pixelRatio);
    composer.setSize(w, h);
    fireworks.resize(h * pixelRatio, camera.fov);
    air.scale.value = (h * pixelRatio) / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
  };
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();

  let lit = false;
  let hovered = false;
  const celebrate = () => {
    if (lit) fireworks.show(5, 0, 0.35);
    else {
      lit = true;
      onLit(true);
      fireworks.show(1, 0.15, 0);
      fireworks.show(16, 1.9, 0.55);
    }
  };
  const lightsOff = () => {
    lit = false;
    fireworks.cancel();
    onLit(false);
  };

  // A click is a press that barely moves; anything longer is an orbit drag
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const overTree = (e: PointerEvent) => {
    const r = canvas.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    return ray.intersectObject(tree.hit).length > 0;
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
    hovered = e.pointerType === "mouse" && !press && overTree(e);
    canvas.style.cursor = press?.moved ? "grabbing" : hovered ? "pointer" : "grab";
  };
  const onUp = (e: PointerEvent) => {
    if (press?.id !== e.pointerId) return;
    if (!press.moved && overTree(e)) celebrate();
    press = null;
  };
  const onCancel = () => {
    press = null;
    hovered = false;
  };
  const onWheel = () => (controls.autoRotate = false);
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onCancel);
  canvas.addEventListener("pointerleave", onCancel);
  canvas.addEventListener("wheel", onWheel, { passive: true });

  const roofs = HOUSES.map((h) => ({
    x: Math.sin(h.angle) * h.r,
    z: Math.cos(h.angle) * h.r,
    top: h.church ? 14 : 8.2,
  }));
  /** Lift the camera over snowbanks and rooftops instead of clipping through. */
  const keepClear = () => {
    const { x, z } = camera.position;
    let min = groundHeight(x, z) + 1.4;
    for (const r of roofs) {
      const d = Math.hypot(x - r.x, z - r.z);
      min = Math.max(min, r.top * (1 - smooth(d, 3.6, 6.5)));
    }
    if (camera.position.y < min) {
      camera.position.y = min;
      camera.lookAt(controls.target);
    }
  };

  let last = performance.now();
  let t = 0;
  renderer.setAnimationLoop(() => {
    const now = performance.now();
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    t += dt;
    controls.autoRotateSpeed = Math.cos(t * 0.12) * 0.35;
    controls.update(dt);
    keepClear();
    air.time.value = t;
    village.update(calm ? t * 0.4 : t);
    tree.update(t, dt, lit, hovered, calm);
    fireworks.update(dt, camera, calm);
    composer.render(dt);
  });

  return {
    celebrate,
    lightsOff,
    dispose() {
      renderer.setAnimationLoop(null);
      observer.disconnect();
      controls.dispose();
      scene.traverse((obj) => {
        if (obj instanceof THREE.InstancedMesh) obj.dispose();
        if (obj instanceof THREE.Mesh || obj instanceof THREE.Points) {
          obj.geometry.dispose();
          const m = obj.material as THREE.MeshStandardMaterial;
          m.map?.dispose();
          m.bumpMap?.dispose();
          m.dispose();
        }
        if (obj instanceof THREE.DirectionalLight) obj.dispose();
      });
      env.dispose();
      bloom.dispose();
      output.dispose();
      composer.dispose();
      renderer.dispose();
      canvas.remove();
    },
  };
}
