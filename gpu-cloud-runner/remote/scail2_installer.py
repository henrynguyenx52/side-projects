#!/usr/bin/env python3
"""Install the exact ComfyUI dependencies referenced by the SCAIL2 v4.6 workflow."""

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


MODEL_SPECS = {
    "sam3.1_multiplex_fp16.safetensors": (
        "checkpoints",
        "https://huggingface.co/Comfy-Org/sam3.1/resolve/main/checkpoints/sam3.1_multiplex_fp16.safetensors",
    ),
    "umt5_xxl_fp8_e4m3fn_scaled.safetensors": (
        "text_encoders",
        "https://huggingface.co/Comfy-Org/Wan-2.1/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    ),
    "clip_vision_vit_h.safetensors": (
        "clip_vision",
        "https://huggingface.co/lllyasviel/misc/resolve/main/clip_vision_vit_h.safetensors",
    ),
    "wan2.1_14B_SCAIL_2_fp8_scaled.safetensors": (
        "diffusion_models",
        "https://huggingface.co/Comfy-Org/SCAIL-2/resolve/main/diffusion_models/wan2.1_14B_SCAIL_2_fp8_scaled.safetensors",
    ),
    "wan2.1_SCAIL_2_DPO_lora_bf16.safetensors": (
        "loras",
        "https://huggingface.co/Comfy-Org/SCAIL-2/resolve/main/loras/wan2.1_SCAIL_2_DPO_lora_bf16.safetensors",
    ),
    "lightx2v_I2V_14B_480p_cfg_step_distill_rank256_bf16.safetensors": (
        "loras",
        "https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank256_bf16.safetensors",
    ),
    "wan_2.1_vae.safetensors": (
        "vae",
        "https://huggingface.co/Comfy-Org/Wan-2.1/resolve/main/split_files/vae/wan_2.1_vae.safetensors",
    ),
}

# The authored workflow points at the high-memory FP16 checkpoint. Cloud jobs
# intentionally install the official scaled FP8 variant instead: it leaves
# enough system RAM for the final VAE decode on 24 GiB GPUs / 48 GiB runners.
MODEL_REPLACEMENTS = {
    "wan2.1_14B_SCAIL_2_fp16.safetensors": "wan2.1_14B_SCAIL_2_fp8_scaled.safetensors",
}

SAGE_WHEEL_REPO = "pixeloven/SageAttention-Wheels"
DOWNLOAD_WORKERS = 8
HF_XET_WORKERS = 4
ARIA2_CONNECTIONS = 16
ARIA2_MIN_SPLIT = "4M"
OUTPUT_RESERVE_BYTES = 2 * 2**30
PENDING_REQUIREMENTS = ".scail2-requirements-pending"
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

MODEL_NODE_TYPES = {
    "CheckpointLoaderSimple",
    "CLIPLoader",
    "CLIPVisionLoader",
    "DiffusionModelLoaderKJ",
    "LoraLoaderModelOnly",
    "VAELoader",
}

CUSTOM_NODES = {
    "ComfyUI-SCAIL2-Easy": "https://github.com/jieg9341-lab/ComfyUI-SCAIL2-Easy.git",
    "ComfyUI-KJNodes": "https://github.com/kijai/ComfyUI-KJNodes.git",
    "ComfyUI-VideoHelperSuite": "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git",
    "ComfyUI_essentials": "https://github.com/cubiq/ComfyUI_essentials.git",
    "ComfyLiterals": "https://github.com/M1kep/ComfyLiterals.git",
}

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


def uv_executable(python=sys.executable):
    if python:
        beside_python = Path(python).resolve().parent / "uv"
        if beside_python.is_file():
            return str(beside_python)
    return shutil.which("uv")


def pip_install(python, *args, env=None):
    uv = uv_executable(python)
    if uv:
        run([uv, "pip", "install", "--python", python, *args], env=env)
    else:
        run([python, "-m", "pip", "install", *args], env=env)


def _parse_cuda_tuple(cuda_version):
    if not cuda_version:
        return (0, 0)
    parts = []
    for token in str(cuda_version).split(".")[:2]:
        digits = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 2:
        parts.append(0)
    return tuple(parts)


def detect_driver_cuda():
    try:
        result = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"CUDA Version:\s*([0-9]+\.[0-9]+)", result.stdout or "")
    return match.group(1) if match else None


