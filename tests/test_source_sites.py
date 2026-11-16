"""(2026-11-16, dev branch) Source sites by country (source_sites.toml): the sites of a hand-made 1911A1 reference board and similar ones of other
countries. The readable ones join a region's seed queries; the ones that block programs, and Instagram / X, are asked only through the buyer's own
SearXNG. The modern-gun rules of the plan (the user's Magpul FDP-9 run) are tested here too."""

from __future__ import annotations

from wrf import config, effort, origin, regions, source_sites, trusted
from wrf.gather import gather
from wrf.models import Candidate
from wrf.providers.combined import CombinedProvider
from wrf.regions_base import Query
from wrf.source_sites import SEARXNG_ONLY

NO_SITES = config.SiteList(sites=[])


def _plan(gun, deep=False, **kw):
    return regions.plan(gun, origin.lookup(gun), NO_SITES, effort.for_count(0, deep).queries, **kw)


def test_the_two_lists_are_separate_and_complete(real_sources):
    data = source_sites.load()
    main, sx = data["main"], data["searxng"]
    assert len(main) > 100 and len(sx) > 50
    assert not {s["domain"] for s in main} & {s["domain"] for s in sx}
    for s in main + sx:
        assert s["domain"] and s["kind"] and "note" in s, s
        assert s.get("country") or s["kind"] == "social", s
    # the social platforms are only ever asked through SearXNG; a hijacked or dead site of the check is in neither list
    assert [s["domain"] for s in sx if s["kind"] == "social"] == ["instagram.com", "x.com"]
    assert not any(s["kind"] == "social" for s in main)
    assert not {"worldwidearms.com", "ponyexpressfirearms.com"} & set(source_sites.domains("main") + source_sites.domains("searxng"))


def test_a_guns_own_forum_and_maker_site_come_first(real_sources):
    seeds = [q.site for q in _plan("Colt M1911A1") if q.kind == "seed"]
    assert "coltautos.com" in seeds
    seeds = [q.site for q in _plan("AK-74", deep=True) if q.kind == "seed"]
    assert "akfiles.com" in seeds and "coltautos.com" not in seeds
    first, more = source_sites.region_seeds("Magpul FDP-9", origin.lookup("Magpul FDP-9"), origin.load_regions(), "us", "us", 8)
    assert first == ["magpul.com"] and more and "coltforum.com" not in more
    # another region gets its own country's sites, never the model forum
    first, more = source_sites.region_seeds("Colt M1911A1", origin.lookup("Colt M1911A1"), origin.load_regions(), "dach", "us", 2)
    assert first == [] and len(more) <= 2


def test_the_searxng_only_queries_are_added_only_with_searxng(real_sources):
    assert not [q for q in _plan("Colt M1911A1") if q.kind == "sxsite"]
    extra = [q for q in _plan("Colt M1911A1", searxng=True) if q.kind == "sxsite"]
    assert len(extra) == source_sites.searxng_count(effort.for_count(0, False).queries) == 12
    assert all(q.engines == SEARXNG_ONLY and q.text == "Colt M1911A1" for q in extra)
    assert [q.site for q in extra][:5] == ["instagram.com", "x.com", "coltforum.com", "1911forum.com", "1911addicts.com"]
    deep = [q.site for q in _plan("Magpul FDP-9", deep=True, searxng=True) if q.kind == "sxsite"]
    assert len(deep) == 24 and deep[:3] == ["instagram.com", "x.com", "zevtechnologies.com"]
    assert (source_sites.searxng_count(12), source_sites.searxng_count(36), source_sites.searxng_count(60)) == (6, 12, 24)


