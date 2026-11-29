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
const outputList = document.querySelector('#output-list');
const outputCount = document.querySelector('#output-count');
const runButton = form.querySelector('.run-button');
const imageInput = form.elements.images;
const videoInput = form.elements.videos;
const imageZone = imageInput.closest('.dropzone');
const videoZone = videoInput.closest('.dropzone');
const commandField = document.querySelector('#model-command-field');
const commandTokens = form.querySelector('.tokens');
const aigcOption = form.querySelector('.aigc-option');
const standaloneCleanerPresets = ['aigc_clean', 'aigc_wan'];
const minimaxH3Fl2vaPresets = ['minimax_h3_fl2va', 'minimax_h3_fl2va_turbo'];
const minimaxH3Ref2vaPresets = ['minimax_h3_ref2va', 'minimax_h3_ref2va_turbo'];
const minimaxH3RunPresets = [...minimaxH3Fl2vaPresets, ...minimaxH3Ref2vaPresets];
const minimaxH3InstallPresets = ['minimax_h3_install', 'minimax_h3_install_all'];
const installOnlyPresets = ['scail2_install', 'scail2_full_install', ...minimaxH3InstallPresets];
let eventSource;
let etaTicker;
let activeJobSnapshot = null;
const seenLogs = new Set();
const minimaxPythonSelector = 'PYTHON=""; for P in /venv/main/bin/python /opt/conda/bin/python python3; do if command -v "$P" >/dev/null 2>&1 && "$P" -c "import torch" 2>/dev/null; then PYTHON="$P"; break; fi; done; if [ -z "$PYTHON" ]; then if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; fi';
const presetCommands = {
  rvm: 'if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; if command -v uv >/dev/null; then uv pip install --python "$PYTHON" av pims tqdm pillow; else "$PYTHON" -m pip install --quiet av pims tqdm pillow; fi && "$PYTHON" {runner} --inputs {videos} --output-dir {output_dir}',
  scail2_install: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --workflow {workflow} --output-dir {output_dir}`,
  scail2_run: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --workflow {workflow} --image {images} --video {videos} --output-dir {output_dir}`,
  minimax_h3_install: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --output-dir {output_dir} --precision auto`,
  minimax_h3_install_all: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task all --output-dir {output_dir} --precision auto`,
  minimax_h3_fl2va: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --images {images} --prompt {prompt} --duration 7 --precision auto --output-dir {output_dir}`,
  minimax_h3_fl2va_turbo: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --images {images} --prompt {prompt} --duration 7 --turbo --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va_turbo: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --turbo --precision auto --output-dir {output_dir}`,
  custom: 'python /opt/model/run.py --images {images} --videos {videos} --prompt {prompt} --output {output_dir}',
};
presetCommands.scail2_full = presetCommands.scail2_run;
presetCommands.scail2_run_20s = presetCommands.scail2_run;
presetCommands.scail2_full_install = presetCommands.scail2_install + ' --install-only';

const statusMeta = {
  queued: ['Đang xếp hàng', 5], connecting: ['Đang kết nối', 12], preparing: ['Kiểm tra GPU', 20], uploading: ['Đang upload', 30],
  running: ['Model đang chạy', 55], cleaning: ['Đang xoá watermark AIGC', 65], downloading: ['Đang tải kết quả', 85], completed: ['Hoàn tất', 100], failed: ['Thất bại', 100],
};

