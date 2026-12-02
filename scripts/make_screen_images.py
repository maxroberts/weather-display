"""Make the corner pictures for the weather screen from the originals in assets/ (run on the Mac).

Summary:
    `uv run python scripts/make_screen_images.py` turns assets/robots.png and
    assets/40s.png (cut-outs on a transparent background) into the small pictures in
    src/weather_display/images/, which weather_display.weather draws side by side in the
    screen's bottom-right corner (its LEFT_PICTURES and RIGHT_PICTURES). Rerun it after
    changing an original or HEIGHT.

Details:
    For each original (RGBA): crop to its visible part (the bounding box of non-zero
    alpha), scale it to HEIGHT pixels high (the size for the 800x480 screen) and save it
    as RGBA, keeping the transparency. The screen has a light and a dark mode, so the
    Pi composites each picture onto the mode's background (weather.corner_image, cached,
    so a redraw still only pastes). The files stay small (the Pi's Wi-Fi stalls on big
    transfers).
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
NAMES = ["robots.png", "40s.png"]  # same name in assets/ and src/weather_display/images/
HEIGHT = 110  # pixels on the 480-high screen; weather.PICTURE_H must match


def cropped(src: Image.Image) -> Image.Image:
    """Return `src` as RGBA, cropped to its non-transparent part."""
    rgba = src.convert("RGBA")
    return rgba.crop(rgba.getchannel("A").getbbox())


def main() -> None:
    """Write each processed, scaled picture to src/weather_display/images/."""
    out_dir = ROOT / "src/weather_display/images"
    out_dir.mkdir(exist_ok=True)
    for name in NAMES:
        img = cropped(Image.open(ROOT / "assets" / name))
        img = img.resize((round(img.width * HEIGHT / img.height), HEIGHT), Image.Resampling.LANCZOS)
        img.save(out_dir / name, optimize=True)
        print(f"{name}: {img.size[0]}x{img.size[1]}, {(out_dir / name).stat().st_size} bytes")


if __name__ == "__main__":
    main()
