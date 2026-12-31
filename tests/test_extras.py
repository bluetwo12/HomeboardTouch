import json
import tempfile
import unittest
from unittest.mock import patch
from family import FamilyStore
from local_assistant import answer
from household_settings import preferences, update_preferences

class ExtrasTests(unittest.TestCase):
    def test_reward_balance_and_duplicate_completion(self):
        with tempfile.TemporaryDirectory() as root:
            f=FamilyStore(root)
            member=f.mutate({"action":"save","kind":"profiles","item":{"title":"Alex"}})["profiles"][0]["id"]
            task=f.mutate({"action":"save","kind":"tasks","item":{"title":"Dishes","category":"chore","assignee":member,"recurrence":"daily","points":10}})["tasks"][0]["id"]
            complete={"action":"complete","kind":"tasks","id":task,"done":True}
            self.assertEqual(f.mutate(complete)["profiles"][0]["points"],10)
            self.assertEqual(f.mutate(complete)["profiles"][0]["points"],10)
            self.assertEqual(f.mutate({**complete,"done":False})["profiles"][0]["points"],0)
            self.assertEqual(f.mutate(complete)["profiles"][0]["points"],10)
            reward=f.mutate({"action":"save","kind":"rewards","item":{"title":"Movie night","cost":8}})["rewards"][0]["id"]
            redeem={"action":"redeem","kind":"rewards","id":reward,"member":member}
            self.assertEqual(f.mutate(redeem)["profiles"][0]["points"],2)
            with self.assertRaises(ValueError):f.mutate(redeem)
            with self.assertRaises(ValueError):f.mutate({**complete,"done":False})
            self.assertEqual(FamilyStore(root).get()["profiles"][0]["points"],2)
            with self.assertRaises(ValueError):f.mutate({"action":"save","kind":"rewards","item":{"title":"Bad","cost":-2}})
    def test_model_config_and_read_only(self):
        cfg={"recipe_ai":{"ollama_url":"http://lyoton:11434","model":"qwen"},"assistant_ai":{"model":"small-model"}}
        with patch("local_assistant.local_post",return_value={"message":{"content":"Hello!"}}) as post:
            self.assertEqual(answer(cfg,{"question":"Hi","context":"Today: Monday"}),{"answer":"Hello!"})
            self.assertEqual(post.call_args.args[0],"http://lyoton:11434/api/chat")
            body=json.loads(post.call_args.args[1]);self.assertEqual(body["model"],"small-model")
            self.assertNotIn("tools",body)
            self.assertIn("cannot change data",body["messages"][0]["content"])
        with self.assertRaises(ValueError):answer(cfg,{"question":"x"*1501})
        with self.assertRaises(ValueError):answer({},{"question":"Hi"})
    def test_seasonal_backwards_compatibility(self):
        p=preferences({})
        self.assertEqual(p["seasonal_theme"],"off")
        p["seasonal_theme"]="christmas"
        self.assertTrue(p["seasonal_decorations"])
        p["seasonal_decorations"]=False
        self.assertFalse(update_preferences({},p)["display"]["seasonal_decorations"])
        p["seasonal_decorations"]="false"
        with self.assertRaises(ValueError):update_preferences({},p)
        del p["seasonal_decorations"]
        self.assertEqual(update_preferences({},p)["display"]["seasonal_theme"],"christmas")
        p["seasonal_theme"]="invalid"
        with self.assertRaises(ValueError):update_preferences({},p)

    def test_astronomy_location_and_events(self):
        import astronomy
        from astronomy_data import sky
        now=astronomy.Time("2026-12-29T01:00:00Z")
        result=sky({"lat":34.3,"lon":-79.88},now)
        self.assertTrue(0<=result["moon"]["illumination"]<=100)
        self.assertEqual(len(result["milestones"]),4)
        self.assertEqual(result["milestones"][0]["name"],"Last quarter")
        self.assertTrue(all(10<=p["altitude"]<=90 for p in result["planets"]))
        self.assertEqual(result["season"]["name"],"March equinox")
        with self.assertRaises(ValueError):sky({"lat":91,"lon":0},now)
