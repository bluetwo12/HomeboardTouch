import unittest
from datetime import date
from fun_holidays import holiday_events, CALENDAR_ID
from household_settings import preferences, update_preferences
from homeboard_features import deduplicate_calendar_events


class FunHolidayTests(unittest.TestCase):
    def test_curated_months_and_recurring_rules(self):
        for year in (2026, 2027, 2028):
            events = holiday_events(date(year, 1, 1), date(year+1, 1, 1))
            self.assertEqual(len(events), 25)
            for month in range(1,13):
                self.assertEqual(sum(e["startDate"].startswith(f"{year}-{month:02d}") for e in events), 3 if month == 10 else 2)
            by_title = {e["title"]:e for e in events}
            self.assertEqual(by_title["National Pizza Day"]["startDate"], f"{year}-02-09")
            donut = date.fromisoformat(by_title["National Doughnut Day"]["startDate"])
            icecream = date.fromisoformat(by_title["National Ice Cream Day"]["startDate"])
            self.assertEqual((donut.month,donut.weekday()), (6,4))
            self.assertTrue(1 <= donut.day <= 7)
            self.assertEqual((icecream.month,icecream.weekday()), (7,6))
            self.assertTrue(15 <= icecream.day <= 21)
            self.assertEqual(by_title["Pi Day"]["startDate"],f"{year}-03-14")
            self.assertEqual(by_title["Leif Erikson Day"]["startDate"],f"{year}-10-09")
            self.assertTrue(by_title["Leif Erikson Day"]["national_observance"])
            for e in events:
                self.assertTrue(e["allDay"])
                self.assertFalse(e["editable"])
                self.assertEqual(e["calendarId"],CALENDAR_ID)
                self.assertEqual(e["source"],"fun_holiday")
                self.assertTrue(e["emoji"])
                self.assertEqual((date.fromisoformat(e["endDate"])-date.fromisoformat(e["startDate"])).days,1)

    def test_exclusive_window_cross_year(self):
        events=holiday_events(date(2026,12,13),date(2027,1,29))
        self.assertEqual([e["title"] for e in events],["National Cocoa Day","National Popcorn Day"])
        self.assertEqual(holiday_events(date(2027,2,10),date(2027,2,20)),[])

    def test_deduplicate_preserves_real_editable_event(self):
        fun=holiday_events(date(2027,2,9),date(2027,2,10))[0]
        google={**fun,"source":"google","calendarId":"personal","calendar":"Personal","editable":True,"eventId":"event123"}
        merged=deduplicate_calendar_events([google,fun])
        self.assertEqual(len(merged),1)
        self.assertEqual(merged[0]["eventId"],"event123")
        self.assertTrue(merged[0]["editable"])
        self.assertIn(CALENDAR_ID,merged[0]["calendarSources"])

    def test_settings_default_and_backward_compatibility(self):
        config={"calendar":{"feeds":[]}}
        p=preferences(config)
        self.assertTrue(p["calendar_fun_holidays"])
        del p["calendar_fun_holidays"]
        self.assertTrue(update_preferences(config,p)["calendar"]["fun_holidays"])
        p["calendar_fun_holidays"]=False
        self.assertFalse(update_preferences(config,p)["calendar"]["fun_holidays"])
        p["calendar_fun_holidays"]="false"
        with self.assertRaises(ValueError): update_preferences(config,p)
