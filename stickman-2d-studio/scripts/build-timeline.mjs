import {readFile, writeFile, mkdir, rm} from 'node:fs/promises';
import {resolve, join, dirname} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {execFileSync} from 'node:child_process';

const __dirname = dirname(fileURLToPath(import.meta.url));
const projectRoot = resolve(__dirname, '..');
const repoRoot = resolve(projectRoot, '..');

function parseArgs(argv) {
  const opts = {
    script: join(projectRoot, 'scripts', 'demo-20s.json'),
    outTimeline: join(projectRoot, 'src', 'data', 'timeline.json'),
    audioDir: join(projectRoot, 'public', 'audio'),
  };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--script' && argv[i + 1]) opts.script = resolve(argv[++i]);
    else if (k === '--out' && argv[i + 1]) opts.outTimeline = resolve(argv[++i]);
    else if (k === '--audio-dir' && argv[i + 1]) opts.audioDir = resolve(argv[++i]);
    else throw new Error(`Unknown argument: ${k}`);
  }
  return opts;
}

function getWavDuration(filePath) {
  const out = execFileSync(
    'ffprobe',
    ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', filePath],
    {encoding: 'utf8'}
  ).trim();
  const val = Number.parseFloat(out);
  if (!Number.isFinite(val) || val <= 0) {
    throw new Error(`Could not measure WAV duration for ${filePath}: ${out}`);
  }
  return val;
}

function buildWordTimings(text, startSec, durationSec, fps, mouthCues) {
  const words = text.split(/\s+/).filter(Boolean);
  if (words.length === 0) return [];

  // Use Rhubarb speech span if available for tighter alignment
  let spanStart = 0;
  let spanEnd = durationSec;
  if (Array.isArray(mouthCues) && mouthCues.length > 0) {
    const firstActive = mouthCues.find((c) => c.value !== 'X');
    const lastActive = [...mouthCues].reverse().find((c) => c.value !== 'X');
    if (firstActive && lastActive && lastActive.end > firstActive.start) {
      spanStart = Math.max(0, firstActive.start);
      spanEnd = Math.min(durationSec, lastActive.end);
    }
  }

  const weights = words.map((w) => {
    const clean = w.replace(/[^a-zA-Z0-9]/g, '');
    const base = Math.max(1, clean.length);
    const pauseBonus = /[.!?]$/.test(w) ? 3.2 : /[,;:]$/.test(w) ? 1.8 : 0;
    return base + pauseBonus;
  });
  const totalWeight = weights.reduce((a, b) => a + b, 0);
  const span = Math.max(0.1, spanEnd - spanStart);

  let cursor = spanStart;
  return words.map((word, idx) => {
    const wDur = (weights[idx] / totalWeight) * span;
    const wStart = startSec + cursor;
    const wEnd = startSec + Math.min(spanEnd, cursor + wDur);
    cursor += wDur;
    return {
      word,
      start: Number(wStart.toFixed(3)),
      end: Number(wEnd.toFixed(3)),
      startFrame: Math.round(wStart * fps),
      endFrame: Math.round(wEnd * fps),
    };
  });
}

