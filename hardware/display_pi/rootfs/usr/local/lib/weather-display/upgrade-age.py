"""Print how long ago this Pi's OS packages were last upgraded, as a reminder at SSH login.

Summary:
    Deployed from the weather-display repo (hardware/display_pi/rootfs); edit it there,
    not on the Pi. The OS upgrades itself every night at midnight
    (weather-display-os-upgrade.timer runs /usr/local/sbin/weather-display-os-upgrade;
    scripts/upgrade_pi.sh runs it on demand). This shows whether that is still working.

Details:
    Reads the modification time of STAMP (env WEATHER_DISPLAY_UPGRADE_STAMP overrides
    it, for the tests), which weather-display-os-upgrade touches after a successful
    upgrade. Prints one line: "N days since the last OS upgrade", prefixed with
    "WARNING:" when that is more than WARN_DAYS or no upgrade has been recorded. Run by
    /etc/update-motd.d/95-weather-display-upgrade-age at every SSH login. Python 3
    stdlib only. Always exits 0, so it can't break a login. Tested by
    tests/test_display_pi_config.py.
"""

import os
import time

STAMP = os.environ.get("WEATHER_DISPLAY_UPGRADE_STAMP", "/var/lib/weather-display/last-os-upgrade")
WARN_DAYS = 3  # upgrades run nightly, so 3 days means several have failed

try:
    days = (time.time() - os.path.getmtime(STAMP)) / 86400
except OSError:
    print("WARNING: no OS upgrade recorded on this Pi; run scripts/upgrade_pi.sh from the Mac")
else:
    line = f"{days:.0f} days since the last OS upgrade (nightly; log /var/log/weather-display-os-upgrade.log)"
    print(("WARNING: " + line) if days > WARN_DAYS else line)
