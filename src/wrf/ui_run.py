"""The window's run side (a mixin of MainWindow): the Search / Cancel button, starting a search, progress, the finished and failed answers, the busy state and
the ETA next to the percentage."""

from __future__ import annotations

import copy
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from wrf import effort, eta, funnel, paths, runctl
from wrf.report import RunReport
from wrf.ui_text import error_html, finish_html, stage_percent, summary
from wrf.ui_worker import Worker


class RunMixin:
    def _go_clicked(self) -> None:
        """The one button: Cancel while a search runs, Search otherwise."""
        if self._worker is not None:
            self.stop_search()
        else:
            self.start()

    def start(self) -> None:
        gun = self.box.text().strip()
        if not gun or self._worker is not None:
            return
        if not self._online_for_start():  # (0.28.6) offline: nothing is started, the answer comes at once
            self._show_offline_answer()
            return
        gun = self._resolve_name(gun)  # "Did you mean?" when the name is several guns
        if gun is None:
            return
        self.prefs.board_size = self._count()
        if not self._folders_ok() or not self._space_ok():
            return
        self._suggest_hide()
        self.prefs.intro_seen = True  # the first-launch note has done its job once a search starts
        self._save_prefs()
        self._show_intro()
        self._show_run_widgets()  # (a refused name had hidden the bar and Details)
        self._set_busy(True)
        self.bar.setValue(0)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setToolTip("")
        self.status.setText(f"Starting... (about {effort.estimate_minutes(self.prefs.board_size, self.prefs.deep)} min)")
        self.details.clear()  # the version is in the window title and in run_summary.txt; the funnel table appears when the run is done
        self._control = runctl.arm(runctl.budget_for(bool(self.prefs.deep)))
        # (0.28.8, cleanup A7) the run gets the WHOLE of Preferences, as a copy: a reduced object used to be built here, so the worker process never saw the output folder,
        # the cache folder and its size limit, the board layout, the pictures per row, "PDF link only" or the SearXNG switch, and silently used the defaults
        self._worker = Worker(self._runner, gun, copy.deepcopy(self.prefs))
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.not_a_gun.connect(self._on_not_a_gun)
        self._worker.blocked.connect(self._on_blocked)
        self._worker.no_patents.connect(self._on_no_patents)
        self._worker.finished.connect(self._cleanup)
        self._eta = eta.Eta(self.prefs.board_size, self.prefs.deep, self.prefs.history, time.monotonic())
        self._show_eta()
        self._eta_timer.start()
        self._worker.start()

    def _folders_ok(self) -> bool:
        """Before a run (0.28.8, cleanup A7): the output and cache folders chosen in Preferences must be usable. A folder on a drive that is gone is not: the user is
        told in plain words and the run does not start (the worker process would otherwise fail with an operating-system error)."""
        for what, folder in (("boards", paths.output_dir()), ("the picture cache", paths.cache_dir())):
            if not paths.writable(folder):
                self._tell_bad_folder(what, folder)
                return False
        return True

    def _tell_bad_folder(self, what: str, folder) -> None:
        """Tests replace this. Offers Preferences, where another folder can be picked."""
        box = QMessageBox(self)
        box.setWindowTitle("Folder not available")
        box.setText(f"The folder for {what} cannot be used right now:\n{folder}\n\nIs its drive connected? You can pick another folder in Preferences.")
        prefs = box.addButton("Open Preferences", QMessageBox.AcceptRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is prefs:
            self._open_prefs()

    def _show_eta(self) -> None:
        text = f"{self.bar.value()}%" + (f"  {self._eta.text(time.monotonic())}" if self._eta is not None else "")
        self.bar_text.setText(self.bar_text.fontMetrics().elidedText(text, Qt.ElideRight, self.bar_text.width()))

    def _on_progress(self, message: str) -> None:
        if self._eta is not None:
            self._eta.message(message, time.monotonic())
        self.status.setTextFormat(Qt.PlainText)
        self.status.setToolTip("")
        percent = stage_percent(message)
        if percent is not None:
            self.bar.setValue(percent)
        self.status.setText(message[:1].upper() + message[1:] + ("" if message.startswith(("waiting", "stopping")) else "..."))

    def _on_done(self, report: RunReport) -> None:
        self.bar.setValue(100)
        self._last_out_dir = report.out_dir  # the Logs window opens this run's files
        self._last_ok = not report.stopped_early
        self.status.setTextFormat(Qt.RichText)
        self.status.setText(finish_html(report))  # (0.24: one fact per line; the plain sentence stays in the tool tip and the summary file)
        self.status.setToolTip(summary(report))
        if report.funnel:
            extra = [line for line in (funnel.expansion_line(report) if report.expanded_pages else "", funnel.originals_line(report), funnel.timing_line(report)) if line]  # the technical numbers live in Details
            self.details.setHtml(funnel.details_html([], report.funnel, ["", funnel.explain(report.funnel), "", *extra, "", funnel.cache_line(report)]))
        if self._closing:  # the user is leaving: no board opening, no questions
            pass
        elif report.pur_path is not None and not self._open_board(report.pur_path):
            self.status.setText(self.status.text() + f" Open it yourself: {report.pur_path}")
            self._offer_pureref(report)  # (2026-11-14) most often PureRef is simply not installed: say so, with the folder and a way to get it
        if not self._closing:
            self._offer_failed_list(report)
            self._offer_manuals(report)
        if self.on_finished:
            self.on_finished(report, None)

    def _on_failed(self, message: str) -> None:
        from wrf import connectivity

        if message == connectivity.NO_INTERNET:  # being offline is not an error
            self._show_offline_answer()
            if self.on_finished:
                self.on_finished(None, message)
            return
        self.bar.setValue(0)
        self.status.setTextFormat(Qt.RichText)
        self.status.setText(error_html(message))
        self.status.setToolTip("")
        if self.on_finished:
            self.on_finished(None, message)

    def _cleanup(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        self._eta_timer.stop()
        if self._eta is not None and self._last_ok:  # a finished run teaches the next estimate (a cancelled or failed one does not)
            self.prefs.history = eta.keep(self.prefs.history, self._eta.record(time.monotonic()))
            self._save_prefs()
        self._eta = None
        self._last_ok = False
        self._show_eta()
        self._control = None
        runctl.disarm()
        self._set_busy(False)
        if self._closing:
            self._closing = False
            self.close()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy  # (the update notice waits for the end of a run)
        self._refresh_update_bar()
        self.go.setText("Cancel" if busy else "Search")
        self.go.setEnabled(busy or not getattr(self, "_offline", False))
        if hasattr(self, "notice_label"):
            self.notice_label.setVisible(not busy)  # (0.28.6) the "not perfect" line is hidden for the whole run
        self.bar.set_running(busy)
        self.box.setEnabled(not busy)
        self.slider.setEnabled(not busy and not self.max_box.isChecked())
        self.spin.setEnabled(not busy and not self.max_box.isChecked())
        self.max_box.setEnabled(not busy)
        self.deep_box.setEnabled(not busy)
        for check in self.filter_checks.values():
            check.setEnabled(not busy)
