import { THREE, matte, group, block, cylinder, sphere } from './model.js';

const skin = matte('#9d8370', 'plain');
const boots = matte('#343434', 'plain');
const trousers = matte('#424746', 'plain');
const cap = matte('#454243', 'plain');

export function figure(parent, coatColor, height = 1.72, hat = true) {
  const root = group(parent);
  root.scale.setScalar(height / 1.72);
  const coat = matte(coatColor, 'plain');
  const torso = group(root, 0, .84, 0);
  const greatcoat = cylinder(torso, coat, .238, .252, .63, 0, .29, 0, 8);
  greatcoat.scale.z = .68;
  sphere(torso, coat, 0, .54, 0, .25, .13, .165);
  const lapels = matte('#535250', 'plain');
  for (const side of [-1, 1]) {
    block(torso, lapels, .069, .21, .021, side * .055, .5, .15).rotation.z = side * -.31;
  }
  cylinder(torso, skin, .076, .085, .12, 0, .66, 0);
  sphere(torso, skin, 0, .82, .013, .122, .158, .114);
  sphere(torso, skin, 0, .80, .115, .034, .047, .034);
  if (hat) {
    const brim = cylinder(torso, cap, .169, .181, .030, 0, .916, .02, 14);
    brim.scale.z = .85;
    sphere(torso, cap, 0, .959, -.002, .133, .074, .12);
  }
  const limbs = [-1, 1].map(side => {
    const leg = group(root, .103 * side, .79, 0);
    cylinder(leg, trousers, .084, .058, .66, 0, -.34, 0, 8);
    block(leg, boots, .133, .137, .228, 0, -.718, .055);
    const arm = group(torso, .25 * side, .53, 0);
    arm.rotation.z = side * .1;
    cylinder(arm, coat, .07, .055, .42, 0, -.21, 0, 8);
    sphere(arm, skin, 0, -.445, .008, .049, .078, .045);
    return { leg, arm };
  });
  return {
    root, torso,
    step(phase, stride = 1, gesture = 0) {
      const wave = Math.sin(phase) * stride;
      root.position.y = .028 * (1 - Math.cos(phase * 2)) * stride;
      torso.rotation.y = -.095 * wave;
      limbs[0].leg.rotation.x = wave * .37;
      limbs[1].leg.rotation.x = -wave * .37;
      limbs[0].arm.rotation.x = -wave * .32;
      limbs[1].arm.rotation.x = wave * .32 - gesture;
    },
  };
}
