#!/usr/bin/env python3
"""Two-stage invisible watermark cleaner for macOS using Draw Things FLUX.2 Klein 4B.

Mirrors the remove-ai-watermarks two-stage pipeline:
  1. Global pass: edge-pad to 64px grid, run low-strength img2img via draw-things-cli
     with compensated step budget (ceil(4 / strength)) so 4 effective steps execute.
  2. Face repair pass: detect faces on the original image with YuNet, regenerate
     upscaled face crops at low strength, match low-frequency skin tone to the
     already-cleaned global pass (never the original), and feather-composite.
  3. Strip all AI metadata / C2PA / PNG text chunks.
"""

from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from remove_ai_watermarks._internal.two_stage_pipeline import (
    _ellipse_masks,
    _expanded_box,
    _match_face_tone,
    composite_face,
    detect_faces,
)
from remove_ai_watermarks.metadata import strip_written_output

MODEL_FILE = "flux_2_klein_4b_q6p.ckpt"
DEFAULT_MODELS_DIR = Path.home() / "Library/Containers/com.liuliu.draw-things/Data/Documents/Models"
MODEL_GRID = 64
EFFECTIVE_STEPS = 4
DEFAULT_CFG = 1.0
DEFAULT_GLOBAL_STRENGTH = 0.20
DEFAULT_FACE_STRENGTH = 0.15
GLOBAL_PROMPT = "ultra clear photo, natural skin texture, sharp details"
GLOBAL_NEGATIVE = "blurry, artifacts, oversmoothed, plastic skin"
FACE_PROMPT = "sharp eyes, natural skin texture, high detail portrait"
FACE_NEGATIVE = "blurry, ugly, bad quality, artifacts"


