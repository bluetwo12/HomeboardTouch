import tempfile
import unittest
from datetime import date
from family import FamilyStore, period, DEFAULT_LAYOUT
from homeboard_features import deduplicate_calendar_events

class FamilyTests(unittest.TestCase):
    def test_recurrence_and_shared_persistence(self):
        with tempfile.TemporaryDirectory() as root:
            store=FamilyStore(root)
            result=store.mutate({"action":"save","kind":"profiles","item":{"title":"Alex","avatar":"A","color":"#aabbcc","calendars":["family"]}})
            profile=result["profiles"][0]
            result=store.mutate({"action":"save","kind":"tasks","item":{"title":"Dishes","category":"chore","recurrence":"daily","assignee":profile["id"],"list":"Kitchen"}})
            task=result["tasks"][0]
            self.assertFalse(task["done"])
            store.mutate({"action":"complete","kind":"tasks","id":task["id"],"done":True})
            self.assertTrue(FamilyStore(root).get()["tasks"][0]["done"])
            tomorrow=date(2027,1,1) if date.today()!=date(2027,1,1) else date(2027,1,2)
            self.assertFalse(store.view(store.load(),tomorrow)["tasks"][0]["done"])
            store.mutate({"action":"delete","kind":"profiles","id":profile["id"]})
            self.assertEqual(store.get()["tasks"][0]["assignee"],"")
            store.mutate({"action":"save","kind":"announcements","item":{"title":"Dinner","body":"At six"}})
            store.mutate({"action":"save","kind":"countdowns","item":{"title":"Trip","date":"2027-05-01"}})
            self.assertEqual(FamilyStore(root).get()["announcements"][0]["body"],"At six")
            self.assertEqual(store.get()["countdowns"][0]["date"],"2027-05-01")
            layout=[dict(v) for v in reversed(DEFAULT_LAYOUT)]
            layout[0]["visible"]=False
            layout[0]["size"]="large"
            self.assertEqual(store.mutate({"action":"layout","layout":layout})["layout"],layout)
            with self.assertRaises(ValueError):store.mutate({"action":"layout","layout":layout[:-1]})
            with self.assertRaises(ValueError):store.mutate({"action":"save","kind":"tasks","item":{"title":"Invalid","category":"medication","list":"Health"}})
        self.assertEqual(period(date(2026,12,30),"weekly"),"2026-12-28")
        self.assertEqual(period(date(2026,12,30),"monthly"),"2026-12")
    def test_legacy_widget_switches_migrate_once(self):
        import json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as root:
            layout=[dict(item) for item in DEFAULT_LAYOUT]
            next(item for item in layout if item["id"]=="spotify")["visible"]=False
            Path(root,"family.json").write_text(json.dumps({"layout":layout}))
            legacy={"show_steps":False,"show_spotify":True}
            store=FamilyStore(root,legacy)
            self.assertFalse(store.widget_visible("steps"))
            self.assertFalse(store.widget_visible("spotify"))
            updated=store.layout()
            for item in updated:
                if item["id"] in ("steps","spotify"): item["visible"]=True
            store.mutate({"action":"layout","layout":updated})
            restarted=FamilyStore(root,legacy)
            self.assertTrue(restarted.widget_visible("steps"))
            self.assertTrue(restarted.widget_visible("spotify"))
            self.assertNotIn("layout_visibility_migrated",restarted.get())

    def test_cross_calendar_deduplication_is_display_only(self):
        base={"title":"Christmas Eve","allDay":True,"startDate":"2026-12-24","endDate":"2026-12-25"}
        a={**base,"calendar":"Holidays","color":"#123456"}
        b={**base,"calendarId":"google", "editable":True,"eventId":"e"}
        result=deduplicate_calendar_events([a,b])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["eventId"],"e")
        self.assertEqual(set(result[0]["calendarSources"]),{"Holidays","google"})
        self.assertEqual(len(deduplicate_calendar_events([a,a])),2)
        self.assertEqual(len(deduplicate_calendar_events([a,{**b,"startDate":"2026-12-25"}])),2)
