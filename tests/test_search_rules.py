"""Tests of the search: query plans, regions, site lists and indexes, engines, cool-downs.

Regrouped by subject in cleanup step B9 from the test files that were named after work rounds (batch 4 to 16, the hotfix rounds,
the add-ons round); the tests themselves are unchanged."""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path
import pytest
from PIL import Image
from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord
import asyncio
import json
import re
import httpx
from wrf import blocklist, config, cooldown, download, extra_sites, guard, listings, notices, origin, rivals, runctl, site_index
from wrf.models import Candidate
from wrf.providers import builtin
import subprocess
from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
import numpy as np
from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores
from wrf import attachments, blocklist, config, direct, origin, pipeline, plan_view, regions, regions_direct, search_name, site_misses
from wrf.providers.fixtures import FixturesProvider, fixture_scorer
from wrf.regions import Query
from wrf import blocklist, funnel, gather, rivals, site_misses
from wrf.report import RunReport
from wrf import blocklist, config, gather, rank_bonus, sorter, title_card


# ---- moved, unchanged, from the former tests/test_batch15.py ------------------------------------------------------------


def names(typed):
    return [s.text.split(" - ")[0].strip() for s in suggest.suggestions(typed)]


def test_a_real_run_writes_the_new_names(tmp_path):
    from wrf import pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), debug=True)
    names = {p.name for p in report.out_dir.iterdir() if p.is_file()}
    stem = report.stem
    assert stem.startswith("glock-17_20") and {f"{stem}.pur", f"{stem}_summary.txt", f"{stem}_sources.csv", f"{stem}_failed-sites.txt", f"{stem}_debug.csv", f"{stem}_debug-log.txt"} <= names
    assert not {"run_summary.txt", "sources.csv", "debug.csv", "failed_downloads.txt"} & names


def test_patents_only_skips_the_web_and_builds_a_board_of_patents(tmp_path, monkeypatch):
    from wrf import patents, pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    class NoSearch(FixturesProvider):
        def search(self, *a, **k):
            raise AssertionError("no web search in a patents-only run")

    img = tmp_path / "sheet.png"
    Image.new("RGB", (1300, 1000), "white").save(img)

    def fake_drawings(gun, maker, images_dir, report, download_kwargs, progress, names, **_):
        cand = Candidate("u/1", "https://patents.google.com/patent/US1A/en", "patents.google.com", None, None, patents.SOURCE, title="US1A: Pistol (Gaston Glock, 1981)")
        rec = ImageRecord(cand, width=1300, height=1000, path=img)
        report.patent_note = "Patent drawings: 1 sheets of 1 patents."
        return [rec]

    monkeypatch.setattr(patents, "candidates", lambda *a, **k: [object()])
    monkeypatch.setattr(patents, "drawing_records", fake_drawings)
    report = pipeline.run("Glock 17", NoSearch(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), patents_only=True, allow=["patents"])
    assert report.placed == 1 and report.sections.get("patents") == 1 and report.patents_html is not None and report.pur_path is not None


def test_a_run_refuses_a_fake_picture_and_cleans_the_rest(tmp_path):
    from wrf import pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer())
    assert report.unsafe_files == 1 and report.dropped.get("broken") == 1 and report.placed > 0  # fixtures/broken.jpg is not a picture
    off = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c2", output_root=tmp_path / "o2", score_fn=fixture_scorer(), allow=["clean"])
    assert "clean" in off.filters_off and "re-saving pictures as clean copies" in filters.off_line(off.filters_off)


# ---- moved, unchanged, from the former tests/test_batch16.py ------------------------------------------------------------


def _provider(handler):
    return builtin.BuiltinProvider(transport=httpx.MockTransport(handler), delay=0, max_pages=1, engines=("startpage", "bing"))


def test_the_cooldown_file_remembers_a_host_for_a_day_and_forgets_it_after(tmp_path):
    cooldown.remember("slow.example", now=1000.0)
    assert cooldown.active(now=1000.0 + 23 * 3600) == {"slow.example"}
    assert cooldown.active(now=1000.0 + 25 * 3600) == set()


