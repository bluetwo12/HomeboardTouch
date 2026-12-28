"""Temporary mock server for browser smoke tests; never uses live credentials."""
import json, os, sys, tempfile
from datetime import date, timedelta
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[1])
sys.path.insert(0, os.getcwd())
with tempfile.TemporaryDirectory() as directory:
    data=Path(directory)
    config=json.loads(Path("config.example.json").read_text())
    config["calendar"]["feeds"]=[]
    config["auth"]={"enabled":True,"secure_cookie":True}
    config["display"]["screensaver"]={"enabled":False,"idle_seconds":10,"photo_seconds":5}
    (data/"config.json").write_text(json.dumps(config))
    os.environ["HOMEBOARD_DATA_DIR"]=str(data)
    from household_auth import set_password
    set_password(data,"browser-test-password")
    import server
    start=date.today()
    end=start+timedelta(days=1)
    server.fetch_calendar=lambda:{"first":start.isoformat(),"weeks":server.CONFIG["calendar"]["weeks"],"errors":[],"events":[{"title":"Book Club","emoji":"📚","calendar":"Family","color":"#33b679","start":start.isoformat(),"end":end.isoformat(),"startDate":start.isoformat(),"endDate":end.isoformat(),"allDay":True}]}
    server.fetch_weather=lambda:{"current":{"temperature_2m":60,"apparent_temperature":60,"weather_code":0,"is_day":True},"daily":{"time":[start.isoformat()],"sunrise":[start.isoformat()+"T07:00"],"weather_code":[0],"temperature_2m_max":[65],"temperature_2m_min":[45]}}
    server.fetch_fitbit=lambda:{"steps":5000,"goal":10000}
    server.fetch_spotify=lambda:{"playing":False,"item":None}
    server.Server(("127.0.0.1",int(os.getenv("HOMEBOARD_TEST_PORT","18765"))),server.Handler).serve_forever()
