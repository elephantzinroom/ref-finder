"""Cleanup step A5: every picture SOURCE runs its checks.

The other test files check each rule alone. These push hand-made results through the real paths, so a source that loses a check fails a test:
  * main search: pipeline_pre.hard_filters, pipeline_pre.ambiguity_gate, pipeline.source_gate, name_gate.apply, in that order;
  * the sources that join the search results (sites' own pages, museum pages, the keyless APIs, site indexes, saved pages, the archive galleries);
  * page expansion: stages.expand_pass with made-up pages and downloads, and the "must name our gun" rule after it;
  * the reference match: reference_match.extend with the reject rule of pipeline._run.
The last part states TODAY'S gaps (the table "Which checks each picture source runs" in docs/ARCHITECTURE.md): checks that page expansion does NOT run.
Closing a gap is a decision of the user (docs/CLEANUP_PLAN.md C1 to C6) and then changes exactly one test here.

No test uses the network. Test names hold no gun name and no banned word: a test's name is part of its temporary folder, and so of the picture addresses.
"""

import ast
import csv
import inspect
import io
import textwrap

import httpx
import numpy as np
from PIL import Image

from wrf import (ambiguity, api_sources, archive_index, blocklist, direct, hijack_archive, imagesafe, listings, name_gate, origin, picture_checks, pipeline, pipeline_pre, poster, reference_match,
                 rivals, runfiles, saved_pages, site_index, stages, trace)
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord, Placement, Scores
from wrf.report import RunReport

GUN = "Glock 17"
OTHER_MODEL = "Glock 19 Gen 5 review"  # a title that names another gun and not ours
REPLICA_TITLE = "Glock 17 airsoft gas blowback"  # a banned-words title (the replica list)
LISTING_PAGE = "https://shop.example/catalog/pistols/"  # a category page that names no gun


def cand(title, image="https://pics.example/photo-1.jpg", page="https://forum.example/thread/1", domain="forum.example", source="builtin", alt=""):
    return Candidate(image, page, domain, 1600, 1200, source, title=title, alt=alt)


def jpeg_bytes(seed, size=(1500, 1000)):
    rng = np.random.default_rng(seed)
    img = Image.fromarray(rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)).resize(size, Image.NEAREST)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def good_scores(recs, gun):
    for r in recs:
        r.scores.right_gun, r.scores.angle = 0.9, {"side": 0.9}
    return recs


def name_of(url):
    return url.rsplit("/", 1)[-1]


# ---- main search: the text checks before anything is downloaded ----------------------------------------------------------------------------------

def hard(c, gun=GUN):
    """One result through pipeline_pre.hard_filters: (kept, the report, the debug table's verdict for it)."""
    report = RunReport(gun=gun, out_dir=None)
    with trace.tracing(True) as tr:
        out = pipeline_pre.hard_filters([[c]], gun, blocklist.load(), report)
        verdict = dict(tr.rows.get(c.image_url, {}).get("verdict", {}))
    return bool(out[0]), report, verdict


def test_main_search_keeps_a_result_that_names_the_gun():
    kept, report, verdict = hard(cand("Glock 17 Gen 4 right side"))
    assert kept and verdict == {}
    assert (report.other_gun, report.blocked_text, report.blocked_stock, report.listing_pages) == (0, 0, 0, 0)


def test_main_search_drops_a_title_that_names_another_gun():
    kept, report, verdict = hard(cand(OTHER_MODEL))
    assert not kept and report.other_gun == 1
    assert verdict["name_rival"].startswith("DROP: title / address names another gun")


def test_main_search_drops_a_banned_words_title():
    kept, report, verdict = hard(cand(REPLICA_TITLE))
    assert not kept and report.blocked_text == 1
    assert list(verdict) == ["airsoft"]
    kept, report, verdict = hard(cand("Glock 17 anime girl wallpaper"))
    assert not kept and report.blocked_text + report.blocked_games == 1 and verdict