def test_a_broken_cooldown_file_never_stops_a_run():
    (config.DATA_DIR / "site_cooldown.json").write_text("{not json", encoding="utf-8")
    assert cooldown.active() == set()
    cooldown.remember("a.example")  # overwrites the broken file
    assert "a.example" in cooldown.active()


@pytest.mark.parametrize("code", [429, 503])
def test_a_page_host_answering_slow_down_twice_is_given_up_and_remembered(code, monkeypatch):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, text="User-agent: *\nAllow: /") if request.url.path == "/robots.txt" else httpx.Response(code, headers={"retry-after": "1"})

    monkeypatch.setattr(runctl.RunControl, "sleep", lambda self, s, why="": True, raising=False)
    f = guard.PageFetcher(delay=0.01, transport=httpx.MockTransport(handler))
    assert f("https://slow.example/a") is None
    assert "slow.example" in cooldown.active()  # remembered for 24 hours
    n = len(calls)
    assert f("https://slow.example/b") is None and len(calls) == n  # no more requests this run
    assert "slow.example" in guard.PageFetcher(delay=0.01, transport=httpx.MockTransport(handler))._cooling  # nor in the next run


def test_an_engine_with_no_results_for_four_queries_is_skipped_and_the_notice_comes_once():
    def handler(request):
        if request.url.host == "www.startpage.com":
            return httpx.Response(200, text="<html><body>nothing here</body></html>")
        return httpx.Response(200, text="<html></html>")

    p = _provider(handler)
    for i in range(builtin.EMPTY_AFTER):
        p.search(f"query {i}", engines="startpage images")
    assert p.health()["startpage"].startswith("skipped for this run: no results")
    lines = notices.engine_notices(p.health())
    assert lines[0] == notices.NO_ENGINE or len(lines) == 1  # (every engine of this health list is out: the plain "no engine answered" sentence comes first)
    lines = lines[-1:]
    assert "Startpage" in lines[0] and "left out" in lines[0]


def test_a_site_query_with_no_results_does_not_count_against_an_engine():
    p = _provider(lambda r: httpx.Response(200, text="<html></html>"))
    for i in range(builtin.EMPTY_AFTER + 2):
        p.search(f"gun {i}", site="museum.example", engines="startpage images")
    assert p.health()["startpage"].startswith("ok")


def test_the_candrsenal_gallery_index_matches_a_gun_by_whole_name_words_and_never_by_a_year():
    sites = {"candrsenal.com": {"kind": "images", "credit": "C&Rsenal", "rows": [
        {"t": "1911 USA Handgun Colt 1911", "p": "https://candrsenal.com/arms-gallery/", "i": ["https://candrsenal.com/wp-content/uploads/2021/11/a.png"]},
        {"t": "1911 circa USA Shotgun Union Firearms 24", "p": "https://candrsenal.com/arms-gallery/", "i": ["https://candrsenal.com/wp-content/uploads/2021/11/b.png"]},
        {"t": "1915 UK Handgun Colt 1911 455", "p": "https://candrsenal.com/arms-gallery/", "i": ["https://candrsenal.com/wp-content/uploads/2021/11/c.png"]}]}}
    cands, used = site_index.run("Colt 1911", origin.lookup("Colt 1911"), sites=sites)
    assert used == ["candrsenal.com"] and {c.image_url[-5:] for c in cands} == {"a.png", "c.png"}
    assert all(c.credit == "C&Rsenal" and c.source == "index" for c in cands)
    only_year, _ = site_index.run("1911", None, sites=sites)  # a bare year matches nothing
    assert only_year == []


def test_the_shipped_candrsenal_index_is_the_gallery_and_every_row_is_a_poster_file(real_sources):
    rows = site_index.load()["candrsenal.com"]["rows"]
    assert len(rows) >= 100 and all(re.match(r"^\d{4}", r["t"]) and r["i"][0].endswith(".png") for r in rows)


