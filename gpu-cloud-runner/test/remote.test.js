import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildMiniMaxH3CommandTemplate,
  createLineReader,
  expandCommand,
  normalizeVideoApiModel,
  parseAigcProgressLine,
  parseDataUrlOrBase64,
  parsePort,
  parseSshCommand,
  pickPrimaryVideoOutput,
  safeName,
  shellQuote,
  validateRemoteBase,
} from '../src/remote.js';

test('shellQuote protects apostrophes', () => {
  assert.equal(shellQuote("a'b"), `'a'"'"'b'`);
});

test('safeName strips path traversal and unsafe characters', () => {
  assert.equal(safeName('../../ảnh mẫu 01.png'), 'ảnh_mẫu_01.png');
});

test('expandCommand expands supported placeholders only', () => {
  const result = expandCommand('run {runner} --workflow {workflow} --in {input_dir} --images {images} --x {unknown}', {
    inputDir: '/tmp/in', outputDir: '/tmp/out', images: ['/tmp/in/a.png'], videos: [], prompt: '', runner: '/tmp/run.py', workflow: '/tmp/flow.json',
  });
  assert.equal(result, "run '/tmp/run.py' --workflow '/tmp/flow.json' --in '/tmp/in' --images '/tmp/in/a.png' --x {unknown}");
});

test('expandCommand handles MiniMax H3 FL2VA with empty images and prompt', () => {
  const result = expandCommand('python {runner} --images {images} --prompt {prompt} --output-dir {output_dir}', {
    inputDir: '/tmp/in',
    outputDir: '/tmp/out',
    images: [],
    videos: [],
    prompt: "Drama scene 'VIP 2'",
    runner: '/tmp/minimax_h3_pipeline.py',
    workflow: '',
  });
  assert.equal(
    result,
    `python '/tmp/minimax_h3_pipeline.py' --images  --prompt 'Drama scene '"'"'VIP 2'"'"'' --output-dir '/tmp/out'`,
  );
});

test('remote base and port validation', () => {
  assert.equal(validateRemoteBase('/home/user/jobs/'), '/home/user/jobs');
  assert.equal(parsePort('2222'), 2222);
  assert.throws(() => validateRemoteBase('relative/jobs'));
  assert.throws(() => validateRemoteBase('/tmp/jobs;touch-bad'));
  assert.throws(() => parsePort('70000'));
});

test('parses cloud SSH command and ignores local forwarding', () => {
  assert.deepEqual(
    parseSshCommand('ssh -p 11117 root@157.211.174.147 -L 8080:localhost:8080'),
    { host: '157.211.174.147', port: 11117, username: 'root', identityFile: '' },
  );
});

test('parses identity file and quoted paths', () => {
  assert.deepEqual(
    parseSshCommand('ssh -i "~/.ssh/cloud key" ubuntu@gpu.example.com -p 2222'),
    { host: 'gpu.example.com', port: 2222, username: 'ubuntu', identityFile: '~/.ssh/cloud key' },
  );
});

test('parseAigcProgressLine parses valid progress markers and rejects normal logs', () => {
  assert.deepEqual(
    parseAigcProgressLine('@@PROGRESS {"percent": 42, "stage": "Chunk 2/4 · Step 1/3", "eta_seconds": 85}'),
    { percent: 42, stage: 'Chunk 2/4 · Step 1/3', etaSeconds: 85 },
  );
  assert.equal(parseAigcProgressLine('Normal stdout log'), null);
  assert.equal(parseAigcProgressLine('@@PROGRESS {bad json'), null);
});

test('createLineReader handles partial chunks and trailing flush', () => {
  const lines = [];
  const reader = createLineReader((line) => lines.push(line));
  reader.push('first\nsec');
  reader.push('ond\r\nthird');
  assert.deepEqual(lines, ['first', 'second']);
  reader.flush();
  assert.deepEqual(lines, ['first', 'second', 'third']);
});

test('normalizeVideoApiModel and buildMiniMaxH3CommandTemplate build valid flags', () => {
  assert.deepEqual(normalizeVideoApiModel('minimax-h3-fl2va-turbo'), {
    preset: 'minimax_h3_fl2va_turbo',
    task: 'fl2va',
    turbo: true,
    modelId: 'minimax-h3-fl2va-turbo',
  });
  assert.deepEqual(normalizeVideoApiModel('minimax-h3-fl2va'), {
    preset: 'minimax_h3_fl2va',
    task: 'fl2va',
    turbo: false,
    modelId: 'minimax-h3-fl2va',
  });
  assert.deepEqual(normalizeVideoApiModel('minimax-h3-ref2va-turbo'), {
    preset: 'minimax_h3_ref2va_turbo',
    task: 'ref2va',
    turbo: true,
    modelId: 'minimax-h3-ref2va-turbo',
  });
  assert.deepEqual(normalizeVideoApiModel('minimax-h3-ref2va'), {
    preset: 'minimax_h3_ref2va',
    task: 'ref2va',
    turbo: false,
    modelId: 'minimax-h3-ref2va',
  });
  assert.throws(() => normalizeVideoApiModel('unknown-model'));

  const cmd = buildMiniMaxH3CommandTemplate({ duration: 8, turbo: true, precision: 'int8' });
  assert.match(cmd, /--task fl2va --images \{images\} --prompt \{prompt\} --duration 8 --turbo --precision int8/);
  const refCmd = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    duration: 7,
    turbo: true,
    precision: 'int8',
    ratio: '9:16',
    refSize: 'max',
    guideFirst: true,
    hasAudios: true,
  });
  assert.match(refCmd, /--task ref2va --images \{images\} --prompt \{prompt\} --duration 7 --turbo --precision int8 --ref-size max --guide-first --audios \{audios\} --ratio '9:16'/);
  assert.equal(
    expandCommand('--images {images} --audios {audios}', {
      inputDir: '/tmp/in',
      outputDir: '/tmp/out',
      images: ['/tmp/in/a.png'],
      videos: [],
      audios: ['/tmp/in/v1.wav', '/tmp/in/v2.wav'],
    }),
    "--images '/tmp/in/a.png' --audios '/tmp/in/v1.wav' '/tmp/in/v2.wav'",
  );
  assert.throws(() => buildMiniMaxH3CommandTemplate({ duration: 99 }));
});

test('parseDataUrlOrBase64 and pickPrimaryVideoOutput handle API payloads', () => {
  const fromDataUrl = parseDataUrlOrBase64('data:image/jpeg;base64,/9j/4AAQ', 'first');
  assert.equal(fromDataUrl.originalname, 'first.jpg');
  assert.ok(fromDataUrl.buffer.length > 0);

  const fromStructured = parseDataUrlOrBase64({ type: 'base64', data: 'iVBORw0KGgo=', mimeType: 'image/png', name: 'shot01.png' });
  assert.equal(fromStructured.originalname, 'shot01.png');

  assert.equal(
    pickPrimaryVideoOutput([{ name: 'run-report.json' }, { name: 'MINIMAX_H3_FL2VA_TURBO_00001.mp4' }]),
    'MINIMAX_H3_FL2VA_TURBO_00001.mp4',
  );
  assert.equal(pickPrimaryVideoOutput([{ name: 'run-report.json' }]), null);
});
