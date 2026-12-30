"""Small local calendar of recurring, family-friendly observances."""
from datetime import date, datetime, timedelta

CALENDAR_ID = "homeboard:fun-holidays"
CALENDAR_NAME = "Fun holidays"
COLOR = "#976522"

# Curated independently; sources: nationaldaycalendar.com, timeanddate.com/holidays/fun/,
# nationaldogday.com, piday.org, starwars.com and worldemojiday.com.
FIXED = (
    (1, 19, "National Popcorn Day", "🍿"),
    (1, 29, "National Puzzle Day", "🧩"),
    (2, 9, "National Pizza Day", "🍕"),
    (2, 20, "National Love Your Pet Day", "🐾"),
    (3, 14, "Pi Day", "🥧"),
    (3, 23, "National Puppy Day", "🐶"),
    (4, 11, "National Pet Day", "🐾"),
    (4, 26, "National Pretzel Day", "🥨"),
    (5, 4, "Star Wars Day", "🌌"),
    (5, 15, "National Chocolate Chip Day", "🍫"),
    (6, 18, "International Picnic Day", "🧺"),
    (7, 17, "World Emoji Day", "😃"),
    (8, 10, "National S'mores Day", "🔥"),
    (8, 26, "National Dog Day", "🐕"),
    (9, 19, "Talk Like a Pirate Day", "🏴‍☠️"),
    (9, 29, "National Coffee Day", "☕"),
    (10, 1, "National Homemade Cookies Day", "🍪"),
    # October 9 is designated in 36 USC 114.
    (10, 9, "Leif Erikson Day", "🛡️"),
    (10, 14, "National Dessert Day", "🍰"),
    (11, 3, "National Sandwich Day", "🥪"),
    (11, 13, "World Kindness Day", "💗"),
    (12, 4, "National Cookie Day", "🍪"),
    (12, 13, "National Cocoa Day", "☕"),
)
# Python weekday: Monday=0. Doughnut Day: first Friday of June;
# Ice Cream Day: third Sunday of July.
MOVING = (
    (6, 4, 1, "National Doughnut Day", "🍩"),
    (7, 6, 3, "National Ice Cream Day", "🍦"),
)


def nth_weekday(year, month, weekday, nth):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))


def holiday_events(first, last):
    """Return display-only all-day events in [first, last), including year boundaries."""
    result = []
    for year in range(first.year, last.year + 1):
        dates = [(date(year, month, day), title, emoji) for month, day, title, emoji in FIXED]
        dates += [(nth_weekday(year, month, weekday, nth), title, emoji)
                  for month, weekday, nth, title, emoji in MOVING]
        for day, title, emoji in dates:
            if not first <= day < last:
                continue
            end = day + timedelta(days=1)
            result.append({
                "title": title, "emoji": emoji, "calendar": CALENDAR_NAME,
                "calendarId": CALENDAR_ID, "source": "fun_holiday", "color": COLOR,
                "startDate": day.isoformat(), "endDate": end.isoformat(),
                "start": datetime.combine(day, datetime.min.time()).astimezone().isoformat(),
                "end": datetime.combine(end, datetime.min.time()).astimezone().isoformat(),
                "allDay": True, "editable": False,
                "national_observance": title == "Leif Erikson Day",
            })
    return sorted(result, key=lambda event: (event["startDate"], event["title"]))
