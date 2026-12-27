#!/usr/bin/env python3
"""Run MiniMax H3 FL2VA / I2VA / T2VA on ComfyUI with SageAttention and memory optimizations."""

import argparse
import gc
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
DEFAULT_REF2V_TURBO_8STEP_STEPS = 8
DEFAULT_CODECOPSD_STEPS = 6
DEFAULT_CODECOPSD_SOL_DENSE_BLOCKS = "0, 1"
DEFAULT_CODECOPSD_FP16_SOL_DENSE_BLOCKS = "0, 1, 47, 48, 49"
DEFAULT_SHARP_SOL_DENSE_BLOCKS = "0, 1, 48, 49"
DEFAULT_TURBO_STEPS = DEFAULT_FL2V_TURBO_STEPS
DEFAULT_SHIFT_VIDEO = 12.0
DEFAULT_SHIFT_AUDIO = 3.0
DEFAULT_VIDEO_BG_RGB = (235, 235, 235)
CODECOPSD_SIGMAS = "1.0, 0.972973, 0.923077, 0.8, 0.571429, 0.333333, 0.0"
CODECOPSD_SIZE_MODE_MAP = {
    "adjusted": "Adjusted (CodecOPSD)",
    "official": "Official setting",
    "exact": "Exact input size",
}


def normalize_ref_prompt(prompt):
    """Convert Toonflow `{{ref N}}` / `image N` / `{{video N}}` / `{{audio N}}` into MiniMax H3 tags."""
    text = re.sub(r"\{\{ref\s+(\d+)\}\}", r"<Picture \1>", prompt)
    text = re.sub(r"(?<!<)\bimage\s*#?\s*([1-9])\b(?!>)", r"<Picture \1>", text, flags=re.IGNORECASE)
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


def resolve_dimensions(width, height, first_image_path=None, ratio="", strict_multiple=False):
    if width > 0 and height > 0:
        if strict_multiple and (width % CANVAS_MULTIPLE != 0 or height % CANVAS_MULTIPLE != 0):
            raise ValueError(
                f"Kích thước {width}x{height} phải là bội số của {CANVAS_MULTIPLE} (không tự đổi kích thước)"
            )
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


def _validate_ref2va_inputs(ref_image_names, ref_video_names, ref_audio_names):
    refs = list(ref_image_names or [])
    if len(refs) > 9:
        raise ValueError("MiniMax H3 Ref2VA nhận tối đa 9 ảnh tham chiếu")
    video_refs = list(ref_video_names or [])
    if len(video_refs) > 3:
        raise ValueError("MiniMax H3 Ref2VA nhận tối đa 3 video tham chiếu")
    audio_refs = list(ref_audio_names or [])
    if len(audio_refs) > 3:
        raise ValueError("MiniMax H3 Ref2VA nhận tối đa 3 audio tham chiếu")
    return refs, video_refs, audio_refs


def _normalize_dense_blocks(value, fallback):
    raw = str(value or "").strip()
    if not raw:
        return fallback
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return ", ".join(items) if items else fallback


