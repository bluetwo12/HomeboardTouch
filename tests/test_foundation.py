import importlib
import json
import os
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from homeboard_features import event_emoji, photo_file, photo_urls, calendar_window, parse_calendar_month


class Helpers(unittest.TestCase):
    def test_rules(self):
        rules = [{"emoji": "📚", "keywords": ["book club", "bookclub"]},
                 {"emoji": "🎉", "keywords": ["club"]}]
        self.assertEqual(event_emoji("BOOK CLUB: March", rules), "📚")
        self.assertEqual(event_emoji("bookclubber", rules), "")
        self.assertEqual(event_emoji("Untitled", []), "")

    def test_fixed_calendar_month_is_stable(self):
        for day in (1, 14, 28, 31):
            first, weeks, month, end = calendar_window(date(2026, 12, day), {})
            self.assertEqual((first, weeks, month), (date(2026, 11, 29), 5, date(2026, 12, 1)))
            self.assertGreaterEqual(end, date(2027, 1, 3))
        first, weeks, month, _ = calendar_window(date(2027, 1, 1), {})
        self.assertEqual((first, weeks, month), (date(2026, 12, 27), 6, date(2027, 1, 1)))

    def test_fixed_month_week_starts_and_row_counts(self):
        self.assertEqual(calendar_window(date(2026, 2, 15), {})[:3],
                         (date(2026, 2, 1), 4, date(2026, 2, 1)))
        self.assertEqual(calendar_window(date(2026, 2, 15), {"week_start":"monday"})[:3],
                         (date(2026, 1, 26), 5, date(2026, 2, 1)))
        self.assertEqual(calendar_window(date(2026, 5, 15), {})[:3],
                         (date(2026, 4, 26), 6, date(2026, 5, 1)))
        self.assertEqual(calendar_window(date(2028, 2, 29), {"week_start":"monday"})[:3],
                         (date(2028, 1, 31), 5, date(2028, 2, 1)))

    def test_rolling_calendar_and_agenda_horizon(self):
        today = date(2026, 12, 28)
        first, weeks, month, end = calendar_window(today, {"view_mode":"rolling","weeks":4})
        self.assertEqual((first,weeks,month,end), (date(2026,12,27),4,None,date(2027,1,24)))
        self.assertEqual(calendar_window(today, {"weeks":4})[3], end)

    def test_explicit_month_window_and_limits(self):
        today = date(2026,12,28)
        for key, expected in [
            ("2026-02",(date(2026,2,1),4,date(2026,2,1),date(2026,3,1))),
            ("2027-01",(date(2026,12,27),6,date(2027,1,1),date(2027,2,7))),
        ]:
            selected = parse_calendar_month(key,today)
            self.assertEqual(calendar_window(today,{"view_mode":"rolling"},selected),expected)
        for key in ("2024-12","2028-12"):
            self.assertEqual(parse_calendar_month(key,today).isoformat(),key+"-01")
        for key in ("2024-11","2029-01","2026-13","2026-1","oops","2026-12-01"):
            with self.assertRaises(ValueError):
                parse_calendar_month(key,today)

    def test_photos(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "photos"
            root.mkdir()
            (root / "A B.JPG").write_bytes(b"image")
            (root / "secret.json").write_text("private")
            (root / "fake.svg").write_text("<svg/>")
            (root / "nested").mkdir()
            if os.name != "nt":
                (root / "link.jpg").symlink_to(root / "secret.json")
            self.assertEqual(photo_urls(root), ["/api/photos/A%20B.JPG"])
            for name in ["../secret.json", "/etc/passwd", "secret.json", "link.jpg", "fake.svg", "nested"]:
                self.assertIsNone(photo_file(root, name))


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        config = json.loads(Path("config.example.json").read_text())
        config["calendar"]["fun_holidays"] = False
        config["calendar"]["feeds"] = [{"name": "Family", "color": "#345678", "url": "https://example.invalid/events.ics"}]
        config["display"]["screensaver"]["enabled"] = True
        (cls.root / "config.json").write_text(json.dumps(config))
        (cls.root / "photos").mkdir()
        (cls.root / "photos" / "test.jpg").write_bytes(b"photo")
        with patch.dict(os.environ, {"HOMEBOARD_DATA_DIR": str(cls.root)}):
            cls.app = importlib.import_module("server")
        cls.server = cls.app.Server(("127.0.0.1", 0), cls.app.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.tmp.cleanup()

    def fetch(self, path):
        with urlopen(self.base + path, timeout=5) as resp:
            return resp.read()

    def test_storage_and_legacy_endpoints(self):
        self.assertEqual(self.app.TOKENS_FILE, self.root / "tokens.json")
        self.assertEqual(self.app.PACKAGES_FILE, self.root / "packages.json")
        self.app.save_token("test", {"access_token": "example"})
        self.assertEqual(self.app.load_tokens()["test"]["access_token"], "example")
        self.assertIn(b"Homeboard", self.fetch("/"))
        self.assertIn(b"event-dialog", self.fetch("/"))
        self.assertEqual(json.loads(self.fetch("/api/packages")), {"enabled": False, "packages": []})
        self.assertFalse(json.loads(self.fetch("/api/sleep"))["asleep"])
        self.assertNotIn(b"client_secret", self.fetch("/api/config"))

    def test_photo_routes(self):
        self.assertEqual(json.loads(self.fetch("/api/photos")), {"photos": ["/api/photos/test.jpg"]})
        self.assertEqual(self.fetch("/api/photos/test.jpg"), b"photo")
        for path in ["/api/photos/%2e%2e%2fconfig.json", "/api/photos/config.json", "/api/photos/missing.jpg"]:
            with self.assertRaises(HTTPError) as e:
                self.fetch(path)
            self.assertEqual(e.exception.code, 404)
        with patch.dict(self.app.CONFIG["display"]["screensaver"], {"enabled": False}):
            with self.assertRaises(HTTPError) as e:
                self.fetch("/api/photos")
            self.assertEqual(e.exception.code, 404)

    def test_calendar_with_recurring_and_all_day_events(self):
        start = date.today()
        end = start + timedelta(days=1)
        ics = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Test//EN",
                           "BEGIN:VEVENT", "UID:test@example", "DTSTAMP:20200101T000000Z",
                           f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
                           f"DTEND;VALUE=DATE:{end:%Y%m%d}", "SUMMARY:Book Club",
                           "RRULE:FREQ=DAILY;COUNT=2", "END:VEVENT", "END:VCALENDAR", ""])
        with patch.object(self.app, "http", return_value=(200, ics)):
            result = self.app.fetch_calendar()
        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["events"]), 2)
        event = result["events"][0]
        self.assertEqual(event["title"], "Book Club")
        self.assertEqual(event["emoji"], "📚")
        self.assertEqual(event["calendar"], "Family")
        self.assertEqual(event["startDate"], start.isoformat())
        self.assertEqual(event["endDate"], end.isoformat())
        self.assertTrue(event["allDay"])


if __name__ == "__main__":
    unittest.main()