def test_a_modern_gun_asks_no_museum_one_vk_query_and_learned_sites_only_at_home(real_sources):
    where = origin.lookup("Magpul FDP-9")
    assert where.year == 2021 and source_sites.is_modern(where) and not source_sites.is_modern(origin.lookup("Colt M1911A1"))
    learned = {"ru": ["antikvariat.example"], "us": ["goodshop.example"]}
    plan = regions.plan("Magpul FDP-9", where, NO_SITES, effort.for_count(0, True).queries, learned=learned)
    sites = {q.site for q in plan if q.site}
    assert not sites & source_sites.historical_seeds(origin.load_regions())
    assert "antikvariat.example" not in sites
    assert sum(1 for q in plan if q.kind == "vk") <= 1
    # every language is still asked, and the gun's other names have queries of their own
    assert {"us", "dach", "cz", "pl", "ru"} <= {q.region for q in plan}
    assert [q.text for q in plan if q.kind == "variant"] == ["ZEV FDP", "ZEV FDP-9", "Magpul FDC-9 firearm"]
    # an old gun keeps its museums and its VK share
    old = _plan("AK-74", deep=True)
    assert {q.site for q in old if q.site} & source_sites.historical_seeds(origin.load_regions())
    assert sum(1 for q in old if q.kind == "vk") > 1


def test_source_sites_are_trusted_photo_sites_but_social_platforms_are_not(real_sources):
    assert trusted.host_trusted("www.simpsonltd.com") and trusted.host_trusted("coltforum.com")
    assert not trusted.host_trusted("instagram.com") and not trusted.host_trusted("x.com")


class _Builtin:
    query_delay = 0.0

    def __init__(self):
        self.asked = []

    def search(self, query, site=None, limit=50, **kwargs):
        self.asked.append((query, site))
        return [Candidate("https://a.example/1.jpg", "https://a.example/p", "a.example", None, None, "builtin")]

    def usable(self):
        return True

    def health(self):
        return {}

    def close(self):
        pass


class _Searx:
    def __init__(self):
        self.asked = []

    def search(self, query, site=None, limit=50, language=None, pages=2):
        self.asked.append((query, site, pages))
        return [Candidate("https://b.example/2.jpg", "https://instagram.com/p/abc", "instagram.com", None, None, "searxng", title="ZEV FDP in silver")]

    def close(self):
        pass


def test_a_searxng_only_query_never_reaches_the_built_in_search():
    builtin, searx = _Builtin(), _Searx()
    both = CombinedProvider(builtin, searx)
    assert both.has_searxng
    got = both.search("Magpul FDP-9", site="instagram.com", engines=SEARXNG_ONLY)
    assert builtin.asked == [] and searx.asked == [("Magpul FDP-9 site:instagram.com", None, 1)]
    both.search("Colt Python", site="coltforum.com", engines=SEARXNG_ONLY)
    assert builtin.asked == [] and searx.asked[-1] == ("Colt Python", "coltforum.com", 1)
    assert [c.image_url for c in got] == ["https://b.example/2.jpg"]
    both.search("Magpul FDP-9")
    assert builtin.asked == [("Magpul FDP-9", None)] and searx.asked[-1] == ("Magpul FDP-9", None, 2)


def test_a_social_post_counts_only_when_its_caption_names_the_gun():
    class Provider:
        def search(self, query, site=None, **kwargs):
            def cand(n, title):
                return Candidate(f"https://cdn.example/{n}.jpg", f"https://www.instagram.com/p/{n}/", "instagram.com", None, None, "searxng", title=title)
            return [cand(1, "Trying a new mount on the ZEV FDP"), cand(2, "Sunset at the range")]

    dropped = []
    names = {"zev fdp", "magpul fdp 9"}
    out = gather(Provider(), [Query("Magpul FDP-9", site="instagram.com", engines=SEARXNG_ONLY, kind="sxsite")], sleep=lambda s: None, names=names,
                 on_unnamed=lambda c, q: dropped.append(c.title))
    assert [c.title for c in out[0]] == ["Trying a new mount on the ZEV FDP"]
    assert dropped == ["Sunset at the range"]


def test_searxng_only_queries_never_mute_a_site(tmp_path):
    from wrf import site_misses

    path = tmp_path / "site_misses.json"
    queries = [Query("Welrod", site="instagram.com", engines=SEARXNG_ONLY, kind="sxsite"), Query("Welrod", site="shop.example", kind="seed")]
    for _ in range(3):
        site_misses.after_run(path, site_misses.load(path), queries, [[], []], {"instagram.com": 13, "shop.example": 9})
    assert site_misses.muted(site_misses.load(path)) == {"shop.example"}
