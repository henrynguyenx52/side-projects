import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { StringDecoder } from 'node:string_decoder';
import { fileURLToPath } from 'node:url';
import express from 'express';
import multer from 'multer';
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
  parseSshCommand,
  pickPrimaryVideoOutput,
  planVideoOutputRenames,
  safeName,
  selectBackgroundImages,
  shellQuote,
  validateRemoteBase,
} from './remote.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const outputRoot = path.join(rootDir, 'outputs');
const tempRoot = path.join(rootDir, '.tmp');
const cancelJobsPath = path.join(rootDir, 'remote', 'cancel_jobs.py');
const rvmRunnerPath = path.join(rootDir, 'remote', 'rvm_runner.py');
const aigcCleanerPath = path.join(rootDir, 'remote', 'aigc_cleaner.py');
const aigcProfiles = new Map([
  ['aigc_clean', 'synthid'],
  ['aigc_wan', 'wan21-synthid'],
]);
const scail2InstallerPath = path.join(rootDir, 'remote', 'scail2_installer.py');
const scail2PipelinePath = path.join(rootDir, 'remote', 'scail2_pipeline.py');
const compositeScenePath = path.join(rootDir, 'scripts', 'composite_scene.py');
const rifeInterpolatePath = path.join(rootDir, 'remote', 'rife_interpolate.py');
const scail2WorkflowFilename = '22_v4.6_full_15s_fast_low_memory.json';
const scail2WorkflowPath = resolveScail2Workflow(scail2WorkflowFilename);
const scail2ExtendedWorkflowFilename = 'SCAIL2_V52_4090_20S.json';
const scail2V53WorkflowFilename = 'SCAIL2_V53_4090_20S.json';
const scail2FullWorkflowFilename = '22_v4.6_full_15s_fast.json';
const scail2FullWorkflowPath = resolveScail2Workflow(scail2FullWorkflowFilename);
const scail2FullPipelinePath = path.join(rootDir, 'remote', 'scail2_full_pipeline.py');
const scail2V53Presets = ['scail2_run_v53', 'scail2_run_v53_fast'];
const scail2RunPresets = ['scail2_run', 'scail2_run_20s', ...scail2V53Presets, 'scail2_full'];
const scail2InstallPresets = ['scail2_install', 'scail2_full_install'];
const minimaxH3InstallerPath = path.join(rootDir, 'remote', 'minimax_h3_installer.py');
const minimaxH3PipelinePath = path.join(rootDir, 'remote', 'minimax_h3_pipeline.py');
const minimaxH3CharacterSwapPipelinePath = path.join(rootDir, 'remote', 'minimax_h3_character_swap_pipeline.py');
const seedvr2UpscalePipelinePath = path.join(rootDir, 'remote', 'seedvr2_upscale_pipeline.py');
const flashvsrUpscalePipelinePath = path.join(rootDir, 'remote', 'flashvsr_upscale_pipeline.py');
const relayvsrUpscalePipelinePath = path.join(rootDir, 'remote', 'relayvsr_upscale_pipeline.py');
const rtxVsrUpscalePipelinePath = path.join(rootDir, 'remote', 'rtx_vsr_upscale_pipeline.py');
const h3FaceRefinePlusPipelinePath = path.join(rootDir, 'remote', 'h3_facerefine_plus_pipeline.py');
const faceFusionHyperSwapPipelinePath = path.join(rootDir, 'remote', 'facefusion_hyperswap_pipeline.py');
const h3FaceRestorePipelinePath = path.join(rootDir, 'remote', 'h3_face_restore_pipeline.py');
const minimaxH3Fl2vaPresets = ['minimax_h3_fl2va', 'minimax_h3_fl2va_turbo'];
const minimaxH3Ref2vaPresets = [
  'minimax_h3_ref2va',
  'minimax_h3_ref2va_turbo',
  'minimax_h3_ref2va_turbo_8step',
  'minimax_h3_codecopsd_extra',
  'minimax_h3_codecopsd_extra_fp16',
  'minimax_h3_ref2va_8step_sol_fp16',
];
const minimaxH3SwapPresets = ['minimax_h3_character_swap'];
const seedvr2Presets = ['seedvr2_upscale'];
const flashvsrPresets = ['flashvsr_upscale'];
const relayvsrPresets = ['relayvsr_x2_int8_convrot', 'relayvsr_x2_original'];
const h3FaceRestorePresets = ['h3_face_restore'];
const rtxVsrPreset = 'rtx_vsr_upscale';
const h3FaceRefinePlusPresets = ['h3_facerefine_plus'];
const faceFusionPreset = 'facefusion_hyperswap';
const minimaxH3RunPresets = [...minimaxH3Fl2vaPresets, ...minimaxH3Ref2vaPresets];
const minimaxH3InstallPresets = ['minimax_h3_install', 'minimax_h3_install_all'];
await fsp.mkdir(outputRoot, { recursive: true });
await fsp.mkdir(tempRoot, { recursive: true });

const app = express();
const jobs = new Map();
const cloudCancellations = new Map();
const runnerConfigPath = path.join(tempRoot, 'runner-config.json');
const upload = multer({
  dest: tempRoot,
  limits: { fileSize: 2 * 1024 * 1024 * 1024, files: 20 },
});

app.use((req, res, next) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET,POST,OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type,Authorization');
  if (req.method === 'OPTIONS') return res.sendStatus(204);
  next();
});
app.use('/api/v1', express.json({ limit: '64mb' }));
app.use(express.json({ limit: '1mb' }));
app.use(express.static(path.join(rootDir, 'public')));

function resolveScail2Workflow(filename) {
  const legacyPath = path.resolve(rootDir, '..', filename);
  return fs.existsSync(legacyPath) ? legacyPath : path.resolve(rootDir, '..', 'workflows', filename);
}

async function loadRunnerConfig() {
  try {
    const raw = await fsp.readFile(runnerConfigPath, 'utf8');
    const parsed = JSON.parse(raw);
    return {
      sshCommand: typeof parsed.sshCommand === 'string' ? parsed.sshCommand : '',
      remoteBase: typeof parsed.remoteBase === 'string' ? parsed.remoteBase : '/workspace/gpu-jobs',
    };
  } catch {
    return { sshCommand: '', remoteBase: '/workspace/gpu-jobs' };
  }
}

async function saveRunnerConfig(patch) {
  const current = await loadRunnerConfig();
  const next = {
    sshCommand: patch.sshCommand !== undefined ? String(patch.sshCommand).trim() : current.sshCommand,
    remoteBase: patch.remoteBase !== undefined ? String(patch.remoteBase).trim() : current.remoteBase,
  };
  await fsp.writeFile(runnerConfigPath, JSON.stringify(next, null, 2) + '\n', 'utf8');
  return next;
}

const STATUS_PROGRESS = {
  queued: [2, 'Đang xếp hàng'],
  removing_background: [4, 'Đang tách nền ảnh trên máy local'],
  connecting: [6, 'Đang kết nối SSH'],
  preparing: [12, 'Kiểm tra môi trường GPU'],
  uploading: [18, 'Đang upload video lên GPU'],
  running: [45, 'Model đang chạy'],
  cleaning: [20, 'Đang chuẩn bị xoá AIGC'],
  downloading: [96, 'Đang tải kết quả về máy'],
  cancelling: [0, 'Đang dừng các tiến trình trên GPU cloud'],
  completed: [100, 'Hoàn tất'],
};

function publicJob(job) {
  const videoFile = pickPrimaryVideoOutput(job.outputs);
  const videoUrl = videoFile
    ? `/api/jobs/${encodeURIComponent(job.id)}/files/${videoFile.split('/').map(encodeURIComponent).join('/')}`
    : null;
  return {
    id: job.id,
    status: job.status,
    preset: job.preset,
    createdAt: job.createdAt,
    updatedAt: job.updatedAt,
    remoteJobDir: job.remoteJobDir,
    error: job.error,
    cancelCleanupPending: job.cancelCleanupPending,
    progress: job.progress || { percent: 0, stage: 'Chờ chạy', etaSeconds: null, updatedAt: job.updatedAt },
    outputs: job.outputs,
    videoFile,
    videoUrl,
    logs: job.logs.slice(-500),
  };
}

function log(job, message, stream = 'info') {
  const entry = { time: new Date().toISOString(), stream, message: String(message).replace(/\r$/, '') };
  job.logs.push(entry);
  job.updatedAt = entry.time;
  for (const response of job.listeners) response.write(`data: ${JSON.stringify({ type: 'log', entry })}\n\n`);
}

function setProgress(job, progress) {
  if (job.cancelled) return;
  const updatedAt = new Date().toISOString();
  job.progress = {
    percent: progress.percent,
    stage: progress.stage,
    etaSeconds: typeof progress.etaSeconds === 'number' ? progress.etaSeconds : null,
    updatedAt,
  };
  job.updatedAt = updatedAt;
  for (const response of job.listeners) response.write(`data: ${JSON.stringify({ type: 'status', job: publicJob(job) })}\n\n`);
}

function setStatus(job, status, extra = {}) {
  const now = new Date().toISOString();
  const preset = STATUS_PROGRESS[status];
  let nextProgress = job.progress;
  if (status === 'failed') {
    nextProgress = { percent: job.progress?.percent ?? 0, stage: extra.stage ?? 'Thất bại', etaSeconds: null, updatedAt: now };
  } else if (status === 'cancelling') {
    nextProgress = { percent: job.progress?.percent ?? 0, stage: preset[1], etaSeconds: null, updatedAt: now };
  } else if (status === 'completed') {
    nextProgress = { percent: 100, stage: 'Hoàn tất', etaSeconds: 0, updatedAt: now };
  } else if (preset) {
    const keepGranular = status === 'cleaning' && (job.progress?.percent ?? 0) > preset[0];
    if (!keepGranular) nextProgress = { percent: preset[0], stage: preset[1], etaSeconds: null, updatedAt: now };
  }
  Object.assign(job, extra, { status, updatedAt: now, progress: nextProgress });
  for (const response of job.listeners) response.write(`data: ${JSON.stringify({ type: 'status', job: publicJob(job) })}\n\n`);
}

