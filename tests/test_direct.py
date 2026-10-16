"""Fallback when every search engine is blocked: sites' own search pages (direct.py), no network."""

from pathlib import Path

from wrf import blocklist, direct, funnel
from wrf.report import RunReport as Report

SEARCH = ('<a href="/objects/12">Luger P08 pistol</a> <a href="/objects/13">Mauser C96</a> '
          '<a href="https://other.org/luger-p08">Luger P08 elsewhere</a> <a href="/about">About us</a>')
ITEM = '<html><head><title>Luger P08</title></head><body><img src="/img/luger-large.jpg" width="1600" height="1200"></body></html>'


def test_item_links_keep_same_site_links_that_name_the_whole_gun():
    got = direct.item_links(SEARCH, "https://museum.example/objects?s=Luger+P08", ["Luger P08"])
    assert got == ["https://museum.example/objects/12"]


def test_run_follows_item_pages_and_reports_sites_that_gave_pictures():
    pages = {"https://museum.example/objects?s=Luger+P08": SEARCH, "https://museum.example/objects/12": ITEM}
    cands, used = direct.run("Luger P08", None, lambda u: pages.get(u), blocklist.load(),
                             sites={"museum.example": "https://museum.example/objects?s={q}"})
    assert used == ["museum.example"]
    assert cands and all(c.source == "direct" and c.domain == "museum.example" for c in cands)


def test_a_site_that_cannot_be_read_is_just_left_out():
    cands, used = direct.run("Luger P08", None, lambda u: None, blocklist.load(), sites={"x.org": "https://x.org/?s={q}"})
    assert cands == [] and used == []


def test_summary_line_says_plainly_that_search_engines_were_unavailable():
    r = Report(gun="x", out_dir=Path("."))
    r.engine_health = {"yandex": "skipped for this run: captcha"}
    r.engines_unavailable, r.direct_sites = True, ["museum.example"]
    line = funnel.engine_line(r)
    assert "UNAVAILABLE" in line and "museum.example" in line
