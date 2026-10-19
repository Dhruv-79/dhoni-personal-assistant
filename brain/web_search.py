"""Free live web search (B1) - keyless sources -> snippets for the local LLM.

User decision 2026-10-19: accuracy/live info comes from FREE search fed to the
local model with citations - no cloud brain, no API keys (stays free-tier).

Engine choice (probes 2026-10-19, this machine's IP):
- general HTML engines are bot-degraded here: DDG html/lite + DDG API -> 202
  anomaly pages, Brave 429, Ecosia 403, Startpage unparseable, Bing HTML 200
  but bot-shuffled ranking (weather query returned unrelated news).
- RELIABLE keyless winners: Open-Meteo (weather + geocoding, JSON), Google
  News RSS (headlines), Bing HTML kept as best-effort general fallback.

Dispatch: weather questions -> Open-Meteo; news/scores -> Google News RSS;
other live facts -> Bing first, Google News RSS when Bing comes back thin.
Only fires for is_live_query; static knowledge/identity/clock keep local paths.
"""
import html as _html
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET

import requests

BING_URL = "https://www.bing.com/search"
GNEWS_URL = "https://news.google.com/rss/search"
GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept-Language": "en-US,en;q=0.9",
}
_CACHE_TTL = 300          # seconds: same question answered again -> no refetch
_cache = {}               # lowercased query -> (ts, results)
_cache_lock = threading.Lock()

# live-info markers: questions whose answer CHANGES. Deliberately does NOT
# include generic "what is" (static knowledge) nor "internet/online/web"
# (identity questions must keep their local answers).
_LIVE = re.compile(
    r"\b(weather|temperature|forecast|storm|news|headlines|latest|breaking|"
    r"right now|happening|score|scores|who won|match|matches|results?|"
    r"election|price of|share price|stock|exchange rate|dollar|rupee|"
    r"petrol|diesel|gas price|current (rate|price|value)|live)\b", re.I)
_WEATHER_WORDS = re.compile(
    r"\b(weather|temperature|forecast|storm|rain(?:ing|y|s)?|snow(?:ing|y)?|"
    r"humidity|wind|thunder)\b", re.I)
_NEWS_WORDS = re.compile(
    r"\b(news|headlines|breaking|updates?|latest|score|scores|"
    r"who won|match|matches|results?|election)\b", re.I)
# the local clock owns these - never send them to the web
_LOCAL_OWNED = re.compile(r"\b(date|time|day)\b", re.I)
_PLACE_NOISE = re.compile(
    r"\b(what is|what'?s|how is|how'?s|tell me|right now|now|today|tonight|"
    r"tomorrow|outside|current(ly)?|please|the|in|for|at|of|a|an|my)\b", re.I)

_TAG = re.compile(r"<[^>]+>")

_WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
        45: "fog", 48: "depositing rime fog", 51: "light drizzle",
        53: "drizzle", 55: "dense drizzle", 61: "light rain", 63: "rain",
        65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow",
        80: "rain showers", 81: "heavy showers", 82: "violent showers",
        95: "thunderstorm", 96: "thunderstorm with hail",
        99: "severe thunderstorm"}


def is_live_query(text):
    """True when the utterance needs current information from the web."""
    t = (text or "").strip()
    if not t or len(t.split()) > 40:
        return False
    if _LOCAL_OWNED.search(t) and not _LIVE.search(t):
        return False
    return bool(_LIVE.search(t))


def _strip_tags(s):
    return re.sub(r"\s+", " ", _html.unescape(_TAG.sub("", s or ""))).strip()


def _live_kind(query):
    """'weather' | 'news' | 'web' - which source serves this question."""
    t = query or ""
    if _WEATHER_WORDS.search(t) and not re.search(r"\b(date|time)\b", t, re.I):
        return "weather"
    if _NEWS_WORDS.search(t):
        return "news"
    return "web"


def _cleaned(query, noise_re):
    t = noise_re.sub(" ", query or "")
    t = _PLACE_NOISE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip(" ?!.,:")


def _place(query):
    """Best-effort location for a weather question ('weather in Delhi' -> Delhi)."""
    p = _cleaned(query, _WEATHER_WORDS)
    return p if p else ""


