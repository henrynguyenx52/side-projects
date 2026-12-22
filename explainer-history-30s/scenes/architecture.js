import { THREE, matte, group, block, boxes, mesh, cylinder } from './model.js';

export function windowFrame(parent, x, y, z, w, h, trim, pane, columns = 2, rows = 2) {
  block(parent, trim, w + .19, h + .18, .13, x, y, z, false);
  block(parent, pane, w, h, .047, x, y, z + .082, false);
  for (let i = 0; i <= columns; i++) {
    block(parent, trim, .045, h, .055, x + (i / columns - .5) * w, y, z + .134, false);
  }
  for (let i = 0; i <= rows; i++) {
    block(parent, trim, w, .043, .055, x, y + (i / rows - .5) * h, z + .134, false);
  }
}

export function arch(parent, x, base, z, radius, depth, {
  trim = matte('#a49b89'), infill = matte('#33393a'), border = .19, topOnly = false,
} = {}) {
  const model = group(parent, x, base, z);
  const shape = new THREE.Shape();
  shape.absarc(0, 0, radius + border, 0, Math.PI, false);
  shape.absarc(0, 0, radius, Math.PI, 0, true);
  shape.closePath();
  const options = { depth, bevelEnabled: false, curveSegments: 18 };
  mesh(model, new THREE.ExtrudeGeometry(shape, options), trim);
  if (!topOnly) {
    const inside = new THREE.Shape();
    inside.absarc(0, 0, radius, 0, Math.PI, false);
    inside.closePath();
    mesh(model, new THREE.ShapeGeometry(inside, 20), infill, 0, 0, -.035, false);
  }
  return model;
}

export function lamp(parent, x, y, z, scale = 1) {
  const base = group(parent, x, y, z);
  base.scale.setScalar(scale);
  const iron = matte('#3b4546');
  const glass = new THREE.MeshStandardMaterial({ color: '#beac8a', emissive: '#a99671', emissiveIntensity: .12, roughness: .65 });
  cylinder(base, iron, .115, .18, .27, 0, .135, 0);
  cylinder(base, iron, .039, .069, 2.55, 0, 1.38, 0);
  cylinder(base, iron, .10, .06, .084, 0, 2.66, 0);
  cylinder(base, glass, .172, .113, .28, 0, 2.83, 0, 4);
  cylinder(base, iron, .075, .216, .108, 0, 3.025, 0, 4);
  cylinder(base, iron, .007, .039, .112, 0, 3.114, 0, 9);
  for (const x of [-.091, .091]) {
    for (const z of [-.091, .091]) block(base, iron, .025, .31, .025, x, 2.84, z);
  }
  return base;
}

export function paving(parent, rng, {
  width, length, stepX = .46, stepZ = .32, x = 0, z = 0, y = 0,
  tones = ['#81817b', '#93918a', '#a09b8f', '#777b78'],
}) {
  const parts = [];
  for (let row = 0; row < Math.floor(length / stepZ); row++) {
    for (let col = 0; col < Math.floor(width / stepX); col++) {
      parts.push([
        x + col * stepX - width / 2 + (row % 2) * stepX / 2,
        y + rng() * .008, z + row * stepZ - length / 2, stepX - .027, .037, stepZ - .023,
        (rng() - .5) * .042, tones[Math.floor(rng() * tones.length)],
      ]);
    }
  }
  boxes(parent, matte('#e0dcd3'), parts, false);
}
