#!/bin/bash
# Configure the weather-display Pi (Pi 1 Model B+, Raspberry Pi OS Lite 32-bit, Trixie).
#
# Runs ON the Pi as root (via sudo), from the folder scripts/deploy_display_pi.sh copies
# over (the folder holding this script and rootfs/). Don't run it by hand on the Mac.
# Idempotent: safe to re-run after any edit in the repo. Modelled on roboscope's
# hardware/camera_pi/provision.sh (a Pi Zero W, the same ARMv6 chip and OS).
#
# What it does:
#   1. Installs packages: unattended-upgrades (used by the manual OS upgrade). The
#      display software's packages are added here when it exists (next stage).
#      Waits up to 15 min for the dpkg lock if another apt run holds it.
#   2. Copies rootfs/ over / (owner root; mode 644, or 755 for the motd hook and sbin;
#      600 for any NetworkManager keyfiles). Every file there says it is deployed from
#      the repo. The files are:
#      - etc/ssh/sshd_config.d/10-weather-display-keyonly.conf: key-only SSH, no root login.
#      - etc/apt/apt.conf.d/20auto-upgrades: automatic apt update and upgrade off.
#      - etc/apt/apt.conf.d/52weather-display-unattended-upgrades: allow the Raspbian
#        and Raspberry Pi origins (the policy of the manual upgrade).
#      - usr/local/sbin/weather-display-os-upgrade: the OS upgrade, run by
#        scripts/upgrade_pi.sh. Plus /etc/sudoers.d/weather-display-os-upgrade (written
#        here, not in rootfs, for the login user; checked with visudo first): that user
#        may run this one command as root without a password.
#      - etc/update-motd.d/95-weather-display-upgrade-age + usr/local/lib/weather-display/
#        upgrade-age.py: "N days since the last OS upgrade" at each SSH login.
#      - Faster boot: etc/rpi/swap.conf.d/90-weather-display.conf (zram only, no swap
#        file), etc/cloud/cloud-init.disabled (cloud-init only matters on a fresh card).
#   3. Validates the sshd config before reloading sshd (a broken config is removed, so
#      SSH is never left unable to start).
#   4. If Wi-Fi was set up in the Imager (a Pi 1 B+ has no Wi-Fi of its own, so only
#      with a USB dongle), moves that connection out of netplan into a NetworkManager
#      keyfile. On roboscope's Zero this saved ~55 s of every boot. Known gap: the
#      Imager's eth0 netplan profile is moved aside too (to /root/netplan-backup) but
#      not converted; NetworkManager's automatic wired connection is relied on if a
#      cable is ever plugged in (not tested). Does nothing on an Ethernet-only setup.
# Reboot is left to the caller; the script prints REBOOT NEEDED when one is due.
# Not handled yet (next stage): the display service, and the kernel command-line options
# that hide the console cursor and stop blanking on the HDMI screen.
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
PI_USER=${SUDO_USER:-max}
export DEBIAN_FRONTEND=noninteractive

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
systemctl daemon-reload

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
    echo "  no Imager Wi-Fi config (Ethernet); nothing to do"
fi
shopt -u nullglob

# A newer kernel of the running flavour installed means a reboot is due. The image ships
# several kernel flavours side by side, so compare within the flavour.
running=$(uname -r)
newest=$(ls /lib/modules | grep -- "-${running##*-}\$" | sort -V | tail -1)
if [ -f /var/run/reboot-required ] || [ "$running" != "$newest" ]; then
    echo "REBOOT NEEDED"
fi
echo "provision done"
