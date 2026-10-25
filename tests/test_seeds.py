"""Batch 4 picks: the new seeds (Hermann Historica, Bonhams, Europeana, Cody, Czerny's, mosin-nagant.net, LugerForum), Europeana's per-item licence."""

import pytest

from wrf import blocklist, config, expand, museum_pages, museums, origin, regions
from wrf.models import Candidate

EU_PAGE = '''<html><head><title>Karabiner 98k | Europeana</title></head><body>
<div class="wrapper"><div data-qa="provider name"><a href="http://creativecommons.org/licenses/by-nc/4.0/" rel="noopener" class="rights-statement-button">CC BY-NC</a></div>
<ul aria-labelledby="edmRights-label"><li data-qa="literal value"> http://creativecommons.org/licenses/by-nc/4.0/ </li></ul>
<a href="https://proxy.europeana.eu/media/1231/item_27001/104c61f22b?recordApiUrl=https%3A%2F%2Fapi.europeana.eu%2Frecord" download>Download JPEG (221.23 kB)</a>
<img src="https://api.europeana.eu/thumbnail/v3/400/0d961b33f7"></div></body></html>'''
EU_URL = "https://www.europeana.eu/en/item/1231/https___www_searchculture_gr_item_27001"
NEW = ("hermann-historica.com", "bonhams.com", "europeana.eu", "centerofthewest.org", "czernys.com", "forum.lugerforum.com")


def _seed(domain):
    return next(g for g in origin.load_regions()["global_seeds"] if g["domain"] == domain)


def test_europeana_item_page_gives_the_download_link_and_the_items_own_licence():
    media, licence = museum_pages.read(EU_URL, EU_PAGE)
    assert media == ["https://proxy.europeana.eu/media/1231/item_27001/104c61f22b?recordApiUrl=https%3A%2F%2Fapi.europeana.eu%2Frecord"]
    assert licence == "CC BY-NC 4.0"
    assert museum_pages.read("https://example.com/item/1", EU_PAGE) == ([], "")  # only Europeana item pages
    assert museum_pages.read("https://www.europeana.eu/en/search?query=x", EU_PAGE) == ([], "")  # a search page is not an item


@pytest.mark.parametrize("url,text", [
    ("http://creativecommons.org/publicdomain/mark/1.0/", "Public Domain Mark 1.0"), ("https://creativecommons.org/publicdomain/zero/1.0/", "CC0 1.0"),
    ("http://creativecommons.org/licenses/by/4.0/", "CC BY 4.0"), ("http://creativecommons.org/licenses/by-nc-sa/3.0/", "CC BY-NC-SA 3.0"),
    ("http://rightsstatements.org/vocab/InC/1.0/", "In Copyright (no open licence)"), ("http://rightsstatements.org/vocab/CNE/1.0/", "Copyright not evaluated"),
    ("http://example.com/x", ""),
])
def test_rights_addresses_become_readable_licences(url, text):
    assert museum_pages.licence_text(url) == text


def test_expansion_of_an_item_page_records_the_licence_and_sources_csv_says_it():
    page = Candidate("https://api.europeana.eu/thumbnail/v3/400/0d96", EU_URL, "europeana.eu", None, None, "builtin:yandex", title="Karabiner 98k")
    read, found = expand.collect([page], lambda url: EU_PAGE, blocklist.load(), workers=1)
    assert read == 1 and found[0].image_url.startswith("https://proxy.europeana.eu/media/") and all(c.licence == "CC BY-NC 4.0" for c in found)
    licence, credit = museums.attribution(found[0])
    assert licence == "CC BY-NC 4.0" and EU_URL in credit
    assert not museums.is_open(found[0]) or licence.startswith("CC")  # (BY-NC counts as a Creative Commons licence)
    pd = Candidate("https://x/y.jpg", EU_URL, "europeana.eu", None, None, "expand", licence="Public Domain Mark 1.0")
    assert museums.is_open(pd)
    closed = Candidate("https://x/y.jpg", EU_URL, "europeana.eu", None, None, "expand", licence="In Copyright (no open licence)")
    assert not museums.is_open(closed)
    plain = Candidate("https://x/y.jpg", "https://www.europeana.eu/en/item/1/a", "europeana.eu", None, None, "builtin:yandex")
    assert museums.attribution(plain)[0].startswith("set per item")  # no page read yet: the site-wide text says so


def test_every_new_seed_has_a_licence_text_a_historical_flag_and_an_address_that_is_not_blocked():
    for domain in NEW:
        g = _seed(domain)
        assert g["verified"] and g["historical"] and g["note"], domain
        cand = Candidate(f"https://{domain}/a.jpg", f"https://{domain}/p", domain, None, None, "t")
        assert museums.attribution(cand)[0], domain  # sources.csv gets a licence text
        assert blocklist.check(cand) is None, domain


def test_antique_arms_auctions_are_searched_only_for_old_guns_and_model_forums_only_for_their_model():
    regs, sites = origin.load_regions(), config.load_sites()

    def seeds(gun, budget):
        return [q.site for q in regions.plan(gun, origin.lookup(gun), sites, budget, regs) if q.kind == "seed" and not q.region]

    only_old = {"bonhams.com", "czernys.com"}  # engine keyword sources only (their search pages are built by script); Hermann Historica has a page of its own
    for modern in ("Glock 17", "AR-15", "CZ 75"):
        got = seeds(modern, 40)
        assert not (only_old & set(got)) and "forum.lugerforum.com" not in got and "hermann-historica.com" not in got, modern
    for old in ("Kar98k", "M1 Garand", "Lee-Enfield", "Luger P08"):
        assert not (only_old & set(seeds(old, 12))), old  # at 12 queries they cost none
        assert only_old <= set(seeds(old, 24)), old  # from a deep search both are asked, as engine keyword queries
        assert "hermann-historica.com" not in seeds(old, 40)
        assert len(seeds(old, 24)) == len(set(seeds(old, 24)))  # no seed twice
    assert seeds("Luger P08", 24)[0] == "forum.lugerforum.com" and seeds("Luger P08", 24).count("forum.lugerforum.com") == 1 and "forum.lugerforum.com" not in seeds("Luger P08", 12)  # no search page (login): engine keyword query, deep searches only


