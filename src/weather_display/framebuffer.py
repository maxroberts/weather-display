"""Write Pillow images to the Linux framebuffer (/dev/fb0), the Pi's screen without a desktop.

Summary:
    The screen-output half of the display: `show(image)` puts a full-screen Pillow image
    on the HDMI screen by writing raw pixels to the framebuffer device. Used by
    weather_display.__main__ for every redraw.

Details:
    - `read_info` reads the framebuffer's geometry from sysfs
      (/sys/class/graphics/fb0/{virtual_size,bits_per_pixel,stride}). It's re-read on
      every redraw, so a resolution change needs no restart.
    - `encode` turns an RGB image into the framebuffer's bytes. Two formats are
      supported, both little-endian (the Pi's byte order):
        16 bpp RGB565 (what the Pi's vc4 driver gives, seen 2026-11-30): rrrrrggg gggbbbbb
          per pixel, stored low byte first. Pillow 12+ has no 16-bit raw packer, so the
          two bytes are built as greyscale images with per-channel lookup tables and
          interleaved with Image.merge("LA"). That runs in Pillow's C code (~2 ms per
          800x480 frame on a Mac), where a Python loop would take seconds on a Pi 1.
        32 bpp: B, G, R, unused per pixel ("BGRX").
      Rows are padded to `stride` bytes when the driver pads them.
    - `show` turns the image upside down (UPSIDE_DOWN: the screen is mounted rotated
      180°, since 2026-12-03), checks its size against the framebuffer, and writes the
      whole frame from offset 0 in one write. Everything else draws the right way up;
      only the kernel's own console text (boot messages) still appears upside down.
    Runs on the Pi's system python3 with apt's Pillow (python3-pil 11.1 on Trixie), so it
    uses only the stdlib and Pillow features present in both 11.1 and the Mac's newer
    Pillow. Writing /dev/fb0 needs the `video` group (the service's user, weather-display, is a
    member).
    Tested by tests/test_framebuffer.py against a plain file and a fake sysfs folder.
"""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops

DEVICE = Path("/dev/fb0")
SYSFS = Path("/sys/class/graphics/fb0")
# The screen is mounted upside down (the user, 2026-12-03), so every frame is rotated
# 180° before it's written. Done here rather than by the display driver, which would
# depend on vc4 supporting rotation for this mode; on Pillow it's a C-level pixel copy.
UPSIDE_DOWN = True


@dataclass(frozen=True)
class FramebufferInfo:
    """Framebuffer geometry: size in pixels, bits per pixel, and bytes per row (stride)."""

    width: int
    height: int
    bits_per_pixel: int
    stride: int


def read_info(sysfs: Path = SYSFS) -> FramebufferInfo:
    """Read the framebuffer's geometry from its sysfs folder.

    `virtual_size` holds "width,height"; `bits_per_pixel` and `stride` (bytes per row)
    hold one integer each. Raises OSError if the folder or a file is missing (no
    framebuffer) and ValueError if a file doesn't parse.
    """
    width, height = (int(v) for v in (sysfs / "virtual_size").read_text().split(","))
    return FramebufferInfo(width, height, int((sysfs / "bits_per_pixel").read_text()),
                           int((sysfs / "stride").read_text()))


def to_rgb565(image: Image.Image) -> bytes:
    """Pack an image as RGB565, low byte first: 2 bytes per pixel, rows not padded.

    Low byte = green bits 2-4 (shifted to the top 3 bits) + blue's top 5 bits; high
    byte = red's top 5 bits + green's top 3 bits. Within each byte the parts occupy
    different bits, so ImageChops.add (which clips at 255) never overflows and equals OR.
    """
    r, g, b = image.convert("RGB").split()
    low = ImageChops.add(g.point(lambda v: ((v >> 2) & 0x07) << 5), b.point(lambda v: v >> 3))
    high = ImageChops.add(r.point(lambda v: v & 0xF8), g.point(lambda v: v >> 5))
    return Image.merge("LA", (low, high)).tobytes()


def encode(image: Image.Image, info: FramebufferInfo) -> bytes:
    """Return the bytes for a full frame of `image` in the framebuffer's format.

    Raises ValueError if the image size differs from the framebuffer's, or if its
    bits per pixel is not 16 or 32.
    """
    if image.size != (info.width, info.height):
        raise ValueError(f"image is {image.size}, framebuffer is {(info.width, info.height)}")
    if info.bits_per_pixel == 16:
        data = to_rgb565(image)
    elif info.bits_per_pixel == 32:
        data = image.convert("RGB").tobytes("raw", "BGRX")
    else:
        raise ValueError(f"unsupported framebuffer depth: {info.bits_per_pixel} bpp")
    row = info.width * info.bits_per_pixel // 8
    if info.stride == row:
        return data
    # The driver pads each row to `stride` bytes; pad ours to match.
    pad = bytes(info.stride - row)
    return b"".join(data[y * row:(y + 1) * row] + pad for y in range(info.height))


def show(image: Image.Image, device: Path = DEVICE, info: FramebufferInfo | None = None,
         upside_down: bool = UPSIDE_DOWN) -> None:
    """Put `image` on the screen: rotate it 180° if `upside_down`, encode it, and write it.

    `upside_down` (default UPSIDE_DOWN) matches how the screen is mounted, so callers
    draw the right way up. `info` defaults to the live geometry from sysfs. Writes from offset 0 without
    truncating (the device has a fixed size; a plain file in the tests is fine too).
    Raises ValueError (see `encode`) or OSError (device missing, or no permission).
    """
    info = info or read_info()
    if upside_down:
        image = image.transpose(Image.Transpose.ROTATE_180)
    data = encode(image, info)
    with open(device, "r+b" if Path(device).exists() else "wb") as fb:
        fb.write(data)
