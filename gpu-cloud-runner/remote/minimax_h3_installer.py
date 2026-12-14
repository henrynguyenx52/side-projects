#!/usr/bin/env python3
"""Install ComfyUI, PyTorch CUDA (if absent), SageAttention, and MiniMax H3 FL2VA models."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


HF_BASE = "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main"
TURBO_LORA_FL2V_NAME = "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
TURBO_LORA_FL2V_URL = f"https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/{TURBO_LORA_FL2V_NAME}"
TURBO_LORA_REF2V_NAME = "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"
TURBO_LORA_REF2V_URL = f"{HF_BASE}/loras/{TURBO_LORA_REF2V_NAME}"
TURBO_LORA_REF2V_8STEP_NAME = "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors"
TURBO_LORA_REF2V_8STEP_URL = f"https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/{TURBO_LORA_REF2V_8STEP_NAME}"
REALISM_LORA_NAME = "h3-realism-people-t2v-i2v-r2v.safetensors"
REALISM_LORA_URL = f"https://huggingface.co/fal/MiniMax-H3-Realism-People-LoRA/resolve/main/{REALISM_LORA_NAME}"
DMD_TURBO_LORA_REF2V_NAME = "minimax_h3_dmd_ref2va_8step_turbo_pruned.safetensors"
DMD_TURBO_LORA_REF2V_URL = f"https://huggingface.co/drbaph/MiniMax-H3-Turbo-Lora-ComfyUI/resolve/main/experimental/{DMD_TURBO_LORA_REF2V_NAME}"
CHARACTER_SWAP_LORA_NAME = "minimax_h3_character_swap_v1.1_ref2va_fro.safetensors"
CHARACTER_SWAP_LORA_URL = f"https://huggingface.co/Alissonerdx/Minimax-H3-ComfyUI/resolve/main/loras/{CHARACTER_SWAP_LORA_NAME}"
VIDEO_VAE_FP16_NAME = "minimax_h3_video_vae_fp16.safetensors"
VIDEO_VAE_FP16_URL = f"{HF_BASE}/vae/{VIDEO_VAE_FP16_NAME}"
CODECOPSD_REPO_URL = "https://github.com/Kiteretsu77/CodecOPSD.git"
CODECOPSD_COMMIT = "9a0e06b8d7b27ca5fa401c444006d5ace9d1fdad"
CODECOPSD_LORA_NAME = "codecopsd_minimax_h3_ref2va.safetensors"
CODECOPSD_LORA_URL = f"https://huggingface.co/HikariDawn/CodecOPSD-H3-Ref2VA/resolve/main/{CODECOPSD_LORA_NAME}"
PIKA_H3_FLEX_LORA_NAME = "pika_h3_flex_ref2va_comfy_bf16.safetensors"
PIKA_H3_FLEX_LORA_URL = f"https://huggingface.co/Pika-Labs/Pika-H3-Flex/resolve/main/comfy/loras/{PIKA_H3_FLEX_LORA_NAME}"
TAEH3_NAME = "taeh3.safetensors"
TAEH3_URL = f"https://github.com/madebyollin/taehv/raw/main/safetensors/{TAEH3_NAME}"
SOL_VIDEO_VAE_NAME = "minimax_h3_sol_vae_fp16.safetensors"
SOL_VIDEO_VAE_URL = f"{HF_BASE}/vae/{SOL_VIDEO_VAE_NAME}"
SINGULARITY_V13_REF2VA_NAME = "Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8.safetensors"
SINGULARITY_V13_REF2VA_URL = (
    f"https://huggingface.co/WarmBloodAban/Minimax-h3_Singularity/resolve/main/{SINGULARITY_V13_REF2VA_NAME}"
)
VALID_REF2VA_MODELS = ("base", "singularity_v1.3")
# Backward-compatible alias for existing callers/tests.
TURBO_LORA_NAME = TURBO_LORA_FL2V_NAME
TURBO_LORA_URL = TURBO_LORA_FL2V_URL

TEXT_ENCODER_NAME = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
AUDIO_VAE_NAME = "minimax_h3_audio_vae_fp32.safetensors"

PRECISION_PROFILES = {
    "int8": {
        "fl2va": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        "ref2va": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        "diffusion": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        "video_vae": "minimax_h3_video_vae_int8_convrot.safetensors",
    },
    "fp8": {
        "fl2va": "minimax_h3_fl2va_pruned_fp8_scaled.safetensors",
        "ref2va": "minimax_h3_ref2va_pruned_fp8_scaled.safetensors",
        "diffusion": "minimax_h3_fl2va_pruned_fp8_scaled.safetensors",
        "video_vae": "minimax_h3_video_vae_fp16.safetensors",
    },
}

VALID_TASKS = ("fl2va", "ref2va", "all")

SAGE_WHEEL_REPO = "pixeloven/SageAttention-Wheels"
DOWNLOAD_WORKERS = 8
ARIA2_CONNECTIONS = 16
ARIA2_MIN_SPLIT = "4M"
OUTPUT_RESERVE_BYTES = 2 * 2**30
PENDING_REQUIREMENTS = ".minimax-h3-requirements-pending"
DEFAULT_MODEL_CACHE_DIR = "/mnt/minimax-h3"

PYTHON_CANDIDATES = (
    "/venv/main/bin/python",
    "/opt/conda/bin/python",
    "/root/miniconda3/bin/python",
    "/root/anaconda3/bin/python",
    "/workspace/ComfyUI/venv/bin/python",
    "/usr/local/bin/python3",
    "/usr/bin/python3",
)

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


_PROGRESS_LOCK = threading.Lock()


def emit_progress(percent, stage, eta_seconds=None):
    payload = {"percent": max(0, min(100, int(round(percent)))), "stage": str(stage)}
    if eta_seconds is not None and eta_seconds >= 0:
        payload["eta_seconds"] = int(round(eta_seconds))
    with _PROGRESS_LOCK:
        print(f"@@PROGRESS {json.dumps(payload, ensure_ascii=False)}", flush=True)


def run(args, cwd=None, env=None):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(args, cwd=cwd, env=env, check=True)


@contextmanager
def record_stage(timings, name):
    started = time.monotonic()
    try:
        yield
    finally:
        seconds = round(time.monotonic() - started, 3)
        timings[name] = seconds
        print(f"Thời gian {name}: {seconds:.3f}s", flush=True)


def parse_cuda_tuple(cuda_version):
    if not cuda_version:
        return (0, 0)
    parts = []
    for token in str(cuda_version).split(".")[:2]:
        digits = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 2:
        parts.append(0)
    return tuple(parts)


def python_has_cuda_torch(python):
    try:
        result = subprocess.run(
            [python, "-c", "import torch; assert torch.cuda.is_available()"],
            capture_output=True, text=True, timeout=20,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def find_python_with_torch():
    seen = set()
    candidates = [sys.executable, *PYTHON_CANDIDATES]
    for cmd in ("python3", "python"):
        found = shutil.which(cmd)
        if found:
            candidates.append(found)
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if not path.exists():
            continue
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        seen.add(resolved)
        if python_has_cuda_torch(resolved):
            return resolved
    return None


def reexec_with_torch_python_if_available():
    if python_has_cuda_torch(sys.executable):
        return
    found = find_python_with_torch()
    if found and Path(found).resolve() != Path(sys.executable).resolve():
        print(f"Chuyển sang Python đã cài PyTorch CUDA: {found}", flush=True)
        os.execv(found, [found, *sys.argv])


def detect_driver_cuda():
    try:
        result = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"CUDA Version:\s*([0-9]+\.[0-9]+)", result.stdout or "")
    return match.group(1) if match else None


def select_torch_cuda_tag(driver_cuda):
    ver = parse_cuda_tuple(driver_cuda)
    if ver >= (13, 0):
        return "cu130"
    if ver >= (12, 8):
        return "cu128"
    if ver >= (12, 6):
        return "cu126"
    return "cu124"


def ensure_torch(python):
    if python_has_cuda_torch(python):
        return
    driver_cuda = detect_driver_cuda()
    if not driver_cuda:
        raise RuntimeError(
            "Không tìm thấy PyTorch CUDA trong Python và không đọc được `nvidia-smi`. "
            "Hãy kiểm tra driver GPU của instance."
        )
    cu_tag = select_torch_cuda_tag(driver_cuda)
    index_url = f"https://download.pytorch.org/whl/{cu_tag}"
    print(f"Chưa có PyTorch trong {python}; tự cài PyTorch CUDA ({cu_tag} · driver CUDA {driver_cuda})", flush=True)
    emit_progress(12, f"Cài đặt PyTorch CUDA ({cu_tag})")
    if shutil.which("uv"):
        run(["uv", "pip", "install", "--python", python, "torch", "torchvision", "torchaudio", "--index-url", index_url])
    else:
        run([python, "-m", "pip", "install", "torch", "torchvision", "torchaudio", "--index-url", index_url])
    if not python_has_cuda_torch(python):
        raise RuntimeError(f"Đã cài PyTorch ({cu_tag}) nhưng torch.cuda.is_available() vẫn là False")


def detect_system_ram_gib():
    """Return total host RAM in GiB, or 0.0 if unavailable."""
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return round(int(parts[1]) / (1024 ** 2), 2)
    if hasattr(os, "sysconf"):
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            phys_pages = os.sysconf("SC_PHYS_PAGES")
            if page_size > 0 and phys_pages > 0:
                return round((page_size * phys_pages) / (1024 ** 3), 2)
        except (ValueError, OSError):
            pass
    return 0.0


def detect_cuda_environment(python=sys.executable, *, probe_sage=False):
    probe = """
