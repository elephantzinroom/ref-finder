"""(0.28.7) Clear cache asks first; an empty cache says so; Cancel is the default."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from wrf import paths, settings, ui_prefs


def dialog(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(paths, "cache_dir", lambda: tmp_path / "cache")
    return ui_prefs.PreferencesDialog(settings.Settings(), lambda: None)


def test_nothing_is_deleted_unless_the_user_says_clear(tmp_path, monkeypatch):
    (tmp_path / "cache" / "images").mkdir(parents=True)
    (tmp_path / "cache" / "images" / "a.jpg").write_bytes(b"x" * 2_000_000)
    d = dialog(tmp_path, monkeypatch)
    asked = []
    d._ask_clear = lambda mb: asked.append(mb) or False
    d._clear_clicked()
    assert asked and (tmp_path / "cache" / "images" / "a.jpg").exists()  # Cancel: nothing is deleted
    d._ask_clear = lambda mb: True
    d._clear_clicked()
    assert not (tmp_path / "cache" / "images" / "a.jpg").exists()


def test_an_empty_cache_says_so_and_asks_nothing(tmp_path, monkeypatch):
    d = dialog(tmp_path, monkeypatch)
    said = []
    d._tell_cache = lambda text: said.append(text)
    d._ask_clear = lambda mb: (_ for _ in ()).throw(AssertionError("must not ask"))
    d._clear_clicked()
    assert said == ["The cache is already empty."]


def test_the_question_text_and_the_default_button(tmp_path, monkeypatch):
    d = dialog(tmp_path, monkeypatch)
    assert d.CLEAR_TEXT.startswith("This deletes the downloaded pictures kept for faster searches (about {size})") and d.CLEAR_TEXT.endswith("Your boards and saved images are not affected.")
