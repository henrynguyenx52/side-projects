import { createRng } from '/core/runtime/motion.js';
import { THREE, palette, matte, group, mesh, block, boxes, cylinder, lerp, cue, look } from './model.js';
import { figure } from './figure.js';
import { arch, windowFrame, lamp, paving } from './architecture.js';

const stone = matte(palette.stone);
const limestone = matte('#b2a695');
const plinth = matte('#736b60');
const riser = matte('#817c71');
const shadowed = matte('#47494a');
const wood = matte('#624f40');
const darkWood = matte('#49433d');
const ornament = matte('#81745e');

function arcStep(parent, radius, height, depth, material) {
  const outline = new THREE.Shape();
  outline.absarc(0, 0, radius + depth, .12, Math.PI - .12, false);
  outline.absarc(0, 0, radius, Math.PI - .12, .12, true);
  outline.closePath();
  const tread = mesh(parent, new THREE.ExtrudeGeometry(outline, {
    depth: height, bevelEnabled: false, curveSegments: 48,
  }), material, 0, -.08, -3.1);
  tread.rotation.x = Math.PI / 2;
  tread.position.y = height - .075;
}

export function buildChamber(parent) {
  const rng = createRng(103);
  block(parent, matte('#6a6258'), 23.5, .29, 19.6, 0, -.16, -.41);
  block(parent, matte('#8a8175'), 23.4, 8.6, .37, 0, 4.3, -7.65);
  for (const x of [-11.65, 11.65]) block(parent, matte('#8a8175'), .41, 8.4, 18, x, 4.2, .60);
  const carpet = matte('#566164');
  block(parent, carpet, 1.65, .018, 10.85, 0, .023, 3.0);
  block(parent, darkWood, 23.4, 1.2, .20, 0, .60, -7.40);
  for (const y of [1.22, 2.66, 5.34, 6.96]) block(parent, limestone, 23.4, .095, .22, 0, y, -7.38);
  const glass = new THREE.MeshStandardMaterial({ color: '#afb3a8', emissive: '#98a99e', emissiveIntensity: .22, roughness: .83 });
  for (const x of [-8.8, -5.25, -1.73, 1.73, 5.25, 8.8]) {
    windowFrame(parent, x, 3.98, -7.31, 1.8, 2.64, shadowed, glass, 3, 5);
    arch(parent, x, 5.27, -7.24, .91, .10, { trim: stone, infill: glass, border: .22 });
    block(parent, plinth, 2.15, .2, .37, x, 2.59, -7.24);
  }
  for (const x of [-10.66, -7.0, -3.49, 0, 3.49, 7, 10.66]) {
    block(parent, stone, .34, 7.05, .36, x, 3.55, -7.28);
    block(parent, limestone, .49, .22, .48, x, 6.96, -7.20);
  }
  for (const x of [-11.39, 11.39]) {
    block(parent, darkWood, .32, .99, 17.6, x, .495, 0);
    block(parent, limestone, .36, .086, 17.6, x, 1.03, 0);
    const balcony = group(parent, x * .95, 5.55, 0);
    block(balcony, plinth, 1.31, .22, 17.3, 0, 0, 0);
    const rails = Array.from({ length: 53 }, (_, i) => [x < 0 ? .57 : -.57, .34, -8.5 + .32 * i, .057, .60, .06]);
    boxes(balcony, darkWood, rails, false);
    for (const y of [.12, .66]) block(balcony, darkWood, .1, .10, 17.3, x < 0 ? .57 : -.57, y, 0);
  }
  for (let i = 0; i < 3; i++) {
    block(parent, plinth, 7.4 - i * .64, .16, 3.50 - i * .39, 0, .11 + i * .16, -5.38);
  }
  block(parent, wood, 4.93, .73, .77, 0, .77, -5.88);
  block(parent, darkWood, 5.16, .09, .98, 0, 1.16, -5.88);
  block(parent, wood, 1.18, 1.04, .82, 0, .88, -3.74);
  block(parent, darkWood, 1.30, .085, .99, 0, 1.45, -3.74);
  for (const x of [-1.65, 0, 1.65]) {
    block(parent, darkWood, .53, .57, .53, x, 1.46, -6.49);
    block(parent, matte('#727670'), .41, .42, .07, x, 1.52, -6.18);
  }
  const rows = [2.52, 3.75, 4.99, 6.22, 7.42, 8.65];
  const woodenParts = [];
  const chairParts = [];
  const paperParts = [];
  const delegates = [];
  rows.forEach((radius, row) => {
    const floorY = row * .135;
    arcStep(parent, radius - .58, floorY + .08, 1.16, row % 2 ? plinth : riser);
    const seats = 2 + row * 2;
    for (const side of [-1, 1]) {
      for (let col = 0; col < seats; col++) {
        const a = side * lerp(.34 - row * .034, 1.40, (col + .18) / seats);
        const x = Math.sin(a) * radius;
        const z = Math.cos(a) * radius - 3.1;
        const frontX = x - Math.sin(a) * .31;
        const frontZ = z - Math.cos(a) * .31;
        const width = .56 + row * .015;
        woodenParts.push([frontX, floorY + .66, frontZ, width + .07, .078, .42, a],
          [frontX, floorY + .36, frontZ, width * .80, .56, .13, a]);
        const tint = ['#8d8176', '#767f80', '#826c60'][Math.floor(rng() * 3)];
        chairParts.push([x, floorY + .44, z + .22, width * .8, .09, .42, a, tint],
          [x + .36 * Math.sin(a), floorY + .67, z + .36 * Math.cos(a), width * .8, .49, .075, a, tint]);
        if ((row + col) % 3 !== 0) {
          paperParts.push([frontX, floorY + .707, frontZ, .18, .009, .17, a + rng() * .42]);
        }
        if (row > 0 && (row * 3 + col + (side > 0 ? 1 : 0)) % 4 === 0) {
          const person = figure(parent, ['#4b5555', '#53524e', '#625953'][Math.floor(rng() * 3)], 1.25 + rng() * .11, false);
          delegates.push({ person, x, z, a, floorY, side, phase: rng() * .38 });
        }
      }
    }
  });
  boxes(parent, wood, woodenParts);
  boxes(parent, matte('#ddd5c4'), chairParts);
  boxes(parent, matte('#c9bfa5', 'paper'), paperParts, false);
  return {
    bg: '#838782', fog: .019, key: 2.25, fill: .77, keyPos: [-11, 14, -3], shadow: 14,
    move(p, camera, portrait) {
      delegates.forEach(({ person, x, z, a, floorY, side, phase }, i) => {
        const stand = cue(p, .13 + phase, .44 + phase);
        const turn = cue(p, .28 + phase, .68 + phase);
        person.root.position.x = x + side * turn * .34;
        person.root.position.z = z + .27 + turn * .36;
        person.root.rotation.y = a + Math.PI + side * turn * 1.25;
        person.step(turn * 9 + i, Math.sin(turn * Math.PI) * .46, Math.sin(turn * Math.PI) * .66);
        person.root.position.y += floorY - .37 + .38 * stand;
      });
      const turn = cue(p, 0, 1);
      look(camera, [lerp(-5.97, -1.76, turn), lerp(7.89, 5.46, turn), lerp(9.7, 8.54, turn)],
        [lerp(.23, .03, turn), 1.12, -2.3], portrait ? 64 : 56);
    },
  };
}

