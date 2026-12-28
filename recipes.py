"""Private recipe library and bounded, public-web JSON-LD import."""
import http.client
import ipaddress
import json
import re
import socket
import sqlite3
import ssl
import uuid
from html.parser import HTMLParser
from contextlib import closing
from pathlib import Path
from urllib.parse import urljoin, urlsplit

MAX_HTML = 2 * 1024 * 1024
PHOTO = re.compile(r"[0-9a-f]{64}\.jpg\Z")


def clean(value, limit=2000):
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def lines(value, count=100):
    if not isinstance(value, list):
        raise ValueError("Expected a list of ingredients or steps.")
    if len(value) > count or any(not isinstance(x, str) or len(x) > 2000 for x in value):
        raise ValueError("Too many or overly long ingredients or steps.")
    return [x.strip() for x in value if x.strip()]


def normalize(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid recipe.")
    title = clean(data.get("title"), 180)
    if not title:
        raise ValueError("Recipe title is required.")
    servings = data.get("servings")
    if servings is not None and (type(servings) is not int or not 1 <= servings <= 1000):
        raise ValueError("Servings must be a whole number from 1 to 1000, or blank.")
    photo = clean(data.get("photo"), 100)
    if photo and not PHOTO.fullmatch(photo):
        raise ValueError("Invalid recipe photo.")
    source = clean(data.get("source"), 2000)
    if source:
        validate_url(source)
    video_source = clean(data.get("video_source"), 2000)
    if video_source:
        validate_url(video_source)
    result = {"title": title, "servings": servings, "ingredients": lines(data.get("ingredients", [])),
              "steps": lines(data.get("steps", [])), "category": clean(data.get("category"), 100),
              "notes": clean(data.get("notes"), 4000), "source": source, "video_source": video_source,
              "photo": photo, "favorite": data.get("favorite") is True,
              "duration": clean(data.get("duration"), 100)}
    if len(json.dumps(result).encode()) > 60000:
        raise ValueError("Recipe is too large.")
    return result


class RecipeStore:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.path = self.directory / "recipes.sqlite3"
        self.photos = self.directory / "recipe-photos"

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("CREATE TABLE IF NOT EXISTS recipes (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        return db

    def all(self):
        with closing(self.connect()) as db, db:
            rows = [{"id": key, **json.loads(body)} for key, body in db.execute("SELECT id,body FROM recipes")]
        return sorted(rows, key=lambda r: (not r["favorite"], r["title"].casefold()))

    def save(self, data, key=None):
        recipe = normalize(data)
        if recipe["photo"] and not self.photo_path(recipe["photo"]):
            raise ValueError("Recipe photo not found.")
        with closing(self.connect()) as db, db:
            if key is None:
                key = uuid.uuid4().hex
                db.execute("INSERT INTO recipes VALUES (?,?)", (key, json.dumps(recipe)))
            elif not isinstance(key, str) or db.execute("UPDATE recipes SET body=? WHERE id=?", (json.dumps(recipe), key)).rowcount != 1:
                raise ValueError("Recipe not found.")
        return {"id": key, **recipe}

    def delete(self, key):
        if not isinstance(key, str):
            raise ValueError("Recipe not found.")
        with closing(self.connect()) as db, db:
            if db.execute("DELETE FROM recipes WHERE id=?", (key,)).rowcount != 1:
                raise ValueError("Recipe not found.")

    def photo_path(self, name):
        if not isinstance(name, str) or not PHOTO.fullmatch(name) or self.photos.is_symlink():
            return None
        path = self.photos / name
        return path if path.is_file() and not path.is_symlink() else None


def validate_url(url):
    try:
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.port not in (None, 80 if parts.scheme == "http" else 443)
                or any(ord(c) < 33 or ord(c) == 127 for c in url) or "\\" in url):
            raise ValueError
        return parts
    except (ValueError, UnicodeError):
        raise ValueError("Enter a public HTTP or HTTPS recipe URL.") from None


def public_address(host, port):
    try:
        addresses = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
        if not addresses or any(not ipaddress.ip_address(a).is_global or ipaddress.ip_address(a).is_multicast
                                for a in addresses):
            raise ValueError
        return addresses[0]
    except (OSError, ValueError):
        raise ValueError("Recipe URL must resolve only to public internet addresses.") from None


def fetch_html(url):
    # Resolve each redirect and pin the actual TCP connection to that validated IP.
    # The original hostname remains the HTTP Host and HTTPS certificate/SNI name.
    for _ in range(5):
        parts = validate_url(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        address = public_address(parts.hostname, port)
        cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        conn = cls(parts.hostname, port, timeout=10)
        conn._create_connection = lambda endpoint, timeout, source_address: socket.create_connection(
            (address, port), timeout, source_address)
        try:
            conn.request("GET", (parts.path or "/") + ("?" + parts.query if parts.query else ""),
                         headers={"User-Agent": "HomeboardTouch recipe importer", "Accept": "text/html,application/xhtml+xml"})
            res = conn.getresponse()
            if res.status in (301, 302, 303, 307, 308):
                location = res.getheader("Location")
                if not location:
                    raise ValueError("Recipe site returned an invalid redirect.")
                url = urljoin(url, location)
                continue
            if res.status != 200 or res.getheader("Content-Type", "").split(";")[0].strip().lower() not in ("text/html", "application/xhtml+xml"):
                raise ValueError("Recipe webpage could not be accessed.")
            raw = res.read(MAX_HTML + 1)
            if len(raw) > MAX_HTML:
                raise ValueError("Recipe webpage is too large.")
            return raw.decode("utf-8", "replace"), url
        except (OSError, http.client.HTTPException, ssl.SSLError):
            raise ValueError("Could not retrieve recipe webpage.") from None
        finally:
            conn.close()
    raise ValueError("Too many recipe site redirects.")


class StructuredRecipes(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.parts = []
        self.items = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self.active = True
            self.parts = []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.active:
            self.active = False
            try:
                self.items.append(json.loads("".join(self.parts)))
            except (ValueError, RecursionError):
                pass


def find_recipe(value, depth=0):
    if depth > 35:
        return None
    if isinstance(value, dict):
        kind = value.get("@type", [])
        if kind == "Recipe" or isinstance(kind, list) and "Recipe" in kind:
            return value
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            found = find_recipe(item, depth+1)
            if found:
                return found
    return None


class PlainText(HTMLParser):
    def __init__(self, value):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.feed(value)

    def handle_data(self, data):
        self.parts.append(data)


def plain(value):
    return " ".join("".join(PlainText(value).parts).split()) if isinstance(value, str) else ""


def steps_from(value, depth=0):
    if depth > 20:
        return []
    if isinstance(value, str):
        return [plain(x) for x in value.splitlines() if plain(x)]
    if isinstance(value, list):
        return [step for item in value for step in steps_from(item, depth+1)]
    if isinstance(value, dict):
        return steps_from(value.get("itemListElement", value.get("text", "")), depth+1)
    return []


def format_duration(value):
    value = clean(value, 100)
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value)
    if not match:
        return value
    return " ".join(f"{n} {unit}" for n, unit in zip(match.groups(), ("d","hr","min","sec")) if n and int(n)) or value


def parse_html(html, source):
    parser = StructuredRecipes()
    parser.feed(html)
    item = find_recipe(parser.items)
    if not item:
        raise ValueError("No structured recipe found. Try manual entry or video/transcript import.")
    ingredients = item.get("recipeIngredient", [])
    if not isinstance(ingredients, list):
        ingredients = []
    yield_value = item.get("recipeYield", "")
    if isinstance(yield_value, list):
        yield_value = next((x for x in yield_value if isinstance(x, (str, int))), "")
    # Don't turn ambiguous ranges (e.g. 4–6) into a precise serving count.
    match = re.fullmatch(r"\s*(\d+)\s*(?:servings?|people|portions?)?\s*", str(yield_value), re.I)
    servings = int(match[1]) if match and 1 <= int(match[1]) <= 1000 else None
    category = item.get("recipeCategory")
    if isinstance(category, list):
        category = next((x for x in category if isinstance(x, str)), "")
    return normalize({"title": plain(item.get("name")), "servings": servings,
                      "ingredients": [plain(x)[:2000] for x in ingredients][:100],
                      "steps": [x[:2000] for x in steps_from(item.get("recipeInstructions"))][:100],
                      "category": plain(category), "duration": format_duration(item.get("totalTime")),
                      "notes": plain(item.get("description")), "source": source})


def import_url(url):
    if not isinstance(url, str) or len(url) > 2000:
        raise ValueError("Invalid recipe URL.")
    html, source = fetch_html(url)
    return parse_html(html, source)
