#!/bin/bash
# Push the display Pi's configuration from this repo and apply it.
#
# Copies hardware/display_pi/{provision.sh,rootfs/} to ~/weather-display-deploy on the
# Pi, then runs provision.sh there with sudo (see that script for what it changes). The
# repo is the source of truth for the Pi's setup: edit files here, then re-run this
# script. Needs SSH key access as $USER_ON_PI (the ssh config alias sets user max) (the Imager sets it up); sudo asks for the
# Pi password on the terminal, or reads it from stdin when not run from a terminal.
# The display software isn't deployed yet (next stage).
#
# Usage: scripts/deploy_display_pi.sh [host]   (default rpi-weather-display: the Mac's ~/.ssh/config
#        alias for the Pi, 192.168.0.158)
set -euo pipefail
HOST=${1:-rpi-weather-display}
USER_ON_PI=${USER_ON_PI:-max}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/hardware/display_pi"

rsync -a --delete -e "ssh -o BatchMode=yes" \
    "$SRC/provision.sh" "$SRC/rootfs" "$USER_ON_PI@$HOST:weather-display-deploy/"
# -t gives sudo a terminal for the password prompt when run interactively.
if [ -t 0 ]; then
    ssh -t "$USER_ON_PI@$HOST" 'sudo bash weather-display-deploy/provision.sh'
else
    ssh -o BatchMode=yes "$USER_ON_PI@$HOST" 'sudo -S -p "" bash weather-display-deploy/provision.sh'
fi
