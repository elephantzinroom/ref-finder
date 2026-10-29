"""F1 Preferences (folders, cache, free space) and F3 (board layout direction)."""

import os
import time
from pathlib import Path

import pytest

from wrf import cache, config, paths, pur, pur_columns, settings, runfiles
from wrf.models import Placement
from tests.test_pur import board as pur_board, parse


# ---- paths -----------------------------------------------------------------------------------------------------------

def test_defaults_then_preferences_then_the_command_line_win_in_that_order(tmp_path):
    assert paths.output_dir() == Path(config.OUTPUT_DIR) and paths.cache_dir() == Path(config.CACHE_DIR) and paths.layout_direction() == "vertical"
    paths.configure(settings.Settings(output_dir=str(tmp_path / "o"), cache_dir=str(tmp_path / "c"), layout="horizontal", cache_limit_mb=3000))
    assert paths.output_dir() == tmp_path / "o" and paths.cache_dir() == tmp_path / "c" and paths.layout_direction() == "horizontal" and paths.cache_limit_bytes() == 3000 * 1024 * 1024
    paths.override(output=str(tmp_path / "x"), layout="vertical")
    assert paths.output_dir() == tmp_path / "x" and paths.cache_dir() == tmp_path / "c" and paths.layout_direction() == "vertical"
    paths.reset()
    assert paths.output_dir() == Path(config.OUTPUT_DIR) and paths.cache_limit_bytes() == 2048 * 1024 * 1024


def test_a_folder_must_be_writable_and_a_board_estimate_matches_170_mb_for_60(tmp_path):
    assert paths.writable(tmp_path / "new" / "deeper") and (tmp_path / "new" / "deeper").is_dir()
    blocker = tmp_path / "file.txt"
    blocker.write_text("x")
    assert not paths.writable(blocker / "sub")
    assert 165 < paths.board_estimate_mb(60) < 180 and paths.board_estimate_mb(0) == paths.board_estimate_mb(300)


def test_low_space_is_reported_only_when_the_drive_is_too_full(tmp_path, monkeypatch):
    class Usage:
        free = 100 * 1024 * 1024

    monkeypatch.setattr(paths.shutil, "disk_usage", lambda p: Usage)
    free, need = paths.low_space(tmp_path / "not" / "there" / "yet", 60)
    assert free == 100 and 200 < need < 215
    Usage.free = 5e9
    assert paths.low_space(tmp_path, 60) is None


def test_moving_a_folder_keeps_existing_names_in_the_new_place(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "glock-17").mkdir(parents=True)
    (old / "glock-17" / "a.jpg").write_bytes(b"1")
    (old / "same").mkdir()
    (new / "same").mkdir(parents=True)
    assert paths.move_contents(old, new) == 1 and (new / "glock-17" / "a.jpg").is_file() and (old / "same").is_dir()
    assert paths.move_contents(tmp_path / "missing", new) == 0 and paths.move_contents(new, new) == 0


# ---- settings and the cache -------------------------------------------------------------------------------------------

def test_settings_remember_the_new_choices_and_repair_bad_ones(tmp_path):
    p = tmp_path / "s.json"
    settings.save(settings.Settings(60, [], False, True, [], str(tmp_path / "o"), str(tmp_path / "c"), cache_limit_mb=5000, layout="horizontal", intro_seen=True), p)
    got = settings.load(p)
    assert (got.output_dir, got.cache_dir, got.cache_limit_mb, got.layout, got.intro_seen) == (str(tmp_path / "o"), str(tmp_path / "c"), 5000, "horizontal", True)
    p.write_text('{"layout": "sideways", "cache_limit_gb": "lots", "board_size": 60}', encoding="utf-8")
    got = settings.load(p)
    assert got.layout == "vertical" and got.cache_limit_mb == 2048 and got.output_dir == "" and not got.intro_seen


def test_the_cache_limit_removes_the_oldest_pictures_first_and_never_the_index(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    now = time.time()
    for i, name in enumerate(("old.jpg", "mid.jpg", "new.jpg")):
        f = images / name
        f.write_bytes(b"x" * 1000)
        os.utime(f, (now - 1000 + i * 100, now - 1000 + i * 100))
    (images / cache.INDEX_NAME).write_text("{}")
    learned = tmp_path / "learned_sites.json"
    learned.write_text("{}")
    assert cache.enforce_limit(tmp_path, 1500) == 2000
    assert [f.name for f in images.iterdir() if f.name != cache.INDEX_NAME] == ["new.jpg"] and (images / cache.INDEX_NAME).exists() and learned.exists()
    assert cache.enforce_limit(tmp_path, 10_000_000) == 0


def test_clear_cache_empties_pictures_and_videos_but_keeps_what_was_learned(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.jpg").write_bytes(b"x" * 2_000_000)
    (tmp_path / "video").mkdir()
    (tmp_path / "learned_sites.json").write_text("{}")
    assert 1.9 < cache.clear(tmp_path) < 2.1
    assert not (tmp_path / "images").exists() and not (tmp_path / "video").exists() and (tmp_path / "learned_sites.json").exists()


# ---- a run honours the folders ----------------------------------------------------------------------------------------

def test_a_run_writes_to_the_chosen_output_folder_and_the_cli_flags_win(tmp_path, monkeypatch, capsys):
    from wrf import __main__ as cli

    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "default_out")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "default_cache")
    monkeypatch.setattr(cli.launch, "open_board", lambda p: True)
    settings.save(settings.Settings(output_dir=str(tmp_path / "chosen")), tmp_path / "settings.json")
    assert cli.main(["Glock 17", "--provider", "fixtures"]) == 0
    assert runfiles.find(tmp_path / "chosen" / "glock-17", "board") and not (tmp_path / "default_out").exists()
    assert cli.main(["Glock 17", "--provider", "fixtures", "--output", str(tmp_path / "once"), "--cache", str(tmp_path / "ccc")]) == 0
    assert runfiles.find(tmp_path / "once" / "glock-17", "board") and (tmp_path / "ccc").is_dir()
    assert settings.load(tmp_path / "settings.json").output_dir == str(tmp_path / "chosen")  # the flag is for one run only


