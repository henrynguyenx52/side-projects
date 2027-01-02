import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  buildDetachedFollowCommand,
  buildDetachedLaunchCommand,
  buildDetachedTailCommand,
  buildMiniMaxH3CommandTemplate,
  buildSshControlPath,
  buildTarUploadRemoteCommand,
  createLineReader,
  createUniqueTimestampId,
  expandCommand,
  formatLocalDateTime24h,
  isTransientSshFailure,
  normalizeVideoApiModel,
  parseAigcProgressLine,
  parseDataUrlOrBase64,
  parsePort,
  parseSshCommand,
  pickPrimaryVideoOutput,
  planVideoOutputRenames,
  safeName,
  selectBackgroundImages,
  shellQuote,
  stripSceneImageFlag,
  validateRemoteBase,
} from '../src/remote.js';

test('shellQuote protects apostrophes', () => {
  assert.equal(shellQuote("a'b"), `'a'"'"'b'`);
});

test('safeName strips path traversal and unsafe characters', () => {
  assert.equal(safeName('../../ảnh mẫu 01.png'), 'ảnh_mẫu_01.png');
});

test('background removal uses picture order even when filenames repeat', () => {
  const images = [{ name: 'a.jpg' }, { name: 'a.jpg' }, { name: 'scene.png' }];
  assert.deepEqual(selectBackgroundImages(undefined, images), []);
  assert.deepEqual(selectBackgroundImages('false', images), []);
  assert.deepEqual(selectBackgroundImages(true, images), images);
  assert.equal(selectBackgroundImages('[2]', images)[0], images[1]);
  assert.deepEqual(selectBackgroundImages([3, 1], images), [images[0], images[2]]);
  for (const invalid of [[0], [4], [1.5], ['2'], 'bad']) {
    assert.throws(() => selectBackgroundImages(invalid, images));
  }
});

test('expandCommand expands supported placeholders only', () => {
  const result = expandCommand('run {runner} --workflow {workflow} --in {input_dir} --images {images} --scene-image {scene_image} --x {unknown}', {
    inputDir: '/tmp/in', outputDir: '/tmp/out', images: ['/tmp/in/a.png'], sceneImage: '/tmp/in/bg.jpg', videos: [], prompt: '', runner: '/tmp/run.py', workflow: '/tmp/flow.json',
  });
  assert.equal(result, "run '/tmp/run.py' --workflow '/tmp/flow.json' --in '/tmp/in' --images '/tmp/in/a.png' --scene-image '/tmp/in/bg.jpg' --x {unknown}");
});