def test_every_seed_with_a_search_page_of_its_own_is_read_there_and_never_asked_of_an_engine():
    regs = origin.load_regions()

    def direct(gun):
        o = origin.lookup(gun)
        return regions.direct_seeds(gun, o, regs, regions.is_old(o))

    old = {"europeana.eu", "centerofthewest.org", "hermann-historica.com"}
    for gun in ("Kar98k", "Mosin-Nagant", "Luger P08", "MP40"):
        assert set(direct(gun)) == old, gun
    assert list(direct("Kar98k"))[-1] == "centerofthewest.org" and regions.direct_limits(regs) == {"centerofthewest.org": 2}  # Cody: last, two item pages
    assert direct("Glock 17") == {} and direct("CZ 75") == {} and direct("Stgw 57") == {}  # a modern gun reads no extra search pages
    for url in direct("Kar98k").values():
        assert url.startswith("https://") and "{q}" in url
    assert "mosin-nagant.net" not in {g["domain"] for g in regs["global_seeds"]}  # the domain now serves fashion spam: not wired
    engine = {q.site for q in regions.plan("Kar98k", origin.lookup("Kar98k"), config.load_sites(), 40, regs) if q.site}
    assert not (set(direct("Kar98k")) & engine)  # no engine query for them: the engines return none of their pictures
    assert "forum.lugerforum.com" in {q.site for q in regions.plan("Luger P08", origin.lookup("Luger P08"), config.load_sites(), 40, regs)}  # no search page (login): engine keyword query


def test_the_direct_stage_follows_item_links_and_keeps_the_europeana_licence_per_item():
    from urllib.parse import urlparse

    from wrf import direct

    search = f'<html><body><a href="{EU_URL}">Karabiner 98k, rifle</a><a href="/en/item/9/other">A teapot</a></body></html>'
    pages = {"https://www.europeana.eu/en/search?query=Kar98k": search, EU_URL: EU_PAGE}
    fetched = []

    def fetch(url):
        fetched.append(url)
        return pages.get(url)

    cands, used = direct.run("Kar98k", origin.lookup("Kar98k"), fetch, blocklist.load(),
                             sites={"europeana.eu": "https://www.europeana.eu/en/search?query={q}"})
    assert used == ["europeana.eu"] and fetched == ["https://www.europeana.eu/en/search?query=Kar98k", EU_URL]  # the teapot is not followed
    assert cands[0].image_url.startswith("https://proxy.europeana.eu/media/") and all(c.source == "direct" and c.licence == "CC BY-NC 4.0" for c in cands)
    assert urlparse(cands[0].page_url).hostname == "www.europeana.eu"


def test_the_seed_picker_rules_directly():
    regs = origin.load_regions()["global_seeds"]
    luger = origin.lookup("Luger P08")
    assert regions.seed_applies(_seed("forum.lugerforum.com"), "Luger P08", luger, True)
    assert not regions.seed_applies(_seed("forum.lugerforum.com"), "Glock 17", origin.lookup("Glock 17"), False)
    assert not regions.seed_applies(_seed("bonhams.com"), "Glock 17", origin.lookup("Glock 17"), False)
    assert regions.seed_applies(_seed("bonhams.com"), "Luger P08", luger, True)
    assert regions.seed_applies(_seed("centerofthewest.org"), "Glock 17", origin.lookup("Glock 17"), False)  # Cody: any gun
    picks = regions.global_picks("Luger P08", luger, regs, True, 4, historical=True)
    assert picks[0]["domain"] == "forum.lugerforum.com" and len({g["domain"] for g in picks}) == len(picks) >= 2
    shallow = regions.global_picks("Luger P08", luger, regs, True, 4, historical=True, deep=False)
    assert "forum.lugerforum.com" not in {g["domain"] for g in shallow}  # an engine-only seed waits for a deep search
    assert not {"europeana.eu", "centerofthewest.org", "hermann-historica.com"} & {g["domain"] for g in picks}  # seeds with a search page of their own are not asked of an engine


def test_item_links_skip_the_search_page_in_another_language_the_front_page_paging_and_encode_spaces():
    from wrf import direct

    base = "https://www.bonhams.com/search?query=Luger"
    html = ('<a href="/fr/search/?query=Luger">Luger</a><a href="/">Luger home</a><a href="/page/2/?s=Luger">Luger next</a>'
            '<a href="/auction/1/lot/2/luger-pistol/">A Luger pistol</a><a href="/en/lotsearch/index/category/1?query=Mauser 98k">Mauser 98k</a>')
    got = direct.item_links(html, base, ["Luger", "Mauser 98k"])
    assert got == ["https://www.bonhams.com/auction/1/lot/2/luger-pistol/", "https://www.bonhams.com/en/lotsearch/index/category/1?query=Mauser%2098k"]
    assert direct.search_names("MP40", origin.lookup("MP40"))[0] == "MP40"