const MAX_SSH_RECONNECT_ATTEMPTS = 120;
const MAX_SCP_RETRY_ATTEMPTS = 8;
let activeJobCount = 0;
let caffeinateChild = null;

function retainMacAwake() {
  activeJobCount += 1;
  if (process.platform !== 'darwin' || caffeinateChild) return;
  try {
    // Prevent idle sleep while screen is off; manual lid-close sleep is handled via detached GPU + reconnect.
    caffeinateChild = spawn('caffeinate', ['-i', '-w', String(process.pid)], { stdio: 'ignore' });
    caffeinateChild.on('error', () => { caffeinateChild = null; });
    caffeinateChild.on('exit', () => { caffeinateChild = null; });
  } catch {
    caffeinateChild = null;
  }
}

function releaseMacAwake() {
  activeJobCount = Math.max(0, activeJobCount - 1);
  if (activeJobCount === 0 && caffeinateChild && caffeinateChild.exitCode === null) {
    caffeinateChild.kill('SIGTERM');
    caffeinateChild = null;
  }
}

function sshControlArgs(config) {
  if (process.platform === 'win32') return [];
  return [
    '-o', 'ControlMaster=auto',
    '-o', `ControlPath=${buildSshControlPath(config)}`,
    '-o', 'ControlPersist=120',
  ];
}

async function resetSshControlMaster(config) {
  if (process.platform === 'win32' || !config?.host || !config?.username) return;
  const controlPath = buildSshControlPath(config);
  try {
    await runProcess(
      'ssh',
      ['-O', 'exit', '-o', `ControlPath=${controlPath}`, `${config.username}@${config.host}`],
      () => { },
      () => { },
      null,
      false,
      5_000,
    );
  } catch {
    // Ignore stale/non-existent control master errors.
  }
  await fsp.rm(controlPath, { force: true }).catch(() => { });
}

function sshArgs(config) {
  const args = [
    '-p', String(config.port),
    '-o', 'BatchMode=yes',
    '-o', 'ConnectTimeout=15',
    '-o', 'TCPKeepAlive=yes',
    '-o', 'ServerAliveInterval=30',
    '-o', 'ServerAliveCountMax=6',
    '-o', 'StrictHostKeyChecking=accept-new',
    '-o', 'Compression=no',
    '-o', 'IPQoS=throughput',
    ...sshControlArgs(config),
  ];
  if (config.identityPath) args.push('-i', config.identityPath);
  return args;
}

function scpArgs(config) {
  const args = [
    '-P', String(config.port),
    '-o', 'BatchMode=yes',
    '-o', 'ConnectTimeout=15',
    '-o', 'TCPKeepAlive=yes',
    '-o', 'ServerAliveInterval=30',
    '-o', 'ServerAliveCountMax=6',
    '-o', 'StrictHostKeyChecking=accept-new',
    '-o', 'Compression=no',
    '-o', 'IPQoS=throughput',
    ...sshControlArgs(config),
  ];
  if (config.identityPath) args.push('-i', config.identityPath);
  return args;
}

function runProcess(program, args, onStdout = () => { }, onStderr = () => { }, job = null, rawStdout = false, timeout = 0) {
  if (job?.cancelled) return Promise.resolve({ code: 130, signal: 'SIGTERM' });
  return new Promise((resolve, reject) => {
    const child = spawn(program, args, { stdio: ['ignore', 'pipe', 'pipe'], timeout });
    if (job) job.activeChild = child;
    child.stdout.on('data', (data) => onStdout(rawStdout ? data : data.toString()));
    child.stderr.on('data', (data) => onStderr(data.toString()));
    child.once('error', (err) => {
      if (job && job.activeChild === child) job.activeChild = null;
      reject(err);
    });
    child.once('close', (code, signal) => {
      if (job && job.activeChild === child) job.activeChild = null;
      resolve({ code: code ?? 1, signal });
    });
  });
}

function execRemote(config, command, onStdout = () => { }, onStderr = () => { }, job = null, rawStdout = false, timeout = 0) {
  const target = `${config.username}@${config.host}`;
  return runProcess('ssh', [...sshArgs(config), target, command], onStdout, onStderr, job, rawStdout, timeout);
}

function cancellableSleep(job, delayMs) {
  if (job?.cancelled) return Promise.resolve();
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      if (job) job.wakeCancel = null;
      resolve();
    }, delayMs);
    if (job) {
      job.wakeCancel = () => {
        clearTimeout(timer);
        job.wakeCancel = null;
        resolve();
      };
    }
  });
}

async function execRemoteWithRetry(job, command, onStdout = () => { }, rawStdout = false, timeout = 0) {
  let attempt = 0;
  while (!job.cancelled) {
    let stderr = '';
    const result = await execRemote(
      job.ssh,
      command,
      onStdout,
      (chunk) => { stderr += chunk; },
      job,
      rawStdout,
      timeout,
    );
    if (job.cancelled || result.code === 0) return { ...result, stderr };
    if (!isTransientSshFailure(result.code, stderr) || attempt >= MAX_SSH_RECONNECT_ATTEMPTS) {
      return { ...result, stderr };
    }
    attempt += 1;
    await resetSshControlMaster(job.ssh);
    if (attempt === 1) {
      log(job, `Kết nối SSH tạm gián đoạn (${stderr.trim() || `exit ${result.code}`}), đang thử lại…`, 'stderr');
    }
    await cancellableSleep(job, Math.min(15_000, 3000 * attempt));
  }
  return { code: 130, signal: 'SIGTERM', stderr: 'Cancelled' };
}

async function execRemoteJob(job, command, tag = 'main') {
  const decoder = new StringDecoder('utf8');
  let byteOffset = 0;
  const stdoutReader = createLineReader((line) => {
    const progress = parseAigcProgressLine(line);
    if (progress) {
      setProgress(job, progress);
      return;
    }
    log(job, line, 'stdout');
  });

  const detached = buildDetachedLaunchCommand({ remoteJobDir: job.remoteJobDir, tag, command });
  const launching = execRemoteWithRetry(job, detached.launchCommand, undefined, false, 20_000);
  job.launching = launching;
  let launch;
  try {
    launch = await launching;
  } finally {
    job.launching = null;
  }
  if (job.cancelled) return { code: 130, signal: 'SIGTERM' };
  if (launch.code !== 0) {
    throw new Error(`Không khởi chạy được tiến trình ngầm trên GPU: ${launch.stderr.trim() || `exit ${launch.code}`}`);
  }
  let consecutiveDisconnects = 0;
  let reconnecting = false;
  while (!job.cancelled) {
    const followCommand = buildDetachedFollowCommand({
      logFile: detached.logFile,
      pidFile: detached.pidFile,
      exitFile: detached.exitFile,
      byteOffset,
    });
    const sessionStartedAt = Date.now();
    const offsetAtStart = byteOffset;
    let stderr = '';
    const follow = await execRemote(
      job.ssh,
      followCommand,
      (chunk) => {
        if (reconnecting) {
          reconnecting = false;
          consecutiveDisconnects = 0;
          log(job, 'Đã kết nối lại SSH với GPU, tiếp tục theo dõi log');
        }
        byteOffset += chunk.length;
        stdoutReader.push(decoder.write(chunk));
      },
      (chunk) => { stderr += chunk; },
      job,
      true,
    );
    if (job.cancelled) {
      stdoutReader.flush();
      return { code: 130, signal: 'SIGTERM' };
    }
    if (follow.code === 0) {
      if (reconnecting) log(job, 'Đã kết nối lại SSH với GPU (tiến trình đã chạy xong)');
      const tailRes = await execRemoteWithRetry(
        job,
        buildDetachedTailCommand({ logFile: detached.logFile, byteOffset }),
        (chunk) => {
          byteOffset += chunk.length;
          stdoutReader.push(decoder.write(chunk));
        },
        true,
      );
      if (job.cancelled) return { code: 130, signal: 'SIGTERM' };
      if (tailRes.code !== 0) {
        throw new Error(`Không đọc được phần log cuối từ GPU: ${tailRes.stderr.trim() || `exit ${tailRes.code}`}`);
      }
      const trailing = decoder.end();
      if (trailing) stdoutReader.push(trailing);
      stdoutReader.flush();

      let exitText = '';
      const exitRes = await execRemoteWithRetry(
        job,
        `cat ${shellQuote(detached.exitFile)}`,
        (chunk) => { exitText += chunk; },
      );
      if (job.cancelled) return { code: 130, signal: 'SIGTERM' };
      if (exitRes.code !== 0) {
        throw new Error(`Không đọc được exit code từ GPU: ${exitRes.stderr.trim() || `exit ${exitRes.code}`}`);
      }
      const parsedCode = Number.parseInt(exitText.trim(), 10);
      return { code: Number.isInteger(parsedCode) ? parsedCode : 1, signal: null };
    }
    if (follow.code === 2) {
      throw new Error('Không tìm thấy log/tiến trình trên GPU (instance có thể đã bị restart hoặc xoá workspace)');
    }

    const madeProgress = byteOffset > offsetAtStart || (Date.now() - sessionStartedAt) >= 5000;
    consecutiveDisconnects = madeProgress ? 1 : consecutiveDisconnects + 1;
    if (consecutiveDisconnects === 1 || !reconnecting) {
      reconnecting = true;
      log(
        job,
        `Mất kết nối SSH (${stderr.trim() || `exit ${follow.code}`}) — job vẫn đang chạy ngầm trên GPU, tự kết nối lại…`,
        'stderr',
      );
    }
    if (consecutiveDisconnects >= MAX_SSH_RECONNECT_ATTEMPTS) {
      throw new Error(`Mất kết nối SSH quá lâu (${consecutiveDisconnects} lần thử lại không thành công)`);
    }
    await resetSshControlMaster(job.ssh);
    await cancellableSleep(job, Math.min(15_000, 3000 * consecutiveDisconnects));
  }
  return { code: 130, signal: 'SIGTERM' };
}

