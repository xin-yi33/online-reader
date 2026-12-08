"""生成图标：assets/launcher.ico（多尺寸 ICO）与 assets/launcher.png（预览）。"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

PAPER = (247, 243, 232)
INK = (43, 43, 43)
ACCENT = (176, 74, 46)
BIND = (120, 104, 84)

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\Deng.ttf",
]


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        path = Path(candidate)
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default(size)


def rounded(size: int, radius: int, fill) -> Image.Image:
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=fill)
    return layer


def draw_book(draw: ImageDraw.ImageDraw, size: int) -> None:
    # 书本主体
    left, top, right, bottom = size * 0.24, size * 0.20, size * 0.76, size * 0.80
    draw.rounded_rectangle((left, top, right, bottom), radius=size * 0.05, fill=(255, 252, 245), outline=INK, width=max(3, size // 48))
    # 书脊
    draw.rounded_rectangle(
        (left, top, left + size * 0.11, bottom),
        radius=size * 0.03,
        fill=ACCENT,
    )
    # 页内横线
    line_left = left + size * 0.18
    line_right = right - size * 0.09
    for index, ratio in enumerate((0.33, 0.44, 0.55, 0.66)):
        y = size * ratio
        width = line_right if index < 3 else line_right - size * 0.12
        draw.line((line_left, y, width, y), fill=BIND, width=max(2, size // 64))


def build(size: int) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(rounded(size, int(size * 0.22), PAPER))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (2, 2, size - 3, size - 3),
        radius=int(size * 0.22),
        outline=(206, 194, 172),
        width=max(2, size // 64),
    )
    draw_book(draw, size)
    font = load_font(int(size * 0.16))
    text = "读"
    box = draw.textbbox((0, 0), text, font=font)
    draw.text(
        ((size - (box[2] - box[0])) / 2 - box[0], size * 0.815 - box[1]),
        text,
        font=font,
        fill=ACCENT,
    )
    return canvas


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [build(size) for size in sizes]
    ico = ASSETS / "launcher.ico"
    images[-1].save(ico, format="ICO", sizes=[(size, size) for size in sizes])
    preview = ASSETS / "launcher.png"
    images[-1].save(preview, format="PNG")
    print(f"icon  → {ico} ({ico.stat().st_size} bytes)")
    print(f"png   → {preview} ({preview.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
