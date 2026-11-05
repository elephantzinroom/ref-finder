"""Batches 16 / 17 (0.21.0): pacing hardening (R25), skipping empty engines (R24), the name indexes and extra sites (R22, R23, R26), the 0.20.6 leftovers."""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

import httpx
import pytest

from wrf import blocklist, config, cooldown, download, extra_sites, guard, listings, notices, origin, rivals, runctl, site_index
from wrf.models import Candidate
from wrf.providers import builtin

ROOT = Path(__file__).resolve().parents[1]


def cand(title="", page="https://x.example/p", image="https://x.example/a.jpg", domain="x.example"):
    return Candidate(image, page, domain, None, None, "t", title=title)


# ---- R25: a site that says "slow down" twice is left alone for 24 hours ---------------------------------------------------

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


def test_a_host_remembered_from_a_run_before_is_not_downloaded_from():
    cooldown.remember("cooled.example")
    assert "cooled.example" in download.DomainThrottle(1.0).dead
    assert "cooled.example" not in download.DomainThrottle(0).dead  # (delays switched off: developer test runs)


def test_a_download_answered_503_twice_gives_the_host_up(tmp_path, monkeypatch):
    calls = []

    async def fake_http(client, url, cache_dir, max_bytes, floor=None):
        calls.append(url)
        raise httpx.HTTPStatusError("slow", request=httpx.Request("GET", url), response=httpx.Response(503, headers={"retry-after": "1"}))

    async def no_sleep(self, seconds, why=""):
        return True

    monkeypatch.setattr(download, "_fetch_http", fake_http)
    monkeypatch.setattr(runctl.RunControl, "asleep", no_sleep, raising=False)
    throttle = download.DomainThrottle(1.0)
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(download._get_polite(None, "https://slow.example/p.jpg", tmp_path, 1000, throttle))
    assert len(calls) == 2 and "slow.example" in throttle.dead and "slow.example" in cooldown.active()


def test_the_user_agent_contact_is_one_constant_and_the_developer_tools_use_it():
    assert config.CONTACT_URL in config.USER_AGENT
    assert config.USER_AGENT.startswith("WeaponReferenceFinder/")
    for tool in ROOT.joinpath("tools").glob("*.py"):
        assert "example.invalid" not in tool.read_text(encoding="utf-8") or tool.name == "_ua.py", tool.name  # (the address lives in config.py only)
    src = "".join(p.read_text(encoding="utf-8") for p in ROOT.joinpath("src", "wrf").glob("*.py"))
    assert src.count("example.invalid") == 4  # the project address and the update file, download page and changelog next to it (VERSION_URL, DOWNLOAD_URL, CHANGELOG_URL)


def test_the_pacing_values_cannot_be_set_by_the_user():
    from wrf import settings
    from wrf.__main__ import build_parser

    flags = " ".join(a.option_strings[0] for a in build_parser()._actions if a.option_strings)
    fields = " ".join(settings.DEFAULTS) if hasattr(settings, "DEFAULTS") else " ".join(vars(settings.Settings()))
    for word in ("delay", "pace", "pacing", "crawl", "rate", "concurren", "parallel", "timeout", "retry", "throttle"):
        assert word not in flags.lower(), (word, flags)
        assert word not in fields.lower(), (word, fields)
    prefs = ROOT.joinpath("src", "wrf", "ui_prefs.py").read_text(encoding="utf-8").lower()
    for name in ("domain_delay", "query_delay", "crawl", "dead_after", "cdn_delay", "per_host", "pacing"):
        assert name not in prefs, name


# ---- R24: an engine that returns nothing is left out -------------------------------------------------------------------------

def _provider(handler):
    return builtin.BuiltinProvider(transport=httpx.MockTransport(handler), delay=0, max_pages=1, engines=("startpage", "bing"))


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


# ---- R22 / R23: the offline name indexes and the extra sites ---------------------------------------------------------------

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


def test_a_pages_index_reads_the_page_of_the_gun(monkeypatch):
    sites = {"pragueranger.cz": {"kind": "pages", "credit": "Prague Ranger", "rows": [{"t": "ak 47", "p": "https://www.pragueranger.cz/guns/ak-47/"}, {"t": "glock 17", "p": "https://www.pragueranger.cz/guns/glock-17/"}]}}
    read = []

    def fetch(url):
        read.append(url)
        return '<html><head><title>AK-47</title><meta property="og:image" content="https://www.pragueranger.cz/img/ak-47-1600.jpg"></head><body></body></html>'

    cands, used = site_index.run("AK-47", origin.lookup("AK-47"), fetch, sites=sites)
    assert read == ["https://www.pragueranger.cz/guns/ak-47/"] and used == ["pragueranger.cz"] and cands and cands[0].credit == "Prague Ranger"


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


# ---- 0.20.6 leftovers: listing pages, marketplaces, other guns in file names ---------------------------------------------------

def test_a_category_page_that_names_no_gun_is_dropped_and_a_product_page_is_not():
    cs = [cand("ММГ оружие Детское", "https://pifpafgun.ru/catalog/mmg-oruzhie/"),
          cand("ППШ-41 ММГ", "https://pifpafgun.ru/catalog/mmg-oruzhie/ppsh-41/"),
          cand("Модель", "https://s.example/catalog/item/12/", "https://x.example/ppsh-41-front.jpg"),
          cand("PPSh-41 on a stand", "https://s.example/shop"),
          cand("Weapons", "https://s.example/category/pistols/")]
    kept, n = listings.drop_listing_pages(cs, "ppsh-41")
    assert n == 2 and [c.page_url for c in kept] == ["https://pifpafgun.ru/catalog/mmg-oruzhie/ppsh-41/", "https://s.example/catalog/item/12/", "https://s.example/shop"]
    assert listings.drop_listing_pages(cs, "gun") == (cs, 0)


