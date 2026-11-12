"""Cleanup step A7: a search started from the WINDOW gets the whole of Preferences.

Before the fix the window built a reduced settings object for the run (board size, filters, Deeper search, debug, the patents mode), so the worker process never saw the
output folder, the cache folder, the board layout, the pictures per row, "PDF link only" or the SearXNG switch: it silently used the defaults. The command line was not affected.
The hand-over has three links, each tested here: the window -> the runner; the runner -> the worker process (supervised.run); the worker process -> the folders it really uses.
"""

import os
import time
from dataclasses import asdict
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from wrf import paths, pipeline, settings, supervised, ui, ui_worker  # noqa: E402
from wrf.config import SiteList  # noqa: E402
from wrf.providers.fixtures import FixturesProvider, fixture_scorer  # noqa: E402

SIX = ("output_dir", "cache_dir", "layout", "per_row", "pdf", "searxng_on")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _default_folders():
    yield
    paths.reset()  # (a window configures the folders of its Preferences: the next test starts from the defaults again)


def wait_until(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def chosen(tmp_path) -> settings.Settings:
    """Preferences with all six set to something that is NOT the default."""
    return settings.Settings(board_size=20, output_dir=str(tmp_path / "boards"), cache_dir=str(tmp_path / "pictures"), layout="horizontal", per_row=5, pdf="link",
                             searxng_on=True, searxng_url="http://localhost:9999", cache_limit_mb=500, cache_unit="MB", intro_seen=True)


def test_the_six_are_not_the_defaults(tmp_path):
    plain, mine = settings.Settings(), chosen(tmp_path)
    assert all(getattr(plain, name) != getattr(mine, name) for name in SIX) and plain.searxng_url != mine.searxng_url


def test_the_window_hands_the_whole_of_preferences_to_the_run(app, tmp_path):
    path = tmp_path / "settings.json"
    settings.save(chosen(tmp_path), path)
    got = []

    def runner(gun, progress, prefs):
        got.append(prefs)
        return pipeline.run(gun, FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=prefs.board_size,
                            progress=progress)

    w = ui.MainWindow(runner=runner, open_board=lambda p: True, settings_path=path)
    w.box.setText("Glock 17")
    w.go.click()
    assert wait_until(app, lambda: bool(got) and w.go.text() == "Search")
    mine, received = chosen(tmp_path), got[0]
    for name in (*SIX, "searxng_url", "cache_limit_mb", "cache_unit"):
        assert getattr(received, name) == getattr(mine, name), name
    assert received is not w.prefs and received.allow is not w.prefs.allow  # a copy: a change in the window during the run does not reach the running search
    rest = {k: v for k, v in asdict(received).items() if k != "history"}  # (the window adds the finished run's time to its own history afterwards)
    assert rest == {k: v for k, v in asdict(w.prefs).items() if k != "history"}  # every other field came along too


def test_the_runner_sends_all_six_to_the_worker_process(tmp_path, monkeypatch):
    sent = {}

    def fake_run(gun, provider_name, options, progress=None, *, folders=None, control=None):
        sent.update(gun=gun, provider=provider_name, options=options, folders=folders)
        return "report"

    monkeypatch.setattr(supervised, "run", fake_run)
    mine = chosen(tmp_path)
    assert ui_worker.default_runner("Glock 17", lambda m: None, mine) == "report"
    assert sent["provider"] == "builtin" and sent["folders"] == {"prefs": asdict(mine)}
    assert "pdf_link" in sent["options"]["allow"]  # "PDF link only" travels as a run option
    back = settings.Settings(**sent["folders"]["prefs"])  # what the worker process rebuilds (supervised._child)
    assert back == mine and back.searxng_on is True and back.searxng_url == "http://localhost:9999"


def test_the_worker_process_uses_the_chosen_folders_and_layout(tmp_path):
    mine = chosen(tmp_path)
    folders = {"prefs": asdict(mine)}
    assert supervised._cache_of({}, folders) == Path(mine.cache_dir)  # the same two calls the worker makes: paths.configure(prefs), paths.override(...)
    assert paths.output_dir() == Path(mine.output_dir) and paths.cache_dir() == Path(mine.cache_dir)
    assert paths.layout_direction() == "horizontal" and paths.per_row() == 5
    assert paths.cache_limit_bytes() == 500 * paths.MB and paths.unit() == "MB"  # the cache size limit and its unit came along as well (they were the default 2 GB before)


def test_a_real_worker_process_puts_the_board_in_the_chosen_folder(tmp_path):
    mine = chosen(tmp_path)
    mine.searxng_on = False  # (the offline test provider has no engines to add one to)
    options = dict(board_size=10, allow=["pdf_link"], deep=False, debug=False, patents_only=False)
    report = supervised.run("Glock 17", "fixtures", options, folders={"prefs": asdict(mine)})
    assert Path(mine.output_dir) in Path(report.out_dir).parents and Path(report.out_dir).is_dir()  # the board landed in the Preferences folder, not the default one
    assert report.pdf_link_only is True and report.placed > 0
    assert (Path(mine.cache_dir) / "images").is_dir()  # and the pictures went to the Preferences cache folder


def test_a_folder_that_cannot_be_used_stops_the_search_with_a_plain_question(app, tmp_path, monkeypatch):
    """A cache folder chosen long ago may be on a drive that is gone. Before the fix nothing noticed (the run used the default folder); now the window says so before the run starts."""
    path = tmp_path / "settings.json"
    mine = chosen(tmp_path)
    settings.save(mine, path)
    started, told = [], []
    w = ui.MainWindow(runner=lambda g, p, s: started.append(g), open_board=lambda p: True, settings_path=path)
    w._tell_bad_folder = lambda what, folder: told.append((what, Path(folder)))
    monkeypatch.setattr(paths, "writable", lambda folder: Path(folder) != Path(mine.cache_dir))
    w.box.setText("Glock 17")
    w.go.click()
    assert told == [("the picture cache", Path(mine.cache_dir))] and started == [] and w._worker is None and w.go.text() == "Search"
    monkeypatch.setattr(paths, "writable", lambda folder: Path(folder) != Path(mine.output_dir))
    w.go.click()
    assert told[-1] == ("boards", Path(mine.output_dir)) and started == [] and w._worker is None
