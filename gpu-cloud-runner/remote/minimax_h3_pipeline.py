#!/usr/bin/env python3
"""Run MiniMax H3 FL2VA / I2VA / T2VA on ComfyUI with SageAttention and memory optimizations."""

import argparse
import http.client
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
import uuid

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import minimax_h3_installer as installer

emit_progress = installer.emit_progress


CANVAS_MULTIPLE = 32
BASE_SHORT_EDGE = 768
MAX_PIXELS = 768 * 1344
FPS = 24
DEFAULT_DURATION_SECONDS = 7.0
DEFAULT_STANDARD_STEPS = 20
DEFAULT_FL2V_TURBO_STEPS = 8
DEFAULT_REF2V_TURBO_STEPS = 4
DEFAULT_TURBO_STEPS = DEFAULT_FL2V_TURBO_STEPS


def normalize_ref_prompt(prompt):
    """Convert Toonflow `{{ref N}}` / `{{video N}}` / `{{audio N}}` placeholders into MiniMax H3 tags."""
    text = re.sub(r"\{\{ref\s+(\d+)\}\}", r"<Picture \1>", prompt)
    text = re.sub(r"\{\{video\s+(\d+)\}\}", r"<Video \1>", text)
    return re.sub(r"\{\{audio\s+(\d+)\}\}", r"<Audio \1>", text)


def apply_realism_prompt_trigger(prompt, realism_strength=0.0):
    """Ensure fal/MiniMax-H3-Realism-People-LoRA's trigger `r34l1sm` is present when enabled."""
    text = str(prompt or "").strip()
    if float(realism_strength or 0.0) <= 0.0:
        return text
    if re.search(r"\br34l1sm\b", text, flags=re.IGNORECASE):
        return text
    return f"r34l1sm, {text}" if text else "r34l1sm"


def ratio_to_size(ratio_text):
    match = re.fullmatch(r"\s*([1-9]\d{0,3})\s*:\s*([1-9]\d{0,3})\s*", str(ratio_text or ""))
    if not match:
        return None
    return adapt_canvas(int(match.group(1)), int(match.group(2)))


def align_frame_count(frame_count):
    """Snap frame count up to MiniMax H3's 17k + 5 temporal grid."""
    n = max(5, int(frame_count))
    remainder = n % 17
    if remainder != 5:
        n += (5 - remainder) % 17
    return n


def duration_to_frame_count(duration_seconds):
    seconds = max(0.5, min(20.0, float(duration_seconds)))
    return align_frame_count(round(seconds * FPS))


def adapt_canvas(width, height):
    """Compute 768-short-edge canvas capped at 768*1344 pixels, multiple of 32."""
    if width <= 0 or height <= 0:
        raise ValueError("Kích thước ảnh phải > 0")
    ratio = width / height
    if ratio >= 1.0:
        nom_w, nom_h = BASE_SHORT_EDGE * ratio, BASE_SHORT_EDGE
    else:
        nom_w, nom_h = BASE_SHORT_EDGE, BASE_SHORT_EDGE / ratio
    if nom_w * nom_h > MAX_PIXELS:
        scale = math.sqrt(MAX_PIXELS / (nom_w * nom_h))
        nom_w, nom_h = nom_w * scale, nom_h * scale
    out_w = max(CANVAS_MULTIPLE, round(nom_w / CANVAS_MULTIPLE) * CANVAS_MULTIPLE)
    out_h = max(CANVAS_MULTIPLE, round(nom_h / CANVAS_MULTIPLE) * CANVAS_MULTIPLE)
    return out_w, out_h


def _read_jpeg_size(data):
    index = 2
    length = len(data)
    while index + 8 < length:
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        if index + 4 > length:
            break
        segment_len = struct.unpack(">H", data[index + 2:index + 4])[0]
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
            if index + 9 <= length:
                height, width = struct.unpack(">HH", data[index + 5:index + 9])
                return width, height
        index += 2 + max(2, segment_len)
    return None


def _read_webp_size(data):
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8X" and len(data) >= 30:
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height
    if chunk == b"VP8L" and len(data) >= 25:
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8 " and len(data) >= 30:
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    return None


