"""Homeboard: a small self-hosted DAKboard-style wall display server.

Serves static/ and a JSON API that proxies calendars (iCal), weather (NWS / Open-Meteo),
Fitbit steps (via the Google Health API), Spotify now-playing, and package deliveries
found in Gmail (over IMAP). Run:  python server.py
"""
import email
import email.policy
import email.utils
import imaplib
import hmac
import json
import mimetypes
import os
import re
import secrets
import ssl
import subprocess
import sys
import threading
import time
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import certifi
import icalendar
import recurring_ical_events

from homeboard_features import MAX_PHOTO_BYTES, PHOTO_TYPES, event_emoji, photo_file, photo_urls, calendar_window, parse_calendar_month, deduplicate_calendar_events
from household_auth import COOKIE, SESSION_SECONDS, HouseholdAuth, write_private_json
from household_settings import preferences, update_preferences, camera_url
from photo_upload import store_photo
from google_calendar import GoogleCalendar, GoogleError
from recipes import RecipeStore, import_url
from recipe_video import VideoJobs, MAX_VIDEO
from recipe_links import first_url, import_link, platform
from meal_planning import MealStore, day
from family import FamilyStore
import walmart_search
import local_assistant
import astronomy_data
import weather_data
from fun_holidays import holiday_events
from voice_audio import normalize_voice, FORMATS, MAX_BYTES
from recipe_video import local_post
import uuid

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
DATA_DIR = Path(os.environ.get("HOMEBOARD_DATA_DIR", str(ROOT))).resolve()
CONFIG = json.loads((DATA_DIR / "config.json").read_text(encoding="utf-8-sig"))  # -sig: tolerate Notepad's BOM
AUTH = HouseholdAuth(DATA_DIR)
TOKENS_FILE = DATA_DIR / "tokens.json"
PHOTOS_DIR = DATA_DIR / "photos"
HOLIDAY_ART_DIR = DATA_DIR / "holiday-art"
LEIF_ART = "leif-erikson.jpg"
RECIPES = RecipeStore(DATA_DIR)
MEALS = MealStore(RECIPES)
FAMILY = FamilyStore(DATA_DIR, CONFIG.get("display", {}))
_voice_slot = threading.BoundedSemaphore(1)
_assistant_slot = threading.BoundedSemaphore(1)
_speech_slot = threading.BoundedSemaphore(1)
VIDEO = VideoJobs(CONFIG.get("recipe_ai", {}))
PORT = CONFIG.get("port", 8080)
REDIRECT = "http://127.0.0.1:{port}/auth/{svc}/callback"
SSL = ssl.create_default_context(cafile=certifi.where())  # OS cert stores can carry stale roots

_lock = threading.Lock()
_refresh_lock = threading.Lock()
_settings_lock = threading.Lock()
_upload_slot = threading.BoundedSemaphore(1)
_cache = {}
_oauth_states = {}


# ---------- helpers ----------

def http(url, method="GET", headers=None, data=None, form=None, body=None, timeout=20):
    """Return (status, parsed JSON or text or None)."""
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers = {**(headers or {}), "Content-Type": "application/x-www-form-urlencoded"}
    if body is not None:
        data = json.dumps(body).encode()
        headers = {**(headers or {}), "Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": "homeboard", **(headers or {})})
    if method in ("PUT", "POST") and data is None:
        req.data = b""
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL) as r:
            body = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        body, status = e.read(), e.code
    if not body:
        return status, None
    try:
        return status, json.loads(body)
    except ValueError:
        return status, body.decode("utf-8", "replace")


def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    value = fn()
    _cache[key] = (time.time(), value)
    return value


def load_tokens():
    if TOKENS_FILE.exists():
        return json.loads(TOKENS_FILE.read_text(encoding="utf-8"))
    return {}


def save_token(svc, tok):
    with _lock:
        tokens = load_tokens()
        tokens[svc] = tok
        TOKENS_FILE.write_text(json.dumps(tokens, indent=2), encoding="utf-8")


GOOGLE = GoogleCalendar(DATA_DIR, CONFIG.get("google_calendar", {}), lambda *a, **kw: http(*a, **kw))


# ---------- calendar ----------

def to_local(v):
    """Return (datetime, all_day) for an icalendar date/datetime."""
    if isinstance(v, datetime):
        return v.astimezone(), False  # naive (floating) times are taken as local
    return datetime(v.year, v.month, v.day).astimezone(), True


def invalidate_calendar():
    for key in list(_cache):
        if key == "cal" or key.startswith("cal:"):
            _cache.pop(key, None)


def fetch_calendar(selected_month=None):
    cfg = CONFIG["calendar"]
    today = date.today()
    first, weeks, month, last = calendar_window(today, cfg, selected_month)
    events, errors = [], []
    for feed in cfg["feeds"]:
        url = feed["url"].replace("webcal://", "https://", 1)
        try:
            status, text = http(url)
            if status != 200 or not isinstance(text, str):
                raise RuntimeError(f"HTTP {status}")
            cal = icalendar.Calendar.from_ical(text)
            for ev in recurring_ical_events.of(cal).between(first, last):
                start, all_day = to_local(ev["DTSTART"].dt)
                if "DTEND" in ev:
                    end, _ = to_local(ev["DTEND"].dt)
                elif "DURATION" in ev:
                    end = start + ev["DURATION"].dt
                else:
                    end = start + (timedelta(days=1) if all_day else timedelta(0))
                title = str(ev.get("SUMMARY", "(no title)"))
                events.append({
                    "title": title,
                    "calendar": feed.get("name", ""),
                    "emoji": event_emoji(title, cfg.get("emoji_rules", [])),
                    **({"startDate": start.date().isoformat(), "endDate": end.date().isoformat()} if all_day else {}),
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "allDay": all_day,
                    "color": feed.get("color", "#d50000"),
                })
        except Exception as e:  # one bad feed shouldn't blank the board
            errors.append(f"{feed.get('name') or 'Calendar'}: feed could not be loaded ({type(e).__name__})")
    if CONFIG.get("auth", {}).get("enabled"):
        try:
            google_events, google_errors = GOOGLE.events(first, last)
            for event in google_events:
                event["emoji"] = event_emoji(event["title"], cfg.get("emoji_rules", []))
            events.extend(google_events)
            errors.extend(google_errors)
        except GoogleError as e:
            errors.append(str(e))
    if cfg.get("fun_holidays", True):
        events.extend(holiday_events(first, last))
    if cfg.get("deduplicate",True):
        events = deduplicate_calendar_events(events)
    events.sort(key=lambda e: (e["start"], e["title"]))
    return {"first": first.isoformat(), "weeks": weeks, "month": month.isoformat() if month else None,
            "as_of": today.isoformat(), "event_end": last.isoformat(), "events": events, "errors": errors}


# ---------- weather ----------

def fetch_weather():
    return weather_data.fetch(CONFIG["weather"].copy(), http, cached)


# ---------- OAuth (Fitbit + Spotify) ----------