from contextlib import redirect_stdout
import json, sys, torch
props = torch.cuda.get_device_properties(0) if torch.cuda.is_available() else None
info = {
    "cuda": torch.version.cuda,
    "capability": list(torch.cuda.get_device_capability()) if props else [0, 0],
    "gpu_name": props.name if props else "",
    "vram_gib": round(props.total_memory / (1024 ** 3), 2) if props else 0.0,
}
if len(sys.argv) > 1:
    info["sageattention"] = False
    if info["capability"] >= [8, 0]:
        try:
            with redirect_stdout(sys.stderr):
                from sageattention import sageattn
            info["sageattention"] = callable(sageattn)
        except (ImportError, OSError, RuntimeError):
            pass
print(json.dumps(info))
"""
    command = [python, "-c", probe]
    if probe_sage:
        command.append("probe-sage")
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return json.loads(result.stdout)


def resolve_precision(requested, cuda_version=None):
    if requested in PRECISION_PROFILES:
        return requested
    if requested != "auto":
        raise ValueError(f"Precision không hợp lệ: {requested}")
    return "int8" if parse_cuda_tuple(cuda_version) >= (13, 0) else "fp8"


def resolve_ref2va_unet(precision="int8", ref2va_model="base"):
    if precision not in PRECISION_PROFILES:
        raise ValueError(f"Precision không hợp lệ: {precision}")
    if ref2va_model not in VALID_REF2VA_MODELS:
        raise ValueError(
            f"ref2va_model không hợp lệ: {ref2va_model} (hỗ trợ: {', '.join(VALID_REF2VA_MODELS)})"
        )
    if ref2va_model == "singularity_v1.3":
        return SINGULARITY_V13_REF2VA_NAME, SINGULARITY_V13_REF2VA_URL
    name = PRECISION_PROFILES[precision]["ref2va"]
    return name, f"{HF_BASE}/diffusion_models/{name}"


def build_model_specs(
    precision="int8",
    include_turbo=True,
    task="fl2va",
    include_realism=False,
    include_character_swap=False,
    turbo_steps=None,
    include_codecopsd=False,
    use_fp16_video_vae=False,
    ref2va_model="base",
):
    if precision not in PRECISION_PROFILES:
        raise ValueError(f"Precision không hợp lệ: {precision}")
    if task not in VALID_TASKS:
        raise ValueError(f"Task không hợp lệ: {task}")
    if ref2va_model not in VALID_REF2VA_MODELS:
        raise ValueError(
            f"ref2va_model không hợp lệ: {ref2va_model} (hỗ trợ: {', '.join(VALID_REF2VA_MODELS)})"
        )
    if include_codecopsd and task == "fl2va":
        raise ValueError("CodecOPSD Extra Accelerated chỉ hỗ trợ task ref2va hoặc all")
    profile = PRECISION_PROFILES[precision]
    selected_tasks = ("fl2va", "ref2va") if task == "all" else (task,)
    need_standard_video_vae = (
        (not include_codecopsd) or include_turbo or include_character_swap or use_fp16_video_vae or task == "all"
    )
    video_vae_name = (
        VIDEO_VAE_FP16_NAME
        if (use_fp16_video_vae or (include_character_swap and not include_turbo))
        else profile["video_vae"]
    )
    specs = {
        TEXT_ENCODER_NAME: ("text_encoders", f"{HF_BASE}/text_encoders/{TEXT_ENCODER_NAME}"),
        AUDIO_VAE_NAME: ("vae", f"{HF_BASE}/vae/{AUDIO_VAE_NAME}"),
    }
    if need_standard_video_vae:
        specs[video_vae_name] = ("vae", f"{HF_BASE}/vae/{video_vae_name}")
    for item in selected_tasks:
        if item == "ref2va":
            diffusion_name, diffusion_url = resolve_ref2va_unet(precision, ref2va_model)
            specs[diffusion_name] = ("diffusion_models", diffusion_url)
        else:
            diffusion_name = profile[item]
            specs[diffusion_name] = ("diffusion_models", f"{HF_BASE}/diffusion_models/{diffusion_name}")
        if include_turbo:
            if item == "fl2va":
                specs[TURBO_LORA_FL2V_NAME] = ("loras", TURBO_LORA_FL2V_URL)
            elif turbo_steps == 8:
                specs[TURBO_LORA_REF2V_8STEP_NAME] = ("loras", TURBO_LORA_REF2V_8STEP_URL)
            else:
                specs[TURBO_LORA_REF2V_NAME] = ("loras", TURBO_LORA_REF2V_URL)
    if include_realism:
        specs[REALISM_LORA_NAME] = ("loras", REALISM_LORA_URL)
    if include_character_swap:
        specs[VIDEO_VAE_FP16_NAME] = ("vae", VIDEO_VAE_FP16_URL)
        specs[DMD_TURBO_LORA_REF2V_NAME] = ("loras", DMD_TURBO_LORA_REF2V_URL)
        specs[CHARACTER_SWAP_LORA_NAME] = ("loras", CHARACTER_SWAP_LORA_URL)
    if include_codecopsd:
        specs[PIKA_H3_FLEX_LORA_NAME] = ("loras", PIKA_H3_FLEX_LORA_URL)
        specs[CODECOPSD_LORA_NAME] = ("loras", CODECOPSD_LORA_URL)
        if not use_fp16_video_vae:
            specs[TAEH3_NAME] = ("vae_approx", TAEH3_URL)
            specs[SOL_VIDEO_VAE_NAME] = ("vae", SOL_VIDEO_VAE_URL)
    return specs


def sageattention_ready(python, staging=None):
    command = [python, "-c", SAGE_KERNEL_CHECK]
    env = None
    if staging is not None:
        command.append(str(staging))
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(staging), env.get("PYTHONPATH")]))
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        print("Kiểm tra kernel SageAttention quá 60 giây", flush=True)
        return False
    if result.returncode != 0 and (staging is not None or "ModuleNotFoundError" not in result.stderr):
        print(result.stderr.strip() or f"SageAttention exit {result.returncode}", flush=True)
    return result.returncode == 0


def sage_wheel_name(python):
    probe = """
