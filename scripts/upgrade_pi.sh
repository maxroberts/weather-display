#!/bin/bash
# Upgrade the display Pi's OS packages, when the user chooses.
#
# Automatic upgrades are off on the Pi (hardware/display_pi/rootfs/etc/apt/apt.conf.d/
# 20auto-upgrades). This runs /usr/local/sbin/weather-display-os-upgrade there through
# sudo -n: provisioning gives the login user a passwordless sudoers rule for that one
# command, so no password is asked. It runs in the foreground, printing apt-get update
# and unattended-upgrade's output (Raspbian and Raspberry Pi origins, per
# 52weather-display-unattended-upgrades; no automatic reboot). On success it touches
# /var/lib/weather-display/last-os-upgrade, which drives the "N days since the last OS
# upgrade" reminder at SSH login. Expect it to be slow on a Pi 1 (single 700 MHz core).
# It stops if the SSH connection drops; re-run it, since apt resumes cleanly.
#
# Usage: scripts/upgrade_pi.sh [host]   (default rpi-weather-display: the Mac's ~/.ssh/config
#        alias for the Pi, 192.168.0.158)
# Exit status: the upgrade's (0 = upgraded, 2 = one already running).
set -uo pipefail
HOST=${1:-rpi-weather-display}
USER_ON_PI=${USER_ON_PI:-max}
# Keepalives: without them a connection made just as the Pi reboots can hang forever.
exec ssh -n -o BatchMode=yes -o ServerAliveInterval=5 -o ServerAliveCountMax=6 \
    "$USER_ON_PI@$HOST" "sudo -n /usr/local/sbin/weather-display-os-upgrade run"
