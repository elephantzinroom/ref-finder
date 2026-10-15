import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from wrf import pipeline, ui  # noqa: E402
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
    assert ui.summary(ok) == "3 images sorted for Glock 17."
    no_board = pipeline.RunReport(gun="Glock 17", out_dir=tmp_path, sections={"side": 1})
    assert "Board not written" in ui.summary(no_board)
    assert "No usable images" in ui.summary(pipeline.RunReport(gun="X", out_dir=tmp_path))
    ok.unsafe = 2
    assert ui.summary(ok) == "3 images sorted for Glock 17. 2 removed by the content filter."


def test_window_has_only_box_go_and_progress(app):
    w = ui.MainWindow(runner=lambda g, p: None)
    assert w.box.text() == "" and w.go.text() == "Go" and w.bar.value() == 0
    w.start()  # empty box: nothing happens
    assert w._worker is None and w.go.isEnabled()


def test_run_completes_and_opens_board(app, tmp_path):
    opened = []

    def runner(gun, progress):
        return pipeline.run(
            gun, FixturesProvider(), sites=SiteList(), cache_dir=tmp_path / "c",
            output_root=tmp_path / "o", score_fn=fixture_scorer(), progress=progress,
        )

    w = ui.MainWindow(runner=runner, open_board=lambda p: opened.append(p) or True)
    w.box.setText("Glock 17")
    w.go.click()
    assert not w.go.isEnabled()  # busy while running
    assert wait_until(app, lambda: bool(opened))
    assert wait_until(app, lambda: w.go.isEnabled())
    assert w.bar.value() == 100
    assert w.status.text() == "7 images sorted for Glock 17. 1 removed by the content filter."
    assert opened == [tmp_path / "o" / "glock-17" / "glock-17.pur"]


def test_failure_is_shown_plainly(app):
    def runner(gun, progress):
        raise RuntimeError("cannot reach SearXNG")

    w = ui.MainWindow(runner=runner, open_board=lambda p: True)
    w.box.setText("Glock 17")
    w.go.click()
    assert wait_until(app, lambda: "went wrong" in w.status.text())
    assert "cannot reach SearXNG" in w.status.text()
    assert wait_until(app, lambda: w.go.isEnabled())
    assert w.bar.value() == 0