async function uploadFile(config, localPath, remotePath, job) {
  let stderr = '';
  const target = `${config.username}@${config.host}:${remotePath}`;
  const result = await runProcess('scp', [...scpArgs(config), localPath, target], () => { }, (chunk) => { stderr += chunk; }, job);
  if (result.code !== 0) throw new Error(`SCP upload thất bại: ${stderr.trim() || `exit ${result.code}`}`);
}

async function runTarSshUpload(config, stageDir, remoteCmd, job) {
  if (job?.cancelled) return { code: 130, stderr: 'Cancelled' };
  return new Promise((resolve, reject) => {
    const tarArgs = process.platform === 'darwin'
      ? ['--no-xattrs', '-chf', '-', '-C', stageDir, '.']
      : ['-chf', '-', '-C', stageDir, '.'];
    const tarEnv = { ...process.env, COPYFILE_DISABLE: '1' };
    const target = `${config.username}@${config.host}`;
    const tarChild = spawn('tar', tarArgs, { stdio: ['ignore', 'pipe', 'pipe'], env: tarEnv });
    const sshChild = spawn('ssh', [...sshArgs(config), target, remoteCmd], { stdio: ['pipe', 'ignore', 'pipe'] });
    const handle = {
      kill(signal = 'SIGTERM') {
        try { tarChild.kill(signal); } catch { /* ignore */ }
        try { sshChild.kill(signal); } catch { /* ignore */ }
      },
    };
    if (job) job.activeChild = handle;

    let tarStderr = '';
    let sshStderr = '';
    let tarCode = null;
    let sshCode = null;
    let settled = false;

    const finish = (err) => {
      if (settled) return;
      settled = true;
      if (job && job.activeChild === handle) job.activeChild = null;
      if (err) {
        handle.kill('SIGTERM');
        reject(err);
        return;
      }
      const stderr = [sshStderr.trim(), tarStderr.trim()].filter(Boolean).join(' | ');
      const code = sshCode !== 0 ? (sshCode ?? 1) : (tarCode ?? 0);
      resolve({ code, stderr });
    };

    tarChild.stderr.on('data', (chunk) => { tarStderr += chunk.toString(); });
    sshChild.stderr.on('data', (chunk) => { sshStderr += chunk.toString(); });
    sshChild.stdin.on('error', (err) => {
      if (err.code !== 'EPIPE') sshStderr += `\n${err.message}`;
    });
    tarChild.stdout.on('error', (err) => {
      if (err.code !== 'EPIPE') tarStderr += `\n${err.message}`;
    });
    tarChild.stdout.pipe(sshChild.stdin);

    tarChild.once('error', (err) => finish(err));
    sshChild.once('error', (err) => finish(err));
    tarChild.once('close', (code) => {
      tarCode = code ?? 1;
      if (sshCode !== null) finish(null);
    });
    sshChild.once('close', (code) => {
      sshCode = code ?? 1;
      if (sshCode !== 0 && tarCode === null) {
        try { tarChild.kill('SIGTERM'); } catch { /* ignore */ }
      }
      if (tarCode !== null) finish(null);
    });
  });
}

async function uploadFilesBatch(config, remoteJobDir, inputDir, outputDir, entries, job) {
  if (!entries.length) {
    let mkdirError = '';
    const mkdir = await execRemote(
      config,
      `rm -rf ${shellQuote(inputDir)} ${shellQuote(outputDir)} && mkdir -p ${shellQuote(remoteJobDir)} ${shellQuote(inputDir)} ${shellQuote(outputDir)}`,
      undefined,
      (chunk) => { mkdirError += chunk; },
      job,
    );
    if (mkdir.code !== 0) throw new Error(mkdirError.trim() || 'Không tạo được remote job directory');
    return { files: 0, bytes: 0, seconds: 0 };
  }

  const stageDir = await fsp.mkdtemp(path.join(tempRoot, 'upload-stage-'));
  let totalBytes = 0;
  try {
    for (const entry of entries) {
      const rel = path.posix.relative(remoteJobDir, entry.remotePath);
      if (!rel || rel.startsWith('..') || path.posix.isAbsolute(rel)) {
        throw new Error(`Đường dẫn upload không hợp lệ: ${entry.remotePath}`);
      }
      const stat = await fsp.stat(entry.localPath);
      totalBytes += stat.size;
      const stagedPath = path.join(stageDir, ...rel.split('/'));
      await fsp.mkdir(path.dirname(stagedPath), { recursive: true });
      await fsp.rm(stagedPath, { force: true });
      await fsp.symlink(path.resolve(entry.localPath), stagedPath);
    }

    const remoteCmd = buildTarUploadRemoteCommand(remoteJobDir, inputDir, outputDir);
    const startedAt = performance.now();
    let result = await runTarSshUpload(config, stageDir, remoteCmd, job);
    if (!job?.cancelled && result.code !== 0 && isTransientSshFailure(result.code, result.stderr)) {
      await resetSshControlMaster(config);
      log(job, `Kết nối SSH upload tạm gián đoạn (${result.stderr || `exit ${result.code}`}), đang thử lại…`, 'stderr');
      result = await runTarSshUpload(config, stageDir, remoteCmd, job);
    }
    if (job?.cancelled) return { files: entries.length, bytes: totalBytes, seconds: 0 };
    if (result.code !== 0) {
      throw new Error(`Upload gói tar/SSH thất bại: ${result.stderr || `exit ${result.code}`}`);
    }
    const seconds = Math.max((performance.now() - startedAt) / 1000, 0.001);
    return { files: entries.length, bytes: totalBytes, seconds };
  } finally {
    await fsp.rm(stageDir, { recursive: true, force: true }).catch(() => { });
  }
}

async function listLocalOutputs(localDir, relative = '') {
  const entries = await fsp.readdir(localDir, { withFileTypes: true });
  const outputs = [];
  for (const entry of entries) {
    const name = entry.name;
    const localPath = path.join(localDir, name);
    const relPath = relative ? `${relative}/${name}` : name;
    if (entry.isDirectory()) {
      outputs.push(...await listLocalOutputs(localPath, relPath));
    } else if (entry.isFile()) {
      const stat = await fsp.stat(localPath);
      outputs.push({ name: relPath, size: stat.size });
    }
  }
  return outputs;
}

async function renameDownloadedVideoOutputs(localDir, outputs, timestamp) {
  const renames = planVideoOutputRenames(outputs, timestamp);
  if (!renames.length) return outputs;
  for (const { from, to } of renames) {
    const fromPath = path.join(localDir, ...from.split('/'));
    const toPath = path.join(localDir, ...to.split('/'));
    await fsp.rename(fromPath, toPath);
  }
  return listLocalOutputs(localDir);
}

async function downloadDirectory(config, remoteDir, localDir, job = null) {
  await fsp.mkdir(localDir, { recursive: true });
  let stderr = '';
  const target = `${config.username}@${config.host}:${remoteDir}/.`;
  const startedAt = Date.now();
  const result = await runProcess('scp', ['-r', ...scpArgs(config), target, localDir], () => { }, (chunk) => { stderr += chunk; }, job);
  if (result.code !== 0) {
    const error = new Error(`SCP download thất bại: ${stderr.trim() || `exit ${result.code}`}`);
    error.transient = isTransientSshFailure(result.code, stderr);
    throw error;
  }
  const initialOutputs = await listLocalOutputs(localDir);
  const outputs = await renameDownloadedVideoOutputs(localDir, initialOutputs, formatLocalDateTime24h());
  const bytes = outputs.reduce((total, file) => total + file.size, 0);
  const seconds = Math.max((Date.now() - startedAt) / 1000, 0.001);
  return { outputs, bytes, seconds };
}

async function downloadDirectoryWithRetry(job, remoteDir, localDir) {
  for (let attempt = 0; !job.cancelled; attempt += 1) {
    try {
      return await downloadDirectory(job.ssh, remoteDir, localDir, job);
    } catch (error) {
      if (job.cancelled || !error.transient || attempt >= MAX_SCP_RETRY_ATTEMPTS) throw error;
      await resetSshControlMaster(job.ssh);
      log(job, `Tải output qua SCP bị gián đoạn (${error.message}), thử lại…`, 'stderr');
      await cancellableSleep(job, Math.min(15_000, 3000 * (attempt + 1)));
    }
  }
  throw new Error('Job đã bị huỷ theo yêu cầu');
}

function resolveSshCommandText(body, savedConfig) {
  return (body?.sshCommand && String(body.sshCommand).trim()) || savedConfig?.sshCommand || '';
}

function sshConfigFromCommandText(sshCommand) {
  if (sshCommand?.trim()) {
    const parsed = parseSshCommand(sshCommand);
    let identityFile = parsed.identityFile;

    if (identityFile.startsWith('~/')) identityFile = path.join(os.homedir(), identityFile.slice(2));
    if (identityFile) {
      identityFile = path.resolve(identityFile);
      return { ...parsed, identityPath: identityFile };
    }
    return { ...parsed, identityPath: '' };
  }

  throw new Error('Cần paste nguyên lệnh SSH direct (hoặc lưu trước trong GPU Cloud Runner UI)');
}

function sshConfigFromBody(body, savedConfig = null) {
  return sshConfigFromCommandText(resolveSshCommandText(body, savedConfig));
}

function localJobOutputDir(id) {
  return path.join(outputRoot, id.slice(0, 'dd-mm-yyyy'.length), id);
}

