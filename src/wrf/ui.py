"""Minimal window: one text box, a board-size slider, Go and a progress bar. Same pipeline as the CLI.

Start it with `wrf-gui` or `python -m wrf.ui`. The slider (images on the board) is the one
deliberate option, remembered in settings.json, as are the three switchable filters in the
collapsed "Filters" section (docs/DECISIONS.md). The window never shows image previews, so a
graphic image that was allowed is only ever on the board, never on screen here.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrf import effort, filters, funnel, launch, notices, precheck, runctl, settings, single, ui_selftest, ui_single, version
from wrf.pipeline import RunReport, run
from wrf.ui_pick import PickMixin
from wrf.ui_size import SLIDER_MAX, SizeMixin  # noqa: F401  (SLIDER_MAX re-exported: tests use ui.SLIDER_MAX)
from wrf.ui_stop import StopMixin
from wrf.ui_worker import Runner, Worker, default_runner  # noqa: F401  (re-exported: the window and its tests use ui.<name>)
from wrf.ui_text import FILTER_HELP, FILTER_TEXT, _STAGES, stage_percent, summary  # noqa: F401  (re-exported: the window and its tests use ui.<name>)




class MainWindow(StopMixin, SizeMixin, PickMixin, QWidget):
    def __init__(
        self,
        runner: Runner = default_runner,
        open_board=launch.open_board,
        settings_path=None,
    ):
        super().__init__()
        self._runner, self._open_board = runner, open_board
        self._settings_path = settings_path
        self.prefs = settings.load(settings_path)
        self._worker: Worker | None = None
        self.on_finished = None  # optional callback(report, error): used by the --selftest of an installed build
        self.setWindowTitle(version.title())
        self.setMinimumWidth(520)

        self.box = QLineEdit()
        self.box.setPlaceholderText("Type a gun name, e.g. Glock 17 Gen 4")
        self.go = QPushButton("Go")
        self.go.setDefault(True)
        self.stop = QPushButton("Stop")  # shown only while a search runs
        self.stop.setVisible(False)
        self._control = None  # the runctl.RunControl of the search in progress
        self._closing = False  # the user chose "Stop the search and close": the window closes when the board is written
        self.deep_box = QCheckBox("Deeper search")  # third deliberate option (DECISIONS): slower, about 3x the searching
        self.deep_box.setChecked(self.prefs.deep)
        self.deep_box.toggled.connect(self._deep_toggled)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(settings.MIN_BOARD_SIZE, SLIDER_MAX)
        self.slider.setSingleStep(10)
        self.slider.setPageStep(10)
        self.spin = QSpinBox()  # exact number, linked to the slider (the slider stops at 300, the box goes to 1000)
        self.spin.setRange(settings.MIN_BOARD_SIZE, settings.MAX_BOARD_SIZE)
        self.max_box = QCheckBox("Max")  # everything that passes the filters
        shown = self.prefs.board_size or effort.DEFAULT_COUNT
        self.slider.setValue(min(shown, SLIDER_MAX))
        self.spin.setValue(shown)
        self.max_box.setChecked(self.prefs.board_size == 0)
        self.spin.setEnabled(not self.max_box.isChecked())
        self.slider.setEnabled(not self.max_box.isChecked())
        self.slider_label = QLabel()
        self._show_board_size(self._count())
        self.filters_button = QToolButton()
        self.filters_button.setText("Filters")
        self.filters_button.setCheckable(True)
        self.filters_box = QWidget()
        self.filter_checks: dict[str, QCheckBox] = {}
        box_layout = QVBoxLayout(self.filters_box)
        self._add_filter_checks(box_layout)
        self.filters_box.setVisible(False)
        self.details_button = QToolButton()
        self.details_button.setText("Details")
        self.details_button.setCheckable(True)
        self.debug_box = QCheckBox("Save debug report (debug.csv and debug_log.txt next to the board)")
        self.debug_box.setChecked(self.prefs.debug)
        self.debug_box.setVisible(False)
        self.debug_box.toggled.connect(self._save_prefs)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setVisible(False)
        self.details.setMinimumHeight(220)
        self.status = QLabel("Ready.")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)

        row = QHBoxLayout()
        row.addWidget(self.box, 1)
        row.addWidget(self.deep_box)
        row.addWidget(self.go)
        row.addWidget(self.stop)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        size_row = QHBoxLayout()
        size_row.addWidget(self.slider_label)
        size_row.addWidget(self.slider, 1)
        size_row.addWidget(self.spin)
        size_row.addWidget(self.max_box)
        layout.addLayout(size_row)
        layout.addWidget(self.warn_label)
        layout.addWidget(self.filters_button)
        layout.addWidget(self.filters_box)
        layout.addWidget(self.bar)
        layout.addWidget(self.status)
        layout.addWidget(self.details_button)
        layout.addWidget(self.debug_box)
        layout.addWidget(self.details)
        layout.addStretch(1)  # spare height collects at the bottom: the status line stays right under the progress bar
        self.slider.valueChanged.connect(self._slider_moved)
        self.slider.sliderReleased.connect(self._save_prefs)
        self.spin.valueChanged.connect(self._spin_changed)
        self.max_box.toggled.connect(self._max_toggled)
        self.filters_button.toggled.connect(lambda on: self._toggle_section(self.filters_box, on))
        self.details_button.toggled.connect(lambda on: self._toggle_section(self.details, on, self.debug_box))

        self.go.clicked.connect(self.start)
        self.stop.clicked.connect(self.stop_search)
        self.box.returnPressed.connect(self.start)

    # -- actions -------------------------------------------------------------------
    def _toggle_section(self, widget: QWidget, on: bool, *more: QWidget) -> None:
        """Show or hide Details / Filters and fit the window height to its content: opening grows it, closing shrinks it back (the width the
        user chose stays)."""
        widget.setVisible(on)
        for extra in more:
            extra.setVisible(on)
        self.layout().activate()
        if self.isMaximized() or self.isFullScreen():
            return
        wanted = self.sizeHint().height()
        self.resize(self.width(), max(self.height(), wanted) if on else wanted)
    def start(self) -> None:
        gun = self.box.text().strip()
        if not gun or self._worker is not None:
            return
        gun = self._resolve_name(gun)  # "Did you mean?" when the name is several guns
        if gun is None:
            return
        self.prefs.board_size = self._count()
        self._save_prefs()
        self._set_busy(True)
        self.bar.setValue(0)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setText(f"Starting... (about {effort.estimate_minutes(self.prefs.board_size, self.prefs.deep)} min)")
        self.details.setPlainText(version.line())  # every run starts with the version and build date; the report lines follow when it is done
        self._control = runctl.arm(runctl.LONG_BUDGET if (self.prefs.deep or not self.prefs.board_size) else runctl.NORMAL_BUDGET)
        self._worker = Worker(self._runner, gun, settings.Settings(self.prefs.board_size, list(self.prefs.allow), self.prefs.deep, self.prefs.debug, list(self.video_files)))
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.not_a_gun.connect(self._on_not_a_gun)
        self._worker.blocked.connect(self._on_blocked)
        self._worker.finished.connect(self._cleanup)
        self._worker.start()

    def _save_prefs(self, *_) -> None:
        self.prefs.board_size = self._count()
        self.prefs.deep = self.deep_box.isChecked()
        self.prefs.debug = self.debug_box.isChecked()
        self.prefs.allow = [n for n, c in self.filter_checks.items() if c.isChecked() == (n in filters.OPT_IN)]  # a filter: unticked = off; the video option: ticked = on
        try:
            settings.save(self.prefs, self._settings_path)
        except OSError:
            pass  # a read-only folder must never stop a search

    def _on_progress(self, message: str) -> None:
        percent = stage_percent(message)
        if percent is not None:
            self.bar.setValue(percent)
        self.status.setText(message[:1].upper() + message[1:] + ("" if message.startswith(("waiting", "stopping")) else "..."))

    def _on_done(self, report: RunReport) -> None:
        self.bar.setValue(100)
        self.status.setText(summary(report))
        if report.funnel:
            lines = funnel.format_lines(report.funnel) + ["", funnel.explain(report.funnel), "", funnel.cache_line(report)]
            self.details.setPlainText("\n".join([version.line(), "", *lines]))
        if self._closing:  # the user is leaving: no board opening, no questions
            pass
        elif report.pur_path is not None and not self._open_board(report.pur_path):
            self.status.setText(self.status.text() + f" Open it yourself: {report.pur_path}")
        if not self._closing:
            self._offer_failed_list(report)
            self._offer_manuals(report)
        if self.on_finished:
            self.on_finished(report, None)

    def _on_blocked(self, name: str) -> None:  # a search that is never made: one calm sentence, no spelling hint, no suggestions
        self.bar.setValue(0)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setText(precheck.MESSAGE)
        if self.on_finished:
            self.on_finished(None, f"not supported: {name}")

    def _on_not_a_gun(self, name: str, close: list) -> None:
        """The pre-check found no gun: the message, and the close names as links that fill the box and start the search."""
        from html import escape

        self.bar.setValue(0)
        links = ", ".join(f'<a href="{escape(n, quote=True)}">{escape(n)}</a>' for n in close)
        self.status.setTextFormat(Qt.RichText)
        self.status.setText(f"No gun called '{escape(name)}' found. Check the spelling." + (f" Did you mean: {links}?" if close else ""))
        self.status.setOpenExternalLinks(False)
        if not getattr(self, "_links_connected", False):
            self.status.linkActivated.connect(self._pick_suggestion)
            self._links_connected = True
        if self.on_finished:
            self.on_finished(None, f"not a gun: {name}")

    def _pick_suggestion(self, name: str) -> None:
        self.status.setTextFormat(Qt.PlainText)
        self.box.setText(name)
        if self._worker is None:
            self.start()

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
        self._control = None
        runctl.disarm()
        self._set_busy(False)
        if self._closing:
            self._closing = False
            self.close()

    def _set_busy(self, busy: bool) -> None:
        self.go.setEnabled(not busy)
        self.stop.setVisible(busy)
        self.stop.setEnabled(busy)
        self.box.setEnabled(not busy)
        self.slider.setEnabled(not busy and not self.max_box.isChecked())
        self.spin.setEnabled(not busy and not self.max_box.isChecked())
        self.max_box.setEnabled(not busy)
        self.deep_box.setEnabled(not busy)
        for check in self.filter_checks.values():
            check.setEnabled(not busy)


def main(argv: list[str] | None = None) -> int:
    from wrf import config

    config.add_bundled_tools_to_path()
    argv = list(sys.argv[1:] if argv is None else argv)
    runner: Runner = default_runner
    if "--provider" in argv and argv[argv.index("--provider") + 1] == "fixtures":
        # Developer smoke test: offline test images, no network, no CLIP.
        from wrf.providers.fixtures import FixturesProvider, fixture_scorer

        def runner(gun, progress, prefs):  # noqa: F811
            return run(gun, FixturesProvider(), score_fn=fixture_scorer(),
                       board_size=prefs.board_size, progress=progress)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    lock = single.InstanceLock()
    if not lock.acquire():  # one copy at a time: bring the running window to the front and leave
        ui_single.raise_running_window()
        return 0
    window = MainWindow(runner)
    listener = ui_single.Listener(window)  # noqa: F841  (kept alive until main() ends)
    window.show()
    gun, out = ui_selftest.parse(argv)
    if gun:
        ui_selftest.attach(app, window, gun, out)
    code = app.exec()
    window.wait_for_worker()
    lock.release()
    return code


if __name__ == "__main__":
    sys.exit(main())
