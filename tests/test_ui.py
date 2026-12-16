import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from wrf import pipeline, ui  # noqa: E402
from wrf import notices, runfiles  # noqa: E402
from wrf.config import SiteList  # noqa: E402
from wrf.providers.fixtures import FixturesProvider, fixture_scorer  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait_until(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_stage_percent_is_monotonic_and_known():
    msgs = [
        "searching (3 queries)", "downloading 40 images", "checking quality",
        "looking for full-size originals (12 pages)",
        "removing duplicates", "classifying 17 images", "sorting", "writing PureRef board",
    ]
    values = [ui.stage_percent(m) for m in msgs]
    assert None not in values and values == sorted(values) and values[-1] < 100
    assert ui.stage_percent("something else") is None


def test_summary_sentences(tmp_path):
    ok = pipeline.RunReport(gun="Glock 17", out_dir=tmp_path, sections={"side": 2, "wear": 1})
    ok.pur_path = tmp_path / "x.pur"
    assert ui.summary(ok) == "3 images sorted for Glock 17. " + notices.PUREREF_TIP
    no_board = pipeline.RunReport(gun="Glock 17", out_dir=tmp_path, sections={"side": 1})
    assert "Board not written" in ui.summary(no_board)
    assert "No usable images" in ui.summary(pipeline.RunReport(gun="X", out_dir=tmp_path))
    ok.unsafe = 2
    assert ui.summary(ok) == "3 images sorted for Glock 17. 2 removed by the content filter. " + notices.PUREREF_TIP


def test_window_main_screen_is_box_slider_go_and_progress(app, tmp_path):
    w = ui.MainWindow(runner=lambda g, p, s: None, settings_path=tmp_path / 'settings.json')
    assert w.box.text() == "" and w.go.text() == "Search" and w.bar.value() == 0
    w.start()  # empty box: nothing happens
    assert w._worker is None and w.go.isEnabled()


def test_run_completes_and_opens_board(app, tmp_path):
    opened = []

    def runner(gun, progress, prefs):
        return pipeline.run(
            gun, FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c",
            output_root=tmp_path / "o", score_fn=fixture_scorer(), progress=progress,
        )

    w = ui.MainWindow(runner=runner, open_board=lambda p: opened.append(p) or True,
                     settings_path=tmp_path / 'settings.json')
    w.box.setText("Glock 17")
    w.go.click()
    assert w.go.text() == "Cancel" and w.go.isEnabled()  # one button: Cancel while running
    assert wait_until(app, lambda: bool(opened))
    assert wait_until(app, lambda: w.go.text() == "Search")
    assert w.bar.value() == 100
    assert "7 pictures for Glock 17" in w.status.text() and "Select any picture in PureRef" in w.status.text() and w.status.toolTip().startswith("7 images sorted for Glock 17.")  # (0.24: the finish block; the plain sentence is the tool tip)
    assert opened == [runfiles.find(tmp_path / "o" / "glock-17", "board")]


def test_failure_is_shown_plainly(app, tmp_path):
    def runner(gun, progress, prefs):
        raise RuntimeError("cannot reach SearXNG")

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / 'settings.json')
    w.box.setText("Glock 17")
    w.go.click()
    assert wait_until(app, lambda: "went wrong" in w.status.text())
    assert "cannot reach SearXNG" in w.status.text()
    assert wait_until(app, lambda: w.go.text() == "Search")
    assert w.bar.value() == 0


def test_slider_starts_from_saved_setting_and_saves_when_go_is_pressed(app, tmp_path):
    from wrf import settings

    path = tmp_path / "settings.json"
    settings.save(settings.Settings(80), path)
    seen = []

    def runner(gun, progress, prefs):
        seen.append(prefs.board_size)
        return pipeline.run(
            gun, FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c",
            output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=prefs.board_size,
            progress=progress,
        )

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=path)
    assert w.slider.value() == 80 and "80" in w.slider_label.text()
    w.slider.setValue(30)
    assert "30" in w.slider_label.text()
    w.box.setText("Glock 17")
    w.go.click()
    assert not w.slider.isEnabled()  # locked while a search runs
    assert wait_until(app, lambda: bool(seen) and w.go.text() == "Search")
    assert seen == [30] and settings.load(path).board_size == 30  # used and remembered


