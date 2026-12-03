"""Tests of the framebuffer output (weather_display.framebuffer) and one full redraw.

Details:
    No real screen is needed: a fake sysfs folder supplies the geometry and a plain file
    stands in for /dev/fb0. Checks:
      - read_info parses virtual_size, bits_per_pixel and stride;
      - RGB565 packing matches the formula (r>>3)<<11 | (g>>2)<<5 | b>>3, low byte first,
        on random pixels;
      - 32 bpp gives B, G, R, 0 per pixel;
      - rows are padded to the stride, and a wrong image size or depth is refused;
      - `show` rotates the frame 180° (the screen is mounted upside down), or not when
        told so;
      - `python -m weather_display --once --test-pattern` writes a whole 800x480 RGB565
        frame whose top-left pixel is the test pattern's white border.
    The weather screen's own tests are in tests/test_weather.py.
"""

import random
from pathlib import Path

import pytest
from PIL import Image

from weather_display import __main__ as cli
from weather_display import framebuffer as fb


def fake_sysfs(tmp_path: Path, w: int, h: int, bpp: int, stride: int) -> Path:
    """Write a fake /sys/class/graphics/fb0 folder and return its path."""
    d = tmp_path / "fb0"
    d.mkdir()
    (d / "virtual_size").write_text(f"{w},{h}\n")
    (d / "bits_per_pixel").write_text(f"{bpp}\n")
    (d / "stride").write_text(f"{stride}\n")
    return d


def test_read_info(tmp_path):
    """The three sysfs files become a FramebufferInfo."""
    info = fb.read_info(fake_sysfs(tmp_path, 1024, 768, 16, 2048))
    assert info == fb.FramebufferInfo(1024, 768, 16, 2048)


def test_rgb565_matches_formula():
    """Every random pixel packs to the RGB565 formula, little-endian."""
    random.seed(1)
    pixels = [tuple(random.randrange(256) for _ in range(3)) for _ in range(32 * 32)]
    img = Image.new("RGB", (32, 32))
    img.putdata(pixels)
    data = fb.to_rgb565(img)
    assert len(data) == 2 * len(pixels)
    for i, (r, g, b) in enumerate(pixels):
        assert int.from_bytes(data[2 * i:2 * i + 2], "little") == (r >> 3) << 11 | (g >> 2) << 5 | b >> 3


def test_32bpp_is_bgrx():
    """32 bpp frames hold B, G, R, then an unused byte."""
    info = fb.FramebufferInfo(1, 1, 32, 4)
    assert fb.encode(Image.new("RGB", (1, 1), (1, 2, 3)), info) == bytes([3, 2, 1, 0])


def test_rows_padded_to_stride():
    """With stride > width * bytes per pixel, each row ends in zero padding."""
    info = fb.FramebufferInfo(2, 2, 16, 6)
    data = fb.encode(Image.new("RGB", (2, 2), (255, 255, 255)), info)
    assert data == (b"\xff\xff" * 2 + b"\x00\x00") * 2


def test_refuses_wrong_size_or_depth():
    """A size mismatch or an unsupported depth raises ValueError."""
    with pytest.raises(ValueError):
        fb.encode(Image.new("RGB", (2, 2)), fb.FramebufferInfo(3, 2, 16, 6))
    with pytest.raises(ValueError):
        fb.encode(Image.new("RGB", (2, 2)), fb.FramebufferInfo(2, 2, 24, 6))


def test_once_writes_a_full_frame(tmp_path):
    """One redraw writes width*height*2 bytes; the top-left pixel is the white border."""
    sysfs = fake_sysfs(tmp_path, 800, 480, 16, 1600)
    device = tmp_path / "fb0.raw"
    cli.main(["--once", "--test-pattern", "--device", str(device), "--sysfs", str(sysfs)])
    data = device.read_bytes()
    assert len(data) == 800 * 480 * 2
    assert data[:2] == b"\xff\xff"


@pytest.mark.parametrize("upside_down", [True, False])
def test_show_rotates_180(tmp_path, upside_down):
    """A white top-left pixel lands at the bottom-right when the screen is upside down."""
    info = fb.FramebufferInfo(4, 3, 16, 8)
    image = Image.new("RGB", (4, 3))
    image.putpixel((0, 0), (255, 255, 255))
    device = tmp_path / "fb0.raw"
    fb.show(image, device, info, upside_down=upside_down)
    data = device.read_bytes()
    white_at = data.index(b"\xff\xff") // 2
    assert white_at == (4 * 3 - 1 if upside_down else 0)