test('stripSceneImageFlag removes --scene-image cleanly when composited locally', () => {
  const cmd = 'python {runner} --image {images} --video {videos} --scene-image {scene_image} --output-dir {output_dir}';
  assert.equal(
    stripSceneImageFlag(cmd),
    'python {runner} --image {images} --video {videos} --output-dir {output_dir}',
  );
  assert.equal(
    stripSceneImageFlag("python {runner} --scene-image '/tmp/bg.png' --output-dir {output_dir}"),
    'python {runner} --output-dir {output_dir}',
  );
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
  assert.deepEqual(normalizeVideoApiModel('minimax-h3-ref2va-turbo-8step'), {
    preset: 'minimax_h3_ref2va_turbo_8step',
    task: 'ref2va',
    turbo: true,
    turboSteps: 8,
    modelId: 'minimax-h3-ref2va-turbo-8step',
  });
  assert.deepEqual(normalizeVideoApiModel('minimax-h3-ref2va'), {
    preset: 'minimax_h3_ref2va',
    task: 'ref2va',
    turbo: false,
    modelId: 'minimax-h3-ref2va',
  });
  assert.deepEqual(normalizeVideoApiModel('minimax-h3-codecopsd-extra'), {
    preset: 'minimax_h3_codecopsd_extra',
    task: 'ref2va',
    turbo: false,
    codecopsdExtra: true,
    modelId: 'minimax-h3-codecopsd-extra',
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
  const ref8Cmd = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    duration: 7,
    turbo: true,
    turboSteps: 8,
    precision: 'int8',
    ratio: '9:16',
    refSize: 'max',
  });
  assert.match(ref8Cmd, /--task ref2va --images \{images\} --prompt \{prompt\} --duration 7 --turbo-8step --precision int8 --ref-size max --ratio '9:16'/);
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

test('isTransientSshFailure detects SSH 255 and connection reset messages', () => {
  assert.equal(isTransientSshFailure(255, ''), true);
  assert.equal(isTransientSshFailure(1, 'Read from remote host: Connection reset by peer'), true);
  assert.equal(isTransientSshFailure(1, 'client_loop: send disconnect: Broken pipe'), true);
  assert.equal(isTransientSshFailure(2, 'No such file or directory'), false);
});

test('detached launch marks workers and follow captures logs and exit status', async () => {
  const dir = await fsp.mkdtemp(path.join(os.tmpdir(), 'gpu-runner-detached-'));
  try {
    const detached = buildDetachedLaunchCommand({
      remoteJobDir: dir,
      tag: 'main',
      command: `test "$GPU_CLOUD_RUNNER_JOB_DIR" = ${shellQuote(dir)} || exit 1; printf 'line1\\n'; sleep 0.2; printf 'line2\\n'`,
    });
    execFileSync('bash', ['-c', detached.launchCommand]);
    const followOut = execFileSync('bash', ['-c', buildDetachedFollowCommand({
      logFile: detached.logFile,
      pidFile: detached.pidFile,
      exitFile: detached.exitFile,
      byteOffset: 0,
    })], { encoding: 'utf8' });
    const tailOut = execFileSync('bash', ['-c', buildDetachedTailCommand({
      logFile: detached.logFile,
      byteOffset: Buffer.byteLength(followOut, 'utf8'),
    })], { encoding: 'utf8' });
    assert.equal(`${followOut}${tailOut}`, 'line1\nline2\n');
    const exitCode = (await fsp.readFile(detached.exitFile, 'utf8')).trim();
    assert.equal(exitCode, '0');

    // Non-zero exit code is preserved in .exit file.
    const failing = buildDetachedLaunchCommand({
      remoteJobDir: dir,
      tag: 'fail',
      command: "echo 'oops' >&2; exit 42",
    });
    execFileSync('bash', ['-c', failing.launchCommand]);
    execFileSync('bash', ['-c', buildDetachedFollowCommand({
      logFile: failing.logFile,
      pidFile: failing.pidFile,
      exitFile: failing.exitFile,
      byteOffset: 0,
    })]);
    assert.equal((await fsp.readFile(failing.exitFile, 'utf8')).trim(), '42');
  } finally {
    await fsp.rm(dir, { recursive: true, force: true });
  }
});

test('formats local 24h timestamp dd-mm-yyyy-hh-mm and resolves collisions', () => {
  const morning = new Date(2026, 11, 6, 9, 5);
  const night = new Date(2026, 11, 6, 23, 45);
  assert.equal(formatLocalDateTime24h(morning), '06-12-2026-09-05');
  assert.equal(formatLocalDateTime24h(night), '06-12-2026-23-45');

  const used = new Set(['06-12-2026-23-45', '06-12-2026-23-45-2']);
  assert.equal(createUniqueTimestampId((id) => used.has(id), night), '06-12-2026-23-45-3');
  assert.equal(createUniqueTimestampId(() => false, morning), '06-12-2026-09-05');
});

test('planVideoOutputRenames formats single and multi-video outputs while preserving diagnostics', () => {
  const singleAndCleaned = planVideoOutputRenames(
    [
      { name: 'MINIMAX_H3_REF2VA_TURBO_00001_.mp4' },
      { name: 'aigc-cleaned/MINIMAX_H3_REF2VA_TURBO_00001_.mp4' },
      { name: 'run-report.json' },
      { name: 'comfyui.log' },
    ],
    '06-12-2026-10-43',
  );
  assert.deepEqual(singleAndCleaned, [
    { from: 'MINIMAX_H3_REF2VA_TURBO_00001_.mp4', to: '06-12-2026-10-43.mp4' },
    { from: 'aigc-cleaned/MINIMAX_H3_REF2VA_TURBO_00001_.mp4', to: 'aigc-cleaned/06-12-2026-10-43.mp4' },
  ]);

  const multiVideo = planVideoOutputRenames(
    [
      { name: 'catwalk_green.mp4' },
      { name: 'catwalk_foreground.mp4' },
      { name: 'catwalk_alpha.mp4' },
    ],
    '06-12-2026-10-43',
  );
  assert.deepEqual(multiVideo, [
    { from: 'catwalk_green.mp4', to: '06-12-2026-10-43-catwalk_green.mp4' },
    { from: 'catwalk_foreground.mp4', to: '06-12-2026-10-43-catwalk_foreground.mp4' },
    { from: 'catwalk_alpha.mp4', to: '06-12-2026-10-43-catwalk_alpha.mp4' },
  ]);

  const withRealism = buildMiniMaxH3CommandTemplate({ task: 'ref2va', realismLora: 0.8 });
  assert.match(withRealism, /--realism-lora 0\.8 --output-dir/);

  const withRefVideosAndAudios = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    hasVideos: true,
    hasAudios: true,
    realismLora: 0.8,
  });
  assert.match(withRefVideosAndAudios, /--videos \{videos\}/);
  assert.match(withRefVideosAndAudios, /--audios \{audios\}/);

  const codecopsdCmd = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
    duration: 7,
    ratio: '9:16',
    pictureSize: 'official',
    videoSize: 'exact',
    solAttn: false,
    hasVideos: true,
    startSeconds: 2.2,
    keepVideoAudio: true,
  });
  assert.match(codecopsdCmd, /--task ref2va --images \{images\} --prompt \{prompt\} --duration 7 --codecopsd-extra --precision auto/);
  assert.match(codecopsdCmd, /--no-sol-attn/);
  assert.match(codecopsdCmd, /--picture-size official/);
  assert.match(codecopsdCmd, /--video-size exact/);
  assert.match(codecopsdCmd, /--videos \{videos\} --start 2\.2 --keep-video-audio/);
  assert.doesNotMatch(codecopsdCmd, /--turbo/);
});

