"""Recipe links: official YouTube metadata, public page previews, user-selected links."""
import json
import re
import urllib.request
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlunsplit

from recipes import clean, fetch_html, parse_html, validate_url

URL_RE = re.compile(r"https?://[^\s<>\x00-\x1f\"']+", re.I)
YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be"}
INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
FACEBOOK_HOSTS = {"facebook.com","www.facebook.com","m.facebook.com","fb.watch","www.fb.watch"}
TIKTOK_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"}


def first_url(*texts):
    for text in texts:
        if not isinstance(text, str):
            continue
        for match in URL_RE.finditer(text[:25000]):
            candidate = match.group().rstrip(".,;!?)]}")
            if len(candidate) > 2000:
                continue
            try:
                validate_url(candidate)
                return candidate
            except ValueError:
                continue
    return ""


def platform(url):
    parts = validate_url(url)
    host = parts.hostname.lower()
    if host in YOUTUBE_HOSTS:
        if host.endswith("youtu.be"):
            ident = parts.path.strip("/")
        elif parts.path == "/watch":
            ident = parse_qs(parts.query).get("v", [""])[0]
        elif re.fullmatch(r"/(?:shorts|live|embed)/[^/]+/?", parts.path):
            ident = parts.path.strip("/").split("/")[1]
        else:
            ident = ""
        if not YOUTUBE_ID.fullmatch(ident):
            raise ValueError("Share a specific YouTube video or Short, not a channel or playlist.")
        return "YouTube", "https://www.youtube.com/watch?v=" + ident, ident
    if host in FACEBOOK_HOSTS:
        path = parts.path.rstrip("/")
        query = parse_qs(parts.query)
        if host.endswith("fb.watch"):
            if re.fullmatch(r"/[A-Za-z0-9_-]+",path):
                return "Facebook", "https://fb.watch"+path+"/", ""
        elif path == "/watch" and re.fullmatch(r"[0-9]+",query.get("v",[""])[0]):
            return "Facebook","https://www.facebook.com/watch/?v="+query["v"][0],""
        elif re.fullmatch(r"/(?:reel/[0-9]+|share/(?:r/|v/|p/)?[A-Za-z0-9_-]+|(?:[^/]+/)?videos/[0-9]+|[^/]+/posts/[A-Za-z0-9_-]+)",path):
            return "Facebook","https://www.facebook.com"+path+"/",""
        raise ValueError("Share an individual Facebook video, Reel or post.")
    if host in INSTAGRAM_HOSTS:
        if not re.fullmatch(r"/(?:p|reel|reels|tv)/[A-Za-z0-9_-]+/?", parts.path):
            raise ValueError("Share an individual Instagram post or Reel.")
        return "Instagram", urlunsplit(("https","www.instagram.com",parts.path,"","")), ""
    if host in TIKTOK_HOSTS:
        if host in {"vm.tiktok.com","vt.tiktok.com"}:
            valid = re.fullmatch(r"/[A-Za-z0-9]+/?",parts.path)
        else:
            valid = re.fullmatch(r"/(?:@[^/]+/video/\d+|t/[A-Za-z0-9]+|@[^/]+/photo/\d+)/?",parts.path)
        if not valid:
            raise ValueError("Share a specific TikTok post or video.")
        return "TikTok", urlunsplit(("https",host,parts.path,"","")), ""
    return "", url, ""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def youtube_metadata(video_id, api_key):
    # Fixed official API hostname and no redirects. Never include the server key
    # in responses, logs or local AI input.
    url = "https://youtube.googleapis.com/youtube/v3/videos?" + urlencode({
        "part": "snippet", "id": video_id, "key": api_key,
        "fields":"items(snippet(title,description,channelTitle))"})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(url, timeout=12) as response:
            data = json.loads(response.read(256 * 1024 + 1))
        item = data["items"][0]["snippet"]
        return clean(item.get("title"), 180), clean(item.get("description"), 12000), clean(item.get("channelTitle"), 180)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ValueError("YouTube metadata API could not retrieve this video. Check the API key, quota or video visibility.") from None


class Metadata(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.fields = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        attrs = dict(attrs)
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        value = attrs.get("content")
        if key in {"og:title","og:description","twitter:title","twitter:description","title","description","author"} and isinstance(value,str):
            if key not in self.fields:
                self.fields[key] = value

    def read(self, keys):
        return next((self.fields[k] for k in keys if self.fields.get(k)), "")


def page_metadata(html):
    meta = Metadata(html)
    return (clean(meta.read(("og:title","twitter:title","title")),180),
            clean(meta.read(("og:description","twitter:description","description")),12000),
            clean(meta.read(("author",)),180))


def linked_urls(description):
    candidates = {}
    for match in URL_RE.finditer(description[:25000]):
        candidate = match.group().rstrip(".,;!?)]}")
        try:
            parts = validate_url(candidate)
            name, _, _ = platform(candidate)
            if name or parts.hostname.lower() in YOUTUBE_HOSTS | INSTAGRAM_HOSTS | TIKTOK_HOSTS | FACEBOOK_HOSTS:
                continue
            if len(candidate) > 2000:
                continue
            # Prioritize recipe-looking links over unrelated affiliate/shop links.
            prefix = description[max(0,match.start()-80):match.start()].split("\n")[-1].lower()
            score = (3 if re.search(r"recipe|ingredients|print", prefix) else 0) + (2 if "recipe" in parts.path.lower() else 0)
            if re.search(r"affiliate|shop|cookbook|tools",prefix) or parts.hostname.lower() in {"amzn.to","amzlink.to","amazon.com","www.amazon.com","link.amazon"}:
                score -= 3
            candidates[candidate] = max(score,candidates.get(candidate,-10))
        except ValueError:
            continue
        if len(candidates)>=50:
            break
    return sorted(candidates,key=candidates.get,reverse=True)[:8]


def import_link(value, config=None):
    if not isinstance(value,str) or len(value)>2000:
        raise ValueError("Enter a recipe or video link.")
    name, url, ident = platform(value.strip())
    if not name:
        html, source = fetch_html(url)
        return {"kind":"recipe","recipe":parse_html(html,source)}
    title = description = author = ""
    warning = ""
    key = (config or {}).get("youtube_api_key","")
    if name == "YouTube" and key:
        try:
            title, description, author = youtube_metadata(ident,key)
        except ValueError as exc:
            warning = str(exc)
    if not title and not description:
        try:
            html, final = fetch_html(url)
            final_name, _, _ = platform(final)
            if final_name != name:
                raise ValueError("The platform redirected outside the requested video.")
            try:
                recipe = parse_html(html,final)
                recipe["video_source"] = url
                return {"kind":"recipe","recipe":recipe}
            except ValueError:
                pass
            title, description, author = page_metadata(html)
        except ValueError:
            warning = (warning + " " if warning else "") + "Public page metadata is unavailable."
    # No media streams are downloaded. No linked URL is fetched until selected.
    if name == "YouTube" and not key:
        warning = (warning + " " if warning else "") + "Configure the optional YouTube Data API key for more complete descriptions."
    if not description:
        warning = (warning + " " if warning else "") + "Paste the video's recipe description or transcript, or use manual entry."
    return {"kind":"social","platform":name,"source":url,"title":title,"author":author,
            "description":description,"links":linked_urls(description),"warning":warning}
