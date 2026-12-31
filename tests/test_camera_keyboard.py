import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from pi.camera_keyboard import handler_for, pairing_key, type_literal, valid_text

class CameraKeyboardTests(unittest.TestCase):
    def setUp(self):
        self.received = []
        self.origin = "https://homeboard.example"
        self.key = "test-key-for-keyboard-123456789"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                            handler_for(self.origin, self.key, self.received.append))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self, path, data, **overrides):
        headers = {"Origin": self.origin, "Host": "127.0.0.1:8766",
                   "Content-Type": "application/json", "X-Homeboard-Keyboard-Key": self.key}
        headers.update(overrides)
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request("POST", path, json.dumps(data), headers)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read()), dict(resp.getheaders())
        finally:
            conn.close()

    def test_origin_key_host_and_literal_text(self):
        self.assertEqual(self.post("/check", {})[0], 200)
        self.assertEqual(self.post("/type", {"text":"p@ss'word ; $(echo literal)"})[0], 200)
        self.assertEqual(self.received, ["p@ss'word ; $(echo literal)"])
        for overrides in ({"Origin":"https://other.example"}, {"Host":"evil.example"},
                          {"X-Homeboard-Keyboard-Key":"wrong"}):
            status, _, headers = self.post("/type", {"text":"no"}, **overrides)
            self.assertEqual(status, 403)
            self.assertNotIn("no", self.received)
            if "Origin" in overrides or "Host" in overrides:
                self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_invalid_requests(self):
        for data in ({"text":""}, {"text":"a\nb"}, {"text":"a\tb"}, {"text":"a\x00b"},
                     {"text":"a"*257}, {"text":123}, {"text":"x","key":"Return"}, []):
            self.assertEqual(self.post("/type", data)[0], 400)
        self.assertEqual(self.post("/execute", {"text":"no"})[0], 404)
        self.assertEqual(self.received, [])

    def test_private_pairing_key(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "key"
            key = pairing_key(path)
            self.assertGreaterEqual(len(key), 24)
            self.assertEqual(key, pairing_key(path))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            os.chmod(path, 0o644)
            with self.assertRaises(ValueError):
                pairing_key(path)

    def test_stdin_only(self):
        with patch("pi.camera_keyboard.subprocess.run") as run:
            type_literal("-M ctrl; éléphant")
            args, kwargs = run.call_args
            self.assertEqual(args[0], ["wtype", "-"])
            self.assertEqual(kwargs["input"], "-M ctrl; éléphant".encode())
            self.assertNotIn("shell", kwargs)
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertTrue(valid_text("user name"))
        self.assertFalse(valid_text("control\n"))
