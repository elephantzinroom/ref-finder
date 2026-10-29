"""Regional planner (T14): bloc + budget -> queries. Pure and offline."""

import pytest

from wrf import config, regions
from wrf.config import Site, SiteList
from wrf.origin import Origin, load_regions

REGIONS = {k: v for k, v in load_regions().items() if k != "view_terms"}  # the view queries (test_views.py) are tested on their own; these tests count the other queries
NO_SITES = SiteList()
TWO_HIGH = SiteList(sites=[Site("smugmug.com", "high"), Site("rockislandauction.com", "high")])


def origin(bloc, **labels):
    return Origin("gun", bloc, labels=labels)


def keys(queries):
    return [(q.text, q.site, q.engines, q.language) for q in queries]


# ---- allocation -------------------------------------------------------------------------

def test_allocate_sums_exactly_and_follows_shares():
    shares = [("ru", 0.45), ("cz", 0.20), ("pl", 0.10), ("dach", 0.10), ("us", 0.15)]
    for total in (0, 1, 5, 6, 7, 12, 25):
        got = regions.allocate(total, shares)
        assert sum(got.values()) == total and all(v >= 0 for v in got.values())
    big = regions.allocate(100, shares)
    assert big == {"ru": 45, "cz": 20, "pl": 10, "dach": 10, "us": 15}


def test_allocate_largest_remainder_and_ties_keep_routing_order():
    got = regions.allocate(2, [("a", 1), ("b", 1), ("c", 1)])
    assert got == {"a": 1, "b": 1, "c": 0}  # equal remainders: earlier region first
    assert regions.allocate(5, []) == {}
    assert regions.allocate(-3, [("a", 1)]) == {"a": 0}


# ---- planning ---------------------------------------------------------------------------

def test_plan_starts_plain_then_sites_then_details():
    q = regions.plan("Walther PPK", origin("western"), TWO_HIGH, 12, REGIONS)  # (a gun with no typical attachment: no attachment query takes a slot, D4)
    assert q[0] == regions.Query("Walther PPK", kind="plain")
    assert [(x.kind, x.site) for x in q[1:3]] == [("site", "smugmug.com"), ("site", "rockislandauction.com")]
    assert [x.kind for x in q[3:7]] == ["magazine"] + ["detail"] * 3  # (R39: the magazine query takes its slot out of the detail queries' share)
    assert [x.text for x in q[4:7]] == [f"Walther PPK {t}" for t in config.DETAIL_TERMS[:3]]
    assert "Walther PPK magazine" in [x.text for x in q] and "Walther PPK disassembled" not in [x.text for x in q]
    assert all(x.kind in ("seed", "local", "forum") for x in q[7:])


@pytest.mark.parametrize("budget", [1, 2, 3, 5, 8, 12, 20, 40])
def test_never_exceeds_budget_and_always_has_the_plain_query(budget):
    for bloc in ("eastern", "western", "both"):
        q = regions.plan("AK-74 rifle", origin(bloc), TWO_HIGH, budget, REGIONS)
        assert 1 <= len(q) <= budget
        assert q[0].kind == "plain"
        assert len(set(keys(q))) == len(q), "duplicate queries waste budget"


def test_budget_zero_or_negative_still_runs_the_plain_query():
    assert [x.kind for x in regions.plan("X", origin("both"), NO_SITES, 0, REGIONS)] == ["plain"]
    assert len(regions.plan("X", origin("both"), NO_SITES, -4, REGIONS)) == 1


def test_eastern_gun_spends_most_regional_budget_in_russian_region():
    q = regions.plan("Vz 58", origin("eastern", ru="АК-74"), NO_SITES, 12, REGIONS)
    by = regions.summary(q)
    assert by["ru"] == max(v for k, v in by.items() if k != "global")
    ru = [x for x in q if x.region == "ru"]
    assert any(x.kind == "local" and x.text.startswith("АК-74") and x.engines == "yandex images" and x.language == "ru"
               for x in ru)
    seed_sites = {x.site for x in ru if x.kind == "seed"}
    assert seed_sites and seed_sites <= {"osob.store", "mag-shp.ru", "artemida-hunter.ru", "rosalon.ru",
                                         "forum.guns.ru"}
    assert all(x.text.startswith("АК-74") for x in ru)  # seeds and forum queries use the local name too


