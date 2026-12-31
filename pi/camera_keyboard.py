#!/usr/bin/env python3
"""Opt-in localhost-only literal text entry for the Pi's foreground Wayland field."""
import argparse
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HOST = "127.0.0.1"
PORT = 8766

def pairing_key(path):
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
    except FileExistsError:
        pass
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Pairing key must be a private regular file owned by the kiosk user.")
    key = path.read_text().strip()
    if len(key) < 24 or not key.isascii():
        raise ValueError("Invalid pairing key.")
    return key

def valid_text(value):
    # No control keys, tabs, newlines or shell arguments; never submit a form.
    return isinstance(value, str) and 1 <= len(value) <= 256 and value.isprintable()

def type_literal(text):
    subprocess.run(["wtype", "-"], input=text.encode("utf-8"), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)

def handler_for(origin, key, typer=type_literal):
    lock = threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never log camera credentials or requests.
        def allowed(self):
            return self.headers.get("Origin") == origin and self.headers.get("Host") == f"{HOST}:{PORT}"
        def reply(self, status, data=None):
            body = json.dumps(data or {}).encode()
            self.send_response(status)
            if self.allowed():
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Homeboard-Keyboard-Key")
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
            self.reply(200 if self.allowed() and self.path in ("/check", "/type") else 403)
        def do_POST(self):
            supplied = self.headers.get("X-Homeboard-Keyboard-Key", "")
            if not self.allowed() or not supplied.isascii() or not hmac.compare_digest(supplied, key):
                return self.reply(403, {"error": "Incorrect keyboard pairing key or origin."})
            if self.path not in ("/check", "/type") or self.headers.get_content_type() != "application/json":
                return self.reply(404, {"error": "Unknown keyboard request."})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096:
                    raise ValueError
                self.connection.settimeout(3)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError
                if self.path == "/check":
                    if data != {}:
                        raise ValueError
                    return self.reply(200, {"ready": True})
                if set(data) != {"text"} or not valid_text(data["text"]):
                    raise ValueError
            except (ValueError, TypeError, OSError):
                return self.reply(400, {"error": "Use 1–256 printable characters, without control keys."})
            if not lock.acquire(blocking=False):
                return self.reply(409, {"error": "Keyboard is busy. Try again."})
            try:
                typer(data["text"])
                return self.reply(200, {"typed": True})
            except (OSError, subprocess.SubprocessError):
                return self.reply(503, {"error": "Local typing failed. Check wtype and the Pi Wayland session."})
            finally:
                lock.release()
    return Handler

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Exact Homeboard HTTPS origin, no trailing slash")
    parser.add_argument("--key-file", default="~/.config/homeboard/camera-key")
    args = parser.parse_args()
    parts = urlsplit(args.origin)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        parser.error("Use the exact HTTPS Homeboard origin, without a trailing slash.")
    if not shutil.which("wtype"):
        parser.error("Install wtype first.")
    key = pairing_key(args.key_file)
    server = ThreadingHTTPServer((HOST, PORT), handler_for(args.origin, key))
    print(f"Camera keyboard ready on {HOST}:{PORT}. Pairing key file: {Path(args.key_file).expanduser()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
