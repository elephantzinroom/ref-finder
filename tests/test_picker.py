"""D2: the "Did you mean?" picker (origin_pick.py, window dialog, CLI --pick)."""

import pytest

from wrf import __main__ as cli
from wrf import origin_pick

AMBIGUOUS = ["M1", "M70", "PM", "Type 56", "Zastava M70", "AR-15", "ar15", "MP-18", "MP-43", "PMM", "SA-58", "Vepr"]
CLEAR = ["Glock 17", "AK-74", "SPAS-12", "Makarov", "Stgw 57", "G36", "Walther PPK", "Uzi", "Colt AR-15", "AR-15 rifle", "AR-15 oil", "Kolibri", "SVD", "Zastava M70 rifle", "P1", "kolibro model 2"]


@pytest.mark.parametrize("name", AMBIGUOUS)
def test_ambiguous_names_get_two_to_four_choices(name):
    ch = origin_pick.choices(name)
    assert 2 <= len(ch) <= 4, name
    assert all(c.label and c.kind and c.country and c.run_as for c in ch)
    assert len({(c.run_as) for c in ch}) == len(ch)  # each choice searches for something different


@pytest.mark.parametrize("name", CLEAR)
def test_clear_names_never_show_the_picker(name):
    assert origin_pick.choices(name) == [], name


def test_the_ar15_choices_default_to_the_modern_rifle():
    ch = origin_pick.choices("AR-15")
    assert [c.run_as for c in ch] == ["AR-15", "ArmaLite AR-15", "Colt AR-15"] or ch[0].run_as == "AR-15"
    assert "default" in ch[0].note and {c.run_as for c in ch} == {"AR-15", "Colt AR-15", "ArmaLite AR-15"}
    assert {c.run_as for c in origin_pick.choices("M70")} == {"Zastava M70 rifle", "Zastava M70 pistol", "Winchester Model 70"}
    assert {c.country for c in origin_pick.choices("PMM")} == {"PL", "RU"}


def test_a_picked_gun_is_searched_by_its_own_name_and_is_then_clear():
    for name in ["Zastava M70 rifle", "Zastava M70 pistol", "Winchester Model 70", "Colt AR-15", "ArmaLite AR-15", "M1 Garand", "Baikal MP-18", "DS Arms SA58", "Type 56 SKS carbine"]:
        assert origin_pick.choices(name) == [], name


def test_the_window_asks_and_runs_with_the_picked_name(tmp_path):
    from PySide6.QtWidgets import QApplication

    from wrf import pipeline, ui

    app = QApplication.instance() or QApplication([])
    seen = []
    w = ui.MainWindow(runner=lambda gun, progress, prefs: seen.append(gun) or pipeline.RunReport(gun=gun, out_dir=tmp_path), open_board=lambda p: True,
                      settings_path=tmp_path / "s.json")
    asked = []
    w._ask_pick = lambda choices: asked.append([c.run_as for c in choices]) or next(c for c in choices if c.run_as == "Winchester Model 70")
    w.box.setText("M70")
    w.go.click()
    import time

    end = time.time() + 20
    while time.time() < end and (w._worker is not None or not seen):
        app.processEvents()
        time.sleep(0.01)
    assert asked and seen == ["Winchester Model 70"] and w.box.text() == "Winchester Model 70"
    # cancelling the question starts nothing
    seen.clear()
    w._ask_pick = lambda choices: None
    w.box.setText("M1")
    w.go.click()
    app.processEvents()
    assert w._worker is None and seen == []
    # a clear name never asks
    w._ask_pick = lambda choices: pytest.fail("asked")
    w._resolve_name("Glock 17")


def test_the_command_line_lists_the_choices_or_takes_pick(capsys):
    assert cli.main(["M70", "--provider", "fixtures"]) == 2
    out = capsys.readouterr().out
    assert "Did you mean" in out and "1. " in out and "2. " in out and "--pick" in out
    assert cli.main(["M70", "--provider", "fixtures", "--pick", "9"]) == 2
    code = cli.main(["M70", "--provider", "fixtures", "--pick", "2", "--board", "5", "--no-debug"])
    assert code == 0 and "searching for:" in capsys.readouterr().out
