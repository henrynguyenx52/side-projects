import crypto from 'node:crypto';
import path from 'node:path';

export function shellQuote(value) {
  return `'${String(value).replaceAll("'", `'\"'\"'`)}'`;
}

export function safeName(filename) {
  const normalized = path.basename(filename).normalize('NFKC');
  const cleaned = normalized.replace(/[^\p{L}\p{N}._-]+/gu, '_');
  return cleaned.slice(0, 140) || 'file';
}

// Both the JSON API and the multipart form use one-based picture numbers.
export function selectBackgroundImages(value, images) {
  if (value == null || value === false || value === 'false') return [];
  if (value === true || value === 'true') {
    if (!images.length) throw new Error('Cần chọn ảnh trước khi tách nền.');
    return images;
  }
  const numbers = typeof value === 'string' ? JSON.parse(value) : value;
  if (!Array.isArray(numbers) || numbers.some(n => !Number.isInteger(n) || n < 1 || n > images.length)) {
    throw new Error('removeBackground cần là true, false hoặc danh sách số thứ tự ảnh bắt đầu từ 1.');
  }
  return images.filter((_, index) => numbers.includes(index + 1));
}

export function expandCommand(template, context) {
  const replacements = {
    input_dir: shellQuote(context.inputDir),
    output_dir: shellQuote(context.outputDir),
    images: (context.images || []).map(shellQuote).join(' '),
    scene_image: context.sceneImage ? shellQuote(context.sceneImage) : '',
    videos: (context.videos || []).map(shellQuote).join(' '),
    audios: (context.audios || []).map(shellQuote).join(' '),
    prompt: shellQuote(context.prompt || ''),
    prop: shellQuote(context.prop || ''),
    runner: shellQuote(context.runner || ''),
    workflow: shellQuote(context.workflow || ''),
  };

  return template.replace(/\{(input_dir|output_dir|images|scene_image|videos|audios|prompt|prop|runner|workflow)\}/g, (_, key) => replacements[key]);
}

export function stripSceneImageFlag(template) {
  return String(template || '')
    .replace(/\s+--scene-image(?:\s+|=)(?:\{scene_image\}|'[^']*'|"[^"]*"|\S+)/g, '')
    .trim();
}

export function validateRemoteBase(remoteBase) {
  if (!remoteBase || !remoteBase.startsWith('/')) {
    throw new Error('Remote workspace phải là đường dẫn tuyệt đối, ví dụ /home/ubuntu/gpu-jobs');
  }
  if (!/^\/[A-Za-z0-9._/-]+$/.test(remoteBase)) {
    throw new Error('Remote workspace chỉ được chứa chữ, số, dấu chấm, gạch ngang, gạch dưới và /');
  }
  return remoteBase.replace(/\/+$/, '');
}

export function parsePort(value) {
  const port = Number(value || 22);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error('SSH port phải nằm trong khoảng 1–65535');
  }
  return port;
}