import json, platform, sys, torch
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
    result = subprocess.run([python, "-c", probe], check=True, capture_output=True, text=True, timeout=30)
    info = json.loads(result.stdout)
    print(f"Cấu hình tìm wheel SageAttention: {info}", flush=True)
    if (info["platform"], info["machine"], info["implementation"]) != ("linux", "x86_64", "CPython") or not info["cuda"]:
        raise RuntimeError("Nguồn wheel hiện yêu cầu Linux x86_64, CPython và PyTorch CUDA")
    tag = info["python"]
    cuda = info["cuda"].replace(".", "")
    return f"sageattention-2.2.0+cu{cuda}.torch{info['torch']}.sm{info['sm']}-{tag}-{tag}-linux_x86_64.whl"


def find_sage_wheel_from_releases_html(filename):
    with urlopen(f"https://github.com/{SAGE_WHEEL_REPO}/releases.atom", timeout=15) as response:
        atom = response.read().decode("utf-8", errors="replace")
    tags = re.findall(rf"/{re.escape(SAGE_WHEEL_REPO)}/releases/tag/([^\"<\s]+)", atom)
    for tag in dict.fromkeys(tags):
        assets_url = f"https://github.com/{SAGE_WHEEL_REPO}/releases/expanded_assets/{tag}"
        with urlopen(assets_url, timeout=15) as response:
            html = response.read().decode("utf-8", errors="replace")
        pattern = rf"/{re.escape(SAGE_WHEEL_REPO)}/releases/download/{re.escape(tag)}/{re.escape(filename)}"
        if re.search(pattern, html):
            return f"https://github.com/{SAGE_WHEEL_REPO}/releases/download/{tag}/{filename}", None
    raise RuntimeError(f"Không tìm thấy wheel đã phát hành đúng cấu hình: {filename}")


def find_sage_wheel(filename):
    api = f"https://api.github.com/repos/{SAGE_WHEEL_REPO}/releases?per_page=30"
    try:
        with urlopen(api, timeout=15) as response:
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
    except (HTTPError, URLError, json.JSONDecodeError) as error:
        print(f"GitHub API wheel lookup fallback sang Atom/HTML ({error})", flush=True)
        return find_sage_wheel_from_releases_html(filename)
    return find_sage_wheel_from_releases_html(filename)


def find_nvcc():
    nvcc = shutil.which("nvcc")
    if nvcc:
        return nvcc
    cuda_nvcc = Path("/usr/local/cuda/bin/nvcc")
    return str(cuda_nvcc) if cuda_nvcc.is_file() else None


def detect_cuda_capability(python=sys.executable):
    """Return CUDA compute capability as (major, minor), or None if unavailable."""
    try:
        info = detect_cuda_environment(python)
    except (OSError, subprocess.SubprocessError, ValueError, json.JSONDecodeError):
        return None
    cap = info.get("capability") or []
    if len(cap) >= 2 and cap[0]:
        return (int(cap[0]), int(cap[1]))
    return None