def test_western_gun_spends_most_regional_budget_in_us_and_dach():
    by = regions.summary(regions.plan("Glock 17", origin("western", de="Glock 17"), NO_SITES, 12, REGIONS))
    assert by["us"] >= by.get("dach", 0) >= by.get("ru", 0)
    assert by.get("dach", 0) >= 1


def test_both_bloc_touches_cz_pl_and_the_rest():
    by = regions.summary(regions.plan("CZ 75 pistol", origin("both", cs="CZ 75", pl="CZ 75"), NO_SITES, 12, REGIONS))
    for region in ("cz", "pl", "us", "dach", "ru"):
        assert by.get(region, 0) >= 1, (region, by)


def test_only_verified_seeds_are_searched():
    regs = {
        "routing": {"both": [["ru", 1.0]]},
        "regions": {"ru": {"langs": ["ru"], "engines": [],
                           "seeds": [{"domain": "ok.example", "verified": True},
                                     {"domain": "unchecked.example", "verified": False}]}},
    }
    q = regions.plan("X rifle", origin("both"), NO_SITES, 10, regs)
    sites = {x.site for x in q if x.site}
    assert sites == {"ok.example"}


def test_unused_slots_move_to_regions_that_have_candidates():
    regs = {
        "routing": {"both": [["empty", 0.7], ["rich", 0.3]]},
        "regions": {
            "empty": {"langs": ["xx"], "engines": [], "seeds": []},
            "rich": {"langs": ["en"], "engines": [{"engines": "e1", "language": "en"}],
                     "seeds": [{"domain": f"s{i}.example", "verified": True} for i in range(6)]},
        },
    }
    q = regions.plan("X rifle", origin("both"), NO_SITES, 8, regs)
    # budget 8 = plain + 2 details + 5 regional slots; "empty" cannot use its share, "rich" gets all 5
    assert len(q) == 8 and sum(1 for x in q if x.region == "rich") == 5


def test_local_name_falls_back_to_the_given_name():
    assert regions.local_name("Foo", {"langs": ["pl"]}, origin("both", pl="Karabin Foo")) == "Karabin Foo"
    assert regions.local_name("Foo", {"langs": ["pl"]}, origin("both", ru="Фу")) == "Foo"
    assert regions.local_name("Foo", {"langs": ["pl"]}, None) == "Foo"
    q = regions.plan("Foo", None, NO_SITES, 12, REGIONS)  # no origin at all behaves like "both"
    assert q[0].text == "Foo" and regions.summary(q).get("cz", 0) >= 1


def test_remaining_user_sites_only_when_budget_is_left():
    sites = SiteList(sites=[Site("a.example", "high"), Site("b.example", "medium"), Site("c.example", "low")])
    small = regions.plan("X", origin("both"), sites, 4, REGIONS)
    assert "b.example" not in {x.site for x in small}
    # a huge budget runs out of regional candidates first, so the medium/low sites get in
    big = regions.plan("X", origin("both"), sites, 200, REGIONS)
    assert {"b.example", "c.example"} <= {x.site for x in big}
    assert [x.site for x in big if x.site in ("b.example", "c.example")] == ["b.example", "c.example"]


def test_high_sites_are_limited_so_regions_still_get_budget():
    many = SiteList(sites=[Site(f"s{i}.example", "high") for i in range(10)])
    q = regions.plan("X", origin("both"), many, 12, REGIONS)
    assert sum(1 for x in q if x.kind == "site") <= 3
    assert regions.summary(q).get("cz", 0) >= 1


