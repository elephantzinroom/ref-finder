import html
import json

import httpx

from wrf import download, export, recover
from wrf.models import Candidate, ImageRecord, Placement

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0])  # the first bytes of a real JPEG: the file type is checked by content (R27)

IMG = "https://roscomland.ru/upload/ak74m_001.jpg"


def yandex_page(extra_dups=True):
    entity = {
        "origUrl": IMG, "origWidth": 2250, "origHeight": 1500,
        "viewerData": {
            "preview": [{"url": "//avatars.mds.yandex.net/i?id=small_l-1-images-thumbs&n=13", "w": 1200, "h": 800,
                         "origin": {"url": "https://roscomland.ru/upload/ak74m_001-1200.jpg"}},
                        {"url": "//avatars.mds.yandex.net/i?id=big_l-2-images-thumbs&n=13", "w": 2250, "h": 1500,
                         "origin": {"url": IMG}}],
            "dups": ([{"url": "//avatars.mds.yandex.net/i?id=other_l-3-images-thumbs&n=13", "w": 4000, "h": 2600,
                       "origin": {"url": "https://elsewhere.example/other.jpg"}}] if extra_dups else []),
        },
    }
    blob = json.dumps({"entities": {"a": entity}})
    return "<html><body><script>" + html.escape(blob, quote=True) + "</script></body></html>"


def test_copy_for_picks_the_biggest_copy_of_that_exact_picture():
    assert recover.copy_for(yandex_page(), IMG) == "https://avatars.mds.yandex.net/i?id=big_l-2-images-thumbs&n=13"
    assert recover.copy_for(yandex_page(), "http://www.roscomland.ru/upload/ak74m_001.jpg").endswith("big_l-2-images-thumbs&n=13")
    assert recover.copy_for(yandex_page(), "https://roscomland.ru/other.jpg") == ""  # never a different picture
    assert recover.copy_for("<html>no data</html>", IMG) == "" and recover.copy_for("", IMG) == ""


def cand(url=IMG):
    return Candidate(url, "https://roscomland.ru/p", "roscomland.ru", None, None, "t", title="AK-74M")


def test_yandex_lookup_is_polite_limited_and_stops_at_a_captcha():
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if "captcha" in request.url.params.get("text", ""):
            return httpx.Response(200, text="<html>Please confirm you are not a robot - SmartCaptcha</html>")
        return httpx.Response(200, text=yandex_page())

    y = recover.YandexCopies(transport=httpx.MockTransport(handler), delay=0, limit=2)
    assert y.find(cand()).endswith("big_l-2-images-thumbs&n=13")
    assert y.find(cand("https://x.example/captcha.jpg")) == "" and y.blocked  # a robot check: stop for the run
    assert y.find(cand()) == "" and len(seen) == 2  # no more requests after the block (and over the limit)
    y2 = recover.YandexCopies(transport=httpx.MockTransport(lambda r: httpx.Response(429)), delay=0)
    assert y2.find(cand()) == "" and y2.blocked


def test_recover_tries_yandex_then_the_archive_and_records_how(tmp_path):
    seen = []

    def handler(request):
        seen.append(request.url.host)
        host = request.url.host
        if host == "yandex.ru":
            return httpx.Response(200, text=yandex_page())
        if host == "avatars.mds.yandex.net" or host == "web.archive.org":
            return httpx.Response(200, content=JPEG + b"jpeg-bytes", headers={"content-type": "image/jpeg"})
        return httpx.Response(403)

    ok = download.FetchResult(cand("https://fine.example/a.jpg"), path=tmp_path / "a.jpg")
    blocked = download.FetchResult(cand(), error="HTTPStatusError: 403")
    gone = download.FetchResult(cand("https://gone.example/b.jpg"), error="HTTPStatusError: Client error '404 Not Found'")
    t = httpx.MockTransport(handler)
    y = recover.YandexCopies(transport=t, delay=0)
    recs = recover.recover([ok, blocked, gone], tmp_path, y, delay=0, transport=t)
    via = {r.candidate.original_url: r.candidate.via for r in recs}
    assert via == {IMG: "yandex", "https://gone.example/b.jpg": "archive"}  # Yandex had no copy of the second
    assert "fine.example" not in seen  # a working image is never touched


def test_sources_csv_names_the_original_url_and_how_it_was_fetched(tmp_path):
    src = tmp_path / "a.jpg"
    src.write_bytes(b"x")
    a = ImageRecord(candidate=Candidate("https://avatars.mds.yandex.net/i?id=big", "https://roscomland.ru/p", "roscomland.ru",
                                        None, None, "t", original_url=IMG, via="yandex"), path=src)
    b = ImageRecord(candidate=cand("https://ok.example/a.jpg"), path=src)
    a.placement, b.placement = Placement("side", 1, 0.5), Placement("side", 2, 0.4)
    rows = export.export_all({"side": [a, b], "orthos": [], "angles": [], "closeups": [], "wear": [], "diagrams": []},
                             tmp_path / "out")
    assert [(r["image_url"], r["fetched_via"]) for r in rows] == [(IMG, "yandex"), ("https://ok.example/a.jpg", "original")]
