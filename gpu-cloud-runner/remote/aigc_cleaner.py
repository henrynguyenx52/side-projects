#!/usr/bin/env python3
"""Optimized GPU-cloud AIGC video watermark cleaner (Wan 2.1 3D & 2D SynthID)."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from fractions import Fraction
from functools import lru_cache
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.request import Request, urlopen

MAX_FPS = 30
REQUIRED_CLEANER_VERSION = "0.75.0"
CLEANER_PACKAGE_SPEC = f"remove-ai-watermarks[video,diffusion]=={REQUIRED_CLEANER_VERSION}"

WAN21_MODEL_ID = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
WAN21_MODEL_REVISION = "0fad780a534b6463e45facd96134c9f345acfa5b"
WAN21_FLOW_SHIFT = 3.0
WAN21_STRENGTH = 0.45
WAN21_DEFAULT_STEPS = 10
WAN21_DEFAULT_MAX_SIDE = 1280
WAN21_OVERLAP_FRAMES = 17
WAN21_PROMPT = "High fidelity natural video, sharp details, accurate motion, clean cinematic lighting."
WAN21_REQUIRED_MODULES = (
    ("torch", "torch"),
    ("diffusers", "diffusers>=0.38.0"),
    ("transformers", "transformers>=4.49.0"),
    ("accelerate", "accelerate>=0.25.0"),
    ("safetensors", "safetensors"),
    ("sentencepiece", "sentencepiece>=0.2.0"),
    ("ftfy", "ftfy>=6.3.1"),
    ("huggingface_hub", "huggingface-hub>=0.25.0"),
    ("hf_transfer", "hf-transfer>=0.1.8"),
    ("PIL", "pillow>=10.0.0"),
    ("numpy", "numpy"),
)
WAN_DOWNLOAD_WORKERS = 8
WAN_HEARTBEAT_SECONDS = 15.0
SAGE_WHEEL_REPO = "pixeloven/SageAttention-Wheels"
SAGE_KERNEL_CHECK = """
from pathlib import Path
import sys
import torch
import sageattention as sa

if len(sys.argv) > 1:
    assert Path(sys.argv[1]).resolve() in Path(sa.__file__).resolve().parents
if torch.cuda.get_device_capability() >= (8, 9):
    kernel = sa.sageattn_qk_int8_pv_fp8_cuda
    accumulation = "fp32+fp16"
else:
    kernel = sa.sageattn_qk_int8_pv_fp16_cuda
    accumulation = "fp32"
