import json
import os
from pathlib import Path
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import tempfile
import threading
import unittest
from unittest.mock import patch

from pi.device_maintenance import handler_for, local_pin, kiosk_processes, reboot_pi


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.actions = []
        self.origin = "https://homeboard.example"
        self.pin = "01234567"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(
            self.origin, self.pin, lambda: {"temperature_c": 44},
            lambda: self.actions.append("exit"), lambda: self.actions.append("reboot")))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self, path, data=None, **overrides):
        headers = {"Origin": self.origin, "Host": "127.0.0.1:8767",
                   "Content-Type": "application/json", "X-Homeboard-Maintenance-Pin": self.pin}
        headers.update(overrides)
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request("POST", path, json.dumps({} if data is None else data), headers)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read()), dict(resp.getheaders())
        finally:
            conn.close()

    def test_only_pin_protected_fixed_actions(self):
        self.assertEqual(self.post("/status")[1], {"device": {"temperature_c": 44}})
        self.assertEqual(self.post("/exit")[0], 200)
        self.assertEqual(self.post("/reboot")[0], 200)
        self.assertEqual(self.actions, ["exit", "reboot"])
        for path in ("/exec", "/type", "/reboot?now=true", "/"):
            self.assertEqual(self.post(path)[0], 404)
        self.assertEqual(self.post("/exit", {"cmd": "no"})[0], 400)
        for overrides in ({"Origin":"https://other.example"}, {"Host":"wrong"}, {"Origin":""}):
            result = self.post("/exit", **overrides)
            self.assertEqual(result[0], 403)
            self.assertNotIn("Access-Control-Allow-Origin", result[2])
        self.assertEqual(self.actions, ["exit", "reboot"])

    def test_pin_lockout(self):
        for i in range(4):
            self.assertEqual(self.post("/exit", **{"X-Homeboard-Maintenance-Pin":"00000000"})[0], 403)
        self.assertEqual(self.post("/exit", **{"X-Homeboard-Maintenance-Pin":"00000000"})[0], 429)
        self.assertEqual(self.post("/exit")[0], 429)
        self.assertEqual(self.actions, [])

    def test_pin_file_private_and_stable(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "pin"
            pin = local_pin(path)
            self.assertRegex(pin, r"^[0-9]{8}$")
            self.assertEqual(local_pin(path), pin)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            os.chmod(path, 0o644)
            with self.assertRaises(ValueError):
                local_pin(path)

    def test_only_dedicated_kiosk_process(self):
        with tempfile.TemporaryDirectory() as d:
            proc = Path(d)
            profile = Path("/home/pi/.homeboard-kiosk")
            args = ["chromium", "--kiosk", f"--user-data-dir={profile}"]
            for pid, argv, exe in (
                (1, args, "/usr/bin/chromium"),
                (2, args + ["--type=renderer"], "/usr/bin/chromium"),
                (3, ["chromium", "--kiosk", "--user-data-dir=/tmp/other"], "/usr/bin/chromium"),
                (4, args, "/usr/bin/python"),
                (5, args[0:1] + args[2:], "/usr/bin/chromium"),
            ):
                directory = proc / str(pid)
                directory.mkdir()
                (directory / "cmdline").write_bytes(("\0".join(argv) + "\0").encode())
                (directory / "exe").symlink_to(exe)
            self.assertEqual(list(kiosk_processes(profile, proc)), [1])

    def test_reboot_approved_command_only(self):
        with patch("pi.device_maintenance.subprocess.run") as run:
            reboot_pi()
            self.assertEqual(run.call_args.args[0], ["systemctl", "--no-ask-password", "reboot"])
            self.assertTrue(run.call_args.kwargs["check"])
            self.assertNotIn("shell", run.call_args.kwargs)
            run.side_effect = OSError
            with self.assertRaises(RuntimeError):
                reboot_pi()
