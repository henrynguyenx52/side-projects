const form = document.querySelector('#runner-form');
const modelPreset = document.querySelector('#model-preset');
const testButton = document.querySelector('#test-ssh');
const sshResult = document.querySelector('#ssh-result');
const consoleBox = document.querySelector('#console');
const statusDot = document.querySelector('#status-dot');
const statusLabel = document.querySelector('#status-label');
const progressBar = document.querySelector('#progress-bar');
const progressStage = document.querySelector('#progress-stage');
const progressEta = document.querySelector('#progress-eta');
const jobId = document.querySelector('#job-id');
const cancelJobButton = document.querySelector('#cancel-job');
const outputList = document.querySelector('#output-list');
const outputCount = document.querySelector('#output-count');
const runButton = form.querySelector('.run-button');
const imageInput = form.elements.images;
const videoInput = form.elements.videos;
const audioInput = form.elements.audios;
const imageZone = imageInput.closest('.dropzone');
const videoZone = videoInput.closest('.dropzone');
const audioZone = audioInput?.closest('.dropzone');
const commandField = document.querySelector('#model-command-field');
const commandTokens = form.querySelector('.tokens');
const aigcOption = form.querySelector('.aigc-option');
const minimaxOptions = document.querySelector('#minimax-options');
const minimaxDuration = document.querySelector('#minimax-duration');
const minimaxRatio = document.querySelector('#minimax-ratio');
const minimaxGuideWrap = document.querySelector('#minimax-guide-wrap');
const minimaxGuideFirst = document.querySelector('#minimax-guide-first');
const minimaxRealismLora = document.querySelector('#minimax-realism-lora');
const swapOptions = document.querySelector('#swap-options');
const swapDuration = document.querySelector('#swap-duration');
const swapStart = document.querySelector('#swap-start');
const swapRatio = document.querySelector('#swap-ratio');
const swapProp = document.querySelector('#swap-prop');
const seedvr2Options = document.querySelector('#seedvr2-options');
const seedvr2Model = document.querySelector('#seedvr2-model');
const seedvr2ShortEdge = document.querySelector('#seedvr2-short-edge');
const seedvr2Color = document.querySelector('#seedvr2-color');
const flashvsrOptions = document.querySelector('#flashvsr-options');
const flashvsrMode = document.querySelector('#flashvsr-mode');
const flashvsrScale = document.querySelector('#flashvsr-scale');
const flashvsrShortEdge = document.querySelector('#flashvsr-short-edge');
const flashvsrColorFix = document.querySelector('#flashvsr-color-fix');
const standaloneCleanerPresets = ['aigc_clean', 'aigc_wan'];
const minimaxH3Fl2vaPresets = ['minimax_h3_fl2va', 'minimax_h3_fl2va_turbo'];
const minimaxH3Ref2vaPresets = ['minimax_h3_ref2va', 'minimax_h3_ref2va_turbo'];
const minimaxH3RunPresets = [...minimaxH3Fl2vaPresets, ...minimaxH3Ref2vaPresets];
const minimaxH3SwapPresets = ['minimax_h3_character_swap'];
const seedvr2Presets = ['seedvr2_upscale'];
const flashvsrPresets = ['flashvsr_upscale'];
const minimaxH3InstallPresets = ['minimax_h3_install', 'minimax_h3_install_all'];
const installOnlyPresets = ['scail2_install', 'scail2_full_install', ...minimaxH3InstallPresets];
let eventSource;
let etaTicker;
let activeJobSnapshot = null;
const seenLogs = new Set();
const LAST_JOB_KEY = 'gpu-cloud-runner:lastJobId';
const minimaxPythonSelector = 'PYTHON=""; for P in /venv/main/bin/python /opt/conda/bin/python python3; do if command -v "$P" >/dev/null 2>&1 && "$P" -c "import torch" 2>/dev/null; then PYTHON="$P"; break; fi; done; if [ -z "$PYTHON" ]; then if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; fi';
const presetCommands = {
  rvm: 'if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; if command -v uv >/dev/null; then uv pip install --python "$PYTHON" av pims tqdm pillow; else "$PYTHON" -m pip install --quiet av pims tqdm pillow; fi && "$PYTHON" {runner} --inputs {videos} --output-dir {output_dir}',
  scail2_install: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --workflow {workflow} --output-dir {output_dir}`,
  scail2_run: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --workflow {workflow} --image {images} --video {videos} --output-dir {output_dir}`,
  minimax_h3_install: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --output-dir {output_dir} --precision auto --realism`,
  minimax_h3_install_all: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task all --output-dir {output_dir} --precision auto --realism`,
  minimax_h3_fl2va: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --images {images} --prompt {prompt} --duration 7 --precision auto --output-dir {output_dir}`,
  minimax_h3_fl2va_turbo: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --images {images} --prompt {prompt} --duration 7 --turbo --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va_turbo: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --turbo --precision auto --output-dir {output_dir}`,
  minimax_h3_character_swap: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --images {images} --video {videos} --prompt {prompt} --prop {prop} --duration 5 --start 0 --precision auto --output-dir {output_dir}`,
  seedvr2_upscale: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --inputs {videos} --dit-model seedvr2_7b_int8_convrot.safetensors --short-edge 1080 --color-correction lab --output-dir {output_dir}`,
  flashvsr_upscale: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --inputs {videos} --mode tiny-long --scale 4 --short-edge 1080 --output-dir {output_dir}`,
  custom: 'python /opt/model/run.py --images {images} --videos {videos} --prompt {prompt} --output {output_dir}',
};
presetCommands.scail2_full = presetCommands.scail2_run;
presetCommands.scail2_run_20s = presetCommands.scail2_run;
presetCommands.scail2_run_v53 = presetCommands.scail2_run;
presetCommands.scail2_full_install = presetCommands.scail2_install + ' --install-only';

const statusMeta = {
  queued: ['Đang xếp hàng', 5], connecting: ['Đang kết nối', 12], preparing: ['Kiểm tra GPU', 20], uploading: ['Đang upload', 30],
  running: ['Model đang chạy', 55], cleaning: ['Đang xoá watermark AIGC', 65], downloading: ['Đang tải kết quả', 85], completed: ['Hoàn tất', 100], failed: ['Thất bại', 100],
};

function syncMiniMaxCommand() {
  const preset = modelPreset.value;
  if (!minimaxH3RunPresets.includes(preset)) return;
  let cmd = form.elements.command.value;
  const duration = minimaxDuration.value || '15';
  const ratio = minimaxRatio.value || '';
  const isRef2va = minimaxH3Ref2vaPresets.includes(preset);

  if (/--duration\s+\S+/.test(cmd)) {
    cmd = cmd.replace(/--duration\s+\S+/, `--duration ${duration}`);
  } else {
    cmd = `${cmd} --duration ${duration}`;
  }

  cmd = cmd.replace(/\s+--ratio\s+\S+/g, '');
  if (ratio) {
    cmd = cmd.replace('--output-dir', `--ratio ${ratio} --output-dir`);
  }

  cmd = cmd.replace(/\s+--guide-first/g, '');
  if (isRef2va && minimaxGuideFirst.checked) {
    cmd = cmd.replace('--output-dir', '--guide-first --output-dir');
  }

  cmd = cmd.replace(/\s+--realism-lora\s+\S+/g, '');
  if (minimaxRealismLora?.checked) {
    cmd = cmd.replace('--output-dir', '--realism-lora 0.8 --output-dir');
  }

  cmd = cmd.replace(/\s+--videos\s+\{videos\}/g, '');
  if (isRef2va && videoInput.files.length > 0) {
    cmd = cmd.replace('--output-dir', '--videos {videos} --output-dir');
  }

  cmd = cmd.replace(/\s+--audios\s+\{audios\}/g, '');
  if (isRef2va && audioInput?.files.length > 0) {
    cmd = cmd.replace('--output-dir', '--audios {audios} --output-dir');
  }

  form.elements.command.value = cmd;
}

function syncSwapCommand() {
  if (!minimaxH3SwapPresets.includes(modelPreset.value)) return;
  let cmd = form.elements.command.value;
  const duration = swapDuration?.value || '5';
  const rawStart = Number.parseFloat(swapStart?.value || '0');
  const start = Number.isFinite(rawStart) && rawStart >= 0 ? String(rawStart) : '0';
  const ratio = swapRatio?.value || '';

  if (/--duration\s+\S+/.test(cmd)) {
    cmd = cmd.replace(/--duration\s+\S+/, `--duration ${duration}`);
  } else {
    cmd = `${cmd} --duration ${duration}`;
  }

  if (/--start\s+\S+/.test(cmd)) {
    cmd = cmd.replace(/--start\s+\S+/, `--start ${start}`);
  } else {
    cmd = `${cmd} --start ${start}`;
  }

  cmd = cmd.replace(/\s+--ratio\s+\S+/g, '');
  if (ratio) {
    cmd = cmd.replace('--output-dir', `--ratio ${ratio} --output-dir`);
  }

  form.elements.command.value = cmd;
}

function syncSeedvr2Command() {
  if (!seedvr2Presets.includes(modelPreset.value)) return;
  let cmd = form.elements.command.value;
  const ditModel = seedvr2Model?.value || 'seedvr2_7b_int8_convrot.safetensors';
  const shortEdge = seedvr2ShortEdge?.value || '1080';
  const color = seedvr2Color?.value || 'lab';

  cmd = /--dit-model\s+\S+/.test(cmd)
    ? cmd.replace(/--dit-model\s+\S+/, `--dit-model ${ditModel}`)
    : `${cmd} --dit-model ${ditModel}`;
  cmd = /--short-edge\s+\S+/.test(cmd)
    ? cmd.replace(/--short-edge\s+\S+/, `--short-edge ${shortEdge}`)
    : `${cmd} --short-edge ${shortEdge}`;
  cmd = /--color-correction\s+\S+/.test(cmd)
    ? cmd.replace(/--color-correction\s+\S+/, `--color-correction ${color}`)
    : `${cmd} --color-correction ${color}`;

  form.elements.command.value = cmd;
}

function syncFlashvsrCommand() {
  if (!flashvsrPresets.includes(modelPreset.value)) return;
  let cmd = form.elements.command.value;
  const mode = flashvsrMode?.value || 'tiny-long';
  const scale = flashvsrScale?.value || '4';
  const shortEdge = flashvsrShortEdge?.value || '1080';
  const colorFix = (flashvsrColorFix?.value ?? 'true') === 'true';

  cmd = /--mode\s+\S+/.test(cmd)
    ? cmd.replace(/--mode\s+\S+/, `--mode ${mode}`)
    : `${cmd} --mode ${mode}`;
  cmd = /--scale\s+\S+/.test(cmd)
    ? cmd.replace(/--scale\s+\S+/, `--scale ${scale}`)
    : `${cmd} --scale ${scale}`;
  cmd = /--short-edge\s+\S+/.test(cmd)
    ? cmd.replace(/--short-edge\s+\S+/, `--short-edge ${shortEdge}`)
    : `${cmd} --short-edge ${shortEdge}`;
  cmd = cmd.replace(/\s+--no-color-fix/g, '');
  if (!colorFix) {
    cmd = cmd.replace('--output-dir', '--no-color-fix --output-dir');
  }

  form.elements.command.value = cmd;
}

function updatePreset() {
  const preset = modelPreset.value;
  const standaloneCleaner = standaloneCleanerPresets.includes(preset);
  const isMiniMaxRun = minimaxH3RunPresets.includes(preset);
  const isMiniMaxRef2va = minimaxH3Ref2vaPresets.includes(preset);
  const isMiniMaxSwap = minimaxH3SwapPresets.includes(preset);
  const isSeedvr2 = seedvr2Presets.includes(preset);
  const isFlashvsr = flashvsrPresets.includes(preset);
  const isMiniMaxInstall = minimaxH3InstallPresets.includes(preset);
  const hideImageZone = standaloneCleaner || isMiniMaxInstall || isSeedvr2 || isFlashvsr;
  const hideVideoZone = (isMiniMaxRun && !isMiniMaxRef2va) || isMiniMaxInstall;
  const showAudioZone = isMiniMaxRef2va;
  form.elements.command.value = presetCommands[preset] ?? '';
  form.elements.command.disabled = standaloneCleaner;
  commandField.classList.toggle('hidden', standaloneCleaner);
  commandTokens.classList.toggle('hidden', standaloneCleaner);
  minimaxOptions.classList.toggle('hidden', !isMiniMaxRun);
  minimaxGuideWrap.classList.toggle('hidden', !isMiniMaxRef2va);
  if (!isMiniMaxRef2va) minimaxGuideFirst.checked = false;
  if (isMiniMaxRun) syncMiniMaxCommand();
  swapOptions?.classList.toggle('hidden', !isMiniMaxSwap);
  if (swapProp) swapProp.disabled = !isMiniMaxSwap;
  if (isMiniMaxSwap) syncSwapCommand();
  seedvr2Options?.classList.toggle('hidden', !isSeedvr2);
  if (isSeedvr2) syncSeedvr2Command();
  flashvsrOptions?.classList.toggle('hidden', !isFlashvsr);
  if (isFlashvsr) syncFlashvsrCommand();
  form.elements.cleanAigc.disabled = standaloneCleaner || isMiniMaxInstall;
  aigcOption.classList.toggle('hidden', standaloneCleaner || isMiniMaxInstall);
  const isScail2V53 = preset === 'scail2_run_v53';
  imageInput.disabled = hideImageZone;
  imageZone.classList.toggle('hidden', hideImageZone);
  imageZone.querySelector('strong').textContent = isMiniMaxSwap
    ? 'Ảnh nhân vật (<Picture 1>…)'
    : isMiniMaxRef2va
      ? 'Ảnh nhân vật / bối cảnh (tối đa 9)'
      : isMiniMaxRun
        ? 'Ảnh First / Last Frame'
        : isScail2V53
          ? 'Ảnh toàn thân + cận mặt (1–2 ảnh)'
          : 'Ảnh reference';
  imageZone.querySelector('small').textContent = isMiniMaxSwap
    ? 'Chọn 1–9 ảnh nhân vật mới (nên rõ mặt & trang phục)'
    : isMiniMaxRef2va
      ? 'Thứ tự chọn = <Picture 1>, <Picture 2>… trong Prompt'
      : isMiniMaxRun
        ? '0 ảnh = T2VA · 1 = I2VA · 2 = First+Last'
        : isScail2V53
          ? 'Ảnh 1: Toàn thân · Ảnh 2: Cận mặt (tuỳ chọn)'
          : 'PNG, JPG, WEBP…';
  videoInput.disabled = hideVideoZone;
  videoZone.classList.toggle('hidden', hideVideoZone);
  videoInput.accept = standaloneCleaner ? '.mp4,.mov,.m4v' : 'video/*';
  videoZone.querySelector('strong').textContent = standaloneCleaner
    ? 'Video cần xử lý'
    : (isSeedvr2 || isFlashvsr)
      ? 'Video cần upscale (1–10 video)'
      : isMiniMaxSwap
        ? 'Video gốc cần swap (1 video)'
        : isMiniMaxRef2va
          ? 'Video tham chiếu (tối đa 3)'
          : 'Video reference';
  videoZone.querySelector('small').textContent = standaloneCleaner
    ? 'MP4, MOV, M4V'
    : (isSeedvr2 || isFlashvsr)
      ? 'MP4, MOV, WEBM · Upscale tuần tự và giữ audio gốc'
      : isMiniMaxSwap
        ? 'MP4, MOV, WEBM · Tự cắt theo giây bắt đầu & thời lượng'
        : isMiniMaxRef2va
          ? 'Thứ tự chọn = <Video 1>, <Video 2>… trong Prompt'
          : 'MP4, MOV, WEBM…';
  if (audioInput && audioZone) {
    audioInput.disabled = !showAudioZone;
    audioZone.classList.toggle('hidden', !showAudioZone);
  }
  document.querySelector('.prompt-field').classList.toggle('hidden', preset !== 'custom' && !isMiniMaxRun && !isMiniMaxSwap);
  const note = document.querySelector('#preset-note');
  note.classList.toggle('hidden', preset === 'custom');
  const notes = {
    scail2_run: ['SCAIL2 v4.6 · tối đa 15 giây', 'Chọn đúng 1 ảnh và 1 video. Clip ngắn hơn 15s giữ nguyên thời lượng, clip dài hơn tự cắt ở 450 frame và tải MP4 về local.'],
    scail2_run_20s: ['SCAIL2 v5.2 · tối đa 20 giây', 'Chọn đúng 1 ảnh và 1 video. Clip ngắn hơn 20s giữ nguyên thời lượng; decode height 928, render FP8 512×928 (6 steps, lightx2v 0.8, chunk 85/9, CRF 6; trên RTX 4090 tự bật Sage fp8++ & torch.compile, trên Ampere tự chuyển fp16 & bypass compile), rồi upscale lên 1080×1920.'],
    scail2_run_v53: ['SCAIL2 v5.3 · 2 ảnh tham chiếu + Context Sampling · tối đa 20 giây', 'Chọn 2 ảnh theo thứ tự (1: Toàn thân, 2: Cận cảnh khuôn mặt cùng người/ánh sáng) và 1 video (chỉ chọn 1 ảnh sẽ tự bypass cận mặt). Chạy context_sampling (81/20) giữ mặt ổn định suốt clip, 512×928, 6 steps, lightx2v 0.8, CRF 6, tự bật Sage fp8++ & torch.compile trên RTX 4090.'],
    scail2_full: ['SCAIL2 v4.6 · máy khỏe', 'Chọn đúng 1 ảnh và 1 video. Chạy FP16, xuất 1080×1920 trong ComfyUI và tự tải MP4 về máy.'],
    scail2_full_install: ['SCAIL2 Fast 15s · chỉ cài FP16', 'Cài ComfyUI, 5 custom nodes, SageAttention (wheel/compile) song song lúc tải 7 model FP16 bằng hf_xet/aria2c. Không cần ảnh hoặc video.'],
    scail2_install: ['SCAIL2 v4.6 installer', 'Kiểm tra disk nhanh, clone song song ComfyUI + 5 custom nodes, cài uv/SageAttention song song lúc tải toàn bộ 7 model bằng hf_xet/aria2c; không cần chọn input.'],
    minimax_h3_fl2va: ['MiniMax H3 FL2VA · 20 steps + Audio', 'Chọn 0–2 ảnh (1 ảnh = First Frame, 2 ảnh = First + Last Frame) và nhập Prompt. Tự tải song song (aria2c x16), chọn INT8 (cu130) hoặc FP8, bật SageAttention & expandable CUDA.'],
    minimax_h3_fl2va_turbo: ['MiniMax H3 FL2VA · Turbo 8 steps + Audio', 'Chạy nhanh gấp ~2.5x với 8-step Lightning LoRA + SageAttention + NVFP4 Qwen3-VL. Chọn 0–2 ảnh (First/Last Frame) và nhập Prompt.'],
    minimax_h3_ref2va_turbo: ['MiniMax H3 Ref2VA · Turbo 4 steps + Audio', 'Khoá mặt/dáng/giọng bằng tối đa 9 ảnh (<Picture N>), 3 video (<Video N>) và 3 audio (<Audio N>). Tự giữ tỷ lệ 9:16, ref_image_size=max; thêm --guide-first để ghim <Picture 1> làm Frame 0.'],
    minimax_h3_ref2va: ['MiniMax H3 Ref2VA · 20 steps + Audio', 'Khoá nhân vật, chuyển động & giọng chất lượng cao (20 steps + SageAttention). Chọn tối đa 9 ảnh (<Picture N>), 3 video (<Video N>) và 3 audio (<Audio N>).'],
    minimax_h3_character_swap: ['MiniMax H3 Character Swap · Giữ đồ vật + Audio', 'Chọn 1–9 ảnh nhân vật (<Picture 1>…) và 1 video gốc. Tự cắt/chuẩn hoá 24 fps, giữ tỷ lệ video gốc, nạp Character Swap LoRA v1.1 + DMD 8-step Turbo và giữ âm thanh gốc.'],
    seedvr2_upscale: ['SeedVR2 Upscale · Native ComfyUI + Audio', 'Chọn từ 1 đến 10 video. Mặc định dùng seedvr2_7b_int8_convrot (chạy vừa L4 22 GB VRAM), tự chia temporal chunk tránh OOM, chỉnh màu LAB và giữ nguyên FPS + audio gốc.'],
    flashvsr_upscale: ['FlashVSR v1.1 · Tiny Long + Audio', 'Chọn từ 1 đến 10 video (tối thiểu 21 frame). Mặc định dùng Tiny Long (streaming low-VRAM cho L4) ở 4x rồi đưa về 1080p, bật tiling + color fix và giữ nguyên FPS + audio gốc.'],
    minimax_h3_install_all: ['MiniMax H3 (FL2VA + Ref2VA) installer', 'Cài ComfyUI/SageAttention song song lúc tải đồng thời cả 7 file FL2VA + Ref2VA (tối đa 8 luồng aria2c x16; cần đĩa trống ~75–80 GiB).'],
    minimax_h3_install: ['MiniMax H3 FL2VA installer', 'Cài ComfyUI + SageAttention + aria2c và tải song song bộ model MiniMax H3 FL2VA (tự nhận INT8 cho CUDA 13+ hoặc FP8).'],
    rvm: ['RVM test flow', 'Xuất preview nền xanh, foreground và alpha matte cho mỗi video.'],
    aigc_clean: ['Xoá watermark AIGC trên GPU', 'Chọn từ 1 đến 10 video MP4, MOV hoặc M4V. App chạy 2D VAE SynthID + làm sạch audio/lưới pixel rồi tải về Local outputs.'],
    aigc_wan: ['Xoá watermark AIGC bằng Wan 2.1 (10 steps)', 'Chọn từ 1 đến 10 video MP4, MOV hoặc M4V. Chạy Wan 720p BF16 (chunk 81f, strength 0.45), làm sạch audio + phá lưới pixel và upscale về độ phân giải gốc.'],
  };
  const [title, description] = notes[preset] || ['', ''];
  note.querySelector('strong').textContent = title;
  note.querySelector('span').textContent = description;
}

modelPreset.addEventListener('change', updatePreset);
minimaxDuration.addEventListener('change', syncMiniMaxCommand);
minimaxRatio.addEventListener('change', syncMiniMaxCommand);
minimaxGuideFirst.addEventListener('change', syncMiniMaxCommand);
minimaxRealismLora?.addEventListener('change', syncMiniMaxCommand);
swapDuration?.addEventListener('change', syncSwapCommand);
swapStart?.addEventListener('input', syncSwapCommand);
swapRatio?.addEventListener('change', syncSwapCommand);
seedvr2Model?.addEventListener('change', syncSeedvr2Command);
seedvr2ShortEdge?.addEventListener('change', syncSeedvr2Command);
seedvr2Color?.addEventListener('change', syncSeedvr2Command);
flashvsrMode?.addEventListener('change', syncFlashvsrCommand);
flashvsrScale?.addEventListener('change', syncFlashvsrCommand);
flashvsrShortEdge?.addEventListener('change', syncFlashvsrCommand);
flashvsrColorFix?.addEventListener('change', syncFlashvsrCommand);
updatePreset();

void (async () => {
  try {
    const response = await fetch('/api/config');
    if (!response.ok) return;
    const config = await response.json();
    if (config.sshCommand && !form.elements.sshCommand.value.trim()) {
      form.elements.sshCommand.value = config.sshCommand;
    }
    if (config.remoteBase && (!form.elements.remoteBase.value.trim() || form.elements.remoteBase.value === '/workspace/gpu-jobs')) {
      form.elements.remoteBase.value = config.remoteBase;
    }
  } catch {
    // Ignore initial config fetch errors.
  }
})();

void (async () => {
  try {
    const response = await fetch('/api/jobs');
    if (!response.ok) return;
    const payload = await response.json();
    const list = Array.isArray(payload.jobs) ? payload.jobs : [];
    const savedId = localStorage.getItem(LAST_JOB_KEY);
    const activeJob = list.find((item) => !['completed', 'failed'].includes(item.status));
    const targetJob = activeJob || (savedId ? list.find((item) => item.id === savedId) : null);
    if (!targetJob) return;
    resetConsole();
    if (['completed', 'failed'].includes(targetJob.status)) {
      jobId.textContent = targetJob.id.toUpperCase();
      setStatus(targetJob);
      runButton.disabled = false;
      runButton.querySelector('span').textContent = 'Run another job';
    } else {
      followJob(targetJob);
    }
  } catch {
    // Ignore initial job restore errors.
  }
})();

cancelJobButton.addEventListener('click', async () => {
  if (!activeJobSnapshot?.id) return;
  cancelJobButton.disabled = true;
  try {
    await fetch(`/api/jobs/${encodeURIComponent(activeJobSnapshot.id)}/cancel`, { method: 'POST' });
  } finally {
    cancelJobButton.disabled = false;
  }
});

for (const input of form.querySelectorAll('.dropzone input')) {
  const zone = input.closest('.dropzone');
  input.addEventListener('change', () => {
    renderSelected(input);
    syncMiniMaxCommand();
  });
  for (const event of ['dragenter', 'dragover']) zone.addEventListener(event, () => zone.classList.add('drag'));
  for (const event of ['dragleave', 'drop']) zone.addEventListener(event, () => zone.classList.remove('drag'));
}

function renderSelected(input) {
  const list = input.closest('.dropzone').querySelector('.file-list');
  list.innerHTML = [...input.files].map((file) => `<span>${escapeHtml(file.name)} · ${formatBytes(file.size)}</span>`).join('');
}

document.querySelectorAll('[data-token]').forEach((button) => button.addEventListener('click', () => {
  const command = form.elements.command;
  const start = command.selectionStart;
  command.setRangeText(button.dataset.token, start, command.selectionEnd, 'end');
  command.focus();
}));

function authPayload() {
  return { sshCommand: form.elements.sshCommand.value };
}

testButton.addEventListener('click', async () => {
  testButton.disabled = true;
  testButton.textContent = 'Đang test…';
  sshResult.className = 'inline-message hidden';
  try {
    const response = await fetch('/api/ssh/test', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(authPayload()) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    sshResult.textContent = data.message;
    sshResult.className = 'inline-message';
  } catch (error) {
    sshResult.textContent = error.message || 'Không thể kết nối';
    sshResult.className = 'inline-message error';
  } finally {
    testButton.disabled = false;
    testButton.textContent = 'Test SSH';
  }
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const standaloneCleaner = standaloneCleanerPresets.includes(modelPreset.value);
  const images = imageInput.disabled ? 0 : imageInput.files.length;
  const videos = videoInput.disabled ? 0 : videoInput.files.length;
  const audios = !audioInput || audioInput.disabled ? 0 : audioInput.files.length;
  const promptText = form.elements.prompt.value.trim();
  if (standaloneCleaner && (videos < 1 || videos > 10 || [...videoInput.files].some((file) => !/\.(mp4|mov|m4v)$/i.test(file.name)))) {
    return showFormError('Chọn từ 1 đến 10 video MP4, MOV hoặc M4V để xoá watermark AIGC.');
  }
  const installOnly = installOnlyPresets.includes(modelPreset.value);
  const isMiniMaxRun = minimaxH3RunPresets.includes(modelPreset.value);
  const isMiniMaxRef2va = minimaxH3Ref2vaPresets.includes(modelPreset.value);
  const isMiniMaxSwap = minimaxH3SwapPresets.includes(modelPreset.value);
  const isSeedvr2 = seedvr2Presets.includes(modelPreset.value);
  const isFlashvsr = flashvsrPresets.includes(modelPreset.value);
  if (!images && !videos && !installOnly && !isMiniMaxRun) return showFormError('Chọn ít nhất một ảnh hoặc video reference.');
  if (modelPreset.value === 'rvm' && !videos) return showFormError('RVM cần ít nhất một video reference.');
  if (isSeedvr2 && (videos < 1 || videos > 10)) return showFormError('SeedVR2 Upscale cần từ 1 đến 10 video.');
  if (isFlashvsr && (videos < 1 || videos > 10)) return showFormError('FlashVSR Upscale cần từ 1 đến 10 video.');
  const scail2Run = ['scail2_run', 'scail2_run_20s', 'scail2_run_v53', 'scail2_full'].includes(modelPreset.value);
  if (modelPreset.value === 'scail2_run_v53' && (images < 1 || images > 2)) {
    return showFormError('SCAIL2 v5.3 cần 1 hoặc 2 ảnh reference (1: Toàn thân, 2: Cận cảnh mặt).');
  }
  if (scail2Run && modelPreset.value !== 'scail2_run_v53' && images !== 1) return showFormError('Run SCAIL2 cần đúng 1 ảnh reference.');
  if (scail2Run && videos !== 1) return showFormError('Run SCAIL2 cần đúng 1 video driving.');
  if (isMiniMaxSwap && (images < 1 || images > 9)) return showFormError('MiniMax H3 Character Swap cần từ 1 đến 9 ảnh nhân vật.');
  if (isMiniMaxSwap && videos !== 1) return showFormError('MiniMax H3 Character Swap cần đúng 1 video reference.');
  if (isMiniMaxRun && !isMiniMaxRef2va && images > 2) return showFormError('MiniMax H3 FL2VA chỉ nhận tối đa 2 ảnh (First Frame và Last Frame).');
  if (isMiniMaxRef2va && images > 9) return showFormError('MiniMax H3 Ref2VA chỉ nhận tối đa 9 ảnh reference.');
  if (isMiniMaxRef2va && videos > 3) return showFormError('MiniMax H3 Ref2VA chỉ nhận tối đa 3 video reference (<Video 1>..3).');
  if (isMiniMaxRef2va && audios > 3) return showFormError('MiniMax H3 Ref2VA chỉ nhận tối đa 3 audio reference (<Audio 1>..3).');
  if (isMiniMaxRun && !images && !videos && !audios && !promptText) return showFormError('Cần nhập Prompt khi chạy MiniMax H3 không có ảnh/video/audio tham chiếu (T2VA).');

  runButton.disabled = true;
  runButton.querySelector('span').textContent = 'Đang tạo job…';
  resetConsole();
  try {
    const data = new FormData(form);
    if (modelPreset.value === 'scail2_full_install' || minimaxH3InstallPresets.includes(modelPreset.value)) {
      data.delete('images');
      data.delete('videos');
      data.delete('audios');
    } else if (isMiniMaxRun && !isMiniMaxRef2va) {
      data.delete('videos');
      data.delete('audios');
    } else if (!isMiniMaxRef2va) {
      data.delete('audios');
      if (isSeedvr2 || isFlashvsr) data.delete('images');
    }
    const response = await fetch('/api/jobs', { method: 'POST', body: data });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    followJob(payload.job);
  } catch (error) {
    appendLog({ time: new Date().toISOString(), stream: 'stderr', message: error.message });
    setStatus({ status: 'failed', error: error.message, outputs: [] });
    runButton.disabled = false;
    runButton.querySelector('span').textContent = 'Run on cloud GPU';
  }
});

function followJob(job) {
  eventSource?.close();
  localStorage.setItem(LAST_JOB_KEY, job.id);
  jobId.textContent = job.id.toUpperCase();
  const isDone = ['completed', 'failed'].includes(job.status);
  runButton.disabled = !isDone;
  runButton.querySelector('span').textContent = isDone ? 'Run another job' : 'Đang chạy trên GPU…';
  cancelJobButton.classList.toggle('hidden', isDone);
  setStatus(job);
  if (isDone) return;
  eventSource = new EventSource(`/api/jobs/${job.id}/events`);
  eventSource.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.type === 'log') appendLog(message.entry);
    if (message.type === 'status') {
      setStatus(message.job);
      if (['completed', 'failed'].includes(message.job.status)) {
        eventSource.close();
        cancelJobButton.classList.add('hidden');
        runButton.disabled = false;
        runButton.querySelector('span').textContent = 'Run another job';
      }
    }
  };
}

function formatDuration(totalSeconds) {
  const seconds = Math.max(0, Math.round(totalSeconds));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${secs}s`;
  return `${secs}s`;
}

