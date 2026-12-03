# Datasheets

Local copies of the makers' documentation for the hardware in this project, links to
CAD models, and notes on what applies to our units and what we've checked on them.

## Screen: Elecrow 5-inch HDMI display, Rev3.0

**Our board.** Its back reads "5inch HDMI Display, 800X480 Pixel, XPT2046 Touch
Controller, Rev3.0" (the user's photo, 2026-12-01). No touch panel is fitted, though the
board carries the XPT2046 touch controller. It has:
- a 13×2 socket that plugs onto the Pi's header;
- a micro-USB power input;
- an HDMI input;
- a "Backlight ON/OFF" slide switch.

**File:** [`elecrow_RR050_5inch_HDMI_datasheet_V1.0.pdf`](elecrow_RR050_5inch_HDMI_datasheet_V1.0.pdf)
- Title: Elecrow "Product Specification: RR050 5 Inch 800x480 Resistive Touch Screen TFT
  Display for Raspberry Pi B+/2B/3B/4B/5". Part number RPA05010R, version V1.0, dated
  2025-01-20.
- Downloaded 2026-12-01 from
  https://www.elecrow.com/download/product/RPA05010R/RR050_5Inch_Datasheet.pdf
  (SHA-256 `eec8f2400d8b5db338d5583d954641b711b7bda763a5215761362a0b209c5a95`).
- Revisions it covers:
  - Its installation photo (PDF page 9) shows a board labelled exactly as ours, Rev3.0.
  - Its interface photo (PDF page 7) shows a later "5inch LCD Display" Rev3.3, with a
    different layout.

  So it's the right family, written for a newer revision than ours.

**CAD model:** an Onshape model of the display, from the user (2026-12-03):
https://cad.onshape.com/documents/d6d415ed9e293a18690ff4e5/w/4d804f557f2366e995f95605/e/ac07082e30c115392e7c0e2b
It's online only, with no local copy. Its contents (which revision it models, which
dimensions it has) haven't been checked here: Onshape's API refused an anonymous read
(HTTP 403), so it may need an Onshape login to open.

**What it says, and what holds on our board.** Page numbers are the PDF's (the printed
page numbers are one or two lower).

| Datasheet (page) | On our Rev3.0 board |
|---|---|
| Header pins 2 and 4: "5V, power positive (5V power input)"; pins 6, 9, 14, 20, 25: ground (p. 8) | Holds. The socket's first row is labelled "5V 5V GND", and since 2026-12-01 the screen runs from the Pi's 5 V through the header, with no supply of its own. |
| The micro-USB input and the 13×2 socket can each supply 5 V; once one is connected, the USB input "can be No Connect" (p. 8) | Holds (as above). |
| Header pin 11: "Backlight Control: control the backlight through pin 11" (p. 8). Physical pin 11 is the Pi's GPIO17. | **Doesn't work.** Driving GPIO17 high for 10 s, then low for 10 s, changed nothing (2026-12-01 20:48, the user watching). A 2021 Elecrow forum post asks the same about Rev3.1, with no answer: https://forum.elecrow.com/discussion/203/rr050-hdmi-5-inch-lcd-backlight-control |
| "Backlight Power switch: controls the backlight turned on and off to save power" (p. 8) | Present: the slide switch, top left of the back. Manual only. |
| Touch: XPT2046 on SPI (pins 19, 21, 23, 26), interrupt on pin 22 (p. 8) | Not used: no touch panel. |
| config.txt lines for Raspberry Pi OS (`hdmi_cvt 800 480 60 6 0 0`, the `ads7846` overlay, `max_usb_current=1`) (p. 10) | Not used. This Pi runs the KMS driver, so the mode is forced on the kernel command line instead. See [hardware/display_pi/README.md](../../hardware/display_pi/README.md). |
| Supply: "USB cable for 5V/1A power" (p. 7) | No current figure for the screen alone. |

**Not in the datasheet:**
- current draw;
- the backlight's polarity;
- a schematic;
- why the screen's EDID reads as all `ff` bytes.

**Other Elecrow documents that are *not* for this board:** the "5 Inch HD Display"
DIS05490T and the "5inch HD Display-B" AUS25507D are both capacitive-touch boards with
different connectors.
