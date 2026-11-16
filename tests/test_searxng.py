import json
import logging
from pathlib import Path

import httpx
import pytest

from wrf.providers.searxng import (
    SearXNGProvider,
    SearXNGUnavailable,
    parse_resolution,
    parse_results,
)

SAMPLE = json.loads((Path(__file__).parent / "data" / "searxng_sample.json").read_text(encoding="utf-8"))


def test_parse_resolution():
    assert parse_resolution("2048 x 1365") == (2048, 1365)
    assert parse_resolution("3000×2000") == (3000, 2000)
    assert parse_resolution(None) == (None, None)
    assert parse_resolution("big") == (None, None)


def test_parse_results_sample():
    cands = parse_results(SAMPLE)
    assert len(cands) == 3  # data: URI and missing img_src are skipped
    first = cands[0]
    assert first.image_url == "https://cdn.example-forum.test/attach/glock17_left.jpg"
    assert first.page_url.startswith("https://www.example-forum.test/")
    assert first.domain == "example-forum.test"  # www. stripped, page host wins
    assert (first.width, first.height) == (2048, 1365)
    assert first.source == "searxng"
    assert cands[1].domain == "smugmug.com"
    assert (cands[2].width, cands[2].height) == (None, None)


def test_parse_real_response_sample():
    """Trimmed copy of a real localhost SearXNG reply (Glock 17 Gen 4, 2026-10-15)."""
    real = json.loads(
        (Path(__file__).parent / "data" / "searxng_real_sample.json").read_text(encoding="utf-8")
    )
    cands = parse_results(real)
    assert len(cands) == len(real["results"]) >= 4
    assert all(c.image_url.startswith("http") and c.domain for c in cands)
    assert any(c.width and c.height for c in cands)
    assert real["unresponsive_engines"]  # real engines do fail; we must tolerate it


def make_provider(handler, **kw):
    return SearXNGProvider("http://searx.test", transport=httpx.MockTransport(handler), **kw)


def test_search_sends_expected_params_and_site_filter():
    seen = []

    def handler(req):
        seen.append(dict(req.url.params))
        return httpx.Response(200, json=SAMPLE if req.url.params["pageno"] == "1" else {"results": []})

    p = make_provider(handler, engines="yandex images", language="ru")
    cands = p.search("Glock 17", site="smugmug.com")
    assert len(cands) == 3
    assert seen[0]["q"] == "Glock 17 smugmug.com"  # domain as keyword, not the site: operator
    assert "categories" not in seen[0]  # named engines only (categories would add all default engines)
    assert seen[0]["format"] == "json"
    assert seen[0]["engines"] == "yandex images"
    assert seen[0]["language"] == "ru"
    assert len(seen) == 2  # stopped when page 2 came back empty


def test_search_limit_and_dedupe_across_pages():
    def handler(req):
        return httpx.Response(200, json=SAMPLE)  # same results on every page

    p = make_provider(handler)
    assert len(p.search("x")) == 3  # page 2 adds nothing new -> stop
    assert len(p.search("x", limit=2)) == 2


def test_unresponsive_engines_logged_not_fatal(caplog):
    p = make_provider(lambda req: httpx.Response(200, json=SAMPLE), max_pages=1)
    with caplog.at_level(logging.WARNING):
        cands = p.search("x")
    assert cands
    assert "yandex images" in caplog.text and "CAPTCHA" in caplog.text


def test_http_403_gives_helpful_error():
    p = make_provider(lambda req: httpx.Response(403))
    with pytest.raises(SearXNGUnavailable, match="format=json"):
        p.search("x")


def test_connection_refused_gives_helpful_error():
    def handler(req):
        raise httpx.ConnectError("refused")

    with pytest.raises(SearXNGUnavailable, match="docker compose"):
        make_provider(handler).search("x")


def test_base_url_from_env_default(monkeypatch):
    monkeypatch.setattr("wrf.providers.searxng.config.load_env", lambda: {})
    assert SearXNGProvider().base_url == "http://localhost:8888"
    monkeypatch.setattr("wrf.providers.searxng.config.load_env", lambda: {"SEARXNG_URL": "http://h:1/"})
    assert SearXNGProvider().base_url == "http://h:1"


def test_engines_suspended_inside_searxng_are_counted_and_said_plainly():
    """(2026-11-16) The user's FDP-9 run said "searxng ok" while Google, DuckDuckGo, Qwant and Yandex were suspended for all 53 queries."""
    import httpx

    from wrf import notices
    from wrf.providers.combined import CombinedProvider
    from wrf.providers.searxng import SearXNGProvider

    def handler(request):
        page = int(request.url.params.get("pageno", "1"))
        results = [{"img_src": f"https://a.example/{page}_{i}.jpg", "url": f"https://a.example/{page}", "title": "Glock 17"} for i in range(3)] if page < 3 else []
        down = [["google images", "Suspended: access denied"], ["duckduckgo images", "Suspended: access denied"]] + ([["brave.images", "timeout"]] if page == 1 else [])
        return httpx.Response(200, json={"results": results, "unresponsive_engines": down})

    searx = SearXNGProvider(base_url="http://searx.example", transport=httpx.MockTransport(handler))
    for _ in range(3):
        searx.search("Glock 17", pages=3)
    assert searx.pages_asked == 9 and searx.unresponsive == {"google images": 9, "duckduckgo images": 9, "brave.images": 3}
    assert searx.suspended() == ["google", "duckduckgo"]

    class Builtin:
        query_delay = 0.0

        def health(self):
            return {"yandex": "ok (3 requests, 9 results)"}

    health = CombinedProvider(Builtin(), searx).health()
    assert health["searxng"].endswith("engines that did not answer: google, duckduckgo)")
    notes = notices.engine_notices(health)
    assert len(notes) == 1 and notes[0].startswith("Inside your SearXNG, Google and Duckduckgo did not answer for most of this search")
    assert notices.engine_notices({"yandex": "ok (3 requests, 9 results)", "searxng": "ok (3 requests, 9 results)"}) == []
