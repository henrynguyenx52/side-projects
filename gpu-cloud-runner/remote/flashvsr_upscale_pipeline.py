#!/usr/bin/env python3
"""ComfyUI FlashVSR v1.1 (default: tiny-long) video upscaler with audio preservation."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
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

FLASHVSR_NODE_REPO = "https://github.com/1038lab/ComfyUI-FlashVSR.git"
FLASHVSR_HF_BASE = "https://huggingface.co/1038lab/FlashVSR/resolve/main"
FLASHVSR_REQUIRED_FILES = (
    "FlashVSR1_1.safetensors",
    "Wan2.1_VAE.safetensors",
    "LQ_proj_in.safetensors",
    "TCDecoder.safetensors",
    "Prompt.safetensors",
)
FLASHVSR_MODE_LABELS = {
    "tiny-long": "Tiny Long (Low VRAM)",
    "tiny": "Tiny (Fast)",
    "full": "Full (Best Quality)",
}
MIN_FLASHVSR_FRAMES = 21


def build_flashvsr_model_specs():
    return {
        name: ("FlashVSR", f"{FLASHVSR_HF_BASE}/{name}")
        for name in FLASHVSR_REQUIRED_FILES
    }


def compute_target_dimensions(src_width, src_height, *, scale=4, short_edge=1080):
    """Return (target_w, target_h, needs_downscale) after FlashVSR upscaling."""
    if src_width <= 0 or src_height <= 0:
        raise ValueError("Kích thước video phải > 0")
    factor = 4 if int(scale) >= 4 else 2
    upscaled_w = src_width * factor
    upscaled_h = src_height * factor
    if not short_edge or int(short_edge) <= 0:
        return upscaled_w, upscaled_h, False
    upscaled_short = min(upscaled_w, upscaled_h)
    target_short = int(short_edge)
    if upscaled_short <= target_short:
        return upscaled_w, upscaled_h, False
    ratio = target_short / upscaled_short
    out_w = max(2, int(round((upscaled_w * ratio) / 2.0)) * 2)
    out_h = max(2, int(round((upscaled_h * ratio) / 2.0)) * 2)
    return out_w, out_h, (out_w, out_h) != (upscaled_w, upscaled_h)


def probe_video_info(video_path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_frames",
            "-show_entries",
            "stream=codec_type,width,height,nb_read_frames,nb_frames",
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
    raw_frames = video_stream.get("nb_read_frames") or video_stream.get("nb_frames") or 0
    frame_count = int(raw_frames) if str(raw_frames).isdigit() else 0
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return {
        "width": width,
        "height": height,
        "frame_count": frame_count,
        "has_audio": has_audio,
    }


def build_flashvsr_api_prompt(
    *,
    video_name,
    output_prefix,
    src_width,
    src_height,
    mode="tiny-long",
    scale=4,
    short_edge=1080,
    enable_tiling=True,
    tile_size=384,
    tile_overlap=48,
    color_fix=True,
    sage_enabled=True,
    precision="bf16",
    seed=1,
    has_audio=True,
):
    if mode not in FLASHVSR_MODE_LABELS:
        raise ValueError(f"FlashVSR mode không hợp lệ: {mode}")
    if precision not in ("bf16", "fp16"):
        raise ValueError(f"FlashVSR precision không hợp lệ: {precision}")
    factor = 4 if int(scale) >= 4 else 2
    target_w, target_h, needs_resize = compute_target_dimensions(
        src_width,
        src_height,
        scale=factor,
        short_edge=short_edge,
    )
    safe_seed = max(1, int(seed))

    flash_inputs = {
        "frames": ["4", 0],
        "model_version": FLASHVSR_MODE_LABELS[mode],
        "scale": factor,
        "enable_tiling": bool(enable_tiling),
        "tile_size": int(tile_size),
        "tile_overlap": int(tile_overlap),
        "speed_optimization": 2.0,
        "quality_boost": 2.0,
        "stability_level": 11,
        "color_fix": bool(color_fix),
        "vae_tiling": True,
        "unload_model": False,
        "sageattention": "enable" if sage_enabled else "disable",
        "device": "auto",
        "precision": precision,
        "seed": safe_seed,
    }
    if has_audio:
        flash_inputs["audio"] = ["4", 1]

    graph = {
        "3": {
            "class_type": "LoadVideo",
            "inputs": {"file": video_name},
        },
        "4": {
            "class_type": "GetVideoComponents",
            "inputs": {"video": ["3", 0]},
        },
        "10": {
            "class_type": "AILab_FlashVSR_Advanced",
            "inputs": flash_inputs,
        },
    }

    image_source = ["10", 0]
    if needs_resize:
        graph["11"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["10", 0],
                "upscale_method": "lanczos",
                "width": int(target_w),
                "height": int(target_h),
                "crop": "disabled",
            },
        }
        image_source = ["11", 0]

    create_video_inputs = {
        "images": image_source,
        "fps": ["4", 2],
        "bit_depth": 8,
        "color_space": "sRGB",
        "chroma_subsampling": "none",
    }
    if has_audio:
        create_video_inputs["audio"] = ["10", 1]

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


detect_system_ram_gib = installer.detect_system_ram_gib


def select_flashvsr_runtime_profile(
    cuda_info,
    *,
    sage_ready,
    tile_size=384,
    tile_overlap=48,
    precision="auto",
):
    """Select GPU-specific FlashVSR settings (T4/low-VRAM vs L4/high-VRAM)."""
    cap_raw = cuda_info.get("capability") or [0, 0]
    capability = (int(cap_raw[0]), int(cap_raw[1])) if len(cap_raw) >= 2 else (0, 0)
    vram_gib = float(cuda_info.get("vram_gib") or 0.0)
    is_t4_or_low_vram = (capability != (0, 0) and capability < (8, 0)) or (0 < vram_gib < 20.0)

    if is_t4_or_low_vram:
        resolved_precision = "fp16" if precision == "auto" else precision
        use_sage = False if (capability != (0, 0) and capability < (8, 0)) else bool(sage_ready)
        safe_tile_size = min(int(tile_size), 256)
        safe_tile_overlap = min(int(tile_overlap), 32, max(0, (safe_tile_size // 2) - 1))
        disable_dynamic_vram = True
        profile_name = "t4_low_vram"
    else:
        resolved_precision = "bf16" if precision == "auto" else precision
        use_sage = bool(sage_ready)
        safe_tile_size = int(tile_size)
        safe_tile_overlap = min(int(tile_overlap), max(0, (safe_tile_size // 2) - 1))
        disable_dynamic_vram = False
        profile_name = "l4_or_high_vram"

    return {
        "profile": profile_name,
        "is_low_vram": is_t4_or_low_vram,
        "capability": list(capability),
        "vram_gib": vram_gib,
        "precision": resolved_precision,
        "sageattention": use_sage,
        "tile_size": safe_tile_size,
        "tile_overlap": safe_tile_overlap,
        "disable_dynamic_vram": disable_dynamic_vram,
    }


def select_safe_flashvsr_scale(
    src_width,
    src_height,
    frame_count,
    *,
    requested_scale=4,
    short_edge=1080,
    ram_gib=0.0,
    is_low_vram=False,
):
    """Downgrade 4x to 2x when AILab_FlashVSR float32 tile buffers would OOM host RAM or are redundant on T4."""
    if int(requested_scale) < 4:
        return 2, None

    # Patched AILab_FlashVSR._tile allocates float16 canvas (6 B/px) + 1-ch float16 weights (2 B/px) = 8 B/px/frame.
    aligned_frames = max(int(frame_count or 0), MIN_FLASHVSR_FRAMES) + 8
    tile_ram_gib = aligned_frames * (src_width * 4) * (src_height * 4) * 8 / (1024 ** 3)
    estimated_total_ram_gib = tile_ram_gib + 8.0
    src_short = min(src_width, src_height)

    if ram_gib > 0 and estimated_total_ram_gib > ram_gib * 0.85:
        return 2, (
            f"4x cần ~{tile_ram_gib:.1f} GiB RAM cho buffer tile (máy có {ram_gib:.1f} GiB RAM); "
            "tự chuyển sang 2x để tránh OOM"
        )
    if is_low_vram and short_edge and int(short_edge) > 0 and src_short * 2 >= int(short_edge):
        return 2, (
            f"GPU VRAM thấp và 2x ({src_width * 2}×{src_height * 2}) đã đạt >= {int(short_edge)}p; "
            "tự dùng 2x cho nhanh và nhẹ"
        )
    return 4, None


def patch_flashvsr_node(node_dir):
    """Patch ComfyUI-FlashVSR for non-Ampere SageAttention gating and low-RAM float16 tile blending."""
    dit_path = node_dir / "FlashVSR" / "models" / "wan_video_dit.py"
    if dit_path.is_file():
        text = dit_path.read_text(encoding="utf-8")
        updated = text
        old_block = "    from sageattention import sageattn\n    SAGE_ATTN_AVAILABLE = True"
        new_block = (
            "    if os.environ.get(\"FLASHVSR_DISABLE_SAGE\") == \"1\":\n"
            "        raise ModuleNotFoundError(\"disabled by FLASHVSR_DISABLE_SAGE\")\n"
            "    from sageattention import sageattn\n"
            "    SAGE_ATTN_AVAILABLE = True"
        )
        if "FLASHVSR_DISABLE_SAGE" not in updated:
            if "import os\n" not in updated:
                updated = "import os\n" + updated
            if old_block in updated:
                updated = updated.replace(old_block, new_block, 1)
        if "    elif SAGE_ATTN_AVAILABLE:\n" in updated:
            updated = updated.replace(
                "    elif SAGE_ATTN_AVAILABLE:\n",
                "    elif enable_sageattention and SAGE_ATTN_AVAILABLE:\n",
                1,
            )
        if updated != text:
            dit_path.write_text(updated, encoding="utf-8")

    node_py = node_dir / "AILab_FlashVSR.py"
    if node_py.is_file():
        node_text = node_py.read_text(encoding="utf-8")
        node_updated = node_text
        replacements = (
            (
                "    canvas = torch.zeros((nf, oh, ow, C), dtype=torch.float32)\n"
                "    weights = torch.zeros_like(canvas)",
                "    canvas = torch.zeros((nf, oh, ow, C), dtype=torch.float16)\n"
                "    weights = torch.zeros((nf, oh, ow, 1), dtype=torch.float16)",
            ),
            (
                "            canvas[:, oy1:oy2, ox1:ox2, :] += tres * mask\n"
                "            weights[:, oy1:oy2, ox1:ox2, :] += mask",
                "            canvas[:, oy1:oy2, ox1:ox2, :] += (tres * mask).to(torch.float16)\n"
                "            weights[:, oy1:oy2, ox1:ox2, :] += mask.to(torch.float16)",
            ),
            (
                "    weights[weights == 0] = 1.0\n"
                "    return canvas / weights",
                "    weights[weights == 0] = 1.0\n"
                "    canvas.div_(weights)\n"
                "    del weights\n"
                "    return canvas",
            ),
        )
        for old_snippet, new_snippet in replacements:
            if old_snippet in node_updated:
                node_updated = node_updated.replace(old_snippet, new_snippet, 1)
        if node_updated != node_text:
            node_py.write_text(node_updated, encoding="utf-8")


def ensure_flashvsr_node(comfyui):
    node_dir = comfyui / "custom_nodes" / "ComfyUI-FlashVSR"
    if not (node_dir / "AILab_FlashVSR.py").is_file():
        if node_dir.exists():
            shutil.rmtree(node_dir)
        node_dir.parent.mkdir(parents=True, exist_ok=True)
        installer.run(["git", "clone", "--depth", "1", FLASHVSR_NODE_REPO, str(node_dir)])

    patch_flashvsr_node(node_dir)

    marker = node_dir / ".flashvsr-deps-ok"
    if not marker.is_file():
        packages = ["einops>=0.6.0", "huggingface_hub>=0.19.0", "safetensors>=0.4.0", "pillow>=9.5.0"]
        if shutil.which("uv"):
            installer.run(["uv", "pip", "install", "--python", sys.executable, *packages])
        else:
            installer.run([sys.executable, "-m", "pip", "install", *packages])
        marker.write_text("ok\n", encoding="utf-8")


def ensure_flashvsr_comfyui(comfyui, output_dir, timings):
    emit_progress(12, "Kiểm tra ComfyUI, PyTorch & ComfyUI-FlashVSR")
    with installer.record_stage(timings, "pytorch"):
        installer.ensure_torch(sys.executable)
    with installer.record_stage(timings, "dependencies_git"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            tools_fut = pool.submit(installer.ensure_system_tools)
            need_sync = not (comfyui / "main.py").is_file()
            git_fut = pool.submit(installer.sync_comfyui_repository, comfyui) if need_sync else None
            tools_fut.result()
            if git_fut is not None:
                git_fut.result()
        ensure_flashvsr_node(comfyui)

    cuda_info = installer.detect_cuda_environment(sys.executable)
    models = build_flashvsr_model_specs()
    emit_progress(20, f"Kiểm tra ổ đĩa trước khi tải {len(models)} file FlashVSR v1.1")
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
    parser = argparse.ArgumentParser(description="ComfyUI FlashVSR v1.1 Video Upscaler")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--mode", choices=list(FLASHVSR_MODE_LABELS), default="tiny-long")
    parser.add_argument("--scale", type=int, choices=[2, 4], default=4)
    parser.add_argument("--short-edge", type=int, default=1080)
    parser.add_argument("--precision", choices=["auto", "bf16", "fp16"], default="auto")
    parser.add_argument("--tile-size", type=int, default=384)
    parser.add_argument("--tile-overlap", type=int, default=48)
    parser.add_argument("--no-tiling", action="store_true")
    parser.add_argument("--no-color-fix", action="store_true")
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

    video_infos = []
    for path in input_paths:
        info = probe_video_info(path)
        if info["frame_count"] and info["frame_count"] < MIN_FLASHVSR_FRAMES:
            raise RuntimeError(
                f"FlashVSR yêu cầu tối thiểu {MIN_FLASHVSR_FRAMES} frames, nhưng {path.name} chỉ có {info['frame_count']} frames."
            )
        video_infos.append(info)

    timings = {}
    with installer.record_stage(timings, "setup"):
        summary = ensure_flashvsr_comfyui(comfyui, output_dir, timings)

    ram_gib = detect_system_ram_gib()
    profile = select_flashvsr_runtime_profile(
        summary["cuda_info"],
        sage_ready=bool(summary.get("sageattention", False)),
        tile_size=args.tile_size,
        tile_overlap=args.tile_overlap,
        precision=args.precision,
    )
    sage_enabled = profile["sageattention"]
    vram_gib = profile["vram_gib"]
    seed = args.seed if args.seed >= 1 else random.SystemRandom().randint(1, 2**31 - 1)
    color_fix = not args.no_color_fix
    enable_tiling = not args.no_tiling

    print(
        f"Profile FlashVSR: {profile['profile']} · GPU={summary['cuda_info'].get('gpu_name') or 'unknown'} "
        f"(cap={profile['capability']}, VRAM={vram_gib:.1f} GiB, RAM={ram_gib:.1f} GiB) · "
        f"precision={profile['precision']} · sage={sage_enabled} · tile={profile['tile_size']}/{profile['tile_overlap']} · "
        f"dynamic_vram={not profile['disable_dynamic_vram']}",
        flush=True,
    )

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
        attn_label = "SageAttention" if sage_enabled else "PyTorch SDPA"
        vram_label = "static VRAM" if profile["disable_dynamic_vram"] else "DynamicVRAM"
        emit_progress(46, f"Khởi động ComfyUI ({attn_label} · {profile['precision']} · {vram_label})")
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = h3.start_comfyui(
                comfyui,
                port,
                comfy_log,
                vram_gib=vram_gib,
                use_sage_attention=sage_enabled,
                disable_dynamic_vram=profile["disable_dynamic_vram"],
                extra_env=None if sage_enabled else {"FLASHVSR_DISABLE_SAGE": "1"},
            )

        total_videos = len(input_paths)
        with installer.record_stage(timings, "upscale"):
            for idx, (src_path, info) in enumerate(zip(input_paths, video_infos), 1):
                effective_scale, scale_note = select_safe_flashvsr_scale(
                    info["width"],
                    info["height"],
                    info["frame_count"],
                    requested_scale=args.scale,
                    short_edge=args.short_edge,
                    ram_gib=ram_gib,
                    is_low_vram=profile["is_low_vram"],
                )
                if scale_note:
                    print(f"[{idx}/{total_videos}] {scale_note}", flush=True)
                target_w, target_h, _ = compute_target_dimensions(
                    info["width"],
                    info["height"],
                    scale=effective_scale,
                    short_edge=args.short_edge,
                )
                input_name = f"gpu-cloud-runner-{job_tag}-fvsr{idx}{src_path.suffix.lower() or '.mp4'}"
                comfy_in = comfy_input_root / input_name
                shutil.copy2(src_path, comfy_in)
                copied_inputs.append(comfy_in)

                rel_dir = Path("gpu-cloud-runner") / job_tag / f"fvsr_{idx:02d}"
                api_prompt = build_flashvsr_api_prompt(
                    video_name=input_name,
                    output_prefix=(rel_dir / f"{src_path.stem}_flashvsr").as_posix(),
                    src_width=info["width"],
                    src_height=info["height"],
                    mode=args.mode,
                    scale=effective_scale,
                    short_edge=args.short_edge,
                    enable_tiling=enable_tiling,
                    tile_size=profile["tile_size"],
                    tile_overlap=profile["tile_overlap"],
                    color_fix=color_fix,
                    sage_enabled=sage_enabled,
                    precision=profile["precision"],
                    seed=seed,
                    has_audio=info["has_audio"],
                )
                if idx == 1:
                    (output_dir / "flashvsr-api-prompt.json").write_text(
                        json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    )

                base_pct = 50 + round(((idx - 1) / max(1, total_videos)) * 42)
                emit_progress(base_pct, f"FlashVSR ({idx}/{total_videos}): {src_path.name} → {target_w}×{target_h}")
                print(
                    f"[{idx}/{total_videos}] FlashVSR {args.mode} · {effective_scale}x ({profile['precision']}) · {src_path.name} "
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
                    dest_name = f"{src_path.stem}_flashvsr.mp4" if len(sources) == 1 else src_out.name
                    dest_path = output_dir / dest_name
                    suffix_num = 2
                    while dest_path.exists():
                        dest_name = f"{src_path.stem}_flashvsr_{suffix_num}.mp4"
                        dest_path = output_dir / dest_name
                        suffix_num += 1
                    shutil.copy2(src_out, dest_path)
                    outputs.append(dest_name)
                    video_reports.append({
                        "source": src_path.name,
                        "output": dest_name,
                        "scale": effective_scale,
                        "src_size": [info["width"], info["height"]],
                        "target_size": [target_w, target_h],
                        "audio_preserved": info["has_audio"],
                    })
                    print(f"Thu output: {dest_name} ({dest_path.stat().st_size / 2**20:.1f} MiB)", flush=True)

        report = {
            "mode": args.mode,
            "profile": profile,
            "ram_gib": ram_gib,
            "scale": args.scale,
            "short_edge": args.short_edge,
            "enable_tiling": enable_tiling,
            "color_fix": color_fix,
            "sageattention": sage_enabled,
            "precision": profile["precision"],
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
        emit_progress(99, f"Hoàn tất FlashVSR upscale {len(outputs)} MP4")
        print(f"Hoàn tất FlashVSR: {len(outputs)} MP4", flush=True)
    finally:
        h3.stop_comfyui(process, log_file)
        for temp_path in copied_inputs:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
