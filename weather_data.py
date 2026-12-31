"""Station observations and NWS forecasts, with Open-Meteo fallback."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math
import re
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

NWS = "https://api.weather.gov"
PROVIDERS = ("auto", "nws", "open_meteo")
HEADERS = {"User-Agent": "HomeboardTouch (https://github.com/bluetwo12/HomeboardTouch)",
           "Accept": "application/geo+json"}
MAX_AGE_SECONDS = 90 * 60


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def nws_region(lat, lon):
    # Broad coverage bounds; /points determines actual supported locations.
    return (18 <= lat <= 72 and -180 <= lon <= -60
            or 13 <= lat <= 22 and 144 <= lon <= 146
            or -15 <= lat <= -10 and -172 <= lon <= -168)


def get_nws(http, url):
    if urlsplit(url).netloc != "api.weather.gov" or urlsplit(url).scheme != "https":
        raise ValueError("Invalid NWS endpoint")
    status, data = http(url, headers=HEADERS, timeout=5)
    if status != 200 or not isinstance(data, dict):
        raise ValueError(f"NWS HTTP {status}")
    return data


def code_for(description):
    """Normalize NWS descriptions to the WMO codes used by the UI."""
    s = description.lower()
    intensity = 2 if "heavy" in s else 0 if "light" in s else 1
    if "thunder" in s: return 95
    if "freezing rain" in s or "ice pellet" in s or "sleet" in s: return 66 if intensity == 0 else 67
    if "freezing drizzle" in s: return 56 if intensity == 0 else 57
    if "snow" in s or "flurr" in s: return (85 if intensity == 0 else 86) if "shower" in s else (71, 73, 75)[intensity]
    if "drizzle" in s: return (51, 53, 55)[intensity]
    if "rain" in s or "shower" in s: return (80, 81, 82)[intensity] if "shower" in s else (61, 63, 65)[intensity]
    if "fog" in s or "mist" in s or "haze" in s: return 45
    if "overcast" in s: return 3
    if "partly" in s or "scattered" in s or "mostly cloudy" in s: return 2
    if "mostly sunny" in s or "mostly clear" in s or "few clouds" in s: return 1
    if "cloudy" in s or "clouds" in s: return 3
    if "sunny" in s or "clear" in s or "fair" in s: return 0
    return None


def convert(t, unit, fahrenheit):
    if not number(t): return None
    if unit in ("wmoUnit:degC", "unit:degC", "C"):
        return round(t * 9 / 5 + 32 if fahrenheit else t, 1)
    if unit in ("wmoUnit:degF", "unit:degF", "F"):
        return round(t if fahrenheit else (t - 32) * 5 / 9, 1)
    return None


def observation(http, station, fahrenheit, now):
    try:
        p = station["properties"]
        sid = p["stationIdentifier"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", sid): return None
        obs = get_nws(http, f"{NWS}/stations/{sid}/observations/latest")["properties"]
        stamp = datetime.fromisoformat(obs["timestamp"])
        age = (now - stamp).total_seconds()
        if not -300 <= age <= MAX_AGE_SECONDS: return None
        def measure(key):
            m = obs.get(key) or {}
            if m.get("qualityControl") in ("X", "Q"): return None
            return convert(m.get("value"), m.get("unitCode"), fahrenheit)
        temp = measure("temperature")
        desc = obs.get("textDescription") or ""
        code = code_for(desc)
        if temp is None or code is None: return None
        apparent = measure("windChill")
        if apparent is None: apparent = measure("heatIndex")
        # In mild conditions neither NWS index applies. Don't invent an index otherwise.
        f = temp if fahrenheit else temp * 9/5 + 32
        if apparent is None and 50 < f < 80: apparent = temp
        return {"temperature_2m": temp, "apparent_temperature": apparent,
                "weather_code": code, "description": desc, "station": sid,
                "station_name": p.get("name", sid), "time": stamp.isoformat()}
    except Exception:
        return None


def forecast(http, url, fahrenheit, tz):
    try:
        p = get_nws(http, url)["properties"]
        days = {}
        for period in p["periods"]:
            d = datetime.fromisoformat(period["startTime"]).astimezone(tz).date().isoformat()
            day = days.setdefault(d, {})
            t = convert(period.get("temperature"), period.get("temperatureUnit"), fahrenheit)
            if period["isDaytime"]:
                day.update(high=t, code=code_for(period.get("shortForecast", "")))
            else:
                day["low"] = t
        # A low is for the night beginning on the listed date (NWS convention).
        return {d:v for d,v in days.items() if number(v.get("high")) and number(v.get("low")) and v.get("code") is not None}
    except Exception:
        return {}


def nearby_station(station, lat, lon):
    try:
        x, y = station["geometry"]["coordinates"][:2]
        a = math.sin(math.radians(y-lat)/2)**2 + math.cos(math.radians(lat))*math.cos(math.radians(y))*math.sin(math.radians(x-lon)/2)**2
        return 6371 * 2 * math.asin(min(1, math.sqrt(a))) <= 60
    except (ValueError, KeyError, TypeError, IndexError):
        return False


def nws_data(http, loc, now, cache):
    lat, lon = float(loc["lat"]), float(loc["lon"])
    fahrenheit = loc.get("units", "fahrenheit") == "fahrenheit"
    def discovery():
        p = get_nws(http, f"{NWS}/points/{lat:.4f},{lon:.4f}")["properties"]
        stations = get_nws(http, p["observationStations"])["features"]
        return p, [s for s in stations if nearby_station(s, lat, lon)][:4]
    p, stations = cache(f"nws:{lat}:{lon}", 3600, discovery)
    tz = ZoneInfo(p["timeZone"])
    with ThreadPoolExecutor(max_workers=5) as pool:
        observations = [pool.submit(observation, http, s, fahrenheit, now) for s in stations]
        daily = pool.submit(forecast, http, p["forecast"], fahrenheit, tz)
        current = next((o for f in observations if (o := f.result()) is not None), None)
        return current, daily.result(), tz


def open_meteo(http, loc):
    q = urlencode({
        "latitude": loc["lat"], "longitude": loc["lon"],
        "current": "temperature_2m,apparent_temperature,weather_code,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset",
        "temperature_unit": loc.get("units", "fahrenheit"),
        "timezone": "auto", "forecast_days": 16,
    })
    status, data = http("https://api.open-meteo.com/v1/forecast?" + q, timeout=8)
    if status != 200 or not isinstance(data, dict) or not isinstance(data.get("current"), dict) or not isinstance(data.get("daily"), dict):
        raise ValueError(f"Open-Meteo HTTP {status}")
    return data


def daylight(loc, now):
    # Already installed for Space mode; true at the configured point, not at the station.
    import astronomy as a
    from astronomy_data import horizontal
    t = a.Time.Parse(now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return int(horizontal(a.Body.Sun, t, a.Observer(float(loc["lat"]), float(loc["lon"]))).altitude >= -0.833)


def fetch(loc, http, cache, now=None):
    now = now or datetime.now(timezone.utc)
    provider = loc.get("provider", "auto")
    use_nws = provider == "nws" or (provider == "auto" and nws_region(float(loc["lat"]), float(loc["lon"])))
    current, daily, tz = None, {}, None
    # Fetch independently so either provider can survive the other's outage.
    with ThreadPoolExecutor(max_workers=2) as pool:
        om = pool.submit(open_meteo, http, loc)
        nws = pool.submit(nws_data, http, loc, now, cache) if use_nws else None
        try: data = om.result()
        except Exception: data = None
        if nws:
            try: current, daily, tz = nws.result()
            except Exception: pass
    if data is None:
        if not current and not daily: raise RuntimeError("Weather providers unavailable")
        unit = "°F" if loc.get("units", "fahrenheit") == "fahrenheit" else "°C"
        data = {"latitude": loc["lat"], "longitude": loc["lon"], "timezone": str(tz),
                "current": {}, "current_units": {"temperature_2m": unit, "apparent_temperature": unit},
                "daily": {k: [] for k in ("time", "weather_code", "temperature_2m_max", "temperature_2m_min", "sunrise", "sunset")}}
    d = data["daily"]
    d["source"] = ["Open-Meteo"] * len(d["time"])
    for date, values in sorted(daily.items()):
        if date in d["time"]:
            idx = d["time"].index(date)
        elif not d["time"] or date > d["time"][-1]:
            idx = len(d["time"])
            d["time"].append(date)
            d["source"].append("")
            for k in ("weather_code", "temperature_2m_max", "temperature_2m_min", "sunrise", "sunset"): d[k].append(None)
        else:
            continue
        d["temperature_2m_max"][idx], d["temperature_2m_min"][idx], d["weather_code"][idx] = values["high"], values["low"], values["code"]
        d["source"][idx] = "NWS"
    if current:
        current["is_day"] = daylight(loc, now)
        data["current"] = current
        data["current_source"] = "NWS"
    else:
        data["current_source"] = "Open-Meteo" if data["current"] else "Unavailable"
    data["weather_provider"] = provider
    data["weather_fallback"] = bool(use_nws and not current)
    data["fetched_at"] = now.isoformat()
    return data