function renderProgressMeta(job) {
  const label = (statusMeta[job.status] || [job.status, 0])[0];
  const fallbackPercent = (statusMeta[job.status] || [job.status, 0])[1];
  const progress = job.progress || {};
  const percent = typeof progress.percent === 'number' ? progress.percent : fallbackPercent;
  const stage = progress.stage || label;
  progressBar.style.width = `${percent}%`;
  progressStage.textContent = `${percent}% · ${stage}`;

  if (job.status === 'completed') {
    const totalMs = job.createdAt && job.updatedAt ? Date.parse(job.updatedAt) - Date.parse(job.createdAt) : 0;
    progressEta.textContent = totalMs > 0 ? `Tổng ${formatDuration(totalMs / 1000)}` : 'Xong 100%';
    return;
  }
  if (job.status === 'failed') {
    progressEta.textContent = 'Đã dừng';
    return;
  }
  if (typeof progress.etaSeconds === 'number') {
    const elapsedSinceUpdate = progress.updatedAt ? Math.max(0, (Date.now() - Date.parse(progress.updatedAt)) / 1000) : 0;
    const remaining = Math.max(0, progress.etaSeconds - elapsedSinceUpdate);
    const finishAt = new Date(Date.now() + remaining * 1000).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', hour12: false });
    progressEta.textContent = remaining > 0 ? `Còn ~${formatDuration(remaining)} · Xong ~${finishAt}` : 'Sắp xong…';
    return;
  }
  progressEta.textContent = 'Đang ước lượng…';
}

