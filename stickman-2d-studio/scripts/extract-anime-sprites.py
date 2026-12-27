"""
Extract transparent PNG-tuber anime expression sprites from character sheets
(sheet-sam.jpg and sheet-leo.jpg), erase the drawn static mouth cleanly so
Remotion's Rhubarb 9-viseme AnimeMouth SVG aligns seamlessly, and measure
exact barstool anchors on anime-bar-bg.jpg.
"""
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

ASSETS = Path("/Users/hungnguyen/Documents/side-projects/stickman-2d-studio/public/assets/anime")
OUT_DIR = ASSETS / "pngtuber"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def measure_bar_stools():
    im = cv2.imread(str(ASSETS / "anime-bar-bg.jpg"))
    h, w = im.shape[:2]
    # Scale factor to 1080x1920
    sx, sy = 1080.0 / w, 1920.0 / h
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    # Cognac orange-brown cushions sit around y in [60%, 74%]
    y0, y1 = int(h * 0.62), int(h * 0.74)
    roi_hsv = hsv[y0:y1, :]
    # Warm brown/orange hue ~8..25, decent saturation & brightness (highlight on cushion top)
    mask = (
        (roi_hsv[:, :, 0] >= 6)
        & (roi_hsv[:, :, 0] <= 26)
        & (roi_hsv[:, :, 1] >= 85)
        & (roi_hsv[:, :, 2] >= 100)
    ).astype(np.uint8)
    mid = w // 2
    anchors = {}
    for side, x_start, x_end in [("left", 0, mid), ("right", mid, w)]:
        sub = mask[:, x_start:x_end]
        ys, xs = np.where(sub > 0)
        if len(xs) > 0:
            cx = (xs.mean() + x_start) * sx
            top_y = (np.percentile(ys, 15) + y0) * sy
            mid_y = (np.percentile(ys, 45) + y0) * sy
            anchors[side] = {
                "x": round(float(cx)),
                "topY": round(float(top_y)),
                "seatY": round(float(mid_y)),
            }
    print("Measured anime-bar-bg.jpg stool anchors (1080x1920):", anchors)
    return anchors


def flood_remove_white_bg(rgb: np.ndarray, tol: int = 22) -> np.ndarray:
    """
    Border-connected flood fill to remove pure white studio background while
    preserving interior white areas (t-shirt, eye sclera, glasses glare).
    Returns RGBA uint8 array with smooth anti-aliased edge.
    """
    h, w = rgb.shape[:2]
    # White pixel candidate
    near_white = (
        (rgb[:, :, 0] >= 255 - tol)
        & (rgb[:, :, 1] >= 255 - tol)
        & (rgb[:, :, 2] >= 255 - tol)
    ).astype(np.uint8)

    # Flood fill ONLY from top, left, right borders and outer bottom corners
    # (never bottom-center where Sam's white t-shirt meets the bust bottom edge!)
    bg_mask = np.zeros((h + 2, w + 2), np.uint8)
    work = near_white.copy()
    for x in range(w):
        if work[0, x] == 1:
            cv2.floodFill(work, bg_mask, (x, 0), 2)
    for y in range(h):
        if work[y, 0] == 1:
            cv2.floodFill(work, bg_mask, (0, y), 2)
        if work[y, w - 1] == 1:
            cv2.floodFill(work, bg_mask, (w - 1, y), 2)
    for x in list(range(0, int(w * 0.12))) + list(range(int(w * 0.88), w)):
        if work[h - 1, x] == 1:
            cv2.floodFill(work, bg_mask, (x, h - 1), 2)

    is_bg = (work == 2)

    # Also catch tiny enclosed pockets ONLY near outer corners (not face/shirt)
    # Build smooth alpha with 1px anti-alias feathering & white-fringe decontamination
    fg = (~is_bg).astype(np.uint8) * 255
    # Gentle edge erosion of 1px on bright near-white fringe pixels touching bg
    dilated_bg = cv2.dilate(is_bg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1).astype(bool)
    lum = rgb.mean(axis=2)
    fringe = dilated_bg & (~is_bg) & (lum > 205)

    alpha = fg.astype(np.float32)
    # Smoothly fade bright outer fringe pixels proportional to whiteness
    alpha[fringe] = np.clip((255.0 - lum[fringe]) / 50.0, 0.0, 1.0) * 255.0
    # Slight blur on alpha boundary only
    alpha_blur = cv2.GaussianBlur(alpha, (3, 3), 0.7)
    border_band = cv2.dilate(is_bg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1).astype(bool) & (~is_bg)
    alpha[border_band] = np.minimum(alpha[border_band], alpha_blur[border_band])

    rgba = np.dstack([rgb, np.clip(alpha, 0, 255).astype(np.uint8)])
    return rgba