def test_extra_sites_are_read_only_for_the_guns_they_are_about(monkeypatch):
    sites = (
        {"domain": "spas-12.com", "kind": "enthusiast", "direct": "https://www.spas-12.com/?s={q}", "only_for": ["spas"]},
        {"domain": "canikarms.com", "kind": "maker", "direct": "https://canikarms.com/?s={q}", "makers": ["canik"]},
        {"domain": "tr.example", "kind": "country", "direct": "https://tr.example/?s={q}", "countries": ["TR"]},
        {"domain": "off.example", "kind": "maker", "direct": "https://off.example/?s={q}", "verified": False},
    )
    monkeypatch.setattr(extra_sites, "load", lambda: sites)
    assert set(extra_sites.pages("SPAS-12", origin.lookup("SPAS-12"))) == {"spas-12.com"}
    tr = origin.Origin("Sarsilmaz SAR9", "western", "TR", "Sarsılmaz")
    assert set(extra_sites.pages("SAR9", tr)) == {"tr.example"}
    can = origin.Origin("TP9", "western", "TR", "Canik")
    assert list(extra_sites.pages("TP9", can)) == ["tr.example", "canikarms.com"]  # the country site first, then the maker
    assert extra_sites.pages("Glock 17", origin.lookup("Glock 17")) == {}


def test_every_extra_site_is_marked_added_without_review_and_has_a_reason(real_sources):
    for s in extra_sites.load():
        assert s.get("added_without_review") is True, s["domain"]
        assert s.get("note"), s["domain"]
        assert s["direct"].count("{q}") == 1 and s["direct"].startswith("https://"), s["domain"]


def test_the_extra_and_indexed_sites_join_the_hijack_check(real_sources):
    from wrf import seedcheck

    d = seedcheck.all_seed_domains(origin.load_regions())
    assert {"candrsenal.com", "pragueranger.cz", "spas-12.com", "tikka.fi"} <= set(d) and extra_sites.domains() and all(x in d for x in extra_sites.domains())


@pytest.mark.parametrize("gun,lang", [("Madsen LMG", "da"), ("Canik TP9", "tr"), ("Taurus PT92", "pt"), ("FEG PA-63", "hu"), ("Sako TRG", "fi"), ("IWI Tavor", "he")])
def test_a_gun_of_each_country_gets_a_local_view_query_that_names_the_weapon(gun, lang):
    from wrf import plan_view

    text = plan_view.text(gun)
    row = next(line for line in text.splitlines() if " view " in line and f" {lang} " in line)
    assert row.split()[-1] != "view"  # more than the English words
    assert "front view" not in row


def test_index_names_match_with_one_letter_words_and_model_prefixes_but_never_loosely():
    rows = [{"t": "1911 USA Handgun Colt 1911", "p": "x", "i": ["a"]}, {"t": "1893 Russia Rifle Mosin 1891 Dragoon Early Pattern 1", "p": "x", "i": ["b"]},
            {"t": "1909 Russia Rifle Mosin Nagant Dragoon 1891 09", "p": "x", "i": ["c"]}, {"t": "ak 47", "p": "y"}]
    assert [r["i"] for r in site_index.match(rows[:3], ["Colt M 1911"])] == [["a"]]  # "M" is dropped
    assert [r["i"] for r in site_index.match(rows[:3], ["Colt M1911"])] == [["a"]]  # "M1911" -> 1911
    assert site_index.match(rows[:3], ["M1 rifle", "M1", "1911", "M1 semiautomatic"]) == []  # a year, a short code or a type word alone says nothing
    assert [r["i"] for r in site_index.match(rows[:3], ["Mosin Nagant"])] == [["c"]]
    assert site_index.match(rows[3:], ["AK-47"])  # two short words that together name the gun are enough


# ---- moved, unchanged, from the former tests/test_hotfix_0206.py ------------------------------------------------------------