def build_codecopsd_extra_api_prompt(
    *,
    precision,
    prompt,
    width,
    height,
    length,
    steps=DEFAULT_CODECOPSD_STEPS,
    seed,
    output_prefix,
    realism_strength=0.0,
    ref_image_names=None,
    ref_video_names=None,
    ref_audio_names=None,
    codecopsd_enabled=True,
    sol_attn=True,
    sol_dense_blocks=DEFAULT_CODECOPSD_SOL_DENSE_BLOCKS,
    use_fp16_vae=False,
    codec_pruning="default",
    drop_rate=66,
    vlm_drop=True,
    picture_size="adjusted",
    video_size="adjusted",
    vlm_precision="bf16",
    sage_attention=True,
    gpu_video_encode=True,
    generate_audio=True,
    keep_video_audio=False,
    guide_first=False,
    ref2va_model="base",
):
    """Build ComfyUI API graph matching official CodecOPSD Extra Accelerated (ref2va_extra_acceleration.json)."""
    if guide_first:
        raise ValueError("CodecOPSD Extra Accelerated không hỗ trợ --guide-first (MiniMaxH3AddGuide)")
    if int(steps) != DEFAULT_CODECOPSD_STEPS:
        raise ValueError(
            f"CodecOPSD Extra Accelerated (Pika H3 Flex) yêu cầu đúng {DEFAULT_CODECOPSD_STEPS} steps khớp ManualSigmas, nhận {steps}"
        )
    if width % CANVAS_MULTIPLE != 0 or height % CANVAS_MULTIPLE != 0 or width <= 0 or height <= 0:
        raise ValueError(f"Kích thước {width}x{height} phải > 0 và là bội số của {CANVAS_MULTIPLE}")
    if picture_size not in CODECOPSD_SIZE_MODE_MAP:
        raise ValueError(f"picture_size không hợp lệ: {picture_size}")
    if video_size not in CODECOPSD_SIZE_MODE_MAP:
        raise ValueError(f"video_size không hợp lệ: {video_size}")
    if codec_pruning not in ("default", "priority", "threshold", "off"):
        raise ValueError(f"codec_pruning không hợp lệ: {codec_pruning}")
    if vlm_precision not in ("bf16", "fp32"):
        raise ValueError(f"vlm_precision không hợp lệ: {vlm_precision}")

    unet_name, _ = installer.resolve_ref2va_unet(precision, ref2va_model)
    refs, video_refs, audio_refs = _validate_ref2va_inputs(ref_image_names, ref_video_names, ref_audio_names)
    if keep_video_audio and not video_refs:
        raise ValueError("--keep-video-audio yêu cầu ít nhất 1 video tham chiếu (--videos)")
    effective_prompt = apply_realism_prompt_trigger(prompt, realism_strength)
    dense_blocks_value = _normalize_dense_blocks(sol_dense_blocks, DEFAULT_CODECOPSD_SOL_DENSE_BLOCKS)
    encode_vae_name = installer.VIDEO_VAE_FP16_NAME if use_fp16_vae else installer.TAEH3_NAME
    decode_vae_node = "3" if use_fp16_vae else "42"

    graph = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": unet_name,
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
            "inputs": {"vae_name": encode_vae_name},
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": installer.AUDIO_VAE_NAME},
        },
        "5": {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["1", 0],
                "lora_name": installer.PIKA_H3_FLEX_LORA_NAME,
                "strength_model": 1.0,
            },
        },
    }
    if not use_fp16_vae:
        graph["42"] = {
            "class_type": "VAELoader",
            "inputs": {"vae_name": installer.SOL_VIDEO_VAE_NAME},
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

    if sol_attn:
        graph["40"] = {
            "class_type": "BlockSparseAttention",
            "inputs": {
                "model": [model_node, 0],
                "selection": "sol-attn",
                "selection.tau": 1.0,
                "start_percent": 0.0,
                "end_percent": 1.0,
                "dense_blocks": dense_blocks_value,
                "min_tokens": 12288,
                "extra_tokens": 0,
                "sink_conditioning": "exact_kv_and_rows",
                "verbose": False,
            },
        }
        model_node = "40"

    if codecopsd_enabled:
        graph["41"] = {
            "class_type": "CodecOPSDLoRA",
            "inputs": {
                "model": [model_node, 0],
                "lora_name": installer.CODECOPSD_LORA_NAME,
                "strength": 1.0,
                "sage_attention": bool(sage_attention),
            },
        }
        model_node = "41"

    effective_pruning = codec_pruning if codecopsd_enabled else "off"
    r2v_inputs = {
        "clip": ["2", 0],
        "vae": ["3", 0],
        "audio_vae": ["4", 0],
        "prompt": normalize_ref_prompt(effective_prompt),
        "width": int(width),
        "height": int(height),
        "length": int(length),
        "codec_pruning": effective_pruning,
        "drop_rate": int(drop_rate),
        "vlm_drop": bool(vlm_drop and codecopsd_enabled and effective_pruning != "off"),
        "picture_size": CODECOPSD_SIZE_MODE_MAP[picture_size],
        "video_size": CODECOPSD_SIZE_MODE_MAP[video_size],
        "vlm_precision": vlm_precision,
    }
    for idx, image_name in enumerate(refs):
        node_id = str(20 + idx)
        graph[node_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": image_name},
        }
        r2v_inputs[f"ref_images.ref_image_{idx}"] = [node_id, 0]
    for idx, video_name in enumerate(video_refs):
        node_id = str(60 + idx)
        graph[node_id] = {
            "class_type": "LoadVideo",
            "inputs": {"file": video_name},
        }
        r2v_inputs[f"ref_videos.ref_video_{idx}"] = [node_id, 0]
        if keep_video_audio:
            comp_id = str(65 + idx)
            graph[comp_id] = {
                "class_type": "GetVideoComponents",
                "inputs": {"video": [node_id, 0]},
            }
            r2v_inputs[f"ref_video_audios.ref_video_audio_{idx}"] = [comp_id, 1]
    for idx, audio_name in enumerate(audio_refs):
        node_id = str(30 + idx)
        graph[node_id] = {
            "class_type": "LoadAudio",
            "inputs": {"audio": audio_name},
        }
        r2v_inputs[f"ref_audios.ref_audio_{idx}"] = [node_id, 0]

    graph["8"] = {
        "class_type": "CodecOPSDRef2VAEncode",
        "inputs": r2v_inputs,
    }
    graph["9"] = {
        "class_type": "RandomNoise",
        "inputs": {"noise_seed": int(seed)},
    }
    graph["10"] = {
        "class_type": "BasicGuider",
        "inputs": {
            "model": [model_node, 0],
            "conditioning": ["8", 0],
        },
    }
    graph["11"] = {
        "class_type": "KSamplerSelect",
        "inputs": {"sampler_name": "lcm"},
    }
    graph["12"] = {
        "class_type": "ManualSigmas",
        "inputs": {"sigmas": CODECOPSD_SIGMAS},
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
            "vae": [decode_vae_node, 0],
        },
    }
    create_inputs = {
        "images": ["14", 0],
        "fps": int(FPS),
    }
    if keep_video_audio and video_refs:
        create_inputs["audio"] = ["65", 1]
    elif generate_audio:
        graph["15"] = {
            "class_type": "VAEDecodeAudio",
            "inputs": {
                "samples": ["13", 0],
                "vae": ["4", 0],
            },
        }
        create_inputs["audio"] = ["15", 0]
    graph["16"] = {
        "class_type": "CreateVideo",
        "inputs": create_inputs,
    }
    if gpu_video_encode:
        graph["17"] = {
            "class_type": "FastSaveVideoCodecOPSD",
            "inputs": {
                "video": ["16", 0],
                "filename_prefix": output_prefix,
                "encoder": "auto",
            },
        }
    else:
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