function syncEtaTicker(job) {
  clearInterval(etaTicker);
  activeJobSnapshot = job;
  if (!job || ['completed', 'failed'].includes(job.status)) return;
  etaTicker = setInterval(() => {
    if (activeJobSnapshot) renderProgressMeta(activeJobSnapshot);
  }, 1000);
}

function setStatus(job) {
  const [label] = statusMeta[job.status] || [job.status, 0];
  statusLabel.textContent = label;
  renderProgressMeta(job);
  syncEtaTicker(job);
  statusDot.className = `status-dot ${job.status === 'failed' ? 'error' : job.status === 'completed' ? 'done' : 'active'}`;
  for (const entry of job.logs || []) appendLog(entry);
  if (job.outputs) renderOutputs(job.id, job.outputs);
}

function appendLog(entry) {
  const logKey = `${entry.time}|${entry.stream}|${entry.message}`;
  if (seenLogs.has(logKey)) return;
  seenLogs.add(logKey);
  consoleBox.querySelector('.empty-console')?.remove();
  const line = document.createElement('p');
  line.className = entry.stream;
  const time = new Date(entry.time).toLocaleTimeString('vi-VN', { hour12: false });
  line.innerHTML = `<span class="timestamp">${time}</span>${escapeHtml(entry.message)}`;
  consoleBox.append(line);
  consoleBox.scrollTop = consoleBox.scrollHeight;
}