def read_image_size(path):
    data = Path(path).read_bytes()
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        size = _read_jpeg_size(data)
        if size:
            return size
    webp = _read_webp_size(data)
    if webp:
        return webp
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    parts = probe.stdout.strip().split("x")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]), int(parts[1])
    raise RuntimeError(f"Không đọc được kích thước ảnh: {path}")


def resolve_dimensions(width, height, first_image_path=None, ratio=""):
    if width > 0 and height > 0:
        return (
            max(CANVAS_MULTIPLE, round(width / CANVAS_MULTIPLE) * CANVAS_MULTIPLE),
            max(CANVAS_MULTIPLE, round(height / CANVAS_MULTIPLE) * CANVAS_MULTIPLE),
        )
    by_ratio = ratio_to_size(ratio)
    if by_ratio is not None:
        return by_ratio
    if first_image_path is not None:
        src_w, src_h = read_image_size(first_image_path)
        return adapt_canvas(src_w, src_h)
    return 768, 1344


def build_api_prompt(
    *,
    precision,
    prompt,
    width,
    height,
    length,
    steps,
    seed,
    output_prefix,
    task="fl2va",
    turbo=False,
    realism_strength=0.0,
    first_frame_name=None,
    last_frame_name=None,
    ref_image_names=None,
    ref_video_names=None,
    ref_audio_names=None,
    ref_size="max",
    guide_first=False,
):
    if task not in ("fl2va", "ref2va"):
        raise ValueError(f"Task không hợp lệ: {task}")
    profile = installer.PRECISION_PROFILES[precision]
    lora_name = installer.TURBO_LORA_FL2V_NAME if task == "fl2va" else installer.TURBO_LORA_REF2V_NAME
    effective_prompt = apply_realism_prompt_trigger(prompt, realism_strength)
    graph = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": profile[task],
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
            "inputs": {"vae_name": profile["video_vae"]},
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": installer.AUDIO_VAE_NAME},
        },
    }

    model_node = "1"
    if turbo:
        graph["5"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": [model_node, 0],
                "lora_name": lora_name,
                "strength_model": 1.0,
            },
        }
        model_node = "5"
    if float(realism_strength or 0.0) > 0.0:
        graph["19"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": [model_node, 0],
                "lora_name": installer.REALISM_LORA_NAME,
                "strength_model": float(realism_strength),
            },
        }
        model_node = "19"

    conditioning_node = ["8", 0]
    if task == "fl2va":
        h3_inputs = {
            "clip": ["2", 0],
            "vae": ["3", 0],
            "prompt": effective_prompt,
            "width": int(width),
            "height": int(height),
            "length": int(length),
        }
        if first_frame_name:
            graph["6"] = {
                "class_type": "LoadImage",
                "inputs": {"image": first_frame_name},
            }
            h3_inputs["first_frame"] = ["6", 0]
        if last_frame_name:
            graph["7"] = {
                "class_type": "LoadImage",
                "inputs": {"image": last_frame_name},
            }
            h3_inputs["last_frame"] = ["7", 0]

        graph["8"] = {
            "class_type": "MiniMaxH3ImageToVideo",
            "inputs": h3_inputs,
        }
    else:
        refs = list(ref_image_names or [])
        if len(refs) > 9:
            raise ValueError("MiniMax H3 Ref2VA nhận tối đa 9 ảnh tham chiếu")
        video_refs = list(ref_video_names or [])
        if len(video_refs) > 3:
            raise ValueError("MiniMax H3 Ref2VA nhận tối đa 3 video tham chiếu")
        audio_refs = list(ref_audio_names or [])
        if len(audio_refs) > 3:
            raise ValueError("MiniMax H3 Ref2VA nhận tối đa 3 audio tham chiếu")
        r2v_inputs = {
            "clip": ["2", 0],
            "vae": ["3", 0],
            "audio_vae": ["4", 0],
            "prompt": normalize_ref_prompt(effective_prompt),
            "width": int(width),
            "height": int(height),
            "length": int(length),
            "ref_image_size": ref_size if ref_size in ("match", "max") else "max",
        }
        for idx, image_name in enumerate(refs):
            node_id = str(20 + idx)
            graph[node_id] = {
                "class_type": "LoadImage",
                "inputs": {"image": image_name},
            }
            r2v_inputs[f"ref_images.ref_image_{idx}"] = [node_id, 0]
        for idx, video_name in enumerate(video_refs):
            node_id = str(40 + idx)
            graph[node_id] = {
                "class_type": "LoadVideo",
                "inputs": {"file": video_name},
            }
            r2v_inputs[f"ref_videos.ref_video_{idx}"] = [node_id, 0]
        for idx, audio_name in enumerate(audio_refs):
            node_id = str(30 + idx)
            graph[node_id] = {
                "class_type": "LoadAudio",
                "inputs": {"audio": audio_name},
            }
            r2v_inputs[f"ref_audios.ref_audio_{idx}"] = [node_id, 0]

        graph["8"] = {
            "class_type": "MiniMaxH3ReferenceToVideo",
            "inputs": r2v_inputs,
        }
        if guide_first and refs:
            graph["18"] = {
                "class_type": "MiniMaxH3AddGuide",
                "inputs": {
                    "positive": ["8", 0],
                    "vae": ["3", 0],
                    "latent": ["8", 1],
                    "image": ["20", 0],
                    "frame_idx": 0,
                },
            }
            conditioning_node = ["18", 0]

    graph["9"] = {
        "class_type": "RandomNoise",
        "inputs": {"noise_seed": int(seed)},
    }
    graph["10"] = {
        "class_type": "BasicGuider",
        "inputs": {
            "model": [model_node, 0],
            "conditioning": conditioning_node,
        },
    }
    graph["11"] = {
        "class_type": "KSamplerSelect",
        "inputs": {"sampler_name": "res_multistep"},
    }
    graph["12"] = {
        "class_type": "BasicScheduler",
        "inputs": {
            "model": [model_node, 0],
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
            "latent_image": ["8", 1],
        },
    }
    graph["14"] = {
        "class_type": "VAEDecode",
        "inputs": {
            "samples": ["13", 0],
            "vae": ["3", 0],
        },
    }
    graph["15"] = {
        "class_type": "VAEDecodeAudio",
        "inputs": {
            "samples": ["13", 0],
            "vae": ["4", 0],
        },
    }
    graph["16"] = {
        "class_type": "CreateVideo",
        "inputs": {
            "images": ["14", 0],
            "fps": float(FPS),
            "audio": ["15", 0],
            "bit_depth": "auto",
            "color_space": "sRGB",
            "chroma_subsampling": "auto",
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


def build_comfyui_command(comfyui, port, *, vram_gib=0.0, use_sage_attention=True):
    command = [
        sys.executable,
        str(Path(comfyui) / "main.py"),
        "--listen", "127.0.0.1",
        "--port", str(port),
        "--disable-pinned-memory",
        "--mmap-torch-files",
    ]
    if use_sage_attention:
        command.append("--use-sage-attention")
    # Keep headroom on 24 GiB GPUs when offloading between Qwen3-VL-32B, DiT, and Dual VAE.
    if 0 < vram_gib <= 25.0:
        command += ["--reserve-vram", "1.5"]
    return command


def build_comfyui_env():
    env = os.environ.copy()
    alloc_conf = env.get("PYTORCH_CUDA_ALLOC_CONF", "")
    if "expandable_segments" not in alloc_conf:
        env["PYTORCH_CUDA_ALLOC_CONF"] = ",".join(filter(None, [alloc_conf, "expandable_segments:True"]))
    return env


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


def start_comfyui(comfyui, port, log_path, vram_gib=0.0, use_sage_attention=True):
    log_file = log_path.open("w", encoding="utf-8")
    command = build_comfyui_command(comfyui, port, vram_gib=vram_gib, use_sage_attention=use_sage_attention)
    print("Khởi động ComfyUI:", " ".join(command), flush=True)
    process = subprocess.Popen(
        command,
        cwd=comfyui,
        env=build_comfyui_env(),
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


def queue_prompt(port, api_prompt, client_id):
    body = json.dumps({"prompt": api_prompt, "client_id": client_id}).encode("utf-8")
    request = Request(
        f"http://127.0.0.1:{port}/prompt",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except URLError as error:
        if isinstance(error, http.client.HTTPException) or hasattr(error, "read"):
            detail = error.read().decode("utf-8", errors="replace") if hasattr(error, "read") else str(error)
            raise RuntimeError(f"ComfyUI /prompt từ chối workflow: {detail}") from error
        raise
    prompt_id = payload.get("prompt_id")
    if not prompt_id or payload.get("node_errors"):
        raise RuntimeError(f"ComfyUI /prompt báo lỗi: {payload}")
    return prompt_id


def wait_via_history(port, prompt_id, timeout=3600):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not server_ready(port):
            raise RuntimeError("ComfyUI server bị ngắt trong lúc render")
        history = get_history(port, prompt_id)
        if history:
            status = history.get("status", {})
            if status.get("completed") and status.get("status_str") == "success":
                return history
            if status.get("completed") or status.get("status_str") in {"error", "failed"}:
                raise RuntimeError(f"ComfyUI history báo lỗi: {status}")
        time.sleep(3)
    raise RuntimeError(f"Quá thời gian chờ job {prompt_id} ({timeout}s)")


def _handle_ws_message(message, prompt_id, steps, started_sampling_ref):
    msg_type = message.get("type")
    data = message.get("data") or {}
    if data.get("prompt_id") and data.get("prompt_id") != prompt_id:
        return False
    if msg_type == "execution_error":
        raise RuntimeError(f"ComfyUI execution_error: {data}")
    if msg_type == "executing":
        node = data.get("node")
        if node is None:
            emit_progress(92, "MiniMax H3 · Hoàn tất encode video")
            return True
        if node == "2":
            emit_progress(55, "MiniMax H3 · Encode prompt (Qwen3-VL-32B)")
        elif node == "13":
            started_sampling_ref[0] = time.monotonic()
            emit_progress(60, f"MiniMax H3 · Sampling 0/{steps}")
        elif node in {"14", "15", "16", "17"}:
            emit_progress(88, "MiniMax H3 · Decode Video + Audio VAE")
    elif msg_type == "progress":
        value = int(data.get("value") or 0)
        maximum = max(1, int(data.get("max") or steps))
        eta = None
        if started_sampling_ref[0] and value > 0 and maximum > value:
            per_step = (time.monotonic() - started_sampling_ref[0]) / value
            eta = per_step * (maximum - value) + 25
        pct = 60 + round((value / maximum) * 26)
        emit_progress(pct, f"MiniMax H3 · Step {value}/{maximum}", eta_seconds=eta)
    return False


def _run_with_aiohttp_ws(port, api_prompt, client_id, steps, timeout, prompt_id_ref):
    import asyncio
    import aiohttp

    async def _runner():
        started_sampling_ref = [None]
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"http://127.0.0.1:{port}/ws?clientId={client_id}", heartbeat=20) as ws:
                prompt_id = queue_prompt(port, api_prompt, client_id)
                prompt_id_ref[0] = prompt_id
                print(f"Đã queue MiniMax H3 job: {prompt_id}", flush=True)
                emit_progress(52, "MiniMax H3 · Đang nạp model")
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    try:
                        msg = await ws.receive(timeout=15)
                    except asyncio.TimeoutError:
                        history = get_history(port, prompt_id)
                        if history:
                            status = history.get("status", {})
                            if status.get("completed") and status.get("status_str") == "success":
                                return prompt_id
                            if status.get("completed") or status.get("status_str") in {"error", "failed"}:
                                raise RuntimeError(f"ComfyUI báo lỗi: {status}")
                        continue
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        done = _handle_ws_message(json.loads(msg.data), prompt_id, steps, started_sampling_ref)
                        if done:
                            return prompt_id
                    elif msg.type in {aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR}:
                        raise EOFError(f"WebSocket closed ({msg.type})")
                raise RuntimeError(f"Render quá {timeout} giây")

    return asyncio.run(_runner())


def run_api_prompt(port, api_prompt, steps, timeout=3600):
    client_id = uuid.uuid4().hex
    prompt_id_ref = [None]
    try:
        return _run_with_aiohttp_ws(port, api_prompt, client_id, steps, timeout, prompt_id_ref)
    except Exception as error:
        if "ComfyUI" in str(error) and prompt_id_ref[0] is not None:
            raise
        prompt_id = prompt_id_ref[0]
        if prompt_id is None:
            print(f"WebSocket fallback ({error}); queue qua HTTP /prompt", flush=True)
            prompt_id = queue_prompt(port, api_prompt, client_id)
            print(f"Đã queue MiniMax H3 job: {prompt_id}", flush=True)
        else:
            print(f"WebSocket ngắt ({error}); chuyển sang polling /history/{prompt_id}", flush=True)
        emit_progress(55, "MiniMax H3 · Đang render trên GPU (polling)")
        wait_via_history(port, prompt_id, timeout=timeout)
        emit_progress(92, "MiniMax H3 · Hoàn tất encode video")
        return prompt_id


def find_outputs(comfyui, relative_output_dir):
    source_dir = Path(comfyui) / "output" / relative_output_dir
    videos = sorted(source_dir.rglob("*.mp4")) if source_dir.is_dir() else []
    if not videos:
        raise RuntimeError(f"Workflow hoàn tất nhưng không tìm thấy MP4 trong {source_dir}")
    return videos


def parse_args():
    parser = argparse.ArgumentParser(description="MiniMax H3 FL2VA / Ref2VA End-to-End Runner")
    parser.add_argument("--comfyui", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--task", choices=["fl2va", "ref2va"], default="fl2va")
    parser.add_argument("--images", nargs="*", default=[])
    parser.add_argument("--videos", nargs="*", default=[])
    parser.add_argument("--audios", nargs="*", default=[])
    parser.add_argument("--prompt", default="")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_SECONDS)
    parser.add_argument("--steps", type=int, default=0)
    parser.add_argument("--turbo", action="store_true")
    parser.add_argument("--realism-lora", type=float, default=0.0)
    parser.add_argument("--precision", choices=["auto", "int8", "fp8"], default="auto")
    parser.add_argument("--ref-size", choices=["max", "match"], default="max")
    parser.add_argument("--guide-first", action="store_true")
    parser.add_argument("--ratio", default="")
    parser.add_argument("--width", type=int, default=0)
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--seed", type=int, default=-1)
    parser.add_argument("--port", type=int, default=8190)
    return parser.parse_args()


def main():
    installer.reexec_with_torch_python_if_available()
    args = parse_args()
    max_images = 2 if args.task == "fl2va" else 9
    if len(args.images) > max_images:
        label = "FL2VA (First/Last Frame)" if args.task == "fl2va" else "Ref2VA"
        raise RuntimeError(f"MiniMax H3 {label} chỉ nhận tối đa {max_images} ảnh")
    image_paths = [Path(item).expanduser().resolve() for item in args.images]
    for path in image_paths:
        if not path.is_file():
            raise RuntimeError(f"Không tìm thấy ảnh input: {path}")
    video_paths = [Path(item).expanduser().resolve() for item in args.videos]
    if video_paths and args.task != "ref2va":
        raise RuntimeError("Chỉ chế độ MiniMax H3 Ref2VA mới hỗ trợ video tham chiếu (--videos)")
    if len(video_paths) > 3:
        raise RuntimeError("MiniMax H3 Ref2VA chỉ nhận tối đa 3 video tham chiếu (<Video 1>..3)")
    for path in video_paths:
        if not path.is_file():
            raise RuntimeError(f"Không tìm thấy video input: {path}")
    audio_paths = [Path(item).expanduser().resolve() for item in args.audios]
    if audio_paths and args.task != "ref2va":
        raise RuntimeError("Chỉ chế độ MiniMax H3 Ref2VA mới hỗ trợ audio khoá giọng (--audios)")
    if len(audio_paths) > 3:
        raise RuntimeError("MiniMax H3 Ref2VA chỉ nhận tối đa 3 audio tham chiếu (<Audio 1>..3)")
    for path in audio_paths:
        if not path.is_file():
            raise RuntimeError(f"Không tìm thấy audio input: {path}")

    comfyui = Path(args.comfyui).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    prompt_text = args.prompt.strip()
    if not prompt_text and not image_paths and not video_paths and not audio_paths:
        raise RuntimeError("Cần nhập Prompt khi chạy không có ảnh/video/audio tham chiếu (T2VA)")
    if not prompt_text:
        default_ref_tag = "<Picture 1>" if image_paths else ("<Video 1>" if video_paths else "<Audio 1>")
        prompt_text = (
            f"Cinematic dramatic continuation starting naturally from {default_ref_tag}, "
            "keeping character identity consistent, smooth camera movement and natural room ambience."
            if args.task == "ref2va"
            else "Cinematic dramatic continuation starting naturally from the first frame, "
            "smooth controlled camera movement, realistic lighting and facial expressions, "
            "with synchronized natural room ambience."
        )

    realism_strength = float(args.realism_lora or 0.0)
    if not 0.0 <= realism_strength <= 2.0:
        raise RuntimeError("--realism-lora phải nằm trong khoảng 0.0–2.0")

    timings = {}
    with installer.record_stage(timings, "setup"):
        summary = installer.install_all(
            comfyui,
            output_dir,
            precision=args.precision,
            include_turbo=args.turbo,
            include_realism=realism_strength > 0.0,
            task=args.task,
            timings=timings,
        )

    precision = summary["precision"]
    sage_enabled = bool(summary.get("sageattention", True))
    vram_gib = float(summary["cuda_info"].get("vram_gib") or 0.0)
    width, height = resolve_dimensions(
        args.width,
        args.height,
        image_paths[0] if image_paths else None,
        ratio=args.ratio,
    )
    length = duration_to_frame_count(args.duration)
    default_turbo_steps = DEFAULT_FL2V_TURBO_STEPS if args.task == "fl2va" else DEFAULT_REF2V_TURBO_STEPS
    steps = args.steps if args.steps > 0 else (default_turbo_steps if args.turbo else DEFAULT_STANDARD_STEPS)
    seed = args.seed if args.seed >= 0 else random.SystemRandom().randint(1, 2**53 - 1)

    job_tag = output_dir.parent.name.replace("/", "_")
    comfy_input_root = comfyui / "input"
    comfy_input_root.mkdir(parents=True, exist_ok=True)
    copied_inputs = []
    first_frame_name = None
    last_frame_name = None
    ref_image_names = []
    ref_video_names = []
    ref_audio_names = []
    if args.task == "fl2va":
        if len(image_paths) >= 1:
            target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-first{image_paths[0].suffix.lower() or '.png'}"
            shutil.copy2(image_paths[0], target)
            copied_inputs.append(target)
            first_frame_name = target.name
        if len(image_paths) == 2:
            target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-last{image_paths[1].suffix.lower() or '.png'}"
            shutil.copy2(image_paths[1], target)
            copied_inputs.append(target)
            last_frame_name = target.name
    else:
        for idx, path in enumerate(image_paths):
            target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-ref{idx}{path.suffix.lower() or '.png'}"
            shutil.copy2(path, target)
            copied_inputs.append(target)
            ref_image_names.append(target.name)
        for idx, path in enumerate(video_paths):
            target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-video{idx}{path.suffix.lower() or '.mp4'}"
            shutil.copy2(path, target)
            copied_inputs.append(target)
            ref_video_names.append(target.name)
        for idx, path in enumerate(audio_paths):
            target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-audio{idx}{path.suffix.lower() or '.wav'}"
            shutil.copy2(path, target)
            copied_inputs.append(target)
            ref_audio_names.append(target.name)

    relative_output = Path("gpu-cloud-runner") / job_tag
    mode_tag = "TURBO" if args.turbo else "STD"
    task_tag = args.task.upper()
    api_prompt = build_api_prompt(
        precision=precision,
        prompt=prompt_text,
        width=width,
        height=height,
        length=length,
        steps=steps,
        seed=seed,
        output_prefix=(relative_output / f"MINIMAX_H3_{task_tag}_{mode_tag}").as_posix(),
        task=args.task,
        turbo=args.turbo,
        realism_strength=realism_strength,
        first_frame_name=first_frame_name,
        last_frame_name=last_frame_name,
        ref_image_names=ref_image_names,
        ref_video_names=ref_video_names,
        ref_audio_names=ref_audio_names,
        ref_size=args.ref_size,
        guide_first=args.guide_first,
    )
    prompt_dump = output_dir / "minimax-h3-api-prompt.json"
    prompt_dump.write_text(json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ref_desc = (
        f"refs={len(ref_image_names)} ({args.ref_size}{', guide-first' if args.guide_first else ''}), "
        f"videos={len(ref_video_names)}, audios={len(ref_audio_names)}"
        if args.task == "ref2va"
        else f"first={first_frame_name or '-'} · last={last_frame_name or '-'}"
    )
    realism_desc = f"realism={realism_strength:.2f}" if realism_strength > 0 else "realism=off"
    print(
        f"MiniMax H3 {task_tag} {mode_tag} · {precision.upper()} · {width}x{height} · {length} frames ({length / FPS:.2f}s @ {FPS}fps) · "
        f"{steps} steps · {realism_desc} · seed={seed} · {ref_desc}",
        flush=True,
    )

    port = reserve_port(args.port)
    comfy_log = output_dir / "comfyui.log"
    process = None
    log_file = None
    try:
        attn_label = "SageAttention + expandable CUDA" if sage_enabled else "PyTorch SDPA + expandable CUDA"
        emit_progress(46, f"Khởi động ComfyUI ({attn_label})")
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = start_comfyui(
                comfyui, port, comfy_log, vram_gib=vram_gib, use_sage_attention=sage_enabled
            )
        try:
            with installer.record_stage(timings, "render"):
                run_api_prompt(port, api_prompt, steps)
        except Exception as error:
            if log_file is not None:
                log_file.flush()
            tail = comfy_log.read_text(encoding="utf-8", errors="replace")[-8000:] if comfy_log.is_file() else ""
            suffix = f"\n--- ComfyUI log tail ---\n{tail}" if tail else ""
            raise RuntimeError(f"{error}{suffix}") from error

        sources = find_outputs(comfyui, relative_output)
        outputs = []
        with installer.record_stage(timings, "collect_outputs"):
            for source in sources:
                destination = output_dir / source.name
                shutil.copy2(source, destination)
                outputs.append(destination.name)
                print(f"Thu output: {destination.name} ({destination.stat().st_size / 2**20:.1f} MiB)", flush=True)

        report = {
            "task": args.task,
            "precision": precision,
            "sageattention": sage_enabled,
            "turbo": args.turbo,
            "realism_lora_strength": realism_strength,
            "width": width,
            "height": height,
            "length_frames": length,
            "fps": FPS,
            "steps": steps,
            "seed": seed,
            "first_frame": image_paths[0].name if args.task == "fl2va" and len(image_paths) >= 1 else None,
            "last_frame": image_paths[1].name if args.task == "fl2va" and len(image_paths) == 2 else None,
            "ref_images": [p.name for p in image_paths] if args.task == "ref2va" else [],
            "ref_videos": [p.name for p in video_paths] if args.task == "ref2va" else [],
            "ref_audios": [p.name for p in audio_paths] if args.task == "ref2va" else [],
            "guide_first": bool(args.guide_first) if args.task == "ref2va" else False,
            "outputs": outputs,
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (output_dir / "run-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Hoàn tất MiniMax H3 {task_tag}: {len(outputs)} MP4", flush=True)
    finally:
        stop_comfyui(process, log_file)
        for temp_path in copied_inputs:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
