#!/usr/bin/env python3
"""Run MiniMax H3 Character Swap (Ref2VA + AddGuide + Prop Preservation) on ComfyUI."""

import argparse
import json
import math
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

SWAP_BASE_SHORT_EDGE = 544
SWAP_MAX_PIXELS = 544 * 960
DEFAULT_SWAP_DURATION_SECONDS = 5.0
DEFAULT_SWAP_STEPS = 8
DEFAULT_SWAP_LORA_STRENGTH = 1.0


def adapt_swap_canvas(width, height, max_pixels=SWAP_MAX_PIXELS):
    """Snap source dimensions to multiples of 32 within max_pixels without distorting aspect ratio."""
    if width <= 0 or height <= 0:
        raise ValueError("Kích thước video phải > 0")
    area = width * height
    if area <= max_pixels and width >= h3.CANVAS_MULTIPLE and height >= h3.CANVAS_MULTIPLE:
        nom_w, nom_h = float(width), float(height)
    else:
        scale = math.sqrt(max_pixels / area)
        nom_w, nom_h = width * scale, height * scale

    out_w = max(h3.CANVAS_MULTIPLE, round(nom_w / h3.CANVAS_MULTIPLE) * h3.CANVAS_MULTIPLE)
    out_h = max(h3.CANVAS_MULTIPLE, round(nom_h / h3.CANVAS_MULTIPLE) * h3.CANVAS_MULTIPLE)
    while out_w * out_h > max_pixels and max(out_w, out_h) > h3.CANVAS_MULTIPLE:
        err_w = abs(((out_w - h3.CANVAS_MULTIPLE) / out_h) - (width / height)) if out_w > h3.CANVAS_MULTIPLE else float("inf")
        err_h = abs((out_w / (out_h - h3.CANVAS_MULTIPLE)) - (width / height)) if out_h > h3.CANVAS_MULTIPLE else float("inf")
        if err_w <= err_h:
            out_w -= h3.CANVAS_MULTIPLE
        else:
            out_h -= h3.CANVAS_MULTIPLE
    return int(out_w), int(out_h)


def resolve_swap_dimensions(width, height, source_video_width, source_video_height, ratio="", max_pixels=SWAP_MAX_PIXELS):
    if width > 0 and height > 0:
        return (
            max(h3.CANVAS_MULTIPLE, round(width / h3.CANVAS_MULTIPLE) * h3.CANVAS_MULTIPLE),
            max(h3.CANVAS_MULTIPLE, round(height / h3.CANVAS_MULTIPLE) * h3.CANVAS_MULTIPLE),
        )
    if ratio:
        parts = ratio.strip().split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() and int(parts[0]) > 0 and int(parts[1]) > 0:
            return adapt_swap_canvas(int(parts[0]) * 100, int(parts[1]) * 100, max_pixels=max_pixels)
    return adapt_swap_canvas(source_video_width, source_video_height, max_pixels=max_pixels)


def fit_frame_count(target_seconds, available_seconds):
    """Choose a valid MiniMax H3 17n+5 frame count fitting within available_seconds."""
    target_seconds = max(0.25, min(20.0, float(target_seconds)))
    desired = h3.duration_to_frame_count(target_seconds)
    max_frames = int(math.floor((max(0.0, float(available_seconds)) + (0.5 / h3.FPS)) * h3.FPS))
    if max_frames < 5:
        raise RuntimeError(
            f"Đoạn video còn lại quá ngắn ({available_seconds:.2f}s); cần tối thiểu {5 / h3.FPS:.2f}s (5 frame ở {h3.FPS} fps)."
        )
    if desired <= max_frames:
        return desired
    # Snap down to largest 17k + 5 <= max_frames.
    k = (max_frames - 5) // 17
    return max(5, 17 * k + 5)