function renderOutputs(id, outputs) {
  outputCount.textContent = `${outputs.length} files`;
  if (!outputs.length) { outputList.innerHTML = '<p>Chưa có kết quả.</p>'; return; }
  outputList.innerHTML = outputs.map((file) => `<a class="output-file" href="/api/jobs/${encodeURIComponent(id)}/files/${file.name.split('/').map(encodeURIComponent).join('/')}"><span>${escapeHtml(file.name)}</span><span>${formatBytes(file.size)} ↓</span></a>`).join('');
}

function resetConsole() {
  clearInterval(etaTicker);
  activeJobSnapshot = null;
  seenLogs.clear();
  progressBar.style.width = '0%';
  progressStage.textContent = '0% · Đang khởi tạo job…';
  progressEta.textContent = 'Đang ước lượng…';
  consoleBox.innerHTML = '<p class="empty-console">Đang khởi tạo job…</p>';
  outputList.innerHTML = '<p>Chưa có kết quả.</p>';
  outputCount.textContent = '0 files';
}

function showFormError(message) {
  sshResult.textContent = message;
  sshResult.className = 'inline-message error';
  sshResult.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

function escapeHtml(value) {
  return String(value).replace(/[&<>'"]/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[char]);
}

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** index).toFixed(index ? 1 : 0)} ${units[index]}`;
}