def build_ref2va_sharp_8step_api_prompt(
    *,
    precision,
    prompt,
    width,
    height,
    length,
    steps=DEFAULT_REF2V_TURBO_8STEP_STEPS,
    seed,
    output_prefix,
    realism_strength=0.0,
    shift_video=DEFAULT_SHIFT_VIDEO,
    shift_audio=DEFAULT_SHIFT_AUDIO,
    ref_image_names=None,
    ref_video_names=None,
    ref_audio_names=None,
    ref_size="max",
    guide_first=False,
    sol_attn=True,
    sol_dense_blocks=DEFAULT_SHARP_SOL_DENSE_BLOCKS,
    ref2va_model="base",
):
    """Build Ref2VA 8-step sharp workflow: LightX2V 8-step + Sol-Attn (first/last dense blocks) + FP16 Video VAE."""
    if width % CANVAS_MULTIPLE != 0 or height % CANVAS_MULTIPLE != 0 or width <= 0 or height <= 0:
        raise ValueError(f"Kích thước {width}x{height} phải > 0 và là bội số của {CANVAS_MULTIPLE}")
    unet_name, _ = installer.resolve_ref2va_unet(precision, ref2va_model)
    refs, video_refs, audio_refs = _validate_ref2va_inputs(ref_image_names, ref_video_names, ref_audio_names)
    effective_prompt = apply_realism_prompt_trigger(prompt, realism_strength)
    dense_blocks_value = _normalize_dense_blocks(sol_dense_blocks, DEFAULT_SHARP_SOL_DENSE_BLOCKS)

    graph = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": unet_name,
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
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["1", 0],
                "lora_name": installer.TURBO_LORA_REF2V_8STEP_NAME,
                "strength_model": 1.0,
            },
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

    if float(shift_video or 0.0) > 0.0 or float(shift_audio or 0.0) > 0.0:
        graph["50"] = {
            "class_type": "MiniMaxH3SigmaShift",
            "inputs": {
                "model": [model_node, 0],
                "shift_video": float(shift_video),
                "shift_audio": float(shift_audio),
            },
        }
        model_node = "50"

    if sol_attn:
        graph["40"] = {
            "class_type": "BlockSparseAttention",
            "inputs": {
                "model": [model_node, 0],
                "selection": "sol-attn",
                "selection.tau": 1.0,
                "start_percent": 0.0,
                "end_percent": 1.0,
                "dense_blocks": dense_blocks_value,
                "min_tokens": 12288,
                "extra_tokens": 0,
                "sink_conditioning": "exact_kv_and_rows",
                "verbose": False,
            },
        }
        model_node = "40"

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
        node_id = str(60 + idx)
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
    conditioning_node = ["8", 0]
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
    turbo_lora_name=None,
    realism_strength=0.0,
    shift_video=DEFAULT_SHIFT_VIDEO,
    shift_audio=DEFAULT_SHIFT_AUDIO,
    first_frame_name=None,
    last_frame_name=None,
    ref_image_names=None,
    ref_video_names=None,
    ref_audio_names=None,
    ref_size="max",
    guide_first=False,
    codecopsd_extra=False,
    sharp_8step=False,
    codecopsd_enabled=True,
    sol_attn=True,
    sol_dense_blocks="",
    use_fp16_vae=False,
    codec_pruning="default",
    drop_rate=66,
    vlm_drop=True,
    picture_size="adjusted",
    video_size="adjusted",
    vlm_precision="bf16",
    sage_attention=True,
    gpu_video_encode=True,
    generate_audio=True,
    keep_video_audio=False,
    ref2va_model="base",
):
    if task not in ("fl2va", "ref2va"):
        raise ValueError(f"Task không hợp lệ: {task}")
    if sharp_8step:
        if task != "ref2va":
            raise ValueError("--sharp-8step chỉ hỗ trợ task ref2va")
        if codecopsd_extra:
            raise ValueError("Không kết hợp --sharp-8step với --codecopsd-extra")
        return build_ref2va_sharp_8step_api_prompt(
            precision=precision,
            prompt=prompt,
            width=width,
            height=height,
            length=length,
            steps=steps,
            seed=seed,
            output_prefix=output_prefix,
            realism_strength=realism_strength,
            shift_video=shift_video,
            shift_audio=shift_audio,
            ref_image_names=ref_image_names,
            ref_video_names=ref_video_names,
            ref_audio_names=ref_audio_names,
            ref_size=ref_size,
            guide_first=guide_first,
            sol_attn=sol_attn,
            sol_dense_blocks=sol_dense_blocks,
            ref2va_model=ref2va_model,
        )
    if codecopsd_extra:
        if task != "ref2va":
            raise ValueError("CodecOPSD Extra Accelerated chỉ hỗ trợ task ref2va")
        return build_codecopsd_extra_api_prompt(
            precision=precision,
            prompt=prompt,
            width=width,
            height=height,
            length=length,
            steps=steps,
            seed=seed,
            output_prefix=output_prefix,
            realism_strength=realism_strength,
            ref_image_names=ref_image_names,
            ref_video_names=ref_video_names,
            ref_audio_names=ref_audio_names,
            codecopsd_enabled=codecopsd_enabled,
            sol_attn=sol_attn,
            sol_dense_blocks=_normalize_dense_blocks(sol_dense_blocks, DEFAULT_CODECOPSD_SOL_DENSE_BLOCKS),
            use_fp16_vae=use_fp16_vae,
            codec_pruning=codec_pruning,
            drop_rate=drop_rate,
            vlm_drop=vlm_drop,
            picture_size=picture_size,
            video_size=video_size,
            vlm_precision=vlm_precision,
            sage_attention=sage_attention,
            gpu_video_encode=gpu_video_encode,
            generate_audio=generate_audio,
            keep_video_audio=keep_video_audio,
            guide_first=guide_first,
            ref2va_model=ref2va_model,
        )
    profile = installer.PRECISION_PROFILES[precision]
    unet_name = (
        installer.resolve_ref2va_unet(precision, ref2va_model)[0] if task == "ref2va" else profile[task]
    )
    default_lora = installer.TURBO_LORA_FL2V_NAME if task == "fl2va" else installer.TURBO_LORA_REF2V_NAME
    lora_name = turbo_lora_name or default_lora
    effective_prompt = apply_realism_prompt_trigger(prompt, realism_strength)
    graph = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": unet_name,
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

    if float(shift_video or 0.0) > 0.0 or float(shift_audio or 0.0) > 0.0:
        graph["50"] = {
            "class_type": "MiniMaxH3SigmaShift",
            "inputs": {
                "model": [model_node, 0],
                "shift_video": float(shift_video),
                "shift_audio": float(shift_audio),
            },
        }
        model_node = "50"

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
        refs, video_refs, audio_refs = _validate_ref2va_inputs(ref_image_names, ref_video_names, ref_audio_names)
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


