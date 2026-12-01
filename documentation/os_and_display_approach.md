# OS choice and display approach for the Pi 1 Model B+

Decision record, 2026-11-30. It covers which OS to put on the Pi 1 Model B+ and its
5-inch HDMI screen, and why the display is bespoke rather than a Grafana dashboard.

## Recommendation

**Raspberry Pi OS Lite (32-bit), Trixie**, written with Raspberry Pi Imager. Don't
install a desktop or a web browser. Don't run Grafana on the Pi. Draw the screen with
our own Python program writing to the framebuffer.

## Why this OS

- **The Pi 1 B+ can only run a 32-bit OS.** Its BCM2835 chip "contains a single-core
  ARM1176JZF-S processor" [1], an ARMv6 core *(the ARMv6 part comes from ARM's naming,
  not from [1])*. Raspberry Pi says the 32-bit OS "is designed for older Raspberry Pi
  models that have 32-bit processors, like the original Raspberry Pi, Raspberry Pi 2,
  and Raspberry Pi Zero", and the 64-bit one is for "Raspberry Pi 3, 4, and 5" [2].
- **Lite, not Desktop.** Raspberry Pi suggests Lite for "headless servers, embedded
  systems, or older Raspberry Pi models, such as the original Raspberry Pi" [2]. A
  desktop would use memory and CPU that the display needs. The display draws straight
  to the screen's framebuffer instead (see below).
- **Trixie works on this chip: we've seen it.** The BCM2835 is also the chip in the
  Pi Zero W [1]. Your roboscope camera Pi is a Zero W that runs Pi OS Lite 32-bit
  Trixie, set up the same way as this repo (key-only SSH, manual upgrades; this repo
  later added a nightly run) [3].
  The deploy and upgrade scripts here are adapted from it.
- **Alternative considered: DietPi.** It's smaller, but it would mean a second set of
  tooling next to roboscope's, for little gain over the setup roboscope already proved
  works.

## Why not Grafana, and how the bespoke display works

- **No Grafana server on the Pi.** Grafana stopped publishing new 32-bit ARM builds in
  September 2023: "Due to an ARM-specific bug in the Go compiler, we will temporarily
  cease distributing any new 32-bit ARM versions of Grafana or Grafana Enterprise until
  further notice" [4]. That page shows no update saying the builds resumed (read
  2026-11-30). In any case, a Grafana server is too heavy for 512 MB and one core.
- **No browser in kiosk mode on the Pi.** Users report that Chromium's 32-bit build
  crashes with "illegal instruction" on ARMv6, and the same is reported for Firefox ESR
  [5, 6]. These are forum and bug-tracker reports, not official statements. Even where
  a browser does start, a Grafana dashboard's JavaScript would be very slow on this CPU.
- **Decision: bespoke (user's choice, 2026-11-30).** The Pi queries InfluxDB's HTTP API
  itself and draws the readings with Pillow. This needs no Grafana anywhere, leaves
  nothing to break between the Pi and the data, and the layout is designed for the
  5-inch screen.
  - **Option not taken:** Grafana on another LAN machine, with its image renderer, and
    the Pi showing the rendered PNGs. Grafana could still do that, but only off the Pi.
    It would mean a second server to keep running.
- **How it draws without a desktop.** Lite still has the kernel's display driver. On
  the HDMI screen that is the text console, whose pixels are the framebuffer device
  `/dev/fb0`. The program draws a frame with Pillow, converts it to the framebuffer's
  pixel format (read from `/sys/class/graphics/fb0/`), and writes the bytes to
  `/dev/fb0`. Two kernel command-line options hide the console's cursor and stop it
  blanking the screen. A systemd service redraws every minute. *(Standard Linux
  framebuffer behaviour, not checked against a source; stage 2 tests it on the Pi.)*
- **Python on the Pi comes from apt, not uv.** On roboscope's Zero the camera code runs
  on the system `python3` with apt packages, because ARMv6 wheels would have to be
  compiled on the Pi [3]. Here that means `python3-pil` from apt. uv stays the tool on
  the Mac.

## Imager settings

1. **Device:** Raspberry Pi 1 (or "No filtering"). **OS:** Raspberry Pi OS (other) →
   Raspberry Pi OS Lite (32-bit).
2. **Hostname:** `rpi-weather-display` (what was used). **User:** `max`. **Locale and time zone:** yours.
3. **SSH:** on, public-key only, with the Mac's `~/.ssh/id_ed25519.pub`.
4. **Network:** Ethernet, or a USB Wi-Fi dongle with the Wi-Fi details in the Imager
   (what was used). The B+ has no Wi-Fi of its own *(not checked against a source)*.
   `provision.sh` moves the Imager's Wi-Fi config out of netplan.
5. Boot it with the HDMI screen attached. Then, from the Mac, run
   add a `Host rpi-weather-display` entry to `~/.ssh/config` and run
   `ssh rpi-weather-display true` once to accept the host key.

## References

1. Raspberry Pi documentation, "Processors → BCM2835":
   https://www.raspberrypi.com/documentation/computers/processors.html. Quotes checked
   verbatim on 2026-11-30 in the page's source:
   https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/computers/processors/bcm2835.adoc
2. Raspberry Pi documentation, "Raspberry Pi OS" (introduction):
   https://www.raspberrypi.com/documentation/computers/os.html. Quotes checked verbatim
   on 2026-11-30 in the page's source:
   https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/computers/os/rpi-os-introduction.adoc
3. roboscope repo (local copy):
   `/Volumes/BackUp_T7/Dropbox/Telescope/roboscope/hardware/camera_pi/README.md` and
   `hardware/camera_pi/provision.sh` (Pi Zero W, Pi OS Lite 32-bit Trixie; Python
   packages from apt, not pip/uv). Also on GitHub: https://github.com/maxroberts/roboscope
4. Grafana Labs blog, "Grafana and Grafana Enterprise updates for ARMv6 and ARMv7 will
   be temporarily paused" (2023-09-29):
   https://grafana.com/blog/2023/09/29/grafana-and-grafana-enterprise-updates-for-armv6-and-armv7-will-be-temporarily-paused/
   Quote checked on 2026-11-30.
5. DietPi forum, "Armv6 bookworm software test matrix question" (Chromium "illegal
   instruction" on ARMv6): https://dietpi.com/forum/t/armv6-bookworm-software-test-matrix-question/16380
   *(found by search on 2026-11-30; not read in full)*
6. Mozilla Bugzilla 1814637, "[armv6] Firefox ESR is not running - Raspberry PI B and
   Raspberry Pi Zero": https://bugzilla.mozilla.org/show_bug.cgi?id=1814637
   *(found by search on 2026-11-30; not read in full)*
