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
| `provision.sh` | Runs on the Pi as root. Installs `unattended-upgrades`, copies `rootfs/` over `/`, writes the sudoers rule, applies the kernel's console log level, trims services and drivers (below), validates and reloads sshd, and moves any Imager Wi-Fi config out of netplan. Then the screen: installs `python3-pil` and `fonts-dejavu-core`, adds kernel command-line options (800x480, no cursor, no blanking, quiet), masks the console login on the screen, installs the code to `/opt/weather-display` and (re)starts the display service. Prints `REBOOT NEEDED` when needed. Idempotent. `--base-only` skips the screen part. |
| `rootfs/etc/ssh/sshd_config.d/10-weather-display-keyonly.conf` | Key-only SSH, no root login (overrides the Imager's `50-cloud-init.conf`). |
| `rootfs/etc/apt/apt.conf.d/20auto-upgrades` | apt's own automatic update and upgrade **off**: they run at random times, and on one 700 MHz core a run stalls the display for minutes. The nightly timer below runs the upgrade at midnight instead. |
| `rootfs/etc/apt/apt.conf.d/52weather-display-unattended-upgrades` | The upgrade's policy: the Raspbian and Raspberry Pi origins (the stock config matches only Debian, which 32-bit Pi OS doesn't use). No automatic reboot. |
| `rootfs/usr/local/sbin/weather-display-os-upgrade` | The OS upgrade (`run`: `apt-get update` + `unattended-upgrade` at low priority, one at a time; log `/var/log/weather-display-os-upgrade.log`; touches the stamp `/var/lib/weather-display/last-os-upgrade` only on success, which needs every package index downloaded: `apt-get update --error-on=any`, since plain `apt-get update` exits 0 with no network). `provision.sh` adds `/etc/sudoers.d/weather-display-os-upgrade`, so `max` can run this one command as root with no password. |
| `rootfs/etc/nftables.conf` | The firewall, LAN only both ways (see "Security model" below). **In:** only from the LAN (192.168.0.0/24), replies, DHCP replies and IPv6 neighbor messages. **Out:** only to the LAN (InfluxDB, DNS at the router, the watchdog's pings), DHCP, and NTP. The internet is blocked, and blocked attempts are logged (`journalctl -k \| grep weather-display`), except while `weather-display-os-upgrade` runs: it adds TCP 80/443 to the rules' `maintenance` chain for that run and empties it on exit. Loaded last by `provision.sh`, with a 3-minute rollback that `deploy_display_pi.sh` cancels from a new SSH connection. |
| `rootfs/etc/systemd/system/weather-display-os-upgrade.timer`, `.service` | Runs `weather-display-os-upgrade run` every night at midnight (Pi local time, America/Los_Angeles). No catch-up at boot if the Pi was off. Never reboots. Enabled by `provision.sh`. |
| `rootfs/etc/update-motd.d/95-weather-display-upgrade-age`, `rootfs/usr/local/lib/weather-display/upgrade-age.py` | Prints "N days since the last OS upgrade" at each SSH login. It's a WARNING past 3 days (several nightly runs missed), or when no upgrade is recorded. The screen's STATUS panel shows the same days, and "reboot needed" when apt asks for one. |
| `rootfs/etc/rpi/swap.conf.d/90-weather-display.conf` | Swap to zram only, no swap file (faster boot, fewer SD writes). |
| `rootfs/etc/modprobe.d/90-weather-display-blacklist.conf` | Camera, video-codec and firmware-audio drivers not loaded (`bcm2835_v4l2`, `bcm2835_isp`, `bcm2835_codec`, `snd_bcm2835`). The other `snd_*` modules stay: the `vc4` display driver depends on them. |
| `rootfs/etc/systemd/system/weather-display.service` | The display: `python3 -m weather_display` as `weather-display`, a no-login system user created by `provision.sh` (video group, for `/dev/fb0`), from `/opt/weather-display`, with systemd hardening (see "Security model"), restarted on failure. Logs: `journalctl -u weather-display`. |
| `rootfs/etc/sysctl.d/99-weather-display-console.conf` | `kernel.printk = 2 4 1 3`: only emergency and alert kernel messages are printed on the screen. The kernel's text console shares the display's framebuffer, and at the default level 3 the Pi's "Undervoltage detected!" (logged as critical, every 2 minutes here) was drawn over the display until its next redraw (2026-12-02). Every message is still in `dmesg` and the journal. `provision.sh` applies it at once; systemd applies it at each boot. Named `99-` so it applies after Pi OS's own `98-rpi.conf`, which sets the level back to 3: as `90-…` it was undone at every boot (found 2026-12-03; `provision.sh` removes the old file). |
| `rootfs/usr/local/sbin/weather-display-wifi-watchdog`, `rootfs/etc/systemd/system/weather-display-wifi-watchdog.{timer,service}` | The Wi-Fi watchdog, run every minute from 3 min after boot: pings the router over Wi-Fi and, while it stays down, reconnects (3 min), power-cycles the USB dongle (8 min), then restarts the Pi (15 min, at most once per 6 h). Idle while Ethernet is connected. Enabled by `provision.sh`. See "Wi-Fi watchdog" below. Log: `journalctl -u weather-display-wifi-watchdog`. |
| `rootfs/etc/systemd/journald.conf.d/90-weather-display-persistent.conf` | The system journal kept on the SD card (`Storage=persistent`, at most 200 MB; 100 MB until 2026-12-13, when it held only ~2.5 days because of the under-voltage warnings), overriding Pi OS's RAM-only journal, so each boot's log survives a restart (added 2026-12-03, after a pulled plug left no record). `journalctl --list-boots` lists the boots; `journalctl -b -1 -e` shows how the previous one ended: systemd's shutdown messages for a clean shutdown, an abrupt stop for a power cut or crash. Ordinary messages reach the card every 5 min (critical ones at once), so a power cut can lose the last few minutes. |
| `rootfs/etc/cloud/cloud-init.disabled` | cloud-init off after provisioning. A fresh card doesn't have this file, so the Imager's first-boot setup still runs. |

## Security model

Modeled on the home-lab camera Pis (home-lab: `packages/lab_cameras/pi/README.md`,
"Security model"); added 2026-12-15.
- **Not reachable from the internet.** The home router drops unsolicited incoming
  traffic, and `nftables.conf` drops anything not from the LAN too, even if a port were
  forwarded. Keep UPnP off on the router and forward no ports to the Pi. The Pi has
  only private (`fd72:…`) and link-local IPv6 addresses, and the firewall admits only
  those ranges. SSH (key-only, no root login) is the only thing listening.
- **Can't reach the internet.** Outgoing traffic is limited to the LAN, DHCP and NTP,
  so a compromised package couldn't call out. The nightly OS upgrade opens web access
  (TCP 80/443) for its own run only. Checked 2026-12-15 after deploying:
  - InfluxDB, DNS, NTP sync and the watchdog's pings worked;
  - an HTTPS connection to deb.debian.org timed out and was logged as
    "weather-display egress blocked";
  - an upgrade run downloaded its package lists, and the maintenance chain was empty
    again afterwards.
- **Safe to change.** `provision.sh` checks the rules (`nft -c`), schedules a rollback
  in 3 min, then loads them. `deploy_display_pi.sh` cancels the rollback only when a
  *new* SSH connection gets through, so a rule that locked SSH out undoes itself.
- **Least privilege.** sudo needs the password, except for `weather-display-os-upgrade`.
  The display runs as `weather-display`, a system user with no login, no home folder
  and no sudo, not as `max`. Its unit is hardened: the filesystem is read-only to it
  except `/dev`, home folders are hidden, `/tmp` is private, and it can't gain
  privileges, change kernel settings, or open sockets other than IPv4/IPv6/local.
  `PrivateDevices` isn't used, since it would hide `/dev/fb0`.
  `systemd-analyze security weather-display` scored the unit 9.2 ("UNSAFE") before
  and 4.4 ("OK") after (2026-12-15); the screen still redraws every minute.
- **Not done:**
  - Devices on the LAN are trusted: anything there may connect to SSH.
  - systemd's per-unit IP filter (`IPAddressAllow`) isn't used. It failed on the camera
    Zeros ("Cannot allocate memory"), and this Pi runs the same ARMv6 kernel line; not
    tried here.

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

## Power
The Pi runs from its own micro-USB supply. The screen sits on the Pi's GPIO header and
had a supply of its own as well. Since 2026-12-01 10:23 that second supply is unplugged
and the screen takes its 5 V through the GPIO header from the Pi's supply (corrected
2026-12-01: earlier notes here said a Pi USB port, which was an assumption). So it
doesn't count against the B+'s 1.2 A limit for USB devices, and the USB power
switching (uhubctl) can't turn it off. The B+ wants a 1.8 A supply (Raspberry Pi
documentation, "Power supply"); the screen, the Pi and the Wi-Fi dongle all draw
through it.

