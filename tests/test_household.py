import importlib.util
import io
import math
import struct
import wave
import json
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from household_auth import HouseholdAuth, set_password
from household_settings import preferences

PASSWORD = "local-test-password"
JSON_HEADERS = {"Content-Type": "application/json", "X-Homeboard-Request": "1"}


class HouseholdHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        config = json.loads(Path("config.example.json").read_text())
        config["calendar"]["fun_holidays"] = False
        config["auth"] = {"enabled": True, "secure_cookie": True}
        config["fitbit"]["client_secret"] = "private-fixture"
        config["calendar"]["feeds"] = []
        (self.root / "config.json").write_text(json.dumps(config))
        set_password(self.root, PASSWORD)
        spec = importlib.util.spec_from_file_location("household_test_server", Path("server.py"))
        self.app = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"HOMEBOARD_DATA_DIR": str(self.root)}):
            spec.loader.exec_module(self.app)
        self.server = self.app.Server(("127.0.0.1", 0), self.app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, data=None, headers=None):
        headers = dict(headers or {})
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        con = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            con.request(method, path, body=data, headers=headers)
            response = con.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            con.close()

    def login(self):
        status, headers, body = self.request("POST", "/api/login", {"password": PASSWORD}, JSON_HEADERS)
        self.assertEqual(status, 200, body)
        issued = headers["Set-Cookie"]
        self.assertIn("HttpOnly", issued)
        self.assertIn("SameSite=Lax", issued)
        self.assertIn("Secure", issued)
        cookie = issued.split(";", 1)[0]
        status, _, body = self.request("GET", "/api/session", headers={"Cookie":cookie})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["authenticated"])
        return {"Cookie":cookie, "X-CSRF-Token":data["csrf"], **JSON_HEADERS}

    def test_private_routes_and_public_login_assets(self):
        status, headers, _ = self.request("GET", "/?kiosk=1")
        self.assertEqual(status, 302)
        self.assertIn("/login.html?", headers["Location"])
        self.assertIn("kiosk%3D1", headers["Location"])
        for path in ["/api/calendar", "/api/config", "/api/photos", "/api/settings", "/api/google", "/api/google/calendars?account=me", "/api/packages", "/api/weather", "/api/fitbit", "/api/spotify", "/auth/spotify", "/app.js", "/static/../config.json"]:
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 401)
        for path in ["/login.html", "/login.js", "/household.css", "/keyboard.js", "/keyboard.css", "/manifest.webmanifest", "/sw.js", "/icons/homeboard-192.png"]:
            self.assertEqual(self.request("GET", path)[0], 200)
        self.assertEqual(self.request("POST", "/api/photos/upload", b"photo", {"Content-Type":"image/jpeg"})[0], 401)
        self.assertEqual(self.request("POST", "/api/settings", {}, JSON_HEADERS)[0], 401)
        self.assertEqual(self.request("POST", "/api/google/event", {}, JSON_HEADERS)[0], 401)

    def test_blue_iris_shortcut(self):
        headers = self.login()
        settings = json.loads(self.request("GET", "/api/settings", headers=headers)[2])
        self.assertEqual(settings["blue_iris_url"], "")
        for invalid in ["javascript:alert(1)", "http://camera.local", "https://u:p@camera.example",
                        "https://camera.example/ui3.htm?session=secret", "https://camera.example/#token",
                        "https://camera.example\\@evil.example", "https://camera.example:bad"]:
            settings["blue_iris_url"] = invalid
            self.assertEqual(self.request("POST", "/api/settings", settings, headers)[0], 400)
        settings["blue_iris_url"] = "https://camera.example/ui3.htm"
        self.assertEqual(self.request("POST", "/api/settings", settings, headers)[0], 200)
        self.assertEqual(json.loads(self.request("GET", "/api/config", headers=headers)[2])["blue_iris_url"], settings["blue_iris_url"])
        self.assertEqual(json.loads((self.root / "config.json").read_text())["blue_iris_url"], settings["blue_iris_url"])
        self.assertEqual(self.request("GET", "/api/config")[0], 401)
        self.app.CONFIG["auth"]["enabled"] = False
        self.assertEqual(json.loads(self.request("GET", "/api/config")[2])["blue_iris_url"], "")

    def test_share_target_and_link_auth(self):
        from urllib.parse import urlencode, unquote
        url="https://youtu.be/AbCdEf01234"
        status, headers, _=self.request("GET","/share-recipe?"+urlencode({"text":"Watch "+url}))
        self.assertEqual(status,302)
        self.assertEqual(unquote(headers["Location"]),"/#recipe-import="+url)
        self.assertEqual(self.request("POST","/api/recipes/link",{"url":url},JSON_HEADERS)[0],401)
        headers=self.login()
        with patch.object(self.app,"import_link",return_value={"kind":"social","source":url}) as mock:
            status, _, body=self.request("POST","/api/recipes/link",{"url":url},headers)
            self.assertEqual(status,200)
            self.assertEqual(json.loads(body)["source"],url)
            mock.assert_called_once()
        self.assertEqual(self.request("POST","/api/recipes/transcript",{"transcript":"test","video_source":"https://bad.example"},headers)[0],400)

    def test_meal_calendar_and_shared_groceries(self):
        from datetime import date, timedelta
        today=date.today()
        first=today-timedelta(days=(today.weekday()-6)%7)
        week=first.isoformat()
        self.assertEqual(self.request("GET","/api/meals")[0],401)
        self.assertEqual(self.request("GET","/api/groceries")[0],401)
        headers=self.login()
        second=self.login()
        recipe={"title":"Pasta","servings":2,"ingredients":["2 cups pasta","100 g cheese"],"steps":["Cook."]}
        saved=json.loads(self.request("POST","/api/recipes/save",{"recipe":recipe},headers)[2])
        payload={"meal":{"date":today.isoformat(),"slot":"Dinner","recipeId":saved["id"],"servings":4}}
        self.assertEqual(self.request("POST","/api/meals/save",payload,{"Cookie":headers["Cookie"],**JSON_HEADERS})[0],403)
        code,_,body=self.request("POST","/api/meals/save",payload,headers)
        self.assertEqual(code,200,body)
        meal=json.loads(body)
        self.app.fetch_calendar=lambda:{"first":week,"weeks":4,"events":[],"errors":[]}
        result=json.loads(self.request("GET","/api/calendar",headers=second)[2])
        self.assertEqual(result["events"][0]["mealId"],meal["id"])
        self.assertEqual(result["events"][0]["title"],"Dinner: Pasta")
        grocery=json.loads(self.request("GET","/api/groceries?week="+week,headers=second)[2])
        self.assertEqual({x["text"] for x in grocery["items"]},{"4 cups pasta","200 g cheese"})
        key=grocery["items"][0]["id"]
        self.assertEqual(self.request("POST","/api/groceries",{"week":week,"action":"state","id":key,"state":"checked"},second)[0],200)
        shared=json.loads(self.request("GET","/api/groceries?week="+week,headers=headers)[2])
        self.assertEqual(next(x for x in shared["items"] if x["id"]==key)["state"],"checked")
        self.assertEqual(self.request("POST","/api/meals/delete",{"id":meal["id"]},headers)[0],200)
        self.assertEqual(json.loads(self.request("GET","/api/calendar",headers=second)[2])["events"],[])
        self.assertEqual(json.loads(self.request("GET","/api/groceries?week="+week,headers=second)[2])["items"],[])

    def test_fun_holidays_toggle_invalidates_browsed_calendar(self):
        from datetime import date
        today=date.today()
        year=today.year if today.month <= 2 else today.year+1
        path=f"/api/calendar?month={year}-02"
        headers=self.login()
        with patch.object(self.app.GOOGLE,"events",return_value=([],[])) as provider:
            first=json.loads(self.request("GET",path,headers=headers)[2])
            self.assertEqual(first["events"],[])
            values=json.loads(self.request("GET","/api/settings",headers=headers)[2])
            values["calendar_fun_holidays"]=True
            self.assertEqual(self.request("POST","/api/settings",values,headers)[0],200)
            result=json.loads(self.request("GET",path,headers=headers)[2])
            pizza=next(e for e in result["events"] if e["title"]=="National Pizza Day")
            self.assertEqual(pizza["startDate"],f"{year}-02-09")
            self.assertEqual(pizza["emoji"],"🍕")
            self.assertFalse(pizza["editable"])
            values["calendar_fun_holidays"]=False
            self.assertEqual(self.request("POST","/api/settings",values,headers)[0],200)
            self.assertEqual(json.loads(self.request("GET",path,headers=headers)[2])["events"],[])
            self.assertEqual(provider.call_count,3)

    def test_calendar_navigation_loads_separate_windows_and_live_meals(self):
        from datetime import date, timedelta
        today=date.today()
        future=(today.replace(day=1)+timedelta(days=65)).replace(day=1)+timedelta(days=14)
        month=future.strftime("%Y-%m")
        path="/api/calendar?month="+month
        self.assertEqual(self.request("GET",path)[0],401)
        headers=self.login()
        with patch.object(self.app.GOOGLE,"events",return_value=([],[])) as provider:
            current=json.loads(self.request("GET","/api/calendar",headers=headers)[2])
            result=json.loads(self.request("GET",path,headers=headers)[2])
            self.assertEqual(result["month"],month+"-01")
            self.assertEqual(current["month"],today.replace(day=1).isoformat())
            self.assertEqual(provider.call_count,2)
            self.assertEqual(self.request("GET",path,headers=headers)[0],200)
            self.assertEqual(provider.call_count,2)
            self.assertEqual(self.request("GET","/api/calendar?month=not-a-month",headers=headers)[0],400)
            self.assertEqual(self.request("GET","/api/calendar?month=1900-01",headers=headers)[0],400)
            recipe=json.loads(self.request("POST","/api/recipes/save",{"recipe":{"title":"Pasta","ingredients":["Pasta"],"steps":["Cook."]}},headers)[2])
            code,_,body=self.request("POST","/api/meals/save",{"meal":{"date":future.isoformat(),"slot":"Dinner","recipeId":recipe["id"],"servings":2}},headers)
            self.assertEqual(code,200,body)
            result=json.loads(self.request("GET",path,headers=headers)[2])
            self.assertEqual(result["events"][0]["title"],"Dinner: Pasta")
            self.assertEqual(json.loads(self.request("GET","/api/calendar",headers=headers)[2])["events"],[])
            self.assertEqual(provider.call_count,2)
            self.assertEqual(self.request("POST","/api/settings",preferences(self.app.CONFIG),headers)[0],200)
            self.assertEqual(self.request("GET",path,headers=headers)[0],200)
            self.assertEqual(provider.call_count,3)

    def test_walmart_search_requires_signin_and_needed_grocery(self):
        from datetime import date
        week=date.today().isoformat()
        route="/api/groceries/walmart-search"
        self.assertEqual(self.request("POST",route,{"week":week,"id":"none"},JSON_HEADERS)[0],401)
        headers=self.login()
        self.assertEqual(self.request("POST",route,{"week":week,"id":"none"},headers)[0],400)
        added=json.loads(self.request("POST","/api/groceries",{"week":week,"action":"add","text":"1 lb ground beef"},headers)[2])
        item=added["items"][0]
        self.assertFalse(added["walmartSearchEnabled"])
        self.app.CONFIG["walmart_search"]={"searxng_url":"http://local:9119"}
        public=json.loads(self.request("GET","/api/groceries?week="+week,headers=headers)[2])
        self.assertTrue(public["walmartSearchEnabled"])
        self.assertNotIn("searxng_url",public)
        with patch.object(self.app.walmart_search,"search",return_value=[{"product":"123456","title":"Ground beef","url":"https://www.walmart.com/ip/123456"}]) as lookup:
            status,_,body=self.request("POST",route,{"week":week,"id":item["id"],"query":"ignore me"},headers)
            self.assertEqual(status,200,body)
            self.assertEqual(json.loads(body)["products"][0]["product"],"123456")
            self.assertEqual(lookup.call_args.args[1],"ground beef")
            self.assertEqual(self.request("POST",route,{"week":week,"id":"none"},headers)[0],400)
            lookup.assert_called_once()
            status,_,body=self.request("POST",route,{"week":week,"id":item["id"],"searchQuery":"85/15 ground beef 1 lb"},headers)
            self.assertEqual(status,200,body)
            self.assertEqual(lookup.call_args.args[1],"85/15 ground beef 1 lb")
            for invalid in ("", "x"*301, 123):
                self.assertEqual(self.request("POST",route,{"week":week,"id":item["id"],"searchQuery":invalid},headers)[0],400)
            self.assertEqual(lookup.call_count,2)

    def test_grocery_photo_scan_and_save(self):
        import time
        photo=io.BytesIO()
        Image.new("RGB",(80,80),"white").save(photo,"PNG")
        data=photo.getvalue()
        self.assertEqual(self.request("POST","/api/groceries/scan",data,{"Content-Type":"image/png"})[0],401)
        headers=self.login()
        image_headers={**headers,"Content-Type":"image/png"}
        self.assertEqual(self.request("POST","/api/groceries/scan",data,{k:v for k,v in image_headers.items() if k!="X-CSRF-Token"})[0],403)
        self.app.VIDEO.config={"ollama_url":"http://localhost:11434","model":"vision"}
        self.assertTrue(json.loads(self.request("GET","/api/groceries",headers=headers)[2])["aiEnabled"])
        draft={"items":["Milk","Eggs"],"notes":"Check quantity."}
        with patch("recipe_video.extract_grocery_photo",return_value=draft):
            code,_,body=self.request("POST","/api/groceries/scan",data,image_headers)
            self.assertEqual(code,202,body)
            path="/api/groceries/job?id="+json.loads(body)["id"]
            for _ in range(50):
                job=json.loads(self.request("GET",path,headers=headers)[2])
                if job["state"]=="done": break
                time.sleep(.01)
        self.assertEqual(job["grocery"],draft)
        grocery=json.loads(self.request("GET","/api/groceries",headers=headers)[2])
        self.assertEqual(grocery["items"],[])
        code,_,body=self.request("POST","/api/groceries",{"week":grocery["week"],"action":"add_many","items":["Milk","12 eggs"]},headers)
        self.assertEqual(code,200,body)
        result=json.loads(body)
        self.assertEqual(len(result["addedIds"]),2)
        self.assertEqual({x["text"] for x in result["items"]},{"Milk","12 eggs"})

    def test_recipe_photo_scan_private_draft(self):
        import time
        photo=io.BytesIO()
        Image.new("RGB",(80,80),"white").save(photo,"PNG")
        data=photo.getvalue()
        self.assertEqual(self.request("POST","/api/recipes/scan",data,{"Content-Type":"image/png"})[0],401)
        headers=self.login()
        image_headers={**headers,"Content-Type":"image/png"}
        self.assertEqual(self.request("POST","/api/recipes/scan",data,{k:v for k,v in image_headers.items() if k!="X-CSRF-Token"})[0],403)
        self.app.VIDEO.config={"ollama_url":"http://localhost:11434","model":"vision"}
        draft={"title":"","ingredients":["2 eggs"],"steps":[]}
        with patch("recipe_video.extract",return_value=draft) as extract:
            code,_,body=self.request("POST","/api/recipes/scan",data,image_headers)
            self.assertEqual(code,202,body)
            path="/api/recipes/job?id="+json.loads(body)["id"]
            for _ in range(50):
                job=json.loads(self.request("GET",path,headers=headers)[2])
                if job["state"]=="done": break
                time.sleep(.01)
            self.assertEqual(extract.call_args.kwargs["image"],data)
        self.assertEqual(job["recipe"],draft)
        self.assertEqual(json.loads(self.request("GET","/api/recipes",headers=headers)[2])["recipes"],[])
        self.assertFalse(list(self.root.glob("recipe-photos/*.jpg")))
        self.assertEqual(self.request("POST","/api/recipes/save",{"recipe":draft},headers)[0],400)
        self.assertEqual(self.request("POST","/api/recipes/save",{"recipe":{**draft,"title":"Eggs"}},headers)[0],200)

    def test_recipes_private_crud(self):
        self.assertEqual(self.request("GET","/api/recipes")[0],401)
        headers=self.login()
        recipe={"title":"Pasta","servings":2,"ingredients":["2 cups pasta"],"steps":["Cook."]}
        self.assertEqual(self.request("POST","/api/recipes/save",{"recipe":recipe},{"Cookie":headers["Cookie"],**JSON_HEADERS})[0],403)
        status, _, body=self.request("POST","/api/recipes/save",{"recipe":recipe},headers)
        self.assertEqual(status,200)
        item=json.loads(body)
        self.assertEqual(json.loads(self.request("GET","/api/recipes",headers=headers)[2])["recipes"],[item])
        self.assertEqual(self.request("POST","/api/recipes/delete",{"id":item["id"]},headers)[0],200)
        self.assertEqual(self.request("POST","/api/recipes/transcript",{"transcript":"test"},headers)[0],400)
    def test_login_csrf_logout_and_expiry(self):
        self.assertEqual(self.request("POST", "/api/login", {"password":PASSWORD}, {"Content-Type":"application/json"})[0], 400)
        self.assertEqual(self.request("POST", "/api/login", {"password":"wrong-password-here"}, JSON_HEADERS)[0], 401)
        headers = self.login()
        self.assertEqual(self.request("GET", "/", headers=headers)[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", preferences(self.app.CONFIG), {"Cookie":headers["Cookie"], **JSON_HEADERS})[0], 403)
        self.assertEqual(self.request("POST", "/api/logout", headers={"Cookie":headers["Cookie"]})[0], 403)
        token = headers["Cookie"].split("=", 1)[1]
        self.assertTrue(HouseholdAuth(self.root).valid(token)) # sessions survive process restart
        self.assertEqual(self.request("POST", "/api/logout", headers=headers)[0], 200)
        self.assertFalse(HouseholdAuth(self.root).valid(token))
        self.assertEqual(self.request("GET", "/api/calendar", headers=headers)[0], 401)

    def test_settings_validate_persist_and_preserve_secrets(self):
        headers = self.login()
        status, _, body = self.request("GET", "/api/settings", headers=headers)
        self.assertEqual(status, 200)
        self.assertNotIn(b"private-fixture", body)
        values = json.loads(body)
        values["weeks"] = 7
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 400)
        values["weeks"] = 2
        values["calendar_view"] = "invalid"
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 400)
        values["calendar_view"] = "rolling"
        self.assertEqual(values["calendar_return_minutes"],3)
        for invalid in (0,31,True,1.5):
            values["calendar_return_minutes"]=invalid
            self.assertEqual(self.request("POST", "/api/settings", values, headers)[0],400)
        values["calendar_return_minutes"]=5
        values["screensaver"]["enabled"] = True
        values["emoji_rules"] = [{"emoji":"📗", "keywords":["Book club"]}]
        values["fitbit"] = {"client_secret":"overwrite"}
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 400)
        del values["fitbit"]
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 200)
        saved = json.loads((self.root/"config.json").read_text())
        self.assertEqual(saved["display"]["calendar_return_minutes"],5)
        self.assertEqual(saved["calendar"]["weeks"], 2)
        self.assertEqual(saved["calendar"]["view_mode"], "rolling")
        self.assertEqual(saved["calendar"]["emoji_rules"], values["emoji_rules"])
        self.assertTrue(saved["display"]["screensaver"]["enabled"])
        self.assertEqual(saved["fitbit"]["client_secret"], "private-fixture")
        self.assertEqual(self.app.CONFIG["calendar"]["weeks"], 2)

    def test_optional_widgets_disable_provider_requests_and_preserve_credentials(self):
        headers=self.login()
        settings=json.loads(self.request("GET","/api/settings",headers=headers)[2])
        self.assertNotIn("show_steps",settings)
        self.assertNotIn("show_spotify",settings)
        layout=json.loads(self.request("GET","/api/family",headers=headers)[2])["layout"]
        for item in layout:
            if item["id"] in ("steps","spotify"):
                self.assertTrue(item["visible"])
                item["visible"]=False
        self.assertEqual(self.request("POST","/api/family",{"action":"layout","layout":layout},headers)[0],200)
        saved=json.loads((self.root/"config.json").read_text())
        self.assertEqual(saved["fitbit"]["client_secret"],"private-fixture")
        public=json.loads(self.request("GET","/api/config",headers=headers)[2])
        self.assertIs(public["show_steps"],False)
        self.assertIs(public["show_spotify"],False)
        self.assertEqual(public["dashboard_layout"],layout)
        with patch.object(self.app,"fetch_fitbit") as fitbit, patch.object(self.app,"fetch_spotify") as spotify, patch.object(self.app,"api") as api:
            for path in ("/api/fitbit","/api/spotify"):
                self.assertEqual(json.loads(self.request("GET",path,headers=headers)[2]),{"disabled":True})
            self.assertEqual(self.request("POST","/api/spotify/play",{},headers)[0],403)
            fitbit.assert_not_called()
            spotify.assert_not_called()
            api.assert_not_called()
        for item in layout:
            if item["id"] in ("steps","spotify"):
                item["visible"]=True
        self.assertEqual(self.request("POST","/api/family",{"action":"layout","layout":layout},headers)[0],200)
        with patch.object(self.app,"fetch_fitbit",return_value={"steps":5000,"goal":10000}), patch.object(self.app,"fetch_spotify",return_value={"playing":False,"item":None}):
            self.assertEqual(json.loads(self.request("GET","/api/fitbit",headers=headers)[2])["steps"],5000)
            self.assertEqual(json.loads(self.request("GET","/api/spotify",headers=headers)[2])["playing"],False)

    def test_weather_animation_preference_and_weather_data_independence(self):
        headers = self.login()
        self.app.CONFIG["display"].pop("animate_weather", None)
        values = json.loads(self.request("GET", "/api/settings", headers=headers)[2])
        self.assertIs(values["animate_weather"], True)
        values["animate_weather"] = "false"
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 400)
        for enabled in (False, True):
            values["animate_weather"] = enabled
            self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 200)
            saved = json.loads((self.root / "config.json").read_text())
            self.assertIs(saved["display"]["animate_weather"], enabled)
            public = json.loads(self.request("GET", "/api/config", headers=headers)[2])
            self.assertIs(public["animate_weather"], enabled)
        values["animate_weather"] = False
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 200)
        with patch.object(self.app, "fetch_weather", return_value={"current":{"weather_code":63}}) as provider:
            result = json.loads(self.request("GET", "/api/weather", headers=headers)[2])
            self.assertEqual(result["current"]["weather_code"], 63)
            provider.assert_called_once()
        status, _, css = self.request("GET","/weather.css",headers=headers)
        self.assertEqual(status,200)
        self.assertIn(b"prefers-reduced-motion",css)

    def test_family_and_voice_auth_and_local_transcription(self):
        self.assertEqual(self.request("GET","/api/family")[0],401)
        self.assertEqual(self.request("POST","/api/family",{"action":"layout"},JSON_HEADERS)[0],401)
        headers=self.login()
        payload={"action":"save","kind":"tasks","item":{"category":"todo","title":"Buy bulbs","list":"Weekend"}}
        status,_,body=self.request("POST","/api/family",payload,headers)
        self.assertEqual(status,200,body)
        second=self.login()
        self.assertEqual(json.loads(self.request("GET","/api/family",headers=second)[2])["tasks"][0]["title"],"Buy bulbs")
        self.assertEqual(self.request("POST","/api/family",payload,{"Cookie":headers["Cookie"],**JSON_HEADERS})[0],403)
        self.app.CONFIG["recipe_ai"]["asr_url"]="http://127.0.0.1:8000/v1/audio/transcriptions"
        audio_headers={**headers,"Content-Type":"audio/wav"}
        buffer=io.BytesIO()
        with wave.open(buffer,"wb") as audio:
            audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(16000)
            audio.writeframes(b"".join(struct.pack("<h",round(2000*math.sin(i*.1))) for i in range(16000)))
        with patch.object(self.app,"local_post",return_value={"text":"set a timer for five minutes"}) as local:
            status,_,body=self.request("POST","/api/voice",buffer.getvalue(),audio_headers)
            self.assertEqual(status,200,body)
            result=json.loads(body)
            self.assertEqual(result["text"],"set a timer for five minutes")
            self.assertGreater(result["diagnostics"]["peak_dbfs"],-40)
            multipart=local.call_args.args[1]
            self.assertIn(b'filename="voice.wav"',multipart)
            self.assertIn(b"RIFF",multipart)
            self.assertIn(b"whisper-1",multipart)
            self.assertIn(b'name="language"\r\n\r\nen',multipart)
        with patch.object(self.app,"local_post",return_value={"text":"Thank you."}):
            status,_,body=self.request("POST","/api/voice",buffer.getvalue(),audio_headers)
            self.assertEqual(status,200,body)
            self.assertIn("Whisper",json.loads(body)["warning"])
        silent=io.BytesIO()
        with wave.open(silent,"wb") as audio:
            audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(16000);audio.writeframes(bytes(32000))
        with patch.object(self.app,"local_post") as local:
            status,_,body=self.request("POST","/api/voice",silent.getvalue(),audio_headers)
            self.assertEqual(status,400,body)
            self.assertIn(b"nearly silent",body)
            local.assert_not_called()
        self.assertEqual(self.request("POST","/api/voice",b"x",{"Content-Type":"audio/webm"})[0],401)

    def test_spoken_response_auth(self):
        payload={"text":"Hello"}
        self.assertEqual(self.request("POST","/api/assistant/speech",payload,JSON_HEADERS)[0],401)
        headers=self.login()
        self.assertEqual(self.request("POST","/api/assistant/speech",payload,{"Cookie":headers["Cookie"],**JSON_HEADERS})[0],403)
        with patch.object(self.app.local_assistant,"speak",return_value=b"RIFFfake") as local:
            status,returned,body=self.request("POST","/api/assistant/speech",payload,headers)
            self.assertEqual(status,200,body)
            self.assertEqual(returned["Content-Type"],"audio/wav")
            self.assertEqual(body,b"RIFFfake")
            local.assert_called_once()

    def test_local_assistant_auth_and_response(self):
        payload={"question":"What is for dinner?", "context":"Dinner: soup"}
        self.assertEqual(self.request("POST","/api/assistant",payload,JSON_HEADERS)[0],401)
        headers=self.login()
        self.assertEqual(self.request("POST","/api/assistant",payload,{"Cookie":headers["Cookie"],**JSON_HEADERS})[0],403)
        self.app.CONFIG["recipe_ai"].update(ollama_url="http://lyoton:11434",model="local")
        with patch.object(self.app.local_assistant,"local_post",return_value={"message":{"content":"Soup."}}) as local:
            status,_,body=self.request("POST","/api/assistant",payload,headers)
            self.assertEqual(status,200,body)
            self.assertEqual(json.loads(body)["answer"],"Soup.")
            local.assert_called_once()
        self.assertEqual(self.request("POST","/api/assistant",{"question":""},headers)[0],400)

    def test_weather_background_and_screensaver_settings(self):
        headers=self.login()
        self.app.CONFIG["display"].pop("weather_background",None)
        self.app.CONFIG["display"]["screensaver"].pop("mode",None)
        values=json.loads(self.request("GET","/api/settings",headers=headers)[2])
        self.assertEqual(values["weather_background"],{"intensity":"subtle","speed":"slow","day_night":True,"palette":"light"})
        self.assertEqual(values["screensaver"]["mode"],"photos")
        values["appearance"]["background_mode"]="weather"
        values["weather_background"]={"intensity":"immersive","speed":"fast","day_night":False,"palette":"dark"}
        values["screensaver"]["mode"]="weather"
        self.assertEqual(self.request("POST","/api/settings",values,headers)[0],200)
        saved=json.loads(self.request("GET","/api/config",headers=headers)[2])
        self.assertEqual(saved["background_mode"],"weather")
        self.assertEqual(saved["weather_background"],values["weather_background"])
        self.assertEqual(saved["screensaver"]["mode"],"weather")
        values["weather_background"]["palette"]="invalid"
        self.assertEqual(self.request("POST","/api/settings",values,headers)[0],400)
        values["weather_background"]["palette"]="light"
        self.assertEqual(self.request("POST","/api/settings",values,headers)[0],200)
        values["weather_background"]["speed"]="invalid"
        self.assertEqual(self.request("POST","/api/settings",values,headers)[0],400)
        values["weather_background"]["speed"]="slow"
        values["screensaver"]["mode"]="invalid"
        self.assertEqual(self.request("POST","/api/settings",values,headers)[0],400)

    def test_appearance_selection_and_legacy_compatibility(self):
        headers = self.login()
        for key in ("theme", "accent", "background_mode"):
            self.app.CONFIG["display"].pop(key, None)
        values = json.loads(self.request("GET", "/api/settings", headers=headers)[2])
        original = values["appearance"]["background"]
        self.assertEqual(values["appearance"]["theme"], "legacy")
        self.assertEqual(values["appearance"]["background_mode"], "image")
        values["appearance"].update(theme="warm", accent="violet", background_mode="plain")
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 200)
        saved = json.loads((self.root / "config.json").read_text())
        self.assertEqual(saved["display"]["background"], original)
        self.assertEqual(saved["display"]["background_mode"], "plain")
        self.assertEqual(saved["display"]["theme"], "warm")
        values["appearance"]["theme"] = "unsupported"
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 400)
        values["appearance"].update(theme="midnight", background_mode="image", background="https://external.example/image.jpg")
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 400)
        image = io.BytesIO()
        Image.new("RGB", (50, 50), "blue").save(image, format="PNG")
        status, _, body = self.request("POST", "/api/photos/upload", image.getvalue(), headers | {"Content-Type":"image/png"})
        self.assertEqual(status, 201)
        values["appearance"]["background"] = json.loads(body)["photo"]
        self.assertEqual(self.request("POST", "/api/settings", values, headers)[0], 200)
        self.assertEqual(json.loads(self.request("GET", "/api/config", headers=headers)[2])["background"], values["appearance"]["background"])
        self.assertEqual(json.loads(self.request("GET", "/api/settings", headers=headers)[2])["appearance"], values["appearance"])

    def test_leif_erikson_picture_is_private_and_separate_from_slideshow(self):
        route="/api/holiday-art/leif-erikson"
        headers=self.login()
        self.assertEqual(self.request("GET",route)[0],401)
        self.assertEqual(self.request("GET",route,headers=headers)[0],404)
        self.assertEqual(json.loads(self.request("GET","/api/holiday-art",headers=headers)[2]),{"leifErikson":False})
        buf=io.BytesIO()
        Image.new("RGB",(100,60),"yellow").save(buf,format="PNG")
        data=buf.getvalue()
        image_headers={**headers,"Content-Type":"image/png"}
        self.assertEqual(self.request("POST",route+"/upload",data,{"Content-Type":"image/png"})[0],401)
        self.assertEqual(self.request("POST",route+"/upload",data,{"Cookie":headers["Cookie"],"Content-Type":"image/png","X-Homeboard-Request":"1"})[0],403)
        self.assertEqual(self.request("POST",route+"/upload",b"not an image",image_headers)[0],400)
        self.assertEqual(self.request("POST",route+"/upload",data,image_headers)[0],200)
        status,_,body=self.request("GET",route,headers=headers)
        self.assertEqual(status,200)
        with Image.open(io.BytesIO(body)) as image:
            self.assertEqual(image.size,(100,60))
            self.assertEqual(image.format,"JPEG")
        self.assertTrue(json.loads(self.request("GET","/api/holiday-art",headers=headers)[2])["leifErikson"])
        self.assertEqual(json.loads(self.request("GET","/api/photos",headers=headers)[2])["photos"],[])
        self.assertEqual(self.request("POST",route+"/remove",{},headers)[0],200)
        self.assertEqual(self.request("GET",route,headers=headers)[0],404)

    def test_photo_upload_and_dedup(self):
        headers = self.login() | {"Content-Type":"image/png"}
        stream = io.BytesIO()
        Image.new("RGB",(100,80),"red").save(stream,format="PNG")
        picture = stream.getvalue()
        self.assertEqual(self.request("POST","/api/photos/upload",b"not an image",headers)[0],400)
        self.assertEqual(self.request("POST","/api/photos/upload",picture,{k:v for k,v in headers.items() if k!="X-CSRF-Token"})[0],403)
        status, _, body = self.request("POST","/api/photos/upload",picture,headers)
        self.assertEqual(status,201,body)
        info = json.loads(body)
        self.assertFalse(info["duplicate"])
        status, _, body = self.request("POST","/api/photos/upload",picture,headers)
        self.assertEqual(status,200)
        self.assertTrue(json.loads(body)["duplicate"])
        status, _, body = self.request("GET","/api/photos",headers=headers)
        self.assertEqual(json.loads(body)["photos"],[info["photo"]])
        status, response_headers, body = self.request("GET",info["photo"],headers=headers)
        self.assertEqual(status,200)
        self.assertEqual(response_headers["Content-Type"],"image/jpeg")
        with Image.open(io.BytesIO(body)) as image:
            self.assertEqual(image.size,(100,80))
            self.assertFalse(image.getexif())
        self.assertEqual(self.request("GET",info["photo"])[0],401)

    def test_password_rotation_and_missing_credentials_fail_closed(self):
        headers = self.login()
        set_password(self.root,"another-local-password")
        self.assertEqual(self.request("GET","/api/settings",headers=headers)[0],401)
        (self.root/"household-auth.json").unlink()
        self.assertEqual(self.request("POST","/api/login",{"password":PASSWORD},JSON_HEADERS)[0],503)
        self.assertEqual(self.request("GET","/api/settings")[0],401)

    def test_login_throttle(self):
        for _ in range(8):
            self.assertTrue(self.app.AUTH.allow_attempt("test-device"))
        self.assertFalse(self.app.AUTH.allow_attempt("test-device"))
        self.assertTrue(self.app.AUTH.allow_attempt("another-device"))


if __name__ == "__main__":
    unittest.main()
