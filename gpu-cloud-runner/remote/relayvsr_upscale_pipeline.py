#!/usr/bin/env python3
"""Standalone RelayVSR X2 video upscaler (Original LightX2V BF16 & ComfyUI INT8 ConvRot)."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
import os
from pathlib import Path
import random
import re
import resource
import shutil
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
import uuid

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import minimax_h3_installer as installer
import minimax_h3_pipeline as h3

emit_progress = installer.emit_progress

PRESET_ORIGINAL = "relayvsr_x2_original"
PRESET_INT8_CONVROT = "relayvsr_x2_int8_convrot"
VALID_PRESETS = (PRESET_ORIGINAL, PRESET_INT8_CONVROT)

LIGHTX2V_REPO_URL = "https://github.com/ModelTC/LightX2V.git"
DEFAULT_LIGHTX2V_DIR = "/workspace/LightX2V"

ORIGINAL_HF_BASE = "https://huggingface.co/lightx2v/RelayVSR_X2/resolve/main"
ORIGINAL_WAN_NAME = "wan_x2.safetensors"
ORIGINAL_FLASH_NAME = "flash_x2.safetensors"
ORIGINAL_MODEL_SUBDIR = "RelayVSR_X2"

COMFY_HF_BASE = "https://huggingface.co/Comfy-Org/RelayVSR/resolve/main"
COMFY_UNET_NAME = "relayvsr_x2_lightx2v_int8_convrot.safetensors"
COMFY_VAE_NAME = "relayvsr_flash_vae_x2_fp32.safetensors"

LIGHTX2V_CONFIG_DEFAULT = "configs/relayvsr/relayvsr_x2.json"
LIGHTX2V_CONFIG_BLOCK_OFFLOAD = "configs/relayvsr/relayvsr_x2_block_offload.json"

REQUIRED_COMFY_NODES = (
    "RelayVSRConditioning",
    "VSRDecode",
    "UNETLoader",
    "VAELoader",
    "KSampler",
    "GetVideoComponents",
    "CreateVideo",
    "SaveVideo",
)

# Runtime packages needed by `lightx2v.infer --model_cls relayvsr_x2` beyond PyTorch/Triton.
LIGHTX2V_RELAYVSR_PACKAGES = (
    ("av", "av>=17"),
    ("loguru", "loguru"),
    ("einops", "einops"),
    ("safetensors", "safetensors"),
    ("gguf", "gguf"),
    ("cv2", "opencv-python"),
    ("PIL", "pillow"),
    ("pillow_heif", "pillow-heif>=1.0"),
    ("ftfy", "ftfy"),
    ("imageio", "imageio"),
    ("imageio_ffmpeg", "imageio-ffmpeg"),
    ("omegaconf", "omegaconf"),
    ("pydantic", "pydantic"),
    ("prometheus_client", "prometheus-client"),
    ("transformers", "transformers"),
    ("diffusers", "diffusers"),
    ("accelerate", "accelerate"),
    ("peft", "peft"),
    ("comfy_kitchen", "comfy-kitchen>=0.2.15"),
    ("torchada", "torchada>=0.1.10"),
    ("scipy", "scipy"),
    ("tqdm", "tqdm"),
)

CUDA_OOM_PATTERNS = (
    "out of memory",
    "cudaerrormemoryallocation",
    "cuda oom",
    "cublas_status_alloc_failed",
    "cudnn_status_alloc_failed",
    "insufficient vram",
)


def is_cuda_oom_text(text):
    lowered = str(text or "").lower()
    return any(pattern in lowered for pattern in CUDA_OOM_PATTERNS)


def build_relayvsr_model_specs(preset):
    if preset == PRESET_ORIGINAL:
        return {
            ORIGINAL_WAN_NAME: (ORIGINAL_MODEL_SUBDIR, f"{ORIGINAL_HF_BASE}/{ORIGINAL_WAN_NAME}"),
            ORIGINAL_FLASH_NAME: (ORIGINAL_MODEL_SUBDIR, f"{ORIGINAL_HF_BASE}/{ORIGINAL_FLASH_NAME}"),
        }
    if preset == PRESET_INT8_CONVROT:
        return {
            COMFY_UNET_NAME: ("diffusion_models", f"{COMFY_HF_BASE}/diffusion_models/{COMFY_UNET_NAME}"),
            COMFY_VAE_NAME: ("vae", f"{COMFY_HF_BASE}/vae/{COMFY_VAE_NAME}"),
        }
    raise ValueError(f"Preset RelayVSR không hợp lệ: {preset}")


def parse_resolution_spec(spec):
    text = str(spec or "").strip()
    if not text or text.lower() in ("native", "2x", "none", "0"):
        return None
    match = re.fullmatch(r"([1-9]\d{1,4})\s*[xX×:]\s*([1-9]\d{1,4})", text)
    if not match:
        raise ValueError(f"Định dạng --output-resolution không hợp lệ: {spec} (dùng dạng WIDTHxHEIGHT, vd: 1080x1920)")
    width, height = int(match.group(1)), int(match.group(2))
    return width - (width % 2), height - (height % 2)


def compute_final_dimensions(native_width, native_height, *, short_edge=0, output_resolution=""):
    """Compute final output dimensions after native 2x upscale without stretching aspect ratio."""
    if native_width <= 0 or native_height <= 0:
        raise ValueError("Kích thước video phải > 0")
    explicit = parse_resolution_spec(output_resolution)
    if explicit is not None:
        req_w, req_h = explicit
        src_ratio = native_width / native_height
        req_ratio = req_w / req_h
        if abs(src_ratio - req_ratio) / max(src_ratio, req_ratio) > 0.03:
            raise ValueError(
                f"Độ phân giải {req_w}×{req_h} làm méo tỷ lệ gốc {native_width}×{native_height}. "
                "Dùng --short-edge để tự giữ đúng tỷ lệ gốc."
            )
        return req_w, req_h, (req_w, req_h) != (native_width, native_height)

    target_short = int(short_edge or 0)
    if target_short <= 0:
        return native_width, native_height, False
    native_short = min(native_width, native_height)
    ratio = target_short / native_short
    out_w = max(2, int(round((native_width * ratio) / 2.0)) * 2)
    out_h = max(2, int(round((native_height * ratio) / 2.0)) * 2)
    return out_w, out_h, (out_w, out_h) != (native_width, native_height)


def probe_video_metrics(video_path):
    """Probe resolution, frame count, FPS, duration and audio stream presence via ffprobe."""
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_frames",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,nb_read_frames,nb_frames,duration:format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(result.stdout or "{}")
    streams = payload.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise RuntimeError(f"Không tìm thấy video stream trong: {video_path}")
    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    if width <= 0 or height <= 0:
        raise RuntimeError(f"Không đọc được kích thước video: {video_path}")

    fps_value = 0.0
    fps_raw = ""
    for candidate in (video_stream.get("avg_frame_rate"), video_stream.get("r_frame_rate")):
        if candidate and candidate not in {"N/A", "0/0"}:
            frac = Fraction(candidate)
            if frac > 0:
                fps_value = round(float(frac), 6)
                fps_raw = candidate
                break

    raw_frames = video_stream.get("nb_read_frames") or video_stream.get("nb_frames") or 0
    frame_count = int(raw_frames) if str(raw_frames).isdigit() else 0
    raw_duration = video_stream.get("duration") or (payload.get("format") or {}).get("duration")
    duration = round(float(raw_duration), 3) if raw_duration and raw_duration != "N/A" else (
        round(frame_count / fps_value, 3) if frame_count and fps_value else 0.0
    )
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {
        "width": width,
        "height": height,
        "fps": fps_value,
        "fps_raw": fps_raw,
        "frame_count": frame_count,
        "duration_seconds": duration,
        "has_audio": audio_stream is not None,
        "video_codec": video_stream.get("codec_name") or "",
        "audio_codec": (audio_stream or {}).get("codec_name") or "",
    }


def query_gpu_vram_mib():
    """Return dict with free_mib, used_mib, total_mib via nvidia-smi, or None."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.free,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        line = (result.stdout or "").strip().splitlines()[0]
        free_s, used_s, total_s = [part.strip() for part in line.split(",")[:3]]
        return {
            "free_mib": float(free_s),
            "used_mib": float(used_s),
            "total_mib": float(total_s),
        }
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def query_system_ram_used_mib():
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        values = {}
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            key, _, rest = line.partition(":")
            parts = rest.strip().split()
            if parts and parts[0].isdigit():
                values[key] = int(parts[0])
        total_kib = values.get("MemTotal", 0)
        avail_kib = values.get("MemAvailable", values.get("MemFree", 0))
        if total_kib > 0:
            return round((total_kib - avail_kib) / 1024.0, 1)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = 1024 * 1024 if sys.platform == "darwin" else 1024
    return round(rss / divisor, 1)


