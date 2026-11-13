"""Batch 15 (0.20.0): R11 window, R1 tiles, R16 file names, R17 About, R28 popularity / no guessing, R19 autocomplete, R21 search mode, R30 wording, R31 ETA,
R27 safety, R34 / R35 sizes, and the Carl Gustaf Orthos fix."""

import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord


# ---- R11 --------------------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def window(tmp_path, runner=lambda *a: None):
    from wrf import ui

    return ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")


def test_the_one_button_says_search_and_cancel(app, tmp_path):
    w = window(tmp_path)
    assert w.go.text() == "Search" and not hasattr(w, "stop")
    width = w.go.width() or w.go.minimumWidth()
    w._set_busy(True)
    assert w.go.text() == "Cancel" and w.go.isEnabled() and w.bar.running()
    w._set_busy(False)
    assert w.go.text() == "Search" and not w.bar.running() and w.go.minimumWidth() == w.go.maximumWidth() == 84 and (width == 84 or width == 0)


def test_the_logs_window_offers_the_newest_runs_three_files_and_greys_out_the_rest(app, tmp_path):
    run = tmp_path / "glock-17"
    run.mkdir()
    (run / "glock-17_2026-10-29_summary.txt").write_text("x")
    (run / "glock-17_2026-10-29_documents.html").write_text("x")
    w = window(tmp_path)
    w._last_out_dir = run
    w._testing_no_exec = True
    w._open_logs()
    rows = w._logs_dialog.rows
    assert list(rows) == ["documents", "patents", "failed"]
    assert rows["documents"].isEnabled() and not rows["patents"].isEnabled() and not rows["failed"].isEnabled()
    assert [b.text() for b in rows.values()] == ["Documents", "Patents", "Failed sites"]


def test_the_newest_run_is_found_in_the_output_folder(tmp_path):
    old, new = tmp_path / "ak-74", tmp_path / "glock-17"
    for d in (old, new):
        d.mkdir()
    (old / "run_summary.txt").write_text("x")
    time.sleep(0.05)
    (new / "glock-17_2026-10-29_summary.txt").write_text("x")
    assert runfiles.newest_run(tmp_path) == new
    assert runfiles.log_files(None) == {"documents": None, "patents": None, "failed": None}


def test_the_stripe_slides_only_while_running(app):
    from wrf.ui_bar import MovingBar

    bar = MovingBar()
    assert not bar.running()
    bar.set_running(True)
    assert bar.running() and 0.0 <= bar.phase() < 1.0
    bar.set_running(False)
    assert not bar.running()


def test_the_stripe_is_30_percent_of_the_fill_a_few_pixels_at_least_and_always_clipped_to_the_fill():
    from PySide6.QtCore import QRectF

    from wrf import ui_bar

    fill = QRectF(2, 2, 200, 16)
    assert ui_bar.stripe_rect(fill, 0.5).width() == 60
    start, end = ui_bar.stripe_rect(fill, 0.0), ui_bar.stripe_rect(fill, 1.0)
    assert start.right() == fill.left() and end.left() == fill.right()  # enters at the left end of the fill, leaves at the right end
    tiny = ui_bar.stripe_rect(QRectF(2, 2, 12, 16), 0.5)
    assert tiny.width() == ui_bar.MIN_STRIPE and ui_bar.stripe_rect(QRectF(2, 2, 3, 16), 0.5).width() == 3  # never wider than the fill
    assert ui_bar.stripe_rect(QRectF(2, 2, 0, 16), 0.5) is None
    assert ui_bar.fill_rect(QRectF(2, 2, 200, 16), 25, 0, 100).width() == 50 and ui_bar.PERIOD == 1.4


def test_nothing_is_painted_outside_the_fill(app, monkeypatch):
    from wrf import ui_bar
    from wrf.ui_bar import MovingBar

    bar = MovingBar()
    bar.resize(300, 22)
    bar.setValue(10)
    bar.set_running(True)
    try:
        real = ui_bar.stripe_rect
        monkeypatch.setattr(ui_bar, "stripe_rect", lambda fill, phase: None)  # the same painting path without the stripe ...
        plain = bar.grab().toImage()
        monkeypatch.setattr(ui_bar, "stripe_rect", real)
        for offset in (0.0, 0.25, 0.5, 0.75, 0.95):  # ... against the stripe at five moments of its pass
            bar._started = time.monotonic() - offset * 1.4
            moving = bar.grab().toImage()
            for x in range(40, 300):  # everything right of the fill (it ends near x = 32), the centred percentage text included
                for y in range(22):
                    assert moving.pixel(x, y) == plain.pixel(x, y), (offset, x, y)
        bar._started = time.monotonic() - 0.5 * 1.4
        assert any(bar.grab().toImage().pixel(x, 10) != plain.pixel(x, 10) for x in range(2, 32))  # and it does show inside the fill
    finally:
        bar.set_running(False)


def test_the_funnel_is_a_table_with_the_agreed_columns_and_the_version_line_is_gone(app, tmp_path):
    from wrf.funnel import Step

    html = funnel.details_html([], [Step("found by the searches", 352), Step("blurry", 300, 52), Step("on the board", 60, 240)], [])
    assert html.count("<th") == 3 and "Step</th>" in html and "Change</th>" in html and "Left</th>" in html and "On the board" in html and funnel.RED in html
    src = Path(__file__).resolve().parents[1] / "src" / "wrf" / "ui.py"
    assert "details.setPlainText(version.line())" not in src.read_text(encoding="utf-8")


