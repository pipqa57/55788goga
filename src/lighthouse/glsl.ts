import { num, rgb } from "../shared/glsl";
import { NIGHT, WIND } from "./world";

export { num, rgb };

/**
 * Shared by the sky, sea, rain and light beam, so that reflections and fog
 * always match what is overhead.
 */
export const WORLD = /* glsl */ `
uniform float uTime, uStorm, uPower, uReach, uFlash;
uniform vec3 uLamp, uBeam, uMoon, uFlashDir;
uniform sampler2D tNoise;

const vec3 MOONLIGHT = ${rgb("#cfe0e6")};
const vec3 LAMPLIGHT = ${rgb("#ffdca0")};
const vec3 BEAMLIGHT = ${rgb("#ffebc8")};
const vec3 FLASHLIGHT = ${rgb("#b9cfe0")};
const vec2 WIND = vec2(${num(WIND.x)}, ${num(WIND.y)});
const float BEAM_RADIUS = 0.42;
const float BEAM_SPREAD = 0.034;
const float BEAM_FADE = 150.0;

// Open sky without clouds. Also the colour that distance fades to.
vec3 air(vec3 d) {
  float h = max(d.y, 0.0);
  vec3 low = mix(${rgb(NIGHT.calm.low)}, ${rgb(NIGHT.storm.low)}, uStorm);
  vec3 high = mix(${rgb(NIGHT.calm.high)}, ${rgb(NIGHT.storm.high)}, uStorm);
  vec3 c = mix(high, low, exp(-h * mix(5.5, 3.2, uStorm)));
  float m = max(dot(d, uMoon), 0.0);
  c += MOONLIGHT * (pow(m, 6.0) * 0.045 + pow(m, 48.0) * 0.11) * mix(1.0, 0.6, uStorm);
  float f = max(dot(d, uFlashDir), 0.0);
  c += FLASHLIGHT * uFlash * (0.06 + 0.35 * pow(f, 7.0));
  return c;
}

float beamFalloff(float s) {
  return exp(-s / BEAM_FADE) * (1.0 - smoothstep(uReach * 0.7, uReach + 0.01, s));
}

// Brightness of the beam along a ray, from where the two lines pass closest.
float beamGlow(vec3 o, vec3 v, float blur) {
  vec3 w = o - uLamp;
  float b = dot(v, uBeam);
  float d = dot(v, w);
  float e = dot(uBeam, w);
  float den = max(1.0 - b * b, 0.01);
  float t = max((b * e - d) / den, 0.0);
  float s = max(dot(w + v * t, uBeam), 0.0);
  vec3 q = w + v * t - uBeam * s;
  float r = (BEAM_RADIUS + s * BEAM_SPREAD) * blur;
  return exp(-dot(q, q) / (r * r)) / (r * sqrt(den)) * beamFalloff(s);
}

// Light reaching a point from the soft outer part of the beam.
float beamSpot(vec3 p) {
  vec3 w = p - uLamp;
  float s = dot(w, uBeam);
  float r = (BEAM_RADIUS + max(s, 0.0) * BEAM_SPREAD) * 3.4;
  return smoothstep(0.0, 6.0, s) * exp(-(dot(w, w) - s * s) / (r * r)) * beamFalloff(s);
}
`;
