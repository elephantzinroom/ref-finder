"""Add-on AA (0.26.1): Internet Archive drawings and manuals, Wayback only for dead addresses, the scope limits."""

import json

import httpx

from wrf import api_sources, archive_docs, origin


def _api(handler):
    return api_sources.Api(httpx.MockTransport(handler), gap=0)


def test_documents_naming_the_gun_are_found_with_their_rights_and_a_readable_name():
    def handler(req: httpx.Request) -> httpx.Response:
        if "advancedsearch" in str(req.url):
            return httpx.Response(200, json={"response": {"docs": [
                {"identifier": "colt1911manual", "title": "Colt 1911 armorer's manual"},
                {"identifier": "colt1911pricelist", "title": "Colt 1911 price list 1930"},
                {"identifier": "elsewhere", "title": "Browning Hi-Power blueprint"},
                {"identifier": "colt1911jig", "title": "Colt 1911 80% lower jig plans"}]}})
        if "/metadata/colt1911manual" in str(req.url):
            return httpx.Response(200, json={"metadata": {"title": "Colt 1911 armorer's manual", "licenseurl": "https://creativecommons.org/publicdomain/mark/1.0/"},
                                             "files": [{"name": "m.pdf", "format": "Text PDF", "size": "1000"}, {"name": "m.epub", "format": "EPUB", "size": "10"}]})
        return httpx.Response(404)

    docs = archive_docs.find("Colt 1911", origin.lookup("Colt 1911"), _api(handler))
    assert [d.item for d in docs] == ["colt1911manual"]
    d = docs[0]
    assert d.url == "https://archive.org/download/colt1911manual/m.pdf" and d.kind == "armorer's manual"
    assert "publicdomain" in d.rights and archive_docs.RIGHTS[d.url] == d.rights and archive_docs.TITLES[d.url] == "Colt 1911 - armorer's manual"


def test_the_scope_limits_and_the_catalogue_rule():
    for bad in ("Glock 80% lower jig", "AR-15 full auto conversion guide", "suppressor build plans", "3D printed pistol STL files", "Mauser price list"):
        assert archive_docs.OUT_OF_SCOPE.search(bad) or archive_docs.NOT_A_MANUAL.search(bad), bad
    assert not archive_docs.OUT_OF_SCOPE.search("Mauser C96 exploded parts diagram")


def test_the_wayback_machine_is_asked_only_about_gone_addresses_on_sites_that_have_not_blocked_us():
    failed = {"https://maker.example/a.pdf": 404, "https://maker.example/b.pdf": 403, "https://blocked.example/c.pdf": 404, "https://maker.example/d.pdf": 410, "https://maker.example/e.html": 404}
    assert archive_docs.dead_known(failed, {"blocked.example"}, set()) == ["https://maker.example/a.pdf", "https://maker.example/d.pdf"]

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[["timestamp", "original"], ["20190101000000", "https://maker.example/a.pdf"]])

    assert archive_docs.wayback_copy("https://maker.example/a.pdf", _api(handler)) == "https://web.archive.org/web/20190101000000id_/https://maker.example/a.pdf"
    assert archive_docs.wayback_copy("https://maker.example/a.pdf", _api(lambda r: httpx.Response(200, json=[["timestamp", "original"]]))) is None


def test_the_flag_is_on_since_0_27_one_edit_switches_it_off_and_a_failing_source_changes_nothing(monkeypatch):
    from wrf import source_flags

    monkeypatch.delenv("WRF_FLAGS", raising=False)
    assert source_flags.enabled("archive_docs")
    monkeypatch.setenv("WRF_FLAGS", "-archive_docs")
    assert not source_flags.enabled("archive_docs")
    assert archive_docs.find("Colt 1911", origin.lookup("Colt 1911"), _api(lambda r: httpx.Response(500))) == []


def test_every_name_the_manual_numbers_and_the_home_languages_are_searched():
    qs = archive_docs.queries("M1 Garand", origin.lookup("M1 Garand"))
    assert 2 <= len(qs) <= archive_docs.MAX_QUERIES
    assert all("M1 Garand" in q or "TM 9-1005-222" in q for q in qs)
    assert any('title:("Garand")' in q or 'title:("M1 rifle")' in q for q in qs)  # more than the first two names
    assert any(q.startswith('(title:("TM 9-1005-222")') for q in qs)  # the official numbers stand alone
    ak = archive_docs.queries("AK-47", origin.lookup("AK-47"))
    assert any("наставление" in q for q in ak)  # the gun's own language


def test_us_government_manuals_are_public_domain_and_others_say_what_the_item_says():
    gov = {"creator": "United States. Department of the Army"}
    assert "public domain" in archive_docs.rights_of(gov, "TM9-1005-222-12", "TM 9-1005-222-12 Rifle")
    assert archive_docs.rights_of({"licenseurl": "https://x/y"}, "abc", "Some manual") == "archive.org/abc: https://x/y"
    assert archive_docs.rights_of({}, "abc", "Some manual") == "archive.org/abc: rights not stated"


def test_file_name_titles_other_makes_and_manual_numbers():
    keys = archive_docs.rivals.naming_keys("Colt 1911")
    ok = lambda t, **kw: archive_docs.accepted({"identifier": "i", "title": t, **kw}, "Colt 1911", keys, ["FM 23-35"], "colt 1911 colt")  # noqa: E731
    assert ok("FM 23-35 Automatic Pistol, Caliber .45 M1911 And M1911A1 1940")
    assert not ok("User's Manual: Dan Wesson 1911")
    assert not ok("Colt Wwi Reproduction Pistol Model M1911")
    assert not ok("hitachi_chassis-1911_manual")
    assert not ok("Colt 1911 price list 1930")
    assert ok("Parts and drawings", subject=["Colt 1911", "blueprint"])


def test_a_run_whose_time_limit_came_first_gets_a_short_grace_for_the_documents():
    from wrf import runctl

    c = runctl.RunControl(budget=0.0)
    assert c.stop_requested() and c.reason == "time budget used up"
    assert c.grace(30) and not c.stop_requested()
    c.cancel("stopped by the user")
    assert not c.grace(30)  # Stop is final


def test_each_phase_has_its_own_share_of_the_time_budget():
    from wrf import runctl

    c = runctl.RunControl(budget=1000.0)
    assert not c.phase_over("search") and not c.stop_requested("search")
    c.started -= 600  # 600 s in: past the search's 55 %, not past the download's 75 %
    assert c.phase_over("search") and c.stop_requested("search") and not c.stop_requested("download") and not c.stop_requested()
    c.started -= 250  # 850 s: the download and expansion shares are over too, the whole budget is not
    assert c.stop_requested("download") and c.phase_over("expand") and not c.cancelled
    assert not c.phase_over("no-such-phase")  # an unknown phase has the whole budget