def _snap_up(value: int, grid: int = MODEL_GRID) -> int:
    return max(grid, ((value + grid - 1) // grid) * grid)


def _pad_to_grid(image: Image.Image, grid: int = MODEL_GRID) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Symmetrically edge-pad an RGB image to multiples of ``grid``."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    canvas_w, canvas_h = _snap_up(w, grid), _snap_up(h, grid)
    if (canvas_w, canvas_h) == (w, h):
        return rgb, (0, 0, w, h)
    left = (canvas_w - w) // 2
    right = canvas_w - w - left
    top = (canvas_h - h) // 2
    bottom = canvas_h - h - top
    padded = np.pad(np.asarray(rgb), ((top, bottom), (left, right), (0, 0)), mode="edge")
    return Image.fromarray(padded), (left, top, left + w, top + h)


def _face_process_size(crop_size: tuple[int, int], face_size: tuple[int, int]) -> tuple[int, int]:
    """Scale face crop toward ~768px face height/width, capped at 1024px and aligned to 64px."""
    crop_w, crop_h = crop_size
    face_w, face_h = face_size
    scale_for_face = 768.0 / max(1, max(face_w, face_h))
    scale_for_crop = 1024.0 / max(1, max(crop_w, crop_h))
    scale = min(scale_for_face, scale_for_crop)
    if max(crop_w, crop_h) <= 1024:
        scale = max(1.0, scale)
    return (
        max(MODEL_GRID, round(crop_w * scale / MODEL_GRID) * MODEL_GRID),
        max(MODEL_GRID, round(crop_h * scale / MODEL_GRID) * MODEL_GRID),
    )


def _run_klein_img2img(
    image: Image.Image,
    *,
    prompt: str,
    negative_prompt: str,
    strength: float,
    seed: int,
    models_dir: Path,
    cli_bin: str,
    effective_steps: int = EFFECTIVE_STEPS,
    cfg: float = DEFAULT_CFG,
    pad_grid: bool = True,
) -> Image.Image:
    """Run one img2img pass via draw-things-cli, preserving input dimensions."""
    if pad_grid:
        prepared, crop_box = _pad_to_grid(image, MODEL_GRID)
    else:
        prepared = image.convert("RGB")
        crop_box = (0, 0, prepared.width, prepared.height)

    steps = max(1, math.ceil(effective_steps / max(strength, 1e-6)))
    with tempfile.TemporaryDirectory(prefix="klein_clean_") as tmpdir:
        tmp = Path(tmpdir)
        src_path = tmp / "in.png"
        dst_path = tmp / "out.png"
        prepared.save(src_path, "PNG")

        cmd = [
            cli_bin,
            "generate",
            "--model",
            MODEL_FILE,
            "--models-dir",
            str(models_dir),
            "--prompt",
            prompt,
            "--negative-prompt",
            negative_prompt,
            "--image",
            str(src_path),
            "--strength",
            f"{strength:.4f}",
            "--steps",
            str(steps),
            "--cfg",
            f"{cfg:.2f}",
            "--width",
            str(prepared.width),
            "--height",
            str(prepared.height),
            "--seed",
            str(seed),
            "--output",
            str(dst_path),
            "--local",
            "--offline",
            "--no-download-missing",
            "--disable-preview",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"draw-things-cli failed (exit {proc.returncode}):\n{detail}")
        if not dst_path.is_file() or dst_path.stat().st_size == 0:
            raise RuntimeError("draw-things-cli finished without writing an output image")

        with Image.open(dst_path) as out_img:
            result = out_img.convert("RGB").crop(crop_box)
            result.load()
            return result


def clean_image(
    source_path: Path,
    output_path: Path,
    *,
    global_strength: float,
    face_strength: float,
    seed: int,
    models_dir: Path,
    cli_bin: str,
) -> dict[str, object]:
    """Run two-stage Klein regeneration + metadata stripping on one image."""
    with Image.open(source_path) as raw:
        original = ImageOps.exif_transpose(raw).convert("RGB")

    print(f"[{source_path.name}] 1/3 Global Klein pass (strength={global_strength:.3f}, size={original.width}x{original.height})...")
    global_img = _run_klein_img2img(
        original,
        prompt=GLOBAL_PROMPT,
        negative_prompt=GLOBAL_NEGATIVE,
        strength=global_strength,
        seed=seed,
        models_dir=models_dir,
        cli_bin=cli_bin,
    )

    boxes = detect_faces(original) if face_strength > 0 else []
    if not boxes:
        print(f"[{source_path.name}] 2/3 Face repair skipped (faces={len(boxes)}, face_strength={face_strength:.3f})")
        final_img = global_img
    else:
        print(f"[{source_path.name}] 2/3 Face repair pass ({len(boxes)} face(s), strength={face_strength:.3f})...")
        masks = _ellipse_masks(boxes, original.size)
        base_np = np.asarray(global_img).copy()
        src_np = np.asarray(original)

        for idx, (box, mask) in enumerate(zip(boxes, masks, strict=True), start=1):
            cx1, cy1, cx2, cy2 = _expanded_box(box, original.size, factor=2.5)
            crop_src = src_np[cy1:cy2, cx1:cx2]
            crop_mask = mask[cy1:cy2, cx1:cx2]
            if crop_src.size == 0 or not np.any(crop_mask):
                continue

            proc_size = _face_process_size((cx2 - cx1, cy2 - cy1), (box[2] - box[0], box[3] - box[1]))
            crop_pil = Image.fromarray(crop_src).resize(proc_size, Image.Resampling.LANCZOS)
            print(f"    Face {idx}/{len(boxes)}: crop {cx2 - cx1}x{cy2 - cy1} -> {proc_size[0]}x{proc_size[1]}")
            face_out = _run_klein_img2img(
                crop_pil,
                prompt=FACE_PROMPT,
                negative_prompt=FACE_NEGATIVE,
                strength=face_strength,
                seed=seed + idx,
                models_dir=models_dir,
                cli_bin=cli_bin,
                pad_grid=False,
            )
            face_resized = face_out.resize((cx2 - cx1, cy2 - cy1), Image.Resampling.LANCZOS)
            base_crop = base_np[cy1:cy2, cx1:cx2]
            matched = _match_face_tone(base_crop, np.asarray(face_resized))
            base_np[cy1:cy2, cx1:cx2] = composite_face(base_crop, matched, crop_mask, feather=12)

        final_img = Image.fromarray(base_np)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(output_path, format="PNG")
    leftover = strip_written_output(output_path)
    if leftover:
        raise RuntimeError(f"AI metadata survived stripping: {sorted(leftover)}")
    print(f"[{source_path.name}] 3/3 Saved clean PNG (metadata stripped): {output_path}")
    return {"faces": len(boxes), "size": original.size, "output": output_path}


def main() -> int:
    parser = argparse.ArgumentParser(description="Two-stage Klein 4B AIGC cleaner for macOS")
    parser.add_argument("inputs", nargs="+", type=Path, help="Input image path(s)")
    parser.add_argument("-o", "--output-dir", type=Path, default=Path("output"), help="Output directory")
    parser.add_argument("--strength", type=float, default=DEFAULT_GLOBAL_STRENGTH, help="Global img2img strength (default: 0.20)")
    parser.add_argument("--face-strength", type=float, default=DEFAULT_FACE_STRENGTH, help="Face repair strength (0 to disable, default: 0.15)")
    parser.add_argument("--seed", type=int, default=0, help="Base seed (default: 0)")
    parser.add_argument("--suffix", type=str, default="_klein_clean", help="Output filename suffix")
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR, help="Draw Things Models directory")
    args = parser.parse_args()

    cli_bin = shutil.which("draw-things-cli")
    if not cli_bin:
        print("Error: draw-things-cli not found in PATH", file=sys.stderr)
        return 1
    if not (args.models_dir / MODEL_FILE).is_file():
        print(f"Error: Missing model file {args.models_dir / MODEL_FILE}", file=sys.stderr)
        return 1

    for src in args.inputs:
        if not src.is_file():
            print(f"Error: File not found: {src}", file=sys.stderr)
            return 1
        out_path = args.output_dir / f"{src.stem}{args.suffix}.png"
        clean_image(
            src,
            out_path,
            global_strength=args.strength,
            face_strength=args.face_strength,
            seed=args.seed,
            models_dir=args.models_dir,
            cli_bin=cli_bin,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
