"""0.22: query patterns, who else found a picture, the greedy cover of the budget test (note K) and the plan that leaves useless patterns out."""

import csv
from pathlib import Path
import json
import sys

from wrf import config, gather, query_plan
from wrf.models import Candidate
from wrf.regions_base import Query, query_pattern

sys.path.insert(0, str(config.PROJECT_ROOT / "tools"))
import query_budget as qb  # noqa: E402


def test_a_pattern_is_the_kind_of_query_without_the_gun_name():
    base = "CZ 75"
    assert query_pattern(Query("CZ 75"), base) == "plain|-|-|"
    assert query_pattern(Query("CZ 75 close up", kind="detail"), base) == "detail|-|-|close up"
    assert query_pattern(Query("ČZ 75 Detailfotos", kind="local", region="dach", language="de"), base) == "local|dach|de|Detailfotos"
    assert query_pattern(Query("CZ 75", site="livebid.cz", kind="seed"), base) == "seed|-|-|site:livebid.cz"


def test_gather_remembers_who_else_found_the_same_picture_and_what_each_query_cost(monkeypatch):
    class P:
        name = "fake"

        def search(self, query, site=None, limit=50):
            return [Candidate(u, None, "d", None, None, "t") for u in (["u1", "u2"] if "close" in query else ["u2", "u3"])]

    got = gather.gather(P(), [Query("CZ 75"), Query("CZ 75 close up", kind="detail")])
    first, second = got
    assert [c.image_url for c in first] == ["u2", "u3"] and [c.image_url for c in second] == ["u1"]
    assert first[0].pattern == "plain|-|-|" and first[0].also_found == ["detail|-|-|close up"] and first[1].also_found == []


def _run(folder, rows, times):
    folder.mkdir(parents=True)
    with open(folder / "x_2026-10-31_debug.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, ["image_url", "kept", "query_pattern", "also_found_by"])
        w.writeheader()
        w.writerows(rows)
    (folder / "x_2026-10-31_debug-log.txt").write_text("\n".join(f"[   1.0s] query-time\t{p}\t{n}\t{s}" for p, n, s in times) + "\n", encoding="utf-8-sig")


def test_the_greedy_cover_keeps_the_plain_query_and_the_patterns_that_add_pictures_per_second(tmp_path):
    pool = tmp_path / "pool"
    rows = [{"image_url": f"a{i}", "kept": "board", "query_pattern": "plain|-|-|", "also_found_by": ""} for i in range(10)]
    rows += [{"image_url": f"b{i}", "kept": "board", "query_pattern": "detail|-|-|close up", "also_found_by": ""} for i in range(6)]
    rows += [{"image_url": f"c{i}", "kept": "board", "query_pattern": "detail|-|-|macro", "also_found_by": "plain|-|-|"} for i in range(5)]  # (also found by the plain query)
    rows += [{"image_url": "d0", "kept": "board", "query_pattern": "forum|-|-|markings", "also_found_by": ""}]
    _run(pool / "gun", rows, [("plain|-|-|", 20, 5.0), ("detail|-|-|close up", 20, 4.0), ("detail|-|-|macro", 20, 4.0), ("forum|-|-|markings", 5, 40.0)])
    got = qb.analyse(pool)
    assert len(got["board"]) == 22 and got["stats"]["detail|-|-|macro"]["unique"] == 0 and got["stats"]["detail|-|-|close up"]["unique"] == 6
    chosen = qb.greedy(got["stats"], got["board"], 0.9)
    assert chosen[0] == "plain|-|-|" and "detail|-|-|close up" in chosen and "forum|-|-|markings" not in chosen


def test_the_plan_cuts_patterns_from_a_normal_or_max_run_but_never_the_plain_query_or_the_deeper_pool(tmp_path, monkeypatch):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"cut": ["detail|-|-|macro", "plain|-|-|"]}), encoding="utf-8")
    monkeypatch.setattr(query_plan, "PLAN_FILE", plan)
    query_plan.cut_patterns.cache_clear()
    qs = [Query("CZ 75"), Query("CZ 75 close up", kind="detail"), Query("CZ 75 macro", kind="detail")]
    assert [q.text for q in query_plan.trim(qs)] == ["CZ 75", "CZ 75 close up"]
    assert query_plan.trim(qs, deep=True) == qs
    query_plan.cut_patterns.cache_clear()


