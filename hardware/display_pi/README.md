# Display Pi: deployable configuration

The Raspberry Pi 1 Model B+ with the 5-inch HDMI screen (hostname `rpi-weather-display`, reached
from the Mac through the `~/.ssh/config` alias `rpi-weather-display`, 192.168.0.158, user `max`). This folder is the source of truth for its
setup: a freshly flashed card plus `scripts/deploy_display_pi.sh` should reproduce it.
Don't edit config on the Pi directly. Edit it here and redeploy.

It follows the user's roboscope repo (`hardware/camera_pi`, a Pi Zero W with the same
chip and OS): key-only SSH, OS upgrades through a single passwordless sudo command,
and an upgrade-age reminder at login. Unlike roboscope, the upgrade also runs by itself
every night at midnight (the user's choice, 2026-11-30). It leaves out what only the telescope
needed (USB gadget link, maintenance yielding, Bluetooth; the B+ has no Bluetooth).

## Contents

| Path | What it is |
|---|---|
| `provision.sh` | Runs on the Pi as root. Installs `unattended-upgrades`, copies `rootfs/` over `/`, writes the sudoers rule, trims services and drivers (below), validates and reloads sshd, and moves any Imager Wi-Fi config out of netplan. Then the screen: installs `python3-pil` and `fonts-dejavu-core`, adds kernel command-line options (800x480, no cursor, no blanking, quiet), masks the console login on the screen, installs the code to `/opt/weather-display` and (re)starts the display service. Prints `REBOOT NEEDED` when needed. Idempotent. `--base-only` skips the screen part. |
| `rootfs/etc/ssh/sshd_config.d/10-weather-display-keyonly.conf` | Key-only SSH, no root login (overrides the Imager's `50-cloud-init.conf`). |
| `rootfs/etc/apt/apt.conf.d/20auto-upgrades` | apt's own automatic update and upgrade **off**: they run at random times, and on one 700 MHz core a run stalls the display for minutes. The nightly timer below runs the upgrade at midnight instead. |
| `rootfs/etc/apt/apt.conf.d/52weather-display-unattended-upgrades` | The upgrade's policy: the Raspbian and Raspberry Pi origins (the stock config matches only Debian, which 32-bit Pi OS doesn't use). No automatic reboot. |
| `rootfs/usr/local/sbin/weather-display-os-upgrade` | The OS upgrade (`run`: `apt-get update` + `unattended-upgrade` at low priority, one at a time; log `/var/log/weather-display-os-upgrade.log`; touches the stamp `/var/lib/weather-display/last-os-upgrade` only on success, which needs every package index downloaded: `apt-get update --error-on=any`, since plain `apt-get update` exits 0 with no network). `provision.sh` adds `/etc/sudoers.d/weather-display-os-upgrade`, so `max` can run this one command as root with no password. |
| `rootfs/etc/systemd/system/weather-display-os-upgrade.timer`, `.service` | Runs `weather-display-os-upgrade run` every night at midnight (Pi local time, America/Los_Angeles). No catch-up at boot if the Pi was off. Never reboots. Enabled by `provision.sh`. |
| `rootfs/etc/update-motd.d/95-weather-display-upgrade-age`, `rootfs/usr/local/lib/weather-display/upgrade-age.py` | Prints "N days since the last OS upgrade" at each SSH login. It's a WARNING past 3 days (several nightly runs missed), or when no upgrade is recorded. The screen's STATUS panel shows the same days, and "reboot needed" when apt asks for one. |
| `rootfs/etc/rpi/swap.conf.d/90-weather-display.conf` | Swap to zram only, no swap file (faster boot, fewer SD writes). |
| `rootfs/etc/modprobe.d/90-weather-display-blacklist.conf` | Camera, video-codec and firmware-audio drivers not loaded (`bcm2835_v4l2`, `bcm2835_isp`, `bcm2835_codec`, `snd_bcm2835`). The other `snd_*` modules stay: the `vc4` display driver depends on them. |
| `rootfs/etc/systemd/system/weather-display.service` | The display: `python3 -m weather_display` as `max` (video group) from `/opt/weather-display`, restarted on failure. Logs: `journalctl -u weather-display`. |
| `rootfs/etc/cloud/cloud-init.disabled` | cloud-init off after provisioning. A fresh card doesn't have this file, so the Imager's first-boot setup still runs. |

## Trimmed for a Pi 1

One 700 MHz core, so everything that starts competes with the display. `provision.sh`
(step 3) turns off what a display-only Pi doesn't need:
- **Masked units** (never started, even on demand; undo with `sudo systemctl unmask
  <unit>`), each with its reason in `provision.sh`'s `MASK` list:
  - avahi-daemon (mDNS): ~5% CPU at idle on this LAN. **So `rpi-weather-display.local`
    no longer resolves;** the Mac uses the IP through its ssh alias. A DHCP reservation
    for the Pi on the router keeps that IP fixed.
  - bluetooth, udisks2, unattended-upgrades (the shutdown hook only), the apt-daily,
    apt-daily-upgrade and man-db timers, rpi-eeprom-update, sshswitch, e2scrub,
    alsa-restore and alsa-state.
- The user unit `mpris-proxy` (Bluetooth media) is masked for all users.
- man-db no longer rebuilds its index after each apt run.
- `config.txt`: `dtparam=audio=off`, `camera_auto_detect=0`, `display_auto_detect=0`.

Effect, measured 2026-11-30:

| | Before | After |
|---|---|---|
| Boot (`systemd-analyze`) | 1:49 | 1:40 |
| RAM used (`free -m`) | 112 MB | 88 MB |
| Idle CPU | avahi-daemon ~5% | 99% idle |

What's left of the boot: the kernel (~19 s), the SD card's root partition appearing
(~21 s), and NetworkManager (~36 s). About 13 s of NetworkManager's start is a `netplan
generate` run it triggers; netplan can't be removed, since `network-manager` depends on
it. Untried options for more: a faster SD card, dropping the initramfs
(`auto_initramfs=0`; only ~0.5 s once the kernel runs, but the firmware also has to load
14 MB from the card), or a mild overclock. Each one risks a Pi that doesn't boot, for
seconds on a display that rarely reboots.

## Building from scratch
1. Flash the card with Raspberry Pi Imager, using the settings in
   [documentation/os_and_display_approach.md](../../documentation/os_and_display_approach.md#imager-settings).
   Use an A1 or A2 card (see "SD card" below).
2. Boot it (first boot takes ~11 min: it grows the filesystem). On the Mac:
   `ssh-keygen -R <ip>` and `ssh-keygen -R rpi-weather-display` (a new card has a new
   host key), check the `Host rpi-weather-display` entry in `~/.ssh/config`, then
   `ssh rpi-weather-display true` and accept the key. If that asks for a password, the
   Imager didn't install the public key: `ssh-copy-id -i ~/.ssh/id_ed25519.pub
   rpi-weather-display`.
3. From the repo root, `scripts/deploy_display_pi.sh --base-only` (asks for the Pi's
   sudo password, or pipe it from the Keychain: see `.claude/CLAUDE.md`), then reboot and
   check Wi-Fi.
4. `scripts/deploy_display_pi.sh` for the screen, then reboot.
5. Run `scripts/upgrade_pi.sh` for the first OS upgrade, which records the stamp (or
   wait for the midnight run).

## SD card
The first card, an old Kingston 8 GB Class 10 with no A rating, failed on 2026-11-30.
`ldconfig` aborted every time (rc 134), leaving `libc-bin` half-configured, and the Pi
then dropped off the network and didn't come back after a power cycle. On a fresh card
the same packages install cleanly, so the old card is the likely cause (most likely
damaged files; not proven, as the old card wasn't examined).

Current card: Kingston Canvas Select Plus 32 GB (A1, U1, V10; reports `SD32G`, made
11/2019). Measured on the Pi 2026-11-30 with `dd` and direct I/O on a scratch file:

| Test | Result |
|---|---|
| Sequential read | 21.7 MB/s (the Pi 1's slot limit is ~20 MB/s) |
| Sequential write | 14.6 MB/s |
| 4k reads | ~840/s (~1.2 ms each) |
| 4k synced writes | ~107/s (~9 ms each) |

Boot time is the same as on the old card (~1:40), so it's limited by the CPU, not the card.

## Not done yet
- **The Wi-Fi link is erratic: the Pi's sending side (seen 2026-11-30; cause narrowed,
  not fixed).** The dongle is an Edimax EW-7811Un (RTL8188CUS, USB ID `7392:7811`,
  driver `rtl8192cu`). Findings from the evening of 2026-11-30:
  - The problem is the Pi's own radio link, not the network: the Pi's pings to the
    router varied between ~30 ms and ~1 s average from run to run, with stalls of 2–3 s
    and a few % loss. The Mac (wired) reaches the router and dax-mini in under 2 ms.
    Most of the LAN's other wireless clients averaged 15–45 ms at the same time.
  - Big packets fail: pings from the Pi to the router lost 3% at 56 and 500 bytes, 53%
    at 1000, and 90% at 1200, with round trips up to 15 s (a deep, slowly draining
    send queue). Bulk sends from the Pi stall: 200 KB to the Mac took ~50 s or hung
    long enough for SSH to time out. Sends to the Pi do better (200 KB in 13 s).
  - Not the cause: signal (−44 dBm, channel 3), under-voltage (`throttled=0x0`), CPU
    (load ~0.7 during stalls), periodic events (the stalls come at random times).
    No disconnects in the kernel log, and no send errors in the interface counters.
  - The newer driver `rtl8xxxu` is in this kernel but doesn't claim `7392:7811`: the
    RTL8188CUS IDs are behind `CONFIG_RTL8XXXU_UNTESTED`, which is off. So it can't be
    tried without a custom kernel. It does claim `7392:b811`, the EW-7811Un **V2**
    (RTL8188EUS).
  - This kernel has no mac80211 debugfs and `iw` isn't installed, so retry counts, the
    send rate and the actual power-save state can't be read. NetworkManager's
    power-save setting is at its default (no override).
  - Effect on the display: small queries mostly get through; one fetch failed ("No
    route to host", 18:04) between 13:34 and 19:55. Deploys of small files work.
  - Next steps, most to least reliable: an Ethernet cable (the B+ has a port); a
    different dongle that mainline handles well (e.g. the EW-7811Un V2); moving the
    dongle away from the Pi on a USB extension, to test for local interference.
- The kernel re-reads the screen's invalid EDID every 10 s (two log lines each time;
  507 lines in 1.5 h). Possibly stopped by forcing the connector on (`D` on the
  `video=` option); not tried.
- The 32-bit upgrade policy (copied from roboscope's Zero) is only half tested: the
  first upgrades (old card, and the new card on 2026-11-30) had nothing to install, so
  it hasn't yet been seen to pick up a Raspbian package.
- Ethernet is untested: `provision.sh` moved the Imager's eth0 netplan profile to
  `/root/netplan-backup` without converting it, so a cable relies on NetworkManager's
  automatic wired connection. A cable would also work around the Wi-Fi problem above.
- NetworkManager still takes ~36 s of the boot (see "Trimmed for a Pi 1").

## Current state (2026-11-30)
- New card (see "SD card"), rebuilt in checked steps: base deploy then reboot (Wi-Fi,
  no failed units, no under-voltage); Pillow + fonts (`ldconfig` and `dpkg --audit`
  clean); full deploy then reboot. Key-only SSH confirmed (`sshd -T`); sudo from the
  Keychain item `weather-display-pi-sudo`.
- Screen: framebuffer at 800x480, 16 bpp, stride 1600 after the `video=` option. The
  display service shows the weather (stage 3): one redraw takes ~1.3 s (InfluxDB fetch
  0.83 s, draw 0.26 s, encode 0.23 s), plus 3 s of imports at service start. Boot 1:38.
- InfluxDB login: `/etc/weather-display/env` (root, mode 600), installed from the repo's
  `.env` by the deploy.
- On Wi-Fi through a USB dongle (wlan0), from the NetworkManager keyfile
  `wifi-<SSID>.nmconnection`, at the fixed address 192.168.0.158 (set by `provision.sh`
  since 2026-12-01, so a dongle swap doesn't move the Pi; gateway and DNS 192.168.0.1).
  The router doesn't know it's taken: reserve it there to be safe. Since 2026-12-01 a
  Broadcom BCM43143 dongle (`brcmfmac`), under test; an Ethernet cable is also plugged
  in for debugging (192.168.0.182 by DHCP), and while it is, the Pi sends its traffic
  over the cable. If the screen is powered from a Pi USB port, the dongle
  shares the B+'s USB current limit with it; no power warnings seen so far.
- OS upgrade: run on the new card 2026-11-30 (passwordless sudo rule works; both
  Raspberry Pi origins allowed; nothing to upgrade; the stamp is set). Nightly timer
  enabled (next run 2026-12-01 00:00 PST); its service was started once by hand and
  succeeded. Not yet seen to fire at midnight.
- Raspbian 13 (Trixie), kernel 6.18.60+rpt-rpi-v6, 426 MB RAM visible.
- Screen: ELECROW 5-inch HDMI, 800x480 native. Its EDID reads as all `ff` bytes
  (invalid checksum in the kernel log), so 800x480 is forced on the kernel command line
  (`video=HDMI-A-1:800x480M@60`, CVT timings); `/dev/fb0` is `vc4drmfb`.
- Trimmed (see "Trimmed for a Pi 1").