def select_torch_cuda_tag(driver_cuda):
    ver = _parse_cuda_tuple(driver_cuda)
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
    pip_install(python, "torch", "torchvision", "torchaudio", "--index-url", index_url)
    if not python_has_cuda_torch(python):
        raise RuntimeError(f"Đã cài PyTorch ({cu_tag}) nhưng torch.cuda.is_available() vẫn là False")


def ensure_fast_install_tools(python):
    """Best-effort install of uv and hf_xet so parallel setup/download runs at full speed."""
    if not uv_executable(python):
        try:
            run([python, "-m", "pip", "install", "--quiet", "uv"])
        except (OSError, subprocess.SubprocessError) as error:
            print(f"Không cài được uv ({error}); dùng pip mặc định", flush=True)
    if not hf_xet_available():
        try:
            pip_install(python, "--quiet", "huggingface_hub>=0.32", "hf_xet")
            importlib.invalidate_caches()
        except (OSError, subprocess.SubprocessError) as error:
            print(f"Không cài được hf_xet ({error}); sẽ dùng aria2c/curl", flush=True)


def sync_repository(url, destination, *, missing):
    pending = destination / PENDING_REQUIREMENTS
    if not missing:
        return
    # `git clone` fails with exit 128 when destination already has subdirectories
    # (for example `custom_nodes/` created for parallel cloning or `models/`).
    has_existing_entries = destination.exists() and any(destination.iterdir())
    if not has_existing_entries:
        run(["git", "clone", "--depth", "1", url, str(destination)])
    else:
        run(["git", "init", str(destination)])
        remote_check = subprocess.run(
            ["git", "-C", str(destination), "remote", "get-url", "origin"],
            capture_output=True, text=True,
        )
        if remote_check.returncode == 0:
            run(["git", "-C", str(destination), "remote", "set-url", "origin", url])
        else:
            run(["git", "-C", str(destination), "remote", "add", "origin", url])
        run(["git", "-C", str(destination), "fetch", "--depth", "1", "origin", "HEAD"])
        run(["git", "-C", str(destination), "checkout", "-f", "FETCH_HEAD"])
    pending.touch()


def ensure_repository(url, destination, *, missing):
    sync_repository(url, destination, missing=missing)
    pending = destination / PENDING_REQUIREMENTS
    if pending.is_file():
        install_requirements(sys.executable, destination)
        pending.unlink()


def workflow_models(workflow_path):
    with workflow_path.open(encoding="utf-8") as handle:
        workflow = json.load(handle)
    names = set()
    for node in workflow.get("nodes", []):
        if node.get("type") not in MODEL_NODE_TYPES:
            continue
        values = node.get("widgets_values") or []
        if isinstance(values, list) and values and isinstance(values[0], str):
            names.add(Path(values[0]).name)
    known_workflow_names = set(MODEL_SPECS) | set(MODEL_REPLACEMENTS)
    unknown = sorted(names - known_workflow_names)
    if unknown:
        raise RuntimeError("Workflow có model chưa được ánh xạ URL: " + ", ".join(unknown))
    resolved_names = {MODEL_REPLACEMENTS.get(name, name) for name in names}
    if resolved_names != MODEL_SPECS.keys():
        missing = sorted(MODEL_SPECS.keys() - resolved_names)
        raise RuntimeError("Workflow không còn khớp manifest SCAIL2 v4.6; thiếu: " + ", ".join(missing))
    return sorted(resolved_names)


