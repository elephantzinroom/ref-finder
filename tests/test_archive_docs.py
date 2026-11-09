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


def test_the_flag_is_off_by_default_and_a_failing_source_changes_nothing():
    from wrf import source_flags

    assert not source_flags.enabled("archive_docs")
    assert archive_docs.find("Colt 1911", origin.lookup("Colt 1911"), _api(lambda r: httpx.Response(500))) == []