test('expandCommand expands {prop} and {videos} for character swap', () => {
  const expanded = expandCommand(
    'python {runner} --images {images} --video {videos} --prompt {prompt} --prop {prop} --output-dir {output_dir}',
    {
      inputDir: '/tmp/in',
      outputDir: '/tmp/out',
      images: ['/tmp/in/1.png', '/tmp/in/face.png'],
      videos: ['/tmp/in/guide.mp4'],
      prompt: 'Female in <Picture 1>',
      prop: 'two stacks of pink-red banknotes',
      runner: '/tmp/minimax_h3_character_swap_pipeline.py',
    },
  );
  assert.equal(
    expanded,
    "python '/tmp/minimax_h3_character_swap_pipeline.py' --images '/tmp/in/1.png' '/tmp/in/face.png' --video '/tmp/in/guide.mp4' --prompt 'Female in <Picture 1>' --prop 'two stacks of pink-red banknotes' --output-dir '/tmp/out'",
  );
});

test('buildMiniMaxH3CommandTemplate adds RelayVSR X2 auto-upscale flags when requested', () => {
  const cmd = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    turbo: true,
    turboSteps: 8,
    upscalePreset: 'relayvsr_x2_int8_convrot',
    upscaleShortEdge: 1080,
    upscalePreserveNative: true,
  });
  assert.match(cmd, /--upscale-preset relayvsr_x2_int8_convrot --upscale-short-edge 1080 --upscale-preserve-native --output-dir/);

  const originalNoResize = buildMiniMaxH3CommandTemplate({
    task: 'fl2va',
    upscalePreset: 'relayvsr_x2_original',
  });
  assert.match(originalNoResize, /--upscale-preset relayvsr_x2_original --output-dir/);
  assert.doesNotMatch(originalNoResize, /--upscale-short-edge/);

  const rtxDefault = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
    upscalePreset: 'rtx_vsr_upscale',
  });
  assert.match(rtxDefault, /--upscale-preset rtx_vsr_upscale --output-dir/);
  assert.doesNotMatch(rtxDefault, /--upscale-rtx-quality|--upscale-rtx-size|--upscale-rtx-sharpen/);

  const rtxCustom = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
    upscalePreset: 'rtx_vsr_upscale',
    upscaleRtxQuality: 'high',
    upscaleRtxSize: '2x',
    upscaleRtxSharpen: true,
  });
  assert.match(
    rtxCustom,
    /--upscale-preset rtx_vsr_upscale --upscale-rtx-quality high --upscale-rtx-size 2x --upscale-rtx-sharpen --output-dir/,
  );
});