def download(url, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Coordinate FP8 and FP16 jobs that share the same models and .part files.
    with destination.with_name(f".{destination.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return download_locked(url, destination)


def model_cached(destination):
    return (
        destination.is_file()
        and destination.stat().st_size > 1024 * 1024
        and not destination.with_name(f"{destination.name}.part").exists()
        and not destination.with_name(f"{destination.name}.part.aria2").exists()
    )


def resolve_model_cache_dir(cache_dir=None):
    """Return an existing directory for persistent model caching (e.g. Modal Volume), or None."""
    if cache_dir is not None:
        raw = cache_dir
    else:
        raw = (
            os.environ.get("SCAIL2_MODEL_CACHE")
            or os.environ.get("MINIMAX_H3_MODEL_CACHE")
            or DEFAULT_MODEL_CACHE_DIR
        )
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_dir() else None


def _find_cached_model_in_cache(cache_dir, directory, name):
    candidates = (
        cache_dir / "scail2" / directory / name,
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
        # Resolver redirects can advertise the model size even when the CDN omits it.
        if headers.get("x-linked-size", "").isdigit():
            return int(headers["x-linked-size"])
    final = result.stdout.strip().split("\n\n")[-1]
    for line in final.splitlines():
        key, _, value = line.partition(":")
        if key.lower() == "content-length" and value.strip().isdigit():
            return int(value)
    raise ValueError("Nguồn tải không trả dung lượng model")


def check_model_disk_space(comfyui, models, output_dir, cache_dir=None):
    # Group by filesystem so model and output mounts are checked independently.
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
        target, _comfy_dest, cached = resolve_model_locations(
            comfyui, directory, name, cache_dir=active_cache
        )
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
        partial = destination.with_suffix(destination.suffix + ".part")
        if partial.with_suffix(".part.aria2").is_file():
            partial_bytes = _file_allocated_bytes(partial)
        elif partial.is_file():
            partial_bytes = partial.stat().st_size
        else:
            partial_bytes = min(size, _stage_allocated_bytes(destination))
        if partial_bytes > size:
            raise RuntimeError(f"File tải dở lớn hơn bản nguồn: {partial}")
        return destination.parent, max(0, size - partial_bytes)

    total_missing_bytes = 0
    with ThreadPoolExecutor(max_workers=max(1, min(len(missing), DOWNLOAD_WORKERS))) as pool:
        for directory, remaining in pool.map(bytes_remaining, missing):
            add(directory, remaining)
            total_missing_bytes += remaining

    for path, needed in required.values():
        free = shutil.disk_usage(path).free
        print(f"Disk {path}: còn {free / 2**30:.2f} GiB, cần {needed / 2**30:.2f} GiB (gồm dự phòng output nếu dùng chung ổ)", flush=True)
        if free < needed:
            raise RuntimeError(
                f"Không đủ dung lượng tại {path}: còn {free / 2**30:.2f} GiB, "
                f"cần {needed / 2**30:.2f} GiB. Hãy tăng disk trên instance."
            )
    return total_missing_bytes


@contextmanager
def record_stage(timings, name):
    started = time.monotonic()
    try:
        yield
    finally:
        seconds = round(time.monotonic() - started, 3)
        timings[name] = seconds
        print(f"Thời gian {name}: {seconds:.3f}s", flush=True)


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
    print(f"+ hf_xet (HF_XET_HIGH_PERFORMANCE=1) {repo_id}:{filename}", flush=True)
    result = subprocess.run(
        [python, "-c", script, repo_id, revision, filename, str(stage_dir)],
        env=env, check=True, capture_output=True, text=True,
    )
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise RuntimeError("hf_hub_download không trả đường dẫn file")
    downloaded = Path(lines[-1])
    if not downloaded.is_file() or downloaded.stat().st_size <= 1024 * 1024:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise RuntimeError(f"File tải bằng hf_xet không hợp lệ: {downloaded}")
    downloaded.replace(destination)
    shutil.rmtree(stage_dir, ignore_errors=True)
    return "downloaded"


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
    partial = destination.with_suffix(destination.suffix + ".part")
    has_aria2_resume = partial.is_file() and partial.with_name(f"{partial.name}.aria2").is_file()
    hf_parts = parse_huggingface_url(url)
    if hf_parts and not has_aria2_resume and hf_xet_available():
        try:
            return download_with_hf_xet(*hf_parts, destination)
        except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as error:
            print(f"hf_xet lỗi cho {destination.name} ({error}); chuyển sang aria2c/curl", flush=True)
            shutil.rmtree(destination.parent / f".hf-stage-{destination.name}", ignore_errors=True)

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


def _file_allocated_bytes(path):
    try:
        stat = path.stat()
    except OSError:
        return 0
    blocks = getattr(stat, "st_blocks", 0)
    if blocks > 0:
        return min(stat.st_size, blocks * 512)
    return stat.st_size


def _stage_allocated_bytes(destination):
    stage_dir = destination.parent / f".hf-stage-{destination.name}"
    if not stage_dir.is_dir():
        return 0
    total = 0
    for child in stage_dir.rglob("*"):
        if child.is_file() and child.parent.name != ".locks":
            total += _file_allocated_bytes(child)
    return total


def _measure_pending_download_bytes(pending_targets):
    total = 0
    for destination in pending_targets:
        if destination.is_file():
            total += destination.stat().st_size
            continue
        partial = destination.parent / f"{destination.name}.part"
        if partial.is_file():
            total += _file_allocated_bytes(partial)
        total += _stage_allocated_bytes(destination)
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
                percent = 22 + round(ratio * 68)
                eta = int((expected_bytes - now_bytes) / (avg_mb_s * 1024 * 1024)) if avg_mb_s > 0.1 else None
                stage = (
                    f"Đang tải SCAIL2 {now_bytes / 2**30:.1f}/{expected_bytes / 2**30:.1f} GiB "
                    f"· {inst_mb_s:.1f} MB/s"
                )
            else:
                percent = 22 + round(completed / max(total, 1) * 68)
                eta = None
                stage = f"Đang tải SCAIL2 {now_bytes / 2**30:.1f} GiB · {inst_mb_s:.1f} MB/s"
            emit_progress(percent, stage, eta_seconds=eta)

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
        with _PROGRESS_LOCK:
            completed += 1
            done_count = completed
        emit_progress(22 + round(done_count / max(total, 1) * 68), f"Model {done_count}/{total}: {name}")
        return {
            "name": name,
            "directory": directory,
            "path": str(comfy_dest),
            "cache_path": str(target) if target != comfy_dest else None,
            "bytes": target.stat().st_size,
            "state": state,
            "url": url,
        }

    # Start the main checkpoint immediately so smaller files can finish alongside it.
    ordered = sorted(models.items(), key=lambda item: item[1][0] != "diffusion_models")
    use_hf_xet = hf_xet_available()
    max_workers = HF_XET_WORKERS if use_hf_xet else DOWNLOAD_WORKERS
    workers = max(1, min(total, max_workers))
    if use_hf_xet:
        downloader = f"hf_xet (HF_XET_HIGH_PERFORMANCE=1) + fallback aria2c x{ARIA2_CONNECTIONS}"
    elif shutil.which("aria2c"):
        downloader = f"aria2c x{ARIA2_CONNECTIONS}"
    else:
        downloader = "curl"
    print(f"Tải song song {total} model SCAIL2 ({workers} file đồng thời · {downloader})", flush=True)
    monitor_thread = threading.Thread(target=monitor_progress, daemon=True) if pending_targets else None
    if monitor_thread is not None:
        monitor_thread.start()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(install_model, ordered))
    finally:
        stop_monitor.set()
        if monitor_thread is not None:
            monitor_thread.join(timeout=1.0)


def install_requirements(python, directory):
    requirements = directory / "requirements.txt"
    if requirements.is_file():
        constraints = [*_torch_constraint_lines(python), *PIP_COMPAT_CONSTRAINTS]
        with tempfile.NamedTemporaryFile("w", suffix="-torch-constraints.txt", encoding="utf-8") as handle:
            handle.write("\n".join(constraints) + "\n")
            handle.flush()
            pip_install(python, "-c", handle.name, "-r", str(requirements))


def comfy_executable():
    beside_python = Path(sys.executable).resolve().parent / "comfy"
    return str(beside_python) if beside_python.is_file() else shutil.which("comfy") or ""


def scail2_comfyui_ready(comfyui):
    nodes_scail = comfyui / "comfy_extras" / "nodes_scail.py"
    nodes_sam3 = comfyui / "comfy_extras" / "nodes_sam3.py"
    if not ((comfyui / "main.py").is_file() and nodes_scail.is_file() and nodes_sam3.is_file()):
        return False
    return "SCAIL2ColoredMask" in nodes_scail.read_text(encoding="utf-8", errors="replace")


def environment_files_ready(comfyui):
    repositories = [comfyui, *(comfyui / "custom_nodes" / name for name in CUSTOM_NODES)]
    return (
        scail2_comfyui_ready(comfyui)
        and all(
            repo.is_dir() and any(repo.iterdir()) and not (repo / PENDING_REQUIREMENTS).exists()
            for repo in repositories
        )
        and comfy_executable()
        and shutil.which("ffmpeg")
    )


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


def ensure_ffmpeg():
    ensure_system_tools()


def _clone_all_repositories(comfyui):
    custom_root = comfyui / "custom_nodes"
    custom_root.mkdir(parents=True, exist_ok=True)
    if (comfyui / "main.py").is_file() and not scail2_comfyui_ready(comfyui):
        print("ComfyUI hiện có chưa hỗ trợ SCAIL2 (thiếu SCAIL2ColoredMask); đang cập nhật lên bản mới nhất", flush=True)
    repos = [
        ("https://github.com/Comfy-Org/ComfyUI.git", comfyui, not scail2_comfyui_ready(comfyui)),
        *[
            (
                url,
                custom_root / name,
                not (custom_root / name).is_dir() or not any((custom_root / name).iterdir()),
            )
            for name, url in CUSTOM_NODES.items()
        ],
    ]
    missing_repos = [item for item in repos if item[2]]
    if not missing_repos:
        return
    with ThreadPoolExecutor(max_workers=min(len(missing_repos), 6)) as pool:
        list(pool.map(lambda item: sync_repository(item[0], item[1], missing=item[2]), missing_repos))


# NumPy 2.6 removed deprecated np.row_stack; Numba 0.63.0b1 lacked a numpy<2.6 cap
# and can be selected by uv when numpy 2.6.0 is resolved, crashing PyMatting on import.
PIP_COMPAT_CONSTRAINTS = (
    "numpy<2.6",
    "numba>=0.64",
)


def _torch_constraint_lines(python):
    probe = (
        "import importlib.metadata as m\n"
        "for pkg in ('torch', 'torchvision', 'torchaudio'):\n"
        "    try:\n"
        "        print(f'{pkg}=={m.version(pkg)}')\n"
        "    except m.PackageNotFoundError:\n"
        "        pass\n"
    )
    try:
        result = subprocess.run([python, "-c", probe], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _install_pending_python_packages(comfyui):
    repositories = [comfyui, *(comfyui / "custom_nodes" / name for name in CUSTOM_NODES)]
    pending_repos = [repo for repo in repositories if (repo / PENDING_REQUIREMENTS).is_file()]
    install_args = []
    if not comfy_executable():
        install_args.append("comfy-cli>=1.24,<2")
    for repo in pending_repos:
        req = repo / "requirements.txt"
        if req.is_file():
            install_args.extend(["-r", str(req)])
    if install_args:
        constraints = [*_torch_constraint_lines(sys.executable), *PIP_COMPAT_CONSTRAINTS]
        with tempfile.NamedTemporaryFile("w", suffix="-torch-constraints.txt", encoding="utf-8") as handle:
            handle.write("\n".join(constraints) + "\n")
            handle.flush()
            pip_install(sys.executable, "-c", handle.name, *install_args)
    for repo in pending_repos:
        (repo / PENDING_REQUIREMENTS).unlink(missing_ok=True)
    return bool(pending_repos)


def ensure_environment(comfyui, timings=None):
    if timings is None:
        timings = {}
    comfyui.parent.mkdir(parents=True, exist_ok=True)
    # Never install packages into the shared Python environment concurrently.
    with (comfyui.parent / f".{comfyui.name}-scail2-setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print("Kiểm tra SageAttention trước khi cài ComfyUI và tải model", flush=True)
        with record_stage(timings, "sageattention"):
            install_sageattention(sys.executable)
        with record_stage(timings, "dependencies"):
            if environment_files_ready(comfyui):
                return

            ensure_repository(
                "https://github.com/Comfy-Org/ComfyUI.git", comfyui,
                missing=not scail2_comfyui_ready(comfyui),
            )
            ensure_ffmpeg()
            if not comfy_executable():
                pip_install(sys.executable, "comfy-cli>=1.24,<2")

            custom_root = comfyui / "custom_nodes"
            custom_root.mkdir(parents=True, exist_ok=True)
            for name, url in CUSTOM_NODES.items():
                destination = custom_root / name
                ensure_repository(url, destination, missing=not destination.is_dir())
        # Installing requirements can replace PyTorch or another kernel dependency.
        with record_stage(timings, "sageattention_recheck"):
            if not sageattention_ready(sys.executable):
                raise RuntimeError(
                    "Dừng setup: kernel SageAttention không còn chạy sau khi cài dependencies. "
                    "Hãy chọn instance khác."
                )


def install_models(comfyui, models, output_dir, timings):
    reexec_with_torch_python_if_available()
    comfyui.parent.mkdir(parents=True, exist_ok=True)
    with (comfyui.parent / f".{comfyui.name}-scail2-setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        emit_progress(10, "Kiểm tra song song công cụ, uv/hf_xet & clone ComfyUI + 5 custom nodes")
        need_tools_or_repos = not (environment_files_ready(comfyui) and shutil.which("aria2c"))
        if need_tools_or_repos:
            def prepare_python_tools():
                ensure_torch(sys.executable)
                ensure_fast_install_tools(sys.executable)

            with record_stage(timings, "dependencies_git"):
                with ThreadPoolExecutor(max_workers=3) as pool:
                    tools_future = pool.submit(ensure_system_tools)
                    repos_future = pool.submit(_clone_all_repositories, comfyui)
                    py_tools_future = pool.submit(prepare_python_tools)
                    tools_future.result()
                    repos_future.result()
                    py_tools_future.result()

        emit_progress(16, f"Kiểm tra ổ đĩa trước khi cài SageAttention & tải {len(models)} model")
        with record_stage(timings, "disk_check"):
            missing_bytes = check_model_disk_space(comfyui, models, output_dir) or 0

        def run_python_and_sage():
            ran_deps = False
            if not environment_files_ready(comfyui):
                with record_stage(timings, "dependencies_pip"):
                    ran_deps = _install_pending_python_packages(comfyui)
            emit_progress(18, "Cài & kiểm tra SageAttention song song lúc tải model")
            with record_stage(timings, "sageattention"):
                install_sageattention(sys.executable)
            if ran_deps:
                with record_stage(timings, "sageattention_recheck"):
                    if not sageattention_ready(sys.executable):
                        raise RuntimeError(
                            "Dừng setup: kernel SageAttention không còn chạy sau khi cài dependencies. "
                            "Hãy chọn instance khác."
                        )

        def run_download_track():
            with record_stage(timings, "model_download"):
                if missing_bytes > 0:
                    return download_models(comfyui, models, expected_bytes=missing_bytes)
                return download_models(comfyui, models)

        with ThreadPoolExecutor(max_workers=2) as pool:
            python_future = pool.submit(run_python_and_sage)
            download_future = pool.submit(run_download_track)
            python_future.result()
            return download_future.result()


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


def install_sageattention(python):
    if sageattention_ready(python):
        print("SageAttention đã vượt qua kiểm tra kernel GPU; dùng bản đang cài", flush=True)
        return

    wheel_error = None
    try:
        filename = sage_wheel_name(python)
        url, sha256 = find_sage_wheel(filename)
        with tempfile.TemporaryDirectory(prefix="scail2-sage-wheel-") as temporary:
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
        return
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.strip(), flush=True)
        wheel_error = error
        print(f"Không cài được wheel SageAttention dựng sẵn ({error})", flush=True)

    nvcc = find_nvcc()
    if nvcc:
        print(f"Thử build SageAttention 2.x từ GitHub source với {nvcc}...", flush=True)
        try:
            probe_out = subprocess.run(
                [python, "-c", "import json, torch; print(json.dumps(list(torch.cuda.get_device_capability())))"],
                check=True, capture_output=True, text=True, timeout=20,
            ).stdout
            cap = json.loads(probe_out)
            arch = f"{cap[0]}.{cap[1]}" if len(cap) >= 2 and cap[0] else "8.6"
            env = os.environ.copy()
            env["CUDA_HOME"] = str(Path(nvcc).resolve().parent.parent)
            env["TORCH_CUDA_ARCH_LIST"] = arch
            env["MAX_JOBS"] = str(min(8, os.cpu_count() or 4))
            # PyTorch 2.10+ ATen/c10 headers use C++20 concepts (`requires`), overriding setup.py's -std=c++17.
            env["CXX_APPEND_FLAGS"] = f"{env.get('CXX_APPEND_FLAGS', '')} -std=c++20".strip()
            env["NVCC_APPEND_FLAGS"] = f"{env.get('NVCC_APPEND_FLAGS', '')} -std=c++20".strip()
            pip_install(python, "packaging", "setuptools", "wheel", "ninja")
            run([python, "-m", "pip", "install", "--no-build-isolation", "git+https://github.com/thu-ml/SageAttention.git"], env=env)
            if sageattention_ready(python):
                print(f"Đã build & kiểm tra SageAttention thành công (arch {arch})", flush=True)
                return
        except (OSError, ValueError, subprocess.SubprocessError) as build_error:
            wheel_error = build_error
            print(f"Build SageAttention thất bại ({build_error})", flush=True)

    raise RuntimeError(f"Dừng setup SageAttention. Hãy chọn instance khác. {wheel_error}") from wheel_error


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--output-dir", required=True)
    return parser.parse_args()


def main():
    reexec_with_torch_python_if_available()
    args = parse_args()
    comfyui = Path(args.comfyui).expanduser().resolve()
    workflow = Path(args.workflow).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    models = workflow_models(workflow)

    timings = {}
    results = install_models(comfyui, {name: MODEL_SPECS[name] for name in models}, output_dir, timings)

    report = {
        "workflow": workflow.name,
        "comfyui": str(comfyui),
        "python": sys.executable,
        "custom_nodes": list(CUSTOM_NODES),
        "models": results,
        "timings_seconds": timings,
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    report_path = output_dir / "install-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    emit_progress(100, f"Hoàn tất cài workflow {workflow.name}", eta_seconds=0)
    print(f"Hoàn tất cài workflow {workflow.name}: {len(results)} model", flush=True)
    print(f"Báo cáo: {report_path}", flush=True)


if __name__ == "__main__":
    main()
