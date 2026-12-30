"""Validate and expose only the household display preferences, never secrets."""
import copy
from urllib.parse import urlsplit
from weather_data import PROVIDERS

THEMES = ("legacy", "charcoal", "warm", "midnight", "black", "system")
ACCENTS = ("default", "mint", "blue", "amber", "rose", "violet")

DEFAULT_SCREEN = {"enabled": False, "idle_seconds": 120, "photo_seconds": 20, "mode": "photos"}
DEFAULT_WEATHER = {"intensity":"subtle", "speed":"slow", "day_night":True, "palette":"light"}


def camera_url(value):
    """A browser-only HTTPS shortcut, never fetched by the server."""
    if not isinstance(value, str) or len(value) > 1024:
        raise ValueError("Enter a valid HTTPS Blue Iris URL.")
    value = value.strip()
    if not value:
        return ""
    try:
        p = urlsplit(value)
        _ = p.port
        if (p.scheme != "https" or not p.hostname or p.username is not None or p.password is not None
                or p.query or p.fragment or any(c.isspace() or ord(c) < 32 for c in value)
                or "\\" in value):
            raise ValueError()
    except ValueError:
        raise ValueError("Use a plain HTTPS Blue Iris URL without credentials, query or fragment.") from None
    return value


def preferences(config):
    display = config.get("display", {})
    calendar = config.get("calendar", {})
    return {
        "weather_provider": config.get("weather", {}).get("provider", "auto"),
        "blue_iris_url": camera_url(config.get("blue_iris_url", "")),
        "appearance": {
            "theme": display.get("theme", "legacy"),
            "accent": display.get("accent", "default"),
            "background_mode": display.get("background_mode", "image" if display.get("background") else "plain"),
            "background": display.get("background", ""),
        },
        "weather_background": {**DEFAULT_WEATHER, **{k:v for k,v in display.get("weather_background",{}).items() if k in DEFAULT_WEATHER}},
        "seasonal_theme": display.get("seasonal_theme", "off"),
        "seasonal_decorations": display.get("seasonal_decorations", True),
        "clock_24h": display.get("clock_24h", True),
        "animate_weather": display.get("animate_weather", True),
        "background_dim": display.get("background_dim", 0.15),
        "screensaver": {**DEFAULT_SCREEN, **{k: v for k, v in display.get("screensaver", {}).items() if k in DEFAULT_SCREEN}},
        "calendar_return_minutes": display.get("calendar_return_minutes", 3),
        "calendar_deduplicate": calendar.get("deduplicate",True),
        "calendar_fun_holidays": calendar.get("fun_holidays", True),
        "calendar_view": calendar.get("view_mode", "month"),
        "week_start": calendar.get("week_start", "sunday"),
        "weeks": calendar.get("weeks", 4),
        "emoji_rules": copy.deepcopy(calendar.get("emoji_rules", [])),
    }