function createJobRecord({ ssh, remoteBase, preset, cleanAigc, skipSetup = false, commandTemplate, prompt, prop = '', files, imageTempNames, sceneImageTempNames = new Set(), audioTempNames = new Set(), removeBackground }) {
  if (cloudCancellations.has(cloudKey(ssh))) {
    throw new Error('GPU cloud đang hủy job. Hãy chờ quá trình hủy hoàn tất.');
  }
  const id = createUniqueTimestampId(
    (candidate) => jobs.has(candidate)
      || fs.existsSync(localJobOutputDir(candidate))
      || fs.existsSync(path.join(outputRoot, candidate)),
  );
  const job = {
    id,
    status: 'queued',
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    ssh,
    remoteBase,
    remoteJobDir: `${remoteBase}/${id}`,
    preset,
    cleanAigc: Boolean(cleanAigc),
    skipSetup,
    commandTemplate,
    prompt: prompt || '',
    prop: prop || '',
    files,
    backgroundImages: selectBackgroundImages(removeBackground, files.filter(file => imageTempNames.has(file.filename))),
    imageTempNames,
    sceneImageTempNames,
    audioTempNames,
    activeChild: null,
    wakeCancel: null,
    launching: null,
    cancelled: false,
    cancelCleanupPending: false,
    logs: [],
    listeners: new Set(),
    progress: { percent: 2, stage: 'Đang xếp hàng', etaSeconds: null, updatedAt: new Date().toISOString() },
    outputs: [],
    error: null,
  };
  jobs.set(id, job);
  void runJob(job);
  return job;
}

async function materializeApiImage(input, fallbackName) {
  const extFromUrl = (raw) => {
    const clean = String(raw || '').split('?')[0].split('#')[0];
    const ext = path.extname(clean).toLowerCase();
    return ext && /^\.[a-z0-9]{2,5}$/.test(ext) ? ext : (path.extname(fallbackName) || '.png');
  };
  let decoded;
  if (typeof input === 'string' && /^https?:\/\//i.test(input.trim())) {
    const response = await fetch(input.trim());
    if (!response.ok) throw new Error(`Không tải được ảnh tham chiếu từ URL: HTTP ${response.status}`);
    const buffer = Buffer.from(await response.arrayBuffer());
    decoded = { buffer, originalname: safeName(`${path.parse(fallbackName).name}${extFromUrl(input)}`) };
  } else if (input && typeof input === 'object' && input.type === 'url' && typeof input.url === 'string') {
    const response = await fetch(input.url);
    if (!response.ok) throw new Error(`Không tải được ảnh tham chiếu từ URL: HTTP ${response.status}`);
    const buffer = Buffer.from(await response.arrayBuffer());
    const name = input.name ? safeName(path.basename(input.name)) : safeName(`${path.parse(fallbackName).name}${extFromUrl(input.url)}`);
    decoded = { buffer, originalname: name };
  } else {
    decoded = parseDataUrlOrBase64(input, fallbackName);
  }
  if (!decoded.buffer.length) throw new Error('Ảnh tham chiếu trống');
  const filename = `api-${Date.now().toString(36)}-${crypto.randomBytes(4).toString('hex')}-${decoded.originalname}`;
  const filePath = path.join(tempRoot, filename);
  await fsp.writeFile(filePath, decoded.buffer);
  return {
    path: filePath,
    filename,
    originalname: decoded.originalname,
    size: decoded.buffer.length,
  };
}

app.get('/api/config', async (_req, res) => {
  const config = await loadRunnerConfig();
  res.json({ ...config, configured: Boolean(config.sshCommand), supportsRemoveBackground: true });
});

app.post('/api/config', async (req, res) => {
  try {
    const current = await loadRunnerConfig();
    const sshCommand = resolveSshCommandText(req.body, current);
    if (sshCommand) sshConfigFromCommandText(sshCommand);
    const remoteBase = validateRemoteBase(req.body.remoteBase || current.remoteBase || '/workspace/gpu-jobs');
    const saved = await saveRunnerConfig({ sshCommand, remoteBase });
    res.json({ ok: true, ...saved, configured: Boolean(saved.sshCommand) });
  } catch (error) {
    res.status(400).json({ ok: false, error: error.message });
  }
});

app.post('/api/ssh/test', async (req, res) => {
  try {
    const saved = await loadRunnerConfig();
    const sshCommand = resolveSshCommandText(req.body, saved);
    const config = sshConfigFromCommandText(sshCommand);
    let details = '';
    let stderr = '';
    const result = await execRemote(
      config,
      'if command -v nvidia-smi >/dev/null; then nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; else printf "nvidia-smi not found"; fi',
      (chunk) => { details += chunk; },
      (chunk) => { stderr += chunk; },
    );
    if (result.code !== 0) throw new Error(stderr.trim() || `SSH exit ${result.code}`);
    await saveRunnerConfig({ sshCommand });
    res.json({ ok: true, message: `Direct SSH qua system route thành công · ${details.trim()}` });
  } catch (error) {
    res.status(400).json({ ok: false, error: error.message });
  }
});

app.get('/api/v1/models', (_req, res) => {
  const flCapabilities = {
    mode: ['text', 'singleImage', 'endFrameOptional', 'startFrameOptional', 'startEndRequired'],
    audio: true,
    durationResolutionMap: [{ duration: [5, 7, 8, 10, 12, 15], resolution: ['768p'] }],
  };
  const refCapabilities = {
    mode: ['imageReference:9', 'audioReference:3', 'text'],
    audio: true,
    durationResolutionMap: [{ duration: [5, 7, 8, 10, 12, 15], resolution: ['768p'] }],
  };
  res.json({
    data: [
      { id: 'minimax-h3-fl2va-turbo', label: 'MiniMax H3 FL2VA · Turbo (8 steps + Audio)', type: 'video', modelInfo: flCapabilities },
      { id: 'minimax-h3-fl2va', label: 'MiniMax H3 FL2VA · Standard (20 steps + Audio)', type: 'video', modelInfo: flCapabilities },
      { id: 'minimax-h3-ref2va-turbo', label: 'MiniMax H3 Ref2VA · Turbo (4 steps · Khoá nhân vật)', type: 'video', modelInfo: refCapabilities },
      { id: 'minimax-h3-ref2va-turbo-8step', label: 'MiniMax H3 Ref2VA · Turbo (8 steps · 768p Khoá nhân vật)', type: 'video', modelInfo: refCapabilities },
      { id: 'minimax-h3-codecopsd-extra', label: 'MiniMax H3 Ref2VA · CodecOPSD Extra (6 steps · Thay nền + Audio)', type: 'video', modelInfo: refCapabilities },
      { id: 'minimax-h3-ref2va', label: 'MiniMax H3 Ref2VA · Standard (20 steps · Khoá nhân vật)', type: 'video', modelInfo: refCapabilities },
    ],
  });
});

app.post('/api/v1/video/generations', async (req, res) => {
  const uploaded = [];
  try {
    const savedConfig = await loadRunnerConfig();
    const sshCommand = resolveSshCommandText(req.body, savedConfig);
    const ssh = sshConfigFromCommandText(sshCommand);
    const remoteBase = validateRemoteBase(req.body?.remoteBase || savedConfig.remoteBase || `/home/${ssh.username}/gpu-jobs`);
    const prompt = String(req.body?.prompt || '').trim();
    const { preset, task, turbo, turboSteps, codecopsdExtra, sharp8Step, fp16Vae, solDenseBlocks, modelId } = normalizeVideoApiModel(req.body?.model);
    const duration = req.body?.duration ?? 7;
    const precision = req.body?.precision ?? 'auto';
    const ref2vaModel = req.body?.ref2vaModel ?? 'base';
    const ratio = req.body?.ratio ?? '';
    const refSize = req.body?.refSize ?? 'max';
    const guideFirst = req.body?.guideFirst === true || req.body?.guideFirst === 'true';
    const codecopsdEnabled = req.body?.codecopsdEnabled !== false && req.body?.codecopsdEnabled !== 'false';
    const solAttn = req.body?.solAttn !== false && req.body?.solAttn !== 'false';
    const codecPruning = req.body?.codecPruning ?? 'default';
    const dropRate = req.body?.dropRate ?? 66;
    const pictureSize = req.body?.pictureSize ?? 'adjusted';
    const videoSize = req.body?.videoSize ?? 'adjusted';
    const vlmPrecision = req.body?.vlmPrecision ?? 'bf16';
    const gpuVideoEncode = req.body?.gpuVideoEncode !== false && req.body?.gpuVideoEncode !== 'false';
    const generateAudio = req.body?.generateAudio !== false && req.body?.generateAudio !== 'false';
    const keepVideoAudio = req.body?.keepVideoAudio === true || req.body?.keepVideoAudio === 'true';
    const facefusionHyperswap = req.body?.facefusionHyperswap === true || req.body?.facefusionHyperswap === 'true';
    const facefusionIdentityMode = req.body?.facefusionIdentityMode ?? 'auto';
    const startSeconds = req.body?.start ?? 0;
    const upscalePreset = req.body?.upscalePreset ?? 'none';
    const upscaleShortEdge = req.body?.upscaleShortEdge ?? 0;
    const upscalePreserveNative = req.body?.upscalePreserveNative === true || req.body?.upscalePreserveNative === 'true';
    const upscaleRtxQuality = req.body?.upscaleRtxQuality ?? 'ultra';
    const upscaleRtxSize = req.body?.upscaleRtxSize ?? 'short-edge';
    const upscaleRtxSharpen = req.body?.upscaleRtxSharpen === true || req.body?.upscaleRtxSharpen === 'true';
    const rawVideos = Array.isArray(req.body?.videos) ? req.body.videos : [];
    if (rawVideos.length && task !== 'ref2va') {
      throw new Error('Chỉ model Ref2VA mới hỗ trợ video tham chiếu (<Video 1..3>)');
    }
    if (rawVideos.length > 3) {
      throw new Error('MiniMax H3 Ref2VA chỉ nhận tối đa 3 video tham chiếu (<Video 1..3>)');
    }
    const rawAudios = Array.isArray(req.body?.audios) ? req.body.audios : [];
    if (rawAudios.length && task !== 'ref2va') {
      throw new Error('Chỉ model Ref2VA mới hỗ trợ audio tham chiếu khoá giọng (<Audio 1..3>)');
    }
    if (rawAudios.length > 3) {
      throw new Error('MiniMax H3 Ref2VA chỉ nhận tối đa 3 audio khoá giọng (<Audio 1..3>)');
    }
    const commandTemplate = buildMiniMaxH3CommandTemplate({
      task,
      duration,
      turbo,
      turboSteps,
      codecopsdExtra: Boolean(codecopsdExtra),
      sharp8Step: Boolean(sharp8Step),
      codecopsdEnabled,
      solAttn,
      solDenseBlocks: req.body?.solDenseBlocks ?? solDenseBlocks ?? '',
      fp16Vae: Boolean(fp16Vae || req.body?.fp16Vae === true || req.body?.fp16Vae === 'true'),
      codecPruning,
      dropRate,
      pictureSize,
      videoSize,
      vlmPrecision,
      gpuVideoEncode,
      generateAudio,
      keepVideoAudio,
      facefusionHyperswap,
      facefusionIdentityMode,
      precision,
      ref2vaModel,
      ratio,
      refSize,
      guideFirst,
      hasVideos: rawVideos.length > 0,
      hasAudios: rawAudios.length > 0,
      startSeconds,
      upscalePreset,
      upscaleShortEdge,
      upscalePreserveNative,
      upscaleRtxQuality,
      upscaleRtxSize,
      upscaleRtxSharpen,
    });

    const frameInputs = [];
    const maxImages = task === 'ref2va' ? 9 : 2;
    if (task === 'ref2va') {
      if (Array.isArray(req.body?.images)) {
        if (req.body.images.length > maxImages) {
          throw new Error(`MiniMax H3 Ref2VA chỉ nhận tối đa ${maxImages} ảnh tham chiếu`);
        }
        for (const [idx, item] of req.body.images.entries()) {
          frameInputs.push([`ref_${idx}.png`, item]);
        }
      } else {
        if (req.body?.firstFrame) frameInputs.push(['ref_0.png', req.body.firstFrame]);
        if (req.body?.lastFrame) frameInputs.push(['ref_1.png', req.body.lastFrame]);
      }
    } else {
      if (req.body?.firstFrame) frameInputs.push(['first_frame.png', req.body.firstFrame]);
      if (req.body?.lastFrame) frameInputs.push(['last_frame.png', req.body.lastFrame]);
      if (!frameInputs.length && Array.isArray(req.body?.images)) {
        if (req.body.images.length > maxImages) {
          throw new Error('MiniMax H3 FL2VA chỉ nhận tối đa 2 ảnh (First Frame và Last Frame)');
        }
        for (const [idx, item] of req.body.images.entries()) {
          frameInputs.push([idx === 0 ? 'first_frame.png' : 'last_frame.png', item]);
        }
      }
    }
    if (!frameInputs.length && !rawVideos.length && !rawAudios.length && !prompt) {
      throw new Error('Cần nhập Prompt khi chạy MiniMax H3 không có ảnh/video/audio tham chiếu (T2VA)');
    }
    const imageTempNames = new Set();
    const audioTempNames = new Set();
    for (const [fallbackName, item] of frameInputs) {
      const materialized = await materializeApiImage(item, fallbackName);
      uploaded.push(materialized);
      imageTempNames.add(materialized.filename);
    }
    for (const [idx, item] of rawVideos.entries()) {
      const materialized = await materializeApiImage(item, `ref_video_${idx}.mp4`);
      uploaded.push(materialized);
    }
    for (const [idx, item] of rawAudios.entries()) {
      const materialized = await materializeApiImage(item, `voice_${idx}.wav`);
      uploaded.push(materialized);
      audioTempNames.add(materialized.filename);
    }

    await saveRunnerConfig({ sshCommand, remoteBase });
    const job = createJobRecord({
      ssh,
      remoteBase,
      preset,
      cleanAigc: req.body?.cleanAigc === true || req.body?.cleanAigc === 'true',
      skipSetup: req.body?.skipSetup === true || req.body?.skipSetup === 'true',
      commandTemplate,
      prompt,
      files: uploaded,
      removeBackground: req.body.removeBackground,
      imageTempNames,
      audioTempNames,
    });
    res.status(202).json({
      id: job.id,
      model: modelId,
      status: job.status,
      statusUrl: `/api/jobs/${job.id}`,
      eventsUrl: `/api/jobs/${job.id}/events`,
      job: publicJob(job),
    });
  } catch (error) {
    await Promise.all(uploaded.map((file) => fsp.rm(file.path, { force: true })));
    res.status(400).json({ error: error.message });
  }
});