def test_main_search_drops_a_stock_photo_site():
    kept, report, verdict = hard(cand("Glock 17 pistol", image="https://www.shutterstock.com/image/g17.jpg", page="https://www.shutterstock.com/x", domain="shutterstock.com"))
    assert not kept and report.blocked_stock == 1 and list(verdict) == ["stock"]


def test_main_search_drops_a_category_page():
    kept, report, verdict = hard(cand("Pistols for sale", page=LISTING_PAGE, domain="shop.example"))
    assert not kept and report.listing_pages == 1
    assert "category / listing / search page" in verdict["name_rival"]


def test_main_search_drops_button_and_vector_addresses():
    for address in ("https://forum.example/icons/share-facebook.png", "https://forum.example/img/share-facebook.png", "https://forum.example/social/twitter.png",
                    "https://forum.example/logo.svg"):
        kept, report, verdict = hard(cand("Glock 17 photo", image=address))
        assert not kept, address
        # (2026-11-16) the debug table says why; the drop still has no counter
        assert list(verdict) == ["cut"] and "icon" in verdict["cut"] and (report.blocked_text, report.other_gun) == (0, 0)


def test_main_search_name_gate_drops_a_title_without_an_unknown_name():
    gun = "Vortex Zzz-9"
    where = origin.lookup(gun)
    gate = name_gate.for_gun(gun, where, False, rivals.naming_keys(gun))
    assert gate is not None and gate.mode == "unknown"
    good, bad = cand("Vortex Zzz-9 red dot"), cand("Red dot sights overview", image="https://pics.example/other.jpg")
    dropped_with = []
    out, dropped = name_gate.apply([[good, bad]], gate, on_drop=lambda c, mode: dropped_with.append((c, mode)))
    assert out == [[good]] and dropped == 1 and dropped_with == [(bad, "unknown")]


def test_main_search_name_gate_drops_a_bare_number_for_a_short_model_number():
    gate = name_gate.for_gun(GUN, origin.lookup(GUN), True, rivals.naming_keys(GUN))
    assert gate is not None and gate.mode == "short"
    good, bad = cand("Glock 17 Gen 4"), cand("Gallery page 17", image="https://pics.example/d1.jpg", page="https://blog.example/post/9", domain="blog.example")
    out, dropped = name_gate.apply([[good, bad]], gate)
    assert out == [[good]] and dropped == 1
    assert name_gate.apply([[good, bad]], None) == ([[good, bad]], 0)  # no gate (a test-double scorer, or a name that needs none): nothing is checked


def commons(title, file):
    return cand(title, source="commons-api", image=f"https://upload.wikimedia.org/x/{file}", page=f"https://commons.wikimedia.org/wiki/File:{file}", domain="commons.wikimedia.org")


def repost(image):
    return cand("Glock 19 Gen 5 pictures", image=image, page="https://mavink.com/explore/Glock-19-Gen-5", domain="mavink.com")


def gate_source(c, real_scorer=True):
    report = RunReport(gun=GUN, out_dir=None)
    with trace.tracing(True) as tr:
        out = pipeline.source_gate([[c]], GUN, rivals.naming_keys(GUN), None, real_scorer, tr, report)
        verdict = dict(tr.rows.get(c.image_url, {}).get("verdict", {}))
    return bool(out[0]), report, verdict


def test_main_search_source_gate_drops_a_commons_result_that_does_not_name_the_gun():
    kept, report, verdict = gate_source(commons("CZ Standard division handgun", "Handgun.jpg"))
    assert not kept and report.other_gun == 1 and "Commons picture" in verdict["name_rival"]
    assert gate_source(commons("Glock 17 pistol", "Glock_17.jpg"))[0]
    assert gate_source(cand("a handgun on a table"))[0]  # an engine result is not judged here
    assert gate_source(commons("CZ Standard division handgun", "Handgun.jpg"), real_scorer=False)[0]  # the gate only runs with the real scorer


