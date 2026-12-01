"""Make the corner pictures for the weather screen from the originals in assets/ (run on the Mac).

Summary:
    `uv run python scripts/make_screen_images.py` turns assets/robots.png and
    assets/40s.png (cut-outs on a transparent background) into the small black-background
    pictures in src/weather_display/images/, which weather_display.weather draws side by
    side in the screen's bottom-right corner (its LEFT_PICTURES and RIGHT_PICTURES).
    Rerun it after changing an original or HEIGHT.

Details:
    For each original (RGBA): crop to its visible part (the bounding box of non-zero
    alpha), composite it onto black (the screen's background), scale it to HEIGHT pixels
    high (the size for the 800x480 screen) and save it as RGB. Drawn on black, the result
    needs no transparency, so the Pi's work per redraw is a paste. The files stay small
    (the Pi's Wi-Fi stalls on big transfers).
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
NAMES = ["robots.png", "40s.png"]  # same name in assets/ and src/weather_display/images/
HEIGHT = 110  # pixels on the 480-high screen; weather.PICTURE_H must match


def on_black(src: Image.Image) -> Image.Image:
    """Return `src` cropped to its non-transparent part and composited onto black, as RGB."""
    rgba = src.convert("RGBA")
    rgba = rgba.crop(rgba.getchannel("A").getbbox())
    black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
    return Image.alpha_composite(black, rgba).convert("RGB")


def main() -> None:
    """Write each processed, scaled picture to src/weather_display/images/."""
    out_dir = ROOT / "src/weather_display/images"
    out_dir.mkdir(exist_ok=True)
    for name in NAMES:
        img = on_black(Image.open(ROOT / "assets" / name))
        img = img.resize((round(img.width * HEIGHT / img.height), HEIGHT), Image.Resampling.LANCZOS)
        img.save(out_dir / name, optimize=True)
        print(f"{name}: {img.size[0]}x{img.size[1]}, {(out_dir / name).stat().st_size} bytes")


if __name__ == "__main__":
    main()