test('normalizeVideoApiModel and buildMiniMaxH3CommandTemplate support sharp 8-step Sol-Attn FP16 preset', () => {
  const model = normalizeVideoApiModel('minimax-h3-ref2va-8step-sol-fp16');
  assert.equal(model.preset, 'minimax_h3_ref2va_8step_sol_fp16');
  assert.equal(model.task, 'ref2va');
  assert.equal(model.sharp8Step, true);

  const cmd = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    sharp8Step: true,
    guideFirst: true,
    upscalePreset: 'rtx_vsr_upscale',
  });
  assert.match(cmd, /--task ref2va .*--sharp-8step .*--ref-size max --guide-first .*--upscale-preset rtx_vsr_upscale --output-dir/);
  assert.doesNotMatch(cmd, /--codecopsd-extra|--turbo-8step/);

  const denseCmd = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    sharp8Step: true,
    solAttn: false,
  });
  assert.match(denseCmd, /--sharp-8step .*--ref-size max --no-sol-attn --output-dir/);

  const codecopsdFp16Model = normalizeVideoApiModel('minimax-h3-codecopsd-extra-fp16');
  assert.equal(codecopsdFp16Model.preset, 'minimax_h3_codecopsd_extra_fp16');
  assert.equal(codecopsdFp16Model.codecopsdExtra, true);
  assert.equal(codecopsdFp16Model.fp16Vae, true);
  assert.equal(codecopsdFp16Model.solDenseBlocks, '0,1,47,48,49');

  const codecopsdFp16Cmd = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
    fp16Vae: true,
    solDenseBlocks: '0,1,47,48,49',
    ref2vaModel: 'singularity_v1.3',
  });
  assert.match(
    codecopsdFp16Cmd,
    /--codecopsd-extra .*--ref2va-model singularity_v1\.3 --fp16-vae --sol-dense-blocks '0,1,47,48,49' --output-dir/,
  );

  const fl2vaIgnoresRef2vaModel = buildMiniMaxH3CommandTemplate({
    task: 'fl2va',
    ref2vaModel: 'singularity_v1.3',
  });
  assert.doesNotMatch(fl2vaIgnoresRef2vaModel, /--ref2va-model/);

  const codecopsdDefaultNoFaceFusion = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
  });
  assert.doesNotMatch(codecopsdDefaultNoFaceFusion, /--facefusion-hyperswap/);

  const codecopsdWithFaceFusion = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
    facefusionHyperswap: true,
  });
  assert.match(codecopsdWithFaceFusion, /--codecopsd-extra .*--facefusion-hyperswap --output-dir/);

  const codecopsdWithFaceFusionMulti = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
    facefusionHyperswap: true,
    facefusionIdentityMode: 'multi',
  });
  assert.match(
    codecopsdWithFaceFusionMulti,
    /--codecopsd-extra .*--facefusion-hyperswap --facefusion-identity-mode multi --output-dir/,
  );

  const codecopsdWithFaceFusionSingle = buildMiniMaxH3CommandTemplate({
    task: 'ref2va',
    codecopsdExtra: true,
    facefusionHyperswap: true,
    facefusionIdentityMode: 'single',
  });
  assert.match(
    codecopsdWithFaceFusionSingle,
    /--codecopsd-extra .*--facefusion-hyperswap --facefusion-identity-mode single --output-dir/,
  );
});