function updatePreset() {
  const preset = modelPreset.value;
  const standaloneCleaner = standaloneCleanerPresets.includes(preset);
  const isMiniMaxRun = minimaxH3RunPresets.includes(preset);
  const isMiniMaxRef2va = minimaxH3Ref2vaPresets.includes(preset);
  const isMiniMaxInstall = minimaxH3InstallPresets.includes(preset);
  const hideImageZone = standaloneCleaner || isMiniMaxInstall;
  const hideVideoZone = isMiniMaxRun || isMiniMaxInstall;
  form.elements.command.value = presetCommands[preset] ?? '';
  form.elements.command.disabled = standaloneCleaner;
  commandField.classList.toggle('hidden', standaloneCleaner);
  commandTokens.classList.toggle('hidden', standaloneCleaner);
  form.elements.cleanAigc.disabled = standaloneCleaner || isMiniMaxInstall;
  aigcOption.classList.toggle('hidden', standaloneCleaner || isMiniMaxInstall);
  imageInput.disabled = hideImageZone;
  imageZone.classList.toggle('hidden', hideImageZone);
  imageZone.querySelector('strong').textContent = isMiniMaxRef2va
    ? 'Ảnh nhân vật / bối cảnh (tối đa 9)'
    : isMiniMaxRun
      ? 'Ảnh First / Last Frame'
      : 'Ảnh reference';
  imageZone.querySelector('small').textContent = isMiniMaxRef2va
    ? 'Thứ tự chọn = <Picture 1>, <Picture 2>… trong Prompt'
    : isMiniMaxRun
      ? '0 ảnh = T2VA · 1 = I2VA · 2 = First+Last'
      : 'PNG, JPG, WEBP…';
  videoInput.disabled = hideVideoZone;
  videoZone.classList.toggle('hidden', hideVideoZone);
  videoInput.accept = standaloneCleaner ? '.mp4,.mov,.m4v' : 'video/*';
  videoZone.querySelector('strong').textContent = standaloneCleaner ? 'Video cần xử lý' : 'Video reference';
  videoZone.querySelector('small').textContent = standaloneCleaner ? 'MP4, MOV, M4V' : 'MP4, MOV, WEBM…';
  document.querySelector('.prompt-field').classList.toggle('hidden', preset !== 'custom' && !isMiniMaxRun);
  const note = document.querySelector('#preset-note');
  note.classList.toggle('hidden', preset === 'custom');
  const notes = {
    scail2_run: ['SCAIL2 v4.6 · tối đa 15 giây', 'Chọn đúng 1 ảnh và 1 video. App tự giới hạn 450 frame, chạy workflow low-memory và tải MP4 về local.'],
    scail2_run_20s: ['SCAIL2 Low Memory · 20 giây', 'Chọn đúng 1 ảnh và 1 video. Render FP8 với giới hạn 704 px, rồi upscale MP4 lên 1080×1920.'],
    scail2_full: ['SCAIL2 v4.6 · máy khỏe', 'Chọn đúng 1 ảnh và 1 video. Chạy FP16, xuất 1080×1920 trong ComfyUI và tự tải MP4 về máy.'],
    scail2_full_install: ['SCAIL2 Fast 15s · chỉ cài FP16', 'Cài ComfyUI, 5 custom nodes, SageAttention (wheel/compile) song song lúc tải 7 model FP16 bằng hf_xet/aria2c. Không cần ảnh hoặc video.'],
    scail2_install: ['SCAIL2 v4.6 installer', 'Kiểm tra disk nhanh, clone song song ComfyUI + 5 custom nodes, cài uv/SageAttention song song lúc tải toàn bộ 7 model bằng hf_xet/aria2c; không cần chọn input.'],
    minimax_h3_fl2va: ['MiniMax H3 FL2VA · 20 steps + Audio', 'Chọn 0–2 ảnh (1 ảnh = First Frame, 2 ảnh = First + Last Frame) và nhập Prompt. Tự tải song song (aria2c x16), chọn INT8 (cu130) hoặc FP8, bật SageAttention & expandable CUDA.'],
    minimax_h3_fl2va_turbo: ['MiniMax H3 FL2VA · Turbo 8 steps + Audio', 'Chạy nhanh gấp ~2.5x với 8-step Lightning LoRA + SageAttention + NVFP4 Qwen3-VL. Chọn 0–2 ảnh (First/Last Frame) và nhập Prompt.'],
    minimax_h3_ref2va_turbo: ['MiniMax H3 Ref2VA · Turbo 4 steps + Audio', 'Khoá mặt & trang phục nhiều nhân vật bằng 1–9 ảnh tham chiếu (<Picture 1>, <Picture 2>…). Tự giữ tỷ lệ 9:16, ref_image_size=max; thêm --guide-first nếu muốn ghim <Picture 1> làm Frame 0.'],
    minimax_h3_ref2va: ['MiniMax H3 Ref2VA · 20 steps + Audio', 'Khoá mặt & bối cảnh chất lượng cao với 20 steps + SageAttention. Chọn tối đa 9 ảnh tương ứng <Picture 1>..9 trong Prompt; thêm --guide-first để ghim <Picture 1> làm Frame 0.'],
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

for (const input of form.querySelectorAll('.dropzone input')) {
  const zone = input.closest('.dropzone');
  input.addEventListener('change', () => renderSelected(input));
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
  const promptText = form.elements.prompt.value.trim();
  if (standaloneCleaner && (videos < 1 || videos > 10 || [...videoInput.files].some((file) => !/\.(mp4|mov|m4v)$/i.test(file.name)))) {
    return showFormError('Chọn từ 1 đến 10 video MP4, MOV hoặc M4V để xoá watermark AIGC.');
  }
  const installOnly = installOnlyPresets.includes(modelPreset.value);
  const isMiniMaxRun = minimaxH3RunPresets.includes(modelPreset.value);
  const isMiniMaxRef2va = minimaxH3Ref2vaPresets.includes(modelPreset.value);
  if (!images && !videos && !installOnly && !isMiniMaxRun) return showFormError('Chọn ít nhất một ảnh hoặc video reference.');
  if (modelPreset.value === 'rvm' && !videos) return showFormError('RVM cần ít nhất một video reference.');
  const scail2Run = ['scail2_run', 'scail2_run_20s', 'scail2_full'].includes(modelPreset.value);
  if (scail2Run && images !== 1) return showFormError('Run SCAIL2 cần đúng 1 ảnh reference.');
  if (scail2Run && videos !== 1) return showFormError('Run SCAIL2 cần đúng 1 video driving.');
  if (isMiniMaxRun && !isMiniMaxRef2va && images > 2) return showFormError('MiniMax H3 FL2VA chỉ nhận tối đa 2 ảnh (First Frame và Last Frame).');
  if (isMiniMaxRef2va && images > 9) return showFormError('MiniMax H3 Ref2VA chỉ nhận tối đa 9 ảnh reference.');
  if (isMiniMaxRun && !images && !promptText) return showFormError('Cần nhập Prompt khi chạy MiniMax H3 không có ảnh (T2VA).');

  runButton.disabled = true;
  runButton.querySelector('span').textContent = 'Đang tạo job…';
  resetConsole();
  try {
    const data = new FormData(form);
    if (modelPreset.value === 'scail2_full_install' || minimaxH3InstallPresets.includes(modelPreset.value)) {
      data.delete('images');
      data.delete('videos');
    } else if (isMiniMaxRun) {
      data.delete('videos');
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
  jobId.textContent = job.id.toUpperCase();
  setStatus(job);
  eventSource = new EventSource(`/api/jobs/${job.id}/events`);
  eventSource.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.type === 'log') appendLog(message.entry);
    if (message.type === 'status') {
      setStatus(message.job);
      if (['completed', 'failed'].includes(message.job.status)) {
        eventSource.close();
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