def install_sageattention(python):
    if sageattention_ready(python):
        print("SageAttention đã vượt qua kiểm tra kernel GPU; dùng bản đang cài", flush=True)
        return True

    cap = detect_cuda_capability(python)
    if cap is not None and cap < (8, 0):
        print(
            f"GPU compute capability {cap[0]}.{cap[1]} < 8.0 (không hỗ trợ SageAttention 2); "
            "bỏ qua cài/build và dùng PyTorch SDPA mặc định.",
            flush=True,
        )
        return False

    try:
        filename = sage_wheel_name(python)
        url, sha256 = find_sage_wheel(filename)
        with tempfile.TemporaryDirectory(prefix="h3-sage-wheel-") as temporary:
            wheel = Path(temporary) / filename
            staging = Path(temporary) / "probe"
            run(["curl", "--fail", "--location", "--connect-timeout", "10",
                 "--max-time", "90", "--output", str(wheel), url])
            if sha256 is not None and hashlib.sha256(wheel.read_bytes()).hexdigest() != sha256:
                raise RuntimeError("SHA-256 của wheel không khớp metadata phát hành")
            pip = [python, "-m", "pip", "install", "--no-index", "--no-deps"]
            run([*pip, "--target", str(staging), str(wheel)])
            if not sageattention_ready(python, staging=staging):
                raise RuntimeError(f"Wheel không vượt qua kiểm tra kernel GPU: {filename}")
            run([*pip, "--force-reinstall", str(wheel)])
            if not sageattention_ready(python):
                raise RuntimeError(f"Kernel không chạy sau khi cài wheel: {filename}")
        print(f"Đã cài và kiểm tra SageAttention từ wheel: {filename}", flush=True)
        return True
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as error:
        print(f"Không cài được wheel SageAttention dựng sẵn ({error})", flush=True)

    nvcc = find_nvcc()
    if nvcc:
        print(f"Thử build SageAttention 2.x từ GitHub source với {nvcc}...", flush=True)
        try:
            cap = detect_cuda_environment(python).get("capability", [8, 6])
            arch = f"{cap[0]}.{cap[1]}" if len(cap) >= 2 and cap[0] else "8.6"
            env = os.environ.copy()
            env["CUDA_HOME"] = str(Path(nvcc).resolve().parent.parent)
            env["TORCH_CUDA_ARCH_LIST"] = arch
            env["MAX_JOBS"] = str(min(8, os.cpu_count() or 4))
            # PyTorch 2.10+ ATen/c10 headers use C++20 concepts (`requires`), overriding setup.py's -std=c++17.
            env["CXX_APPEND_FLAGS"] = f"{env.get('CXX_APPEND_FLAGS', '')} -std=c++20".strip()
            env["NVCC_APPEND_FLAGS"] = f"{env.get('NVCC_APPEND_FLAGS', '')} -std=c++20".strip()
            build_deps = ["packaging", "setuptools", "wheel", "ninja"]
            if shutil.which("uv"):
                run(["uv", "pip", "install", "--python", python, *build_deps])
            else:
                run([python, "-m", "pip", "install", *build_deps])
            run([python, "-m", "pip", "install", "--no-build-isolation", "git+https://github.com/thu-ml/SageAttention.git"], env=env)
            if sageattention_ready(python):
                print(f"Đã build & kiểm tra SageAttention thành công (arch {arch})", flush=True)
                return True
        except (OSError, subprocess.SubprocessError) as build_error:
            print(f"Build SageAttention thất bại ({build_error})", flush=True)

    print("Cảnh báo: Chưa cài được SageAttention; sẽ chạy ComfyUI với PyTorch SDPA mặc định.", flush=True)
    return False


def ensure_system_tools():
    missing = [tool for tool in ("ffmpeg", "aria2c") if not shutil.which(tool)]
    if not missing:
        return
    if shutil.which("apt-get") and os.geteuid() == 0:
        print(f"Cài nhanh công cụ hệ thống: {', '.join(missing)}", flush=True)
        try:
            run(["apt-get", "update"])
            run(["apt-get", "install", "-y", *(("ffmpeg" if t == "ffmpeg" else "aria2") for t in missing)])
        except subprocess.SubprocessError as error:
            if not shutil.which("ffmpeg"):
                raise RuntimeError(f"Không cài được ffmpeg: {error}") from error
            print(f"Không cài được aria2c ({error}); sẽ dùng curl fallback", flush=True)
        return
    if not shutil.which("ffmpeg"):
        raise RuntimeError("Không tìm thấy ffmpeg; hãy dùng GPU image có ffmpeg hoặc quyền root để cài")


def install_requirements(python, directory):
    requirements = directory / "requirements.txt"
    if not requirements.is_file():
        return
    if shutil.which("uv"):
        run(["uv", "pip", "install", "--python", python, "-r", str(requirements)])
    else:
        run([python, "-m", "pip", "install", "-r", str(requirements)])


def minimax_nodes_present(comfyui):
    return (comfyui / "comfy_extras" / "nodes_minimax_h3.py").is_file()


def sparse_attention_nodes_present(comfyui):
    return (comfyui / "comfy_extras" / "nodes_sparse_attention.py").is_file()


def sync_comfyui_repository(comfyui, require_sparse_attention=False):
    pending = comfyui / PENDING_REQUIREMENTS
    if not (comfyui / "main.py").is_file():
        run(["git", "clone", "--depth", "1", "https://github.com/Comfy-Org/ComfyUI.git", str(comfyui)])
        pending.touch()
    elif not minimax_nodes_present(comfyui) or (require_sparse_attention and not sparse_attention_nodes_present(comfyui)):
        print("ComfyUI hiện có chưa đủ node MiniMax H3 / Sol-Attn; đang cập nhật lên bản mới nhất", flush=True)
        run(["git", "fetch", "--depth", "1", "origin", "master"], cwd=comfyui)
        run(["git", "reset", "--hard", "FETCH_HEAD"], cwd=comfyui)
        pending.touch()


def ensure_comfyui_requirements(comfyui, require_sparse_attention=False):
    pending = comfyui / PENDING_REQUIREMENTS
    if pending.is_file():
        install_requirements(sys.executable, comfyui)
        pending.unlink()
    if not minimax_nodes_present(comfyui):
        raise RuntimeError(f"ComfyUI tại {comfyui} vẫn thiếu comfy_extras/nodes_minimax_h3.py sau khi cập nhật")
    if require_sparse_attention and not sparse_attention_nodes_present(comfyui):
        raise RuntimeError(
            f"ComfyUI tại {comfyui} vẫn thiếu comfy_extras/nodes_sparse_attention.py (yêu cầu ComfyUI >= v0.44.0)"
        )


def ensure_comfyui_repository(comfyui, require_sparse_attention=False):
    sync_comfyui_repository(comfyui, require_sparse_attention=require_sparse_attention)
    ensure_comfyui_requirements(comfyui, require_sparse_attention=require_sparse_attention)


