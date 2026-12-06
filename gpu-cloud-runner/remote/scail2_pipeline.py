#!/usr/bin/env python3
"""Prepare inputs, run the SCAIL2 UI workflow on ComfyUI, and collect MP4 output."""

import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


VIDEO_NODE_ID = 41
IMAGE_NODE_ID = 42
FACE_IMAGE_NODE_ID = 55
REFERENCE_PACK_NODE_ID = 34
OUTPUT_NODE_ID = 44
MODEL_NODE_ID = 16
TRIM_NODE_ID = 48
RESIZE_NODE_ID = 49
LOW_MEMORY_MODEL = "wan2.1_14B_SCAIL_2_fp8_scaled.safetensors"
MAX_OUTPUT_FRAMES = 450
EXTENDED_OUTPUT_FRAMES = 600
EXTENDED_NATIVE_BOUND = 704
GUARDED_GENERATION_FRAMES = 453


def parse_args():
    parser = argparse.ArgumentParser(description="SCAIL2 v4.6–v5.3 end-to-end runner")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--image", nargs="+", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--port", type=int, default=8189)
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
    for filename, (directory, _url) in installer.MODEL_SPECS.items():
        model = comfyui / "models" / directory / filename
        if not installer.model_cached(model):
            return False
    return installer.sageattention_ready(sys.executable)


def ensure_installation(comfyui, workflow, output_dir, script_dir, installer, timings=None):
    if timings is None:
        timings = {}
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


def build_ffmpeg_command(source, destination, has_audio, frame_cap=MAX_OUTPUT_FRAMES, decode_height=None):
    command = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-i", str(source)]
    if has_audio:
        command += ["-map", "0:v:0", "-map", "0:a:0", "-af", "apad"]
    else:
        command += [
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-map", "0:v:0", "-map", "1:a:0",
        ]
    filters = ["fps=30"]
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


def normalize_video(source, destination, frame_cap=MAX_OUTPUT_FRAMES, decode_height=None):
    print(f"Chuẩn hóa driving video: 30 FPS CFR, tối đa {frame_cap} frame (clip ngắn giữ nguyên thời lượng)", flush=True)
    has_audio = video_has_audio(source)
    print("Giữ audio gốc" if has_audio else "Video không có audio; thêm silent AAC track", flush=True)
    subprocess.run(build_ffmpeg_command(source, destination, has_audio, frame_cap, decode_height), check=True)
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


def configure_duration(workflow, target_frames):
    """Adjust frame_load_cap, 4n+1 WAN guard chain, and output trim to match target_frames."""
    guard = wan_guard_count(target_frames)
    guarded_frames = target_frames + guard

    video_node = find_node(workflow, VIDEO_NODE_ID, "VHS_LoadVideo")
    sampler_node = find_node(workflow, 21, "SCAIL2SimpleVideo")
    trim_node = find_node(workflow, TRIM_NODE_ID, "ImageFromBatch")
    last_frame_node = find_node(workflow, 50, "ImageFromBatch")
    first_guard_node = find_node(workflow, 51, "ImageBatch")
    fit_node = find_node(workflow, 1, "SCAIL2FitVideo")
    driving_resize_node = find_node(workflow, 35, "ImageResizeKJv2")

    video_node["widgets_values"]["frame_load_cap"] = target_frames
    video_node["title"] = f"DRIVING: load up to {target_frames} native 30fps frames ({target_frames / 30:.1f}s)"
    last_frame_node["widgets_values"] = [target_frames - 1, 1]
    last_frame_node["title"] = f"LAST FRAME ONLY | index {target_frames - 1} for {guarded_frames}-frame guard"
    sampler_values = sampler_node.get("widgets_values")
    if not isinstance(sampler_values, list) or len(sampler_values) < 7:
        raise RuntimeError("Node SCAIL2SimpleVideo không có max_frames hợp lệ")
    sampler_values[6] = guarded_frames
    sampler_node["title"] = f"SCAIL2 | {guarded_frames} guarded → {target_frames} output frames"
    trim_node["widgets_values"] = [0, target_frames]
    trim_node["title"] = f"OUTPUT TRIM | first {target_frames} frames ({target_frames / 30:.1f}s at 30 FPS)"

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


