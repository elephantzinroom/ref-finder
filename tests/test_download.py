import asyncio
import time

import httpx

from wrf import download
from wrf.models import Candidate
from wrf.providers.fixtures import FixturesProvider


def cand(url: str, domain: str = "example.test") -> Candidate:
    return Candidate(url, None, domain, None, None, "test")


def mock(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def test_cache_key_and_ext():
    assert download.cache_key("a") == download.cache_key("a")
    assert download.cache_key("a") != download.cache_key("b")
    assert download.guess_ext("http://x/y.PNG") == ".png"
    assert download.guess_ext("http://x/y.jpeg") == ".jpg"
    assert download.guess_ext("http://x/y", "image/webp; charset=x") == ".webp"
    assert download.guess_ext("http://x/y") == ".jpg"


def test_fixtures_copied_into_cache(tmp_path):
    cands = FixturesProvider().search("Glock 17")
    results = download.fetch_all(cands, tmp_path)
    assert len(results) == len(cands)
    assert all(r.ok for r in results)
    assert all(r.path.parent == tmp_path and r.path.stat().st_size > 0 for r in results)
    assert len(download.to_records(results)) == len(cands)


def test_second_run_uses_cache(tmp_path):
    cands = [cand("http://img.test/a.jpg")]
    calls = []

    def handler(req):
        calls.append(req.url)
        return httpx.Response(200, content=b"data", headers={"content-type": "image/jpeg"})

    t = mock(handler)
    r1 = download.fetch_all(cands, tmp_path, delay=0, transport=t)
    r2 = download.fetch_all(cands, tmp_path, delay=0, transport=t)
    assert r1[0].path == r2[0].path and r1[0].path.read_bytes() == b"data"
    assert len(calls) == 1


def test_size_cap_by_header_and_by_stream(tmp_path):
    def handler(req):
        if "head" in req.url.path:
            return httpx.Response(200, headers={"content-length": "5000", "content-type": "image/jpeg"})
        return httpx.Response(200, content=b"x" * 5000, headers={"content-type": "image/jpeg"})

    cands = [cand("http://img.test/head.jpg"), cand("http://img.test/body.jpg")]
    results = download.fetch_all(cands, tmp_path, delay=0, max_bytes=1000, transport=mock(handler))
    assert [r.ok for r in results] == [False, False]
    assert all("too large" in r.error for r in results)
    assert not list(tmp_path.glob("*"))  # no partial files left behind


def test_http_errors_and_non_images_do_not_crash(tmp_path):
    def handler(req):
        if "gone" in req.url.path:
            return httpx.Response(404)
        return httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"})

    cands = [cand("http://img.test/gone.jpg"), cand("http://img.test/page.jpg"), cand("ftp://x/y.jpg")]
    results = download.fetch_all(cands, tmp_path, delay=0, transport=mock(handler))
    assert [r.ok for r in results] == [False, False, False]
    assert "404" in results[0].error
    assert "not an image" in results[1].error
    assert "scheme" in results[2].error


def test_missing_local_file(tmp_path):
    r = download.fetch_all([cand((tmp_path / "nope.jpg").as_uri())], tmp_path / "c")
    assert not r[0].ok and "not found" in r[0].error


def test_user_agent_sent(tmp_path):
    seen = {}

    def handler(req):
        seen["ua"] = req.headers["user-agent"]
        return httpx.Response(200, content=b"d", headers={"content-type": "image/png"})

    download.fetch_all([cand("http://img.test/a.png")], tmp_path, delay=0, transport=mock(handler))
    assert "WeaponRefFinder" in seen["ua"]


def test_per_domain_delay_enforced():
    async def run():
        th = download.DomainThrottle(0.2)
        t0 = time.monotonic()
        await asyncio.gather(*(th.wait("a.test") for _ in range(3)))
        same = time.monotonic() - t0
        t1 = time.monotonic()
        await asyncio.gather(th.wait("b.test"), th.wait("c.test"))
        other = time.monotonic() - t1
        return same, other

    same, other = asyncio.run(run())
    assert same >= 0.38  # two enforced gaps of 0.2 s
    assert other < 0.15  # different hosts do not wait for each other
