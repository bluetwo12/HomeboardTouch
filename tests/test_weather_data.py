import copy
from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from weather_data import fetch, code_for, nearby_station
from household_settings import preferences, update_preferences

NOW = datetime(2026, 12, 30, 18, 30, tzinfo=timezone.utc)
LOC = {"lat":34.2999,"lon":-79.8762,"units":"fahrenheit"}
NWS = "https://api.weather.gov"
OM = {"timezone":"America/New_York","current":{"time":"2026-12-30T13:00","temperature_2m":48,"apparent_temperature":41.4,"weather_code":3,"is_day":1},
      "daily":{"time":["2026-12-30","2026-12-31","2027-01-07"],"weather_code":[3,3,51],"temperature_2m_max":[49,50,55],"temperature_2m_min":[30,31,32],
               "sunrise":["2026-12-30T07:25","2026-12-31T07:25","2027-01-07T07:25"],"sunset":["2026-12-30T17:18","2026-12-31T17:19","2027-01-07T17:20"]}}

def station(sid, x=-79.87, y=34.30):
    return {"geometry":{"coordinates":[x,y]},"properties":{"stationIdentifier":sid,"name":sid+" Airport"}}

def obs(stamp, temperature=11.1, description="Fair"):
    return {"properties":{"timestamp":stamp,"temperature":{"value":temperature,"unitCode":"wmoUnit:degC"},
                          "textDescription":description,"windChill":{"value":None},"heatIndex":{"value":None}}}

def period(stamp, daytime, temp, desc):
    return {"startTime":stamp,"isDaytime":daytime,"temperature":temp,"temperatureUnit":"F","shortForecast":desc}

class WeatherTest(unittest.TestCase):
    def setUp(self):
        self.responses = {
            NWS+"/points/34.2999,-79.8762":{"properties":{"timeZone":"America/New_York","observationStations":NWS+"/stations-list","forecast":NWS+"/forecast"}},
            NWS+"/stations-list":{"features":[station("STALE"),station("KUDG"),station("DISTANT",-90,35)]},
            NWS+"/stations/STALE/observations/latest":obs("2026-12-30T15:00:00+00:00"),
            NWS+"/stations/KUDG/observations/latest":obs("2026-12-30T18:15:00+00:00"),
            NWS+"/forecast":{"properties":{"periods":[period("2026-12-30T13:00:00-05:00",True,52,"Sunny"),period("2026-12-30T18:00:00-05:00",False,29,"Clear"),
                                                          period("2026-12-31T06:00:00-05:00",True,54,"Mostly Sunny"),period("2026-12-31T18:00:00-05:00",False,31,"Clear")]}},
        }
        self.calls = []
        self.om_available = True

    def http(self,url,**kw):
        self.calls.append(url)
        if url.startswith("https://api.open-meteo.com/"): return (200,copy.deepcopy(OM)) if self.om_available else (503,{})
        self.assertEqual(kw["headers"]["Accept"],"application/geo+json")
        return (200,copy.deepcopy(self.responses[url])) if url in self.responses else (503,{})

    def get(self,loc=LOC):
        return fetch(loc,self.http,lambda key,ttl,fn:fn(),NOW)

    def test_station_and_forecast_preferred(self):
        d=self.get()
        self.assertEqual(d["current_source"],"NWS")
        self.assertEqual(d["current"]["station"],"KUDG")
        self.assertAlmostEqual(d["current"]["temperature_2m"],52, places=0)
        self.assertEqual(d["current"]["weather_code"],0)
        self.assertEqual(d["current"]["is_day"],1)
        self.assertEqual(d["daily"]["temperature_2m_max"],[52,54,55])
        self.assertEqual(d["daily"]["temperature_2m_min"],[29,31,32])
        self.assertEqual(d["daily"]["source"],["NWS","NWS","Open-Meteo"])
        self.assertEqual(d["daily"]["sunrise"],OM["daily"]["sunrise"])
        self.assertNotIn(NWS+"/stations/DISTANT/observations/latest",self.calls)

    def test_stale_and_unavailable_fall_back(self):
        self.responses[NWS+"/stations/KUDG/observations/latest"]=obs("2026-12-30T15:00:00+00:00")
        d=self.get()
        self.assertEqual(d["current"],OM["current"])
        self.assertTrue(d["weather_fallback"])
        self.assertEqual(d["current_source"],"Open-Meteo")

    def test_open_meteo_only(self):
        d=self.get({**LOC,"provider":"open_meteo"})
        self.assertEqual(d["current_source"],"Open-Meteo")
        self.assertEqual(len(self.calls),1)
        self.assertFalse(d["weather_fallback"])

    def test_nws_without_open_meteo(self):
        self.om_available=False
        d=self.get()
        self.assertEqual(d["current_source"],"NWS")
        self.assertEqual(d["daily"]["time"],["2026-12-30","2026-12-31"])
        self.assertEqual(d["daily"]["sunrise"],[None,None])

    def test_celsius_and_missing_apparent(self):
        self.responses[NWS+"/stations/KUDG/observations/latest"]=obs("2026-12-30T18:15:00+00:00",5,"Heavy Rain")
        d=self.get({**LOC,"units":"celsius"})
        self.assertEqual(d["current"]["temperature_2m"],5)
        self.assertIsNone(d["current"]["apparent_temperature"])
        self.assertEqual(d["current"]["weather_code"],65)
        self.assertAlmostEqual(d["daily"]["temperature_2m_max"][0],11.1)

    def test_settings_round_trip(self):
        config={"weather":LOC.copy()}
        p=preferences(config)
        self.assertEqual(p["weather_provider"],"auto")
        p["weather_provider"]="open_meteo"
        self.assertEqual(update_preferences(config,p)["weather"],{**LOC,"provider":"open_meteo"})
        p["weather_provider"]="invalid"
        with self.assertRaises(ValueError): update_preferences(config,p)

    def test_conditions(self):
        for desc,code in [("Mostly Sunny",1),("Mostly Cloudy",2),("Overcast",3),("Light Drizzle",51),("Heavy Rain",65),("Heavy Rain Showers",82),("Freezing Fog",45),("Thunderstorm",95)]:
            self.assertEqual(code_for(desc),code)
