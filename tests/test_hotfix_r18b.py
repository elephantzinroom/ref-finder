"""R18b: follow-ups of R18a: Kolibri is not Erika, model codes find their attachment, the sites' own search pages get the search name, and site queries
that only bring other sites' results are replaced (a search page of the site's own) or left out after two runs in a row."""

from wrf import attachments, blocklist, config, direct, origin, pipeline, plan_view, regions, regions_direct, search_name, site_misses
from wrf.providers.fixtures import FixturesProvider, fixture_scorer
from wrf.regions import Query


def plan(typed):
    return plan_view.resolve(typed, sites=config.load_sites())


def sites_of(*domains):
    return config.SiteList(sites=[config.Site(domain=d, priority="high") for d in domains])


# ---- 1. Kolibri ------------------------------------------------------------------------------------------------------

def test_kolibri_is_searched_as_pfannl_kolibri_never_as_erika():
    where, name, search, queries = plan("kolibri")
    assert search == "Pfannl Kolibri" and where.manufacturer == "Franz Pfannl"
    assert not any("erika" in q.text.casefold() for q in queries)
    assert queries[0].text == "Pfannl Kolibri"
    assert not any("erika" in n.casefold() for n in where.names)  # "Erika Kolibri" was an alias of the wrong pistol


def test_a_bracket_of_the_maker_is_never_part_of_the_search_name():
    assert search_name.short_maker("Franz Pfannl (Erika)") == "Franz Pfannl"
    assert search_name.short_maker("RPC Fort (IWI Tavor under licence)") == "RPC Fort"
    assert search_name.short_maker("Heckler & Koch GmbH") == "HK"


# ---- 2. model codes --------------------------------------------------------------------------------------------------

def test_plan_only_for_uh_1_and_exps3_is_the_attachment():
    where, _, search, queries = plan("uh-1")
    assert where.source == "attachment" and where.attachment["n"][0] == "Vortex Razor AMG UH-1"
    assert search == "Vortex AMG UH-1" and queries[0].text == "Vortex AMG UH-1"
    assert all(q.text.startswith("Vortex AMG UH-1") for q in queries if q.kind in ("plain", "site", "detail"))
    where, _, search, queries = plan("exps3")
    assert where.attachment["n"][0] == "EOTech EXPS3" and search == "EOTech EXPS3" and queries[0].text == "EOTech EXPS3"
    assert plan("UH1")[0].attachment is not None  # with or without the hyphen


def test_a_model_code_never_turns_a_gun_into_an_attachment():
    for typed in ("m4", "g33", "ak-74", "glock 17", "g3", "mp5", "gen 2", "spas-12", "kar98k"):
        assert attachments.find(typed) is None, typed
    codes = attachments._model_codes()
    assert codes and all(len(c) >= 4 and c.split()[0] not in attachments._CODE_NOT_A_MODEL for c in codes)
    table = origin.bundled_table()
    assert not any(table.by_name.get(c) for c in codes)


# ---- 3. the sites' own search pages get the search name ----------------------------------------------------------------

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


def test_the_run_gives_the_search_name_to_the_site_search_stages(monkeypatch, tmp_path):
    seen = {}
    real_vet, real_own = pipeline.pipeline_pre.vet_seeds, pipeline.pipeline_pre.own_pages

    def vet(gun, *a, **k):
        seen["vet"] = gun
        return real_vet(gun, *a, **k)

    def own(per_query, gun, *a, **k):
        seen["own"] = gun
        return real_own(per_query, gun, *a, **k)

    monkeypatch.setattr(pipeline.pipeline_pre, "vet_seeds", vet)
    monkeypatch.setattr(pipeline.pipeline_pre, "own_pages", own)
    pipeline.run("g3", FixturesProvider(), score_fn=fixture_scorer(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", learned_path=tmp_path / "l.json")
    assert seen == {"vet": "HK G3", "own": "HK G3"}


# ---- 4. site queries: own search page, or left out after two off-site runs ----------------------------------------------

def test_a_site_with_a_search_page_of_its_own_gets_no_engine_query():
    data = origin.load_regions()
    where = origin.lookup("Kar98k")
    queries = regions.plan("Kar98k", where, sites_of("smugmug.com", "militariazone.com"), 12, data)
    assert not any(q.site == "militariazone.com" for q in queries) and any(q.site == "smugmug.com" for q in queries)
    pages = regions_direct.replacements(["militariazone.com", "smugmug.com"], data, where)
    assert pages["militariazone.com"].startswith("https://www.militariazone.com/search") and "smugmug.com" not in pages
    assert regions_direct.match("museum-digital.org", data["direct_search"]) == "global.museum-digital.org"
    cz = regions.plan("vz. 58", origin.lookup("vz. 58"), sites_of(), 12, data)
    assert not any(q.site == "sberatelskezbrane.cz" for q in cz)  # a region seed with a search page of its own


def test_the_g3_plan_has_the_two_user_site_queries_and_no_direct_ones():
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


def test_a_muted_site_query_gives_its_slot_to_the_next_candidates():
    data, where = origin.load_regions(), origin.lookup("Glock 17")
    base = regions.plan("Glock 17", where, config.load_sites(), 12, data)
    cut = regions.plan("Glock 17", where, config.load_sites(), 12, data, muted=frozenset({"rockislandauction.com"}))
    assert any(q.site == "rockislandauction.com" for q in base) and not any(q.site == "rockislandauction.com" for q in cut)
    assert len(cut) == len(base) == 12  # the slot went to another query, the plan is as long as before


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
