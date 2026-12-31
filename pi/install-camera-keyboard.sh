#!/bin/sh
# Run as the kiosk desktop user, through SSH or a desktop terminal. No sudo service.
set -eu
if [ "$(id -u)" = 0 ]; then
    echo "Run as the Pi desktop user, not root." >&2
    exit 1
fi
origin=${1:-}
display=${2:-wayland-0}
helper="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/camera_keyboard.py"
# Refuse anything that could be interpreted as a systemd unit-file directive.
case "$origin" in https://*) ;; *) echo "Pass the exact HTTPS dashboard origin." >&2; exit 1 ;; esac
case "${origin#https://}" in ""|*[!a-zA-Z0-9.:-]*) echo "Use only the HTTPS origin, without a path." >&2; exit 1 ;; esac
case "$display" in wayland-[0-9]*) ;; *) echo "Use a Wayland socket such as wayland-0." >&2; exit 1 ;; esac
case "$display" in *[!a-zA-Z0-9-]*) exit 1 ;; esac
case "$helper" in *[!a-zA-Z0-9_./-]*) echo "Use a checkout path without spaces or special characters." >&2; exit 1 ;; esac
command -v wtype >/dev/null || { echo "Install wtype: sudo apt install -y wtype" >&2; exit 1; }
test -f "$helper"
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/homeboard-camera-keyboard.service" <<UNIT
[Unit]
Description=Homeboard local camera keyboard helper

[Service]
Environment=WAYLAND_DISPLAY=$display
Environment=XDG_RUNTIME_DIR=%t
ExecStart=/usr/bin/python3 $helper --origin $origin
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable homeboard-camera-keyboard
systemctl --user restart homeboard-camera-keyboard
systemctl --user is-active homeboard-camera-keyboard
