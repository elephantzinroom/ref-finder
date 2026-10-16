import csv

import httpx

from wrf import export, guard, museums
from wrf.models import Candidate, ImageRecord, Placement


def cand(url, page="https://digitaltmuseum.se/011024452768/luger-p08", domain="digitaltmuseum.se",
         title="Luger P08 -Armémuseum / DigitaltMuseum"):
    return Candidate(url, page, domain, 1200, 752, "t", title=title)


def test_museum_image_urls_are_rewritten_to_full_size_and_nothing_else():
    small = "https://ems.dimu.org/image/022ynV1CXXvP?dimension=1200x1200"
    assert museums.full_size_url(small) == "https://ems.dimu.org/image/022ynV1CXXvP?dimension=4000x4000"
    for other in ("https://ems.dimu.org/image/abc", "https://example.com/a.jpg?dimension=1200x1200",
                  "http://ems.dimu.org/image/abc?dimension=1x1", ""):
        assert museums.full_size_url(other) == other


def test_full_size_list_forgets_the_reported_size_and_drops_repeats():
    a = cand("https://ems.dimu.org/image/AAA?dimension=1200x1200")
    b = cand("https://ems.dimu.org/image/AAA?dimension=800x800")  # same photo, other size
    c = cand("https://shop.example/x.jpg", page="https://shop.example/p", domain="shop.example")
    got = museums.full_size([a, b, c])
    assert [g.image_url for g in got] == ["https://ems.dimu.org/image/AAA?dimension=4000x4000", c.image_url]
    assert got[0].width is None and got[0].height is None and got[1].width == 1200
    assert got[0].page_url == a.page_url and got[0].title == a.title


def test_attribution_names_the_licence_and_the_source_page():
    lic, credit = museums.attribution(cand("https://ems.dimu.org/image/AAA?dimension=4000x4000"))
    assert lic.startswith("CC BY 4.0") and "Luger P08" in credit and "digitaltmuseum.se/011024452768" in credit
    # the image host alone is enough
    odd = Candidate("https://ems.dimu.org/image/AAA", None, "blog.example", None, None, "t")
    assert museums.attribution(odd)[0].startswith("CC BY 4.0")
    assert museums.attribution(cand("https://x.example/a.jpg", page="https://x.example/p", domain="x.example")) == ("", "")


def test_sources_csv_carries_licence_and_credit(tmp_path):
    src = tmp_path / "a.jpg"
    src.write_bytes(b"x")
    rec = ImageRecord(candidate=cand("https://ems.dimu.org/image/AAA?dimension=4000x4000"), path=src)
    rec.placement = Placement("side", 1, 0.5)
    other = ImageRecord(candidate=cand("https://shop.example/a.jpg", page="https://shop.example/p", domain="shop.example"),
                        path=src)
    other.placement = Placement("side", 2, 0.4)
    board = {"side": [rec, other], "orthos": [], "angles": [], "closeups": [], "wear": []}
    export.export_all(board, tmp_path / "out")
    rows = list(csv.DictReader(open(tmp_path / "out" / "sources.csv", encoding="utf-8")))
    assert rows[0]["license"].startswith("CC BY 4.0") and "Luger P08" in rows[0]["credit"]
    assert rows[1]["license"] == "" and rows[1]["credit"] == ""


def test_page_fetcher_honours_crawl_delay_up_to_a_cap(monkeypatch):
    pauses = []
    monkeypatch.setattr(guard.time, "sleep", lambda s: pauses.append(round(s, 1)))

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 5\nDisallow: /search/\n")
        return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})

    fetch = guard.PageFetcher(delay=1.0, transport=httpx.MockTransport(handler))
    assert fetch("https://museum.example/object/1") == "<html></html>"
    assert fetch("https://museum.example/object/2") == "<html></html>"
    assert fetch("https://museum.example/search/?q=x") is guard.DISALLOWED
    assert pauses and max(pauses) > 3.0  # the second page waited out (most of) the 5 s crawl delay
    assert guard.MAX_CRAWL_DELAY <= 10.0


def test_a_very_long_crawl_delay_is_capped(monkeypatch):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 600\n")
        return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})

    fetch = guard.PageFetcher(delay=1.0, transport=httpx.MockTransport(handler))
    fetch("https://slow.example/a")
    assert fetch._crawl["slow.example"] == guard.MAX_CRAWL_DELAY
