import { ExplainerStage } from '/core/runtime/stage.js';
import { createPhysicalWorld } from '/core/runtime/physical-world.js';
import { resolveScene } from '/core/runtime/cinema.js';
import { buildStreet } from './scenes/street.js';
import { buildFactory } from './scenes/factory.js';
import { buildChamber, buildCivic } from './scenes/civic.js';
import { buildBakery } from './scenes/bakery.js';
import { THREE, group, cue } from './scenes/model.js';

const params = new URLSearchParams(location.search);
const proof = params.get('proof') === '1';
const duration = proof ? 6 : 30;
const world = createPhysicalWorld('gallery-daylight', { floor: false, exposure: 1.03 });
const { renderer, scene, camera, sun, hemi, rim } = world;
sun.shadow.mapSize.set(2048, 2048);
rim.color.set('#c5d1d4');
rim.intensity = .42;
const fog = new THREE.FogExp2('#67685e', .02);
scene.fog = fog;
scene.background = new THREE.Color();
const bakeryRoot = group(scene);
const bakery = buildBakery(bakeryRoot);
const { cues } = await (await fetch('./assets/timing.json')).json();
const proofAct = { id: 'bakery', start: 0, end: 6, label: '1923', note: 'Hyperinflation', root: bakeryRoot, ...bakery };

function buildActs() {
  const streetRoot = group(scene);
  const factoryRoot = group(scene);
  const chamberRoot = group(scene);
  const civicRoot = group(scene);
  const civic = buildCivic(civicRoot);
  const shots = [
    { id: 'street', label: 'After 1918', note: 'Illustrative reconstructions', root: streetRoot, ...buildStreet(streetRoot) },
    proofAct,
    { id: 'factory', label: 'Great Depression', note: '1929 onward', root: factoryRoot, ...buildFactory(factoryRoot) },
    { id: 'chamber', label: 'Political division', root: chamberRoot, ...buildChamber(chamberRoot) },
    { id: 'appointment', label: '30 January 1933', note: 'Hitler appointed chancellor', root: civicRoot, ...civic.appointment },
    { id: 'closure', label: 'Democracy dismantled', note: 'Illustrative reconstructions', root: civicRoot, ...civic.closure },
  ];
  const start = id => Math.floor(cues.find(cue => cue.id === id).start * 30) / 30;
  return shots.map((shot, i) => ({
    ...shot, start: i === 0 ? 0 : start(shot.id),
    end: i + 1 === shots.length ? duration : start(shots[i + 1].id),
  }));
}

const acts = proof ? [proofAct] : buildActs();

const stage = new ExplainerStage({
  id: 'explainer-history-30s',
  title: 'Germany’s Economic Crisis and Hitler’s Rise to Power',
  duration,
  fps: 30,
  chapters: acts.map(act => ({ title: act.label, start: act.start, end: act.end })),
  captions: proof ? [] : cues,
});
function label(st, lead, note, alpha) {
  if (params.has('nolabels')) return;
  const { ctx, safe, W, H } = st;
  const x = safe.left + 16;
  const y = st.isPortrait ? safe.bottom - 95 : safe.bottom - 85;
  ctx.save();
  ctx.globalAlpha = alpha;
  const veil = ctx.createLinearGradient(0, H - 285, 0, H);
  veil.addColorStop(0, '#151a1d00');
  veil.addColorStop(1, '#151a1dba');
  ctx.fillStyle = veil;
  ctx.fillRect(0, H - 285, W, 285);
  ctx.fillStyle = '#d8c9ab';
  ctx.fillRect(x, y - 33, 38, 2);
  ctx.shadowColor = '#141718f0';
  ctx.shadowBlur = 10;
  st.drawText(lead, x, y, { size: st.isPortrait ? 49 : 50, family: 'Georgia, serif', weight: 400, color: '#faf0da', baseline: 'top', role: 'date', maxWidth: safe.w - 24 });
  if (note) st.drawText(note, x + 2, y + 57, { size: 25, weight: 500, color: '#e4dbc8', baseline: 'top', role: 'context', maxWidth: safe.w - 24 });
  ctx.restore();
}

stage.start((t, st) => {
  const { scene: act, progress } = resolveScene(t, acts);
  for (const item of acts) item.root.visible = item.root === act.root;
  scene.background.set(act.bg);
  fog.color.set(act.bg);
  fog.density = act.fog;
  sun.position.set(...act.keyPos);
  sun.intensity = act.key;
  hemi.intensity = act.fill;
  const sc = sun.shadow.camera;
  sc.left = sc.bottom = -act.shadow;
  sc.right = sc.top = act.shadow;
  sc.updateProjectionMatrix();
  camera.aspect = st.W / st.H;
  camera.updateProjectionMatrix();
  const dim = act.move(progress, camera, st.isPortrait, t) || 0;
  sun.intensity *= 1 - dim;
  hemi.intensity *= 1 - dim * .71;
  renderer.toneMappingExposure = 1.03 - dim * .45;
  // The native world composites WebGL immediately into ExplainerStage's canvas.
  world.renderToStage({ ctx: st.ctx, w: st.W, h: st.H, dpr: window.devicePixelRatio }, {
    bgTop: act.bg, bgBottom: act.bg,
  });
  const age = t - act.start;
  const alpha = act.id === 'street' ? 1 : .26 + .74 * cue(age, 0, .30);
  label(st, act.label, act.note, alpha);
});
