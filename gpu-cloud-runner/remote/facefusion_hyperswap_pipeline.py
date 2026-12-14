#!/usr/bin/env python3
"""Standalone FaceFusion 3.x HyperSwap 256 face restoration worker for GPU cloud."""

import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import minimax_h3_installer as installer

emit_progress = installer.emit_progress

FACEFUSION_REPO_URL = "https://github.com/facefusion/facefusion.git"
DEFAULT_FACEFUSION_DIR = "/workspace/facefusion"

SWAPPER_MODELS = ("hyperswap_1a_256", "hyperswap_1b_256", "hyperswap_1c_256")
PIXEL_BOOSTS = ("256x256", "512x512", "768x768", "1024x1024")
ENHANCER_MODELS = ("none", "gfpgan_1.4", "gpen_bfr_512", "gpen_bfr_1024", "codeformer")
OCCLUDER_MODELS = ("none", "xseg_1", "xseg_2", "xseg_3")

ONNXRUNTIME_BY_CUDA_MAJOR = {
    13: ("onnxruntime-gpu", "1.31.0"),
    12: ("onnxruntime-gpu", "1.24.4"),
}
ONNXRUNTIME_CPU_FALLBACK = ("onnxruntime", "1.31.0")


def probe_video_metrics(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-show_entries",
            "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,nb_frames,duration:format=duration",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    streams = payload.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video or not video.get("width") or not video.get("height"):
        raise ValueError(f"Không đọc được video: {Path(path).name}")

    fps_raw = "24/1"
    fps_val = 24.0
    for rate in (video.get("avg_frame_rate"), video.get("r_frame_rate")):
        if rate and rate not in {"N/A", "0/0"} and Fraction(rate) > 0:
            fps_raw = rate
            fps_val = round(float(Fraction(rate)), 3)
            break

    duration_raw = video.get("duration") or payload.get("format", {}).get("duration")
    duration_seconds = round(float(duration_raw), 3) if duration_raw and duration_raw != "N/A" else 0.0
    nb_frames_raw = str(video.get("nb_frames") or "")
    frame_count = int(nb_frames_raw) if nb_frames_raw.isdecimal() else round(duration_seconds * fps_val)
    return {
        "width": int(video["width"]),
        "height": int(video["height"]),
        "fps": fps_val,
        "fps_raw": fps_raw,
        "frame_count": frame_count,
        "duration_seconds": duration_seconds,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def detect_gpu_and_cuda_major(host_python=sys.executable):
    """Detect NVIDIA GPU name, driver version, and installed CUDA runtime major version (12 vs 13)."""
    gpu_name = ""
    driver_version = ""
    driver_cuda_major = 0
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                text=True,
                timeout=10,
            ).splitlines()
            if out:
                parts = [item.strip() for item in out[0].split(",")]
                gpu_name = parts[0] if parts else ""
                driver_version = parts[1] if len(parts) > 1 else ""
        except Exception:
            pass
        try:
            smi_text = subprocess.check_output(["nvidia-smi"], text=True, timeout=10)
            match = re.search(r"CUDA Version:\s*(\d+)\.(\d+)", smi_text)
            if match:
                driver_cuda_major = int(match.group(1))
        except Exception:
            pass

    runtime_cuda_major = 0
    try:
        probe = subprocess.run(
            [
                str(host_python),
                "-c",
                "import torch; print(torch.version.cuda or '')",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if probe.returncode == 0:
            match = re.match(r"^(\d+)\.", probe.stdout.strip())
            if match:
                runtime_cuda_major = int(match.group(1))
    except Exception:
        pass

    if not runtime_cuda_major:
        cuda_lib = Path("/usr/local/cuda/lib64")
        if cuda_lib.is_dir():
            if any(cuda_lib.glob("libcudart.so.13*")):
                runtime_cuda_major = 13
            elif any(cuda_lib.glob("libcudart.so.12*")):
                runtime_cuda_major = 12

    cuda_major = runtime_cuda_major or driver_cuda_major
    return {
        "gpu_name": gpu_name,
        "driver_version": driver_version,
        "cuda_major": cuda_major,
        "runtime_cuda_major": runtime_cuda_major,
        "driver_cuda_major": driver_cuda_major,
    }


def select_onnxruntime_spec(cuda_major, platform_name=sys.platform):
    if platform_name == "linux" and cuda_major >= 13:
        return ONNXRUNTIME_BY_CUDA_MAJOR[13]
    if platform_name == "linux" and cuda_major >= 12:
        return ONNXRUNTIME_BY_CUDA_MAJOR[12]
    return ONNXRUNTIME_CPU_FALLBACK


def collect_cuda_lib_dirs(python_bins):
    """Collect nvidia/*/lib directories from Python environments and system CUDA paths."""
    dirs = []
    seen = set()

    def add_dir(path_obj):
        resolved = str(Path(path_obj))
        if resolved not in seen and Path(resolved).is_dir():
            seen.add(resolved)
            dirs.append(resolved)

    for py_bin in python_bins:
        if not py_bin:
            continue
        try:
            probe = subprocess.run(
                [
                    str(py_bin),
                    "-c",
                    "import pathlib, site; "
                    "roots = [pathlib.Path(p) for p in site.getsitepackages()]; "
                    "print('\\n'.join(str(d) for r in roots for d in sorted(r.glob('nvidia/*/lib')) if d.is_dir()))",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if probe.returncode == 0:
                for line in probe.stdout.splitlines():
                    if line.strip():
                        add_dir(line.strip())
        except Exception:
            pass

    for system_dir in ("/usr/local/cuda/lib64", "/usr/local/cuda/targets/x86_64-linux/lib"):
        add_dir(system_dir)
    return dirs


def build_runtime_env(venv_python, host_python):
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    lib_dirs = collect_cuda_lib_dirs([venv_python, host_python])
    if lib_dirs:
        existing = env.get("LD_LIBRARY_PATH", "")
        merged = ":".join(lib_dirs + ([existing] if existing else []))
        env["LD_LIBRARY_PATH"] = merged
    return env


def _probe_venv_providers(venv_python, env):
    code = (
        "import cv2, numpy, onnx, onnxruntime as ort, scipy, tqdm; "
        "print(','.join(ort.get_available_providers()))"
    )
    probe = subprocess.run(
        [str(venv_python), "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    if probe.returncode != 0:
        return None
    return [item.strip() for item in probe.stdout.strip().split(",") if item.strip()]


def parse_requirements_without_onnxruntime(requirements_path):
    packages = []
    for raw_line in Path(requirements_path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.lower().startswith("onnxruntime"):
            continue
        packages.append(line)
    return packages


def ensure_facefusion_env(facefusion_dir, host_python, timings):
    facefusion_dir = Path(facefusion_dir)
    cold_start = False

    with installer.record_stage(timings, "system_tools"):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("git"):
            installer.ensure_system_tools()

    with installer.record_stage(timings, "facefusion_repo"):
        if not (facefusion_dir / "facefusion.py").is_file():
            cold_start = True
            emit_progress(12, "Clone mã nguồn FaceFusion 3.x")
            facefusion_dir.parent.mkdir(parents=True, exist_ok=True)
            if facefusion_dir.exists() and not (facefusion_dir / ".git").exists():
                # Preserve any cached .assets directory if present.
                assets_dir = facefusion_dir / ".assets"
                temp_clone = facefusion_dir.parent / f".facefusion_clone_{os.getpid()}"
                shutil.rmtree(temp_clone, ignore_errors=True)
                installer.run(["git", "clone", "--depth", "1", FACEFUSION_REPO_URL, str(temp_clone)])
                for item in temp_clone.iterdir():
                    dest = facefusion_dir / item.name
                    if item.name == ".assets" and assets_dir.exists():
                        continue
                    if dest.exists():
                        if dest.is_dir():
                            shutil.rmtree(dest)
                        else:
                            dest.unlink()
                    shutil.move(str(item), str(dest))
                shutil.rmtree(temp_clone, ignore_errors=True)
            else:
                installer.run(["git", "clone", "--depth", "1", FACEFUSION_REPO_URL, str(facefusion_dir)])

    gpu_info = detect_gpu_and_cuda_major(host_python)
    ort_pkg, ort_ver = select_onnxruntime_spec(gpu_info["cuda_major"])
    expect_cuda = ort_pkg == "onnxruntime-gpu"

    venv_dir = facefusion_dir / ".venv"
    venv_python = venv_dir / "bin" / "python"
    env = build_runtime_env(venv_python if venv_python.is_file() else None, host_python)

    with installer.record_stage(timings, "facefusion_venv"):
        providers = _probe_venv_providers(venv_python, env) if venv_python.is_file() else None
        needs_install = providers is None or (expect_cuda and "CUDAExecutionProvider" not in providers)
        if needs_install:
            cold_start = True
            if not venv_python.is_file():
                emit_progress(18, "Tạo Python venv riêng cho FaceFusion")
                if shutil.which("uv"):
                    installer.run(["uv", "venv", "--seed", "--python", str(host_python), str(venv_dir)])
                else:
                    installer.run([str(host_python), "-m", "venv", str(venv_dir)])

            req_path = facefusion_dir / "requirements.txt"
            packages = parse_requirements_without_onnxruntime(req_path) if req_path.is_file() else [
                "gradio-rangeslider==0.0.8",
                "gradio==5.50.0",
                "numpy==2.5.4",
                "onnx==1.23.2",
                "opencv-python-headless==5.0.0.93",
                "tqdm==4.70.1",
                "scipy==1.18.1",
            ]
            packages.append(f"{ort_pkg}=={ort_ver}")

            emit_progress(24, f"Cài đặt FaceFusion + {ort_pkg}=={ort_ver}")
            if shutil.which("uv"):
                installer.run(["uv", "pip", "install", "--python", str(venv_python), *packages])
            else:
                installer.run([str(venv_python), "-m", "pip", "install", *packages])

            env = build_runtime_env(venv_python, host_python)
            providers = _probe_venv_providers(venv_python, env)
            if providers is None:
                raise RuntimeError("Cài đặt FaceFusion hoàn tất nhưng không import được onnxruntime/cv2 trong venv")

    if "CUDAExecutionProvider" in providers:
        exec_providers = ["cuda", "cpu"]
    elif "CoreMLExecutionProvider" in providers:
        exec_providers = ["coreml", "cpu"]
    else:
        exec_providers = ["cpu"]

    return {
        "facefusion_dir": facefusion_dir,
        "venv_python": venv_python,
        "env": env,
        "gpu_info": gpu_info,
        "available_ort_providers": providers,
        "execution_providers": exec_providers,
        "cold_start": cold_start,
    }


def build_facefusion_command(
    venv_python,
    facefusion_dir,
    *,
    source_paths,
    target_path,
    output_path,
    execution_providers,
    swapper_model="hyperswap_1a_256",
    pixel_boost="512x512",
    enhancer_model="gfpgan_1.4",
    enhancer_blend=45,
    occluder_model="xseg_1",
    mask_blur=0.35,
    execution_threads=4,
    video_quality=90,
):
    processors = ["face_swapper"]
    if enhancer_model and enhancer_model != "none":
        processors.append("face_enhancer")

    mask_types = ["box"]
    if occluder_model and occluder_model != "none":
        mask_types.append("occlusion")

    effective_threads = 1 if "coreml" in execution_providers else max(1, min(32, int(execution_threads)))

    cmd = [
        str(venv_python),
        str(Path(facefusion_dir) / "facefusion.py"),
        "headless-run",
        "--execution-providers",
        *execution_providers,
        "--execution-thread-count",
        str(effective_threads),
        "--processors",
        *processors,
        "--face-swapper-model",
        swapper_model,
        "--face-swapper-pixel-boost",
        pixel_boost,
        "--face-mask-types",
        *mask_types,
        "--face-mask-blur",
        f"{float(mask_blur):.2f}",
        "--source-paths",
        *[str(p) for p in source_paths],
        "--target-path",
        str(target_path),
        "--output-path",
        str(output_path),
        "--output-video-encoder",
        "libx264",
        "--output-video-quality",
        str(int(video_quality)),
    ]
    if enhancer_model and enhancer_model != "none":
        cmd.extend([
            "--face-enhancer-model",
            enhancer_model,
            "--face-enhancer-blend",
            str(int(enhancer_blend)),
        ])
    if occluder_model and occluder_model != "none":
        cmd.extend(["--face-occluder-model", occluder_model])
    return cmd


def _unique_dest_path(output_dir, filename):
    candidate = Path(output_dir) / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    idx = 2
    while True:
        alt = Path(output_dir) / f"{stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
        idx += 1


def run_facefusion_item(cmd, cwd, env, item_index, total_items, label):
    """Run one FaceFusion headless-run invocation while streaming logs and progress."""
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    tail_lines = []
    last_pct = -1
    base_pct = 35 + round(((item_index - 1) / max(1, total_items)) * 60)
    span_pct = max(1, round(60 / max(1, total_items)))

    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.rstrip("\r\n")
        if line:
            tail_lines.append(line)
            if len(tail_lines) > 60:
                tail_lines.pop(0)
            print(line, flush=True)
            match = re.search(r"processing:\s*(\d+)%", line)
            if match:
                pct = int(match.group(1))
                if pct >= last_pct + 5 or pct == 100:
                    last_pct = pct
                    overall = min(96, base_pct + round((pct / 100.0) * span_pct))
                    emit_progress(overall, f"HyperSwap 256 ({item_index}/{total_items}): {label} · {pct}%")

    code = proc.wait()
    if code != 0:
        tail = "\n".join(tail_lines[-25:])
        raise RuntimeError(f"FaceFusion HyperSwap 256 thất bại (exit {code}) trên {label}.\n--- Log tail ---\n{tail}")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="FaceFusion 3.x HyperSwap 256 Face Restoration")
    parser.add_argument("--facefusion-dir", type=Path, default=Path(DEFAULT_FACEFUSION_DIR))
    parser.add_argument("--inputs", nargs="+", type=Path, required=True)
    parser.add_argument("--source-paths", nargs="+", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--swapper-model", choices=SWAPPER_MODELS, default="hyperswap_1a_256")
    parser.add_argument("--pixel-boost", choices=PIXEL_BOOSTS, default="512x512")
    parser.add_argument("--enhancer-model", choices=ENHANCER_MODELS, default="gfpgan_1.4")
    parser.add_argument("--enhancer-blend", type=int, default=45)
    parser.add_argument("--occluder-model", choices=OCCLUDER_MODELS, default="xseg_1")
    parser.add_argument("--mask-blur", type=float, default=0.35)
    parser.add_argument("--execution-threads", type=int, default=4)
    parser.add_argument("--video-quality", type=int, default=90)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if len(args.inputs) > 10:
        raise ValueError("FaceFusion HyperSwap 256 nhận tối đa 10 video")
    if len(args.source_paths) < 1 or len(args.source_paths) > 3:
        raise ValueError("FaceFusion HyperSwap 256 cần từ 1 đến 3 ảnh khuôn mặt tham chiếu")

    input_videos = [path.expanduser().resolve(strict=True) for path in args.inputs]
    source_images = [path.expanduser().resolve(strict=True) for path in args.source_paths]
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    timings = {}
    emit_progress(5, "Chuẩn bị môi trường FaceFusion HyperSwap 256")
    runtime = ensure_facefusion_env(args.facefusion_dir, sys.executable, timings)
    gpu_name = runtime["gpu_info"]["gpu_name"] or "CPU"
    print(
        f"FaceFusion HyperSwap ({args.swapper_model} · {args.pixel_boost} · enhancer={args.enhancer_model}:{args.enhancer_blend}% · "
        f"occluder={args.occluder_model}) · GPU={gpu_name} · providers={runtime['execution_providers']}",
        flush=True,
    )

    outputs = []
    video_reports = []
    with installer.record_stage(timings, "hyperswap"):
        with tempfile.TemporaryDirectory(prefix="facefusion-stage-", dir=output_dir) as stage_tmp:
            stage_root = Path(stage_tmp)
            for idx, src_video in enumerate(input_videos, 1):
                src_metrics = probe_video_metrics(src_video)
                staged_out = stage_root / f"item_{idx:02d}.mp4"
                base_pct = 35 + round(((idx - 1) / max(1, len(input_videos))) * 60)
                emit_progress(
                    base_pct,
                    f"HyperSwap 256 ({idx}/{len(input_videos)}): {src_video.name} ({src_metrics['width']}×{src_metrics['height']})",
                )

                cmd = build_facefusion_command(
                    runtime["venv_python"],
                    runtime["facefusion_dir"],
                    source_paths=source_images,
                    target_path=src_video,
                    output_path=staged_out,
                    execution_providers=runtime["execution_providers"],
                    swapper_model=args.swapper_model,
                    pixel_boost=args.pixel_boost,
                    enhancer_model=args.enhancer_model,
                    enhancer_blend=args.enhancer_blend,
                    occluder_model=args.occluder_model,
                    mask_blur=args.mask_blur,
                    execution_threads=args.execution_threads,
                    video_quality=args.video_quality,
                )
                t0 = time.monotonic()
                run_facefusion_item(cmd, runtime["facefusion_dir"], runtime["env"], idx, len(input_videos), src_video.name)
                elapsed = round(time.monotonic() - t0, 3)

                if not staged_out.is_file() or staged_out.stat().st_size == 0:
                    raise RuntimeError(f"FaceFusion hoàn tất nhưng không xuất được file cho {src_video.name}")

                dest = _unique_dest_path(output_dir, f"{src_video.stem}_hyperswap256.mp4")
                shutil.move(str(staged_out), str(dest))
                out_metrics = probe_video_metrics(dest)
                fps_speed = round(out_metrics["frame_count"] / elapsed, 2) if elapsed > 0 and out_metrics["frame_count"] > 0 else 0.0
                outputs.append(dest.name)
                video_reports.append({
                    "source": src_video.name,
                    "output": dest.name,
                    "input_metrics": src_metrics,
                    "output_metrics": out_metrics,
                    "processing_seconds": elapsed,
                    "processing_fps": fps_speed,
                })
                print(
                    f"Xuất {dest.name} · {out_metrics['width']}×{out_metrics['height']} · "
                    f"{out_metrics['frame_count']} frame trong {elapsed:.2f}s ({fps_speed:.2f} FPS)",
                    flush=True,
                )

    report = {
        "method": "facefusion_hyperswap",
        "swapper_model": args.swapper_model,
        "pixel_boost": args.pixel_boost,
        "enhancer_model": args.enhancer_model,
        "enhancer_blend": args.enhancer_blend,
        "occluder_model": args.occluder_model,
        "mask_blur": args.mask_blur,
        "execution_providers": runtime["execution_providers"],
        "available_ort_providers": runtime["available_ort_providers"],
        "gpu_info": runtime["gpu_info"],
        "cold_start": runtime["cold_start"],
        "source_images": [img.name for img in source_images],
        "videos": video_reports,
        "outputs": outputs,
        "timings_seconds": timings,
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (output_dir / "run-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    emit_progress(99, f"Hoàn tất FaceFusion HyperSwap 256 · {len(outputs)} video")
    return report


if __name__ == "__main__":
    main()
