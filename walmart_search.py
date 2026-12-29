"""Optional SearXNG product discovery; no Walmart scraping or catalog credentials."""
import json
import threading
import urllib.error
import urllib.request
from urllib.parse import urlencode, urlsplit

from meal_planning import walmart_product_id

_MAX_RESPONSE=1024*1024
_SEARCH_SLOTS=threading.BoundedSemaphore(2)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def enabled(config):
    return bool(config.get("searxng_url",""))


def candidates(response):
    if not isinstance(response,dict) or not isinstance(response.get("results"),list):
        raise ValueError("Search service returned an invalid response.")
    output=[]
    seen=set()
    for entry in response["results"][:100]:
        if not isinstance(entry,dict):
            continue
        url=entry.get("url")
        title=entry.get("title")
        if not isinstance(url,str) or not url.startswith("https://") or not isinstance(title,str) or not title.strip():
            continue
        try:
            product=walmart_product_id(url)
        except ValueError:
            continue
        if product in seen:
            continue
        seen.add(product)
        output.append({"product":product,"title":" ".join(title.split())[:240],
                       "url":"https://www.walmart.com/ip/"+product})
        if len(output)==20:
            break
    return output


def search(config,query):
    if not enabled(config):
        raise ValueError("Configure the local SearXNG search service first.")
    base=config["searxng_url"]
    if not isinstance(base,str) or len(base)>1000:
        raise ValueError("Invalid SearXNG endpoint configuration.")
    try:
        parts=urlsplit(base)
        valid=parts.scheme in ("http","https") and parts.hostname and not any((parts.username,parts.password,parts.query,parts.fragment))
    except ValueError:
        valid=False
    if not valid:
        raise ValueError("Invalid SearXNG endpoint configuration.")
    if not isinstance(query,str) or not query.strip() or len(query)>300:
        raise ValueError("Enter a grocery name up to 300 characters.")
    params=urlencode({"q":"site:walmart.com/ip "+query.strip(),"format":"json","language":"en-US","categories":"general"})
    req=urllib.request.Request(base.rstrip("/")+"/search?"+params,headers={"Accept":"application/json"})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    if not _SEARCH_SLOTS.acquire(blocking=False):
        raise ValueError("Product search is busy. Try again in a moment.")
    try:
        with opener.open(req,timeout=15) as response:
            raw=response.read(_MAX_RESPONSE+1)
        if len(raw)>_MAX_RESPONSE:
            raise ValueError("Search service returned too much data.")
        try:
            result=json.loads(raw)
        except (ValueError,UnicodeError):
            raise ValueError("Enable JSON output in SearXNG settings.") from None
        products=candidates(result)
        if not products and result.get("unresponsive_engines"):
            raise ValueError("Search engines are unavailable. Retry or enter a product link manually.")
        return products
    except urllib.error.HTTPError as exc:
        if exc.code==403:
            raise ValueError("SearXNG refused the request. Check JSON output and access settings.") from None
        raise ValueError(f"Search service returned HTTP {exc.code}.") from None
    except (urllib.error.URLError,TimeoutError,OSError):
        raise ValueError("Cannot reach SearXNG. Check the configured service and retry.") from None
    finally:
        _SEARCH_SLOTS.release()
