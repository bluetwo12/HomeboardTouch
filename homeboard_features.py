"""Small, dependency-free helpers for the touch display."""
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".png": "image/png", ".webp": "image/webp"}
MAX_PHOTO_BYTES = 25 * 1024 * 1024


def event_emoji(title, rules):
    """First matching rule wins. Match complete words, case-insensitively."""
    for rule in rules:
        emoji = rule.get("emoji", "")
        for keyword in rule.get("keywords", []):
            keyword = keyword.strip()
            if emoji and keyword and re.search(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", title, re.I):
                return emoji
    return ""


def photo_file(root, name):
    """Allow only regular, direct children with a supported image extension."""
    root = Path(root)
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        return None
    path = root / name
    try:
        if (root.is_symlink() or path.is_symlink() or not path.is_file()
                or path.suffix.lower() not in PHOTO_TYPES
                or path.stat().st_size > MAX_PHOTO_BYTES):
            return None
    except OSError:
        return None
    return path


def photo_urls(root):
    root = Path(root)
    if not root.is_dir() or root.is_symlink():
        return []
    return ["/api/photos/" + quote(path.name, safe="")
            for path in sorted(root.iterdir(), key=lambda p: p.name.casefold())
            if photo_file(root, path.name)]


def calendar_window(today, config):
    """Return grid start, number of rows, current month, and exclusive agenda end."""
    start_weekday = 6 if config.get("week_start", "sunday") == "sunday" else 0
    def week_floor(day):
        return day - timedelta(days=(day.weekday() - start_weekday) % 7)
    rolling_first = week_floor(today)
    rolling_weeks = config.get("weeks", 4)
    rolling_end = rolling_first + timedelta(weeks=rolling_weeks)
    if config.get("view_mode", "month") == "rolling":
        return rolling_first, rolling_weeks, None, rolling_end
    month_first = today.replace(day=1)
    next_month = (month_first + timedelta(days=32)).replace(day=1)
    first = week_floor(month_first)
    last = next_month + timedelta(days=(start_weekday - next_month.weekday()) % 7)
    return first, (last - first).days // 7, month_first, max(last, rolling_end)