def test_main_search_source_gate_drops_a_repost_page_that_names_another_model():
    kept, report, verdict = gate_source(repost("https://mavink.com/images/abc.jpg"))
    assert not kept and report.other_gun == 1 and "repost page" in verdict["name_rival"]
    assert gate_source(repost("https://cdn.example/glock-17-gen4.jpg"))[0]  # the picture's own address names ours
    assert hard(repost("https://mavink.com/images/abc.jpg"))[0]  # (the hard filters let a repost page through: only this gate judges it)


def ambiguous_run(c, strict=True, known=True):
    gun = "RG-6"
    report = RunReport(gun=gun, out_dir=None)
    if known:
        report.ambiguous, report.ambiguous_strict = ambiguity.collision_for(gun)["other"], strict
    with trace.tracing(True) as tr:
        out = pipeline_pre.ambiguity_gate([[c]], gun, origin.lookup(gun), report)
        verdict = dict(tr.rows.get(c.image_url, {}).get("verdict", {}))
    return bool(out[0]), report, verdict


def test_main_search_ambiguity_gate_drops_the_other_meaning_of_the_name():
    cable = cand("RG-6 coaxial cable 75 ohm 100 m", image="https://pics.example/cable.jpg")
    kept, report, verdict = ambiguous_run(cable)
    assert not kept and (report.other_gun, report.ambiguity_dropped) == (1, 1) and "ambiguous name" in verdict["name_rival"]
    assert not ambiguous_run(cable, strict=False)[0]  # a word of the collision list drops a title in both modes
    plain = cand("RG-6 photo", image="https://pics.example/rg6.jpg")
    assert not ambiguous_run(plain)[0] and ambiguous_run(plain, strict=False)[0]  # no weapon word, maker or local name: dropped only in the strict mode
    assert ambiguous_run(cand("RG-6 grenade launcher", image="https://pics.example/gl.jpg"))[0]
    assert ambiguous_run(cable, known=False)[0]  # a run that is not ambiguous checks nothing here


# ---- the run: the order of the checks, and the sources that join the search results before them ---------------------------------------------------

class Engine:
    """A made-up search engine that is NOT the offline fixtures provider (so the run takes its real paths), with one good result."""

    name = "images"

    def __init__(self, first, page="https://forum.example/t/1", usable=True, gun=GUN):
        self.first, self.page, self._usable, self.gun = first, page, usable, gun

    def usable(self):
        return self._usable

    def search(self, query, site=None, limit=50):
        return [Candidate(self.first.resolve().as_uri(), self.page, "forum.example", None, None, "t", title=self.gun)] if query == self.gun else []


def serve_pictures(asked):
    def handler(request):
        asked.append(str(request.url))
        return httpx.Response(200, content=jpeg_bytes(len(asked) + 10), headers={"content-type": "image/jpeg"})

    return httpx.MockTransport(handler)


