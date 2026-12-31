import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from google_calendar import API, SCOPES, TOKEN_URL, GoogleCalendar, GoogleError, event_fields


class GoogleCalendarTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.calls=[]
        self.current={"id":"event-1","summary":"Book club","etag":'"version-1"',
                      "start":{"date":"2027-01-01"},"end":{"date":"2027-01-02"},"organizer":{"self":True}}
        self.config={"client_id":"fixture-id","client_secret":"fixture-secret",
                     "redirect_uri":"http://127.0.0.1:8080/auth/google/calendar/callback",
                     "accounts":[{"id":"me","name":"Me","color":"#123456"},{"id":"partner","name":"Partner","color":"#654321"}]}
        self.google=GoogleCalendar(self.tmp.name,self.config,self.transport)

    def transport(self,url,method="GET",headers=None,form=None,body=None):
        self.calls.append((url,method,headers,form,body))
        if url==TOKEN_URL:
            code=form.get("code",form.get("refresh_token","").removeprefix("refresh-"))
            return 200,{"access_token":"access-"+code,"refresh_token":"refresh-"+code,"scope":" ".join(SCOPES),"expires_in":3600}
        account=headers["Authorization"].removeprefix("Bearer access-")
        path=urlsplit(url).path
        if path.endswith("/calendarList"):
            return 200,{"items":[{"id":account+"@example.test","summary":account,"primary":True,"accessRole":"owner"},
                                {"id":"shared@example.test","summary":"Shared","accessRole":"reader","backgroundColor":"#00aaff"}]}
        if path.endswith("/events/event-1") and method=="GET":
            return 200,self.current
        if path.endswith("/events") and method=="GET":
            if "pageToken=next" not in url:
                return 200,{"items":[self.current],"nextPageToken":"next"}
            return 200,{"items":[{"id":"timed","summary":"Dinner","start":{"dateTime":"2027-01-02T17:00:00-05:00"},"end":{"dateTime":"2027-01-02T18:00:00-05:00"},"etag":"t"}]}
        if method in ("PATCH","POST","DELETE"):
            return 204 if method=="DELETE" else 200,{}
        return 404,{}

    def connect(self,slot,identity):
        query=parse_qs(urlsplit(self.google.authorize_url(slot,"session")).query)
        self.assertEqual(query["code_challenge_method"],["S256"])
        self.assertEqual(query["access_type"],["offline"])
        self.google.callback({"code":identity,"state":query["state"][0]},"session")

    def test_two_accounts_and_no_token_leak(self):
        self.connect("me","first")
        self.connect("partner","second")
        status=self.google.status()
        self.assertEqual([a["identity"] for a in status["accounts"]],["first@example.test","second@example.test"])
        self.assertNotIn("refresh-",json.dumps(status))
        self.assertNotIn("fixture-secret",json.dumps(status))
        self.assertEqual(self.google.calendars("me")[0]["color"],"#123456")
        self.assertEqual(self.google.calendars("partner")[0]["color"],"#654321")

    def test_invalid_oauth_state_and_duplicate_identity(self):
        query=parse_qs(urlsplit(self.google.authorize_url("me","session")).query)
        with self.assertRaises(GoogleError):
            self.google.callback({"code":"first","state":query["state"][0]},"other")
        with self.assertRaises(GoogleError):
            self.google.callback({"code":"first","state":query["state"][0]},"session")
        self.connect("me","first")
        with self.assertRaises(GoogleError):
            self.connect("partner","first")
        self.assertFalse(self.google.status()["accounts"][1]["connected"])

    def test_refresh_selection_pagination_and_dedup(self):
        self.connect("me","first")
        self.connect("partner","second")
        for slot,calendar in (("me","first"),("partner","second")):
            self.google.select(slot,[{"id":calendar+"@example.test","color":"#123456"},{"id":"shared@example.test","color":"#654321"}])
        data=self.google.load()
        data["me"]["expires_at"]=0
        self.google.save(data)
        self.assertEqual(self.google.access("me"),"access-first")
        self.assertTrue(any(c[3] and c[3].get("grant_type")=="refresh_token" for c in self.calls))
        events,errors=self.google.events(date(2027,1,1),date(2027,1,8))
        self.assertEqual(errors,[])
        self.assertEqual(len(events),6)  # 3 unique calendars × 2 pages
        self.assertEqual(sum(e["calendarId"]=="shared@example.test" for e in events),2)
        self.assertEqual(events[0]["startDate"],"2027-01-01")
        self.assertTrue(events[0]["editable"])
        self.assertFalse(next(e for e in events if e["calendarId"]=="shared@example.test")["editable"])
        self.assertTrue(any("singleEvents=true" in c[0] for c in self.calls))

    def test_create_patch_delete_conflict_and_readonly(self):
        self.connect("me","first")
        self.google.select("me",[{"id":"first@example.test","color":"#123456"},{"id":"shared@example.test","color":"#654321"}])
        fields={"title":"Book club","start":"2027-01-01","end":"2027-01-02","allDay":True}
        self.assertTrue(self.google.mutate("me","first@example.test",fields=fields)["ok"])
        self.assertEqual(self.calls[-1][1],"POST")
        self.assertEqual(self.calls[-1][4]["start"],{"date":"2027-01-01"})
        self.google.mutate("me","first@example.test","event-1",'"version-1"',fields)
        self.assertEqual(self.calls[-1][1],"PATCH")
        self.assertEqual(self.calls[-1][2]["If-Match"],'"version-1"')
        with self.assertRaises(GoogleError) as exc:
            self.google.mutate("me","first@example.test","event-1","stale",fields)
        self.assertEqual(exc.exception.status,409)
        with self.assertRaises(GoogleError):
            self.google.mutate("me","shared@example.test",fields=fields)
        self.current["attendees"]=[{"email":"guest@example.test"}]
        with self.assertRaises(GoogleError):
            self.google.mutate("me","first@example.test","event-1",'"version-1"',delete=True)
        del self.current["attendees"]
        self.google.mutate("me","first@example.test","event-1",'"version-1"',delete=True)
        self.assertEqual(self.calls[-1][1],"DELETE")
        self.google.disconnect("me")
        self.assertFalse(self.google.status()["accounts"][0]["connected"])

    def test_validate_and_reject_unselected_calendar(self):
        with self.assertRaises(GoogleError):
            event_fields({"title":"Bad","allDay":False,"start":"2027-01-01T10:00","end":"2027-01-01T11:00"})
        with self.assertRaises(GoogleError):
            event_fields({"title":"Bad","allDay":True,"start":"2027-01-02","end":"2027-01-01"})
        self.connect("me","first")
        with self.assertRaises(GoogleError):
            self.google.select("me",[{"id":"unavailable","color":"#123456"}])


if __name__=="__main__":
    unittest.main()