def build_comfyui_command(
    comfyui,
    port,
    *,
    vram_gib=0.0,
    use_sage_attention=True,
    disable_dynamic_vram=False,
    cache_none=False,
    disable_pinned_memory=True,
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
    if cache_none:
        command.append("--cache-none")
    # Keep headroom on 24 GiB GPUs when offloading between Qwen3-VL-32B, DiT, and Dual VAE.
    if 0 < vram_gib <= 25.0:
        command += ["--reserve-vram", "1.5"]
    return command


def build_comfyui_env(extra_env=None):
    env = os.environ.copy()
    alloc_conf = env.get("PYTORCH_CUDA_ALLOC_CONF", "")
    if "expandable_segments" not in alloc_conf:
        env["PYTORCH_CUDA_ALLOC_CONF"] = ",".join(filter(None, [alloc_conf, "expandable_segments:True"]))
    if extra_env:
        for key, value in extra_env.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = str(value)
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


def start_comfyui(
    comfyui,
    port,
    log_path,
    vram_gib=0.0,
    use_sage_attention=True,
    disable_dynamic_vram=False,
    cache_none=False,
    disable_pinned_memory=True,
    extra_env=None,
):
    log_file = log_path.open("w", encoding="utf-8")
    command = build_comfyui_command(
        comfyui,
        port,
        vram_gib=vram_gib,
        use_sage_attention=use_sage_attention,
        disable_dynamic_vram=disable_dynamic_vram,
        cache_none=cache_none,
        disable_pinned_memory=disable_pinned_memory,
    )
    print("Khởi động ComfyUI:", " ".join(command), flush=True)
    process = subprocess.Popen(
        command,
        cwd=comfyui,
        env=build_comfyui_env(extra_env=extra_env),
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


def wait_via_history(port, prompt_id, timeout=3600, process=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not server_ready(port):
            exit_code = None
            if process is not None:
                exit_code = process.poll()
                if exit_code is None:
                    try:
                        exit_code = process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        exit_code = process.poll()
            suffix = f" (exit={exit_code})" if exit_code is not None else ""
            raise RuntimeError(f"ComfyUI server bị ngắt trong lúc render{suffix}")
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


def run_api_prompt(port, api_prompt, steps, timeout=3600, process=None):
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
        wait_via_history(port, prompt_id, timeout=timeout, process=process)
        emit_progress(92, "MiniMax H3 · Hoàn tất encode video")
        return prompt_id


def parse_codecopsd_stage_logs(comfy_log):
    """Extract [CodecOPSD] JSON stage metrics from comfyui.log for benchmark reporting."""
    path = Path(comfy_log)
    if not path.is_file():
        return {}
    records = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        marker = "[CodecOPSD] "
        idx = line.find(marker)
        if idx < 0:
            continue
        payload = line[idx + len(marker):].strip()
        if not payload.startswith("{"):
            continue
        try:
            records.append(json.loads(payload))
        except json.JSONDecodeError:
            continue
    if not records:
        return {}
    dit_calls = [r for r in records if r.get("stage") == "dit_call"]
    summary = {"events": records}
    if dit_calls:
        summary["dit_calls"] = len(dit_calls)
        summary["dit_total_s"] = round(sum(float(r.get("s") or 0.0) for r in dit_calls), 4)
        summary["dit_avg_step_s"] = round(summary["dit_total_s"] / len(dit_calls), 4)
        if dit_calls[0].get("tokens") is not None:
            summary["tokens_kept"] = dit_calls[0]["tokens"]
        if dit_calls[0].get("tokens_full") is not None:
            summary["tokens_full"] = dit_calls[0]["tokens_full"]
    for rec in records:
        stage = rec.get("stage")
        if stage in ("encode", "vlm", "gaze", "save", "lora"):
            summary[stage] = rec
    return summary


def trim_ref_video(source_video, dest_video, *, start_seconds, duration_seconds, max_long_edge=0):
    """Trim a reference video from start_seconds for duration_seconds at 24 fps CFR."""
    filters = [f"fps={FPS}"]
    if max_long_edge and int(max_long_edge) > 0:
        cap = int(max_long_edge)
        filters.append(
            f"scale=w='min({cap},iw)':h='min({cap},ih)':"
            "force_original_aspect_ratio=decrease:force_divisible_by=2"
        )
    filters.append("setsar=1")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    if float(start_seconds or 0.0) > 0.0:
        cmd += ["-ss", f"{float(start_seconds):.6f}"]
    if float(duration_seconds or 0.0) > 0.0:
        cmd += ["-t", f"{float(duration_seconds):.6f}"]
    cmd += [
        "-i", str(source_video),
        "-map", "0:v:0",
        "-map", "0:a?",
        "-vf", ",".join(filters),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "12",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-c:a", "aac",
        "-b:a", "192k",
        str(dest_video),
    ]
    subprocess.run(cmd, check=True)


def parse_rgb_color(raw, default=DEFAULT_VIDEO_BG_RGB):
    """Parse an 'R,G,B' string (0..255) into a 3-tuple of ints."""
    if raw is None or not str(raw).strip():
        return tuple(default)
    parts = [part.strip() for part in str(raw).split(",")]
    if len(parts) != 3:
        raise ValueError(f"--video-bg-color phải có dạng R,G,B (ví dụ 235,235,235), nhận: {raw}")
    values = []
    for part in parts:
        try:
            num = int(part)
        except ValueError as error:
            raise ValueError(f"--video-bg-color phải là số nguyên 0–255, nhận: {raw}") from error
        if not 0 <= num <= 255:
            raise ValueError(f"--video-bg-color phải nằm trong 0–255, nhận: {raw}")
        values.append(num)
    return tuple(values)


def probe_video_stream(video_path):
    """Return (width, height, has_audio) for a video file using ffprobe."""
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "stream=codec_type,width,height",
            "-of", "json",
            str(video_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    payload = json.loads(probe.stdout or "{}")
    streams = payload.get("streams") or []
    video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
    if not video_stream or not video_stream.get("width") or not video_stream.get("height"):
        raise RuntimeError(f"Không đọc được kích thước video từ {video_path}")
    has_audio = any(item.get("codec_type") == "audio" for item in streams)
    return int(video_stream["width"]), int(video_stream["height"]), has_audio


def resolve_rvm_hub_dir(comfyui=None):
    """Choose a persistent torch.hub cache directory for RobustVideoMatting weights."""
    raw_cache = os.environ.get("MINIMAX_H3_MODEL_CACHE") or "/mnt/minimax-h3"
    if raw_cache:
        candidate = Path(raw_cache)
        if candidate.is_dir() and os.access(candidate, os.W_OK):
            return candidate / ".torch-hub-cache"
    if comfyui is not None:
        return Path(comfyui).resolve().parent / ".torch-hub-cache"
    return Path.home() / ".cache" / "torch" / "hub"


def remove_ref_video_background(
    source_video,
    dest_video,
    *,
    bg_rgb=DEFAULT_VIDEO_BG_RGB,
    start_seconds=0.0,
    duration_seconds=0.0,
    comfyui=None,
    max_long_edge=1280,
):
    """Strip driving video background with RVM MobileNetV3 onto a solid neutral backdrop, preserving audio."""
    import numpy as np
    import torch

    source_video = Path(source_video)
    dest_video = Path(dest_video)
    dest_video.parent.mkdir(parents=True, exist_ok=True)
    trimmed_path = dest_video.with_name(f"{dest_video.stem}.rvm_src.mp4")
    started = time.monotonic()

    trim_ref_video(
        source_video,
        trimmed_path,
        start_seconds=start_seconds,
        duration_seconds=duration_seconds,
        max_long_edge=max_long_edge,
    )

    model = None
    decoder = None
    encoder = None
    try:
        width, height, has_audio = probe_video_stream(trimmed_path)
        frame_bytes = width * height * 3
        device = "cuda" if torch.cuda.is_available() else "cpu"

        hub_dir = resolve_rvm_hub_dir(comfyui=comfyui)
        try:
            hub_dir.mkdir(parents=True, exist_ok=True)
            torch.hub.set_dir(str(hub_dir))
        except OSError:
            pass

        print(
            f"Tách nền video tham chiếu bằng RVM MobileNetV3 ({width}x{height}, nền RGB={bg_rgb}, device={device})…",
            flush=True,
        )
        model = torch.hub.load(
            "PeterL1n/RobustVideoMatting",
            "mobilenetv3",
            pretrained=True,
            trust_repo=True,
        ).eval().to(device)

        bg_tensor = torch.tensor(
            [channel / 255.0 for channel in bg_rgb],
            device=device,
            dtype=torch.float32,
        ).view(1, 3, 1, 1)
        downsample_ratio = min(512.0 / max(width, height), 1.0)
        recurrent = [None] * 4

        decode_cmd = [
            "ffmpeg", "-v", "error",
            "-i", str(trimmed_path),
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "pipe:1",
        ]
        encode_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{width}x{height}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-i", str(trimmed_path),
            "-map", "0:v:0",
            "-map", "1:a?",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "14",
            "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-shortest",
            "-movflags", "+faststart",
            str(dest_video),
        ]

        decoder = subprocess.Popen(decode_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        encoder = subprocess.Popen(encode_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert decoder.stdout is not None and encoder.stdin is not None

        frame_count = 0
        with torch.inference_mode():
            while True:
                raw = decoder.stdout.read(frame_bytes)
                if not raw or len(raw) < frame_bytes:
                    break
                rgb = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
                source = (
                    torch.from_numpy(np.ascontiguousarray(rgb))
                    .permute(2, 0, 1)
                    .unsqueeze(0)
                    .to(device=device, dtype=torch.float32)
                    .div_(255.0)
                )
                foreground, alpha, *recurrent = model(source, *recurrent, downsample_ratio)
                composition = foreground * alpha + bg_tensor * (1.0 - alpha)
                out_rgb = (
                    composition[0]
                    .clamp_(0.0, 1.0)
                    .mul_(255.0)
                    .byte()
                    .cpu()
                    .permute(1, 2, 0)
                    .numpy()
                )
                encoder.stdin.write(out_rgb.tobytes())
                frame_count += 1
                if frame_count % 72 == 0:
                    print(f"RVM tách nền video: {frame_count} frame…", flush=True)

        encoder.stdin.close()
        encoder.stdin = None
        dec_err = decoder.stderr.read().decode("utf-8", errors="replace") if decoder.stderr else ""
        enc_err = encoder.stderr.read().decode("utf-8", errors="replace") if encoder.stderr else ""
        dec_code = decoder.wait()
        enc_code = encoder.wait()
        if dec_code != 0:
            raise RuntimeError(f"FFmpeg decode lỗi khi chạy RVM (exit {dec_code}): {dec_err.strip()}")
        if enc_code != 0:
            raise RuntimeError(f"FFmpeg encode lỗi sau khi chạy RVM (exit {enc_code}): {enc_err.strip()}")
        if frame_count == 0 or not dest_video.is_file() or dest_video.stat().st_size == 0:
            raise RuntimeError(f"RVM không tạo được video tách nền hợp lệ: {dest_video}")

        elapsed = max(time.monotonic() - started, 1e-6)
        print(
            f"Hoàn tất tách nền RVM: {source_video.name} → {frame_count} frame ({width}x{height}) trong {elapsed:.1f}s ({frame_count / elapsed:.1f} fps)",
            flush=True,
        )
        return {
            "source": source_video.name,
            "output": dest_video.name,
            "frames": frame_count,
            "width": width,
            "height": height,
            "bg_rgb": list(bg_rgb),
            "audio": has_audio,
            "elapsed_seconds": round(elapsed, 3),
            "processing_fps": round(frame_count / elapsed, 2),
        }
    finally:
        if decoder is not None and decoder.poll() is None:
            decoder.kill()
            decoder.wait()
        if encoder is not None:
            if encoder.stdin is not None and not encoder.stdin.closed:
                encoder.stdin.close()
            if encoder.poll() is None:
                encoder.kill()
                encoder.wait()
        trimmed_path.unlink(missing_ok=True)
        del model
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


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
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument("--prompt", default="")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_SECONDS)
    parser.add_argument("--steps", type=int, default=0)
    parser.add_argument("--turbo", action="store_true")
    parser.add_argument("--turbo-8step", action="store_true")
    parser.add_argument("--sharp-8step", action="store_true")
    parser.add_argument("--codecopsd-extra", action="store_true")
    parser.add_argument("--no-codecopsd", action="store_true")
    parser.add_argument("--no-sol-attn", action="store_true")
    parser.add_argument("--sol-dense-blocks", default="")
    parser.add_argument("--fp16-vae", action="store_true")
    parser.add_argument("--codec-pruning", choices=["default", "priority", "threshold", "off"], default="default")
    parser.add_argument("--drop-rate", type=int, default=66)
    parser.add_argument("--no-vlm-drop", action="store_true")
    parser.add_argument("--picture-size", choices=["adjusted", "official", "exact"], default="adjusted")
    parser.add_argument("--video-size", choices=["adjusted", "official", "exact"], default="adjusted")
    parser.add_argument("--vlm-precision", choices=["bf16", "fp32"], default="bf16")
    parser.add_argument("--no-gpu-encode", action="store_true")
    parser.add_argument("--no-audio", action="store_true")
    parser.add_argument("--keep-video-audio", action="store_true")
    parser.add_argument("--remove-video-bg", action="store_true")
    parser.add_argument("--video-bg-color", default="235,235,235")
    parser.add_argument("--pinned-memory", action="store_true")
    parser.add_argument("--realism-lora", type=float, default=0.0)
    parser.add_argument("--shift-video", type=float, default=DEFAULT_SHIFT_VIDEO)
    parser.add_argument("--shift-audio", type=float, default=DEFAULT_SHIFT_AUDIO)
    parser.add_argument("--precision", choices=["auto", "int8", "fp8"], default="auto")
    parser.add_argument("--ref2va-model", choices=list(installer.VALID_REF2VA_MODELS), default="base")
    parser.add_argument("--ref-size", choices=["max", "match"], default="max")
    parser.add_argument("--guide-first", action="store_true")
    parser.add_argument("--ratio", default="")
    parser.add_argument("--width", type=int, default=0)
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--seed", type=int, default=-1)
    parser.add_argument("--port", type=int, default=8190)
    parser.add_argument(
        "--upscale-preset",
        choices=["none", "relayvsr_x2_int8_convrot", "relayvsr_x2_original", "rtx_vsr_upscale"],
        default="none",
    )
    parser.add_argument("--upscale-short-edge", type=int, default=0)
    parser.add_argument("--upscale-preserve-native", action="store_true")
    parser.add_argument("--upscale-rtx-quality", choices=["ultra", "high"], default="ultra")
    parser.add_argument("--upscale-rtx-size", choices=["short-edge", "portrait", "2x"], default="short-edge")
    parser.add_argument("--upscale-rtx-sharpen", action="store_true")
    parser.add_argument("--facefusion-hyperswap", action="store_true")
    return parser.parse_args()


def run_rtx_vsr_auto_upscale(input_paths, stage_dir, *, quality="ultra", size="short-edge", sharpen=False):
    """Run rtx_vsr_upscale_pipeline.py in a subprocess so NGX compat re-exec never re-runs MiniMax H3."""
    script_path = SCRIPT_DIR / "rtx_vsr_upscale_pipeline.py"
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
    subprocess.run(cmd, check=True)
    report_path = Path(stage_dir) / "run-report.json"
    if not report_path.is_file():
        raise RuntimeError(f"RTX VSR hoàn tất nhưng không tìm thấy {report_path}")
    return json.loads(report_path.read_text(encoding="utf-8"))


def main():
    args = parse_args()
    skip_setup = os.environ.get("MINIMAX_H3_SKIP_SETUP") == "1"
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

    start_seconds = max(0.0, float(args.start or 0.0))
    if start_seconds > 0.0 and not video_paths:
        raise RuntimeError("--start chỉ dùng khi có video tham chiếu (--videos)")
    if args.keep_video_audio and not video_paths:
        raise RuntimeError("--keep-video-audio chỉ dùng khi có video tham chiếu (--videos)")
    if args.remove_video_bg and args.task != "ref2va":
        raise RuntimeError("--remove-video-bg chỉ hỗ trợ --task ref2va")
    if args.remove_video_bg and not video_paths:
        raise RuntimeError("--remove-video-bg cần ít nhất 1 video tham chiếu (--videos)")
    video_bg_rgb = parse_rgb_color(args.video_bg_color) if args.remove_video_bg else None

    realism_strength = float(args.realism_lora or 0.0)
    if not 0.0 <= realism_strength <= 2.0:
        raise RuntimeError("--realism-lora phải nằm trong khoảng 0.0–2.0")
    shift_video = float(args.shift_video)
    shift_audio = float(args.shift_audio)
    if shift_video < 0.0 or shift_audio < 0.0:
        raise RuntimeError("--shift-video và --shift-audio phải >= 0")

    codecopsd_extra = bool(args.codecopsd_extra)
    sharp_8step = bool(args.sharp_8step)
    if codecopsd_extra and args.task != "ref2va":
        raise RuntimeError("--codecopsd-extra chỉ hỗ trợ --task ref2va")
    if sharp_8step and args.task != "ref2va":
        raise RuntimeError("--sharp-8step chỉ hỗ trợ --task ref2va")
    if codecopsd_extra and (args.turbo or args.turbo_8step or sharp_8step):
        raise RuntimeError("Không kết hợp --codecopsd-extra (Pika H3 Flex) với --turbo, --turbo-8step hoặc --sharp-8step")
    if sharp_8step and (args.turbo or args.turbo_8step):
        raise RuntimeError("Không kết hợp --sharp-8step với --turbo hoặc --turbo-8step")
    if codecopsd_extra and args.guide_first:
        raise RuntimeError("CodecOPSD Extra Accelerated không hỗ trợ --guide-first (MiniMaxH3AddGuide)")
    if args.ref2va_model != "base" and args.task != "ref2va":
        raise RuntimeError("--ref2va-model chỉ hỗ trợ --task ref2va")
    if args.facefusion_hyperswap and not codecopsd_extra:
        raise RuntimeError("--facefusion-hyperswap chỉ hỗ trợ chế độ CodecOPSD Extra (--codecopsd-extra)")
    if args.facefusion_hyperswap and not image_paths:
        raise RuntimeError("--facefusion-hyperswap cần ít nhất 1 ảnh nhân vật tham chiếu (--images)")

    use_turbo = bool(args.turbo or args.turbo_8step or sharp_8step) and not codecopsd_extra
    use_ref2v_8step = bool((args.turbo_8step or sharp_8step) and args.task == "ref2va")
    turbo_steps_hint = 8 if use_ref2v_8step else None
    codecopsd_fp16_vae = bool(codecopsd_extra and args.fp16_vae)
    resolved_dense_blocks = (
        _normalize_dense_blocks(args.sol_dense_blocks, DEFAULT_SHARP_SOL_DENSE_BLOCKS)
        if sharp_8step
        else (
            _normalize_dense_blocks(
                args.sol_dense_blocks,
                DEFAULT_CODECOPSD_FP16_SOL_DENSE_BLOCKS if codecopsd_fp16_vae else DEFAULT_CODECOPSD_SOL_DENSE_BLOCKS,
            )
            if codecopsd_extra
            else ""
        )
    )

    timings = {}
    with installer.record_stage(timings, "setup"):
        summary = installer.install_all(
            comfyui,
            output_dir,
            precision=args.precision,
            include_turbo=use_turbo,
            include_realism=realism_strength > 0.0,
            turbo_steps=turbo_steps_hint,
            include_codecopsd=codecopsd_extra,
            use_fp16_video_vae=bool(sharp_8step or codecopsd_fp16_vae),
            require_sparse_attention=bool(sharp_8step and not args.no_sol_attn),
            ref2va_model=args.ref2va_model,
            task=args.task,
            timings=timings,
            skip_setup=skip_setup,
        )

    precision = summary["precision"]
    sage_enabled = bool(summary.get("sageattention", True))
    vram_gib = float(summary["cuda_info"].get("vram_gib") or 0.0)
    width, height = resolve_dimensions(
        args.width,
        args.height,
        image_paths[0] if image_paths else None,
        ratio=args.ratio,
        strict_multiple=codecopsd_extra,
    )
    length = duration_to_frame_count(args.duration)
    if codecopsd_extra:
        default_steps = DEFAULT_CODECOPSD_STEPS
    elif args.task == "fl2va":
        default_steps = DEFAULT_FL2V_TURBO_STEPS if use_turbo else DEFAULT_STANDARD_STEPS
    elif use_ref2v_8step:
        default_steps = DEFAULT_REF2V_TURBO_8STEP_STEPS if use_turbo else DEFAULT_STANDARD_STEPS
    else:
        default_steps = DEFAULT_REF2V_TURBO_STEPS if use_turbo else DEFAULT_STANDARD_STEPS
    steps = args.steps if args.steps > 0 else default_steps
    turbo_lora_name = installer.TURBO_LORA_REF2V_8STEP_NAME if use_ref2v_8step else None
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
    video_bg_removal = []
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
        if args.remove_video_bg:
            emit_progress(42, f"Tách nền {len(video_paths)} video tham chiếu bằng RVM MobileNetV3")
            with installer.record_stage(timings, "remove_video_bg"):
                for idx, path in enumerate(video_paths):
                    target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-video{idx}-nobg.mp4"
                    stats = remove_ref_video_background(
                        path,
                        target,
                        bg_rgb=video_bg_rgb,
                        start_seconds=start_seconds,
                        duration_seconds=length / FPS,
                        comfyui=comfyui,
                    )
                    video_bg_removal.append(stats)
                    copied_inputs.append(target)
                    ref_video_names.append(target.name)
        else:
            for idx, path in enumerate(video_paths):
                if start_seconds > 0.0:
                    target = comfy_input_root / f"gpu-cloud-runner-{job_tag}-video{idx}.mp4"
                    trim_ref_video(
                        path,
                        target,
                        start_seconds=start_seconds,
                        duration_seconds=length / FPS,
                    )
                else:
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
    if codecopsd_extra and args.remove_video_bg:
        mode_tag = "CODECOPSD_MOTION_TRANSFER_FP16" if codecopsd_fp16_vae else "CODECOPSD_MOTION_TRANSFER"
    elif codecopsd_extra:
        mode_tag = "CODECOPSD_EXTRA_FP16" if codecopsd_fp16_vae else "CODECOPSD_EXTRA"
    elif sharp_8step:
        mode_tag = "SHARP_8STEP"
    else:
        mode_tag = "TURBO" if use_turbo else "STD"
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
        turbo=use_turbo,
        turbo_lora_name=turbo_lora_name,
        realism_strength=realism_strength,
        shift_video=shift_video,
        shift_audio=shift_audio,
        first_frame_name=first_frame_name,
        last_frame_name=last_frame_name,
        ref_image_names=ref_image_names,
        ref_video_names=ref_video_names,
        ref_audio_names=ref_audio_names,
        ref_size=args.ref_size,
        guide_first=args.guide_first,
        codecopsd_extra=codecopsd_extra,
        sharp_8step=sharp_8step,
        codecopsd_enabled=not args.no_codecopsd,
        sol_attn=not args.no_sol_attn,
        sol_dense_blocks=resolved_dense_blocks,
        use_fp16_vae=codecopsd_fp16_vae,
        codec_pruning=args.codec_pruning,
        drop_rate=args.drop_rate,
        vlm_drop=not args.no_vlm_drop,
        picture_size=args.picture_size,
        video_size=args.video_size,
        vlm_precision=args.vlm_precision,
        sage_attention=sage_enabled,
        gpu_video_encode=not args.no_gpu_encode,
        generate_audio=not args.no_audio,
        keep_video_audio=bool(args.keep_video_audio),
        ref2va_model=args.ref2va_model,
    )
    prompt_dump = output_dir / "minimax-h3-api-prompt.json"
    prompt_dump.write_text(json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if codecopsd_extra:
        ref_desc = (
            f"refs={len(ref_image_names)} (pic={args.picture_size}, vid={args.video_size}, "
            f"codecopsd={'off' if args.no_codecopsd else args.codec_pruning}, "
            f"sol_attn={'off' if args.no_sol_attn else 'on'}), "
            f"videos={len(ref_video_names)}, audios={len(ref_audio_names)}"
        )
    else:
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
                comfyui,
                port,
                comfy_log,
                vram_gib=vram_gib,
                use_sage_attention=sage_enabled,
                disable_pinned_memory=not args.pinned_memory,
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

        upscale_report = None
        upscaled_outputs = []
        if args.upscale_preset != "none" and outputs:
            import relayvsr_upscale_pipeline as relayvsr

            emit_progress(86, f"Giải phóng VRAM MiniMax H3 trước khi upscale ({args.upscale_preset})")
            relayvsr.release_comfyui_memory(port)
            stop_comfyui(process, log_file)
            process = None
            log_file = None
            for temp_path in copied_inputs:
                temp_path.unlink(missing_ok=True)
            copied_inputs.clear()
            relayvsr.release_local_cuda_cache()
            relayvsr.verify_available_vram(label=f"Auto-upscale {args.upscale_preset}")

            stage_dir = output_dir / ".upscale_stage"
            stage_dir.mkdir(parents=True, exist_ok=True)
            try:
                input_videos = [output_dir / name for name in outputs]
                if args.upscale_preset == "rtx_vsr_upscale":
                    with installer.record_stage(timings, "auto_upscale"):
                        upscale_report = run_rtx_vsr_auto_upscale(
                            input_videos,
                            stage_dir,
                            quality=args.upscale_rtx_quality,
                            size=args.upscale_rtx_size,
                            sharpen=args.upscale_rtx_sharpen,
                        )
                else:
                    upscale_argv = [
                        "--preset",
                        args.upscale_preset,
                        "--comfyui",
                        str(comfyui),
                        "--inputs",
                        *[str(path) for path in input_videos],
                        "--output-dir",
                        str(stage_dir),
                        "--short-edge",
                        str(int(args.upscale_short_edge or 0)),
                        "--seed",
                        str(seed),
                        "--port",
                        str(args.port),
                    ]
                    if args.upscale_preserve_native:
                        upscale_argv.append("--preserve-native")
                    with installer.record_stage(timings, "auto_upscale"):
                        upscale_report = relayvsr.main(upscale_argv)
                for upscaled_name in upscale_report.get("outputs", []):
                    src_up = stage_dir / upscaled_name
                    if src_up.is_file():
                        dest_up = output_dir / upscaled_name
                        shutil.copy2(src_up, dest_up)
                        outputs.append(dest_up.name)
                        upscaled_outputs.append(dest_up.name)
                for diag in ("comfyui.log", "relayvsr-api-prompt.json"):
                    diag_src = stage_dir / diag
                    if diag_src.is_file():
                        shutil.copy2(diag_src, output_dir / f"upscale-{diag}")
            finally:
                shutil.rmtree(stage_dir, ignore_errors=True)

        facefusion_report = None
        if args.facefusion_hyperswap and outputs:
            import facefusion_hyperswap_pipeline as facefusion_hyperswap
            import relayvsr_upscale_pipeline as relayvsr

            if process is not None:
                emit_progress(92, "Giải phóng VRAM MiniMax H3 trước khi chạy FaceFusion HyperSwap 256")
                relayvsr.release_comfyui_memory(port)
                stop_comfyui(process, log_file)
                process = None
                log_file = None
                for temp_path in copied_inputs:
                    temp_path.unlink(missing_ok=True)
                copied_inputs.clear()
                relayvsr.release_local_cuda_cache()

            ff_targets = upscaled_outputs if upscaled_outputs else list(outputs)
            ff_input_videos = [output_dir / name for name in ff_targets]
            ff_stage_dir = output_dir / ".facefusion_stage"
            ff_stage_dir.mkdir(parents=True, exist_ok=True)
            try:
                ff_argv = [
                    "--inputs",
                    *[str(path) for path in ff_input_videos],
                    "--source-paths",
                    str(image_paths[0]),
                    "--output-dir",
                    str(ff_stage_dir),
                ]
                with installer.record_stage(timings, "facefusion_hyperswap"):
                    facefusion_report = facefusion_hyperswap.main(ff_argv)
                for ff_name in facefusion_report.get("outputs", []):
                    src_ff = ff_stage_dir / ff_name
                    if src_ff.is_file():
                        dest_ff = output_dir / ff_name
                        shutil.copy2(src_ff, dest_ff)
                        outputs.append(dest_ff.name)
                ff_report_src = ff_stage_dir / "run-report.json"
                if ff_report_src.is_file():
                    shutil.copy2(ff_report_src, output_dir / "facefusion-run-report.json")
            finally:
                shutil.rmtree(ff_stage_dir, ignore_errors=True)

        report = {
            "task": args.task,
            "setup_skipped": skip_setup,
            "preset_mode": (
                (
                    ("codecopsd_motion_transfer_fp16" if codecopsd_fp16_vae else "codecopsd_motion_transfer")
                    if args.remove_video_bg
                    else ("codecopsd_extra_fp16" if codecopsd_fp16_vae else "codecopsd_extra")
                )
                if codecopsd_extra
                else ("sharp_8step" if sharp_8step else ("turbo" if use_turbo else "standard"))
            ),
            "precision": precision,
            "ref2va_model": args.ref2va_model if args.task == "ref2va" else None,
            "unet_name": (
                installer.resolve_ref2va_unet(precision, args.ref2va_model)[0]
                if args.task == "ref2va"
                else installer.PRECISION_PROFILES[precision][args.task]
            ),
            "sageattention": sage_enabled,
            "turbo": args.turbo,
            "sharp_8step": sharp_8step,
            "codecopsd_extra": codecopsd_extra,
            "codecopsd_fp16_vae": codecopsd_fp16_vae,
            "codecopsd_enabled": bool(codecopsd_extra and not args.no_codecopsd),
            "sol_attn": bool((codecopsd_extra or sharp_8step) and not args.no_sol_attn),
            "sol_dense_blocks": resolved_dense_blocks or None,
            "video_vae": installer.VIDEO_VAE_FP16_NAME if (sharp_8step or codecopsd_fp16_vae) else None,
            "picture_size": args.picture_size if codecopsd_extra else None,
            "video_size": args.video_size if codecopsd_extra else None,
            "codec_pruning": args.codec_pruning if codecopsd_extra else None,
            "realism_lora_strength": realism_strength,
            "shift_video": shift_video,
            "shift_audio": shift_audio,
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
            "ref_video_start_seconds": start_seconds if args.task == "ref2va" and video_paths else 0.0,
            "remove_video_bg": bool(args.remove_video_bg),
            "video_bg_removal": video_bg_removal if args.task == "ref2va" and args.remove_video_bg else [],
            "ref_audios": [p.name for p in audio_paths] if args.task == "ref2va" else [],
            "guide_first": bool(args.guide_first) if args.task == "ref2va" else False,
            "upscale_preset": args.upscale_preset,
            "upscale_report": upscale_report,
            "facefusion_hyperswap": bool(args.facefusion_hyperswap),
            "facefusion_report": facefusion_report,
            "outputs": outputs,
            "timings_seconds": timings,
            "codecopsd_metrics": parse_codecopsd_stage_logs(comfy_log) if codecopsd_extra else {},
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
