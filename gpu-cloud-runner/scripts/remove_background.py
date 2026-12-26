# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["rembg[cpu]==2.0.67"]
# ///
"""Prepare selected temporary image uploads for RGB video model inputs."""

import sys
from pathlib import Path

from PIL import Image, ImageOps
from rembg import new_session, remove


def process_image(source, destination, session):
    with Image.open(source) as original:
        if getattr(original, "is_animated", False):
            raise ValueError("Chỉ hỗ trợ tách nền ảnh tĩnh.")
        image = ImageOps.exif_transpose(original).convert("RGBA")

    # Keep an existing cutout intact instead of segmenting it a second time.
    mask = image.getchannel("A")
    if mask.getextrema()[0] > 0:
        if session is None:
            print("Đang nạp model ISNet để tách nền trên máy local…", flush=True)
            session = new_session("isnet-general-use", providers=["CPUExecutionProvider"])
        mask = remove(image.convert("RGB"), only_mask=True, session=session)

    low, high = mask.getextrema()
    if low == high:
        raise ValueError("Không tách được chủ thể khỏi nền.")
    result = Image.new("RGB", image.size, (235, 235, 235))
    result.paste(image.convert("RGB"), mask=mask)
    result.save(destination, format="PNG")
    return session


if __name__ == "__main__":
    session = None
    for source, destination in zip(sys.argv[1::2], sys.argv[2::2], strict=True):
        try:
            session = process_image(Path(source), Path(destination), session)
        except Exception as exc:
            sys.exit(f"Tách nền thất bại: {exc}")
