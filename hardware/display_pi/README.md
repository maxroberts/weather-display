# Display Pi: deployable configuration

The Raspberry Pi 1 Model B+ with the 5-inch HDMI screen (hostname `weather-display`, reached
as `weather-display.local`, user `max`). This folder is the source of truth for its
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
2. Boot it on Ethernet. Then run `ssh max@weather-display.local true` once to accept
   the host key.
3. From the repo root, run `scripts/deploy_display_pi.sh`. It asks for the Pi's sudo
   password.
4. Reboot if it prints `REBOOT NEEDED`.
5. Run `scripts/upgrade_pi.sh` for the first OS upgrade, which records the stamp.

## Not done yet
- The display service comes in stage 2, along with the kernel command-line options
  that hide the console cursor and stop screen blanking. The screen is HDMI, so no
  driver overlay should be needed. Its resolution may need an `hdmi_*` setting if it
  doesn't report one itself.
- Nothing here has run on the Pi yet (2026-11-30). The 32-bit upgrade policy was copied
  from roboscope's Zero; check it with `apt-cache policy` on the first deploy.

## Current state
Being flashed (2026-11-30).
