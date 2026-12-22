"""Extract the first, middle and last decoded frame of each shot."""

import argparse
import io
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FPS = 30
SHOTS = {
    "street": "Postwar street",
    "bakery": "Hyperinflation",
    "factory": "Industrial slowdown",
    "chamber": "Political division",
    "appointment": "Appointment",
    "closure": "Democracy dismantled",
}


def make_sheet(video, output):
    cues = json.loads((ROOT / "assets/timing.json").read_text())["cues"]
    starts = [0] + [int(c["start"] * FPS) for c in cues[1:] if c["id"] in SHOTS] + [900]
    width, height = 464, 261
    gap = 12
    label_height = 26
    row_pitch = height + label_height + gap
    sheet = Image.new("RGB", (3 * width + 4 * gap, len(SHOTS) * row_pitch + gap), "#20262b")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=15)

    for row, (start, next_start, shot) in enumerate(zip(starts, starts[1:], SHOTS.values())):
        for col, frame in enumerate((start, (start + next_start - 1) // 2, next_start - 1)):
            image = subprocess.check_output([
                "ffmpeg", "-v", "error", "-i", str(video), "-vf",
                f"select=eq(n\\,{frame}),scale={width}:{height}:flags=lanczos",
                "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "-",
            ])
            x, y = gap + col * (width + gap), gap + row * row_pitch
            with Image.open(io.BytesIO(image)) as tile:
                sheet.paste(tile.convert("RGB"), (x, y))
            draw.text((x + 2, y + height + 4),
                      f"{shot}  /  {frame / FPS:05.2f}s  /  frame {frame:03d}",
                      fill="#e4d5b9", font=font)
    sheet.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    make_sheet(args.video, args.output)
