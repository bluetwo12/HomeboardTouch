"""Google Calendar API integration for separately authorized household accounts.

The caller supplies the HTTP transport (mockable in tests). Credentials and
calendar selections stay on the server; Google remains the source of truth.
"""
import base64
import hashlib
import re
import secrets
import threading
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
import json

from household_auth import write_private_json

API = "https://www.googleapis.com/calendar/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = ("https://www.googleapis.com/auth/calendar.events",
          "https://www.googleapis.com/auth/calendar.calendarlist.readonly")
WRITE_ROLES = {"owner", "writer"}
READ_ROLES = WRITE_ROLES | {"reader"}
MAX_PAGES = 40


class GoogleError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def segment(value):
    if not isinstance(value, str) or not value or len(value) > 1024 or value in (".", ".."):
        raise GoogleError("Invalid calendar or event ID.")
    return quote(value, safe="")


def valid_color(color):
    return isinstance(color, str) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", color))


def editable(event, calendar):
    # Do not accidentally send invites, change a special event, or edit a series.
    return (calendar.get("role") in WRITE_ROLES and event.get("eventType", "default") == "default"
            and not event.get("attendees") and not event.get("recurrence")
            and not event.get("locked") and event.get("status") != "cancelled"
            and event.get("organizer", {}).get("self") is not False
            and isinstance(event.get("etag"), str))


def event_fields(data):
    """Only title and start/end are writable; offset-bearing timestamps avoid ambiguity."""
    if not isinstance(data, dict) or set(data) != {"title", "allDay", "start", "end"}:
        raise GoogleError("Invalid event fields.")
    title = data["title"]
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 250 or type(data["allDay"]) is not bool:
        raise GoogleError("Enter an event title (up to 250 characters).")
    try:
        if data["allDay"]:
            start, end = (date.fromisoformat(data[k]) for k in ("start", "end"))
            if any(not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data[k]) for k in ("start", "end")):
                raise ValueError()
            key = "date"
        else:
            start, end = (datetime.fromisoformat(data[k]) for k in ("start", "end"))
            if start.utcoffset() is None or end.utcoffset() is None:
                raise ValueError()
            key = "dateTime"
        if end <= start:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise GoogleError("Choose valid dates/times with an end after the start.") from None
    return {"summary": title.strip(), "start": {key: start.isoformat()}, "end": {key: end.isoformat()}}


