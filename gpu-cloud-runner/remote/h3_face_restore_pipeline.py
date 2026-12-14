#!/usr/bin/env python3
"""Face restoration pipeline for MiniMax H3 / CodecOPSD videos (H3FaceTrackCrop + VOSR2 + H3FaceStitch)."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import minimax_h3_installer as installer
import minimax_h3_pipeline as h3

emit_progress = installer.emit_progress

H3_FACEREFINE_REPO_URL = "https://github.com/Carasibana/ComfyUI-H3-FaceRefine.git"
H3_FACEREFINE_COMMIT = "d8521d14fe0d721d80cd9417fff5a559cbc21aba"
VOSR2_REPO_URL = "https://github.com/ylchen333/ComfyUI-VOSR2.git"
VOSR2_COMMIT = "6a21810b3f4f1a0ffc477c55330db0ac03c671f0"

FACE_DETECTOR_NAME = "face_yolov8m.pt"
FACE_DETECTOR_URL = f"https://huggingface.co/Bingsu/adetailer/resolve/main/{FACE_DETECTOR_NAME}"
PERSON_DETECTOR_NAME = "person_yolov8m-seg.pt"
PERSON_DETECTOR_URL = f"https://huggingface.co/Bingsu/adetailer/resolve/main/{PERSON_DETECTOR_NAME}"

VOSR2_HF_REPO = "CSWRY/VOSR"
VOSR2_BUNDLE_NAME = "VOSR2"
VOSR2_DIT_FILES = ("VOSR2/args.json", "VOSR2/checkpoints/ema_model.safetensors")
VOSR2_VAE_FILES = ("Qwen-Image-vae-2d/config.json", "Qwen-Image-vae-2d/diffusion_pytorch_model.safetensors")
VOSR2_DINOV2_FILE = "torch_cache/checkpoints/dinov2_vitl14_pretrain.pth"
VOSR2_ESTIMATED_BYTES = int(7.5 * (1024 ** 3))

VALID_DTYPES = ("default", "fp16", "bf16")
VALID_COLOR_ALIGNMENTS = ("wavelet", "adain", "none")
VALID_PASTE_REGIONS = ("face_only", "face_ellipse", "full_crop")


def build_face_restore_model_specs(*, include_body_fallback=True):
    """Return large detector model specs compatible with installer.download_models (>1 MiB)."""
    specs = {
        FACE_DETECTOR_NAME: ("ultralytics/bbox", FACE_DETECTOR_URL),
    }
    if include_body_fallback:
        specs[PERSON_DETECTOR_NAME] = ("ultralytics/segm", PERSON_DETECTOR_URL)
    return specs


def probe_video_info(video_path):
    """Inspect video dimensions and audio stream presence with ffprobe."""
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height",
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
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return {"width": width, "height": height, "has_audio": has_audio}


def resolve_detector_choice(options, target_filename, *, fallback=None):
    """Pick the live ComfyUI dropdown entry matching target_filename (with or without subdir prefix)."""
    entries = [str(item) for item in (options or []) if item]
    normalized_target = target_filename.lower()
    for entry in entries:
        tail = entry.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if tail == normalized_target:
            return entry
    if fallback is not None:
        return fallback
    raise RuntimeError(
        f"ComfyUI không thấy model detector '{target_filename}' trong danh sách: {entries}"
    )


def fetch_face_track_crop_object_info(port):
    """Fetch live node schema for H3FaceTrackCrop from ComfyUI /object_info."""
    try:
        with urlopen(f"http://127.0.0.1:{port}/object_info/H3FaceTrackCrop", timeout=10) as response:
            return json.load(response)
    except (OSError, URLError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Không đọc được schema H3FaceTrackCrop từ ComfyUI: {error}") from error


def resolve_live_detectors(port, *, use_body_fallback=True):
    """Resolve live ComfyUI dropdown values for detector and fallback_detector."""
    info = fetch_face_track_crop_object_info(port)
    node_info = info.get("H3FaceTrackCrop") or {}
    inputs = node_info.get("input") or {}
    req_det = ((inputs.get("required") or {}).get("detector") or [[]])[0]
    opt_fb = ((inputs.get("optional") or {}).get("fallback_detector") or [[]])[0]
    detector = resolve_detector_choice(req_det, FACE_DETECTOR_NAME)
    fallback = (
        resolve_detector_choice(opt_fb, PERSON_DETECTOR_NAME, fallback="none")
        if use_body_fallback
        else "none"
    )
    return detector, fallback


def build_face_restore_api_prompt(
    *,
    video_name,
    output_prefix,
    detector=FACE_DETECTOR_NAME,
    fallback_detector="none",
    identity_image_name=None,
    confidence=0.35,
    crop_factor=2.5,
    crop_size=256,
    vosr2_upscale=2,
    vosr2_dtype="default",
    color_alignment="wavelet",
    tile_size=512,
    tile_overlap=32,
    vae_tile_size=512,
    vae_tile_overlap=32,
    paste_region="face_only",
    mask_dilation=16,
    feather=6,
    colour_match=1.0,
    blend=1.0,
    smooth_window=21,
    size_smooth_window=51,
    cut_detection="auto (pyscenedetect)",
    identity_track=True,
    seed=42,
    has_audio=True,
):
    """Build ComfyUI API graph: LoadVideo -> H3FaceTrackCrop (#163) -> VOSR2 (#188/#187) -> H3FaceStitch (#191)."""
    if vosr2_dtype not in VALID_DTYPES:
        raise ValueError(f"vosr2_dtype không hợp lệ: {vosr2_dtype}")
    if color_alignment not in VALID_COLOR_ALIGNMENTS:
        raise ValueError(f"color_alignment không hợp lệ: {color_alignment}")
    if paste_region not in VALID_PASTE_REGIONS:
        raise ValueError(f"paste_region không hợp lệ: {paste_region}")
    if int(crop_size) < 128 or int(crop_size) > 1344 or int(crop_size) % 32 != 0:
        raise ValueError(f"crop_size phải trong [128, 1344] và chia hết cho 32, nhận {crop_size}")
    if int(vosr2_upscale) < 1:
        raise ValueError(f"vosr2_upscale phải >= 1, nhận {vosr2_upscale}")
    if int(tile_size) <= 0:
        raise ValueError("tile_size phải > 0 (vd 512) để VOSR2 xử lý từng frame, tránh CUDA OOM trên batch video")
    if int(tile_overlap) >= int(tile_size):
        raise ValueError(f"tile_overlap ({tile_overlap}) phải nhỏ hơn tile_size ({tile_size})")
    if int(vae_tile_size) > 0 and int(vae_tile_overlap) >= int(vae_tile_size):
        raise ValueError(f"vae_tile_overlap ({vae_tile_overlap}) phải nhỏ hơn vae_tile_size ({vae_tile_size})")

    track_inputs = {
        "images": ["4", 0],
        "detector": detector,
        "confidence": float(confidence),
        "crop_factor": float(crop_factor),
        "canvas_width": int(crop_size),
        "canvas_height": int(crop_size),
        "canvas_mode": "manual",
        "smooth_window": int(smooth_window),
        "size_smooth_window": int(size_smooth_window),
        "smooth_method": "gaussian",
        "size_mode": "per_frame",
        "identity_track": bool(identity_track),
        "identity_threshold": 0.28,
        "select": "largest_face",
        "fallback_detector": fallback_detector,
        "fallback_head_frac": 0.5,
        "select_index": 0,
        "identity_model": "insightface",
        "cut_detection": cut_detection,
        "cut_threshold": 3.0,
        "absent_shots": "off",
    }

    graph = {
        "1": {
            "class_type": "LoadVideo",
            "inputs": {"file": video_name},
        },
        "4": {
            "class_type": "GetVideoComponents",
            "inputs": {"video": ["1", 0]},
        },
        "188": {
            "class_type": "VOSR2ModelLoader",
            "inputs": {
                "model": VOSR2_BUNDLE_NAME,
                "dtype": vosr2_dtype,
            },
        },
    }

    if identity_image_name:
        graph["5"] = {
            "class_type": "LoadImage",
            "inputs": {"image": identity_image_name},
        }
        track_inputs["identity_reference"] = ["5", 0]

    graph["163"] = {
        "class_type": "H3FaceTrackCrop",
        "inputs": track_inputs,
    }
    graph["187"] = {
        "class_type": "VOSR2Upscale",
        "inputs": {
            "model": ["188", 0],
            "image": ["163", 0],
            "upscale": int(vosr2_upscale),
            "seed": int(seed),
            "color_alignment": color_alignment,
            "tile_size": int(tile_size),
            "tile_overlap": int(tile_overlap),
            "vae_tile_size": int(vae_tile_size),
            "vae_tile_overlap": int(vae_tile_overlap),
        },
    }
    graph["191"] = {
        "class_type": "H3FaceStitch",
        "inputs": {
            "base_images": ["4", 0],
            "refined_crops": ["187", 0],
            "transform": ["163", 1],
            "paste_region": paste_region,
            "mask_dilation": int(mask_dilation),
            "feather": int(feather),
            "colour_match": float(colour_match),
            "blend": float(blend),
            "undetected_frames": "fade_out",
            "feather_scales_with_crop": False,
        },
    }

    create_video_inputs = {
        "images": ["191", 0],
        "fps": ["4", 2],
        "bit_depth": 8,
        "color_space": "sRGB",
        "chroma_subsampling": "none",
    }
    if has_audio:
        create_video_inputs["audio"] = ["4", 1]

    graph["16"] = {
        "class_type": "CreateVideo",
        "inputs": create_video_inputs,
    }
    graph["17"] = {
        "class_type": "SaveVideo",
        "inputs": {
            "video": ["16", 0],
            "filename_prefix": output_prefix,
            "format": "mp4",
            "codec": "h264",
        },
    }
    return graph


def _pip_install(python, packages):
    if shutil.which("uv"):
        installer.run(["uv", "pip", "install", "--python", python, *packages])
    else:
        installer.run([python, "-m", "pip", "install", *packages])


def _python_imports_ready(python, modules):
    try:
        result = subprocess.run(
            [python, "-c", f"import {', '.join(modules)}"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_git_custom_node(
    comfyui,
    folder_name,
    repo_url,
    commit,
    *,
    required_file,
    python=sys.executable,
    required_imports=(),
    extra_packages=(),
    install_deps=True,
):
    """Clone/checkout a ComfyUI custom node at a pinned commit and install its deps idempotently."""
    node_dir = comfyui / "custom_nodes" / folder_name
    commit_marker = node_dir / ".installed-commit"
    deps_marker = node_dir / ".deps-commit"
    installed_commit = commit_marker.read_text(encoding="utf-8").strip() if commit_marker.is_file() else ""
    files_ok = (node_dir / required_file).is_file()

    if not (files_ok and installed_commit == commit):
        node_dir.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"{folder_name}-") as temporary:
            repo_dir = Path(temporary) / folder_name
            installer.run(["git", "init", str(repo_dir)])
            installer.run(["git", "-C", str(repo_dir), "remote", "add", "origin", repo_url])
            try:
                installer.run(["git", "-C", str(repo_dir), "fetch", "--depth", "1", "origin", commit])
                installer.run(["git", "-C", str(repo_dir), "checkout", "-f", "FETCH_HEAD"])
            except subprocess.SubprocessError:
                installer.run(["git", "-C", str(repo_dir), "fetch", "--depth", "1", "origin", "main"])
                installer.run(["git", "-C", str(repo_dir), "checkout", "-f", commit])
            if not (repo_dir / required_file).is_file():
                raise RuntimeError(f"{folder_name} commit {commit} thiếu {required_file}")
            stage_dir = node_dir.parent / f".{folder_name}-stage-{os.getpid()}"
            shutil.rmtree(stage_dir, ignore_errors=True)
            shutil.copytree(repo_dir, stage_dir, ignore=shutil.ignore_patterns(".git"))
            (stage_dir / ".installed-commit").write_text(f"{commit}\n", encoding="utf-8")
            shutil.rmtree(node_dir, ignore_errors=True)
            stage_dir.rename(node_dir)

    deps_commit = deps_marker.read_text(encoding="utf-8").strip() if deps_marker.is_file() else ""
    imports_ok = not required_imports or _python_imports_ready(python, required_imports)
    if install_deps and (deps_commit != commit or not imports_ok):
        installer.install_requirements(python, node_dir)
        if extra_packages:
            _pip_install(python, extra_packages)
        if required_imports and not _python_imports_ready(python, required_imports):
            raise RuntimeError(f"Đã cài dependency cho {folder_name} nhưng thiếu module: {', '.join(required_imports)}")
        deps_marker.write_text(f"{commit}\n", encoding="utf-8")
    return node_dir


def ensure_h3_facerefine_deps(node_dir, python=sys.executable, *, require_insightface=False):
    """Install H3-FaceRefine core packages and resiliently handle insightface compilation."""
    core_packages = ["ultralytics", "scipy", "scenedetect>=0.7"]
    if not _python_imports_ready(python, ["ultralytics", "scipy", "scenedetect"]):
        _pip_install(python, core_packages)
    if not _python_imports_ready(python, ["ultralytics", "scipy", "scenedetect"]):
        raise RuntimeError("Đã cài dependency cho ComfyUI-H3-FaceRefine nhưng thiếu ultralytics/scipy/scenedetect")

    insightface_ok = _python_imports_ready(python, ["insightface"])
    if not insightface_ok:
        try:
            _pip_install(python, ["insightface"])
            insightface_ok = _python_imports_ready(python, ["insightface"])
        except (OSError, subprocess.SubprocessError) as first_err:
            if shutil.which("apt-get") and os.geteuid() == 0 and not shutil.which("g++"):
                try:
                    installer.run(["apt-get", "update"])
                    installer.run(["apt-get", "install", "-y", "g++"])
                    _pip_install(python, ["insightface"])
                    insightface_ok = _python_imports_ready(python, ["insightface"])
                except (OSError, subprocess.SubprocessError):
                    insightface_ok = False
            if not insightface_ok:
                if require_insightface:
                    raise RuntimeError(f"Không cài được insightface cho --identity-image: {first_err}") from first_err
                print(
                    f"Cảnh báo: Không cài được insightface ({first_err}); sẽ chạy tracking bằng continuity.",
                    flush=True,
                )
    if insightface_ok:
        ensure_onnxruntime_if_missing(python)
    return insightface_ok


def ensure_onnxruntime_if_missing(python=sys.executable):
    """Install onnxruntime-gpu only when no onnxruntime package is already present (avoid CPU/GPU shadowing)."""
    if _python_imports_ready(python, ["onnxruntime"]):
        return
    try:
        _pip_install(python, ["onnxruntime-gpu"])
    except (OSError, subprocess.SubprocessError):
        _pip_install(python, ["onnxruntime"])


def vosr2_bundle_cached(comfyui):
    """Return True when the core VOSR2 bundle files already exist on disk."""
    bundle_dir = comfyui / "models" / "vosr2" / VOSR2_BUNDLE_NAME
    return (
        (bundle_dir / "args.json").is_file()
        and (bundle_dir / "checkpoints" / "ema_model.safetensors").is_file()
        and (bundle_dir / "Qwen-Image-vae-2d" / "config.json").is_file()
        and (bundle_dir / "Qwen-Image-vae-2d" / "diffusion_pytorch_model.safetensors").is_file()
    )


def ensure_vosr2_bundle_downloaded(comfyui, python=sys.executable):
    """Pre-download VOSR2 DiT + Qwen 2D VAE + DINOv2 cache with HF_XET_HIGH_PERFORMANCE=1."""
    vosr2_root = comfyui / "models" / "vosr2"
    bundle_dir = vosr2_root / VOSR2_BUNDLE_NAME
    bundle_dir.mkdir(parents=True, exist_ok=True)
    need_dit = not ((bundle_dir / "args.json").is_file() and (bundle_dir / "checkpoints" / "ema_model.safetensors").is_file())
    need_vae = not (
        (bundle_dir / "Qwen-Image-vae-2d" / "config.json").is_file()
        and (bundle_dir / "Qwen-Image-vae-2d" / "diffusion_pytorch_model.safetensors").is_file()
    )
    need_dino = not (bundle_dir / "dinov2_vitl14.safetensors").is_file()
    if not (need_dit or need_vae or need_dino):
        return "cached"

    script = (
        "import os, sys\n"
        "from huggingface_hub import hf_hub_download\n"
        "repo_id, vosr2_root, bundle_dir, need_dit, need_vae, need_dino = sys.argv[1:7]\n"
        "if need_dit == '1':\n"
        "    for f in ('VOSR2/args.json', 'VOSR2/checkpoints/ema_model.safetensors'):\n"
        "        hf_hub_download(repo_id, f, local_dir=vosr2_root)\n"
        "if need_vae == '1':\n"
        "    for f in ('Qwen-Image-vae-2d/config.json', 'Qwen-Image-vae-2d/diffusion_pytorch_model.safetensors'):\n"
        "        hf_hub_download(repo_id, f, local_dir=bundle_dir)\n"
        "if need_dino == '1':\n"
        "    hf_hub_download(repo_id, 'torch_cache/checkpoints/dinov2_vitl14_pretrain.pth')\n"
    )
    env = os.environ.copy()
    env["HF_XET_HIGH_PERFORMANCE"] = "1"
    env["HF_HUB_DISABLE_XET"] = "0"
    env["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    print(f"+ hf_xet {VOSR2_HF_REPO} -> {bundle_dir}", flush=True)
    installer.run(
        [
            python,
            "-c",
            script,
            VOSR2_HF_REPO,
            str(vosr2_root),
            str(bundle_dir),
            "1" if need_dit else "0",
            "1" if need_vae else "0",
            "1" if need_dino else "0",
        ],
        env=env,
    )
    return "downloaded"


def comfyui_face_restore_ready(comfyui):
    """Return True when ComfyUI has core video nodes and comfy_api.latest required by VOSR2."""
    return (
        (comfyui / "main.py").is_file()
        and (comfyui / "comfy_api" / "latest").is_dir()
        and (comfyui / "comfy_extras" / "nodes_video.py").is_file()
    )


def ensure_face_restore_comfyui(
    comfyui,
    output_dir,
    timings,
    *,
    include_body_fallback=True,
    require_insightface=False,
):
    """Ensure ComfyUI, custom nodes (H3-FaceRefine + VOSR2), and models are ready."""
    emit_progress(12, "Kiểm tra ComfyUI, PyTorch & H3 Face Restore + VOSR2")
    with installer.record_stage(timings, "pytorch"):
        installer.ensure_torch(sys.executable)
    with installer.record_stage(timings, "dependencies_git"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            tools_fut = pool.submit(installer.ensure_system_tools)
            need_sync = not comfyui_face_restore_ready(comfyui)
            git_fut = pool.submit(installer.sync_comfyui_repository, comfyui) if need_sync else None
            tools_fut.result()
            if git_fut is not None:
                git_fut.result()

    cuda_info = installer.detect_cuda_environment(sys.executable)
    models = build_face_restore_model_specs(include_body_fallback=include_body_fallback)
    emit_progress(18, "Kiểm tra ổ đĩa & cài custom node FaceRefine + VOSR2")
    with installer.record_stage(timings, "disk_check"):
        if not vosr2_bundle_cached(comfyui):
            probe = output_dir if output_dir.exists() else comfyui
            free_bytes = shutil.disk_usage(probe).free
            needed_bytes = VOSR2_ESTIMATED_BYTES + installer.OUTPUT_RESERVE_BYTES
            if free_bytes < needed_bytes:
                raise RuntimeError(
                    f"Không đủ dung lượng ổ đĩa cho VOSR2 (~7.5 GiB + dự phòng): "
                    f"còn {free_bytes / 2**30:.2f} GiB, cần {needed_bytes / 2**30:.2f} GiB"
                )
        missing_bytes = installer.check_model_disk_space(comfyui, models, output_dir) or 0

    def finish_python_and_nodes():
        with installer.record_stage(timings, "dependencies_pip"):
            installer.ensure_comfyui_requirements(comfyui)
            face_refine_dir = ensure_git_custom_node(
                comfyui,
                "ComfyUI-H3-FaceRefine",
                H3_FACEREFINE_REPO_URL,
                H3_FACEREFINE_COMMIT,
                required_file="nodes.py",
                python=sys.executable,
                install_deps=False,
            )
            insightface_ok = ensure_h3_facerefine_deps(
                face_refine_dir,
                sys.executable,
                require_insightface=require_insightface,
            )
            ensure_git_custom_node(
                comfyui,
                "ComfyUI-VOSR2",
                VOSR2_REPO_URL,
                VOSR2_COMMIT,
                required_file="nodes_vosr.py",
                python=sys.executable,
                required_imports=("huggingface_hub", "safetensors", "einops"),
            )
        with installer.record_stage(timings, "sageattention"):
            return installer.install_sageattention(sys.executable), insightface_ok

    def fetch_models():
        with installer.record_stage(timings, "model_download"):
            detector_results = (
                installer.download_models(comfyui, models, expected_bytes=missing_bytes)
                if missing_bytes > 0
                else installer.download_models(comfyui, models)
            )
            return detector_results

    with ThreadPoolExecutor(max_workers=2) as pool:
        py_fut = pool.submit(finish_python_and_nodes)
        dl_fut = pool.submit(fetch_models)
        sage_ok, insightface_ok = py_fut.result()
        dl_results = dl_fut.result()

    emit_progress(35, "Kiểm tra & tải bundle VOSR 2.0 (CSWRY/VOSR)")
    with installer.record_stage(timings, "vosr2_download"):
        vosr2_state = ensure_vosr2_bundle_downloaded(comfyui, sys.executable)

    return {
        "cuda_info": cuda_info,
        "sageattention": sage_ok,
        "insightface_ok": insightface_ok,
        "models": dl_results,
        "vosr2_state": vosr2_state,
    }


def parse_args():
    parser = argparse.ArgumentParser(description="MiniMax H3 / CodecOPSD Face Restoration (H3FaceTrackCrop + VOSR2 + H3FaceStitch)")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--identity-image", default="")
    parser.add_argument("--crop-factor", type=float, default=2.5)
    parser.add_argument("--crop-size", type=int, default=256)
    parser.add_argument("--vosr2-upscale", type=int, default=2)
    parser.add_argument("--vosr2-dtype", choices=list(VALID_DTYPES), default="default")
    parser.add_argument("--confidence", type=float, default=0.35)
    parser.add_argument("--color-alignment", choices=list(VALID_COLOR_ALIGNMENTS), default="wavelet")
    parser.add_argument("--tile-size", type=int, default=512)
    parser.add_argument("--tile-overlap", type=int, default=32)
    parser.add_argument("--vae-tile-size", type=int, default=512)
    parser.add_argument("--vae-tile-overlap", type=int, default=32)
    parser.add_argument("--paste-region", choices=list(VALID_PASTE_REGIONS), default="face_only")
    parser.add_argument("--mask-dilation", type=int, default=16)
    parser.add_argument("--feather", type=int, default=6)
    parser.add_argument("--colour-match", type=float, default=1.0)
    parser.add_argument("--blend", type=float, default=1.0)
    parser.add_argument("--no-body-fallback", action="store_true")
    parser.add_argument("--seed", type=int, default=-1)
    parser.add_argument("--port", type=int, default=8192)
    return parser.parse_args()


def main():
    installer.reexec_with_torch_python_if_available()
    args = parse_args()

    input_paths = [Path(item).expanduser().resolve() for item in args.inputs]
    for path in input_paths:
        if not path.is_file():
            raise RuntimeError(f"Không tìm thấy video input: {path}")

    identity_path = None
    if str(args.identity_image or "").strip():
        identity_path = Path(args.identity_image).expanduser().resolve()
        if not identity_path.is_file():
            raise RuntimeError(f"Không tìm thấy ảnh khuôn mặt tham chiếu: {identity_path}")

    comfyui = Path(args.comfyui).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    comfyui.parent.mkdir(parents=True, exist_ok=True)

    use_body_fallback = not args.no_body_fallback
    timings = {}
    with installer.record_stage(timings, "setup"):
        summary = ensure_face_restore_comfyui(
            comfyui,
            output_dir,
            timings,
            include_body_fallback=use_body_fallback,
            require_insightface=identity_path is not None,
        )

    sage_enabled = bool(summary.get("sageattention", True))
    identity_track = bool(summary.get("insightface_ok", True))
    vram_gib = float(summary["cuda_info"].get("vram_gib") or 0.0)
    ram_gib = installer.detect_system_ram_gib()
    cache_none = 0 < ram_gib <= 64.0
    seed = args.seed if args.seed >= 0 else random.SystemRandom().randint(1, 2**53 - 1)

    job_tag = output_dir.parent.name.replace("/", "_")
    comfy_input_root = comfyui / "input"
    comfy_input_root.mkdir(parents=True, exist_ok=True)

    port = h3.reserve_port(args.port)
    comfy_log = output_dir / "comfyui.log"
    process = None
    log_file = None
    copied_inputs = []
    outputs = []
    video_reports = []

    try:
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

        detector_name, fallback_detector = resolve_live_detectors(
            port,
            use_body_fallback=use_body_fallback,
        )

        identity_comfy_name = None
        if identity_path is not None:
            identity_comfy_name = f"gpu-cloud-runner-{job_tag}-identity{identity_path.suffix.lower() or '.png'}"
            identity_dest = comfy_input_root / identity_comfy_name
            shutil.copy2(identity_path, identity_dest)
            copied_inputs.append(identity_dest)

        total_videos = len(input_paths)
        with installer.record_stage(timings, "face_restore"):
            for idx, src_path in enumerate(input_paths, 1):
                info = probe_video_info(src_path)
                input_name = f"gpu-cloud-runner-{job_tag}-fr{idx}{src_path.suffix.lower() or '.mp4'}"
                comfy_in = comfy_input_root / input_name
                shutil.copy2(src_path, comfy_in)
                copied_inputs.append(comfy_in)

                rel_dir = Path("gpu-cloud-runner") / job_tag / f"item_{idx:02d}"
                api_prompt = build_face_restore_api_prompt(
                    video_name=input_name,
                    output_prefix=(rel_dir / f"{src_path.stem}_face_restore").as_posix(),
                    detector=detector_name,
                    fallback_detector=fallback_detector,
                    identity_image_name=identity_comfy_name,
                    confidence=args.confidence,
                    crop_factor=args.crop_factor,
                    crop_size=args.crop_size,
                    vosr2_upscale=args.vosr2_upscale,
                    vosr2_dtype=args.vosr2_dtype,
                    color_alignment=args.color_alignment,
                    tile_size=args.tile_size,
                    tile_overlap=args.tile_overlap,
                    vae_tile_size=args.vae_tile_size,
                    vae_tile_overlap=args.vae_tile_overlap,
                    paste_region=args.paste_region,
                    mask_dilation=args.mask_dilation,
                    feather=args.feather,
                    colour_match=args.colour_match,
                    blend=args.blend,
                    identity_track=identity_track,
                    seed=seed,
                    has_audio=info["has_audio"],
                )
                if idx == 1:
                    (output_dir / "h3-face-restore-api-prompt.json").write_text(
                        json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    )

                base_pct = 50 + round(((idx - 1) / max(1, total_videos)) * 42)
                emit_progress(
                    base_pct,
                    f"H3 Face Restore ({idx}/{total_videos}): {src_path.name} "
                    f"({args.crop_size}px × {args.vosr2_upscale} VOSR2)",
                )
                print(
                    f"[{idx}/{total_videos}] H3 Face Restore · {src_path.name} "
                    f"({info['width']}×{info['height']}, crop={args.crop_size}×{args.vosr2_upscale}, "
                    f"detector={detector_name}, fallback={fallback_detector}, audio={info['has_audio']})",
                    flush=True,
                )
                try:
                    h3.run_api_prompt(port, api_prompt, steps=1, process=process)
                except Exception as error:
                    if log_file is not None:
                        log_file.flush()
                    tail = comfy_log.read_text(encoding="utf-8", errors="replace")[-8000:] if comfy_log.is_file() else ""
                    suffix = f"\n--- ComfyUI log tail ---\n{tail}" if tail else ""
                    raise RuntimeError(f"{error}{suffix}") from error

                sources = h3.find_outputs(comfyui, rel_dir)
                for src_out in sources:
                    dest_name = f"{src_path.stem}_face_restore.mp4" if len(sources) == 1 else src_out.name
                    dest_path = output_dir / dest_name
                    suffix_num = 2
                    while dest_path.exists():
                        dest_name = f"{src_path.stem}_face_restore_{suffix_num}.mp4"
                        dest_path = output_dir / dest_name
                        suffix_num += 1
                    shutil.copy2(src_out, dest_path)
                    outputs.append(dest_name)
                    video_reports.append({
                        "source": src_path.name,
                        "output": dest_name,
                        "src_size": [info["width"], info["height"]],
                        "crop_size": args.crop_size,
                        "vosr2_upscale": args.vosr2_upscale,
                        "audio_preserved": info["has_audio"],
                    })
                    print(f"Thu output: {dest_name} ({dest_path.stat().st_size / 2**20:.1f} MiB)", flush=True)

        report = {
            "preset": "h3_face_restore",
            "nodes": ["H3FaceTrackCrop (#163)", "VOSR2ModelLoader (#188)", "VOSR2Upscale (#187)", "H3FaceStitch (#191)"],
            "detector": detector_name,
            "fallback_detector": fallback_detector,
            "identity_image": identity_path.name if identity_path else None,
            "crop_factor": args.crop_factor,
            "crop_size": args.crop_size,
            "vosr2_upscale": args.vosr2_upscale,
            "vosr2_dtype": args.vosr2_dtype,
            "confidence": args.confidence,
            "color_alignment": args.color_alignment,
            "tile_size": args.tile_size,
            "tile_overlap": args.tile_overlap,
            "vae_tile_size": args.vae_tile_size,
            "vae_tile_overlap": args.vae_tile_overlap,
            "paste_region": args.paste_region,
            "mask_dilation": args.mask_dilation,
            "feather": args.feather,
            "colour_match": args.colour_match,
            "blend": args.blend,
            "sageattention": sage_enabled,
            "ram_gib": ram_gib,
            "cache_none": cache_none,
            "seed": seed,
            "cuda_info": summary["cuda_info"],
            "models": summary["models"],
            "vosr2_state": summary["vosr2_state"],
            "videos": video_reports,
            "outputs": outputs,
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (output_dir / "run-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        emit_progress(99, f"Hoàn tất H3 Face Restore {len(outputs)} MP4")
        print(f"Hoàn tất H3 Face Restore: {len(outputs)} MP4", flush=True)
    finally:
        h3.stop_comfyui(process, log_file)
        for temp_path in copied_inputs:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
