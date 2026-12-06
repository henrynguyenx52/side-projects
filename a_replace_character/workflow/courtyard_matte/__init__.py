"""Apply a temporally propagated foreground matte to a still background."""

import math
import os
from pathlib import Path

import torch
from torch.nn import functional as F


def load_matting_model(device):
    from hydra import compose, initialize_config_dir
    import matanyone2
    from matanyone2.model.matanyone2 import MatAnyone2

    weights_path = os.environ.get("MATANYONE2_WEIGHTS")
    if not weights_path:
        raise RuntimeError("Set MATANYONE2_WEIGHTS to the MatAnyone 2 checkpoint path")
    weights = Path(weights_path).expanduser()
    if not weights.is_file():
        raise FileNotFoundError(weights)
    config = Path(matanyone2.__file__).parent / "config"
    with initialize_config_dir(version_base="1.3", config_dir=str(config.resolve())):
        settings = compose(config_name="eval_matanyone_config")
    model = MatAnyone2(settings, single_object=True).eval()
    model.load_weights(torch.load(weights, map_location="cpu", weights_only=True))
    return model.to(device)


def fit_background(background, height, width):
    _, source_height, source_width, _ = background.shape
    scale = max(height / source_height, width / source_width)
    scaled_height = math.ceil(source_height * scale)
    scaled_width = math.ceil(source_width * scale)
    image = F.interpolate(
        background[:1].movedim(-1, 1).cpu().float(),
        size=(scaled_height, scaled_width), mode="bilinear",
        align_corners=False, antialias=True,
    ).movedim(1, -1)[0]
    y = (scaled_height - height) // 2
    x = (scaled_width - width) // 2
    return image[y:y + height, x:x + width]


class CharacterSwapBackground:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "frames": ("IMAGE",),
            "background": ("IMAGE",),
            "first_frame_mask": ("IMAGE",),
            "downshift": ("INT", {"default": 0, "min": 0, "max": 2048}),
        }}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "composite"
    CATEGORY = "video/matting"

    @torch.inference_mode()
    def composite(self, frames, background, first_frame_mask, downshift):
        from matanyone2.inference.inference_core import InferenceCore

        device = torch.device("cpu")
        if torch.cuda.is_available():
            from comfy import model_management

            model_management.unload_all_models()
            model_management.soft_empty_cache()
            device = model_management.get_torch_device()
        elif torch.backends.mps.is_available():
            device = torch.device("mps")

        count, height, width, _ = frames.shape
        if downshift >= height:
            raise ValueError("Downshift must be smaller than the video height")
        if first_frame_mask.shape[1:3] != (height, width):
            raise ValueError("The first-frame mask must match the rendered frame dimensions")

        visible_height = height - downshift
        plate = fit_background(background, height, width)
        result = plate.unsqueeze(0).repeat(count, 1, 1, 1)
        scale = min(512 / max(height, width), 1)
        model_size = round(height * scale), round(width * scale)
        seed = F.interpolate(
            first_frame_mask[:1, ..., :1].movedim(-1, 1).float(),
            size=model_size, mode="nearest",
        )[0, 0].to(device)
        seed = seed >= 0.5
        if not seed.any() or seed.all():
            raise ValueError("The first-frame mask must contain foreground and background")

        model = load_matting_model(device)
        tracker = InferenceCore(model, cfg=model.cfg)
        for index, frame in enumerate(frames):
            rgb = F.interpolate(
                frame.movedim(-1, 0).unsqueeze(0).float(),
                size=model_size, mode="bilinear", align_corners=False, antialias=True,
            )[0].to(device)
            if index == 0:
                tracker.step(rgb, seed.float() * 255, objects=[1])
                for _ in range(10):
                    probability = tracker.step(rgb, first_frame_pred=True)
            else:
                probability = tracker.step(rgb, end=index == count - 1)
            mask = tracker.output_prob_to_mask(probability)
            alpha = F.interpolate(
                mask[None, None].float().cpu(), size=(height, width),
                mode="bilinear", align_corners=False,
            )[0, 0, :visible_height].unsqueeze(-1).clamp(0, 1)
            region = result[index, downshift:]
            region.copy_(torch.lerp(region, frame[:visible_height].float().cpu(), alpha))
        return (result,)


NODE_CLASS_MAPPINGS = {"CharacterSwapBackground": CharacterSwapBackground}
NODE_DISPLAY_NAME_MAPPINGS = {"CharacterSwapBackground": "Temporal Matte and Replace Background"}