def test_the_run_puts_every_source_through_the_four_text_checks_in_order(tmp_path, monkeypatch):
    first = tmp_path / "first.jpg"
    first.write_bytes(jpeg_bytes(1))

    def bad(tag):
        return Candidate(f"https://{tag}.example/pic.jpg", f"https://{tag}.example/item/1", f"{tag}.example", 1600, 1200, tag, title=REPLICA_TITLE)

    monkeypatch.setattr(direct, "run", lambda gun, where, fetch, bl, **kw: ([bad("museum-pages" if kw.get("sites") else "own-pages")], ["x.example"]))
    monkeypatch.setattr(api_sources, "run", lambda gun, where: ([bad("keyless-api")], {"commons-api": 1}))
    monkeypatch.setattr(site_index, "run", lambda gun, where, fetch=None, bl=None: ([bad("site-index")], ["idx.example"]))
    monkeypatch.setattr(saved_pages, "load", lambda gun, where=None, **kw: [saved_pages.SavedPage(tmp_path / "saved.html", "https://saved.example/p", "saved")])
    monkeypatch.setattr(saved_pages, "candidates", lambda pages: [bad("saved-page")])
    monkeypatch.setattr(archive_index, "gallery", lambda gun, where=None: ([bad("archive-gallery")], []))
    monkeypatch.setattr(hijack_archive, "gallery", lambda gun, where=None: [bad("archive-copy")])
    real_vet = pipeline_pre.vet_seeds
    monkeypatch.setattr(pipeline_pre, "vet_seeds", lambda *a, **k: (lambda q, pages, bl: (q, {"museum.example": "https://museum.example/?q={q}"}, bl))(*real_vet(*a, **k)))

    order, seen = [], {}

    def spy(name):
        real = picture_checks.CHECKS[name]

        def wrapper(cands, ctx):
            order.append(name) if name not in order else None
            seen.setdefault(name, set()).update(c.source for c in cands)
            return real(cands, ctx)

        monkeypatch.setitem(picture_checks.CHECKS, name, wrapper)

    for name in picture_checks.SOURCES["search"]:
        spy(name)

    report = pipeline.run(GUN, Engine(first, usable=False), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=good_scores,
                          page_fetch=lambda url: None, download_kwargs={"transport": serve_pictures([]), "delay": 0})

    joined = {"own-pages", "museum-pages", "keyless-api", "site-index", "saved-page", "archive-gallery", "archive-copy"}
    assert order == ["bigger_version", "icons", "banned_words", "other_gun", "listing_page", "ambiguous_name", "source_gate", "name_gate"]  # (B5) the eight checks of the main search, in this order
    assert joined <= seen["bigger_version"] and joined <= seen["banned_words"]  # every extra source is in the list BEFORE the checks ...
    assert not joined & seen["other_gun"] and not joined & seen["ambiguous_name"]  # ... and its bad result is gone after the banned-words check
    assert report.blocked_text == len(joined) and report.placed == 1


# ---- page expansion: its own list of text checks -----------------------------------------------------------------------------------------------------

def expansion(tmp_path, monkeypatch, pages, gun=GUN, ambiguous="", known=True):
    """stages.expand_pass over made-up pages: (the records it returns, the report, the picture addresses it downloaded, the debug table, the calls of the two file steps)."""
    asked: list[str] = []
    board = {"side": []}
    for n, url in enumerate(pages):
        r = ImageRecord(Candidate(f"https://first.example/{n}.jpg", url, blocklist.host_of(url), None, None, "t", title=gun), scores=Scores())
        r.placement = Placement("side", n + 1, 0.5)
        board["side"].append(r)
    report = RunReport(gun=gun, out_dir=tmp_path / "o")
    report.ambiguous, report.ambiguous_strict = ambiguous, bool(ambiguous)
    calls = {"vet_records": 0, "cut_records": 0}
    for module, name in ((imagesafe, "vet_records"), (poster, "cut_records")):
        monkeypatch.setattr(module, name, (lambda real, key: lambda *a, **k: (calls.__setitem__(key, calls[key] + 1), real(*a, **k))[1])(getattr(module, name), name))
    with trace.tracing(True) as tr:
        out = stages.expand_pass([], board, gun=gun, sites=SiteList(), bl=blocklist.load(), off=frozenset(), report=report, images_dir=tmp_path / "img", score_fn=good_scores,
                                 fetch=lambda u: pages.get(u), known_urls=set(), download_kwargs={"transport": serve_pictures(asked), "delay": 0}, keys=rivals.naming_keys(gun),
                                 check_values=dict(gun_keys=rivals.naming_keys(gun), where=origin.lookup(gun), att_board=None, real_scorer=True,
                                                   gate=name_gate.for_gun(gun, origin.lookup(gun), known, rivals.naming_keys(gun))))
        table = {name_of(k): dict(v["verdict"]) for k, v in tr.rows.items()}
    return [name_of(r.candidate.image_url) for r in out], report, [name_of(u) for u in asked], table, calls


