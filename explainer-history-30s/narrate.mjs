import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const base = import.meta.dirname;
const kokoroRoot = process.env.KOKORO_JS_ROOT || path.resolve(base, '../kokoro/kokoro.js');
const { KokoroTTS } = await import(pathToFileURL(path.join(kokoroRoot, 'src/kokoro.js')));
const { env, RawAudio } = await import(pathToFileURL(path.join(kokoroRoot, 'node_modules/@huggingface/transformers/dist/transformers.node.mjs')));
env.cacheDir = path.join(kokoroRoot, '.cache');
env.allowRemoteModels = false;
const model = 'onnx-community/Kokoro-82M-v1.0-ONNX';
const voice = 'am_michael';
const speed = Number(process.argv[2] || 1.17);
const rate = 24000;
const tts = await KokoroTTS.from_pretrained(model, { dtype: 'q8', device: 'cpu' });
const script = JSON.parse(await readFile(new URL('./narration.json', import.meta.url), 'utf8'));
const gaps = [0.29, 0.30, 0.57, 0.24, 0.26, 0.34, 0];
const master = new Float32Array(rate * 30);
let cursor = Math.round(0.39 * rate);
const cues = [];

for (const [index, line] of script.entries()) {
  const { audio } = await tts.generate(line.spoken || line.text, { voice, speed });
  const level = 0.002;
  const head = audio.findIndex(sample => Math.abs(sample) > level);
  const tail = audio.findLastIndex(sample => Math.abs(sample) > level);
  if (head < 0) throw new Error(`Silent phrase ${line.id}`);
  const begin = Math.max(0, head - Math.round(0.026 * rate));
  const end = Math.min(audio.length, tail + Math.round(0.06 * rate));
  const take = audio.slice(begin, end);
  const fade = Math.floor(rate * 0.012);
  for (let i = 0; i < fade; i++) {
    take[i] *= i / fade;
    take[take.length - 1 - i] *= i / fade;
  }
  if (cursor + take.length > master.length) {
    throw new Error(`Recording runs past 30 s at ${line.id} (${((cursor + take.length) / rate).toFixed(3)} s)`);
  }
  master.set(take, cursor);
  cues.push({ id: line.id, start: (cursor + head - begin) / rate, end: (cursor + tail - begin + 1) / rate, text: line.text });
  console.log(`${line.id} ${(cursor / rate).toFixed(3)}–${((cursor + take.length) / rate).toFixed(3)} s`);
  cursor += take.length + Math.round(gaps[index] * rate);
}

function srtTime(time) {
  const ms = Math.round(time * 1000);
  return [Math.floor(ms / 3600000), Math.floor(ms / 60000) % 60, Math.floor(ms / 1000) % 60]
    .map(value => String(value).padStart(2, '0')).join(':') + ',' + String(ms % 1000).padStart(3, '0');
}

await mkdir(path.join(base, 'output'), { recursive: true });
await new RawAudio(master, rate).save(path.join(base, 'output/narration.wav'));
const timing = { model, voice, speed, sampleRate: rate, cues };
await writeFile(path.join(base, 'assets/timing.json'), JSON.stringify(timing, null, 2) + '\n');
await writeFile(path.join(base, 'output/subtitles.srt'), cues.map((cue, i) =>
  `${i + 1}\n${srtTime(cue.start)} --> ${srtTime(cue.end)}\n${cue.text}\n`).join('\n'));
console.table(cues.map(({ id, start, end }) => ({ id, start: start.toFixed(3), end: end.toFixed(3) })));