def test_a_model_or_toy_word_in_a_marketplace_title_is_a_toy():
    def ozon(t):
        return cand(t, "https://www.ozon.kz/product/x-1/", "https://cdn1.ozone.ru/a.jpg", "ozon.kz")

    assert blocklist.check(ozon("Модель автомата ППШ 41")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(ozon("ППШ в пакете")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(ozon("Охолощенный ППШ-41 СХП")) is None
    assert blocklist.check(cand("Модель ППШ 41 музей", "https://museum.example/ppsh", domain="museum.example")) is None  # only the big shops


def test_a_gun_glued_into_a_file_name_and_other_submachine_guns_are_rivals_of_the_ppsh():
    assert rivals.names_other_gun("PraugePPS-43-rs", "ppsh-41", glued=True) == "pps 43"
    for text in ("Sten Mk II museum", "Thompson submachine gun", "PPS-50 drum", "STEN gun"):
        assert rivals.names_other_gun(text, "ppsh-41"), text
    assert rivals.names_other_gun("PPSh-41 drum magazine", "ppsh-41") is None
    c = cand("PPSh-41: the gun that saved Mother Russia", "https://www.recoilweb.com/ppsh-41.html", "https://www.recoilweb.com/uploads/PraugePPS-43-rs.jpg", "recoilweb.com")
    kept, n = rivals.drop_other_gun([c], "ppsh-41")
    assert n == 1 and kept == []  # the page names ours, the picture's own file name names the PPS-43


# ---- R26: the countries ---------------------------------------------------------------------------------------------------------

def test_every_new_region_has_its_languages_words_and_countries():
    import tomllib

    data = tomllib.loads((ROOT / "src" / "wrf" / "data" / "regions.toml").read_text(encoding="utf-8"))
    for name in ("scand", "dk", "nl", "za", "au", "ca", "in", "ph", "sea", "ar"):
        assert name in data["regions"] and name in data["country_region"], name
    for lang in ("nl", "no", "da", "af", "id", "ar", "tr", "hu", "ro", "sv", "fi", "pt"):
        assert lang in data["view_terms"], lang
    for lang in ("nl", "no", "da", "af", "id", "ar"):
        assert lang in data["forum_terms"] and lang in data["disassembly_terms"] and lang in data["blocked"]["allow"], lang
    assert "US" in data["country_region"]["us"] and "AU" not in data["country_region"]["us"] and "ZA" not in data["country_region"]["us"]  # they have regions of their own now


@pytest.mark.parametrize("gun,lang", [("Madsen LMG", "da"), ("Canik TP9", "tr"), ("Taurus PT92", "pt"), ("FEG PA-63", "hu"), ("Sako TRG", "fi"), ("IWI Tavor", "he")])
def test_a_gun_of_each_country_gets_a_local_view_query_that_names_the_weapon(gun, lang):
    from wrf import plan_view

    text = plan_view.text(gun)
    row = next(line for line in text.splitlines() if " view " in line and f" {lang} " in line)
    assert row.split()[-1] != "view"  # more than the English words
    assert "front view" not in row


def test_the_insas_search_name_is_the_gun_not_a_catalogue_number():
    assert origin.lookup("INSAS").search == "INSAS rifle"


def test_rock_island_armory_is_not_rock_island_auction():
    keys = rivals.naming_keys("Rock Island Armory M1911")
    assert not rivals.names_ours("Rock Island Auction lot 12 Colt Python", keys)
    assert not rivals.names_ours("https://api.rockislandauction.com/detail/1/2", keys)
    assert rivals.names_ours("Rock Island Armory M1911 A1 review", keys)


def test_index_names_match_with_one_letter_words_and_model_prefixes_but_never_loosely():
    rows = [{"t": "1911 USA Handgun Colt 1911", "p": "x", "i": ["a"]}, {"t": "1893 Russia Rifle Mosin 1891 Dragoon Early Pattern 1", "p": "x", "i": ["b"]},
            {"t": "1909 Russia Rifle Mosin Nagant Dragoon 1891 09", "p": "x", "i": ["c"]}, {"t": "ak 47", "p": "y"}]
    assert [r["i"] for r in site_index.match(rows[:3], ["Colt M 1911"])] == [["a"]]  # "M" is dropped
    assert [r["i"] for r in site_index.match(rows[:3], ["Colt M1911"])] == [["a"]]  # "M1911" -> 1911
    assert site_index.match(rows[:3], ["M1 rifle", "M1", "1911", "M1 semiautomatic"]) == []  # a year, a short code or a type word alone says nothing
    assert [r["i"] for r in site_index.match(rows[:3], ["Mosin Nagant"])] == [["c"]]
    assert site_index.match(rows[3:], ["AK-47"])  # two short words that together name the gun are enough


def test_a_gallery_poster_candidate_is_marked_and_has_no_collage_exemption_any_more():
    from wrf import gun_type, layout
    from wrf.models import ImageRecord

    sites = {"candrsenal.com": {"kind": "images", "poster": True, "credit": "C&Rsenal", "rows": [{"t": "1911 USA Handgun Colt 1911", "p": "https://candrsenal.com/arms-gallery/", "i": ["https://candrsenal.com/a.png"]}]}}
    cands, _ = site_index.run("Colt 1911", origin.lookup("Colt 1911"), sites=sites)
    poster = ImageRecord(cands[0])
    poster.scores.collage = 0.95
    plain = ImageRecord(Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "page"))
    plain.scores.collage = 0.95
    assert cands[0].source == "poster" and layout.is_collage(poster) and layout.is_collage(plain)  # (0.21.1: the poster is cut into its views first, poster.py; what is left is judged like any picture)
