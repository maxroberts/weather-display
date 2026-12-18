#!/bin/bash
# Configure the weather-display Pi (Pi 1 Model B+, Raspberry Pi OS Lite 32-bit, Trixie).
#
# Runs ON the Pi as root (via sudo), from the folder scripts/deploy_display_pi.sh copies
# over (the folder holding this script, rootfs/ and the staged code weather_display/). Don't run it by hand on the Mac.
# Idempotent: safe to re-run after any edit in the repo. Modelled on roboscope's
# hardware/camera_pi/provision.sh (a Pi Zero W, the same ARMv6 chip and OS).
#
# What it does:
#   1. Installs unattended-upgrades (used by weather-display-os-upgrade). Waits up to 15 min
#      for the dpkg lock if another apt run holds it.
#   2. Copies rootfs/ over / (owner root; mode 644, or 755 for the motd hook and sbin;
#      600 for any NetworkManager keyfiles). Every file there says it is deployed from
#      the repo. The files are:
#      - etc/ssh/sshd_config.d/10-weather-display-keyonly.conf: key-only SSH, no root login.
#      - etc/apt/apt.conf.d/20auto-upgrades: apt's own automatic update and upgrade off
#        (they'd run at random times); the nightly timer below replaces them.
#      - etc/apt/apt.conf.d/52weather-display-unattended-upgrades: allow the Raspbian
#        and Raspberry Pi origins (the upgrade's policy).
#      - usr/local/sbin/weather-display-os-upgrade: the OS upgrade, run at midnight by
#        etc/systemd/system/weather-display-os-upgrade.{timer,service} (enabled here)
#        and on demand by scripts/upgrade_pi.sh. Plus /etc/sudoers.d/
#        weather-display-os-upgrade (written here, not in rootfs, for the login user;
#        checked with visudo first): that user may run this one command as root without
#        a password.
#      - etc/update-motd.d/95-weather-display-upgrade-age + usr/local/lib/weather-display/
#        upgrade-age.py: "N days since the last OS upgrade" at each SSH login (the
#        screen's footer shows the same).
#      - Faster boot: etc/rpi/swap.conf.d/90-weather-display.conf (zram only, no swap
#        file), etc/cloud/cloud-init.disabled (cloud-init only matters on a fresh card).
#      - etc/modprobe.d/90-weather-display-blacklist.conf: camera, video-codec and
#        firmware-audio drivers not loaded.
#      - etc/systemd/system/weather-display.service: the screen (step 6), run as the
#        no-login user weather-display with systemd hardening.
#      - etc/nftables.conf: the firewall (LAN only, both ways; loaded in step 7).
#      - usr/local/sbin/weather-display-wifi-watchdog, run every minute by
#        etc/systemd/system/weather-display-wifi-watchdog.{timer,service} (enabled
#        here): pings the router over Wi-Fi and, while it stays down, reconnects (3 min),
#        power-cycles the USB dongle (8 min), then restarts the Pi (15 min, at most once
#        per 6 h). Does nothing while Ethernet is connected.
#      - etc/sysctl.d/99-weather-display-console.conf: kernel.printk console level 2,
#        so only emergency and alert kernel messages are drawn on the screen (the Pi's
#        critical "Undervoltage detected!" was printed over the display every 2 min).
#        Applied now with sysctl -p, and by systemd-sysctl at each boot. Named 99- so it
#        applies after Pi OS's own 98-rpi.conf, which sets the level back to 3.
#      - etc/systemd/journald.conf.d/90-weather-display-persistent.conf: the journal kept
#        on the SD card (Pi OS keeps it in RAM only), capped at 200 MB, so how each boot
#        ended (clean shutdown, or a pulled plug or crash) is still there after a restart.
#        journald is restarted here to apply it.
#   3. Trims what a display-only Pi 1 doesn't need (one 700 MHz core, so everything
#      started competes with the display and slows boot). Measured before, 2026-11-30:
#      boot 1:49, avahi-daemon ~5% CPU at idle on this busy LAN. It:
#      - masks units (stopped now, never started again, including by D-Bus or socket
#        activation; `systemctl unmask` undoes it): see MASK below for each one's reason;
#      - masks the Bluetooth media helper user unit mpris-proxy for all users;
#      - turns off man-db's index rebuild after every apt run (slow on a Pi 1);
#      - in /boot/firmware/config.txt: audio off, camera and DSI-display auto-detection
#        off (edits the stock lines in place; takes effect at the next boot).
#   4. Validates the sshd config before reloading sshd (a broken config is removed, so
#      SSH is never left unable to start).
#   5. If Wi-Fi was set up in the Imager (a Pi 1 B+ has no Wi-Fi of its own, so only
#      with a USB dongle), moves that connection out of netplan into a NetworkManager
#      keyfile. On roboscope's Zero this saved ~55 s of every boot. Known gap: the
#      Imager's eth0 netplan profile is moved aside too (to /root/netplan-backup) but
#      not converted; NetworkManager's automatic wired connection is relied on if a
#      cable is ever plugged in (works: used for debugging 2026-12-01). Does nothing on
#      an Ethernet-only setup. Then gives every Wi-Fi connection the fixed address
#      WIFI_ADDRESS (192.168.0.158, the ssh alias's), whichever dongle is plugged in;
#      it takes effect at the next connection (reboot).
#   6. The screen (skipped with --base-only): installs python3-pil (Pillow, for drawing;
#      from apt because ARMv6 wheels would have to be compiled here) and
#      fonts-dejavu-core (the screen's font). Adds kernel command-line options (/boot/firmware/cmdline.txt, from
#      the next boot): video=HDMI-A-1:800x480M@60 (the ELECROW's 800x480 with CVT
#      timings; its EDID is invalid, so the kernel can't learn the mode),
#      vt.global_cursor_default=0 (no blinking cursor), consoleblank=0 (never blank),
#      loglevel=3 (during boot, only critical and worse kernel messages on screen; after boot
#      the sysctl file above narrows that to emergency and alert; all still in the journal).
#      The original is kept once as cmdline.txt.orig.
#      Masks the screen's console login, getty@tty1 (SSH and the serial console remain).
#      Installs the code (staged weather_display/ -> /opt/weather-display) and the
#      InfluxDB login (staged influx.env -> /etc/weather-display/env, root-only, mode 600;
#      the staged copy is deleted; if none was sent, the installed one is kept).
#      Creates the system user weather-display (no login, no home, group video) that
#      the hardened weather-display.service runs as, then enables and restarts it.
#   7. The firewall, last (also with --base-only): checks etc/nftables.conf, schedules a
#      rollback in 3 minutes (flush the rules and disable nftables.service), loads the
#      rules and enables nftables.service. scripts/deploy_display_pi.sh cancels the
#      rollback once a NEW SSH connection gets through; if none does, the Pi undoes the
#      firewall by itself.
# Reboot is left to the caller; the script prints REBOOT NEEDED when one is due.
#
# Usage: provision.sh [--base-only]
#   --base-only  steps 1-5 and 7: the OS setup, without the display (step 6). Used to
#                bring up a new card in two checked stages (deploy_display_pi.sh).
set -euo pipefail
BASE_ONLY=0; [ "${1:-}" = "--base-only" ] && BASE_ONLY=1
cd "$(dirname "$0")"
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
PI_USER=${SUDO_USER:-max}
# The Pi's fixed Wi-Fi address and the router (gateway and DNS); see the Wi-Fi step.
WIFI_ADDRESS=192.168.0.158/24
WIFI_GATEWAY=192.168.0.1
WIFI_DNS=192.168.0.1
export DEBIAN_FRONTEND=noninteractive
reboot_needed=0

