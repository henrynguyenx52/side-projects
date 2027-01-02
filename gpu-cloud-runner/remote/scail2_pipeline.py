#!/usr/bin/env python3
"""Prepare inputs, run the SCAIL2 UI workflow on ComfyUI, and collect MP4 output."""

import argparse
import copy
import gc
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen


VIDEO_NODE_ID = 41
IMAGE_NODE_ID = 42
REFERENCE_RESIZE_NODE_ID = 17
FACE_IMAGE_NODE_ID = 55
REFERENCE_PACK_NODE_ID = 34
SAM_MODEL_NODE_ID = 28
SAM_COND_NODE_ID = 3
SIMPLE_VIDEO_NODE_ID = 21
CHUNK_FFN_NODE_ID = 19
MODEL_SAMPLING_NODE_ID = 11
SOURCE_FPS_NODE_ID = 32
SAM3_TRACK_NODE_ID = 9
DPO_LORA_NODE_ID = 23
LIGHTX2V_LORA_NODE_ID = 29
SCHEDULER_NODE_ID = 45
SCENE_LOAD_TITLE = "SCENE / BACKGROUND IMAGE | scene_image"
SCENE_RESIZE_TITLE = "SCENE IMAGE | 1024 max, preserve original aspect"
SCENE_SAM_BUILDER_TITLE = "SCENE REF SAM3 | cutout subject onto scene_image"
SOL_ATTN_TITLE = "SOL-ATTN SPARSE ATTENTION | training-free speedup"
DEFAULT_SOL_TAU = 1.2
DEFAULT_SOL_START_PERCENT = 0.0
DEFAULT_SOL_END_PERCENT = 0.74
DEFAULT_SOL_DENSE_BLOCKS = "0, 1, 38, 39"
DEFAULT_SOL_MIN_TOKENS = 12288
DEFAULT_SOL_EXTRA_TOKENS = 256
SOL_ATTN_SINK_HOOK_FILENAME = "scail2_sol_attn_sinks.py"
SOL_ATTN_SINK_HOOK_SOURCE = '''"""Expose SCAILWanModel reference tokens as exact Sol-Attn sinks in ComfyUI."""
from __future__ import annotations

import logging


class _ScailSolLayout:
    __slots__ = ("seq_len", "segments")

    def __init__(self, ref_tokens: int, total_tokens: int):
        self.seq_len = int(total_tokens)
        self.segments = (
            (0, int(ref_tokens), "ref"),
            (int(ref_tokens), int(total_tokens), "video"),
        )


_LAYOUT_CACHE: dict[tuple[int, int], _ScailSolLayout] = {}


def _get_layout(ref_tokens: int, total_tokens: int) -> _ScailSolLayout:
    key = (int(ref_tokens), int(total_tokens))
    layout = _LAYOUT_CACHE.get(key)
    if layout is None:
        layout = _ScailSolLayout(ref_tokens, total_tokens)
        _LAYOUT_CACHE[key] = layout
    return layout


def _patch_tokens(tensor, patch_size) -> int:
    if tensor is None or getattr(tensor, "ndim", 0) < 5:
        return 0
    pt, ph, pw = patch_size
    return (
        (int(tensor.shape[2]) // int(pt))
        * (int(tensor.shape[3]) // int(ph))
        * (int(tensor.shape[4]) // int(pw))
    )


def install_scail2_sol_attn_sink_patch() -> bool:
    try:
        import comfy.ldm.wan.model as wan_model
    except Exception as exc:
        logging.warning("[SCAIL2-SolSinks] Could not import comfy.ldm.wan.model: %s", exc)
        return False

    model_cls = getattr(wan_model, "SCAILWanModel", None)
    original = getattr(model_cls, "forward_orig", None)
    if model_cls is None or original is None:
        return False
    if getattr(original, "_gcr_sol_attn_sink_patch", False):
        return True

    def patched_forward_orig(
        self,
        x,
        t,
        context,
        clip_fea=None,
        freqs=None,
        transformer_options=None,
        pose_latents=None,
        reference_latent=None,
        ref_mask_latents=None,
        sam_latents=None,
        **kwargs,
    ):
        options = transformer_options if isinstance(transformer_options, dict) else {}
        injected_layout = False
        if reference_latent is not None and "minimax_h3_layout" not in options:
            patch_size = getattr(self, "patch_size", (1, 2, 2))
            ref_tokens = _patch_tokens(reference_latent, patch_size)
            if ref_tokens > 0:
                total_tokens = (
                    ref_tokens
                    + _patch_tokens(x, patch_size)
                    + _patch_tokens(pose_latents, patch_size)
                )
                options["minimax_h3_layout"] = _get_layout(ref_tokens, total_tokens)
                injected_layout = True
        try:
            return original(
                self,
                x,
                t,
                context,
                clip_fea=clip_fea,
                freqs=freqs,
                transformer_options=options,
                pose_latents=pose_latents,
                reference_latent=reference_latent,
                ref_mask_latents=ref_mask_latents,
                sam_latents=sam_latents,
                **kwargs,
            )
        finally:
            if injected_layout:
                options.pop("minimax_h3_layout", None)

    patched_forward_orig._gcr_sol_attn_sink_patch = True
    model_cls.forward_orig = patched_forward_orig
    logging.info("[SCAIL2-SolSinks] Enabled exact Sol-Attn reference sinks for SCAILWanModel")
    return True


install_scail2_sol_attn_sink_patch()

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
'''
OUTPUT_NODE_ID = 44
MODEL_NODE_ID = 16
TRIM_NODE_ID = 48
RESIZE_NODE_ID = 49
LOW_MEMORY_MODEL = "wan2.1_14B_SCAIL_2_fp8_scaled.safetensors"
MAX_OUTPUT_FRAMES = 450
EXTENDED_OUTPUT_FRAMES = 600
EXTENDED_NATIVE_BOUND = 704
GUARDED_GENERATION_FRAMES = 453
HIGH_VRAM_AUTO_GIB = 32.0
PINNED_MEMORY_MIN_RAM_GIB = 48.0
BIREFNET_PORTRAIT_FILENAME = "birefnet-portrait.onnx"
BIREFNET_PORTRAIT_URL = (
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-portrait-epoch_150.onnx"
)
SCENE_COMPOSITE_COMPAT_SPECS = ("numpy<2.6", "numba>=0.64")


UPSCALE_PRESETS = (
    "lanczos",
    "none",
    "rtx_vsr_upscale",
    "relayvsr_x2_int8_convrot",
    "relayvsr_x2_original",
)


def parse_args():
    parser = argparse.ArgumentParser(description="SCAIL2 v4.6–v5.3 end-to-end runner")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--image", nargs="+", required=True)
    parser.add_argument("--scene-image", default=None)
    parser.add_argument("--video", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--port", type=int, default=8189)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--steps", type=int, default=None)
    parser.add_argument("--lightx2v-strength", type=float, default=None)
    parser.add_argument("--rife-fps", type=float, default=0.0)
    parser.add_argument("--sol-attn", action="store_true", default=False)
    parser.add_argument("--no-sol-attn", dest="sol_attn", action="store_false")
    parser.add_argument("--sol-tau", type=float, default=DEFAULT_SOL_TAU)
    parser.add_argument("--sol-start-percent", type=float, default=DEFAULT_SOL_START_PERCENT)
    parser.add_argument("--sol-end-percent", type=float, default=DEFAULT_SOL_END_PERCENT)
    parser.add_argument("--sol-dense-blocks", default=DEFAULT_SOL_DENSE_BLOCKS)
    parser.add_argument("--fast-fp8", action="store_true", default=False)
    parser.add_argument("--no-fast-fp8", dest="fast_fp8", action="store_false")
    parser.add_argument("--premerge-loras", action="store_true", default=False)
    parser.add_argument("--no-premerge-loras", dest="premerge_loras", action="store_false")
    parser.add_argument("--disable-dynamic-vram", action="store_true", default=None)
    parser.add_argument("--no-disable-dynamic-vram", dest="disable_dynamic_vram", action="store_false")
    parser.add_argument("--bypass-chunk-ffn", action="store_true", default=None)
    parser.add_argument("--no-bypass-chunk-ffn", dest="bypass_chunk_ffn", action="store_false")
    parser.add_argument("--pinned-memory", action="store_true", default=None)
    parser.add_argument("--no-pinned-memory", dest="pinned_memory", action="store_false")
    parser.add_argument("--skip-setup", action="store_true", default=False)
    parser.add_argument("--no-scene-composite", dest="scene_composite", action="store_false", default=True)
    parser.add_argument(
        "--upscale-preset",
        choices=list(UPSCALE_PRESETS),
        default="lanczos",
    )
    parser.add_argument("--upscale-short-edge", type=int, default=0)
    parser.add_argument("--upscale-preserve-native", action="store_true")
    parser.add_argument("--upscale-rtx-quality", choices=["ultra", "high"], default="ultra")
    parser.add_argument("--upscale-rtx-size", choices=["short-edge", "portrait", "2x"], default="short-edge")
    parser.add_argument("--upscale-rtx-sharpen", action="store_true")
    return parser.parse_args()