def test_details_show_the_funnel_after_a_run(app, tmp_path):
    def runner(gun, progress, prefs):
        return pipeline.run(
            gun, FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c",
            output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=3, progress=progress,
        )

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "settings.json")
    assert not w.details.isVisible() and not w.details_button.isChecked()  # collapsed by default
    w.box.setText("Glock 17")
    w.go.click()
    assert wait_until(app, lambda: "extra folder" in w.status.text())
    text = w.details.toPlainText()
    assert "Found by the searches" in text and "On the board" in text and "Biggest losses" in text and "Step" in text and "Weapon Reference Finder" not in text


def test_filters_are_collapsed_on_by_default_and_remembered(app, tmp_path):
    from wrf import settings

    path = tmp_path / "settings.json"
    seen = []

    def runner(gun, progress, prefs):
        seen.append(list(prefs.allow))
        return pipeline.run(
            gun, FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c",
            output_root=tmp_path / "o", score_fn=fixture_scorer(), allow=prefs.allow, progress=progress,
        )

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=path)
    assert not w.filters_box.isVisible() and not w.filters_button.isChecked()  # collapsed
    assert set(w.filter_checks) == {"graphic", "stock", "blurry", "small", "accessories", "attachments", "clean"}
    assert all(c.isChecked() for n, c in w.filter_checks.items() if n not in ("attachments",)) and not any(w.filter_checks[n].isChecked() for n in ("attachments",))  # every filter ON; the opt-in options OFF
    w.filter_checks["blurry"].setChecked(False)  # allow blurry images
    assert settings.load(path).allow == ["blurry"]  # remembered at once
    w.box.setText("Glock 17")
    w.go.click()
    assert not w.filter_checks["blurry"].isEnabled()  # locked while a search runs
    assert wait_until(app, lambda: bool(seen) and w.go.text() == "Search")
    assert seen == [["blurry"]] and "blurry image filter (blurry ones ranked last)" in w.status.text()
    again = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=path)
    assert not again.filter_checks["blurry"].isChecked() and again.filter_checks["graphic"].isChecked()


def test_exact_count_box_is_linked_to_the_slider_and_max_means_everything(app, tmp_path):
    from wrf import settings

    path = tmp_path / "settings.json"
    w = ui.MainWindow(runner=lambda g, p, s: None, settings_path=path)
    assert w.spin.minimum() == 10 and w.spin.maximum() == 1000 and w.slider.maximum() == 300
    w.spin.setValue(123)
    assert w.slider.value() == 123 and settings.load(path).board_size == 123
    w.spin.setValue(750)  # beyond the slider: it sits at its end, the number stays exact
    assert w.slider.value() == 300 and w._count() == 750 and "750" in w.slider_label.text()
    w.slider.setValue(40)
    assert w.spin.value() == 40
    w.max_box.setChecked(True)
    assert w._count() == 0 and not w.spin.isEnabled() and not w.slider.isEnabled()
    assert "Max" in w.slider_label.text() and settings.load(path).board_size == 0
    again = ui.MainWindow(runner=lambda g, p, s: None, settings_path=path)
    assert again.max_box.isChecked() and again._count() == 0


def test_summary_says_how_many_of_the_asked_count_were_found(tmp_path):
    r = pipeline.RunReport(gun="X", out_dir=tmp_path, sections={"side": 143}, board_size=200)
    r.pur_path = tmp_path / "x.pur"
    assert "Only 143 confident matches found for X" in ui.summary(r)


def test_deeper_search_checkbox_is_off_by_default_remembered_and_passed_to_the_runner(app, tmp_path):
    from wrf import settings

    path = tmp_path / "settings.json"
    seen = []

    def runner(gun, progress, prefs):
        seen.append(prefs.deep)
        return pipeline.run(gun, FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                            score_fn=fixture_scorer(), deep=prefs.deep, progress=progress)

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=path)
    assert not w.deep_box.isChecked() and w.deep_box.text() == "Deeper search"
    w.deep_box.setChecked(True)
    assert settings.load(path).deep is True and "more minutes" in w.deep_box.toolTip()
    w.box.setText("Glock 17")
    w.go.click()
    assert not w.deep_box.isEnabled()  # locked while a search runs
    assert wait_until(app, lambda: bool(seen) and w.go.text() == "Search")
    assert seen == [True]
    again = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=path)
    assert again.deep_box.isChecked()


