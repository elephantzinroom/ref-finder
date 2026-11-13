"""The window's Stop button, the 'Stop the search and close?' question, and the end-of-run question about failed downloads (a mixin of MainWindow)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMessageBox

from wrf import launch
from wrf.ui_text import manuals_question

CLOSE_KILL_SECONDS = 3.0  # "Stop the search and close": the window is gone at once and the search process is ended after this long


class StopMixin:
    def stop_search(self) -> None:
        """The Stop button: the search finishes or drops what it is doing, keeps what it found and writes the board from it."""
        if self._control is not None and self._worker is not None:
            self._control.cancel("stopped by the user")
            self.go.setEnabled(False)
            self.go.setText("Cancelling")
            self.status.setText("Stopping: finishing what was already found...")

    def _ask_stop_and_close(self) -> bool:
        answer = QMessageBox.question(self, "Search running", "Stop the search and close?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return answer == QMessageBox.Yes

    def closeEvent(self, event) -> None:
        """Qt aborts the whole program if a running thread is destroyed, so a running search is stopped first and the window closes when
        the thread has finished (the board is still written from what was found)."""
        if self._worker is not None and self._worker.isRunning():
            if self._closing:  # (a second Close while the worker is being ended)
                event.accept()
                return
            if not self._ask_stop_and_close():
                event.ignore()
                return
            self._closing = True
            if self._control is not None:  # (0.28) the window goes at once; the worker gets CLOSE_KILL_SECONDS to hand back its board, then it is ended
                self._control.cancel("stopped by the user")
                self._control.kill_in(CLOSE_KILL_SECONDS)
            event.accept()
        else:
            event.accept()

    def wait_for_worker(self) -> None:
        """Block until a running search thread has finished (called before the program leaves main())."""
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait()

    def _offer_failed_list(self, report: RunReport) -> None:
        """At the end of a run with failed downloads: ask once whether to open failed_downloads.txt in Notepad."""
        if not report.failed or report.failed_path is None:
            return
        if self._ask_open_failed(len(report.failed)):
            launch.open_in_notepad(report.failed_path)

    def _ask_open_failed(self, count: int) -> bool:
        answer = QMessageBox.question(self, "Pictures not downloaded", f"{count} pictures couldn't be downloaded. Open the list?",
                                      QMessageBox.Open | QMessageBox.No, QMessageBox.Open)
        return answer == QMessageBox.Open

    def _offer_manuals(self, report) -> None:
        """At the end of a run that saved or linked manuals: ask once whether to open the documents page (one clickable line per manual)."""
        if not report.manuals_html:
            return
        linked_in = Path(report.manuals_html).name if getattr(report, "pdf_link_only", False) else ""  # "PDF link only": the page's real file name
        if self._ask_open_manuals(getattr(report, "manuals_saved", 0) or len(report.manuals), linked_in):
            launch.open_file(report.manuals_html)

    def _ask_open_manuals(self, count: int, linked_in: str = "") -> bool:
        title, text = manuals_question(count, linked_in)
        answer = QMessageBox.question(self, title, text, QMessageBox.Open | QMessageBox.No, QMessageBox.Open)
        return answer == QMessageBox.Open
