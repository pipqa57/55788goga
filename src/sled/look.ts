import * as THREE from "three";
import { num, rgb } from "../shared/glsl";
import { SIZE, layered, pack, slopes } from "../shared/noise";
import { seeded } from "../shared/random";

const { degToRad } = THREE.MathUtils;

/** Direction of the low sun: ahead of the sled, off to the left. */
export const SUN = new THREE.Vector3().setFromSphericalCoords(1, degToRad(71), degToRad(180 + 38));

/** Colours of the sled, the rider and the lettering in the sky. */
export const PAINT = {
  lacquer: "#c5352c", cream: "#fbefd9", wood: "#bd8448", steel: "#5c6472",
  coat: "#e9a62a", hat: "#1f6f78", trousers: "#2c3a5a", boots: "#5b3c2b", skin: "#f1c19b", hair: "#6f4428",
};

/** Colour of the winter air in any direction. The sky and the haze share it. */
export const AIR = /* glsl */ `
const vec3 SUN = vec3(${num(SUN.x)}, ${num(SUN.y)}, ${num(SUN.z)});
vec3 air(vec3 d) {
  float h = max(d.y, 0.0);
  float toward = 0.5 + 0.5 * dot(normalize(d.xz + 1e-5), normalize(SUN.xz));
  vec3 low = mix(${rgb("#c9d9e8")}, ${rgb("#fbe3c6")}, pow(toward, 9.0));
  vec3 c = mix(low, ${rgb("#a4c1d9")}, smoothstep(0.02, 0.27, h));
  c = mix(c, ${rgb("#5e8dbb")}, smoothstep(0.16, 0.8, h));
  float s = max(dot(d, SUN), 0.0);
  return c + ${rgb("#ffd08a")} * (pow(s, 6.0) * 0.15 + pow(s, 70.0) * 0.35);
}`;

/** Sun shadows melt away before the edge of the area they are drawn for. */
const LIGHTS = THREE.ShaderChunk.lights_fragment_begin.replace(
  "getShadow( directionalShadowMap[ i ], directionalLightShadow.shadowMapSize, directionalLightShadow.shadowIntensity,",
  "sunShadow( directionalShadowMap[ i ], directionalLightShadow.shadowMapSize, directionalLightShadow.shadowIntensity * (1.0 - smoothstep(72.0, 104.0, length(vRay))),",
);

/** An even blur in place of the built-in one, which leaves visible grain. */
const SHADOWS = /* glsl */ `
#include <shadowmap_pars_fragment>
#if defined( USE_SHADOWMAP ) && NUM_DIR_LIGHT_SHADOWS > 0
float sunShadow(sampler2DShadow map, vec2 size, float strength, float bias, float radius, vec4 at) {
  vec3 p = at.xyz / at.w;
  p.z += bias;
  if (min(p.x, p.y) < 0.0 || max(max(p.x, p.y), p.z) > 1.0) return 1.0;
  float sum = 0.0;
  for (int y = -1; y <= 1; y++) {
    for (int x = -1; x <= 1; x++) {
      float weight = (x == 0 ? 2.0 : 1.0) * (y == 0 ? 2.0 : 1.0);
      sum += weight * texture(map, vec3(p.xy + vec2(x, y) * radius / size, p.z));
    }
  }
  return mix(1.0, sum / 16.0, strength);
}
#endif`;

interface AirOptions {
  /** Distance by which most of an object is lost in haze. */
  reach?: number;
  /** Heights, relative to the camera, between which valley mist thins out. */
  mist?: [number, number];
  /** Dissolves whatever is about to touch the camera. */
  clear?: boolean;
  /** Further shader changes, with a name that is unique to them. */
  name?: string;
  edit?: (shader: THREE.WebGLProgramParametersWithUniforms) => void;
}

