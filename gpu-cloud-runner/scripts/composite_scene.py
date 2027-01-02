# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["rembg[cpu]==2.0.67", "numpy<2.6", "numba>=0.64"]
# ///
"""Cleanly matte a subject onto a scene background with foreground color decontamination.

Eliminates white/colored cutout halos around hair, arms, and clothing before feeding
the reference image to SCAIL-2, avoiding ComfyUI-SCAIL2-Easy's coarse nearest-neighbor
SAM3 binary cutout paste.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image, ImageOps
if not hasattr(np, "row_stack"):
    # Numba <=0.63 references deprecated np.row_stack removed in NumPy 2.6.
    np.row_stack = np.vstack
from pymatting.foreground.estimate_foreground_ml import estimate_foreground_ml
from scipy.ndimage import gaussian_filter, grey_erosion


DEFAULT_MODEL = "birefnet-portrait"
FALLBACK_MODEL = "isnet-general-use"
DEFAULT_TARGET_WIDTH = 1024
DEFAULT_TARGET_HEIGHT = 1856
BIREFNET_PORTRAIT_URL = (
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-portrait-epoch_150.onnx"
)


def load_exif_image(path: Path) -> Image.Image:
    with Image.open(path) as img:
        if getattr(img, "is_animated", False):
            raise ValueError(f"Chỉ hỗ trợ ảnh tĩnh: {path.name}")
        return ImageOps.exif_transpose(img).copy()


def resize_cover(image: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src_w, src_h = image.size
    if src_w == target_w and src_h == target_h:
        return image.convert("RGB")
    if src_w * target_h > src_h * target_w:
        crop_w = max(1, min(src_w, round(src_h * target_w / target_h)))
        left = max(0, (src_w - crop_w) // 2)
        cropped = image.crop((left, 0, left + crop_w, src_h))
    elif src_w * target_h < src_h * target_w:
        crop_h = max(1, min(src_h, round(src_w * target_h / target_w)))
        top = max(0, (src_h - crop_h) // 2)
        cropped = image.crop((0, top, src_w, top + crop_h))
    else:
        cropped = image
    return cropped.convert("RGB").resize((target_w, target_h), Image.Resampling.LANCZOS)


def select_onnx_providers(device: str = "auto") -> list[str]:
    mode = str(device or "auto").strip().lower()
    if mode == "cpu":
        return ["CPUExecutionProvider"]
    try:
        import onnxruntime as ort

        if hasattr(ort, "preload_dlls"):
            try:
                ort.preload_dlls()
            except Exception:
                pass
        available = list(ort.get_available_providers())
    except Exception:
        return ["CPUExecutionProvider"]

    if "CUDAExecutionProvider" in available:
        cuda_ok = True
        try:
            import torch

            cuda_ok = bool(torch.cuda.is_available())
        except Exception:
            cuda_ok = True
        if cuda_ok:
            return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def _session_provider_name(session, fallback: str = "CPUExecutionProvider") -> str:
    inner = getattr(session, "inner_session", None)
    if inner is not None and hasattr(inner, "get_providers"):
        try:
            active = inner.get_providers()
            if active:
                return str(active[0])
        except Exception:
            pass
    return fallback


def extract_subject_alpha(
    subject_rgba: Image.Image,
    model_name: str = DEFAULT_MODEL,
    *,
    device: str = "auto",
    providers: list[str] | None = None,
    return_provider: bool = False,
):
    existing_alpha = np.asarray(subject_rgba.getchannel("A"), dtype=np.float64) / 255.0
    if float(existing_alpha.min()) < 0.05 and float(existing_alpha.max()) > 0.95:
        if return_provider:
            return existing_alpha, "existing-alpha", "existing-alpha"
        return existing_alpha, "existing-alpha"

    from rembg import new_session, remove

    rgb = subject_rgba.convert("RGB")
    chosen_providers = list(providers) if providers else select_onnx_providers(device)
    chosen = model_name
    session = None

    def _open_session(name: str, provs: list[str]):
        try:
            return new_session(name, providers=provs)
        except Exception as err:
            if provs != ["CPUExecutionProvider"]:
                print(
                    f"Không nạp được {name} trên {provs[0]} ({err}); chuyển sang CPUExecutionProvider…",
                    flush=True,
                )
                return new_session(name, providers=["CPUExecutionProvider"])
            raise

    try:
        print(
            f"Đang nạp model {chosen} ({chosen_providers[0]}) để tách nền mịn (alpha matte)…",
            flush=True,
        )
        session = _open_session(chosen, chosen_providers)
    except Exception as error:
        if chosen == FALLBACK_MODEL:
            raise
        print(f"Không nạp được {chosen} ({error}); chuyển sang {FALLBACK_MODEL}…", flush=True)
        chosen = FALLBACK_MODEL
        session = _open_session(chosen, chosen_providers)

    active_provider = _session_provider_name(session, chosen_providers[0])
    try:
        mask_img = remove(rgb, only_mask=True, session=session)
    finally:
        del session
    alpha = np.asarray(mask_img.convert("L"), dtype=np.float64) / 255.0
    if float(alpha.max()) - float(alpha.min()) < 0.05:
        raise ValueError("Không tách được chủ thể khỏi nền.")
    if return_provider:
        return alpha, chosen, active_provider
    return alpha, chosen


def alpha_bbox(alpha: np.ndarray, threshold: float = 0.05) -> tuple[int, int, int, int]:
    ys, xs = np.where(alpha > threshold)
    if ys.size == 0 or xs.size == 0:
        raise ValueError("Không tìm thấy vùng chủ thể hợp lệ sau khi tách nền.")
    h, w = alpha.shape
    return int(xs.min()), int(ys.min()), int(min(w, xs.max() + 1)), int(min(h, ys.max() + 1))


def compute_placement(
    crop_w: int,
    crop_h: int,
    canvas_w: int,
    canvas_h: int,
    *,
    touches_bottom: bool,
    max_w_ratio: float = 0.90,
    max_h_ratio: float = 0.92,
) -> tuple[int, int, int, int]:
    target_w = max(1, int(round(canvas_w * max_w_ratio)))
    target_h = max(1, int(round(canvas_h * (0.91 if touches_bottom else max_h_ratio))))
    scale = min(target_w / max(1, crop_w), target_h / max(1, crop_h))
    new_w = max(1, min(canvas_w, int(round(crop_w * scale))))
    new_h = max(1, min(canvas_h, int(round(crop_h * scale))))
    paste_x = max(0, (canvas_w - new_w) // 2)
    baseline_y = canvas_h if touches_bottom else int(round(canvas_h * 0.975))
    paste_y = max(0, min(canvas_h - new_h, baseline_y - new_h))
    return paste_x, paste_y, new_w, new_h


def decontaminate_and_refine(
    crop_rgb: np.ndarray,
    crop_alpha: np.ndarray,
    *,
    edge_rgb: np.ndarray | None = None,
    edge_erode: int = 1,
) -> tuple[np.ndarray, np.ndarray]:
    """Strip background color spill & smoky hair-fringe haze using PyMatting."""
    # Trim BiRefNet's wide low-alpha haze around wispy hair (<0.14) while firming
    # solid interior hair strands (>=0.96) before foreground color estimation.
    alpha_clean = np.clip((crop_alpha - 0.14) / 0.82, 0.0, 1.0)
    cross = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)

    alpha_final = alpha_clean
    for _ in range(max(0, int(edge_erode))):
        alpha_final = grey_erosion(alpha_final, footprint=cross)
    alpha_final = np.clip(gaussian_filter(alpha_final, sigma=0.45), 0.0, 1.0)
    alpha_final = np.where(alpha_final < 0.05, 0.0, alpha_final)

    # Pull foreground estimation guide 2px further inside alpha_final so any
    # bright/white halo pixels near the rim are overwritten with interior colors.
    alpha_guide = grey_erosion(alpha_final, size=(5, 5))

    estimator_source = crop_rgb if edge_rgb is None else edge_rgb
    fg_estimated = estimate_foreground_ml(
        np.ascontiguousarray(estimator_source, dtype=np.float64),
        np.ascontiguousarray(alpha_guide, dtype=np.float64),
        n_small_iterations=10,
        n_big_iterations=2,
    )
    fg_estimated = np.clip(fg_estimated, 0.0, 1.0)

    # Keep 100% original crisp pixels deep inside the subject; use decontaminated
    # foreground colors along the entire semi-transparent & boundary rim.
    interior = np.clip((alpha_guide - 0.92) / 0.08, 0.0, 1.0)[..., None]
    fg_clean = crop_rgb * interior + fg_estimated * (1.0 - interior)
    return fg_clean, alpha_final


def harmonize_foreground_to_scene(
    fg_rgb: np.ndarray,
    alpha: np.ndarray,
    scene_rgb: np.ndarray,
    *,
    strength: float = 0.25,
) -> np.ndarray:
    """Subtly nudge subject white-balance and brightness toward the scene's ambient light."""
    strength = float(max(0.0, min(1.0, strength)))
    if strength <= 0.0:
        return fg_rgb
    core_mask = alpha > 0.85
    if int(core_mask.sum()) < 64:
        return fg_rgb

    fg_mean = fg_rgb[core_mask].mean(axis=0)
    bg_mean = scene_rgb.reshape(-1, 3).mean(axis=0)
    fg_luma = max(float(fg_mean.mean()), 1e-4)
    bg_luma = max(float(bg_mean.mean()), 1e-4)

    fg_chroma = fg_mean / fg_luma
    bg_chroma = bg_mean / bg_luma
    chroma_gain = np.clip(bg_chroma / np.maximum(fg_chroma, 1e-4), 0.88, 1.12)
    luma_ratio = float(np.clip(bg_luma / fg_luma, 0.90, 1.10))
    target_gain = chroma_gain * (0.5 + 0.5 * luma_ratio)
    blended_gain = 1.0 + strength * (target_gain - 1.0)
    return np.clip(fg_rgb * blended_gain[None, None, :], 0.0, 1.0)