def find_expression_quadrants(sheet_rgb: np.ndarray):
    """
    Right half of 1344x756 character sheet has a clean 2x2 grid of 4 bust portraits.
    """
    h, w = sheet_rgb.shape[:2]
    rx0 = int(w * 0.49)
    rmid_x = int(w * 0.745)
    rmid_y = int(h * 0.50)
    # (row, col) -> (x0, y0, x1, y1)
    return {
        "tl": (rx0, 0, rmid_x, rmid_y),
        "tr": (rmid_x, 0, w, rmid_y),
        "bl": (rx0, rmid_y, rmid_x, h),
        "br": (rmid_x, rmid_y, w, h),
    }


def extract_and_align_bust(sheet_rgb: np.ndarray, box, canvas_size=(460, 460)):
    x0, y0, x1, y1 = box
    crop = sheet_rgb[y0:y1, x0:x1]
    rgba = flood_remove_white_bg(crop, tol=20)

    # Tight bounding box around non-transparent pixels
    ys, xs = np.where(rgba[:, :, 3] > 20)
    bx0, bx1 = int(xs.min()), int(xs.max()) + 1
    by0, by1 = int(ys.min()), int(ys.max()) + 1
    tight = rgba[by0:by1, bx0:bx1]

    # Center horizontally and bottom-align cleanly inside fixed canvas
    cw, ch = canvas_size
    th, tw = tight.shape[:2]
    scale = min((cw - 24) / tw, (ch - 20) / th)
    nw, nh = int(round(tw * scale)), int(round(th * scale))
    resized = cv2.resize(tight, (nw, nh), interpolation=cv2.INTER_AREA)

    canvas = np.zeros((ch, cw, 4), dtype=np.uint8)
    ox = (cw - nw) // 2
    oy = ch - nh  # bottom-aligned so shoulders always sit at the exact same baseline!
    canvas[oy : oy + nh, ox : ox + nw] = resized
    return canvas


def erase_mouth_in_box(rgba: np.ndarray, cx: int, cy: int, rx: int, ry: int) -> np.ndarray:
    """
    Cleanly erase the drawn static anime mouth inside an ellipse (cx, cy, rx, ry)
    by sampling the exact clean skin color immediately surrounding the mouth
    (above/left/right, avoiding the chin outline below) and blending smoothly.
    """
    out = rgba.copy()
    h, w = out.shape[:2]

    # Sample skin pixels from clean cheek zones just to the left & right of mouth
    samples = []
    for sx0, sx1 in [(cx - rx - 14, cx - rx - 2), (cx + rx + 2, cx + rx + 14)]:
        sy0, sy1 = max(0, cy - 8), min(h, cy + 6)
        sx0, sx1 = max(0, sx0), min(w, sx1)
        patch = out[sy0:sy1, sx0:sx1]
        # Keep only opaque, bright warm skin pixels (ignore dark outlines)
        valid = (patch[:, :, 3] > 240) & (patch[:, :, 0] > 170) & (patch[:, :, 1] > 120)
        if valid.any():
            samples.append(patch[valid][:, :3])

    if samples:
        skin_rgb = np.median(np.vstack(samples), axis=0).astype(np.float32)
    else:
        skin_rgb = np.array([245.0, 210.0, 180.0], dtype=np.float32)

    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.ellipse(mask, (cx, cy), (rx, ry), 0, 0, 360, 255, -1)
    # Feather only inside the skin region so alpha stays untouched
    feather = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (9, 9), 2.2)[:, :, None]
    solid = np.broadcast_to(skin_rgb[None, None, :], (h, w, 3))
    blended = out[:, :, :3].astype(np.float32) * (1.0 - feather) + solid * feather
    out[:, :, :3] = np.clip(blended, 0, 255).astype(np.uint8)
    return out