def test_yield_learning_leaves_out_dead_patterns_but_asks_again_every_fourth_run(tmp_path):
    from wrf import query_yield as qy

    path = tmp_path / "y.json"
    qs = [Query("CZ 75"), Query("CZ 75 macro", kind="detail"), Query("CZ 75 close up", kind="detail")]
    for _ in range(4):
        qy.record(path, {"detail|-|-|macro": 1, "detail|-|-|close up": 1, "plain|-|-|": 1}, {"detail|-|-|close up": 5, "plain|-|-|": 20})
    dead, strong = qy.verdicts(qy.load(path))
    assert dead == {"detail|-|-|macro"} and strong == {"detail|-|-|close up"}
    kept, note = qy.apply(qs, path)  # run 5: the macro query is left out
    assert [q.text for q in kept] == ["CZ 75", "CZ 75 close up"] and note["left_out"] == ["detail|-|-|macro"] and note["strong"] == ["detail|-|-|close up"]
    qy.record(path, {"plain|-|-|": 1}, {})
    qy.record(path, {"plain|-|-|": 1}, {})
    qy.record(path, {"plain|-|-|": 1}, {})  # now 7 runs: the next is the 8th, an exploring one
    kept, _ = qy.apply(qs, path)
    assert kept == qs
    assert qy.apply(qs, path, deep=True)[0] == qs and qy.apply(qs, tmp_path / "none.json")[0] == qs  # Deeper and a plan without learned data change nothing


def test_the_plain_query_is_never_learned_away(tmp_path):
    from wrf import query_yield as qy

    path = tmp_path / "y.json"
    for _ in range(5):
        qy.record(path, {"plain|-|-|": 1}, {})
    assert qy.verdicts(qy.load(path))[0] == set()


def test_query_styles_are_off_until_their_flag_is_on(monkeypatch):
    from wrf import regions, source_flags
    from wrf.config import Site, SiteList

    sites = SiteList(sites=[Site("a.example", "high")])
    base = [q.kind for q in regions.plan("CZ 75", None, sites, 20, {"regions": {}, "routing": {}})]
    assert "exact" not in base and "minus" not in base
    monkeypatch.setenv("WRF_FLAGS", "query_exact,query_minus")
    monkeypatch.setattr(query_plan, "cut_patterns", lambda: frozenset())  # (the shipped plan may cut a style: that is tested on its own)
    on = regions.plan("CZ 75", None, sites, 20, {"regions": {}, "routing": {}})
    assert [q.text for q in on[:3]] == ["CZ 75", '"CZ 75"', "CZ 75 -airsoft -страйкбол -макет -replica -toy"] and len(on) <= 20
    monkeypatch.setenv("WRF_FLAGS", "-query_exact")
    assert not source_flags.enabled("query_exact") and source_flags.enabled("commons_categories")  # (the file switches Commons on; the query styles stay off)
    monkeypatch.setenv("WRF_FLAGS", "-commons_categories")
    assert not source_flags.enabled("commons_categories")


# ---- 0.23: the keyless API sources (note D, M) ----------------------------------------------------------------------------------------