export function buildCivic(parent) {
  const rng = createRng(1933);
  block(parent, matte('#6f6f66'), 43, .2, 33, 0, -.132, -2);
  paving(parent, rng, { width: 25.5, length: 12, z: 5.6, y: -.025, stepX: .65, stepZ: .45 });
  const facade = group(parent, 0, 0, -1.83);
  block(facade, stone, 8.09, 6.25, 5.3, -6.0, 3.125, -2.67);
  block(facade, stone, 8.09, 6.25, 5.3, 6.0, 3.125, -2.67);
  block(facade, stone, 20.0, 1.46, 5.32, 0, 5.52, -2.66);
  block(facade, shadowed, 20.4, .30, 5.5, 0, 6.39, -2.67);
  for (const y of [1.00, 3.42, 5.93]) {
    for (const x of [-5.94, 5.94]) block(facade, limestone, 8.10, .15, .23, x, y, .03);
  }
  const blueGlass = matte('#515d62', 'plain');
  for (const x of [-8.27, -6.17, -4.02, 4.02, 6.17, 8.27]) {
    for (const y of [2.17, 4.69]) {
      windowFrame(facade, x, y, .076, 1.10, 1.54, shadowed, blueGlass, 2, 3);
      block(facade, limestone, 1.51, .1, .26, x, y - .83, .133);
    }
    arch(facade, x, 2.92, .197, .58, .13, { trim: limestone, infill: blueGlass, border: .13 });
  }

  const stripes = [];
  for (const side of [-1, 1]) {
    for (let row = 0; row < 7; row++) {
      for (let col = 0; col < 7; col++) {
        const x = side * (2.1 + col * 1.24 + (row % 2) * .55);
        stripes.push([x, .43 + row * .78, .007, 1.18, .012, .019]);
      }
    }
  }
  boxes(facade, plinth, stripes, false);
  for (let i = 0; i < 7; i++) {
    block(facade, i % 2 ? stone : limestone, 8.9 - .13 * i, .165, 3.77 - .48 * i, 0, .043 + .147 * i, 1.45 - .21 * i);
  }
  for (const x of [-3.13, -2.27, 2.27, 3.13]) {
    block(facade, plinth, .64, .15, .64, x, 1.02, .72);
    cylinder(facade, limestone, .275, .312, .17, x, 1.18, .72, 16);
    cylinder(facade, limestone, .207, .253, 3.17, x, 2.82, .72, 24);
    cylinder(facade, limestone, .275, .222, .19, x, 4.43, .72, 16);
    block(facade, limestone, .57, .145, .57, x, 4.57, .72);
  }
  block(facade, limestone, 7.1, .38, 1.32, 0, 4.83, .49);
  block(facade, plinth, 7.35, .16, 1.39, 0, 5.09, .48);
  const ribs = Array.from({ length: 26 }, (_, i) => [-3.42 + i * .274, 4.65, 1.00, .131, .13, .25]);
  boxes(facade, limestone, ribs, false);
  block(facade, plinth, 3.88, .28, 1.55, 0, 4.12, -.32);
  arch(facade, 0, 3.87, .033, 1.50, .20, { trim: limestone, infill: shadowed, border: .17 });
  const corridor = group(facade, 0, 0, -.1);
  block(corridor, shadowed, 3.87, .15, 4.5, 0, .894, -2.05);
  block(corridor, shadowed, 3.87, 4.45, .24, 0, 2.22, -4.28);
  for (const x of [-1.65, 1.65]) block(corridor, shadowed, .17, 3.07, 4.3, x, 2.49, -2.04);
  const rearWindow = new THREE.MeshStandardMaterial({ color: '#b7ae94', emissive: '#bbb082', emissiveIntensity: .43 });
  windowFrame(corridor, 0, 2.86, -4.10, 2.14, 2.17, shadowed, rearWindow, 2, 3);
  const glow = new THREE.PointLight('#d6bd8f', 18, 7, 2);
  glow.position.set(0, 3.16, -2.24);
  corridor.add(glow);
  const doors = [-1, 1].map(side => {
    const hinge = group(facade, side * 1.63, 0, .04);
    const leaf = group(hinge, side * -.81, 0, 0);
    block(leaf, darkWood, 1.62, 2.94, .13, 0, 2.41, 0);
    for (const y of [1.44, 2.36, 3.28]) {
      block(leaf, wood, 1.39, .76, .052, 0, y, .074);
      for (const [w, h, x, py] of [[1.40, .055, 0, y + .39], [1.40, .055, 0, y - .39], [.055, .79, -.70, y], [.055, .79, .70, y]]) {
        block(leaf, ornament, w, h, .025, x, py, .102);
      }
    }
    const handle = mesh(leaf, new THREE.TorusGeometry(.082, .011, 8, 16), ornament, side * -.63, 2.10, .134);
    handle.rotation.x = .37;
    return { side, hinge };
  });
  for (const x of [-5.06, 5.06]) lamp(parent, x, 0, 1.69, 1.1);

  const figureA = figure(parent, '#444d50', 1.68);
  const figureB = figure(parent, '#62594f', 1.64);
  function setDoors(progress) {
    for (const { side, hinge } of doors) hinge.rotation.y = side * -1.45 * (1 - progress);
    glow.intensity = 18 * (1 - progress) ** 2;
    rearWindow.emissiveIntensity = lerp(.46, .025, progress);
  }
  const lighting = { bg: '#777f83', fog: .022, key: 1.70, fill: .61, keyPos: [-7, 11, 10], shadow: 14 };
  return {
    appointment: {
      ...lighting,
      move(p, camera, portrait, t) {
        setDoors(0);
        for (const [index, person] of [figureA, figureB].entries()) {
          person.root.visible = true;
          person.root.position.x = lerp(-5.65 + index * .83, -2.27 + index * .81, p);
          person.root.position.z = lerp(3.65 + index * .41, 3.86 + index * .28, p);
          person.root.rotation.y = 1.38;
          person.step(t * 5.48 + index * 2.6, .77);
        }
        const truck = cue(p, 0, 1);
        look(camera, [lerp(-3.15, -.91, truck), lerp(3.18, 2.70, truck), lerp(11.48, 8.62, truck)],
          [.02, lerp(2.71, 2.38, truck), -1.73], portrait ? 58 : 46);
      },
    },
    closure: {
      ...lighting,
      move(p, camera, portrait) {
        figureA.root.visible = false;
        figureB.root.visible = false;
        setDoors(cue(p, .10, .47));
        const retreat = cue(p, .08, .87);
        look(camera, [lerp(.02, .17, retreat), lerp(2.42, 3.43, retreat), lerp(5.94, 12.31, retreat)],
          [.02, lerp(2.38, 2.83, retreat), -1.73], portrait ? 58 : 46);
        return cue(p, .20, .76) * .66;
      },
    },
  };
}
