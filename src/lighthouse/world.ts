import * as THREE from "three";
import { createNoise, createRelief, createRipples } from "./noise";

/** Flat ground under the lighthouse. The sea sits at height 0. */
export const PLATEAU = 4.6;
/** Masonry height, from the ground up to the gallery. */
export const TOWER = 12.4;
export const LAMP = new THREE.Vector3(0, PLATEAU + TOWER + 1.58, 0);

/** Direction the wind, rain and waves travel, as (x, z). */
export const WIND = new THREE.Vector2(0.94, 0.34).normalize();
export const MOON = new THREE.Vector3(-0.62, 0.3, -0.72).normalize();

/** Width of the band where rough water gives way to calm. */
export const CALM_EDGE = 46;
/** World units covered by the distance-to-rock texture. */
export const SHORE_SPAN = 72;

/** Night colours in both kinds of weather, shared by the sky, sea and fog. */
export const NIGHT = {
  storm: { low: "#46555a", high: "#11181c", cloud: "#1a2226", edge: "#66767a" },
  calm: { low: "#2a4a5c", high: "#050b18", cloud: "#131d29", edge: "#5f7689" },
};

/** Everything the shaders and the moving parts agree on. */
export function createWorld() {
  return {
    uTime: { value: 0 },
    /** Wave phase. Runs slower than time when motion is reduced. */
    uClock: { value: 0 },
    uSwell: { value: 1 },
    /** Overall weather, from 1 for storm to 0 for calm. */
    uStorm: { value: 1 },
    /** Radius of the calm water spreading out from the island. */
    uCalm: { value: -CALM_EDGE },
    /** Lamp brightness and length of the beam. */
    uPower: { value: 0 },
    uReach: { value: 0 },
    uBeam: { value: new THREE.Vector3(0, 0, 1) },
    uLamp: { value: LAMP },
    uMoon: { value: MOON },
    uFlash: { value: 0 },
    uFlashDir: { value: new THREE.Vector3(0, 0.3, -1).normalize() },
    /** Lanterns that glitter on the water: the boat and the cottage. */
    uBoat: { value: new THREE.Vector3(0, -50, 0) },
    uHome: { value: new THREE.Vector3(0, -50, 0) },
    tNoise: { value: createNoise() },
    tRipple: { value: createRipples() },
    tRelief: { value: createRelief() },
    tShore: { value: null as THREE.Texture | null },
  };
}

export type World = ReturnType<typeof createWorld>;
