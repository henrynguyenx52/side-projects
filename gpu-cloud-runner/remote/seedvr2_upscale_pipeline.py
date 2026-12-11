#!/usr/bin/env python3
"""Native ComfyUI SeedVR2 video upscaler (default: seedvr2_7b_int8_convrot) with audio preservation."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import minimax_h3_installer as installer
import minimax_h3_pipeline as h3

emit_progress = installer.emit_progress

SEEDVR2_HF_BASE = "https://huggingface.co/Comfy-Org/SeedVR2/resolve/main"
SEEDVR2_VAE_NAME = "seedvr2_ema_vae_fp16.safetensors"
DEFAULT_SEEDVR2_MODEL = "seedvr2_7b_int8_convrot.safetensors"

SEEDVR2_MODELS = {
    "seedvr2_7b_int8_convrot.safetensors": f"{SEEDVR2_HF_BASE}/diffusion_models/seedvr2_7b_int8_convrot.safetensors",
    "seedvr2_7b_sharp_int8_convrot.safetensors": f"{SEEDVR2_HF_BASE}/diffusion_models/seedvr2_7b_sharp_int8_convrot.safetensors",
    "seedvr2_7b_fp8_e4m3fn.safetensors": f"{SEEDVR2_HF_BASE}/diffusion_models/seedvr2_7b_fp8_e4m3fn.safetensors",
    "seedvr2_3b_int8_convrot.safetensors": f"{SEEDVR2_HF_BASE}/diffusion_models/seedvr2_3b_int8_convrot.safetensors",
    "seedvr2_7b_fp16.safetensors": f"{SEEDVR2_HF_BASE}/diffusion_models/seedvr2_7b_fp16.safetensors",
}


def build_seedvr2_model_specs(dit_model=DEFAULT_SEEDVR2_MODEL):
    if dit_model not in SEEDVR2_MODELS:
        raise ValueError(f"Model SeedVR2 không hợp lệ: {dit_model}")
    return {
        dit_model: ("diffusion_models", SEEDVR2_MODELS[dit_model]),
        SEEDVR2_VAE_NAME: ("vae", f"{SEEDVR2_HF_BASE}/vae/{SEEDVR2_VAE_NAME}"),
    }


def compute_target_dimensions(src_width, src_height, *, short_edge=1080, scale=0.0):
    """Compute even target dimensions preserving aspect ratio without downscaling below source."""
    if src_width <= 0 or src_height <= 0:
        raise ValueError("Kích thước video phải > 0")
    if scale and float(scale) > 0.0:
        factor = float(scale)
    else:
        target_short = max(2, int(short_edge or 1080))
        src_short = min(src_width, src_height)
        factor = max(1.0, target_short / src_short)
    out_w = max(2, int(round((src_width * factor) / 2.0)) * 2)
    out_h = max(2, int(round((src_height * factor) / 2.0)) * 2)
    return out_w, out_h


def probe_video_info(video_path):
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


def build_seedvr2_api_prompt(
    *,
    video_name,
    output_prefix,
    target_width,
    target_height,
    dit_model=DEFAULT_SEEDVR2_MODEL,
    color_correction="lab",
    temporal_overlap=1,
    frames_per_chunk=0,
    seed=42,
    has_audio=True,
):
    if dit_model not in SEEDVR2_MODELS:
        raise ValueError(f"Model SeedVR2 không hợp lệ: {dit_model}")
    if color_correction not in ("lab", "wavelet", "adain", "none"):
        raise ValueError(f"color_correction không hợp lệ: {color_correction}")

    chunk_inputs = {
        "latent": ["7", 0],
        "temporal_overlap": max(0, int(temporal_overlap)),
    }
    if frames_per_chunk and int(frames_per_chunk) > 0:
        chunk_inputs["chunking_mode"] = "manual"
        chunk_inputs["chunking_mode.frames_per_chunk"] = int(frames_per_chunk)
    else:
        chunk_inputs["chunking_mode"] = "auto"

    create_video_inputs = {
        "images": ["12", 0],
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
                "unet_name": dit_model,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": SEEDVR2_VAE_NAME},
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
            "class_type": "ImageScale",
            "inputs": {
                "image": ["4", 0],
                "upscale_method": "lanczos",
                "width": int(target_width),
                "height": int(target_height),
                "crop": "disabled",
            },
        },
        "6": {
            "class_type": "SeedVR2Preprocess",
            "inputs": {"resized_images": ["5", 0]},
        },
        "7": {
            "class_type": "VAEEncode",
            "inputs": {
                "pixels": ["6", 0],
                "vae": ["2", 0],
            },
        },
        "8": {
            "class_type": "SeedVR2TemporalChunk",
            "inputs": chunk_inputs,
        },
        "9": {
            "class_type": "SeedVR2Conditioning",
            "inputs": {
                "model": ["1", 0],
                "vae_conditioning": ["8", 0],
            },
        },
        "13": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["9", 0],
                "negative": ["9", 1],
                "latent_image": ["8", 0],
                "seed": int(seed),
                "steps": 1,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
            },
        },
        "10": {
            "class_type": "SeedVR2TemporalMerge",
            "inputs": {
                "latents": ["13", 0],
                "temporal_overlap": ["8", 1],
            },
        },
        "14": {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["10", 0],
                "vae": ["2", 0],
            },
        },
        "12": {
            "class_type": "SeedVR2PostProcessing",
            "inputs": {
                "images": ["14", 0],
                "original_resized_images": ["5", 0],
                "color_correction_method": color_correction,
            },
        },
        "16": {
            "class_type": "CreateVideo",
            "inputs": create_video_inputs,
        },
        "17": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["16", 0],
                "filename_prefix": output_prefix,
                "format": "mp4",
                "codec": "h264",
            },
        },
    }


def patch_seedvr2_nodes(comfyui):
    """Chunk SeedVR2PostProcessing color correction over time to prevent host RAM OOM on 52 GiB machines."""
    nodes_path = comfyui / "comfy_extras" / "nodes_seedvr.py"
    if not nodes_path.is_file():
        return
    text = nodes_path.read_text(encoding="utf-8")
    old_block = (
        "        if color_correction_method in (\"lab\", \"wavelet\", \"adain\"):\n"
        "            reference_5d = reference_full[:b, :t, :, :, :]\n"
        "            reference_5d = cls._resize_reference(reference_5d, target_h, target_w)\n"
        "            output_device = decoded_5d.device\n"
        "            decoded_raw = cls._to_seedvr2_raw(decoded_5d)\n"
        "            reference_raw = cls._to_seedvr2_raw(reference_5d)\n"
        "            decoded_flat = decoded_raw.permute(0, 1, 4, 2, 3).reshape(b * t, decoded_raw.shape[4], target_h, target_w)\n"
        "            reference_flat = reference_raw.permute(0, 1, 4, 2, 3).reshape(b * t, reference_raw.shape[4], target_h, target_w)\n"
        "            output = cls._color_transfer_chunked(\n"
        "                decoded_flat, reference_flat, output_device, color_correction_method,\n"
        "            )\n"
        "            output = output.reshape(b, t, output.shape[1], output.shape[2], output.shape[3]).permute(0, 1, 3, 4, 2)\n"
        "            output = output.add(1.0).div(2.0).clamp(0.0, 1.0)"
    )
    new_block = (
        "        if color_correction_method in (\"lab\", \"wavelet\", \"adain\"):\n"
        "            reference_5d = reference_full[:b, :t, :, :, :]\n"
        "            output_device = decoded_5d.device\n"
        "            output = None\n"
        "            chunk_t = 16\n"
        "            for start_t in range(0, t, chunk_t):\n"
        "                end_t = min(start_t + chunk_t, t)\n"
        "                cur_t = end_t - start_t\n"
        "                ref_slice = cls._resize_reference(reference_5d[:, start_t:end_t, :, :, :], target_h, target_w)\n"
        "                dec_slice = decoded_5d[:, start_t:end_t, :, :, :]\n"
        "                dec_raw = cls._to_seedvr2_raw(dec_slice)\n"
        "                ref_raw = cls._to_seedvr2_raw(ref_slice)\n"
        "                dec_flat = dec_raw.permute(0, 1, 4, 2, 3).reshape(b * cur_t, dec_raw.shape[4], target_h, target_w)\n"
        "                ref_flat = ref_raw.permute(0, 1, 4, 2, 3).reshape(b * cur_t, ref_raw.shape[4], target_h, target_w)\n"
        "                del dec_raw, ref_raw\n"
        "                chunk_out = cls._color_transfer_chunked(\n"
        "                    dec_flat, ref_flat, output_device, color_correction_method,\n"
        "                )\n"
        "                del dec_flat, ref_flat\n"
        "                chunk_out = chunk_out.reshape(b, cur_t, chunk_out.shape[1], chunk_out.shape[2], chunk_out.shape[3]).permute(0, 1, 3, 4, 2)\n"
        "                chunk_out = chunk_out.add_(1.0).div_(2.0).clamp_(0.0, 1.0)\n"
        "                if output is None:\n"
        "                    output = torch.empty((b, t, target_h, target_w, chunk_out.shape[4]), device=output_device, dtype=chunk_out.dtype)\n"
        "                output[:, start_t:end_t, :, :, :].copy_(chunk_out)\n"
        "                del chunk_out"
    )
    if old_block in text:
        nodes_path.write_text(text.replace(old_block, new_block, 1), encoding="utf-8")


def ensure_seedvr2_comfyui(comfyui, output_dir, dit_model, timings):
    emit_progress(12, "Kiểm tra ComfyUI, PyTorch & SeedVR2 native")
    with installer.record_stage(timings, "pytorch"):
        installer.ensure_torch(sys.executable)
    with installer.record_stage(timings, "dependencies_git"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            tools_fut = pool.submit(installer.ensure_system_tools)
            need_sync = not ((comfyui / "main.py").is_file() and (comfyui / "comfy_extras" / "nodes_seedvr.py").is_file())
            git_fut = pool.submit(installer.sync_comfyui_repository, comfyui) if need_sync else None
            tools_fut.result()
            if git_fut is not None:
                git_fut.result()
        patch_seedvr2_nodes(comfyui)

    cuda_info = installer.detect_cuda_environment(sys.executable)
    models = build_seedvr2_model_specs(dit_model)
    emit_progress(20, f"Kiểm tra ổ đĩa trước khi tải {len(models)} model SeedVR2")
    with installer.record_stage(timings, "disk_check"):
        missing_bytes = installer.check_model_disk_space(comfyui, models, output_dir) or 0

    def finish_python_and_sage():
        with installer.record_stage(timings, "dependencies_pip"):
            installer.ensure_comfyui_requirements(comfyui)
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
    }


def parse_args():
    parser = argparse.ArgumentParser(description="Native ComfyUI SeedVR2 Video Upscaler")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--dit-model", choices=list(SEEDVR2_MODELS), default=DEFAULT_SEEDVR2_MODEL)
    parser.add_argument("--short-edge", type=int, default=1080)
    parser.add_argument("--scale", type=float, default=0.0)
    parser.add_argument("--color-correction", choices=["lab", "wavelet", "adain", "none"], default="lab")
    parser.add_argument("--temporal-overlap", type=int, default=1)
    parser.add_argument("--frames-per-chunk", type=int, default=0)
    parser.add_argument("--seed", type=int, default=-1)
    parser.add_argument("--port", type=int, default=8190)
    return parser.parse_args()


def main():
    installer.reexec_with_torch_python_if_available()
    args = parse_args()

    input_paths = [Path(item).expanduser().resolve() for item in args.inputs]
    for path in input_paths:
        if not path.is_file():
            raise RuntimeError(f"Không tìm thấy video input: {path}")

    comfyui = Path(args.comfyui).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    comfyui.parent.mkdir(parents=True, exist_ok=True)

    timings = {}
    with installer.record_stage(timings, "setup"):
        summary = ensure_seedvr2_comfyui(comfyui, output_dir, args.dit_model, timings)

    sage_enabled = bool(summary.get("sageattention", True))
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

        total_videos = len(input_paths)
        with installer.record_stage(timings, "upscale"):
            for idx, src_path in enumerate(input_paths, 1):
                info = probe_video_info(src_path)
                target_w, target_h = compute_target_dimensions(
                    info["width"],
                    info["height"],
                    short_edge=args.short_edge,
                    scale=args.scale,
                )
                input_name = f"gpu-cloud-runner-{job_tag}-up{idx}{src_path.suffix.lower() or '.mp4'}"
                comfy_in = comfy_input_root / input_name
                shutil.copy2(src_path, comfy_in)
                copied_inputs.append(comfy_in)

                rel_dir = Path("gpu-cloud-runner") / job_tag / f"item_{idx:02d}"
                api_prompt = build_seedvr2_api_prompt(
                    video_name=input_name,
                    output_prefix=(rel_dir / f"{src_path.stem}_seedvr2").as_posix(),
                    target_width=target_w,
                    target_height=target_h,
                    dit_model=args.dit_model,
                    color_correction=args.color_correction,
                    temporal_overlap=args.temporal_overlap,
                    frames_per_chunk=args.frames_per_chunk,
                    seed=seed,
                    has_audio=info["has_audio"],
                )
                if idx == 1:
                    (output_dir / "seedvr2-api-prompt.json").write_text(
                        json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    )

                base_pct = 50 + round(((idx - 1) / max(1, total_videos)) * 42)
                emit_progress(base_pct, f"SeedVR2 ({idx}/{total_videos}): {src_path.name} → {target_w}×{target_h}")
                print(
                    f"[{idx}/{total_videos}] SeedVR2 {args.dit_model} · {src_path.name} "
                    f"({info['width']}×{info['height']} → {target_w}×{target_h}, audio={info['has_audio']})",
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
                    dest_name = f"{src_path.stem}_seedvr2.mp4" if len(sources) == 1 else src_out.name
                    dest_path = output_dir / dest_name
                    suffix_num = 2
                    while dest_path.exists():
                        dest_name = f"{src_path.stem}_seedvr2_{suffix_num}.mp4"
                        dest_path = output_dir / dest_name
                        suffix_num += 1
                    shutil.copy2(src_out, dest_path)
                    outputs.append(dest_name)
                    video_reports.append({
                        "source": src_path.name,
                        "output": dest_name,
                        "src_size": [info["width"], info["height"]],
                        "target_size": [target_w, target_h],
                        "audio_preserved": info["has_audio"],
                    })
                    print(f"Thu output: {dest_name} ({dest_path.stat().st_size / 2**20:.1f} MiB)", flush=True)

        report = {
            "dit_model": args.dit_model,
            "vae_model": SEEDVR2_VAE_NAME,
            "short_edge": args.short_edge,
            "scale": args.scale,
            "color_correction": args.color_correction,
            "temporal_overlap": args.temporal_overlap,
            "frames_per_chunk": args.frames_per_chunk,
            "sageattention": sage_enabled,
            "ram_gib": ram_gib,
            "cache_none": cache_none,
            "seed": seed,
            "cuda_info": summary["cuda_info"],
            "models": summary["models"],
            "videos": video_reports,
            "outputs": outputs,
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (output_dir / "run-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        emit_progress(99, f"Hoàn tất SeedVR2 upscale {len(outputs)} MP4")
        print(f"Hoàn tất SeedVR2: {len(outputs)} MP4", flush=True)
    finally:
        h3.stop_comfyui(process, log_file)
        for temp_path in copied_inputs:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