class GoogleCalendar:
    def __init__(self, directory, config, transport):
        self.path = Path(directory) / "google-calendar.json"
        self.config = config
        self.http = transport
        self.lock = threading.RLock()
        self.pending = {}

    def slots(self):
        return {a["id"]: a for a in self.config.get("accounts", [])
                if isinstance(a, dict) and isinstance(a.get("id"), str)
                and re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", a["id"])}

    def configured(self):
        uri = urlsplit(self.config.get("redirect_uri", ""))
        return bool(self.config.get("client_id") and self.config.get("client_secret")
                    and uri.hostname and not uri.username and not uri.password
                    and not uri.query and not uri.fragment and uri.path == "/auth/google/calendar/callback"
                    and (uri.scheme == "https" or (uri.scheme == "http" and uri.hostname in ("localhost", "127.0.0.1", "::1"))))

    def require_slot(self, slot):
        if not self.configured() or not isinstance(slot, str) or slot not in self.slots():
            raise GoogleError("Configure Google Calendar credentials and a valid household account slot.")

    def load(self):
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (ValueError, OSError):
            raise GoogleError("Google Calendar account storage cannot be read.", 503) from None

    def save(self, data):
        write_private_json(self.path, data)

    def status(self):
        with self.lock:
            data = self.load()
            return {"configured": self.configured(), "accounts": [
                {"id": slot, "name": cfg.get("name", slot), "connected": bool(data.get(slot, {}).get("refresh_token")),
                 "identity": data.get(slot, {}).get("identity", ""),
                 "selected": data.get(slot, {}).get("selected", [])}
                for slot, cfg in self.slots().items()]}

    def authorize_url(self, slot, session_id):
        self.require_slot(slot)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        with self.lock:
            now = time.time()
            self.pending = {k: v for k, v in self.pending.items() if v[3] > now}
            if len(self.pending) >= 100:
                raise GoogleError("Too many pending sign-ins; try again later.", 429)
            self.pending[state] = (slot, session_id, verifier, now + 600)
        return AUTHORIZE + "?" + urlencode({
            "client_id": self.config["client_id"], "redirect_uri": self.config["redirect_uri"],
            "response_type": "code", "scope": " ".join(SCOPES), "access_type": "offline",
            "prompt": "consent select_account", "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256",
        })

    def exchange(self, form):
        status, token = self.http(TOKEN_URL, "POST", form={
            **form, "client_id": self.config["client_id"], "client_secret": self.config["client_secret"],
        })
        if status != 200 or not isinstance(token, dict) or not token.get("access_token"):
            raise GoogleError("Google authorization failed. Reconnect the account.", 502)
        if token.get("scope") and not set(SCOPES).issubset(token["scope"].split()):
            raise GoogleError("Both requested Google Calendar permissions must be granted.", 403)
        return token

    def pages(self, access, path, params):
        result, page = [], None
        for _ in range(MAX_PAGES):
            query = dict(params)
            if page:
                query["pageToken"] = page
            status, body = self.http(API + path + "?" + urlencode(query), headers={"Authorization":"Bearer " + access})
            if status != 200 or not isinstance(body, dict):
                raise GoogleError("Google Calendar could not be read. Check account permissions or reconnect.", 502)
            result.extend(body.get("items", []))
            page = body.get("nextPageToken")
            if not page:
                return result
        raise GoogleError("Calendar response is too large; reduce the visible calendars.", 502)

    def callback(self, params, session_id):
        with self.lock:
            attempt = self.pending.pop(params.get("state"), None)
        if not attempt or attempt[1] != session_id or attempt[3] <= time.time() or not params.get("code"):
            raise GoogleError("Google sign-in expired, was cancelled, or did not match this device. Try again.")
        slot, _, verifier, _ = attempt
        self.require_slot(slot)
        token = self.exchange({"grant_type":"authorization_code", "code":params["code"],
                               "code_verifier":verifier, "redirect_uri":self.config["redirect_uri"]})
        calendars = self.pages(token["access_token"], "/users/me/calendarList", {"maxResults":250})
        primary = next((c for c in calendars if c.get("primary") and c.get("id")), None)
        if not primary or not token.get("refresh_token"):
            raise GoogleError("Google did not return a primary calendar or offline access. Reconnect and grant consent.", 403)
        identity = primary["id"]
        with self.lock:
            data = self.load()
            if any(k != slot and v.get("identity") == identity for k, v in data.items()):
                raise GoogleError("This Google account is already connected to another household slot.")
            old = data.get(slot, {})
            data[slot] = {"identity":identity, "access_token":token["access_token"],
                          "refresh_token":token["refresh_token"], "expires_at":time.time() + int(token.get("expires_in",3600)) - 60,
                          "selected":old.get("selected",[]) if old.get("identity") == identity else []}
            self.save(data)
        return slot

    def access(self, slot):
        self.require_slot(slot)
        with self.lock:
            data = self.load()
            record = data.get(slot, {})
            if not record.get("refresh_token"):
                raise GoogleError("Connect this Google account first.", 409)
            if record.get("expires_at",0) > time.time() and record.get("access_token"):
                return record["access_token"]
            token = self.exchange({"grant_type":"refresh_token", "refresh_token":record["refresh_token"]})
            record.update(access_token=token["access_token"], expires_at=time.time()+int(token.get("expires_in",3600))-60,
                          refresh_token=token.get("refresh_token",record["refresh_token"]))
            self.save(data)
            return record["access_token"]

    def calendars(self, slot):
        items = self.pages(self.access(slot), "/users/me/calendarList", {"maxResults":250})
        with self.lock:
            selected = {entry["id"]:entry for entry in self.load().get(slot,{}).get("selected",[])}
        calendars = []
        for c in items:
            if not c.get("id") or c.get("accessRole") not in READ_ROLES or c.get("deleted"):
                continue
            color = c.get("backgroundColor")
            fallback = self.slots()[slot].get("color","#527ea8")
            calendars.append({"id":c["id"],"name":c.get("summaryOverride") or c.get("summary") or "Calendar",
                              "role":c["accessRole"],"primary":bool(c.get("primary")),
                              "color":selected.get(c["id"],{}).get("color") or (fallback if c.get("primary") and valid_color(fallback) else (color if valid_color(color) else "#527ea8")),
                              "selected":c["id"] in selected})
        return calendars

    def select(self, slot, selections):
        if not isinstance(selections,list) or len(selections)>25:
            raise GoogleError("Select up to 25 calendars per account.")
        available = {c["id"]:c for c in self.calendars(slot)}
        result, seen = [], set()
        for item in selections:
            if not isinstance(item,dict) or set(item)!={"id","color"} or not valid_color(item["color"]) or not isinstance(item["id"],str):
                raise GoogleError("Invalid calendar selection or color.")
            calendar = available.get(item["id"])
            if not calendar or item["id"] in seen:
                raise GoogleError("Calendar is unavailable or duplicated.")
            seen.add(item["id"])
            result.append({"id":calendar["id"],"color":item["color"],"name":calendar["name"],"role":calendar["role"]})
        with self.lock:
            data=self.load()
            if slot not in data:
                raise GoogleError("Connect this account first.",409)
            data[slot]["selected"]=result
            self.save(data)
        return result

    def disconnect(self, slot):
        self.require_slot(slot)
        with self.lock:
            data=self.load()
            data.pop(slot,None)
            self.save(data)
            self.pending = {k:v for k,v in self.pending.items() if v[0] != slot}

    def events(self, first, last):
        """Bounded-window polling; merge shared Google calendars only once by calendar ID."""
        if not self.configured():
            return [], []
        with self.lock:
            data=self.load()
        events, errors, seen = [], [], set()
        for slot,cfg in self.slots().items():
            for selected in data.get(slot,{}).get("selected",[]):
                cal_id=selected["id"]
                if cal_id in seen:
                    continue
                try:
                    items=self.pages(self.access(slot), "/calendars/"+segment(cal_id)+"/events", {
                        "timeMin":datetime.combine(first,datetime.min.time()).astimezone().isoformat(),
                        "timeMax":datetime.combine(last,datetime.min.time()).astimezone().isoformat(),
                        "singleEvents":"true","showDeleted":"false","maxResults":250,"orderBy":"startTime",
                    })
                    seen.add(cal_id)
                    for e in items:
                        if e.get("status")=="cancelled" or not e.get("start") or not e.get("end") or not e.get("id"):
                            continue
                        all_day="date" in e["start"]
                        start=e["start"].get("date" if all_day else "dateTime")
                        end=e["end"].get("date" if all_day else "dateTime")
                        if not start or not end:
                            continue
                        events.append({"title":e.get("summary") or "(no title)","start":start,"end":end,"allDay":all_day,
                            **({"startDate":start,"endDate":end} if all_day else {}),
                            "calendar":selected["name"],"color":selected["color"],"source":"google",
                            "account":slot,"calendarId":cal_id,"eventId":e["id"],"etag":e.get("etag"),
                            "editable":editable(e,selected),"recurring":bool(e.get("recurringEventId"))})
                except (GoogleError, OSError, ValueError):
                    errors.append(cfg.get("name",slot)+" / "+selected["name"]+": Google Calendar unavailable.")
        return events,errors

    def mutate(self, slot, calendar_id, event_id=None, etag=None, fields=None, delete=False):
        # Recheck current permissions and event metadata, never trust client-supplied role.
        calendar=next((c for c in self.calendars(slot) if c["id"]==calendar_id and c["selected"]),None)
        if not calendar or calendar["role"] not in WRITE_ROLES:
            raise GoogleError("Select a writable calendar first.",403)
        url=API+"/calendars/"+segment(calendar_id)+"/events"
        headers={"Authorization":"Bearer "+self.access(slot)}
        if event_id is not None:
            url+="/"+segment(event_id)
            status,current=self.http(url,headers=headers)
            if status!=200 or not isinstance(current,dict) or not editable(current,calendar):
                raise GoogleError("This event is unavailable or cannot be edited here.",403)
            if not isinstance(etag,str) or etag!=current.get("etag"):
                raise GoogleError("Event changed in Google Calendar. Refresh before editing.",409)
            headers["If-Match"]=etag
        elif delete:
            raise GoogleError("An event ID is required.")
        method="DELETE" if delete else ("PATCH" if event_id is not None else "POST")
        body=None if delete else event_fields(fields)
        status,_=self.http(url+"?sendUpdates=none",method,headers=headers,body=body)
        if status in (409,412):
            raise GoogleError("Event changed in Google Calendar. Refresh before editing.",409)
        if not 200<=status<300:
            raise GoogleError("Google Calendar did not accept the change.",502)
        return {"ok":True}
