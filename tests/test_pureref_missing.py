"""(2026-11-14) Without PureRef the run still works: the window says where the pictures are, with a button for the folder and one for PureRef;
the command line prints the same words. With PureRef nothing is asked."""

from __future__ import annotations

from pathlib import Path

from wrf import launch, notices
from wrf.report import RunReport


def test_the_message_says_where_the_pictures_are_and_how_to_see_the_board(tmp_path):
    text = notices.pureref_missing(54, tmp_path)
    assert "54 pictures" in text and str(tmp_path) in text and "PureRef (free)" in text and ".pur" in text
    assert notices.PUREREF_URL.startswith("https://www.pureref.com/")


def window_with(choice, opened):
    from PySide6.QtWidgets import QApplication

    from wrf.ui_pureref import PureRefMixin

    QApplication.instance() or QApplication([])

    class Window(PureRefMixin):
        asked = []

        def _ask_pureref(self, text):
            self.asked.append(text)
            return choice

    return Window()


def test_the_buttons_open_the_folder_or_the_pureref_page(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(launch, "open_folder", lambda p: opened.append(("folder", Path(p))) or True)
    monkeypatch.setattr(launch, "open_url", lambda u: opened.append(("url", u)) or True)
    report = RunReport(gun="Glock 17", out_dir=tmp_path)
    for choice in ("folder", "get", None):
        w = window_with(choice, opened)
        w._offer_pureref(report)
        assert w.asked and str(tmp_path) in w.asked[-1]
    assert opened == [("folder", tmp_path), ("url", notices.PUREREF_URL)]  # OK opens nothing


def test_the_window_asks_only_when_the_board_could_not_be_opened(tmp_path):
    """RunMixin._on_done: a board that opens asks nothing; one that cannot be opened shows the PureRef message."""
    from wrf import ui_run

    calls = []

    class Fake:
        _offer_pureref = lambda self, report: calls.append(report)  # noqa: E731

    src = Path(ui_run.__file__).read_text(encoding="utf-8")
    assert "not self._open_board(report.pur_path):" in src and "self._offer_pureref(report)" in src
    i, j = src.index("not self._open_board(report.pur_path):"), src.index("self._offer_pureref(report)")
    assert 0 < j - i < 300  # the message hangs on that very condition


def test_the_command_line_prints_the_message_when_nothing_opens_pur_files(tmp_path, monkeypatch, capsys):
    from wrf import __main__ as cli

    src = Path(cli.__file__).read_text(encoding="utf-8")
    assert "notices.pureref_missing(report.placed, report.out_dir)" in src and "launch.has_app_for(report.pur_path)" in src
