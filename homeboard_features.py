"""Small, dependency-free helpers for the touch display."""
import re
from datetime import date, datetime, timedelta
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


MAX_MONTH_OFFSET = 24


def parse_calendar_month(value, today):
    """Limit explicit month requests to a bounded window around today."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise ValueError("Month must be YYYY-MM.")
    month = date.fromisoformat(value + "-01")
    offset = (month.year - today.year) * 12 + month.month - today.month
    if abs(offset) > MAX_MONTH_OFFSET:
        raise ValueError("Month must be within 24 months of today.")
    return month


def calendar_window(today, config, selected_month=None):
    """Return grid start, number of rows, current month, and exclusive agenda end."""
    start_weekday = 6 if config.get("week_start", "sunday") == "sunday" else 0
    def week_floor(day):
        return day - timedelta(days=(day.weekday() - start_weekday) % 7)
    rolling_first = week_floor(today)
    rolling_weeks = config.get("weeks", 4)
    rolling_end = rolling_first + timedelta(weeks=rolling_weeks)
    if selected_month is None and config.get("view_mode", "month") == "rolling":
        return rolling_first, rolling_weeks, None, rolling_end
    month_first = selected_month or today.replace(day=1)
    next_month = (month_first + timedelta(days=32)).replace(day=1)
    first = week_floor(month_first)
    last = next_month + timedelta(days=(start_weekday - next_month.weekday()) % 7)
    return first, (last - first).days // 7, month_first, last if selected_month else max(last, rolling_end)


def deduplicate_calendar_events(events):
    """Display exact cross-calendar copies once; preserve the preferred editable event."""
    groups = {}
    result = []
    for event in events:
        source = event.get("calendarId") or event.get("calendar", "")
        def normalized_time(value):
            try:
                return datetime.fromisoformat(value).timestamp()
            except (ValueError, TypeError, OverflowError):
                return value
        all_day = event.get("allDay", False)
        start = (event.get("startDate") or str(event.get("start",""))[:10]) if all_day else normalized_time(event.get("start"))
        end = (event.get("endDate") or str(event.get("end",""))[:10]) if all_day else normalized_time(event.get("end"))
        key = (" ".join(event.get("title","").casefold().split()),all_day,start,end)
        candidates = groups.setdefault(key,[])
        match = next((g for g in candidates if source not in g["sources"]),None)
        if match is None:
            entry = {**event,"calendarSources":[source]}
            candidates.append({"index":len(result),"sources":{source}})
            result.append(entry)
        else:
            match["sources"].add(source)
            old = result[match["index"]]
            chosen = event if event.get("editable") and not old.get("editable") else old
            result[match["index"]] = {**chosen,"calendarSources":sorted(match["sources"])}
    return result