app.post('/api/jobs', upload.fields([{ name: 'images', maxCount: 10 }, { name: 'sceneImage', maxCount: 1 }, { name: 'videos', maxCount: 10 }, { name: 'audios', maxCount: 3 }]), async (req, res) => {
  const uploaded = [...(req.files?.images || []), ...(req.files?.sceneImage || []), ...(req.files?.videos || []), ...(req.files?.audios || [])];
  try {
    const savedConfig = await loadRunnerConfig();
    const sshCommand = resolveSshCommandText(req.body, savedConfig);
    const ssh = sshConfigFromCommandText(sshCommand);
    const remoteBase = validateRemoteBase(req.body.remoteBase || savedConfig.remoteBase || `/home/${ssh.username}/gpu-jobs`);
    const requestedPreset = req.body.preset === 'scail2' ? 'scail2_install' : req.body.preset;
    const standaloneCleaner = aigcProfiles.has(requestedPreset);
    const preset = standaloneCleaner || [
      'rvm',
      ...scail2InstallPresets,
      ...scail2RunPresets,
      ...minimaxH3InstallPresets,
      ...minimaxH3RunPresets,
      ...minimaxH3SwapPresets,
      ...seedvr2Presets,
      ...flashvsrPresets,
      ...relayvsrPresets,
      ...h3FaceRestorePresets,
      rtxVsrPreset,
      ...h3FaceRefinePlusPresets,
      faceFusionPreset,
    ].includes(requestedPreset)
      ? requestedPreset
      : 'custom';
    const commandTemplate = standaloneCleaner ? '' : req.body.command?.trim();
    if (standaloneCleaner) {
      const videos = req.files?.videos || [];
      if (req.files?.images?.length || !videos.length || videos.some((file) => !/\.(mp4|mov|m4v)$/i.test(file.originalname))) {
        throw new Error('Preset xoá watermark AIGC chỉ nhận từ 1 đến 10 video MP4, MOV hoặc M4V.');
      }
    } else if (!commandTemplate) {
      throw new Error('Cần nhập command chạy model');
    }
    const installOnly = [...scail2InstallPresets, ...minimaxH3InstallPresets].includes(preset);
    const isMiniMaxRun = minimaxH3RunPresets.includes(preset);
    const isMiniMaxRef2va = minimaxH3Ref2vaPresets.includes(preset);
    const isMiniMaxSwap = minimaxH3SwapPresets.includes(preset);
    const isSeedvr2 = seedvr2Presets.includes(preset);
    const isFlashvsr = flashvsrPresets.includes(preset);
    const isRelayvsr = relayvsrPresets.includes(preset);
    const isH3FaceRefinePlus = h3FaceRefinePlusPresets.includes(preset);
    const isFaceFusion = preset === faceFusionPreset;
    const isH3FaceRestore = h3FaceRestorePresets.includes(preset);
    if (!uploaded.length && !installOnly && !isMiniMaxRun) throw new Error('Cần chọn ít nhất một ảnh hoặc video reference');
    if (uploaded.length && (preset === 'scail2_full_install' || minimaxH3InstallPresets.includes(preset))) {
      throw new Error('Preset chỉ cài đặt không nhận ảnh hoặc video');
    }
    if (preset === 'rvm' && !(req.files?.videos || []).length) throw new Error('Preset RVM cần ít nhất một video reference');
    if (isSeedvr2 && ((req.files?.videos || []).length < 1 || (req.files?.videos || []).length > 10)) {
      throw new Error('SeedVR2 Upscale cần từ 1 đến 10 video');
    }
    if (isFlashvsr && ((req.files?.videos || []).length < 1 || (req.files?.videos || []).length > 10)) {
      throw new Error('FlashVSR Upscale cần từ 1 đến 10 video');
    }
    if (isRelayvsr && ((req.files?.videos || []).length < 1 || (req.files?.videos || []).length > 10 || req.files?.images?.length || req.files?.audios?.length)) {
      throw new Error('RelayVSR X2 chỉ nhận từ 1 đến 10 video');
    }
    if (isH3FaceRestore && ((req.files?.videos || []).length < 1 || (req.files?.videos || []).length > 10 || (req.files?.images || []).length > 1 || req.files?.audios?.length)) {
      throw new Error('H3 Face Restore chỉ nhận từ 1 đến 10 video và tối đa 1 ảnh khuôn mặt tham chiếu (tuỳ chọn)');
    }
    if (preset === rtxVsrPreset && (!req.files?.videos?.length || req.files?.images?.length || req.files?.audios?.length)) {
      throw new Error('NVIDIA RTX VSR chỉ nhận từ 1 đến 10 video');
    }
    if (isH3FaceRefinePlus && ((req.files?.videos || []).length < 1 || (req.files?.videos || []).length > 10 || (req.files?.images || []).length < 1 || (req.files?.images || []).length > 9 || req.files?.audios?.length)) {
      throw new Error('H3 FaceRefine Plus cần 1–10 video và 1–9 ảnh chân dung tham chiếu (<Picture 1>..9)');
    }
    if (isFaceFusion && ((req.files?.videos || []).length < 1 || (req.files?.videos || []).length > 10 || (req.files?.images || []).length < 1 || (req.files?.images || []).length > 9 || req.files?.audios?.length)) {
      throw new Error('FaceFusion HyperSwap 256 cần 1–10 video và 1–9 ảnh chân dung nguồn');
    }
    if (scail2V53Presets.includes(preset)) {
      const imageCount = (req.files?.images || []).length;
      if (imageCount < 1 || imageCount > 2) {
        throw new Error('SCAIL2 v5.3 cần 1 hoặc 2 ảnh reference (1: Toàn thân, 2: Cận cảnh mặt)');
      }
    } else if (scail2RunPresets.includes(preset) && (req.files?.images || []).length !== 1) {
      throw new Error('Run SCAIL2 cần đúng 1 ảnh reference');
    }
    if (scail2RunPresets.includes(preset) && (req.files?.videos || []).length !== 1) throw new Error('Run SCAIL2 cần đúng 1 video driving');
    if (!scail2RunPresets.includes(preset) && preset !== 'custom' && (req.files?.sceneImage || []).length) {
      throw new Error('Ảnh background (scene_image) chỉ hỗ trợ cho SCAIL2 hoặc Custom command');
    }
    if (isMiniMaxSwap && ((req.files?.images || []).length < 1 || (req.files?.images || []).length > 9)) {
      throw new Error('MiniMax H3 Character Swap cần từ 1 đến 9 ảnh nhân vật (<Picture 1>..9)');
    }
    if (isMiniMaxSwap && (req.files?.videos || []).length !== 1) {
      throw new Error('MiniMax H3 Character Swap cần đúng 1 video reference');
    }
    if (!isMiniMaxRef2va && preset !== 'custom' && (req.files?.audios || []).length) {
      throw new Error('Audio reference chỉ hỗ trợ cho MiniMax H3 Ref2VA hoặc Custom command');
    }
    if (isMiniMaxRun && !isMiniMaxRef2va && (req.files?.videos || []).length) {
      throw new Error('MiniMax H3 FL2VA chỉ nhận ảnh tham chiếu, không nhận video');
    }
    if (isMiniMaxRef2va && (req.files?.videos || []).length > 3) {
      throw new Error('MiniMax H3 Ref2VA chỉ nhận tối đa 3 video tham chiếu (<Video 1>..3)');
    }
    if (isMiniMaxRef2va && (req.files?.audios || []).length > 3) {
      throw new Error('MiniMax H3 Ref2VA chỉ nhận tối đa 3 audio tham chiếu (<Audio 1>..3)');
    }
    const maxH3Images = isMiniMaxRef2va ? 9 : 2;
    if (isMiniMaxRun && (req.files?.images || []).length > maxH3Images) {
      throw new Error(
        isMiniMaxRef2va
          ? 'MiniMax H3 Ref2VA chỉ nhận tối đa 9 ảnh tham chiếu (<Picture 1>..9)'
          : 'MiniMax H3 FL2VA chỉ nhận tối đa 2 ảnh (First Frame và Last Frame)',
      );
    }
    if (isMiniMaxRun && !uploaded.length && !(req.body.prompt || '').trim()) {
      throw new Error('Cần nhập Prompt khi chạy MiniMax H3 không có ảnh/video/audio tham chiếu (T2VA)');
    }

    await saveRunnerConfig({ sshCommand, remoteBase });
    const job = createJobRecord({
      ssh,
      remoteBase,
      preset,
      cleanAigc: !standaloneCleaner && req.body.cleanAigc === 'true',
      skipSetup: (isMiniMaxRun || isMiniMaxSwap || scail2RunPresets.includes(preset)) && req.body.skipSetup === 'true',
      commandTemplate,
      prompt: req.body.prompt || '',
      prop: req.body.prop || '',
      files: uploaded,
      removeBackground: req.body.removeBackground,
      imageTempNames: new Set((req.files?.images || []).map((file) => file.filename)),
      sceneImageTempNames: new Set((req.files?.sceneImage || []).map((file) => file.filename)),
      audioTempNames: new Set((req.files?.audios || []).map((file) => file.filename)),
    });
    res.status(202).json({ job: publicJob(job) });
  } catch (error) {
    await Promise.all(uploaded.map((file) => fsp.rm(file.path, { force: true })));
    res.status(400).json({ error: error.message });
  }
});