torch.manual_seed(0)
q, k, v = [torch.randn(1, 4, 512, 128, device="cuda", dtype=torch.float16) for _ in range(3)]
out = kernel(q, k, v, tensor_layout="HND", pv_accum_dtype=accumulation)
ref = torch.nn.functional.scaled_dot_product_attention(q, k, v)
torch.cuda.synchronize()
assert out.shape == ref.shape and torch.isfinite(out).all().item()
relative_error = ((out.float() - ref.float()).norm() / ref.float().norm()).item()
assert relative_error < 0.25, f"SageAttention relative error: {relative_error:.4f}"
"""


def _log(message: str) -> None:
    print(message, flush=True)


def _emit_progress(percent: float, stage: str, eta_seconds: float | None = None) -> None:
    payload: dict[str, Any] = {
        "percent": max(0, min(100, round(percent))),
        "stage": stage,
    }
    if eta_seconds is not None and eta_seconds >= 0:
        payload["eta_seconds"] = round(eta_seconds)
    print(f"@@PROGRESS {json.dumps(payload, ensure_ascii=False)}", flush=True)


def _format_fps(fps: Fraction) -> str:
    """Format a Fraction FPS exactly for FFmpeg filters and muxer flags."""
    return f"{fps.numerator}/{fps.denominator}"


def _probe_video_details(source: Path) -> tuple[int, int, Fraction, bool, float | None, int | None]:
    """Return (width, height, fps, has_audio, duration_seconds, audio_sample_rate) via a single ffprobe call."""
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,width,height,avg_frame_rate,r_frame_rate,sample_rate",
            "-of",
            "json",
            str(source),
        ],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    payload = json.loads(probe.stdout)
    streams = payload.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise ValueError(f"Không tìm thấy video stream trong {source.name}")
    width = int(video_stream["width"])
    height = int(video_stream["height"])
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    has_audio = audio_stream is not None
    audio_sample_rate: int | None = None
    if audio_stream is not None:
        with suppress(TypeError, ValueError):
            sr = int(audio_stream.get("sample_rate") or 0)
            if sr > 0:
                audio_sample_rate = sr

    fps: Fraction | None = None
    for field in ("avg_frame_rate", "r_frame_rate"):
        try:
            candidate = Fraction(video_stream.get(field, "0"))
        except (ValueError, ZeroDivisionError):
            continue
        if candidate > 0:
            fps = candidate
            break
    if fps is None:
        raise ValueError(f"Không đọc được FPS của video: {source.name}")

    duration: float | None = None
    raw_duration = (payload.get("format") or {}).get("duration")
    if raw_duration is not None:
        with suppress(TypeError, ValueError):
            parsed = float(raw_duration)
            if parsed > 0:
                duration = parsed
    return width, height, fps, has_audio, duration, audio_sample_rate


def estimate_video_chunks(source: Path, *, max_side: int) -> tuple[int, int, Fraction, bool, int, int, int, int]:
    """Probe geometry, working size, chunk size, and estimated chunk count for one video."""
    orig_w, orig_h, source_fps, has_audio, duration, _audio_sr = _probe_video_details(source)
    target_fps = min(source_fps, Fraction(MAX_FPS, 1))
    work_w, work_h = compute_work_size(orig_w, orig_h, max_side)
    chunk_frames = compute_chunk_frames(work_w, work_h)
    step = chunk_frames - WAN21_OVERLAP_FRAMES

    est_frames = max(1, round(duration * float(target_fps))) if duration is not None else 1
    est_chunks = 1 if est_frames <= chunk_frames else 1 + math.ceil((est_frames - chunk_frames) / step)
    return orig_w, orig_h, target_fps, has_audio, work_w, work_h, chunk_frames, est_chunks


def _prompt_cache_path() -> Path:
    cache_root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "aigc-cleaner"
    return cache_root / f"wan21_prompt_embeds_{WAN21_MODEL_REVISION[:12]}.pt"


def probe_video(source: Path) -> tuple[int, int, Fraction, bool]:
    """Return (width, height, fps, has_audio) for a video file via ffprobe."""
    return _probe_video_details(source)[:4]


def compute_work_size(width: int, height: int, max_side: int) -> tuple[int, int]:
    """Compute 16-aligned Wan working resolution bounded by ``max_side`` (0 = native)."""
    if max_side > 0 and max(width, height) > max_side:
        scale = max_side / float(max(width, height))
        work_w = round(width * scale / 16.0) * 16
        work_h = round(height * scale / 16.0) * 16
    else:
        work_w = round(width / 16.0) * 16
        work_h = round(height / 16.0) * 16
    return max(16, work_w), max(16, work_h)


def compute_chunk_frames(_work_w: int, _work_h: int) -> int:
    """Use 81-frame chunks (4n+1) to keep 3D attention fast while preserving 720p detail."""
    return 81


def _find_cleaner() -> str | None:
    cleaner = shutil.which("remove-ai-watermarks")
    if cleaner is not None:
        return cleaner
    candidate = Path.home() / ".local" / "bin" / "remove-ai-watermarks"
    return str(candidate) if candidate.exists() else None


def _has_required_version(cleaner: str) -> bool:
    probe = subprocess.run([cleaner, "--version"], capture_output=True, text=True)
    return probe.returncode == 0 and REQUIRED_CLEANER_VERSION in (probe.stdout or "")


def ensure_synthid_cleaner() -> str:
    """Ensure remove-ai-watermarks 0.75.0 is installed for the 2D SynthID profile."""
    cleaner = _find_cleaner()
    if cleaner is not None and _has_required_version(cleaner):
        return cleaner

    if shutil.which("uv"):
        subprocess.run(
            ["uv", "tool", "install", "--force", "--python", "3.12", "--torch-backend=auto", CLEANER_PACKAGE_SPEC],
            check=True,
        )
        cleaner = _find_cleaner()
        if cleaner is None:
            raise RuntimeError("uv cài xong nhưng không tìm thấy remove-ai-watermarks")
        return cleaner

    python = sys.executable
    subprocess.run([python, "-m", "pip", "install", "--force-reinstall", CLEANER_PACKAGE_SPEC], check=True)
    cleaner = _find_cleaner() or str(Path(python).parent / "remove-ai-watermarks")
    if not Path(cleaner).exists():
        raise RuntimeError("Không tìm thấy lệnh remove-ai-watermarks sau khi cài package")
    return cleaner


def _parse_version_tuple(raw: str) -> tuple[int, ...]:
    match = re.match(r"^\d+(?:\.\d+)*", raw.strip())
    if not match:
        return ()
    return tuple(int(part) for part in match.group(0).split("."))


def _is_module_satisfied(mod: str, spec: str) -> bool:
    if importlib.util.find_spec(mod) is None:
        return False
    if ">=" not in spec:
        return True
    dist_name, min_ver = spec.split(">=", 1)
    try:
        installed = importlib.metadata.version(dist_name.strip())
    except importlib.metadata.PackageNotFoundError:
        return False
    installed_tuple = _parse_version_tuple(installed)
    min_tuple = _parse_version_tuple(min_ver)
    if not installed_tuple or not min_tuple:
        return True
    width = max(len(installed_tuple), len(min_tuple))
    installed_padded = installed_tuple + (0,) * (width - len(installed_tuple))
    min_padded = min_tuple + (0,) * (width - len(min_tuple))
    return installed_padded >= min_padded


def _probe_sage_environment() -> dict[str, Any]:
    probe = """
import json, platform, sys, torch
if not torch.cuda.is_available():
    raise RuntimeError("CUDA unavailable")
