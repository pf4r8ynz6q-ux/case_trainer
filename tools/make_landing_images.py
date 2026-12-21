"""Make the home-page picture (sinknuckle.org) in the sizes phones, tablets and desktops need.

Run:  python tools/make_landing_images.py      (needs Pillow 11.2 or newer for AVIF)
Reads the full-size drawing media/index.png and writes into home/public/images/:
  landing-<width>.avif / .webp   chosen by the browser from <picture> (home/public/index.html)
  index.png                      the fallback for very old browsers, 1158 pixels wide, 16 greys
The drawing is black ink on white. WebP and PNG are saved in grey (smaller files); AVIF is
saved in colour (RGB, 4:2:0), because Safari on iPhone does not show grey-only AVIF files.
"""
import sys
from pathlib import Path

try:
    from PIL import Image  # type: ignore[import-not-found]
except ImportError:
    sys.exit("Pillow is required: install it with 'python -m pip install Pillow'")

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "media" / "index.png"
OUT = ROOT / "home" / "public" / "images"
WIDTHS = (640, 960, 1280, 1737, 2153)  # 1158 CSS pixels at most on screen (see home.css)
FALLBACK_WIDTH = 1158
QUALITY = {"AVIF": 50, "WEBP": 60}


def resized(image, width):
    """The image scaled to this width, keeping its proportions."""
    if width >= image.width:
        return image
    return image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)


def main():
    """Write every size and format, and print what was made."""
    image = Image.open(SOURCE).convert("L")
    for width in WIDTHS:
        small = resized(image, width)
        for kind, quality in QUALITY.items():
            target = OUT / f"landing-{width}.{kind.lower()}"
            if kind == "AVIF":  # colour, see above
                small.convert("RGB").save(target, kind, quality=quality, subsampling="4:2:0")
            else:
                small.save(target, kind, quality=quality)
            print(f"{target.name}: {target.stat().st_size // 1024} KB")
    fallback = OUT / "index.png"
    resized(image, FALLBACK_WIDTH).quantize(16).save(fallback, optimize=True)
    print(f"{fallback.name}: {fallback.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
