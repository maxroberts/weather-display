"""weather-display: show current weather readings on a Raspberry Pi 1 B+ with a 5-inch screen.

Summary:
    The package that will run on the display Pi. It is empty for now: stage 1 sets up the
    repo and the Pi's OS (hardware/display_pi, scripts/deploy_display_pi.sh).

Details:
    Planned role (documentation/PLAN.md, documentation/os_and_display_approach.md): every
    minute, query InfluxDB's HTTP API for the current readings, draw them with Pillow,
    and write the picture to the HDMI screen's framebuffer (/dev/fb0). No Grafana,
    desktop or browser is involved. On the Pi it will run on the
    system python3 with apt packages (python3-pil), not under uv, since ARMv6 wheels
    would have to be compiled on the Pi. So it must stay stdlib + Pillow only.
"""