def codecopsd_deps_ready(python=sys.executable):
    try:
        result = subprocess.run(
            [python, "-c", "import codecopsd_codec, imageio_ffmpeg, yaml"],
            capture_output=True, text=True, timeout=15,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_codecopsd_custom_node(comfyui, python=sys.executable):
    """Install ComfyUI-CodecOPSD at a pinned commit and its Python dependencies idempotently."""
    node_dir = comfyui / "custom_nodes" / "ComfyUI-CodecOPSD"
    commit_marker = node_dir / ".codecopsd-installed-commit"
    deps_marker = node_dir / ".codecopsd-deps-commit"
    installed_commit = commit_marker.read_text(encoding="utf-8").strip() if commit_marker.is_file() else ""
    node_files_ok = (node_dir / "nodes.py").is_file() and (node_dir / "requirements.txt").is_file()
    if not (node_files_ok and installed_commit == CODECOPSD_COMMIT):
        emit_progress(16, f"Cài ComfyUI-CodecOPSD ({CODECOPSD_COMMIT[:8]})")
        node_dir.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="h3-codecopsd-") as temporary:
            repo_dir = Path(temporary) / "CodecOPSD"
            run(["git", "init", str(repo_dir)])
            run(["git", "-C", str(repo_dir), "remote", "add", "origin", CODECOPSD_REPO_URL])
            try:
                run(["git", "-C", str(repo_dir), "fetch", "--depth", "1", "origin", CODECOPSD_COMMIT])
                run(["git", "-C", str(repo_dir), "checkout", "-f", "FETCH_HEAD"])
            except subprocess.SubprocessError:
                run(["git", "-C", str(repo_dir), "fetch", "--depth", "1", "origin", "main"])
                run(["git", "-C", str(repo_dir), "checkout", "-f", CODECOPSD_COMMIT])
            source_comfy = repo_dir / "comfyui"
            if not (source_comfy / "nodes.py").is_file():
                raise RuntimeError(f"CodecOPSD commit {CODECOPSD_COMMIT} không chứa comfyui/nodes.py")
            stage_dir = node_dir.parent / f".ComfyUI-CodecOPSD-stage-{os.getpid()}"
            shutil.rmtree(stage_dir, ignore_errors=True)
            shutil.copytree(source_comfy, stage_dir)
            (stage_dir / ".codecopsd-installed-commit").write_text(f"{CODECOPSD_COMMIT}\n", encoding="utf-8")
            shutil.rmtree(node_dir, ignore_errors=True)
            stage_dir.rename(node_dir)
    deps_commit = deps_marker.read_text(encoding="utf-8").strip() if deps_marker.is_file() else ""
    if deps_commit != CODECOPSD_COMMIT or not codecopsd_deps_ready(python):
        emit_progress(18, "Cài dependency cho ComfyUI-CodecOPSD (codecopsd-codec)")
        install_requirements(python, node_dir)
        if not codecopsd_deps_ready(python):
            raise RuntimeError("Đã cài requirements của ComfyUI-CodecOPSD nhưng thiếu codecopsd_codec / imageio_ffmpeg / yaml")
        deps_marker.write_text(f"{CODECOPSD_COMMIT}\n", encoding="utf-8")
    return node_dir


def environment_ready(comfyui, require_sparse_attention=False):
    return (
        (comfyui / "main.py").is_file()
        and minimax_nodes_present(comfyui)
        and (not require_sparse_attention or sparse_attention_nodes_present(comfyui))
        and not (comfyui / PENDING_REQUIREMENTS).exists()
        and bool(shutil.which("ffmpeg"))
    )


