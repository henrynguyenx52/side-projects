#!/usr/bin/env python3
"""Create a binary first-frame mask with SAM 2.1 from a bounding box."""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

from sam2.build_sam import build_sam2
from sam2.sam2_image_predictor import SAM2ImagePredictor


def parse_box(value: str) -> np.ndarray:
    coords = [float(part) for part in value.split(",")]
    if len(coords) != 4:
        raise argparse.ArgumentTypeError("box must be x1,y1,x2,y2")
    return np.asarray(coords, dtype=np.float32)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--box", type=parse_box, required=True)
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=Path("pretrained_models/sam2.1_hiera_small.pt"),
    )
    parser.add_argument(
        "--config",
        default="configs/sam2.1/sam2.1_hiera_s.yaml",
    )
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args()

    device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    model = build_sam2(args.config, str(args.checkpoint), device=device)
    predictor = SAM2ImagePredictor(model)

    image = np.asarray(Image.open(args.image).convert("RGB"))
    predictor.set_image(image)
    masks, scores, _ = predictor.predict(
        box=args.box,
        multimask_output=True,
    )
    best = masks[int(np.argmax(scores))] > 0
    mask = (best.astype(np.uint8) * 255)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(mask, mode="L").save(args.output)

    if args.preview:
        overlay = image.copy().astype(np.float32)
        color = np.asarray([25, 200, 90], dtype=np.float32)
        overlay[best] = overlay[best] * 0.45 + color * 0.55
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        overlay_bgr = cv2.cvtColor(overlay.astype(np.uint8), cv2.COLOR_RGB2BGR)
        cv2.drawContours(overlay_bgr, contours, -1, (0, 255, 255), 2)
        args.preview.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(args.preview), overlay_bgr)

    print(f"device={device.type} score={float(scores.max()):.4f}")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