def main():
    stool_anchors = measure_bar_stools()

    configs = {
        "sam": {
            "sheet": "sheet-sam.jpg",
            "quads": {
                "neutral": "tl",
                "squint": "tr",
                "shocked": "bl",
                "annoyed": "br",
            },
            # Calibrated mouth centers in 460x460 canvas
            "mouth": {
                "neutral": (230, 270, 25, 12),
                "squint": (220, 271, 35, 16),
                "shocked": (230, 275, 32, 19),
                "annoyed": (230, 274, 25, 12),
            },
        },
        "leo": {
            "sheet": "sheet-leo.jpg",
            "quads": {
                "smug": "tl",
                "neutral": "tr",
                "angry": "bl",
                "wink": "br",
            },
            "mouth": {
                "smug": (230, 270, 28, 13),
                "neutral": (205, 274, 27, 15),
                "angry": (230, 276, 35, 20),
                "wink": (230, 272, 28, 13),
            },
        },
    }

    meta = {"stools": stool_anchors, "canvas": [460, 460], "characters": {}}

    # Also build a visual verification contact sheet (before + after mouth erase + crosshair)
    contact_rows = []
    for char_name, cfg in configs.items():
        sheet_bgr = cv2.imread(str(ASSETS / cfg["sheet"]))
        sheet_rgb = cv2.cvtColor(sheet_bgr, cv2.COLOR_BGR2RGB)
        quads = find_expression_quadrants(sheet_rgb)
        meta["characters"][char_name] = {}

        row_imgs = []
        for expr, qkey in cfg["quads"].items():
            bust = extract_and_align_bust(sheet_rgb, quads[qkey], canvas_size=(460, 460))
            cx, cy, rx, ry = cfg["mouth"][expr]
            clean = erase_mouth_in_box(bust, cx, cy, rx, ry)

            out_path = OUT_DIR / f"{char_name}_{expr}.png"
            Image.fromarray(clean, mode="RGBA").save(out_path)
            meta["characters"][char_name][expr] = {
                "file": f"assets/anime/pngtuber/{char_name}_{expr}.png",
                "mouthX": cx,
                "mouthY": cy,
            }

            # Render debug preview on checkerboard/gray showing cleaned face + green crosshair at mouth
            dbg = np.full((460, 460, 3), 210, dtype=np.uint8)
            a = clean[:, :, 3:4].astype(np.float32) / 255.0
            dbg = (clean[:, :, :3].astype(np.float32) * a + dbg * (1.0 - a)).astype(np.uint8)
            cv2.drawMarker(dbg, (cx, cy), (0, 180, 0), cv2.MARKER_CROSS, 24, 2)
            cv2.ellipse(dbg, (cx, cy), (rx, ry), 0, 0, 360, (255, 80, 80), 1)
            cv2.putText(dbg, f"{char_name}:{expr}", (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
            row_imgs.append(dbg)
        contact_rows.append(np.hstack(row_imgs))

    contact = np.vstack(contact_rows)
    dbg_path = OUT_DIR / "_debug_contact.png"
    Image.fromarray(contact).save(dbg_path)
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"Saved 8 sprites + {dbg_path} + meta.json")


if __name__ == "__main__":
    main()
