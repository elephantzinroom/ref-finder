"""R18a: every query of a plan uses the gun's full name ("HK G3"), the home language gets its minimum, and a site: query keeps only results of that site."""

import pytest

from wrf import config, funnel, gather, origin, plan_view, rivals, search_name
from wrf.models import Candidate
from wrf.regions import Query
from wrf.report import RunReport

GUNS = ["g3", "spas-12", "mp5", "mosin", "kolibri", "k2", "uh-1", "fn fal", "glock 17", "ak-74"]


def plan(typed: str, board_size: int | None = None):
    return plan_view.resolve(typed, sites=config.load_sites(), board_size=board_size)


@pytest.mark.parametrize("typed", GUNS)
def test_the_typed_text_is_not_sent_on_its_own_when_a_full_name_exists(typed):
    where, name, search, queries = plan(typed)
    assert queries and queries[0].kind == "plain"
    if search.casefold() == typed.casefold():
        return  # nothing better is known: the typed text stays
    low = [q.text.casefold() for q in queries]
    assert typed.casefold() not in low
    for text in (t for t in low if t.isascii()):  # (a local name in the region's own script may contain the model) no query starts with the bare typed text ("g3 range report") unless the full name starts with it too ("mosin nagant ...")
        assert not text.startswith(typed.casefold() + " ") or text.startswith(search.casefold())
    assert all(q.text.casefold().startswith(search.casefold()) for q in queries if q.kind in ("plain", "site", "view", "detail") and not q.region)


def test_the_names_the_planner_finds():
    assert plan("g3")[2] == "HK G3" and plan("mp5")[2] == "HK MP5"
    assert plan("spas-12")[2] == "Franchi SPAS-12" and plan("k2")[2] == "Daewoo K2"
    assert plan("mosin")[2] == "Mosin-Nagant M91/30"  # (0.20.6: the exception list)
    assert plan("m7")[2] == "SIG Sauer M7" and plan("m60")[2] == "General Dynamics M60" and plan("pl-15")[2] == "Lebedev PL-15"  # maker + model, always
    assert plan("glock 17")[2] == "glock 17" and plan("fn fal")[2] == "fn fal"  # the maker is in the typed text already
    assert plan("uh-1")[2] == "Vortex AMG UH-1"  # R18b: the code of an attachment finds it
    assert search_name.for_origin("acog", origin.lookup("acog")) == "Trijicon ACOG"  # an attachment: its full name
    assert search_name.for_origin("Glock 17L", origin.lookup("Glock 17L")) == "Glock 17L"  # a name that only ends alike is another model


def test_the_old_bare_queries_are_gone():
    texts = [q.text for q in plan("g3")[3]]
    assert "g3 range report" not in texts and not any(t.lower().startswith("g3 ") for t in texts)
    assert plan("g3")[3][0].text == "HK G3"
    assert any(t.startswith("HK G3 ") for t in texts)


def test_a_spas_12_is_searched_in_italian_and_hk_guns_in_german():
    italian = [q for q in plan("spas-12")[3] if q.language == "it"]
    assert len(italian) >= 3 and {"view", "seed", "magazine"} <= {q.kind for q in italian}  # the name (a seed page query), a view query, a detail-type query (the magazine one)
    assert any("vista" in q.text for q in italian) and all(q.text.startswith("Franchi SPAS-12") for q in italian)
    for typed in ("g3", "mp5"):
        german = [q for q in plan(typed)[3] if q.language == "de"]
        assert len(german) >= 3 and all(q.text.startswith("HK ") for q in german)


def test_the_home_minimum_does_not_grow_the_plan():
    for typed in ("spas-12", "g3", "fn fal", "ak-74"):
        assert len(plan(typed)[3]) <= config.MAX_QUERIES
        assert len(plan(typed, board_size=300)[3]) <= 36


def test_plan_only_text_lists_the_search_name_and_numbered_queries():
    text = plan_view.text("g3")
    assert "search name: 'HK G3'" in text and "  1. plain" in text and "HK G3 Waffe Ansicht von vorne" in text  # (0.20.6: a local view query says WHAT is seen)


# ---- site queries keep only results whose PAGE is on the site --------------------------------------------------------

def cand(page, image, title=""):
    return Candidate(image_url=image, page_url=page, domain=(image.split("/")[2]), width=None, height=None, source="t", title=title)


class Fake:
    def __init__(self, results):
        self.results = results

    def search(self, query, site=None, **kw):
        return list(self.results)


def run_site(results, site="rockislandauction.com"):
    dropped = []
    out = gather.gather(Fake(results), [Query("Franchi SPAS-12", site=site, kind="site")], on_other_site=lambda c, q: dropped.append(c))
    return out[0], dropped


def test_a_forum_thread_that_embeds_the_auctions_picture_is_not_the_auction():
    thread = cand("https://www.falfiles.com/threads/cetme-rifle.123/", "https://cdn.rockislandauction.com/images/cetme.jpg", "CETME rifle")  # the real case
    lot = cand("https://www.rockislandauction.com/detail/1234", "https://cdn.rockislandauction.com/images/spas.jpg")
    sub = cand("https://lots.rockislandauction.com/lot/9", "https://cdn.rockislandauction.com/images/spas2.jpg")
    kept, dropped = run_site([thread, lot, sub])
    assert [c.image_url for c in kept] == [lot.image_url, sub.image_url] and dropped == [thread]


def test_the_domain_must_be_the_site_not_just_end_like_it():
    fake = cand("https://notrockislandauction.com/x", "https://notrockislandauction.com/x.jpg")
    assert run_site([fake])[1] == [fake]
    assert gather.on_site("https://rockislandauction.com/a", "rockislandauction.com") and gather.on_site(None, "rockislandauction.com")
    assert not gather.on_site("https://example.org/rockislandauction.com", "rockislandauction.com")


def test_queries_without_a_site_are_not_filtered():
    out = gather.gather(Fake([cand("https://anywhere.example/p", "https://img.example/a.jpg")]), [Query("HK G3")])
    assert len(out[0]) == 1


def test_the_funnel_shows_the_dropped_results():
    r = RunReport(gun="x", out_dir=None)
    r.found, r.site_other = 20, 3
    steps = funnel.build(r)
    assert steps[1].label == "site query: other site, gun not named" and steps[1].dropped == 3 and steps[1].left == 17


# ---- names are matched as whole words ---------------------------------------------------------------------------------

def test_hk_g3_matches_g3_variants_but_not_other_things():
    keys = {origin.normalise("HK G3")}
    assert rivals.names_ours("HK G3A3 rifle", keys) and rivals.names_ours("Heckler & Koch HK G3 SG1", keys)
    for text in ("HK G36 rifle", "HK G39", "Noveske Gen 3 receiver", "G3 Firearms shotgun", "Crye G3 jacket"):
        assert not rivals.names_ours(text, keys), text


def test_the_search_name_is_one_of_the_names_a_picture_can_name():
    keys = rivals.naming_keys("g3")
    assert "hk g 3" in keys and rivals.names_ours("HK G3A3 with bipod", keys)
