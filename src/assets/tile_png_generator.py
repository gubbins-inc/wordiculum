from __future__ import annotations

import argparse
import random
import string
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "tiles"
FONT_DIR = ROOT / "font"

CANVAS_SIZE = 512
TILE_SIZE = 360
CORNER_RADIUS = 40

TILE_TYPES = [
    {"name": "normal", "fill": "#4caf50", "shadow": "#2e7d32", "text": "#ffffff", "prob": 0.6},
    {"name": "big", "fill": "#ff9800", "shadow": "#e65100", "text": "#ffffff", "prob": 0.2},
    {"name": "dead", "fill": "#424242", "shadow": "#212121", "text": "#757575", "prob": 0.1},
    {"name": "dying", "fill": "#f44336", "shadow": "#b71c1c", "text": "#ffffff", "prob": 0.1},
]


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size=size)


LETTER_FONT = load_font("Fortzilla-Regular.ttf", 220)
POINTS_FONT = load_font("Oxanium-ExtraBold.ttf", 62)
RIP_FONT = load_font("Oxanium-SemiBold.ttf", 42)


def choose_tile_type() -> dict[str, str | float]:
    return random.choices(TILE_TYPES, weights=[tile["prob"] for tile in TILE_TYPES], k=1)[0]


def draw_text_centered(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font, fill):
    bbox = draw.textbbox((0, 0), text, font=font)
    width = bbox[2] - bbox[0]
    height = bbox[3] - bbox[1]
    draw.text((xy[0] - width / 2, xy[1] - height / 2), text, font=font, fill=fill)


def build_tile(letter: str, tile_type: dict[str, str | float], points: int, rotation: float) -> Image.Image:
    tile_layer = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile_layer)

    x0 = (CANVAS_SIZE - TILE_SIZE) // 2
    y0 = (CANVAS_SIZE - TILE_SIZE) // 2
    x1 = x0 + TILE_SIZE
    y1 = y0 + TILE_SIZE

    shadow_layer = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow_layer)
    shadow_draw.rounded_rectangle(
        (x0 + 10, y0 + 16, x1 + 10, y1 + 16),
        radius=CORNER_RADIUS,
        fill=tile_type["shadow"],
    )
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(18))

    draw.rounded_rectangle((x0, y0, x1, y1), radius=CORNER_RADIUS, fill=tile_type["fill"])
    draw.rounded_rectangle((x0, y0, x1, y1), radius=CORNER_RADIUS, outline=(255, 255, 255, 50), width=5)

    letter_y = CANVAS_SIZE // 2
    if tile_type["name"] in {"dead", "dying"}:
        letter_y -= 30
    draw_text_centered(draw, (CANVAS_SIZE // 2, letter_y), letter, LETTER_FONT, tile_type["text"])

    if tile_type["name"] in {"dead", "dying"}:
        rip_fill = "#000000" if tile_type["name"] == "dying" else "#b71c1c"
        draw_text_centered(draw, (CANVAS_SIZE // 2, y0 + int(TILE_SIZE * 0.78)), "R.I.P", RIP_FONT, rip_fill)

    if tile_type["name"] != "dead":
        points_text = str(points)
        bbox = draw.textbbox((0, 0), points_text, font=POINTS_FONT)
        px = x1 - 35 - (bbox[2] - bbox[0])
        py = y0 + 24
        draw.text((px, py), points_text, font=POINTS_FONT, fill=(255, 255, 255, 180))

    combined = Image.alpha_composite(shadow_layer, tile_layer)
    rotated = combined.rotate(rotation, resample=Image.Resampling.BICUBIC, expand=False)

    if tile_type["name"] == "dying":
        glow = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow)
        glow_draw.rounded_rectangle((x0, y0, x1, y1), radius=CORNER_RADIUS, outline=(255, 0, 0, 120), width=12)
        glow = glow.filter(ImageFilter.GaussianBlur(18))
        rotated = Image.alpha_composite(glow, rotated)

    return rotated


def generate_tiles(count: int, seed: int | None = None) -> list[Path]:
    if seed is not None:
        random.seed(seed)

    OUTPUT_DIR.mkdir(exist_ok=True)
    created: list[Path] = []

    for index in range(1, count + 1):
        tile_type = choose_tile_type()
        letter = random.choice(string.ascii_uppercase)
        points = random.randint(1, 10)
        rotation = random.uniform(-12, 12)

        image = build_tile(letter, tile_type, points, rotation)
        filename = f"tile_{index:03d}_{letter}_{tile_type['name']}.png"
        output_path = OUTPUT_DIR / filename
        image.save(output_path)
        created.append(output_path)

    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate random Wordiculum-style tile PNGs.")
    parser.add_argument("--count", type=int, default=50, help="Number of tile PNGs to generate.")
    parser.add_argument("--seed", type=int, default=None, help="Optional random seed for repeatable output.")
    args = parser.parse_args()

    created = generate_tiles(count=args.count, seed=args.seed)
    print(f"Created {len(created)} PNG files in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
