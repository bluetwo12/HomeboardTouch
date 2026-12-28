"""Validate and expose only the household display preferences, never secrets."""
import copy

THEMES = ("legacy", "charcoal", "warm", "midnight", "black", "system")
ACCENTS = ("default", "mint", "blue", "amber", "rose", "violet")

DEFAULT_SCREEN = {"enabled": False, "idle_seconds": 120, "photo_seconds": 20}


def preferences(config):
    display = config.get("display", {})
    calendar = config.get("calendar", {})
    return {
        "appearance": {
            "theme": display.get("theme", "legacy"),
            "accent": display.get("accent", "default"),
            "background_mode": display.get("background_mode", "image" if display.get("background") else "plain"),
            "background": display.get("background", ""),
        },
        "clock_24h": display.get("clock_24h", True),
        "background_dim": display.get("background_dim", 0.15),
        "screensaver": {**DEFAULT_SCREEN, **{k: v for k, v in display.get("screensaver", {}).items() if k in DEFAULT_SCREEN}},
        "calendar_view": calendar.get("view_mode", "month"),
        "week_start": calendar.get("week_start", "sunday"),
        "weeks": calendar.get("weeks", 4),
        "emoji_rules": copy.deepcopy(calendar.get("emoji_rules", [])),
    }


def update_preferences(config, data, backgrounds=()):
    """Return a new config with validated settings, preserving all integrations."""
    if not isinstance(data, dict) or set(data) != set(preferences(config)):
        raise ValueError("Invalid settings fields.")
    appearance = data["appearance"]
    if not isinstance(appearance, dict) or set(appearance) != {"theme", "accent", "background_mode", "background"}:
        raise ValueError("Invalid appearance settings.")
    if appearance["theme"] not in THEMES or appearance["accent"] not in ACCENTS or appearance["background_mode"] not in ("plain", "image"):
        raise ValueError("Choose a supported theme, accent and background mode.")
    background = appearance["background"]
    existing = config.get("display", {}).get("background", "")
    if not isinstance(background, str) or background not in ("", existing, *backgrounds):
        raise ValueError("Choose an existing or uploaded background image.")
    if appearance["background_mode"] == "image" and not background:
        raise ValueError("Choose a background image first.")
    screen = data["screensaver"]
    if not isinstance(screen, dict) or set(screen) != set(DEFAULT_SCREEN):
        raise ValueError("Invalid photo frame settings.")
    if type(data["clock_24h"]) is not bool or type(screen["enabled"]) is not bool:
        raise ValueError("Clock and photo frame switches must be true or false.")
    dim = data["background_dim"]
    if type(dim) not in (int, float) or not 0 <= dim <= 0.9:
        raise ValueError("Background dimming must be between 0 and 0.9.")
    for field, value, lo, hi in [
        ("Idle timeout", screen["idle_seconds"], 10, 3600),
        ("Photo interval", screen["photo_seconds"], 5, 600),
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
    display = updated.setdefault("display", {})
    display.update(appearance)
    display.update(clock_24h=data["clock_24h"], background_dim=dim,
                   screensaver={**display.get("screensaver", {}), **screen})
    updated.setdefault("calendar", {}).update(view_mode=data["calendar_view"], week_start=data["week_start"], weeks=data["weeks"], emoji_rules=normalized)
    return updated