GOOD_PAGE = "https://forum.example/t/1"


def test_expansion_takes_the_pictures_of_a_page_about_the_gun(tmp_path, monkeypatch):
    out, report, asked, _, _ = expansion(tmp_path, monkeypatch, {GOOD_PAGE: '<title>Glock 17 photos</title><a href="/a1.jpg">x</a><a href="/a2.jpg">y</a>'})
    assert out == asked == ["a1.jpg", "a2.jpg"] and report.expanded_pages == 1 and report.expanded_added == 2


def test_expansion_drops_banned_words_before_the_download(tmp_path, monkeypatch):
    html = ('<title>Glock 17 photos</title><img src="/a1.jpg" alt="Glock 17"><img src="/glock-17-airsoft-gbb.jpg" alt="Glock 17">'
            '<img src="/a3.jpg" alt="anime girl with a Glock 17">')
    out, report, asked, _, _ = expansion(tmp_path, monkeypatch, {GOOD_PAGE: html})
    assert out == asked == ["a1.jpg"]  # the picture address and the picture's own alt text are both read


def test_expansion_drops_a_page_that_names_another_gun(tmp_path, monkeypatch):
    out, report, asked, _, _ = expansion(tmp_path, monkeypatch, {"https://forum.example/t/2": f'<title>{OTHER_MODEL}</title><a href="/b1.jpg">x</a>'})
    assert out == [] and asked == [] and report.expanded_pages == 1 and report.other_gun == 1


def test_expansion_drops_a_category_page(tmp_path, monkeypatch):
    out, report, asked, _, _ = expansion(tmp_path, monkeypatch, {LISTING_PAGE: '<title>Pistols for sale</title><a href="/c1.jpg">x</a>'})
    assert out == [] and asked == [] and report.expanded_pages == 1 and report.listing_pages == 1


SEVERAL_GUNS = '<title>Pistols of the world</title><img src="/a1.jpg" alt="{ours} right side"><img src="/a2.jpg" alt="Beretta 92FS left side"><img src="/a3.jpg" alt="">'


def test_expansion_drops_a_picture_whose_own_caption_names_another_gun(tmp_path, monkeypatch):
    out, report, asked, _, _ = expansion(tmp_path, monkeypatch, {GOOD_PAGE: SEVERAL_GUNS.format(ours=GUN)})
    assert out == asked == ["a1.jpg", "a3.jpg"] and report.other_gun == 1  # the page names no gun: the caption (alt text) decides; a picture without one stays


def used_pictures(report):
    with open(runfiles.find(report.out_dir, "sources"), encoding="utf-8") as fh:
        return {name_of(row["image_url"]) for row in csv.DictReader(fh)}


def run_with_page(tmp_path, gun, html):
    first = tmp_path / "first.jpg"
    first.write_bytes(jpeg_bytes(1))
    asked: list[str] = []
    report = pipeline.run(gun, Engine(first, gun=gun), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=good_scores,
                          page_fetch=lambda url: html if "forum.example/t/1" in url else None, download_kwargs={"transport": serve_pictures(asked), "delay": 0})
    return report, [name_of(u) for u in asked]


def test_after_expansion_a_picture_must_name_the_typed_version(tmp_path):
    """The `_leak` rule of pipeline._run (after expand_pass): when a VERSION of a family was typed, a picture of an expanded page whose text does not name it is not used."""
    report, asked = run_with_page(tmp_path, "CZ 75 Compact", SEVERAL_GUNS.format(ours="CZ 75 Compact"))
    assert asked == ["a1.jpg", "a3.jpg"]  # both passed expansion's own text checks and were downloaded ...
    assert used_pictures(report) == {"first.jpg", "a1.jpg"}  # ... but the one that names no gun at all is not used