def test_the_czech_and_other_view_queries_say_what_is_seen():
    from wrf import regions

    assert regions.with_gun_word("PPŠ-41", "cs", "ppsh-41") == "PPŠ-41 samopal" and regions.with_gun_word("Glock 17", "cs", "Glock 17") == "Glock 17 zbraň"
    assert regions.with_gun_word("PPSz", "pl", "ppsh-41") == "PPSz pistolet maszynowy" and regions.with_gun_word("пистолет-пулемёт Шпагина", "ru", "ppsh-41") == "пистолет-пулемёт Шпагина"
    assert regions.with_gun_word("PPŠ-41", "xx", "ppsh-41") == "PPŠ-41"


# ---- moved, unchanged, from the former tests/test_hotfix_0211.py ------------------------------------------------------------


def test_the_whole_run_time_limit_is_20_minutes_and_45_for_the_deeper_search():
    from wrf import runctl

    assert runctl.budget_for(False) == 20 * 60 and runctl.budget_for(True) == 45 * 60


def test_the_sites_that_slowed_the_run_are_named_when_the_time_limit_is_hit():
    from wrf import funnel, runctl
    from wrf.report import RunReport

    ctl = runctl.RunControl(budget=5)
    ctl.waited = {"forum.guns.ru": 210.4, "fast.example": 3.0, "modernfirearms.net": 95.0}
    assert ctl.slowest() == [("forum.guns.ru", 210), ("modernfirearms.net", 95)]
    r = RunReport(gun="x", out_dir=Path("."))
    r.stopped_early, r.slow_sites = "time budget used up", ctl.slowest()
    assert "Sites that slowed the run: forum.guns.ru (210 s of waiting), modernfirearms.net (95 s of waiting)" in funnel.stopped_line(r)


# ---- moved, unchanged, from the former tests/test_hotfix_r18b.py ------------------------------------------------------------


def plan(typed):
    return plan_view.resolve(typed, sites=config.load_sites())


def test_kolibri_is_searched_as_pfannl_kolibri_never_as_erika():
    where, name, search, queries = plan("kolibri")
    assert search == "Pfannl Kolibri" and where.manufacturer == "Franz Pfannl"
    assert not any("erika" in q.text.casefold() for q in queries)
    assert queries[0].text == "Pfannl Kolibri"
    assert not any("erika" in n.casefold() for n in where.names)  # "Erika Kolibri" was an alias of the wrong pistol


def test_plan_only_for_uh_1_and_exps3_is_the_attachment():
    where, _, search, queries = plan("uh-1")
    assert where.source == "attachment" and where.attachment["n"][0] == "Vortex Razor AMG UH-1"
    assert search == "Vortex AMG UH-1" and queries[0].text == "Vortex AMG UH-1"
    assert all(q.text.startswith("Vortex AMG UH-1") for q in queries if q.kind in ("plain", "site", "detail"))
    where, _, search, queries = plan("exps3")
    assert where.attachment["n"][0] == "EOTech EXPS3" and search == "EOTech EXPS3" and queries[0].text == "EOTech EXPS3"
    assert plan("UH1")[0].attachment is not None  # with or without the hyphen


def test_europeana_and_hermann_historica_are_asked_the_search_name():
    asked = []

    def fetch(url):
        asked.append(url)
        return None

    sites = {"europeana.eu": "https://www.europeana.eu/en/search?query={q}", "hermann-historica.de": "https://www.hermann-historica.de/en/lotsearch?query={q}"}
    direct.run("HK G3", origin.lookup("g3"), fetch, blocklist.load(), sites=sites)
    assert asked and asked[0] == "https://www.europeana.eu/en/search?query=HK+G3"
    assert any(u.startswith("https://www.hermann-historica.de/") and "HK+G3" in u for u in asked)
    assert not any(u.endswith("query=g3") for u in asked)  # the bare typed text is never asked
    assert "MP 40" in direct.search_names("MP40", None)  # (the spaced form: the regex had control characters in it)


