"""(2026-11-14) No PureRef on this PC: the search worked and the pictures are in their folders, only the board cannot be opened. The window says
so plainly, with a button to open the folder and one to get PureRef. A mixin of MainWindow."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from wrf import launch, notices
from wrf.report import RunReport


class PureRefMixin:
    def _offer_pureref(self, report: RunReport) -> None:
        """After a run whose board could not be opened: tell the user where the pictures are and how to see the board."""
        choice = self._ask_pureref(notices.pureref_missing(report.placed, report.out_dir))
        if choice == "folder":
            launch.open_folder(report.out_dir)
        elif choice == "get":
            launch.open_url(notices.PUREREF_URL)

    def _ask_pureref(self, text: str) -> str | None:
        """"folder", "get" or None (OK). Tests replace this method."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("PureRef isn't installed")
        box.setText(text)
        folder = box.addButton("Open folder", QMessageBox.AcceptRole)
        get = box.addButton("Get PureRef", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.setDefaultButton(folder)
        box.exec()
        clicked = box.clickedButton()
        return "folder" if clicked is folder else "get" if clicked is get else None