def test_after_expansion_a_picture_without_a_name_stays_when_no_version_was_typed(tmp_path):
    report, asked = run_with_page(tmp_path, GUN, SEVERAL_GUNS.format(ours=GUN))
    assert asked == ["a1.jpg", "a3.jpg"] and used_pictures(report) == {"first.jpg", "a1.jpg", "a3.jpg"}


# ---- the reference match: the reject rule of pipeline._run ------------------------------------------------------------------------------------------

def run_source():
    return ast.parse(inspect.getsource(pipeline))  # (B6) the run is a row of stage functions now: the whole module is read


def _is_reject_added(node):
    return (isinstance(node, ast.Name) and node.id == "reject_added") or (isinstance(node, ast.Attribute) and node.attr == "reject_added")


def reject_rule(gun, bl, gun_keys):
    """The reject rule of the reference match: (B5) picture_checks.reference_reject, which the run calls to make `reject_added` (checked right below)."""
    node = next(n for n in ast.walk(run_source()) if isinstance(n, ast.Assign) and any(_is_reject_added(t) for t in n.targets))
    assert ast.unparse(node.value) == "picture_checks.reference_reject(gun, s.bl, gun_keys)"
    return picture_checks.reference_reject(gun, bl, gun_keys)


def test_the_run_hands_its_reject_rule_to_both_reference_matches():
    calls = [n for n in ast.walk(run_source()) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "extend"
             and isinstance(n.func.value, ast.Name) and n.func.value.id == "reference_match"]
    assert len(calls) == 2  # before page expansion and after it
    for call in calls:
        assert [k.arg for k in call.keywords if k.arg == "reject" and _is_reject_added(k.value)] == ["reject"]


def looks_alike(title, n, page="https://forum.example/thread/2", domain="forum.example"):
    vector = np.zeros(8, dtype=np.float32)
    vector[0] = 1.0
    return ImageRecord(cand(title, image=f"https://pics.example/{n}.jpg", page=page, domain=domain), scores=Scores(right_gun=0.9), embedding=vector)


def test_reference_match_never_adds_what_the_text_checks_would_drop():
    keys = rivals.naming_keys(GUN)
    named = [looks_alike(f"Glock 17 photo {n}", f"named{n}") for n in range(5)]  # the references: pictures whose title names the gun
    plain = looks_alike("a pistol on a table", "plain")
    other_model = looks_alike(OTHER_MODEL, "g19")
    replica = looks_alike("airsoft pistol gas blowback", "gbb")
    category = looks_alike("Pistols for sale", "c1", page=LISTING_PAGE, domain="shop.example")
    pin = looks_alike("Pin on handguns", "pin", page="https://www.pinterest.com/pin/1/", domain="pinterest.com")
    records = named + [plain, other_model, replica, category, pin]

    def is_named(r):
        return rivals.names_ours(rivals.candidate_text(r.candidate), keys)

    report = RunReport(gun=GUN, out_dir=None)
    evidence = reference_match.extend(is_named, records, report, reject=reject_rule(GUN, blocklist.load(), keys))
    assert report.similar_added == 1 and evidence(plain) and all(evidence(r) for r in named)
    assert not evidence(other_model) and not evidence(replica) and not evidence(category) and not evidence(pin)

    unchecked = RunReport(gun=GUN, out_dir=None)
    reference_match.extend(is_named, records, unchecked, reject=None)
    assert unchecked.similar_added == 5  # without the rule every look-alike would count as a picture of the gun


def test_the_table_of_checks_per_source_is_what_was_agreed():
    """(B5) THE table. A change here changes which pictures are kept: it needs the user's decision (docs/CLEANUP_PLAN.md C1 to C6) and then this test changes with it."""
    assert picture_checks.SOURCES == {
        "search": ("bigger_version", "icons", "banned_words", "other_gun", "listing_page", "ambiguous_name", "source_gate", "name_gate"),
        "expansion_found": ("bigger_version", "icons", "banned_words"),  # icons: C2, approved 2026-11-14
        "expansion_download": ("other_gun", "listing_page", "ambiguous_name", "source_gate", "name_gate"),  # the last three: C3 to C5, 2026-11-14
        "originals": ("banned_words",),
    }
    assert picture_checks.QUIET == ("expansion_found", "expansion_download", "originals") and picture_checks.UNCOUNTED == ("expansion_found", "originals")
    assert all(name in picture_checks.CHECKS for names in picture_checks.SOURCES.values() for name in names)
    assert pipeline_pre.HARD_FILTERS == picture_checks.SOURCES["search"][:5]


