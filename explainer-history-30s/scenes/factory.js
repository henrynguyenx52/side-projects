import { createRng } from '/core/runtime/motion.js';
import { THREE, matte, group, mesh, block, boxes, cylinder, texture, lerp, cue, look } from './model.js';
import { figure } from './figure.js';
import { arch, windowFrame, lamp, paving } from './architecture.js';

function bricks() {
  return texture(1024, 512, (g, w, h) => {
    const rng = createRng(33);
    g.fillStyle = '#61564f';
    g.fillRect(0, 0, w, h);
    for (let row = 0; row < 24; row++) {
      for (let col = -1; col < 30; col++) {
        const v = Math.floor(92 + rng() * 24);
        g.fillStyle = 'rgb(' + (v + 25) + ',' + (v + 3) + ',' + (v - 7) + ')';
        g.fillRect((col + (row % 2) / 2) * w / 30, row * 21.33, w / 30 - 2.1, 19.1);
      }
    }
    for (let i = 0; i < 4350; i++) {
      g.fillStyle = rng() > .5 ? '#bca08723' : '#2e22221f';
      g.fillRect(rng() * w, rng() * h, 1 + rng() * 8, 1 + rng() * 3);
    }
  });
}

function factoryBlock(parent, x, z, w, h, depth, brick, bays) {
  const floor = group(parent, x, 0, z);
  const ash = matte('#514e4b');
  const steel = matte('#596268');
  const glass = matte('#414b50', 'plain');
  const lintel = matte('#83756a');
  block(floor, brick, w, h, depth, 0, h / 2, -depth / 2);
  for (let i = 0; i < bays; i++) {
    const bx = (i - (bays - 1) / 2) * w / bays;
    block(floor, ash, .23, h, .26, bx - w / bays * .45, h / 2, .035);
    windowFrame(floor, bx, h * .47, .018, .89, 1.42, steel, glass, 3, 4);
    arch(floor, bx, h * .47 + .68, .063, .495, .098, { trim: lintel, infill: glass, border: .105 });
    block(floor, lintel, 1.16, .115, .28, bx, h * .47 - .81, .084);
  }
  for (const y of [.31, h - .205]) block(floor, lintel, w + .17, .19, .27, 0, y, .058);
  for (let i = 0; i < 3; i++) {
    const top = new THREE.Shape();
    top.moveTo(-w / 2, 0);
    top.lineTo(w / 2, 0);
    top.lineTo(w / 2 * .26, 1.32);
    top.lineTo(-w / 2, 0);
    mesh(floor, new THREE.ExtrudeGeometry(top, { depth: depth / 3 + .12, bevelEnabled: false }), ash, 0, h, -depth / 3 * (i + 1));
  }
}