def _unwrap(href):
    """Bing wraps results as /ck/a?...&u=a1<base64url(real)>; DDG uses /l/?uddg=."""
    href = (href or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    try:
        parsed = urllib.parse.urlparse(href)
        q = urllib.parse.parse_qs(parsed.query)
        if "uddg" in q:
            return q["uddg"][0]
        if "u" in q and q["u"] and q["u"][0].startswith("a1"):
            b64 = q["u"][0][2:]
            b64 += "=" * (-len(b64) % 4)
            return base64_decode(b64)
    except Exception:
        pass
    return href


def base64_decode(s):
    import base64
    return base64.urlsafe_b64decode(s).decode("utf-8", errors="replace")


def _parse_bing(page, n):
    """bing.com result blocks (li.b_algo) -> [{title, url, snippet}]."""
    results = []
    blocks = page.split('class="b_algo"')[1:]
    for block in blocks[:n]:
        href_m = re.search(r'<h2>\s*<a[^>]*href="([^"]+)"', block)
        if not href_m:
            continue
        title_m = re.search(r'<h2>\s*<a[^>]*>(.*?)</a>', block, re.S)
        snip_m = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
        results.append({
            "title": _strip_tags(title_m.group(1) if title_m else ""),
            "url": _unwrap(href_m.group(1)),
            "snippet": _strip_tags(snip_m.group(1)) if snip_m else "",
        })
    return [r for r in results if r["url"]]


def _parse_rss(xml_text, n):
    """Google News RSS -> [{title, url, snippet}]."""
    results = []
    try:
        root = ET.fromstring(xml_text.encode("utf-8"))
    except Exception:
        return results
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        if title and link:
            results.append({"title": title, "url": link, "snippet": pub})
        if len(results) >= n:
            break
    return results


def _weather(query, n=5, timeout=8):
    """Open-Meteo geocode + current conditions -> one structured result."""
    place = _place(query)
    if not place:
        return []
    r = requests.get(GEO_URL, params={"name": place, "count": 1},
                     headers=_HEADERS, timeout=timeout)
    r.raise_for_status()
    hits = (r.json().get("results") or [])
    if not hits:
        return []
    g = hits[0]
    w = requests.get(WEATHER_URL,
                     params={"latitude": g["latitude"], "longitude": g["longitude"],
                             "current": "temperature_2m,weather_code,wind_speed_10m"},
                     headers=_HEADERS, timeout=timeout)
    w.raise_for_status()
    cur = w.json().get("current") or {}
    code = cur.get("weather_code")
    desc = _WMO.get(code, f"weather code {code}")
    where = g.get("name") or place
    snippet = (f"{where}: {cur.get('temperature_2m')}°C, {desc}, "
               f"wind {cur.get('wind_speed_10m')} km/h (Open-Meteo, "
               f"local time {cur.get('time')})")
    return [{"title": f"Weather in {where} now", "url": "https://open-meteo.com/",
             "snippet": snippet}]


def _news(query, n=5, timeout=8):
    """Google News RSS for the news-stripped query."""
    q = _cleaned(query, _NEWS_WORDS) or query
    r = requests.get(GNEWS_URL,
                     params={"q": q, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
                     headers=_HEADERS, timeout=timeout)
    r.raise_for_status()
    return _parse_rss(r.text, n)


def _bing(query, n=5, timeout=8):
    r = requests.get(BING_URL, params={"q": query, "setlang": "en"},
                     headers=_HEADERS, timeout=timeout)
    if r.status_code != 200:
        return []
    return _parse_bing(r.text, n)


def search(query, n=5, timeout=8):
    """Dispatching live search -> list of {title, url, snippet}; [] on failure
    (never raises)."""
    q = (query or "").strip()
    if not q:
        return []
    key = q.lower()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < _CACHE_TTL:
            return hit[1]
    kind = _live_kind(q)
    results = []
    try:
        if kind == "weather":
            results = _weather(q, n, timeout) or _bing(q, n, timeout)
        elif kind == "news":
            results = _news(q, n, timeout) or _bing(q, n, timeout)
        else:
            results = _bing(q, n, timeout)
            if len(results) < 3:
                results = results + _news(q, n, timeout)[: n - len(results)]
    except Exception as e:
        print(f"[web] search {kind} failed for {q!r}: {e}")
        try:
            results = _news(q, n, timeout) if kind != "news" else []
        except Exception:
            results = []
    if results:
        with _cache_lock:
            if len(_cache) > 64:
                _cache.clear()
            _cache[key] = (time.time(), results)
    else:
        print(f"[web] no results for {q!r}")
    return results


def format_context(results):
    """Numbered snippet block for injection into the user prompt."""
    lines = []
    for i, r in enumerate(results, 1):
        lines.append(f"[{i}] {r['title']} ({r['url']})\n{r['snippet']}")
    return "\n\n".join(lines)


def sources_block(results):
    """Trailing source list appended to the response (text/dashboard only)."""
    if not results:
        return ""
    return "\n\nSources:\n" + "\n".join(
        f"[{i}] {r['title']} - {r['url']}" for i, r in enumerate(results, 1))
