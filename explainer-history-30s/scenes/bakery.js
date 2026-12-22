import { createRng } from '/core/runtime/motion.js';
import { THREE, palette, matte, group, mesh, block, boxes, cylinder, texture, lerp, cue, look } from './model.js';

function loaf(parent, x, y, z, size = 1) {
  const geometry = new THREE.SphereGeometry(1, 148, 72);
  const pts = geometry.getAttribute('position');
  const rng = createRng(830);
  const colors = [];
  const crust = new THREE.Color('#ac633a');
  const toasted = new THREE.Color('#66351f');
  const flour = new THREE.Color('#d1b080');
  const crumb = new THREE.Color('#dcaa66');
  for (let i = 0; i < pts.count; i++) {
    const u = pts.getX(i);
    const v = pts.getY(i);
    const w = pts.getZ(i);
    const ridge = Math.sin(u * 23 + v * 3) * Math.cos(w * 19 - u * 7);
    const surface = (rng() - 0.5) * 0.019 + ridge * 0.013;
    const slash = [-0.52, -0.06, 0.40].reduce((value, center) => {
      const distance = u - center - w * 0.30 + w * w * 0.065;
      return Math.max(value, Math.exp(-((distance / 0.058) ** 2)));
    }, 0) * cue(v, 0.33, 0.58);
    pts.setXYZ(i, u * (1.18 + surface), Math.max(-0.34, v * (0.55 + surface) - slash * 0.095), w * (0.55 + surface));
    const shade = crust.clone().lerp(toasted, cue(v, 0.10, 0.88) * 0.61 + rng() * 0.16);
    shade.lerp(flour, cue(ridge, 0.43, 0.96) * cue(v, 0.14, 0.56) * 0.52);
    shade.lerp(crumb, cue(slash, 0.50, 0.93) * 0.92);
    colors.push(shade.r, shade.g, shade.b);
  }
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geometry.computeVertexNormals();
  const item = mesh(parent, geometry, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.91 }), x, y + 0.34 * size, z);
  item.scale.setScalar(size);
  return item;
}

function noteMap() {
  return texture(512, 256, (g, w, h) => {
    const rng = createRng(1923);
    g.fillStyle = '#c2b698';
    g.fillRect(0, 0, w, h);
    for (let i = 0; i < 3800; i++) {
      g.fillStyle = rng() > 0.5 ? '#faf1d113' : '#463c3224';
      g.fillRect(rng() * w, rng() * h, 1 + rng() * 4, 1);
    }
    g.strokeStyle = '#69756a';
    g.lineWidth = 2;
    g.strokeRect(15, 16, w - 30, h - 32);
    g.strokeRect(20, 21, w - 40, h - 42);
    for (const x of [92, 420]) {
      for (let j = 0; j < 12; j++) {
        g.beginPath();
        g.ellipse(x, 128, 50, 18, j * Math.PI / 12, 0, Math.PI * 2);
        g.stroke();
      }
    }
    for (let i = 0; i < 10; i++) {
      const y = 73 + i * 12;
      g.beginPath();
      g.moveTo(161 + i % 3 * 6, y);
      g.lineTo(351 - i % 4 * 8, y);
      g.stroke();
    }
  });
}

function woodMap() {
  return texture(768, 512, (g, w, h) => {
    const rng = createRng(56);
    g.fillStyle = '#997754';
    g.fillRect(0, 0, w, h);
    for (let i = 0; i < 1700; i++) {
      const y = rng() * h;
      const x = rng() * w;
      g.strokeStyle = rng() > .52 ? '#3e2a2424' : '#e0ba7d32';
      g.beginPath();
      g.moveTo(x, y);
      g.quadraticCurveTo(x + 130, y - rng() * 5, x + 240 + rng() * 360, y + rng() * 5);
      g.stroke();
    }
    for (let i = 1; i < 6; i++) {
      g.fillStyle = '#51372b95';
      g.fillRect(0, i * h / 6, w, 2.4);
    }
  });
}

