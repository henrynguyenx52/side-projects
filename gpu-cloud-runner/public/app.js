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
const cancelDialog = document.querySelector('#cancel-dialog');
const cancelForm = document.querySelector('#cancel-form');
const cancelBack = document.querySelector('#cancel-back');
const cancelConfirm = document.querySelector('#cancel-confirm');
const cancelMessage = document.querySelector('#cancel-message');
const outputList = document.querySelector('#output-list');
const outputCount = document.querySelector('#output-count');
const runButton = form.querySelector('.run-button');
const imageInput = form.elements.images;
const sceneImageInput = form.elements.sceneImage;
const videoInput = form.elements.videos;
const audioInput = form.elements.audios;
const imageZone = imageInput.closest('.dropzone');
const sceneZone = sceneImageInput.closest('.dropzone');
const videoZone = videoInput.closest('.dropzone');
const audioZone = audioInput.closest('.dropzone');
const selectedImages = [];
const selectedSceneImages = [];
const selectedVideos = [];
const selectedAudios = [];
const referencePickers = [
  { input: imageInput, zone: imageZone, files: selectedImages, extensions: /\.(png|jpe?g|webp|gif|bmp|avif)$/i },
  { input: sceneImageInput, zone: sceneZone, files: selectedSceneImages, extensions: /\.(png|jpe?g|webp|gif|bmp|avif)$/i },
  { input: videoInput, zone: videoZone, files: selectedVideos, extensions: /\.(mp4|m4v|mov|webm|mkv|avi|mpe?g|wmv|flv|ogv|3gp|mxf|m2ts|ts)$/i },
  { input: audioInput, zone: audioZone, files: selectedAudios, extensions: /\.(wav|wave|mp3|m4a|aac|flac|ogg|oga|opus|aif[fc]?|wma|webm|amr)$/i },
];
const imagePreviewUrls = new WeakMap();
const imagesToCutOut = new WeakSet();
const commandField = document.querySelector('#model-command-field');
const commandTokens = form.querySelector('.tokens');
const scail2Options = document.querySelector('#scail2-options');
const scail2UpscalePreset = document.querySelector('#scail2-upscale-preset');
const scail2UpscaleEdgeWrap = document.querySelector('#scail2-upscale-edge-wrap');
const scail2UpscaleShortEdge = document.querySelector('#scail2-upscale-short-edge');
const scail2RtxVsrWrap = document.querySelector('#scail2-rtx-vsr-wrap');
const scail2RtxVsrQuality = document.querySelector('#scail2-rtx-vsr-quality');
const scail2RtxVsrSize = document.querySelector('#scail2-rtx-vsr-size');
const scail2RtxVsrSharpen = document.querySelector('#scail2-rtx-vsr-sharpen');
const minimaxOptions = document.querySelector('#minimax-options');
const minimaxSkipSetup = form.elements.skipSetup;
const minimaxSkipSetupWrap = document.querySelector('#minimax-skip-setup-wrap');
const minimaxDuration = document.querySelector('#minimax-duration');
const minimaxStartWrap = document.querySelector('#minimax-start-wrap');
const minimaxStart = document.querySelector('#minimax-start');
const minimaxResolution = document.querySelector('#minimax-ratio');
const minimaxRef2vaModelWrap = document.querySelector('#minimax-ref2va-model-wrap');
const minimaxRef2vaModel = document.querySelector('#minimax-ref2va-model');
const minimaxGuideWrap = document.querySelector('#minimax-guide-wrap');
const minimaxGuideFirst = document.querySelector('#minimax-guide-first');
const minimaxRealismLora = document.querySelector('#minimax-realism-lora');
const minimaxUpscalePreset = document.querySelector('#minimax-upscale-preset');
const minimaxUpscaleEdgeWrap = document.querySelector('#minimax-upscale-edge-wrap');
const minimaxUpscaleShortEdge = document.querySelector('#minimax-upscale-short-edge');
const minimaxRtxVsrWrap = document.querySelector('#minimax-rtx-vsr-wrap');
const minimaxRtxVsrQuality = document.querySelector('#minimax-rtx-vsr-quality');
const minimaxRtxVsrSize = document.querySelector('#minimax-rtx-vsr-size');
const minimaxRtxVsrSharpen = document.querySelector('#minimax-rtx-vsr-sharpen');
const codecopsdOptions = document.querySelector('#codecopsd-options');
const codecopsdPictureSize = document.querySelector('#codecopsd-picture-size');
const codecopsdVideoSize = document.querySelector('#codecopsd-video-size');
const codecopsdPruning = document.querySelector('#codecopsd-pruning');
const codecopsdSolAttn = document.querySelector('#codecopsd-sol-attn');
const codecopsdKeepAudio = document.querySelector('#codecopsd-keep-audio');
const codecopsdFaceFusion = document.querySelector('#codecopsd-facefusion-hyperswap');
const codecopsdFaceFusionModeWrap = document.querySelector('#codecopsd-facefusion-mode-wrap');
const codecopsdFaceFusionMode = document.querySelector('#codecopsd-facefusion-mode');
const swapOptions = document.querySelector('#swap-options');
const swapDuration = document.querySelector('#swap-duration');
const swapStart = document.querySelector('#swap-start');
const swapResolution = document.querySelector('#swap-ratio');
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
const relayvsrOptions = document.querySelector('#relayvsr-options');
const relayvsrShortEdge = document.querySelector('#relayvsr-short-edge');
const relayvsrDetailWrap = document.querySelector('#relayvsr-detail-wrap');
const relayvsrDetail = document.querySelector('#relayvsr-detail');
const relayvsrOffloadWrap = document.querySelector('#relayvsr-offload-wrap');
const relayvsrOffload = document.querySelector('#relayvsr-offload');
const relayvsrPreserveNative = document.querySelector('#relayvsr-preserve-native');
const rtxVsrOptions = document.querySelector('#rtx-vsr-options');
const rtxVsrQuality = document.querySelector('#rtx-vsr-quality');
const rtxVsrSize = document.querySelector('#rtx-vsr-size');
const rtxVsrSharpen = document.querySelector('#rtx-vsr-sharpen');
const h3frPlusOptions = document.querySelector('#h3fr-plus-options');
const h3frMode = document.querySelector('#h3fr-mode');
const h3frDenoise = document.querySelector('#h3fr-denoise');
const h3frCanvas = document.querySelector('#h3fr-canvas');
const h3frSteps = document.querySelector('#h3fr-steps');
const h3frFlowLock = document.querySelector('#h3fr-flow-lock');
const h3frToneMatch = document.querySelector('#h3fr-tone-match');
const h3frV2Enhance = document.querySelector('#h3fr-v2-enhance');
const h3frMultiPerson = document.querySelector('#h3fr-multi-person');
const faceFusionOptions = document.querySelector('#facefusion-options');
const ffIdentityMode = document.querySelector('#ff-identity-mode');
const ffMatchThresholdWrap = document.querySelector('#ff-match-threshold-wrap');
const ffMatchThreshold = document.querySelector('#ff-match-threshold');
const ffReferenceDistanceWrap = document.querySelector('#ff-reference-distance-wrap');
const ffReferenceDistance = document.querySelector('#ff-reference-distance');
const ffSkipProfileWrap = document.querySelector('#ff-skip-profile-wrap');
const ffSkipExtremeProfile = document.querySelector('#ff-skip-extreme-profile');
const ffSwapperModel = document.querySelector('#ff-swapper-model');
const ffPixelBoost = document.querySelector('#ff-pixel-boost');
const ffEnhancerModel = document.querySelector('#ff-enhancer-model');
const ffEnhancerBlendWrap = document.querySelector('#ff-enhancer-blend-wrap');
const ffEnhancerBlend = document.querySelector('#ff-enhancer-blend');
const ffOccluderModel = document.querySelector('#ff-occluder-model');
const ffMaskBlur = document.querySelector('#ff-mask-blur');
const h3FaceRestoreOptions = document.querySelector('#h3-face-restore-options');
const h3FaceCropProfile = document.querySelector('#h3-face-crop-profile');
const h3FaceCropFactor = document.querySelector('#h3-face-crop-factor');
const h3FaceConfidence = document.querySelector('#h3-face-confidence');
const h3FaceColorAlignment = document.querySelector('#h3-face-color-alignment');
const h3FacePasteRegion = document.querySelector('#h3-face-paste-region');
const h3FaceBlend = document.querySelector('#h3-face-blend');
const h3FaceDtype = document.querySelector('#h3-face-dtype');
const scail2V53Presets = ['scail2_run_v53', 'scail2_run_v53_fast'];
const scail2UpscalePresets = ['scail2_run', 'scail2_run_20s', ...scail2V53Presets];
const scail2RunPresets = [...scail2UpscalePresets, 'scail2_full'];
const minimaxH3Fl2vaPresets = ['minimax_h3_fl2va', 'minimax_h3_fl2va_turbo'];
const minimaxH3Ref2vaPresets = [
  'minimax_h3_ref2va',
  'minimax_h3_ref2va_turbo',
  'minimax_h3_ref2va_turbo_8step',
  'minimax_h3_codecopsd_extra',
  'minimax_h3_codecopsd_extra_fp16',
  'minimax_h3_ref2va_8step_sol_fp16',
];
const minimaxH3CodecopsdPresets = ['minimax_h3_codecopsd_extra', 'minimax_h3_codecopsd_extra_fp16'];
const minimaxH3RunPresets = [...minimaxH3Fl2vaPresets, ...minimaxH3Ref2vaPresets];
const minimaxH3SwapPresets = ['minimax_h3_character_swap'];
const seedvr2Presets = ['seedvr2_upscale'];
const flashvsrPresets = ['flashvsr_upscale'];
const relayvsrPresets = ['relayvsr_x2_int8_convrot', 'relayvsr_x2_original'];
const h3FaceRestorePresets = ['h3_face_restore'];
const rtxVsrPreset = 'rtx_vsr_upscale';
const h3FaceRefinePlusPresets = ['h3_facerefine_plus'];
const faceFusionPreset = 'facefusion_hyperswap';
const minimaxH3InstallPresets = ['minimax_h3_install', 'minimax_h3_install_all'];
const installOnlyPresets = ['scail2_install', 'scail2_full_install', ...minimaxH3InstallPresets];
let eventSource;
let etaTicker;
let activeJobSnapshot = null;
let cancelTargetId = null;
const seenLogs = new Set();
const LAST_JOB_KEY = 'gpu-cloud-runner:lastJobId';
const minimaxPythonSelector = 'PYTHON=""; for P in /venv/main/bin/python /opt/conda/bin/python python3; do if command -v "$P" >/dev/null 2>&1 && "$P" -c "import torch" 2>/dev/null; then PYTHON="$P"; break; fi; done; if [ -z "$PYTHON" ]; then if [ -x /venv/main/bin/python ]; then PYTHON=/venv/main/bin/python; else PYTHON=python3; fi; fi';
const presetCommands = {
  scail2_install: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --workflow {workflow} --output-dir {output_dir}`,
  scail2_run: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --workflow {workflow} --image {images} --video {videos} --output-dir {output_dir}`,
  minimax_h3_install: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --output-dir {output_dir} --precision auto --realism`,
  minimax_h3_install_all: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task all --output-dir {output_dir} --precision auto --realism`,
  minimax_h3_fl2va: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --images {images} --prompt {prompt} --duration 7 --precision auto --output-dir {output_dir}`,
  minimax_h3_fl2va_turbo: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task fl2va --images {images} --prompt {prompt} --duration 7 --turbo --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va_turbo: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --turbo --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va_turbo_8step: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --turbo-8step --precision auto --output-dir {output_dir}`,
  minimax_h3_codecopsd_extra: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --codecopsd-extra --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --precision auto --output-dir {output_dir}`,
  minimax_h3_codecopsd_extra_fp16: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --codecopsd-extra --fp16-vae --sol-dense-blocks 0,1,47,48,49 --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --precision auto --output-dir {output_dir}`,
  minimax_h3_ref2va_8step_sol_fp16: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --task ref2va --sharp-8step --images {images} --prompt {prompt} --duration 7 --ratio 9:16 --ref-size max --precision auto --output-dir {output_dir}`,
  minimax_h3_character_swap: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --images {images} --video {videos} --prompt {prompt} --prop {prop} --duration 5 --start 0 --precision auto --output-dir {output_dir}`,
  seedvr2_upscale: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --inputs {videos} --dit-model seedvr2_7b_int8_convrot.safetensors --short-edge 1080 --color-correction lab --output-dir {output_dir}`,
  flashvsr_upscale: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --inputs {videos} --mode tiny-long --scale 4 --short-edge 1080 --output-dir {output_dir}`,
  relayvsr_x2_int8_convrot: `${minimaxPythonSelector}; "$PYTHON" {runner} --preset relayvsr_x2_int8_convrot --comfyui /workspace/ComfyUI --inputs {videos} --short-edge 0 --detail 1.0 --output-dir {output_dir}`,
  relayvsr_x2_original: `${minimaxPythonSelector}; "$PYTHON" {runner} --preset relayvsr_x2_original --comfyui /workspace/ComfyUI --lightx2v /workspace/LightX2V --inputs {videos} --short-edge 0 --offload auto --output-dir {output_dir}`,
  h3_face_restore: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --inputs {videos} --crop-size 256 --vosr2-upscale 2 --crop-factor 2.5 --confidence 0.35 --color-alignment wavelet --paste-region face_only --blend 1.0 --vosr2-dtype default --output-dir {output_dir}`,
  [rtxVsrPreset]: `${minimaxPythonSelector}; "$PYTHON" {runner} --inputs {videos} --output-dir {output_dir}`,
  h3_facerefine_plus: `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --mode v1 --denoise 0.35 --canvas-size 512 --turbo-steps 4 --flow-lock --tone-match --inputs {videos} --identity-refs {images} --precision auto --output-dir {output_dir}`,
  [faceFusionPreset]: `${minimaxPythonSelector}; "$PYTHON" {runner} --facefusion-dir /workspace/facefusion --inputs {videos} --source-paths {images} --identity-mode auto --match-threshold 0.72 --reference-face-distance 0.40 --swapper-model hyperswap_1a_256 --pixel-boost 512x512 --enhancer-model gpen_bfr_512 --enhancer-blend 65 --occluder-model xseg_1 --mask-blur 0.35 --output-dir {output_dir}`,
  custom: 'python /opt/model/run.py --images {images} --videos {videos} --prompt {prompt} --output {output_dir}',
};
presetCommands.scail2_full = presetCommands.scail2_run;
presetCommands.scail2_run_20s = presetCommands.scail2_run;
presetCommands.scail2_run_v53 = presetCommands.scail2_run;
presetCommands.scail2_run_v53_fast = `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --workflow {workflow} --image {images} --video {videos} --fps 24 --steps 4 --lightx2v-strength 0.88 --sol-attn --fast-fp8 --upscale-preset rtx_vsr_upscale --output-dir {output_dir}`;
presetCommands.scail2_full_install = presetCommands.scail2_install + ' --install-only';

const statusMeta = {
  removing_background: ['Đang tách nền ảnh', 4],
  compositing_scene: ['Đang tách nền & ghép bối cảnh', 4],
  queued: ['Đang xếp hàng', 5], connecting: ['Đang kết nối', 12], preparing: ['Kiểm tra GPU', 20], uploading: ['Đang upload', 30],
  running: ['Model đang chạy', 55], cleaning: ['Đang xoá watermark AIGC', 65], downloading: ['Đang tải kết quả', 85], cancelling: ['Đang hủy job', 0], completed: ['Hoàn tất', 100], failed: ['Thất bại', 100],
};

function syncScail2Command() {
  if (!scail2RunPresets.includes(modelPreset.value)) return;
  let cmd = form.elements.command.value;
  cmd = cmd.replace(/\s+--scene-image\s+\S+/g, '');
  if (selectedSceneImages.length > 0) {
    cmd = cmd.replace('--output-dir', '--scene-image {scene_image} --output-dir');
  }
  if (scail2UpscalePresets.includes(modelPreset.value)) {
    cmd = cmd.replace(/\s+--upscale-preset\s+\S+/g, '');
    cmd = cmd.replace(/\s+--upscale-short-edge\s+\S+/g, '');
    cmd = cmd.replace(/\s+--upscale-rtx-quality\s+\S+/g, '');
    cmd = cmd.replace(/\s+--upscale-rtx-size\s+\S+/g, '');
    cmd = cmd.replace(/\s+--upscale-rtx-sharpen/g, '');
    const upscalePreset = scail2UpscalePreset?.value || 'lanczos';
    const isAutoRelayvsr = relayvsrPresets.includes(upscalePreset);
    const isAutoRtxVsr = upscalePreset === rtxVsrPreset;
    scail2UpscaleEdgeWrap?.classList.toggle('hidden', !isAutoRelayvsr);
    scail2RtxVsrWrap?.classList.toggle('hidden', !isAutoRtxVsr);
    if (upscalePreset !== 'lanczos') {
      cmd = cmd.replace('--output-dir', `--upscale-preset ${upscalePreset} --output-dir`);
      if (isAutoRelayvsr) {
        const upscaleEdge = scail2UpscaleShortEdge?.value || '0';
        if (upscaleEdge !== '0') {
          cmd = cmd.replace('--output-dir', `--upscale-short-edge ${upscaleEdge} --output-dir`);
        }
      } else if (isAutoRtxVsr) {
        const quality = scail2RtxVsrQuality?.value || 'ultra';
        const size = scail2RtxVsrSize?.value || 'short-edge';
        if (quality !== 'ultra') {
          cmd = cmd.replace('--output-dir', `--upscale-rtx-quality ${quality} --output-dir`);
        }
        if (size !== 'short-edge') {
          cmd = cmd.replace('--output-dir', `--upscale-rtx-size ${size} --output-dir`);
        }
        if (scail2RtxVsrSharpen?.value === 'light') {
          cmd = cmd.replace('--output-dir', '--upscale-rtx-sharpen --output-dir');
        }
      }
    }
  }
  form.elements.command.value = cmd;
}

function syncMiniMaxResolution(resolution) {
  const field = form.elements.command;
  const command = field.value.replace(/\s+--(?:ratio|width|height)(?:\s+|=)\S+/g, '');
  if (!resolution) {
    field.value = command;
    return;
  }
  const [width, height] = resolution.split('x');
  field.value = command.replace('--output-dir', `--width ${width} --height ${height} --output-dir`);
}

function syncMiniMaxCommand() {
  const preset = modelPreset.value;
  if (!minimaxH3RunPresets.includes(preset)) return;
  let cmd = form.elements.command.value;
  const duration = minimaxDuration.value || '15';
  const isRef2va = minimaxH3Ref2vaPresets.includes(preset);
  const isCodecopsd = minimaxH3CodecopsdPresets.includes(preset);

  if (/--duration\s+\S+/.test(cmd)) {
    cmd = cmd.replace(/--duration\s+\S+/, `--duration ${duration}`);
  } else {
    cmd = `${cmd} --duration ${duration}`;
  }

  cmd = cmd.replace(/\s+--ref2va-model\s+\S+/g, '');
  if (isRef2va && minimaxRef2vaModel?.value && minimaxRef2vaModel.value !== 'base') {
    cmd = cmd.replace('--output-dir', `--ref2va-model ${minimaxRef2vaModel.value} --output-dir`);
  }

  cmd = cmd.replace(/\s+--guide-first/g, '');
  if (isRef2va && !isCodecopsd && minimaxGuideFirst.checked) {
    cmd = cmd.replace('--output-dir', '--guide-first --output-dir');
  }

  cmd = cmd.replace(/\s+--realism-lora\s+\S+/g, '');
  if (minimaxRealismLora?.checked) {
    cmd = cmd.replace('--output-dir', '--realism-lora 0.8 --output-dir');
  }

  cmd = cmd.replace(/\s+--upscale-preset\s+\S+/g, '');
  cmd = cmd.replace(/\s+--upscale-short-edge\s+\S+/g, '');
  cmd = cmd.replace(/\s+--upscale-rtx-quality\s+\S+/g, '');
  cmd = cmd.replace(/\s+--upscale-rtx-size\s+\S+/g, '');
  cmd = cmd.replace(/\s+--upscale-rtx-sharpen/g, '');
  const upscalePreset = minimaxUpscalePreset?.value || 'none';
  const isAutoRelayvsr = relayvsrPresets.includes(upscalePreset);
  const isAutoRtxVsr = upscalePreset === rtxVsrPreset;
  minimaxUpscaleEdgeWrap?.classList.toggle('hidden', !isAutoRelayvsr);
  minimaxRtxVsrWrap?.classList.toggle('hidden', !isAutoRtxVsr);
  if (upscalePreset !== 'none') {
    cmd = cmd.replace('--output-dir', `--upscale-preset ${upscalePreset} --output-dir`);
    if (isAutoRelayvsr) {
      const upscaleEdge = minimaxUpscaleShortEdge?.value || '0';
      if (upscaleEdge !== '0') {
        cmd = cmd.replace('--output-dir', `--upscale-short-edge ${upscaleEdge} --output-dir`);
      }
    } else if (isAutoRtxVsr) {
      const quality = minimaxRtxVsrQuality?.value || 'ultra';
      const size = minimaxRtxVsrSize?.value || 'short-edge';
      if (quality !== 'ultra') {
        cmd = cmd.replace('--output-dir', `--upscale-rtx-quality ${quality} --output-dir`);
      }
      if (size !== 'short-edge') {
        cmd = cmd.replace('--output-dir', `--upscale-rtx-size ${size} --output-dir`);
      }
      if (minimaxRtxVsrSharpen?.value === 'light') {
        cmd = cmd.replace('--output-dir', '--upscale-rtx-sharpen --output-dir');
      }
    }
  }

  cmd = cmd.replace(/\s+--picture-size\s+\S+/g, '');
  cmd = cmd.replace(/\s+--video-size\s+\S+/g, '');
  cmd = cmd.replace(/\s+--no-codecopsd/g, '');
  cmd = cmd.replace(/\s+--no-sol-attn/g, '');
  cmd = cmd.replace(/\s+--facefusion-hyperswap/g, '');
  cmd = cmd.replace(/\s+--facefusion-identity-mode\s+\S+/g, '');
  if (isCodecopsd) {
    const picSize = codecopsdPictureSize?.value || 'adjusted';
    const vidSize = codecopsdVideoSize?.value || 'adjusted';
    if (picSize !== 'adjusted') {
      cmd = cmd.replace('--output-dir', `--picture-size ${picSize} --output-dir`);
    }
    if (vidSize !== 'adjusted') {
      cmd = cmd.replace('--output-dir', `--video-size ${vidSize} --output-dir`);
    }
    if (codecopsdPruning && !codecopsdPruning.checked) {
      cmd = cmd.replace('--output-dir', '--no-codecopsd --output-dir');
    }
    if (codecopsdSolAttn && !codecopsdSolAttn.checked) {
      cmd = cmd.replace('--output-dir', '--no-sol-attn --output-dir');
    }
    const ffEnabled = Boolean(codecopsdFaceFusion?.checked);
    codecopsdFaceFusionModeWrap?.classList.toggle('hidden', !ffEnabled);
    if (ffEnabled) {
      cmd = cmd.replace('--output-dir', '--facefusion-hyperswap --output-dir');
      const ffMode = codecopsdFaceFusionMode?.value || 'auto';
      if (ffMode !== 'auto') {
        cmd = cmd.replace('--output-dir', `--facefusion-identity-mode ${ffMode} --output-dir`);
      }
    }
  } else {
    codecopsdFaceFusionModeWrap?.classList.add('hidden');
  }

  cmd = cmd.replace(/\s+--videos\s+\{videos\}/g, '');
  cmd = cmd.replace(/\s+--start\s+\S+/g, '');
  cmd = cmd.replace(/\s+--keep-video-audio/g, '');
  const rawStart = Number.parseFloat(minimaxStart?.value || '0');
  const start = Number.isFinite(rawStart) && rawStart > 0 ? String(rawStart) : '';
  if (isRef2va && selectedVideos.length > 0) {
    cmd = cmd.replace('--output-dir', '--videos {videos} --output-dir');
    if (start) {
      cmd = cmd.replace('--output-dir', `--start ${start} --output-dir`);
    }
    if (isCodecopsd && codecopsdKeepAudio?.checked) {
      cmd = cmd.replace('--output-dir', '--keep-video-audio --output-dir');
    }
  }

  cmd = cmd.replace(/\s+--audios\s+\{audios\}/g, '');
  if (isRef2va && selectedAudios.length > 0) {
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

function syncRelayvsrCommand() {
  const preset = modelPreset.value;
  if (!relayvsrPresets.includes(preset)) return;
  let cmd = form.elements.command.value;
  const shortEdge = relayvsrShortEdge?.value || '0';
  const detail = relayvsrDetail?.value || '1.0';
  const offload = relayvsrOffload?.value || 'auto';
  const preserveNative = Boolean(relayvsrPreserveNative?.checked);

  cmd = /--short-edge\s+\S+/.test(cmd)
    ? cmd.replace(/--short-edge\s+\S+/, `--short-edge ${shortEdge}`)
    : `${cmd} --short-edge ${shortEdge}`;
  cmd = cmd.replace(/\s+--preserve-native/g, '');
  if (preserveNative && shortEdge !== '0') {
    cmd = cmd.replace('--output-dir', '--preserve-native --output-dir');
  }
  if (preset === 'relayvsr_x2_int8_convrot') {
    cmd = /--detail\s+\S+/.test(cmd)
      ? cmd.replace(/--detail\s+\S+/, `--detail ${detail}`)
      : cmd.replace('--output-dir', `--detail ${detail} --output-dir`);
  } else {
    cmd = /--offload\s+\S+/.test(cmd)
      ? cmd.replace(/--offload\s+\S+/, `--offload ${offload}`)
      : cmd.replace('--output-dir', `--offload ${offload} --output-dir`);
  }
  form.elements.command.value = cmd;
}

function syncRtxVsrCommand() {
  if (modelPreset.value !== rtxVsrPreset) return;
  const sharpen = rtxVsrSharpen.value === 'light' ? ' --sharpen' : '';
  form.elements.command.value = `${presetCommands[rtxVsrPreset]} --quality ${rtxVsrQuality.value} --size ${rtxVsrSize.value}${sharpen}`;
}

function syncH3FaceRefinePlusCommand() {
  if (!h3FaceRefinePlusPresets.includes(modelPreset.value)) return;
  const mode = h3frMode?.value || 'v1';
  const denoise = h3frDenoise?.value || '0.35';
  const canvas = h3frCanvas?.value || '512';
  const steps = h3frSteps?.value || '4';
  const flowFlag = h3frFlowLock?.checked ? '--flow-lock' : '--no-flow-lock';
  const toneFlag = h3frToneMatch?.checked ? '--tone-match' : '--no-tone-match';
  const v2EnhanceFlag = mode !== 'v1' && h3frV2Enhance?.checked ? ' --v2-perfect-enhance' : '';
  const multiPersonFlag = h3frMultiPerson?.checked ? ' --multi-person' : '';
  form.elements.command.value = `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --mode ${mode} --denoise ${denoise} --canvas-size ${canvas} --turbo-steps ${steps} ${flowFlag} ${toneFlag}${v2EnhanceFlag}${multiPersonFlag} --inputs {videos} --identity-refs {images} --precision auto --output-dir {output_dir}`;
}

function syncFaceFusionCommand() {
  if (modelPreset.value !== faceFusionPreset) return;
  const identityMode = ffIdentityMode?.value || 'auto';
  const matchThreshold = ffMatchThreshold?.value || '0.72';
  const refDistance = ffReferenceDistance?.value || '0.40';
  const swapper = ffSwapperModel?.value || 'hyperswap_1a_256';
  const boost = ffPixelBoost?.value || '512x512';
  const enhancer = ffEnhancerModel?.value || 'gpen_bfr_512';
  const blend = ffEnhancerBlend?.value || '65';
  const occluder = ffOccluderModel?.value || 'xseg_1';
  const blur = ffMaskBlur?.value || '0.35';
  ffEnhancerBlendWrap?.classList.toggle('hidden', enhancer === 'none');
  const isSingle = identityMode === 'single';
  ffMatchThresholdWrap?.classList.toggle('hidden', isSingle);
  ffReferenceDistanceWrap?.classList.toggle('hidden', isSingle);
  ffSkipProfileWrap?.classList.toggle('hidden', isSingle);
  const profileFlag = !isSingle && ffSkipExtremeProfile && !ffSkipExtremeProfile.checked ? ' --no-skip-extreme-profile' : '';
  const matchingFlags = isSingle
    ? `--identity-mode single`
    : `--identity-mode ${identityMode} --match-threshold ${matchThreshold} --reference-face-distance ${refDistance}${profileFlag}`;
  form.elements.command.value = `${minimaxPythonSelector}; "$PYTHON" {runner} --facefusion-dir /workspace/facefusion --inputs {videos} --source-paths {images} ${matchingFlags} --swapper-model ${swapper} --pixel-boost ${boost} --enhancer-model ${enhancer} --enhancer-blend ${blend} --occluder-model ${occluder} --mask-blur ${blur} --output-dir {output_dir}`;
}

function syncH3FaceRestoreCommand() {
  if (!h3FaceRestorePresets.includes(modelPreset.value)) return;
  const [cropSize, vosr2Upscale] = (h3FaceCropProfile?.value || '256x2').split('x');
  const cropFactor = h3FaceCropFactor?.value || '2.5';
  const confidence = h3FaceConfidence?.value || '0.35';
  const colorAlignment = h3FaceColorAlignment?.value || 'wavelet';
  const pasteRegion = h3FacePasteRegion?.value || 'face_only';
  const blend = h3FaceBlend?.value || '1.0';
  const dtype = h3FaceDtype?.value || 'default';
  const identityFlag = selectedImages.length > 0 ? ' --identity-image {images}' : '';
  form.elements.command.value = `${minimaxPythonSelector}; "$PYTHON" {runner} --comfyui /workspace/ComfyUI --inputs {videos}${identityFlag} --crop-size ${cropSize} --vosr2-upscale ${vosr2Upscale} --crop-factor ${cropFactor} --confidence ${confidence} --color-alignment ${colorAlignment} --paste-region ${pasteRegion} --blend ${blend} --vosr2-dtype ${dtype} --output-dir {output_dir}`;
}

function updatePreset() {
  const preset = modelPreset.value;
  const isMiniMaxRun = minimaxH3RunPresets.includes(preset);
  const isMiniMaxRef2va = minimaxH3Ref2vaPresets.includes(preset);
  const isCodecopsd = minimaxH3CodecopsdPresets.includes(preset);
  const isMiniMaxSwap = minimaxH3SwapPresets.includes(preset);
  const isSeedvr2 = seedvr2Presets.includes(preset);
  const isFlashvsr = flashvsrPresets.includes(preset);
  const isRelayvsr = relayvsrPresets.includes(preset);
  const isH3FaceRestore = h3FaceRestorePresets.includes(preset);
  const isRtxVsr = preset === rtxVsrPreset;
  const isH3FaceRefinePlus = h3FaceRefinePlusPresets.includes(preset);
  const isFaceFusion = preset === faceFusionPreset;
  const isUpscale = isSeedvr2 || isFlashvsr || isRelayvsr || isRtxVsr;
  const isMiniMaxInstall = minimaxH3InstallPresets.includes(preset);
  const hideImageZone = isMiniMaxInstall || isUpscale;
  const hideVideoZone = (isMiniMaxRun && !isMiniMaxRef2va) || isMiniMaxInstall;
  const showAudioZone = isMiniMaxRef2va;
  form.elements.command.value = presetCommands[preset] ?? '';
  form.elements.command.disabled = false;
  commandField.classList.remove('hidden');
  commandTokens.classList.remove('hidden');
  const isScail2UpscaleRun = scail2UpscalePresets.includes(preset);
  const isScail2Run = scail2RunPresets.includes(preset);
  minimaxSkipSetup.checked = false;
  minimaxSkipSetup.disabled = !(isMiniMaxRun || isMiniMaxSwap || isScail2Run);
  minimaxSkipSetupWrap.classList.toggle('hidden', minimaxSkipSetup.disabled);
  scail2Options?.classList.toggle('hidden', !isScail2UpscaleRun);
  if (scail2UpscalePreset && isScail2UpscaleRun) {
    scail2UpscalePreset.value = preset === 'scail2_run_v53_fast' ? rtxVsrPreset : 'lanczos';
  }
  sceneImageInput.disabled = !isScail2Run;
  sceneZone.classList.toggle('hidden', !isScail2Run);
  if (isScail2Run) syncScail2Command();
  minimaxOptions.classList.toggle('hidden', !isMiniMaxRun);
  minimaxStartWrap?.classList.toggle('hidden', !isMiniMaxRef2va);
  minimaxRef2vaModelWrap?.classList.toggle('hidden', !isMiniMaxRef2va);
  minimaxGuideWrap.classList.toggle('hidden', !isMiniMaxRef2va || isCodecopsd);
  codecopsdOptions?.classList.toggle('hidden', !isCodecopsd);
  if (!isMiniMaxRef2va || isCodecopsd) minimaxGuideFirst.checked = false;
  if (isMiniMaxRun) {
    syncMiniMaxCommand();
    syncMiniMaxResolution(minimaxResolution.value);
  }
  swapOptions?.classList.toggle('hidden', !isMiniMaxSwap);
  if (swapProp) swapProp.disabled = !isMiniMaxSwap;
  if (isMiniMaxSwap) {
    syncSwapCommand();
    syncMiniMaxResolution(swapResolution.value);
  }
  seedvr2Options?.classList.toggle('hidden', !isSeedvr2);
  if (isSeedvr2) syncSeedvr2Command();
  flashvsrOptions?.classList.toggle('hidden', !isFlashvsr);
  if (isFlashvsr) syncFlashvsrCommand();
  relayvsrOptions?.classList.toggle('hidden', !isRelayvsr);
  relayvsrDetailWrap?.classList.toggle('hidden', preset !== 'relayvsr_x2_int8_convrot');
  relayvsrOffloadWrap?.classList.toggle('hidden', preset !== 'relayvsr_x2_original');
  if (isRelayvsr) syncRelayvsrCommand();
  h3FaceRestoreOptions?.classList.toggle('hidden', !isH3FaceRestore);
  if (isH3FaceRestore) syncH3FaceRestoreCommand();
  rtxVsrOptions.classList.toggle('hidden', !isRtxVsr);
  if (isRtxVsr) syncRtxVsrCommand();
  h3frPlusOptions?.classList.toggle('hidden', !isH3FaceRefinePlus);
  if (isH3FaceRefinePlus) syncH3FaceRefinePlusCommand();
  faceFusionOptions?.classList.toggle('hidden', !isFaceFusion);
  if (isFaceFusion) syncFaceFusionCommand();
  const isScail2V53 = scail2V53Presets.includes(preset);
  imageInput.disabled = hideImageZone;
  imageZone.classList.toggle('hidden', hideImageZone);
  imageZone.querySelector('strong').textContent = isFaceFusion
    ? 'Ảnh chân dung nguồn (1–9 ảnh rõ mặt)'
    : isH3FaceRefinePlus
      ? 'Ảnh chân dung tham chiếu (1–9 ảnh · <Picture 1>..9)'
      : isH3FaceRestore
        ? 'Ảnh khuôn mặt tham chiếu (tuỳ chọn · tối đa 1)'
        : isMiniMaxSwap
          ? 'Ảnh nhân vật (<Picture 1>…)'
          : isMiniMaxRef2va
            ? 'Ảnh nhân vật / bối cảnh (tối đa 9)'
            : isMiniMaxRun
              ? 'Ảnh First / Last Frame'
              : isScail2V53
                ? 'Ảnh toàn thân + cận mặt (1–2 ảnh)'
                : 'Ảnh reference';
  imageZone.querySelector('small').textContent = isFaceFusion
    ? 'Chọn 1–9 ảnh chân dung: chế độ Tự động sẽ tự nhận dạng ai ra ai (A→A, B→B…), gộp ảnh cùng người & bỏ qua ảnh không có mặt'
    : isH3FaceRefinePlus
      ? '1 nhân vật: chọn 1–3 góc mặt · Nhiều nhân vật: tick "Nhiều nhân vật" và chọn 1–9 ảnh (mỗi ảnh 1 người)'
      : isH3FaceRestore
        ? 'Bỏ trống = tự track khuôn mặt lớn nhất · Chọn 1 ảnh để khoá đúng nhân vật khi có nhiều người'
        : isMiniMaxSwap
          ? 'Chọn 1–9 ảnh nhân vật mới (nên rõ mặt & trang phục)'
          : isMiniMaxRef2va
            ? 'Thứ tự = <Picture 1>, <Picture 2>… trong Prompt'
            : isMiniMaxRun
              ? '0 ảnh = T2VA · 1 = I2VA · 2 = First+Last'
              : isScail2V53
                ? 'Ảnh 1: Toàn thân · Ảnh 2: Cận mặt (tuỳ chọn)'
                : 'PNG, JPG, WEBP…';
  videoInput.disabled = hideVideoZone;
  videoZone.classList.toggle('hidden', hideVideoZone);
  videoZone.querySelector('strong').textContent = isFaceFusion || isH3FaceRefinePlus
    ? 'Video cần phục hồi mặt (1–10 video)'
    : isH3FaceRestore
      ? 'Video cần phục hồi khuôn mặt (1–10 video)'
      : isUpscale
        ? 'Video cần upscale (1–10 video)'
        : isMiniMaxSwap
          ? 'Video gốc cần swap (1 video)'
          : isMiniMaxRef2va
            ? 'Video tham chiếu (tối đa 3)'
            : 'Video reference';
  videoZone.querySelector('small').textContent = isFaceFusion
    ? 'MP4, MOV, WEBM · Khuyên dùng bản đã upscale (RelayVSR X2 / RTX VSR), giữ nguyên audio gốc'
    : isH3FaceRefinePlus
      ? 'MP4, MOV, WEBM · Tự track, phục hồi mặt theo V1/V2 và giữ nguyên audio gốc'
      : isH3FaceRestore
        ? 'MP4, MOV, WEBM · Detect & crop mặt → VOSR2 → ghép lại & giữ audio gốc'
        : isUpscale
          ? 'MP4, MOV, WEBM · Upscale tuần tự và giữ audio gốc'
          : isMiniMaxSwap
            ? 'MP4, MOV, WEBM · Tự cắt theo giây bắt đầu & thời lượng'
            : isMiniMaxRef2va
              ? 'Thứ tự = <Video 1>, <Video 2>… trong Prompt'
              : 'MP4, MOV, WEBM…';
  audioInput.disabled = !showAudioZone;
  audioZone.classList.toggle('hidden', !showAudioZone);
  document.querySelector('.prompt-field').classList.toggle('hidden', preset !== 'custom' && !isMiniMaxRun && !isMiniMaxSwap);
  const note = document.querySelector('#preset-note');
  note.classList.toggle('hidden', preset === 'custom');
  const notes = {
    scail2_run: ['SCAIL2 v4.6 · tối đa 15 giây', 'Chọn 1 ảnh nhân vật, 1 video driving (và tuỳ chọn 1 ảnh background). Clip ngắn hơn 15s giữ nguyên thời lượng, clip dài hơn tự cắt ở 450 frame và tải MP4 về local.'],
    scail2_run_20s: ['SCAIL2 v5.2 · tối đa 20 giây', 'Chọn 1 ảnh nhân vật, 1 video driving (và tuỳ chọn 1 ảnh background). Clip ngắn hơn 20s giữ nguyên thời lượng; decode height 928, render FP8 512×928 (6 steps, lightx2v 0.8, chunk 85/9, CRF 6; trên RTX 4090 tự bật Sage fp8++ & torch.compile, trên Ampere tự chuyển fp16 & bypass compile), rồi upscale lên 1080×1920.'],
    scail2_run_v53: ['SCAIL2 v5.3 · 2 ảnh nhân vật + Background tuỳ chọn + Context Sampling · tối đa 20 giây', 'Chọn 1–2 ảnh nhân vật (1: Toàn thân, 2: Cận cảnh khuôn mặt), 1 video driving, và tuỳ chọn thêm 1 ảnh background (scene_image). Chạy context_sampling (81/20) giữ mặt ổn định suốt clip, 512×928, 6 steps, lightx2v 0.8, CRF 6, tự bật Sage fp8++ & torch.compile trên RTX 4090.'],
    scail2_run_v53_fast: ['SCAIL2 v5.3 Fast · 24fps + 4 steps + Sol-Attn + RTX VSR · tối đa 20 giây', 'Render 24 FPS native không nội suy RIFE (giữ nguyên độ sắc nét khung hình), kết hợp Sol-Attn sparse attention (tau=1.2, exact ref sinks, dense step cuối, dense blocks 0/1/38/39), lightx2v 0.88 + FP8 Tensor Core (--fast-fp8) + NVIDIA RTX VSR 1080p, tự tối ưu VRAM trên L40S/A100 và giữ ổn định trên L4 24GB. Hỗ trợ 1–2 ảnh nhân vật (1: Toàn thân, 2: Cận cảnh mặt) + 1 ảnh background tuỳ chọn (tách nền mịn BiRefNet + PyMatting trên GPU).'],
    scail2_full: ['SCAIL2 v4.6 · máy khỏe', 'Chọn 1 ảnh nhân vật, 1 video driving (và tuỳ chọn 1 ảnh background). Chạy FP16, xuất 1080×1920 trong ComfyUI và tự tải MP4 về máy.'],
    scail2_full_install: ['SCAIL2 Fast 15s · chỉ cài FP16', 'Cài ComfyUI, 5 custom nodes, SageAttention (wheel/compile) song song lúc tải 7 model FP16 bằng hf_xet/aria2c. Không cần ảnh hoặc video.'],
    scail2_install: ['SCAIL2 v4.6 installer', 'Kiểm tra disk nhanh, clone song song ComfyUI + 5 custom nodes, cài uv/SageAttention song song lúc tải toàn bộ 7 model bằng hf_xet/aria2c; không cần chọn input.'],
    minimax_h3_fl2va: ['MiniMax H3 FL2VA · 20 steps + Audio', 'Chọn 0–2 ảnh (1 ảnh = First Frame, 2 ảnh = First + Last Frame) và nhập Prompt. Tự tải song song (aria2c x16), chọn INT8 (cu130) hoặc FP8, bật SageAttention & expandable CUDA.'],
    minimax_h3_fl2va_turbo: ['MiniMax H3 FL2VA · Turbo 8 steps + Audio', 'Chạy nhanh gấp ~2.5x với 8-step Lightning LoRA + SageAttention + NVFP4 Qwen3-VL. Chọn 0–2 ảnh (First/Last Frame) và nhập Prompt.'],
    minimax_h3_ref2va_turbo: ['MiniMax H3 Ref2VA · Turbo 4 steps + Audio', 'Khoá mặt/dáng/giọng bằng tối đa 9 ảnh (<Picture N>), 3 video (<Video N>) và 3 audio (<Audio N>). Tự giữ tỷ lệ 9:16, ref_image_size=max; thêm --guide-first để ghim <Picture 1> làm Frame 0.'],
    minimax_h3_ref2va_turbo_8step: ['MiniMax H3 Ref2VA · Turbo 8 steps + Audio', 'Dùng LoRA lightx2v Ref2V 8-step v1.1 (768p) để khoá mặt/dáng/giọng chi tiết hơn bản 4 steps. Chọn tối đa 9 ảnh (<Picture N>), 3 video (<Video N>) và 3 audio (<Audio N>); thêm --guide-first để ghim <Picture 1> làm Frame 0.'],
    minimax_h3_codecopsd_extra: ['MiniMax H3 Ref2VA · CodecOPSD Extra Accelerated (6 steps)', 'Tích hợp chính thức CodecOPSD + Pika H3 Flex (6 steps) + TAEH3 + Sol-Attn + Sol-H3-VAE + NVENC. Hỗ trợ ảnh-only (VD: <Picture 1> người, <Picture 2> outfit, <Picture 3> background) hoặc thay nền theo động tác từ <Video 1> (tuỳ chọn).'],
    minimax_h3_codecopsd_extra_fp16: ['MiniMax H3 Ref2VA · CodecOPSD Extra Nét (6 steps · VAE FP16 + Dense cuối)', 'Giữ nguyên tốc độ CodecOPSD Extra (Pika H3 Flex 6 steps + CodecOPSD Pruning + NVENC) và chỉ đổi 2 điểm: (1) dùng Video VAE FP16 gốc (minimax_h3_video_vae_fp16) cho cả encode & decode, (2) mở thêm 3 block cuối thành dense trong Sol-Attn ("0, 1, 47, 48, 49") để làm nét mặt, bàn tay, răng và môi (chỉ chậm hơn ~10–15%).'],
    minimax_h3_ref2va_8step_sol_fp16: ['MiniMax H3 Ref2VA · 8 steps Nét (Sol-Attn + VAE FP16 + Audio)', 'Kết hợp LightX2V 8-step v1.1 (768p) + Sol-Attn (giữ full dense ở 2 block đầu & 2 block cuối "0, 1, 48, 49") + Video VAE FP16 gốc (không cắt token ref, chroma_subsampling=none) để giữ bàn tay, răng, môi sắc nét mà vẫn nhanh hơn Turbo 8-step thuần. Hỗ trợ --guide-first, Realism LoRA và Auto-upscale.'],
    minimax_h3_ref2va: ['MiniMax H3 Ref2VA · 20 steps + Audio', 'Khoá nhân vật, chuyển động & giọng chất lượng cao (20 steps + SageAttention). Chọn tối đa 9 ảnh (<Picture N>), 3 video (<Video N>) và 3 audio (<Audio N>).'],
    minimax_h3_character_swap: ['MiniMax H3 Character Swap · Giữ đồ vật + Audio', 'Chọn 1–9 ảnh nhân vật (<Picture 1>…) và 1 video gốc. Tự cắt/chuẩn hoá 24 fps, giữ tỷ lệ video gốc, nạp Character Swap LoRA v1.1 + DMD 8-step Turbo và giữ âm thanh gốc.'],
    h3_facerefine_plus: ['H3 FaceRefine Plus · V1 / V2 (Standalone)', 'Chọn 1–10 video và 1–9 ảnh chân dung tham chiếu. Khoá đúng nhân vật bằng InsightFace; hỗ trợ Mode V1 (Stitch Plus + Flow Lock + Tone Match), Mode V2 (SAM3 mask riêng vùng mặt / mặt+tóc) và chế độ Nhiều nhân vật chạy tuần tự từng người.'],
    [faceFusionPreset]: ['FaceFusion HyperSwap 256 · Phục hồi mặt đa nhân vật siêu nhanh (CUDA)', 'Chọn 1–10 video (nên chạy sau RelayVSR X2 / RTX VSR) và 1–9 ảnh chân dung. Tự quét & khớp danh tính từng nhân vật trong video (A→A, B→B…, bỏ ảnh nền/đồ vật), tự siết ngưỡng chống nhầm mặt rồi chạy lần lượt từng pass HyperSwap 256 + XSeg + GFPGAN/GPEN (~15–50s/pass) và giữ nguyên audio gốc.'],
    seedvr2_upscale: ['SeedVR2 Upscale · Native ComfyUI + Audio', 'Chọn từ 1 đến 10 video. Mặc định dùng seedvr2_7b_int8_convrot (chạy vừa L4 22 GB VRAM), tự chia temporal chunk tránh OOM, chỉnh màu LAB và giữ nguyên FPS + audio gốc.'],
    flashvsr_upscale: ['FlashVSR v1.1 · Tiny Long + Audio', 'Chọn từ 1 đến 10 video (tối thiểu 21 frame). Mặc định dùng Tiny Long (streaming low-VRAM cho L4) ở 4x rồi đưa về 1080p, bật tiling + color fix và giữ nguyên FPS + audio gốc.'],
    relayvsr_x2_int8_convrot: ['RelayVSR X2 · INT8 ConvRot (ComfyUI Native)', 'Chọn từ 1 đến 10 video (tối ưu cho video MiniMax H3 768×1344 → 1536×2688). Dùng node native RelayVSRConditioning + VSRDecode (1 step, euler/simple, CFG 1.0), giữ nguyên FPS + audio gốc, tuỳ chọn Lanczos về 1080p.'],
    relayvsr_x2_original: ['RelayVSR X2 · Original BF16 (LightX2V)', 'Chọn từ 1 đến 10 video. Dùng checkpoint gốc wan_x2 + flash_x2 qua LightX2V (venv riêng, không sửa môi trường ComfyUI). Ưu tiên Full GPU, tự chuyển block offload nếu thiếu VRAM; báo lỗi rõ nếu vẫn OOM (không tự hạ INT8).'],
    h3_face_restore: ['H3 Face Restore · VOSR2 (4 node: #163 + #188 + #187 + #191)', 'Tách riêng workflow phục hồi mặt cho video MiniMax H3 / CodecOPSD (không đụng code CodecOPSD gốc): H3FaceTrackCrop (#163) → VOSR2ModelLoader (#188) + VOSR2Upscale (#187) → H3FaceStitch (#191), giữ nguyên FPS và audio gốc. Chọn 1–10 video + tối đa 1 ảnh mặt tham chiếu (tuỳ chọn).'],
    [rtxVsrPreset]: ['NVIDIA RTX Video Super Resolution', 'Chọn 1–10 video SDR. Lần đầu tự cài NVIDIA VFX trên GPU cloud. Xử lý từng frame, giữ audio và ghi tốc độ thực tế trong run-report.json.'],
    minimax_h3_install_all: ['MiniMax H3 (FL2VA + Ref2VA) installer', 'Cài ComfyUI/SageAttention song song lúc tải đồng thời cả 7 file FL2VA + Ref2VA (tối đa 8 luồng aria2c x16; cần đĩa trống ~75–80 GiB).'],
    minimax_h3_install: ['MiniMax H3 FL2VA installer', 'Cài ComfyUI + SageAttention + aria2c và tải song song bộ model MiniMax H3 FL2VA (tự nhận INT8 cho CUDA 13+ hoặc FP8).'],
  };
  const [title, description] = notes[preset] || ['', ''];
  note.querySelector('strong').textContent = title;
  note.querySelector('span').textContent = description;
  referencePickers.forEach(renderReferencePreviews);
}

modelPreset.addEventListener('change', updatePreset);
form.elements.sshCommand.addEventListener('input', () => { minimaxSkipSetup.checked = false; });
minimaxDuration.addEventListener('change', syncMiniMaxCommand);
minimaxStart?.addEventListener('input', syncMiniMaxCommand);
minimaxResolution.addEventListener('change', () => syncMiniMaxResolution(minimaxResolution.value));
minimaxRef2vaModel?.addEventListener('change', syncMiniMaxCommand);
minimaxGuideFirst.addEventListener('change', syncMiniMaxCommand);
minimaxRealismLora?.addEventListener('change', syncMiniMaxCommand);
minimaxUpscalePreset?.addEventListener('change', syncMiniMaxCommand);
minimaxUpscaleShortEdge?.addEventListener('change', syncMiniMaxCommand);
minimaxRtxVsrQuality?.addEventListener('change', syncMiniMaxCommand);
scail2UpscalePreset?.addEventListener('change', syncScail2Command);
scail2UpscaleShortEdge?.addEventListener('change', syncScail2Command);
scail2RtxVsrQuality?.addEventListener('change', syncScail2Command);
scail2RtxVsrSize?.addEventListener('change', syncScail2Command);
scail2RtxVsrSharpen?.addEventListener('change', syncScail2Command);
minimaxRtxVsrSize?.addEventListener('change', syncMiniMaxCommand);
minimaxRtxVsrSharpen?.addEventListener('change', syncMiniMaxCommand);
codecopsdPictureSize?.addEventListener('change', syncMiniMaxCommand);
codecopsdVideoSize?.addEventListener('change', syncMiniMaxCommand);
codecopsdPruning?.addEventListener('change', syncMiniMaxCommand);
codecopsdSolAttn?.addEventListener('change', syncMiniMaxCommand);
codecopsdKeepAudio?.addEventListener('change', syncMiniMaxCommand);
codecopsdFaceFusion?.addEventListener('change', syncMiniMaxCommand);
codecopsdFaceFusionMode?.addEventListener('change', syncMiniMaxCommand);
swapDuration?.addEventListener('change', syncSwapCommand);
swapStart?.addEventListener('input', syncSwapCommand);
swapResolution.addEventListener('change', () => syncMiniMaxResolution(swapResolution.value));
seedvr2Model?.addEventListener('change', syncSeedvr2Command);
seedvr2ShortEdge?.addEventListener('change', syncSeedvr2Command);
seedvr2Color?.addEventListener('change', syncSeedvr2Command);
flashvsrMode?.addEventListener('change', syncFlashvsrCommand);
flashvsrScale?.addEventListener('change', syncFlashvsrCommand);
flashvsrShortEdge?.addEventListener('change', syncFlashvsrCommand);
flashvsrColorFix?.addEventListener('change', syncFlashvsrCommand);
relayvsrShortEdge?.addEventListener('change', syncRelayvsrCommand);
relayvsrDetail?.addEventListener('change', syncRelayvsrCommand);
relayvsrOffload?.addEventListener('change', syncRelayvsrCommand);
relayvsrPreserveNative?.addEventListener('change', syncRelayvsrCommand);
h3FaceCropProfile?.addEventListener('change', syncH3FaceRestoreCommand);
h3FaceCropFactor?.addEventListener('change', syncH3FaceRestoreCommand);
h3FaceConfidence?.addEventListener('change', syncH3FaceRestoreCommand);
h3FaceColorAlignment?.addEventListener('change', syncH3FaceRestoreCommand);
h3FacePasteRegion?.addEventListener('change', syncH3FaceRestoreCommand);
h3FaceBlend?.addEventListener('change', syncH3FaceRestoreCommand);
h3FaceDtype?.addEventListener('change', syncH3FaceRestoreCommand);
rtxVsrQuality.addEventListener('change', syncRtxVsrCommand);
rtxVsrSize.addEventListener('change', syncRtxVsrCommand);
rtxVsrSharpen.addEventListener('change', syncRtxVsrCommand);
h3frMode?.addEventListener('change', () => {
  if (h3frDenoise) {
    h3frDenoise.value = h3frMode.value === 'v1' ? '0.35' : '0.50';
  }
  if (h3frMode.value === 'v1' && h3frV2Enhance) {
    h3frV2Enhance.checked = false;
  }
  syncH3FaceRefinePlusCommand();
});
h3frDenoise?.addEventListener('change', syncH3FaceRefinePlusCommand);
h3frCanvas?.addEventListener('change', syncH3FaceRefinePlusCommand);
h3frSteps?.addEventListener('change', syncH3FaceRefinePlusCommand);
h3frFlowLock?.addEventListener('change', syncH3FaceRefinePlusCommand);
h3frToneMatch?.addEventListener('change', syncH3FaceRefinePlusCommand);
h3frV2Enhance?.addEventListener('change', () => {
  if (h3frV2Enhance.checked && h3frMode && h3frMode.value === 'v1') {
    h3frMode.value = 'v2_face';
    if (h3frDenoise) h3frDenoise.value = '0.50';
  }
  syncH3FaceRefinePlusCommand();
});
h3frMultiPerson?.addEventListener('change', syncH3FaceRefinePlusCommand);
ffIdentityMode?.addEventListener('change', syncFaceFusionCommand);
ffMatchThreshold?.addEventListener('change', syncFaceFusionCommand);
ffReferenceDistance?.addEventListener('change', syncFaceFusionCommand);
ffSkipExtremeProfile?.addEventListener('change', syncFaceFusionCommand);
ffSwapperModel?.addEventListener('change', syncFaceFusionCommand);
ffPixelBoost?.addEventListener('change', syncFaceFusionCommand);
ffEnhancerModel?.addEventListener('change', syncFaceFusionCommand);
ffEnhancerBlend?.addEventListener('change', syncFaceFusionCommand);
ffOccluderModel?.addEventListener('change', syncFaceFusionCommand);
ffMaskBlur?.addEventListener('change', syncFaceFusionCommand);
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

cancelJobButton.addEventListener('click', () => {
  const job = activeJobSnapshot;
  cancelTargetId = job && (job.cancelCleanupPending || !['completed', 'failed'].includes(job.status)) ? job.id : null;
  cancelMessage.classList.add('hidden');
  cancelDialog.showModal();
});

cancelBack.addEventListener('click', () => cancelDialog.close());
cancelDialog.addEventListener('cancel', (event) => {
  if (cancelConfirm.disabled) event.preventDefault();
});

cancelForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (cancelConfirm.disabled) return;
  cancelBack.disabled = true;
  cancelConfirm.disabled = true;
  cancelMessage.textContent = 'Đang dừng và kiểm tra các tiến trình trên GPU cloud…';
  cancelMessage.classList.remove('hidden');
  try {
    const response = await fetch('/api/jobs/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirmed: true, jobId: cancelTargetId }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    if (payload.job && payload.job.id === activeJobSnapshot?.id) setStatus(payload.job);
    appendLog({
      time: new Date().toISOString(),
      stream: 'info',
      message: 'Đã xác nhận GPU cloud không còn tiến trình job của GPU Cloud Runner.',
    });
    cancelDialog.close();
  } catch (error) {
    cancelMessage.textContent = error.message || 'Chưa xác nhận được trạng thái trên GPU cloud. Hãy thử lại.';
  } finally {
    cancelBack.disabled = false;
    cancelConfirm.disabled = false;
  }
});

function getReferenceOrderLabel(type, index, preset) {
  const num = index + 1;
  if (type === 'scene') return 'Background · scene_image';
  if (type === 'audio') return `<Audio ${num}>`;
  if (type === 'video') return minimaxH3Ref2vaPresets.includes(preset) ? `<Video ${num}>` : `Video ${num}`;
  if (minimaxH3Ref2vaPresets.includes(preset) || minimaxH3SwapPresets.includes(preset)) {
    return `Ảnh ${num} · <Picture ${num}>`;
  }
  if (minimaxH3Fl2vaPresets.includes(preset)) {
    return num === 1 ? 'Ảnh 1 · First' : num === 2 ? 'Ảnh 2 · Last' : `Ảnh ${num}`;
  }
  if (scail2V53Presets.includes(preset)) {
    return num === 1 ? 'Ảnh 1 · Toàn thân' : num === 2 ? 'Ảnh 2 · Cận mặt' : `Ảnh ${num}`;
  }
  if (preset === 'h3_face_restore' && type === 'image') {
    return index === 0 ? 'Ảnh mặt tham chiếu' : `Ảnh ${index + 1}`;
  }
  return `Ảnh ${num}`;
}

function getImagePreviewUrl(file) {
  let url = imagePreviewUrls.get(file);
  if (!url) {
    url = URL.createObjectURL(file);
    imagePreviewUrls.set(file, url);
  }
  return url;
}

function releaseImagePreviewUrl(file) {
  const url = imagePreviewUrls.get(file);
  if (url) {
    URL.revokeObjectURL(url);
    imagePreviewUrls.delete(file);
  }
}

function renderReferencePreviews(picker) {
  const { zone, files } = picker;
  const { type } = zone.dataset;
  const preset = modelPreset.value;
  const grid = zone.querySelector('.reference-preview-grid');
  zone.querySelector('.reference-clear-btn').classList.toggle('hidden', files.length === 0);
  grid.classList.toggle('hidden', files.length === 0);
  grid.replaceChildren();
  files.forEach((file, index) => {
    const card = document.createElement('div');
    card.className = 'reference-card';

    const top = document.createElement('div');
    top.className = 'reference-card-top';
    const badge = document.createElement('span');
    badge.className = 'reference-order-badge';
    badge.textContent = getReferenceOrderLabel(type, index, preset);
    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'reference-remove-btn';
    removeBtn.textContent = 'Xoá';
    removeBtn.title = `Xoá ${file.name}`;
    removeBtn.setAttribute('aria-label', removeBtn.title);
    removeBtn.addEventListener('click', () => {
      const [removed] = files.splice(index, 1);
      if (type === 'image' || type === 'scene') releaseImagePreviewUrl(removed);
      renderReferencePreviews(picker);
      syncScail2Command();
      syncMiniMaxCommand();
      syncH3FaceRestoreCommand();
    });
    top.append(badge, removeBtn);
    card.append(top);
    if (type === 'image' || type === 'scene') {
      const thumbWrap = document.createElement('div');
      thumbWrap.className = 'image-thumb-wrap';
      const img = document.createElement('img');
      img.src = getImagePreviewUrl(file);
      img.alt = file.name;
      thumbWrap.appendChild(img);
      card.append(thumbWrap);

      if (type === 'image') {
        const option = document.createElement('label');
        option.className = 'remove-background-option';
        option.title = 'Tách nền trên máy này và ghép nền xám nhạt trước khi upload';
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = imagesToCutOut.has(file);
        checkbox.setAttribute('aria-label', `Remove background · ảnh ${index + 1} · ${file.name}`);
        checkbox.addEventListener('change', () => {
          if (checkbox.checked) imagesToCutOut.add(file);
          else imagesToCutOut.delete(file);
        });
        option.append(checkbox, 'Remove background');
        card.append(option);
      }
    }

    const foot = document.createElement('div');
    foot.className = 'reference-card-foot';
    const nameEl = document.createElement('div');
    nameEl.className = 'reference-card-name';
    nameEl.textContent = file.name;
    nameEl.title = file.name;

    const meta = document.createElement('div');
    meta.className = 'reference-card-meta';
    const sizeEl = document.createElement('span');
    sizeEl.textContent = formatBytes(file.size);
    const moveGroup = document.createElement('div');
    moveGroup.className = 'reference-move-group';
    for (const [offset, arrow, title] of [[-1, '←', 'Đưa lên trước'], [1, '→', 'Đưa ra sau']]) {
      const destination = index + offset;
      const moveBtn = document.createElement('button');
      moveBtn.type = 'button';
      moveBtn.className = 'reference-move-btn';
      moveBtn.textContent = arrow;
      moveBtn.title = title;
      moveBtn.setAttribute('aria-label', `${title} ${file.name}`);
      moveBtn.disabled = destination < 0 || destination >= files.length;
      moveBtn.addEventListener('click', () => {
        [files[index], files[destination]] = [files[destination], files[index]];
        renderReferencePreviews(picker);
      });
      moveGroup.append(moveBtn);
    }
    meta.append(sizeEl, moveGroup);
    foot.append(nameEl, meta);
    card.append(foot);
    grid.appendChild(card);
  });
}

for (const picker of referencePickers) {
  const { input, zone, files, extensions } = picker;
  const { type } = zone.dataset;
  const isImageLike = type === 'image' || type === 'scene';
  const matchesType = (file) => file.type.startsWith(isImageLike ? 'image/' : `${type}/`) || extensions.test(file.name);
  const addFiles = (incoming, filterByType) => {
    for (const file of incoming) {
      if (filterByType && !matchesType(file)) continue;
      if (type === 'scene') {
        files.forEach(releaseImagePreviewUrl);
        files.splice(0, files.length, file);
        break;
      }
      if (type === 'image' && files.length >= 10) break;
      files.push(file);
    }
    renderReferencePreviews(picker);
    syncScail2Command();
    syncMiniMaxCommand();
    syncH3FaceRestoreCommand();
  };
  input.addEventListener('change', () => {
    addFiles(input.files, isImageLike);
    input.value = '';
  });
  zone.querySelector('.reference-add-btn').addEventListener('click', () => input.click());
  if (isImageLike) {
    zone.addEventListener('click', (event) => {
      if (!input.disabled && !event.target.closest('button, input, label')) zone.focus({ preventScroll: true });
    });
    zone.addEventListener('paste', (event) => {
      const clipboard = event.clipboardData;
      if (input.disabled || !clipboard) return;
      const clipboardFiles = clipboard.files.length
        ? Array.from(clipboard.files)
        : Array.from(clipboard.items, (item) => item.getAsFile()).filter(Boolean);
      const images = clipboardFiles.filter(matchesType);
      if (!images.length) return;
      event.preventDefault();
      addFiles(images, false);
    });
  }
  zone.querySelector('.reference-clear-btn').addEventListener('click', () => {
    if (isImageLike) files.forEach(releaseImagePreviewUrl);
    files.length = 0;
    renderReferencePreviews(picker);
    syncScail2Command();
    syncMiniMaxCommand();
    syncH3FaceRestoreCommand();
  });

  for (const eventName of ['dragenter', 'dragover']) {
    zone.addEventListener(eventName, (event) => {
      event.preventDefault();
      zone.classList.add('drag');
    });
  }
  zone.addEventListener('dragleave', (event) => {
    if (!zone.contains(event.relatedTarget)) zone.classList.remove('drag');
  });
  zone.addEventListener('drop', (event) => {
    event.preventDefault();
    zone.classList.remove('drag');
    if (!input.disabled && event.dataTransfer?.files.length) {
      addFiles(event.dataTransfer.files, true);
    }
  });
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
  const images = imageInput.disabled ? 0 : selectedImages.length;
  const videos = videoInput.disabled ? 0 : selectedVideos.length;
  const audios = audioInput.disabled ? 0 : selectedAudios.length;
  const promptText = form.elements.prompt.value.trim();
  const installOnly = installOnlyPresets.includes(modelPreset.value);
  const isMiniMaxRun = minimaxH3RunPresets.includes(modelPreset.value);
  const isMiniMaxRef2va = minimaxH3Ref2vaPresets.includes(modelPreset.value);
  const isMiniMaxSwap = minimaxH3SwapPresets.includes(modelPreset.value);
  const isSeedvr2 = seedvr2Presets.includes(modelPreset.value);
  const isFlashvsr = flashvsrPresets.includes(modelPreset.value);
  const isRelayvsr = relayvsrPresets.includes(modelPreset.value);
  const isH3FaceRestore = h3FaceRestorePresets.includes(modelPreset.value);
  const isRtxVsr = modelPreset.value === rtxVsrPreset;
  const isH3FaceRefinePlus = h3FaceRefinePlusPresets.includes(modelPreset.value);
  const isFaceFusion = modelPreset.value === faceFusionPreset;
  if (isRtxVsr && (videos < 1 || videos > 10)) return showFormError('NVIDIA RTX VSR cần từ 1 đến 10 video.');
  if (isH3FaceRefinePlus && (videos < 1 || videos > 10)) return showFormError('H3 FaceRefine Plus cần từ 1 đến 10 video.');
  const h3frMaxImages = h3frMultiPerson?.checked ? 9 : 3;
  if (isH3FaceRefinePlus && (images < 1 || images > h3frMaxImages)) {
    return showFormError(`H3 FaceRefine Plus cần từ 1 đến ${h3frMaxImages} ảnh chân dung tham chiếu (<Picture 1>..${h3frMaxImages}).`);
  }
  if (isFaceFusion && (videos < 1 || videos > 10)) return showFormError('FaceFusion HyperSwap 256 cần từ 1 đến 10 video.');
  if (isFaceFusion && (images < 1 || images > 9)) return showFormError('FaceFusion HyperSwap 256 cần từ 1 đến 9 ảnh chân dung nguồn.');
  if (!images && !videos && !installOnly && !isMiniMaxRun) return showFormError('Chọn ít nhất một ảnh hoặc video reference.');
  if (isSeedvr2 && (videos < 1 || videos > 10)) return showFormError('SeedVR2 Upscale cần từ 1 đến 10 video.');
  if (isFlashvsr && (videos < 1 || videos > 10)) return showFormError('FlashVSR Upscale cần từ 1 đến 10 video.');
  if (isRelayvsr && (videos < 1 || videos > 10)) return showFormError('RelayVSR X2 Upscale cần từ 1 đến 10 video.');
  if (isH3FaceRestore && (videos < 1 || videos > 10)) return showFormError('H3 Face Restore cần từ 1 đến 10 video.');
  if (isH3FaceRestore && images > 1) return showFormError('H3 Face Restore chỉ nhận tối đa 1 ảnh khuôn mặt tham chiếu (tuỳ chọn).');
  const scail2Run = scail2RunPresets.includes(modelPreset.value);
  const isScail2V53Submit = scail2V53Presets.includes(modelPreset.value);
  if (isScail2V53Submit && (images < 1 || images > 2)) {
    return showFormError('SCAIL2 v5.3 cần 1 hoặc 2 ảnh reference (1: Toàn thân, 2: Cận cảnh mặt).');
  }
  if (scail2Run && !isScail2V53Submit && images !== 1) return showFormError('Run SCAIL2 cần đúng 1 ảnh reference.');
  if (scail2Run && videos !== 1) return showFormError('Run SCAIL2 cần đúng 1 video driving.');
  if (isMiniMaxSwap && (images < 1 || images > 9)) return showFormError('MiniMax H3 Character Swap cần từ 1 đến 9 ảnh nhân vật.');
  if (isMiniMaxSwap && videos !== 1) return showFormError('MiniMax H3 Character Swap cần đúng 1 video reference.');
  if (isMiniMaxRun && !isMiniMaxRef2va && images > 2) return showFormError('MiniMax H3 FL2VA chỉ nhận tối đa 2 ảnh (First Frame và Last Frame).');
  if (isMiniMaxRef2va && images > 9) return showFormError('MiniMax H3 Ref2VA chỉ nhận tối đa 9 ảnh reference.');
  if (isMiniMaxRef2va && videos > 3) return showFormError('MiniMax H3 Ref2VA chỉ nhận tối đa 3 video reference (<Video 1>..3).');
  if (isMiniMaxRef2va && audios > 3) return showFormError('MiniMax H3 Ref2VA chỉ nhận tối đa 3 audio reference (<Audio 1>..3).');
  if (minimaxH3CodecopsdPresets.includes(modelPreset.value) && codecopsdFaceFusion?.checked && images < 1) {
    return showFormError('Chạy FaceFusion HyperSwap 256 sau CodecOPSD cần chọn ít nhất 1 ảnh nhân vật (<Picture 1>).');
  }
  if (isMiniMaxRun && !images && !videos && !audios && !promptText) return showFormError('Cần nhập Prompt khi chạy MiniMax H3 không có ảnh/video/audio tham chiếu (T2VA).');

  runButton.disabled = true;
  runButton.querySelector('span').textContent = 'Đang tạo job…';
  resetConsole();
  try {
    const data = new FormData(form);
    for (const { input, files } of referencePickers) {
      data.delete(input.name);
      if (input.disabled || (input === videoInput && modelPreset.value === 'scail2_full_install')) continue;
      for (const file of files) data.append(input.name, file);
    }
    if (!imageInput.disabled) {
      const selected = selectedImages.flatMap((file, index) => imagesToCutOut.has(file) ? [index + 1] : []);
      if (selected.length) {
        // A server started before this UI update would silently upload the originals.
        const config = await fetch('/api/config', { cache: 'no-store' });
        if (!config.ok || !(await config.json()).supportsRemoveBackground) {
          throw new Error('Hãy khởi động lại GPU Cloud Runner sau khi job hiện tại kết thúc để dùng Remove background.');
        }
        data.set('removeBackground', JSON.stringify(selected));
      }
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
    progressEta.textContent = progress.stage === 'Cần thử hủy lại' ? 'Chưa xác nhận' : 'Đã dừng';
    return;
  }
  if (job.status === 'cancelling') {
    progressEta.textContent = 'Đang xác minh…';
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
  statusLabel.textContent = job.status === 'failed' ? job.progress?.stage || label : label;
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
