"""W1 / W2 / W3.1: calm wording, warnings under the options, search pacing, the blocked-engine notice, the blocked-search message."""

import json
import pathlib
import time

from wrf import filters, notices, pacing, precheck, runctl, ui_text
from wrf.report import RunReport


def _report(**kw):
    return RunReport(gun="Glock 17", out_dir=pathlib.Path("."), sections={"side": 5}, **kw)


def test_the_graphic_filter_has_the_agreed_label_description_and_note():
    assert ui_text.FILTER_TEXT["graphic"] == "Filter sensitive content (recommended)"
    assert ui_text.FILTER_HELP["graphic"] == "Hides images that may contain graphic material."
    assert notices.GRAPHIC_NOTE == "⚠ Results may include graphic content."
    assert set(ui_text.FILTER_HELP) == set(ui_text.FILTER_TEXT) == set(filters.FILTERS) - {"patents", "pdf_link"}  # (the search mode and the PDF dropdown are not tick boxes)
    for text in list(ui_text.FILTER_TEXT.values()) + [t for k, t in ui_text.FILTER_HELP.items() if k != "clean"]:  # (the clean-copies text is the agreed R27 wording: "removes anything hidden in the original file")
        assert not any(w in text.lower() for w in ("remove", "kill", "gore", "bloody", "nasty")), text  # the same calm, professional tone everywhere


def test_the_note_is_in_the_run_summary_when_the_filter_is_off_and_only_then():
    assert "Results may include graphic content." in ui_text.summary(_report(filters_off=["graphic"]))
    assert "Results may include graphic content." in filters.off_line(["graphic"]) and "discretion" not in filters.off_line(["graphic"])
    assert "Viewer discretion" not in ui_text.summary(_report(filters_off=["blurry"]))


def test_warnings_for_deeper_search_and_big_boards_are_the_agreed_sentences():
    assert notices.warnings(False, 60) == []
    assert notices.warnings(True, 60) == ["⚠ Takes much longer and sends many more searches. Using it often can get you temporarily limited by search engines."]
    assert notices.warnings(False, 121) == ["⚠ Large boards take longer and can use several hundred MB of disk space."] == notices.warnings(False, 0)  # above 120, and Max
    assert notices.warnings(False, 120) == []
    assert len(notices.warnings(True, 0, video=True)) == 3 and notices.warnings(False, 60, video=True) == ["⚠ Makes each search considerably slower (often 10-15 extra minutes)."]
    assert notices.slow_option("Patents", 8).startswith("⚠ Patents") and "8 more minutes" in notices.slow_option("Patents", 8)


def test_the_window_shows_the_warnings_under_the_options(tmp_path):
    from PySide6.QtWidgets import QApplication

    from wrf import ui

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda *a: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.show()
    app.processEvents()
    assert w.warn_label.text() == ""  # the default search has nothing to warn about
    w.deep_box.setChecked(True)
    assert notices.DEEP_WARNING in w.warn_label.text()
    w.max_box.setChecked(True)
    assert notices.LARGE_WARNING in w.warn_label.text()
    w.deep_box.setChecked(False)
    w.max_box.setChecked(False)
    w.spin.setValue(60)
    assert w.warn_label.text() == ""
    w.filters_button.setChecked(True)
    w.filter_checks["graphic"].setChecked(False)
    assert not w.graphic_note.isHidden() and notices.GRAPHIC_NOTE in w.graphic_note.text()
    w.filter_checks["graphic"].setChecked(True)
    assert w.graphic_note.isHidden()


def test_pacing_waits_only_above_ten_and_a_deeper_search_counts_three(tmp_path, monkeypatch):
    monkeypatch.delenv("WRF_NO_PACING", raising=False)
    path = tmp_path / "searches.json"
    clock = [1_000_000.0]
    said, slept = [], []
    monkeypatch.setattr(runctl.RunControl, "sleep", lambda self, seconds, what="": slept.append(seconds) or True)
    for _ in range(10):  # ten normal searches: none waits
        assert pacing.pace(False, said.append, path, now=lambda: clock[0]) == 0
        clock[0] += 60
    assert not said and not slept
    waited = pacing.pace(False, said.append, path, now=lambda: clock[0])  # the 11th: waits until the first one is an hour old
    assert waited > 0 and said and said[0].startswith("You've searched a lot in a short time. To avoid being temporarily blocked by search engines, the next search will start in ")
    assert "minutes." in said[0] and slept
    clock[0] += 7200  # two hours later everything is forgotten
    said.clear()
    assert pacing.pace(True, said.append, path, now=lambda: clock[0]) == 0 and not said
    assert pacing.wait_seconds([[0, 3], [10, 3], [20, 3]], 3, 100) == 3500  # three deeper searches fill 9 of 10: a fourth waits for the first to be an hour old
    assert pacing.weight(True) == 3 and pacing.weight(False) == 1


