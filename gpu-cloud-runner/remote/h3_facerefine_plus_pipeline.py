#!/usr/bin/env python3
"""Standalone H3 FaceRefine Plus (V1 & V2) pipeline for MiniMax H3 videos on ComfyUI."""

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import re
import shutil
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
import minimax_h3_pipeline as h3
import relayvsr_upscale_pipeline as relayvsr

emit_progress = installer.emit_progress

BASE_FACEREFINE_REPO_URL = "https://github.com/Carasibana/ComfyUI-H3-FaceRefine.git"
BASE_FACEREFINE_DIRNAME = "ComfyUI-H3-FaceRefine"
PLUS_FACEREFINE_REPO_URL = "https://github.com/AnniCodex/ComfyUI-H3-FaceRefine-Plus.git"
PLUS_FACEREFINE_DIRNAME = "ComfyUI-H3-FaceRefine-Plus"
VOSR2_REPO_URL = "https://github.com/ylchen333/ComfyUI-VOSR2.git"
VOSR2_DIRNAME = "ComfyUI-VOSR2"

FACE_YOLO_N_NAME = "face_yolov8n.pt"
FACE_YOLO_N_URL = "https://huggingface.co/Bingsu/adetailer/resolve/main/face_yolov8n.pt"
FACE_YOLO_M_NAME = "face_yolov8m.pt"
FACE_YOLO_M_URL = "https://huggingface.co/Bingsu/adetailer/resolve/main/face_yolov8m.pt"

SAM3_MODEL_NAME = "sam3.1_multiplex_fp16.safetensors"
SAM3_MODEL_URL = "https://huggingface.co/Comfy-Org/sam3.1/resolve/main/checkpoints/sam3.1_multiplex_fp16.safetensors"

MODE_V1 = "v1"
MODE_V2_FACE = "v2_face"
MODE_V2_FACE_HAIR = "v2_face_hair"
VALID_MODES = (MODE_V1, MODE_V2_FACE, MODE_V2_FACE_HAIR)

MODE_DEFAULTS = {
    MODE_V1: {
        "denoise": 0.35,
        "canvas_size": 512,
        "crop_factor": 2.5,
        "flow_lock": True,
        "tone_match": True,
        "sam3_prompt": "",
    },
    MODE_V2_FACE: {
        "denoise": 0.50,
        "canvas_size": 512,
        "crop_factor": 2.2,
        "flow_lock": True,
        "tone_match": True,
        "sam3_prompt": "face",
    },
    MODE_V2_FACE_HAIR: {
        "denoise": 0.50,
        "canvas_size": 512,
        "crop_factor": 2.5,
        "flow_lock": True,
        "tone_match": True,
        "sam3_prompt": "face and hair",
    },
}

DEFAULT_V1_PROMPT = (
    "Close-up portrait of the person in <Picture 1>, sharp natural eyes, realistic skin texture, "
    "faithful facial identity and proportions matching <Picture 1>, natural lighting."
)
DEFAULT_V2_PROMPT = "<Picture 1>"

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

ULTRALYTICS_PATCH_MARKER = "# gpu-cloud-runner: h3-facerefine ultralytics folder_paths"
ULTRALYTICS_REGISTER_SNIPPET = f"""{ULTRALYTICS_PATCH_MARKER}
import os as _h3fr_os
import folder_paths as _h3fr_fp
_h3fr_models_dir = getattr(_h3fr_fp, "models_dir", None)
if _h3fr_models_dir and hasattr(_h3fr_fp, "folder_names_and_paths"):
    for _h3fr_key, _h3fr_subdirs in (
        ("ultralytics_bbox", (("ultralytics", "bbox"), ("ultralytics_bbox",))),
        ("ultralytics_segm", (("ultralytics", "segm"), ("ultralytics_segm",))),
        ("ultralytics", (("ultralytics",), ("ultralytics", "bbox"), ("ultralytics", "segm"))),
    ):
        _h3fr_paths = [_h3fr_os.path.join(_h3fr_models_dir, *parts) for parts in _h3fr_subdirs]
        _h3fr_exts = {{".pt", ".pth", ".onnx"}}
        if _h3fr_key not in _h3fr_fp.folder_names_and_paths:
            _h3fr_fp.folder_names_and_paths[_h3fr_key] = (_h3fr_paths, _h3fr_exts)
        else:
            _existing_paths, _existing_exts = _h3fr_fp.folder_names_and_paths[_h3fr_key]
            for _p in _h3fr_paths:
                if _p not in _existing_paths:
                    _existing_paths.append(_p)
            if isinstance(_existing_exts, set):
                _existing_exts.update(_h3fr_exts)
"""


def is_v2_mode(mode):
    return mode in (MODE_V2_FACE, MODE_V2_FACE_HAIR)


def resolve_mode_settings(
    mode=MODE_V1,
    *,
    denoise=None,
    canvas_size=None,
    crop_factor=None,
    flow_lock=None,
    tone_match=None,
    v2_enhance=False,
):
    if mode not in MODE_DEFAULTS:
        raise ValueError(f"H3 FaceRefine Plus mode không hợp lệ: {mode} (hỗ trợ: {', '.join(VALID_MODES)})")
    if v2_enhance and not is_v2_mode(mode):
        raise ValueError("Tùy chọn --v2-perfect-enhance chỉ áp dụng cho Mode V2 (v2_face hoặc v2_face_hair)")
    cfg = dict(MODE_DEFAULTS[mode])
    if denoise is not None and float(denoise) > 0:
        cfg["denoise"] = float(denoise)
    if canvas_size is not None and int(canvas_size) > 0:
        cfg["canvas_size"] = int(canvas_size)
    if crop_factor is not None and float(crop_factor) > 0:
        cfg["crop_factor"] = float(crop_factor)
    if flow_lock is not None:
        cfg["flow_lock"] = bool(flow_lock)
    if tone_match is not None:
        cfg["tone_match"] = bool(tone_match)
    cfg["v2_enhance"] = bool(v2_enhance)
    return cfg