def configure_torch_compile(workflow, enable=None):
    """Enable TorchCompileModelAdvanced on Ada+ GPUs or bypass it safely on Ampere."""
    if enable is None:
        return
    compile_nodes = [node for node in workflow.get("nodes", []) if node.get("type") == "TorchCompileModelAdvanced"]
    if not compile_nodes:
        return
    nodes_by_id = {node.get("id"): node for node in workflow.get("nodes", [])}
    for compile_node in compile_nodes:
        if enable:
            compile_node["mode"] = 0
            continue
        compile_node["mode"] = 4
        model_input = next((item for item in compile_node.get("inputs", []) if item.get("name") == "model"), None)
        if model_input is None:
            continue
        in_link_id = model_input.get("link")
        if in_link_id is None:
            continue
        in_link = next((link for link in workflow.get("links", []) if link[0] == in_link_id), None)
        if in_link is None:
            continue
        upstream_id, upstream_slot = in_link[1], in_link[2]
        upstream_node = nodes_by_id.get(upstream_id)
        out_slot = next(iter(compile_node.get("outputs", [])), None)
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


def workflow_frame_cap(workflow_path):
    with workflow_path.open(encoding="utf-8") as handle:
        workflow = json.load(handle)
    video_node = find_node(workflow, VIDEO_NODE_ID, "VHS_LoadVideo")
    video_values = video_node.get("widgets_values")
    raw_cap = video_values.get("frame_load_cap") if isinstance(video_values, dict) else None
    return EXTENDED_OUTPUT_FRAMES if raw_cap == EXTENDED_OUTPUT_FRAMES else MAX_OUTPUT_FRAMES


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
):
    with source.open(encoding="utf-8") as handle:
        workflow = json.load(handle)

    image_node = find_node(workflow, IMAGE_NODE_ID, "LoadImage")
    image_values = image_node.get("widgets_values")
    if not isinstance(image_values, list) or not image_values:
        raise RuntimeError("Node LoadImage không có widgets_values hợp lệ")
    image_values[0] = image_name
    configure_face_reference(workflow, face_image_name=face_image_name)

    video_node = find_node(workflow, VIDEO_NODE_ID, "VHS_LoadVideo")
    video_values = video_node.get("widgets_values")
    if not isinstance(video_values, dict):
        raise RuntimeError("Node VHS_LoadVideo không có widgets_values hợp lệ")
    video_values["video"] = video_name
    video_values["force_rate"] = 30.0
    # New VideoHelperSuite versions expose force_rate as FLOAT. Legacy v4.6
    # connected it to an Int node (rejected by comfy-cli), while v5.2 connects
    # SimpleMath+.FLOAT which is type-compatible and should be preserved.
    force_rate_input = next((item for item in video_node.get("inputs", []) if item.get("name") == "force_rate"), None)
    force_rate_link_id = force_rate_input.get("link") if force_rate_input else None
    if force_rate_link_id is not None:
        force_rate_link = next((link for link in workflow.get("links", []) if link[0] == force_rate_link_id), None)
        if force_rate_link is None or force_rate_link[5] != "FLOAT":
            disconnect_input(workflow, video_node, "force_rate")
    preset_cap = EXTENDED_OUTPUT_FRAMES if video_values.get("frame_load_cap") == EXTENDED_OUTPUT_FRAMES else MAX_OUTPUT_FRAMES
    effective_frames = min(int(target_frames), preset_cap) if target_frames is not None else preset_cap
    if effective_frames != EXTENDED_OUTPUT_FRAMES or video_values.get("frame_load_cap") != EXTENDED_OUTPUT_FRAMES:
        configure_duration(workflow, effective_frames)

    output_node = find_node(workflow, OUTPUT_NODE_ID, "VHS_VideoCombine")
    output_values = output_node.get("widgets_values")
    if not isinstance(output_values, dict):
        raise RuntimeError("Node VHS_VideoCombine không có widgets_values hợp lệ")
    output_values["filename_prefix"] = output_prefix
    output_values["frame_rate"] = 30
    output_values["no_preview"] = True
    output_node["title"] = "LOW MEMORY NATIVE OUTPUT | runner upscales after ComfyUI exits"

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

    configure_torch_compile(workflow, enable=torch_compile)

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


