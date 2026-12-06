from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent
SIZE = (1280, 720)
FONT_PATH = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_PATH, size)


def centered(draw: ImageDraw.ImageDraw, text: str, y: int, text_font: ImageFont.FreeTypeFont) -> None:
    box = draw.textbbox((0, 0), text, font=text_font)
    x = (SIZE[0] - (box[2] - box[0])) // 2
    draw.text((x, y), text, font=text_font, fill="white")


def save_title() -> None:
    image = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, SIZE[0], 92), fill=(0, 0, 0, 158))
    centered(draw, "WHY DID WORLD WAR II BEGIN?", 23, font(46))
    image.save(ROOT / "overlay-title.png")


def save_label(number: int, text: str) -> None:
    image = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    label = f"{number}  {text}"
    label_font = font(32)
    box = draw.textbbox((0, 0), label, font=label_font)
    width = box[2] - box[0] + 40
    draw.rounded_rectangle((42, SIZE[1] - 92, 42 + width, SIZE[1] - 34), 8, fill=(0, 0, 0, 158))
    draw.text((62, SIZE[1] - 82), label, font=label_font, fill="white")
    image.save(ROOT / f"overlay-scene-{number:02d}.png")


def save_outro() -> None:
    image = Image.new("RGBA", SIZE, (0, 0, 0, 122))
    draw = ImageDraw.Draw(image)
    centered(draw, "THE INVASION TRIGGERED THE WAR", SIZE[1] // 2 - 60, font(42))
    centered(
        draw,
        "Versailles  •  Economic collapse  •  Dictatorship  •  Failed deterrence",
        SIZE[1] // 2 + 15,
        font(27),
    )
    image.save(ROOT / "overlay-outro.png")


def main() -> None:
    save_title()
    save_label(1, "Versailles and resentment")
    save_label(2, "Depression and dictatorship")
    save_label(3, "Expansion and appeasement")
    save_label(4, "Invasion of Poland - 1939")
    save_outro()


if __name__ == "__main__":
    main()
