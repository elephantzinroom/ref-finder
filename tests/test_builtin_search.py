"""Built-in search (PLAN_NO_DOCKER option 4, stage 1): parsers and health, from saved engine responses (no network)."""

from pathlib import Path

import httpx

from wrf import funnel, pipeline
from wrf.providers import builtin

DATA = Path(__file__).parent / "data" / "engines"
YANDEX = (DATA / "yandex_glock.html").read_text(encoding="utf-8")
CAPTCHA = (DATA / "yandex_captcha.html").read_text(encoding="utf-8")
BING_JUNK = (DATA / "bing_unrelated.html").read_text(encoding="utf-8")
BING_OK = (DATA / "bing_glock_edited.html").read_text(encoding="utf-8")


def provider(handler, **kw):
    return builtin.BuiltinProvider(transport=httpx.MockTransport(handler), delay=0, **kw)


def test_yandex_page_is_parsed_into_candidates_with_sizes_titles_and_pages():
    c = builtin.parse_yandex(YANDEX)
    assert len(c) == 6 and all(x.source == "builtin:yandex" and x.image_url.startswith("http") for x in c)
    first = c[0]
    assert "Glock" in first.title and first.width and first.height and first.page_url.startswith("https://")
    assert first.domain and not first.domain.startswith("www.")


def test_bing_page_is_parsed_with_sizes_from_the_info_line():
    c = builtin.parse_bing(BING_OK)
    assert len(c) == 5 and c[0].image_url == "https://shop.example/glock17/0.jpg" and c[0].page_url.endswith("/page0")
    assert c[0].title.startswith("Glock 17 Gen 4") and c[0].source == "builtin:bing"
    assert c[0].width and c[0].height  # from '1300x947'-style info text


def test_unrelated_results_are_recognised_as_a_quiet_block():
    junk = builtin.parse_bing(BING_JUNK)  # the real answer a plain program got for "Glock 17": a beach in Oregon
    assert junk and not builtin.relevant(junk, "Glock 17 pistol")
    assert builtin.relevant(builtin.parse_bing(BING_OK), "Glock 17 pistol")
    assert builtin.relevant(builtin.parse_yandex(YANDEX), "Glock 17 pistol")
    assert builtin.relevant(junk, "17")  # a query without usable words cannot be judged: not blocked


def test_search_merges_engines_dedupes_and_reports_health():
    def handler(request):
        if request.url.host == "yandex.ru":
            return httpx.Response(200, text=YANDEX)
        return httpx.Response(200, text=BING_OK)

    p = provider(handler)
    got = p.search("Glock 17 pistol", pages=1)
    sources = {c.source for c in got}
    assert sources == {"builtin:yandex", "builtin:bing"} and len(got) == 11
    assert len({c.image_url for c in got}) == len(got)
    assert got[0].source != got[1].source  # round-robin between the engines
    health = p.health()
    assert health["yandex"].startswith("ok (1 requests, 6 results)") and health["bing"].startswith("ok (1 requests, 5 results)")


def test_a_captcha_skips_that_engine_for_the_rest_of_the_run_and_nothing_is_worked_around():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "yandex.ru":
            return httpx.Response(200, text=CAPTCHA)
        return httpx.Response(200, text=BING_OK)

    p = provider(handler)
    assert [c.source for c in p.search("Glock 17 pistol", pages=1)] == ["builtin:bing"] * 5
    p.search("Glock 17 pistol again", pages=1)
    assert calls.count("yandex.ru") == 1  # never asked again
    assert p.health()["yandex"].startswith("skipped for this run: captcha or block")


def test_http_429_and_unrelated_answers_also_skip_the_engine():
    def handler(request):
        return httpx.Response(429) if request.url.host == "yandex.ru" else httpx.Response(200, text=BING_JUNK)

    p = provider(handler)
    assert p.search("Glock 17 pistol", pages=1) == []
    assert p.health()["bing"].startswith("ok")  # one unrelated answer alone does not block an engine
    assert p.search("Glock 17 pistol again", pages=1) == []
    h = p.health()
    assert "HTTP 429" in h["yandex"] and "unrelated" in h["bing"]  # two in a row do


