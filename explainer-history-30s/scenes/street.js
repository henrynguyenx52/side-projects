import { createRng } from '/core/runtime/motion.js';
import { THREE, palette, matte, group, block, boxes, mesh, texture, lerp, cue, look } from './model.js';
import { figure } from './figure.js';
import { windowFrame, lamp, paving, arch } from './architecture.js';

const trim = matte('#a69b88');
const frame = matte('#4b514a');
const darkPane = matte('#505d60', 'plain');
const warmPane = new THREE.MeshStandardMaterial({ color: '#a1987c', emissive: '#6e6250', emissiveIntensity: .33, roughness: .7 });

function building(parent, x, z, yaw, w, h, color, bakery) {
  const floor = group(parent, x, .09, z);
  floor.rotation.y = yaw;
  const plaster = matte(color);
  block(floor, plaster, w, h, 3.75, 0, h / 2, -2.12);
  block(floor, trim, w + .1, .26, .44, 0, .16, -.13);
  block(floor, trim, w + .1, .16, .35, 0, 2.52, -.13);
  block(floor, trim, w + .18, .20, .47, 0, h - .19, -.15);
  block(floor, matte('#5a5a54'), w + .38, .17, 4.12, 0, h + .02, -2.05);
  const gable = new THREE.Shape();
  gable.moveTo(-w / 2 - .16, 0);
  gable.lineTo(w / 2 + .16, 0);
  gable.lineTo(0, 1.13);
  gable.closePath();
  mesh(floor, new THREE.ExtrudeGeometry(gable, { depth: 4.18, bevelEnabled: false }), matte('#6a6258'), 0, h + .10, -4.12);
  block(floor, plaster, .47, .82, .55, w * .17, h + .82, -2.44);
  block(floor, trim, .6, .11, .66, w * .17, h + 1.28, -2.44);
  for (const win of [-w * .29, 0, w * .29]) {
    for (let y = 3.34; y < h - .56; y += 1.25) {
      windowFrame(floor, win, y, -.23, .56, .81, frame, darkPane);
      block(floor, trim, .84, .076, .36, win, y - .47, -.15);
    }
  }
  if (bakery) {
    windowFrame(floor, -.62, 1.22, -.13, 1.40, 1.27, frame, warmPane, 3, 2);
    windowFrame(floor, .88, 1.13, -.14, .74, 1.90, frame, warmPane, 1, 4);
    block(floor, trim, 1.65, .103, .33, -.62, .55, -.052);
    const awning = block(floor, matte('#656f65'), 3.02, .075, .83, 0, 2.09, .24);
    awning.rotation.x = .17;
    block(floor, matte('#536252'), 3.03, .15, .045, 0, 1.96, .64);
    const signMap = texture(512, 84, (g, sw, sh) => {
      g.fillStyle = '#4a4b3d';
      g.fillRect(0, 0, sw, sh);
      g.fillStyle = '#d8c9ab';
      g.font = 'bold 47px Georgia';
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      g.fillText('BÄCKEREI', sw / 2, sh * .53);
    });
    mesh(floor, new THREE.PlaneGeometry(2.23, .37), new THREE.MeshStandardMaterial({ map: signMap, roughness: .95 }), 0, 2.32, -.009, false);
  } else {
    windowFrame(floor, -w * .23, 1.24, -.22, w * .35, 1.28, frame, darkPane, 2, 3);
    block(floor, frame, .86, 1.66, .13, w * .24, .88, -.13);
    block(floor, matte('#6d7667'), .63, 1.47, .06, w * .24, .86, -.046);
    arch(floor, w * .24, 1.73, -.08, .43, .10, { trim, infill: darkPane, border: .13 });
  }
}

export function buildStreet(parent) {
  const rng = createRng(1918);
  block(parent, matte('#686561'), 40, .22, 65, 0, -.165, -14);
  paving(parent, rng, { width: 8.7, length: 43, z: -8.4, y: -.035 });
  for (const side of [-1, 1]) {
    block(parent, matte('#888176'), 1.65, .16, 43, side * 3.65, -.008, -8.4);
    paving(parent, rng, { width: 1.73, length: 42, x: side * 3.71, z: -8.4, y: .062, stepX: .53, stepZ: .63 });
    for (let i = 0; i < 8; i++) {
      const colors = ['#928575', '#a09680', '#888b7c', '#858b8d', '#94796b'];
      building(parent, side * 4.62, 8.45 - i * 4.02, side * -Math.PI / 2,
        4.0, 5.43 + (i + (side > 0 ? 1 : 0)) % 3 * .38, colors[(i + (side > 0 ? 1 : 0)) % colors.length], side > 0 && i === 3);
    }
    for (const z of [6.9, -2, -13, -22]) lamp(parent, side * 3.17, .09, z + (side > 0 ? -3 : 0));
  }
  const rails = [];
  for (const x of [-1.73, -.76, .70, 1.67]) {
    block(parent, matte('#3b4142', 'plain'), .11, .028, 42, x, .004, -7.8, false);
    rails.push([x - .039, .024, -7.8, .033, .015, 42]);
  }
  boxes(parent, matte('#8e9897', 'plain'), rails, false);
  const people = [
    [-2.78, 1.4, -1.07, -1.0, '#53575d'], [2.73, -5.0, 2.74, -9.4, '#6e6053'],
    [.84, -9, 2.84, -8.7, '#444e50'], [-3.7, -7, -3.61, -11.2, '#666762'],
    [3.88, -8.9, 3.56, -5.4, '#666c63'], [-3.34, -13.8, -3.37, -16.45, '#514d4a'],
    [2.39, -17, 1.4, -15.0, '#5b625b'], [-3.39, -.8, -3.46, 2.91, '#7f6b58'],
  ].map(([x, z, endX, endZ, coat], i) => ({ x, z, endX, endZ, person: figure(parent, coat, 1.55 + rng() * .23, i !== 4) }));
  block(parent, matte(palette.stone), 9.3, 5.6, 3.0, .5, 2.8, -29.5);
  const way = group(parent, 0, 0, -28);
  for (const x of [-3, -.7, 1.6, 3.9]) windowFrame(way, x, 2.45, .14, .82, 1.45, frame, darkPane);
  return {
    bg: '#8a999c', fog: .035, key: 2.3, fill: .93, keyPos: [-6, 17, 8], shadow: 15,
    move(p, camera, portrait, t) {
      people.forEach(({ x, z, endX, endZ, person }, i) => {
        person.root.position.x = lerp(x, endX, p);
        person.root.position.z = lerp(z, endZ, p);
        person.root.rotation.y = Math.atan2(endX - x, endZ - z);
        person.step(t * (4.8 + .22 * i) + i * 2, .71 + i % 3 * .11);
      });
      const slide = cue(p, 0, 1);
      look(camera, [lerp(-1.81, .95, slide), lerp(1.90, 2.36, slide), lerp(8.88, 6.53, slide)],
        [lerp(-.64, 3.8, slide), lerp(2.03, 1.85, slide), -7.28], portrait ? 66 : 49);
    },
  };
}