def test_the_g3_plan_has_the_two_user_site_queries_and_no_direct_ones(monkeypatch):
    # (the plan of a clean PC: the sites this PC's own runs have muted are not left out)
    monkeypatch.setattr(plan_view, "muted_sites", lambda: frozenset())
    sites = [q.site for q in plan("g3")[3] if q.kind == "site"]
    assert sites == ["smugmug.com", "rockislandauction.com"]


def test_two_runs_in_a_row_with_only_other_sites_results_mute_a_site_query():
    t0 = 1_000_000.0
    m = site_misses.record({}, {}, {"rockislandauction.com": 5}, t0)
    assert site_misses.muted(m, t0) == frozenset()  # one run is not enough
    m = site_misses.record(m, {"smugmug.com": 3}, {"rockislandauction.com": 4}, t0 + 10)
    assert site_misses.muted(m, t0 + 10) == frozenset({"rockislandauction.com"}) and "smugmug.com" not in m
    assert site_misses.record(m, {}, {}, t0 + 20) == m  # a query without any result says nothing
    assert site_misses.muted(m, t0 + 15 * 86400) == frozenset()  # tried again after 14 days
    assert site_misses.record(m, {"rockislandauction.com": 1}, {"rockislandauction.com": 9}, t0 + 30) == {}  # one result of its own starts again


def test_the_counters_are_saved_and_the_run_notes_them(tmp_path):
    path = tmp_path / "site_misses.json"
    queries = [Query("HK G3", site="rockislandauction.com", kind="site"), Query("HK G3", site="smugmug.com", kind="site")]
    for _ in range(2):
        site_misses.after_run(path, site_misses.load(path), queries, [[], [1, 2]], {"rockislandauction.com": 3})
    m = site_misses.load(path)
    assert site_misses.muted(m) == frozenset({"rockislandauction.com"})
    assert any("rockislandauction.com" in line for line in site_misses.note(m, {}))
    assert site_misses.note({}, {"europeana.eu": "x"}) == ["sites read on their own search pages instead of an engine site: query: ['europeana.eu']"]
    assert site_misses.load(tmp_path / "nothing.json") == {} and site_misses.after_run(None, {}, [], [], {}) is None


# ---- moved, unchanged, from the former tests/test_hotfix_r18c.py ------------------------------------------------------------


KEYS = rivals.naming_keys("Walther P99")


def cand_hr18c(title, page, image="https://cdn.example.net/a.jpg"):
    return Candidate(image_url=image, page_url=page, domain=image.split("/")[2], width=None, height=None, source="t", title=title)


class Fake:
    def __init__(self, results):
        self.results = results

    def search(self, query, site=None, **kw):
        return list(self.results)


def run(results, site="rockislandauction.com", kind="site", names=KEYS):
    other, unnamed = [], []
    out = gather.gather(Fake(results), [Query("Walther P99", site=site, kind=kind)], names=names,
                        on_other_site=lambda c, q: other.append(c), on_unnamed=lambda c, q: unnamed.append(c))
    return out[0], other, unnamed


def c(title):
    return cand_hr18c(title, "https://shop.example/item")


def test_an_off_site_page_that_names_the_gun_is_kept_and_one_that_does_not_is_dropped():
    review = cand_hr18c("Walther P99 review - forum", "https://www.gunforum.example/threads/p99-review.5/", "https://img.example/p99.jpg")
    mars = cand_hr18c("CETME Mars rifle", "https://www.falfiles.com/threads/cetme.123/", "https://cdn.rockislandauction.com/images/cetme.jpg")  # the real case
    czerny = cand_hr18c("Vincenz Czerny, surgeon", "https://en.wikipedia.example/wiki/Vincenz_Czerny", "https://img.example/czerny.jpg")
    kept, other, unnamed = run([review, mars, czerny])
    assert kept == [review] and other == [mars, czerny] and unnamed == []
    assert run([review, review])[0] == [review]  # the same picture twice: once