def _api_transport():
    import httpx

    def handler(request):
        u = str(request.url)
        q = request.url.params
        if "commons.wikimedia.org" in u:
            if q.get("list") == "search":
                return httpx.Response(200, json={"query": {"search": [{"title": "Category:CZ 75"}, {"title": "Category:CZ 75 B"}, {"title": "Category:Zastava CZ 99"}]}})
            if q.get("list") == "categorymembers":
                if "CZ 75" in q.get("cmtitle", "") and "Sub" not in q.get("cmtitle", ""):
                    return httpx.Response(200, json={"query": {"categorymembers": [{"ns": 6, "title": "File:CZ_75_left.jpg"}, {"ns": 14, "title": "Category:Sub"}]}})
                return httpx.Response(200, json={"query": {"categorymembers": [{"ns": 6, "title": "File:CZ_75_top.png"}]}})
            return httpx.Response(200, json={"query": {"pages": {"1": {"title": "File:CZ_75_left.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/a/CZ_75_left.jpg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:CZ_75_left.jpg",
                "width": 4000, "height": 3000, "mime": "image/jpeg", "extmetadata": {"Artist": {"value": "<a href='x'>A. Photographer</a>"}, "LicenseShortName": {"value": "CC BY-SA 4.0"}}}]},
                "2": {"title": "File:Manual.pdf", "imageinfo": [{"url": "https://upload.wikimedia.org/a/Manual.pdf", "mime": "application/pdf"}]}}}})
        if "metmuseum.org" in u and "/search" in u:
            return httpx.Response(200, json={"total": 2, "objectIDs": [1, 2]})
        if "metmuseum.org" in u:
            n = u.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"isPublicDomain": n == "1", "objectName": "Pistol", "title": "CZ 75 pistol" if n == "1" else "Other", "primaryImage": f"https://images.metmuseum.org/{n}.jpg",
                                             "additionalImages": [f"https://images.metmuseum.org/{n}b.jpg"], "objectURL": f"https://www.metmuseum.org/art/collection/search/{n}"})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_the_api_sources_ask_nothing_while_their_flags_are_off(monkeypatch):
    from wrf import api_sources, origin

    seen = []
    import httpx

    monkeypatch.setattr(api_sources.httpx, "Client", lambda **k: seen.append(k) or httpx.Client(**k))
    assert api_sources.run("CZ 75", origin.lookup("CZ 75")) == ([], {}) and seen == []


def test_commons_gives_the_originals_of_the_guns_own_category_with_licence_and_author(monkeypatch):
    from wrf import api_sources, origin

    monkeypatch.setenv("WRF_FLAGS", "commons_categories,-met_api")
    cands, counts = api_sources.run("CZ 75", origin.lookup("CZ 75"), transport=_api_transport(), gap=0)
    assert counts == {"commons-api": 1} and cands[0].image_url == "https://upload.wikimedia.org/a/CZ_75_left.jpg" and cands[0].source == "commons-api"
    assert cands[0].licence == "CC BY-SA 4.0" and cands[0].credit == "A. Photographer" and cands[0].width == 4000 and cands[0].page_url.endswith("File:CZ_75_left.jpg")  # (a PDF is not a picture; Zastava CZ 99 is not our category)


def test_the_met_gives_public_domain_objects_that_name_the_gun_only(monkeypatch):
    from wrf import api_sources, origin

    monkeypatch.setenv("WRF_FLAGS", "met_api,-commons_categories")
    assert api_sources.run("CZ 75", origin.lookup("CZ 75"), transport=_api_transport(), gap=0) == ([], {})  # a modern gun (1975): the Met is not asked
    cands, counts = api_sources.run("CZ 75", origin.lookup("Mauser C96"), transport=_api_transport(), gap=0)  # (the 1899 gun's origin: asked)
    assert counts == {"met-api": 2} and [c.image_url for c in cands] == ["https://images.metmuseum.org/1.jpg", "https://images.metmuseum.org/1b.jpg"] and cands[0].licence.startswith("Public domain")


def test_a_failing_api_is_silent_and_the_originals_are_not_ranked_as_mainstream():
    import httpx

    from wrf import api_sources, config, sites

    api = api_sources.Api(httpx.MockTransport(lambda r: httpx.Response(504)), gap=0)
    assert api.get("https://commons.wikimedia.org/w/api.php", action="query") is None
    c = Candidate("https://upload.wikimedia.org/a.jpg", None, "commons.wikimedia.org", None, None, "commons-api")
    d = Candidate("https://upload.wikimedia.org/a.jpg", None, "commons.wikimedia.org", None, None, "builtin:yandex")
    assert sites.candidate_is_mainstream(c, config.load_sites()) is False and sites.candidate_is_mainstream(d, config.load_sites()) is True


