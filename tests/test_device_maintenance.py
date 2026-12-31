import json
import os
from pathlib import Path
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import tempfile
import threading
import unittest
from unittest.mock import patch

from pi.device_maintenance import handler_for, kiosk_processes, reboot_pi


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.actions = []
        self.origin = "https://homeboard.example"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(
            self.origin, lambda: {"temperature_c": 44},
            lambda: self.actions.append("exit"), lambda: self.actions.append("reboot")))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self, path, data=None, **overrides):
        headers = {"Origin": self.origin, "Host": "127.0.0.1:8767",
                   "Content-Type": "application/json", "X-Homeboard-Maintenance": "1"}
        headers.update(overrides)
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request("POST", path, json.dumps({} if data is None else data), headers)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read()), dict(resp.getheaders())
        finally:
            conn.close()

    def test_only_origin_restricted_fixed_actions(self):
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

    def test_header_and_json_required(self):
        for headers in (
            {"X-Homeboard-Maintenance": ""},
            {"X-Homeboard-Maintenance": "wrong"},
            {"Content-Type": "text/plain"},
        ):
            self.assertIn(self.post("/reboot", **headers)[0], (403, 404))
        self.assertEqual(self.post("/reboot", {"command": "not allowed"})[0], 400)
        self.assertEqual(self.actions, [])

    def test_only_dedicated_kiosk_process(self):
        with tempfile.TemporaryDirectory() as d:
            proc = Path(d)
            profile = Path("/home/pi/.homeboard-kiosk")
            args = ["chromium", "--kiosk", f"--user-data-dir={profile}"]
            for pid, argv, exe, comm, uid in (
                (1, args, "/usr/bin/chromium", "chromium", os.getuid()),
                (2, args + ["--type=renderer"], "/usr/bin/chromium", "chromium", os.getuid()),
                (3, ["chromium", "--kiosk", "--user-data-dir=/tmp/other"], "/usr/bin/chromium", "chromium", os.getuid()),
                (4, args, "/usr/bin/python", "chromium", os.getuid()),
                (5, args[0:1] + args[2:], "/usr/bin/chromium", "chromium", os.getuid()),
                (6, args, "/usr/bin/chromium", "chromium", os.getuid()),
                (7, args, "/usr/bin/chromium", "chromium", os.getuid()+1),
                (8, args, "/usr/bin/chromium", "python", os.getuid()),
                (9, ["python"]+args[1:], "/usr/bin/chromium", "chromium", os.getuid()),
            ):
                directory = proc / str(pid)
                directory.mkdir()
                (directory / "status").write_text(f"Name: {comm}\nUid: {uid} {uid} {uid} {uid}\n")
                (directory / "comm").write_text(comm+"\n")
                (directory / "cmdline").write_bytes(("\0".join(argv) + "\0").encode())
                (directory / "exe").symlink_to(exe)
            # Pi Chromium rewrites /proc/PID/cmdline as a single process
            # title. Match the exact kiosk profile even in that representation.
            for pid, title in (
                (10, f"/usr/lib/chromium/chromium --ozone-platform=wayland --kiosk --user-data-dir={profile} https://homeboard.example/?kiosk=1"),
                (11, f"/usr/lib/chromium/chromium --kiosk --user-data-dir={profile}-other"),
                (12, f"/usr/lib/chromium/chromium --kiosk --user-data-dir={profile} --type=renderer"),
                (13, f"/usr/lib/chromium/chromium --user-data-dir={profile}"),
            ):
                directory = proc / str(pid)
                directory.mkdir()
                uid = os.getuid()
                (directory / "status").write_text(f"Name: chromium\nUid: {uid} {uid} {uid} {uid}\n")
                (directory / "comm").write_text("chromium\n")
                (directory / "cmdline").write_bytes((title+"\0"*10).encode())
                (directory / "exe").symlink_to("/usr/lib/chromium/chromium")
            self.assertEqual(sorted(kiosk_processes(profile, proc)), [1, 6, 10])
            readlink = os.readlink
            def protected_exe(path):
                if Path(path).parent.name in {"6", "7", "8", "9"}:
                    raise PermissionError("Chromium is non-dumpable")
                return readlink(path)
            with patch("pi.device_maintenance.os.readlink", side_effect=protected_exe):
                self.assertEqual(sorted(kiosk_processes(profile, proc)), [1, 6, 10])

    def test_reboot_approved_command_only(self):
        with patch("pi.device_maintenance.subprocess.run") as run:
            reboot_pi()
            self.assertEqual(run.call_args.args[0], ["systemctl", "--no-ask-password", "reboot"])
            self.assertTrue(run.call_args.kwargs["check"])
            self.assertNotIn("shell", run.call_args.kwargs)
            run.side_effect = OSError
            with self.assertRaises(RuntimeError):
                reboot_pi()
