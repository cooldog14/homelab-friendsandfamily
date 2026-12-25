import * as THREE from 'three';
import { FontLoader } from '/drafts/01/vendor/FontLoader.js';
import { TextGeometry } from '/drafts/01/vendor/TextGeometry.js';

const canvas = document.getElementById('scene');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' });
renderer.setClearColor(0x000000, 1);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.1;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);
camera.position.set(0, 0.55, 7);
camera.lookAt(0, 0, 0);

function environment() {
  const c = document.createElement('canvas');
  c.width = 1024;
  c.height = 512;
  const ctx = c.getContext('2d');

  const sky = ctx.createLinearGradient(0, 0, 0, 512);
  sky.addColorStop(0, '#0d1116');
  sky.addColorStop(0.25, '#414b56');
  sky.addColorStop(0.42, '#aab3bc');
  sky.addColorStop(0.48, '#f4f8fb');
  sky.addColorStop(0.53, '#7f8a95');
  sky.addColorStop(0.68, '#2b3239');
  sky.addColorStop(1, '#030405');
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, 1024, 512);

  const key = ctx.createRadialGradient(260, 120, 0, 260, 120, 430);
  key.addColorStop(0, '#ffffff');
  key.addColorStop(0.12, '#f4f7fa');
  key.addColorStop(0.35, '#7b8692');
  key.addColorStop(0.68, '#242a31');
  key.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = key;
  ctx.fillRect(0, 0, 1024, 512);

  const rim = ctx.createRadialGradient(830, 170, 0, 830, 170, 250);
  rim.addColorStop(0, 'rgba(255,255,255,.75)');
  rim.addColorStop(0.35, 'rgba(160,178,198,.3)');
  rim.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = rim;
  ctx.fillRect(0, 0, 1024, 512);

  const tex = new THREE.CanvasTexture(c);
  tex.mapping = THREE.EquirectangularReflectionMapping;
  tex.colorSpace = THREE.SRGBColorSpace;

  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = pmrem.fromEquirectangular(tex).texture;
  tex.dispose();
  pmrem.dispose();
  return env;
}

scene.environment = environment();

const keyLight = new THREE.DirectionalLight(0xffffff, 3.2);
keyLight.position.set(-4, 7, 6);
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0xcfe0ff, 1.0);
fillLight.position.set(5, 1, 4);
scene.add(fillLight);

const sheen = new THREE.PointLight(0xffffff, 320, 40, 2);
sheen.position.set(-3, 4.5, 9);
scene.add(sheen);

function reflectionMap() {
  const c = document.createElement('canvas');
  c.width = 8;
  c.height = 512;
  const ctx = c.getContext('2d');
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0, '#fbfcfd');
  g.addColorStop(0.15, '#d5dbe2');
  g.addColorStop(0.31, '#ffffff');
  g.addColorStop(0.44, '#a2abb4');
  g.addColorStop(0.51, '#ffffff');
  g.addColorStop(0.6, '#c6cdd4');
  g.addColorStop(0.76, '#707a84');
  g.addColorStop(0.9, '#30363c');
  g.addColorStop(1, '#d8dee5');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 8, 512);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

const faceMap = reflectionMap();
const faceMaterial = new THREE.MeshPhysicalMaterial({
  map: faceMap,
  color: 0xffffff,
  metalness: 0.72,
  roughness: 0.2,
  clearcoat: 0.6,
  clearcoatRoughness: 0.08,
  envMapIntensity: 1.2,
});

const sideMaterial = new THREE.MeshPhysicalMaterial({
  color: 0x8e98a2,
  metalness: 0.9,
  roughness: 0.28,
  envMapIntensity: 1.25,
});

const spinner = new THREE.Group();
const pivot = new THREE.Group();
pivot.rotation.x = -0.06;
pivot.add(spinner);
scene.add(pivot);

const loader = new FontLoader();
loader.load('/drafts/01/vendor/helvetiker_bold.typeface.json', (font) => {
  const geometry = new TextGeometry('MALICE', {
    font,
    size: 1.45,
    depth: 0.36,
    curveSegments: 24,
    bevelEnabled: false,
  });
  geometry.computeBoundingBox();
  const box = geometry.boundingBox;
  const uv = geometry.attributes.uv;
  const pos = geometry.attributes.position;
  const spanX = box.max.x - box.min.x;
  const spanY = box.max.y - box.min.y;
  for (let i = 0; i < uv.count; i++) {
    uv.setXY(i, (pos.getX(i) - box.min.x) / spanX, (pos.getY(i) - box.min.y) / spanY);
  }
  uv.needsUpdate = true;
  geometry.translate(
    -(box.max.x + box.min.x) / 2,
    -(box.max.y + box.min.y) / 2,
    -(box.max.z + box.min.z) / 2,
  );
  spinner.add(new THREE.Mesh(geometry, [faceMaterial, sideMaterial]));

  const start = performance.now();
  const startAngle = -0.42;
  const fps = 30;
  const interval = 1000 / fps;
  let last = -Infinity;

  const resize = () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.position.z = Math.max(10.0, 16.5 / camera.aspect);
    camera.updateProjectionMatrix();
  };
  resize();
  window.addEventListener('resize', resize);

  const frame = (now) => {
    requestAnimationFrame(frame);
    if (now - last < interval - 1) return;
    last = now - ((now - last) % interval);
    const angle = startAngle + ((now - start) / 1000) * (Math.PI * 2 / 12);
    spinner.rotation.y = angle;
    faceMap.offset.y = Math.sin(angle) * 0.06;
    faceMap.offset.x = Math.sin(angle * 0.5) * 0.02;
    renderer.render(scene, camera);
  };
  requestAnimationFrame(frame);
  document.documentElement.classList.add('ready');
});