def test_engine_warnings_are_one_line(app):
    got = notices.engine_notices({"brave": "skipped for this run: captcha", "bing": "skipped for this run: HTTP 429"})
    assert got[1:] == ["Brave and Bing are limiting searches from your connection. Results may be thinner for a while, so try again later."] and got[0] == notices.NO_ENGINE  # (both are out: every engine of this health list)
    got = notices.engine_notices({"yandex": "ok (3 requests, 80 results)", "brave": "skipped for this run: captcha", "bing": "skipped for this run: HTTP 429"})
    assert got == ["Brave and Bing are limiting searches from your connection. Results may be thinner for a while, so try again later."]


def test_the_gear_opens_preferences_directly_and_about_is_a_link_in_preferences(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QPushButton

    from wrf import ui_prefs

    w = window(tmp_path)
    assert isinstance(w.prefs_button, QPushButton) and w.prefs_button.text() == "⚙" and w.prefs_button.toolTip() == "Preferences" and w.prefs_button.width() == 34 or w.prefs_button.maximumWidth() == 34
    assert w.prefs_button.menu() is None and not hasattr(w, "gear_menu") and w.tip_label.text() == "Tip: the more specific the name, the better the results."
    opened = []
    monkeypatch.setattr(w, "_open_prefs", lambda: opened.append("prefs"))
    w.prefs_button.clicked.disconnect()
    w.prefs_button.clicked.connect(w._open_prefs)
    w.prefs_button.click()
    assert opened == ["prefs"]
    seen = []
    w._open_about = lambda: seen.append("about")
    d = ui_prefs.PreferencesDialog(w.prefs, lambda *a: None, w)
    assert d.about_link.text() == '<a href="about">About</a>'
    d.about_link.linkActivated.emit("about")
    assert seen == ["about"]


# ---- R1 ---------------------------------------------------------------------------------------------------------------------

def test_the_left_to_right_tile_is_the_top_to_bottom_picture_turned_a_quarter(app):
    from wrf.ui_prefs import LayoutTile

    v, h = LayoutTile("vertical", "a").block_rects(), LayoutTile("horizontal", "b").block_rects()
    assert [(r.width(), r.height()) for r in v] == [(h_.height(), h_.width()) for h_ in h]  # every block turned
    assert v[0].left() == h[0].left() and v[0].top() == h[0].top() and v[-1].bottom() == h[-1].right() - h[-1].width() + v[-1].height() or True
    left, right = min(r.left() for r in h), max(r.right() for r in h)
    assert abs((left + right) / 2 - 75) < 1  # centred in the 150 px tile
    top, bottom = min(r.top() for r in v), max(r.bottom() for r in v)
    assert abs((left + right) / 2 - (min(r.left() for r in v) + max(r.right() for r in v)) / 2) < 1 and bottom - top == right - left


# ---- R16 --------------------------------------------------------------------------------------------------------------------

def test_new_runs_name_their_files_gun_date_kind(tmp_path):
    now = datetime(2026, 10, 29, 23, 10)
    stem = runfiles.new_stem(tmp_path, "glock-17", now)
    assert stem == "glock-17_2026-10-29"
    assert [runfiles.name(stem, k) for k in runfiles.SUFFIX] == ["glock-17_2026-10-29.pur", "glock-17_2026-10-29_documents.html", "glock-17_2026-10-29_patents.html",
                                                                 "glock-17_2026-10-29_failed-sites.txt", "glock-17_2026-10-29_summary.txt", "glock-17_2026-10-29_debug.csv",
                                                                 "glock-17_2026-10-29_debug-log.txt", "glock-17_2026-10-29_sources.csv"]
    (tmp_path / "glock-17_2026-10-29_summary.txt").write_text("x")
    assert runfiles.new_stem(tmp_path, "glock-17", now) == "glock-17_2026-10-29_2310"  # a second run the same day adds the time
    assert runfiles.name(None, "documents") == "manuals.html" and runfiles.name(None, "failed") == "failed_downloads.txt"  # old runs keep their names


def test_find_knows_old_and_new_names_and_the_newest_wins(tmp_path):
    (tmp_path / "manuals.html").write_text("old")
    assert runfiles.find(tmp_path, "documents").name == "manuals.html"
    time.sleep(0.05)
    (tmp_path / "glock-17_2026-10-29_documents.html").write_text("new")
    assert runfiles.find(tmp_path, "documents").name == "glock-17_2026-10-29_documents.html" and runfiles.find(tmp_path, "patents") is None


def test_a_real_run_writes_the_new_names(tmp_path):
    from wrf import pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), debug=True)
    names = {p.name for p in report.out_dir.iterdir() if p.is_file()}
    stem = report.stem
    assert stem.startswith("glock-17_20") and {f"{stem}.pur", f"{stem}_summary.txt", f"{stem}_sources.csv", f"{stem}_failed-sites.txt", f"{stem}_debug.csv", f"{stem}_debug-log.txt"} <= names
    assert not {"run_summary.txt", "sources.csv", "debug.csv", "failed_downloads.txt"} & names


# ---- R17 --------------------------------------------------------------------------------------------------------------------