echo "== packages"
apt-get -o DPkg::Lock::Timeout=900 install -y -q --no-install-recommends unattended-upgrades >/dev/null

echo "== config files"
# Files are listed relative to rootfs/ and installed at the same path under /.
(cd rootfs && find . -type f) | while read -r f; do
    mode=644
    case "$f" in
        */NetworkManager/system-connections/*) mode=600 ;;
        */update-motd.d/*) mode=755 ;;                 # run at each SSH login
        */sbin/*) mode=755 ;;                          # weather-display-os-upgrade
    esac
    install -D -o root -g root -m "$mode" "rootfs/$f" "/${f#./}"
    echo "  /${f#./}"
done
# The login user may run weather-display-os-upgrade (and only that) as root without a
# password, for scripts/upgrade_pi.sh. Checked with visudo before it goes live, since a
# broken sudoers file would lock out sudo.
rule="$PI_USER ALL=(root) NOPASSWD: /usr/local/sbin/weather-display-os-upgrade"
printf '# Deployed by weather-display provision.sh; edit it there.\n%s\n' "$rule" > /etc/sudoers.d/.weather-display-os-upgrade.new
if visudo -cqf /etc/sudoers.d/.weather-display-os-upgrade.new; then
    install -o root -g root -m 440 /etc/sudoers.d/.weather-display-os-upgrade.new /etc/sudoers.d/weather-display-os-upgrade
    echo "  /etc/sudoers.d/weather-display-os-upgrade"
else
    echo "sudoers rule invalid; not installed" >&2
fi
rm -f /etc/sudoers.d/.weather-display-os-upgrade.new
# Apply the sysctl file now (systemd-sysctl applies it at every boot). It was named
# 90-... until 2026-12-03, when Pi OS's 98-rpi.conf (printk 3) turned out to apply after
# it at boot; remove that old copy.
rm -f /etc/sysctl.d/90-weather-display-console.conf
sysctl -q -p /etc/sysctl.d/99-weather-display-console.conf
systemctl daemon-reload
# Pick up the journald drop-in (persistent journal): restart journald, which then moves
# this boot's RAM journal to /var/log/journal. Harmless to repeat.
systemctl restart systemd-journald
journalctl --flush
# Nightly OS upgrade at midnight (the user's choice, 2026-11-30).
if ! systemctl is-enabled --quiet weather-display-os-upgrade.timer 2>/dev/null; then
    systemctl enable --now weather-display-os-upgrade.timer 2>&1 | grep -v "^Created symlink" || true
    echo "  weather-display-os-upgrade.timer enabled (midnight)"
fi
# Wi-Fi watchdog, every minute (the user's choice, 2026-12-13).
if ! systemctl is-enabled --quiet weather-display-wifi-watchdog.timer 2>/dev/null; then
    systemctl enable --now weather-display-wifi-watchdog.timer 2>&1 | grep -v "^Created symlink" || true
    echo "  weather-display-wifi-watchdog.timer enabled (every minute)"
fi

echo "== trim services"
# Unit and why it isn't needed here. Masked rather than disabled, because several are
# started on demand by D-Bus or a socket. weather-display-os-upgrade runs apt-get and
# unattended-upgrade directly, so it needs none of the apt units.
MASK=(
    avahi-daemon.service avahi-daemon.socket  # mDNS (.local names): ~5% CPU on this LAN; the Mac reaches the Pi by IP
    bluetooth.service                         # the Pi 1 B+ has no Bluetooth
    udisks2.service                           # USB-drive automounting
    unattended-upgrades.service               # shutdown hook for apt's automatic upgrades, which are off; ~16 MB RAM
    apt-daily.timer apt-daily-upgrade.timer   # apt's automatic runs, off anyway (20auto-upgrades); ours is weather-display-os-upgrade.timer
    man-db.timer                              # daily manual-page index rebuild
    rpi-eeprom-update.service                 # a Pi 1 has no bootloader EEPROM
    sshswitch.service                         # turns SSH on from /boot/firmware/ssh; it's already on
    e2scrub_reap.service e2scrub_all.timer    # ext4 checks of LVM snapshots; no LVM here
    alsa-restore.service alsa-state.service   # sound card state; audio is off
)
for u in "${MASK[@]}"; do
    [ -n "$(systemctl list-unit-files "$u" --no-legend)" ] || continue   # not installed
    if [ "$(systemctl is-enabled "$u" 2>/dev/null)" != masked ]; then
        systemctl mask --now "$u" >/dev/null 2>&1
        echo "  masked $u"
    fi
done
systemctl --global mask mpris-proxy.service >/dev/null 2>&1 && echo "  user unit mpris-proxy masked"
# man-db: stop rebuilding its index after every package install (debconf question
# man-db/auto-update; reconfiguring applies it).
if [ "$(debconf-show man-db 2>/dev/null | grep -c 'auto-update: false')" -eq 0 ]; then
    echo "man-db man-db/auto-update boolean false" | debconf-set-selections
    dpkg-reconfigure -f noninteractive man-db >/dev/null 2>&1
    echo "  man-db auto-update off"
fi

echo "== config.txt"
# Edit the stock lines in place (the same key set twice is confusing to read later).
CFG=/boot/firmware/config.txt
for kv in "dtparam=audio=off" "camera_auto_detect=0" "display_auto_detect=0"; do
    key=${kv%=*}
    if grep -q "^${key}=" "$CFG" && ! grep -qx "$kv" "$CFG"; then
        sed -i "s|^${key}=.*|${kv}|" "$CFG"
        echo "  $kv"
        reboot_needed=1
    elif ! grep -q "^${key}=" "$CFG"; then
        printf '\n# weather-display (provision.sh)\n[all]\n%s\n' "$kv" >> "$CFG"
        echo "  $kv (appended)"
        reboot_needed=1
    fi
done

echo "== sshd"
if sshd -t; then
    systemctl reload ssh
    sshd -T | grep -Ei '^(passwordauthentication|permitrootlogin) '
else
    rm -f /etc/ssh/sshd_config.d/10-weather-display-keyonly.conf
    echo "sshd config invalid; removed our drop-in, sshd NOT reloaded" >&2
    exit 1
fi

echo "== Wi-Fi: netplan -> NetworkManager keyfile"
# The Imager's Wi-Fi settings land in netplan (/etc/netplan/90-NM-*.yaml), and on every
# boot NetworkManager rewrites them, each write costing a `netplan generate` plus a
# systemd daemon-reload. A plain keyfile avoids that. The generated keyfile in /run
# already holds the full connection (the Wi-Fi password stays on the Pi), so copy it,
# then move the netplan files aside to /root/netplan-backup. Same UUID, so the active
# connection carries on.
shopt -s nullglob
yamls=(/etc/netplan/90-NM-*.yaml)
generated=(/run/NetworkManager/system-connections/netplan-wlan0-*.nmconnection)
if [ ${#yamls[@]} -gt 0 ] && [ ${#generated[@]} -gt 0 ]; then
    for src in "${generated[@]}"; do
        name=$(basename "$src"); dst="/etc/NetworkManager/system-connections/wifi-${name#netplan-wlan0-}"
        sed 's/^id=netplan-wlan0-/id=wifi-/' "$src" > "$dst"
        chmod 600 "$dst"
        echo "  $dst"
    done
    mkdir -p /root/netplan-backup
    mv "${yamls[@]}" /root/netplan-backup/
    rm -f /run/NetworkManager/system-connections/netplan-*.nmconnection
    nmcli connection reload
elif [ ${#yamls[@]} -gt 0 ]; then
    echo "  netplan config found but no generated Wi-Fi keyfile; left alone" >&2
else
    echo "  no Imager Wi-Fi config in netplan (already moved, or Ethernet only); nothing to do"
fi
shopt -u nullglob

echo "== Wi-Fi: fixed address $WIFI_ADDRESS"
# The Mac reaches the Pi at this address (ssh alias rpi-weather-display). With DHCP each
# dongle gets its own address (the router goes by the dongle's MAC), so swapping
# dongles moved the Pi (2026-12-01). Set on every Wi-Fi connection; gateway and DNS are
# the router's. The router still hands out addresses from the same range, so it could
# give this one to another device: reserving it in the router stops that. Applied at the
# next connection (reboot, or `nmcli connection up <name>`), not now, since that would
# cut off a deploy running over Wi-Fi.
nmcli -t -f NAME,TYPE connection show | while IFS=: read -r name type; do
    [ "$type" = 802-11-wireless ] || continue
    nmcli connection modify "$name" ipv4.method manual ipv4.addresses "$WIFI_ADDRESS" \
        ipv4.gateway "$WIFI_GATEWAY" ipv4.dns "$WIFI_DNS"
    echo "  $name: $WIFI_ADDRESS (from its next connection)"
done

if [ $BASE_ONLY -eq 1 ]; then
    echo "== screen: skipped (--base-only)"
else
echo "== screen"
apt-get -o DPkg::Lock::Timeout=900 install -y -q --no-install-recommends python3-pil fonts-dejavu-core >/dev/null
# Kernel command line: one line of space-separated options. Each option is added, or
# replaces an existing option with the same key (the part before the first '=').
CMDLINE=/boot/firmware/cmdline.txt
# Keep the Imager's original once: a broken cmdline.txt means no boot, and the SD card's
# boot partition can be fixed from the Mac by copying this back.
[ -f "$CMDLINE.orig" ] || cp -p "$CMDLINE" "$CMDLINE.orig"
for opt in video=HDMI-A-1:800x480M@60 vt.global_cursor_default=0 consoleblank=0 loglevel=3; do
    key=${opt%%=*}
    if ! tr ' ' '\n' < "$CMDLINE" | grep -qxF -- "$opt"; then
        line=$(tr ' ' '\n' < "$CMDLINE" | grep -v -e '^$' -e "^${key//./\\.}=" | tr '\n' ' ')
        printf '%s%s\n' "$line" "$opt" > "$CMDLINE"
        echo "  cmdline: $opt"
        reboot_needed=1
    fi
done
# The screen belongs to the display: no console login drawing over it.
if [ "$(systemctl is-enabled getty@tty1.service 2>/dev/null)" != masked ]; then
    systemctl mask --now getty@tty1.service >/dev/null 2>&1
    echo "  masked getty@tty1.service"
fi
# Code: replace /opt/weather-display/weather_display with the staged copy.
install -d -o root -g root -m 755 /opt/weather-display
rm -rf /opt/weather-display/weather_display
cp -r weather_display /opt/weather-display/
chown -R root:root /opt/weather-display/weather_display
chmod -R u=rwX,go=rX /opt/weather-display/weather_display
# InfluxDB login: root-only; systemd reads it as root and passes it to the service.
if [ -f influx.env ]; then
    install -d -o root -g root -m 755 /etc/weather-display
    install -o root -g root -m 600 influx.env /etc/weather-display/env
    rm -f influx.env
    echo "  InfluxDB settings installed"
elif [ ! -f /etc/weather-display/env ]; then
    echo "  no InfluxDB settings: the screen will say so (deploy from a repo with .env)" >&2
fi
# Service user: a system user with no login and no home folder, in the video group
# (which may write /dev/fb0). weather-display.service runs as it (and is hardened).
if ! id weather-display >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin weather-display
fi
usermod -aG video weather-display
systemctl enable weather-display.service 2>&1 | grep -v "^Created symlink" || true
systemctl restart weather-display.service
sleep 5
systemctl is-active --quiet weather-display.service && echo "  weather-display.service running" \
    || { echo "weather-display.service failed:" >&2; journalctl -u weather-display -n 20 --no-pager >&2; }
fi

echo "== firewall"
# Last, so a mistake in the rules can't stop the rest of provisioning. Checked first;
# then a rollback is scheduled for 3 min from now (flush the rules, disable
# nftables.service), and the rules are loaded. scripts/deploy_display_pi.sh cancels the
# rollback by connecting again over SSH and touching /tmp/weather-display-fw-ok-<nonce>;
# if no new connection gets through, the Pi undoes the firewall by itself. Copied from
# the home-lab camera Pis' provision.sh.
nft -c -f /etc/nftables.conf
nonce=$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \n')
echo "$nonce" > /run/weather-display-fw-nonce
chmod 644 /run/weather-display-fw-nonce
systemctl stop weather-display-fw-rollback.timer 2>/dev/null || true
systemd-run --quiet --on-active=180 --unit=weather-display-fw-rollback /bin/sh -c \
    "test -e /tmp/weather-display-fw-ok-$nonce || { nft flush ruleset; systemctl disable nftables.service; logger -t weather-display 'firewall rolled back: no SSH confirmation'; }"
nft -f /etc/nftables.conf
systemctl enable nftables.service >/dev/null 2>&1
echo "  rules loaded; rollback in 3 min unless a new SSH connection confirms them"

# A newer kernel of the running flavour installed means a reboot is due. The image ships
# several kernel flavours side by side, so compare within the flavour.
running=$(uname -r)
newest=$(ls /lib/modules | grep -- "-${running##*-}\$" | sort -V | tail -1)
if [ $reboot_needed -eq 1 ] || [ -f /var/run/reboot-required ] || [ "$running" != "$newest" ]; then
    echo "REBOOT NEEDED"
fi
echo "provision done"
