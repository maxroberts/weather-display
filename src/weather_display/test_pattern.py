"""Draw a test pattern for checking the screen: resolution, edges, colours and text size.

Summary:
    Stage 2's picture (documentation/PLAN.md), kept for checking a screen: `draw(size,
    now)` returns a Pillow image that weather_display.__main__ shows with --test-pattern.

Details:
    What to look for on the screen:
      - a 1-pixel white border on all four sides: if any side is missing, the picture
        is cropped (wrong resolution or overscan);
      - labelled red, green, blue and white bars: a wrong colour means the RGB565
        packing in framebuffer.py has its channels swapped;
      - the resolution as drawn and the time of the last redraw (proves the service is
        redrawing).
    Shown instead of the weather by `python3 -m weather_display --test-pattern`. Fonts
    come from weather_display.fonts (DejaVu Sans Bold on the Pi).
"""

from datetime import datetime

from PIL import Image, ImageDraw

from .fonts import font

BARS = [("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)), ("white", (255, 255, 255))]


def draw(size: tuple[int, int], now: datetime) -> Image.Image:
    """Return an RGB test-pattern image of `size` (width, height) stamped with `now`."""
    w, h = size
    img = Image.new("RGB", size, "black")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w - 1, h - 1], outline="white")
    big, small = font(h // 10, bold=True), font(h // 20, bold=True)
    d.text((w // 2, h // 8), "weather-display", font=big, fill="white", anchor="mm")
    d.text((w // 2, h // 4), f"{w} x {h}   test pattern", font=small, fill="white", anchor="mm")
    bar_w = (w - 40) // len(BARS)
    top, bottom = h * 3 // 8, h * 3 // 4
    for i, (name, colour) in enumerate(BARS):
        x0 = 20 + i * bar_w
        d.rectangle([x0, top, x0 + bar_w - 10, bottom], fill=colour)
        d.text((x0 + (bar_w - 10) // 2, bottom + h // 20), name, font=small, fill=colour, anchor="mm")
    d.text((w // 2, h * 15 // 16), f"drawn {now:%Y-%m-%d %-I:%M %p}", font=small, fill="white", anchor="mm")
    return img