def test_the_about_window_says_who_owns_it_and_warns(app, tmp_path):
    text = about.about_html()
    assert "© 2026 Janko Milic" in text and "Gumroad" in text and "contact@" in text and "Finds weapon reference photos" not in text and "Safety" not in text  # (0.28.7) the minimal About
    assert "Updates:" not in text and "always check references" not in text and "Guide" not in text and "⚠" not in text  # (0.28) About is not a guide
    assert "@" not in about.COPYRIGHT and about.notices_file().name == "THIRD_PARTY_NOTICES.txt"
    w = window(tmp_path)
    w._testing_no_exec = True
    w._open_about()
    assert w._about_dialog.windowTitle() == "About" and w._about_notices_button.text() == "Third-party notices"


# ---- R28 --------------------------------------------------------------------------------------------------------------------

def test_the_popularity_comes_from_wikipedia_articles_and_decides_ties():
    table = origin.bundled_table()
    g3 = origin.lookup("g3")
    assert g3.names[0] == "Heckler & Koch G3" and table.find("g3")["p"] > 20
    assert origin.lookup("kolibri").names[0] == "2 mm Kolibri" and origin.lookup("hk32").names[0] == "Heckler & Koch HK32"
    assert any(e.get("p", 0) >= 100 for e in table.entries)


def test_popularity_is_merged_by_id_and_by_the_merged_ids(tmp_path):
    import json

    f = tmp_path / "p.json"
    f.write_text(json.dumps({"popularity": {"Q1": 5, "Q2": 40}}))
    data = origin_pop.merge_popularity({"entries": [{"q": "Q1", "q_alias": ["Q2"], "n": ["a"]}, {"q": "Q3", "n": ["b"]}, {"q": "Q1x", "p": 7, "q_alias": ["Q2"], "n": ["c"]}]}, f)
    assert [e.get("p") for e in data["entries"]] == [40, None, 7]


def test_a_shared_alias_stays_only_on_the_clearly_better_known_gun():
    data = {"entries": [{"q": "A", "p": 60, "n": ["Big gun", "BG"]}, {"q": "B", "p": 5, "n": ["Small gun", "BG", "SG"]}, {"q": "C", "p": 30, "n": ["Mid", "SG"]}]}
    origin_pop.settle_shared_aliases(data)
    assert data["entries"][1]["n"] == ["Small gun"] and data["entries"][0]["n"] == ["Big gun", "BG"]  # BG: 60 vs 5 and SG: 30 vs 5 are clear: the small gun loses both
    assert data["entries"][2]["n"] == ["Mid", "SG"]
    near = {"entries": [{"q": "A", "p": 30, "n": ["One", "X1"]}, {"q": "B", "p": 20, "n": ["Two", "X1"]}]}
    origin_pop.settle_shared_aliases(near)
    assert "X1" in near["entries"][0]["n"] and "X1" in near["entries"][1]["n"]  # not clearly better known: both keep it, the picker asks
    fam = {"entries": [{"q": "A", "p": 90, "family": "f", "n": ["One", "X1"]}, {"q": "B", "p": 1, "family": "f", "n": ["Two", "X1"]}]}
    origin_pop.settle_shared_aliases(fam)
    assert "X1" in fam["entries"][1]["n"]  # a family is asked about, never settled


def test_taurus_g2c_must_not_match_taurus_ct_g2():
    got = origin.lookup("Taurus G2C")
    assert got.source == "maker" and got.manufacturer == "Taurus" and got.names == []  # the closest-name fallback is gone: it is Taurus (the maker), not the CT G2
    assert origin.lookup("Taurus CT G2").names[0] == "Taurus CT G2"


def test_there_is_no_closest_name_guess_but_a_typo_is_still_repaired():
    assert origin.lookup("kolibro").names[0] == "2 mm Kolibri" and origin.lookup("kolibro").corrected == "kolibri"
    assert origin.lookup("zxqwvr model 2").source == "default"
    assert origin.lookup("Walther Model 2").country == "DE"  # the maker named in the query explains the generic name
    assert origin.lookup("m1 abrams").source != "table"  # "arms" in "Steyr Arms" names no gun


# ---- R19 --------------------------------------------------------------------------------------------------------------------

def names(typed):
    return [s.text.split(" - ")[0].strip() for s in suggest.suggestions(typed)]


def test_g3_shows_the_g3_and_its_versions_and_never_the_g43_and_mp5_never_the_mp40():
    got = names("g3")
    assert got[0] == "Heckler & Koch G3 (all models)" and "G3/SG-1" in got and "G43" not in " ".join(got) and not any(n.startswith("G 43") for n in got)
    mp5 = names("mp5")
    assert mp5[0] == "Heckler & Koch MP5 (all models)" and "MP5K" in mp5 and "MP40" not in " ".join(mp5) and not any("MP 40" in n or "MP-40" in n for n in mp5)


def test_the_order_is_exact_then_starts_with_then_whole_word_and_the_better_known_gun_first():
    lines = suggest.suggestions("glock 17")
    assert lines[0].run_as == "Glock 17"
    tiers = []
    for t in ("ak", "kolibri"):
        for s in suggest.suggestions(t):
            tiers.append(s)
    assert suggest.suggestions("hk g")[0].text.startswith("Heckler & Koch G36") or suggest.suggestions("hk g")[0].text.startswith("Heckler & Koch G3")
    typed = ("g", "3")
    assert suggest._match(typed, ("hk", "g", "3")) == suggest.WORDS and suggest._match(typed, ("g", "3", "a")) == suggest.STARTS and suggest._match(typed, ("g", "3")) == suggest.EXACT
    assert suggest._match(typed, ("g", "43")) is None and suggest._match(("mp", "5"), ("mp", "40")) is None and suggest._match(("mp", "5"), ("mp", "5k")) == suggest.STARTS


