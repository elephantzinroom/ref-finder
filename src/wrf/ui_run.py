"""The window's run side (a mixin of MainWindow): the Search / Cancel button, starting a search, progress, the finished and failed answers, the busy state and
the ETA next to the percentage."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt

from wrf import effort, eta, funnel, runctl, settings
from wrf.report import RunReport
from wrf.ui_text import stage_percent, summary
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
        gun = self._resolve_name(gun)  # "Did you mean?" when the name is several guns
        if gun is None:
            return
        self.prefs.board_size = self._count()
        if not self._space_ok():
            return
        self._suggest_hide()
        self.prefs.intro_seen = True  # the first-launch note has done its job once a search starts
        self._save_prefs()
        self._show_intro()
        self._set_busy(True)
        self.bar.setValue(0)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setText(f"Starting... (about {effort.estimate_minutes(self.prefs.board_size, self.prefs.deep)} min)")
        self.details.clear()  # the version is in the window title and in run_summary.txt; the funnel table appears when the run is done
        self._control = runctl.arm(runctl.LONG_BUDGET if (self.prefs.deep or not self.prefs.board_size) else runctl.NORMAL_BUDGET)
        self._worker = Worker(self._runner, gun, settings.Settings(self.prefs.board_size, list(self.prefs.allow), self.prefs.deep, self.prefs.debug, list(self.video_files), patents=self.prefs.patents))
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.not_a_gun.connect(self._on_not_a_gun)
        self._worker.blocked.connect(self._on_blocked)
        self._worker.no_patents.connect(self._on_no_patents)
        self._worker.finished.connect(self._cleanup)
        self._eta = eta.Eta(self.prefs.board_size, self.prefs.deep, bool(self.video_files) or "video" in self.prefs.allow, self.prefs.history, time.monotonic())
        self._show_eta()
        self._eta_timer.start()
        self._worker.start()

    def _show_eta(self) -> None:
        text = f"{self.bar.value()}%" + (f"  {self._eta.text(time.monotonic())}" if self._eta is not None else "")
        self.bar_text.setText(self.bar_text.fontMetrics().elidedText(text, Qt.ElideRight, self.bar_text.width()))

    def _on_progress(self, message: str) -> None:
        if self._eta is not None:
            self._eta.message(message, time.monotonic())
        percent = stage_percent(message)
        if percent is not None:
            self.bar.setValue(percent)
        self.status.setText(message[:1].upper() + message[1:] + ("" if message.startswith(("waiting", "stopping")) else "..."))

    def _on_done(self, report: RunReport) -> None:
        self.bar.setValue(100)
        self._last_out_dir = report.out_dir  # the Logs window opens this run's files
        self._last_ok = not report.stopped_early
        self.status.setText(summary(report))
        if report.funnel:
            self.details.setHtml(funnel.details_html([], report.funnel, ["", funnel.explain(report.funnel), "", funnel.cache_line(report)]))
        if self._closing:  # the user is leaving: no board opening, no questions
            pass
        elif report.pur_path is not None and not self._open_board(report.pur_path):
            self.status.setText(self.status.text() + f" Open it yourself: {report.pur_path}")
        if not self._closing:
            self._offer_failed_list(report)
            self._offer_manuals(report)
        if self.on_finished:
            self.on_finished(report, None)

    def _on_failed(self, message: str) -> None:
        self.bar.setValue(0)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setText(f"Something went wrong: {message}")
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
        self.go.setText("Cancel" if busy else "Search")
        self.go.setEnabled(True)
        self.bar.set_running(busy)
        self.box.setEnabled(not busy)
        self.slider.setEnabled(not busy and not self.max_box.isChecked())
        self.spin.setEnabled(not busy and not self.max_box.isChecked())
        self.max_box.setEnabled(not busy)
        self.deep_box.setEnabled(not busy)
        for check in self.filter_checks.values():
            check.setEnabled(not busy)