def test_yahoo_auctions_japan_is_airsoft_for_guns_and_genuine_optics_only_for_attachments():
    from wrf import blocklist

    c = lambda t: Candidate("https://auctions.c.yimg.jp/a.jpg", "https://page.auctions.yahoo.co.jp/jp/auction/x1", "page.auctions.yahoo.co.jp", None, None, "t", title=t)  # noqa: E731
    bl = blocklist.load()
    assert blocklist.check(c("実物 EOTech EXPS3 ホロサイト"), bl) == blocklist.AIRSOFT_DOMAIN  # (a gun board)
    on = bl.for_attachments()
    assert blocklist.check(c("実物 EOTech EXPS3 ホロサイト"), on) is None
    assert blocklist.check(c("EOTech EXPS3 ホロサイト"), on) == blocklist.AIRSOFT_DOMAIN and blocklist.check(c("実物 ガスガン MCX APFG"), on) is not None
    assert blocklist.check(Candidate("u", "https://x.example/p", "x.example", None, None, "t", title="apfg mcx spear co2 custom"), bl) == blocklist.AIRSOFT_TEXT


# ---- 0.24: variant boards (note B) and the CZ 75 fixes (note A) ---------------------------------------------------------------------------

def test_a_version_typed_drops_pictures_naming_another_version_and_keeps_the_family_alone():
    from wrf import rivals, variants

    ctx = variants.resolve("cz 75 compact")
    assert ctx.variant == "CZ 75 Compact" and "cz 75 pcr" in ctx.own_keys and "cz 75 shadow 2" in ctx.other_keys and variants.resolve("Makarov PM") is None  # (2026-12-16) Glock 17 has its generations now
    assert variants.resolve("CZ 75 (all models)").variant is None and variants.strip_general("CZ 75 (all models)") == "CZ 75"
    assert rivals.names_other_gun("CZ 75 SP-01 Shadow review", "CZ 75 Compact")
    assert rivals.names_other_gun("CZ 75 Compact PCR", "CZ 75 Compact") is None and rivals.names_other_gun("CZ 75 pistol", "CZ 75 Compact") is None  # (the family alone stays)
    assert rivals.names_other_gun("CZ 75 Shadow 2", "CZ 75") is None  # the general entry: every version


def test_the_general_entry_and_the_versions_are_in_the_autocomplete_and_the_general_one_searches_the_family():
    from wrf import origin, search_name, suggest

    lines = suggest.suggestions("cz 75")
    assert lines[0].text.startswith("CZ 75 (all models)") and lines[0].run_as == "CZ 75 (all models)"
    assert [s.run_as for s in lines[1:7]] == ["CZ 75 Compact", "CZ 75 B", "CZ 75 SP-01", "CZ 75 Shadow", "CZ 75 TS", "CZ 75 Kadet"] and all(s.kind == "version" for s in lines[1:7])
    assert [s.run_as for s in suggest.suggestions("cz 75 comp")[:2]] == ["CZ 75 (all models)", "CZ 75 Compact"]
    assert search_name.for_origin("CZ 75 Compact", origin.lookup("CZ 75 Compact")) == "CZ 75 Compact"


def test_cz_75_boards_drop_the_other_cz_pistols_the_north_korean_copy_and_cs_go_skins():
    from wrf import blocklist, rivals

    for t in ("CZ P-09 Duty", "CZ P-07 pistol", "CZ P-10 C", "Baek Du San pistol", "Z75 Kurs blank pistol"):
        assert rivals.names_other_gun(t, "CZ 75"), t
    assert blocklist.check(Candidate("https://skinbaron.de/a.jpg", "https://skinbaron.de/p", "skinbaron.de", None, None, "t", title="CZ75-Auto StatTrak Factory New")) == blocklist.GAME_TEXT