async function removeImageBackgrounds(job) {
  setStatus(job, 'removing_background');
  const script = path.join(rootDir, 'scripts', 'remove_background.py');
  const args = ['run', '--script', script];
  for (const file of job.backgroundImages) {
    log(job, `Remove background · ${file.originalname}`);
    file.processedPath = `${file.path}.nobg.png`;
    args.push(file.path, file.processedPath);
  }
  let lastError = '';
  const stderr = createLineReader(line => {
    lastError = line;
    log(job, line, 'stderr');
  });
  let result;
  try {
    result = await runProcess('uv', args, chunk => log(job, chunk.trim()), chunk => stderr.push(chunk), job);
  } catch (error) {
    if (error.code === 'ENOENT') throw new Error('Cần cài uv trên máy chạy GPU Cloud Runner để tách nền.');
    throw error;
  }
  stderr.flush();
  if (job.cancelled) return;
  if (result.code !== 0) throw new Error(`Không thể tách nền ảnh. ${lastError || result.signal || result.code}`);
  for (const file of job.backgroundImages) {
    const { size } = await fsp.stat(file.processedPath);
    if (!size) throw new Error(`Ảnh sau khi tách nền trống: ${file.originalname}`);
    file.size = size;
    file.originalname = `${safeName(path.parse(file.originalname).name).slice(0, 125)}-nobg.png`;
  }
  log(job, `Đã tách nền ${job.backgroundImages.length} ảnh · PNG nền xám nhạt`);
}

