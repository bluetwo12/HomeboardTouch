"""Temporary mock server for browser smoke tests; never uses live credentials."""
import json, os, sys, tempfile, time
from urllib.parse import urlsplit
from datetime import date, timedelta
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, os.getcwd())
with tempfile.TemporaryDirectory() as directory:
    data=Path(directory)
    config=json.loads(Path("config.example.json").read_text())
    config["calendar"]["feeds"]=[]
    config["walmart_search"]={"searxng_url":"http://127.0.0.1:1"}
    config["recipe_ai"]={"ollama_url":"http://127.0.0.1:1","model":"fixture-vision"}
    config["auth"]={"enabled":True,"secure_cookie":True}
    config["display"]["calendar_return_minutes"]=1
    config["display"]["screensaver"]={"enabled":False,"idle_seconds":10,"photo_seconds":5}
    config["google_calendar"].update(client_id="mock-client",client_secret="mock-secret")
    (data/"config.json").write_text(json.dumps(config))
    (data/"google-calendar.json").write_text(json.dumps({"me":{"identity":"mock@example.test","refresh_token":"fake-refresh",
        "access_token":"fake-access","expires_at":time.time()+86400,
        "selected":[{"id":"mock@example.test","name":"Mock Google","role":"owner","color":"#327bc3"}]}}))
    os.environ["HOMEBOARD_DATA_DIR"]=str(data)
    from household_auth import set_password
    set_password(data,"browser-test-password")
    import server, recipe_video
    server.walmart_search.search=lambda config,query:[{"product":str(123456789+i),"title":f"{query} fixture {i+1}, 1 lb","url":f"https://www.walmart.com/ip/{123456789+i}"} for i in range(8)]
    def fake_extract(config,transcript="",path=None,image=None,progress=recipe_video.no_progress):
        progress("Preparing recipe photo" if image else "Extracting recipe with Ollama")
        return {"title":"","ingredients":["2 eggs","1 cup flour"],"steps":[],"notes":"Partial draft."}
    recipe_video.extract=fake_extract
    recipe_video.extract_grocery_photo=lambda config,image:{"items":["Milk","12 eggs"],"notes":""}
    start=date.today()
    end=start+timedelta(days=1)
    google_events={}
    def fake_google(url,method="GET",headers=None,form=None,body=None):
        path=urlsplit(url).path
        if path.endswith("/calendarList"):
            return 200,{"items":[{"id":"mock@example.test","summary":"Mock Google","primary":True,"accessRole":"owner"}]}
        if path.endswith("/events"):
            if method=="GET":
                return 200,{"items":list(google_events.values())}
            if method=="POST":
                key=str(time.time_ns())
                google_events[key]={"id":key,"etag":"v1","organizer":{"self":True},**body}
                return 200,google_events[key]
        if "/events/" in path:
            key=path.rsplit("/",1)[-1]
            if key not in google_events:
                return 404,{}
            if method=="GET":
                return 200,google_events[key]
            if method=="PATCH":
                google_events[key].update(body)
                google_events[key]["etag"]="v2"
                return 200,google_events[key]
            if method=="DELETE":
                del google_events[key]
                return 204,None
        return 404,{}
    server.GOOGLE.http=fake_google
    server.import_link=lambda url,cfg:{"kind":"social","platform":"YouTube","source":"https://www.youtube.com/watch?v=AbCdEf01234","title":"Mock video recipe","author":"Test cook","description":"2 cups pasta. Cook.","links":["https://food.example/recipe"],"warning":""}
    server.import_url=lambda url:{"title":"Linked pasta","ingredients":["2 cups pasta"],"steps":["Cook pasta."],"source":url}
    def fixture_calendar(selected_month=None):
        first,weeks,month,last=server.calendar_window(date.today(),server.CONFIG["calendar"],selected_month)
        return {"first":first.isoformat(),"weeks":weeks,"month":month.isoformat() if month else None,"event_end":last.isoformat(),"as_of":date.today().isoformat(),"errors":[],"events":([{"title":"Book Club","emoji":"📚","calendar":"Family","color":"#33b679","start":start.isoformat(),"end":end.isoformat(),"startDate":start.isoformat(),"endDate":end.isoformat(),"allDay":True}] if first <= start < last else [])+server.GOOGLE.events(first,last)[0]}
    server.fetch_calendar=fixture_calendar
    server.fetch_weather=lambda:{"current":{"temperature_2m":60,"apparent_temperature":60,"weather_code":0,"is_day":True},"daily":{"time":[start.isoformat()],"sunrise":[start.isoformat()+"T07:00"],"weather_code":[0],"temperature_2m_max":[65],"temperature_2m_min":[45]}}
    server.fetch_fitbit=lambda:{"steps":5000,"goal":10000}
    server.fetch_spotify=lambda:{"playing":False,"item":None}
    server.Server(("127.0.0.1",int(os.getenv("HOMEBOARD_TEST_PORT","18765"))),server.Handler).serve_forever()
