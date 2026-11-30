# Display Pi: deployable configuration

The Raspberry Pi 1 Model B+ with the 5-inch HDMI screen (hostname `rpi-weather-display`, reached
from the Mac through the `~/.ssh/config` alias `rpi-weather-display`, 192.168.0.158, user `max`). This folder is the source of truth for its
setup: a freshly flashed card plus `scripts/deploy_display_pi.sh` should reproduce it.
Don't edit config on the Pi directly. Edit it here and redeploy.

It follows the user's roboscope repo (`hardware/camera_pi`, a Pi Zero W with the same
chip and OS): key-only SSH, manual OS upgrades through a single passwordless sudo
command, and an upgrade-age reminder at login. It leaves out what only the telescope
needed (USB gadget link, maintenance yielding, Bluetooth; the B+ has no Bluetooth).

## Contents

| Path | What it is |
|---|---|
| `provision.sh` | Runs on the Pi as root. Installs `unattended-upgrades`, copies `rootfs/` over `/`, writes the sudoers rule, validates and reloads sshd, moves any Imager Wi-Fi config out of netplan, and prints `REBOOT NEEDED` when needed. Idempotent. |
| `rootfs/etc/ssh/sshd_config.d/10-weather-display-keyonly.conf` | Key-only SSH, no root login (overrides the Imager's `50-cloud-init.conf`). |
| `rootfs/etc/apt/apt.conf.d/20auto-upgrades` | Automatic apt update and upgrade **off**. On one 700 MHz core an unattended run would stall the display for many minutes. Upgrade with `scripts/upgrade_pi.sh`. |
| `rootfs/etc/apt/apt.conf.d/52weather-display-unattended-upgrades` | The upgrade's policy: the Raspbian and Raspberry Pi origins (the stock config matches only Debian, which 32-bit Pi OS doesn't use). No automatic reboot. |
| `rootfs/usr/local/sbin/weather-display-os-upgrade` | The OS upgrade (`run`: `apt-get update` + `unattended-upgrade` at low priority, one at a time; log `/var/log/weather-display-os-upgrade.log`; touches the stamp `/var/lib/weather-display/last-os-upgrade` on success). `provision.sh` adds `/etc/sudoers.d/weather-display-os-upgrade`, so `max` can run this one command as root with no password. |
| `rootfs/etc/update-motd.d/95-weather-display-upgrade-age`, `rootfs/usr/local/lib/weather-display/upgrade-age.py` | Prints "N days since the last OS upgrade" at each SSH login. It's a WARNING past 30 days, or when no upgrade is recorded. |
| `rootfs/etc/rpi/swap.conf.d/90-weather-display.conf` | Swap to zram only, no swap file (faster boot, fewer SD writes). |
| `rootfs/etc/cloud/cloud-init.disabled` | cloud-init off after provisioning. A fresh card doesn't have this file, so the Imager's first-boot setup still runs. |

## Building from scratch
1. Flash the card with Raspberry Pi Imager, using the settings in
   [documentation/os_and_display_approach.md](../../documentation/os_and_display_approach.md#imager-settings).
2. Boot it. Add a `Host rpi-weather-display` entry (its IP, `User max`) to the Mac's
   `~/.ssh/config`, then run `ssh rpi-weather-display true` once to accept the host key.
3. From the repo root, run `scripts/deploy_display_pi.sh`. It asks for the Pi's sudo
   password.
4. Reboot if it prints `REBOOT NEEDED`.
5. Run `scripts/upgrade_pi.sh` for the first OS upgrade, which records the stamp.

## Not done yet
- The display service comes in stage 2, along with the kernel command-line options
  that hide the console cursor and stop screen blanking. The screen is HDMI, so no
  driver overlay should be needed. Its resolution may need an `hdmi_*` setting if it
  doesn't report one itself.
- The 32-bit upgrade policy (copied from roboscope's Zero) is only half tested: the
  first upgrade had nothing to install, so it hasn't yet been seen to pick up a
  Raspbian package. Check the output of the next upgrade that finds updates.
- Ethernet is untested: `provision.sh` moved the Imager's eth0 netplan profile to
  `/root/netplan-backup` without converting it, so a cable relies on NetworkManager's
  automatic wired connection.
- NetworkManager takes ~39 s of the ~1:49 boot (`systemd-analyze blame`); not looked
  into yet.

## Current state (2026-11-30)
- Provisioned 2026-11-30 with `scripts/deploy_display_pi.sh` (sudo from the Keychain
  item `weather-display-pi-sudo`). Key-only SSH confirmed (`sshd -T`). Rebooted
  afterwards: back on Wi-Fi in ~2.5 min, boot 1:49, swap on zram only, no
  under-voltage (`get_throttled` 0x0).
- On Wi-Fi through a USB dongle (wlan0, 192.168.0.158), from the NetworkManager keyfile
  `wifi-<SSID>.nmconnection`.
- First OS upgrade 2026-11-30 with `scripts/upgrade_pi.sh`: passwordless sudo rule
  works; both Raspberry Pi origins in the allowed list; nothing to upgrade (fresh
  image); stamp written, login shows "0 days since the last OS upgrade".
- Raspbian 13 (Trixie), kernel 6.18.60+rpt-rpi-v6, 426 MB RAM visible.
- HDMI screen connected with no EDID, so it runs in the KMS fallback mode 1024x768;
  `/dev/fb0` is `vc4drmfb` at 16 bpp.