def test_a_run_with_failed_downloads_asks_once_and_opens_the_list_only_on_yes(app, tmp_path, monkeypatch):
    from wrf import failures, launch
    from wrf.download import FetchResult
    from wrf.models import Candidate

    path = failures.write(failures.from_results([FetchResult(Candidate("https://a/x.jpg", None, "a", None, None, "x"), error="404")]), tmp_path)
    opened, asked = [], []
    monkeypatch.setattr(launch, "open_in_notepad", lambda p: opened.append(p) or True)

    def make(answer):
        w = ui.MainWindow(runner=lambda g, p, s: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
        w._ask_open_failed = lambda n: asked.append(n) or answer
        return w

    report = pipeline.RunReport(gun="x", out_dir=tmp_path)
    report.failed, report.failed_path = [object()] * 7, path
    make(False)._offer_failed_list(report)
    assert asked == [7] and opened == []
    make(True)._offer_failed_list(report)
    assert opened == [path]
    clean = pipeline.RunReport(gun="x", out_dir=tmp_path)
    make(True)._offer_failed_list(clean)
    assert len(asked) == 2  # no failures: no question


def test_selftest_types_the_gun_presses_go_and_writes_a_result(app, tmp_path, monkeypatch):
    import json

    out = tmp_path / "result.json"
    monkeypatch.setattr(ui.QApplication, "exec", lambda self: (wait_until(app, lambda: out.exists(), 120), 0)[1])
    code = ui.main(["--provider", "fixtures", "--selftest", "Glock 17", "--out", str(out)])
    assert code == 0 and out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["gun"] == "Glock 17" and data["ok"] is True and data["placed"] > 0 and "Glock 17" in data["window_text"]
    assert ui_selftest_parse(["--selftest", "SPAS-12", "--out", "r.json"]) == ("SPAS-12", __import__("pathlib").Path("r.json"))
    assert ui_selftest_parse(["--selftest"]) == (None, None)


def ui_selftest_parse(argv):
    from wrf import ui_selftest

    return ui_selftest.parse(argv)


def _wait_for(holder):
    import time

    for _ in range(1000):
        if "control" in holder:
            return
        time.sleep(0.01)


def test_closing_during_a_search_asks_then_stops_it_cleanly_and_closes(app, tmp_path):
    import threading

    from PySide6.QtGui import QCloseEvent

    gate = threading.Event()
    holder = {}

    def runner(gun, progress, prefs):
        _wait_for(holder)
        holder["control"].sleep(30)  # a "search" that only ends when Stop is pressed
        gate.set()
        return pipeline.RunReport(gun=gun, out_dir=tmp_path, stopped_early="stopped by the user")

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.box.setText("Glock 17")
    w.go.click()
    assert wait_until(app, lambda: w._worker is not None and w._worker.isRunning(), 10)
    holder["control"] = w._control
    assert w.go.text() == "Cancel" and w.go.isEnabled()
    asked = []
    w._ask_stop_and_close = lambda: asked.append(1) or False
    event = QCloseEvent()
    w.closeEvent(event)
    assert asked and not event.isAccepted() and not w._control.cancelled  # "No": the search goes on
    w._ask_stop_and_close = lambda: True
    event = QCloseEvent()
    w.closeEvent(event)
    assert event.isAccepted() and w._control.cancelled and w._control.kill_at is not None  # (0.28) "Yes": the window goes at once; the worker is ended after a few seconds
    assert wait_until(app, lambda: gate.is_set() and w._worker is None, 20)
    w.wait_for_worker()
    done = QCloseEvent()
    w.closeEvent(done)
    assert done.isAccepted()
    assert w.go.text() == "Search"


def test_the_stop_button_cancels_and_the_summary_says_stopped_early(app, tmp_path):
    import threading

    holder = {}

    def runner(gun, progress, prefs):
        _wait_for(holder)
        holder["control"].sleep(30)
        return pipeline.RunReport(gun=gun, out_dir=tmp_path, sections={"side": 7}, stopped_early="stopped by the user")

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.box.setText("Glock 17")
    w.go.click()
    assert wait_until(app, lambda: w._worker is not None and w._worker.isRunning(), 10)
    holder["control"] = w._control
    w.go.click()  # the same button: Cancel
    assert w._control.cancelled and not w.go.isEnabled()
    assert wait_until(app, lambda: w._worker is None, 20)
    assert "Stopped by you" in w.status.text() and w.status.toolTip().startswith("Stopped by you")
    assert w.go.isEnabled()




def test_closing_details_or_filters_shrinks_the_window_back_and_keeps_the_width(app, tmp_path):
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.show()
    app.processEvents()
    w.resize(700, w.height())
    app.processEvents()
    h0 = w.height()
    for button in (w.details_button, w.filters_button):
        for _ in range(3):  # open and close several times
            button.setChecked(True)
            app.processEvents()
            assert w.height() > h0, button.text()  # opening grows the window
            button.setChecked(False)
            app.processEvents()
            assert w.height() == h0, (button.text(), w.height(), h0)  # closing: the height is back to the content height
            assert w.width() == 700  # the width the user chose stays
    # both open, then close one after the other: still back to the start
    w.details_button.setChecked(True)
    w.filters_button.setChecked(True)
    app.processEvents()
    w.details_button.setChecked(False)
    w.filters_button.setChecked(False)
    app.processEvents()
    assert w.height() == h0
    # the status line sits right under the progress bar, not in the middle of spare space
    assert w.status.geometry().top() - w.bar.geometry().bottom() < 20
    w.close()


def test_a_run_that_saved_manuals_offers_to_open_manuals_html(app, tmp_path):
    html = tmp_path / "manuals.html"
    html.write_text("<html></html>", encoding="utf-8")
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    asked, opened = [], []
    w._ask_open_manuals = lambda n, linked_in="": asked.append((n, linked_in)) or True
    from wrf import launch

    orig = launch.open_file
    launch.open_file = lambda p: opened.append(p) or True
    try:
        w._offer_manuals(pipeline.RunReport(gun="x", out_dir=tmp_path, manuals=[object(), object()], manuals_html=html))
        w._offer_manuals(pipeline.RunReport(gun="x", out_dir=tmp_path))  # no manuals: no question
        w._offer_manuals(pipeline.RunReport(gun="x", out_dir=tmp_path, manuals=[object()], manuals_html=html, pdf_link_only=True))  # "PDF link only": the page's file name comes along
    finally:
        launch.open_file = orig
    assert asked == [(2, ""), (1, "manuals.html")] and opened == [html, html]
    from wrf import ui_text

    assert ui_text.manuals_question(2) == ("Manuals saved", "2 manuals and documents were saved next to the board. Open the list?")
    title, text = ui_text.manuals_question(2, "hs2000_2026-11-13_documents.html")  # nothing was saved in this mode: the question must not say so
    assert title == "Manuals linked" and "saved" not in text and "listed in hs2000_2026-11-13_documents.html next to the board" in text


def test_a_new_version_is_a_bar_at_the_bottom_and_the_manual_check_asks_or_says_one_sentence(app, tmp_path, monkeypatch):
    from wrf import updates

    w = ui.MainWindow(runner=lambda g, p, s: None, settings_path=tmp_path / 'settings.json')
    w._testing_no_exec = True
    w._open_update_window()  # the self-test never asks the network: "Couldn't check ..."
    assert w._update_message == "Update check isn't set up in this build."  # (0.28) the cause is named
    w._finish_manual_check(updates.compare('{"version": "0.0.1"}'))
    assert w._update_message.startswith("You're using the latest version (")
    # a new version is a bar at the bottom of the window, not while a run is in progress, never a popup
    update = updates.Update("99.0.0", "2026-12-01", "More guns", "https://x.example/d")  # (always newer than this build)
    w._busy = True
    w._show_update(update)
    assert w.update_bar.isHidden() and w.update_bar.text() == "An update is available!"
    w._busy = False
    w._show_update(update)
    assert not w.update_bar.isHidden()
    w._finish_manual_check(updates.compare('{"version": "99.0.0", "url": "https://x.example/d", "changelog_url": "https://x.example/c"}'))
    assert w._update_dialog.windowTitle() == "Update is available"
    # (2026-12-16) Download (this copy cannot install itself: it runs from the source code) or Skip
    assert sorted(b.text() for b in w._update_dialog.findChildren(type(w.go))) == ["Download", "Skip"]
    # an installed copy with a signed notice gets Install
    monkeypatch.setattr(updates, "can_install", lambda *a, **k: True)
    w._ask_download("99.0.0", "", "", "https://github.com/elephantzinroom/ref-finder/releases/download/v99.0.0/WeaponReferenceFinder-Setup-99.0.0.exe", "a" * 64)
    assert sorted(b.text() for b in w._update_dialog.findChildren(type(w.go))) == ["Install", "Skip"]
    w._ask_download("99.0.0", "", "", "", "")  # (an unsigned notice: no installer)
    assert sorted(b.text() for b in w._update_dialog.findChildren(type(w.go))) == ["Download", "Skip"]
    # (2026-12-16) the automatic check runs at every start, also when it already ran today (like KeePass)
    started = []
    monkeypatch.setattr(updates, "newer", lambda skipped: started.append(skipped))
    w.prefs.last_update_check = time.strftime("%Y-%m-%d")
    w._testing_no_exec = False
    w._check_updates()
    from wrf import ui_update
    for thread in list(ui_update._RUNNING):
        thread.wait(5000)
    assert started == [w.prefs.skipped_version]