def test_summary_counts_global_and_regional():
    q = regions.plan("Vz 58 rifle", origin("eastern"), TWO_HIGH, 12, REGIONS)
    by = regions.summary(q)
    assert by["global"] == 1 + 2 + 4 + 2 and sum(by.values()) == len(q)


def test_engines_named_in_regions_exist_in_the_searxng_settings():
    """Planner output must only name engines our SearXNG container actually enables."""
    import re
    from pathlib import Path

    settings = (Path(__file__).resolve().parents[1] / "docker" / "searxng" / "settings.yml").read_text(
        encoding="utf-8")
    enabled = set(re.findall(r"- name: (.+)", settings))
    # not enabled by default, but SearXNG runs them when a query names them (checked 2026-10-16:
    # baidu and naver answered, sogou returned nothing and is harmless)
    enabled |= {"baidu images", "sogou images", "naver images"}
    for name, region in REGIONS["regions"].items():
        for engine in region["engines"]:
            for e in engine["engines"].split(","):
                assert e.strip() in enabled, (name, e)


def test_forum_detail_queries_use_the_regions_language_after_the_first_seed():
    q = regions.plan("AK-74 rifle", origin("eastern", ru="АК-74"), NO_SITES, 16, REGIONS)
    ru = [x for x in q if x.region == "ru"]
    forum = [x for x in ru if x.kind == "forum"]
    assert forum and forum[0].text == "АК-74 неполная разборка" and forum[0].language == "ru"
    kinds = [x.kind for x in ru]
    assert kinds.index("forum") == kinds.index("seed") + 1  # right after the first seed
    assert REGIONS["forum_terms"]["ru"][:3] == ["фото подробно", "неполная разборка", "клейма"]
    for lang in ("en", "cs", "de", "pl", "zh"):
        assert REGIONS["forum_terms"][lang]  # every language has some


def test_forum_queries_are_only_added_for_languages_that_have_terms():
    got = regions.region_candidates("x", "x", {"langs": ["xx"]}, "Gun", None, forum_terms=regions._forum_terms(REGIONS, {"langs": ["xx"]}))
    assert [c.kind for c in got] == []


# ---- T31: more languages and regions -----------------------------------------------------------

NEW_REGIONS = ["zh", "uk", "sr", "cau", "balkans", "bg", "hu", "ro", "nordic", "it", "fr", "es", "pt", "tr", "he", "ja", "ko"]


def origin_in(code, **labels):
    return Origin("gun", "western", country=code, labels=labels)


def test_every_new_region_has_engines_languages_and_forum_words():
    for name in NEW_REGIONS:
        region = REGIONS["regions"][name]
        assert region["langs"] and region["engines"], name
        assert all(e["provider"] == "searxng" and e["engines"] and e["language"] for e in region["engines"]), name
        assert REGIONS["forum_terms"][region["langs"][0]], name  # forum-style detail words in that language
        assert region["seeds"] == [] or name in ("bg", "it", "sr"), name  # no seed without a survey (bg: the user-picked museum)


def test_country_region_maps_to_existing_regions_and_each_code_once():
    seen = {}
    for name, codes in REGIONS["country_region"].items():
        assert name in REGIONS["regions"], name
        for code in codes:
            assert code not in seen, code
            seen[code] = name
    for code, name in {"RS": "sr", "HR": "balkans", "GE": "cau", "AZ": "cau", "CN": "zh", "UA": "uk", "JP": "ja", "KR": "ko", "IL": "he", "BR": "pt",
                       "FI": "nordic", "SE": "nordic", "IT": "it", "TR": "tr", "SU": "ru", "CS": "cz"}.items():
        assert regions.home_region(origin_in(code), REGIONS) == name
    assert regions.home_region(origin_in(None), REGIONS) is None and regions.home_region(None, REGIONS) is None
    assert regions.home_region(origin_in("XX"), REGIONS) is None