# ---- today's gaps: checks that page expansion does NOT run (each line of the table in docs/ARCHITECTURE.md) -----------------------------------------
# Every test below states today's behaviour on purpose. Closing a gap (cleanup plan C1 to C6) is the user's decision and changes one of them.

def test_expansion_runs_the_button_and_vector_address_filter(tmp_path, monkeypatch):
    """(C2, approved 2026-11-14) share / social buttons and vector files of an expanded page are not downloaded, as in the main search."""
    html = ('<title>Glock 17 photos</title><a href="/a1.jpg">x</a><a href="/icons/share.png">i</a><a href="/img/share-facebook.png">s</a>'
            '<a href="/social/twitter.png">t</a><img src="/img/pic.svg">')
    out, _, asked, _, _ = expansion(tmp_path, monkeypatch, {GOOD_PAGE: html})
    assert out == asked == ["a1.jpg"]  # (a plain icon address was skipped before too, by the page reader's own rule expand_page._JUNK)


def test_expansion_does_not_ask_for_a_visitor_counter(tmp_path, monkeypatch):
    """(approved 2026-11-14) Yandex's visitor counter on an expanded page is not a picture: it is not asked for at all."""
    html = '<title>Glock 17 photos</title><a href="/a1.jpg">x</a><img src="https://mc.yandex.ru/watch/87750640"><img src="//mc.yandex.com/watch/1">'
    out, _, asked, _, _ = expansion(tmp_path, monkeypatch, {GOOD_PAGE: html})
    assert out == asked == ["a1.jpg"]


def test_expansion_runs_the_ambiguity_gate(tmp_path, monkeypatch):
    """(C3, 2026-11-14) a page of the other meaning of an ambiguous name is not downloaded from, as in the main search."""
    out, _, asked, _, _ = expansion(tmp_path, monkeypatch, {"https://shop.example/item/5": '<title>RG-6 coaxial cable 75 ohm</title><a href="/e1.jpg">x</a>'},
                                    gun="RG-6", ambiguous="coaxial cable")
    assert out == asked == []


def test_expansion_runs_the_source_gate(tmp_path, monkeypatch):
    """(C5, 2026-11-14) a repost page that names another model: its picture must name ours, as in the main search."""
    out, report, asked, _, _ = expansion(tmp_path, monkeypatch, {"https://mavink.com/explore/Glock-19-Gen-5": '<title>Glock 19 Gen 5 pictures</title><a href="https://cdn.example/abc.jpg">x</a>'})
    assert out == asked == [] and report.other_gun >= 1


def test_expansion_runs_the_name_gate(tmp_path, monkeypatch):
    """(C4, 2026-11-14) the name gate for short-number and unknown names, as in the main search."""
    out, _, asked, _, _ = expansion(tmp_path, monkeypatch, {"https://blog.example/post/9": '<title>Gallery page 17</title><a href="/d1.jpg">x</a>'})
    assert out == asked == []  # a bare "17" (short-number rule)
    out, _, asked, _, _ = expansion(tmp_path, monkeypatch, {"https://blog.example/post/3": '<title>Red dot sights overview</title><a href="/f1.jpg">x</a>'}, gun="Vortex Zzz-9", known=False)
    assert out == asked == []  # a title without an unknown name
    out, _, asked, _, _ = expansion(tmp_path, monkeypatch, {GOOD_PAGE: '<title>Glock 17 photos</title><a href="/a1.jpg">x</a>'})
    assert out == asked == ["a1.jpg"]  # a page that names the gun passes all three


