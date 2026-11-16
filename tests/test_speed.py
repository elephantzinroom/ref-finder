"""F2 (Batch 7): size peek, early stop, known image CDNs."""

import asyncio
import io
import time

import httpx
from PIL import Image

from wrf import config, download, failures, pipeline
from wrf.download import DomainThrottle
from wrf.models import Candidate
from wrf.providers.fixtures import FixturesProvider, fixture_scorer


def jpeg(size, noise=False) -> bytes:
    img = Image.effect_noise(size, 80).convert("RGB") if noise else Image.new("RGB", size, (90, 120, 150))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def cand(url, domain="example.test"):
    return Candidate(url, None, domain, None, None, "test")


# ---- size peek ------------------------------------------------------------------------------------------------------------

def test_the_header_gives_the_size_before_the_whole_file_is_there():
    data = jpeg((1600, 900), noise=True)
    assert len(data) > 70_000
    assert download.peeked_size(data[:4096]) == (1600, 900) or download.peeked_size(data[:16384]) == (1600, 900)
    assert download.peeked_size(b"not an image at all" * 300) is None and download.peeked_size(b"") is None


class Counting(httpx.AsyncByteStream):
    """A response body that notes how many chunks were really asked for."""

    def __init__(self, data):
        self.data, self.sent = data, 0

    async def __aiter__(self):
        for i in range(0, len(self.data), 2048):
            self.sent += 1
            yield self.data[i:i + 2048]


def test_a_picture_under_the_floor_is_dropped_after_its_first_bytes(tmp_path):
    data = jpeg((640, 400), noise=True)
    body = Counting(data + b"\0" * 400_000)  # a long file whose header says 640x400
    transport = httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "image/jpeg"}, stream=body))
    res = download.fetch_all([cand("http://a.test/p.jpg", "a.test")], tmp_path, transport=transport, delay=0, floor=1200)[0]
    assert res.small and not res.ok and "too small (640x400)" in res.error and res.error.startswith("skipped:")
    assert body.sent < len(body.data) / 2048 / 4  # far less than the whole file was read
    assert not list(tmp_path.glob("*.part")) and not list(tmp_path.glob("*.jpg"))


def test_a_big_picture_and_a_picture_without_a_floor_download_normally(tmp_path):
    big = jpeg((1600, 900), noise=True)
    small = jpeg((640, 400), noise=True)
    t = httpx.MockTransport(lambda r: httpx.Response(200, content=big if "big" in str(r.url) else small, headers={"content-type": "image/jpeg"}))
    res = download.fetch_all([cand("http://a.test/big.jpg", "a.test"), cand("http://b.test/small.jpg", "b.test")], tmp_path, transport=t, delay=0, floor=1200)
    assert [r.ok for r in res] == [True, False] and res[1].small
    again = download.fetch_all([cand("http://c.test/small.jpg", "c.test")], tmp_path / "x", transport=t, delay=0)  # no floor given: no peek
    assert again[0].ok and not again[0].small


def test_peeked_and_early_skipped_pictures_are_not_listed_as_failures(tmp_path):
    a, b, c = (download.FetchResult(cand(f"http://x/{n}"), error=e, small=s, enough=en) for n, e, s, en in
               (("a", "skipped: too small", True, False), ("b", "skipped: enough", False, True), ("c", "HTTP 404", False, False)))
    assert [f.candidate.image_url for f in failures.from_results([a, b, c])] == ["http://x/c"]


# ---- known image CDNs -------------------------------------------------------------------------------------------------------

def test_a_known_image_cdn_gets_a_short_gap_and_every_other_host_keeps_its_delay():
    t = DomainThrottle(1.0)
    assert t.is_cdn("i0.wp.com") and t.is_cdn("d111.cloudfront.net") and t.is_cdn("sun9-12.userapi.com") and not t.is_cdn("forum.guns.ru") and not t.is_cdn("notcloudfront.net.evil.test")
    assert t._delay_for("cdn.shopify.com") == config.CDN_DELAY == 0.25
    assert t._delay_for("example.com") == 1.0 and t._delay_for("forum.guns.ru") == 30.0  # a site's own Crawl-delay is never shortened
    assert DomainThrottle(0).is_cdn("i0.wp.com") and DomainThrottle(0)._delay_for("i0.wp.com") == 0.0