def test_site_queries_that_find_junk_are_not_a_quiet_block():
    """"SVD site:smugmug.com" finds SmugMug pages, which is no sign of a block: two of them in a row used to skip the engine for the whole run (SVD board, D4)."""
    def handler(request):
        return httpx.Response(429) if request.url.host == "yandex.ru" else httpx.Response(200, text=BING_JUNK)

    p = provider(handler)
    for site in ("smugmug.com", "rockislandauction.com", "example.org"):
        assert p.search("Glock 17 pistol", site=site, pages=1) == []
    assert p.health()["bing"].startswith("ok")  # three junk answers to site: queries: still a working engine
    assert p.search("Glock 17 pistol", pages=1) == [] and p.search("Glock 17 pistol again", pages=1) == []
    assert "unrelated" in p.health()["bing"]  # plain queries still count


def test_engine_hints_pick_our_engines_and_unknown_hints_use_both():
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(200, text=YANDEX if request.url.host == "yandex.ru" else BING_OK)

    p = provider(handler)
    p.search("Glock 17 pistol", engines="yandex images", pages=1)
    assert seen == ["yandex.ru"]
    seen.clear()
    p.search("Glock 17 pistol 2", engines="google images,duckduckgo images", pages=1)
    assert sorted(set(seen)) == ["search.brave.com", "www.bing.com", "www.startpage.com", "yandex.ru"]


def test_pages_site_keyword_and_limit():
    queries = []

    def handler(request):
        queries.append(dict(request.url.params))
        return httpx.Response(200, text=YANDEX)

    p = provider(handler, engines=("yandex",))
    out = p.search("Glock 17", site="osob.store", limit=3, pages=3)
    assert len(out) == 3 and queries[0]["text"] == "Glock 17 osob.store" and queries[0]["p"] == "0"