def test_home_country_region_always_gets_a_share_then_the_bloc_split_as_before():
    base = regions.summary(regions.plan("Zastava M70", origin("both"), NO_SITES, 12, REGIONS))
    assert "sr" not in base
    got = regions.summary(regions.plan("Zastava M70", origin_in("RS"), NO_SITES, 12, REGIONS))
    assert got["sr"] >= 1
    assert sum(got.values()) == sum(base.values()) == 12
    q = regions.plan("Zastava M70", origin_in("RS"), NO_SITES, 12, REGIONS)
    bal = [x for x in q if x.region == "sr"]
    assert bal[0].kind == "seed" and bal[0].language == "sr"  # the home region searches its best seed first
    assert any(x.kind == "local" and x.language == "sr" for x in bal)
    assert any(x.kind in ("forum", "local") and x.text.endswith("fotografije detalji") for x in
               regions.plan("Zastava M70", origin_in("RS"), NO_SITES, 40, REGIONS) if x.region == "sr")


def test_home_share_never_lowers_a_bigger_bloc_share_and_scales_the_rest():
    shares = regions.with_home([("ru", 0.45), ("us", 0.55)], "ru", REGIONS)
    assert shares == [("ru", 0.45), ("us", 0.55)]
    got = dict(regions.with_home([("us", 0.5), ("dach", 0.5)], "zh", REGIONS))
    assert got["zh"] == 0.25 and abs(sum(got.values()) - 1.0) < 1e-9
    low = dict(regions.with_home([("us", 1.0)], "ja", REGIONS))
    assert low["ja"] == 0.10  # Japanese and Korean are low priority


def test_local_name_uses_the_first_language_the_table_knows():
    region = REGIONS["regions"]["balkans"]  # langs: hr, sr, en
    assert regions.local_name("Zastava M70", region, origin_in("RS", sr="Застава М70")) == "Застава М70"
    assert regions.local_name("Zastava M70", region, origin_in("RS", hr="Zastava M70 hr", sr="Застава")) == "Zastava M70 hr"
    assert regions.local_name("Zastava M70", region, origin_in("RS")) == "Zastava M70"
    assert regions.local_name("X", region, None) == "X"


# ---- T32: museums as a global seed ---------------------------------------------------------------

def test_digitaltmuseum_is_a_verified_global_seed_queried_after_the_detail_queries():
    seeds = REGIONS["global_seeds"]
    assert [s["domain"] for s in seeds][:2] == ["digitaltmuseum.org", "museum-digital.de"] and all(s["verified"] for s in seeds)
    assert {"sammlung.wienmuseum.at", "collections.royalarmouries.org", "metmuseum.org", "nramuseum.org",
            "museum.wales"} <= {s["domain"] for s in seeds}
    q = regions.plan("Luger P08", origin("western"), TWO_HIGH, 12, REGIONS)
    museum = [x for x in q if x.site == "digitaltmuseum.org"]
    assert len(museum) == 1 and museum[0].kind == "seed" and museum[0].region == "" and museum[0].text == "Luger P08"
    kinds = [x.kind for x in q]
    assert kinds.index("seed") > max(i for i, k in enumerate(kinds) if k == "detail")


def test_no_museum_query_when_the_budget_is_tiny():
    for budget in (1, 2, 3):
        assert not any(x.site == "digitaltmuseum.org" for x in regions.plan("X", origin("both"), NO_SITES, budget, REGIONS))


def test_home_region_searches_its_best_seed_before_the_local_engine():
    q = regions.plan("Stgw 57", origin_in("CH", de="Sturmgewehr 57"), NO_SITES, 12, REGIONS)
    dach = [x for x in q if x.region == "dach" and x.kind != "magazine"]
    assert dach[0].kind == "seed" and dach[0].site == "swisswaffen.com" and dach[0].text == "Sturmgewehr 57"
    other = [x for x in regions.plan("Stgw 57", origin_in("US"), NO_SITES, 12, REGIONS) if x.region == "dach"]
    assert not other or other[0].kind == "local"  # a foreign gun keeps the local engine first


# ---- section 14: Yandex and Google/Startpage for every gun --------------------------------------------

