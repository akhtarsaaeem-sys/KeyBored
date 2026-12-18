"""Generate the KeyBored icon and UI arrow asset. Run when the artwork changes."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "keybored" / "assets"
SIZE = 1024


def rounded_gradient(size: int, radius: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    gradient = Image.new("RGB", (size, size))
    pixels = gradient.load()
    for y in range(size):
        t = y / max(1, size - 1)
        color = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(size):
            pixels[x, y] = color
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    image.paste(gradient, (0, 0), mask)
    return image


def make_icon() -> Image.Image:
    image = rounded_gradient(SIZE, 226, (35, 36, 34), (15, 16, 15))
    draw = ImageDraw.Draw(image)

    # Fine inner edge highlight.
    draw.rounded_rectangle((60, 60, SIZE - 61, SIZE - 61), radius=180, outline=(255, 255, 255, 22), width=6)

    key = 184
    gap = 44
    start = (SIZE - (key * 3 + gap * 2)) // 2
    colors = [
        [(246, 245, 241)] * 3,
        [(246, 245, 241), (198, 243, 107), (246, 245, 241)],
        [(246, 245, 241)] * 3,
    ]
    for row in range(3):
        for col in range(3):
            x = start + col * (key + gap)
            y = start + row * (key + gap)
            draw.rounded_rectangle(
                (x, y + 10, x + key, y + key + 10),
                radius=46,
                fill=(0, 0, 0, 60),
            )
            draw.rounded_rectangle(
                (x, y, x + key, y + key),
                radius=46,
                fill=colors[row][col] + (255,),
            )
    return image


def make_chevron() -> Image.Image:
    image = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.line([(30, 46), (64, 80), (98, 46)], fill=(92, 91, 87, 255), width=13, joint="curve")
    return image


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    icon = make_icon()
    icon.save(ASSETS / "keybored.png")
    icon.resize((256, 256), Image.Resampling.LANCZOS).save(
        ASSETS / "keybored.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    make_chevron().resize((32, 32), Image.Resampling.LANCZOS).save(ASSETS / "chevron-down.png")
    print("Icon assets written to", ASSETS)


if __name__ == "__main__":
    main()
