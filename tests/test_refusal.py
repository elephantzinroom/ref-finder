"""(0.28, item 21) A refused name says why and what to do; junk is refused before anything is searched; real short names are never refused."""

import pytest

from wrf import precheck, pipeline
from wrf.providers.fixtures import FixturesProvider, fixture_scorer


@pytest.mark.parametrize("name", ["asdfgh", "qwerty", "zxcvbn", "a", "7", "12345", "!!!", "aaaaa", "hjkl"])
def test_junk_is_refused(name):
    assert precheck.is_junk(name)


@pytest.mark.parametrize("name", ["MP5", "AK", "G3", "M1", "SKS", "PKM", "Glock 19", "M16", "CZ 75", "FAMAS", "SVD", "AR-15", "Mosin"])
def test_real_short_names_are_never_junk(name):
    assert not precheck.is_junk(name)


def test_the_refusal_says_why_and_what_to_do_and_offers_close_names(tmp_path):
    with pytest.raises(precheck.NotAGun) as exc:
        pipeline.run("asdfgh", FixturesProvider(), cache_dir=tmp_path / "c", output_root=tmp_path / "o")  # (the real scorer: junk is refused in real runs)
    text = str(exc.value)
    assert 'No gun or attachment matches "asdfgh"' in text and "Glock 19" in text and "isn't supported" not in text
    import pickle

    again = pickle.loads(pickle.dumps(exc.value))
    assert again.name == "asdfgh" and str(again) == text


def test_the_window_shows_only_the_sentence_for_a_refused_name(tmp_path):
    from wrf import ui  # noqa: F401  (needs Qt)
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda g, p, s: None, settings_path=tmp_path / "s.json")
    w.show()
    w._on_not_a_gun("asdfgh", ["Glock 19"])
    assert not w.bar.isVisible() and not w.details.isVisible() and not w.debug_box.isVisible() and not w.details_button.isVisible()
    assert "No gun or attachment matches" in w.status.text()
    w._show_run_widgets()
    assert w.bar.isVisible() and w.details_button.isVisible()
    w.close()