def test_stop_ends_the_pacing_wait_and_records_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("WRF_NO_PACING", raising=False)
    path = tmp_path / "s.json"
    now = time.time()
    path.write_text("[" + ",".join(f"[{now - 60}, 1]" for _ in range(10)) + "]", encoding="utf-8")
    monkeypatch.setattr(runctl.RunControl, "sleep", lambda self, seconds, what="": False)  # Stop pressed
    messages = []
    pacing.pace(False, messages.append, path)
    assert messages and len(json.loads(path.read_text(encoding="utf-8"))) == 10  # nothing new was recorded


def test_pacing_is_switched_off_for_developer_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("WRF_NO_PACING", "1")
    assert pacing.pace(True, None, tmp_path / "x.json") == 0 and not (tmp_path / "x.json").exists()


def test_a_limiting_search_engine_is_named_in_the_status_the_summary_and_the_command_line(capsys):
    health = {"yandex": "ok (22 requests, 654 results)", "brave": "skipped for this run: captcha or block (HTTP 429)",
              "bing": "skipped for this run: answered with results unrelated to the search (quiet block)", "startpage": "skipped for this run: unreachable (ConnectError)"}
    got = notices.engine_notices(health)
    assert got == ["Brave and Bing are limiting searches from your connection. Results may be thinner for a while, so try again later."]  # one line; an unreachable engine is not a limit
    assert notices.engine_notices({"brave": "skipped: HTTP 429"}) == ["Brave is limiting searches from your connection. Results may be thinner for a while, so try again later."]
    assert notices.engine_notices({"a": "ok"}) == [] and "Brave, Bing and Yandex are" in notices.engine_notices({"brave": "skipped: captcha", "bing": "skipped: captcha", "yandex": "skipped: captcha"})[0]
    report = _report(engine_health=health)
    assert got[0] in ui_text.summary(report)
    from wrf import __main__ as cli

    cli.print_report(report)
    assert got[0] in capsys.readouterr().out


def test_the_blocked_search_message_is_one_calm_sentence_in_the_window_and_the_command_line(tmp_path, capsys):
    assert precheck.MESSAGE == "This search isn't supported." and str(precheck.BlockedName("solvent trap")) == precheck.MESSAGE
    from PySide6.QtWidgets import QApplication

    from wrf import __main__ as cli
    from wrf import ui

    def runner(gun, progress, prefs):
        raise precheck.BlockedName(gun)

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    w.box.setText("solvent trap")
    w.go.click()
    deadline = time.time() + 30
    while time.time() < deadline and w.status.text() != precheck.MESSAGE:
        app.processEvents()
        time.sleep(0.05)
    assert w.status.text() == "This search isn't supported." and "spelling" not in w.status.text().lower() and "Did you mean" not in w.status.text()
    assert cli.main(["solvent trap", "--provider", "fixtures"]) == 3
    assert "This search isn't supported." in capsys.readouterr().err


def test_the_time_line_says_where_the_clip_stage_spends_its_time(tmp_path):
    from wrf import config, funnel, pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    report = pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer())
    assert {"clip: picture scores", "clip: filters", "clip: consensus"} <= set(report.timing_detail)
    fake = RunReport(gun="x", out_dir=pathlib.Path("."), timings={"clip": 40.0}, timing_detail={"clip: picture scores": 10.0, "clip: filters": 28.4, "clip: consensus": 0.1})
    assert funnel.timing_line(fake) == "Time: clip 40 s (total 40 s). Inside: clip: picture scores 10 s, clip: filters 28 s."  # parts under half a second are left out