def ensure_environment(comfyui, timings=None):
    if timings is None:
        timings = {}
    comfyui.parent.mkdir(parents=True, exist_ok=True)
    with (comfyui.parent / f".{comfyui.name}-minimax-h3-setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with record_stage(timings, "pytorch"):
            ensure_torch(sys.executable)
        emit_progress(15, "Kiểm tra SageAttention & GPU")
        with record_stage(timings, "sageattention"):
            sage_ok = install_sageattention(sys.executable)
        emit_progress(18, "Kiểm tra ComfyUI & aria2c/ffmpeg")
        with record_stage(timings, "dependencies"):
            if not (environment_ready(comfyui) and shutil.which("aria2c")):
                ensure_system_tools()
                ensure_comfyui_repository(comfyui)
        if sage_ok:
            with record_stage(timings, "sageattention_recheck"):
                sage_ok = sageattention_ready(sys.executable)
                if not sage_ok:
                    print("Cảnh báo: SageAttention không còn chạy sau khi cài ComfyUI; tắt --use-sage-attention.", flush=True)
        return sage_ok


def model_cached(destination):
    return (
        destination.is_file()
        and destination.stat().st_size > 1024 * 1024
        and not destination.with_name(f"{destination.name}.part").exists()
        and not destination.with_name(f"{destination.name}.part.aria2").exists()
    )


def resolve_model_cache_dir(cache_dir=None):
    """Return an existing directory for persistent model caching, or None."""
    raw = cache_dir if cache_dir is not None else (os.environ.get("MINIMAX_H3_MODEL_CACHE") or DEFAULT_MODEL_CACHE_DIR)
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_dir() else None


def _find_cached_model_in_cache(cache_dir, directory, name):
    candidates = (
        cache_dir / directory / name,
        cache_dir / "models" / directory / name,
        cache_dir / "ComfyUI" / "models" / directory / name,
        cache_dir / name,
    )
    for candidate in candidates:
        if model_cached(candidate):
            return candidate
    return None


def _link_model(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        try:
            if destination.resolve(strict=False) == source.resolve(strict=False):
                return
        except OSError:
            pass
        destination.unlink()
    elif destination.exists():
        return
    destination.symlink_to(source)


def resolve_model_locations(comfyui, directory, name, cache_dir=None):
    """Resolve (download_target, comfy_destination, already_cached) for a model file."""
    comfy_dest = comfyui / "models" / directory / name
    if model_cached(comfy_dest):
        if comfy_dest.is_symlink():
            return comfy_dest.resolve(), comfy_dest, True
        return comfy_dest, comfy_dest, True
    if cache_dir is not None and cache_dir.is_dir():
        existing = _find_cached_model_in_cache(cache_dir, directory, name)
        if existing is not None:
            _link_model(existing, comfy_dest)
            return existing, comfy_dest, True
        if os.access(cache_dir, os.W_OK):
            return cache_dir / directory / name, comfy_dest, False
    return comfy_dest, comfy_dest, False


def model_remote_size(url):
    result = subprocess.run(
        ["curl", "-fsSIL", "--connect-timeout", "5", "--max-time", "15", url],
        check=True, capture_output=True, text=True,
    )
    for block in reversed(result.stdout.strip().split("\n\n")):
        headers = dict(
            (key.lower(), value.strip())
            for key, _, value in (line.partition(":") for line in block.splitlines())
            if value
        )
        if headers.get("x-linked-size", "").isdigit():
            return int(headers["x-linked-size"])
    final = result.stdout.strip().split("\n\n")[-1]
    for line in final.splitlines():
        key, _, value = line.partition(":")
        if key.lower() == "content-length" and value.strip().isdigit():
            return int(value)
    raise ValueError("Nguồn tải không trả dung lượng model")


def check_model_disk_space(comfyui, models, output_dir, cache_dir=None):
    required = {}
    active_cache = resolve_model_cache_dir(cache_dir)

    def add(directory, size):
        directory.mkdir(parents=True, exist_ok=True)
        device = directory.stat().st_dev
        first_path, total = required.get(device, (directory, 0))
        required[device] = (first_path, total + size)

    add(comfyui / "output", OUTPUT_RESERVE_BYTES)
    if output_dir.stat().st_dev != (comfyui / "output").stat().st_dev:
        add(output_dir, OUTPUT_RESERVE_BYTES)

    missing = []
    for name, (directory, url) in models.items():
        target, _comfy_dest, cached = resolve_model_locations(comfyui, directory, name, cache_dir=active_cache)
        if not cached:
            missing.append((target, url))

    def bytes_remaining(item):
        destination, url = item
        try:
            size = model_remote_size(url)
            if size <= 1024 * 1024:
                raise ValueError(f"Dung lượng nguồn bất thường: {size} byte")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise RuntimeError(f"Không xác định được dung lượng model {destination.name}: {error}") from error
        partial = destination.with_name(f"{destination.name}.part")
        partial_bytes = 0 if partial.with_suffix(".part.aria2").is_file() else (partial.stat().st_size if partial.is_file() else 0)
        return destination.parent, max(0, size - partial_bytes)

    with ThreadPoolExecutor(max_workers=max(1, min(len(missing), DOWNLOAD_WORKERS))) as pool:
        total_missing_bytes = 0
        for directory, remaining in pool.map(bytes_remaining, missing):
            add(directory, remaining)
            total_missing_bytes += remaining

    for path, needed in required.values():
        free = shutil.disk_usage(path).free
        print(f"Disk {path}: còn {free / 2**30:.2f} GiB, cần {needed / 2**30:.2f} GiB", flush=True)
        if free < needed:
            raise RuntimeError(
                f"Không đủ dung lượng tại {path}: còn {free / 2**30:.2f} GiB, "
                f"cần {needed / 2**30:.2f} GiB. Hãy tăng disk trên instance."
            )
    return total_missing_bytes


def parse_huggingface_url(url):
    match = re.match(r"^https?://huggingface\.co/([^/]+/[^/]+)/resolve/([^/]+)/(.+?)(?:\?.*)?$", str(url or ""))
    if not match:
        return None
    return match.group(1), match.group(2), match.group(3)


def hf_xet_available():
    return (
        importlib.util.find_spec("huggingface_hub") is not None
        and importlib.util.find_spec("hf_xet") is not None
    )


def download_with_hf_xet(repo_id, revision, filename, destination, python=sys.executable):
    stage_dir = destination.parent / f".hf-stage-{destination.name}"
    shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    script = (
        "from pathlib import Path\n"
        "import sys\n"
        "from huggingface_hub import hf_hub_download\n"
        "repo_id, revision, filename, stage_dir = sys.argv[1:5]\n"
        "downloaded = hf_hub_download(repo_id=repo_id, filename=filename, revision=revision, local_dir=stage_dir)\n"
        "print(Path(downloaded).resolve(), flush=True)\n"
    )
    env = os.environ.copy()
    env["HF_XET_HIGH_PERFORMANCE"] = "1"
    env["HF_HUB_DISABLE_XET"] = "0"
    env["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    try:
        print(f"+ hf_xet (HF_XET_HIGH_PERFORMANCE=1) {repo_id}:{filename}", flush=True)
        result = subprocess.run(
            [python, "-c", script, repo_id, revision, filename, str(stage_dir)],
            env=env, check=True, capture_output=True, text=True,
        )
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if not lines:
            raise RuntimeError("hf_hub_download không trả đường dẫn file")
        downloaded = Path(lines[-1])
        if not downloaded.is_file() or downloaded.stat().st_size <= 1024 * 1024:
            raise RuntimeError(f"File tải bằng hf_xet không hợp lệ: {downloaded}")
        downloaded.replace(destination)
        return "downloaded"
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def build_download_command(url, partial, use_aria2):
    if use_aria2:
        return [
            "aria2c",
            "--continue=true",
            "--allow-overwrite=true",
            "--auto-file-renaming=false",
            "--file-allocation=none",
            f"--max-connection-per-server={ARIA2_CONNECTIONS}",
            f"--split={ARIA2_CONNECTIONS}",
            f"--min-split-size={ARIA2_MIN_SPLIT}",
            "--connect-timeout=10",
            "--timeout=20",
            "--lowest-speed-limit=64K",
            "--max-tries=12",
            "--retry-wait=2",
            "--console-log-level=warn",
            "--summary-interval=15",
            "--dir", str(partial.parent),
            "--out", partial.name,
            url,
        ]
    return [
        "curl", "--fail", "--location", "--retry", "8", "--retry-all-errors",
        "--connect-timeout", "10", "--speed-limit", "65536", "--speed-time", "25",
        "--continue-at", "-", "--output", str(partial), url,
    ]


def download_locked(url, destination):
    if model_cached(destination):
        print(f"Đã có, bỏ qua: {destination.name} ({destination.stat().st_size / 2**30:.2f} GiB)", flush=True)
        return "existing"
    partial = destination.with_name(f"{destination.name}.part")
    has_aria2_resume = partial.is_file() and partial.with_name(f"{partial.name}.aria2").is_file()
    hf_parts = parse_huggingface_url(url)
    if hf_parts and not has_aria2_resume and hf_xet_available():
        try:
            return download_with_hf_xet(*hf_parts, destination)
        except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as error:
            print(f"hf_xet lỗi cho {destination.name} ({error}); chuyển sang aria2c/curl", flush=True)

    use_aria2 = bool(shutil.which("aria2c"))
    if use_aria2:
        try:
            run(build_download_command(url, partial, use_aria2=True))
        except (OSError, subprocess.SubprocessError) as error:
            print(f"aria2c lỗi cho {destination.name} ({error}); chuyển sang curl", flush=True)
            control = partial.with_name(f"{partial.name}.aria2")
            control.unlink(missing_ok=True)
            partial.unlink(missing_ok=True)
            run(build_download_command(url, partial, use_aria2=False))
    else:
        run(build_download_command(url, partial, use_aria2=False))

    if partial.stat().st_size <= 1024 * 1024:
        raise RuntimeError(f"File tải về quá nhỏ: {partial}")
    partial.replace(destination)
    return "downloaded"


def download(url, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.with_name(f".{destination.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return download_locked(url, destination)


def _file_allocated_bytes(path):
    try:
        stat = path.stat()
    except OSError:
        return 0
    blocks = getattr(stat, "st_blocks", 0)
    if blocks > 0:
        return min(stat.st_size, blocks * 512)
    return stat.st_size


def _measure_pending_download_bytes(targets):
    total = 0
    for destination in targets:
        parent = destination.parent
        name = destination.name
        if destination.is_file():
            total += destination.stat().st_size
            continue
        partial = parent / f"{name}.part"
        if partial.is_file():
            total += _file_allocated_bytes(partial)
        stage_dir = parent / f".hf-stage-{name}"
        if stage_dir.is_dir():
            for child in stage_dir.rglob("*"):
                if child.is_file() and child.parent.name != ".locks":
                    total += _file_allocated_bytes(child)
    return total


def download_models(comfyui, models, expected_bytes=0, cache_dir=None):
    total = len(models)
    completed = 0
    active_cache = resolve_model_cache_dir(cache_dir)
    resolved = {
        name: resolve_model_locations(comfyui, directory, name, cache_dir=active_cache)
        for name, (directory, _url) in models.items()
    }
    pending_targets = [
        target for target, _comfy_dest, cached in resolved.values() if not cached
    ]
    stop_monitor = threading.Event()

    def monitor_progress():
        started = time.monotonic()
        last_bytes = _measure_pending_download_bytes(pending_targets)
        last_time = started
        while not stop_monitor.wait(5.0):
            now_time = time.monotonic()
            now_bytes = _measure_pending_download_bytes(pending_targets)
            dt = max(0.1, now_time - last_time)
            elapsed = max(0.1, now_time - started)
            inst_mb_s = max(0.0, (now_bytes - last_bytes) / dt / (1024 * 1024))
            avg_mb_s = max(0.0, now_bytes / elapsed / (1024 * 1024))
            last_bytes, last_time = now_bytes, now_time
            if expected_bytes > 0:
                ratio = min(0.99, now_bytes / expected_bytes)
                percent = 22 + round(ratio * 20)
                eta = int((expected_bytes - now_bytes) / (avg_mb_s * 1024 * 1024)) if avg_mb_s > 0.1 else None
                stage = (
                    f"Đang tải {now_bytes / 2**30:.1f}/{expected_bytes / 2**30:.1f} GiB "
                    f"· {inst_mb_s:.1f} MB/s"
                )
            else:
                percent = 22 + round(completed / max(total, 1) * 20)
                eta = None
                stage = f"Đang tải {now_bytes / 2**30:.1f} GiB · {inst_mb_s:.1f} MB/s"
            emit_progress(percent, stage, eta_seconds=eta)

    def priority(item):
        directory = item[1][0]
        if directory == "diffusion_models":
            return 0
        if directory == "text_encoders":
            return 1
        return 2

    def install_model(item):
        nonlocal completed
        name, (directory, url) = item
        target, comfy_dest, cached = resolved[name]
        if cached and target != comfy_dest:
            print(f"Đã có trên volume, dùng luôn: {target} ({target.stat().st_size / 2**30:.2f} GiB)", flush=True)
            state = "volume_cached"
        else:
            state = download(url, target)
            if target != comfy_dest:
                _link_model(target, comfy_dest)
        completed += 1
        emit_progress(22 + round(completed / max(total, 1) * 20), f"Model {completed}/{total}: {name}")
        return {
            "name": name,
            "directory": directory,
            "path": str(comfy_dest),
            "cache_path": str(target) if target != comfy_dest else None,
            "bytes": target.stat().st_size,
            "state": state,
            "url": url,
        }

    ordered = sorted(models.items(), key=priority)
    workers = max(1, min(total, DOWNLOAD_WORKERS))
    use_hf_xet = hf_xet_available()
    if use_hf_xet:
        downloader = f"hf_xet (HF_XET_HIGH_PERFORMANCE=1) + fallback aria2c x{ARIA2_CONNECTIONS}"
    elif shutil.which("aria2c"):
        downloader = f"aria2c x{ARIA2_CONNECTIONS}"
    else:
        downloader = "curl"
    if active_cache is not None:
        print(f"Cache model volume: {active_cache} (còn thiếu {len(pending_targets)}/{total} model)", flush=True)
    if pending_targets:
        print(f"Tải song song {len(pending_targets)} model MiniMax H3 ({workers} luồng · {downloader})", flush=True)
    monitor_thread = threading.Thread(target=monitor_progress, daemon=True) if pending_targets else None
    if monitor_thread is not None:
        monitor_thread.start()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(install_model, ordered))
        if active_cache is not None and any(item["state"] == "downloaded" for item in results) and shutil.which("sync"):
            subprocess.run(["sync", str(active_cache)], check=False)
        return results
    finally:
        stop_monitor.set()
        if monitor_thread is not None:
            monitor_thread.join(timeout=1.0)


def _prepare_runtime_and_repo(comfyui, timings, require_sparse_attention=False):
    """Run PyTorch check/install alongside system tools and ComfyUI git sync."""
    need_repo_or_tools = not (environment_ready(comfyui, require_sparse_attention=require_sparse_attention) and shutil.which("aria2c"))
    emit_progress(12, "Kiểm tra song song PyTorch, ComfyUI & aria2c/ffmpeg")
    if not need_repo_or_tools:
        with record_stage(timings, "pytorch"):
            ensure_torch(sys.executable)
        return

    def prepare_torch():
        with record_stage(timings, "pytorch"):
            ensure_torch(sys.executable)

    def prepare_tools_and_repo():
        with record_stage(timings, "dependencies_git"):
            with ThreadPoolExecutor(max_workers=2) as subpool:
                tools_future = subpool.submit(ensure_system_tools)
                git_future = subpool.submit(sync_comfyui_repository, comfyui, require_sparse_attention)
                tools_future.result()
                git_future.result()

    with ThreadPoolExecutor(max_workers=2) as pool:
        torch_future = pool.submit(prepare_torch)
        tools_future = pool.submit(prepare_tools_and_repo)
        torch_future.result()
        tools_future.result()


def _finish_python_and_sage(comfyui, timings, include_codecopsd=False, require_sparse_attention=False):
    need_sparse = bool(include_codecopsd or require_sparse_attention)
    with record_stage(timings, "dependencies_pip"):
        ensure_comfyui_requirements(comfyui, require_sparse_attention=need_sparse)
        if include_codecopsd:
            ensure_codecopsd_custom_node(comfyui, sys.executable)
    emit_progress(18, "Cài & kiểm tra SageAttention song song lúc tải model")
    with record_stage(timings, "sageattention"):
        return install_sageattention(sys.executable)


def use_installed_setup(comfyui, precision, model_options, require_sparse_attention=False):
    hint = 'Tắt “Chạy thẳng (bỏ qua setup)” rồi chạy lại.'
    emit_progress(43, "Dùng setup MiniMax H3 có sẵn")
    include_codecopsd = model_options["include_codecopsd"]
    need_sparse = bool(include_codecopsd or require_sparse_attention)
    if not environment_ready(comfyui, require_sparse_attention=need_sparse) or not shutil.which("ffprobe"):
        raise RuntimeError(f"ComfyUI tại {comfyui} hoặc ffmpeg/ffprobe chưa sẵn sàng. {hint}")
    codecopsd_node = comfyui / "custom_nodes" / "ComfyUI-CodecOPSD" / "nodes.py"
    if include_codecopsd and not codecopsd_node.is_file():
        raise RuntimeError(f"Thiếu node ComfyUI-CodecOPSD tại {codecopsd_node}. {hint}")

    try:
        cuda_info = detect_cuda_environment(sys.executable, probe_sage=True)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise RuntimeError(f"Không đọc được PyTorch CUDA từ {sys.executable}. {hint}") from error
    if not cuda_info["gpu_name"]:
        raise RuntimeError(f"PyTorch trong {sys.executable} chưa thấy GPU CUDA. {hint}")

    resolved_precision = resolve_precision(precision, cuda_info["cuda"])
    models = build_model_specs(resolved_precision, **model_options)
    results = []
    missing = []
    for name, (directory, url) in models.items():
        model = comfyui / "models" / directory / name
        if not model_cached(model):
            missing.append(f"{directory}/{name}")
            continue
        results.append({
            "name": name,
            "directory": directory,
            "path": str(model),
            "cache_path": str(model.resolve()) if model.is_symlink() else None,
            "bytes": model.stat().st_size,
            "state": "cached",
            "url": url,
        })
    if missing:
        raise RuntimeError(f"Thiếu model đã cài cho preset này trong {comfyui / 'models'}: {', '.join(missing)}. {hint}")

    return {
        "task": model_options["task"],
        "precision": resolved_precision,
        "cuda_info": cuda_info,
        "sageattention": cuda_info["sageattention"],
        "models": results,
    }


def install_all(
    comfyui,
    output_dir,
    *,
    precision="auto",
    include_turbo=True,
    include_realism=False,
    include_character_swap=False,
    turbo_steps=None,
    include_codecopsd=False,
    use_fp16_video_vae=False,
    require_sparse_attention=False,
    ref2va_model="base",
    task="fl2va",
    timings=None,
    skip_setup=False,
):
    model_options = dict(
        include_turbo=include_turbo,
        task=task,
        include_realism=include_realism,
        include_character_swap=include_character_swap,
        turbo_steps=turbo_steps,
        include_codecopsd=include_codecopsd,
        use_fp16_video_vae=use_fp16_video_vae,
        ref2va_model=ref2va_model,
    )
    need_sparse = bool(include_codecopsd or require_sparse_attention)
    if skip_setup:
        return use_installed_setup(comfyui, precision, model_options, require_sparse_attention=need_sparse)
    if timings is None:
        timings = {}
    reexec_with_torch_python_if_available()
    comfyui.parent.mkdir(parents=True, exist_ok=True)
    with (comfyui.parent / f".{comfyui.name}-minimax-h3-setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _prepare_runtime_and_repo(comfyui, timings, require_sparse_attention=need_sparse)
        cuda_info = detect_cuda_environment(sys.executable)
        resolved_precision = resolve_precision(precision, cuda_info.get("cuda"))
        models = build_model_specs(resolved_precision, **model_options)
        print(
            f"GPU: {cuda_info.get('gpu_name')} ({cuda_info.get('vram_gib')} GiB VRAM) · "
            f"CUDA {cuda_info.get('cuda')} · Task: {task} · Precision: {resolved_precision} · "
            f"Chạy song song ComfyUI/SageAttention + tải {len(models)} model",
            flush=True,
        )
        emit_progress(20, f"Kiểm tra ổ đĩa trước khi cài ComfyUI/SageAttention + tải {len(models)} model")
        with record_stage(timings, "disk_check"):
            missing_bytes = check_model_disk_space(comfyui, models, output_dir) or 0

        def run_download_track():
            with record_stage(timings, "model_download"):
                if missing_bytes > 0:
                    return download_models(comfyui, models, expected_bytes=missing_bytes)
                return download_models(comfyui, models)

        with ThreadPoolExecutor(max_workers=2) as pool:
            python_future = pool.submit(_finish_python_and_sage, comfyui, timings, include_codecopsd, need_sparse)
            download_future = pool.submit(run_download_track)
            sage_ok = python_future.result()
            results = download_future.result()

    return {
        "task": task,
        "precision": resolved_precision,
        "cuda_info": cuda_info,
        "sageattention": sage_ok,
        "models": results,
    }


def parse_args():
    parser = argparse.ArgumentParser(description="MiniMax H3 FL2VA / Ref2VA Installer")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--task", choices=list(VALID_TASKS), default="fl2va")
    parser.add_argument("--precision", choices=["auto", "int8", "fp8"], default="auto")
    parser.add_argument("--no-turbo", action="store_true")
    parser.add_argument("--realism", action="store_true")
    parser.add_argument("--character-swap", action="store_true")
    parser.add_argument("--codecopsd", action="store_true")
    return parser.parse_args()


def main():
    reexec_with_torch_python_if_available()
    args = parse_args()
    comfyui = Path(args.comfyui).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    timings = {}
    summary = install_all(
        comfyui,
        output_dir,
        precision=args.precision,
        include_turbo=not args.no_turbo,
        include_realism=args.realism,
        include_character_swap=args.character_swap,
        include_codecopsd=args.codecopsd,
        task=args.task,
        timings=timings,
    )
    report = {
        "comfyui": str(comfyui),
        "python": sys.executable,
        "task": summary["task"],
        "precision": summary["precision"],
        "sageattention": summary["sageattention"],
        "cuda_info": summary["cuda_info"],
        "models": summary["models"],
        "timings_seconds": timings,
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    report_path = output_dir / "install-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    emit_progress(100, f"Cài đặt MiniMax H3 ({summary['task']}) hoàn tất", eta_seconds=0)
    print(f"Hoàn tất cài MiniMax H3 ({summary['task']} · {summary['precision']}): {len(summary['models'])} model", flush=True)
    print(f"Báo cáo: {report_path}", flush=True)


if __name__ == "__main__":
    main()
