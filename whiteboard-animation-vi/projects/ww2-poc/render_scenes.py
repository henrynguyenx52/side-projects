from pathlib import Path

import numpy as np
from PIL import Image

from handdraw.render import render_video
from handdraw.settings import Settings


ROOT = Path(__file__).resolve().parent
RENDERS = ROOT / "renders"
SCENES = [
    ROOT / "scene-01-versailles.png",
    ROOT / "scene-02-depression-hitler.png",
    ROOT / "scene-03-appeasement.png",
    ROOT / "scene-04-poland.png",
]


def main() -> None:
    RENDERS.mkdir(exist_ok=True)
    settings = Settings(
        mode="e",
        duration=15,
        fps=24,
        width=1280,
        height=720,
        fit="cover",
        device="cpu",
        encoder="cpu",
        quality=24,
        cpu_preset="fast",
        render_batch_size=2,
        subject_first=True,
        show_hand=True,
        draw_percent=60,
        ink_percent=35,
    )

    for number, source in enumerate(SCENES, start=1):
        print(f"Rendering scene {number}/{len(SCENES)}: {source.name}", flush=True)
        image = np.asarray(Image.open(source).convert("RGBA"))
        output, _ = render_video(
            image,
            settings,
            output_dir=RENDERS,
            progress=lambda fraction, description: print(
                f"  {fraction:5.1%} {description}", flush=True
            ),
        )
        destination = RENDERS / f"scene-{number:02d}.mp4"
        report = output.with_suffix(".json")
        output.replace(destination)
        report.replace(destination.with_suffix(".json"))


if __name__ == "__main__":
    main()