def global_engines(bloc):
    q = regions.plan("Glock 17", origin(bloc), TWO_HIGH, 12, REGIONS)
    return [x.engines for x in q if not x.region and x.kind in ("site", "detail", "seed")]


def test_every_gun_gets_both_yandex_and_google_with_the_blocs_favourite_ahead():
    for bloc in ("eastern", "western", "both"):
        engines = global_engines(bloc)
        assert regions.YANDEX in engines and regions.GOOGLE in engines, bloc
    east, west = global_engines("eastern"), global_engines("western")
    assert east.count(regions.YANDEX) > east.count(regions.GOOGLE)
    assert west.count(regions.GOOGLE) > west.count(regions.YANDEX)
    assert east[0] == regions.YANDEX and west[0] == regions.GOOGLE


def test_the_first_plain_query_and_regional_queries_keep_their_own_engines():
    q = regions.plan("Vz 58", origin("eastern", ru="АК-74"), NO_SITES, 12, REGIONS)
    assert q[0].engines is None and q[0].kind == "plain"
    assert any(x.region == "ru" and x.engines == "yandex images" for x in q)


def test_serbian_region_searches_latin_and_cyrillic():
    from wrf.origin import sr_latin

    assert sr_latin("Застава М70") == "Zastava M70" and sr_latin("Љубав њива џак") == "Ljubav njiva džak"
    o = origin_in("RS", sr="Застава М70", hr="Zastava M70")
    q = [x for x in regions.plan("Zastava M70", o, NO_SITES, 40, REGIONS) if x.region == "sr" and x.kind == "local"]
    texts = [x.text for x in q]
    assert texts[0] == "Zastava M70 fotografije detalji" and any(t.startswith("Застава М70") for t in texts)
    only_cyr = origin_in("RS", sr="Застава М70")
    q2 = [x.text for x in regions.plan("Zastava M70", only_cyr, NO_SITES, 40, REGIONS) if x.region == "sr" and x.kind == "local"]
    assert q2[0] == "Zastava M70 fotografije detalji" and any(t.startswith("Застава М70") for t in q2)  # the Latin form is made from the Cyrillic label
    assert REGIONS["regions"]["cau"]["langs"][:3] == ["ka", "hy", "az"]


def test_a_regional_query_without_a_separate_local_name_carries_the_languages_detail_word():
    o = origin_in("AT", de="Glock 17")  # German name equals the English one
    q = regions.plan("Glock 17", o, NO_SITES, 40, REGIONS)
    dach = [x for x in q if x.region == "dach" and x.kind == "local"]
    assert dach and all(x.text == "Glock 17 Detailfotos" for x in dach)
    assert not any(x.kind == "forum" and x.text == "Glock 17 Detailfotos" for x in q)  # not asked twice


def test_a_regional_query_with_its_own_local_name_also_gets_a_detail_word():
    o = origin_in("RU", ru="АК-74")
    q = [x for x in regions.plan("AK-74", o, NO_SITES, 40, REGIONS) if x.region == "ru" and x.kind == "local"]
    assert q and q[0].text == "АК-74 фото подробно"


def test_hyphenated_form_of_a_cyrillic_model_name_is_queried_too():
    assert regions.hyphenated("\u0410\u041a74") == "\u0410\u041a-74" and regions.hyphenated("\u0410\u041a-74") is None
    assert regions.hyphenated("AK74") is None and regions.hyphenated("\u0420\u041f\u041a74 \u043f\u0443\u043b\u0435\u043c\u0451\u0442") == "\u0420\u041f\u041a-74 \u043f\u0443\u043b\u0435\u043c\u0451\u0442"
    o = origin_in("RU", ru="\u0410\u041a74")
    q = [x.text for x in regions.plan("AK-74", o, NO_SITES, 40, REGIONS) if x.region == "ru" and x.kind == "local"]
    assert any(t.startswith("\u0410\u041a74 ") for t in q) and any(t.startswith("\u0410\u041a-74 ") for t in q)