def test_the_finish_block_has_one_line_per_fact_and_only_the_lines_that_have_something_to_say(tmp_path):
    from wrf import ui_text
    from wrf.report import RunReport

    clean = RunReport(gun="CZ 75", out_dir=tmp_path, sections={"side": 429}, pur_path=tmp_path / "x.pur")
    head, rows = ui_text.finish_rows(clean)
    assert head == "429 pictures for CZ 75" and rows == [("Tip", ui_text.TIP_LINE)]  # no "Filters off", no "Search", no "Limited sites" when there is nothing to say
    busy = RunReport(gun="CZ 75", out_dir=tmp_path, sections={"side": 429}, pur_path=tmp_path / "x.pur", skipped_sites={"forum.guns.ru": "long wait"},
                     filters_off=["graphic", "small", "accessories", "clean"], engine_health={"yandex": "ok (3 requests, 80 results)", "brave": "skipped for this run: captcha", "bing": "skipped for this run: HTTP 429"})
    labels = dict(ui_text.finish_rows(busy)[1])
    assert labels["Limited sites"] == "forum.guns.ru (see the failed-sites list)" and labels["Filters off"].endswith("(pictures may be graphic)") and "Brave and Bing" in labels["Search"]
    html = ui_text.finish_html(busy)
    assert "font-size:14pt" in html and "color:#888888" in html and "⚠" not in html and "Expanded" not in html
    assert "Something went wrong" in ui_text.error_html("OpenCV is not what this says") and "Detail" in ui_text.error_html("x")


def test_known_sites_rank_between_unknown_and_listed_and_the_shipped_learned_blocks_are_blocked():
    from wrf import blocklist, config, sites

    sl = config.load_sites()
    assert sites.domain_score("icollector.com", sl) == sites.KNOWN and sites.domain_score("unknown-site.example", sl) == sites.UNLISTED < sites.KNOWN < 0.75
    assert sites.domain_score("smugmug.com", sl) == 1.0
    c = Candidate("https://popadiv10.ru/a.jpg", "https://popadiv10.ru/p", "popadiv10.ru", None, None, "t", title="x")
    assert blocklist.check(c) == blocklist.AIRSOFT_DOMAIN
    assert blocklist.check(Candidate("https://memo-randum.net/a.jpg", "https://memo-randum.net/p", "memo-randum.net", None, None, "t", title="Mosin")) is None  # (a real gun site: not shipped as a block)


def test_czech_guns_search_the_balkans_zastavas_cz_is_a_rival_both_ways_and_dumdum_thumbnails_rank_high():
    from wrf import channels, rivals

    assert rivals.names_other_gun("CZ 999 Scorpion pistol", "CZ 75") and rivals.names_other_gun("Crvena Zastava CZ 99 pistol", "CZ 75")
    assert rivals.names_other_gun("CZ 75 vs Zastava CZ 99", "CZ 75") is None  # a page that names ours too
    assert rivals.names_other_gun("Ceska zbrojovka CZ 83", "Zastava CZ 99") and rivals.names_other_gun("Zastava CZ 99 pistol", "Zastava CZ 99") is None
    yt = lambda title, dom="youtube.com": Candidate("https://i.ytimg.com/vi/x/hq.jpg", "https://www.youtube.com/watch?v=x", dom, None, None, "t", title=title)  # noqa: E731
    a = Candidate("https://i.ytimg.com/vi/x/hq.jpg", "https://www.youtube.com/channel/UCMZEuTMCBpxBf2cxFUA0GIQ", "youtube.com", None, None, "t", title="CZ 75 test")
    d = yt("CZ 75 test by @DumDum_channel")
    b, c, e = yt("CZ 75 pištolj test | DumDum"), yt("Dum dum bullets explained"), Candidate("https://x.example/a.jpg", "https://x.example/UCMZEuTMCBpxBf2cxFUA0GIQ", "x.example", None, None, "t", title="DumDum")
    assert channels.mark([a, b, c, d, e]) == 2 and a.credit == channels.CREDIT and d.credit == channels.CREDIT
    assert b.credit == "" and c.credit == "" and e.credit == ""  # (the NAME in a title is nothing, and the ID on a page that is not YouTube is nothing)


