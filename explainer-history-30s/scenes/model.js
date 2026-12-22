import { THREE, PhysicalMaterials } from '/core/runtime/physical-world.js';
import { lerp, smoothstep } from '/core/runtime/motion.js';

export { THREE, lerp, smoothstep };
export const palette = { ink: '#20262b', stone: '#a49b89', paper: '#d8c9ab', blue: '#596a73' };

const unitBox = new THREE.BoxGeometry(1, 1, 1);
const materialCache = new Map();
const pose = new THREE.Object3D();

export function matte(color, finish = 'stone') {
  const key = finish + color;
  if (!materialCache.has(key)) {
    const make = PhysicalMaterials[finish];
    materialCache.set(key, make ? make(color) : new THREE.MeshStandardMaterial({ color, roughness: 0.9 }));
  }
  return materialCache.get(key);
}

export function group(parent, x = 0, y = 0, z = 0) {
  const item = new THREE.Group();
  item.position.set(x, y, z);
  parent.add(item);
  return item;
}

export function mesh(parent, geometry, material, x = 0, y = 0, z = 0, shadows = true) {
  const item = new THREE.Mesh(geometry, material);
  item.position.set(x, y, z);
  item.castShadow = shadows;
  item.receiveShadow = true;
  parent.add(item);
  return item;
}

export function block(parent, material, w, h, d, x, y, z, shadows = true) {
  const item = mesh(parent, unitBox, material, x, y, z, shadows);
  item.scale.set(w, h, d);
  return item;
}

export function boxes(parent, material, parts, shadows = true) {
  const item = new THREE.InstancedMesh(unitBox, material, parts.length);
  parts.forEach(([x, y, z, w, h, d, yaw = 0, color], i) => {
    pose.position.set(x, y, z);
    pose.scale.set(w, h, d);
    pose.rotation.set(0, yaw, 0);
    pose.updateMatrix();
    item.setMatrixAt(i, pose.matrix);
    if (color) item.setColorAt(i, new THREE.Color(color));
  });
  item.castShadow = shadows;
  item.receiveShadow = true;
  parent.add(item);
  return item;
}

export function cylinder(parent, material, top, bottom, length, x, y, z, segments = 16, shadows = true) {
  return mesh(parent, new THREE.CylinderGeometry(top, bottom, length, segments), material, x, y, z, shadows);
}

export function sphere(parent, material, x, y, z, w, h, d, shadows = true) {
  const item = mesh(parent, new THREE.SphereGeometry(1, 16, 12), material, x, y, z, shadows);
  item.scale.set(w, h, d);
  return item;
}

export function texture(w, h, paint) {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  paint(canvas.getContext('2d'), w, h);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export function look(camera, eye, target, fov) {
  camera.position.set(...eye);
  camera.lookAt(...target);
  if (camera.fov !== fov) {
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }
}

export function cue(progress, start, end) {
  return smoothstep(start, end, progress);
}