def composite_subject_onto_scene(
    subject_rgba: Image.Image,
    scene_image: Image.Image,
    *,
    alpha: np.ndarray | None = None,
    model_name: str = DEFAULT_MODEL,
    device: str = "auto",
    target_width: int = DEFAULT_TARGET_WIDTH,
    target_height: int = DEFAULT_TARGET_HEIGHT,
    harmonize: float = 0.25,
    edge_erode: int = 1,
) -> tuple[Image.Image, dict]:
    started = time.monotonic()
    if alpha is None:
        alpha, mask_source, active_provider = extract_subject_alpha(
            subject_rgba, model_name=model_name, device=device, return_provider=True
        )
    else:
        alpha = np.asarray(alpha, dtype=np.float64)
        mask_source = "provided-alpha"
        active_provider = "provided-alpha"

    orig_w, orig_h = subject_rgba.size
    x0, y0, x1, y1 = alpha_bbox(alpha)
    touches_bottom = y1 >= (orig_h - 4)

    # Pad crop slightly so hair wisps & boundary anti-aliasing have room before resize.
    pad_x = max(4, int(round((x1 - x0) * 0.02)))
    pad_y_top = max(4, int(round((y1 - y0) * 0.02)))
    pad_y_bot = 0 if touches_bottom else max(4, int(round((y1 - y0) * 0.02)))
    cx0 = max(0, x0 - pad_x)
    cy0 = max(0, y0 - pad_y_top)
    cx1 = min(orig_w, x1 + pad_x)
    cy1 = min(orig_h, y1 + pad_y_bot)

    canvas_pil = resize_cover(scene_image, target_width, target_height)
    canvas_rgb = np.asarray(canvas_pil, dtype=np.float64) / 255.0

    paste_x, paste_y, new_w, new_h = compute_placement(
        cx1 - cx0,
        cy1 - cy0,
        target_width,
        target_height,
        touches_bottom=touches_bottom,
    )

    raw_crop = subject_rgba.convert("RGB").crop((cx0, cy0, cx1, cy1))
    subject_crop_pil = raw_crop.resize((new_w, new_h), Image.Resampling.LANCZOS)
    # Bilinear avoids Lanczos ringing halos along high-contrast subject/background edges.
    edge_crop_pil = raw_crop.resize((new_w, new_h), Image.Resampling.BILINEAR)
    alpha_crop_u8 = np.clip(np.round(alpha[cy0:cy1, cx0:cx1] * 255.0), 0, 255).astype(np.uint8)
    alpha_crop_pil = Image.fromarray(alpha_crop_u8, mode="L").resize(
        (new_w, new_h), Image.Resampling.BILINEAR
    )

    crop_rgb = np.asarray(subject_crop_pil, dtype=np.float64) / 255.0
    edge_rgb = np.asarray(edge_crop_pil, dtype=np.float64) / 255.0
    crop_alpha = np.asarray(alpha_crop_pil, dtype=np.float64) / 255.0

    fg_clean, alpha_final = decontaminate_and_refine(
        crop_rgb, crop_alpha, edge_rgb=edge_rgb, edge_erode=edge_erode
    )
    fg_harmonized = harmonize_foreground_to_scene(fg_clean, alpha_final, canvas_rgb, strength=harmonize)

    bg_region = canvas_rgb[paste_y:paste_y + new_h, paste_x:paste_x + new_w, :]
    blended = fg_harmonized * alpha_final[..., None] + bg_region * (1.0 - alpha_final[..., None])
    canvas_rgb[paste_y:paste_y + new_h, paste_x:paste_x + new_w, :] = np.clip(blended, 0.0, 1.0)

    out_u8 = np.clip(np.round(canvas_rgb * 255.0), 0, 255).astype(np.uint8)
    elapsed = time.monotonic() - started
    meta = {
        "mask_source": mask_source,
        "provider": active_provider,
        "output_size": [target_width, target_height],
        "placement": [paste_x, paste_y, new_w, new_h],
        "touches_bottom": touches_bottom,
        "harmonize": harmonize,
        "edge_erode": edge_erode,
        "elapsed_seconds": round(elapsed, 2),
    }
    return Image.fromarray(out_u8, mode="RGB"), meta


