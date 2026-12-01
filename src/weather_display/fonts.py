"""Load the screen's fonts: DejaVu Sans on the Pi, Pillow's built-in font elsewhere.

Summary:
    Shared by the pictures (weather, test_pattern): `font(size, bold)` returns a font of
    `size` pixels.

Details:
    DejaVu Sans comes from the apt package fonts-dejavu-core, which provision.sh installs
    on the Pi. Where it's missing (the Mac, the tests), Pillow's built-in scalable font
    stands in, so drawing still works but looks different from the Pi. Fonts are cached,
    since loading a TrueType font costs time on a Pi 1 and each redraw reuses them.
"""

from functools import cache
from pathlib import Path

from PIL import ImageFont

DIR = Path("/usr/share/fonts/truetype/dejavu")


@cache
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """DejaVu Sans (Bold if `bold`) at `size` pixels if installed, else Pillow's default font."""
    path = DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)
