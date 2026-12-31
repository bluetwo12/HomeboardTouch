#!/usr/bin/env python3
"""PIN-protected, loopback-only maintenance for the dedicated Pi kiosk profile."""
import argparse
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HOST = "127.0.0.1"
PORT = 8767
ACTIONS = {"/status", "/exit", "/reboot"}
PIN_PATTERN = re.compile(r"[0-9]{8}", re.ASCII)


def local_pin(path):
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as f:
            f.write(f"{secrets.randbelow(100_000_000):08d}\n")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Maintenance PIN must be a private regular file owned by the desktop user.")
    pin = path.read_text().strip()
    if not PIN_PATTERN.fullmatch(pin):
        raise ValueError("Maintenance PIN must be eight digits.")
    return pin


def output(args):
    try:
        return subprocess.run(args, check=True, capture_output=True, text=True,
                              timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def device_status():
    data = {"temperature_c": None, "memory_total_mb": None, "memory_used_mb": None,
            "wifi": {"ssid": None, "signal_dbm": None, "frequency_mhz": None},
            "ip": None}
    try:
        data["temperature_c"] = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        pass
    try:
        mem = dict((k, int(v)) for k, v in re.findall(
            r"^(MemTotal|MemAvailable):\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M))
        data["memory_total_mb"] = round(mem["MemTotal"] / 1024)
        data["memory_used_mb"] = round((mem["MemTotal"] - mem["MemAvailable"]) / 1024)
    except (OSError, ValueError, KeyError):
        pass
    link = output(["iw", "dev", "wlan0", "link"])
    for name, pattern, convert in (
        ("ssid", r"^\s*SSID: (.+)$", str),
        ("signal_dbm", r"^\s*signal: (-?\d+) dBm", int),
        ("frequency_mhz", r"^\s*freq: (\d+)", int),
    ):
        match = re.search(pattern, link, re.M)
        if match:
            data["wifi"][name] = convert(match.group(1))
    address = re.search(r"\binet (\d+\.\d+\.\d+\.\d+)/", output(["ip", "-4", "-o", "addr", "show", "dev", "wlan0"]))
    if address:
        data["ip"] = address.group(1)
    return data


def kiosk_processes(profile, proc=Path("/proc")):
    """Match only same-user Chromium browser parents in the dedicated kiosk profile."""
    profile_arg = f"--user-data-dir={profile}"
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            args = (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")
            exe = Path(os.readlink(entry / "exe")).name
            if (exe in {"chromium", "chrome", "chromium-browser"} and
                    "--kiosk" in args and profile_arg in args and
                    not any(a.startswith("--type=") for a in args)):
                yield int(entry.name)
        except OSError:
            continue


def exit_kiosk():
    pids = list(kiosk_processes(Path.home() / ".homeboard-kiosk"))
    if not pids:
        raise RuntimeError("No running Chromium kiosk with the dedicated Homeboard profile was found.")
    for pid in pids:
        os.kill(pid, signal.SIGTERM)


def reboot_pi():
    # Use the normal OS authorization policy; never install passwordless sudo rules.
    try:
        subprocess.run(["systemctl", "--no-ask-password", "reboot"], check=True,
                       capture_output=True, timeout=8)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("The Pi denied the reboot or the command failed. Use SSH: sudo reboot.") from None


def handler_for(origin, pin, status=device_status, exit_action=exit_kiosk, reboot_action=reboot_pi):
    lock = threading.Lock()
    failed = 0
    locked_until = 0.0
    action_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *args):
            pass  # Never log PINs.

        def allowed(self):
            return self.headers.get("Origin") == origin and self.headers.get("Host") == f"{HOST}:{PORT}"

        def reply(self, status_code, data=None):
            body = json.dumps(data or {}).encode()
            self.send_response(status_code)
            if self.allowed():
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Homeboard-Maintenance-Pin")
                self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_OPTIONS(self):
            self.reply(200 if self.allowed() and self.path in ACTIONS else 403)

        def do_POST(self):
            nonlocal failed, locked_until
            if not self.allowed():
                return self.reply(403, {"error": "Incorrect device origin."})
            if self.path not in ACTIONS or self.headers.get_content_type() != "application/json":
                return self.reply(404, {"error": "Unknown maintenance request."})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 64 or json.loads(self.rfile.read(length)) != {}:
                    raise ValueError
            except (ValueError, TypeError, OSError):
                return self.reply(400, {"error": "Invalid maintenance request."})
            supplied = self.headers.get("X-Homeboard-Maintenance-Pin", "")
            with lock:
                now = time.monotonic()
                if now < locked_until:
                    return self.reply(429, {"error": "Too many incorrect PINs. Wait five minutes."})
                if not PIN_PATTERN.fullmatch(supplied) or not hmac.compare_digest(supplied, pin):
                    failed += 1
                    if failed >= 5:
                        failed = 0
                        locked_until = now + 300
                        return self.reply(429, {"error": "Too many incorrect PINs. Wait five minutes."})
                    return self.reply(403, {"error": "Incorrect maintenance PIN."})
                failed = 0
            if not action_lock.acquire(blocking=False):
                return self.reply(409, {"error": "Another maintenance request is running."})
            try:
                if self.path == "/status":
                    return self.reply(200, {"device": status()})
                if self.path == "/exit":
                    exit_action()
                else:
                    reboot_action()
                return self.reply(200, {"ok": True})
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                return self.reply(503, {"error": str(exc) if isinstance(exc, RuntimeError) else "Local maintenance action failed."})
            finally:
                action_lock.release()
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--pin-file", default="~/.config/homeboard/maintenance-pin")
    args = parser.parse_args()
    parts = urlsplit(args.origin)
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.path or parts.query or parts.fragment):
        parser.error("Use the exact HTTPS dashboard origin, without a path.")
    pin = local_pin(args.pin_file)
    with ThreadingHTTPServer((HOST, PORT), handler_for(args.origin, pin)) as server:
        print(f"Homeboard maintenance ready on {HOST}:{PORT}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