export function buildFactory(parent) {
  const rng = createRng(1929);
  const brickMap = bricks();
  const brick = new THREE.MeshStandardMaterial({ map: brickMap, bumpMap: brickMap, bumpScale: .025, roughness: .91 });
  const iron = matte('#424c50');
  const edge = matte('#79675c');
  block(parent, matte('#77736a'), 74, .20, 63, 0, -.145, -11);
  paving(parent, rng, { width: 21, length: 10.5, x: 1.1, z: 1.75, y: -.02, stepX: .63, stepZ: .43 });
  factoryBlock(parent, 4.9, -5.2, 11.8, 4.43, 7.5, brick, 6);
  factoryBlock(parent, -6.6, -3.45, 7.7, 3.52, 8.1, brick, 4);
  factoryBlock(parent, -2.6, -12.6, 17, 4.5, 7.5, brick, 9);
  factoryBlock(parent, -14.5, -9.1, 8.2, 3.58, 6.0, brick, 4);
  factoryBlock(parent, 14.6, -12.0, 9.1, 4.27, 6.1, brick, 5);
  block(parent, matte('#737879'), 35.0, 2.85, 5.10, 0, 1.40, -24.8);
  for (const [x, z, h, scale] of [[-6.45, -9.6, 10.8, 1], [2.4, -13.7, 9.2, .76], [7.8, -12.7, 8.2, .67]]) {
    cylinder(parent, brick, .43 * scale, .77 * scale, h, x, h / 2, z, 28);
    for (const offset of [.09, .43, .83]) {
      cylinder(parent, edge, (.62 - offset * .17) * scale, (.63 - offset * .17) * scale, .12, x, h - offset, z, 28);
    }
    cylinder(parent, iron, .29 * scale, .29 * scale, .025, x, h + .005, z, 22, false);
  }

  const smokeMask = texture(128, 128, (g, w, h) => {
    for (let i = 0; i < 17; i++) {
      const x = w * (.22 + rng() * .56);
      const y = h * (.21 + rng() * .56);
      const grad = g.createRadialGradient(x, y, 1, x, y, w * (.13 + rng() * .14));
      grad.addColorStop(0, '#9c9a9681');
      grad.addColorStop(1, '#a3a39f00');
      g.fillStyle = grad;
      g.fillRect(0, 0, w, h);
    }
  });
  const smoke = Array.from({ length: 9 }, (_, i) => {
    const material = new THREE.SpriteMaterial({ map: smokeMask, transparent: true, opacity: .17, depthWrite: false, rotation: i * .87 });
    const sprite = new THREE.Sprite(material);
    parent.add(sprite);
    return sprite;
  });

  const works = group(parent, -4.45, 0, -1.9);
  block(works, iron, 3.03, .28, 1.37, 0, .13, -.14);
  for (const x of [-.94, .94]) {
    block(works, edge, .31, 1.28, .59, x, .76, -.36);
    block(works, iron, .48, .23, .66, x, 1.36, -.34);
  }
  const wheel = group(works, -.05, 1.49, .29);
  mesh(wheel, new THREE.TorusGeometry(1.08, .072, 12, 44), iron);
  mesh(wheel, new THREE.TorusGeometry(.97, .022, 7, 36), edge);
  for (let i = 0; i < 8; i++) {
    block(wheel, iron, .10, 1.98, .12, 0, 0, 0).rotation.z = i * Math.PI / 8;
  }
  cylinder(wheel, edge, .205, .205, .34, 0, 0, 0).rotation.x = Math.PI / 2;
  block(works, iron, .47, .225, .47, 0, 1.5, -.28);
  const counter = cylinder(wheel, edge, .12, .12, .135, .73, 0, .13);
  counter.rotation.x = Math.PI / 2;

  const fence = [];
  for (let i = 0; i <= 44; i++) {
    const x = -9.8 + i * .445;
    fence.push([x, .79, .34, .037, 1.6, .046], [x, 1.59, .34, .063, .105, .063, Math.PI / 4]);
  }
  for (const y of [.19, 1.34]) {
    fence.push([-5.21, y, .34, 9.4, .06, .075], [4.65, y, .34, 10.3, .06, .075]);
  }
  boxes(parent, iron, fence);
  for (const x of [-9.8, -.66, 3.84, 9.8]) {
    block(parent, brick, .40, 1.87, .46, x, .92, .34);
    block(parent, edge, .48, .13, .54, x, 1.92, .34);
  }
  lamp(parent, 6.47, 0, 3.12, .96);

  const queue = [
    [2.7, .78], [2.21, 1.5], [1.93, 2.26], [1.36, 2.88],
    [.62, 3.42], [-.10, 3.93], [-.90, 4.30], [-1.65, 4.71], [-2.47, 4.95],
  ].map(([x, z], i) => ({
    x, z, person: figure(parent, ['#566063', '#62594e', '#6a6a5a', '#414b54'][i % 4], 1.45 + rng() * .24, i !== 3),
  }));
  return {
    bg: '#8d999c', fog: .026, key: 1.91, fill: .82, keyPos: [-10, 17, 5], shadow: 15,
    move(p, camera, portrait) {
      const motion = Math.min(p / .72, 1);
      wheel.rotation.z = -10.5 * (1 - (1 - motion) ** 3);
      smoke.forEach((sprite, i) => {
        const age = (i / smoke.length + .37 * p) % 1;
        sprite.position.set(-6.45 + age * 3.6, 10.92 + age * 3.25, -9.6 - age * .67);
        sprite.scale.setScalar(.78 + age * 3.26);
        sprite.material.opacity = .25 * Math.sin(Math.PI * age) * (1 - cue(p, .10, .84));
      });
      queue.forEach(({ x, z, person }, i) => {
        const step = cue(p, .06 + i * .031, .42 + i * .042);
        person.root.position.x = x - (1 - step) * .82;
        person.root.position.z = z + (1 - step) * .59;
        person.root.rotation.y = 2.56 + Math.sin(i * 8) * .17;
        person.step(step * 12 + i * .9, Math.sin(step * Math.PI) * .86);
      });
      const descend = cue(p, 0, 1);
      look(camera, [lerp(2.8, 4.48, descend), lerp(9.3, 4.10, descend), lerp(16.6, 11.2, descend)],
        [lerp(-.77, -.94, descend), lerp(2.94, 2.4, descend), lerp(-4.1, -1.2, descend)], portrait ? 64 : 46);
    },
  };
}
