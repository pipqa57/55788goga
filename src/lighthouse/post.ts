import * as THREE from "three";
import { FullScreenQuad, Pass } from "three/examples/jsm/postprocessing/Pass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";
import { WORLD } from "./glsl";
import type { World } from "./world";

const QUAD = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

/** Adds the light that hangs in damp air: the beam and a halo around the lamp. */
export class BeamPass extends Pass {
  private readonly camera: THREE.PerspectiveCamera;
  private readonly material: THREE.ShaderMaterial;
  private readonly quad: FullScreenQuad;

  constructor(world: World, camera: THREE.PerspectiveCamera, glare: number) {
    super();
    this.camera = camera;
    this.material = new THREE.ShaderMaterial({
      uniforms: {
        ...world,
        uGlare: { value: glare },
        uEye: { value: new THREE.Vector3() },
        uUnproject: { value: new THREE.Matrix4() },
        tDiffuse: { value: null },
        tDepth: { value: null },
      },
      depthTest: false,
      depthWrite: false,
      vertexShader: QUAD,
      fragmentShader: /* glsl */ `
        ${WORLD}
        uniform sampler2D tDiffuse, tDepth;
        uniform mat4 uUnproject;
        uniform vec3 uEye;
        uniform float uGlare;
        varying vec2 vUv;
        const int STEPS = 14;

        float jitter(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }

        void main() {
          vec3 c = texture2D(tDiffuse, vUv).rgb;
          if (uPower > 0.001) {
            vec4 q = uUnproject * vec4(vec3(vUv, texture2D(tDepth, vUv).x) * 2.0 - 1.0, 1.0);
            vec3 ray = q.xyz / q.w - uEye;
            float far = length(ray);
            vec3 v = ray / far;
            vec3 w = uEye - uLamp;

            // Sample only the stretch of the view ray that passes through the beam
            float b = dot(v, uBeam), d = dot(v, w), e = dot(uBeam, w);
            float den = max(1.0 - b * b, 0.0015);
            float s = max(e + b * (b * e - d) / den, 0.0);
            float t = dot(uBeam * s - w, v);
            float reach = min(2.4 * (BEAM_RADIUS + s * BEAM_SPREAD) / sqrt(den), 90.0);
            float from = max(t - reach, 0.0);
            float to = min(t + reach, far);
            if (to > from) {
              float stride = (to - from) / float(STEPS);
              float x = from + stride * jitter(gl_FragCoord.xy);
              float sum = 0.0;
              for (int i = 0; i < STEPS; i++) {
                vec3 p = w + v * x;
                float along = dot(p, uBeam);
                if (along > 0.0) {
                  float r = BEAM_RADIUS + along * BEAM_SPREAD;
                  float mist = texture2D(tNoise, (p.xz + p.y * 0.8) * 0.017 - WIND * uTime * 0.014).r;
                  float off = (dot(p, p) - along * along) / (r * r);
                  sum += exp(-off * off) / pow(r, 1.9) * beamFalloff(along) * (0.72 + 0.56 * mist);
                }
                x += stride;
              }
              c += BEAMLIGHT * uPower * sum * stride * 0.2;
            }

            // Halo: light from a point, gathered along the whole ray
            float near = sqrt(max(dot(w, w) - d * d, 0.04));
            float halo = (atan((far + d) / near) - atan(d / near)) / near;
            c += LAMPLIGHT * uPower * halo * mix(0.010, 0.017, uStorm);

            // Glare as the lamp swings past the viewer
            float facing = pow(max(dot(uBeam, normalize(w)), 0.0), 46.0);
            float off = near / length(w);
            if (d < 0.0) c += LAMPLIGHT * uPower * uGlare * facing * (0.9 * exp(-off * 30.0) + 0.16 * exp(-off * 5.0));
          }
          gl_FragColor = vec4(c, 1.0);
        }`,
    });
    this.quad = new FullScreenQuad(this.material);
  }

  render(renderer: THREE.WebGLRenderer, writeBuffer: THREE.WebGLRenderTarget, readBuffer: THREE.WebGLRenderTarget) {
    const u = this.material.uniforms;
    u.tDiffuse.value = readBuffer.texture;
    u.tDepth.value = readBuffer.depthTexture;
    u.uEye.value.copy(this.camera.position);
    u.uUnproject.value.multiplyMatrices(this.camera.matrixWorld, this.camera.projectionMatrixInverse);
    renderer.setRenderTarget(this.renderToScreen ? null : writeBuffer);
    this.quad.render(renderer);
  }

  dispose() {
    this.material.dispose();
    this.quad.dispose();
  }
}

/** Slight vignette, and fine grain that hides banding in the dark gradients. */
export function createFinish(world: World) {
  return new ShaderPass(new THREE.ShaderMaterial({
    uniforms: { tDiffuse: { value: null }, uTime: world.uTime },
    vertexShader: QUAD,
    fragmentShader: /* glsl */ `
      uniform sampler2D tDiffuse;
      uniform float uTime;
      varying vec2 vUv;
      float noise(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
      void main() {
        vec3 c = texture2D(tDiffuse, vUv).rgb;
        vec2 q = vUv - 0.5;
        c *= 1.0 - 0.55 * smoothstep(0.12, 0.62, dot(q, q));
        vec2 p = gl_FragCoord.xy + fract(uTime) * 61.0;
        c += (noise(p) + noise(p + 17.3) - 1.0) * 1.3 / 255.0;
        gl_FragColor = vec4(c, 1.0);
      }`,
  }));
}