class ResourcePeakMonitor:
    """Sample peak GPU VRAM and system RAM while an upscale process runs."""

    def __init__(self, interval=0.5):
        self.interval = interval
        self.peak_vram_mib = 0.0
        self.peak_ram_mib = 0.0
        self._stop = threading.Event()
        self._thread = None

    def _sample_once(self):
        vram = query_gpu_vram_mib()
        if vram is not None:
            self.peak_vram_mib = max(self.peak_vram_mib, vram["used_mib"])
        ram = query_system_ram_used_mib()
        if ram > 0:
            self.peak_ram_mib = max(self.peak_ram_mib, ram)

    def _loop(self):
        while not self._stop.is_set():
            self._sample_once()
            self._stop.wait(self.interval)

    def __enter__(self):
        self._sample_once()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._sample_once()


def release_comfyui_memory(port):
    """Ask a running ComfyUI instance to unload models and free GPU allocations."""
    payload = json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8")
    request = Request(
        f"http://127.0.0.1:{int(port)}/free",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            return 200 <= response.status < 300
    except (OSError, URLError):
        return False


def release_local_cuda_cache():
    try:
        import gc
        import torch

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass


def verify_available_vram(*, min_free_gib=0.0, label="RelayVSR X2"):
    release_local_cuda_cache()
    info = query_gpu_vram_mib()
    if info is None:
        return None
    free_gib = info["free_mib"] / 1024.0
    total_gib = info["total_mib"] / 1024.0
    print(
        f"GPU VRAM trước {label}: trống {free_gib:.2f} GiB / tổng {total_gib:.2f} GiB "
        f"(đang dùng {info['used_mib']:.0f} MiB)",
        flush=True,
    )
    if min_free_gib > 0 and free_gib < min_free_gib:
        raise RuntimeError(
            f"VRAM trống không đủ cho {label}: cần >= {min_free_gib:.1f} GiB, "
            f"hiện chỉ còn {free_gib:.2f} GiB. Hãy giải phóng model trước đó."
        )
    return info


def comfyui_relayvsr_nodes_present(comfyui):
    wan_nodes = comfyui / "comfy_extras" / "nodes_wan.py"
    video_nodes = comfyui / "comfy_extras" / "nodes_video.py"
    model_vsr = comfyui / "comfy" / "ldm" / "wan" / "model_vsr.py"
    if not (wan_nodes.is_file() and video_nodes.is_file() and model_vsr.is_file()):
        return False
    wan_text = wan_nodes.read_text(encoding="utf-8", errors="ignore")
    video_text = video_nodes.read_text(encoding="utf-8", errors="ignore")
    return (
        "RelayVSRConditioning" in wan_text
        and "VSRDecode" in wan_text
        and "GetVideoComponents" in video_text
        and "CreateVideo" in video_text
    )


def validate_comfyui_object_info(port):
    """Verify at runtime that ComfyUI /object_info exposes all required native RelayVSR nodes."""
    with urlopen(f"http://127.0.0.1:{int(port)}/object_info", timeout=20) as response:
        info = json.load(response)
    missing = [node for node in REQUIRED_COMFY_NODES if node not in info]
    if missing:
        raise RuntimeError(
            f"ComfyUI thiếu node native cho RelayVSR X2: {', '.join(missing)}. "
            "Hãy cập nhật ComfyUI lên bản hỗ trợ PR #17511+."
        )
    return True


def sync_comfyui_for_relayvsr(comfyui):
    pending = comfyui / installer.PENDING_REQUIREMENTS
    if not (comfyui / "main.py").is_file():
        installer.run(["git", "clone", "--depth", "1", "https://github.com/Comfy-Org/ComfyUI.git", str(comfyui)])
        pending.touch()
    elif not comfyui_relayvsr_nodes_present(comfyui):
        print("ComfyUI hiện có chưa có node RelayVSR native; đang cập nhật lên bản mới nhất", flush=True)
        installer.run(["git", "fetch", "--depth", "1", "origin", "master"], cwd=comfyui)
        installer.run(["git", "reset", "--hard", "FETCH_HEAD"], cwd=comfyui)
        pending.touch()


def build_relayvsr_comfy_api_prompt(
    *,
    video_name,
    output_prefix,
    detail=1.0,
    seed=42,
    has_audio=True,
    unet_name=COMFY_UNET_NAME,
    vae_name=COMFY_VAE_NAME,
):
    """Build native ComfyUI API workflow matching official utility_relayvsr_video_x2_upscale.json."""
    safe_detail = max(0.0, min(1.0, float(detail)))
    create_video_inputs = {
        "images": ["7", 0],
        "fps": ["4", 2],
        "bit_depth": 8,
        "color_space": "sRGB",
        "chroma_subsampling": "none",
    }
    if has_audio:
        create_video_inputs["audio"] = ["4", 1]

    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": unet_name,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "VAELoader",
            "inputs": {
                "vae_name": vae_name,
            },
        },
        "3": {
            "class_type": "LoadVideo",
            "inputs": {"file": video_name},
        },
        "4": {
            "class_type": "GetVideoComponents",
            "inputs": {"video": ["3", 0]},
        },
        "5": {
            "class_type": "RelayVSRConditioning",
            "inputs": {
                "model": ["1", 0],
                "images": ["4", 0],
            },
        },
        "6": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["5", 0],
                "negative": ["5", 0],
                "latent_image": ["5", 1],
                "seed": int(seed),
                "steps": 1,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
            },
        },
        "7": {
            "class_type": "VSRDecode",
            "inputs": {
                "vae": ["2", 0],
                "samples": ["6", 0],
                "images": ["4", 0],
                "detail": safe_detail,
            },
        },
        "8": {
            "class_type": "CreateVideo",
            "inputs": create_video_inputs,
        },
        "9": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["8", 0],
                "filename_prefix": output_prefix,
                "format": "mp4",
                "codec": "h264",
            },
        },
    }


