"""H3: Web Archive copies of a hijacked (or dead) domain from before it was taken over."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from wrf import hijack_archive as ha, origin, pipeline_pre
from wrf.report import RunReport

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_hijack_archive as bha  # noqa: E402

SITES = {"mosin-nagant.net": {"last_good": "20250210221052", "pages": [
    ["20010302000000", "m44.html", "Mosin-Nagant Model 1944 Carbine", [["m44-left.jpg", "20010302000001"], ["m44-bayonet.jpg", "20010302000002"]]],
    ["20010304000000", "9130/index.html", "Mosin-Nagant Model 91/30 Rifle", [["9130.jpg", "20010304000001"], ["m44-left.jpg", "20010304000002"]]],
    ["20020101000000", "links.html", "Links to other sites", [["banner.jpg", "20020101000001"]]],
]}}


def test_names_need_enough_letters_or_a_number():
    assert ha.names_for("Mosin Nagant M44", None) == [["mosin", "nagant", "m", "44"]]  # "m44" and "m 44" are one name
    assert ha.names_for("M1", None) == [] and ha.names_for("AK", None) == []  # half the archive would match
    assert ha.names_for("Kar98k", None) == [["kar", "98k"]] and ha.names_for("Mosin", None) == []  # one short word alone is too general


def test_a_page_matches_by_every_word_of_a_name_in_its_title_or_path():
    names = ha.names_for("Mosin Nagant M44", None)
    assert ha.page_matches("Mosin-Nagant Model 1944 Carbine (M44)", "m44.html", names)
    assert ha.page_matches("A carbine", "mosin-nagant/m44/index.html", names)
    assert not ha.page_matches("Mosin-Nagant Model 91/30 Rifle", "9130/index.html", names)


def test_archived_copies_become_candidates_credited_as_web_archive_copies():
    cands = ha.gallery("Mosin Nagant", sites=SITES)
    assert [c.title for c in cands] == ["Mosin-Nagant Model 1944 Carbine"] * 2 + ["Mosin-Nagant Model 91/30 Rifle"]  # the repeat of m44-left.jpg and the links page are left out
    c = cands[0]
    assert c.source == "hijack-archive" and c.domain == "web.archive.org"
    assert c.image_url == "https://web.archive.org/web/20010302000001id_/http://www.mosin-nagant.net/m44-left.jpg"
    assert c.fallback_url == "https://web.archive.org/web/20010302000001id_/http://mosin-nagant.net/m44-left.jpg"  # reached without www. too
    assert c.page_url == "https://web.archive.org/web/20010302000000/http://www.mosin-nagant.net/m44.html"
    assert c.licence.startswith("Web Archive copy of mosin-nagant.net (captured 2001-03-02") and "belongs to its owner" in c.licence
    only = ha.gallery("Mosin Nagant M44", sites=SITES)
    assert {c.title for c in only} == {"Mosin-Nagant Model 1944 Carbine"}
    assert ha.gallery("Glock 17", sites=SITES) == [] and ha.gallery("Mosin Nagant", sites={}) == [] and len(ha.gallery("Mosin Nagant", sites=SITES, limit=2)) == 2


def test_the_credit_reaches_sources_csv():
    from wrf import museums

    licence, credit = museums.attribution(ha.gallery("Mosin Nagant", sites=SITES)[0])
    assert licence.startswith("Web Archive copy of mosin-nagant.net") and "Mosin-Nagant Model 1944 Carbine" in credit and "web.archive.org" in credit


def test_a_run_adds_the_copies_but_the_blocked_domain_itself_is_never_asked(monkeypatch):
    monkeypatch.setattr(ha, "load", lambda: SITES)
    report, per_query = RunReport(gun="Mosin Nagant", out_dir=Path(".")), []
    pipeline_pre.saved_and_archived(per_query, "Mosin Nagant", origin.lookup("Mosin Nagant"), SimpleNamespace(name="builtin"), None, report)
    assert report.hijack_copies == 3 and [c.source for c in per_query[-1]] == ["hijack-archive"] * 3
    fixtures = []
    pipeline_pre.saved_and_archived(fixtures, "Mosin Nagant", origin.lookup("Mosin Nagant"), SimpleNamespace(name="fixtures"), None, RunReport(gun="x", out_dir=Path(".")))
    assert not any(c.source == "hijack-archive" for lst in fixtures for c in lst)
    from wrf import blocklist

    bl = blocklist.load().with_hijacked(["mosin-nagant.net"])
    assert all(blocklist.check(c, bl) is None for c in per_query[-1])  # the archive address is not the hijacked host


# ---- the developer tool ----------------------------------------------------------------------------------------------

def test_a_page_is_judged_not_original_when_it_is_spam_emptied_or_parked():
    good = "<html><title>Mosin Nagant</title><body>" + "Rifles of the Russian army, history and photos. " * 20 + "</body></html>"
    assert bha.bad_reason(good, ["en"], "x.net") is None
    assert "emptied" in bha.bad_reason("<html><body>Hi</body></html>", ["en"], "x.net")
    wp = "<html><title>Mosin Nagant &#8211; Just another WordPress site</title><body>" + "Hello world. " * 40 + "</body></html>"
    assert "blank or parked" in bha.bad_reason(wp, ["en"], "x.net")
    shop = "<html lang='fr'><title>Découvrez pantalon robe</title><body>" + "pantalons robes pantalon robe look branché élégant " * 20 + "</body></html>"
    assert bha.bad_reason(shop, ["en"], "x.net")


def test_the_last_good_capture_is_the_one_before_the_first_spam_capture(monkeypatch):
    pages = {"20010101": "good", "20100101": "good", "20200101": "good", "20260101": "SPAM", "20270101": "SPAM"}
    monkeypatch.setattr(bha, "front_pages", lambda client, domain: [(ts, "http://x.net/") for ts in pages])
    monkeypatch.setattr(bha, "raw", lambda client, ts, url: pages[ts])
    monkeypatch.setattr(bha, "bad_reason", lambda html, langs, domain: "spam" if html == "SPAM" else None)
    monkeypatch.setattr(bha, "refine", lambda client, domain, good, bad, langs, log=print: ("20240615", "20240802"))
    got = bha.last_good_capture("x.net", client=object(), log=lambda m: None)
    assert got == {"first_good": "20010101", "last_good": "20240615", "first_bad": "20240802"}
    monkeypatch.setattr(bha, "raw", lambda client, ts, url: "SPAM")
    assert bha.last_good_capture("x.net", client=object(), log=lambda m: None)["last_good"] == ""


def test_an_archived_page_gives_its_title_and_only_the_pictures_the_archive_saved():
    html = ('<html><title> Mosin  Nagant M44 </title><body><img src="/img/a.jpg"><img src="b.gif"><img src="c.jpg">'
            '<a href="big/d.jpg">big</a><img src="gone.jpg"><img src="/img/a.jpg"></body></html>')
    saved = {"img/a.jpg", "guns/c.jpg", "guns/big/d.jpg"}
    row = bha.page_row("20010302000000", "http://www.x.net/guns/m44.html", html, saved)
    assert row == ["20010302000000", "guns/m44.html", "Mosin Nagant M44", ["img/a.jpg", "guns/c.jpg", "guns/big/d.jpg"]]  # b.gif / gone.jpg were not saved; a.jpg once
    assert bha.page_row("20010302000000", "http://www.x.net/", "<html><title>No pictures</title></html>", saved) is None
