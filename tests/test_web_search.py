"""B1 live web search: trigger gating, dispatch, parsing, source formatting."""
import base64
import unittest
from unittest import mock

from brain import web_search as ws
from brain.web_search import (is_live_query, _live_kind, _place, _parse_bing,
                              _parse_rss, _unwrap, _strip_tags,
                              format_context, sources_block)

BING_SAMPLE = """
<html><body><ol>
<li class="b_algo"><div><h2><a href="https://example.com/weather">Delhi Weather - Forecast</a></h2>
<p>Today: 28&deg;C, partly cloudy. Chance of rain tonight.</p></div></li>
<li class="b_algo"><div><h2><a href="BINGWRAP">Second Result</a></h2>
<p>Some snippet text.</p></div></li>
<li class="b_algo"><div><h2><a href="https://only-title.example">No snippet here</a></h2></div></li>
</ol></body></html>
"""

RSS_SAMPLE = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Headlines - Google News</title>
<item><title>Why Marco Rubio's visit to Mumbai has ruffled feathers</title>
<link>https://news.google.com/rss/articles/abc1</link>
<pubDate>Mon, 19 Oct 2026 07:00:00 GMT</pubDate></item>
<item><title>Second headline here</title>
<link>https://news.google.com/rss/articles/def2</link>
<pubDate>Mon, 19 Oct 2026 06:30:00 GMT</pubDate></item>
</channel></rss>"""


def _bing_wrap(url):
    b64 = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    return f"https://www.bing.com/ck/a?!&u=a1{b64}&form=QBLH"


def _resp(status=200, text="", json_data=None):
    m = mock.Mock()
    m.status_code = status
    m.text = text
    m.json.return_value = json_data or {}
    m.raise_for_status = mock.Mock()
    if status >= 400:
        m.raise_for_status.side_effect = RuntimeError(f"HTTP {status}")
    return m


class TestTrigger(unittest.TestCase):
    def test_live_questions_trigger(self):
        for q in ("weather in Delhi today", "latest news on the election",
                  "who won the match", "what is the temperature outside",
                  "current dollar exchange rate", "live score of the game",
                  "stock price of reliance", "what's happening in Delhi"):
            self.assertTrue(is_live_query(q), q)

    def test_static_knowledge_does_not_trigger(self):
        for q in ("what is the capital of France", "who is MS Dhoni",
                  "explain how photosynthesis works", "open google",
                  "delete report.pdf", "translate good morning to spanish"):
            self.assertFalse(is_live_query(q), q)

    def test_local_clock_keeps_local_path(self):
        for q in ("what's today's date", "what time is it", "what day is it today"):
            self.assertFalse(is_live_query(q), q)

    def test_identity_questions_do_not_trigger(self):
        for q in ("do you have internet access", "what is your wifi password"):
            self.assertFalse(is_live_query(q), q)

    def test_empty_and_long_rejected(self):
        self.assertFalse(is_live_query(""))
        self.assertFalse(is_live_query(None))
        self.assertFalse(is_live_query("tell me weather " + "word " * 50))


class TestDispatch(unittest.TestCase):
    def test_weather_kind(self):
        for q in ("weather in Delhi", "temperature outside",
                  "forecast for tomorrow", "is it raining in Mumbai"):
            self.assertEqual(_live_kind(q), "weather", q)
        self.assertEqual(_live_kind("weather on 19 october 2026 date"), "web")

    def test_news_kind(self):
        for q in ("latest news on the election", "who won the match",
                  "live score of the game", "breaking headlines"):
            self.assertEqual(_live_kind(q), "news", q)

    def test_web_kind(self):
        for q in ("current dollar exchange rate", "stock price of reliance",
                  "what's happening in Delhi"):
            self.assertEqual(_live_kind(q), "web", q)

    def test_place_extraction(self):
        self.assertEqual(_place("weather in Delhi right now"), "Delhi")
        self.assertEqual(_place("temperature in New York today"), "New York")
        self.assertEqual(_place("weather"), "")  # no place -> caller falls back


class TestParse(unittest.TestCase):
    def test_parse_bing(self):
        page = BING_SAMPLE.replace("BINGWRAP", _bing_wrap("https://example.org/second"))
        res = _parse_bing(page, 5)
        self.assertEqual(len(res), 3)
        self.assertEqual(res[0]["title"], "Delhi Weather - Forecast")
        self.assertEqual(res[0]["url"], "https://example.com/weather")
        self.assertIn("28", res[0]["snippet"])
        self.assertEqual(res[1]["url"], "https://example.org/second")  # ck/a decoded
        self.assertEqual(res[2]["snippet"], "")

    def test_parse_rss(self):
        res = _parse_rss(RSS_SAMPLE, 5)
        self.assertEqual(len(res), 2)
        self.assertIn("Marco Rubio", res[0]["title"])
        self.assertEqual(res[0]["url"], "https://news.google.com/rss/articles/abc1")
        self.assertIn("Mon, 19 Oct 2026", res[0]["snippet"])

    def test_parse_rss_bad_xml(self):
        self.assertEqual(_parse_rss("<not-xml", 5), [])

    def test_unwrap_passthrough(self):
        self.assertEqual(_unwrap("https://plain.example/a"), "https://plain.example/a")

    def test_strip_tags_unescapes(self):
        self.assertEqual(_strip_tags("<b>Hi</b> &amp; bye"), "Hi & bye")


class TestWeather(unittest.TestCase):
    def test_weather_result(self):
        geo = _resp(json_data={"results": [{"name": "New Delhi", "latitude": 28.6,
                                            "longitude": 77.2}]})
        fc = _resp(json_data={"current": {"temperature_2m": 28.8, "weather_code": 0,
                                          "wind_speed_10m": 7.8,
                                          "time": "2026-10-19T07:30"}})
        with mock.patch.object(ws.requests, "get",
                               side_effect=[geo, fc]):
            res = ws._weather("weather in Delhi right now")
        self.assertEqual(len(res), 1)
        self.assertIn("28.8", res[0]["snippet"])
        self.assertIn("clear sky", res[0]["snippet"])
        self.assertIn("New Delhi", res[0]["title"])

    def test_weather_unknown_place(self):
        with mock.patch.object(ws.requests, "get",
                               return_value=_resp(json_data={"results": []})):
            self.assertEqual(ws._weather("weather in Nowhereville"), [])


class TestSearchDispatch(unittest.TestCase):
    def setUp(self):
        ws._cache.clear()

    def test_search_weather_uses_open_meteo(self):
        geo = _resp(json_data={"results": [{"name": "New Delhi", "latitude": 28.6,
                                            "longitude": 77.2}]})
        fc = _resp(json_data={"current": {"temperature_2m": 31.2, "weather_code": 3,
                                          "wind_speed_10m": 5.0,
                                          "time": "2026-10-19T07:30"}})
        with mock.patch.object(ws.requests, "get", side_effect=[geo, fc]):
            res = ws.search("weather in Delhi right now")
        self.assertEqual(len(res), 1)
        self.assertIn("31.2", res[0]["snippet"])

    def test_search_news_uses_rss(self):
        with mock.patch.object(ws.requests, "get",
                               return_value=_resp(text=RSS_SAMPLE)):
            res = ws.search("latest news on the election")
        self.assertEqual(len(res), 2)
        self.assertIn("Marco Rubio", res[0]["title"])

    def test_cache_hit_skips_network(self):
        with mock.patch.object(ws.requests, "get",
                               return_value=_resp(text=RSS_SAMPLE)) as g:
            ws.search("breaking headlines today")
            calls = g.call_count
            ws.search("breaking headlines today")
            self.assertEqual(g.call_count, calls)


class TestFormatting(unittest.TestCase):
    def test_context_and_sources(self):
        res = _parse_bing(BING_SAMPLE.replace("BINGWRAP", "https://x.example/y"), 2)
        ctx = format_context(res)
        self.assertIn("[1] Delhi Weather", ctx)
        self.assertIn("[2] Second Result", ctx)
        src = sources_block(res)
        self.assertIn("[1] Delhi Weather - Forecast", src)
        self.assertIn("https://example.com/weather", src)
        self.assertTrue(sources_block([]) == "")


if __name__ == "__main__":
    unittest.main()