Study method: the user's `rpi-undervoltage` skill (claude-config), which samples
`vcgencmd get_throttled` and counts the kernel's "Undervoltage detected" events.

| Date | Setup | Phase | Samples | Under-voltage | Kernel events | ARM clock |
|---|---|---|---|---|---|---|
| 2026-12-01 | Screen on its own supply, Broadcom dongle, Ethernet in | idle with the display running, 180 s | 317 | 0% | 0 | 700 MHz |
| 2026-12-01 | same | CPU load, 60 s | 95 | 0% | 0 | 699–700 MHz |
| 2026-12-01 | same | Wi-Fi flood, 60 s | not recorded (the dongle stopped; see "Not done yet") | `throttled` still `0x0` afterwards | 0 | — |
| 2026-12-01 | Screen powered through the GPIO header, same Pi supply | switch-over (10:23) | — | event 10:23:53–57 (4 s) | 1 | — |
| 2026-12-01 | same | idle with the display running, 120 s | 211 | 2% (10:25:51–57) | 1 | 699–700 MHz |
| 2026-12-01 | same | CPU load, 60 s | 96 | 0% | 0 | 699–700 MHz |
| 2026-12-01 | same | display + light Wi-Fi pings, 300 s | lost: both SSH links dropped mid-run (cause unknown; no reboot) | — | — | — |
| 2026-12-01 | same | 10:23–13:22, journal only | — | one 4–7 s dip every 120 s | 88 | — |
| 2026-12-01 | same, Wi-Fi radio off (`nmcli radio wifi off`) | 13:23–13:29 | — | none in three 2-minute slots | 0 | — |
| 2026-12-01 | same, radio back on | 13:29–13:32 | — | dips at 13:29:14 (on reconnect) and 13:31:15 | 2 | — |
| 2026-12-01 | same, Wi-Fi off 14:37:55, reconnected 14:38:07 (chosen to fall between slots) | 14:35–14:42 | — | last old-schedule dip 14:37:13; none at the old slots 14:39:15 and 14:41:15; dips at 14:38:07, 14:40:06, 14:42:07 | 3 | — |
| 2026-12-01 | Second supply (the user's "potentially higher-voltage" one; rating and voltage not measured), screen powered through the GPIO header | cold boot 15:00:26 | — | one 10 s dip at 15:01:53, as the dongle started (Wi-Fi connected 15:01:57) | 1 | — |
| 2026-12-01 | same | 15:02–15:22 (300 s sampled at idle, then journal only) | 527 (sampled part) | none until 15:08; then a 4–6 s dip every 120 s at :18–:19 (15:08:19 … 15:20:19) | 7 | 699–700 MHz |

With the screen on the Pi, `throttled` reads `0x50000` from the first event on (under-
voltage and throttling have occurred since boot), so later phases rely on the samples'
"now" bits and the kernel's events. **The dips come from the Wi-Fi dongle:** one every 120 s,
lasting 4–7 s, and none with the radio off. Their timing restarts when the dongle
reconnects: twice (13:29, and 14:38 at a moment chosen between slots) the dips moved to
the reconnect time, to within a second, and stopped at the old slots. So it's a
two-minute timer in the Wi-Fi link, started at connection. Whether the timer is in
the dongle or in the router isn't known: a different dongle on the same router would
tell. After the cold boot on the second supply the dips didn't line up with the
connection (15:01:57; dips at :18–:19 from 15:08 on, none before, no reconnect logged),
so "started at connection" doesn't hold for every case; not explained. Once they
started, the second supply dipped as often as the first, so it doesn't fix this. It's not a scan
the Pi asks for: with NetworkManager's scan logging at TRACE (13:36–13:39) no scan was
requested or reported around a dip. Nor is it traffic: wlan0's packet counters, read
every 0.6 s, showed nothing sent or received just before the flag rose (13:41:13). The
dongle's own roaming is already off (brcmfmac `roamoff=1`). So it's something inside
the dongle's firmware. One fit, unconfirmed: Broadcom's open softmac driver
(brcmsmac, not this dongle's driver) re-calibrates the radio when a counter reaches
`PHY_SW_TIMER_GLACIAL`, 120 [1]. The counter goes up once per call to the PHY watchdog
[2], and the driver's watchdog timer is `TIMER_INTERVAL_WATCHDOG`, 1000 ms [3]. If this
dongle's closed firmware does the same, it can't be turned off from Linux. The flag's
4–7 s is the shortest the kernel can show (it polls), so the dip itself may be much
shorter. Full CPU load caused none. With
the screen on its own supply the same activity caused no dips, so it's the screen's
draw plus the radio's bursts together that take the supply below the threshold. Still to do on this supply: a
cold power-up with the screen on the Pi. Then the same phases with the user's
higher-voltage supplies.

The user accepted these dips (2026-12-01). The kernel's warning for each one is kept off
the screen by `rootfs/etc/sysctl.d/99-weather-display-console.conf` (table above), and
is still logged.

**2026-12-03: much worse, with two outages.** Read from the persistent journal (see the
config table) the evening after the Pi was moved to its new spot, with the screen
mounted upside down. Times are the Pi's (PST). There's no clock chip, so a boot's first
minute or so carries the last saved time, which overlaps the previous boot.
- Boot from ~15:55: under-voltage events rose to 35 per 10 min by 16:30. From 17:06:43
  the flag never cleared (no "Voltage normalised") for ~2½ h, until the journal stopped
  at 19:40:57 with no shutdown messages. Nobody restarted it, so this was most likely a
  brown-out reset (not confirmed).
- Next boot (~19:41 to 22:21): 31–41 events every 10 min for the whole boot (one every
  ~17 s, against one every 120 s on 2026-12-01). Dips lasted 4–10 s mostly, often 15–25
  s, and 373 s right after boot. The display's fetches started timing out at 22:13, and
  the Pi stopped answering on Wi-Fi. NetworkManager logged nothing, and the kernel
  logged nothing about the dongle: the link stayed "connected" but passed no traffic,
  as in the 3-minute stall on 2026-12-02. The user power-cycled it at ~22:21.
- Two minutes into the boot after that: `throttled=0x50005`, under-voltage and CPU
  throttling at that moment.

So the supply as now set up can't carry the Pi, the screen and the dongle, even at the
level accepted on 2026-12-01. That the Wi-Fi stalls come from the dongle browning out
fits the timing but isn't proven: no single dip lines up with 22:13. What changed since
2026-12-01 isn't known yet: the move may have brought a different supply, cable or
extension (to ask the user).

References for this section (Linux source, read 2026-12-01):
1. `drivers/net/wireless/broadcom/brcm80211/brcmsmac/phy/phy_int.h`
   (`#define PHY_SW_TIMER_GLACIAL 120`):
   https://raw.githubusercontent.com/torvalds/linux/master/drivers/net/wireless/broadcom/brcm80211/brcmsmac/phy/phy_int.h
2. `.../brcmsmac/phy/phy_cmn.c`: `wlc_phy_watchdog` starts with `pi->sh->now++;` and
   calls `wlc_phy_cal_perical` once `now - nphy_perical_last >= glacial_timer`:
   https://raw.githubusercontent.com/torvalds/linux/master/drivers/net/wireless/broadcom/brcm80211/brcmsmac/phy/phy_cmn.c
3. `.../brcmsmac/main.c`: `#define TIMER_INTERVAL_WATCHDOG 1000 /* watchdog timer, in
   unit of ms */`. That this timer drives `wlc_phy_watchdog` once per tick wasn't
   checked: https://raw.githubusercontent.com/torvalds/linux/master/drivers/net/wireless/broadcom/brcm80211/brcmsmac/main.c

## Wi-Fi watchdog

Added 2026-12-13, after more "No weather data" screens. What the journal showed for
2026-12-11 to 12-13 (it reached back only that far, being full):
- **Several drops a day** (12 since 12-11): NetworkManager logs "link timed out", and
  the dongle's attempts to rejoin fail with `CTRL-EVENT-ASSOC-REJECT bssid=00:00:00:00:00:00
  status_code=16`. With no router address, these are the dongle's own requests timing
  out, not the router refusing it. Most rejoin within 1–2 min (NetworkManager's reason
  `supplicant-timeout`). Under-voltage is the likely cause but not proven: no single
  dip lines up with a drop.
- **NetworkManager then giving up:** twice, after repeated timeouts, it marked the
  connection failed with reason `no-secrets` (it took the timeouts for a wrong
  password), and stopped retrying altogether. On 2026-12-11 at 20:57 it was the 4th failed
  activation, and nothing more was logged until a restart at 07:13 the next day
  (618 min offline). On 2026-12-13 at 07:41 it gave up after 2, until a restart at 08:05.
  Both times a restart fixed it at once, so the dongle itself was fine.
- A 121-min outage on 12-11 (11:05–13:05) began before the oldest saved log.

Earlier failures the watchdog also covers: the link "connected" but passing no traffic
(2026-12-02 at 12:13; 2026-12-03 from 22:13), and the dongle's firmware dying, which only a
replug fixed (2026-11-30, see "Not done yet").

`weather-display-wifi-watchdog` (header has the details) checks real traffic, a ping
to the router over wlan0, not NetworkManager's state. While the router doesn't answer:
1. at 3 min, `nmcli device connect wlan0`. A manual activation isn't held back by
   the `no-secrets` block.
2. at 8 min, cuts power to USB ports 2–5 for 5 s (writes 1, then 0, to
   `/sys/bus/usb/devices/1-1:1.0/1-1-port2/disable`), as a replug. On the Pi 1 B+
   the internal hub's ports 2–5 share one power switch, controlled by port 2. Port 1
   is the Ethernet chip, and the dongle is on port 5.
   Source: uhubctl's README, read 2026-12-01 (https://github.com/mvp/uhubctl).
   Tested 2026-12-13 12:49: with port 2 switched off, the dongle on port 5 disappeared from
   the bus (`usb 1-1.5: USB disconnect`), which confirms the shared power switch.
   On power-up it came back as a new device and loaded its firmware, and the router
   answered 5 s later.
3. at 15 min, restarts the Pi, at most once per 6 h (the time is kept in
   `/var/lib/weather-display/wifi-watchdog-last-reboot`). Otherwise it starts the steps
   over, so a router outage can't cause a restart loop.

It doesn't help with the short drops that fix themselves: those still show "No weather
data" for a minute or two. Only better power, or a better dongle, can fix those.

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
- **The first spare dongle, a Broadcom BCM43143 (USB ID `0a5c:bd1e`, driver
  `brcmfmac`, firmware from 2014), is better but can't take sustained heavy traffic
  (in use since 2026-12-01; two more spares untested).**
  - Better than the Edimax at bulk sends: 1 MB from the Pi in 12–19 s.
  - Its round trips still spike: in a ping log, 111 of 457 replies took over 0.5 s.
    Two other wireless clients on the LAN spiked at the same times, so part of this
    may be the radio environment rather than the dongle.
  - It stopped passing traffic under a 60 s flood of 1400-byte pings every 20 ms plus a
    download (2026-12-01 06:47, part of the power study below). It still scanned and
    NetworkManager still called it connected, and `throttled` stayed `0x0`, so it wasn't
    under-voltage. Reloading the driver (`modprobe -r brcmfmac`) made wlan0 disappear,
    and resetting the device on the USB bus (de-authorizing and re-authorizing it) didn't
    bring it back. Unplugging and replugging the dongle did (10:22). The flood was far
    heavier than the display's own traffic (a few small queries a minute).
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
  The screen is mounted upside down (since 2026-12-03), so the display software turns
  each frame 180° before writing it (`framebuffer.UPSIDE_DOWN`); the kernel's own boot
  text isn't turned and shows upside down.
- InfluxDB login: `/etc/weather-display/env` (root, mode 600), installed from the repo's
  `.env` by the deploy.
- Security (since 2026-12-15; see "Security model"): the LAN-only firewall is loaded and
  enabled at boot, and the display runs as the no-login user `weather-display` with
  systemd hardening (`systemd-analyze security` 4.4 "OK").
- On Wi-Fi through a USB dongle (wlan0), from the NetworkManager keyfile
  `wifi-<SSID>.nmconnection`, at the fixed address 192.168.0.158 (set by `provision.sh`
  since 2026-12-01, so a dongle swap doesn't move the Pi; gateway and DNS 192.168.0.1).
  The router doesn't know it's taken: reserve it there to be safe. Since 2026-12-01 a
  Broadcom BCM43143 dongle (`brcmfmac`), under test; an Ethernet cable is also plugged
  in for debugging (192.168.0.182 by DHCP), and while it is, the Pi sends its traffic
  over the cable. Since 2026-12-01 the screen takes its power through the GPIO header
  from the Pi's supply, with brief under-voltage dips every 2 minutes (see "Power").
- OS upgrade: run on the new card 2026-11-30 (passwordless sudo rule works; both
  Raspberry Pi origins allowed; nothing to upgrade; the stamp is set). Nightly timer
  enabled (next run 2026-12-01 00:00 PST); its service was started once by hand and
  succeeded. Not yet seen to fire at midnight.
- Raspbian 13 (Trixie), kernel 6.18.60+rpt-rpi-v6, 426 MB RAM visible.
- Screen: ELECROW 5-inch HDMI, 800x480 native. The back of the board reads "5inch HDMI
  Display, 800X480 Pixel, XPT2046 Touch Controller, Rev3.0" (user's photo, 2026-12-01);
  no touch panel is fitted. It plugs onto the Pi's header with a 13x2 socket and takes
  its 5 V from it (see "Power"); it also has a micro-USB power input, now unused. Its
  backlight has a manual ON/OFF slide switch. Elecrow's datasheet for the RR050 family
  (RPA05010R, V1.0, 2025-01-20; its installation photo shows our Rev3.0 board; local
  copy and notes in documentation/datasheets/) lists
  header pin 11 (GPIO17) as "Backlight Control", but on this Rev3.0 board driving it
  high for 10 s and low for 10 s changed nothing (2026-12-01 20:48, the user watching),
  so the Pi can't switch this backlight. GPIO17 is back to an input. Its EDID reads as all `ff` bytes
  (invalid checksum in the kernel log), so 800x480 is forced on the kernel command line
  (`video=HDMI-A-1:800x480M@60`, CVT timings); `/dev/fb0` is `vc4drmfb`.
- Trimmed (see "Trimmed for a Pi 1").