print(json.dumps({
    "python": "cp%d%d" % sys.version_info[:2],
    "implementation": platform.python_implementation(),
    "platform": sys.platform,
    "machine": platform.machine(),
    "torch": torch.__version__.split("+")[0],
    "cuda": torch.version.cuda,
    "sm": "".join(map(str, torch.cuda.get_device_capability())),
}))
"""
    result = subprocess.run([sys.executable, "-c", probe], check=True, capture_output=True, text=True, timeout=30)
    return json.loads(result.stdout)


def _sage_wheel_filename(info: dict[str, Any]) -> str:
    if (info.get("platform"), info.get("machine"), info.get("implementation")) != ("linux", "x86_64", "CPython") or not info.get("cuda"):
        raise RuntimeError("Prebuilt SageAttention wheel chỉ hỗ trợ Linux x86_64, CPython và PyTorch CUDA")
    tag = info["python"]
    cuda = str(info["cuda"]).replace(".", "")
    return f"sageattention-2.2.0+cu{cuda}.torch{info['torch']}.sm{info['sm']}-{tag}-{tag}-linux_x86_64.whl"


def _sage_skip_marker(filename: str) -> Path:
    cache_root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "aigc-cleaner"
    safe_key = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)
    return cache_root / f"sage_unavailable_{safe_key}.flag"


def _sageattention_kernel_ready(staging: Path | None = None) -> bool:
    command = [sys.executable, "-c", SAGE_KERNEL_CHECK]
    env = None
    if staging is not None:
        command.append(str(staging))
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(staging), env.get("PYTHONPATH")]))
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0


def _find_sage_wheel(filename: str) -> tuple[str, str]:
    api = f"https://api.github.com/repos/{SAGE_WHEEL_REPO}/releases?per_page=30"
    request = Request(api, headers={"User-Agent": "gpu-cloud-runner-aigc-cleaner"})
    with urlopen(request, timeout=12) as response:
        releases = json.load(response)
    prefix = f"https://github.com/{SAGE_WHEEL_REPO}/releases/download/"
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        for asset in release.get("assets", []):
            if asset.get("name") != filename:
                continue
            url = asset.get("browser_download_url") or ""
            digest = asset.get("digest") or ""
            if url.startswith(prefix) and digest.startswith("sha256:") and len(digest) == 71:
                return url, digest.removeprefix("sha256:")
    raise RuntimeError(f"Không tìm thấy prebuilt wheel khớp cấu hình: {filename}")


def _install_local_wheel(wheel: Path, *, target: Path | None = None) -> None:
    if importlib.util.find_spec("pip") is not None:
        cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--no-index", "--no-deps"]
        if target is not None:
            cmd.extend(["--target", str(target)])
        else:
            cmd.append("--force-reinstall")
        cmd.append(str(wheel))
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return
    uv = shutil.which("uv")
    if uv:
        cmd = [uv, "pip", "install", "--python", sys.executable, "--no-deps"]
        if target is not None:
            cmd.extend(["--target", str(target)])
        else:
            cmd.append("--reinstall")
        cmd.append(str(wheel))
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        return
    raise RuntimeError("Không có pip hoặc uv để cài wheel SageAttention")


def ensure_sageattention_best_effort() -> bool:
    """Install and verify prebuilt SageAttention wheel if absent; never fail the job on fallback."""
    if importlib.util.find_spec("sageattention") is not None and _sageattention_kernel_ready():
        _log("      ✓ SageAttention đã sẵn sàng (dùng bản đang cài)")
        return True

    skip_marker: Path | None = None
    try:
        info = _probe_sage_environment()
        filename = _sage_wheel_filename(info)
        skip_marker = _sage_skip_marker(filename)
        if skip_marker.is_file():
            _log(f"      Bỏ qua SageAttention (đã ghi nhận chưa có wheel khớp {filename}, dùng SDPA/Flash)")
            return False

        _log(f"      Thử cài prebuilt SageAttention wheel ({filename}) để tăng tốc Wan 2.1...")
        _emit_progress(4, "Cài & kiểm tra SageAttention")
        url, sha256 = _find_sage_wheel(filename)
        with tempfile.TemporaryDirectory(prefix="wan-sage-wheel-") as temporary:
            wheel = Path(temporary) / filename
            staging = Path(temporary) / "probe"
            req = Request(url, headers={"User-Agent": "gpu-cloud-runner-aigc-cleaner"})
            with urlopen(req, timeout=90) as response:
                wheel.write_bytes(response.read())
            if hashlib.sha256(wheel.read_bytes()).hexdigest() != sha256:
                raise RuntimeError("SHA-256 của wheel SageAttention không khớp")
            _install_local_wheel(wheel, target=staging)
            if not _sageattention_kernel_ready(staging=staging):
                raise RuntimeError(f"Wheel không vượt qua kiểm tra kernel GPU: {filename}")
            _install_local_wheel(wheel)
            if not _sageattention_kernel_ready():
                raise RuntimeError(f"Kernel không chạy sau khi cài wheel: {filename}")
        _log(f"      ✓ Đã cài và kiểm tra SageAttention: {filename}")
        return True
    except Exception as exc:
        if skip_marker is not None:
            with suppress(OSError):
                skip_marker.parent.mkdir(parents=True, exist_ok=True)
                skip_marker.write_text(str(exc), encoding="utf-8")
        _log(f"      Bỏ qua SageAttention (dùng SDPA/Flash mặc định): {exc}")
        return False


def ensure_wan_dependencies() -> None:
    """Install or upgrade missing Wan 2.1 runtime packages into the active Python environment."""
    missing = [pkg for mod, pkg in WAN21_REQUIRED_MODULES if not _is_module_satisfied(mod, pkg)]
    if missing:
        _log(f"[1/4] Cài package còn thiếu cho Wan 2.1 ({len(missing)} gói): {', '.join(missing)}")
        _emit_progress(3, f"Cài package Wan 2.1 ({len(missing)} gói)")
        installed = False
        if shutil.which("uv"):
            try:
                subprocess.run(["uv", "pip", "install", "--python", sys.executable, *missing], check=True)
                installed = True
            except subprocess.CalledProcessError:
                _log("uv pip install gặp lỗi, fallback sang pip...")
        if not installed:
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", *missing], check=True)

    ensure_sageattention_best_effort()


def _cached_wan_snapshot_ready(snapshot_dir: Path, *, include_text_encoder: bool) -> bool:
    required_dirs = ("scheduler", "transformer", "vae")
    if include_text_encoder:
        required_dirs = (*required_dirs, "text_encoder", "tokenizer")
    if not (snapshot_dir / "model_index.json").is_file():
        return False
    return all((snapshot_dir / subdir).is_dir() and any((snapshot_dir / subdir).iterdir()) for subdir in required_dirs)


def download_wan_model(*, include_text_encoder: bool) -> Path:
    """Resolve local Wan 2.1 cache first, or download files in parallel using hf_transfer."""
    os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "1")
    from huggingface_hub import HfApi, hf_hub_download, snapshot_download

    allow_patterns = [
        "model_index.json",
        "scheduler/*",
        "transformer/*",
        "vae/*",
    ]
    if include_text_encoder:
        allow_patterns.extend(["text_encoder/*", "tokenizer/*"])

    t0 = time.monotonic()
    with suppress(Exception):
        cached = Path(
            snapshot_download(
                repo_id=WAN21_MODEL_ID,
                revision=WAN21_MODEL_REVISION,
                allow_patterns=allow_patterns,
                local_files_only=True,
            )
        )
        if _cached_wan_snapshot_ready(cached, include_text_encoder=include_text_encoder):
            _log(
                f"[2/4] Dùng cache local Wan 2.1 "
                f"({'đầy đủ' if include_text_encoder else 'không cần UMT5-XXL'}), bỏ qua tải mạng"
            )
            _emit_progress(15, "Đã có sẵn cache model Wan 2.1")
            return cached

    _log(
        f"[2/4] Tải song song Wan 2.1 ({WAN_DOWNLOAD_WORKERS} luồng, "
        f"{'bao gồm UMT5-XXL lần đầu' if include_text_encoder else 'bỏ qua UMT5-XXL vì đã có cache prompt'})..."
    )
    _emit_progress(5, "Kiểm tra & tải model Wan 2.1")
    api = HfApi()
    repo_files = api.list_repo_files(repo_id=WAN21_MODEL_ID, revision=WAN21_MODEL_REVISION)

    def _matches(path: str) -> bool:
        return any(
            path == pattern or (pattern.endswith("/*") and path.startswith(pattern[:-1]))
            for pattern in allow_patterns
        )

    targets = [f for f in repo_files if _matches(f)]
    if not targets:
        raise RuntimeError(f"Không tìm thấy file model trong {WAN21_MODEL_ID}")

    # Download largest files (transformer / text_encoder) first so smaller files finish alongside them.
    targets.sort(key=lambda p: (0 if p.startswith("transformer/") else 1 if p.startswith("text_encoder/") else 2, p))
    completed = 0
    fallback_lock = threading.Lock()

    def _fetch(filename: str) -> Path:
        try:
            return Path(hf_hub_download(repo_id=WAN21_MODEL_ID, revision=WAN21_MODEL_REVISION, filename=filename))
        except Exception:
            # Retry without hf_transfer if the host environment blocks fast Rust transport.
            with fallback_lock:
                os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
                with suppress(Exception):
                    import huggingface_hub.constants as hf_constants

                    hf_constants.HF_HUB_ENABLE_HF_TRANSFER = False
            return Path(hf_hub_download(repo_id=WAN21_MODEL_ID, revision=WAN21_MODEL_REVISION, filename=filename))

    with ThreadPoolExecutor(max_workers=WAN_DOWNLOAD_WORKERS) as pool:
        for _file_path in pool.map(_fetch, targets):
            completed += 1
            if completed == len(targets) or completed % 3 == 0:
                _log(f"      Model files: {completed}/{len(targets)}")
                _emit_progress(5 + 10.0 * completed / len(targets), f"Tải model Wan 2.1 ({completed}/{len(targets)})")

    snapshot_path = Path(
        snapshot_download(
            repo_id=WAN21_MODEL_ID,
            revision=WAN21_MODEL_REVISION,
            allow_patterns=allow_patterns,
            local_files_only=True,
        )
    )
    _log(f"      Tải & kiểm tra cache xong trong {time.monotonic() - t0:.1f}s")
    return snapshot_path


def _configure_attention_backend(pipe: Any) -> str:
    """Enable SageAttention or FlashAttention on the Wan transformer when installed and supported."""
    transformer = getattr(pipe, "transformer", None)
    setter = getattr(transformer, "set_attention_backend", None)
    if setter is None:
        return "sdpa"

    candidates = []
    if importlib.util.find_spec("sageattention") is not None:
        candidates.append("sage")
    if importlib.util.find_spec("flash_attn") is not None:
        candidates.append("flash")

    for backend in candidates:
        try:
            setter(backend)
            return backend
        except Exception:
            continue
    return "sdpa"


def load_wan_pipeline(*, vae_bf16: bool = True) -> tuple[Any, Any]:
    """Load Wan 2.1 transformer + VAE on CUDA BF16 and return (pipe, prompt_embeds)."""
    import gc

    import torch
    from diffusers.models.autoencoders.autoencoder_kl_wan import AutoencoderKLWan
    from diffusers.pipelines.wan.pipeline_wan_video2video import WanVideoToVideoPipeline
    from diffusers.schedulers.scheduling_unipc_multistep import UniPCMultistepScheduler

    if not torch.cuda.is_available():
        raise RuntimeError("Wan 2.1 yêu cầu GPU NVIDIA CUDA")
    if not torch.cuda.is_bf16_supported(including_emulation=False):
        raise RuntimeError("Wan 2.1 yêu cầu GPU hỗ trợ native BF16 (RTX 30xx / Ampere trở lên)")

    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.benchmark = True

    cache_path = _prompt_cache_path()
    has_prompt_cache = cache_path.is_file()
    model_dir = download_wan_model(include_text_encoder=not has_prompt_cache)

    total_vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
    t0 = time.monotonic()
    _log("[3/4] Nạp Wan 2.1 vào VRAM (TF32 + BF16)...")
    _emit_progress(16, "Nạp model Wan 2.1 vào VRAM")
    vae_dtype = torch.bfloat16 if vae_bf16 else torch.float32
    vae = AutoencoderKLWan.from_pretrained(
        str(model_dir),
        subfolder="vae",
        torch_dtype=vae_dtype,
        local_files_only=True,
    )
    if total_vram_gb < 30.0 and hasattr(vae, "enable_tiling"):
        vae.enable_tiling()

    prompt_embeds = None
    if has_prompt_cache:
        try:
            prompt_embeds = torch.load(cache_path, map_location="cpu", weights_only=True).to(
                device="cuda", dtype=torch.bfloat16
            )
        except Exception as exc:
            _log(f"      Cache prompt lỗi ({exc}), sẽ encode lại...")
            prompt_embeds = None

    if prompt_embeds is None:
        # Ensure text encoder weights are present if cache was unreadable.
        if not (model_dir / "text_encoder").exists():
            model_dir = download_wan_model(include_text_encoder=True)
        pipe = WanVideoToVideoPipeline.from_pretrained(
            str(model_dir),
            vae=vae,
            torch_dtype=torch.bfloat16,
            local_files_only=True,
        )
        encode_device = "cuda" if total_vram_gb >= 16.0 else "cpu"
        _log(f"      Encode & cache prompt embedding trên {encode_device.upper()} (chỉ chạy 1 lần đầu)...")
        pipe.text_encoder.to(encode_device)
        with torch.inference_mode():
            embeds, _ = pipe.encode_prompt(
                prompt=WAN21_PROMPT,
                device=torch.device(encode_device),
                num_videos_per_prompt=1,
                do_classifier_free_guidance=False,
            )
            cpu_embeds = embeds.detach().to("cpu", dtype=torch.bfloat16)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_cache = cache_path.with_suffix(".pt.tmp")
        torch.save(cpu_embeds, tmp_cache)
        tmp_cache.replace(cache_path)
        prompt_embeds = cpu_embeds.to(device="cuda", dtype=torch.bfloat16)
        pipe.text_encoder = None
        pipe.tokenizer = None
        gc.collect()
        torch.cuda.empty_cache()
    else:
        pipe = WanVideoToVideoPipeline.from_pretrained(
            str(model_dir),
            vae=vae,
            text_encoder=None,
            tokenizer=None,
            torch_dtype=torch.bfloat16,
            local_files_only=True,
        )

    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=WAN21_FLOW_SHIFT)
    attn_backend = _configure_attention_backend(pipe)
    pipe.to("cuda")
    pipe.set_progress_bar_config(disable=True)
    torch.cuda.empty_cache()
    _log(
        f"      Model sẵn sàng trên {torch.cuda.get_device_name(0)} "
        f"({total_vram_gb:.1f} GB VRAM, attn={attn_backend}) trong {time.monotonic() - t0:.1f}s"
    )
    _emit_progress(20, "Model sẵn sàng, bắt đầu xử lý video")
    return pipe, prompt_embeds


def _iter_decoded_rgb_frames(source: Path, work_w: int, work_h: int, target_fps: Fraction) -> Iterator[Any]:
    """Stream resized RGB24 frames from ffmpeg stdout without intermediate files."""
    import numpy as np

    vf = f"fps={_format_fps(target_fps)},scale={work_w}:{work_h}:flags=lanczos,setsar=1"
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-vf",
        vf,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    frame_bytes = work_w * work_h * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None
    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if not buf:
                break
            if len(buf) != frame_bytes:
                raise RuntimeError("FFmpeg trả thiếu dữ liệu frame khi giải mã video")
            yield np.frombuffer(buf, dtype=np.uint8).reshape((work_h, work_w, 3))
        rc = proc.wait()
        if rc != 0:
            err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
            raise RuntimeError(f"FFmpeg decode thất bại (exit {rc}): {err.strip()}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


@lru_cache(maxsize=1)
def _select_video_encoder() -> tuple[str, ...]:
    """Prefer NVENC on NVIDIA CUDA when available, otherwise fast libx264."""
    probe = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=64x64:d=0.1",
            "-c:v",
            "h264_nvenc",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
    )
    if probe.returncode == 0:
        return ("-c:v", "h264_nvenc", "-preset", "p5", "-cq", "18", "-pix_fmt", "yuv420p")
    return ("-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p")


def _build_video_hardening_filter(orig_w: int, orig_h: int) -> str:
    """Shift pixel grid off 8x8/16x16 alignment, restore edge crispness, and add subtle camera grain."""
    return (
        f"crop=iw-4:ih-4:2:2,scale={orig_w}:{orig_h}:flags=lanczos,setsar=1,"
        "unsharp=3:3:0.35:3:3:0.0,noise=alls=2:allf=t+u"
    )


def _build_audio_scrub_args(source_sample_rate: int | None = None) -> list[str]:
    """Re-encode audio with imperceptible 7ms offset, band-limit, and rate conversion to break audio watermarks."""
    target_sr = 44100 if source_sample_rate == 48000 else 48000
    return [
        "-af",
        f"adelay=7:all=1,highpass=f=30,lowpass=f=17500,aresample={target_sr}",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        str(target_sr),
    ]


def _start_mux_encoder(
    source: Path,
    staged_output: Path,
    *,
    work_w: int,
    work_h: int,
    orig_w: int,
    orig_h: int,
    fps: Fraction,
    has_audio: bool,
    audio_sample_rate: int | None = None,
) -> subprocess.Popen[bytes]:
    encoder_args = _select_video_encoder()
    cmd = [
        "ffmpeg",
        "-y",
        "-nostdin",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{work_w}x{work_h}",
        "-r",
        _format_fps(fps),
        "-i",
        "-",
        "-i",
        str(source),
        "-map",
        "0:v:0",
    ]
    if has_audio:
        cmd.extend(["-map", "1:a:0", *_build_audio_scrub_args(audio_sample_rate), "-shortest"])
    cmd.extend([
        "-vf",
        _build_video_hardening_filter(orig_w, orig_h),
        *encoder_args,
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-movflags",
        "+faststart",
        str(staged_output),
    ])
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def _format_duration(seconds: float) -> str:
    """Format seconds into compact human-readable duration (e.g. 42s, 3m15s)."""
    total_s = max(0, round(seconds))
    if total_s < 60:
        return f"{total_s}s"
    minutes, sec = divmod(total_s, 60)
    if minutes < 60:
        return f"{minutes}m{sec:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m"


def _estimate_chunk_and_total_eta(
    *,
    chunk_elapsed: float,
    done: int,
    total: int,
    first_step_elapsed: float | None,
    last_step_elapsed: float | None,
    chunk_durations: list[float],
    chunks_done: int,
    effective_total: int,
) -> tuple[float | None, float | None, float | None]:
    """Return (chunk_remaining_s, chunk_total_est_s, all_chunks_remaining_s)."""
    remaining_other_chunks = max(0, effective_total - chunks_done - 1)
    if chunk_durations:
        avg_chunk = sum(chunk_durations) / len(chunk_durations)
        chunk_total_est = max(avg_chunk, chunk_elapsed)
        chunk_rem = max(0.0, chunk_total_est - chunk_elapsed)
        all_rem = chunk_rem + remaining_other_chunks * avg_chunk
        return chunk_rem, chunk_total_est, all_rem

    if done <= 0 or last_step_elapsed is None:
        return None, None, None

    if done >= 2 and first_step_elapsed is not None:
        step_time = max(0.1, (last_step_elapsed - first_step_elapsed) / (done - 1))
        vae_decode_est = max(5.0, first_step_elapsed * 0.35)
        est_chunk_total = last_step_elapsed + step_time * max(0, total - done) + vae_decode_est
    else:
        est_chunk_total = (last_step_elapsed / done) * max(1, total) * 1.15

    chunk_total_est = max(chunk_elapsed, est_chunk_total)
    chunk_rem = max(0.0, chunk_total_est - chunk_elapsed)
    all_rem = chunk_rem + remaining_other_chunks * chunk_total_est
    return chunk_rem, chunk_total_est, all_rem


def _run_wan_chunk(
    pipe: Any,
    prompt_embeds: Any,
    frames_rgb: list[Any],
    *,
    work_w: int,
    work_h: int,
    steps: int,
    strength: float,
    seed: int,
    chunk_label: str,
    progress_state: dict[str, Any] | None = None,
    effective_total: int = 1,
    heartbeat_seconds: float = WAN_HEARTBEAT_SECONDS,
) -> Any:
    import numpy as np
    import torch

    video_u8 = np.stack(frames_rgb, axis=0)
    win_t = video_u8.shape[0]
    pad_t = (4 - ((win_t - 1) % 4)) % 4
    if pad_t:
        video_u8 = np.concatenate([video_u8, np.repeat(video_u8[-1:], pad_t, axis=0)], axis=0)

    # Transfer uint8 (4x smaller than float32) to GPU and normalize directly in BF16 on CUDA.
    # All uint8 integers 0..255 are exact in bfloat16 (8-bit significand), avoiding a float32 buffer.
    video_tensor = (
        torch.from_numpy(video_u8)
        .to(device="cuda")
        .permute(0, 3, 1, 2)
        .contiguous()
        .to(dtype=torch.bfloat16)
        .div_(255.0)
    )
    del video_u8

    chunk_start = time.monotonic()
    state = progress_state or {"chunk_durations": [], "chunks_done": 0}
    chunk_durations: list[float] = state["chunk_durations"]
    chunks_done = int(state["chunks_done"])
    step_lock = threading.Lock()
    step_tracker: dict[str, Any] = {
        "done": 0,
        "total": max(1, round(steps * strength)),
        "first_step_elapsed": None,
        "last_step_elapsed": None,
        "last_log_at": chunk_start,
    }
    stop_heartbeat = threading.Event()

    def _emit_step_progress(done: int, total: int, eta_all: float | None) -> None:
        chunk_frac = 0.85 * (done / max(1, total))
        overall = min(1.0, (chunks_done + chunk_frac) / max(1, effective_total))
        stage = f"{chunk_label} · Step {done}/{total}" if done > 0 else f"{chunk_label} · Encode VAE"
        _emit_progress(20 + 75 * overall, stage, eta_all)

    def _heartbeat_loop() -> None:
        while not stop_heartbeat.wait(heartbeat_seconds):
            now = time.monotonic()
            with step_lock:
                if now - step_tracker["last_log_at"] < heartbeat_seconds * 0.85:
                    continue
                done = int(step_tracker["done"])
                total = int(step_tracker["total"])
                first_s = step_tracker["first_step_elapsed"]
                last_s = step_tracker["last_step_elapsed"]
                step_tracker["last_log_at"] = now

            elapsed = now - chunk_start
            chunk_rem, chunk_total_est, all_rem = _estimate_chunk_and_total_eta(
                chunk_elapsed=elapsed,
                done=done,
                total=total,
                first_step_elapsed=first_s,
                last_step_elapsed=last_s,
                chunk_durations=chunk_durations,
                chunks_done=chunks_done,
                effective_total=effective_total,
            )
            if done == 0:
                if chunk_total_est is not None and all_rem is not None:
                    _log(
                        f"      {chunk_label} · Đang encode VAE / Step 1 ({_format_duration(elapsed)}) · "
                        f"Ước tính chunk ~{_format_duration(chunk_total_est)} · ETA tất cả ~{_format_duration(all_rem)}"
                    )
                else:
                    _log(f"      {chunk_label} · Đang encode VAE / chạy Step 1... ({_format_duration(elapsed)})")
            elif done < total:
                _log(
                    f"      {chunk_label} · Đang chạy Step {done + 1}/{total} ({_format_duration(elapsed)}) · "
                    f"ETA chunk ~{_format_duration(chunk_rem or 0)} · ETA tất cả ~{_format_duration(all_rem or 0)}"
                )
            else:
                _log(
                    f"      {chunk_label} · Đang decode VAE ({_format_duration(elapsed)}) · "
                    f"ETA chunk ~{_format_duration(chunk_rem or 0)} · ETA tất cả ~{_format_duration(all_rem or 0)}"
                )
            _emit_step_progress(done, total, all_rem)

    def _on_step(pipeline: Any, step_idx: int, _timestep: Any, _kwargs: dict[str, Any]) -> dict[str, Any]:
        total = max(1, int(getattr(pipeline, "num_timesteps", 1)))
        now = time.monotonic()
        elapsed = now - chunk_start
        done = step_idx + 1
        with step_lock:
            if step_tracker["first_step_elapsed"] is None:
                step_tracker["first_step_elapsed"] = elapsed
            step_tracker["done"] = done
            step_tracker["total"] = total
            step_tracker["last_step_elapsed"] = elapsed
            step_tracker["last_log_at"] = now
            first_s = step_tracker["first_step_elapsed"]

        chunk_rem, chunk_total_est, all_rem = _estimate_chunk_and_total_eta(
            chunk_elapsed=elapsed,
            done=done,
            total=total,
            first_step_elapsed=first_s,
            last_step_elapsed=elapsed,
            chunk_durations=chunk_durations,
            chunks_done=chunks_done,
            effective_total=effective_total,
        )
        pct = int(round(done * 100 / total))
        _log(
            f"      {chunk_label} · Step {done}/{total} ({pct}%) · {elapsed:.1f}s · "
            f"ETA chunk ~{_format_duration(chunk_rem or 0)} (tổng ~{_format_duration(chunk_total_est or elapsed)}) · "
            f"ETA tất cả ~{_format_duration(all_rem or 0)}"
        )
        if done >= total:
            _log(f"      {chunk_label} · Xong {total} steps trong {elapsed:.1f}s, đang decode VAE...")
        _emit_step_progress(done, total, all_rem)
        return {}

    heartbeat_thread = threading.Thread(target=_heartbeat_loop, daemon=True)
    heartbeat_thread.start()
    try:
        generator = torch.Generator(device="cuda").manual_seed(seed)
        with torch.inference_mode():
            out = pipe(
                video=video_tensor,
                height=work_h,
                width=work_w,
                num_inference_steps=steps,
                guidance_scale=1.0,
                strength=strength,
                prompt_embeds=prompt_embeds,
                generator=generator,
                output_type="pt",
                callback_on_step_end=_on_step,
                callback_on_step_end_tensor_inputs=[],
            ).frames[0]
    finally:
        stop_heartbeat.set()
        heartbeat_thread.join(timeout=2.0)
        del video_tensor

    if isinstance(out, torch.Tensor):
        tensor = out[:win_t]
        if tensor.ndim == 4 and tensor.shape[1] in (1, 3, 4) and tensor.shape[-1] not in (1, 3, 4):
            tensor = tensor.permute(0, 2, 3, 1)
        if tensor.dtype != torch.uint8:
            tensor = tensor.mul(255.0).round_().clamp_(0, 255).to(torch.uint8)
        return tensor.contiguous().cpu().numpy()

    arr = np.asarray(out)[:win_t]
    if arr.dtype != np.uint8:
        arr = np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)
    return arr


def _take_step_frames(frames_it: Iterator[Any], first: Any, count: int) -> tuple[list[Any], Any]:
    from itertools import islice

    batch = [first, *islice(frames_it, count - 1)]
    return batch, next(frames_it, None)


def clean_video_wan(
    source: Path,
    destination: Path,
    *,
    pipe: Any,
    prompt_embeds: Any,
    wan_steps: int,
    max_side: int,
    strength: float,
    seed: int,
    video_index: int = 1,
    total_videos: int = 1,
    progress_state: dict[str, Any] | None = None,
) -> None:
    """Clean one video with optimized Wan 2.1 chunking, decode prefetch, and streaming FFmpeg upscale."""
    from itertools import islice
    import numpy as np

    orig_w, orig_h, target_fps, has_audio, work_w, work_h, chunk_frames, est_chunks = estimate_video_chunks(
        source, max_side=max_side
    )
    overlap = WAN21_OVERLAP_FRAMES
    step = chunk_frames - overlap
    state = progress_state if progress_state is not None else {
        "chunk_durations": [],
        "chunks_done": 0,
        "total_chunks": est_chunks,
    }
    total_chunks = max(1, int(state["total_chunks"]))

    _log(
        f"[4/4] Xử lý {source.name} ({video_index}/{total_videos}): {orig_w}x{orig_h} → "
        f"Wan {work_w}x{work_h}@{float(target_fps):g}fps ({wan_steps} steps, "
        f"chunk={chunk_frames}, ~{est_chunks} chunk) → xuất {orig_w}x{orig_h}"
    )

    fade_in = (0.5 - 0.5 * np.cos(np.pi * np.arange(1, overlap + 1, dtype=np.float32) / (overlap + 1)))[
        :, None, None, None
    ]
    fade_out = 1.0 - fade_in

    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = destination.with_name(f".{destination.stem}.tmp{destination.suffix}")
    if staged.exists():
        staged.unlink()

    encoder = _start_mux_encoder(
        source,
        staged,
        work_w=work_w,
        work_h=work_h,
        orig_w=orig_w,
        orig_h=orig_h,
        fps=target_fps,
        has_audio=has_audio,
    )
    assert encoder.stdin is not None
    t_video = time.monotonic()
    frames_it = _iter_decoded_rgb_frames(source, work_w, work_h, target_fps)
    try:
        first_frame = next(frames_it, None)
        if first_frame is None:
            raise RuntimeError(f"Video không có frame nào: {source.name}")
        in_buf = [first_frame, *islice(frames_it, chunk_frames - 1)]
        peek = next(frames_it, None)
        out_tail: Any = None
        chunk_idx = 0
        written = 0

        with ThreadPoolExecutor(max_workers=1) as prefetch_pool:
            while True:
                prefetch_future = (
                    prefetch_pool.submit(_take_step_frames, frames_it, peek, step) if peek is not None else None
                )

                chunks_done = int(state["chunks_done"])
                chunk_durations: list[float] = state["chunk_durations"]
                effective_total = max(total_chunks, chunks_done + 1)
                chunk_label = f"Video {video_index}/{total_videos} · Chunk {chunk_idx + 1}/~{est_chunks}"
                avg_chunk = sum(chunk_durations) / len(chunk_durations) if chunk_durations else None
                initial_eta = avg_chunk * max(0, effective_total - chunks_done) if avg_chunk is not None else None
                _emit_progress(20 + 75 * (chunks_done / effective_total), f"{chunk_label} · Encode VAE", initial_eta)
                if avg_chunk is not None and initial_eta is not None:
                    _log(
                        f"   → Bắt đầu {chunk_label} ({len(in_buf)}f) · "
                        f"Ước tính chunk ~{_format_duration(avg_chunk)} · ETA tất cả ~{_format_duration(initial_eta)}..."
                    )
                else:
                    _log(
                        f"   → Bắt đầu {chunk_label} ({len(in_buf)}f) · "
                        f"Đang encode VAE & Step 1 (heartbeat mỗi {int(WAN_HEARTBEAT_SECONDS)}s)..."
                    )
                t_chunk = time.monotonic()

                curr = _run_wan_chunk(
                    pipe,
                    prompt_embeds,
                    in_buf,
                    work_w=work_w,
                    work_h=work_h,
                    steps=wan_steps,
                    strength=strength,
                    seed=seed + chunk_idx,
                    chunk_label=chunk_label,
                    progress_state=state,
                    effective_total=effective_total,
                )
                chunk_elapsed = time.monotonic() - t_chunk
                chunk_durations.append(chunk_elapsed)
                state["chunks_done"] = chunks_done + 1
                avg_s = sum(chunk_durations) / len(chunk_durations)
                rem_eta = max(0, effective_total - state["chunks_done"]) * avg_s
                _emit_progress(
                    20 + 75 * min(1.0, state["chunks_done"] / effective_total),
                    f"Xong {chunk_label}",
                    rem_eta,
                )
                _log(
                    f"   ✓ Xong {chunk_label} trong {chunk_elapsed:.1f}s · "
                    f"TB {_format_duration(avg_s)}/chunk · ETA tất cả còn ~{_format_duration(rem_eta)}"
                )

                if out_tail is not None and overlap > 0:
                    blend_len = min(overlap, len(curr), len(out_tail))
                    blended = (
                        out_tail[:blend_len].astype(np.float32) * fade_out[:blend_len]
                        + curr[:blend_len].astype(np.float32) * fade_in[:blend_len]
                    )
                    curr[:blend_len] = np.clip(np.rint(blended), 0, 255).astype(np.uint8)

                emit = curr if prefetch_future is None else curr[:step]
                encoder.stdin.write(emit.tobytes())
                written += len(emit)

                if prefetch_future is None:
                    break
                in_tail = in_buf[step:]
                out_tail = curr[step:].copy()
                del in_buf, curr
                next_frames, peek = prefetch_future.result()
                in_buf = [*in_tail, *next_frames]
                chunk_idx += 1

        encoder.stdin.close()
        rc = encoder.wait()
        if rc != 0:
            err = encoder.stderr.read().decode(errors="replace") if encoder.stderr else ""
            raise RuntimeError(f"FFmpeg encode thất bại (exit {rc}): {err.strip()}")
        staged.replace(destination)
        _log(f"Đã lưu ({written} frames, tổng {_format_duration(time.monotonic() - t_video)}): {destination.name}")
    except Exception:
        with suppress(Exception):
            encoder.kill()
            encoder.wait()
        if staged.exists():
            staged.unlink()
        raise
    finally:
        with suppress(Exception):
            frames_it.close()


def _postprocess_scrub_mp4(destination: Path, *, orig_w: int, orig_h: int, has_audio: bool) -> None:
    """Apply pixel-grid shift, camera grain, audio watermark scrub, and metadata wipe to a cleaned MP4."""
    staged = destination.with_name(f".{destination.stem}.scrub{destination.suffix}")
    if staged.exists():
        staged.unlink()
    cmd = [
        "ffmpeg",
        "-y",
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        str(destination),
        "-map",
        "0:v:0",
        "-vf",
        _build_video_hardening_filter(orig_w, orig_h),
        *_select_video_encoder(),
    ]
    if has_audio:
        cmd.extend(["-map", "0:a:0", *_build_audio_scrub_args(), "-shortest"])
    cmd.extend([
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-movflags",
        "+faststart",
        str(staged),
    ])
    try:
        subprocess.run(cmd, check=True)
        if staged.exists():
            staged.replace(destination)
    except Exception:
        if staged.exists():
            staged.unlink()
        raise


def clean_with_synthid(sources: list[Path], output_dir: Path, cleaned_dir: Path, *, is_standalone: bool) -> None:
    """Fallback 2D VAE SynthID runner using remove-ai-watermarks==0.75.0 plus audio/grid scrub."""
    cleaner = ensure_synthid_cleaner()
    for source in sources:
        relative = Path(source.name) if is_standalone else source.relative_to(output_dir)
        destination = cleaned_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        orig_w, orig_h, source_fps, has_audio = probe_video(source)
        _log(f"Đang xử lý synthid: {relative} ({float(source_fps):g} → {float(min(source_fps, MAX_FPS)):g} fps)")
        fps_options = ["--keep-fps"] if source_fps <= MAX_FPS else ["--fps", str(MAX_FPS)]
        device = ["--device", "cuda"] if is_standalone else []
        subprocess.run(
            [
                cleaner,
                "video",
                "invisible",
                str(source),
                "--profile",
                "synthid",
                "--long-side",
                "1920",
                *fps_options,
                *device,
                "-o",
                str(destination),
            ],
            check=True,
        )
        _postprocess_scrub_mp4(destination, orig_w=orig_w, orig_h=orig_h, has_audio=has_audio)
        _log(f"Đã lưu: {destination.relative_to(output_dir)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--inputs", nargs="+", type=Path)
    parser.add_argument("--profile", choices=("synthid", "wan21-synthid"), default="wan21-synthid")
    parser.add_argument("--wan-steps", type=int, default=WAN21_DEFAULT_STEPS)
    parser.add_argument("--wan-max-side", type=int, default=WAN21_DEFAULT_MAX_SIDE)
    parser.add_argument("--wan-strength", type=float, default=WAN21_STRENGTH)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    if args.wan_steps < 1:
        raise ValueError("--wan-steps phải >= 1")
    if args.wan_max_side < 0:
        raise ValueError("--wan-max-side phải >= 0")
    seed = args.seed if args.seed is not None else secrets.randbelow(2**31)

    output_dir = args.output_dir.resolve()
    cleaned_dir = output_dir / "aigc-cleaned"
    sources = args.inputs or sorted(
        path for path in output_dir.rglob("*")
        if path.is_file() and path.suffix.lower() == ".mp4" and cleaned_dir not in path.parents
    )
    if not sources:
        _log(f"Không tìm thấy MP4 trong {output_dir}; bỏ qua bước xoá watermark.")
        return 0

    cleaned_dir.mkdir(parents=True, exist_ok=True)
    if args.profile == "synthid":
        clean_with_synthid(sources, output_dir, cleaned_dir, is_standalone=bool(args.inputs))
        return 0

    ensure_wan_dependencies()
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    os.environ.setdefault("PYTORCH_ALLOC_CONF", "expandable_segments:True")
    total_chunks = sum(estimate_video_chunks(src, max_side=args.wan_max_side)[-1] for src in sources)
    progress_state: dict[str, Any] = {
        "chunk_durations": [],
        "chunks_done": 0,
        "total_chunks": max(1, total_chunks),
    }
    pipe, prompt_embeds = load_wan_pipeline(vae_bf16=True)
    try:
        for index, source in enumerate(sources, start=1):
            relative = Path(source.name) if args.inputs else source.relative_to(output_dir)
            destination = cleaned_dir / relative
            clean_video_wan(
                source,
                destination,
                pipe=pipe,
                prompt_embeds=prompt_embeds,
                wan_steps=args.wan_steps,
                max_side=args.wan_max_side,
                strength=args.wan_strength,
                seed=seed,
                video_index=index,
                total_videos=len(sources),
                progress_state=progress_state,
            )
        _emit_progress(95, "Hoàn tất render, chuẩn bị tải về local", 0)
    finally:
        del pipe, prompt_embeds
        with suppress(Exception):
            import torch

            torch.cuda.empty_cache()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        print(f"Lệnh xoá watermark thất bại (exit {error.returncode}).", file=sys.stderr)
        raise SystemExit(error.returncode or 1)
    except Exception as error:
        print(f"Lỗi bước xoá watermark AIGC: {error}", file=sys.stderr)
        raise SystemExit(1)