function tokenizeSshCommand(command) {
  const tokens = [];
  const pattern = /"((?:\\.|[^"\\])*)"|'([^']*)'|([^\s]+)/g;
  let match;
  while ((match = pattern.exec(command)) !== null) {
    tokens.push((match[1] ?? match[2] ?? match[3]).replace(/\\([\\"' ])/g, '$1'));
  }
  return tokens;
}

export function parseSshCommand(command) {
  const tokens = tokenizeSshCommand(String(command || '').trim());
  if (tokens[0] !== 'ssh') throw new Error('Lệnh phải bắt đầu bằng ssh');

  let port = 22;
  let username = '';
  let identityFile = '';
  let target = '';

  for (let index = 1; index < tokens.length; index += 1) {
    const token = tokens[index];
    if (['-p', '-i', '-l', '-L', '-R', '-D', '-J', '-o'].includes(token)) {
      const value = tokens[++index];
      if (!value) throw new Error(`Thiếu giá trị cho ${token}`);
      if (token === '-p') port = parsePort(value);
      if (token === '-i') identityFile = value;
      if (token === '-l') username = value;
      if (token === '-o') {
        const separator = value.indexOf('=');
        const key = (separator >= 0 ? value.slice(0, separator) : value).toLowerCase();
        const optionValue = separator >= 0 ? value.slice(separator + 1) : '';
        if (key === 'identityfile') identityFile = optionValue;
        if (key === 'port') port = parsePort(optionValue);
        if (key === 'user') username = optionValue;
      }
      continue;
    }
    if (/^-[46AaCfgKkMNnqsTtVvXxYy]$/.test(token)) continue;
    if (token.startsWith('-')) throw new Error(`SSH option chưa được hỗ trợ: ${token}`);
    if (target) throw new Error('Chỉ paste lệnh kết nối SSH, không thêm remote command phía sau');
    target = token;
  }

  if (!target) throw new Error('Không tìm thấy user@host trong lệnh SSH');
  const at = target.lastIndexOf('@');
  const host = (at >= 0 ? target.slice(at + 1) : target).replace(/^\[|\]$/g, '');
  username = username || (at >= 0 ? target.slice(0, at) : '');
  if (!host || !username) throw new Error('Lệnh SSH cần có dạng user@host');

  return { host, port, username, identityFile };
}

export function parseAigcProgressLine(line) {
  const prefix = '@@PROGRESS ';
  if (!line || !line.startsWith(prefix)) return null;
  try {
    const parsed = JSON.parse(line.slice(prefix.length));
    if (typeof parsed.percent !== 'number' || typeof parsed.stage !== 'string') return null;
    const progress = {
      percent: Math.max(0, Math.min(100, Math.round(parsed.percent))),
      stage: parsed.stage,
    };
    if (typeof parsed.eta_seconds === 'number' && Number.isFinite(parsed.eta_seconds) && parsed.eta_seconds >= 0) {
      progress.etaSeconds = Math.round(parsed.eta_seconds);
    }
    return progress;
  } catch {
    return null;
  }
}

export function createLineReader(onLine) {
  let buffer = '';
  return {
    push(chunk) {
      buffer += String(chunk);
      const lines = buffer.split(/\r?\n|\r/);
      buffer = lines.pop() ?? '';
      for (const line of lines) {
        if (line) onLine(line);
      }
    },
    flush() {
      if (buffer) {
        onLine(buffer);
        buffer = '';
      }
    },
  };
}

const MIME_TO_EXT = {
  'image/png': '.png',
  'image/jpeg': '.jpg',
  'image/jpg': '.jpg',
  'image/webp': '.webp',
  'image/gif': '.gif',
  'image/bmp': '.bmp',
  'audio/wav': '.wav',
  'audio/x-wav': '.wav',
  'audio/wave': '.wav',
  'audio/mpeg': '.mp3',
  'audio/mp3': '.mp3',
  'audio/mp4': '.m4a',
  'audio/aac': '.aac',
  'audio/ogg': '.ogg',
  'audio/flac': '.flac',
};

export function pickPrimaryVideoOutput(outputs = []) {
  const mp4 = outputs.find((item) => typeof item?.name === 'string' && /\.mp4$/i.test(item.name));
  return mp4 ? mp4.name : null;
}

const VIDEO_API_MODELS = {
  'minimax-h3-fl2va-turbo': { preset: 'minimax_h3_fl2va_turbo', task: 'fl2va', turbo: true, modelId: 'minimax-h3-fl2va-turbo' },
  minimax_h3_fl2va_turbo: { preset: 'minimax_h3_fl2va_turbo', task: 'fl2va', turbo: true, modelId: 'minimax-h3-fl2va-turbo' },
  'minimax-h3-fl2va': { preset: 'minimax_h3_fl2va', task: 'fl2va', turbo: false, modelId: 'minimax-h3-fl2va' },
  minimax_h3_fl2va: { preset: 'minimax_h3_fl2va', task: 'fl2va', turbo: false, modelId: 'minimax-h3-fl2va' },
  standard: { preset: 'minimax_h3_fl2va', task: 'fl2va', turbo: false, modelId: 'minimax-h3-fl2va' },
  turbo: { preset: 'minimax_h3_fl2va_turbo', task: 'fl2va', turbo: true, modelId: 'minimax-h3-fl2va-turbo' },
  'minimax-h3-ref2va-turbo': { preset: 'minimax_h3_ref2va_turbo', task: 'ref2va', turbo: true, modelId: 'minimax-h3-ref2va-turbo' },
  minimax_h3_ref2va_turbo: { preset: 'minimax_h3_ref2va_turbo', task: 'ref2va', turbo: true, modelId: 'minimax-h3-ref2va-turbo' },
  'minimax-h3-ref2va-turbo-8step': { preset: 'minimax_h3_ref2va_turbo_8step', task: 'ref2va', turbo: true, turboSteps: 8, modelId: 'minimax-h3-ref2va-turbo-8step' },
  minimax_h3_ref2va_turbo_8step: { preset: 'minimax_h3_ref2va_turbo_8step', task: 'ref2va', turbo: true, turboSteps: 8, modelId: 'minimax-h3-ref2va-turbo-8step' },
  'minimax-h3-ref2va': { preset: 'minimax_h3_ref2va', task: 'ref2va', turbo: false, modelId: 'minimax-h3-ref2va' },
  minimax_h3_ref2va: { preset: 'minimax_h3_ref2va', task: 'ref2va', turbo: false, modelId: 'minimax-h3-ref2va' },
  'minimax-h3-codecopsd-extra': { preset: 'minimax_h3_codecopsd_extra', task: 'ref2va', turbo: false, codecopsdExtra: true, modelId: 'minimax-h3-codecopsd-extra' },
  minimax_h3_codecopsd_extra: { preset: 'minimax_h3_codecopsd_extra', task: 'ref2va', turbo: false, codecopsdExtra: true, modelId: 'minimax-h3-codecopsd-extra' },
  'minimax-h3-codecopsd-extra-fp16': { preset: 'minimax_h3_codecopsd_extra_fp16', task: 'ref2va', turbo: false, codecopsdExtra: true, fp16Vae: true, solDenseBlocks: '0,1,47,48,49', modelId: 'minimax-h3-codecopsd-extra-fp16' },
  minimax_h3_codecopsd_extra_fp16: { preset: 'minimax_h3_codecopsd_extra_fp16', task: 'ref2va', turbo: false, codecopsdExtra: true, fp16Vae: true, solDenseBlocks: '0,1,47,48,49', modelId: 'minimax-h3-codecopsd_extra_fp16' },
  'minimax-h3-ref2va-8step-sol-fp16': { preset: 'minimax_h3_ref2va_8step_sol_fp16', task: 'ref2va', turbo: false, sharp8Step: true, modelId: 'minimax-h3-ref2va-8step-sol-fp16' },
  minimax_h3_ref2va_8step_sol_fp16: { preset: 'minimax_h3_ref2va_8step_sol_fp16', task: 'ref2va', turbo: false, sharp8Step: true, modelId: 'minimax-h3-ref2va-8step-sol-fp16' },
};

export function normalizeVideoApiModel(modelId) {
  const raw = String(modelId || 'minimax-h3-fl2va-turbo').trim().toLowerCase();
  const matched = VIDEO_API_MODELS[raw];
  if (matched) return { ...matched };
  throw new Error(
    `Model không được hỗ trợ: ${modelId}. Chọn minimax-h3-fl2va-turbo, minimax-h3-fl2va, minimax-h3-ref2va-turbo, minimax-h3-ref2va-turbo-8step, minimax-h3-ref2va, minimax-h3-codecopsd-extra hoặc minimax-h3-ref2va-8step-sol-fp16`,
  );
}

export function buildMiniMaxH3CommandTemplate({
  task = 'fl2va',
  duration = 7,
  turbo = true,
  turboSteps = null,
  codecopsdExtra = false,
  sharp8Step = false,
  codecopsdEnabled = true,
  solAttn = true,
  solDenseBlocks = '',
  fp16Vae = false,
  codecPruning = 'default',
  dropRate = 66,
  pictureSize = 'adjusted',
  videoSize = 'adjusted',
  vlmPrecision = 'bf16',
  gpuVideoEncode = true,
  generateAudio = true,
  keepVideoAudio = false,
  facefusionHyperswap = false,
  facefusionIdentityMode = 'auto',
  precision = 'auto',
  ref2vaModel = 'base',
  ratio = '',
  refSize = 'max',
  guideFirst = false,
  hasVideos = false,
  hasAudios = false,
  startSeconds = 0,
  realismLora = 0,
  upscalePreset = 'none',
  upscaleShortEdge = 0,
  upscalePreserveNative = false,
  upscaleRtxQuality = 'ultra',
  upscaleRtxSize = 'short-edge',
  upscaleRtxSharpen = false,
} = {}) {
  const numericDuration = Number(duration);
  if (!Number.isFinite(numericDuration) || numericDuration < 1 || numericDuration > 20) {
    throw new Error('duration phải nằm trong khoảng 1–20 giây');
  }
  const cleanTask = task === 'ref2va' ? 'ref2va' : 'fl2va';
  if (codecopsdExtra && cleanTask !== 'ref2va') {
    throw new Error('codecopsdExtra chỉ hỗ trợ task ref2va');
  }
  if (sharp8Step && cleanTask !== 'ref2va') {
    throw new Error('sharp8Step chỉ hỗ trợ task ref2va');
  }
  const cleanPrecision = ['auto', 'int8', 'fp8'].includes(precision) ? precision : 'auto';
  const cleanRefSize = refSize === 'match' ? 'match' : 'max';
  const selector = 'PYTHON=""; for P in /venv/main/bin/python /opt/conda/bin/python python3; do if command -v "$P" >/dev/null 2>&1 && "$P" -c "import torch" 2>/dev/null; then PYTHON="$P"; break; fi; done; if [ -z "$PYTHON" ]; then if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; fi';
  const parts = [
    `"$PYTHON" {runner}`,
    '--comfyui /workspace/ComfyUI',
    `--task ${cleanTask}`,
    '--images {images}',
    '--prompt {prompt}',
    `--duration ${numericDuration}`,
  ];
  if (codecopsdExtra) {
    parts.push('--codecopsd-extra');
  } else if (sharp8Step) {
    parts.push('--sharp-8step');
  } else if (turbo) {
    parts.push(cleanTask === 'ref2va' && Number(turboSteps) === 8 ? '--turbo-8step' : '--turbo');
  }
  parts.push(`--precision ${cleanPrecision}`);
  if (cleanTask === 'ref2va') {
    if (ref2vaModel === 'singularity_v1.3') {
      parts.push('--ref2va-model singularity_v1.3');
    }
    if (codecopsdExtra) {
      if (fp16Vae) parts.push('--fp16-vae');
      if (solDenseBlocks && String(solDenseBlocks).trim()) {
        parts.push(`--sol-dense-blocks ${shellQuote(String(solDenseBlocks).trim())}`);
      }
      if (!codecopsdEnabled) parts.push('--no-codecopsd');
      if (!solAttn) parts.push('--no-sol-attn');
      if (['default', 'priority', 'threshold', 'off'].includes(codecPruning) && codecPruning !== 'default') {
        parts.push(`--codec-pruning ${codecPruning}`);
      }
      const numericDropRate = Number(dropRate);
      if (Number.isFinite(numericDropRate) && numericDropRate !== 66) {
        parts.push(`--drop-rate ${Math.max(0, Math.min(100, Math.round(numericDropRate)))}`);
      }
      if (['adjusted', 'official', 'exact'].includes(pictureSize) && pictureSize !== 'adjusted') {
        parts.push(`--picture-size ${pictureSize}`);
      }
      if (['adjusted', 'official', 'exact'].includes(videoSize) && videoSize !== 'adjusted') {
        parts.push(`--video-size ${videoSize}`);
      }
      if (['bf16', 'fp32'].includes(vlmPrecision) && vlmPrecision !== 'bf16') {
        parts.push(`--vlm-precision ${vlmPrecision}`);
      }
      if (!gpuVideoEncode) parts.push('--no-gpu-encode');
      if (!generateAudio) parts.push('--no-audio');
      if (facefusionHyperswap) {
        parts.push('--facefusion-hyperswap');
        if (['auto', 'multi', 'single'].includes(facefusionIdentityMode) && facefusionIdentityMode !== 'auto') {
          parts.push(`--facefusion-identity-mode ${facefusionIdentityMode}`);
        }
      }
    } else {
      parts.push(`--ref-size ${cleanRefSize}`);
      if (sharp8Step && !solAttn) parts.push('--no-sol-attn');
      if (guideFirst) parts.push('--guide-first');
    }
    if (hasVideos) {
      parts.push('--videos {videos}');
      const numericStart = Number(startSeconds || 0);
      if (Number.isFinite(numericStart) && numericStart > 0) {
        parts.push(`--start ${numericStart}`);
      }
      if (codecopsdExtra && keepVideoAudio) {
        parts.push('--keep-video-audio');
      }
    }
    if (hasAudios) parts.push('--audios {audios}');
  }
  if (/^[1-9]\d{0,3}:[1-9]\d{0,3}$/.test(String(ratio || '').trim())) {
    parts.push(`--ratio ${shellQuote(String(ratio).trim())}`);
  }
  const numericRealism = Number(realismLora || 0);
  if (Number.isFinite(numericRealism) && numericRealism > 0) {
    parts.push(`--realism-lora ${numericRealism}`);
  }
  if (['relayvsr_x2_int8_convrot', 'relayvsr_x2_original'].includes(upscalePreset)) {
    parts.push(`--upscale-preset ${upscalePreset}`);
    const numericShortEdge = Number(upscaleShortEdge || 0);
    if (Number.isFinite(numericShortEdge) && numericShortEdge > 0) {
      parts.push(`--upscale-short-edge ${Math.round(numericShortEdge)}`);
    }
    if (upscalePreserveNative) parts.push('--upscale-preserve-native');
  } else if (upscalePreset === 'rtx_vsr_upscale') {
    parts.push('--upscale-preset rtx_vsr_upscale');
    if (['ultra', 'high'].includes(upscaleRtxQuality) && upscaleRtxQuality !== 'ultra') {
      parts.push(`--upscale-rtx-quality ${upscaleRtxQuality}`);
    }
    if (['short-edge', 'portrait', '2x'].includes(upscaleRtxSize) && upscaleRtxSize !== 'short-edge') {
      parts.push(`--upscale-rtx-size ${upscaleRtxSize}`);
    }
    if (upscaleRtxSharpen) parts.push('--upscale-rtx-sharpen');
  }
  parts.push('--output-dir {output_dir}');
  return `${selector}; ${parts.join(' ')}`;
}

export function parseDataUrlOrBase64(input, fallbackName = 'image.png') {
  if (typeof input === 'string') {
    const trimmed = input.trim();
    const match = /^data:([^;,]+);base64,([\s\S]+)$/i.exec(trimmed);
    if (match) {
      const mimeType = match[1].toLowerCase();
      const buffer = Buffer.from(match[2].replace(/\s+/g, ''), 'base64');
      const ext = MIME_TO_EXT[mimeType] || '.png';
      return { buffer, mimeType, originalname: safeName(fallbackName.endsWith(ext) ? fallbackName : `${fallbackName}${ext}`) };
    }
    const buffer = Buffer.from(trimmed.replace(/\s+/g, ''), 'base64');
    return { buffer, mimeType: 'image/png', originalname: safeName(fallbackName) };
  }
  if (input && typeof input === 'object' && input.type === 'base64' && typeof input.data === 'string') {
    const mimeType = String(input.mimeType || 'image/png').toLowerCase();
    const ext = MIME_TO_EXT[mimeType] || '.png';
    const rawName = path.basename(input.name || fallbackName);
    const name = rawName.includes('.') ? rawName : `${rawName}${ext}`;
    const content = input.data.replace(/^data:[^;,]+;base64,/i, '').replace(/\s+/g, '');
    return { buffer: Buffer.from(content, 'base64'), mimeType, originalname: safeName(name) };
  }
  if (input && typeof input === 'object' && input.type === 'binary' && input.data) {
    const mimeType = String(input.mimeType || 'image/png').toLowerCase();
    const ext = MIME_TO_EXT[mimeType] || '.png';
    const rawName = path.basename(input.name || fallbackName);
    const name = rawName.includes('.') ? rawName : `${rawName}${ext}`;
    return { buffer: Buffer.from(input.data), mimeType, originalname: safeName(name) };
  }
  throw new Error('Định dạng ảnh input không hợp lệ (hỗ trợ URL, data URI hoặc base64)');
}

export function buildDetachedLaunchCommand({ remoteJobDir, tag = 'main', command }) {
  const safeTag = String(tag || 'main').replace(/[^A-Za-z0-9_-]/g, '_') || 'main';
  const scriptFile = `${remoteJobDir}/.runner-${safeTag}.sh`;
  const logFile = `${remoteJobDir}/.runner-${safeTag}.log`;
  const pidFile = `${remoteJobDir}/.runner-${safeTag}.pid`;
  const exitFile = `${remoteJobDir}/.runner-${safeTag}.exit`;
  const qDir = shellQuote(remoteJobDir);
  const qScript = shellQuote(scriptFile);
  const qLog = shellQuote(logFile);
  const qPid = shellQuote(pidFile);
  const qExit = shellQuote(exitFile);
  const qExitTmp = shellQuote(`${exitFile}.tmp`);

  const scriptBody = [
    '#!/usr/bin/env bash',
    `cd ${qDir} || exit 1`,
    'write_exit() {',
    '  local status=$?',
    `  printf '%s\\n' "$status" > ${qExitTmp} && mv ${qExitTmp} ${qExit}`,
    '}',
    'trap write_exit EXIT',
    `export GPU_CLOUD_RUNNER_JOB_DIR=${qDir}`,
    String(command || ''),
    '',
  ].join('\n');
  const encoded = Buffer.from(scriptBody, 'utf8').toString('base64');

  const launchCommand = [
    `mkdir -p ${qDir}`,
    `cd ${qDir}`,
    `rm -f ${qExit} ${qPid}`,
    `: > ${qLog}`,
    `printf '%s' ${shellQuote(encoded)} | (base64 -d 2>/dev/null || base64 -D) > ${qScript}`,
    `chmod +x ${qScript}`,
    `if command -v setsid >/dev/null 2>&1; then nohup setsid bash ${qScript} </dev/null >${qLog} 2>&1 & else nohup bash ${qScript} </dev/null >${qLog} 2>&1 & fi`,
    `echo $! > ${qPid}`,
  ].join(' && ');

  return { scriptFile, logFile, pidFile, exitFile, scriptBody, launchCommand };
}

export function buildDetachedFollowCommand({ logFile, pidFile, exitFile, byteOffset = 0 }) {
  const startByte = Math.max(0, Math.floor(Number(byteOffset) || 0)) + 1;
  const qLog = shellQuote(logFile);
  const qPid = shellQuote(pidFile);
  const qExit = shellQuote(exitFile);
  const qExitTmp = shellQuote(`${exitFile}.tmp`);

  return [
    `if [ ! -f ${qLog} ] && [ ! -f ${qExit} ] && [ ! -f ${qPid} ]; then exit 2; fi`,
    `tail -c +${startByte} -f ${qLog} 2>/dev/null &`,
    'TAIL_PID=$!',
    'trap \'kill "$TAIL_PID" 2>/dev/null || true\' EXIT INT TERM',
    `while [ ! -f ${qExit} ]; do`,
    `  if [ -f ${qPid} ]; then`,
    `    RPID=$(cat ${qPid} 2>/dev/null || true)`,
    `    if [ -n "$RPID" ] && ! kill -0 "$RPID" 2>/dev/null && [ ! -f ${qExit} ]; then`,
    '      sleep 0.5',
    `      if [ ! -f ${qExit} ]; then printf '137\\n' > ${qExitTmp} && mv ${qExitTmp} ${qExit}; break; fi`,
    '    fi',
    '  fi',
    '  sleep 1',
    'done',
    'sleep 0.4',
    'kill "$TAIL_PID" 2>/dev/null || true',
    'wait "$TAIL_PID" 2>/dev/null || true',
  ].join('\n');
}

export function buildDetachedTailCommand({ logFile, byteOffset = 0 }) {
  const startByte = Math.max(0, Math.floor(Number(byteOffset) || 0)) + 1;
  return `tail -c +${startByte} ${shellQuote(logFile)} 2>/dev/null || true`;
}

export function buildSshControlPath(config) {
  const key = `${config?.username || ''}@${config?.host || ''}:${config?.port || 22}:${config?.identityPath || ''}`;
  const hash = crypto.createHash('sha1').update(key).digest('hex').slice(0, 12);
  return path.posix.join('/tmp', `gcr-ssh-${hash}.sock`);
}

export function buildTarUploadRemoteCommand(remoteJobDir, inputDir, outputDir) {
  return [
    `rm -rf ${shellQuote(inputDir)} ${shellQuote(outputDir)}`,
    `mkdir -p ${shellQuote(remoteJobDir)} ${shellQuote(inputDir)} ${shellQuote(outputDir)}`,
    `tar -xf - -C ${shellQuote(remoteJobDir)}`,
  ].join(' && ');
}

export function isTransientSshFailure(code, stderr = '') {
  if (code === 255) return true;
  return /connection reset|broken pipe|operation timed out|connection timed out|network is unreachable|no route to host|kex_exchange_identification|connection closed|controlsocket|mux_client|muxserver/i.test(String(stderr || ''));
}

const VIDEO_OUTPUT_EXTENSIONS = new Set(['.mp4', '.mov', '.m4v', '.webm', '.mkv', '.avi']);

export function formatLocalDateTime24h(date = new Date()) {
  const pad2 = (value) => String(value).padStart(2, '0');
  const day = pad2(date.getDate());
  const month = pad2(date.getMonth() + 1);
  const year = String(date.getFullYear()).padStart(4, '0');
  const hours = pad2(date.getHours());
  const minutes = pad2(date.getMinutes());
  return `${day}-${month}-${year}-${hours}-${minutes}`;
}

export function createUniqueTimestampId(isTaken, date = new Date()) {
  const base = formatLocalDateTime24h(date);
  if (!isTaken(base)) return base;
  for (let suffix = 2; suffix < 10000; suffix += 1) {
    const candidate = `${base}-${suffix}`;
    if (!isTaken(candidate)) return candidate;
  }
  throw new Error('Không tạo được tên thư mục output duy nhất');
}

export function isVideoOutputName(filePath) {
  return VIDEO_OUTPUT_EXTENSIONS.has(path.posix.extname(String(filePath || '').replaceAll('\\', '/')).toLowerCase());
}

export function planVideoOutputRenames(outputs = [], timestamp) {
  const normalizedTimestamp = String(timestamp || '').trim();
  if (!normalizedTimestamp) return [];
  const videoItems = outputs.filter((item) => typeof item?.name === 'string' && isVideoOutputName(item.name));
  const countsByDir = new Map();
  for (const item of videoItems) {
    const dir = path.posix.dirname(item.name.replaceAll('\\', '/'));
    countsByDir.set(dir, (countsByDir.get(dir) || 0) + 1);
  }
  const existingNames = new Set(outputs.map((item) => String(item?.name || '').replaceAll('\\', '/')));
  const renames = [];
  for (const item of videoItems) {
    const rel = item.name.replaceAll('\\', '/');
    const dir = path.posix.dirname(rel);
    const ext = path.posix.extname(rel);
    const base = path.posix.basename(rel);
    const countInDir = countsByDir.get(dir) || 1;
    const candidateBase = countInDir === 1
      ? `${normalizedTimestamp}${ext}`
      : (base.startsWith(`${normalizedTimestamp}-`) ? base : `${normalizedTimestamp}-${base}`);
    const nextRel = dir === '.' ? candidateBase : `${dir}/${candidateBase}`;
    if (nextRel === rel || existingNames.has(nextRel)) continue;
    existingNames.delete(rel);
    existingNames.add(nextRel);
    renames.push({ from: rel, to: nextRel });
  }
  return renames;
}