def update_preferences(config, data, backgrounds=()):
    """Return a new config with validated settings, preserving all integrations."""
    if isinstance(data,dict):
        existing=preferences(config)
        data={**{k:existing[k] for k in ("seasonal_theme","seasonal_decorations","blue_iris_url","weather_provider","calendar_fun_holidays") if k not in data},**data}
    if not isinstance(data, dict) or set(data) != set(preferences(config)):
        raise ValueError("Invalid settings fields.")
    if data["weather_provider"] not in PROVIDERS:
        raise ValueError("Choose a supported weather provider.")
    if data["seasonal_theme"] not in ("off","auto","spring","summer","autumn","winter","halloween","christmas","newyear"):
        raise ValueError("Choose a supported seasonal theme.")
    if type(data["seasonal_decorations"]) is not bool:
        raise ValueError("Seasonal background decorations must be enabled or disabled.")
    appearance = data["appearance"]
    if not isinstance(appearance, dict) or set(appearance) != {"theme", "accent", "background_mode", "background"}:
        raise ValueError("Invalid appearance settings.")
    if appearance["theme"] not in THEMES or appearance["accent"] not in ACCENTS or appearance["background_mode"] not in ("plain", "image", "weather"):
        raise ValueError("Choose a supported theme, accent and background mode.")
    background = appearance["background"]
    existing = config.get("display", {}).get("background", "")
    if not isinstance(background, str) or background not in ("", existing, *backgrounds):
        raise ValueError("Choose an existing or uploaded background image.")
    if appearance["background_mode"] == "image" and not background:
        raise ValueError("Choose a background image first.")
    weather = data["weather_background"]
    if not isinstance(weather,dict) or set(weather) != set(DEFAULT_WEATHER):
        raise ValueError("Invalid weather background settings.")
    if weather["intensity"] not in ("subtle","moderate","immersive") or weather["speed"] not in ("slow","normal","fast") or type(weather["day_night"]) is not bool or weather["palette"] not in ("light","dark"):
        raise ValueError("Choose a supported weather palette, intensity, speed and day/night setting.")
    screen = data["screensaver"]
    if not isinstance(screen, dict) or set(screen) != set(DEFAULT_SCREEN):
        raise ValueError("Invalid photo frame settings.")
    if screen["mode"] not in ("photos","weather"):
        raise ValueError("Choose a photo or animated weather screensaver.")
    if type(data["clock_24h"]) is not bool or type(screen["enabled"]) is not bool:
        raise ValueError("Clock and photo frame switches must be true or false.")
    if any(type(data[key]) is not bool for key in ("animate_weather","calendar_deduplicate","calendar_fun_holidays")):
        raise ValueError("Widget switches must be true or false.")
    dim = data["background_dim"]
    if type(dim) not in (int, float) or not 0 <= dim <= 0.9:
        raise ValueError("Background dimming must be between 0 and 0.9.")
    for field, value, lo, hi in [
        ("Idle timeout", screen["idle_seconds"], 10, 3600),
        ("Photo interval", screen["photo_seconds"], 5, 600),
        ("Calendar return timeout", data["calendar_return_minutes"], 1, 30),
        ("Calendar weeks", data["weeks"], 1, 6),
    ]:
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"{field} must be a whole number from {lo} to {hi}.")
    if data["calendar_view"] not in ("month", "rolling"):
        raise ValueError("Choose a monthly or rolling calendar.")
    if data["week_start"] not in ("sunday", "monday"):
        raise ValueError("Week must start on Sunday or Monday.")
    rules = data["emoji_rules"]
    if not isinstance(rules, list) or len(rules) > 100:
        raise ValueError("Use up to 100 emoji rules.")
    normalized = []
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"emoji", "keywords"}:
            raise ValueError("Invalid emoji rule.")
        emoji, keywords = rule["emoji"], rule["keywords"]
        if not isinstance(emoji, str) or not 1 <= len(emoji.strip()) <= 16:
            raise ValueError("Enter an emoji or short symbol (up to 16 characters).")
        if not isinstance(keywords, list) or not 1 <= len(keywords) <= 20 or any(
            not isinstance(k, str) or not 1 <= len(k.strip()) <= 80 for k in keywords
        ):
            raise ValueError("Enter 1–20 non-empty keywords per rule (up to 80 characters each).")
        normalized.append({"emoji": emoji.strip(), "keywords": [k.strip() for k in keywords]})

    updated = copy.deepcopy(config)
    updated.setdefault("weather", {})["provider"] = data["weather_provider"]
    updated["blue_iris_url"] = camera_url(data["blue_iris_url"])
    display = updated.setdefault("display", {})
    display.update(appearance)
    display.update(seasonal_decorations=data["seasonal_decorations"],seasonal_theme=data["seasonal_theme"],clock_24h=data["clock_24h"], background_dim=dim,
                   animate_weather=data["animate_weather"], weather_background=weather,
                   calendar_return_minutes=data["calendar_return_minutes"],
                   screensaver={**display.get("screensaver", {}), **screen})
    updated.setdefault("calendar", {}).update(deduplicate=data["calendar_deduplicate"],fun_holidays=data["calendar_fun_holidays"],view_mode=data["calendar_view"], week_start=data["week_start"], weeks=data["weeks"], emoji_rules=normalized)
    return updated