def test_an_on_site_lot_that_does_not_name_the_gun_is_dropped_too():
    lightning = cand_hr18c("Colt Lightning Small Frame Slide Action Rifle", "https://www.rockislandauction.com/detail/4711", "https://cdn.rockislandauction.com/l.jpg")
    lot = cand_hr18c("Walther P99 9mm semi-auto pistol", "https://www.rockislandauction.com/detail/4712", "https://cdn.rockislandauction.com/p99.jpg")
    kept, other, unnamed = run([lightning, lot])
    assert kept == [lot] and unnamed == [lightning] and other == []


def test_the_page_address_can_name_the_gun_when_the_title_is_empty():
    page = cand_hr18c("", "https://www.rockislandauction.com/walther-p99-pistol/123")
    assert run([page])[0] == [page]


def test_without_names_the_old_rule_holds_and_other_kinds_are_not_judged_by_name():
    lightning = cand_hr18c("Colt Lightning", "https://www.rockislandauction.com/detail/1", "https://cdn.example.net/1.jpg")
    off = cand_hr18c("Walther P99", "https://elsewhere.example/p99", "https://cdn.example.net/2.jpg")
    kept, other, _ = run([lightning, off], names=None)
    assert kept == [lightning] and other == [off]
    vk = cand_hr18c("", "https://vk.com/photo-1_2", "https://sun9-1.userapi.com/x.jpg")
    assert run([vk], site="vk.com", kind="vk")[0] == [vk]  # a VK query is not judged by a title (the pictures have none)


def test_the_mute_counter_counts_only_dropped_results():
    review = cand_hr18c("Walther P99 review", "https://elsewhere.example/p99", "https://img.example/p99.jpg")
    mars = cand_hr18c("CETME Mars", "https://www.falfiles.com/t/1", "https://img.example/mars.jpg")
    q = Query("Walther P99", site="rockislandauction.com", kind="site")
    kept, other, unnamed = run([review, mars])
    m = site_misses.record({}, {"rockislandauction.com": len(kept)}, {"rockislandauction.com": len(other) + len(unnamed)}, 1.0)
    assert m == {}  # a useful result (even from another site) means the query is not a miss
    kept, other, unnamed = run([mars])
    m = site_misses.record({}, {"rockislandauction.com": len(kept)}, {"rockislandauction.com": len(other) + len(unnamed)}, 1.0)
    assert m["rockislandauction.com"]["n"] == 1 and q.site == "rockislandauction.com"


# ---- moved, unchanged, from the former tests/test_r7b.py ------------------------------------------------------------


def rec_r7b(title="", domain="site.example", page="https://site.example/p", image="https://img.example/a.jpg", source="t", **scores):
    r = ImageRecord(Candidate(image, page, domain, None, None, source, title=title), width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def test_one_site_cannot_fill_more_than_its_share_of_the_board():
    recs = [rec_r7b(f"a{i}", domain="icollector.com", image=f"https://i/{i}.jpg", right_gun=0.5 + i / 1000) for i in range(40)] + [rec_r7b("other", domain="other.example")]
    surplus = gather.cap_per_domain(recs, 60)  # 30 % of 60 = 18
    assert len(surplus) == 22 and sum(1 for r in recs if r.scores.site_surplus) == 22 and not recs[-1].scores.site_surplus
    assert all(r.scores.right_gun < 0.522 for r in surplus)  # the best-scored 18 of the site stay in front
    assert len(gather.cap_per_domain(recs, 300)) == 0 and len(gather.cap_per_domain(recs[:10], 60)) == 0  # a big board / a small site: nothing
    assert len(gather.cap_per_domain(recs, 0)) == 0  # Max: 100 per site


def test_thumbnails_manual_pages_and_the_archive_are_not_counted_per_site():
    thumbs = [rec_r7b(f"t{i}", domain="youtube.com", image=f"https://i.ytimg.com/{i}.jpg") for i in range(40)]
    pages = [rec_r7b(f"p{i}", domain="s.example", source="pdf-diagram", image=f"https://s/{i}.png") for i in range(40)]
    assert gather.cap_per_domain(thumbs + pages, 60) == []
