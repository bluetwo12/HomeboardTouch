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

## Pi 5 / Raspberry Pi OS Desktop (Wayland)

Use the dedicated kiosk profile (not incognito). The built-in keyboard is on
by default for `/?kiosk=1`, including the sign-in page. Tap any text box,
use the keys, and tap **Done** to hide it. On other browsers it defaults off.
Change it under **Settings → Touchscreen on this device** or on the login
page. The preference is stored only on that browser. The keyboard does not
operate inside third-party camera iframes, system prompts or native date
pickers.

Before setting autostart, confirm Raspberry Pi OS boots into the desktop with
auto-login, and turn off OS screen blanking (use the desktop preferences or
`sudo raspi-config`). Let Homeboard's in-app screensaver handle idle display.
Physical monitor power scheduling is separate and is not provided by this setup.

From an SSH session as the kiosk desktop user:

```sh
mkdir -p ~/.config/labwc
if [ ! -e ~/.config/labwc/autostart ]; then
  if [ -f /etc/xdg/labwc/autostart ]; then
    cp /etc/xdg/labwc/autostart ~/.config/labwc/autostart
  else
    touch ~/.config/labwc/autostart
  fi
fi
line='(sleep 8; chromium --ozone-platform=wayland --kiosk --no-first-run --noerrdialogs --user-data-dir="$HOME/.homeboard-kiosk" "https://homeboard.example/?kiosk=1") &'
grep -Fqx "$line" ~/.config/labwc/autostart || printf '\n%s\n' "$line" >> ~/.config/labwc/autostart
```

Replace the example hostname before running. Do not duplicate a pre-existing
Chromium startup command. This preserves the existing profile, desktop
autostart entries and session cookie (until the server session expires). Reboot
to test. Chromium uses the Wayland desktop environment from Labwc autostart.

For a manual refresh via SSH:

```sh
XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 wtype -k F5
```

Use [HANDS-FREE.md](HANDS-FREE.md) to install and test the separate local
microphone helper. Audio playback and hardware behavior must be verified on
the installed Pi. Tap the photo/weather screensaver to return to the dashboard.

## Typing into embedded Blue Iris

The normal Homeboard keyboard cannot access inputs inside another origin's
iframe. For the dedicated Pi only, the optional camera keyboard helper uses
Wayland's `wtype` to type literal text. It requires a separate private pairing
key and does not require the microphone helper or any Python packages.
The text is masked, immediately cleared from the editor, never logged or sent
to the Homeboard server, and sent only to a loopback-only service on the Pi.
Never expose port 8766 to the LAN, public internet or a reverse proxy.

On the Pi, use the repository checkout (replace the path if different):

```sh
sudo apt install -y wtype
cd ~/homeboardtouch-wake
git pull --ff-only origin development
bash pi/install-camera-keyboard.sh https://homeboard.example
```

Change the origin to your exact dashboard HTTPS address before installing.
If Wayland is not `wayland-0`, use the verified socket name. The service runs
as the same non-root user as Chromium. The `camera-key` file is separate from
the wake-word key and must remain private.

Open Cameras → View here → Keyboard. Tap the pairing key field and, through
SSH, enter the key locally without printing it:

```sh
tr -d '\n' < ~/.config/homeboard/camera-key | XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 wtype -
```

Tap Connect keyboard; approve the browser's loopback/local network permission
if prompted. Enter the username or password into the masked Homeboard text
field, tap Type into cameras, then tap the exact intended Blue Iris field in
the five-second countdown. Typing cancels if the iframe is not focused, the
camera is closed or the page becomes hidden. Do not switch windows while text
is being sent; the local helper types into the foreground field, not into a
known DOM input. It cannot verify which input you select inside Blue Iris.
It sends literal printable characters only (no Enter, Tab or form submission).
Tap the Blue Iris sign-in button yourself. Pairing lasts only for the page.
This is an opt-in alternative to typing credentials directly with a physical
keyboard; it cannot operate a third-party page opened in another tab.

Disable the helper any time: `systemctl --user disable --now homeboard-camera-keyboard`.