def test_the_run_summary_names_each_engines_health(tmp_path):
    class Fake:
        name = "builtin"

        def search(self, query, site=None, limit=50, *, engines=None, language=None, pages=None):
            return []

        def health(self):
            return {"yandex": "ok (3 requests, 80 results)", "bing": "skipped for this run: captcha or block (HTTP 429)"}

    from wrf.config import SiteList

    report = pipeline.run("Glock 17", Fake(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                          score_fn=lambda r, g: r, page_fetch=lambda u: None)
    assert report.engine_health["bing"].startswith("skipped")
    line = funnel.engine_line(report)
    assert line == "Search engines: yandex ok (3 requests, 80 results); bing skipped for this run: captcha or block (HTTP 429)."
    assert funnel.engine_line(type("R", (), {})()) == ""


def test_builtin_is_the_default_and_searxng_stays_selectable():
    from wrf import __main__ as cli

    assert cli.build_parser().parse_args(["x"]).provider == "builtin"
    assert cli.build_parser().parse_args(["x", "--provider", "searxng"]).provider == "searxng"
    provider_, score = cli.make_provider("builtin")
    assert provider_.name == "builtin" and score is None


def test_a_dropped_connection_is_retried_once_then_the_engine_is_skipped():
    calls = []

    def flaky(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("server disconnected")
        return httpx.Response(200, text=YANDEX)

    p = provider(flaky, engines=("yandex",))
    assert len(p.search("Glock 17 pistol", pages=1)) == 6 and len(calls) == 2  # the retry worked

    def dead(request):
        raise httpx.RemoteProtocolError("server disconnected")

    q = provider(dead, engines=("yandex",))
    assert q.search("Glock 17 pistol", pages=1) == []
    assert q.health()["yandex"].startswith("skipped for this run: unreachable (RemoteProtocolError)")


def test_relevance_ignores_hyphens_spaces_and_case_in_model_names():
    from wrf.models import Candidate

    def items(*titles):
        return [Candidate(f"https://x/{i}.jpg", None, "x", None, None, "t", title=t) for i, t in enumerate(titles)]

    assert builtin.relevant(items("Автомат АК-74М фото", "ak 74 rifle"), "АК74 автомат")
    assert builtin.relevant(items("CZ-75 B pistol", "cz75 sp-01"), "CZ75 pistol")
    assert not builtin.relevant(items("Harris Beach sunset", "Oregon coast"), "АК74 автомат")


def test_short_model_names_and_site_words_do_not_cause_false_blocks():
    from wrf.models import Candidate

    def items(*titles):
        return [Candidate(f"https://x/{i}.jpg", None, "x", None, None, "t", title=t) for i, t in enumerate(titles)]

    assert builtin.query_words("AK-74 close up") >= {"ak74", "close"}
    assert builtin.relevant(items("АК-74 - Википедия", "АК74М: ТТХ"), "AK-74 close up") is False  # Latin vs Cyrillic letters differ
    assert builtin.relevant(items("AK-74 rifle photo", "AK74M"), "AK-74 close up")

    def handler(request):
        return httpx.Response(200, text=YANDEX)

    p = provider(handler, engines=("yandex",))
    # a site-targeted query: the domain word must not be required in the results
    assert p.search("Glock 17 pistol", site="museum-arms.ru", pages=1)
    assert p.health()["yandex"].startswith("ok")


# ---- Startpage / Brave (stage 2). The block pages are REAL answers saved from this network; the result pages are
# SYNTHETIC, built from the documented structure of those engines (not verified against a live answer).
SP_BLOCK = (DATA / "startpage_blocked.html").read_text(encoding="utf-8")
BRAVE_429 = (DATA / "brave_429.html").read_text(encoding="utf-8")
SP_OK = ('<script>var x = {"rawImageUrl":"https://cdn.example.org/glock17.jpg","clickUrl":"https://example.org/glock-17",'
         '"title":"Glock 17 pistol","width":2000,"height":1500};</script>')
BRAVE_OK = ('<script>[{title:"Glock 17 Gen4",url:"https://example.com/g17",source:"example.com",thumbnail:{src:"x"},'
            'properties:{url:"https://example.com/g17.jpg",placeholder:"data",width:1800,height:1200}}]</script>')


def test_startpage_and_brave_parsers_read_urls_sizes_and_titles():
    sp = builtin.parse_startpage(SP_OK)
    assert sp[0].image_url.endswith("glock17.jpg") and (sp[0].width, sp[0].height) == (2000, 1500) and sp[0].domain == "example.org"
    br = builtin.parse_brave(BRAVE_OK)
    assert br[0].image_url.endswith("g17.jpg") and br[0].page_url == "https://example.com/g17" and br[0].width == 1800


def test_real_block_pages_skip_startpage_and_brave_for_the_run():
    def handler(request):
        h = request.url.host
        if h == "www.startpage.com":
            return httpx.Response(200, text=SP_BLOCK)
        if h == "search.brave.com":
            return httpx.Response(429, text=BRAVE_429)
        return httpx.Response(200, text=YANDEX)

    p = provider(handler)
    assert p.search("Glock 17 pistol", pages=1)
    h = p.health()
    assert h["startpage"].startswith("skipped") and h["brave"].startswith("skipped") and h["yandex"].startswith("ok")
    assert p.usable()


def test_usable_is_false_when_every_engine_is_blocked():
    p = provider(lambda r: httpx.Response(429, text="slow down"))
    assert p.search("Glock 17 pistol", pages=1) == []
    assert not p.usable()


def test_a_hint_naming_only_blocked_engines_falls_back_to_the_working_ones():
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(429, text="slow") if request.url.host == "www.startpage.com" else httpx.Response(200, text=YANDEX)

    p = provider(handler)
    assert p.search("Glock 17 pistol", engines="google images,startpage images", pages=1)  # blocked hint -> others answer
    seen.clear()
    assert p.search("Glock 17 pistol again", engines="google images,startpage images", pages=1)
    assert "www.startpage.com" not in seen and "yandex.ru" in seen


def test_when_every_engine_is_blocked_the_run_still_builds_a_board_and_says_why_it_is_thin(tmp_path):
    """H2 (0.21.2): Yandex answers with a captcha, Bing with unrelated results and Startpage / Brave refuse: the run ends normally and the summary says so plainly."""
    def handler(request):
        if request.url.host == "yandex.ru":
            return httpx.Response(200, text=CAPTCHA)
        if request.url.host in ("www.bing.com", "bing.com"):
            return httpx.Response(200, text=BING_JUNK)
        return httpx.Response(429)

    p = provider(handler)
    report = pipeline.run("Glock 17", p, sites=__import__("wrf").config.SiteList(sites=[]), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=lambda r, g: r,
                          expand_pages=False, upgrade_originals=False, page_fetch=lambda url: None, debug=True)
    from wrf import notices

    assert report.out_dir.is_dir()  # the run finished
    assert all(str(s).startswith("skipped") or "unrelated" in str(s) or "ok (" in str(s) for s in report.engine_health.values())
    summary = next(report.out_dir.glob("*_summary.txt")).read_text(encoding="utf-8")
    assert notices.NO_ENGINE in summary


def test_the_debug_zip_holds_exactly_the_five_files_of_the_last_run(tmp_path):
    import zipfile

    from wrf import debug_zip

    run = tmp_path / "out" / "colt-1911"
    run.mkdir(parents=True)
    (run / "colt-1911_2026-10-30_summary.txt").write_text("older", encoding="utf-8")
    import time

    time.sleep(0.05)
    for suffix in ("_summary.txt", "_debug-log.txt", "_failed-sites.txt", "_debug.csv", "_sources.csv", ".pur", "_documents.html"):
        (run / f"colt-1911_2026-10-31{suffix}").write_text("x", encoding="utf-8")
    target = debug_zip.make(run, tmp_path / "docs")
    names = sorted(zipfile.ZipFile(target).namelist())
    assert target.name == "colt-1911_2026-10-31_debug-files.zip"
    assert names == sorted(f"colt-1911_2026-10-31{s}" for s in ("_summary.txt", "_debug-log.txt", "_failed-sites.txt", "_debug.csv", "_sources.csv"))
    assert debug_zip.make(tmp_path / "nothing", tmp_path / "docs") is None


def test_a_query_is_not_paged_further_once_two_pages_in_a_row_do_not_name_the_gun():
    """(2026-11-16) The user's Magpul FDP-9 run: 533 Yandex requests, 2 % of the results named the gun."""
    from wrf.models import Candidate

    def paged(titles_by_page):
        p = provider(lambda request: httpx.Response(200, text=""), engines=("yandex",))
        asked = []

        def fetch(engine, q, page, language, check_query=None, judge=True):
            asked.append(page)
            return [Candidate(f"https://a.example/{page}_{i}.jpg", f"https://a.example/{page}", "a.example", None, None, "builtin:yandex", title=t)
                    for i, t in enumerate(titles_by_page.get(page, ["Magpul MBUS sight"]))]

        p._fetch = fetch
        return p, asked

    named = lambda c: "fdp" in c.title.lower()  # noqa: E731
    p, asked = paged({1: ["Magpul FDP-9 folded"], 2: ["ZEV FDP on the bench"]})
    p.set_name_check(named)
    p.search("Magpul FDP-9", pages=10, limit=500)
    assert asked == [1, 2, 3, 4] and p.pages_saved == 6  # pages 3 and 4 name nothing: the other six are not asked
    p, asked = paged({5: ["FDP-9 again"]})
    p.set_name_check(named)
    p.search("Magpul FDP-9", pages=10, limit=500)
    assert asked == [1, 2]
    # without the check (no gun keys) every page is asked, as before
    p, asked = paged({})
    p.search("Magpul FDP-9", pages=6, limit=500)
    assert asked == [1, 2, 3, 4, 5, 6] and p.pages_saved == 0
