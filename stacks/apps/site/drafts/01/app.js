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
  sky.addColorStop(0, '#05070a');
  sky.addColorStop(0.25, '#2b323a');
  sky.addColorStop(0.42, '#909aa5');
  sky.addColorStop(0.48, '#ffffff');
  sky.addColorStop(0.53, '#818c97');
  sky.addColorStop(0.68, '#12161a');
  sky.addColorStop(1, '#000000');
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

const sheen = new THREE.PointLight(0xffffff, 620, 40, 2);
sheen.position.set(-3, 4.5, 9);
scene.add(sheen);

const faceMaterial = new THREE.MeshPhysicalMaterial({
  color: 0xc8cfd6,
  metalness: 0.72,
  roughness: 0.1,
  clearcoat: 1.0,
  clearcoatRoughness: 0.02,
  envMapIntensity: 1.7,
});

const sideMaterial = new THREE.MeshPhysicalMaterial({
  color: 0x9aa4ae,
  metalness: 0.8,
  roughness: 0.2,
  envMapIntensity: 1.4,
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
    bevelEnabled: true,
    bevelThickness: 0.055,
    bevelSize: 0.035,
    bevelSegments: 6,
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
    const angle = startAngle + ((now - start) / 1000) * (Math.PI * 2 / 10);
    spinner.rotation.y = angle;
    renderer.render(scene, camera);
  };
  requestAnimationFrame(frame);
  document.documentElement.classList.add('ready');
});
