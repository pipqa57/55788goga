import * as THREE from "three";
import { WORLD, rgb } from "./glsl";
import { NIGHT, type World } from "./world";

/** Sky dome: storm cloud that thins out to show the moon and stars. */
export function createSky(world: World) {
  const sky = new THREE.Mesh(
    new THREE.SphereGeometry(700, 32, 20),
    new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      uniforms: { ...world },
      vertexShader: /* glsl */ `
        varying vec3 vDir;
        void main() {
          vDir = position;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }`,
      fragmentShader: /* glsl */ `
        ${WORLD}
        varying vec3 vDir;

        float hash(vec3 p) {
          p = fract(p * 0.3183099 + 0.1) * 17.0;
          return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
        }

        float field(vec2 p) {
          p += (texture2D(tNoise, p * 0.6 + uTime * 0.0006).gr - 0.5) * 0.22;
          return texture2D(tNoise, p).r * 0.52
            + texture2D(tNoise, p * 2.3 + 0.31 - WIND * uTime * 0.0012).g * 0.27
            + texture2D(tNoise, p * 5.1 + 0.77).r * 0.14
            + texture2D(tNoise, p * 11.0 + 0.13).g * 0.07;
        }

        void main() {
          vec3 d = normalize(vDir);
          vec3 c = air(d);
          float m = max(dot(d, uMoon), 0.0);

          // Stars
          vec3 g = d * 210.0;
          float h = hash(floor(g));
          float star = step(0.991, h) * smoothstep(0.4, 0.0, length(fract(g) - 0.5));
          star *= 0.25 + 0.75 * fract(h * 913.0);
          star *= 0.78 + 0.22 * sin(uTime * 1.4 + h * 800.0);
          c += star * smoothstep(0.04, 0.35, d.y) * (1.0 - uStorm) * vec3(0.85, 0.95, 1.05);

          // Moon, with faint seas on its face
          vec3 right = normalize(cross(uMoon, vec3(0.0, 1.0, 0.0)));
          vec2 face = vec2(dot(d, right), dot(d, cross(right, uMoon))) / 0.027;
          float disc = 1.0 - smoothstep(0.95, 1.0, length(face));
          float seas = smoothstep(0.42, 0.66, texture2D(tNoise, face * 0.13 + 0.21).r);
          c += MOONLIGHT * disc * step(0.5, m) * (2.7 - 1.3 * seas) * (1.0 - smoothstep(0.35, 0.8, uStorm));

          // Clouds, lit from the side that faces the moon
          vec2 p = d.xz / (max(d.y, 0.0) + 0.14) * 0.11 - WIND * uTime * 0.0022;
          float n = field(p);
          float toward = n - field(p + normalize(uMoon.xz) * 0.022);
          float low = mix(0.52, 0.24, uStorm);
          float cover = smoothstep(low, low + mix(0.2, 0.26, uStorm), n);
          float thick = smoothstep(low, low + 0.5, n);
          float lit = clamp(0.42 + toward * 5.5, 0.0, 1.0) * (1.0 - thick * 0.6);
          vec3 cloud = mix(
            mix(${rgb(NIGHT.calm.cloud)}, ${rgb(NIGHT.storm.cloud)}, uStorm),
            mix(${rgb(NIGHT.calm.edge)}, ${rgb(NIGHT.storm.edge)}, uStorm), lit);
          cloud += MOONLIGHT * (pow(m, 26.0) * 0.5 + pow(m, 240.0) * 0.8) * (1.0 - thick * 0.75) * mix(1.0, 0.5, uStorm);
          float f = max(dot(d, uFlashDir), 0.0);
          cloud += FLASHLIGHT * uFlash * pow(f, 6.0) * (0.15 + 1.3 * lit);
          cover *= smoothstep(-0.02, 0.17, d.y);
          // Thin cloud never quite hides the moon once the storm has passed
          cover *= 1.0 - 0.72 * smoothstep(0.9992, 0.9997, m) * (1.0 - smoothstep(0.2, 0.7, uStorm));
          c = mix(c, cloud, cover * mix(0.94, 0.985, uStorm));

          gl_FragColor = vec4(c, 1.0);
        }`,
    }),
  );
  // Drawn after the solid objects, so hidden sky costs nothing
  sky.renderOrder = 1;
  sky.frustumCulled = false;
  return sky;
}