def test_expansion_runs_the_file_safety_helper_and_gap_not_the_poster_cut(tmp_path, monkeypatch):
    """(C1, approved 2026-11-13) pictures of expanded pages go through the file-safety step of the main search; the poster cut is still a gap (C6)."""
    out, _, asked, _, calls = expansion(tmp_path, monkeypatch, {GOOD_PAGE: '<title>Glock 17 photos</title><a href="/a1.jpg">x</a>'})
    assert out == ["a1.jpg"] and calls == {"vet_records": 1, "cut_records": 0}  # (the main search calls both in pipeline_get.download_and_check)


def test_expansion_refuses_an_unsafe_file_and_says_so(tmp_path, monkeypatch):
    """(C1) a file the safety step refuses is not used, is counted, and the debug table says why."""
    real = imagesafe.vet_records

    def refuse_all(records, clean=True):
        kept, refused, used = real(records, clean)
        return [], refused + [(r, "too many pixels") for r in kept], used

    monkeypatch.setattr(imagesafe, "vet_records", refuse_all)
    out, report, asked, table, _ = expansion(tmp_path, monkeypatch, {GOOD_PAGE: '<title>Glock 17 photos</title><a href="/a1.jpg">x</a>'})
    assert asked == ["a1.jpg"] and out == [] and report.unsafe_files == 1
    assert table["a1.jpg"]["size"] == "DROP: file check: too many pixels"


def test_the_main_search_runs_the_file_safety_helper_and_the_poster_cut(tmp_path, monkeypatch):
    first = tmp_path / "first.jpg"
    first.write_bytes(jpeg_bytes(1))
    calls = []
    for module, name in ((imagesafe, "vet_records"), (poster, "cut_records")):
        monkeypatch.setattr(module, name, (lambda real, key: lambda *a, **k: (calls.append(key), real(*a, **k))[1])(getattr(module, name), name))
    pipeline.run(GUN, Engine(first), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=good_scores, page_fetch=lambda url: None,
                 download_kwargs={"transport": serve_pictures([]), "delay": 0})
    assert calls == ["vet_records", "cut_records"]


def test_gap_expansion_text_drops_leave_no_line_in_the_debug_table(tmp_path, monkeypatch):
    pages = {GOOD_PAGE: '<title>Glock 17 photos</title><a href="/a1.jpg">x</a><a href="/glock-17-airsoft-gbb.jpg">y</a>',
             "https://forum.example/t/2": f'<title>{OTHER_MODEL}</title><a href="/b1.jpg">x</a>',
             LISTING_PAGE: '<title>Pistols for sale</title><a href="/c1.jpg">x</a>'}
    out, report, asked, table, _ = expansion(tmp_path, monkeypatch, pages)
    assert out == asked == ["a1.jpg"]
    assert table == {"a1.jpg": {}}  # the three dropped pictures are not in the debug table at all (the main search writes the reason of each: the tests above)
    assert (report.other_gun, report.listing_pages) == (1, 1)  # the summary counts the other-gun and listing drops ...
    assert (report.blocked_text, report.blocked_games, report.blocked_stock) == (0, 0, 0)  # ... but not the banned-words drop of expansion


def test_a_guns_ru_member_photo_is_not_an_icon():
    """(2026-11-16, the 1P21 Minuta run) forum.guns.ru keeps every member photo under /forums/icons/forum_pictures/: all 27 named pictures were thrown away."""
    from wrf.picture_checks import ICON_URL

    assert not ICON_URL.search("https://i3.guns.ru/forums/icons/forum_pictures/005833/5833542.jpg")
    assert not ICON_URL.search("https://i3.guns.ru/forums/icons/forum_pictures/019516/thm/19516184.jpg")
    assert ICON_URL.search("https://i3.guns.ru/forums/icons/smile.gif") and ICON_URL.search("https://forum.example/icons/share-facebook.png")
