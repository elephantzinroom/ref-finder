"""T15: learned sites. Pure bookkeeping (no network) plus a two-run pipeline check."""

import json

import pytest

from wrf import config, learned, pipeline, regions
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord, Placement
from wrf.origin import Origin, load_regions
from wrf.providers.fixtures import FixturesProvider, fixture_scorer

SITES = SiteList(sites=[Site("listed.example", "high")], mainstream=["pinterest.*", "imgur.com"])
REGIONS = load_regions()
SEEDS = learned.all_seeds(REGIONS)


def placed(domain, score=0.8, region="", n=1):
    out = []
    for i in range(n):
        c = Candidate(f"https://{domain}/{i}.jpg", f"https://{domain}/p{i}", domain, None, None, "t", region=region)
        r = ImageRecord(candidate=c)
        r.placement = Placement("side", i + 1, score)
        out.append(r)
    return out


# ---- regions ----------------------------------------------------------------------------

@pytest.mark.parametrize("domain, region", [
    ("shop.ru", "ru"), ("forum.su", "ru"), ("x.by", "ru"), ("x.cz", "cz"), ("x.sk", "cz"), ("x.pl", "pl"),
    ("x.de", "dach"), ("x.at", "dach"), ("x.ch", "dach"), ("x.com", "us"), ("x.co.uk", "us"),
    ("x.store", "us"),
])
def test_region_fallback_by_country_domain(domain, region):
    assert learned.region_from_domain(domain) == region


def test_query_region_wins_over_the_domain_guess():
    c = Candidate("u", None, "shop.ru", None, None, "t", region="us")
    assert learned.region_of(c) == "us"
    assert learned.region_of(Candidate("u", None, "shop.ru", None, None, "t")) == "ru"


# ---- scoring and decay ------------------------------------------------------------------

def test_confidence_grows_with_the_number_of_kept_images():
    one = learned.observe({}, placed("a.example", 0.8, n=1), SITES, SEEDS)
    three = learned.observe({}, placed("a.example", 0.8, n=3), SITES, SEEDS)
    s1 = one["us"]["a.example"]["score"]
    s3 = three["us"]["a.example"]["score"]
    assert s1 == pytest.approx(0.8 * 0.4, abs=1e-3)
    assert s3 == pytest.approx(0.8 * (1 - 0.6 ** 3), abs=1e-3)
    assert s1 < learned.USE_MIN <= s3  # one image is not enough to be queried, three are


def test_scores_decay_every_run_and_are_forgotten_below_the_floor():
    store = {"us": {"old.example": {"score": 0.5, "runs": 4}, "dying.example": {"score": 0.052, "runs": 1}}}
    once = learned.observe(store, [], SITES, SEEDS)
    assert once["us"]["old.example"]["score"] == pytest.approx(0.5 * learned.DECAY, abs=1e-3)
    assert "dying.example" not in once["us"]  # 0.052 * 0.9 < 0.05
    s = store
    for _ in range(40):
        s = learned.observe(s, [], SITES, SEEDS)
    assert s == {}


def test_known_domain_blends_old_and_new_instead_of_resetting():
    store = {"us": {"a.example": {"score": 0.6, "runs": 2}}}
    after = learned.observe(store, placed("a.example", 1.0, n=5), SITES, SEEDS)
    value = 1.0 * (1 - 0.6 ** 5)
    expected = 0.5 * (0.6 * learned.DECAY) + 0.5 * value
    assert after["us"]["a.example"]["score"] == pytest.approx(expected, abs=1e-3)
    assert after["us"]["a.example"]["runs"] == 3


def test_seen_again_keeps_a_domain_alive_while_unseen_ones_fade():
    s = learned.observe({}, placed("keep.example", 0.9, n=3) + placed("fade.example", 0.9, n=3), SITES, SEEDS)
    first = s["us"]["fade.example"]["score"]
    for _ in range(10):
        s = learned.observe(s, placed("keep.example", 0.9, n=3), SITES, SEEDS)
    assert s["us"]["keep.example"]["score"] > 0.6
    assert s["us"].get("fade.example", {"score": 0})["score"] < first * 0.4


# ---- who is NOT learned -----------------------------------------------------------------

def test_seeds_listed_mainstream_and_blocked_domains_are_never_learned():
    recs = (
        placed("osob.store", 0.9, n=4)               # a seed: never stored
        + placed("listed.example", 0.9, n=4)         # the user's own site
        + placed("pinterest.com", 0.9, n=4)          # mainstream group
        + placed("i.imgur.com", 0.9, n=4)            # mainstream by suffix
        + placed("shutterstock.com", 0.9, n=4)       # stock site
        + placed("evike.com", 0.9, n=4)              # airsoft shop
        + placed("airsoftpalace.example", 0.9, n=4)  # airsoft stem
        + placed("pnevmat24.ru", 0.9, n=4)           # airsoft/pneumatics shop found by the survey
        + placed("www.youtube.com", 0.9, n=4)        # a platform, not a source
        + placed("good.example", 0.9, n=4)
    )
    out = learned.observe({}, recs, SITES, SEEDS)
    assert set(out["us"]) == {"good.example"}
    assert not learned.eligible("localhost", SITES, SEEDS)  # no dot