/** Makes a built-in material fade into the air with distance. */
export function inAir<M extends THREE.Material>(material: M, options: AirOptions = {}) {
  const { reach = 165, mist, clear = false, name = "", edit } = options;
  material.onBeforeCompile = (s) => {
    s.vertexShader = s.vertexShader
      .replace("#include <fog_pars_vertex>", "varying vec3 vRay;")
      .replace("#include <fog_vertex>", "vRay = (vec4(mvPosition.xyz, 0.0) * viewMatrix).xyz;");
    s.fragmentShader = s.fragmentShader
      .replace("#include <fog_pars_fragment>", `varying vec3 vRay;\n${AIR}`)
      .replace("#include <shadowmap_pars_fragment>", SHADOWS)
      .replace("#include <lights_fragment_begin>", LIGHTS)
      .replace("#include <fog_fragment>", "")
      .replace("#include <tonemapping_fragment>", /* glsl */ `
        float veil = 1.0 - exp(-dot(vRay, vRay) / ${num(reach * reach)});
        ${mist ? `
        float swell = 15.0 * sin(vRay.x * 0.013) + 8.0 * sin(vRay.x * 0.037 + vRay.z * 0.01);
        veil = max(veil, 1.0 - smoothstep(${num(mist[0])}, ${num(mist[1])}, vRay.y + swell));` : ""}
        gl_FragColor.rgb = mix(gl_FragColor.rgb, air(normalize(vRay)), veil);
        #include <tonemapping_fragment>`);
    if (clear) {
      s.fragmentShader = s.fragmentShader.replace("#include <clipping_planes_fragment>", /* glsl */ `
        float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
        if (grain > smoothstep(1.8, 5.6, length(vRay))) discard;`);
    }
    edit?.(s);
  };
  material.customProgramCacheKey = () => [reach, mist, clear, name].join("|");
  return material;
}

/** Matte paint, coloured per vertex. */
export const matte = (options?: AirOptions) =>
  inAir(new THREE.MeshLambertMaterial({ vertexColors: true, dithering: true }), options);

/** Soft lumps in red, their slope in green and blue, fine grit in alpha. Tiles. */
export function snowTexture() {
  const rnd = seeded(21);
  const lumps = layered(rnd, 5, 5, 0.55);
  return pack([lumps, ...slopes(lumps), new Float32Array(SIZE * SIZE).map(() => rnd())]);
}

/** Wind-packed snow with a little glitter. Texture coordinates repeat every 8 metres. */
export const snow = (texture: THREE.Texture) => matte({
  name: "snow",
  edit: (s) => {
    s.uniforms.tSnow = { value: texture };
    s.vertexShader = s.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec2 vSpot;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvSpot = uv;");
    s.fragmentShader = s.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform sampler2D tSnow;\nvarying vec2 vSpot;")
      .replace("#include <color_fragment>", /* glsl */ `#include <color_fragment>
        vec4 fine = texture2D(tSnow, vSpot);
        vec4 broad = texture2D(tSnow, vSpot / 3.0 + 0.37);
        diffuseColor.rgb *= 0.9 + 0.1 * fine.r + 0.06 * broad.r;`)
      .replace("#include <normal_fragment_maps>", /* glsl */ `
        vec2 tilt = fine.gb * 0.13 + broad.gb * 0.12;
        normal = normalize(normal + mat3(viewMatrix) * vec3(-tilt.x, 0.0, tilt.y));`)
      .replace("#include <opaque_fragment>", /* glsl */ `
        vec3 toEye = normalize(vRay);
        float glint = smoothstep(0.93, 1.0, texture2D(tSnow, vSpot * 1.7).a)
          * smoothstep(0.62, 1.0, texture2D(tSnow, vSpot * 1.1 + toEye.xy * 0.8).a);
        outgoingLight += reflectedLight.directDiffuse * glint * 2.2 * (1.0 - smoothstep(9.0, 34.0, length(vRay)));
        #include <opaque_fragment>`);
  },
});