export function buildBakery(parent) {
  const tile = matte('#807c70');
  const plaster = matte('#7e7b6d');
  const trim = matte('#544239');
  const steel = matte('#485152');
  const table = new THREE.MeshStandardMaterial({ map: woodMap(), roughness: .89 });
  const paper = matte('#cdc0a2', 'paper');
  const map = noteMap();
  const noteTop = new THREE.MeshStandardMaterial({ map, roughness: .92 });
  block(parent, matte('#625346'), 12, .2, 13, 0, -.13, 0);
  block(parent, plaster, 13, 4.9, .27, 0, 2.45, -3.65, false);

  const tileParts = [];
  for (let row = 0; row < 6; row++) {
    for (let col = -15; col <= 15; col++) {
      const tint = (row * 31 + col + 30) % 5 === 0 ? '#b3b1a8' : '#e0dfd7';
      tileParts.push([(col + (row % 2) / 2) * .44, .25 + row * .29, -3.47, .424, .275, .09, 0, tint]);
    }
  }
  boxes(parent, tile, tileParts, false);
  for (const y of [1.14, 1.86, 2.65]) {
    block(parent, trim, 4.7, .105, .61, -2.45, y, -3.16);
    for (const x of [-4.42, -.46]) block(parent, trim, .13, .43, .24, x, y - .21, -3.31);
  }
  for (const x of [-4.15, -3.31, -2.53, -1.35]) {
    loaf(parent, x, 1.92, -3.17, .33).rotation.y = x * .4;
  }
  for (const [i, x] of [-4.0, -3.48, -2.92, -2.5, -1.08].entries()) {
    cylinder(parent, i % 2 ? steel : matte('#715747'), .15, .18, .38, x, 2.89, -3.13);
    cylinder(parent, trim, .17, .17, .035, x, 3.09, -3.13);
  }
  block(parent, trim, 2.32, 2.57, .22, 2.26, 2.81, -3.46);
  block(parent, new THREE.MeshStandardMaterial({ color: '#a6b2ae', emissive: '#91a2ab', emissiveIntensity: .34, roughness: .7 }), 2.08, 2.29, .08, 2.26, 2.81, -3.31, false);
  for (const x of [1.57, 2.26, 2.95]) block(parent, trim, .065, 2.34, .08, x, 2.81, -3.22);
  block(parent, trim, 2.12, .076, .09, 2.26, 2.67, -3.21);
  block(parent, trim, 2.52, .13, .38, 2.26, 1.57, -3.24);
  for (const x of [-2.73, 2.73]) {
    for (const z of [-.91, 1.03]) block(parent, trim, .27, 1.37, .28, x, .65, z);
  }
  block(parent, trim, 5.78, .25, 2.08, 0, 1.23, .06);
  block(parent, table, 6.32, .15, 2.54, 0, 1.43, .06);
  block(parent, matte('#927655'), 2.79, .085, 1.54, -1.19, 1.542, .09).rotation.y = -.14;
  loaf(parent, -1.19, 1.58, .07, .99).rotation.y = -.23;

  const rng = createRng(66);
  const crumbs = Array.from({ length: 52 }, () => {
    const x = -2.22 + rng() * 2.05;
    const size = .011 + rng() * .024;
    return [x, 1.59, .36 + rng() * .40, size, size * .55, size, rng() * 5];
  });
  boxes(parent, matte('#c49b69'), crumbs, false);

  const notes = [
    [.57, .35, -.18, 7], [1.52, .13, .20, 12], [.49, -.46, .26, 18],
    [1.52, -.62, -.21, 24], [2.25, -.31, .19, 31], [1.77, .62, -.41, 22],
    [2.36, .31, -.13, 17], [.68, .31, .02, 17],
  ];
  const bundles = notes.map(([x, z, yaw, count], index) => {
    const pack = group(parent);
    const layers = Array.from({ length: count }, (_, i) => [
      (rng() - .5) * .046, .012 * i, (rng() - .5) * .034, .88, .0095, .46, (rng() - .5) * .05,
      i % 3 === 0 ? '#978871' : '#e3d9c5',
    ]);
    boxes(pack, paper, layers);
    const top = mesh(pack, new THREE.PlaneGeometry(.884, .462), noteTop, 0, .012 * count - .001, 0, false);
    top.rotation.x = -Math.PI / 2;
    if (index >= 2) {
      const band = matte(index % 2 ? '#b69a76' : palette.stone, 'paper');
      block(pack, band, .103, .009, .48, -.13, .012 * count + .004, 0, false);
      for (const side of [-1, 1]) block(pack, band, .103, .012 * count, .008, -.13, .006 * count, side * .234, false);
    }
    return { pack, x, z, yaw, index };
  });
  return {
    bg: '#67685e', fog: .017, keyPos: [-3, 7, 3], shadow: 6, key: 2.25, fill: .57,
    move(p, camera, portrait) {
      for (const { pack, x, z, yaw, index } of bundles) {
        const start = .08 + index * .09;
        const arrival = index === 0 ? 1 : cue(p, start, start + .155);
        pack.visible = arrival > 0;
        const height = 1.511 + (index === 7 ? .086 : 0);
        pack.position.set(lerp(5.1, x, arrival), height + Math.sin(arrival * Math.PI) * .26, lerp(1.32, z, arrival));
        pack.rotation.set((1 - arrival) * .18, yaw + (1 - arrival) * .27, (1 - arrival) * .10);
      }
      const dolly = cue(p, 0, 1);
      look(camera, [lerp(.1, -.86, dolly), lerp(3.38, 2.99, dolly), lerp(6.38, 5.72, dolly)], [.34, 1.66, .03], portrait ? 61 : 36);
    },
  };
}
