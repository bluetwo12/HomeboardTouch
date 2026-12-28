# Dedicated wall touchscreen

HomeboardTouch is a browser app. With Unraid hosting the backend and photos, the
touchscreen device only runs Chromium. A 4 GB Raspberry Pi 4 is sufficient;
a 4 GB Pi 5 gives extra headroom if buying new at a comparable price.
Choose a 23.8–24 inch 1920×1080 IPS projected-capacitive multitouch monitor,
with HDMI for video, USB for touch and VESA (usually 100×100 mm) for wall
mounting. For example, the ViewSonic TD2465 lists HDMI, USB-B upstream and
100×100 VESA; confirm touchscreen support on Raspberry Pi OS/ARM before buying
or use a retailer with a suitable return policy. No physical monitor combination
has yet been tested with HomeboardTouch.

- Pi 4: 5V/3A (15W) USB-C PSU; a ventilated/passively cooled case.
- Pi 5: official 27W USB-C PSU and fan case or active cooler.
- 32–64 GB high-endurance microSD, Raspberry Pi OS 64-bit Desktop.
- Micro-HDMI-to-HDMI cable from Pi to screen; separate USB-A-to-USB-B
  (or the monitor's required upstream connector) for touch.
- Ethernet if convenient, otherwise Wi-Fi. A VESA wall mount rated for the
  screen and room for power/video/touch cables. Keep cooling vents uncovered.

On an already configured Pi Desktop, open the private Homeboard HTTPS URL in
Chromium with `/?kiosk=1`. Enable a persistent browser profile if starting
Chromium directly, so the household session survives browser restarts.
For example (replace the example host):

    chromium --kiosk --no-first-run --user-data-dir="$HOME/.homeboard-kiosk" 'https://homeboard.example/?kiosk=1'

Set the Pi's display configuration to 1920×1080 landscape and test finger
taps, scrolling, input keyboard, slideshow, and display sleep. Set browser
zoom for comfortable legibility. Protect the kiosk profile and use private
network access. The original kiosk.sh watchdog is designed for a local Pi
backend; remote Unraid watchdog, actual monitor power scheduling and
tap-to-wake are not yet implemented/tested on a Pi.