OAUTH = {
    # Fitbit data now comes through the Google Health API (the legacy Fitbit Web API
    # was retired in September 2026), so this is a Google OAuth client.
    "fitbit": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly",
        "extra": {"access_type": "offline", "prompt": "consent"},  # always return a refresh token
    },
    "spotify": {
        "authorize": "https://accounts.spotify.com/authorize",
        "token": "https://accounts.spotify.com/api/token",
        "scope": "user-read-currently-playing user-read-playback-state user-modify-playback-state",
    },
}


def token_request(svc, form):
    creds = {"client_id": CONFIG[svc]["client_id"], "client_secret": CONFIG[svc]["client_secret"]}
    status, data = http(OAUTH[svc]["token"], "POST", form={**form, **creds})
    if status != 200:
        raise RuntimeError(f"{svc} token HTTP {status}: {data}")
    old = load_tokens().get(svc, {})
    tok = {
        "access_token": data["access_token"],
        # Refreshes usually omit refresh_token; keep the one we have.
        "refresh_token": data.get("refresh_token", old.get("refresh_token")),
        "expires_at": time.time() + data.get("expires_in", 3600) - 60,
    }
    save_token(svc, tok)
    return tok


def access_token(svc):
    with _lock:
        tok = load_tokens().get(svc)
    if not tok:
        return None
    if time.time() >= tok["expires_at"]:
        with _refresh_lock:  # serialize refreshes so concurrent requests don't each refresh
            tok = load_tokens().get(svc)
            if time.time() >= tok["expires_at"]:
                tok = token_request(svc, {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
    return tok["access_token"]


def api(svc, url, method="GET", body=None):
    tok = access_token(svc)
    if not tok:
        return 401, {"error": f"not connected - open http://127.0.0.1:{PORT}/auth/{svc} on the server machine"}
    return http(url, method, headers={"Authorization": f"Bearer {tok}"}, body=body)


def civil(d):
    return {"date": {"year": d.year, "month": d.month, "day": d.day}, "time": {"hours": 0}}


def fetch_fitbit():
    today = date.today()
    status, data = api(
        "fitbit", "https://health.googleapis.com/v4/users/me/dataTypes/steps/dataPoints:dailyRollUp", "POST",
        body={"range": {"start": civil(today), "end": civil(today + timedelta(days=1))}, "windowSizeDays": 1},
    )
    if status != 200:
        return {"error": data}
    points = data.get("rollupDataPoints") or []
    steps = int(points[0].get("steps", {}).get("countSum", 0)) if points else 0  # int64 may arrive as a string
    return {"steps": steps, "goal": CONFIG["fitbit"].get("goal") or 10000}


def fetch_spotify():
    status, data = api("spotify", "https://api.spotify.com/v1/me/player/currently-playing")
    if status == 204 or data is None:
        return {"playing": False, "item": None}
    if status != 200:
        return {"error": data}
    item = data.get("item")  # None during ads and for some local files
    if not item:
        return {"playing": data.get("is_playing", False), "item": None}
    images = (item.get("album") or {}).get("images") or [{}]
    return {
        "playing": data.get("is_playing", False),
        "item": {
            "title": item.get("name"),
            "artist": ", ".join(a["name"] for a in item.get("artists", [])) or (item.get("show") or {}).get("name"),
            "art": images[-1].get("url") if len(images) < 2 else images[1].get("url"),  # ~300px when available
        },
    }


SPOTIFY_ACTIONS = {
    "play": ("PUT", "play"), "pause": ("PUT", "pause"),
    "next": ("POST", "next"), "previous": ("POST", "previous"),
}


# ---------- packages (tracking numbers from Gmail) ----------

PACKAGES_FILE = DATA_DIR / "packages.json"
CARRIER_LINKS = {
    "UPS": "https://www.ups.com/track?tracknum={}",
    "USPS": "https://tools.usps.com/go/TrackConfirmAction?tLabels={}",
    "FedEx": "https://www.fedex.com/fedextrack/?trknbr={}",
    "Amazon": "https://track.amazon.com/tracking/{}",
}
AMAZON_ORDER_LINK = "https://www.amazon.com/gp/your-account/order-details?orderID={}"
AMAZON_ORDER = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
CARRIER_DOMAINS = ("ups.com", "fedex.com", "usps.com")
# These formats can't be mistaken for anything else, so they're taken anywhere in an email.
DISTINCT = [("UPS", re.compile(r"\b1Z[0-9A-Z]{16}\b", re.I)), ("Amazon", re.compile(r"\bTBA\d{12}\b", re.I))]
# Bare digit strings also turn up as order and account numbers, so these only count
# right after a label like "Tracking number:" or inside a tracking link.
DIGITS = [("USPS", re.compile(r"(?<!\d)9[1-5](?: ?\d){18,20}(?!\d)")), ("FedEx", re.compile(r"(?<!\d)(?:\d{15}|\d{12})(?!\d)"))]
TRACK_LABEL = re.compile(r"track(?:ing)?\s*(?:number|no\.?|num|#|id|code)?(?:\(s\)|s)?\s*(?:is)?\s*[:#.]?\s*$", re.I)
TRACK_PARAM = re.compile(
    r"(?:tracknums?|trknbr|tracknumbers|tlabels|qtc_tlabels1|inquirynumber1|tracking_?numbers?|tracking_?id)=([0-9A-Za-z]{10,34})", re.I)
# Checked in order against the subject line only. Bodies often carry a whole
# "Ordered > Shipped > Out for delivery > Delivered" progress bar, so they'd match everything.
STATUSES = [
    ("Delayed", re.compile(r"delay|exception|attempted|unable to deliver", re.I)),
    ("Delivered", re.compile(r"(?<!be )(?<!being )\bdelivered\b|\b(?:is|are) here\b|\b(?:has|have) arrived\b", re.I)),
    ("Out for delivery", re.compile(r"out for delivery|(?:delivery|delivered|arriving|arrives) today", re.I)),
    ("Shipped", re.compile(r"shipped|on (?:its|the) way|in transit|shipment|tracking", re.I)),
]
STATUS_ORDER = {"Out for delivery": 0, "Delayed": 1, "Shipped": 2, "Ordered": 3, "Delivered": 4}
# Expected delivery dates are only read right after one of these labels, so order and
# ship dates elsewhere in the email are ignored.
ETA_LABEL = re.compile(
    r"\b(?:(?:expected|estimated|scheduled|new)\s+(?:delivery|arrival)(?:\s+date)?(?:\s+(?:on|by|is))?"
    r"|arriving|arrives|will\s+arrive|expected\s+by|delivery\s+(?:date|by)|get\s+it|delivers)\b", re.I)
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
WEEKDAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
ETA_DATE = re.compile(
    r"\b(?P<mon>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?"
    r"(?:\s*[-–]\s*(?P<day2>\d{1,2})\b)?(?:,?\s+(?P<year>\d{4}))?"
    r"|\b(?P<nm>\d{1,2})/(?P<nd>\d{1,2})(?:/(?P<ny>\d{2}(?:\d{2})?))?\b"
    r"|\b(?P<rel>today|tomorrow)\b"
    r"|\b(?P<wd>mon|tue|wed|thu|fri|sat|sun)(?:day|s|sday|nesday|rs|rsday|urday)?\b\.?", re.I)
# Bump when packages.json's contents would differ under the current parsing rules;
# the next run then rebuilds it from the mailbox.
PACKAGES_VERSION = 4
_packages = {}
_packages_error = None


class _HTMLText(HTMLParser):
    """Collect an HTML email's visible text and link targets."""

    BLOCKS = {"p", "div", "td", "tr", "li", "br", "table", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.parts, self.links, self._skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("head", "style", "script"):
            self._skip += 1
        elif tag == "a":
            self.links += [v for k, v in attrs if k == "href" and v]
        # Keep "Tracking number:" and the number in the next cell apart, and blocks on their own lines.
        self.parts.append("\n" if tag in self.BLOCKS else " ")

    def handle_endtag(self, tag):
        if tag in ("head", "style", "script"):
            self._skip = max(0, self._skip - 1)
        self.parts.append("\n" if tag in self.BLOCKS else " ")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def read_message(raw):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    texts, links = [], []
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html") or part.is_attachment():
            continue
        try:
            body = part.get_content()
        except Exception:  # unknown charset and the like
            continue
        if ctype == "text/html":
            parser = _HTMLText()
            parser.feed(body)
            body, links = "".join(parser.parts), links + parser.links
        else:
            links += re.findall(r"https?://\S+", body)
        texts.append(body)
    name, addr = email.utils.parseaddr(str(msg.get("From", "")))
    domain = addr.rpartition("@")[2].lower()
    try:
        sent = email.utils.parsedate_to_datetime(str(msg["Date"])).timestamp()
    except Exception:
        sent = time.time()
    return {
        "subject": re.sub(r"\s+", " ", str(msg.get("Subject", ""))).strip(),
        "sender": name.strip() or domain.removeprefix("www."),
        "domain": domain,
        "date": sent,
        "text": re.sub(r"\s+", " ", " ".join(texts)),
        "links": links,
        "item": item_name("\n".join(texts)),
    }


def item_name(text):
    """The first item in an order email: the line before "Quantity: 1", minus bullets and a trailing "..."."""
    # Amazon pads its HTML with lines of non-breaking spaces and zero-width characters.
    lines = [re.sub(r"[\u00ad\u034f\u200b-\u200f\u202a-\u202e]", "", line).strip().strip("*•-").strip()
             for line in text.splitlines()]
    lines = [line for line in lines if line]
    for i, line in enumerate(lines[1:], 1):
        if line.lower().startswith("quantity"):
            name = lines[i - 1]
            if name.endswith(("...", "…")):  # Amazon cuts names mid-word; drop the partial word
                name = name.rstrip(".…").rsplit(" ", 1)[0]
            return name
    return None


def classify(number):
    """Return (carrier or None, normalized number) for a candidate tracking number."""
    number = number.replace(" ", "").upper()
    for carrier, rx in DISTINCT + DIGITS:
        if rx.fullmatch(number):
            return carrier, number
    return None, number


def find_numbers(text, links):
    found = {}
    for carrier, rx in DISTINCT:
        for m in rx.finditer(text):
            found[m.group().upper()] = carrier
    for carrier, rx in DIGITS:
        for m in rx.finditer(text):
            if TRACK_LABEL.search(text[max(0, m.start() - 60):m.start()]):
                found.setdefault(m.group().replace(" ", ""), carrier)
    for href in links:
        # Retailers often wrap the carrier link in a click-tracking redirect, hence the double unquote.
        for m in TRACK_PARAM.finditer(urllib.parse.unquote(urllib.parse.unquote(href))):
            carrier, number = classify(m.group(1))
            if carrier:
                found.setdefault(number, carrier)
    return found


def find_eta(text, sent, latest=False):
    """The expected delivery date after the first ETA label that has one, as a date, or None.

    Dates without a year, weekdays, "today" and "tomorrow" are taken relative to the day
    the email was sent. For a range like "Oct 20 - Oct 23" the later date is used.
    With latest, the latest date after any label: an order confirmation lists one
    "Arriving ..." per shipment, and the order is complete after the last.
    """
    found = []
    sent_day = datetime.fromtimestamp(sent).date()
    for label in ETA_LABEL.finditer(text):
        dates = []
        for m in ETA_DATE.finditer(text[label.end():label.end() + 60]):
            g = m.groupdict()
            try:
                if g["mon"]:
                    month, day, year = MONTHS.index(g["mon"].lower()) + 1, int(g["day2"] or g["day"]), g["year"]
                elif g["nm"]:
                    month, day, year = int(g["nm"]), int(g["nd"]), g["ny"]
                elif g["rel"]:
                    dates.append(sent_day + timedelta(days=g["rel"].lower() == "tomorrow"))
                    continue
                else:
                    ahead = (WEEKDAY_NAMES.index(g["wd"].lower()) - sent_day.weekday()) % 7
                    dates.append(sent_day + timedelta(days=ahead))
                    continue
                if year:
                    d = date(int(year) + (2000 if len(year) == 2 else 0), month, day)
                else:
                    d = date(sent_day.year, month, day)
                    if d < sent_day - timedelta(days=60):  # "Jan 3" in a late-December email
                        d = date(sent_day.year + 1, month, day)
            except ValueError:  # 13/45 and the like
                continue
            dates.append(d)
        dates = [d for d in dates if sent_day - timedelta(days=1) <= d <= sent_day + timedelta(days=45)]
        if dates and not latest:
            return max(dates)
        found += dates
    return max(found, default=None)


def apply_message(pkgs, m):
    """Add or update the packages one email mentions."""
    status = next((s for s, rx in STATUSES if rx.search(m["subject"])), None)
    label, from_carrier = m["sender"], m["domain"].endswith(CARRIER_DOMAINS)
    orders = set()
    if re.search(r"(^|\.)amazon\.", m["domain"]):
        # Amazon's own emails rarely include a tracking number, so follow the order
        # instead. Subjects look like 'Shipped: "Item name..." and 1 more item'. "Ordered:" is skipped.
        # A package can hold items from several orders, and Amazon's emails for it don't
        # agree on which one is "Order #", so a package matches on any order number it shares.
        orders = set(AMAZON_ORDER.findall(" ".join([m["subject"], m["text"]] + m["links"])))
        if not status and re.match(r"ordered\b", m["subject"], re.I):
            status = "Ordered"  # not shipped yet; later emails for the order update the same row
        if not status and re.search(r"delivery (?:estimate|date) update", m["subject"], re.I):
            status = "Delayed" if re.search(r"\bdelayed\b", m["text"], re.I) else None
        key = next((k for k, p in pkgs.items() if orders & set(p.get("orders", []))), None)
        # An email without a status (like "Ordered:") can still move a known package's date.
        if not orders or not (status or key):
            return
        if not key:
            key = AMAZON_ORDER.search(m["subject"] + " " + m["text"])
            key = key.group() if key else min(orders)
        found = {key: "Amazon"}
        item = re.search(r'"(.+?)(?:\.\.\.|…)?"(?:\s+and\s+(\d+)\s+more)?', m["subject"])
        label = (item.group(1).rstrip(" ,;:-") + (f" +{item.group(2)}" if item.group(2) else "")) if item else m.get("item") or "Amazon"
    else:
        found = find_numbers(m["text"], m["links"])
    # An email listing several packages (like USPS Informed Delivery) may give each its
    # own date, and there's no telling which date goes with which number.
    eta = find_eta(m["subject"] + " " + m["text"], m["date"], latest=status == "Ordered") if len(found) == 1 else None
    for number, carrier in found.items():
        p = pkgs.get(number)
        if not p:
            is_order = AMAZON_ORDER.fullmatch(number)
            pkgs[number] = {
                "carrier": carrier, "label": label, "label_from_carrier": from_carrier,
                "status": status or "Shipped", "status_at": m["date"], "updated": m["date"],
                "link": (AMAZON_ORDER_LINK if is_order else CARRIER_LINKS[carrier]).format(number),
                "eta": eta and eta.isoformat(), "eta_at": m["date"],
            }
            if orders:
                pkgs[number]["orders"] = sorted(orders)
            continue
        if orders:
            p["orders"] = sorted(set(p.get("orders", [])) | orders)
        if p["label_from_carrier"] and not from_carrier:  # "Target" says more than "UPS"
            p["label"], p["label_from_carrier"] = label, False
        # Emails can be read out of order; the newest one with a status wins. Delivered is
        # final, except that a later Amazon "Shipped:" for the same order is another shipment.
        another_shipment = p["status"] == "Delivered" and bool(orders)
        if status and (p["status"] != "Delivered" or another_shipment) and m["date"] >= p["status_at"]:
            if another_shipment:  # its own items and date, not the delivered package's
                p["label"], p["eta"] = label, None
            p["status"], p["status_at"] = status, m["date"]
        if eta and m["date"] >= p.get("eta_at", 0):  # a newer email may move the date
            p["eta"], p["eta_at"] = eta.isoformat(), m["date"]
        p["updated"] = max(p["updated"], m["date"])


def load_packages():
    if PACKAGES_FILE.exists():
        return json.loads(PACKAGES_FILE.read_text(encoding="utf-8"))
    return {}


def all_mail_box(imap):
    """Gmail's All Mail folder (its name depends on the account's language), so archived mail counts too."""
    _, boxes = imap.list()
    for line in boxes:
        if isinstance(line, bytes) and "\\All" in line.decode().partition(")")[0]:
            return line.decode().rpartition(' "/" ')[2]
    return "INBOX"


def prune_packages(pkgs, days, keep_delivered_days, now=None):
    """Drop packages that are done, including ones whose last email never came.

    Not every store sends a delivered email (and Amazon sometimes doesn't), so a package
    still out for delivery a day later counts as delivered, and a shipped one is dropped
    once its expected date is more than keep_delivered_days past.
    """
    now = now or time.time()
    keep = keep_delivered_days * 86400
    today = datetime.fromtimestamp(now).date()
    kept = {}
    for k, p in pkgs.items():
        if p["status"] == "Out for delivery" and now - p["status_at"] > 86400:
            p["status"] = "Delivered"
        if now - p["updated"] > days * 86400 or (p["status"] == "Delivered" and now - p["status_at"] > keep):
            continue
        if p["status"] != "Delivered" and p.get("eta") and date.fromisoformat(p["eta"]) < today - timedelta(days=keep_delivered_days):
            continue
        kept[k] = p
    return kept


def refresh_packages():
    """Read new shipping emails since the last run and update packages.json."""
    global _packages
    cfg = CONFIG["packages"]
    days = cfg.get("days", 14)
    state = load_packages()
    if state.get("version") != PACKAGES_VERSION:
        state = {}
    pkgs = state.get("packages", {})
    imap = imaplib.IMAP4_SSL("imap.gmail.com", ssl_context=SSL, timeout=60)
    try:
        try:
            imap.login(cfg["email"], cfg["app_password"].replace(" ", ""))
        except imaplib.IMAP4.error as e:
            raise RuntimeError(f"Gmail sign-in failed, check the email and app password ({e})")
        typ, _ = imap.select(all_mail_box(imap), readonly=True)  # readonly: never marks mail as read
        if typ != "OK":
            raise RuntimeError("couldn't open the mailbox")
        validity = (imap.response("UIDVALIDITY")[1][0] or b"").decode()
        last_uid = state.get("last_uid", 0) if state.get("uidvalidity") == validity else 0
        # Gmail search syntax; {a b} means a OR b. Only messages since the last run are fetched.
        query = ["X-GM-RAW", f'"newer_than:{days}d {{tracking ordered shipped shipment delivered delivery}}"']
        if last_uid:
            query = ["UID", f"{last_uid + 1}:*"] + query
        _, data = imap.uid("SEARCH", *query)
        uids = [u for u in map(int, data[0].split()) if u > last_uid][-300:]
        for i in range(0, len(uids), 25):
            _, data = imap.uid("FETCH", ",".join(map(str, uids[i:i + 25])), "(BODY.PEEK[])")
            for item in data:
                if isinstance(item, tuple):
                    apply_message(pkgs, read_message(item[1]))
        last_uid = max(uids + [last_uid])
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    pkgs = prune_packages(pkgs, days, cfg.get("keep_delivered_days", 2))
    PACKAGES_FILE.write_text(json.dumps(
        {"version": PACKAGES_VERSION, "uidvalidity": validity, "last_uid": last_uid, "packages": pkgs}, indent=2), encoding="utf-8")
    _packages = pkgs


def packages_enabled():
    cfg = CONFIG.get("packages") or {}
    return bool(cfg.get("email") and cfg.get("app_password"))


def packages_loop():
    global _packages, _packages_error
    _packages = load_packages().get("packages", {})  # show the last known list right after a restart
    while True:
        try:
            refresh_packages()
            _packages_error = None
        except Exception as e:
            _packages_error = str(e)
            print(f"packages: {e}", flush=True)
        time.sleep(CONFIG["packages"].get("refresh_minutes", 15) * 60)


def packages_view():
    if not packages_enabled():
        return {"enabled": False, "packages": []}
    # Within a status, soonest expected delivery first; packages without a date after those.
    items = sorted(_packages.values(), key=lambda p: (
        STATUS_ORDER.get(p["status"], 2), p.get("eta") or "9999", -p["status_at"]))
    return {
        "enabled": True,
        "error": _packages_error,
        "packages": [{k: p[k] for k in ("carrier", "label", "status", "status_at", "link")} | {"eta": p.get("eta")} for p in items],
    }


# ---------- sleep schedule ----------

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_asleep = False
_kiosk_seen = None  # last time the wall display's page polled /api/sleep


def is_asleep(now=None):
    """True outside today's awake window. A window like ["07:00", "01:00"] runs past midnight."""
    cfg = CONFIG.get("sleep") or {}
    if not cfg.get("enabled"):
        return False
    now = now or datetime.now()
    awake = cfg.get("awake", {})
    window = awake.get(WEEKDAYS[now.weekday()]) or awake.get("default")
    if not window:
        return False
    t, on, off = now.strftime("%H:%M"), window[0], window[1]
    is_awake = on <= t < off if on <= off else (t >= on or t < off)
    return not is_awake


def run_display_cmd(key):
    """Run the configured command; True if it succeeded (or there's nothing to run)."""
    cmd = (CONFIG.get("sleep") or {}).get(key)
    if not cmd:
        return True
    try:
        result = subprocess.run(cmd, shell=True, timeout=20, capture_output=True, text=True)
    except Exception as e:
        print(f"sleep: {key} failed: {e}", flush=True)
        return False
    if result.returncode != 0:
        print(f"sleep: {key} exited {result.returncode}: {result.stderr.strip()}", flush=True)
    return result.returncode == 0


def sleep_loop():
    """Check the schedule every 30 s and run the off/on command when the state flips.

    A failed command is retried on the next check. At boot the server starts before
    the desktop session exists, so the first attempts are expected to fail.

    While asleep the off command is re-sent on every check, in case something else
    wakes the display. The on command only runs on the transition.
    """
    global _asleep
    applied = None  # the state the display was last successfully put into
    while True:
        _asleep = is_asleep()
        if _asleep != applied or _asleep:
            if run_display_cmd("off_command" if _asleep else "on_command"):
                if _asleep != applied:
                    print(f"sleep: display {'off' if _asleep else 'on'}", flush=True)
                applied = _asleep
        time.sleep(30)


# ---------- HTTP handler ----------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # self.path is unset when a request fails before it's parsed (e.g. a dropped connection).
        if not getattr(self, "path", "").startswith(("/api/spotify", "/api/sleep")):  # polled often; keep the log readable
            if getattr(self, "path", "").startswith(("/auth/", "/share-recipe")):
                return  # OAuth callback query contains a temporary authorization code.
            super().log_message(fmt, *args)

    def send(self, status, body, ctype="application/json", headers=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, url):
        self.send_response(302)
        self.send_header("Location", url)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()

    def auth_enabled(self):
        return bool(CONFIG.get("auth", {}).get("enabled"))

    def session_token(self):
        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
            return cookies[COOKIE].value if COOKIE in cookies else None
        except CookieError:
            return None

    def signed_in(self):
        return self.auth_enabled() and AUTH.valid(self.session_token())

    def session_cookie(self, token="", age=0):
        cookie = f"{COOKIE}={token}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax"
        if CONFIG.get("auth", {}).get("secure_cookie", True):
            cookie += "; Secure"
        return cookie

    def csrf_ok(self):
        supplied = self.headers.get("X-CSRF-Token", "")
        return self.signed_in() and bool(re.fullmatch(r"[0-9a-f]{64}", supplied)) and hmac.compare_digest(
            supplied, AUTH.csrf(self.session_token()))

    def read_json(self):
        if (self.headers.get_content_type() != "application/json"
                or self.headers.get("X-Homeboard-Request") != "1"):
            raise ValueError("Expected a first-party JSON request.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 65536:
            raise ValueError("Request is empty or too large.")
        self.connection.settimeout(15)
        try:
            return json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError, OSError):
            raise ValueError("Invalid JSON request.") from None

    def session_view(self):
        signed_in = self.signed_in()
        return {"enabled": self.auth_enabled(), "authenticated": signed_in,
                "csrf": AUTH.csrf(self.session_token()) if signed_in else None}

    def do_GET(self):
        global _kiosk_seen
        path, _, query = self.path.partition("?")
        params = dict(urllib.parse.parse_qsl(query))
        try:
            if path == "/share-recipe":
                # This public receiver never fetches URLs or changes household data.
                # Login and an explicit import confirmation happen in the UI.
                shared = first_url(params.get("url"), params.get("text"), params.get("title"))
                return self.redirect("/#recipe-import=" + urllib.parse.quote(shared, safe=""))
            if path == "/api/session":
                if self.client_address[0] == "127.0.0.1":
                    _kiosk_seen = time.time()  # login screen also keeps the local watchdog alive
                return self.send(200, self.session_view())
            public = {"/login.html", "/login.js", "/household.css", "/keyboard.css", "/keyboard.js", "/manifest.webmanifest", "/sw.js",
                      "/icons/homeboard-192.png", "/icons/homeboard-512.png"}
            local_watchdog = path == "/api/kiosk" and self.client_address[0] in ("127.0.0.1", "::1")
            if self.auth_enabled() and path not in public and not local_watchdog and not self.signed_in():
                if path == "/" or path == "/index.html":
                    kiosk = "?kiosk=1" if params.get("kiosk") == "1" else ("?kiosk=0" if params.get("kiosk") == "0" else "")
                    return self.redirect("/login.html?" + urllib.parse.urlencode({"next": "/" + kiosk}))
                return self.send(401, {"error": "Sign in required."})
            if path.startswith("/api/google") or path == "/auth/google/calendar/callback":
                if not self.auth_enabled():
                    return self.send(403, {"error":"Enable household sign-in to use Google Calendar."})
                if path == "/api/google":
                    return self.send(200, GOOGLE.status())
                if path == "/api/google/calendars":
                    return self.send(200, {"calendars":GOOGLE.calendars(params.get("account"))})
                if path == "/auth/google/calendar/callback":
                    try:
                        GOOGLE.callback(params, AUTH.digest(self.session_token()))
                        invalidate_calendar()
                        return self.redirect("/?view=settings&kiosk=0&google=connected")
                    except GoogleError:
                        return self.redirect("/?view=settings&kiosk=0&google=failed")
                return self.send(404, {"error":"Not found."})
            if path.startswith("/api/meals") or path in ("/api/groceries", "/api/groceries/job"):
                if not self.signed_in():
                    return self.send(403, {"error":"Enable household sign-in to use meal planning."})
                week_start = CONFIG["calendar"].get("week_start","sunday")
                today = date.today()
                current_week = (today-timedelta(days=(today.weekday()-(6 if week_start=="sunday" else 0))%7)).isoformat()
                week = params.get("week") or current_week
                if path == "/api/meals":
                    meals = [{k:v for k,v in meal.items() if k!="recipe"} for meal in MEALS.week(week)]
                    return self.send(200, {"meals":meals, "week":week, "currentWeek":current_week})
                if path == "/api/meals/detail":
                    return self.send(200, MEALS.get(params.get("id")))
                if path == "/api/groceries":
                    return self.send(200, {**MEALS.grocery(week), "currentWeek":current_week, "aiEnabled":VIDEO.enabled(), "walmartSearchEnabled":walmart_search.enabled(CONFIG.get("walmart_search",{}))})
                if path == "/api/groceries/job":
                    return self.send(200, VIDEO.get(params.get("id")))
                return self.send(404, {"error":"Not found."})
            if path.startswith("/api/recipes"):
                if not self.signed_in():
                    return self.send(403, {"error": "Enable household sign-in to use recipes."})
                if path == "/api/recipes":
                    return self.send(200, {"recipes": RECIPES.all(), "aiEnabled": VIDEO.enabled()})
                if path == "/api/recipes/job":
                    return self.send(200, VIDEO.get(params.get("id")))
                if path.startswith("/api/recipes/photo/"):
                    photo = RECIPES.photo_path(path.rsplit("/", 1)[-1])
                    if photo:
                        return self.send(200, photo.read_bytes(), "image/jpeg")
                return self.send(404, {"error": "Not found."})
            if path in ("/api/holiday-art", "/api/holiday-art/leif-erikson"):
                if not self.signed_in():
                    return self.send(403, {"error":"Enable household sign-in to use holiday pictures."})
                art = photo_file(HOLIDAY_ART_DIR, LEIF_ART)
                if path == "/api/holiday-art":
                    return self.send(200, {"leifErikson": bool(art)})
                if art:
                    return self.send(200, art.read_bytes(), "image/jpeg")
                return self.send(404, {"error":"No holiday picture uploaded."})
            if path == "/api/settings":
                if not self.auth_enabled():
                    return self.send(403, {"error": "Enable household sign-in to edit settings."})
                with _settings_lock:
                    return self.send(200, preferences(CONFIG))
            if path == "/api/sleep":
                if self.client_address[0] == "127.0.0.1":  # only the wall display's own page polls this locally
                    _kiosk_seen = time.time()
                return self.send(200, {"asleep": is_asleep()})
            if path == "/api/kiosk":
                # kiosk.sh restarts Chromium when the page stops checking in, and once
                # on wake if it was started while the display was off.
                age = None if _kiosk_seen is None else int(time.time() - _kiosk_seen)
                return self.send(200, {"seconds_since_seen": age, "asleep": is_asleep()})
            if path == "/api/photos" or path.startswith("/api/photos/"):
                if not self.auth_enabled() and not CONFIG.get("display", {}).get("screensaver", {}).get("enabled"):
                    return self.send(404, {"error": "screensaver disabled"})
                if path == "/api/photos":
                    return self.send(200, {"photos": photo_urls(PHOTOS_DIR)})
                name = urllib.parse.unquote(path.removeprefix("/api/photos/"))
                file = photo_file(PHOTOS_DIR, name)
                if file is None:
                    return self.send(404, {"error": "not found"})
                return self.send(200, file.read_bytes(), PHOTO_TYPES[file.suffix.lower()])
            if path == "/api/family":
                if not self.signed_in():
                    return self.send(403, {"error":"Enable household sign-in for family tools."})
                return self.send(200, FAMILY.get())
            if path == "/api/config":
                layout=FAMILY.layout()
                visible={item["id"]:item["visible"] for item in layout}
                return self.send(200, {**CONFIG.get("display", {}), "dashboard_layout":layout,
                                       "show_steps":visible["steps"], "show_spotify":visible["spotify"],
                                       "blue_iris_url":camera_url(CONFIG.get("blue_iris_url", "")) if self.signed_in() else ""})
            if path == "/api/calendar":
                today = date.today()
                selected = parse_calendar_month(params["month"], today) if "month" in params else None
                key = "cal:" + selected.isoformat() if selected else "cal"
                hit = _cache.get(key)
                if hit and hit[1].get("as_of") not in (None, today.isoformat()):
                    _cache.pop(key, None)
                # Discard old explicit windows at the date rollover to keep the cache bounded.
                for old_key, old_hit in list(_cache.items()):
                    if old_key.startswith("cal:") and old_hit[1].get("as_of") != today.isoformat():
                        _cache.pop(old_key, None)
                loader = (lambda: fetch_calendar(selected)) if selected else fetch_calendar
                base = cached(key, CONFIG["calendar"].get("refresh_minutes", 10) * 60, loader)
                if self.signed_in():
                    first = day(base["first"])
                    end = day(base["event_end"]) if base.get("event_end") else first+timedelta(days=base["weeks"]*7)
                    entries = MEALS.calendar_events(first,end)
                    return self.send(200, {**base,"events":sorted(base["events"]+entries,key=lambda e:(e["start"],e["title"]))})
                return self.send(200, base)
            if path == "/api/astronomy":
                weather=CONFIG["weather"]
                key="astronomy:"+str(weather["lat"])+":"+str(weather["lon"])
                return self.send(200,cached(key,15*60,lambda: astronomy_data.sky(weather)))
            if path == "/api/weather":
                loc = CONFIG["weather"]
                key = "wx:" + str((loc["lat"], loc["lon"], loc.get("units"), loc.get("provider", "auto")))
                return self.send(200, cached(key, 5 * 60, fetch_weather))
            if path == "/api/fitbit":
                if not FAMILY.widget_visible("steps"):
                    return self.send(200, {"disabled": True})
                return self.send(200, cached("fitbit", 5 * 60, fetch_fitbit))
            if path == "/api/spotify":
                if not FAMILY.widget_visible("spotify"):
                    return self.send(200, {"disabled": True})
                return self.send(200, fetch_spotify())
            if path == "/api/packages":
                return self.send(200, packages_view())
            if path.startswith("/auth/"):
                return self.auth(path.split("/")[2], path.endswith("/callback"), params)
            return self.static(path)
        except GoogleError as e:
            return self.send(e.status, {"error":str(e)})
        except ValueError as e:
            return self.send(400, {"error":str(e)})
        except Exception as e:
            print(f"request failed: {type(e).__name__}", flush=True)
            return self.send(500, {"error": "Request failed."} if self.auth_enabled() else {"error": str(e)})

    def do_POST(self):
        path = self.path.partition("?")[0]
        try:
            if path == "/api/login":
                if not self.auth_enabled():
                    return self.send(403, {"error": "Household sign-in is disabled."})
                data = self.read_json()
                password = data.get("password") if isinstance(data, dict) else None
                status, token = AUTH.login(password, self.client_address[0])
                if status == "setup":
                    return self.send(503, {"error": "The server owner needs to set a household password."})
                if status == "limited":
                    return self.send(429, {"error": "Too many attempts. Try again in a minute."})
                if status != "ok":
                    return self.send(401, {"error": "Incorrect password."})
                AUTH.revoke(self.session_token())
                return self.send(200, {"ok": True}, headers={"Set-Cookie": self.session_cookie(token, SESSION_SECONDS)})
            if self.auth_enabled():
                if not self.signed_in():
                    return self.send(401, {"error": "Sign in required."})
                if not self.csrf_ok():
                    return self.send(403, {"error": "Invalid request token. Reload the page."})
            if path == "/api/logout":
                if not self.auth_enabled():
                    return self.send(403, {"error": "Household sign-in is disabled."})
                AUTH.revoke(self.session_token())
                return self.send(200, {"ok": True}, headers={"Set-Cookie": self.session_cookie()})
            if path == "/api/family":
                if not self.signed_in():
                    return self.send(403, {"error":"Enable household sign-in for family tools."})
                return self.send(200,FAMILY.mutate(self.read_json()))
            if path == "/api/assistant/speech":
                if not self.signed_in():
                    return self.send(403,{"error":"Sign in to use local speech."})
                data=self.read_json()
                if not _speech_slot.acquire(blocking=False):
                    return self.send(429,{"error":"Speech is busy. Try again shortly."})
                try:
                    return self.send(200,local_assistant.speak(CONFIG,data),"audio/wav")
                finally:
                    _speech_slot.release()
            if path == "/api/assistant":
                if not self.signed_in():
                    return self.send(403, {"error":"Sign in to use the local assistant."})
                data=self.read_json()
                if not _assistant_slot.acquire(blocking=False):
                    return self.send(429, {"error":"Assistant is busy. Try again shortly."})
                try:
                    return self.send(200,local_assistant.answer(CONFIG,data))
                finally:
                    _assistant_slot.release()
            if path == "/api/voice":
                if not self.signed_in() or self.headers.get("X-Homeboard-Request")!="1":
                    return self.send(403, {"error":"Sign in to use voice commands."})
                asr=CONFIG.get("recipe_ai",{}).get("asr_url")
                if not asr:
                    raise ValueError("Configure the local Speaches transcription URL first.")
                length=int(self.headers.get("Content-Length",0))
                kind=self.headers.get_content_type()
                if kind not in FORMATS or not 0<length<=MAX_BYTES:
                    raise ValueError("Record a short audio clip (up to 2 MiB).")
                if not _voice_slot.acquire(blocking=False):
                    return self.send(429,{"error":"Voice transcription is busy. Try again."})
                try:
                    self.connection.settimeout(15)
                    audio=self.rfile.read(length)
                    if len(audio)!=length:
                        raise ValueError("Incomplete microphone recording.")
                    audio,diagnostics=normalize_voice(audio,kind)
                    options=CONFIG.get("assistant_ai",{})
                    model=options.get("asr_model") or "whisper-1"
                    language=options.get("asr_language","en")
                    boundary=uuid.uuid4().hex
                    fields={"model":model,"temperature":"0"}
                    if language:
                        fields["language"]=language
                    for value in fields.values():
                        if not isinstance(value,str) or len(value)>200 or any(c in value for c in "\r\n"):
                            raise ValueError("Invalid local speech model or language configuration.")
                    body="".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n' for key,value in fields.items()).encode()
                    body+=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="voice.wav"\r\n'
                           'Content-Type: audio/wav\r\n\r\n').encode()+audio+f'\r\n--{boundary}--\r\n'.encode()
                    result=local_post(asr,body,"multipart/form-data; boundary="+boundary,timeout=90)
                    if not isinstance(result,dict) or not isinstance(result.get("text"),str):
                        raise ValueError("No readable speech was returned.")
                    text=result["text"].strip()[:1000]
                    # Preserve legitimate speech, but flag a common symptom of Whisper
                    # guessing on noise rather than declaring success without review.
                    warning=""
                    if not text:
                        warning="No speech recognized. Listen to your recording and check microphone volume."
                    elif re.fullmatch(r"(?:thank you|thanks|thank you very much|thanks for watching|thank you for watching)[.!? ]*",text,re.I):
                        warning="If you did not say this, listen to the recording and check the microphone input; Whisper can guess on unclear audio."
                    return self.send(200,{"text":text,"diagnostics":diagnostics,"warning":warning})
                finally:
                    _voice_slot.release()
            if path.startswith("/api/google/"):
                if not self.auth_enabled():
                    return self.send(403, {"error":"Enable household sign-in to use Google Calendar."})
                data = self.read_json()
                if not isinstance(data,dict):
                    raise GoogleError("Invalid request.")
                account = data.get("account")
                if path == "/api/google/connect":
                    return self.send(200, {"url":GOOGLE.authorize_url(account, AUTH.digest(self.session_token()))})
                if path == "/api/google/select":
                    GOOGLE.select(account, data.get("calendars"))
                elif path == "/api/google/disconnect":
                    GOOGLE.disconnect(account)
                elif path == "/api/google/event":
                    action = data.get("action")
                    if action not in ("create","update","delete"):
                        raise GoogleError("Invalid event action.")
                    event_id = data.get("eventId") if action != "create" else None
                    if action != "create" and not isinstance(event_id,str):
                        raise GoogleError("An event ID is required.")
                    GOOGLE.mutate(account,data.get("calendarId"),event_id,data.get("etag"),
                                  data.get("fields"),delete=action=="delete")
                else:
                    return self.send(404, {"error":"Not found."})
                invalidate_calendar()
                return self.send(200, {"ok":True})
            if path.startswith("/api/meals/") or path in ("/api/groceries", "/api/groceries/scan", "/api/groceries/walmart-search"):
                if not self.signed_in():
                    return self.send(403, {"error":"Enable household sign-in to use meal planning."})
                if path == "/api/groceries/scan":
                    return self.scan_import_photo(grocery=True)
                data = self.read_json()
                if not isinstance(data,dict):
                    raise ValueError("Invalid meal or grocery request.")
                if path == "/api/meals/save":
                    return self.send(200, MEALS.save(data.get("meal"),data.get("id")))
                if path == "/api/meals/delete":
                    MEALS.delete(data.get("id"))
                    return self.send(200, {"ok":True})
                if path == "/api/groceries/walmart-search":
                    items=MEALS.grocery(data.get("week"))["items"]
                    item=next((item for item in items if item["id"]==data.get("id") and item["state"]=="needed"),None)
                    if item is None:
                        raise ValueError("That grocery is no longer on the needed list.")
                    query=data.get("searchQuery",item["walmartQuery"])
                    if not isinstance(query,str) or not query.strip() or len(query)>300:
                        raise ValueError("Enter a search phrase up to 300 characters.")
                    return self.send(200,{"products":walmart_search.search(CONFIG.get("walmart_search",{}),query.strip())})
                if path == "/api/groceries":
                    result=MEALS.grocery_change(data.get("week"),data)
                    if "items" in result:
                        result["walmartSearchEnabled"]=walmart_search.enabled(CONFIG.get("walmart_search",{}))
                    return self.send(200,result)
                return self.send(404, {"error":"Not found."})
            if path.startswith("/api/recipes/"):
                if not self.signed_in():
                    return self.send(403, {"error": "Enable household sign-in to use recipes."})
                if path == "/api/recipes/photo":
                    return self.upload_photo(RECIPES.photos, recipe=True)
                if path == "/api/recipes/scan":
                    return self.scan_import_photo()
                if path == "/api/recipes/video":
                    return self.upload_recipe_video()
                data = self.read_json()
                if not isinstance(data, dict):
                    raise ValueError("Invalid recipe request.")
                if path == "/api/recipes/save":
                    return self.send(200, RECIPES.save(data.get("recipe"), data.get("id")))
                if path == "/api/recipes/delete":
                    RECIPES.delete(data.get("id"))
                    return self.send(200, {"ok": True})
                if path == "/api/recipes/import":
                    return self.send(200, import_url(data.get("url")))
                if path == "/api/recipes/link":
                    return self.send(200, import_link(data.get("url"), CONFIG.get("recipe_import", {})))
                if path == "/api/recipes/transcript":
                    transcript = data.get("transcript")
                    if not isinstance(transcript,str) or not 1 <= len(transcript.strip()) <= 20000:
                        raise ValueError("Enter a transcript of up to 20,000 characters.")
                    source = data.get("video_source", "")
                    if source:
                        if not isinstance(source,str) or len(source)>2000:
                            raise ValueError("Invalid video source.")
                        name, source, _ = platform(source)
                        if not name:
                            raise ValueError("Use a supported social video URL.")
                    key = VIDEO.reserve()
                    VIDEO.start(key, transcript=transcript, video_source=source)
                    return self.send(202, {"id":key})
                return self.send(404, {"error": "Not found."})
            if path in ("/api/holiday-art/leif-erikson/upload", "/api/holiday-art/leif-erikson/remove"):
                if not self.signed_in():
                    return self.send(403, {"error":"Enable household sign-in to use holiday pictures."})
                if path.endswith("/upload"):
                    return self.upload_photo(HOLIDAY_ART_DIR, holiday=True)
                if not _upload_slot.acquire(blocking=False):
                    return self.send(429, {"error":"Another photo is uploading. Please retry."})
                try:
                    art = photo_file(HOLIDAY_ART_DIR, LEIF_ART)
                    if art:
                        art.unlink(missing_ok=True)
                    return self.send(200, {"ok":True})
                finally:
                    _upload_slot.release()
            if path == "/api/photos/upload":
                if not self.auth_enabled():
                    return self.send(403, {"error": "Enable household sign-in to upload photos."})
                return self.upload_photo()
            if path == "/api/settings":
                if not self.auth_enabled():
                    return self.send(403, {"error": "Enable household sign-in to edit settings."})
                data = self.read_json()
                with _settings_lock:
                    updated = update_preferences(CONFIG, data, photo_urls(PHOTOS_DIR))
                    write_private_json(DATA_DIR / "config.json", updated)
                    CONFIG.update(updated)
                    invalidate_calendar()
                    for key in list(_cache):
                        if key.startswith("wx:"):
                            _cache.pop(key, None)
                    return self.send(200, preferences(CONFIG))
            return self.legacy_post()
        except GoogleError as e:
            return self.send(e.status, {"error":str(e)})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except Exception as e:
            print(f"request failed: {type(e).__name__}", flush=True)
            return self.send(500, {"error": "Request failed."})

    def upload_recipe_video(self):
        if self.headers.get("X-Homeboard-Request") != "1" or self.headers.get_content_type() not in {
                "video/mp4", "video/quicktime", "video/webm", "application/octet-stream"}:
            raise ValueError("Use MP4, MOV or WebM video.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_VIDEO:
            return self.send(413, {"error":"Video must be no larger than 100 MiB."})
        key = VIDEO.reserve()
        path = None
        try:
            self.connection.settimeout(30)
            with tempfile.NamedTemporaryFile(prefix="homeboard-video-", delete=False) as file:
                path = file.name
                remaining = length
                deadline = time.monotonic() + 180
                while remaining:
                    if time.monotonic() > deadline:
                        raise ValueError("Video upload timed out.")
                    chunk = self.rfile.read(min(remaining, 65536))
                    if not chunk:
                        raise ValueError("Incomplete video upload.")
                    file.write(chunk)
                    remaining -= len(chunk)
            VIDEO.start(key, path=path)
        except Exception:
            if path:
                Path(path).unlink(missing_ok=True)
            VIDEO.fail(key, "Video upload failed.")
            raise
        return self.send(202, {"id":key})

    def scan_import_photo(self, grocery=False):
        if (self.headers.get("X-Homeboard-Request") != "1"
                or self.headers.get_content_type() not in {"image/jpeg","image/png","image/webp","application/octet-stream"}):
            raise ValueError("Use a JPEG, PNG or WebP photo.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_PHOTO_BYTES:
            return self.send(413, {"error":"Photo must be no larger than 25 MiB."})
        key = VIDEO.reserve()
        try:
            self.connection.settimeout(30)
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("Incomplete image upload.")
            if grocery:
                VIDEO.start_grocery(key, data)
            else:
                VIDEO.start(key, image=data)
        except Exception:
            VIDEO.fail(key, "Photo upload failed.")
            raise
        return self.send(202, {"id":key})

    def upload_photo(self, directory=PHOTOS_DIR, recipe=False, holiday=False):
        if (self.headers.get("X-Homeboard-Request") != "1"
                or self.headers.get_content_type() not in {"image/jpeg", "image/png", "image/webp", "application/octet-stream"}):
            raise ValueError("Upload JPEG, PNG or WebP photos only.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_PHOTO_BYTES:
            return self.send(413, {"error": "Photo must be no larger than 25 MiB."})
        if not _upload_slot.acquire(blocking=False):
            return self.send(429, {"error": "Another photo is uploading. Please retry."})
        try:
            self.connection.settimeout(30)
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("Incomplete upload.")
            name, duplicate = store_photo(directory, data)
            if holiday:
                os.replace(directory / name, directory / LEIF_ART)
                return self.send(200, {"photo":"/api/holiday-art/leif-erikson"})
            return self.send(200 if duplicate else 201, {"photo": name if recipe else "/api/photos/" + name, "duplicate": duplicate})
        finally:
            _upload_slot.release()

    def legacy_post(self):
        parts = self.path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "spotify"] and parts[2] in SPOTIFY_ACTIONS:
            if not FAMILY.widget_visible("spotify"):
                return self.send(403, {"error":"Spotify is disabled in dashboard settings."})
            method, ep = SPOTIFY_ACTIONS[parts[2]]
            status, data = api("spotify", f"https://api.spotify.com/v1/me/player/{ep}", method)
            return self.send(200 if status < 300 else status, data or {"ok": True})
        self.send(404, {"error": "not found"})

    def auth(self, svc, callback, params):
        if svc not in OAUTH:
            return self.send(404, {"error": "unknown service"})
        redirect_uri = REDIRECT.format(port=PORT, svc=svc)
        if not callback:
            state = secrets.token_urlsafe(16)
            with _lock:
                expired = [key for key, (_, _, expiry) in _oauth_states.items() if expiry < time.time()]
                for key in expired:
                    _oauth_states.pop(key, None)
                if len(_oauth_states) >= 100:
                    return self.send(429, {"error": "Too many pending authorization attempts."})
                _oauth_states[state] = (svc, self.session_token() if self.auth_enabled() else None, time.time() + 600)
            return self.redirect(OAUTH[svc]["authorize"] + "?" + urllib.parse.urlencode({
                "response_type": "code", "client_id": CONFIG[svc]["client_id"],
                "redirect_uri": redirect_uri, "scope": OAUTH[svc]["scope"], "state": state,
                **OAUTH[svc].get("extra", {}),
            }))
        with _lock:
            state = _oauth_states.pop(params.get("state"), None)
        expected = self.session_token() if self.auth_enabled() else None
        if not state or state[:2] != (svc, expected) or state[2] < time.time() or "code" not in params:
            return self.send(400, {"error": "bad state or missing code"})
        token_request(svc, {"grant_type": "authorization_code", "code": params["code"], "redirect_uri": redirect_uri})
        _cache.pop(svc, None)
        self.send(200, f"<h2>{svc} connected.</h2><a href='/'>Back to the board</a>".encode(), "text/html")

    def static(self, path):
        rel = "index.html" if path == "/" else urllib.parse.unquote(path.lstrip("/"))
        file = (STATIC / rel).resolve()
        if STATIC.resolve() not in file.parents or not file.is_file():
            return self.send(404, {"error": "not found"})
        content_type = "application/manifest+json" if file.name == "manifest.webmanifest" else mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self.send(200, file.read_bytes(), content_type)


class Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second copy bind the same port silently, leaving
    # an old instance answering requests. Fail loudly there instead.
    allow_reuse_address = sys.platform != "win32"


if __name__ == "__main__":
    print(f"Homeboard on http://127.0.0.1:{PORT}  (and on this machine's LAN IP)")
    threading.Thread(target=sleep_loop, daemon=True).start()
    if packages_enabled():
        threading.Thread(target=packages_loop, daemon=True).start()
    Server(("0.0.0.0", PORT), Handler).serve_forever()
