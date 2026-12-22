import * as THREE from "three";

export const FOG = "#38426f";

function createSky() {
  const mesh = new THREE.Mesh(
    new THREE.SphereGeometry(300, 48, 32),
    new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      uniforms: {
        uTime: { value: 0 },
        uHorizon: { value: new THREE.Color("#75608f") },
        uMid: { value: new THREE.Color("#263768") },
        uTop: { value: new THREE.Color("#0b1333") },
        uMoon: { value: new THREE.Vector3(-0.7, 0.29, -0.76).normalize() },
      },
      vertexShader: `varying vec3 vD; void main(){ vD = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }`,
      fragmentShader: `
        varying vec3 vD; uniform float uTime; uniform vec3 uHorizon, uMid, uTop, uMoon;
        float hash(vec3 p){ p = fract(p*.3183099+.1); p *= 17.; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
        void main(){
          vec3 d = normalize(vD);
          vec3 c = mix(uHorizon, uMid, smoothstep(.02,.24,d.y));
          c = mix(c, uTop, smoothstep(.16,.6,d.y));
          vec3 g = d*130.; vec3 id = floor(g); float h = hash(id);
          float s = step(.988,h) * smoothstep(.42,.0,length(fract(g)-.5));
          c += s * smoothstep(.12,.4,d.y) * (.7+.5*sin(uTime*1.3+h*900.)) * vec3(.9,.95,1.1);
          float m = distance(d,uMoon);
          c += vec3(1.15,1.08,.95) * smoothstep(.033,.030,m) * (.85+.15*sin(d.x*90.)*sin(d.y*110.));
          c += vec3(.35,.38,.5) * exp(-m*9.) * .3;
          gl_FragColor = vec4(c,1.);
        }`,
    }),
  );
  return mesh;
}

function createSnow(scale: { value: number }, time: { value: number }) {
  const N = 4200;
  const p = new Float32Array(N * 3);
  const s = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    p.set([Math.random() * 70, Math.random() * 32, Math.random() * 70], i * 3);
    s[i] = Math.random();
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(p, 3));
  geo.setAttribute("seed", new THREE.BufferAttribute(s, 1));
  const pts = new THREE.Points(
    geo,
    new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, uniforms: { uTime: time, uScale: scale },
      vertexShader: `
        attribute float seed; uniform float uTime, uScale; varying float vA;
        void main(){
          vec3 q = position;
          q.y = mod(q.y - uTime*(.65+seed*.7), 32.);
          q.x += uTime*.25 + sin(uTime*(.4+seed*.5)+seed*40.)*.7;
          q.z += cos(uTime*(.35+seed*.4)+seed*70.)*.6;
          q.xz = mod(q.xz, 70.) - 35.;
          vec4 mv = viewMatrix * vec4(q,1.);
          gl_PointSize = clamp((.06+seed*.07)*uScale/-mv.z, 1., 22.);
          vA = smoothstep(1.,5.,-mv.z) * .7;
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: `varying float vA; void main(){ float d = length(gl_PointCoord-.5)*2.; gl_FragColor = vec4(vec3(.85,.9,1.), vA*smoothstep(1.,.2,d)); }`,
    }),
  );
  pts.frustumCulled = false;
  return pts;
}

function createSmoke(origins: THREE.Vector3[], scale: { value: number }, time: { value: number }) {
  const PER = 22;
  const p: number[] = [];
  const s: number[] = [];
  origins.forEach((o, k) => {
    for (let i = 0; i < PER; i++) {
      p.push(o.x, o.y, o.z);
      s.push(i / PER + k * 0.137);
    }
  });
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(p, 3));
  geo.setAttribute("seed", new THREE.Float32BufferAttribute(s, 1));
  const pts = new THREE.Points(
    geo,
    new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, uniforms: { uTime: time, uScale: scale },
      vertexShader: `
        attribute float seed; uniform float uTime, uScale; varying float vA;
        void main(){
          float l = fract(seed + uTime*.085);
          vec3 q = position;
          q.y += l*4.6;
          q.x += l*l*1.7 + sin(seed*30.+uTime*.6)*.22*l;
          q.z += cos(seed*50.+uTime*.5)*.22*l;
          vec4 mv = viewMatrix * vec4(q,1.);
          gl_PointSize = (.45+l*1.9)*uScale/-mv.z;
          vA = smoothstep(0.,.1,l)*pow(1.-l,1.6)*.2;
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: `varying float vA; void main(){ float d = length(gl_PointCoord-.5)*2.; gl_FragColor = vec4(vec3(.5,.53,.68), vA*smoothstep(1.,0.,d)); }`,
    }),
  );
  pts.frustumCulled = false;
  return pts;
}

export function createAtmosphere(chimneys: THREE.Vector3[]) {
  const time = { value: 0 };
  const scale = { value: 800 };
  const group = new THREE.Group();
  const sky = createSky();
  sky.material.uniforms.uTime = time;
  group.add(sky, createSmoke(chimneys, scale, time), createSnow(scale, time));

  group.add(new THREE.HemisphereLight("#7f97e0", "#45466e", 0.72));
  const moon = new THREE.DirectionalLight("#a9bfff", 1.15);
  moon.position.set(-26, 30, -12);
  moon.castShadow = true;
  moon.shadow.mapSize.set(2048, 2048);
  moon.shadow.radius = 5;
  moon.shadow.normalBias = 0.06;
  moon.shadow.bias = -0.0004;
  Object.assign(moon.shadow.camera, { left: -34, right: 34, top: 34, bottom: -34, near: 1, far: 100 });
  group.add(moon);

  return { group, time, scale };
}