def load_installer(script_dir):
    path = script_dir / "scail2_installer.py"
    spec = importlib.util.spec_from_file_location("scail2_installer", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Không load được installer: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def comfy_executable():
    beside_python = Path(sys.executable).resolve().parent / "comfy"
    if beside_python.is_file():
        return str(beside_python)
    command = shutil.which("comfy")
    return command or ""


def installation_ready(comfyui, installer):
    if not installer.environment_files_ready(comfyui):
        return False
    active_cache = installer.resolve_model_cache_dir() if hasattr(installer, "resolve_model_cache_dir") else None
    for filename, (directory, _url) in installer.MODEL_SPECS.items():
        if hasattr(installer, "resolve_model_locations"):
            _target, _comfy_dest, cached = installer.resolve_model_locations(
                comfyui, directory, filename, cache_dir=active_cache
            )
            if not cached:
                return False
        else:
            model = comfyui / "models" / directory / filename
            if not installer.model_cached(model):
                return False
    return installer.sageattention_ready(sys.executable)


def use_installed_setup(comfyui, installer, *, model_specs=None):
    hint = 'Tắt “Chạy thẳng (bỏ qua setup)” rồi chạy lại.'
    print("Chạy thẳng SCAIL2 (bỏ qua setup) · dùng ComfyUI và model có sẵn", flush=True)
    if not installer.environment_files_ready(comfyui) or not shutil.which("ffprobe"):
        raise RuntimeError(
            f"ComfyUI/custom nodes SCAIL2 tại {comfyui} hoặc ffmpeg/ffprobe chưa sẵn sàng. {hint}"
        )
    specs = model_specs if model_specs is not None else installer.MODEL_SPECS
    active_cache = installer.resolve_model_cache_dir() if hasattr(installer, "resolve_model_cache_dir") else None
    missing = []
    for filename, (directory, _url) in specs.items():
        if hasattr(installer, "resolve_model_locations"):
            _target, _comfy_dest, cached = installer.resolve_model_locations(
                comfyui, directory, filename, cache_dir=active_cache
            )
            if not cached:
                missing.append(f"{directory}/{filename}")
        else:
            model = comfyui / "models" / directory / filename
            if not installer.model_cached(model):
                missing.append(f"{directory}/{filename}")
    if missing:
        raise RuntimeError(
            f"Thiếu model SCAIL2 đã cài trong {comfyui / 'models'}: {', '.join(missing)}. {hint}"
        )


def ensure_installation(
    comfyui,
    workflow,
    output_dir,
    script_dir,
    installer,
    timings=None,
    *,
    skip_setup=False,
):
    if timings is None:
        timings = {}
    if skip_setup:
        use_installed_setup(comfyui, installer)
        return
    if installation_ready(comfyui, installer):
        print("SCAIL2 đã cài đủ; bỏ qua bước download model", flush=True)
        installer.check_model_disk_space(comfyui, {}, output_dir)
        return
    print("Thiếu thành phần SCAIL2; chạy installer song song trước khi render", flush=True)
    models = installer.workflow_models(workflow)
    installer.install_models(
        comfyui,
        {name: installer.MODEL_SPECS[name] for name in models},
        output_dir,
        timings,
    )


def video_has_audio(source):
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=index", "-of", "csv=p=0", str(source),
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    return probe.returncode == 0 and bool(probe.stdout.strip())


def video_frame_count(source):
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=nb_frames", "-of", "csv=p=0", str(source),
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    raw = probe.stdout.strip()
    if probe.returncode == 0 and raw.isdigit() and int(raw) > 0:
        return int(raw)
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(source),
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    raw = probe.stdout.strip()
    if probe.returncode == 0 and raw.isdigit() and int(raw) > 0:
        return int(raw)
    raise RuntimeError(f"Không đọc được số frame của video {source}: {probe.stderr.strip()}")


def build_ffmpeg_command(source, destination, has_audio, frame_cap=MAX_OUTPUT_FRAMES, decode_height=None, fps=30):
    command = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-i", str(source)]
    if has_audio:
        command += ["-map", "0:v:0", "-map", "0:a:0", "-af", "apad"]
    else:
        command += [
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-map", "0:v:0", "-map", "1:a:0",
        ]
    filters = [f"fps={int(fps)}"]
    if decode_height and decode_height > 0:
        # Match VHS_LoadVideo decode-time height cap so 416x736/448x800 crops keep full detail.
        filters.append(
            f"scale=w='trunc(iw*min(1,{decode_height}/ih)/2)*2':"
            f"h='trunc(min({decode_height},ih)/2)*2':flags=lanczos,setsar=1"
        )
    elif frame_cap == EXTENDED_OUTPUT_FRAMES:
        # Bound the input before ComfyUI materializes 600 RGB frames in RAM.
        bound = EXTENDED_NATIVE_BOUND
        filters.append(
            f"scale=w='min({bound},iw)':h='min({bound},ih)':"
            "force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1"
        )
    command += [
        "-vf", ",".join(filters), "-frames:v", str(frame_cap),
        "-c:v", "libx264", "-preset", "fast", "-crf", "16",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart", str(destination),
    ]
    return command


def normalize_video(source, destination, frame_cap=MAX_OUTPUT_FRAMES, decode_height=None, fps=30):
    print(f"Chuẩn hóa driving video: {int(fps)} FPS CFR, tối đa {frame_cap} frame (clip ngắn giữ nguyên thời lượng)", flush=True)
    has_audio = video_has_audio(source)
    print("Giữ audio gốc" if has_audio else "Video không có audio; thêm silent AAC track", flush=True)
    subprocess.run(build_ffmpeg_command(source, destination, has_audio, frame_cap, decode_height, fps=fps), check=True)
    if not destination.is_file() or destination.stat().st_size == 0:
        raise RuntimeError("FFmpeg không tạo được driving video đã chuẩn hóa")


def find_node(workflow, node_id, expected_type):
    for node in workflow.get("nodes", []):
        if node.get("id") == node_id:
            if node.get("type") != expected_type:
                raise RuntimeError(f"Node {node_id} phải là {expected_type}, hiện là {node.get('type')}")
            return node
    raise RuntimeError(f"Không tìm thấy node {node_id} ({expected_type})")


def disconnect_input(workflow, node, input_name):
    input_slot = next((item for item in node.get("inputs", []) if item.get("name") == input_name), None)
    if input_slot is None:
        raise RuntimeError(f"Node {node.get('id')} không có input {input_name}")
    link_id = input_slot.get("link")
    if link_id is None:
        return
    input_slot["link"] = None
    workflow["links"] = [
        link for link in workflow.get("links", [])
        if (link[0] if isinstance(link, list) else link.get("id")) != link_id
    ]
    for candidate in workflow.get("nodes", []):
        for output in candidate.get("outputs", []):
            if isinstance(output.get("links"), list):
                output["links"] = [item for item in output["links"] if item != link_id]


def bypass_resize_for_native_video(workflow):
    """Feed native frames to VHS; the runner upscales after ComfyUI exits."""
    trim_node = find_node(workflow, TRIM_NODE_ID, "ImageFromBatch")
    output_node = find_node(workflow, OUTPUT_NODE_ID, "VHS_VideoCombine")
    output_input = next(item for item in output_node.get("inputs", []) if item.get("name") == "images")
    resize_link_id = output_input.get("link")
    if resize_link_id is not None:
        current_link = next((link for link in workflow.get("links", []) if link[0] == resize_link_id), None)
        if current_link is not None and current_link[1] == TRIM_NODE_ID and current_link[3] == OUTPUT_NODE_ID:
            return

    resize_node = find_node(workflow, RESIZE_NODE_ID, "ImageResizeKJv2")
    resize_input = next(item for item in resize_node.get("inputs", []) if item.get("name") == "image")
    native_link_id = resize_input.get("link")
    if native_link_id is None or resize_link_id is None:
        raise RuntimeError("Không tìm thấy link resize/output của workflow SCAIL2")

    native_link = next((link for link in workflow.get("links", []) if link[0] == native_link_id), None)
    if native_link is None or native_link[1] != TRIM_NODE_ID:
        raise RuntimeError("Link native frames không còn xuất phát từ ImageFromBatch")
    native_link[3] = OUTPUT_NODE_ID
    native_link[4] = 0
    native_link[5] = "IMAGE"
    output_input["link"] = native_link_id
    resize_input["link"] = None
    workflow["links"] = [link for link in workflow.get("links", []) if link[0] != resize_link_id]

    for output in trim_node.get("outputs", []):
        if output.get("name") == "IMAGE":
            output["links"] = [native_link_id]
    for output in resize_node.get("outputs", []):
        if isinstance(output.get("links"), list):
            output["links"] = [link for link in output["links"] if link != resize_link_id]


def wan_guard_count(target_frames):
    if target_frames < 1:
        raise RuntimeError(f"Số frame không hợp lệ: {target_frames}")
    return (1 - (target_frames % 4)) % 4


def configure_duration(workflow, target_frames, fps=30):
    """Adjust frame_load_cap, 4n+1 WAN guard chain, and output trim to match target_frames."""
    guard = wan_guard_count(target_frames)
    guarded_frames = target_frames + guard
    fps = max(1, int(fps))

    video_node = find_node(workflow, VIDEO_NODE_ID, "VHS_LoadVideo")
    sampler_node = find_node(workflow, 21, "SCAIL2SimpleVideo")
    trim_node = find_node(workflow, TRIM_NODE_ID, "ImageFromBatch")
    last_frame_node = find_node(workflow, 50, "ImageFromBatch")
    first_guard_node = find_node(workflow, 51, "ImageBatch")
    fit_node = find_node(workflow, 1, "SCAIL2FitVideo")
    driving_resize_node = find_node(workflow, 35, "ImageResizeKJv2")

    video_node["widgets_values"]["frame_load_cap"] = target_frames
    video_node["title"] = f"DRIVING: load up to {target_frames} native {fps}fps frames ({target_frames / fps:.1f}s)"
    last_frame_node["widgets_values"] = [target_frames - 1, 1]
    last_frame_node["title"] = f"LAST FRAME ONLY | index {target_frames - 1} for {guarded_frames}-frame guard"
    sampler_values = sampler_node.get("widgets_values")
    if not isinstance(sampler_values, list) or len(sampler_values) < 7:
        raise RuntimeError("Node SCAIL2SimpleVideo không có max_frames hợp lệ")
    sampler_values[6] = guarded_frames
    sampler_node["title"] = f"SCAIL2 | {guarded_frames} guarded → {target_frames} output frames"
    trim_node["widgets_values"] = [0, target_frames]
    trim_node["title"] = f"OUTPUT TRIM | first {target_frames} frames ({target_frames / fps:.1f}s at {fps} FPS)"

    extra_guard_ids = {
        node.get("id")
        for node in workflow.get("nodes", [])
        if node.get("id") != 51
        and node.get("type") == "ImageBatch"
        and str(node.get("title", "")).startswith("WAN guard ")
    }
    fit_input = next(item for item in fit_node["inputs"] if item.get("name") == "video")
    current_fit_link_id = fit_input.get("link")
    current_fit_link = next((link for link in workflow.get("links", []) if link[0] == current_fit_link_id), None)
    if (
        guard == 1
        and not extra_guard_ids
        and current_fit_link is not None
        and current_fit_link[1] == 51
    ):
        first_guard_node["title"] = f"WAN 4n+1 guard | {target_frames} + 1 = {guarded_frames}"
        return

    workflow["nodes"] = [node for node in workflow.get("nodes", []) if node.get("id") not in extra_guard_ids]
    removed_link_ids = {
        link[0]
        for link in workflow.get("links", [])
        if link[1] in extra_guard_ids or link[3] in extra_guard_ids
    }
    removed_link_ids |= set(first_guard_node["outputs"][0].get("links") or [])
    if current_fit_link_id is not None:
        removed_link_ids.add(current_fit_link_id)
    workflow["links"] = [link for link in workflow.get("links", []) if link[0] not in removed_link_ids]

    for node in (driving_resize_node, last_frame_node):
        out_links = node["outputs"][0].get("links")
        if isinstance(out_links, list):
            node["outputs"][0]["links"] = [lid for lid in out_links if lid not in removed_link_ids]

    next_node_id = max((int(node.get("id", 0)) for node in workflow.get("nodes", [])), default=52) + 1
    next_link_id = max((int(link[0]) for link in workflow.get("links", [])), default=66) + 1

    if guard == 0:
        direct_link_id = next_link_id
        first_guard_node["outputs"][0]["links"] = []
        driving_resize_node["outputs"][0]["links"].append(direct_link_id)
        fit_input["link"] = direct_link_id
        workflow["links"].append([direct_link_id, 35, 0, 1, 0, "IMAGE"])
        workflow["last_link_id"] = max(int(workflow.get("last_link_id", 0)), direct_link_id)
        return

    first_guard_node["title"] = f"WAN guard 1/{guard} | {target_frames} + 1 = {target_frames + 1}"
    prev_node_id = 51
    for step in range(2, guard + 1):
        guard_node_id = next_node_id
        next_node_id += 1
        link_prev = next_link_id
        link_lf = next_link_id + 1
        next_link_id += 2

        guard_node = copy.deepcopy(first_guard_node)
        guard_node["id"] = guard_node_id
        guard_node["pos"] = [1570 + 310 * (step - 1), 266]
        guard_node["order"] = 19 + step
        suffix = " (4n+1)" if step == guard else ""
        guard_node["title"] = f"WAN guard {step}/{guard} | {target_frames + step - 1} + 1 = {target_frames + step}{suffix}"
        guard_node["inputs"][0]["link"] = link_prev
        guard_node["inputs"][1]["link"] = link_lf
        guard_node["outputs"][0]["links"] = []
        workflow["nodes"].append(guard_node)

        if prev_node_id == 51:
            first_guard_node["outputs"][0]["links"] = [link_prev]
        else:
            find_node(workflow, prev_node_id, "ImageBatch")["outputs"][0]["links"] = [link_prev]
        last_frame_node["outputs"][0]["links"].append(link_lf)
        workflow["links"].extend([
            [link_prev, prev_node_id, 0, guard_node_id, 0, "IMAGE"],
            [link_lf, 50, 0, guard_node_id, 1, "IMAGE"],
        ])
        prev_node_id = guard_node_id

    fit_link_id = next_link_id
    find_node(workflow, prev_node_id, "ImageBatch")["outputs"][0]["links"] = [fit_link_id]
    fit_input["link"] = fit_link_id
    workflow["links"].append([fit_link_id, prev_node_id, 0, 1, 0, "IMAGE"])
    workflow["last_node_id"] = max(int(workflow.get("last_node_id", 0)), next_node_id - 1)
    workflow["last_link_id"] = max(int(workflow.get("last_link_id", 0)), fit_link_id)


def configure_15_second_duration(workflow):
    """Generate 453 (4n+1) guarded frames and trim to 450 / 15 seconds."""
    configure_duration(workflow, MAX_OUTPUT_FRAMES)


def detect_sage_attention_mode():
    import torch

    capability = torch.cuda.get_device_capability()
    if capability >= (8, 9):
        mode = "sageattn_qk_int8_pv_fp8_cuda++"
    else:
        mode = "sageattn_qk_int8_pv_fp16_cuda"
    print(f"GPU compute capability {capability[0]}.{capability[1]} → {mode}", flush=True)
    return mode


def detect_torch_compile_support():
    import torch

    capability = torch.cuda.get_device_capability()
    has_compiler = bool(shutil.which("gcc") or shutil.which("cc"))
    has_triton = importlib.util.find_spec("triton") is not None
    enabled = capability >= (8, 9) and has_compiler and has_triton
    print(
        f"GPU compute capability {capability[0]}.{capability[1]} · "
        f"torch.compile: {'bật (Ada/SM89+)' if enabled else 'bypass (tránh lỗi FP8 Triton trên Ampere hoặc thiếu compiler)'}",
        flush=True,
    )
    return enabled


def detect_ada_fp8_support():
    try:
        import torch

        if not torch.cuda.is_available():
            return False
        return torch.cuda.get_device_capability() >= (8, 9)
    except Exception:
        return False


def sparse_attention_available(comfyui):
    return (Path(comfyui) / "comfy_extras" / "nodes_sparse_attention.py").is_file()


def bypass_passthrough_node(workflow, node, input_name="model"):
    """Bypass a single-input/single-output passthrough node and rewire upstream -> downstream."""
    nodes_by_id = {item.get("id"): item for item in workflow.get("nodes", [])}
    node["mode"] = 4
    model_input = next((item for item in node.get("inputs", []) if item.get("name") == input_name), None)
    if model_input is None:
        return
    in_link_id = model_input.get("link")
    if in_link_id is None:
        return
    in_link = next((link for link in workflow.get("links", []) if link[0] == in_link_id), None)
    if in_link is None:
        return
    upstream_id, upstream_slot = in_link[1], in_link[2]
    upstream_node = nodes_by_id.get(upstream_id)
    out_slot = next(iter(node.get("outputs", [])), None)
    out_link_ids = list(out_slot.get("links") or []) if out_slot else []
    for out_link_id in out_link_ids:
        out_link = next((link for link in workflow.get("links", []) if link[0] == out_link_id), None)
        if out_link is not None:
            out_link[1] = upstream_id
            out_link[2] = upstream_slot
    if upstream_node is not None and upstream_slot < len(upstream_node.get("outputs", [])):
        upstream_links = upstream_node["outputs"][upstream_slot].get("links")
        if isinstance(upstream_links, list):
            upstream_node["outputs"][upstream_slot]["links"] = [
                lid for lid in upstream_links if lid != in_link_id
            ] + [lid for lid in out_link_ids if lid not in upstream_links]
    model_input["link"] = None
    if out_slot is not None:
        out_slot["links"] = []
    workflow["links"] = [link for link in workflow.get("links", []) if link[0] != in_link_id]


def configure_torch_compile(workflow, enable=None, disable_dynamic_vram=None):
    """Enable TorchCompileModelAdvanced on Ada+ GPUs or bypass it safely on Ampere."""
    compile_nodes = [node for node in workflow.get("nodes", []) if node.get("type") == "TorchCompileModelAdvanced"]
    if not compile_nodes:
        return
    for compile_node in compile_nodes:
        if disable_dynamic_vram is not None:
            values = compile_node.get("widgets_values")
            if isinstance(values, list) and len(values) >= 8:
                values[7] = bool(disable_dynamic_vram)
        if enable is None:
            continue
        if enable:
            compile_node["mode"] = 0
            continue
        bypass_passthrough_node(workflow, compile_node, input_name="model")


def configure_chunk_ffn(workflow, bypass=False):
    """Bypass WanChunkFeedForward (node 19) when GPU VRAM has ample headroom."""
    if not bypass:
        return
    chunk_nodes = [
        node
        for node in workflow.get("nodes", [])
        if node.get("id") == CHUNK_FFN_NODE_ID and node.get("type") == "WanChunkFeedForward"
    ]
    for chunk_node in chunk_nodes:
        bypass_passthrough_node(workflow, chunk_node, input_name="model")


def ensure_scail2_sol_attn_sink_hook(comfyui):
    """Install lightweight ComfyUI hook so BlockSparseAttention preserves SCAIL2 reference sinks."""
    custom_nodes_dir = Path(comfyui) / "custom_nodes"
    if not custom_nodes_dir.is_dir():
        return None
    hook_path = custom_nodes_dir / SOL_ATTN_SINK_HOOK_FILENAME
    existing = hook_path.read_text(encoding="utf-8") if hook_path.is_file() else None
    if existing != SOL_ATTN_SINK_HOOK_SOURCE:
        hook_path.write_text(SOL_ATTN_SINK_HOOK_SOURCE, encoding="utf-8")
    return hook_path


def configure_reference_resize(workflow, *, composited=False):
    """Switch reference resize from lanczos to area when already cleanly composited to avoid hair ringing."""
    if not composited:
        return
    resize_node = next(
        (
            node
            for node in workflow.get("nodes", [])
            if node.get("id") == REFERENCE_RESIZE_NODE_ID and node.get("type") == "ImageResizeKJv2"
        ),
        None,
    )
    if resize_node is None:
        return
    values = resize_node.get("widgets_values")
    if isinstance(values, list) and len(values) >= 3 and values[2] == "lanczos":
        values[2] = "area"
        resize_node["title"] = "REFERENCE IMAGE | 1024 max, area anti-ringing"


def configure_sol_attn(
    workflow,
    enable=False,
    *,
    tau=DEFAULT_SOL_TAU,
    start_percent=DEFAULT_SOL_START_PERCENT,
    end_percent=DEFAULT_SOL_END_PERCENT,
    dense_blocks=DEFAULT_SOL_DENSE_BLOCKS,
    min_tokens=DEFAULT_SOL_MIN_TOKENS,
    extra_tokens=DEFAULT_SOL_EXTRA_TOKENS,
):
    """Insert or remove ComfyUI BlockSparseAttention (sol-attn) right before ModelSamplingSD3."""
    stale_nodes = [
        node
        for node in workflow.get("nodes", [])
        if node.get("type") == "BlockSparseAttention" and node.get("title") == SOL_ATTN_TITLE
    ]
    for stale_node in stale_nodes:
        bypass_passthrough_node(workflow, stale_node, input_name="model")
    if stale_nodes:
        stale_ids = {node.get("id") for node in stale_nodes}
        workflow["nodes"] = [node for node in workflow.get("nodes", []) if node.get("id") not in stale_ids]

    if not enable:
        return

    sampling_node = next(
        (
            node
            for node in workflow.get("nodes", [])
            if node.get("id") == MODEL_SAMPLING_NODE_ID and node.get("type") == "ModelSamplingSD3"
        ),
        None,
    )
    if sampling_node is None:
        return
    model_input_idx, model_input = next(
        (
            (idx, item)
            for idx, item in enumerate(sampling_node.get("inputs", []))
            if item.get("name") == "model"
        ),
        (None, None),
    )
    if model_input is None or model_input.get("link") is None:
        return
    upstream_link_id = model_input["link"]
    upstream_link = next((link for link in workflow.get("links", []) if link[0] == upstream_link_id), None)
    if upstream_link is None:
        return

    next_node_id = max((int(node.get("id", 0)) for node in workflow.get("nodes", [])), default=55) + 1
    next_link_id = max((int(link[0]) for link in workflow.get("links", [])), default=71) + 1
    sol_node_id = next_node_id
    sol_to_sampling_link_id = next_link_id

    # Redirect existing upstream link -> BlockSparseAttention input 0
    upstream_link[3] = sol_node_id
    upstream_link[4] = 0
    upstream_link[5] = "MODEL"
    model_input["link"] = sol_to_sampling_link_id

    sol_node = {
        "id": sol_node_id,
        "type": "BlockSparseAttention",
        "pos": [1550, 1080],
        "size": [320, 260],
        "flags": {},
        "order": 25,
        "mode": 0,
        "title": SOL_ATTN_TITLE,
        "inputs": [
            {"label": "model", "name": "model", "type": "MODEL", "link": upstream_link_id},
            {"label": "method", "name": "selection", "type": "COMBO", "widget": {"name": "selection"}, "link": None},
            {"label": "tau", "name": "selection.tau", "type": "FLOAT", "widget": {"name": "selection.tau"}, "link": None},
            {"label": "start_percent", "name": "start_percent", "type": "FLOAT", "widget": {"name": "start_percent"}, "link": None},
            {"label": "end_percent", "name": "end_percent", "type": "FLOAT", "widget": {"name": "end_percent"}, "link": None},
            {"label": "dense_blocks", "name": "dense_blocks", "type": "STRING", "widget": {"name": "dense_blocks"}, "link": None},
            {"label": "min_tokens", "name": "min_tokens", "type": "INT", "widget": {"name": "min_tokens"}, "link": None},
            {"label": "extra_tokens", "name": "extra_tokens", "type": "INT", "widget": {"name": "extra_tokens"}, "link": None},
            {"label": "sink_conditioning", "name": "sink_conditioning", "type": "COMBO", "widget": {"name": "sink_conditioning"}, "link": None},
            {"label": "verbose", "name": "verbose", "type": "BOOLEAN", "widget": {"name": "verbose"}, "link": None},
        ],
        "outputs": [
            {"label": "model", "name": "model", "type": "MODEL", "links": [sol_to_sampling_link_id]},
        ],
        "properties": {"Node name for S&R": "BlockSparseAttention"},
        "widgets_values": [
            "sol-attn",
            float(tau),
            float(start_percent),
            float(end_percent),
            str(dense_blocks),
            int(min_tokens),
            int(extra_tokens),
            "exact_kv_and_rows",
            True,
        ],
    }
    workflow["nodes"].append(sol_node)
    workflow["links"].append(
        [sol_to_sampling_link_id, sol_node_id, 0, MODEL_SAMPLING_NODE_ID, model_input_idx, "MODEL"]
    )
    workflow["last_node_id"] = max(int(workflow.get("last_node_id", 0)), sol_node_id)
    workflow["last_link_id"] = max(int(workflow.get("last_link_id", 0)), sol_to_sampling_link_id)


def workflow_frame_cap(workflow_path, fps=30):
    with workflow_path.open(encoding="utf-8") as handle:
        workflow = json.load(handle)
    video_node = find_node(workflow, VIDEO_NODE_ID, "VHS_LoadVideo")
    video_values = video_node.get("widgets_values")
    raw_cap = video_values.get("frame_load_cap") if isinstance(video_values, dict) else None
    base_cap = EXTENDED_OUTPUT_FRAMES if raw_cap == EXTENDED_OUTPUT_FRAMES else MAX_OUTPUT_FRAMES
    fps = max(1, int(fps))
    if fps == 30:
        return base_cap
    return max(1, int(round(base_cap * fps / 30.0)))


def configure_render_speed(workflow, *, fps=30, steps=None, lightx2v_strength=None):
    """Override render FPS, SAM3 tracking stride, diffusion steps, and LightX2V LoRA strength."""
    fps = max(1, int(fps))
    fps_node = next((node for node in workflow.get("nodes", []) if node.get("id") == SOURCE_FPS_NODE_ID), None)
    if fps_node is not None:
        fps_values = fps_node.get("widgets_values")
        if isinstance(fps_values, list) and fps_values:
            fps_values[0] = str(fps) if isinstance(fps_values[0], str) else fps
            fps_node["title"] = f"SOURCE FPS {fps} | single source of truth"

    if fps <= 20:
        sam_node = next(
            (
                node
                for node in workflow.get("nodes", [])
                if node.get("id") == SAM3_TRACK_NODE_ID and node.get("type") == "SAM3_VideoTrack"
            ),
            None,
        )
        if sam_node is not None and isinstance(sam_node.get("widgets_values"), list) and len(sam_node["widgets_values"]) >= 3:
            sam_node["widgets_values"][2] = 1
            sam_node["title"] = f"SAM3 detect every frame ({fps}Hz)"

    if steps is not None:
        if int(steps) < 1:
            raise RuntimeError(f"Số steps không hợp lệ: {steps}")
        sched_node = find_node(workflow, SCHEDULER_NODE_ID, "BasicScheduler")
        sched_values = sched_node.get("widgets_values")
        if not isinstance(sched_values, list) or len(sched_values) < 2:
            raise RuntimeError("Node BasicScheduler không có widgets_values hợp lệ")
        sched_values[1] = int(steps)
        sched_node["title"] = f"{int(steps)} steps | patched by runner"

    if lightx2v_strength is not None:
        lora_node = find_node(workflow, LIGHTX2V_LORA_NODE_ID, "LoraLoaderModelOnly")
        lora_values = lora_node.get("widgets_values")
        if not isinstance(lora_values, list) or len(lora_values) < 2:
            raise RuntimeError("Node LightX2V LoraLoaderModelOnly không có widgets_values hợp lệ")
        lora_values[1] = float(lightx2v_strength)
        lora_node["title"] = f"lightx2v {float(lightx2v_strength):g} | patched by runner"


def workflow_runtime_options(workflow_path):
    with workflow_path.open(encoding="utf-8") as handle:
        workflow = json.load(handle)
    video_node = find_node(workflow, VIDEO_NODE_ID, "VHS_LoadVideo")
    video_values = video_node.get("widgets_values")
    custom_height = video_values.get("custom_height") if isinstance(video_values, dict) else None
    decode_height = int(custom_height) if isinstance(custom_height, (int, float)) and custom_height > 0 else None
    output_node = find_node(workflow, OUTPUT_NODE_ID, "VHS_VideoCombine")
    output_values = output_node.get("widgets_values")
    prefix = output_values.get("filename_prefix") if isinstance(output_values, dict) else None
    output_prefix = Path(str(prefix)).name if prefix else "SCAIL2_V46_FAST_FULL"
    return decode_height, output_prefix


def configure_face_reference(workflow, face_image_name=None):
    """Set optional second close-up face reference (node 55) or bypass it if absent."""
    face_node = next((node for node in workflow.get("nodes", []) if node.get("id") == FACE_IMAGE_NODE_ID), None)
    if face_node is None:
        if face_image_name:
            raise RuntimeError("Workflow hiện tại không hỗ trợ ảnh cận mặt thứ 2 (thiếu node 55 LoadImage)")
        return
    if face_node.get("type") != "LoadImage":
        raise RuntimeError(f"Node {FACE_IMAGE_NODE_ID} phải là LoadImage, hiện là {face_node.get('type')}")

    ref_pack = find_node(workflow, REFERENCE_PACK_NODE_ID, "SCAIL2ReferencePack")
    ref_values = ref_pack.get("widgets_values")
    if not isinstance(ref_values, list) or len(ref_values) < 2:
        raise RuntimeError("Node SCAIL2ReferencePack không có widgets_values hợp lệ")

    if face_image_name:
        face_values = face_node.get("widgets_values")
        if not isinstance(face_values, list) or not face_values:
            raise RuntimeError("Node ảnh cận mặt LoadImage không có widgets_values hợp lệ")
        face_values[0] = face_image_name
        face_node["mode"] = 0
        ref_values[0] = 1
        ref_values[1] = 1
        return

    face_node["mode"] = 4
    disconnect_input(workflow, ref_pack, "reference_1")
    ref_values[0] = 1
    ref_values[1] = 0
    ref_pack["title"] = "ONE CHARACTER | face close-up skipped"


def configure_scene_reference(workflow, scene_image_name=None):
    """Wire optional background image into SCAIL2ReferencePack.scene_image."""
    ref_pack = find_node(workflow, REFERENCE_PACK_NODE_ID, "SCAIL2ReferencePack")
    scene_slot = next(
        (
            (idx, item)
            for idx, item in enumerate(ref_pack.get("inputs", []))
            if item.get("name") == "scene_image"
        ),
        None,
    )
    if scene_slot is None:
        if scene_image_name:
            raise RuntimeError("Workflow SCAIL2ReferencePack không có cổng scene_image")
        return

    scene_slot_index, scene_input = scene_slot
    disconnect_input(workflow, ref_pack, "scene_image")

    # Clean up any previously injected scene/SAM nodes so re-patching stays idempotent.
    stale_sam_nodes = [
        node
        for node in workflow.get("nodes", [])
        if node.get("type") == "SCAIL2ReferenceSAMBuilder" and node.get("title") == SCENE_SAM_BUILDER_TITLE
    ]
    for stale_sam in stale_sam_nodes:
        bypass_passthrough_node(workflow, stale_sam, input_name="reference_pack")
    stale_ids = {
        node.get("id")
        for node in workflow.get("nodes", [])
        if node.get("title") in {SCENE_LOAD_TITLE, SCENE_RESIZE_TITLE, SCENE_SAM_BUILDER_TITLE}
    }
    if stale_ids:
        workflow["nodes"] = [node for node in workflow.get("nodes", []) if node.get("id") not in stale_ids]
        removed_links = {
            link[0]
            for link in workflow.get("links", [])
            if link[1] in stale_ids or link[3] in stale_ids
        }
        workflow["links"] = [link for link in workflow.get("links", []) if link[0] not in removed_links]
        for candidate in workflow.get("nodes", []):
            for output in candidate.get("outputs", []):
                if isinstance(output.get("links"), list):
                    output["links"] = [lid for lid in output["links"] if lid not in removed_links]

    base_title = str(ref_pack.get("title", "")).replace(" + SCENE BG", "")
    if not scene_image_name:
        ref_pack["title"] = base_title
        return

    template_load = find_node(workflow, IMAGE_NODE_ID, "LoadImage")
    template_resize = next(
        (
            node
            for node in workflow.get("nodes", [])
            if node.get("id") == REFERENCE_RESIZE_NODE_ID and node.get("type") == "ImageResizeKJv2"
        ),
        None,
    )
    next_node_id = max((int(node.get("id", 0)) for node in workflow.get("nodes", [])), default=55) + 1
    next_link_id = max((int(link[0]) for link in workflow.get("links", [])), default=71) + 1

    scene_load = copy.deepcopy(template_load)
    scene_load_id = next_node_id
    next_node_id += 1
    scene_load["id"] = scene_load_id
    scene_load["pos"] = [30, 910]
    scene_load["order"] = 3
    scene_load["mode"] = 0
    scene_load["title"] = SCENE_LOAD_TITLE
    scene_load["widgets_values"] = [scene_image_name, "image"]
    for output in scene_load.get("outputs", []):
        if isinstance(output.get("links"), list):
            output["links"] = []

    if template_resize is not None:
        scene_resize = copy.deepcopy(template_resize)
        scene_resize_id = next_node_id
        next_node_id += 1
        load_to_resize_link_id = next_link_id
        resize_to_pack_link_id = next_link_id + 1
        next_link_id += 2

        scene_resize["id"] = scene_resize_id
        scene_resize["pos"] = [847, 500]
        scene_resize["order"] = 9
        scene_resize["mode"] = 0
        scene_resize["title"] = SCENE_RESIZE_TITLE
        for inp in scene_resize.get("inputs", []):
            inp["link"] = load_to_resize_link_id if inp.get("name") == "image" else None
        for output in scene_resize.get("outputs", []):
            if isinstance(output.get("links"), list):
                output["links"] = [resize_to_pack_link_id] if output.get("name") == "IMAGE" else []

        scene_load["outputs"][0]["links"] = [load_to_resize_link_id]
        scene_input["link"] = resize_to_pack_link_id
        workflow["nodes"].extend([scene_load, scene_resize])
        workflow["links"].extend([
            [load_to_resize_link_id, scene_load_id, 0, scene_resize_id, 0, "IMAGE"],
            [resize_to_pack_link_id, scene_resize_id, 0, REFERENCE_PACK_NODE_ID, scene_slot_index, "IMAGE"],
        ])
    else:
        load_to_pack_link_id = next_link_id
        next_link_id += 1
        scene_load["outputs"][0]["links"] = [load_to_pack_link_id]
        scene_input["link"] = load_to_pack_link_id
        workflow["nodes"].append(scene_load)
        workflow["links"].append(
            [load_to_pack_link_id, scene_load_id, 0, REFERENCE_PACK_NODE_ID, scene_slot_index, "IMAGE"]
        )

    # Wire SCAIL2ReferenceSAMBuilder between SCAIL2ReferencePack (34) and
    # SCAIL2SimpleVideo (21) so subject images get SAM3 foreground masks and
    # composite cleanly onto scene_image instead of covering it with their original background.
    sam_model_node = next(
        (
            node
            for node in workflow.get("nodes", [])
            if node.get("id") == SAM_MODEL_NODE_ID and node.get("type") == "CheckpointLoaderSimple"
        ),
        None,
    )
    sam_cond_node = next(
        (
            node
            for node in workflow.get("nodes", [])
            if node.get("id") == SAM_COND_NODE_ID and node.get("type") == "CLIPTextEncode"
        ),
        None,
    )
    simple_video_node = next(
        (
            node
            for node in workflow.get("nodes", [])
            if node.get("id") == SIMPLE_VIDEO_NODE_ID and node.get("type") == "SCAIL2SimpleVideo"
        ),
        None,
    )
    if sam_model_node is not None and sam_cond_node is not None and simple_video_node is not None:
        ref_input_idx, ref_input = next(
            (
                (idx, item)
                for idx, item in enumerate(simple_video_node.get("inputs", []))
                if item.get("name") == "reference_image"
            ),
            (None, None),
        )
        if ref_input is not None and ref_input.get("link") is not None:
            pack_to_sam_link_id = ref_input["link"]
            pack_to_sam_link = next(
                (link for link in workflow.get("links", []) if link[0] == pack_to_sam_link_id), None
            )
            if pack_to_sam_link is not None and pack_to_sam_link[1] == REFERENCE_PACK_NODE_ID:
                sam_builder_id = next_node_id
                next_node_id += 1
                sam_model_link_id = next_link_id
                sam_cond_link_id = next_link_id + 1
                sam_to_video_link_id = next_link_id + 2
                next_link_id += 3

                pack_to_sam_link[3] = sam_builder_id
                pack_to_sam_link[4] = 0
                pack_to_sam_link[5] = "SCAIL2_REFERENCE_PACK"
                ref_input["link"] = sam_to_video_link_id

                sam_model_links = sam_model_node["outputs"][0].setdefault("links", [])
                if sam_model_link_id not in sam_model_links:
                    sam_model_links.append(sam_model_link_id)
                sam_cond_links = sam_cond_node["outputs"][0].setdefault("links", [])
                if sam_cond_link_id not in sam_cond_links:
                    sam_cond_links.append(sam_cond_link_id)

                sam_builder = {
                    "id": sam_builder_id,
                    "type": "SCAIL2ReferenceSAMBuilder",
                    "pos": [1880, 500],
                    "size": [320, 210],
                    "flags": {},
                    "order": 15,
                    "mode": 0,
                    "title": SCENE_SAM_BUILDER_TITLE,
                    "inputs": [
                        {"label": "reference_pack", "name": "reference_pack", "type": "SCAIL2_REFERENCE_PACK", "link": pack_to_sam_link_id},
                        {"label": "sam_model", "name": "sam_model", "type": "MODEL", "link": sam_model_link_id},
                        {"label": "conditioning", "name": "conditioning", "type": "CONDITIONING", "link": sam_cond_link_id},
                        {"label": "detection_threshold", "name": "detection_threshold", "type": "FLOAT", "widget": {"name": "detection_threshold"}, "link": None},
                        {"label": "max_objects", "name": "max_objects", "type": "INT", "widget": {"name": "max_objects"}, "link": None},
                        {"label": "detect_interval", "name": "detect_interval", "type": "INT", "widget": {"name": "detect_interval"}, "link": None},
                    ],
                    "outputs": [
                        {"label": "reference_pack", "name": "reference_pack", "type": "SCAIL2_REFERENCE_PACK", "links": [sam_to_video_link_id]},
                        {"label": "summary", "name": "summary", "type": "STRING", "links": []},
                    ],
                    "properties": {"Node name for S&R": "SCAIL2ReferenceSAMBuilder"},
                    "widgets_values": [0.5, 1, 1],
                }
                workflow["nodes"].append(sam_builder)
                workflow["links"].extend([
                    [sam_model_link_id, SAM_MODEL_NODE_ID, 0, sam_builder_id, 1, "MODEL"],
                    [sam_cond_link_id, SAM_COND_NODE_ID, 0, sam_builder_id, 2, "CONDITIONING"],
                    [sam_to_video_link_id, sam_builder_id, 0, SIMPLE_VIDEO_NODE_ID, ref_input_idx, "IMAGE,SCAIL2_REFERENCE_PACK"],
                ])

    workflow["last_node_id"] = max(int(workflow.get("last_node_id", 0)), next_node_id - 1)
    workflow["last_link_id"] = max(int(workflow.get("last_link_id", 0)), next_link_id - 1)
    ref_pack["title"] = f"{base_title} + SCENE BG" if base_title else "SCENE BG"


def ensure_context_sampling_plugin(comfyui, workflow_path, installer):
    """Update ComfyUI-SCAIL2-Easy if the workflow asks for context_sampling and local copy lacks it."""
    with workflow_path.open(encoding="utf-8") as handle:
        workflow = json.load(handle)
    sampler_node = next((node for node in workflow.get("nodes", []) if node.get("id") == 21), None)
    sampler_values = sampler_node.get("widgets_values") if sampler_node else None
    if not isinstance(sampler_values, list) or len(sampler_values) <= 5 or sampler_values[5] != "context_sampling":
        return
    plugin_dir = comfyui / "custom_nodes" / "ComfyUI-SCAIL2-Easy"
    if not plugin_dir.is_dir():
        return
    has_feature = any(
        "context_sampling" in py_file.read_text(encoding="utf-8", errors="replace")
        for py_file in plugin_dir.rglob("*.py")
    )
    if has_feature:
        return
    print("ComfyUI-SCAIL2-Easy bản cũ chưa có context_sampling; đang cập nhật plugin…", flush=True)
    installer.sync_repository(installer.CUSTOM_NODES["ComfyUI-SCAIL2-Easy"], plugin_dir, missing=True)
    (plugin_dir / installer.PENDING_REQUIREMENTS).unlink(missing_ok=True)


def workflow_lora_specs(workflow_or_path, lightx2v_strength=None):
    """Return active [(node_id, lora_name, strength), ...] from LoraLoaderModelOnly nodes."""
    if isinstance(workflow_or_path, (str, Path)):
        with Path(workflow_or_path).open(encoding="utf-8") as handle:
            workflow = json.load(handle)
    else:
        workflow = workflow_or_path
    lora_nodes = [
        node
        for node in workflow.get("nodes", [])
        if node.get("type") == "LoraLoaderModelOnly" and node.get("mode", 0) != 4
    ]
    lora_nodes.sort(key=lambda n: (int(n.get("order", 0)), int(n.get("id", 0))))
    specs = []
    for node in lora_nodes:
        values = node.get("widgets_values")
        if not isinstance(values, list) or len(values) < 2:
            continue
        lora_name = str(values[0])
        strength = float(values[1])
        if node.get("id") == LIGHTX2V_LORA_NODE_ID and lightx2v_strength is not None:
            strength = float(lightx2v_strength)
        if abs(strength) < 1e-8:
            continue
        specs.append((int(node["id"]), lora_name, strength))
    return specs


def _format_strength_tag(strength):
    text = f"{float(strength):.4f}".rstrip("0").rstrip(".")
    return text.replace("-", "m").replace(".", "p")


def build_merged_model_filename(base_path, lora_entries):
    """Build deterministic cache filename from base checkpoint and ordered (lora_path, strength) pairs."""
    base_resolved = Path(base_path).resolve()
    base_size = base_resolved.stat().st_size
    payload = {
        "v": 1,
        "base": [Path(base_path).name, base_size],
        "loras": [
            [Path(lora_path).name, Path(lora_path).resolve().stat().st_size, round(float(strength), 6)]
            for lora_path, strength in lora_entries
        ],
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:10]
    tag_parts = []
    for lora_path, strength in lora_entries:
        lower = Path(lora_path).name.lower()
        prefix = "dpo" if "dpo" in lower else ("ltx" if "lightx2v" in lower else "lora")
        tag_parts.append(f"{prefix}{_format_strength_tag(strength)}")
    tag = "_".join(tag_parts) or "merged"
    return f"{Path(base_path).stem}__premerged_{tag}_{digest}.safetensors"


def resolve_merged_model_paths(comfyui, base_path, lora_entries, *, cache_dir=None):
    """Resolve persistent storage path and ComfyUI diffusion_models symlink path for a merged FP8 checkpoint."""
    filename = build_merged_model_filename(base_path, lora_entries)
    comfy_dest = Path(comfyui) / "models" / "diffusion_models" / filename
    if cache_dir is not None and str(cache_dir).strip():
        storage_path = Path(cache_dir) / "diffusion_models" / "merged" / filename
    else:
        storage_path = comfy_dest
    min_valid_size = max(1, int(Path(base_path).resolve().stat().st_size * 0.85))
    cache_hit = storage_path.is_file() and storage_path.stat().st_size >= min_valid_size
    return storage_path, comfy_dest, cache_hit


def parse_lora_target_map(lora_keys, base_keys):
    """Map LoRA tensor keys onto base model tensor keys; raises on unknown or unmatched keys."""
    base_set = set(base_keys)
    lora_pairs = {}
    alphas = {}
    diffs = []

    for key in lora_keys:
        stripped = key[len("diffusion_model."):] if key.startswith("diffusion_model.") else key
        if stripped.endswith(".lora_down.weight"):
            stem = stripped[:-len(".lora_down.weight")]
            target = f"{stem}.weight"
            lora_pairs.setdefault(target, {})["down"] = key
        elif stripped.endswith(".lora_up.weight"):
            stem = stripped[:-len(".lora_up.weight")]
            target = f"{stem}.weight"
            lora_pairs.setdefault(target, {})["up"] = key
        elif stripped.endswith(".alpha"):
            stem = stripped[:-len(".alpha")]
            target = f"{stem}.weight"
            alphas[target] = key
        elif stripped.endswith(".diff_b"):
            stem = stripped[:-len(".diff_b")]
            target = f"{stem}.bias"
            diffs.append((target, key))
        elif stripped.endswith(".diff"):
            stem = stripped[:-len(".diff")]
            target = f"{stem}.weight" if f"{stem}.weight" in base_set else stem
            diffs.append((target, key))
        else:
            raise RuntimeError(f"Key LoRA chưa được hỗ trợ khi pre-merge: {key}")

    actions = {}
    for target, pair in lora_pairs.items():
        if target not in base_set:
            raise RuntimeError(f"LoRA target không tồn tại trong checkpoint gốc: {target}")
        if "down" not in pair or "up" not in pair:
            raise RuntimeError(f"Thiếu cặp lora_down/lora_up cho {target}: {pair}")
        actions.setdefault(target, []).append(("lora", pair["up"], pair["down"], alphas.get(target)))

    for target, key in diffs:
        if target not in base_set:
            raise RuntimeError(f"LoRA diff target không tồn tại trong checkpoint gốc: {target}")
        actions.setdefault(target, []).append(("diff", key))

    return actions


def merge_fp8_scaled_checkpoint(base_path, lora_entries, output_path):
    """Merge BF16/FP16 LoRAs (lora_up/down + diff + diff_b) into a scaled FP8 safetensors checkpoint."""
    import torch
    from safetensors import safe_open
    from safetensors.torch import save_file

    base_path = Path(base_path).resolve()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    fp8_dtype = torch.float8_e4m3fn
    fp8_max = float(torch.finfo(fp8_dtype).max)

    started = time.monotonic()
    with safe_open(str(base_path), framework="pt", device="cpu") as base_handle:
        base_metadata = base_handle.metadata() or {"format": "pt"}
        base_keys = list(base_handle.keys())
        base_key_set = set(base_keys)

        lora_handles = []
        target_ops = {}
        try:
            for lora_path, strength in lora_entries:
                handle = safe_open(str(Path(lora_path).resolve()), framework="pt", device="cpu")
                lora_handles.append(handle)
                mapped = parse_lora_target_map(list(handle.keys()), base_key_set)
                for target, ops in mapped.items():
                    for op in ops:
                        target_ops.setdefault(target, []).append((handle, float(strength), op))

            merged_tensors = {}
            fp8_scale_keys_handled = set()
            merged_fp8_count = 0
            merged_other_count = 0

            with torch.no_grad():
                for key in base_keys:
                    if key in fp8_scale_keys_handled:
                        continue
                    ops = target_ops.get(key)
                    if not ops:
                        merged_tensors[key] = base_handle.get_tensor(key)
                        continue

                    base_tensor = base_handle.get_tensor(key)
                    orig_dtype = base_tensor.dtype
                    scale_key = f"{key[:-len('.weight')]}.scale_weight" if key.endswith(".weight") else None
                    is_scaled_fp8 = bool(
                        orig_dtype == fp8_dtype and scale_key and scale_key in base_key_set
                    )

                    if is_scaled_fp8:
                        base_scale = base_handle.get_tensor(scale_key).to(device=device, dtype=torch.float32)
                        acc = base_tensor.to(device=device, dtype=torch.float32) * base_scale
                    else:
                        acc = base_tensor.to(device=device, dtype=torch.float32)

                    for handle, strength, op in ops:
                        kind = op[0]
                        if kind == "lora":
                            _, up_key, down_key, alpha_key = op
                            up = handle.get_tensor(up_key).to(device=device, dtype=torch.float32)
                            down = handle.get_tensor(down_key).to(device=device, dtype=torch.float32)
                            rank = int(down.shape[0])
                            alpha = (
                                float(handle.get_tensor(alpha_key).item())
                                if alpha_key is not None
                                else float(rank)
                            )
                            scale = strength * (alpha / max(1, rank))
                            if up.ndim == 2 and down.ndim == 2:
                                delta = torch.matmul(up, down)
                            else:
                                delta = torch.matmul(up.flatten(1), down.flatten(1)).reshape(acc.shape)
                            if delta.shape != acc.shape:
                                raise RuntimeError(
                                    f"Shape LoRA không khớp cho {key}: delta={tuple(delta.shape)} vs base={tuple(acc.shape)}"
                                )
                            acc.add_(delta, alpha=scale)
                            del up, down, delta
                        else:
                            _, diff_key = op
                            diff = handle.get_tensor(diff_key).to(device=device, dtype=torch.float32)
                            if diff.shape != acc.shape:
                                raise RuntimeError(
                                    f"Shape diff không khớp cho {key}: diff={tuple(diff.shape)} vs base={tuple(acc.shape)}"
                                )
                            acc.add_(diff, alpha=strength)
                            del diff

                    if is_scaled_fp8:
                        max_abs = acc.abs().amax().clamp(min=1e-12)
                        new_scale = (max_abs / fp8_max).to(torch.float32)
                        new_fp8 = (acc / new_scale).clamp(-fp8_max, fp8_max).to(fp8_dtype)
                        merged_tensors[key] = new_fp8.cpu()
                        merged_tensors[scale_key] = new_scale.reshape(()).cpu()
                        fp8_scale_keys_handled.add(scale_key)
                        merged_fp8_count += 1
                        del max_abs, new_scale, new_fp8
                    else:
                        merged_tensors[key] = acc.to(dtype=orig_dtype).cpu()
                        merged_other_count += 1
                    del acc, base_tensor
        finally:
            for handle in lora_handles:
                close_fn = getattr(handle, "__exit__", None)
                if callable(close_fn):
                    close_fn(None, None, None)
            if device.type == "cuda":
                torch.cuda.empty_cache()

    tmp_path = output_path.with_name(f"{output_path.name}.tmp.{os.getpid()}")
    try:
        save_file(merged_tensors, str(tmp_path), metadata=base_metadata)
        tmp_path.replace(output_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    elapsed = time.monotonic() - started
    print(
        f"Pre-merge FP8 hoàn tất sau {elapsed:.1f}s ({merged_fp8_count} FP8 layers, "
        f"{merged_other_count} bias/norm/other tensors) → {output_path.name}",
        flush=True,
    )
    return output_path


def _ensure_symlink(link_path, target_path):
    link_path = Path(link_path)
    target_path = Path(target_path)
    if link_path == target_path:
        return
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.is_symlink():
        try:
            if link_path.resolve() == target_path.resolve():
                return
        except OSError:
            pass
        link_path.unlink()
    elif link_path.exists():
        return
    link_path.symlink_to(target_path)


def prepare_premerged_model(
    comfyui,
    workflow_path,
    installer,
    *,
    lightx2v_strength=None,
    timings=None,
    cache_dir=None,
):
    """Create or reuse a cached FP8 checkpoint with active workflow LoRAs baked in."""
    lora_specs = workflow_lora_specs(workflow_path, lightx2v_strength=lightx2v_strength)
    if not lora_specs:
        return None, []

    base_path = Path(comfyui) / "models" / "diffusion_models" / LOW_MEMORY_MODEL
    if not base_path.is_file():
        print(f"Không tìm thấy base model {base_path}; bỏ qua pre-merge LoRA", flush=True)
        return None, []

    lora_entries = []
    lora_node_ids = []
    for node_id, lora_name, strength in lora_specs:
        lora_path = Path(comfyui) / "models" / "loras" / lora_name
        if not lora_path.is_file():
            print(f"Không tìm thấy LoRA {lora_path}; bỏ qua pre-merge LoRA", flush=True)
            return None, []
        lora_entries.append((lora_path, strength))
        lora_node_ids.append(node_id)

    active_cache = cache_dir
    if active_cache is None and hasattr(installer, "resolve_model_cache_dir"):
        active_cache = installer.resolve_model_cache_dir()
    storage_path, comfy_dest, cache_hit = resolve_merged_model_paths(
        comfyui, base_path, lora_entries, cache_dir=active_cache
    )

    if cache_hit:
        _ensure_symlink(comfy_dest, storage_path)
        print(f"Dùng lại checkpoint FP8 đã pre-merge từ cache: {storage_path.name}", flush=True)
        return comfy_dest.name, lora_node_ids

    storage_path.parent.mkdir(parents=True, exist_ok=True)
    needed_bytes = base_path.resolve().stat().st_size + 2 * 2**30
    free_bytes = shutil.disk_usage(storage_path.parent).free
    if free_bytes < needed_bytes:
        print(
            f"Không đủ dung lượng trống tại {storage_path.parent} "
            f"(còn {free_bytes / 2**30:.1f} GiB, cần {needed_bytes / 2**30:.1f} GiB); "
            "bỏ qua pre-merge và dùng LoRA runtime",
            flush=True,
        )
        return None, []

    try:
        lora_summary = ", ".join(f"{p.name}@{s:g}" for p, s in lora_entries)
        print(f"Đang pre-merge LoRA vào FP8 checkpoint (chỉ chạy 1 lần, lưu cache): {lora_summary}", flush=True)
        if timings is not None and hasattr(installer, "record_stage"):
            with installer.record_stage(timings, "premerge_loras"):
                merge_fp8_scaled_checkpoint(base_path, lora_entries, storage_path)
        else:
            merge_fp8_scaled_checkpoint(base_path, lora_entries, storage_path)
        _ensure_symlink(comfy_dest, storage_path)
        return comfy_dest.name, lora_node_ids
    except Exception as error:
        print(f"Pre-merge LoRA thất bại ({error}); fallback sang LoRA runtime", flush=True)
        storage_path.unlink(missing_ok=True)
        return None, []


def configure_premerged_model(workflow, merged_model_name=None, merged_lora_node_ids=None):
    """Switch DiffusionModelLoaderKJ to the pre-merged checkpoint and bypass baked LoRA nodes."""
    if not merged_model_name:
        return
    model_node = find_node(workflow, MODEL_NODE_ID, "DiffusionModelLoaderKJ")
    model_values = model_node.get("widgets_values")
    if not isinstance(model_values, list) or not model_values:
        raise RuntimeError("Node DiffusionModelLoaderKJ không có widgets_values hợp lệ")
    model_values[0] = merged_model_name
    model_node["title"] = f"SCAIL2 FP8 PRE-MERGED | 0 LoRA patches"

    target_ids = set(merged_lora_node_ids or ())
    for node in workflow.get("nodes", []):
        if node.get("type") == "LoraLoaderModelOnly" and (
            not target_ids or node.get("id") in target_ids
        ):
            bypass_passthrough_node(workflow, node, input_name="model")


def patch_workflow(
    source,
    destination,
    image_name,
    video_name,
    output_prefix,
    sage_attention_mode=None,
    torch_compile=None,
    target_frames=None,
    face_image_name=None,
    scene_image_name=None,
    fps=30,
    steps=None,
    lightx2v_strength=None,
    sol_attn=False,
    sol_tau=DEFAULT_SOL_TAU,
    sol_start_percent=DEFAULT_SOL_START_PERCENT,
    sol_end_percent=DEFAULT_SOL_END_PERCENT,
    sol_dense_blocks=DEFAULT_SOL_DENSE_BLOCKS,
    bypass_chunk_ffn=False,
    disable_dynamic_vram=None,
    merged_model_name=None,
    merged_lora_node_ids=None,
    composited_reference=False,
):
    with source.open(encoding="utf-8") as handle:
        workflow = json.load(handle)

    fps = max(1, int(fps))
    image_node = find_node(workflow, IMAGE_NODE_ID, "LoadImage")
    image_values = image_node.get("widgets_values")
    if not isinstance(image_values, list) or not image_values:
        raise RuntimeError("Node LoadImage không có widgets_values hợp lệ")
    image_values[0] = image_name
    configure_reference_resize(workflow, composited=composited_reference)
    configure_face_reference(workflow, face_image_name=face_image_name)
    configure_scene_reference(workflow, scene_image_name=scene_image_name)

    video_node = find_node(workflow, VIDEO_NODE_ID, "VHS_LoadVideo")
    video_values = video_node.get("widgets_values")
    if not isinstance(video_values, dict):
        raise RuntimeError("Node VHS_LoadVideo không có widgets_values hợp lệ")
    video_values["video"] = video_name
    video_values["force_rate"] = float(fps)
    # New VideoHelperSuite versions expose force_rate as FLOAT. Legacy v4.6
    # connected it to an Int node (rejected by comfy-cli), while v5.2 connects
    # SimpleMath+.FLOAT which is type-compatible and should be preserved.
    force_rate_input = next((item for item in video_node.get("inputs", []) if item.get("name") == "force_rate"), None)
    force_rate_link_id = force_rate_input.get("link") if force_rate_input else None
    if force_rate_link_id is not None:
        force_rate_link = next((link for link in workflow.get("links", []) if link[0] == force_rate_link_id), None)
        if force_rate_link is None or force_rate_link[5] != "FLOAT":
            disconnect_input(workflow, video_node, "force_rate")
    base_cap = EXTENDED_OUTPUT_FRAMES if video_values.get("frame_load_cap") == EXTENDED_OUTPUT_FRAMES else MAX_OUTPUT_FRAMES
    preset_cap = base_cap if fps == 30 else max(1, int(round(base_cap * fps / 30.0)))
    effective_frames = min(int(target_frames), preset_cap) if target_frames is not None else preset_cap
    if effective_frames != EXTENDED_OUTPUT_FRAMES or video_values.get("frame_load_cap") != EXTENDED_OUTPUT_FRAMES or fps != 30:
        configure_duration(workflow, effective_frames, fps=fps)

    output_node = find_node(workflow, OUTPUT_NODE_ID, "VHS_VideoCombine")
    output_values = output_node.get("widgets_values")
    if not isinstance(output_values, dict):
        raise RuntimeError("Node VHS_VideoCombine không có widgets_values hợp lệ")
    output_values["filename_prefix"] = output_prefix
    output_values["frame_rate"] = fps
    output_values["no_preview"] = True
    output_node["title"] = "LOW MEMORY NATIVE OUTPUT | runner upscales after ComfyUI exits"

    configure_render_speed(workflow, fps=fps, steps=steps, lightx2v_strength=lightx2v_strength)

    # Holding 450 float frames at 1080x1920 costs roughly 11.2 GiB. Keep the
    # frames at their native generation size inside ComfyUI, encode them, then
    # upscale the MP4 only after ComfyUI (and its models) has been terminated.
    bypass_resize_for_native_video(workflow)

    model_node = find_node(workflow, MODEL_NODE_ID, "DiffusionModelLoaderKJ")
    model_values = model_node.get("widgets_values")
    if not isinstance(model_values, list) or len(model_values) < 5:
        raise RuntimeError("Node DiffusionModelLoaderKJ không có widgets_values hợp lệ")
    model_values[0] = LOW_MEMORY_MODEL
    if sage_attention_mode is not None:
        model_values[4] = sage_attention_mode
    elif model_values[4] == "auto":
        print("Giữ SageAttention = auto theo workflow (tự chọn fp16 trên Ampere, fp8 trên Ada+)", flush=True)
    else:
        model_values[4] = detect_sage_attention_mode()

    configure_chunk_ffn(workflow, bypass=bypass_chunk_ffn)
    configure_premerged_model(
        workflow,
        merged_model_name=merged_model_name,
        merged_lora_node_ids=merged_lora_node_ids,
    )
    configure_torch_compile(workflow, enable=torch_compile, disable_dynamic_vram=disable_dynamic_vram)
    configure_sol_attn(
        workflow,
        enable=sol_attn,
        tau=sol_tau,
        start_percent=sol_start_percent,
        end_percent=sol_end_percent,
        dense_blocks=sol_dense_blocks,
    )

    destination.write_text(json.dumps(workflow, ensure_ascii=False), encoding="utf-8")
    return video_values["frame_load_cap"]


def reserve_port(preferred):
    for port in range(preferred, preferred + 20):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("Không tìm được local port trống cho ComfyUI")


def server_ready(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/system_stats", timeout=2) as response:
            return response.status == 200
    except (OSError, URLError):
        return False


def get_history(port, prompt_id):
    try:
        with urlopen(f"http://127.0.0.1:{port}/history/{prompt_id}", timeout=5) as response:
            return json.load(response).get(prompt_id)
    except (OSError, URLError, json.JSONDecodeError):
        return None


def recover_disconnected_job(port, prompt_id, timeout=300):
    print(f"WebSocket bị ngắt; kiểm tra history của job {prompt_id}", flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not server_ready(port):
            return False
        history = get_history(port, prompt_id)
        if history:
            status = history.get("status", {})
            if status.get("completed") and status.get("status_str") == "success":
                print("Job đã hoàn tất trên server; phục hồi thành công từ /history", flush=True)
                return True
            if status.get("completed") or status.get("status_str") in {"error", "failed"}:
                raise RuntimeError(f"ComfyUI history báo lỗi: {status}")
        time.sleep(3)
    return False


def detect_gpu_vram_gib():
    try:
        import torch

        if not torch.cuda.is_available():
            return 0.0
        return round(torch.cuda.get_device_properties(0).total_memory / 2**30, 2)
    except Exception:
        return 0.0


def detect_available_ram_gib():
    """Return usable RAM in GiB, respecting Linux cgroup memory limits inside containers."""
    limits = []
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
        phys_pages = os.sysconf("SC_PHYS_PAGES")
        if page_size > 0 and phys_pages > 0:
            limits.append(page_size * phys_pages)
    except (AttributeError, ValueError, OSError):
        pass
    for cgroup_path in (
        Path("/sys/fs/cgroup/memory.max"),
        Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    ):
        try:
            raw = cgroup_path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if raw.isdigit():
            value = int(raw)
            if 0 < value < (1 << 60):
                limits.append(value)
    if not limits:
        return 0.0
    return round(min(limits) / 2**30, 2)


def resolve_gpu_memory_optimizations(
    vram_gib,
    ram_gib=0.0,
    *,
    disable_dynamic_vram=None,
    bypass_chunk_ffn=None,
    pinned_memory=None,
):
    """Auto-unlock >=32 GiB GPU optimizations (L40S/A100/H100) while keeping 24 GiB safe."""
    high_vram = vram_gib >= HIGH_VRAM_AUTO_GIB
    enough_ram_for_pinned = ram_gib >= PINNED_MEMORY_MIN_RAM_GIB
    notes = []

    if disable_dynamic_vram is None:
        use_disable_dynamic_vram = high_vram
    else:
        use_disable_dynamic_vram = bool(disable_dynamic_vram)
        if use_disable_dynamic_vram and 0 < vram_gib < HIGH_VRAM_AUTO_GIB:
            notes.append(f"VRAM {vram_gib:.1f} GiB < 32 GiB; giữ DynamicVRAM để tránh OOM")
            use_disable_dynamic_vram = False

    if bypass_chunk_ffn is None:
        use_bypass_chunk_ffn = high_vram
    else:
        use_bypass_chunk_ffn = bool(bypass_chunk_ffn)
        if use_bypass_chunk_ffn and 0 < vram_gib < HIGH_VRAM_AUTO_GIB:
            notes.append(f"VRAM {vram_gib:.1f} GiB < 32 GiB; giữ WanChunkFeedForward để tránh OOM")
            use_bypass_chunk_ffn = False

    if pinned_memory is None:
        use_pinned_memory = high_vram and enough_ram_for_pinned
    else:
        use_pinned_memory = bool(pinned_memory)
        if use_pinned_memory and 0 < ram_gib < PINNED_MEMORY_MIN_RAM_GIB:
            notes.append(
                f"Cảnh báo: RAM khả dụng {ram_gib:.1f} GiB < 48 GiB; pinned memory có thể gây cgroup OOM"
            )

    if high_vram:
        unlocked = []
        if disable_dynamic_vram is None and use_disable_dynamic_vram:
            unlocked.append("tắt DynamicVRAM")
        if bypass_chunk_ffn is None and use_bypass_chunk_ffn:
            unlocked.append("bỏ WanChunkFeedForward")
        if pinned_memory is None and use_pinned_memory:
            unlocked.append("bật pinned memory")
        if unlocked:
            extra = ""
            if pinned_memory is None and not use_pinned_memory and ram_gib > 0:
                extra = f" (giữ --disable-pinned-memory vì RAM {ram_gib:.1f} GiB < 48 GiB)"
            notes.append(
                f"Auto tối ưu GPU VRAM cao ({vram_gib:.1f} GiB >= 32 GiB): "
                + ", ".join(unlocked)
                + extra
            )

    return {
        "disable_dynamic_vram": use_disable_dynamic_vram,
        "bypass_chunk_ffn": use_bypass_chunk_ffn,
        "pinned_memory": use_pinned_memory,
        "notes": notes,
    }


def resolve_compile_cache_root(comfyui, cache_dir=None):
    """Choose a persistent directory for TorchInductor and Triton compile caches."""
    if cache_dir is not None:
        raw_cache = cache_dir
    else:
        raw_cache = (
            os.environ.get("SCAIL2_MODEL_CACHE")
            or os.environ.get("MINIMAX_H3_MODEL_CACHE")
            or "/mnt/minimax-h3"
        )
    if raw_cache:
        candidate = Path(raw_cache)
        if candidate.is_dir() and os.access(candidate, os.W_OK):
            return candidate / ".scail2-compile-cache"
    return Path(comfyui).resolve().parent / ".scail2-compile-cache"


def build_comfyui_command(
    comfyui,
    port,
    *,
    vram_gib=0.0,
    use_sage_attention=True,
    disable_pinned_memory=True,
    disable_dynamic_vram=False,
    fast_fp8=False,
):
    command = [
        sys.executable,
        str(Path(comfyui) / "main.py"),
        "--listen", "127.0.0.1",
        "--port", str(port),
        "--mmap-torch-files",
    ]
    if disable_pinned_memory:
        command.append("--disable-pinned-memory")
    if use_sage_attention:
        command.append("--use-sage-attention")
    if disable_dynamic_vram:
        command.append("--disable-dynamic-vram")
    if fast_fp8:
        command += ["--fast", "fp8_matrix_mult", "cublas_ops"]
    # Keep VRAM headroom on 24 GiB GPUs (L4 / RTX 4090) during context_sampling & VAE decode.
    if 0 < vram_gib <= 25.0:
        command += ["--reserve-vram", "1.5"]
    return command


def build_comfyui_env(comfyui, *, cache_dir=None, extra_env=None):
    env = os.environ.copy()
    alloc_conf = env.get("PYTORCH_CUDA_ALLOC_CONF", "")
    if "expandable_segments" not in alloc_conf:
        env["PYTORCH_CUDA_ALLOC_CONF"] = ",".join(filter(None, [alloc_conf, "expandable_segments:True"]))
    compile_root = resolve_compile_cache_root(comfyui, cache_dir=cache_dir)
    inductor_dir = Path(env.get("TORCHINDUCTOR_CACHE_DIR") or (compile_root / "inductor"))
    triton_dir = Path(env.get("TRITON_CACHE_DIR") or (compile_root / "triton"))
    try:
        inductor_dir.mkdir(parents=True, exist_ok=True)
        triton_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    env.setdefault("TORCHINDUCTOR_CACHE_DIR", str(inductor_dir))
    env.setdefault("TRITON_CACHE_DIR", str(triton_dir))
    env.setdefault("TORCHINDUCTOR_FX_GRAPH_CACHE", "1")
    env.setdefault("TORCHDYNAMO_CAPTURE_SCALAR_OUTPUTS", "1")
    if extra_env:
        for key, value in extra_env.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = str(value)
    return env


def start_comfyui(
    comfyui,
    port,
    log_path,
    *,
    vram_gib=0.0,
    use_sage_attention=True,
    disable_pinned_memory=True,
    disable_dynamic_vram=False,
    fast_fp8=False,
    cache_dir=None,
    extra_env=None,
):
    log_file = log_path.open("w", encoding="utf-8")
    command = build_comfyui_command(
        comfyui,
        port,
        vram_gib=vram_gib,
        use_sage_attention=use_sage_attention,
        disable_pinned_memory=disable_pinned_memory,
        disable_dynamic_vram=disable_dynamic_vram,
        fast_fp8=fast_fp8,
    )
    env = build_comfyui_env(comfyui, cache_dir=cache_dir, extra_env=extra_env)
    print("Khởi động ComfyUI:", " ".join(command), flush=True)
    print(f"Cache torch.compile: {env.get('TORCHINDUCTOR_CACHE_DIR')}", flush=True)
    process = subprocess.Popen(
        command,
        cwd=comfyui,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log_file.close()
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
            raise RuntimeError(f"ComfyUI dừng khi khởi động (exit {process.returncode}):\n{tail}")
        if server_ready(port):
            print(f"ComfyUI sẵn sàng tại 127.0.0.1:{port}", flush=True)
            return process, log_file
        time.sleep(2)
    process.terminate()
    log_file.close()
    raise RuntimeError(f"ComfyUI không sẵn sàng sau 240 giây; xem {log_path}")


def run_workflow(workflow, port):
    environment = os.environ.copy()
    environment["COMFY_LOCAL_URL"] = f"http://127.0.0.1:{port}"
    command = [
        comfy_executable(), "--json-stream", "run",
        "--workflow", str(workflow),
        "--where", "local",
        "--wait", "--timeout", "3600",
        "--output-node-ids", str(OUTPUT_NODE_ID),
    ]
    print("Queue workflow SCAIL2 qua comfy-cli", flush=True)
    process = subprocess.Popen(
        command,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    terminal = None
    execution_error = None
    prompt_id = None
    assert process.stdout is not None
    for raw_line in process.stdout:
        line = raw_line.rstrip()
        if not line:
            continue
        print(line, flush=True)
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        event_data = event.get("data") if isinstance(event.get("data"), dict) else {}
        prompt_id = event.get("prompt_id") or event_data.get("prompt_id") or prompt_id
        if event.get("type") == "envelope":
            terminal = event
        elif event.get("event") in {"execution_error", "execution_interrupted"}:
            execution_error = event
    code = process.wait()
    if execution_error:
        raise RuntimeError(f"ComfyUI execution failed: {execution_error}")
    if terminal and terminal.get("ok") is False:
        error = terminal.get("error") or {}
        details = error.get("details") or {}
        prompt_id = details.get("prompt_id") or prompt_id
        if error.get("code") == "ws_disconnected" and prompt_id and recover_disconnected_job(port, prompt_id):
            return prompt_id
        raise RuntimeError(f"ComfyUI trả lỗi: {error}")
    if code != 0:
        raise RuntimeError(f"comfy run thất bại với exit code {code}")
    return prompt_id


def find_outputs(comfyui, relative_output_dir):
    source_dir = comfyui / "output" / relative_output_dir
    videos = sorted(source_dir.rglob("*.mp4")) if source_dir.is_dir() else []
    if not videos:
        raise RuntimeError(f"Workflow hoàn tất nhưng không tìm thấy MP4 trong {source_dir}")
    return videos


def build_upscale_command(source, destination):
    return [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-i", str(source),
        "-map", "0:v:0", "-map", "0:a?",
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920",
        "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", str(destination),
    ]


def upscale_outputs(sources, local_output_dir):
    outputs = []
    for source in sources:
        destination = local_output_dir / source.name
        temporary = destination.with_name(destination.stem + ".upscaling.mp4")
        print(f"Upscale sau khi đã giải phóng ComfyUI: {source.name} → 1080x1920", flush=True)
        subprocess.run(build_upscale_command(source, temporary), check=True)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError(f"FFmpeg không tạo được output 1080x1920: {temporary}")
        temporary.replace(destination)
        outputs.append(destination)
        print(f"Thu output: {destination.name} ({destination.stat().st_size / 2**20:.1f} MiB)", flush=True)
    return outputs


def select_primary_native_videos(videos):
    """Drop silent intermediate MP4 when VHS wrote a matching *-audio.mp4 sibling."""
    video_set = set(videos)
    selected = []
    for source in videos:
        if source.with_name(f"{source.stem}-audio.mp4") in video_set:
            continue
        selected.append(source)
    return selected


def build_rtx_vsr_command(script_dir, input_paths, stage_dir, *, quality="ultra", size="short-edge", sharpen=False):
    script_path = Path(script_dir) / "rtx_vsr_upscale_pipeline.py"
    if not script_path.is_file():
        raise RuntimeError(f"Không tìm thấy rtx_vsr_upscale_pipeline.py tại {script_path}")
    cmd = [
        sys.executable,
        str(script_path),
        "--inputs",
        *[str(item) for item in input_paths],
        "--output-dir",
        str(stage_dir),
        "--quality",
        quality,
        "--size",
        size,
    ]
    if sharpen:
        cmd.append("--sharpen")
    return cmd


def run_rtx_vsr_auto_upscale(script_dir, input_paths, stage_dir, *, quality="ultra", size="short-edge", sharpen=False):
    """Run rtx_vsr_upscale_pipeline.py in a subprocess so NGX compat re-exec never re-runs SCAIL2."""
    cmd = build_rtx_vsr_command(
        script_dir,
        input_paths,
        stage_dir,
        quality=quality,
        size=size,
        sharpen=sharpen,
    )
    subprocess.run(cmd, check=True)
    report_path = Path(stage_dir) / "run-report.json"
    if not report_path.is_file():
        raise RuntimeError(f"RTX VSR hoàn tất nhưng không tìm thấy {report_path}")
    return json.loads(report_path.read_text(encoding="utf-8"))


def build_relayvsr_argv(
    preset,
    comfyui,
    input_paths,
    stage_dir,
    *,
    short_edge=0,
    preserve_native=False,
    port=8189,
):
    argv = [
        "--preset",
        preset,
        "--comfyui",
        str(comfyui),
        "--inputs",
        *[str(path) for path in input_paths],
        "--output-dir",
        str(stage_dir),
        "--short-edge",
        str(int(short_edge or 0)),
        "--port",
        str(port),
    ]
    if preserve_native:
        argv.append("--preserve-native")
    return argv


def copy_native_outputs(sources, local_output_dir):
    outputs = []
    for source in sources:
        destination = local_output_dir / source.name
        shutil.copy2(source, destination)
        outputs.append(destination)
        print(f"Thu output gốc: {destination.name} ({destination.stat().st_size / 2**20:.1f} MiB)", flush=True)
    return outputs


def run_post_rife(args, comfyui, native_videos, output_dir, script_dir, installer, timings):
    """Interpolate native videos from render FPS to args.rife_fps using RIFE v4.26 on GPU."""
    selected = select_primary_native_videos(native_videos)
    target_fps = float(getattr(args, "rife_fps", 0.0) or 0.0)
    render_fps = float(getattr(args, "fps", 30) or 30)
    if target_fps <= 0 or target_fps <= render_fps + 0.1:
        return selected, None

    rife_script = Path(script_dir) / "rife_interpolate.py"
    if not rife_script.is_file():
        raise RuntimeError(f"Không tìm thấy rife_interpolate.py tại {rife_script}")
    spec = importlib.util.spec_from_file_location("rife_interpolate", rife_script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Không load được {rife_script}")
    rife_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rife_mod)

    stage_dir = output_dir / ".rife_stage"
    stage_dir.mkdir(parents=True, exist_ok=True)
    fps_tag = int(round(target_fps))
    crf = 12 if args.upscale_preset == "none" else 6
    interpolated = []
    reports = []
    with installer.record_stage(timings, "rife_interpolate"):
        for source in selected:
            dest = stage_dir / f"{source.stem}_rife{fps_tag}.mp4"
            reports.append(
                rife_mod.interpolate_video(
                    source,
                    dest,
                    target_fps=target_fps,
                    comfyui=comfyui,
                    crf=crf,
                )
            )
            interpolated.append(dest)
    return interpolated, reports


def run_post_upscale(args, comfyui, native_videos, output_dir, script_dir, installer, timings):
    """Apply configured post-render RIFE interpolation and upscale (Lanczos, none, RTX VSR, or RelayVSR X2)."""
    selected, rife_report = run_post_rife(args, comfyui, native_videos, output_dir, script_dir, installer, timings)
    rife_stage_dir = output_dir / ".rife_stage"
    try:
        if args.upscale_preset == "lanczos":
            with installer.record_stage(timings, "upscale"):
                return upscale_outputs(selected, output_dir), None, rife_report

        with installer.record_stage(timings, "collect_outputs"):
            outputs = copy_native_outputs(selected, output_dir)

        if args.upscale_preset == "none":
            return outputs, None, rife_report

        if str(script_dir) not in sys.path:
            sys.path.insert(0, str(script_dir))
        try:
            import relayvsr_upscale_pipeline as relayvsr
        except ImportError:
            relayvsr = None

        if relayvsr is not None:
            relayvsr.release_local_cuda_cache()
            relayvsr.verify_available_vram(label=f"Auto-upscale {args.upscale_preset}")

        stage_dir = output_dir / ".upscale_stage"
        stage_dir.mkdir(parents=True, exist_ok=True)
        try:
            if args.upscale_preset == "rtx_vsr_upscale":
                with installer.record_stage(timings, "auto_upscale"):
                    upscale_report = run_rtx_vsr_auto_upscale(
                        script_dir,
                        outputs,
                        stage_dir,
                        quality=args.upscale_rtx_quality,
                        size=args.upscale_rtx_size,
                        sharpen=args.upscale_rtx_sharpen,
                    )
            else:
                if relayvsr is None:
                    raise RuntimeError(f"Không tìm thấy relayvsr_upscale_pipeline.py tại {script_dir}")
                upscale_argv = build_relayvsr_argv(
                    args.upscale_preset,
                    comfyui,
                    outputs,
                    stage_dir,
                    short_edge=args.upscale_short_edge,
                    preserve_native=args.upscale_preserve_native,
                    port=args.port,
                )
                with installer.record_stage(timings, "auto_upscale"):
                    upscale_report = relayvsr.main(upscale_argv)

            for upscaled_name in upscale_report.get("outputs", []):
                src_up = stage_dir / upscaled_name
                if src_up.is_file():
                    dest_up = output_dir / upscaled_name
                    shutil.copy2(src_up, dest_up)
                    outputs.append(dest_up)
                    print(f"Thu output upscale: {dest_up.name} ({dest_up.stat().st_size / 2**20:.1f} MiB)", flush=True)
            for diag in ("comfyui.log", "relayvsr-api-prompt.json"):
                diag_src = stage_dir / diag
                if diag_src.is_file():
                    shutil.copy2(diag_src, output_dir / f"upscale-{diag}")
            return outputs, upscale_report, rife_report
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)
    finally:
        if rife_stage_dir.is_dir():
            shutil.rmtree(rife_stage_dir, ignore_errors=True)


def configure_scene_composite_caches(installer):
    """Persist BiRefNet ONNX weights and PyMatting/Numba JIT cache on the model volume."""
    cache_dir = (
        installer.resolve_model_cache_dir()
        if hasattr(installer, "resolve_model_cache_dir")
        else None
    )
    if cache_dir is not None:
        u2net_home = Path(cache_dir) / "u2net"
        numba_cache = Path(cache_dir) / ".scail2-numba-cache"
    else:
        u2net_home = Path(os.environ.get("U2NET_HOME") or (Path.home() / ".u2net"))
        numba_cache = Path(os.environ.get("NUMBA_CACHE_DIR") or "/tmp/gcr-numba-cache")
    u2net_home.mkdir(parents=True, exist_ok=True)
    numba_cache.mkdir(parents=True, exist_ok=True)
    os.environ["U2NET_HOME"] = str(u2net_home)
    os.environ["NUMBA_CACHE_DIR"] = str(numba_cache)
    return u2net_home, numba_cache


def probe_scene_composite_runtime(python=sys.executable):
    """Verify rembg/onnxruntime/PyMatting/Numba import cleanly in an isolated subprocess."""
    probe = (
        "import onnxruntime, rembg, scipy\n"
        "from pymatting.foreground.estimate_foreground_ml import estimate_foreground_ml\n"
    )
    try:
        result = subprocess.run(
            [python, "-c", probe],
            capture_output=True,
            text=True,
            timeout=90,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if result.returncode == 0:
        return True, ""
    lines = [line.strip() for line in (result.stderr or result.stdout or "").splitlines() if line.strip()]
    return False, lines[-1] if lines else f"exit code {result.returncode}"


def _install_scene_composite_packages(installer, package_spec):
    torch_constraints = (
        installer._torch_constraint_lines(sys.executable)
        if hasattr(installer, "_torch_constraint_lines")
        else []
    )
    if torch_constraints:
        with tempfile.NamedTemporaryFile("w", suffix="-torch-constraints.txt", encoding="utf-8") as handle:
            handle.write("\n".join(torch_constraints) + "\n")
            handle.flush()
            installer.pip_install(
                sys.executable,
                "-c",
                handle.name,
                "--quiet",
                package_spec,
                *SCENE_COMPOSITE_COMPAT_SPECS,
            )
    else:
        installer.pip_install(
            sys.executable,
            "--quiet",
            package_spec,
            *SCENE_COMPOSITE_COMPAT_SPECS,
        )


def ensure_scene_composite_runtime(installer):
    """Ensure rembg + PyMatting + BiRefNet-portrait ONNX are ready on the remote GPU host."""
    u2net_home, _numba_cache = configure_scene_composite_caches(installer)
    missing_pkgs = [
        pkg
        for pkg in ("rembg", "pymatting", "scipy", "onnxruntime")
        if importlib.util.find_spec(pkg) is None
    ]
    probe_error = ""
    if not missing_pkgs:
        probe_ok, probe_error = probe_scene_composite_runtime(sys.executable)
    else:
        probe_ok = False

    if missing_pkgs or not probe_ok:
        if missing_pkgs:
            print(
                f"Cài runtime tách nền BiRefNet GPU trên remote ({', '.join(missing_pkgs)})…",
                flush=True,
            )
        else:
            print(
                f"Runtime tách nền BiRefNet/PyMatting gặp lỗi tương thích ({probe_error}); "
                "tự đồng bộ lại numpy<2.6 + numba>=0.64…",
                flush=True,
            )
        try:
            _install_scene_composite_packages(installer, "rembg[gpu]==2.0.67")
        except Exception as gpu_err:
            print(
                f"Không cài được rembg[gpu] ({gpu_err}); chuyển sang rembg[cpu]==2.0.67…",
                flush=True,
            )
            _install_scene_composite_packages(installer, "rembg[cpu]==2.0.67")
        importlib.invalidate_caches()

    model_path = u2net_home / BIREFNET_PORTRAIT_FILENAME
    if not installer.model_cached(model_path):
        print(f"Tải trước {BIREFNET_PORTRAIT_FILENAME} vào {u2net_home}…", flush=True)
        installer.download(BIREFNET_PORTRAIT_URL, model_path)
    return u2net_home


def load_composite_scene_module(script_dir):
    candidates = [
        Path(script_dir) / "composite_scene.py",
        Path(script_dir).parent / "scripts" / "composite_scene.py",
    ]
    script_path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if script_path is None:
        raise RuntimeError(f"Không tìm thấy composite_scene.py trong {script_dir}")
    spec = importlib.util.spec_from_file_location("composite_scene", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Không load được {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def composite_scene_remote(
    subject_path,
    scene_path,
    destination_path,
    preview_path,
    *,
    script_dir,
    installer,
):
    """Run BiRefNet-portrait + PyMatting anti-halo compositing on the remote GPU host."""
    ensure_scene_composite_runtime(installer)
    composite_mod = load_composite_scene_module(script_dir)
    print(
        f"Tách nền BiRefNet + khử viền trắng & ghép bối cảnh trên GPU remote · "
        f"{Path(subject_path).name} + {Path(scene_path).name}",
        flush=True,
    )
    subject_rgba = composite_mod.load_exif_image(Path(subject_path)).convert("RGBA")
    scene_img = composite_mod.load_exif_image(Path(scene_path))
    result, meta = composite_mod.composite_subject_onto_scene(
        subject_rgba,
        scene_img,
        device="auto",
    )
    destination_path = Path(destination_path)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    result.save(destination_path, format="PNG")
    if preview_path is not None:
        preview_path = Path(preview_path)
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(destination_path, preview_path)
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass
    print(
        f"Đã ghép bối cảnh sạch viền trên remote ({meta['mask_source']} · {meta['provider']}, "
        f"{meta['output_size'][0]}×{meta['output_size'][1]}, {meta['elapsed_seconds']:.1f}s) "
        f"→ {destination_path.name} (bỏ qua SAM3 cutout)",
        flush=True,
    )
    return meta


def stop_comfyui(process, log_file):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
    if log_file is not None and not log_file.closed:
        log_file.close()


def main():
    args = parse_args()
    comfyui = Path(args.comfyui).expanduser().resolve()
    workflow = Path(args.workflow).resolve()
    images = [Path(item).resolve() for item in args.image]
    if len(images) > 2:
        raise RuntimeError("SCAIL2 chỉ nhận tối đa 2 ảnh tham chiếu (1: Toàn thân, 2: Cận cảnh mặt)")
    image = images[0]
    face_image = images[1] if len(images) > 1 else None
    scene_image = Path(args.scene_image).resolve() if args.scene_image else None
    video = Path(args.video).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    script_dir = Path(__file__).resolve().parent

    if (
        not image.is_file()
        or (face_image is not None and not face_image.is_file())
        or (scene_image is not None and not scene_image.is_file())
        or not video.is_file()
        or not workflow.is_file()
    ):
        raise RuntimeError("Thiếu ảnh, video hoặc workflow trên remote")

    installer = load_installer(script_dir)
    installer.reexec_with_torch_python_if_available()
    timings = {}
    skip_setup = bool(args.skip_setup) or os.environ.get("SCAIL2_SKIP_SETUP") == "1"
    with installer.record_stage(timings, "setup"):
        ensure_installation(
            comfyui,
            workflow,
            output_dir,
            script_dir,
            installer,
            timings,
            skip_setup=skip_setup,
        )
        if not skip_setup:
            ensure_context_sampling_plugin(comfyui, workflow, installer)
    if not installer.scail2_comfyui_ready(comfyui):
        raise RuntimeError(f"ComfyUI tại {comfyui} vẫn thiếu SCAIL2ColoredMask/SAM3 sau khi cập nhật")
    job_tag = workflow.parent.name.replace("/", "_")
    comfy_input_root = comfyui / "input"
    comfy_input_root.mkdir(parents=True, exist_ok=True)
    input_prefix = f"gpu-cloud-runner-{job_tag}"
    use_remote_scene_composite = bool(scene_image is not None and args.scene_composite)
    image_suffix = ".png" if use_remote_scene_composite else (image.suffix.lower() or ".png")
    image_target = comfy_input_root / f"{input_prefix}-reference{image_suffix}"
    face_target = (
        comfy_input_root / f"{input_prefix}-face{face_image.suffix.lower() or '.png'}"
        if face_image is not None
        else None
    )
    scene_target = (
        comfy_input_root / f"{input_prefix}-scene{scene_image.suffix.lower() or '.png'}"
        if (scene_image is not None and not use_remote_scene_composite)
        else None
    )
    # VHS enumerates videos from the input root when ComfyUI starts. Keeping the
    # generated video at the root makes it appear in the server's COMBO options.
    render_fps = max(1, int(args.fps))
    video_target = comfy_input_root / f"{input_prefix}-driving-{render_fps}fps.mp4"
    relative_output_dir = Path("gpu-cloud-runner") / job_tag
    patched_workflow = workflow.parent / "scail2-run.json"
    frame_cap = workflow_frame_cap(workflow, fps=render_fps)
    decode_height, output_name_prefix = workflow_runtime_options(workflow)
    torch_compile = detect_torch_compile_support()
    vram_gib = detect_gpu_vram_gib()
    ram_gib = detect_available_ram_gib()
    if vram_gib > 0 or ram_gib > 0:
        parts = []
        if vram_gib > 0:
            parts.append(f"GPU VRAM: {vram_gib:.1f} GiB")
        if ram_gib > 0:
            parts.append(f"RAM khả dụng: {ram_gib:.1f} GiB")
        print(" · ".join(parts), flush=True)

    use_sol_attn = bool(args.sol_attn)
    sol_ref_sinks = False
    if use_sol_attn and not sparse_attention_available(comfyui):
        print(
            "ComfyUI chưa có comfy_extras/nodes_sparse_attention.py (yêu cầu >= v0.44); bỏ qua Sol-Attn",
            flush=True,
        )
        use_sol_attn = False
    if use_sol_attn:
        sol_ref_sinks = ensure_scail2_sol_attn_sink_hook(comfyui) is not None
        if sol_ref_sinks:
            print("Đã cài hook Sol-Attn reference sinks cho SCAILWanModel (giữ dense toàn bộ token ảnh tham chiếu)", flush=True)
    use_fast_fp8 = bool(args.fast_fp8)
    if use_fast_fp8 and not detect_ada_fp8_support():
        print("GPU không phải Ada/SM89+; bỏ qua --fast fp8_matrix_mult cublas_ops", flush=True)
        use_fast_fp8 = False
    mem_opts = resolve_gpu_memory_optimizations(
        vram_gib,
        ram_gib,
        disable_dynamic_vram=args.disable_dynamic_vram,
        bypass_chunk_ffn=args.bypass_chunk_ffn,
        pinned_memory=args.pinned_memory,
    )
    for note in mem_opts["notes"]:
        print(note, flush=True)
    use_disable_dynamic_vram = mem_opts["disable_dynamic_vram"]
    use_bypass_chunk_ffn = mem_opts["bypass_chunk_ffn"]
    use_pinned_memory = mem_opts["pinned_memory"]

    merged_model_name = None
    merged_lora_node_ids = []
    if args.premerge_loras:
        merged_model_name, merged_lora_node_ids = prepare_premerged_model(
            comfyui,
            workflow,
            installer,
            lightx2v_strength=args.lightx2v_strength,
            timings=timings,
        )

    port = reserve_port(args.port)
    comfy_log = output_dir / "comfyui.log"
    process = None
    log_file = None
    scene_composite_meta = None
    try:
        if use_remote_scene_composite:
            with installer.record_stage(timings, "scene_composite"):
                scene_composite_meta = composite_scene_remote(
                    image,
                    scene_image,
                    image_target,
                    output_dir / "composited-reference.png",
                    script_dir=script_dir,
                    installer=installer,
                )
        with installer.record_stage(timings, "prepare_inputs"):
            if not use_remote_scene_composite:
                shutil.copy2(image, image_target)
            if face_image is not None and face_target is not None:
                shutil.copy2(face_image, face_target)
            if scene_image is not None and scene_target is not None:
                shutil.copy2(scene_image, scene_target)
                print(f"Đã nạp ảnh background (scene_image + SAM3 cutout): {scene_image.name}", flush=True)
            normalize_video(video, video_target, frame_cap, decode_height=decode_height, fps=render_fps)
            actual_frames = min(video_frame_count(video_target), frame_cap)
            print(
                f"Driving video sau chuẩn hóa: {actual_frames}/{frame_cap} frame ({actual_frames / render_fps:.1f}s @ {render_fps} FPS)",
                flush=True,
            )
        target_frames = patch_workflow(
            workflow,
            patched_workflow,
            image_target.name,
            video_target.name,
            (relative_output_dir / output_name_prefix).as_posix(),
            sage_attention_mode=None,
            torch_compile=torch_compile,
            target_frames=actual_frames,
            face_image_name=face_target.name if face_target is not None else None,
            scene_image_name=scene_target.name if scene_target is not None else None,
            fps=render_fps,
            steps=args.steps,
            lightx2v_strength=args.lightx2v_strength,
            sol_attn=use_sol_attn,
            sol_tau=args.sol_tau,
            sol_start_percent=args.sol_start_percent,
            sol_end_percent=args.sol_end_percent,
            sol_dense_blocks=args.sol_dense_blocks,
            bypass_chunk_ffn=use_bypass_chunk_ffn,
            disable_dynamic_vram=use_disable_dynamic_vram,
            merged_model_name=merged_model_name,
            merged_lora_node_ids=merged_lora_node_ids,
            composited_reference=use_remote_scene_composite,
        )
        print(
            f"Workflow đã patch ({target_frames} frame @ {render_fps} FPS"
            f"{f', {args.steps} steps' if args.steps else ''}"
            f"{f', lightx2v={args.lightx2v_strength:g}' if args.lightx2v_strength is not None else ''}"
            f"{f', sol-attn(tau={args.sol_tau:g}, end={args.sol_end_percent:g}, ref-sinks={sol_ref_sinks})' if use_sol_attn else ''}"
            f"{', fast-fp8' if use_fast_fp8 else ''}"
            f"{', premerged-loras' if merged_model_name else ''}"
            f"{', no-dynamic-vram' if use_disable_dynamic_vram else ''}"
            f"{', no-chunk-ffn' if use_bypass_chunk_ffn else ''}"
            f"{', pinned-mem' if use_pinned_memory else ''}): "
            f"model node {MODEL_NODE_ID}, image node {IMAGE_NODE_ID}, video node {VIDEO_NODE_ID}, output node {OUTPUT_NODE_ID}",
            flush=True,
        )
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = start_comfyui(
                comfyui,
                port,
                comfy_log,
                vram_gib=vram_gib,
                disable_pinned_memory=not use_pinned_memory,
                disable_dynamic_vram=use_disable_dynamic_vram,
                fast_fp8=use_fast_fp8,
            )
        try:
            with installer.record_stage(timings, "render"):
                run_workflow(patched_workflow, port)
        except Exception as error:
            if log_file is not None:
                log_file.flush()
            tail = comfy_log.read_text(encoding="utf-8", errors="replace")[-8000:] if comfy_log.is_file() else ""
            suffix = f"\n--- ComfyUI log tail ---\n{tail}" if tail else ""
            raise RuntimeError(f"{error}{suffix}") from error
        native_videos = find_outputs(comfyui, relative_output_dir)
        # Reclaim FP8 diffusion/VAE/SAM/T5 memory before post-render RIFE / upscale.
        needs_gpu_post = args.upscale_preset not in {"lanczos", "none"} or float(args.rife_fps or 0.0) > render_fps
        if needs_gpu_post:
            if str(script_dir) not in sys.path:
                sys.path.insert(0, str(script_dir))
            try:
                import relayvsr_upscale_pipeline as relayvsr

                relayvsr.release_comfyui_memory(port)
            except Exception:
                pass
        stop_comfyui(process, log_file)
        process = None
        log_file = None
        videos, upscale_report, rife_report = run_post_upscale(
            args, comfyui, native_videos, output_dir, script_dir, installer, timings
        )
        report = {
            "workflow": workflow.name,
            "setup_skipped": skip_setup,
            "image": image.name,
            "face_image": face_image.name if face_image is not None else None,
            "scene_image": scene_image.name if scene_image is not None else None,
            "video": video.name,
            "normalized_video": str(video_target),
            "render_fps": render_fps,
            "steps": args.steps,
            "lightx2v_strength": args.lightx2v_strength,
            "sol_attn": use_sol_attn,
            "sol_tau": args.sol_tau if use_sol_attn else None,
            "sol_start_percent": args.sol_start_percent if use_sol_attn else None,
            "sol_end_percent": args.sol_end_percent if use_sol_attn else None,
            "sol_dense_blocks": args.sol_dense_blocks if use_sol_attn else None,
            "sol_ref_sinks": sol_ref_sinks if use_sol_attn else False,
            "fast_fp8": use_fast_fp8,
            "premerge_loras": bool(merged_model_name),
            "merged_model": merged_model_name,
            "gpu_vram_gib": vram_gib or None,
            "available_ram_gib": ram_gib or None,
            "disable_dynamic_vram": use_disable_dynamic_vram,
            "bypass_chunk_ffn": use_bypass_chunk_ffn,
            "pinned_memory": use_pinned_memory,
            "scene_composited_remote": use_remote_scene_composite,
            "scene_composite_report": scene_composite_meta,
            "scene_sam_builder": bool(scene_target is not None),
            "rife_fps": float(args.rife_fps or 0.0) or None,
            "rife_report": rife_report,
            "upscale_preset": args.upscale_preset,
            "upscale_report": upscale_report,
            "outputs": [path.name for path in videos],
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (output_dir / "run-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Hoàn tất SCAIL2: {len(videos)} MP4", flush=True)
    finally:
        stop_comfyui(process, log_file)
        image_target.unlink(missing_ok=True)
        if face_target is not None:
            face_target.unlink(missing_ok=True)
        if scene_target is not None:
            scene_target.unlink(missing_ok=True)
        video_target.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