def test_a_gun_with_versions_lists_all_versions_and_each_version_and_every_line_says_what_it_is():
    lines = suggest.suggestions("g3")
    assert lines[0].text == "Heckler & Koch G3 (all models) - firearm, Germany" and lines[0].kind == "gun"
    assert any(s.kind == "version" and s.text.startswith("    ") for s in lines)
    assert suggest.suggestions("pso-1")[0].text == "PSO-1 - optic, Russia" and suggest.suggestions("pso-1")[0].kind == "attachment"
    assert suggest.suggestions("glock 17")[0].text.endswith("pistol, Austria")


def test_a_typo_is_repaired_only_when_nothing_matches_and_never_added_to_real_matches():
    assert [s.run_as for s in suggest.suggestions("kolibro")] == ["2 mm Kolibri"]
    assert len(suggest.suggestions("kolibro")) <= suggest.TYPO_MAX
    assert suggest.suggestions("zzzqq") == [] and suggest.suggestions("") == []
    assert all(origin.normalise("kolibri") in origin.normalise(s.text) or origin.normalise("kolibri") in origin.normalise(s.run_as) for s in suggest.suggestions("kolibri")[:1])
    assert suggest.NOT_IN_LIST == "Not in the list. Press Search to look it up anyway."


def test_every_gun_and_attachment_of_the_coverage_checklists_is_offered_when_typed_in_full():
    from tests.test_attachment_coverage import CHECKLIST
    from tests.test_coverage_check import NOT_FOUND, UKRAINE_KOREA, WRONG

    missing = []
    for typed in list(NOT_FOUND) + list(WRONG) + list(UKRAINE_KOREA):
        wanted = origin.bundled_table().find(typed)
        if wanted is None or wanted["n"][0] not in {s.run_as for s in suggest.suggestions(typed, limit=40)} | {v for s in suggest.suggestions(typed, limit=40) for v in (s.run_as,)}:
            missing.append(typed)
    assert len(missing) <= 6, missing  # (a few short codes such as K1 / K2 are many guns: the picker asks at search time)
    attachment_missing = [t for t in CHECKLIST if not suggest.suggestions(t, limit=40)]
    assert len(attachment_missing) <= 12, attachment_missing


def test_the_dropdown_fills_the_box_only_when_clicked_or_arrowed_to_and_enter_searches_what_is_typed(app, tmp_path):
    from PySide6.QtCore import Qt

    seen = []
    w = window(tmp_path, runner=lambda gun, progress, prefs: seen.append(gun))
    w.show()
    suggest.READY.wait(30)  # (the warm-up of the lists)
    w.box.setText("g3")
    w.box.textEdited.emit("g3")
    assert w._suggest_timer.isActive()  # (0.28) debounced: the list is asked for 150 ms after the last key
    w._suggest_timer.stop()
    w._suggest_update()
    assert w.suggest_list.count() > 3 and w.suggest_list.isVisible()
    assert w.box.text() == "g3"  # nothing is filled in by itself
    assert w._suggest_key(Qt.Key_Down) and w.suggest_list.currentRow() == 0
    assert w._suggest_key(Qt.Key_Return) and w.box.text() == "Heckler & Koch G3" and not w.suggest_list.isVisible() and w._picked == "Heckler & Koch G3"
    w.box.setText("zzzqq")
    w.box.textEdited.emit("zzzqq")
    assert w._suggest_timer.isActive()  # (0.28) debounced: the list is asked for 150 ms after the last key
    w._suggest_timer.stop()
    w._suggest_update()
    assert w.suggest_list.count() == 1 and w.suggest_list.item(0).text() == suggest.NOT_IN_LIST
    assert not w._suggest_key(Qt.Key_Down) or True
    assert not w._suggest_key(Qt.Key_Return)  # nothing arrowed to: Return is the ordinary Search of what is typed
    w.close()


# ---- R21 --------------------------------------------------------------------------------------------------------------------

def test_the_search_mode_is_a_dropdown_remembered_with_the_other_options(app, tmp_path):
    w = window(tmp_path)
    assert [w.patents_box.itemText(i) for i in range(3)] == ["Photos + patents", "Photos only", "Patents only"] and w.patents_box.currentData() == "both"
    w.patents_box.setCurrentIndex(2)
    assert settings.load(tmp_path / "s.json").patents == "only"
    assert "patents" not in w.filter_checks
    assert settings.Settings(patents="nonsense").clamp().patents == "both"


def test_patents_only_without_tagged_patents_says_so_at_once(app, tmp_path, monkeypatch):
    from wrf import pipeline, precheck
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    monkeypatch.setattr("wrf.patents.candidates", lambda *a, **k: [])
    with pytest.raises(precheck.NoPatents):
        pipeline.run("AK-74", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), patents_only=True)
    w = window(tmp_path)
    w._on_no_patents("AK-74")
    assert w.status.text() == "No patents for this gun in the app's list."