function generateWarmBarBgm(outPath, durationSec) {
  // Subtle warm Rhodes/pad chord bed (Cmaj7 -> Am7 -> Fmaj7 -> G6) generated cleanly with FFmpeg
  const expr = [
    '0.18*sin(2*PI*130.81*t)*between(mod(t,10),0,2.5)*exp(-0.5*mod(t,2.5))',
    '0.12*sin(2*PI*196.00*t)*between(mod(t,10),0,2.5)*exp(-0.4*mod(t,2.5))',
    '0.10*sin(2*PI*246.94*t)*between(mod(t,10),0,2.5)*exp(-0.6*mod(t,2.5))',
    '0.09*sin(2*PI*329.63*t)*between(mod(t,10),0,2.5)*exp(-0.7*mod(t,2.5))',

    '0.18*sin(2*PI*110.00*t)*between(mod(t,10),2.5,5.0)*exp(-0.5*mod(t,2.5))',
    '0.12*sin(2*PI*164.81*t)*between(mod(t,10),2.5,5.0)*exp(-0.4*mod(t,2.5))',
    '0.10*sin(2*PI*196.00*t)*between(mod(t,10),2.5,5.0)*exp(-0.6*mod(t,2.5))',
    '0.09*sin(2*PI*261.63*t)*between(mod(t,10),2.5,5.0)*exp(-0.7*mod(t,2.5))',

    '0.18*sin(2*PI*87.31*t)*between(mod(t,10),5.0,7.5)*exp(-0.5*mod(t,2.5))',
    '0.12*sin(2*PI*174.61*t)*between(mod(t,10),5.0,7.5)*exp(-0.4*mod(t,2.5))',
    '0.10*sin(2*PI*220.00*t)*between(mod(t,10),5.0,7.5)*exp(-0.6*mod(t,2.5))',
    '0.09*sin(2*PI*329.63*t)*between(mod(t,10),5.0,7.5)*exp(-0.7*mod(t,2.5))',

    '0.18*sin(2*PI*98.00*t)*between(mod(t,10),7.5,10.0)*exp(-0.5*mod(t,2.5))',
    '0.12*sin(2*PI*196.00*t)*between(mod(t,10),7.5,10.0)*exp(-0.4*mod(t,2.5))',
    '0.10*sin(2*PI*246.94*t)*between(mod(t,10),7.5,10.0)*exp(-0.6*mod(t,2.5))',
    '0.09*sin(2*PI*329.63*t)*between(mod(t,10),7.5,10.0)*exp(-0.7*mod(t,2.5))',
  ].join('+');

  execFileSync('ffmpeg', [
    '-y',
    '-hide_banner',
    '-loglevel',
    'error',
    '-f',
    'lavfi',
    '-i',
    `aevalsrc='${expr}':s=24000:d=${durationSec}`,
    '-af',
    `lowpass=f=900,aecho=0.8:0.75:140:0.25,afade=t=in:st=0:d=0.6,afade=t=out:st=${(durationSec - 1.2).toFixed(2)}:d=1.2,loudnorm=I=-22:TP=-3:LRA=6`,
    '-ar',
    '24000',
    '-ac',
    '1',
    outPath,
  ]);
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const script = JSON.parse(await readFile(opts.script, 'utf8'));
  const rhubarbBin = join(projectRoot, 'tools', 'rhubarb', 'rhubarb');
  const rhubarbVersion = execFileSync(rhubarbBin, ['--version'], {encoding: 'utf8'}).trim();
  console.log(`Using Rhubarb: ${rhubarbVersion}`);

  const rawDir = join(projectRoot, 'scripts', '.work');
  await rm(rawDir, {recursive: true, force: true});
  await mkdir(rawDir, {recursive: true});
  await mkdir(opts.audioDir, {recursive: true});
  await mkdir(dirname(opts.outTimeline), {recursive: true});

  // Load local Kokoro TTS
  const kokoroDir = join(repoRoot, 'kokoro', 'kokoro.js');
  const {env} = await import(
    pathToFileURL(join(kokoroDir, 'node_modules/@huggingface/transformers/dist/transformers.node.mjs')).href
  );
  env.cacheDir = join(kokoroDir, '.cache');
  const {KokoroTTS} = await import(pathToFileURL(join(kokoroDir, 'src/kokoro.js')).href);

  const probe = new KokoroTTS(null, null);
  for (const side of ['left', 'right']) {
    const voice = script.speakers[side].voice;
    if (!Object.hasOwn(probe.voices, voice)) {
      throw new Error(`Kokoro voice not found: ${voice}`);
    }
  }

  console.log('Loading local Kokoro-82M ONNX (q8, CPU)...');
  const tts = await KokoroTTS.from_pretrained('onnx-community/Kokoro-82M-v1.0-ONNX', {
    dtype: 'q8',
    device: 'cpu',
  });

  const synthesized = [];
  let totalSpokenSec = 0;

  for (const turn of script.turns) {
    const speaker = script.speakers[turn.speaker];
    console.log(`[TTS] ${turn.id} (${turn.speaker}/${speaker.voice}): "${turn.text}"`);
    const audio = await tts.generate(turn.text, {
      voice: speaker.voice,
      speed: script.speed ?? 1.0,
    });
    const rawWav = join(rawDir, `${turn.id}-raw.wav`);
    await audio.save(rawWav);

    const normWav = join(opts.audioDir, `${turn.id}.wav`);
    // Trim excessive leading/trailing silence slightly while keeping natural attack/decay, then normalize
    execFileSync('ffmpeg', [
      '-y',
      '-hide_banner',
      '-loglevel',
      'error',
      '-i',
      rawWav,
      '-af',
      'silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.04,areverse,silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.06,areverse,loudnorm=I=-19:TP=-2:LRA=7',
      '-ar',
      '24000',
      '-ac',
      '1',
      '-sample_fmt',
      's16',
      normWav,
    ]);

    const dur = getWavDuration(normWav);
    totalSpokenSec += dur;

    const transcriptPath = join(rawDir, `${turn.id}.txt`);
    await writeFile(transcriptPath, turn.text, 'utf8');

    const cuesPath = join(rawDir, `${turn.id}.json`);
    console.log(`[Rhubarb] ${turn.id} (${dur.toFixed(3)}s)`);
    execFileSync(rhubarbBin, [
      '-f',
      'json',
      '--extendedShapes',
      'GHX',
      '-d',
      transcriptPath,
      '-o',
      cuesPath,
      normWav,
    ]);

    const rhubarbData = JSON.parse(await readFile(cuesPath, 'utf8'));
    if (!Array.isArray(rhubarbData.mouthCues) || rhubarbData.mouthCues.length === 0) {
      throw new Error(`Rhubarb produced empty mouthCues for ${turn.id}`);
    }

    synthesized.push({
      ...turn,
      voice: speaker.voice,
      audioFile: `audio/${turn.id}.wav`,
      audioDuration: Number(dur.toFixed(4)),
      mouthCues: rhubarbData.mouthCues,
    });
  }

  // Fit turns cleanly into target duration
  const targetDuration = script.durationSec ?? 20;
  const fps = script.fps ?? 30;
  const targetFrames = Math.round(targetDuration * fps);
  const numGaps = Math.max(0, synthesized.length - 1);

  let leadIn = script.leadInSec ?? 0.25;
  let tail = script.tailSec ?? 0.4;
  let gap = script.turnGapSec ?? 0.24;

  const needed = totalSpokenSec + leadIn + tail + numGaps * gap;
  console.log(
    `Total spoken: ${totalSpokenSec.toFixed(3)}s | With default spacing: ${needed.toFixed(3)}s / target ${targetDuration.toFixed(3)}s`
  );

  if (totalSpokenSec > targetDuration - 0.35) {
    throw new Error(
      `Spoken audio (${totalSpokenSec.toFixed(2)}s) exceeds target ${targetDuration}s! Shorten lines or raise speed.`
    );
  }

  const remaining = targetDuration - totalSpokenSec;
  if (needed > targetDuration) {
    // Tightly compress lead/tail/gaps proportionally to fit cleanly
    const scale = (remaining - 0.05) / (leadIn + tail + numGaps * gap);
    leadIn = Math.max(0.08, leadIn * scale);
    tail = Math.max(0.15, tail * scale);
    gap = numGaps > 0 ? Math.max(0.06, (remaining - leadIn - tail) / numGaps) : 0;
  } else {
    // Distribute breathing room evenly without huge dead air
    const extra = remaining - (leadIn + tail + numGaps * gap);
    const maxGap = 0.55;
    if (numGaps > 0) {
      const addGap = Math.min(extra * 0.55, (maxGap - gap) * numGaps);
      gap += Math.max(0, addGap) / numGaps;
    }
    const leftOver = Math.max(0, remaining - (leadIn + tail + numGaps * gap));
    leadIn += Math.min(0.25, leftOver * 0.35);
    tail = Math.max(tail, remaining - leadIn - numGaps * gap);
  }

  let cursor = leadIn;
  const turns = synthesized.map((t) => {
    const startSec = Number(cursor.toFixed(4));
    const endSec = Number((cursor + t.audioDuration).toFixed(4));
    const startFrame = Math.round(startSec * fps);
    const endFrame = Math.min(targetFrames, Math.round(endSec * fps));
    const words = buildWordTimings(t.text, startSec, t.audioDuration, fps, t.mouthCues);
    cursor = endSec + gap;
    return {
      ...t,
      startSec,
      endSec,
      startFrame,
      endFrame,
      words,
    };
  });

  // Verify no overlap and within targetFrames
  for (let i = 1; i < turns.length; i++) {
    if (turns[i].startFrame < turns[i - 1].endFrame) {
      turns[i].startFrame = turns[i - 1].endFrame;
    }
  }

  // Generate subtle warm ambient bar bed
  const bgmOut = join(opts.audioDir, 'bgm-pad.wav');
  console.log(`[BGM] Generating subtle ${targetDuration}s warm pad bed...`);
  generateWarmBarBgm(bgmOut, targetDuration);

  const timeline = {
    title: script.title,
    width: script.width ?? 1080,
    height: script.height ?? 1920,
    fps,
    durationSec: targetDuration,
    durationInFrames: targetFrames,
    speed: script.speed ?? 1.0,
    bgFile: script.bgFile ?? 'assets/bar-bg.png',
    bgmFile: script.bgmFile ?? 'audio/bgm-pad.wav',
    bgmVolume: script.bgmVolume ?? 0.14,
    model: 'onnx-community/Kokoro-82M-v1.0-ONNX (q8, CPU)',
    rhubarbVersion,
    speakers: script.speakers,
    turns,
  };

  await writeFile(opts.outTimeline, JSON.stringify(timeline, null, 2), 'utf8');
  console.log(`\nWrote timeline to ${opts.outTimeline}`);
  for (const t of turns) {
    const uniqueShapes = [...new Set(t.mouthCues.map((c) => c.value))].join('');
    console.log(
      `  ${t.id} [${t.speaker}] frames ${t.startFrame}-${t.endFrame} (${t.startSec.toFixed(2)}s-${t.endSec.toFixed(2)}s) | ${t.mouthCues.length} cues (${uniqueShapes}) | cam=${t.camera}`
    );
  }
}

main().catch((err) => {
  console.error('build-timeline failed:', err);
  process.exitCode = 1;
});