def test_records_without_placement_are_ignored():
    recs = placed("a.example", 0.9, n=3)
    recs[0].placement = None
    out = learned.observe({}, recs, SITES, SEEDS)
    assert out["us"]["a.example"]["score"] == pytest.approx(0.9 * (1 - 0.6 ** 2), abs=1e-3)


# ---- suggestions and the file -----------------------------------------------------------

def test_suggestions_are_best_first_capped_and_thresholded():
    store = {"ru": {f"s{i}.example": {"score": 0.9 - i * 0.05, "runs": 1, "checked": True} for i in range(6)},
             "pl": {"low.example": {"score": 0.3, "runs": 1, "checked": True}}}
    got = learned.suggestions(store, SITES, SEEDS)
    assert got["ru"] == ["s0.example", "s1.example", "s2.example"]  # PER_REGION = 3
    assert "pl" not in got  # below USE_MIN


def test_a_good_score_alone_never_earns_a_query_it_must_be_vetted_first():
    store = {"ru": {"fresh.example": {"score": 0.9, "runs": 3}, "vetted.example": {"score": 0.8, "runs": 3, "checked": True}}}
    assert learned.suggestions(store, SITES, SEEDS) == {"ru": ["vetted.example"]}
    assert [d for _, d, _ in learned.pending(store, SITES, SEEDS)] == ["fresh.example"]


def test_save_and_load_round_trip_and_bad_files(tmp_path):
    store = {"cz": {"a.example": {"score": 0.7, "runs": 3}}}
    path = tmp_path / "sub" / "learned_sites.json"
    learned.save(store, path)
    assert learned.load(path) == store
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1
    assert learned.load(tmp_path / "missing.json") == {}
    path.write_text("{not json", encoding="utf-8")
    assert learned.load(path) == {}
    path.write_text('{"regions": {"us": {"a.example": "oops"}}}', encoding="utf-8")
    assert learned.load(path) == {}


# ---- planner ----------------------------------------------------------------------------

def test_learned_domains_follow_the_seeds_and_never_duplicate_them():
    origin = Origin("g", "eastern", labels={"ru": "АК-74"})
    suggested = {"ru": ["osob.store", "newshop.ru", "other.ru"]}  # osob.store is already a seed
    q = regions.plan("AK-74", origin, SiteList(), 80, REGIONS, learned=suggested)
    ru = [x for x in q if x.region == "ru"]
    kinds = [x.kind for x in ru]
    assert kinds.index("learned") > max(i for i, k in enumerate(kinds) if k == "seed")
    assert [x.site for x in ru if x.kind == "learned"] == ["newshop.ru", "other.ru"]
    assert all(x.text == "АК-74" for x in ru if x.kind == "learned")
    assert len({(x.text, x.site, x.engines, x.language) for x in q}) == len(q)


def test_learned_domains_respect_the_budget():
    q = regions.plan("G", Origin("g", "eastern"), SiteList(), 8, REGIONS,
                     learned={"ru": ["a.ru", "b.ru", "c.ru"]})
    assert len(q) <= 8


# ---- two runs: the second one queries a domain learned in the first ----------------------

class Recording(FixturesProvider):
    def __init__(self):
        super().__init__()
        self.sites_seen = []

    def search(self, query, site=None, limit=50, **kw):
        self.sites_seen.append(site)
        return super().search(query, site, limit)


def test_second_fixtures_run_uses_a_domain_learned_in_the_first(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_QUERIES", 60)  # room for every candidate query (and the view queries)
    path = tmp_path / "learned_sites.json"
    kwargs = dict(
        sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
        score_fn=fixture_scorer(), learned_path=path,
        page_fetch=lambda url: "<html><title>Gun photos</title><body>old rifles</body></html>",
    )
    first_provider = Recording()
    first = pipeline.run("Glock 17", first_provider, **kwargs)
    assert first.learned_queries == 0 and first.learned_domains >= 1
    stored = learned.load(path)
    domains = {d for doms in stored.values() for d in doms}
    assert "forum.example" in domains  # 2 kept images, decent scores
    assert not domains & {"smugmug.com", "rockislandauction.com"}  # the user's own sites are not learned

    second_provider = Recording()
    second = pipeline.run("Glock 17", second_provider, **kwargs)
    assert second.learned_queries >= 1
    assert "forum.example" in second_provider.sites_seen  # and it really was queried
    assert "forum.example" not in first_provider.sites_seen


def test_fixtures_runs_do_not_touch_the_real_cache_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "real_cache")
    pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), output_root=tmp_path / "o",
                 score_fn=fixture_scorer(), cache_dir=tmp_path / "imgs")
    assert not (tmp_path / "real_cache" / "learned_sites.json").exists()
    assert not (tmp_path / "imgs" / "learned_sites.json").exists()