def test_at_most_three_requests_are_open_at_once_on_a_cdn_and_they_start_0_25_s_apart():
    async def go():
        t = DomainThrottle(1.0)
        sem = asyncio.Semaphore(16)
        open_now, peak, starts = 0, 0, []

        async def one():
            nonlocal open_now, peak
            await t.wait("i0.wp.com", sem)
            try:
                starts.append(time.monotonic())
                open_now += 1
                peak = max(peak, open_now)
                await asyncio.sleep(0.6)
                open_now -= 1
            finally:
                t.finished("i0.wp.com")
                sem.release()

        await asyncio.gather(*(one() for _ in range(7)))
        return peak, starts

    peak, starts = asyncio.run(go())
    assert peak == 3 and all(b - a >= 0.2 for a, b in zip(starts, starts[1:]))


def test_an_ordinary_host_is_still_one_request_every_delay():
    async def go():
        t = DomainThrottle(0.3)
        sem = asyncio.Semaphore(16)
        starts = []

        async def one():
            await t.wait("example.com", sem)
            try:
                starts.append(time.monotonic())
            finally:
                t.finished("example.com")
                sem.release()

        await asyncio.gather(*(one() for _ in range(3)))
        return starts

    starts = asyncio.run(go())
    assert all(b - a >= 0.28 for a, b in zip(starts, starts[1:]))


# ---- early stop -------------------------------------------------------------------------------------------------------------

def test_pictures_not_started_are_skipped_once_the_good_ones_are_enough(tmp_path):
    cands = FixturesProvider().search("Glock 17")[:10]
    seen = []

    def on_result(res):
        seen.append(res)
        return len(seen) >= 3

    res = download.fetch_all(cands, tmp_path, on_result=on_result)
    assert sum(r.ok for r in res) == 3 and sum(r.enough for r in res) == 7
    assert all(r.error.startswith("skipped:") for r in res if r.enough)


def test_a_picture_that_names_the_gun_is_fetched_even_after_the_early_stop(tmp_path):
    """(2026-11-16) The live Kahles ZF69 run: 18 of its 38 named pictures were skipped after 120 sharp pictures of other things."""
    cands = FixturesProvider().search("Glock 17")[:10]
    wanted = {cands[7].image_url, cands[9].image_url}
    seen = []

    def on_result(res):
        seen.append(res)
        return len(seen) >= 3

    res = download.fetch_all(cands, tmp_path, on_result=on_result, always=lambda c: c.image_url in wanted)
    assert all(r.ok for r in res if r.candidate.image_url in wanted)
    assert sum(r.ok for r in res) == 5 and sum(r.enough for r in res) == 5


def _run(tmp_path, **kw):
    return pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), **kw)


def test_a_small_board_stops_downloading_early_but_max_and_the_deeper_search_do_not(tmp_path):
    full = _run(tmp_path / "a")
    small = _run(tmp_path / "b", board_size=2)
    assert full.early_skipped == 0 and small.early_skipped > 0 and small.downloaded < full.downloaded
    assert small.download_failed == full.download_failed and small.placed >= 2
    assert _run(tmp_path / "c", board_size=2, deep=True).early_skipped == 0
    assert _run(tmp_path / "d", board_size=2, allow=["blurry"]).early_skipped == 0  # blurry pictures kept on purpose: "good" is not counted the usual way


def test_the_size_peek_is_used_by_a_run_and_counted(tmp_path, monkeypatch):
    seen = {}
    real = download.fetch_all

    def spy(cands, cache_dir=None, **kw):
        seen.update(kw)
        return real(cands, cache_dir, **kw)

    monkeypatch.setattr(download, "fetch_all", spy)
    _run(tmp_path)
    assert seen["floor"] == config.MIN_LONG_SIDE
    seen.clear()
    _run(tmp_path / "s", allow=["small"])
    assert seen["floor"] == config.SMALL_MIN_LONG_SIDE


def test_the_board_pictures_are_encoded_in_parallel_with_the_same_bytes(tmp_path):
    from wrf import pur
    from wrf.models import ImageRecord
    from tests.test_pur import board

    b = board(tmp_path)
    got = pur.encode_all(b)
    recs = [r for sec in b.values() for r in sec]
    assert len(got) == len(recs) == 4 and all(got[id(r)] == pur.to_png(r.path) for r in recs)