async function runJob(job) {
  retainMacAwake();
  const startedAt = performance.now();
  const localDir = localJobOutputDir(job.id);
  const aigcProfile = aigcProfiles.get(job.preset);
  const standaloneCleaner = Boolean(aigcProfile);
  const isScail2 = [...scail2InstallPresets, ...scail2RunPresets].includes(job.preset);
  const isRtxVsr = job.preset === rtxVsrPreset;
  const isFaceFusion = job.preset === faceFusionPreset;
  const isMiniMaxH3 = [...minimaxH3InstallPresets, ...minimaxH3RunPresets, ...minimaxH3SwapPresets, ...seedvr2Presets, ...flashvsrPresets, ...relayvsrPresets, ...h3FaceRestorePresets, ...h3FaceRefinePlusPresets].includes(job.preset);
  try {
    const isScail2Run = scail2RunPresets.includes(job.preset);
    const sceneFile = isScail2Run
      ? job.files.find((file) => job.sceneImageTempNames?.has(file.filename))
      : null;
    const primarySubjectFile = sceneFile
      ? job.files.find((file) => job.imageTempNames?.has(file.filename))
      : null;
    if (sceneFile && primarySubjectFile) {
      // Remote GPU BiRefNet-portrait + PyMatting handles Image 1 background removal and scene compositing.
      job.backgroundImages = job.backgroundImages.filter((file) => file !== primarySubjectFile);
    }
    if (job.backgroundImages.length) {
      await removeImageBackgrounds(job);
      if (job.cancelled) return;
    }
    const scail2Full = ['scail2_full', 'scail2_full_install'].includes(job.preset);
    const lowWorkflowFilename = scail2V53Presets.includes(job.preset)
      ? scail2V53WorkflowFilename
      : job.preset === 'scail2_run_20s'
        ? scail2ExtendedWorkflowFilename
        : scail2WorkflowFilename;
    const lowWorkflowPath = resolveScail2Workflow(lowWorkflowFilename);
    setStatus(job, 'connecting');
    log(job, `Native OpenSSH direct ${job.ssh.username}@${job.ssh.host}:${job.ssh.port} · WARP dùng system route (ControlMaster)`);
    if (job.skipSetup) {
      log(job, `Chạy thẳng ${isScail2 ? 'SCAIL2' : 'MiniMax H3'} · dùng môi trường GPU đã cài`);
    } else {
      let connectError = '';
      const connection = await execRemote(job.ssh, 'true', undefined, (chunk) => { connectError += chunk; }, job);
      if (connection.code !== 0) throw new Error(connectError.trim() || `SSH exit ${connection.code}`);
    }
    if (job.cancelled) return;

    if (job.preset === 'rvm') {
      setStatus(job, 'preparing');
      log(job, 'Kiểm tra Python, PyTorch và CUDA');
      const checkCode = "import torch, torchvision; assert torch.cuda.is_available(), 'CUDA unavailable'; print('PyTorch', torch.__version__, '| GPU:', torch.cuda.get_device_name(0))";
      const pythonCommand = 'if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; "$PYTHON"';
      const check = await execRemote(
        job.ssh,
        `${pythonCommand} -c ${shellQuote(checkCode)}`,
        (chunk) => chunk.split('\n').filter(Boolean).forEach((line) => log(job, line, 'stdout')),
        (chunk) => chunk.split('\n').filter(Boolean).forEach((line) => log(job, line, 'stderr')),
        job,
      );
      if (check.code !== 0) throw new Error('RVM preflight thất bại: cloud cần Python 3, PyTorch, Torchvision và CUDA hoạt động');
    } else if (isRtxVsr) {
      setStatus(job, 'preparing');
      log(job, 'Kiểm tra phiên NVIDIA cho RTX VSR');
      const check = await execRemote(job.ssh, 'command -v python3 && command -v nvidia-smi && nvidia-smi -L', undefined, undefined, job);
      if (check.code !== 0) throw new Error('RTX VSR cần Python 3 và GPU NVIDIA có driver hoạt động');
    } else if (isFaceFusion) {
      setStatus(job, 'preparing');
      log(job, 'Kiểm tra môi trường GPU cho FaceFusion HyperSwap 256');
      const check = await execRemote(job.ssh, 'command -v python3 && command -v git && command -v nvidia-smi && nvidia-smi -L', undefined, undefined, job);
      if (check.code !== 0) throw new Error('FaceFusion HyperSwap 256 cần Python 3, git và GPU NVIDIA hoạt động');
    } else if (!job.skipSetup && (isScail2 || isMiniMaxH3)) {
      setStatus(job, 'preparing');
      const label = isMiniMaxH3 ? 'MiniMax H3/ComfyUI' : 'SCAIL2/ComfyUI';
      log(job, `Kiểm tra công cụ cài ${label} trên GPU`);
      const check = await execRemote(job.ssh, 'command -v python3 && command -v git && command -v curl', undefined, undefined, job);
      if (check.code !== 0) throw new Error(`${label} preflight thất bại: cloud cần python3, git và curl`);
      if (isScail2) await fsp.access(scail2Full ? scail2FullWorkflowPath : lowWorkflowPath);
    } else if (job.skipSetup && isScail2) {
      await fsp.access(scail2Full ? scail2FullWorkflowPath : lowWorkflowPath);
    }

    const inputDir = `${job.remoteJobDir}/input`;
    const outputDir = `${job.remoteJobDir}/output`;
    if (job.cancelled) return;
    const usedNames = new Set();
    const images = [];
    const sceneImages = [];
    const videos = [];
    const audios = [];
    let runner = '';
    let workflow = '';
    const uploadStartedAt = performance.now();
    setStatus(job, 'uploading');

    const pendingUploads = [];
    const queueUpload = (localPath, remotePath) => {
      pendingUploads.push({ localPath, remotePath });
    };
    const uploadSummaries = [];

    if (job.preset === 'rvm') {
      runner = `${job.remoteJobDir}/rvm_runner.py`;
      uploadSummaries.push('RVM worker');
      queueUpload(rvmRunnerPath, runner);
    } else if (job.preset === 'scail2_install') {
      runner = `${job.remoteJobDir}/scail2_installer.py`;
      workflow = `${job.remoteJobDir}/${scail2WorkflowFilename}`;
      uploadSummaries.push('bộ cài + workflow SCAIL2 v4.6');
      queueUpload(scail2InstallerPath, runner);
      queueUpload(scail2WorkflowPath, workflow);
    } else if (scail2RunPresets.includes(job.preset) && !scail2Full) {
      runner = `${job.remoteJobDir}/scail2_pipeline.py`;
      workflow = `${job.remoteJobDir}/${lowWorkflowFilename}`;
      uploadSummaries.push(`pipeline + workflow ${lowWorkflowFilename}`);
      queueUpload(scail2PipelinePath, runner);
      queueUpload(scail2InstallerPath, `${job.remoteJobDir}/scail2_installer.py`);
      queueUpload(compositeScenePath, `${job.remoteJobDir}/composite_scene.py`);
      queueUpload(rifeInterpolatePath, `${job.remoteJobDir}/rife_interpolate.py`);
      queueUpload(lowWorkflowPath, workflow);
      queueUpload(relayvsrUpscalePipelinePath, `${job.remoteJobDir}/relayvsr_upscale_pipeline.py`);
      queueUpload(rtxVsrUpscalePipelinePath, `${job.remoteJobDir}/rtx_vsr_upscale_pipeline.py`);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
      queueUpload(minimaxH3PipelinePath, `${job.remoteJobDir}/minimax_h3_pipeline.py`);
    } else if (scail2Full) {
      runner = `${job.remoteJobDir}/scail2_full_pipeline.py`;
      workflow = `${job.remoteJobDir}/${scail2FullWorkflowFilename}`;
      uploadSummaries.push('workflow SCAIL2 FP16 15 giây');
      queueUpload(scail2FullPipelinePath, runner);
      queueUpload(scail2PipelinePath, `${job.remoteJobDir}/scail2_pipeline.py`);
      queueUpload(scail2InstallerPath, `${job.remoteJobDir}/scail2_installer.py`);
      queueUpload(compositeScenePath, `${job.remoteJobDir}/composite_scene.py`);
      queueUpload(scail2FullWorkflowPath, workflow);
    } else if (minimaxH3InstallPresets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/minimax_h3_installer.py`;
      uploadSummaries.push('bộ cài MiniMax H3 FL2VA');
      queueUpload(minimaxH3InstallerPath, runner);
    } else if (minimaxH3RunPresets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/minimax_h3_pipeline.py`;
      uploadSummaries.push('pipeline + installer MiniMax H3 FL2VA');
      queueUpload(minimaxH3PipelinePath, runner);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
      queueUpload(relayvsrUpscalePipelinePath, `${job.remoteJobDir}/relayvsr_upscale_pipeline.py`);
      queueUpload(rtxVsrUpscalePipelinePath, `${job.remoteJobDir}/rtx_vsr_upscale_pipeline.py`);
      queueUpload(faceFusionHyperSwapPipelinePath, `${job.remoteJobDir}/facefusion_hyperswap_pipeline.py`);
    } else if (minimaxH3SwapPresets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/minimax_h3_character_swap_pipeline.py`;
      uploadSummaries.push('pipeline MiniMax H3 Character Swap');
      queueUpload(minimaxH3CharacterSwapPipelinePath, runner);
      queueUpload(minimaxH3PipelinePath, `${job.remoteJobDir}/minimax_h3_pipeline.py`);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    } else if (seedvr2Presets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/seedvr2_upscale_pipeline.py`;
      uploadSummaries.push('pipeline SeedVR2');
      queueUpload(seedvr2UpscalePipelinePath, runner);
      queueUpload(minimaxH3PipelinePath, `${job.remoteJobDir}/minimax_h3_pipeline.py`);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    } else if (flashvsrPresets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/flashvsr_upscale_pipeline.py`;
      uploadSummaries.push('pipeline FlashVSR v1.1');
      queueUpload(flashvsrUpscalePipelinePath, runner);
      queueUpload(minimaxH3PipelinePath, `${job.remoteJobDir}/minimax_h3_pipeline.py`);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    } else if (relayvsrPresets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/relayvsr_upscale_pipeline.py`;
      uploadSummaries.push(`pipeline RelayVSR X2 (${job.preset})`);
      queueUpload(relayvsrUpscalePipelinePath, runner);
      queueUpload(minimaxH3PipelinePath, `${job.remoteJobDir}/minimax_h3_pipeline.py`);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    } else if (h3FaceRestorePresets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/h3_face_restore_pipeline.py`;
      uploadSummaries.push('pipeline H3 Face Restore (VOSR2)');
      queueUpload(h3FaceRestorePipelinePath, runner);
      queueUpload(minimaxH3PipelinePath, `${job.remoteJobDir}/minimax_h3_pipeline.py`);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    } else if (isRtxVsr) {
      runner = `${job.remoteJobDir}/rtx_vsr_upscale_pipeline.py`;
      uploadSummaries.push('worker NVIDIA RTX VSR');
      queueUpload(rtxVsrUpscalePipelinePath, runner);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    } else if (isFaceFusion) {
      runner = `${job.remoteJobDir}/facefusion_hyperswap_pipeline.py`;
      uploadSummaries.push('worker FaceFusion HyperSwap 256');
      queueUpload(faceFusionHyperSwapPipelinePath, runner);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    } else if (h3FaceRefinePlusPresets.includes(job.preset)) {
      runner = `${job.remoteJobDir}/h3_facerefine_plus_pipeline.py`;
      uploadSummaries.push('pipeline H3 FaceRefine Plus (V1 / V2)');
      queueUpload(h3FaceRefinePlusPipelinePath, runner);
      queueUpload(relayvsrUpscalePipelinePath, `${job.remoteJobDir}/relayvsr_upscale_pipeline.py`);
      queueUpload(minimaxH3PipelinePath, `${job.remoteJobDir}/minimax_h3_pipeline.py`);
      queueUpload(minimaxH3InstallerPath, `${job.remoteJobDir}/minimax_h3_installer.py`);
    }

    const inputLabels = [];
    for (let index = 0; index < job.files.length; index += 1) {
      const file = job.files[index];
      const baseName = standaloneCleaner
        ? `${safeName(file.originalname.slice(0, -4)).slice(0, 136)}${file.originalname.slice(-4).toLowerCase()}`
        : safeName(file.originalname);
      let name = baseName;
      for (let suffix = index + 1; usedNames.has(name); suffix += 1) name = `${suffix}-${baseName}`;
      usedNames.add(name);
      const remotePath = `${inputDir}/${name}`;
      inputLabels.push(`${file.originalname} (${(file.size / 1024 / 1024).toFixed(1)} MB)`);
      queueUpload(file.processedPath ?? file.path, remotePath);
      if (job.imageTempNames.has(file.filename)) images.push(remotePath);
      else if (job.sceneImageTempNames?.has(file.filename)) sceneImages.push(remotePath);
      else if (job.audioTempNames?.has(file.filename)) audios.push(remotePath);
      else videos.push(remotePath);
    }

    const aigcCleaner = `${job.remoteJobDir}/aigc_cleaner.py`;
    const cleanerCommand = `if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; "$PYTHON" ${shellQuote(aigcCleaner)} --output-dir ${shellQuote(outputDir)}`;
    if (standaloneCleaner || job.cleanAigc) {
      uploadSummaries.push(`worker xoá watermark AIGC (${aigcProfile ?? 'wan21-synthid'})`);
      queueUpload(aigcCleanerPath, aigcCleaner);
    }

    const detailList = [...uploadSummaries, ...inputLabels].join(' · ');
    log(job, `Upload gói ${pendingUploads.length} file qua 1 kết nối SSH (tar stream)${detailList ? ` · ${detailList}` : ''}`);
    const uploaded = await uploadFilesBatch(job.ssh, job.remoteJobDir, inputDir, outputDir, pendingUploads, job);
    if (job.cancelled) return;
    if (uploaded.files > 0) {
      const mb = uploaded.bytes / 1024 / 1024;
      const speed = mb / uploaded.seconds;
      log(job, `Đã upload ${uploaded.files} file (${mb.toFixed(1)} MB) trong ${uploaded.seconds.toFixed(1)}s · ${speed.toFixed(1)} MB/s`);
    }

    const command = standaloneCleaner
      ? `${cleanerCommand} --profile ${shellQuote(aigcProfile)} --inputs ${videos.map(shellQuote).join(' ')}`
      : expandCommand(job.commandTemplate, { inputDir, outputDir, images, sceneImage: sceneImages[0] || '', videos, audios, prompt: job.prompt, prop: job.prop, runner, workflow });
    if (job.cancelled) return;
    const remoteStartedAt = performance.now();
    setStatus(job, standaloneCleaner ? 'cleaning' : 'running');
    log(job, `${standaloneCleaner ? 'Xoá watermark AIGC' : 'Chạy model (detached trên GPU)'} trong ${job.remoteJobDir}`);
    const runCommand = job.skipSetup
      ? `export ${isScail2 ? 'SCAIL2_SKIP_SETUP=1' : 'MINIMAX_H3_SKIP_SETUP=1'}\n${command}`
      : command;
    const result = await execRemoteJob(job, runCommand, 'main');
    if (job.cancelled) return;
    if (result.code !== 0) {
      const task = standaloneCleaner ? 'Xoá watermark AIGC' : 'Model command';
      throw new Error(`${task} kết thúc với exit code ${result.code}${result.signal ? ` (${result.signal})` : ''}`);
    }
    if (job.cleanAigc) {
      setStatus(job, 'cleaning');
      log(job, 'Bắt đầu bước xoá watermark Wan 2.1 (10 steps · audio/grid scrub) cho MP4 trong output');
      const cleanResult = await execRemoteJob(job, `${cleanerCommand} --profile wan21-synthid`, 'aigc');
      if (job.cancelled) return;
      if (cleanResult.code !== 0) throw new Error(`Bước xoá watermark AIGC thất bại với exit code ${cleanResult.code}`);
    }
    const remoteFinishedAt = performance.now();

    setStatus(job, 'downloading');
    log(job, 'Native SCP download toàn bộ output qua direct SSH/WARP');
    const transfer = await downloadDirectoryWithRetry(job, outputDir, localDir);
    if (job.cancelled) return;
    job.outputs = transfer.outputs;
    if (isScail2 || isMiniMaxH3 || isRtxVsr || isFaceFusion) {
      const timings = {
        connect_and_preflight: (uploadStartedAt - startedAt) / 1000,
        upload: (remoteStartedAt - uploadStartedAt) / 1000,
        remote_command: (remoteFinishedAt - remoteStartedAt) / 1000,
        download_to_local: transfer.seconds,
        total: (performance.now() - startedAt) / 1000,
      };
      try {
        const name = 'job-timings.json';
        const report = JSON.stringify({ timings_seconds: timings, downloaded_bytes: transfer.bytes }, null, 2) + '\n';
        await fsp.writeFile(path.join(localDir, name), report, { flag: 'wx' });
        job.outputs.push({ name, size: Buffer.byteLength(report) });
      } catch (error) {
        log(job, `Không ghi được báo cáo thời gian: ${error.message}`, 'stderr');
      }
    }
    const megabytes = transfer.bytes / 1024 / 1024;
    if (job.cancelled) return;
    const speed = megabytes / transfer.seconds;
    log(job, `Đã tải ${megabytes.toFixed(1)} MB trong ${transfer.seconds.toFixed(1)}s · ${speed.toFixed(1)} MB/s`);
    if (!job.outputs.length) log(job, 'Command chạy xong nhưng thư mục output đang trống', 'stderr');
    setStatus(job, 'completed');
    log(job, `Hoàn tất: ${job.outputs.length} file output`);
  } catch (error) {
    if (job.cancelled) return;
    log(job, error.message, 'stderr');
    if (job.status === 'removing_background' || job.status === 'compositing_scene') {
      setStatus(job, 'failed', { error: error.message });
      return;
    }
    if ((isRtxVsr || isFaceFusion || [...scail2RunPresets, ...minimaxH3RunPresets, ...minimaxH3SwapPresets, ...seedvr2Presets, ...flashvsrPresets, ...relayvsrPresets, ...h3FaceRestorePresets, ...h3FaceRefinePlusPresets].includes(job.preset)) && job.ssh) {
      try {
        const transfer = await downloadDirectory(job.ssh, `${job.remoteJobDir}/output`, localDir, job);
        job.outputs = transfer.outputs;
        if (job.outputs.length) log(job, `Đã tải ${job.outputs.length} file chẩn đoán từ job lỗi`, 'stderr');
      } catch (downloadError) {
        log(job, `Không tải được file chẩn đoán: ${downloadError.message}`, 'stderr');
      }
    }
    if (job.cancelled) return;
    setStatus(job, 'failed', { error: error.message });
  } finally {
    releaseMacAwake();
    const temporaryPaths = job.files.flatMap(file => [file.path, file.processedPath].filter(Boolean));
    await Promise.all(temporaryPaths.map(filePath => fsp.rm(filePath, { force: true })));
    job.files = [];
    job.backgroundImages = [];
    job.imageTempNames = new Set();
    job.sceneImageTempNames = new Set();
  }
}

app.get('/api/jobs', (_req, res) => {
  const list = [...jobs.values()].reverse().slice(0, 20).map(publicJob);
  res.json({ jobs: list });
});

app.get('/api/jobs/:id', (req, res) => {
  const job = jobs.get(req.params.id);
  if (!job) return res.status(404).json({ error: 'Không tìm thấy job' });
  res.json({ job: publicJob(job) });
});

function cloudKey(ssh) {
  return JSON.stringify([ssh.username, ssh.host.toLowerCase(), ssh.port]);
}

async function cancelCloudJobs(ssh, remoteBase) {
  const cloud = cloudKey(ssh);
  const matchingJobs = [...jobs.values()].filter((job) => cloudKey(job.ssh) === cloud);
  const stopping = matchingJobs.filter((job) => job.cancelCleanupPending || !['completed', 'failed'].includes(job.status));
  const workspaces = new Set([remoteBase, ...matchingJobs.map((job) => job.remoteBase)]);
  const launches = [];

  for (const job of stopping) {
    job.cancelled = true;
    job.cancelCleanupPending = true;
    job.wakeCancel?.();
    if (job.launching) {
      launches.push(job.launching);
    } else {
      job.activeChild?.kill('SIGTERM');
    }
    setStatus(job, 'cancelling', { error: null });
  }

  try {
    // A launch already sent over SSH can still start a detached worker.
    await Promise.allSettled(launches);
    const script = await fsp.readFile(cancelJobsPath, 'utf8');
    const args = [...workspaces].map(shellQuote).join(' ');
    const command = `python3 - ${args} <<'GPU_RUNNER_CANCEL_JOBS'\n${script}\nGPU_RUNNER_CANCEL_JOBS`;
    let stdout = '';
    let stderr = '';
    const result = await execRemote(ssh, command, (chunk) => { stdout += chunk; }, (chunk) => { stderr += chunk; }, null, false, 35_000);
    const count = stdout.trim().split('\n').at(-1);
    if (result.code !== 0 || !/^\d+$/.test(count)) {
      throw new Error(stderr.trim() || 'SSH không trả về kết quả xác minh.');
    }
    for (const job of stopping) {
      job.cancelCleanupPending = false;
      log(job, 'Đã xác nhận các tiến trình job trên GPU cloud đã dừng.');
      setStatus(job, 'failed', { error: 'Job đã bị hủy theo yêu cầu', stage: 'Đã hủy' });
    }
    return { jobsCancelled: stopping.length, processesStopped: Number(count) };
  } catch (error) {
    const message = `Chưa xác nhận dừng hết job trên GPU cloud. ${error.message}`;
    for (const job of stopping) {
      log(job, message, 'stderr');
      setStatus(job, 'failed', { error: message, stage: 'Cần thử hủy lại' });
    }
    throw new Error(message);
  }
}

async function handleCloudCancellation(req, res) {
  const id = req.params.id || req.body?.jobId;
  if (req.body?.confirmed !== true) {
    return res.status(400).json({ error: 'Cần xác nhận hủy tất cả job trên GPU cloud.' });
  }
  const job = id ? jobs.get(id) : null;
  if (id && !job) return res.status(404).json({ error: 'Không tìm thấy job' });
  let ssh;
  let remoteBase;
  try {
    if (job) {
      ({ ssh, remoteBase } = job);
    } else {
      const saved = await loadRunnerConfig();
      ssh = sshConfigFromCommandText(saved.sshCommand);
      remoteBase = validateRemoteBase(saved.remoteBase);
    }
  } catch (error) {
    return res.status(400).json({ error: error.message });
  }

  const cloud = cloudKey(ssh);
  let cancellation = cloudCancellations.get(cloud);
  if (!cancellation) {
    cancellation = cancelCloudJobs(ssh, remoteBase).finally(() => cloudCancellations.delete(cloud));
    cloudCancellations.set(cloud, cancellation);
  }
  try {
    const result = await cancellation;
    res.json({ ok: true, ...result, job: job ? publicJob(job) : null });
  } catch (error) {
    res.status(502).json({ error: error.message, job: job ? publicJob(job) : null });
  }
}

app.post('/api/jobs/cancel', handleCloudCancellation);
app.post('/api/jobs/:id/cancel', handleCloudCancellation);

app.get('/api/jobs/:id/events', (req, res) => {
  const job = jobs.get(req.params.id);
  if (!job) return res.status(404).end();
  res.setHeader('Content-Type', 'text/event-stream');
  res.setHeader('Cache-Control', 'no-cache');
  res.setHeader('Connection', 'keep-alive');
  res.flushHeaders();
  res.write(`data: ${JSON.stringify({ type: 'status', job: publicJob(job) })}\n\n`);
  job.listeners.add(res);
  const heartbeat = setInterval(() => res.write(': ping\n\n'), 15_000);
  req.on('close', () => {
    clearInterval(heartbeat);
    job.listeners.delete(res);
  });
});

app.get('/api/jobs/:id/files/*name', (req, res) => {
  const job = jobs.get(req.params.id);
  const requested = Array.isArray(req.params.name) ? req.params.name.join('/') : req.params.name;
  if (!job || !job.outputs.some((file) => file.name === requested)) return res.status(404).json({ error: 'Không tìm thấy file' });
  const base = localJobOutputDir(job.id);
  const filePath = path.resolve(base, requested);
  if (!filePath.startsWith(`${base}${path.sep}`)) return res.status(400).json({ error: 'Đường dẫn không hợp lệ' });
  res.download(filePath, path.basename(requested));
});

app.use((error, _req, res, _next) => {
  if (error instanceof multer.MulterError) return res.status(400).json({ error: `Upload lỗi: ${error.message}` });
  console.error(error);
  res.status(500).json({ error: 'Lỗi server nội bộ' });
});

const port = Number(process.env.PORT || 4173);
const host = process.env.HOST || '127.0.0.1';
const server = app.listen(port, host, (error) => {
  if (error) {
    console.error(`Không thể mở local server: ${error.message}`);
    process.exitCode = 1;
    return;
  }
  console.log(`GPU Cloud Runner: http://${host}:${port}`);
});
server.on('error', (error) => {
  console.error(`Local server error: ${error.message}`);
  process.exitCode = 1;
});
