#!/bin/sh
# Run as the Raspberry Pi kiosk desktop user, not root.
set -eu
if [ "$(id -u)" = 0 ]; then
    echo "Run as the Pi desktop user, not root." >&2
    exit 1
fi
origin=${1:-}
case "$origin" in https://*) ;; *) echo "Pass the exact HTTPS dashboard origin." >&2; exit 1 ;; esac
case "${origin#https://}" in ""|*[!a-zA-Z0-9.:-]*) echo "Use the HTTPS origin without a path." >&2; exit 1 ;; esac
helper="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/device_maintenance.py"
case "$helper:$HOME" in *[!a-zA-Z0-9_./:-]*) echo "Use a checkout and home path without spaces or special characters." >&2; exit 1 ;; esac
test -f "$helper"
chromium="$(command -v chromium)"
case "$chromium" in ""|*[!a-zA-Z0-9_./-]*) echo "Chromium not found." >&2; exit 1 ;; esac
mkdir -p "$HOME/.config/systemd/user" "$HOME/.local/share/applications" "$HOME/Desktop"
cat > "$HOME/.config/systemd/user/homeboard-device-maintenance.service" <<UNIT
[Unit]
Description=Homeboard local Pi maintenance

[Service]
ExecStart=/usr/bin/python3 $helper --origin $origin
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT
launcher="$HOME/.local/share/applications/homeboard-kiosk.desktop"
cat > "$launcher" <<DESKTOP
[Desktop Entry]
Type=Application
Name=HomeBoardTouch
Comment=Return to the family dashboard
Exec=$chromium --ozone-platform=wayland --kiosk --no-first-run --noerrdialogs --user-data-dir=$HOME/.homeboard-kiosk "$origin/?kiosk=1"
Icon=web-browser
Terminal=false
Categories=Utility;
DESKTOP
cp "$launcher" "$HOME/Desktop/HomeBoardTouch.desktop"
chmod +x "$HOME/Desktop/HomeBoardTouch.desktop"
systemctl --user daemon-reload
systemctl --user enable homeboard-device-maintenance
systemctl --user restart homeboard-device-maintenance
systemctl --user is-active homeboard-device-maintenance
echo "To see your private eight-digit maintenance PIN on the Pi, run:"
echo 'cat ~/.config/homeboard/maintenance-pin'
echo "Keep the PIN private. Enter it in HomeBoardTouch → Settings → Device maintenance."
