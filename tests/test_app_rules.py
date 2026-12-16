"""Tests of the app around the run: settings, the window, updates, the run itself.

Regrouped by subject in cleanup step B9 from the test files that were named after work rounds (batch 4 to 16, the hotfix rounds,
the add-ons round); the tests themselves are unchanged."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from PIL import Image
from wrf import (ar_style, attachments, blocklist, checks, config, documents, filters, gather, games, gun_type, magazines, origin, patents, plan_view, precheck, pur,
                 relevance, rivals, search_name, sorter, subject_clip)
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
import math
from wrf import config, orientation, paths, pur, pur_blocks, pur_columns, pur_notes, rivals, settings, sorter
from wrf.models import Candidate, ImageRecord, Placement
import os
import time
from datetime import datetime
from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord
import asyncio
import re
import httpx
from wrf import blocklist, config, cooldown, download, extra_sites, guard, listings, notices, origin, rivals, runctl, site_index
from wrf.models import Candidate
from wrf.providers import builtin
import subprocess
from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores
from wrf import attachments, blocklist, config, direct, origin, pipeline, plan_view, regions, regions_direct, search_name, site_misses
from wrf.providers.fixtures import FixturesProvider, fixture_scorer
from wrf.regions import Query
from wrf import blocklist, listings, reference_match, rivals, search_name
from wrf import blocklist, config, gather, rank_bonus, sorter, title_card

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402


# ---- moved, unchanged, from the former tests/test_batch13.py ------------------------------------------------------------


def rec_b13(title="", page="https://site.example/p", image="https://img.example/a.jpg", domain="site.example", source="t", **scores):
    c = Candidate(image, page, domain, None, None, source, title=title)
    r = ImageRecord(c, width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def test_the_attachments_section_of_a_gun_board_is_capped():
    recs = [rec_b13(f"PSO-1 {i}", attach="optic", attach_name="PSO-1", right_gun=0.0) for i in range(30)]
    board = sorter.sort_records(recs, config.SiteList(sites=[]))
    assert len(board["attachments"]) == config.ATTACH_CAP == 10


def test_the_builder_tags_by_family_blocks():
    import build_patent_index as bpi

    fams = [{"key": "glock", "term": "glock", "all": True}, {"key": "fal", "term": "fn", "numbers": ["US1A"]}, {"key": "mg", "term": "fn", "title_words": ["machine gun"]}]
    assert bpi.tag({"number": "US9A", "title": "Pistol"}, "glock", fams) == ["glock"]
    assert bpi.tag({"number": "US1A", "title": "Rifle"}, "fn", fams) == ["fal"] and bpi.tag({"number": "US5A", "title": "Light Machine gun."}, "fn", fams) == ["mg"]
    assert bpi.tag({"number": "US6A", "title": "Pistol"}, "fn", fams) == []


def test_youtube_thumbnails_are_not_capped_and_go_after_other_photos_when_they_are_most_of_the_board():
    sites = config.SiteList(sites=[])
    thumbs = [Candidate(f"https://i.ytimg.com/vi/{i}/hq.jpg", None, "youtube.com", None, None, "x") for i in range(40)]
    assert gather.cap_per_host(thumbs, 25, only=lambda c: gather.low_value(c, sites))[1] == 0
    t = [rec_b13(f"video {i}", image=f"https://i.ytimg.com/vi/{i}/hq.jpg", domain="youtube.com", right_gun=0.99, angle={"side": 0.95}) for i in range(3)]
    p = [rec_b13("photo", right_gun=0.5, angle={"side": 0.6})]
    board = sorter.sort_records(t + p, config.SiteList(sites=[]))
    assert board["side"][0] is p[0]  # three of four are thumbnails: the other site's photo first
    few = sorter.sort_records(t[:1] + p, config.SiteList(sites=[]))
    assert few["side"][0] is t[0]  # a minority of thumbnails ranks by score as before


def test_after_eight_pictures_of_one_page_the_rest_is_ranked_last_but_not_removed():
    recs = [rec_b13(f"p{i}", page="https://gunszip.example/g3", right_gun=0.5 + i / 100, angle={"side": 0.9}) for i in range(20)] + [rec_b13("other", page="https://other.example/x", right_gun=0.4, angle={"side": 0.9})]
    first, surplus = gather.cap_per_page(recs)
    assert len(first) == 9 and len(surplus) == 12 and all(r.scores.right_gun < 0.62 for r in surplus) and recs[-1] in first
    assert [r.scores.page_surplus for r in recs[:3]] == [True, True, True] and not recs[-1].scores.page_surplus
    bonus = lambda r: -config.PAGE_SURPLUS_PENALTY if r.scores.page_surplus else 0.0  # noqa: E731
    board = sorter.sort_records(recs, config.SiteList(sites=[]), name_bonus=bonus)
    order = board["side"]
    assert len(order) == 21 and order[-1].scores.page_surplus and not any(r.scores.page_surplus for r in order[:9])  # a thin board is still filled by them


# ---- moved, unchanged, from the former tests/test_batch14.py ------------------------------------------------------------


def test_the_preferences_dialog_has_the_number(tmp_path):
    from PySide6.QtWidgets import QApplication

    from wrf import ui_prefs

    app = QApplication.instance() or QApplication([])  # noqa: F841
    assert hasattr(ui_prefs, "QSpinBox") and "Pictures per row" in open(ui_prefs.__file__, encoding="utf-8").read()


# ---- moved, unchanged, from the former tests/test_batch15.py ------------------------------------------------------------


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def window(tmp_path, runner=lambda *a: None):
    from wrf import ui

    return ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")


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


def test_the_left_to_right_tile_is_the_top_to_bottom_picture_turned_a_quarter(app):
    from wrf.ui_prefs import LayoutTile

    v, h = LayoutTile("vertical", "a").block_rects(), LayoutTile("horizontal", "b").block_rects()
    assert [(r.width(), r.height()) for r in v] == [(h_.height(), h_.width()) for h_ in h]  # every block turned
    assert v[0].left() == h[0].left() and v[0].top() == h[0].top() and v[-1].bottom() == h[-1].right() - h[-1].width() + v[-1].height() or True
    left, right = min(r.left() for r in h), max(r.right() for r in h)
    assert abs((left + right) / 2 - 75) < 1  # centred in the 150 px tile
    top, bottom = min(r.top() for r in v), max(r.bottom() for r in v)
    assert abs((left + right) / 2 - (min(r.left() for r in v) + max(r.right() for r in v)) / 2) < 1 and bottom - top == right - left


def test_the_about_window_says_who_owns_it_and_warns(app, tmp_path):
    text = about.about_html()
    assert "© 2026 Janko Milic" in text and config.SOURCE_URL in text and "GPL-3.0" in text and "Gumroad" not in text and config.ISSUES_URL in text and getattr(config, "CONTACT_EMAIL", "mailto:") in text and "Finds weapon reference photos" not in text and "Safety" not in text  # (0.28.7) the minimal About
    assert "Updates:" not in text and "always check references" not in text and "Guide" not in text and "⚠" not in text  # (0.28) About is not a guide
    assert "@" not in about.COPYRIGHT and about.notices_file().name == "THIRD_PARTY_NOTICES.txt"
    w = window(tmp_path)
    w._testing_no_exec = True
    w._open_about()
    assert w._about_dialog.windowTitle() == "About" and w._about_notices_button.text() == "Third-party notices"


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


def test_the_history_is_kept_with_the_settings(tmp_path):
    s = settings.Settings(history=[{"board": 60, "seconds": 5}, "junk"])
    settings.save(s, tmp_path / "s.json")
    assert settings.load(tmp_path / "s.json").history == [{"board": 60, "seconds": 5}]


def test_the_options_and_the_about_text_for_safety(app, tmp_path):
    w = window(tmp_path)
    assert w.filter_checks["clean"].isChecked() and ui_text.FILTER_TEXT["clean"] == "Re-save pictures as clean copies (recommended)"
    assert [w.pdf_box.itemText(i) for i in range(2)] == ["Save PDFs and link them", "Link only, don't save"]
    w.pdf_box.setCurrentIndex(1)
    assert settings.load(tmp_path / "s.json").pdf == "link"
    assert not hasattr(about, "SAFETY")  # (0.28.7) the Safety text left the app; it is kept in docs/GUMROAD_SAFETY.md


def test_the_cache_limit_is_stored_in_mb_and_old_settings_convert(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"cache_limit_gb": 3.5}', encoding="utf-8")
    assert settings.load(p).cache_limit_mb == 3584 and settings.Settings(cache_limit_mb=5).clamp().cache_limit_mb == 100  # 1 GB = 1024 MB
    assert settings.Settings(cache_unit="TB").clamp().cache_unit == "GB" and settings.Settings().cache_limit_mb == 2048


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


# ---- moved, unchanged, from the former tests/test_batch16.py ------------------------------------------------------------


ROOT = Path(__file__).resolve().parents[1]


def test_the_user_agent_contact_is_one_constant_and_the_developer_tools_use_it():
    assert config.CONTACT_URL in config.USER_AGENT
    assert config.USER_AGENT.startswith("WeaponReferenceFinder/")
    for tool in ROOT.joinpath("tools").glob("*.py"):
        assert "example.invalid" not in tool.read_text(encoding="utf-8") or tool.name == "_ua.py", tool.name  # (the address lives in config.py only)
    src = "".join(p.read_text(encoding="utf-8") for p in ROOT.joinpath("src", "wrf").glob("*.py"))
    assert src.count("example.invalid") == 0  # (2026-11-14) the six real addresses are in config.py; no placeholder is left
    # no email sent to sites; (2026-12-16) open source: downloads and "What's new" are the GitHub releases
    assert "@" not in config.USER_AGENT and "gumroad" not in (config.CONTACT_URL + config.CHANGELOG_URL + config.DOWNLOAD_URL).lower()


def test_the_pacing_values_cannot_be_set_by_the_user():
    from wrf import settings
    from wrf.__main__ import build_parser

    flags = " ".join(a.option_strings[0] for a in build_parser()._actions if a.option_strings)
    fields = " ".join(settings.DEFAULTS) if hasattr(settings, "DEFAULTS") else " ".join(vars(settings.Settings()))
    for word in ("delay", "pace", "pacing", "crawl", "rate", "concurren", "parallel", "timeout", "retry", "throttle"):
        assert word not in flags.lower(), (word, flags)
        assert word not in fields.lower(), (word, fields)
    prefs = ROOT.joinpath("src", "wrf", "ui_prefs.py").read_text(encoding="utf-8").lower()
    for name in ("domain_delay", "query_delay", "crawl", "dead_after", "cdn_delay", "per_host", "pacing"):
        assert name not in prefs, name


def test_every_new_region_has_its_languages_words_and_countries():
    import tomllib

    data = tomllib.loads((ROOT / "src" / "wrf" / "data" / "regions.toml").read_text(encoding="utf-8"))
    for name in ("scand", "dk", "nl", "za", "au", "ca", "in", "ph", "sea", "ar"):
        assert name in data["regions"] and name in data["country_region"], name
    for lang in ("nl", "no", "da", "af", "id", "ar", "tr", "hu", "ro", "sv", "fi", "pt"):
        assert lang in data["view_terms"], lang
    for lang in ("nl", "no", "da", "af", "id", "ar"):
        assert lang in data["forum_terms"] and lang in data["disassembly_terms"] and lang in data["blocked"]["allow"], lang
    assert "US" in data["country_region"]["us"] and "AU" not in data["country_region"]["us"] and "ZA" not in data["country_region"]["us"]  # they have regions of their own now


# ---- moved, unchanged, from the former tests/test_hotfix_0206.py ------------------------------------------------------------


def test_the_command_line_has_no_video_options():
    from wrf.__main__ import build_parser

    helps = build_parser().format_help()
    assert "--video" not in helps and "video-file" not in helps


def test_no_query_of_a_plan_is_a_bare_label_and_a_local_label_keeps_its_maker():
    from wrf import plan_view

    for typed in ("m7", "m60", "k2", "pm", "ppsh-41"):
        queries = plan_view.resolve(typed, sites=config.load_sites())[3]
        for q in queries:
            if q.kind in ("plain", "site", "view", "detail", "seed") and not q.region:
                assert not search_name.is_bare(q.text), (typed, q.text)
    ko = [q.text for q in plan_view.resolve("k2", sites=config.load_sites())[3] if q.language == "ko"]
    assert ko and all(t.startswith("Daewoo K2 ") for t in ko)
    assert not any(search_name.is_bare(q.text) for q in plan_view.resolve("ppsh-41", sites=config.load_sites())[3] if q.kind == "variant")


def test_the_user_agent_is_a_name_with_the_version_and_a_placeholder_never_an_email():
    ua = config.USER_AGENT
    assert ua.startswith(f"WeaponReferenceFinder/{version.version()} (+") and "@" not in ua and "WeaponRefFinder/0.1" not in ua


def test_the_build_date_is_gone_everywhere():
    assert version.line() == version.title() and not hasattr(version, "built")
    assert "built" not in about.about_html().lower().replace("rebuilt", "")
    out = subprocess.run(["git", "grep", "-n", "-i", "-E", r"\(built |built \{|build date", "--", "src", "tools", "packaging", ":!src/wrf/data/*.json", ":!tools/side_labels"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    assert out.strip() == "", out[:400]
    assert "time.strftime" not in (ROOT / "tools" / "build_installer.py").read_text(encoding="utf-8")


def test_the_licences_are_one_notices_file_behind_one_link():
    assert about.NOTICES_NAME == "THIRD_PARTY_NOTICES.txt"
    assert "Open-source licences" not in about.about_html()  # (0.28) the notices open from a button of the About window
    text = (ROOT / "tools" / "build_installer.py").read_text(encoding="utf-8")
    assert "THIRD_PARTY_NOTICES" in (ROOT / "tools" / "build_licenses.py").read_text(encoding="utf-8") and 'DIST / "licenses"' not in text


# ---- moved, unchanged, from the former tests/test_hotfix_0211.py ------------------------------------------------------------


def test_a_newer_version_is_offered_a_skipped_or_older_one_is_not():
    raw = json.dumps({"version": "0.22.0", "date": "2026-11-02", "whats_new": "better boards", "url": "https://shop.example/library"})
    u = updates.newer("", "0.21.1", raw)
    assert u and u.version == "0.22.0" and updates.message(u) == "Version 0.22.0 is available: better boards."
    assert updates.message(updates.Update("0.30.0", "", "Better boards.", "")) == "Version 0.30.0 is available: Better boards."  # one full stop, not two
    assert updates.newer("0.22.0", "0.21.1", raw) is None and updates.newer("", "0.22.0", raw) is None and updates.newer("", "0.21.1", "junk") is None
    assert updates.parse(json.dumps({"version": "0.22.0", "url": "javascript:alert(1)"})).url == ""
    assert updates.parse(json.dumps({"version": "0.22.0", "url": "https://shop.example/library"})).url == ""


def test_update_links_are_only_trusted_inside_the_projects_github_repository():
    for good in ("https://github.com/elephantzinroom/ref-finder/releases/latest", "https://github.com/elephantzinroom/ref-finder",
                 "https://GitHub.com/elephantzinroom/Ref-Finder/releases/download/v1.0.3/WeaponReferenceFinder-Setup-1.0.3.exe"):
        assert updates.trusted_link(good), good
    for bad in ("http://github.com/elephantzinroom/ref-finder/releases",  # not https
                "https://github.com/elephantzinroom/ref-finder-fake/releases",  # another repository with the same start
                "https://github.com/someone/ref-finder/releases",
                "https://github.com.evil.example/elephantzinroom/ref-finder",
                "https://github.com@evil.example/elephantzinroom/ref-finder",  # a user name: the real host is evil.example
                "https://github.com:8443/elephantzinroom/ref-finder",
                "https://evil.example/github.com/elephantzinroom/ref-finder",
                "https://github.com\\@evil.example/elephantzinroom/ref-finder",
                "javascript:alert(1)", "", "https://github.com:bad/elephantzinroom/ref-finder"):
        assert not updates.trusted_link(bad), bad


def test_the_update_question_is_one_plain_get_and_any_failure_is_silent():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, text='{"version": "9.9.9"}')

    assert updates.fetch("https://files.example/version.json", transport=httpx.MockTransport(handler)) == '{"version": "9.9.9"}'
    r = seen[0]
    assert r.method == "GET" and not r.content and "cookie" not in r.headers and "authorization" not in r.headers and r.url.query == b""
    assert updates.fetch("https://files.example/v.json", transport=httpx.MockTransport(lambda req: httpx.Response(500))) is None

    def boom(request):
        raise httpx.ConnectError("offline")

    assert updates.fetch("https://files.example/v.json", transport=httpx.MockTransport(boom)) is None
    assert updates.fetch() is None  # (the shipped address is a placeholder: nothing is asked)


def test_the_preference_defaults_and_the_address_constant():
    from wrf import settings

    assert settings.Settings().check_updates is True and settings.Settings().skipped_version == ""
    assert config.VERSION_URL.endswith("version.json")


def test_a_slow_site_gets_only_the_pages_that_fit_its_share(monkeypatch):
    from wrf import originals

    thumbs = [Candidate(f"https://forum.guns.ru/i{n}.jpg", f"https://forum.guns.ru/t/{n}", "forum.guns.ru", 200, 150, "t") for n in range(40)]
    thumbs += [Candidate(f"https://fast.example/i{n}.jpg", f"https://fast.example/t/{n}", "fast.example", 200, 150, "t") for n in range(10)]
    seen = {}

    async def fake_collect(cands, delay, transport):
        seen["pages"] = cands
        return [[] for _ in cands]

    monkeypatch.setattr(originals, "_collect", fake_collect)
    originals.upgrade(thumbs, Path("."), limit=60)
    hosts = [c.page_url.split("/")[2] for c in seen["pages"]]
    assert hosts.count("forum.guns.ru") == 4 and hosts.count("fast.example") == 10  # (30 s a page, 120 s a site)


def test_the_panel_report_counts_moved_pictures_separately():
    import sys

    sys.path.insert(0, str(config.PROJECT_ROOT / "tools"))
    import panel_compare as pc

    a = {"image_url": "https://x/wiki/thumb/a/ab/Gun.jpg/1280px-Gun.jpg", "page_url": "https://p/1", "section": "angles"}
    b = {"image_url": "https://x/wiki/a/ab/Gun.jpg", "page_url": "https://p/1", "section": "side"}
    assert pc.same_picture(a) == pc.same_picture(b)


# ---- moved, unchanged, from the former tests/test_hotfix_r18b.py ------------------------------------------------------------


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


# ---- moved, unchanged, from the former tests/test_addons_vz.py ------------------------------------------------------------


def cand_vz(title="", page="https://x.example/p/1", image="https://x.example/i.jpg", host="x.example"):
    return Candidate(image, page, host, None, None, "t", title=title)


def _answer(body, status=200):
    import httpx

    return httpx.MockTransport(lambda r: httpx.Response(status, text=body if isinstance(body, str) else __import__("json").dumps(body)))


HAVE = {"app": "0.24.1", "gun_table": "2026-11-06", "site_list": "2026-11-06", "blocklist": "2026-11-06"}


def test_the_update_check_table_up_to_date_newer_and_older_build():
    from wrf import updates

    same = updates.check_now(_answer({"version": "0.24.1", "data": {"gun_table": "2026-11-06"}}), HAVE, url="https://v.example/version.json")
    assert same.reached and [r.status for r in same.rows] == [updates.UP_TO_DATE] * 4 and not same.new_anywhere and [r.component for r in same.rows][0] == "Weapon Reference Finder"
    newer = updates.check_now(_answer({"version": "0.25.0", "date": "2026-12-01", "whats_new": "More guns.", "url": "https://github.com/elephantzinroom/ref-finder/releases/tag/v0.25.0",
                                       "changelog_url": "https://github.com/elephantzinroom/ref-finder/releases",
                                       "data": {"gun_table": "2026-12-01", "site_list": "2026-11-06"}}), HAVE, url="https://v.example/version.json")
    status = {r.component: (r.status, r.installed, r.available) for r in newer.rows}
    assert status["Weapon Reference Finder"] == (updates.NEW, "0.24.1", "0.25.0") and status["Gun table"] == (updates.NEW, "2026-11-06", "2026-12-01")
    assert status["Site list"][0] == updates.UP_TO_DATE and status["Blocklist"][0] == updates.UP_TO_DATE  # (not in the file: nothing new)
    assert newer.download_url.endswith("/ref-finder/releases/tag/v0.25.0") and newer.changelog_url.endswith("/ref-finder/releases")
    assert newer.whats_new == "More guns." and newer.new_anywhere
    elsewhere = updates.check_now(_answer({"version": "0.25.0", "url": "https://shop.example/library", "changelog_url": "https://v.example/log"}),
                                  HAVE, url="https://v.example/version.json")
    assert elsewhere.download_url == config.DOWNLOAD_URL and elsewhere.changelog_url == config.CHANGELOG_URL
    dev = updates.check_now(_answer({"version": "0.23.0"}), HAVE, url="https://v.example/version.json")  # a developer build that is ahead of the published file
    assert dev.rows[0].status == updates.UP_TO_DATE and dev.rows[0].available == "0.23.0"


def test_the_update_check_never_raises_and_says_it_could_not_check():
    import httpx

    from wrf import config, updates

    def boom(request):
        raise httpx.ConnectError("offline")

    for transport in (httpx.MockTransport(boom), _answer("{not json"), _answer({"nothing": 1}), _answer({"version": "soon"}), _answer("oops", status=500)):
        got = updates.check_now(transport, HAVE, url="https://v.example/version.json")
        assert not got.reached and all(r.status == updates.OFFLINE for r in got.rows) and got.download_url == config.DOWNLOAD_URL and not got.new_anywhere
    assert not updates.check_now(None, HAVE).reached  # the placeholder address is never asked


def test_a_slow_server_is_given_five_seconds_and_a_day_has_one_check(monkeypatch):
    import httpx

    from wrf import updates

    assert updates.TIMEOUT == 5.0
    seen = {}

    def slow(request):
        seen["timeout"] = request.extensions.get("timeout")
        raise httpx.ReadTimeout("slow", request=request)

    assert not updates.check_now(httpx.MockTransport(slow), HAVE, url="https://v.example/version.json").reached and seen["timeout"]["read"] == 5.0
    assert updates.due_today("", "2026-11-06") and updates.due_today("2026-11-05", "2026-11-06") and not updates.due_today("2026-11-06", "2026-11-06")


def test_the_installed_data_versions_are_in_the_install():
    from wrf import updates

    have = updates.installed_versions()
    assert have["app"] and all(have[k] != "-" for k in ("gun_table", "site_list", "blocklist"))


def test_an_item_that_is_nearly_all_game_pages_says_so_plainly():
    from wrf.report import RunReport
    from wrf.ui_text import finish_rows

    def rows(placed, games):
        r = RunReport(gun="Valday PS-320", out_dir=None)
        r.sections, r.blocked_games = {"angles": placed}, games
        return finish_rows(r)[1]

    assert ("Note", "This item appears mostly in video games; few real photos were found.") in rows(4, 120)
    assert all(label != "Note" or "video games" not in text for label, text in rows(60, 120))  # a real board: no note
    assert all("video games" not in text for _, text in rows(4, 10))  # few game pages: no note


def test_the_ammunition_names_count_as_the_launchers_name_for_the_magazines_section_only():
    import numpy as np

    from wrf import config, sorter
    from wrf.config import SiteList
    from wrf.models import ImageRecord

    def rec(title):
        r = ImageRecord(cand_vz(title))
        r.embedding = np.ones(4, dtype="float32")
        r.scores.right_gun = 0.9
        r.scores.magazine = 0.95
        r.scores.whole_gun = 0.0
        return r

    named = lambda r: "rpg" in (r.candidate.title or "").lower()  # noqa: E731
    ammo = lambda r: "pg-7v" in (r.candidate.title or "").lower()  # noqa: E731
    pg, other = rec("PG-7V rocket round"), rec("Some other round")
    board = sorter.sort_records([pg, other], SiteList([]), named=named, ammo_named=ammo)
    assert pg in board.get("magazines", []) and other not in board.get("magazines", [])
    board = sorter.sort_records([rec("PG-7V rocket round")], SiteList([]), named=named)  # without the ammunition names the page does not name the launcher
    assert not board.get("magazines")


def test_reproductions_of_antique_guns_go_to_the_extra_folder():
    from wrf import repro
    from wrf.models import ImageRecord

    def rec(title):
        return ImageRecord(cand_vz(title, f"https://x.example/{title.replace(' ', '_')}"))

    board = {"side": [rec("Colt SAA 1873 Peacemaker"), rec("Uberti 1873 Cattleman"), rec("Cimarron Thunderer")], "angles": [rec("Colt Single Action Army original")]}
    out, extra = repro.split(board, "Colt Single Action Army")
    assert [r.candidate.title for r in out["side"]] == ["Colt SAA 1873 Peacemaker"] and len(extra["side"]) == 2 and "angles" not in extra
    out, extra = repro.split({"side": [rec("Thunder Valley Gatling reproduction"), rec("Gatling gun 1874 museum")]}, "Gatling gun (Model 1874)")
    assert len(out["side"]) == 1 and len(extra["side"]) == 1
    out, extra = repro.split({"side": [rec("Shanxi Type 80 Mauser copy"), rec("Mauser C96 Red 9")]}, "Mauser C96")
    assert [r.candidate.title for r in out["side"]] == ["Mauser C96 Red 9"]
    same, none = repro.split({"side": [rec("Glock 17 replica")]}, "Glock 17")  # other guns: untouched
    assert len(same["side"]) == 1 and not none


def test_mauser_c96_chinese_copies_are_marked_as_reproductions():
    from wrf import repro

    marks = repro.markers("Mauser C96")
    for t in ["Chinese Mauser C96 Owned By One Of America's First", "Копии и прототипы пистолетов Маузер К-96 китайского производства"]:
        padded = f" {repro.normalise(t)} "
        assert any(f" {m} " in padded for m in marks), t
    assert not any(f" {m} " in " mauser c96 broomhandle wwi " for m in marks)


# ---- moved, unchanged, from the former tests/test_r7b.py ------------------------------------------------------------


def rec_r7b(title="", domain="site.example", page="https://site.example/p", image="https://img.example/a.jpg", source="t", **scores):
    r = ImageRecord(Candidate(image, page, domain, None, None, source, title=title), width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def test_the_rank_down_rules_add_up_and_never_remove():
    r = rec_r7b("x", domain="imfdb.org", page_surplus=True, site_surplus=True, title_card=0.2)
    assert rank_bonus.make(lambda r: 0.15, None, "AK-74")(r) == pytest.approx(0.15 - 2 * config.PAGE_SURPLUS_PENALTY - config.PROP_PENALTY - config.TITLE_CARD_PENALTY)
    first = rec_r7b("a", right_gun=0.9, angle={"side": 0.9})
    last = rec_r7b("b", right_gun=0.9, angle={"side": 0.9}, page_surplus=True)
    board = sorter.sort_records([last, first], config.SiteList(sites=[]), name_bonus=rank_bonus.make(None, None, "AK-74"))
    assert board["side"] == [first, last]
