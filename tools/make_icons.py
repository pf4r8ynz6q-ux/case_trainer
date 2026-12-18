"""Draw the app icons (home-screen icon of the installable site) into web/static/icons/.

Run:  python tools/make_icons.py        (needs Pillow and any bold sans-serif font)
The icons are plain squares: iOS and Android round or mask them themselves.
"""
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore[import-not-found]
except ImportError:
    sys.exit("Pillow is required: install it with 'python -m pip install Pillow'")

OUT = Path(__file__).resolve().parent.parent / "web" / "static" / "icons"
SIZES = {"icon-192.png": 192, "icon-512.png": 512, "apple-touch-icon.png": 180}
TOP, BOTTOM = (47, 157, 120), (15, 107, 87)  # the logo's green, light to dark
FONTS = ("DejaVuSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "Helvetica.ttc")


def font(size):
    """A bold font at this pixel size, from whichever of FONTS the system has."""
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    sys.exit("No bold font found: install one or add its name to FONTS")


def draw(size):
    """One icon: a vertical green gradient with a white A-umlaut in the middle."""
    scale = 4  # drawn large, then reduced, for smooth edges
    big = size * scale
    image = Image.new("RGB", (big, big))
    pixels = ImageDraw.Draw(image)
    for row in range(big):
        mix = row / (big - 1)
        pixels.line([(0, row), (big, row)],
                    fill=tuple(round(a + (b - a) * mix) for a, b in zip(TOP, BOTTOM)))
    letter = font(int(big * 0.62))
    pixels.text((big / 2, big * 0.53), "\u00c4", font=letter, fill="white", anchor="mm")
    return image.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for filename, pixel_size in SIZES.items():
        draw(pixel_size).save(OUT / filename)
        print("wrote", OUT / filename)