def parse_args():
    parser = argparse.ArgumentParser(description="Composite subject onto scene with anti-halo decontamination")
    parser.add_argument("--subject", required=True, help="Path to subject image")
    parser.add_argument("--scene", required=True, help="Path to scene background image")
    parser.add_argument("--output", required=True, help="Destination PNG path")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"rembg model (default: {DEFAULT_MODEL})")
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    parser.add_argument("--width", type=int, default=DEFAULT_TARGET_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_TARGET_HEIGHT)
    parser.add_argument("--harmonize", type=float, default=0.25)
    parser.add_argument("--edge-erode", type=int, default=1)
    return parser.parse_args()


def main():
    args = parse_args()
    subject_path = Path(args.subject)
    scene_path = Path(args.scene)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    subject_rgba = load_exif_image(subject_path).convert("RGBA")
    scene_img = load_exif_image(scene_path)
    result, meta = composite_subject_onto_scene(
        subject_rgba,
        scene_img,
        model_name=args.model,
        device=args.device,
        target_width=args.width,
        target_height=args.height,
        harmonize=args.harmonize,
        edge_erode=args.edge_erode,
    )
    result.save(output_path, format="PNG")
    print(
        f"Đã ghép bối cảnh sạch viền ({meta['mask_source']} · {meta['provider']}, {args.width}×{args.height}, "
        f"{meta['elapsed_seconds']:.1f}s) → {output_path.name}",
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Ghép bối cảnh thất bại: {exc}")
