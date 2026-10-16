from wrf import config, effort, pipeline, regions
from wrf.config import SiteList
from wrf.models import Candidate
from wrf.origin import Origin, load_regions


def test_effort_grows_with_the_count_up_to_a_ceiling():
    base, big, huge, mx = (effort.for_count(n) for n in (60, 300, 1000, 0))
    assert base.queries == config.MAX_QUERIES == 12 and base.per_query == 50 and base.pages == 3
    assert big.queries > base.queries and big.per_query == 100 and big.expand_pages > base.expand_pages
    assert huge.queries <= effort.MAX_QUERIES_CEILING and huge.per_query == 150 and huge.max_new > big.max_new
    assert mx == huge  # Max searches as hard as the ceiling
    assert effort.for_count(None) == base  # no count given = the normal run
    assert effort.for_count(10).queries == 12  # fewer pictures do not search less than the normal run
    assert effort.for_count(5000) == huge


def test_estimate_grows_and_is_at_least_a_minute():
    assert 1 <= effort.estimate_minutes(10) <= effort.estimate_minutes(60) < effort.estimate_minutes(300) \
        < effort.estimate_minutes(0)


def test_count_line_says_how_many_were_found_and_never_hints_at_lower_filters():
    assert effort.count_line(200, 143, 0).startswith("143 of 200 found")
    assert "not lowered" in effort.count_line(200, 143, 0)
    assert effort.count_line(60, 60, 12) == "60 of 60. 12 more good ones are in the extra folder."
    assert "Max" in effort.count_line(None, 90, 0)


def test_planner_budget_follows_the_effort():
    reg = load_regions()
    o = Origin("gun", "both")
    small = regions.plan("X", o, SiteList(), effort.for_count(60).queries, reg)
    big = regions.plan("X", o, SiteList(), effort.for_count(1000).queries, reg)
    assert len(small) == 12 and len(big) > 30


def test_gather_passes_limit_and_pages_only_to_providers_that_take_them():
    seen = []

    class Rich:
        def search(self, query, site=None, limit=50, *, engines=None, language=None, pages=None):
            seen.append((limit, pages))
            return [Candidate(f"https://x/{query}.jpg", None, "x", None, None, "t")]

    class Plain:
        def search(self, query, site=None, limit=50):
            seen.append(("plain", limit))
            return []

    q = [regions.Query("a")]
    pipeline.gather(Rich(), q, per_query_limit=150, pages=8)
    pipeline.gather(Plain(), q, per_query_limit=150, pages=8)
    assert seen == [(150, 8), ("plain", 150)]


def test_run_asks_the_provider_for_more_with_a_bigger_count(tmp_path):
    asked = []

    class P:
        name = "images"

        def search(self, query, site=None, limit=50, *, engines=None, language=None, pages=None):
            asked.append((limit, pages))
            return []

    for count in (60, 400):
        asked.clear()
        pipeline.run("Glock 17", P(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                     score_fn=lambda r, g: r, board_size=count, page_fetch=lambda u: None)
        if count == 60:
            small = (len(asked), asked[0])
        else:
            big = (len(asked), asked[0])
    assert big[0] > small[0] and big[1][0] > small[1][0]


# ---- Deeper search --------------------------------------------------------------------------------

def test_deep_search_triples_the_searching_and_digs_further():
    n, d = effort.for_count(60), effort.for_count(60, deep=True)
    assert d.queries == n.queries * 3 and d.pages == n.pages * 3 and d.per_query == n.per_query * 3
    assert d.expand_pages == 40 and d.per_domain == 4 and d.thread_pages == 8 and d.deep and not n.deep
    assert n.per_domain == 2 and n.thread_pages == 3
    assert d.budget > n.budget and d.max_new > n.max_new
    assert effort.for_count(0, deep=True).queries <= effort.DEEP_QUERIES_CEILING


def test_deep_search_shows_the_extra_time():
    assert effort.estimate_minutes(60, True) > effort.estimate_minutes(60)
    assert effort.extra_minutes(60) == effort.estimate_minutes(60, True) - effort.estimate_minutes(60) >= 1


def test_deep_is_off_by_default_remembered_and_changes_the_plan(tmp_path):
    from wrf import settings
    from wrf.origin import Origin

    assert settings.Settings().deep is False
    path = tmp_path / "s.json"
    settings.save(settings.Settings(60, [], True), path)
    assert settings.load(path).deep is True
    path.write_text('{"deep": "yes please"}', encoding="utf-8")
    assert settings.load(path).deep is True  # any truthy value; a damaged file gives the defaults below
    path.write_text("{broken", encoding="utf-8")
    assert settings.load(path).deep is False
    reg = load_regions()
    q = lambda deep: regions.plan("X", Origin("g", "both"), SiteList(), effort.for_count(60, deep).queries, reg)  # noqa: E731
    assert len(q(True)) == 3 * len(q(False))