def test_the_cli_warns_when_the_drive_is_nearly_full(tmp_path, monkeypatch, capsys):
    from wrf import __main__ as cli

    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "o")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "c")
    monkeypatch.setattr(cli.launch, "open_board", lambda p: True)
    monkeypatch.setattr(paths, "low_space", lambda folder, count: (500.0, 2150.0))
    assert cli.main(["Glock 17", "--provider", "fixtures"]) == 0
    out = capsys.readouterr().out
    assert "only 0.5 GB free" in out and "needs about 2.1 GB" in out and "--output" in out  # (sizes follow the unit of Preferences: GB by default)


# ---- the dialog and the window ----------------------------------------------------------------------------------------

@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _dialog(tmp_path, ask="fresh", monkeypatch=None):
    from wrf import ui_prefs

    saved = []
    prefs = settings.Settings()
    asked = []
    d = ui_prefs.PreferencesDialog(prefs, lambda: saved.append(1), ask_move=lambda parent, kind, old, new: asked.append((kind, old, new)) or ask)
    return d, prefs, saved, asked


def test_the_dialog_changes_the_output_folder_with_move_or_fresh_or_cancel(app, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "default")
    (tmp_path / "default" / "glock-17").mkdir(parents=True)
    (tmp_path / "default" / "glock-17" / "a.jpg").write_bytes(b"1")
    d, prefs, saved, asked = _dialog(tmp_path, ask="move")
    assert d.output_edit.text() == str(tmp_path / "default")
    assert d.set_folder("output", tmp_path / "moved") and asked[0][0] == "output"
    assert (tmp_path / "moved" / "glock-17" / "a.jpg").is_file() and prefs.output_dir == str(tmp_path / "moved") and saved and paths.output_dir() == tmp_path / "moved"
    d2, prefs2, saved2, asked2 = _dialog(tmp_path, ask=None)
    assert not d2.set_folder("output", tmp_path / "elsewhere") and prefs2.output_dir == "" and not saved2  # cancelled: nothing changes
    d3, prefs3, _, asked3 = _dialog(tmp_path, ask="fresh")
    assert d3.set_folder("output", tmp_path / "fresh") and prefs3.output_dir == str(tmp_path / "fresh") and (tmp_path / "moved" / "glock-17" / "a.jpg").is_file()
    assert not d3.set_folder("output", tmp_path / "fresh")  # the same folder again: nothing to do


def test_choosing_the_default_folder_again_clears_the_setting(app, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "default")
    d, prefs, saved, asked = _dialog(tmp_path)
    prefs.output_dir = str(tmp_path / "x")
    paths.configure(prefs)
    assert d.set_folder("output", tmp_path / "default") and prefs.output_dir == ""


def test_a_folder_that_cannot_be_written_is_refused(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "default")
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a[2])))
    blocker = tmp_path / "file.txt"
    blocker.write_text("x")
    d, prefs, saved, asked = _dialog(tmp_path)
    assert not d.set_folder("cache", blocker / "sub") and warned and not saved and prefs.cache_dir == ""