def test_the_native_share_counts_home_country_sites_and_the_home_regions_seeds():
    from wrf import native

    mk = lambda page, dom: Candidate(page + "/a.jpg", page, dom, None, None, "t")  # noqa: E731
    from wrf.models import ImageRecord

    board = {"side": [ImageRecord(mk("https://www.sberatelskezbrane.cz/x", "sberatelskezbrane.cz")), ImageRecord(mk("https://zbrane.example.com/x", "zbrane.example.com")),
                      ImageRecord(mk("https://muzeum.example.org/x", "muzeum.example.org")), ImageRecord(mk("https://www.dzen.ru/x", "dzen.ru"))]}
    assert native.share(board, ["CS"], ["muzeum.example.org"]) == (2, 4) and native.share(board, ["JP"]) == (0, 4)
    from wrf import funnel
    from wrf.report import RunReport

    r = RunReport(gun="CZ 75", out_dir=Path("."))
    r.native_share = (2, 4, "CS")
    assert funnel.native_line(r) == "Native share: 2 of 4 pictures (50 %) come from sites of the gun's home country (CS)." and funnel.native_line(RunReport(gun="x", out_dir=Path("."))) == ""


def test_an_api_that_answers_with_nulls_or_breaks_never_stops_the_run(monkeypatch):
    import httpx

    from wrf import api_sources, origin

    monkeypatch.setenv("WRF_FLAGS", "commons_categories,met_api")
    nulls = httpx.MockTransport(lambda r: httpx.Response(200, json={"total": 0, "objectIDs": None, "query": None}))
    assert api_sources.run("CZ 75", origin.lookup("Mauser C96"), transport=nulls, gap=0) == ([], {"commons-api": 0, "met-api": 0})
    monkeypatch.setattr(api_sources, "met_candidates", lambda api, names: 1 / 0)
    assert api_sources.run("CZ 75", origin.lookup("Mauser C96"), transport=nulls, gap=0)[1]["met-api"] == 0


def test_dumdum_oembed_credits_a_named_youtube_thumbnail_by_its_channel_and_remembers_the_answer(tmp_path, monkeypatch):
    import httpx

    from wrf import channels, rivals

    monkeypatch.setenv("WRF_FLAGS", "dumdum_oembed")
    asked = []

    def answer(request):
        asked.append(str(request.url))
        vid = request.url.params["url"].rsplit("=", 1)[1]
        return httpx.Response(200, json={"author_url": "https://www.youtube.com/@DumDum_channel" if vid == "AAAAAAAAAAA" else "https://www.youtube.com/@Other"})

    yt = lambda vid, title: Candidate(f"https://i.ytimg.com/vi/{vid}/hq.jpg", f"https://www.youtube.com/watch?v={vid}", "youtube.com", None, None, "t", title=title)  # noqa: E731
    a, b, c = yt("AAAAAAAAAAA", "CZ 75 test"), yt("BBBBBBBBBBB", "CZ 75 other"), yt("CCCCCCCCCCC", "Something else")  # c does not name the gun: never asked
    keys = rivals.naming_keys("CZ 75")
    cache = tmp_path / "youtube_channels.json"
    assert channels.resolve([a, b, c], keys, cache, transport=httpx.MockTransport(answer), gap=0) == 1
    assert a.credit == channels.CREDIT and b.credit == "" and c.credit == "" and len(asked) == 2
    a2 = yt("AAAAAAAAAAA", "CZ 75 test")
    assert channels.resolve([a2], keys, cache, transport=httpx.MockTransport(answer), gap=0) == 1 and len(asked) == 2  # the second time from the disk
    monkeypatch.setenv("WRF_FLAGS", "-dumdum_oembed")
    assert channels.resolve([yt("AAAAAAAAAAA", "CZ 75 test")], keys, cache, gap=0) == 0  # flag off: nothing is asked
    down = httpx.MockTransport(lambda r: httpx.Response(500))
    monkeypatch.setenv("WRF_FLAGS", "dumdum_oembed")
    assert channels.resolve([yt("DDDDDDDDDDD", "CZ 75 down")], keys, tmp_path / "x.json", transport=down, gap=0) == 0  # a failing answer is silent
