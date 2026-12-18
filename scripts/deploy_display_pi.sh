#!/bin/bash
# Push the display Pi's configuration from this repo and apply it.
#
# Copies hardware/display_pi/{provision.sh,rootfs/}, the display code
# (src/weather_display, staged as weather_display/) and the repo's gitignored .env (the
# InfluxDB login, staged as influx.env, mode 600) to ~/weather-display-deploy on the
# Pi, then runs provision.sh there with sudo (see that script for what it changes; it
# installs the code and restarts the display service). provision.sh loads the firewall
# last, with a 3-minute rollback; this script then confirms it over a NEW SSH
# connection, which cancels the rollback (exit 1 and a warning if that fails). The
# repo is the source of truth for the Pi's setup: edit files here, then re-run this
# script. Needs SSH key access as $USER_ON_PI (the ssh config alias sets user max) (the Imager sets it up); sudo asks for the
# Pi password on the terminal, or reads it from stdin when not run from a terminal.
#
# Usage: scripts/deploy_display_pi.sh [--base-only] [host]
#   host         default rpi-weather-display: the Mac's ~/.ssh/config alias for the Pi
#                (192.168.0.158)
#   --base-only  passed to provision.sh: OS setup only, no display (for bringing up a
#                new card in two checked stages)
set -euo pipefail
OPT=""; [ "${1:-}" = "--base-only" ] && { OPT=--base-only; shift; }
HOST=${1:-rpi-weather-display}
USER_ON_PI=${USER_ON_PI:-max}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/hardware/display_pi"

rsync -a --delete -e "ssh -o BatchMode=yes" \
    "$SRC/provision.sh" "$SRC/rootfs" "$USER_ON_PI@$HOST:weather-display-deploy/"
rsync -a --delete --exclude __pycache__ -e "ssh -o BatchMode=yes" \
    "$ROOT/src/weather_display/" "$USER_ON_PI@$HOST:weather-display-deploy/weather_display/"
# InfluxDB login: sent readable by max only; provision.sh moves it to /etc/weather-display/env.
if [ -f "$ROOT/.env" ]; then
    # umask 077: the copy is created mode 600 (the Mac's rsync has no --chmod).
    ssh -o BatchMode=yes "$USER_ON_PI@$HOST" 'umask 077; cat > weather-display-deploy/influx.env' < "$ROOT/.env"
else
    echo "no .env in the repo: the Pi keeps its current InfluxDB settings (see .env.example)" >&2
fi
# -t gives sudo a terminal for the password prompt when run interactively.
if [ -t 0 ]; then
    ssh -t "$USER_ON_PI@$HOST" "sudo bash weather-display-deploy/provision.sh $OPT"
else
    ssh -o BatchMode=yes "$USER_ON_PI@$HOST" "sudo -S -p '' bash weather-display-deploy/provision.sh $OPT"
fi
# provision.sh loads the firewall last, with a 3-minute rollback. A NEW connection
# getting through shows the rules still let SSH in; it then cancels the rollback.
echo "== confirming the firewall over a new SSH connection"
if ssh -o BatchMode=yes -o ConnectTimeout=15 "$USER_ON_PI@$HOST" \
        'touch "/tmp/weather-display-fw-ok-$(cat /run/weather-display-fw-nonce)"'; then
    echo "  firewall kept (SSH still works)"
else
    echo "WARNING: a new SSH connection failed; the Pi rolls the firewall back within 3 min" >&2
    exit 1
fi