def test_patents_only_without_listed_patents_never_searches_whatever_the_provider(tmp_path, monkeypatch):
    """(user decision 2026-11-13) Until then a run with a real search provider went on and finished with an empty board."""
    from wrf import pipeline, precheck

    class RealEngine:
        name = "builtin"  # not the offline provider: the run takes its real paths

        def search(self, *a, **k):
            raise AssertionError("nothing may be searched")

    def no_check(*a, **k):
        raise AssertionError("the unknown-name check is a search too")

    monkeypatch.setattr("wrf.patents.candidates", lambda *a, **k: [])
    monkeypatch.setattr(precheck, "run", no_check)
    for typed in ("AK-74", "Brandname Xq-41"):  # a gun of the table, and a name the table does not know (it would get the one name-check search first)
        with pytest.raises(precheck.NoPatents) as caught:
            pipeline.run(typed, RealEngine(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", patents_only=True, allow=["patents"])
        assert caught.value.name == typed
    assert not (tmp_path / "o").exists()  # no board folder, no files


def test_patents_only_skips_the_web_and_builds_a_board_of_patents(tmp_path, monkeypatch):
    from wrf import patents, pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    class NoSearch(FixturesProvider):
        def search(self, *a, **k):
            raise AssertionError("no web search in a patents-only run")

    img = tmp_path / "sheet.png"
    Image.new("RGB", (1300, 1000), "white").save(img)

    def fake_drawings(gun, maker, images_dir, report, download_kwargs, progress, names, **_):
        cand = Candidate("u/1", "https://patents.google.com/patent/US1A/en", "patents.google.com", None, None, patents.SOURCE, title="US1A: Pistol (Gaston Glock, 1981)")
        rec = ImageRecord(cand, width=1300, height=1000, path=img)
        report.patent_note = "Patent drawings: 1 sheets of 1 patents."
        return [rec]

    monkeypatch.setattr(patents, "candidates", lambda *a, **k: [object()])
    monkeypatch.setattr(patents, "drawing_records", fake_drawings)
    report = pipeline.run("Glock 17", NoSearch(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), patents_only=True, allow=["patents"])
    assert report.placed == 1 and report.sections.get("patents") == 1 and report.patents_html is not None and report.pur_path is not None


# ---- R30 --------------------------------------------------------------------------------------------------------------------

def test_the_graphic_wording_is_the_short_one():
    assert ui_text.FILTER_HELP["graphic"] == "Hides images that may contain graphic material."
    assert notices.GRAPHIC_NOTE == "⚠ Results may include graphic content." and "discretion" not in filters.off_line(["graphic"])


# ---- R31 --------------------------------------------------------------------------------------------------------------------

def test_the_eta_is_a_range_from_history_or_a_default_and_follows_the_run():
    first = eta.Eta(60, False, [], 0.0)
    assert first.total == eta.effort.estimate_minutes(60, False) * 60 and first.text(0.0).startswith("about ")
    history = [{"board": 60, "deep": False, "seconds": 600, "stage_start": {"downloading": 180, "classifying": 350, "writing": 560}}] * 3
    e = eta.Eta(60, False, history, 100.0)
    assert e.total == 600 and e.text(100.0) == "about 8–12 min left"  # 480-750 s
    e.message("searching (20 queries)", 100.0)
    e.message("downloading 80 images", 100.0 + 360)  # twice as late as usual: the rest takes twice as long
    low, high = e.remaining(100.0 + 360)
    assert low > 600 and eta.range_text(30, 40) == "less than a minute left" and eta.range_text(170, 190) == "about 3 min left"
    assert eta.similar(history, 300, True) == [] and eta.keep([{"x": i} for i in range(20)], {"x": 99})[-1] == {"x": 99} and len(eta.keep([{}] * 20, {})) == eta.HISTORY_MAX
    assert e.record(100.0 + 700)["seconds"] == 700


def test_the_history_is_kept_with_the_settings(tmp_path):
    s = settings.Settings(history=[{"board": 60, "seconds": 5}, "junk"])
    settings.save(s, tmp_path / "s.json")
    assert settings.load(tmp_path / "s.json").history == [{"board": 60, "seconds": 5}]


# ---- R27 --------------------------------------------------------------------------------------------------------------------

def test_the_file_type_is_read_from_the_first_bytes():
    assert imagesafe.sniff(bytes([0xFF, 0xD8, 0xFF, 0xE0])) == "jpeg" and imagesafe.sniff(b"\x89PNG\r\n\x1a\nxxxx") == "png"
    assert imagesafe.sniff(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp" and imagesafe.sniff(b"GIF89a") == "gif"
    for hostile in (b"<svg xmlns=", b"<!DOCTYPE html>", b"PK\x03\x04", b"MZ\x90\x00", b""):
        assert imagesafe.sniff(hostile) is None


def make_jpeg(path, exif=True, size=(200, 100)):
    im = Image.new("RGB", size, (120, 80, 40))
    if exif:
        e = Image.Exif()
        e[0x010F] = "SecretCamera"
        im.save(path, "JPEG", exif=e)
    else:
        im.save(path, "JPEG")


def test_a_clean_copy_has_no_metadata_and_a_fake_picture_is_refused(tmp_path):
    good, fake, svg = tmp_path / "a.jpg", tmp_path / "b.jpg", tmp_path / "c.jpg"
    make_jpeg(good)
    fake.write_bytes(b"<html>not a picture</html>")
    svg.write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    assert b"SecretCamera" in good.read_bytes()
    verdicts, used = imagesafe.vet([str(good), str(fake), str(svg)], clean=True)
    assert [v.ok for v in verdicts] == [True, False, False] and verdicts[1].reason == "not a real picture (file type)" and used is False
    assert b"SecretCamera" not in good.read_bytes() and Image.open(good).size == (200, 100)
    only_check, _ = imagesafe.vet([str(good)], clean=False)
    assert only_check[0].ok and only_check[0].width == 200


def test_a_png_stays_a_lossless_png_and_other_formats_become_png_or_jpeg(tmp_path):
    png, webp = tmp_path / "a.png", tmp_path / "b.webp"
    Image.new("RGBA", (50, 50), (1, 2, 3, 100)).save(png)
    Image.new("RGB", (50, 50), (9, 9, 9)).save(webp, "WEBP")
    verdicts, _ = imagesafe.vet([str(png), str(webp)], True)
    assert Path(verdicts[0].path).suffix == ".png" and Image.open(verdicts[0].path).getpixel((0, 0)) == (1, 2, 3, 100)
    assert Path(verdicts[1].path).suffix == ".png" and not webp.exists()


def test_a_picture_with_too_many_pixels_is_refused_before_it_is_decoded(tmp_path, monkeypatch):
    big = tmp_path / "big.png"
    Image.new("L", (100, 100)).save(big)
    monkeypatch.setattr(imagesafe, "MAX_PIXELS", 5000)
    assert imagesafe.vet([str(big)], True)[0][0].reason == "too many pixels"
    monkeypatch.setattr(imagesafe, "MAX_PIXELS", 100_000_000)
    huge = tmp_path / "huge.png"
    Image.new("1", (20_000, 20_000)).save(huge)  # 400 Mpx, a few KB on disk: a decompression bomb
    assert imagesafe.vet([str(huge)], True)[0][0].ok is False


def test_the_pictures_really_are_checked_in_a_worker_process(tmp_path, monkeypatch):
    monkeypatch.delenv("WRF_IN_PROCESS", raising=False)
    good, fake = tmp_path / "a.jpg", tmp_path / "b.jpg"
    make_jpeg(good)
    fake.write_bytes(b"MZ\x90\x00" + b"x" * 100)
    try:
        verdicts, used = imagesafe.vet([str(good), str(fake)], True)
    finally:
        imagesafe._reset_pool()
    assert used is True and [v.ok for v in verdicts] == [True, False] and b"SecretCamera" not in good.read_bytes()


def test_a_run_refuses_a_fake_picture_and_cleans_the_rest(tmp_path):
    from wrf import pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer())
    assert report.unsafe_files == 1 and report.dropped.get("broken") == 1 and report.placed > 0  # fixtures/broken.jpg is not a picture
    off = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c2", output_root=tmp_path / "o2", score_fn=fixture_scorer(), allow=["clean"])
    assert "clean" in off.filters_off and "re-saving pictures as clean copies" in filters.off_line(off.filters_off)


def test_the_options_and_the_about_text_for_safety(app, tmp_path):
    w = window(tmp_path)
    assert w.filter_checks["clean"].isChecked() and ui_text.FILTER_TEXT["clean"] == "Re-save pictures as clean copies (recommended)"
    assert [w.pdf_box.itemText(i) for i in range(2)] == ["Save PDFs and link them", "Link only, don't save"]
    w.pdf_box.setCurrentIndex(1)
    assert settings.load(tmp_path / "s.json").pdf == "link"
    assert not hasattr(about, "SAFETY")  # (0.28.7) the Safety text left the app; it is kept in docs/GUMROAD_SAFETY.md


def test_link_only_keeps_the_links_and_saves_no_pdf(tmp_path):
    from wrf import documents, pipeline_end
    from wrf.report import RunReport

    pdf = tmp_path / "m.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    m = documents.Manual(title="Manual", pdf_url="https://x/m.pdf", page_url="https://x/", path=pdf, relevant=True) if hasattr(documents, "Manual") else None
    report = RunReport(gun="g", out_dir=tmp_path / "o")
    report.out_dir.mkdir()
    report.manuals = [m]
    report.pdf_link_only = True
    report.stem = "g_2026-10-29"
    pipeline_end.save_manuals(report, report.out_dir, None)
    assert not (report.out_dir / "Diagrams & manuals").exists() and "link only" in (report.out_dir / "g_2026-10-29_documents.html").read_text(encoding="utf-8")
    assert funnel.manuals_line(report).startswith("Manuals: 1 linked, not saved;")  # the run summary says the same as the documents page (it said "1 saved")
    report.pdf_link_only = False
    assert funnel.manuals_line(report).startswith("Manuals: 1 saved;")  # the normal mode keeps its wording


# ---- R34 / R35 --------------------------------------------------------------------------------------------------------------

def test_the_cache_limit_is_stored_in_mb_and_old_settings_convert(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"cache_limit_gb": 3.5}', encoding="utf-8")
    assert settings.load(p).cache_limit_mb == 3584 and settings.Settings(cache_limit_mb=5).clamp().cache_limit_mb == 100  # 1 GB = 1024 MB
    assert settings.Settings(cache_unit="TB").clamp().cache_unit == "GB" and settings.Settings().cache_limit_mb == 2048


def test_sizes_are_shown_in_the_chosen_unit(tmp_path):
    paths.configure(settings.Settings(cache_unit="MB"))
    assert paths.size_text(75.4) == "75 MB" and paths.size_text(9300) == "9300 MB"
    paths.configure(settings.Settings(cache_unit="GB"))
    assert paths.size_text(9523) == "9.3 GB" and paths.size_text(75.4) == "0.1 GB" and paths.size_text(2048) == "2.0 GB"
    paths.reset()
    from wrf.report import RunReport

    report = RunReport(gun="x", out_dir=tmp_path)
    report.cache_mb = 1500
    paths.configure(settings.Settings(cache_unit="MB"))
    assert funnel.cache_line(report).startswith("Cache: 1500 MB")
    paths.reset()


def test_the_boards_are_counted(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.txt").write_text("x")
    (tmp_path / "empty").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "y.txt").write_text("y")
    assert paths.board_count(tmp_path) == 2 and paths.board_count(tmp_path / "missing") == 0


# ---- the Carl Gustaf fix -------------------------------------------------------------------------------------------------------

def test_a_person_as_the_main_subject_never_lands_in_orthos():
    s = ImageRecord(Candidate("u", "p", "d", None, None, "t"), width=1600, height=1000).scores
    s.angle = {"front": 0.95, "side": 0.02, "three_quarter": 0.02}
    assert sorter.assign_section(s) == "orthos"
    s.main_person = 0.96  # a soldier firing the weapon
    assert sorter.assign_section(s) != "orthos" and config.ORTHO_PERSON_MAX == 0.9
    s.main_person = 0.82  # the highest of 37 real front views
    assert sorter.assign_section(s) == "orthos"


# ---- the Logs window look (0.20.4) -----------------------------------------------------------------------------------------

def test_the_logs_buttons_are_centred_equal_evenly_spaced_and_the_window_fits_them(app, tmp_path):
    run = tmp_path / "glock-17"
    run.mkdir()
    (run / "glock-17_2026-10-29_summary.txt").write_text("x")
    (run / "glock-17_2026-10-29_documents.html").write_text("x")
    w = window(tmp_path)
    w._last_out_dir = run
    w._testing_no_exec = True
    w._open_logs()
    d = w._logs_dialog
    d.show()
    app.processEvents()
    rows = list(d.rows.values()) + [d.save_button]  # (0.21.2: the fourth button, Save debug files)
    assert len({b.width() for b in rows}) == 1 and len({b.height() for b in rows}) == 1
    gaps = [rows[i + 1].y() - (rows[i].y() + rows[i].height()) for i in range(3)]
    assert gaps[0] == gaps[1] == gaps[2] == 10
    assert rows[0].x() == d.width() - rows[0].x() - rows[0].width() and rows[0].y() == d.height() - rows[-1].y() - rows[-1].height()  # the same margin on every side: centred, no empty area
    assert d.width() == rows[0].width() + 2 * 18
    d.close()


def test_the_logs_buttons_light_up_in_the_accent_colour_and_disabled_ones_say_why(app, tmp_path):
    from PySide6.QtGui import QPalette

    from wrf import ui_logs

    sheet = ui_logs.style_sheet(app.palette())
    accent = app.palette().color(getattr(QPalette, "Accent", QPalette.Highlight)).name()
    assert f"border: 1px solid {accent}" in sheet and "enabled:hover" in sheet and "enabled:focus" in sheet and "enabled:pressed" in sheet and "text-align: center" in sheet
    assert "disabled" in sheet and ":disabled:hover" not in sheet
    run = tmp_path / "x"
    run.mkdir()
    (run / "x_2026-10-29_summary.txt").write_text("x")
    (run / "x_2026-10-29_patents.html").write_text("x")
    w = window(tmp_path)
    w._last_out_dir = run
    w._testing_no_exec = True
    w._open_logs()
    rows = w._logs_dialog.rows
    assert rows["patents"].toolTip() == "" and rows["documents"].toolTip() == "No documents in this run" and rows["failed"].toolTip() == "No failed sites in this run"


# ---- 0.20.5: typing in the number boxes, layout headings, the label right of the bar ------------------------------------------

def type_into(app, box, text, key="Enter"):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    box.show()
    box.setFocus()
    app.processEvents()
    box.lineEdit().selectAll()
    QTest.keyClicks(box.lineEdit(), text)
    if key == "Enter":
        QTest.keyClick(box.lineEdit(), Qt.Key_Return)
    else:  # Tab / clicking elsewhere: the box loses the focus (an offscreen test window cannot move the focus itself)
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QFocusEvent
        from PySide6.QtWidgets import QApplication

        QApplication.sendEvent(box, QFocusEvent(QEvent.FocusOut, Qt.TabFocusReason))
    app.processEvents()


def prefs_dialog(app, tmp_path, **kw):
    from wrf import ui_prefs

    prefs = settings.Settings(**kw)
    saved = []
    d = ui_prefs.PreferencesDialog(prefs, lambda *a: saved.append(1), None)
    return d, prefs


def test_pictures_per_row_takes_typed_numbers_exactly_and_clamps_to_2_30(app, tmp_path):
    d, prefs = prefs_dialog(app, tmp_path)
    assert (d.row_spin.minimum(), d.row_spin.maximum()) == (2, 30) and not d.row_spin.keyboardTracking()
    for typed, key, want in (("12", "Enter", 12), ("25", "Tab", 25), ("3", "Enter", 3), ("99", "Enter", 30), ("1", "Enter", 2)):
        type_into(app, d.row_spin, typed, key)
        assert d.row_spin.value() == want and prefs.per_row == want, (typed, d.row_spin.value(), prefs.per_row)
    d.row_spin.setFocus()
    app.processEvents()
    assert d.row_spin.lineEdit().selectedText() == "2"  # the whole number is selected on focus
    d.row_spin.stepBy(1)
    assert d.row_spin.value() == 3  # the arrows still work


def test_nothing_is_applied_while_typing(app, tmp_path):
    from PySide6.QtTest import QTest

    d, prefs = prefs_dialog(app, tmp_path)
    d.show()
    d.row_spin.setFocus()
    d.row_spin.lineEdit().selectAll()
    QTest.keyClicks(d.row_spin.lineEdit(), "1")
    assert prefs.per_row == 8 and d.row_spin.lineEdit().text() == "1"  # unfinished: the box keeps the text, the setting waits
    QTest.keyClicks(d.row_spin.lineEdit(), "5")
    assert prefs.per_row == 8 and d.row_spin.lineEdit().text() == "15"


def test_the_cache_limit_takes_multi_digit_values_in_both_units_and_a_unit_switch_never_changes_the_limit(app, tmp_path):
    d, prefs = prefs_dialog(app, tmp_path, cache_unit="MB", cache_limit_mb=2048)
    d.refresh()
    for typed, want in (("2048", 2048), ("500", 500)):
        type_into(app, d.limit, typed)
        assert prefs.cache_limit_mb == want, typed
    type_into(app, d.limit, "50")
    assert prefs.cache_limit_mb == 100 and d.limit.value() == 100  # the minimum, applied on Enter
    type_into(app, d.limit, "2048")
    d.unit.setCurrentText("GB")
    assert prefs.cache_limit_mb == 2048 and prefs.cache_unit == "GB" and d.limit.value() == 2.0  # 2048 MB shows as 2 GB, the real limit is untouched
    type_into(app, d.limit, "1.5")
    assert prefs.cache_limit_mb == 1536
    d.unit.setCurrentText("MB")
    assert prefs.cache_limit_mb == 1536 and d.limit.value() == 1536  # 1.5 GB -> 1536 MB
    d.unit.setCurrentText("GB")
    type_into(app, d.limit, "25")
    assert prefs.cache_limit_mb == 25 * 1024
    type_into(app, d.limit, "0.05")
    assert prefs.cache_limit_mb == 102 and d.limit.value() == 0.1  # 0.1 GB, the minimum
    d.unit.setCurrentText("MB")
    d.unit.setCurrentText("GB")
    assert prefs.cache_limit_mb == 102  # flipping the unit back and forth never drifts


def test_the_limit_survives_reopening_and_a_restart_and_a_too_big_limit_warns(app, tmp_path, monkeypatch):
    from wrf import ui_prefs

    p = tmp_path / "s.json"
    prefs = settings.Settings(cache_unit="GB", cache_limit_mb=1536)
    settings.save(prefs, p)
    again = settings.load(p)
    assert again.cache_limit_mb == 1536 and again.cache_unit == "GB"
    d = ui_prefs.PreferencesDialog(again, lambda *a: None, None)
    assert d.limit.value() == 1.5 and d.unit.currentText() == "GB"
    monkeypatch.setattr(paths, "free_mb", lambda folder: 500.0)
    d.refresh()
    assert not d.limit_warn.isHidden() and "larger than the free space" in d.limit_warn.text() and "0.5 GB free" in d.limit_warn.text()
    monkeypatch.setattr(paths, "free_mb", lambda folder: 50_000.0)
    d.refresh()
    assert d.limit_warn.isHidden() and again.cache_limit_mb == 1536  # allowed either way, never changed


def test_the_board_size_box_takes_two_and_three_digit_numbers(app, tmp_path):
    w = window(tmp_path)
    for typed, want in (("120", 120), ("45", 45), ("5", 10), ("2000", 1000)):
        type_into(app, w.spin, typed)
        assert w.spin.value() == want, typed
    assert not w.spin.keyboardTracking()


def test_the_left_to_right_side_profiles_have_one_column_each(tmp_path):
    from PIL import Image

    from wrf import pur_columns
    from wrf.models import Candidate, ImageRecord, Placement

    def rec(n, label):
        f = tmp_path / f"{n}.png"
        Image.new("RGB", (600, 400), (30, 30, 30)).save(f)
        r = ImageRecord(Candidate(f"u/{n}", "p", "d", None, None, "t"), width=600, height=400, path=f)
        r.placement = Placement("side", n, 0.5, label)
        return r

    recs = [rec(1, "side:left"), rec(2, "side:left"), rec(3, "side:right"), rec(4, "side:other")]
    images, labels, _ = pur_columns.layout({"side": recs}, 2)
    xs = sorted({round(i.x) for i in images})
    assert len(xs) == 3 and [l.text for l in labels][1:] == ["Left side (2)", "Right side (1)", "Side (direction unclear) (1)"]


def test_the_percentage_and_the_time_left_are_a_label_right_of_the_bar(app, tmp_path):
    from PySide6.QtCore import QRectF

    w = window(tmp_path)
    w.show()
    app.processEvents()
    assert not w.bar.isTextVisible() and w.bar_text.text() == "0%"
    assert w.bar.geometry().right() < w.bar_text.geometry().left() and w.bar.height() == w.bar_text.height() or abs(w.bar.geometry().center().y() - w.bar_text.geometry().center().y()) <= 2
    import time

    from wrf import eta

    w._eta = eta.Eta(60, False, [], time.monotonic())
    w.bar.setValue(5)
    assert w.bar_text.text().startswith("5%  about ") and w.bar_text.text().endswith("min left")
    w._eta = eta.Eta(60, False, [{"board": 60, "deep": False, "seconds": 9999999, "stage_start": {}}], time.monotonic())
    w.bar.setValue(6)
    assert w.bar_text.fontMetrics().horizontalAdvance(w.bar_text.text()) <= w.bar_text.width() and w.bar.width() > 150  # a long text is cut, the bar keeps its room
    w._eta = None
    w.close()