def start_comfyui(comfyui, port, log_path):
    log_file = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, str(comfyui / "main.py"), "--listen", "127.0.0.1", "--port", str(port)],
        cwd=comfyui,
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
    video = Path(args.video).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    script_dir = Path(__file__).resolve().parent

    if not image.is_file() or (face_image is not None and not face_image.is_file()) or not video.is_file() or not workflow.is_file():
        raise RuntimeError("Thiếu ảnh, video hoặc workflow trên remote")

    installer = load_installer(script_dir)
    installer.reexec_with_torch_python_if_available()
    timings = {}
    with installer.record_stage(timings, "setup"):
        ensure_installation(comfyui, workflow, output_dir, script_dir, installer, timings)
        ensure_context_sampling_plugin(comfyui, workflow, installer)
    if not installer.scail2_comfyui_ready(comfyui):
        raise RuntimeError(f"ComfyUI tại {comfyui} vẫn thiếu SCAIL2ColoredMask/SAM3 sau khi cập nhật")
    job_tag = workflow.parent.name.replace("/", "_")
    comfy_input_root = comfyui / "input"
    comfy_input_root.mkdir(parents=True, exist_ok=True)
    input_prefix = f"gpu-cloud-runner-{job_tag}"
    image_target = comfy_input_root / f"{input_prefix}-reference{image.suffix.lower() or '.png'}"
    face_target = (
        comfy_input_root / f"{input_prefix}-face{face_image.suffix.lower() or '.png'}"
        if face_image is not None
        else None
    )
    # VHS enumerates videos from the input root when ComfyUI starts. Keeping the
    # generated video at the root makes it appear in the server's COMBO options.
    video_target = comfy_input_root / f"{input_prefix}-driving-30fps.mp4"
    relative_output_dir = Path("gpu-cloud-runner") / job_tag
    patched_workflow = workflow.parent / "scail2-run.json"
    frame_cap = workflow_frame_cap(workflow)
    decode_height, output_name_prefix = workflow_runtime_options(workflow)
    torch_compile = detect_torch_compile_support()

    port = reserve_port(args.port)
    comfy_log = output_dir / "comfyui.log"
    process = None
    log_file = None
    try:
        with installer.record_stage(timings, "prepare_inputs"):
            shutil.copy2(image, image_target)
            if face_image is not None and face_target is not None:
                shutil.copy2(face_image, face_target)
            normalize_video(video, video_target, frame_cap, decode_height=decode_height)
            actual_frames = min(video_frame_count(video_target), frame_cap)
            print(
                f"Driving video sau chuẩn hóa: {actual_frames}/{frame_cap} frame ({actual_frames / 30:.1f}s @ 30 FPS)",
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
        )
        print(
            f"Workflow đã patch ({target_frames} frame): model node {MODEL_NODE_ID}, "
            f"image node {IMAGE_NODE_ID}, video node {VIDEO_NODE_ID}, output node {OUTPUT_NODE_ID}",
            flush=True,
        )
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = start_comfyui(comfyui, port, comfy_log)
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
        # Reclaim FP8 diffusion/VAE/SAM/T5 memory before CPU-side upscale.
        stop_comfyui(process, log_file)
        process = None
        log_file = None
        with installer.record_stage(timings, "upscale"):
            videos = upscale_outputs(native_videos, output_dir)
        report = {
            "workflow": workflow.name,
            "image": image.name,
            "face_image": face_image.name if face_image is not None else None,
            "video": video.name,
            "normalized_video": str(video_target),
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
        video_target.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