def test_the_dialog_clears_the_cache_sets_the_limit_and_picks_the_layout(app, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    (tmp_path / "cache" / "images").mkdir(parents=True)
    (tmp_path / "cache" / "images" / "a.jpg").write_bytes(b"x" * 3_000_000)
    d, prefs, saved, asked = _dialog(tmp_path)
    prefs.cache_unit = "MB"
    paths.configure(prefs)
    d.refresh()
    assert d.cache_label.text() == "Calculating..."  # counted in a background thread (R35)
    d._sizes.wait()
    app.processEvents()
    assert d.cache_label.text() == "Uses 3 MB"
    assert 2.8 < d.clear_cache() < 3.1
    d._sizes.wait()
    app.processEvents()
    assert d.cache_label.text() == "Uses 0 MB"
    d.unit.setCurrentText("GB")
    d.limit.setValue(4.5)
    assert prefs.cache_limit_mb == 4608 and paths.cache_limit_bytes() == 4608 * 1024 * 1024 and paths.unit() == "GB"  # 4.5 GB = 4608 MB
    d.unit.setCurrentText("MB")
    assert prefs.cache_limit_mb == 4608 and d.limit.value() == 4608  # the same size in the other unit
    d.limit.setValue(50)
    assert prefs.cache_limit_mb == 100  # the box stops at 100 MB
    assert d.tiles["vertical"].selected and not d.tiles["horizontal"].selected
    d.tiles["horizontal"].clicked.emit("horizontal")
    assert prefs.layout == "horizontal" and paths.layout_direction() == "horizontal" and d.tiles["horizontal"].selected and not d.tiles["vertical"].selected
    assert [t.caption for t in d.tiles.values()] == ["Top to bottom", "Left to right"]


def test_the_window_has_the_gear_the_first_launch_note_and_the_space_question(app, tmp_path):
    from wrf import ui

    w = ui.MainWindow(runner=lambda g, p, s: None, open_board=lambda p: True, settings_path=tmp_path / "s.json")
    assert w.prefs_button.text() == "⚙" and not w.intro_label.isHidden() or w.intro_label.isVisibleTo(w)
    assert "170 MB" in w.intro_label.text() and str(paths.output_dir()) in w.intro_label.text() and "Preferences" in w.intro_label.text()
    asked = []
    w._ask_low_space = lambda free, need: asked.append((free, need)) or False
    w.box.setText("Glock 17")
    import wrf.paths as p

    real = p.low_space
    p.low_space = lambda folder, count: (10.0, 200.0)
    try:
        w.go.click()
    finally:
        p.low_space = real
    assert asked == [(10.0, 200.0)] and w._worker is None and not w.prefs.intro_seen  # the run did not start
    again = ui.MainWindow(runner=lambda g, p_, s: None, open_board=lambda p_: True, settings_path=tmp_path / "s.json")
    again.intro_label.setVisible(True)
    again._close_intro()
    assert settings.load(tmp_path / "s.json").intro_seen and again.intro_label.isHidden()


# ---- F3: the left-to-right layout --------------------------------------------------------------------------------------

def _placed(b):
    for sec, recs in b.items():
        for i, r in enumerate(recs):
            r.placement = Placement(sec, i + 1, 0.5)
    return b


def test_the_horizontal_layout_puts_the_sections_side_by_side_as_columns(tmp_path):
    b = _placed(pur_board(tmp_path))
    v_images, v_labels, v_size = pur.layout(b)
    h_images, h_labels, h_size = pur_columns.layout(b)
    assert len(h_images) == len(v_images) == 4 and [l.text for l in h_labels] == [l.text for l in v_labels]  # the same pictures and headings
    cols = [l.x for l in h_labels]
    assert cols == sorted(cols) and len(set(cols)) == 3 and all(l.y == 0.0 for l in h_labels)  # three sections: three blocks side by side, headings along the top
    assert h_size[0] > v_size[0] / 2 and v_labels[0].x == 0.0 and v_labels[1].x == 0.0  # the vertical layout keeps everything in one column of rows
    assert max(round(i.width) for i in h_images) == round(pur.ROW_HEIGHT * 1.5)  # 0.20.5: a column is 1.5 row heights wide (a tall picture is scaled down, never wider)


def test_both_directions_write_a_board_that_reads_back(tmp_path):
    b = _placed(pur_board(tmp_path))
    n1 = pur.write_board(b, tmp_path / "v.pur")
    n2 = pur.write_board(b, tmp_path / "h.pur", "horizontal")
    assert n1 == n2 == 4
    for name in ("v.pur", "h.pur"):
        assert parse((tmp_path / name).read_bytes())  # the independent reader accepts both files
    assert (tmp_path / "v.pur").read_bytes() != (tmp_path / "h.pur").read_bytes()


def test_the_sub_headings_and_manual_notes_follow_the_column(tmp_path):
    b = _placed(pur_board(tmp_path))
    for r, tag in zip(b["side"], ("side:left", "side:right")):
        r.placement = Placement("side", r.placement.rank, 0.5, tag)
    _, labels, _ = pur_columns.layout(b)
    texts = [l.text for l in labels]
    assert "Left side (muzzle left) (1)" in texts and "Right side (muzzle right) (1)" in texts
    x_side = next(l.x for l in labels if l.text.startswith("Side"))
    left, right = (next(l for l in labels if l.text == t) for t in ("Left side (muzzle left) (1)", "Right side (muzzle right) (1)"))
    assert left.x == x_side and right.x > left.x  # one column each, the left one first, both under the section heading


def test_a_run_writes_the_layout_chosen_in_preferences(tmp_path, monkeypatch):
    from wrf import pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    paths.configure(settings.Settings(layout="horizontal"))
    called = []
    real = pur.write_board
    monkeypatch.setattr(pur, "write_board", lambda board, path, direction="vertical", per_row=8: called.append((direction, per_row)) or real(board, path, direction, per_row))
    pipeline.run("Glock 17", FixturesProvider(), sites=config.load_sites(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer())
    assert called == [("horizontal", 8)]