def probe_video(video_path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-show_entries",
            "stream=codec_type,width,height,duration",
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
    raw_duration = (payload.get("format") or {}).get("duration") or video_stream.get("duration") or 0
    duration = float(raw_duration)
    if duration <= 0:
        raise RuntimeError(f"Không đọc được thời lượng video: {video_path}")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return {
        "width": width,
        "height": height,
        "duration": duration,
        "has_audio": has_audio,
    }


def prepare_guide_video(
    source_video,
    dest_video,
    *,
    start_seconds,
    duration_seconds,
    width,
    height,
    has_audio,
):
    """Trim and normalize guide video to 24 fps CFR matching target dimensions."""
    vf = (
        f"fps={h3.FPS},"
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,"
        "setsar=1"
    )
    cmd = ["ffmpeg", "-y"]
    if start_seconds > 0:
        cmd += ["-ss", f"{start_seconds:.6f}"]
    cmd += ["-t", f"{duration_seconds:.6f}", "-i", str(source_video)]
    if not has_audio:
        cmd += ["-f", "lavfi", "-t", f"{duration_seconds:.6f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    cmd += [
        "-map", "0:v:0",
        "-map", "0:a:0" if has_audio else "1:a:0",
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "12",
        "-pix_fmt", "yuv420p",
        "-r", str(h3.FPS),
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-ac", "2",
        "-shortest",
        str(dest_video),
    ]
    subprocess.run(cmd, check=True)


def build_prop_preservation_clause(prop_description=""):
    clean_prop = str(prop_description or "").strip()
    if clean_prop:
        target = f"every original object held by that person, especially {clean_prop},"
    else:
        target = "every original object held by that person"
    return (
        f"Replace only the selected person. Preserve {target} throughout the entire shot. "
        "Keep each object's original shape, size, color, material, texture, orientation, trajectory and timing. "
        "Maintain the original grip, finger contact, occlusion and interaction between the hands and the objects. "
        "Do not replace, remove, duplicate or redesign any held object. "
        "Preserve the original environment, lighting, camera movement and framing."
    )


def build_character_swap_prompt(user_prompt="", prop_description="", num_refs=1):
    """Build a MiniMax H3 v1.1 body_swap prompt with prop-preservation instructions."""
    raw = h3.normalize_ref_prompt(str(user_prompt or "").strip())
    prop_clause = build_prop_preservation_clause(prop_description)
    if raw.lower().startswith("body_swap:"):
        if prop_description and prop_description.strip().lower() not in raw.lower():
            return f"{raw} {prop_clause}"
        if "preserve every original object" not in raw.lower():
            return f"{raw} {prop_clause}"
        return raw

    ref_note = "<Picture 1> and <Picture 2>" if num_refs >= 2 else "<Picture 1>"
    if raw:
        details = raw.rstrip(".")
    else:
        details = (
            "person matching the exact face, facial features, skin tone, hair, body proportions, "
            "outfit and accessories"
        )
    return (
        f"body_swap: subject_definitions: <Subject 1> is the {details} shown in {ref_note}, "
        "whose identity, face, head, hair or fur, skin, body shape, proportions and clothing define the character "
        "in the target video. The guide video provides the scene and the performance: its background, environment, "
        "lighting, camera, framing, body pose, hand and arm movement, head rotation, gaze direction, lip movement "
        "and facial expression, frame by frame; only the main subject of the guide video is replaced: its face, "
        "hair, body and clothing become <Subject 1>.  "
        "summary: [video generation + reference] Replace the guide subject with <Subject 1>, keeping the scene, "
        "camera and the complete motion and performance of the guide video.  "
        "detailed_description: [Shot 1] <Subject 1> takes the exact place of the guide subject and moves with the "
        "same timing, body pose, gestures, head motion, gaze, speech and facial expressions, while keeping the "
        f"complete identity from {ref_note}: facial structure, hair or fur, skin, body shape and clothing stay "
        "stable in every frame. The background, lighting, colors and camera of the guide video are preserved. "
        f"Prevent identity drift, clothing changes, texture crawling and flicker. {prop_clause}"
    )


def build_character_swap_api_prompt(
    *,
    precision,
    prompt,
    width,
    height,
    length,
    steps,
    seed,
    output_prefix,
    guide_video_name,
    ref_image_names,
    ref_size="match",
    swap_lora_strength=DEFAULT_SWAP_LORA_STRENGTH,
):
    refs = list(ref_image_names or [])
    if not refs:
        raise ValueError("MiniMax H3 Character Swap cần ít nhất 1 ảnh nhân vật")
    if len(refs) > 9:
        raise ValueError("MiniMax H3 Character Swap nhận tối đa 9 ảnh tham chiếu")
    profile = installer.PRECISION_PROFILES[precision]
    graph = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": profile["ref2va"],
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": installer.TEXT_ENCODER_NAME,
                "type": "minimax",
                "device": "default",
            },
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": installer.VIDEO_VAE_FP16_NAME},
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": installer.AUDIO_VAE_NAME},
        },
        "5": {
            "class_type": "MiniMaxH3SigmaShift",
            "inputs": {
                "model": ["1", 0],
                "shift_video": 12.0,
                "shift_audio": 3.0,
            },
        },
        "6": {
            "class_type": "LoadVideo",
            "inputs": {"file": guide_video_name},
        },
        "7": {
            "class_type": "GetVideoComponents",
            "inputs": {"video": ["6", 0]},
        },
    }

    r2v_inputs = {
        "clip": ["2", 0],
        "vae": ["3", 0],
        "audio_vae": ["4", 0],
        "prompt": h3.normalize_ref_prompt(prompt),
        "width": int(width),
        "height": int(height),
        "length": int(length),
        "ref_image_size": ref_size if ref_size in ("match", "max") else "match",
    }
    for idx, image_name in enumerate(refs):
        node_id = str(30 + idx)
        graph[node_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": image_name},
        }
        r2v_inputs[f"ref_images.ref_image_{idx}"] = [node_id, 0]

    graph["8"] = {
        "class_type": "MiniMaxH3ReferenceToVideo",
        "inputs": r2v_inputs,
    }
    graph["21"] = {
        "class_type": "EmptyMiniMaxH3LatentAV",
        "inputs": {
            "width": int(width),
            "height": int(height),
            "length": int(length),
        },
    }
    graph["18"] = {
        "class_type": "MiniMaxH3AddGuide",
        "inputs": {
            "positive": ["8", 0],
            "latent": ["21", 0],
            "vae": ["3", 0],
            "audio_vae": ["4", 0],
            "audio": ["7", 1],
            "image": ["7", 0],
            "frame_idx": 0,
        },
    }
    graph["22"] = {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
            "model": ["5", 0],
            "lora_name": installer.DMD_TURBO_LORA_REF2V_NAME,
            "strength_model": 1.0,
        },
    }
    graph["23"] = {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
            "model": ["22", 0],
            "lora_name": installer.CHARACTER_SWAP_LORA_NAME,
            "strength_model": float(swap_lora_strength),
        },
    }
    graph["9"] = {
        "class_type": "RandomNoise",
        "inputs": {"noise_seed": int(seed)},
    }
    graph["10"] = {
        "class_type": "CFGGuider",
        "inputs": {
            "model": ["23", 0],
            "positive": ["18", 0],
            "negative": ["18", 0],
            "cfg": 1.0,
        },
    }
    graph["11"] = {
        "class_type": "KSamplerSelect",
        "inputs": {"sampler_name": "euler"},
    }
    graph["12"] = {
        "class_type": "BasicScheduler",
        "inputs": {
            "model": ["23", 0],
            "scheduler": "simple",
            "steps": int(steps),
            "denoise": 1.0,
        },
    }
    graph["13"] = {
        "class_type": "SamplerCustomAdvanced",
        "inputs": {
            "noise": ["9", 0],
            "guider": ["10", 0],
            "sampler": ["11", 0],
            "sigmas": ["12", 0],
            "latent_image": ["21", 0],
        },
    }
    graph["24"] = {
        "class_type": "LTXVSeparateAVLatent",
        "inputs": {"av_latent": ["13", 0]},
    }
    graph["14"] = {
        "class_type": "VAEDecode",
        "inputs": {
            "samples": ["24", 0],
            "vae": ["3", 0],
        },
    }
    graph["16"] = {
        "class_type": "CreateVideo",
        "inputs": {
            "images": ["14", 0],
            "audio": ["7", 1],
            "fps": float(h3.FPS),
            "bit_depth": 8,
            "color_space": "sRGB",
            "chroma_subsampling": "none",
        },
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


def parse_args():
    parser = argparse.ArgumentParser(description="MiniMax H3 Character Swap (Prop Preservation) Runner")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--images", nargs="+", required=True)
    parser.add_argument("--video", nargs="+", required=True)
    parser.add_argument("--prompt", default="")
    parser.add_argument("--prop", default="")
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument("--duration", type=float, default=DEFAULT_SWAP_DURATION_SECONDS)
    parser.add_argument("--steps", type=int, default=DEFAULT_SWAP_STEPS)
    parser.add_argument("--swap-strength", type=float, default=DEFAULT_SWAP_LORA_STRENGTH)
    parser.add_argument("--precision", choices=["auto", "int8", "fp8"], default="auto")
    parser.add_argument("--ref-size", choices=["match", "max"], default="match")
    parser.add_argument("--ratio", default="")
    parser.add_argument("--width", type=int, default=0)
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--max-pixels", type=int, default=SWAP_MAX_PIXELS)
    parser.add_argument("--seed", type=int, default=-1)
    parser.add_argument("--port", type=int, default=8190)
    return parser.parse_args()


def main():
    args = parse_args()
    skip_setup = os.environ.get("MINIMAX_H3_SKIP_SETUP") == "1"

    if len(args.images) > 9:
        raise RuntimeError("MiniMax H3 Character Swap chỉ nhận tối đa 9 ảnh nhân vật")
    image_paths = [Path(item).expanduser().resolve() for item in args.images]
    for path in image_paths:
        if not path.is_file():
            raise RuntimeError(f"Không tìm thấy ảnh nhân vật: {path}")

    if len(args.video) != 1:
        raise RuntimeError("MiniMax H3 Character Swap cần đúng 1 video reference")
    video_path = Path(args.video[0]).expanduser().resolve()
    if not video_path.is_file():
        raise RuntimeError(f"Không tìm thấy video reference: {video_path}")

    start_seconds = max(0.0, float(args.start or 0.0))
    if not 0.0 <= float(args.swap_strength) <= 2.0:
        raise RuntimeError("--swap-strength phải nằm trong khoảng 0.0–2.0")

    comfyui = Path(args.comfyui).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    timings = {}
    with installer.record_stage(timings, "setup"):
        summary = installer.install_all(
            comfyui,
            output_dir,
            precision=args.precision,
            include_turbo=False,
            include_character_swap=True,
            task="ref2va",
            timings=timings,
            skip_setup=skip_setup,
        )

    precision = summary["precision"]
    sage_enabled = bool(summary.get("sageattention", True))
    vram_gib = float(summary["cuda_info"].get("vram_gib") or 0.0)

    video_meta = probe_video(video_path)
    if start_seconds >= video_meta["duration"]:
        raise RuntimeError(
            f"Thời điểm bắt đầu (--start {start_seconds:.2f}s) vượt quá độ dài video ({video_meta['duration']:.2f}s)"
        )
    available_seconds = video_meta["duration"] - start_seconds
    length = fit_frame_count(args.duration, available_seconds)
    clip_seconds = length / h3.FPS
    width, height = resolve_swap_dimensions(
        args.width,
        args.height,
        video_meta["width"],
        video_meta["height"],
        ratio=args.ratio,
        max_pixels=args.max_pixels,
    )
    steps = max(1, int(args.steps or DEFAULT_SWAP_STEPS))
    seed = args.seed if args.seed >= 0 else random.SystemRandom().randint(1, 2**53 - 1)
    prompt_text = build_character_swap_prompt(args.prompt, args.prop, num_refs=len(image_paths))

    job_tag = output_dir.parent.name.replace("/", "_")
    comfy_input_root = comfyui / "input"
    comfy_input_root.mkdir(parents=True, exist_ok=True)
    copied_inputs = []
    ref_image_names = []
    for idx, path in enumerate(image_paths):
        target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-swap-ref{idx}{path.suffix.lower() or '.png'}"
        shutil.copy2(path, target)
        copied_inputs.append(target)
        ref_image_names.append(target.name)

    guide_target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-swap-guide.mp4"
    emit_progress(44, f"Chuẩn hoá guide video ({width}x{height} · {length}f @ {h3.FPS}fps)")
    with installer.record_stage(timings, "prepare_guide"):
        prepare_guide_video(
            video_path,
            guide_target,
            start_seconds=start_seconds,
            duration_seconds=clip_seconds,
            width=width,
            height=height,
            has_audio=video_meta["has_audio"],
        )
    copied_inputs.append(guide_target)

    relative_output = Path("gpu-cloud-runner") / job_tag
    api_prompt = build_character_swap_api_prompt(
        precision=precision,
        prompt=prompt_text,
        width=width,
        height=height,
        length=length,
        steps=steps,
        seed=seed,
        output_prefix=(relative_output / "MINIMAX_H3_CHARACTER_SWAP").as_posix(),
        guide_video_name=guide_target.name,
        ref_image_names=ref_image_names,
        ref_size=args.ref_size,
        swap_lora_strength=args.swap_strength,
    )
    (output_dir / "minimax-h3-character-swap-api-prompt.json").write_text(
        json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"MiniMax H3 Character Swap · {precision.upper()} · {width}x{height} · {length} frames "
        f"({clip_seconds:.2f}s từ {start_seconds:.2f}s @ {h3.FPS}fps) · {steps} steps · "
        f"swap_lora={args.swap_strength:.2f} · seed={seed} · refs={len(ref_image_names)}",
        flush=True,
    )

    port = h3.reserve_port(args.port)
    comfy_log = output_dir / "comfyui.log"
    process = None
    log_file = None
    try:
        attn_label = "SageAttention + expandable CUDA" if sage_enabled else "PyTorch SDPA + expandable CUDA"
        emit_progress(46, f"Khởi động ComfyUI ({attn_label})")
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = h3.start_comfyui(
                comfyui, port, comfy_log, vram_gib=vram_gib, use_sage_attention=sage_enabled
            )
        try:
            with installer.record_stage(timings, "render"):
                h3.run_api_prompt(port, api_prompt, steps)
        except Exception as error:
            if log_file is not None:
                log_file.flush()
            tail = comfy_log.read_text(encoding="utf-8", errors="replace")[-8000:] if comfy_log.is_file() else ""
            suffix = f"\n--- ComfyUI log tail ---\n{tail}" if tail else ""
            raise RuntimeError(f"{error}{suffix}") from error

        sources = h3.find_outputs(comfyui, relative_output)
        outputs = []
        with installer.record_stage(timings, "collect_outputs"):
            for source in sources:
                destination = output_dir / source.name
                shutil.copy2(source, destination)
                outputs.append(destination.name)
                print(f"Thu output: {destination.name} ({destination.stat().st_size / 2**20:.1f} MiB)", flush=True)

        report = {
            "task": "character_swap",
            "setup_skipped": skip_setup,
            "precision": precision,
            "sageattention": sage_enabled,
            "width": width,
            "height": height,
            "length_frames": length,
            "fps": h3.FPS,
            "start_seconds": start_seconds,
            "clip_seconds": round(clip_seconds, 4),
            "steps": steps,
            "swap_lora_strength": float(args.swap_strength),
            "seed": seed,
            "guide_video": video_path.name,
            "ref_images": [p.name for p in image_paths],
            "prop_description": args.prop,
            "outputs": outputs,
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (output_dir / "run-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Hoàn tất MiniMax H3 Character Swap: {len(outputs)} MP4", flush=True)
    finally:
        h3.stop_comfyui(process, log_file)
        for temp_path in copied_inputs:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