test('buildSshControlPath produces short deterministic socket paths under /tmp', () => {
  const a = buildSshControlPath({ username: 'root', host: '127.0.0.1', port: 51729, identityPath: '' });
  const b = buildSshControlPath({ username: 'root', host: '127.0.0.1', port: 51729, identityPath: '' });
  const c = buildSshControlPath({ username: 'root', host: '127.0.0.1', port: 51730, identityPath: '' });
  assert.equal(a, b);
  assert.notEqual(a, c);
  assert.ok(a.startsWith('/tmp/gcr-ssh-') && a.endsWith('.sock'));
  assert.ok(a.length < 64);
});

test('buildTarUploadRemoteCommand prepares job dirs and extracts tar stream cleanly', async () => {
  const cmd = buildTarUploadRemoteCommand('/workspace/gpu-jobs/job1', '/workspace/gpu-jobs/job1/input', '/workspace/gpu-jobs/job1/output');
  assert.equal(
    cmd,
    "rm -rf '/workspace/gpu-jobs/job1/input' '/workspace/gpu-jobs/job1/output' && mkdir -p '/workspace/gpu-jobs/job1' '/workspace/gpu-jobs/job1/input' '/workspace/gpu-jobs/job1/output' && tar -xf - -C '/workspace/gpu-jobs/job1'",
  );
  assert.equal(isTransientSshFailure(1, 'ControlSocket /tmp/gcr-ssh-abc.sock already exists, disabling multiplexing'), true);
  assert.equal(isTransientSshFailure(255, 'mux_client_request_session: session request failed'), true);

  // Verify end-to-end tar streaming with symlink staging preserves structure without ._ AppleDouble files.
  const tmp = await fsp.mkdtemp(path.join(os.tmpdir(), 'gcr-tar-test-'));
  try {
    const src = path.join(tmp, 'src');
    const stage = path.join(tmp, 'stage');
    const dest = path.join(tmp, 'dest');
    await fsp.mkdir(src, { recursive: true });
    await fsp.mkdir(path.join(stage, 'input'), { recursive: true });
    await fsp.writeFile(path.join(src, 'script.py'), 'print("ok")\n');
    await fsp.writeFile(path.join(src, 'img.png'), 'PNGDATA');
    await fsp.symlink(path.join(src, 'script.py'), path.join(stage, 'script.py'));
    await fsp.symlink(path.join(src, 'img.png'), path.join(stage, 'input', 'img.png'));

    const tarFlags = process.platform === 'darwin' ? '--no-xattrs -chf -' : '-chf -';
    const extractCmd = buildTarUploadRemoteCommand(dest, path.join(dest, 'input'), path.join(dest, 'output'));
    execFileSync('bash', ['-c', `COPYFILE_DISABLE=1 tar ${tarFlags} -C ${shellQuote(stage)} . | (${extractCmd})`]);

    assert.equal(await fsp.readFile(path.join(dest, 'script.py'), 'utf8'), 'print("ok")\n');
    assert.equal(await fsp.readFile(path.join(dest, 'input', 'img.png'), 'utf8'), 'PNGDATA');
    const destEntries = await fsp.readdir(dest);
    assert.ok(!destEntries.some((name) => name.startsWith('._')));
  } finally {
    await fsp.rm(tmp, { recursive: true, force: true });
  }
});