def build_facerefine_plus_model_specs(precision="int8", turbo_steps=4, mode=MODE_V1):
    """Build model specs reusing MiniMax H3 Ref2VA + Turbo LoRA + YOLO face detectors (+ SAM3 for V2)."""
    steps_int = int(turbo_steps)
    if steps_int not in (4, 8):
        raise ValueError(f"turbo_steps phải là 4 hoặc 8, nhận: {turbo_steps}")
    specs = installer.build_model_specs(
        precision=precision,
        include_turbo=True,
        task="ref2va",
        turbo_steps=steps_int,
    )
    specs[FACE_YOLO_N_NAME] = ("ultralytics/bbox", FACE_YOLO_N_URL)
    specs[FACE_YOLO_M_NAME] = ("ultralytics/bbox", FACE_YOLO_M_URL)
    if is_v2_mode(mode):
        specs[SAM3_MODEL_NAME] = ("checkpoints", SAM3_MODEL_URL)
    return specs


def _deps_ready(python=sys.executable):
    result = subprocess.run([python, "-c", "import ultralytics, cv2; print('ok')"], capture_output=True, text=True)
    return result.returncode == 0


def _install_pinned_requirements_file(python, req_path):
    freeze = subprocess.run(
        [
            python,
            "-c",
            "import importlib.metadata as m\n"
            "for p in ('torch','torchvision','torchaudio'):\n"
            " try: print(f'{p}=={m.version(p)}')\n"
            " except Exception: pass",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    constraints_file = req_path.parent / ".torch-constraints.txt"
    try:
        constraints_file.write_text(freeze.stdout, encoding="utf-8")
        if shutil.which("uv"):
            installer.run(["uv", "pip", "install", "--python", python, "-c", str(constraints_file), "-r", str(req_path)])
        else:
            installer.run([python, "-m", "pip", "install", "-c", str(constraints_file), "-r", str(req_path)])
    finally:
        constraints_file.unlink(missing_ok=True)


def _find_top_level_insert_line(text):
    insert_line = 0
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return 0
    for stmt in tree.body:
        is_docstring = (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
            and stmt is tree.body[0]
        )
        is_future = isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__"
        if is_docstring or is_future:
            insert_line = max(insert_line, getattr(stmt, "end_lineno", stmt.lineno))
        else:
            break
    return insert_line


def patch_ultralytics_folder_registration(node_dir):
    """Ensure ComfyUI registers ultralytics_bbox / ultralytics even when Impact-Pack is not installed."""
    target_py = Path(node_dir) / "__init__.py"
    if not target_py.is_file():
        return False
    text = target_py.read_text(encoding="utf-8")
    if ULTRALYTICS_PATCH_MARKER in text:
        return False
    insert_line = _find_top_level_insert_line(text)
    lines = text.splitlines(keepends=True)
    lines.insert(insert_line, ULTRALYTICS_REGISTER_SNIPPET)
    target_py.write_text("".join(lines), encoding="utf-8")
    return True


def ensure_facerefine_plus_custom_nodes(comfyui, python=sys.executable, *, include_vosr2=False):
    """Clone ComfyUI-H3-FaceRefine, ComfyUI-H3-FaceRefine-Plus (and optional ComfyUI-VOSR2) idempotently."""
    custom_root = Path(comfyui) / "custom_nodes"
    custom_root.mkdir(parents=True, exist_ok=True)
    base_dir = custom_root / BASE_FACEREFINE_DIRNAME
    plus_dir = custom_root / PLUS_FACEREFINE_DIRNAME
    vosr2_dir = custom_root / VOSR2_DIRNAME

    repos = [
        ("ComfyUI-H3-FaceRefine", BASE_FACEREFINE_REPO_URL, base_dir),
        ("ComfyUI-H3-FaceRefine-Plus", PLUS_FACEREFINE_REPO_URL, plus_dir),
    ]
    if include_vosr2:
        repos.append(("ComfyUI-VOSR2", VOSR2_REPO_URL, vosr2_dir))

    for label, repo_url, target_dir in repos:
        if not (target_dir.is_dir() and any(target_dir.glob("*.py"))):
            emit_progress(15, f"Cài custom node {label}")
            shutil.rmtree(target_dir, ignore_errors=True)
            installer.run(["git", "clone", "--depth", "1", repo_url, str(target_dir)])

    patch_ultralytics_folder_registration(base_dir)

    deps_marker = plus_dir / ".h3fr-plus-deps-ready"
    if not (deps_marker.is_file() and _deps_ready(python)):
        emit_progress(18, "Cài dependency cho H3 FaceRefine Plus (ultralytics, opencv)")
        for target_dir in (base_dir, plus_dir):
            if (target_dir / "requirements.txt").is_file():
                installer.install_requirements(python, target_dir)
        if not _deps_ready(python):
            tmp_req = plus_dir / ".h3fr-extra-req.txt"
            try:
                tmp_req.write_text("ultralytics\nopencv-python-headless\n", encoding="utf-8")
                _install_pinned_requirements_file(python, tmp_req)
            finally:
                tmp_req.unlink(missing_ok=True)
        if not _deps_ready(python):
            raise RuntimeError("Đã cài H3 FaceRefine Plus nhưng vẫn thiếu ultralytics hoặc cv2")
        deps_marker.write_text("ok\n", encoding="utf-8")

    if include_vosr2:
        vosr2_marker = vosr2_dir / ".vosr2-deps-ready"
        if not vosr2_marker.is_file():
            vosr2_req = vosr2_dir / "requirements.txt"
            if vosr2_req.is_file():
                emit_progress(19, "Cài dependency cho ComfyUI-VOSR2 (Pass 2 làm nét mặt)")
                _install_pinned_requirements_file(python, vosr2_req)
            vosr2_marker.write_text("ok\n", encoding="utf-8")
    return base_dir, plus_dir


def mirror_detector_and_sam_links(comfyui):
    """Mirror YOLO detectors and SAM3 checkpoint across common ComfyUI folder conventions without copying bytes."""
    models_root = Path(comfyui) / "models"
    mirrors = [
        (
            models_root / "ultralytics" / "bbox" / FACE_YOLO_N_NAME,
            [
                models_root / "ultralytics" / FACE_YOLO_N_NAME,
                models_root / "ultralytics_bbox" / FACE_YOLO_N_NAME,
            ],
        ),
        (
            models_root / "ultralytics" / "bbox" / FACE_YOLO_M_NAME,
            [
                models_root / "ultralytics" / FACE_YOLO_M_NAME,
                models_root / "ultralytics_bbox" / FACE_YOLO_M_NAME,
            ],
        ),
        (
            models_root / "checkpoints" / SAM3_MODEL_NAME,
            [
                models_root / "sams" / SAM3_MODEL_NAME,
            ],
        ),
    ]
    for source, targets in mirrors:
        if not source.is_file():
            continue
        for target in targets:
            if target.exists() or target.is_symlink():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.symlink_to(source.resolve())
            except OSError:
                shutil.copy2(source, target)


def fetch_comfyui_object_info(port):
    url = f"http://127.0.0.1:{port}/object_info"
    try:
        with urlopen(Request(url, method="GET"), timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, URLError, ValueError) as error:
        raise RuntimeError(f"Không đọc được ComfyUI /object_info tại cổng {port}: {error}") from error


def resolve_node_spec(object_info, preferred_names, keyword_groups=None, *, required=True, label=""):
    """Resolve a ComfyUI node class_type and spec by exact name first, then display_name/keyword match."""
    if not isinstance(object_info, dict):
        raise RuntimeError("ComfyUI /object_info không hợp lệ")
    for name in preferred_names:
        if name in object_info and isinstance(object_info[name], dict):
            return name, object_info[name]
    for group in keyword_groups or ():
        matches = []
        for cls_name, spec in object_info.items():
            if not isinstance(spec, dict):
                continue
            haystack = f"{cls_name} {spec.get('display_name') or ''}".lower()
            if all(tok.lower() in haystack for tok in group):
                matches.append((cls_name, spec))
        if matches:
            matches.sort(key=lambda item: (len(item[0]), item[0]))
            return matches[0]
    if required:
        wanted = label or "/".join(preferred_names)
        raise RuntimeError(f"ComfyUI chưa đăng ký node bắt buộc: {wanted}")
    return None, None


def _extract_input_default(spec_entry):
    if not isinstance(spec_entry, (list, tuple)) or not spec_entry:
        return None
    kind = spec_entry[0]
    meta = spec_entry[1] if len(spec_entry) > 1 and isinstance(spec_entry[1], dict) else {}
    if isinstance(kind, list):
        if "default" in meta and meta["default"] in kind:
            return meta["default"]
        return kind[0] if kind else ""
    if "default" in meta:
        return meta["default"]
    if kind == "INT":
        return int(meta.get("min", 0))
    if kind == "FLOAT":
        return float(meta.get("min", 0.0))
    if kind == "BOOLEAN":
        return False
    if kind == "STRING":
        return ""
    return None


def _match_combo_choice(spec_entry, preferred_substrings):
    if not isinstance(spec_entry, (list, tuple)) or not spec_entry:
        return None
    kind = spec_entry[0]
    if not isinstance(kind, list) or not kind:
        return None
    for needle in preferred_substrings:
        needle_low = str(needle).lower()
        for choice in kind:
            if needle_low in str(choice).lower():
                return choice
    return kind[0]


def _coerce_value(spec_entry, value):
    if not isinstance(spec_entry, (list, tuple)) or not spec_entry:
        return value
    kind = spec_entry[0]
    if isinstance(kind, list):
        if value in kind:
            return value
        matched = _match_combo_choice(spec_entry, [str(value)])
        return matched if matched is not None else value
    if kind == "INT":
        return int(round(float(value)))
    if kind == "FLOAT":
        return float(value)
    if kind == "BOOLEAN":
        return bool(value)
    if kind == "STRING":
        return str(value)
    return value


def _find_output_index(node_spec, expected_type, preferred_names=(), default_index=0):
    outputs = node_spec.get("output") or []
    out_names = node_spec.get("output_name") or []
    expected_upper = str(expected_type).upper()
    for wanted in preferred_names:
        w_low = wanted.lower()
        for idx, out_t in enumerate(outputs):
            if str(out_t).upper() == expected_upper and idx < len(out_names):
                if w_low in str(out_names[idx]).lower():
                    return idx
    for idx, out_t in enumerate(outputs):
        if str(out_t).upper() == expected_upper:
            return idx
    return default_index


def _populate_node_inputs(node_spec, links=None, scalars=None, combos=None):
    """Build node inputs by seeding required schema defaults, then applying links, scalars, and combo preferences."""
    input_schema = node_spec.get("input") or {}
    required_schema = input_schema.get("required") or {}
    optional_schema = input_schema.get("optional") or {}
    all_schema = {**optional_schema, **required_schema}

    inputs = {}
    for key, spec_entry in required_schema.items():
        default_val = _extract_input_default(spec_entry)
        if default_val is not None:
            inputs[key] = default_val

    for candidate_keys, link, expected_types in links or ():
        for key in candidate_keys:
            if key not in all_schema:
                continue
            spec_entry = all_schema[key]
            spec_type = spec_entry[0] if isinstance(spec_entry, (list, tuple)) and spec_entry else None
            if expected_types and isinstance(spec_type, str) and spec_type.upper() not in expected_types:
                continue
            inputs[key] = link
            break

    for candidate_keys, value in scalars or ():
        for key in candidate_keys:
            if key in all_schema:
                inputs[key] = _coerce_value(all_schema[key], value)
                break

    for candidate_keys, preferred_substrings in combos or ():
        for key in candidate_keys:
            if key in all_schema:
                matched = _match_combo_choice(all_schema[key], preferred_substrings)
                if matched is not None:
                    inputs[key] = matched
                elif isinstance(all_schema[key][0], str) and all_schema[key][0] == "STRING":
                    inputs[key] = preferred_substrings[0]
                break

    return inputs


def build_facerefine_plus_api_prompt(
    *,
    object_info,
    video_name,
    output_prefix,
    precision="int8",
    turbo_steps=4,
    mode=MODE_V1,
    identity_ref_names=None,
    prompt="",
    seed=42,
    has_audio=True,
    denoise=None,
    canvas_size=None,
    crop_factor=None,
    flow_lock=None,
    tone_match=None,
    v2_enhance=False,
    frame_count=243,
):
    """Build a modular ComfyUI API graph for H3 FaceRefine Plus (V1 or V2) using live /object_info."""
    if precision not in installer.PRECISION_PROFILES:
        raise ValueError(f"Precision không hợp lệ: {precision}")
    steps_int = int(turbo_steps)
    if steps_int not in (4, 8):
        raise ValueError(f"turbo_steps phải là 4 hoặc 8, nhận: {turbo_steps}")

    cfg = resolve_mode_settings(
        mode,
        denoise=denoise,
        canvas_size=canvas_size,
        crop_factor=crop_factor,
        flow_lock=flow_lock,
        tone_match=tone_match,
        v2_enhance=v2_enhance,
    )
    profile = installer.PRECISION_PROFILES[precision]
    lora_name = (
        installer.TURBO_LORA_REF2V_8STEP_NAME if steps_int == 8 else installer.TURBO_LORA_REF2V_NAME
    )
    sampler_name = "res_multistep" if steps_int == 8 else "euler"
    refs = list(identity_ref_names or [])[:3]

    track_cls, track_spec = resolve_node_spec(
        object_info,
        ("H3FaceTrackCrop",),
        (("h3", "face", "track", "crop"),),
        label="H3FaceTrackCrop (ComfyUI-H3-FaceRefine)",
    )
    inject_cls, inject_spec = resolve_node_spec(
        object_info,
        ("H3InjectVideoLatent",),
        (("h3", "inject", "latent"),),
        label="H3InjectVideoLatent (ComfyUI-H3-FaceRefine)",
    )
    stitch_cls, stitch_spec = resolve_node_spec(
        object_info,
        ("H3FaceStitchPlus", "H3FaceStitch"),
        (("h3", "stitch", "plus"), ("h3", "face", "stitch")),
        label="H3FaceStitchPlus (ComfyUI-H3-FaceRefine-Plus)",
    )
    flow_cls, flow_spec = resolve_node_spec(
        object_info,
        ("H3FaceFlowLock",),
        (("h3", "flow", "lock"),),
        required=False,
    )
    tone_cls, tone_spec = resolve_node_spec(
        object_info,
        ("H3FaceToneMatch",),
        (("h3", "tone", "match"),),
        required=False,
    )

    if is_v2_mode(mode):
        mask_latent_cls, mask_latent_spec = resolve_node_spec(
            object_info,
            ("H3FaceMaskToLatent",),
            (("h3", "mask", "latent"),),
            label="H3FaceMaskToLatent (ComfyUI-H3-FaceRefine-Plus V2)",
        )
        sam3_track_cls, sam3_track_spec = resolve_node_spec(
            object_info,
            ("SAM3_VideoTrack", "SAM3VideoTrack"),
            (("sam3", "video", "track"),),
            label="SAM3_VideoTrack (ComfyUI Core SAM3)",
        )
        sam3_to_mask_cls, sam3_to_mask_spec = resolve_node_spec(
            object_info,
            ("SAM3_TrackToMask", "SAM3TrackToMask"),
            (("sam3", "track", "mask"),),
            label="SAM3_TrackToMask (ComfyUI Core SAM3)",
        )
    else:
        mask_latent_cls = mask_latent_spec = None
        sam3_track_cls = sam3_track_spec = None
        sam3_to_mask_cls = sam3_to_mask_spec = None

    if cfg["v2_enhance"]:
        diff_cls, diff_spec = resolve_node_spec(
            object_info,
            ("DifferentialDiffusion",),
            (("differential", "diffusion"),),
            label="DifferentialDiffusion (ComfyUI Core)",
        )
        vosr2_loader_cls, vosr2_loader_spec = resolve_node_spec(
            object_info,
            ("VOSR2ModelLoader",),
            (("vosr2", "loader"),),
            label="VOSR2ModelLoader (ComfyUI-VOSR2)",
        )
        vosr2_up_cls, vosr2_up_spec = resolve_node_spec(
            object_info,
            ("VOSR2Upscale",),
            (("vosr2", "upscale"),),
            label="VOSR2Upscale (ComfyUI-VOSR2)",
        )
    else:
        diff_cls = diff_spec = None
        vosr2_loader_cls = vosr2_loader_spec = None
        vosr2_up_cls = vosr2_up_spec = None

    effective_prompt = str(prompt or "").strip()
    if not effective_prompt:
        effective_prompt = DEFAULT_V2_PROMPT if is_v2_mode(mode) else DEFAULT_V1_PROMPT
    effective_prompt = h3.normalize_ref_prompt(effective_prompt)

    graph = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": profile["ref2va"], "weight_dtype": "default"},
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
        "5": {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["1", 0],
                "lora_name": lora_name,
                "strength_model": 1.0,
            },
        },
        "6": {
            "class_type": "MiniMaxH3SigmaShift",
            "inputs": {
                "model": ["5", 0],
                "shift_video": float(h3.DEFAULT_SHIFT_VIDEO),
                "shift_audio": float(h3.DEFAULT_SHIFT_AUDIO),
            },
        },
        "10": {
            "class_type": "LoadVideo",
            "inputs": {"file": video_name},
        },
        "11": {
            "class_type": "GetVideoComponents",
            "inputs": {"video": ["10", 0]},
        },
    }

    ref_node_ids = []
    for idx, img_name in enumerate(refs):
        node_id = str(20 + idx)
        graph[node_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": img_name},
        }
        ref_node_ids.append(node_id)

    # Node 30: H3FaceTrackCrop
    track_links = [
        (("images", "video_frames", "frames"), ["11", 0], {"IMAGE"}),
    ]
    if ref_node_ids:
        track_links.append((("identity_reference", "identity_image", "ref_image"), [ref_node_ids[0], 0], {"IMAGE"}))
    track_inputs = _populate_node_inputs(
        track_spec,
        links=track_links,
        scalars=[
            (("canvas_size", "crop_size", "target_size"), cfg["canvas_size"]),
            (("canvas_width", "crop_width", "width"), cfg["canvas_size"]),
            (("canvas_height", "crop_height", "height"), cfg["canvas_size"]),
            (("crop_factor", "bbox_crop_factor", "face_crop_factor"), cfg["crop_factor"]),
            (("identity_track",), True),
            (("identity_threshold",), 0.28),
        ],
        combos=[
            (
                ("detector", "bbox_detector", "face_detector", "detector_model"),
                [FACE_YOLO_M_NAME, FACE_YOLO_N_NAME, "face_yolov8m", "face_yolov8n"],
            ),
            (
                ("identity_model",),
                ["insightface"],
            ),
        ],
    )
    graph["30"] = {"class_type": track_cls, "inputs": track_inputs}

    crops_out_idx = _find_output_index(track_spec, "IMAGE", ("crop", "crops"), default_index=0)
    xform_out_idx = _find_output_index(track_spec, "H3FACEXFORM", ("transform", "xform"), default_index=1)
    int_outputs = [
        idx for idx, out_t in enumerate(track_spec.get("output") or []) if str(out_t).upper() == "INT"
    ]
    cw_out_idx = _find_output_index(track_spec, "INT", ("canvas_width", "crop_width", "width", "cw"), default_index=-1)
    ch_out_idx = _find_output_index(track_spec, "INT", ("canvas_height", "crop_height", "height", "ch"), default_index=-1)
    len_out_idx = _find_output_index(track_spec, "INT", ("frame_count", "frames", "length", "count", "k"), default_index=-1)
    if len(int_outputs) >= 3 and (cw_out_idx == ch_out_idx or ch_out_idx == len_out_idx):
        cw_out_idx, ch_out_idx, len_out_idx = int_outputs[0], int_outputs[1], int_outputs[2]

    # Node 35: MiniMaxH3ReferenceToVideo
    aligned_len = h3.align_frame_count(int(frame_count or 243))
    r2v_inputs = {
        "clip": ["2", 0],
        "vae": ["3", 0],
        "audio_vae": ["4", 0],
        "prompt": effective_prompt,
        "width": ["30", cw_out_idx] if cw_out_idx >= 0 else int(cfg["canvas_size"]),
        "height": ["30", ch_out_idx] if ch_out_idx >= 0 else int(cfg["canvas_size"]),
        "length": ["30", len_out_idx] if len_out_idx >= 0 else int(aligned_len),
        "ref_image_size": "max",
    }
    for idx, node_id in enumerate(ref_node_ids):
        r2v_inputs[f"ref_images.ref_image_{idx}"] = [node_id, 0]
    graph["35"] = {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": r2v_inputs}

    # Node 36: H3InjectVideoLatent
    inject_inputs = _populate_node_inputs(
        inject_spec,
        links=[
            (("av_latent", "latent", "empty_latent"), ["35", 1], {"LATENT"}),
            (("images", "crops", "video_frames"), ["30", crops_out_idx], {"IMAGE"}),
            (("vae", "video_vae"), ["3", 0], {"VAE"}),
        ],
    )
    graph["36"] = {"class_type": inject_cls, "inputs": inject_inputs}
    inject_latent_idx = _find_output_index(inject_spec, "LATENT", ("latent",), default_index=0)
    sampler_latent_link = ["36", inject_latent_idx]
    clean_masks_link = None

    # Optional V2 branch: SAM3 mask -> H3FaceMaskToLatent
    if is_v2_mode(mode):
        graph["50"] = {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": SAM3_MODEL_NAME},
        }
        graph["51"] = {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": cfg["sam3_prompt"], "clip": ["50", 1]},
        }
        sam3_track_inputs = _populate_node_inputs(
            sam3_track_spec,
            links=[
                (("images", "video_frames"), ["30", crops_out_idx], {"IMAGE"}),
                (("model", "sam3_model"), ["50", 0], {"MODEL"}),
                (("conditioning", "positive"), ["51", 0], {"CONDITIONING"}),
            ],
            scalars=[
                (("max_objects",), 1),
                (("detection_threshold",), 0.45),
                (("detect_interval",), 1),
            ],
        )
        graph["52"] = {"class_type": sam3_track_cls, "inputs": sam3_track_inputs}
        track_data_idx = _find_output_index(sam3_track_spec, "SAM3_TRACK_DATA", ("track",), default_index=0)

        sam3_mask_inputs = _populate_node_inputs(
            sam3_to_mask_spec,
            links=[
                (("track_data", "tracks"), ["52", track_data_idx], {"SAM3_TRACK_DATA"}),
            ],
        )
        graph["53"] = {"class_type": sam3_to_mask_cls, "inputs": sam3_mask_inputs}
        sam3_mask_idx = _find_output_index(sam3_to_mask_spec, "MASK", ("mask",), default_index=0)

        mask_latent_inputs = _populate_node_inputs(
            mask_latent_spec,
            links=[
                (("latent", "av_latent"), sampler_latent_link, {"LATENT"}),
                (("masks", "mask"), ["53", sam3_mask_idx], {"MASK"}),
            ],
        )
        graph["54"] = {"class_type": mask_latent_cls, "inputs": mask_latent_inputs}
        masked_latent_idx = _find_output_index(mask_latent_spec, "LATENT", ("latent",), default_index=0)
        clean_masks_idx = _find_output_index(mask_latent_spec, "MASK", ("clean", "mask"), default_index=2)
        sampler_latent_link = ["54", masked_latent_idx]
        clean_masks_link = ["54", clean_masks_idx]

    # Optional V2 Perfect Enhance (1): DifferentialDiffusion for smooth mask-edge transition
    guider_model_link = ["6", 0]
    if cfg["v2_enhance"] and diff_cls and diff_spec:
        diff_inputs = _populate_node_inputs(
            diff_spec,
            links=[(("model",), ["6", 0], {"MODEL"})],
            scalars=[(("strength",), 1.0)],
        )
        graph["55"] = {"class_type": diff_cls, "inputs": diff_inputs}
        guider_model_link = ["55", 0]

    # Standard MiniMax H3 Sampling + Video VAE Decode
    graph["60"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": int(seed)}}
    graph["61"] = {
        "class_type": "BasicGuider",
        "inputs": {"model": guider_model_link, "conditioning": ["35", 0]},
    }
    graph["62"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": sampler_name}}
    graph["63"] = {
        "class_type": "BasicScheduler",
        "inputs": {
            "model": ["6", 0],
            "scheduler": "simple",
            "steps": steps_int,
            "denoise": float(cfg["denoise"]),
        },
    }
    graph["64"] = {
        "class_type": "SamplerCustomAdvanced",
        "inputs": {
            "noise": ["60", 0],
            "guider": ["61", 0],
            "sampler": ["62", 0],
            "sigmas": ["63", 0],
            "latent_image": sampler_latent_link,
        },
    }
    graph["65"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["64", 0], "vae": ["3", 0]},
    }

    # Optional V2 Perfect Enhance (2): Pass-2 VOSR2 (1x wavelet) face-crop micro-detail enhancement
    refined_crops_link = ["65", 0]
    if cfg["v2_enhance"] and vosr2_loader_cls and vosr2_loader_spec and vosr2_up_cls and vosr2_up_spec:
        vosr2_loader_inputs = _populate_node_inputs(
            vosr2_loader_spec,
            combos=[
                (("model",), ["VOSR2"]),
                (("dtype",), ["default", "bf16", "fp16"]),
            ],
        )
        graph["66"] = {"class_type": vosr2_loader_cls, "inputs": vosr2_loader_inputs}
        vosr2_model_idx = _find_output_index(vosr2_loader_spec, "VOSR2_MODEL", ("model",), default_index=0)

        vosr2_up_inputs = _populate_node_inputs(
            vosr2_up_spec,
            links=[
                (("model",), ["66", vosr2_model_idx], {"VOSR2_MODEL"}),
                (("image", "images"), ["65", 0], {"IMAGE"}),
            ],
            scalars=[
                (("upscale",), 1),
                (("seed",), int(seed)),
                (("tile_size",), 512),
                (("tile_overlap",), 32),
                (("vae_tile_size",), 1024),
                (("vae_tile_overlap",), 32),
            ],
            combos=[
                (("color_alignment",), ["wavelet"]),
            ],
        )
        graph["67"] = {"class_type": vosr2_up_cls, "inputs": vosr2_up_inputs}
        refined_crops_link = ["67", _find_output_index(vosr2_up_spec, "IMAGE", ("image",), default_index=0)]

    # Node 70: H3FaceStitchPlus (or fallback H3FaceStitch)
    stitch_links = [
        (("base_images", "images", "source_images"), ["11", 0], {"IMAGE"}),
        (("refined_crops", "crops", "refined_images"), refined_crops_link, {"IMAGE"}),
        (("transform", "xform"), ["30", xform_out_idx], {"H3FACEXFORM"}),
    ]
    if clean_masks_link is not None:
        stitch_links.append((("masks", "crop_masks", "mask"), clean_masks_link, {"MASK"}))
    stitch_inputs = _populate_node_inputs(
        stitch_spec,
        links=stitch_links,
        combos=[(("tone_mode",), ["freq_sep"])],
    )
    graph["70"] = {"class_type": stitch_cls, "inputs": stitch_inputs}
    current_images_link = ["70", _find_output_index(stitch_spec, "IMAGE", ("image", "stitched"), default_index=0)]

    # Node 71: H3FaceFlowLock (anti-wobble)
    if cfg["flow_lock"] and flow_cls and flow_spec:
        flow_inputs = _populate_node_inputs(
            flow_spec,
            links=[
                (("base_images", "source_images"), ["11", 0], {"IMAGE"}),
                (("refined_images", "stitched_images", "images"), current_images_link, {"IMAGE"}),
            ],
        )
        graph["71"] = {"class_type": flow_cls, "inputs": flow_inputs}
        current_images_link = ["71", _find_output_index(flow_spec, "IMAGE", ("image",), default_index=0)]

    # Node 72: H3FaceToneMatch (Lab color correction)
    if cfg["tone_match"] and tone_cls and tone_spec:
        tone_inputs = _populate_node_inputs(
            tone_spec,
            links=[
                (("source_images", "base_images"), ["11", 0], {"IMAGE"}),
                (("processed_images", "refined_images", "images"), current_images_link, {"IMAGE"}),
            ],
        )
        graph["72"] = {"class_type": tone_cls, "inputs": tone_inputs}
        current_images_link = ["72", _find_output_index(tone_spec, "IMAGE", ("image",), default_index=0)]

    # Node 80 & 81: CreateVideo + SaveVideo
    create_inputs = {
        "images": current_images_link,
        "fps": ["11", 2],
        "bit_depth": 8,
        "color_space": "sRGB",
        "chroma_subsampling": "none",
    }
    if has_audio:
        create_inputs["audio"] = ["11", 1]
    graph["80"] = {"class_type": "CreateVideo", "inputs": create_inputs}
    graph["81"] = {
        "class_type": "SaveVideo",
        "inputs": {
            "video": ["80", 0],
            "filename_prefix": output_prefix,
            "format": "mp4",
            "codec": "h264",
        },
    }
    return graph


def build_job_tag(output_dir):
    resolved = Path(output_dir).resolve()
    candidates = [resolved.name, resolved.parent.name, resolved.parent.parent.name]
    base = next(
        (name for name in candidates if name and name not in (".upscale_stage", "output", "outputs")),
        "job",
    )
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._-") or "job"
    return f"{sanitized}-{uuid.uuid4().hex[:8]}"


def _pick_latest_output(sources):
    return max(sources, key=lambda path: (path.stat().st_mtime_ns, path.name))


def _unique_dest_path(directory, filename):
    candidate = Path(directory) / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    index = 2
    while True:
        alt = Path(directory) / f"{stem}_{index}{suffix}"
        if not alt.exists():
            return alt
        index += 1


def ensure_facerefine_plus_environment(
    comfyui,
    output_dir,
    timings,
    *,
    precision="auto",
    turbo_steps=4,
    mode=MODE_V1,
    v2_enhance=False,
):
    emit_progress(10, f"Kiểm tra PyTorch, ComfyUI & H3 FaceRefine Plus ({mode})")
    with installer.record_stage(timings, "pytorch"):
        installer.ensure_torch(sys.executable)
    with installer.record_stage(timings, "dependencies_git"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            tools_fut = pool.submit(installer.ensure_system_tools)
            comfy_fut = pool.submit(installer.ensure_comfyui_repository, comfyui)
            tools_fut.result()
            comfy_fut.result()
        ensure_facerefine_plus_custom_nodes(comfyui, sys.executable, include_vosr2=bool(v2_enhance))

    cuda_info = installer.detect_cuda_environment(sys.executable)
    resolved_precision = installer.resolve_precision(precision, cuda_info.get("cuda"))
    models = build_facerefine_plus_model_specs(
        precision=resolved_precision,
        turbo_steps=turbo_steps,
        mode=mode,
    )

    emit_progress(20, f"Kiểm tra ổ đĩa & model H3 FaceRefine Plus ({mode}, {resolved_precision.upper()}, {turbo_steps} steps)")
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

    mirror_detector_and_sam_links(comfyui)

    return {
        "precision": resolved_precision,
        "cuda_info": cuda_info,
        "sageattention": sage_ok,
        "models": dl_results,
        "cold_start": missing_bytes > 0,
    }


def run_facerefine_plus(args, input_videos, identity_images, comfyui, output_dir, timings):
    cfg = resolve_mode_settings(
        args.mode,
        denoise=args.denoise,
        canvas_size=args.canvas_size,
        crop_factor=args.crop_factor,
        flow_lock=args.flow_lock,
        tone_match=args.tone_match,
        v2_enhance=args.v2_perfect_enhance,
    )
    summary = ensure_facerefine_plus_environment(
        comfyui,
        output_dir,
        timings,
        precision=args.precision,
        turbo_steps=args.turbo_steps,
        mode=args.mode,
        v2_enhance=cfg["v2_enhance"],
    )
    precision = summary["precision"]
    sage_enabled = bool(summary.get("sageattention", True))
    vram_gib = float(summary["cuda_info"].get("vram_gib") or 0.0)
    ram_gib = installer.detect_system_ram_gib()
    seed = args.seed if args.seed >= 0 else random.SystemRandom().randint(1, 2**53 - 1)

    job_tag = build_job_tag(output_dir)
    comfy_input_root = comfyui / "input"
    comfy_input_root.mkdir(parents=True, exist_ok=True)
    comfy_job_output_dir = comfyui / "output" / "gpu-cloud-runner" / job_tag

    port = h3.reserve_port(args.port)
    comfy_log = output_dir / "comfyui.log"
    process = None
    log_file = None
    copied_inputs = []
    outputs = []
    video_reports = []

    try:
        vram_before = relayvsr.verify_available_vram(label=f"ComfyUI H3 FaceRefine Plus ({args.mode})")
        attn_label = "SageAttention + expandable CUDA" if sage_enabled else "PyTorch SDPA + expandable CUDA"
        emit_progress(46, f"Khởi động ComfyUI cho H3 FaceRefine Plus ({attn_label})")
        with installer.record_stage(timings, "comfyui_start"):
            process, log_file = h3.start_comfyui(
                comfyui,
                port,
                comfy_log,
                vram_gib=vram_gib,
                use_sage_attention=sage_enabled,
            )
            object_info = fetch_comfyui_object_info(port)

        multi_person = bool(getattr(args, "multi_person", False))
        active_identity_images = identity_images[:9] if multi_person else identity_images[:3]
        staged_ref_names = []
        for ref_idx, ref_path in enumerate(active_identity_images, 1):
            ref_name = f"gpu-cloud-runner-{job_tag}-ref{ref_idx}{ref_path.suffix.lower() or '.png'}"
            ref_dest = comfy_input_root / ref_name
            shutil.copy2(ref_path, ref_dest)
            copied_inputs.append(ref_dest)
            staged_ref_names.append(ref_name)

        # In multi-person mode, run one sequential pass per portrait locked via H3FaceTrackCrop identity_reference.
        pass_ref_groups = (
            [[ref_name] for ref_name in staged_ref_names]
            if (multi_person and len(staged_ref_names) > 1)
            else [staged_ref_names]
        )

        total_videos = len(input_videos)
        with installer.record_stage(timings, "facerefine_plus"):
            for idx, src_path in enumerate(input_videos, 1):
                src_metrics = relayvsr.probe_video_metrics(src_path)
                enhance_suffix = "_v2enhance" if cfg["v2_enhance"] else ""
                current_src = src_path
                total_passes = len(pass_ref_groups)
                video_wall_seconds = 0.0
                peak_vram = 0.0
                peak_ram = 0.0
                pass_reports = []
                latest_source = None

                for pass_idx, pass_refs in enumerate(pass_ref_groups, 1):
                    input_name = f"gpu-cloud-runner-{job_tag}-h3fr{idx}-p{pass_idx}{current_src.suffix.lower() or '.mp4'}"
                    comfy_in = comfy_input_root / input_name
                    shutil.copy2(current_src, comfy_in)
                    copied_inputs.append(comfy_in)

                    rel_dir = Path("gpu-cloud-runner") / job_tag / f"h3fr_item_{idx:02d}_pass_{pass_idx:02d}"
                    shutil.rmtree(comfyui / "output" / rel_dir, ignore_errors=True)
                    api_prompt = build_facerefine_plus_api_prompt(
                        object_info=object_info,
                        video_name=input_name,
                        output_prefix=(rel_dir / f"{src_path.stem}_h3fr_{args.mode}{enhance_suffix}_p{pass_idx}").as_posix(),
                        precision=precision,
                        turbo_steps=args.turbo_steps,
                        mode=args.mode,
                        identity_ref_names=pass_refs,
                        prompt=args.prompt,
                        seed=seed,
                        has_audio=src_metrics["has_audio"],
                        denoise=cfg["denoise"],
                        canvas_size=cfg["canvas_size"],
                        crop_factor=cfg["crop_factor"],
                        flow_lock=cfg["flow_lock"],
                        tone_match=cfg["tone_match"],
                        v2_enhance=cfg["v2_enhance"],
                        frame_count=src_metrics["frame_count"] or 243,
                    )
                    if idx == 1 and pass_idx == 1:
                        (output_dir / "h3-facerefine-plus-api-prompt.json").write_text(
                            json.dumps(api_prompt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                        )

                    step_slot = (idx - 1) * total_passes + (pass_idx - 1)
                    base_pct = 50 + round((step_slot / max(1, total_videos * total_passes)) * 42)
                    enhance_label = " + DiffDiff + VOSR2" if cfg["v2_enhance"] else ""
                    pass_tag = f" · NV {pass_idx}/{total_passes}" if total_passes > 1 else ""
                    emit_progress(
                        base_pct,
                        f"H3 FaceRefine Plus {args.mode.upper()}{enhance_label} ({idx}/{total_videos}{pass_tag}): {src_path.name} "
                        f"(canvas={cfg['canvas_size']}, denoise={cfg['denoise']}, {args.turbo_steps} steps, refs={len(pass_refs)})",
                    )

                    with relayvsr.ResourcePeakMonitor() as monitor:
                        t_item = time.monotonic()
                        try:
                            h3.run_api_prompt(port, api_prompt, steps=int(args.turbo_steps), process=process)
                        except Exception as error:
                            if log_file is not None:
                                log_file.flush()
                            tail = comfy_log.read_text(encoding="utf-8", errors="replace")[-8000:] if comfy_log.is_file() else ""
                            if relayvsr.is_cuda_oom_text(str(error)) or relayvsr.is_cuda_oom_text(tail):
                                raise RuntimeError(
                                    "H3 FaceRefine Plus gặp lỗi CUDA OOM. Thử giữ canvas_size=512 hoặc cắt ngắn clip.\n"
                                    f"--- ComfyUI log tail ---\n{tail}"
                                ) from error
                            suffix = f"\n--- ComfyUI log tail ---\n{tail}" if tail else ""
                            raise RuntimeError(f"{error}{suffix}") from error
                        pass_wall = round(time.monotonic() - t_item, 3)

                    sources = h3.find_outputs(comfyui, rel_dir)
                    latest_source = _pick_latest_output(sources)
                    video_wall_seconds = round(video_wall_seconds + pass_wall, 3)
                    peak_vram = max(peak_vram, monitor.peak_vram_mib)
                    peak_ram = max(peak_ram, monitor.peak_ram_mib)
                    pass_reports.append({
                        "pass_index": pass_idx,
                        "identity_refs": [
                            active_identity_images[pass_idx - 1].name
                            if total_passes > 1
                            else p.name
                            for p in (active_identity_images[:1] if total_passes > 1 else active_identity_images)
                        ],
                        "execution_seconds": pass_wall,
                    })
                    current_src = latest_source

                dest_path = _unique_dest_path(output_dir, f"{src_path.stem}_h3fr_{args.mode}{enhance_suffix}.mp4")
                shutil.copy2(latest_source, dest_path)
                out_metrics = relayvsr.probe_video_metrics(dest_path)
                outputs.append(dest_path.name)
                video_reports.append({
                    "source": src_path.name,
                    "output": dest_path.name,
                    "input_metrics": src_metrics,
                    "output_metrics": out_metrics,
                    "multi_person": multi_person,
                    "passes": pass_reports,
                    "execution_seconds": video_wall_seconds,
                    "peak_vram_mib": peak_vram,
                    "peak_ram_mib": peak_ram,
                })
                print(
                    f"Thu output H3 FaceRefine Plus ({args.mode}): {dest_path.name} "
                    f"({out_metrics['width']}×{out_metrics['height']}, "
                    f"{video_wall_seconds:.2f}s, peak VRAM={peak_vram:.0f} MiB)",
                    flush=True,
                )

        return {
            "method": "h3_facerefine_plus",
            "mode": args.mode,
            "multi_person": multi_person,
            "precision": precision,
            "turbo_steps": int(args.turbo_steps),
            "settings": cfg,
            "identity_refs": [p.name for p in active_identity_images],
            "sageattention": sage_enabled,
            "ram_gib": ram_gib,
            "seed": seed,
            "cold_start": summary["cold_start"],
            "vram_before_mib": (vram_before or {}).get("used_mib"),
            "cuda_info": summary["cuda_info"],
            "models": summary["models"],
            "videos": video_reports,
            "outputs": outputs,
            "timings_seconds": timings,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
    finally:
        if process is not None and process.poll() is None:
            relayvsr.release_comfyui_memory(port)
        h3.stop_comfyui(process, log_file)
        for temp_path in copied_inputs:
            temp_path.unlink(missing_ok=True)
        shutil.rmtree(comfy_job_output_dir, ignore_errors=True)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Standalone H3 FaceRefine Plus (V1 & V2) for MiniMax H3 videos")
    parser.add_argument("--comfyui", default="/workspace/ComfyUI")
    parser.add_argument("--inputs", nargs="+", required=True, help="1–10 video cần phục hồi mặt")
    parser.add_argument("--identity-refs", nargs="*", default=[], help="1–9 ảnh chân dung tham chiếu (<Picture 1>..9)")
    parser.add_argument(
        "--multi-person",
        action="store_true",
        default=False,
        help="Mỗi ảnh tham chiếu là 1 nhân vật riêng: chạy tuần tự từng pass, khóa đúng người bằng InsightFace",
    )
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--mode", choices=list(VALID_MODES), default=MODE_V1)
    parser.add_argument("--precision", choices=["auto", "int8", "fp8"], default="auto")
    parser.add_argument("--turbo-steps", type=int, choices=[4, 8], default=4)
    parser.add_argument("--denoise", type=float, default=None)
    parser.add_argument("--canvas-size", type=int, default=None)
    parser.add_argument("--crop-factor", type=float, default=None)
    parser.add_argument("--flow-lock", dest="flow_lock", action="store_true", default=None)
    parser.add_argument("--no-flow-lock", dest="flow_lock", action="store_false")
    parser.add_argument("--tone-match", dest="tone_match", action="store_true", default=None)
    parser.add_argument("--no-tone-match", dest="tone_match", action="store_false")
    parser.add_argument(
        "--v2-perfect-enhance",
        action="store_true",
        default=False,
        help="Bật 2 cải tiến V2: DifferentialDiffusion (mượt biên mask SAM3) + VOSR2 1x wavelet (nét môi/mắt/răng)",
    )
    parser.add_argument("--prompt", default="")
    parser.add_argument("--seed", type=int, default=-1)
    parser.add_argument("--port", type=int, default=8193)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    input_videos = [Path(p).resolve() for p in args.inputs if p and str(p).strip()]
    if not input_videos or len(input_videos) > 10:
        raise ValueError("H3 FaceRefine Plus cần từ 1 đến 10 video đầu vào")
    for path in input_videos:
        if not path.is_file():
            raise FileNotFoundError(f"Không tìm thấy video: {path}")
        if path.suffix.lower() not in VIDEO_EXTS:
            raise ValueError(f"File không phải video hợp lệ: {path.name}")

    identity_images = [Path(p).resolve() for p in (args.identity_refs or []) if p and str(p).strip()]
    max_refs = 9 if args.multi_person else 3
    if not identity_images or len(identity_images) > max_refs:
        if args.multi_person:
            raise ValueError("H3 FaceRefine Plus (--multi-person) cần từ 1 đến 9 ảnh chân dung tham chiếu (<Picture 1>..9)")
        raise ValueError("H3 FaceRefine Plus cần từ 1 đến 3 ảnh chân dung tham chiếu (<Picture 1>..3)")
    for path in identity_images:
        if not path.is_file():
            raise FileNotFoundError(f"Không tìm thấy ảnh tham chiếu: {path}")
        if path.suffix.lower() not in IMAGE_EXTS:
            raise ValueError(f"File ảnh tham chiếu không hợp lệ: {path.name}")

    comfyui = Path(args.comfyui).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    timings = {}

    emit_progress(5, f"Khởi tạo H3 FaceRefine Plus ({args.mode}, {args.turbo_steps} steps)")
    report = run_facerefine_plus(args, input_videos, identity_images, comfyui, output_dir, timings)
    (output_dir / "run-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    emit_progress(100, f"Hoàn tất H3 FaceRefine Plus ({len(report['outputs'])} video)")
    return report


if __name__ == "__main__":
    installer.reexec_with_torch_python_if_available()
    main()