def resize_video_lanczos(source_path, dest_path, target_width, target_height):
    """High-quality Lanczos resize preserving original FPS and audio stream."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-i",
        str(source_path),
        "-vf",
        f"scale={int(target_width)}:{int(target_height)}:flags=lanczos+accurate_rnd+full_chroma_int,setsar=1",
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "14",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(dest_path),
    ]
    subprocess.run(command, check=True)


def finalize_upscaled_video(
    native_video_path,
    output_dir,
    stem,
    *,
    short_edge=0,
    output_resolution="",
    preserve_native=False,
    src_metrics=None,
):
    """Validate 2x output dimensions and perform optional Lanczos final resize."""
    native_metrics = probe_video_metrics(native_video_path)
    if src_metrics is not None:
        expected_w, expected_h = src_metrics["width"] * 2, src_metrics["height"] * 2
        if (native_metrics["width"], native_metrics["height"]) != (expected_w, expected_h):
            raise RuntimeError(
                f"Kích thước native 2x không khớp: kỳ vọng {expected_w}×{expected_h}, "
                f"nhận được {native_metrics['width']}×{native_metrics['height']}"
            )
        if src_metrics["has_audio"] and not native_metrics["has_audio"]:
            raise RuntimeError("Video sau RelayVSR X2 bị mất audio gốc")

    final_w, final_h, needs_resize = compute_final_dimensions(
        native_metrics["width"],
        native_metrics["height"],
        short_edge=short_edge,
        output_resolution=output_resolution,
    )

    created_files = []
    encode_seconds = 0.0
    final_metrics = native_metrics

    if needs_resize:
        if preserve_native:
            native_dest = _unique_dest_path(output_dir, f"{stem}_relayvsr_x2_native.mp4")
            shutil.copy2(native_video_path, native_dest)
            created_files.append(native_dest.name)
        resized_dest = _unique_dest_path(output_dir, f"{stem}_relayvsr_x2.mp4")
        t0 = time.monotonic()
        resize_video_lanczos(native_video_path, resized_dest, final_w, final_h)
        encode_seconds = round(time.monotonic() - t0, 3)
        final_metrics = probe_video_metrics(resized_dest)
        created_files.append(resized_dest.name)
    else:
        native_dest = _unique_dest_path(output_dir, f"{stem}_relayvsr_x2.mp4")
        shutil.copy2(native_video_path, native_dest)
        created_files.append(native_dest.name)

    return {
        "outputs": created_files,
        "native_metrics": native_metrics,
        "final_metrics": final_metrics,
        "resized": needs_resize,
        "encode_seconds": encode_seconds,
    }


def _unique_dest_path(directory, filename):
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    index = 2
    while True:
        alt = directory / f"{stem}_{index}{suffix}"
        if not alt.exists():
            return alt
        index += 1


def ensure_int8_environment(comfyui, output_dir, timings):
    emit_progress(12, "Kiểm tra PyTorch, ComfyUI & node RelayVSR native")
    with installer.record_stage(timings, "pytorch"):
        installer.ensure_torch(sys.executable)
    with installer.record_stage(timings, "dependencies_git"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            tools_fut = pool.submit(installer.ensure_system_tools)
            need_sync = not ((comfyui / "main.py").is_file() and comfyui_relayvsr_nodes_present(comfyui))
            git_fut = pool.submit(sync_comfyui_for_relayvsr, comfyui) if need_sync else None
            tools_fut.result()
            if git_fut is not None:
                git_fut.result()

    cuda_info = installer.detect_cuda_environment(sys.executable)
    models = build_relayvsr_model_specs(PRESET_INT8_CONVROT)
    emit_progress(20, "Kiểm tra ổ đĩa và cache model RelayVSR X2 INT8 ConvRot")
    with installer.record_stage(timings, "disk_check"):
        missing_bytes = installer.check_model_disk_space(comfyui, models, output_dir) or 0

    def finish_python_and_sage():
        with installer.record_stage(timings, "dependencies_pip"):
            installer.ensure_comfyui_requirements(comfyui)
        if not comfyui_relayvsr_nodes_present(comfyui):
            raise RuntimeError(
                f"ComfyUI tại {comfyui} vẫn thiếu RelayVSRConditioning/VSRDecode sau khi cập nhật."
            )
        with installer.record_stage(timings, "sageattention"):
            return installer.install_sageattention(sys.executable)

    def fetch_models():
        with installer.record_stage(timings, "model_download"):
            if missing_bytes > 0:
                return installer.download_models(comfyui, models, expected_bytes=missing_bytes)
            return installer.download_models(comfyui, models)

    with ThreadPoolExecutor(max_workers=2) as pool:
        py_fut = pool.submit(finish_python_and_sage)
        dl_fut = pool.submit(fetch_models)
        sage_ok = py_fut.result()
        dl_results = dl_fut.result()

    return {
        "cuda_info": cuda_info,
        "sageattention": sage_ok,
        "models": dl_results,
        "cold_start": missing_bytes > 0,
    }


def _missing_lightx2v_packages(python_bin):
    probe_code = (
        "import importlib, json, sys\n"
        "mods = json.loads(sys.argv[1])\n"
        "missing = []\n"
        "for mod, pkg in mods:\n"
        "    try:\n"
        "        importlib.import_module(mod)\n"
        "    except Exception:\n"
        "        missing.append(pkg)\n"
        "print(json.dumps(missing))\n"
    )
    result = subprocess.run(
        [str(python_bin), "-c", probe_code, json.dumps(LIGHTX2V_RELAYVSR_PACKAGES)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads((result.stdout or "[]").strip() or "[]")


def _venv_has_shadowed_torch(venv_dir):
    return any(
        path.exists()
        for pattern in ("lib/python*/site-packages/torch", "lib64/python*/site-packages/torch")
        for path in venv_dir.glob(pattern)
    )


def _ensure_venv_pip(venv_python):
    probe = subprocess.run([str(venv_python), "-m", "pip", "--version"], capture_output=True, text=True)
    if probe.returncode == 0:
        return
    if shutil.which("uv"):
        installer.run(["uv", "pip", "install", "--python", str(venv_python), "pip"])
    else:
        installer.run([str(venv_python), "-m", "ensurepip", "--upgrade"])


def ensure_lightx2v_venv(lightx2v_dir, base_python=sys.executable):
    """Create an isolated venv inheriting system PyTorch/CUDA/Triton without shadowing torch."""
    venv_dir = lightx2v_dir / ".venv"
    venv_python = venv_dir / "bin" / "python"
    if venv_python.is_file() and _venv_has_shadowed_torch(venv_dir):
        print("Phát hiện torch bị cài đè trong LightX2V .venv; tạo lại venv sạch kế thừa PyTorch/CUDA hệ thống", flush=True)
        shutil.rmtree(venv_dir, ignore_errors=True)
    if not venv_python.is_file():
        emit_progress(16, "Tạo Python venv riêng cho LightX2V (kế thừa PyTorch/CUDA hiện có)")
        if shutil.which("uv"):
            installer.run(["uv", "venv", "--seed", "--python", str(base_python), "--system-site-packages", str(venv_dir)])
        else:
            installer.run([str(base_python), "-m", "venv", "--system-site-packages", str(venv_dir)])

    missing = _missing_lightx2v_packages(venv_python)
    if missing:
        emit_progress(19, f"Cài {len(missing)} gói LightX2V vào venv riêng: {', '.join(missing[:5])}")
        _ensure_venv_pip(venv_python)
        # Use pip (not `uv pip install`) so `--system-site-packages` prevents re-downloading a mismatched `torch`.
        installer.run([str(venv_python), "-m", "pip", "install", "--no-cache-dir", *missing])

    # Verify core LightX2V RelayVSR and system torch+torchvision import cleanly.
    verify_env = os.environ.copy()
    verify_env["PYTHONPATH"] = f"{lightx2v_dir}:{verify_env['PYTHONPATH']}" if verify_env.get("PYTHONPATH") else str(lightx2v_dir)
    verify_cmd = [
        str(venv_python),
        "-c",
        "import lightx2v.infer; "
        "from lightx2v.models.runners.relayvsr.relayvsr_runner import RelayVSRX2Runner; "
        "import torch, torchvision; assert torch.cuda.is_available()",
    ]
    print("+", " ".join(verify_cmd), flush=True)
    verify = subprocess.run(verify_cmd, env=verify_env, capture_output=True, text=True)
    if verify.returncode != 0:
        detail = ((verify.stderr or "") + "\n" + (verify.stdout or "")).strip()[-3000:]
        raise RuntimeError(f"Kiểm tra LightX2V venv thất bại (exit {verify.returncode}):\n{detail}")
    return venv_python


def sync_lightx2v_repository(lightx2v_dir):
    if not (lightx2v_dir / "lightx2v" / "infer.py").is_file():
        installer.run(["git", "clone", "--depth", "1", LIGHTX2V_REPO_URL, str(lightx2v_dir)])
    elif not (lightx2v_dir / LIGHTX2V_CONFIG_DEFAULT).is_file() or not (lightx2v_dir / LIGHTX2V_CONFIG_BLOCK_OFFLOAD).is_file():
        print("LightX2V hiện có chưa đủ config relayvsr_x2; đang cập nhật mới nhất", flush=True)
        installer.run(["git", "fetch", "--depth", "1", "origin", "main"], cwd=lightx2v_dir)
        installer.run(["git", "reset", "--hard", "FETCH_HEAD"], cwd=lightx2v_dir)

    for rel in (LIGHTX2V_CONFIG_DEFAULT, LIGHTX2V_CONFIG_BLOCK_OFFLOAD):
        if not (lightx2v_dir / rel).is_file():
            raise RuntimeError(f"Thiếu file cấu hình chính thức LightX2V: {lightx2v_dir / rel}")


def ensure_original_environment(comfyui, lightx2v_dir, output_dir, timings):
    emit_progress(12, "Kiểm tra PyTorch, LightX2V & checkpoint RelayVSR X2 Original")
    with installer.record_stage(timings, "pytorch"):
        installer.ensure_torch(sys.executable)
    with installer.record_stage(timings, "dependencies_git"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            tools_fut = pool.submit(installer.ensure_system_tools)
            git_fut = pool.submit(sync_lightx2v_repository, lightx2v_dir)
            tools_fut.result()
            git_fut.result()

    cuda_info = installer.detect_cuda_environment(sys.executable)
    models = build_relayvsr_model_specs(PRESET_ORIGINAL)
    emit_progress(20, "Kiểm tra ổ đĩa và cache checkpoint RelayVSR X2 Original (BF16)")
    with installer.record_stage(timings, "disk_check"):
        missing_bytes = installer.check_model_disk_space(comfyui, models, output_dir) or 0

    def finish_lightx2v_env():
        with installer.record_stage(timings, "dependencies_pip"):
            return ensure_lightx2v_venv(lightx2v_dir, sys.executable)

    def fetch_models():
        with installer.record_stage(timings, "model_download"):
            if missing_bytes > 0:
                return installer.download_models(comfyui, models, expected_bytes=missing_bytes)
            return installer.download_models(comfyui, models)

    with ThreadPoolExecutor(max_workers=2) as pool:
        venv_fut = pool.submit(finish_lightx2v_env)
        dl_fut = pool.submit(fetch_models)
        venv_python = venv_fut.result()
        dl_results = dl_fut.result()

    model_dir = comfyui / "models" / ORIGINAL_MODEL_SUBDIR
    for name in (ORIGINAL_WAN_NAME, ORIGINAL_FLASH_NAME):
        if not installer.model_cached(model_dir / name):
            raise RuntimeError(f"Thiếu checkpoint RelayVSR X2 Original: {model_dir / name}")

    return {
        "cuda_info": cuda_info,
        "venv_python": str(venv_python),
        "model_dir": str(model_dir),
        "models": dl_results,
        "cold_start": missing_bytes > 0,
    }


def parse_lightx2v_timings(log_text):
    model_load_seconds = None
    inference_seconds = None
    warmup_seconds = None
    load_match = re.search(r"native 2x model loaded in ([0-9]+(?:\.[0-9]+)?)s", log_text)
    if load_match:
        model_load_seconds = float(load_match.group(1))
    warmup_match = re.search(r"RelayVSR warmup cost ([0-9]+(?:\.[0-9]+)?)s", log_text)
    if warmup_match:
        warmup_seconds = float(warmup_match.group(1))
    run_match = re.search(r"RUN pipeline.*?cost\s+([0-9]+(?:\.[0-9]+)?)\s*s", log_text)
    if run_match:
        inference_seconds = float(run_match.group(1))
    return {
        "model_load_seconds": model_load_seconds,
        "warmup_seconds": warmup_seconds,
        "inference_seconds": inference_seconds,
    }


def build_lightx2v_command(
    *,
    python_bin,
    lightx2v_dir,
    model_dir,
    config_relpath,
    video_path,
    save_result_path,
    seed,
):
    return [
        str(python_bin),
        "-m",
        "lightx2v.infer",
        "--model_cls",
        "relayvsr_x2",
        "--task",
        "sr",
        "--model_path",
        str(model_dir),
        "--config_json",
        str(lightx2v_dir / config_relpath),
        "--video_path",
        str(video_path),
        "--sr_ratio",
        "2",
        "--save_result_path",
        str(save_result_path),
        "--seed",
        str(int(seed)),
    ]


def build_lightx2v_env(lightx2v_dir, cuda_info):
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{lightx2v_dir}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else str(lightx2v_dir)
    env["CUDA_VISIBLE_DEVICES"] = env.get("CUDA_VISIBLE_DEVICES") or "0"
    env["TOKENIZERS_PARALLELISM"] = "false"
    env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    env["PYTORCH_ALLOC_CONF"] = "expandable_segments:True"
    env["PROFILING_DEBUG_LEVEL"] = "2"
    cap = cuda_info.get("capability") or [0, 0]
    use_bf16 = len(cap) >= 2 and (int(cap[0]), int(cap[1])) >= (8, 0)
    env["DTYPE"] = "BF16" if use_bf16 else "FP16"
    env["SENSITIVE_LAYER_DTYPE"] = "None"
    return env


def run_lightx2v_with_oom_policy(
    *,
    python_bin,
    lightx2v_dir,
    model_dir,
    video_path,
    save_result_path,
    seed,
    cuda_info,
    offload_mode,
):
    if offload_mode == "block":
        configs_to_try = [(LIGHTX2V_CONFIG_BLOCK_OFFLOAD, True)]
    elif offload_mode == "off":
        configs_to_try = [(LIGHTX2V_CONFIG_DEFAULT, False)]
    else:
        configs_to_try = [
            (LIGHTX2V_CONFIG_DEFAULT, False),
            (LIGHTX2V_CONFIG_BLOCK_OFFLOAD, True),
        ]

    env = build_lightx2v_env(lightx2v_dir, cuda_info)
    last_error = None
    for idx, (config_rel, is_block_offload) in enumerate(configs_to_try):
        if save_result_path.exists():
            save_result_path.unlink(missing_ok=True)
        cmd = build_lightx2v_command(
            python_bin=python_bin,
            lightx2v_dir=lightx2v_dir,
            model_dir=model_dir,
            config_relpath=config_rel,
            video_path=video_path,
            save_result_path=save_result_path,
            seed=seed,
        )
        mode_label = "block offload" if is_block_offload else "full GPU"
        print(f"Chạy LightX2V relayvsr_x2 ({mode_label}, DTYPE={env['DTYPE']}): {' '.join(cmd)}", flush=True)
        t0 = time.monotonic()
        proc = subprocess.Popen(
            cmd,
            cwd=lightx2v_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        log_chunks = []
        assert proc.stdout is not None
        for line in proc.stdout:
            log_chunks.append(line)
            print(line, end="", flush=True)
        returncode = proc.wait()
        wall_seconds = round(time.monotonic() - t0, 3)
        full_log = "".join(log_chunks)
        if returncode == 0 and save_result_path.is_file():
            parsed = parse_lightx2v_timings(full_log)
            return {
                "config_used": config_rel,
                "cpu_offloading": is_block_offload,
                "dtype": env["DTYPE"],
                "wall_seconds": wall_seconds,
                **parsed,
                "log_tail": full_log[-4000:],
            }

        is_oom = is_cuda_oom_text(full_log)
        last_error = (returncode, is_oom, full_log[-4000:])
        if is_oom and idx + 1 < len(configs_to_try):
            print(
                "RelayVSR X2 Original (full GPU) vượt quá VRAM khả dụng; "
                "chuyển sang cấu hình chính thức block offload (relayvsr_x2_block_offload.json).",
                flush=True,
            )
            release_local_cuda_cache()
            continue
        break

    code, is_oom, tail = last_error or (1, False, "")
    if is_oom:
        raise RuntimeError(
            "RelayVSR X2 Original (BF16) gặp lỗi CUDA Out of Memory (OOM) ngay cả khi bật block offload. "
            "Không tự động hạ sang INT8 — vui lòng chọn preset 'relayvsr_x2_int8_convrot' hoặc cắt ngắn clip.\n"
            f"--- LightX2V log tail ---\n{tail}"
        )
    raise RuntimeError(f"LightX2V relayvsr_x2 thất bại (exit {code}).\n--- LightX2V log tail ---\n{tail}")


def build_relayvsr_job_tag(output_dir):
    """Build a collision-free job tag even when invoked via `<job>/output/.upscale_stage`."""
    resolved = Path(output_dir).resolve()
    candidates = [resolved.name, resolved.parent.name, resolved.parent.parent.name]
    base = next(
        (name for name in candidates if name and name not in (".upscale_stage", "output", "outputs")),
        "job",
    )
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._-") or "job"
    return f"{sanitized}-{uuid.uuid4().hex[:8]}"


def _pick_latest_output(sources):
    return max(sources, key=lambda path: (path.stat().st_mtime_ns, path.name))


def run_int8_convrot_preset(args, input_paths, comfyui, output_dir, timings):
    summary = ensure_int8_environment(comfyui, output_dir, timings)
    sage_enabled = bool(summary.get("sageattention", True))
    vram_gib = float(summary["cuda_info"].get("vram_gib") or 0.0)
    ram_gib = installer.detect_system_ram_gib()
    cache_none = 0 < ram_gib <= 64.0
    seed = args.seed if args.seed >= 0 else random.SystemRandom().randint(1, 2**53 - 1)

    job_tag = build_relayvsr_job_tag(output_dir)
    comfy_input_root = comfyui / "input"
    comfy_input_root.mkdir(parents=True, exist_ok=True)
    comfy_job_output_dir = comfyui / "output" / "gpu-cloud-runner" / job_tag
    scratch_dir = output_dir / ".relayvsr_tmp"
    scratch_dir.mkdir(parents=True, exist_ok=True)

    port = h3.reserve_port(args.port)
    comfy_log = output_dir / "comfyui.log"
    process = None
    log_file = None
    copied_inputs = []
    outputs = []
    video_reports = []

    try:
        vram_before = verify_available_vram(label="ComfyUI RelayVSR X2 INT8 ConvRot")
        attn_label = "SageAttention + expandable CUDA" if sage_enabled else "PyTorch SDPA + expandable CUDA"
        if cache_none:
            attn_label += " · cache-none"
        emit_progress(46, f"Khởi động ComfyUI ({attn_label})")
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = h3.start_comfyui(
                comfyui,
                port,
                comfy_log,
                vram_gib=vram_gib,
                use_sage_attention=sage_enabled,
                cache_none=cache_none,
            )
            validate_comfyui_object_info(port)

        total_videos = len(input_paths)
        with installer.record_stage(timings, "upscale"):
            for idx, src_path in enumerate(input_paths, 1):
                src_metrics = probe_video_metrics(src_path)
                input_name = f"gpu-cloud-runner-{job_tag}-rvsr{idx}{src_path.suffix.lower() or '.mp4'}"
                comfy_in = comfy_input_root / input_name
                shutil.copy2(src_path, comfy_in)
                copied_inputs.append(comfy_in)

                rel_dir = Path("gpu-cloud-runner") / job_tag / f"relayvsr_item_{idx:02d}"
                shutil.rmtree(comfyui / "output" / rel_dir, ignore_errors=True)
                api_prompt = build_relayvsr_comfy_api_prompt(
                    video_name=input_name,
                    output_prefix=(rel_dir / f"{src_path.stem}_relayvsr_x2").as_posix(),
                    detail=args.detail,
                    seed=seed,
                    has_audio=src_metrics["has_audio"],
                )
                if idx == 1:
                    (output_dir / "relayvsr-api-prompt.json").write_text(
                        json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    )

                base_pct = 50 + round(((idx - 1) / max(1, total_videos)) * 42)
                emit_progress(
                    base_pct,
                    f"RelayVSR X2 INT8 ({idx}/{total_videos}): {src_path.name} ({src_metrics['width']}×{src_metrics['height']} → 2x)",
                )

                with ResourcePeakMonitor() as monitor:
                    t_item = time.monotonic()
                    try:
                        h3.run_api_prompt(port, api_prompt, steps=1, process=process)
                    except Exception as error:
                        if log_file is not None:
                            log_file.flush()
                        tail = comfy_log.read_text(encoding="utf-8", errors="replace")[-8000:] if comfy_log.is_file() else ""
                        if is_cuda_oom_text(str(error)) or is_cuda_oom_text(tail):
                            raise RuntimeError(
                                "RelayVSR X2 INT8 ConvRot gặp lỗi CUDA OOM khi xử lý video. "
                                "Thử giải phóng VRAM hoặc chia clip ngắn hơn.\n"
                                f"--- ComfyUI log tail ---\n{tail}"
                            ) from error
                        suffix = f"\n--- ComfyUI log tail ---\n{tail}" if tail else ""
                        raise RuntimeError(f"{error}{suffix}") from error
                    wall_seconds = round(time.monotonic() - t_item, 3)

                sources = h3.find_outputs(comfyui, rel_dir)
                if not sources:
                    raise RuntimeError(f"ComfyUI hoàn tất nhưng không thấy file output tại {rel_dir}")
                native_tmp = scratch_dir / f"item_{idx:02d}_native.mp4"
                shutil.copy2(_pick_latest_output(sources), native_tmp)

                finalized = finalize_upscaled_video(
                    native_tmp,
                    output_dir,
                    src_path.stem,
                    short_edge=args.short_edge,
                    output_resolution=args.output_resolution,
                    preserve_native=args.preserve_native,
                    src_metrics=src_metrics,
                )
                outputs.extend(finalized["outputs"])
                frames = finalized["native_metrics"]["frame_count"] or src_metrics["frame_count"]
                infer_fps = round(frames / wall_seconds, 2) if frames > 0 and wall_seconds > 0 else 0.0
                video_reports.append({
                    "source": src_path.name,
                    "outputs": finalized["outputs"],
                    "input_metrics": src_metrics,
                    "native_2x_metrics": finalized["native_metrics"],
                    "final_metrics": finalized["final_metrics"],
                    "resized": finalized["resized"],
                    "execution_seconds": wall_seconds,
                    "encoding_seconds": finalized["encode_seconds"],
                    "inference_fps_including_io": infer_fps,
                    "peak_vram_mib": monitor.peak_vram_mib,
                    "peak_ram_mib": monitor.peak_ram_mib,
                    "cpu_offloading": False,
                })
                native_tmp.unlink(missing_ok=True)
                print(
                    f"Thu output RelayVSR INT8: {', '.join(finalized['outputs'])} "
                    f"({finalized['final_metrics']['width']}×{finalized['final_metrics']['height']}, "
                    f"{wall_seconds:.2f}s, peak VRAM={monitor.peak_vram_mib:.0f} MiB)",
                    flush=True,
                )

        return {
            "preset": PRESET_INT8_CONVROT,
            "engine": "comfyui_native",
            "unet_model": COMFY_UNET_NAME,
            "vae_model": COMFY_VAE_NAME,
            "detail": args.detail,
            "short_edge": args.short_edge,
            "output_resolution": args.output_resolution,
            "preserve_native": bool(args.preserve_native),
            "sageattention": sage_enabled,
            "ram_gib": ram_gib,
            "cache_none": cache_none,
            "seed": seed,
            "cold_start": summary["cold_start"],
            "vram_before_mib": (vram_before or {}).get("used_mib"),
            "cuda_info": summary["cuda_info"],
            "models": summary["models"],
            "videos": video_reports,
            "outputs": outputs,
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
    finally:
        if process is not None and process.poll() is None:
            release_comfyui_memory(port)
        h3.stop_comfyui(process, log_file)
        for temp_path in copied_inputs:
            temp_path.unlink(missing_ok=True)
        shutil.rmtree(comfy_job_output_dir, ignore_errors=True)
        shutil.rmtree(scratch_dir, ignore_errors=True)


def run_original_preset(args, input_paths, comfyui, lightx2v_dir, output_dir, timings):
    summary = ensure_original_environment(comfyui, lightx2v_dir, output_dir, timings)
    seed = args.seed if args.seed >= 0 else random.SystemRandom().randint(1, 2**53 - 1)
    scratch_dir = output_dir / ".relayvsr_tmp"
    scratch_dir.mkdir(parents=True, exist_ok=True)
    outputs = []
    video_reports = []

    try:
        vram_before = verify_available_vram(label="LightX2V RelayVSR X2 Original (BF16)")
        total_videos = len(input_paths)
        with installer.record_stage(timings, "upscale"):
            for idx, src_path in enumerate(input_paths, 1):
                src_metrics = probe_video_metrics(src_path)
                native_tmp = scratch_dir / f"item_{idx:02d}_lightx2v_native.mp4"
                base_pct = 48 + round(((idx - 1) / max(1, total_videos)) * 45)
                emit_progress(
                    base_pct,
                    f"RelayVSR X2 Original ({idx}/{total_videos}): {src_path.name} ({src_metrics['width']}×{src_metrics['height']} → 2x)",
                )
                with ResourcePeakMonitor() as monitor:
                    run_info = run_lightx2v_with_oom_policy(
                        python_bin=summary["venv_python"],
                        lightx2v_dir=lightx2v_dir,
                        model_dir=summary["model_dir"],
                        video_path=src_path,
                        save_result_path=native_tmp,
                        seed=seed,
                        cuda_info=summary["cuda_info"],
                        offload_mode=args.offload,
                    )

                finalized = finalize_upscaled_video(
                    native_tmp,
                    output_dir,
                    src_path.stem,
                    short_edge=args.short_edge,
                    output_resolution=args.output_resolution,
                    preserve_native=args.preserve_native,
                    src_metrics=src_metrics,
                )
                outputs.extend(finalized["outputs"])
                frames = finalized["native_metrics"]["frame_count"] or src_metrics["frame_count"]
                infer_s = run_info.get("inference_seconds") or run_info["wall_seconds"]
                infer_fps = round(frames / infer_s, 2) if frames > 0 and infer_s > 0 else 0.0
                video_reports.append({
                    "source": src_path.name,
                    "outputs": finalized["outputs"],
                    "input_metrics": src_metrics,
                    "native_2x_metrics": finalized["native_metrics"],
                    "final_metrics": finalized["final_metrics"],
                    "resized": finalized["resized"],
                    "config_used": run_info["config_used"],
                    "cpu_offloading": run_info["cpu_offloading"],
                    "dtype": run_info["dtype"],
                    "model_loading_seconds": run_info.get("model_load_seconds"),
                    "warmup_seconds": run_info.get("warmup_seconds"),
                    "inference_seconds": run_info.get("inference_seconds"),
                    "encoding_seconds": finalized["encode_seconds"],
                    "total_execution_seconds": run_info["wall_seconds"],
                    "inference_fps": infer_fps,
                    "peak_vram_mib": monitor.peak_vram_mib,
                    "peak_ram_mib": monitor.peak_ram_mib,
                })
                native_tmp.unlink(missing_ok=True)
                print(
                    f"Thu output RelayVSR Original: {', '.join(finalized['outputs'])} "
                    f"({finalized['final_metrics']['width']}×{finalized['final_metrics']['height']}, "
                    f"{run_info['wall_seconds']:.2f}s, offload={run_info['cpu_offloading']}, "
                    f"peak VRAM={monitor.peak_vram_mib:.0f} MiB)",
                    flush=True,
                )

        return {
            "preset": PRESET_ORIGINAL,
            "engine": "lightx2v",
            "model_dir": summary["model_dir"],
            "checkpoints": [ORIGINAL_WAN_NAME, ORIGINAL_FLASH_NAME],
            "short_edge": args.short_edge,
            "output_resolution": args.output_resolution,
            "preserve_native": bool(args.preserve_native),
            "offload_policy": args.offload,
            "seed": seed,
            "cold_start": summary["cold_start"],
            "vram_before_mib": (vram_before or {}).get("used_mib"),
            "cuda_info": summary["cuda_info"],
            "models": summary["models"],
            "videos": video_reports,
            "outputs": outputs,
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)
        release_local_cuda_cache()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="RelayVSR X2 Video Upscaler (Original LightX2V & ComfyUI INT8 ConvRot)")
    parser.add_argument("--preset", choices=list(VALID_PRESETS), default=PRESET_INT8_CONVROT)
    parser.add_argument("--comfyui", default="/workspace/ComfyUI")
    parser.add_argument("--lightx2v", default=DEFAULT_LIGHTX2V_DIR)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--short-edge", type=int, default=0, help="0 = giữ nguyên native 2x; vd 1080 cho Full HD")
    parser.add_argument("--output-resolution", default="", help="Độ phân giải tuỳ chọn (vd 1080x1920)")
    parser.add_argument("--preserve-native", action="store_true", help="Lưu riêng bản native 2x nếu có resize cuối")
    parser.add_argument("--detail", type=float, default=1.0, help="VSRDecode detail (0.0-1.0) cho bản ComfyUI INT8")
    parser.add_argument("--offload", choices=["auto", "off", "block"], default="auto", help="Chính sách offload cho bản Original")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--port", type=int, default=8190)
    return parser.parse_args(argv)


def main(argv=None):
    installer.reexec_with_torch_python_if_available()
    args = parse_args(argv)

    input_paths = [Path(item).expanduser().resolve() for item in args.inputs]
    for path in input_paths:
        if not path.is_file():
            raise RuntimeError(f"Không tìm thấy video input: {path}")

    comfyui = Path(args.comfyui).expanduser().resolve()
    lightx2v_dir = Path(args.lightx2v).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    comfyui.parent.mkdir(parents=True, exist_ok=True)

    timings = {}
    with installer.record_stage(timings, "total"):
        if args.preset == PRESET_ORIGINAL:
            report = run_original_preset(args, input_paths, comfyui, lightx2v_dir, output_dir, timings)
        else:
            report = run_int8_convrot_preset(args, input_paths, comfyui, output_dir, timings)

    (output_dir / "run-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    emit_progress(99, f"Hoàn tất RelayVSR X2 ({args.preset}): {len(report['outputs'])} MP4")
    print(f"Hoàn tất RelayVSR X2 ({args.preset}): {len(report['outputs'])} MP4", flush=True)
    return report


if __name__ == "__main__":
    main()
