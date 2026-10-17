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

from wrf import effort, filters, funnel, launch, settings
from wrf.pipeline import RunReport, run

# Progress messages from pipeline.run -> percent complete (prefix match, in run order).
_STAGES = (
    ("searching", 5),
    ("downloading", 20),
    ("checking", 55),
    ("looking", 60),
    ("removing", 65),
    ("classifying", 70),
    ("sorting", 90),
    ("writing", 95),
)

# one checkbox per switchable filter; checked = the filter is ON (default)
FILTER_TEXT = {
    "graphic": "Remove graphic content (blood, injuries)",
    "stock": "Remove stock photo sites",
    "blurry": "Remove blurry images (unchecked: kept, ranked last)",
}

SLIDER_MAX = 300  # the slider's end; the number box goes further (up to settings.MAX_BOARD_SIZE)

Runner = Callable[[str, Callable[[str], None], settings.Settings], RunReport]


def stage_percent(message: str) -> int | None:
    """Map a pipeline progress message to 0-100, or None if it is not a known stage."""
    for prefix, percent in _STAGES:
        if message.startswith(prefix):
            return percent
    return None


def summary(report: RunReport) -> str:
    """One plain sentence about what the run produced."""
    if report.placed == 0:
        return f"No usable images found for {report.gun}. Try a more specific name."
    text = f"{report.placed} images sorted for {report.gun}."
    if report.board_cut:
        text += f" {report.board_cut} more good ones are in the extra folder."
    if report.board_size and report.placed < report.board_size:
        text += f" Only {report.placed} of the {report.board_size} asked for passed the filters (they are never lowered)."
    if report.unsafe:
        text += f" {report.unsafe} removed by the content filter."
    if report.expanded_pages:
        text += " " + funnel.expansion_line(report)
    if report.filters_off:
        text += " " + filters.off_line(report.filters_off)
    if report.pur_path is None:
        text += f" Board not written; see folder {report.out_dir}."
    return text


def default_runner(gun: str, progress: Callable[[str], None], prefs: settings.Settings) -> RunReport:
    from wrf.__main__ import make_provider

    provider, score_fn = make_provider("builtin")
    return run(gun, provider, score_fn=score_fn, board_size=prefs.board_size, allow=prefs.allow, deep=prefs.deep,
               progress=progress)


class Worker(QThread):
    progress = Signal(str)
    finished_ok = Signal(object)  # RunReport
    failed = Signal(str)

    def __init__(self, runner: Runner, gun: str, prefs: settings.Settings):
        super().__init__()
        self._runner, self._gun, self._prefs = runner, gun, prefs

    def run(self) -> None:  # runs in the worker thread
        try:
            self.finished_ok.emit(self._runner(self._gun, self.progress.emit, self._prefs))
        except Exception as exc:  # shown as a plain message, never a traceback
            self.failed.emit(str(exc) or type(exc).__name__)


class MainWindow(QWidget):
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
        self.setWindowTitle("Weapon Reference Finder")
        self.setMinimumWidth(520)

        self.box = QLineEdit()
        self.box.setPlaceholderText("Type a gun name, e.g. Glock 17 Gen 4")
        self.go = QPushButton("Go")
        self.go.setDefault(True)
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
        for name, text in FILTER_TEXT.items():
            check = QCheckBox(text)
            check.setChecked(name not in self.prefs.allow)  # checked = filter ON
            check.toggled.connect(self._save_prefs)
            self.filter_checks[name] = check
            box_layout.addWidget(check)
        self.filters_box.setVisible(False)
        self.details_button = QToolButton()
        self.details_button.setText("Details")
        self.details_button.setCheckable(True)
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
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        size_row = QHBoxLayout()
        size_row.addWidget(self.slider_label)
        size_row.addWidget(self.slider, 1)
        size_row.addWidget(self.spin)
        size_row.addWidget(self.max_box)
        layout.addLayout(size_row)
        layout.addWidget(self.filters_button)
        layout.addWidget(self.filters_box)
        layout.addWidget(self.bar)
        layout.addWidget(self.status)
        layout.addWidget(self.details_button)
        layout.addWidget(self.details)
        self.slider.valueChanged.connect(self._slider_moved)
        self.slider.sliderReleased.connect(self._save_prefs)
        self.spin.valueChanged.connect(self._spin_changed)
        self.max_box.toggled.connect(self._max_toggled)
        self.filters_button.toggled.connect(self.filters_box.setVisible)
        self.details_button.toggled.connect(self.details.setVisible)

        self.go.clicked.connect(self.start)
        self.box.returnPressed.connect(self.start)

    # -- actions -------------------------------------------------------------------
    def start(self) -> None:
        gun = self.box.text().strip()
        if not gun or self._worker is not None:
            return
        self.prefs.board_size = self._count()
        self._save_prefs()
        self._set_busy(True)
        self.bar.setValue(0)
        self.status.setText(f"Starting... (about {effort.estimate_minutes(self.prefs.board_size, self.prefs.deep)} min)")
        self.details.clear()
        self._worker = Worker(self._runner, gun, settings.Settings(self.prefs.board_size, list(self.prefs.allow), self.prefs.deep))
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._cleanup)
        self._worker.start()

    def _count(self) -> int:
        """The exact number of pictures asked for; 0 = Max."""
        return 0 if self.max_box.isChecked() else self.spin.value()

    def _slider_moved(self, value: int) -> None:
        if self.spin.value() != value and (value < SLIDER_MAX or self.spin.value() < SLIDER_MAX):
            self.spin.blockSignals(True)
            self.spin.setValue(value)
            self.spin.blockSignals(False)
        self._show_board_size(self._count())

    def _spin_changed(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(min(value, SLIDER_MAX))
        self.slider.blockSignals(False)
        self._show_board_size(self._count())
        self._save_prefs()

    def _show_deep_hint(self) -> None:
        self.deep_box.setToolTip(
            f"About 3x the searching and more pages per site, also slow sites. Expect about "
            f"{effort.extra_minutes(self._count())} more minutes. No logins, keys or bot-check workarounds."
        )

    def _deep_toggled(self, on: bool) -> None:
        self._show_deep_hint()
        self._save_prefs()

    def _max_toggled(self, on: bool) -> None:
        self.spin.setEnabled(not on)
        self.slider.setEnabled(not on)
        self._show_board_size(self._count())
        self._save_prefs()

    def _show_board_size(self, value: int) -> None:
        if hasattr(self, "deep_box"):
            self._show_deep_hint()
        if value == 0:
            self.slider_label.setText("Images on the board: Max (everything that passes the filters)")
        else:
            self.slider_label.setText(f"Images on the board: {value}")

    def _save_prefs(self, *_) -> None:
        self.prefs.board_size = self._count()
        self.prefs.deep = self.deep_box.isChecked()
        self.prefs.allow = [n for n, c in self.filter_checks.items() if not c.isChecked()]
        try:
            settings.save(self.prefs, self._settings_path)
        except OSError:
            pass  # a read-only folder must never stop a search

    def _on_progress(self, message: str) -> None:
        percent = stage_percent(message)
        if percent is not None:
            self.bar.setValue(percent)
        self.status.setText(message[:1].upper() + message[1:] + "...")

    def _on_done(self, report: RunReport) -> None:
        self.bar.setValue(100)
        self.status.setText(summary(report))
        if report.funnel:
            lines = funnel.format_lines(report.funnel) + ["", funnel.explain(report.funnel), "", funnel.cache_line(report)]
            self.details.setPlainText("\n".join(lines))
        if report.pur_path is not None and not self._open_board(report.pur_path):
            self.status.setText(self.status.text() + f" Open it yourself: {report.pur_path}")
        self._offer_failed_list(report)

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

    def _on_failed(self, message: str) -> None:
        self.bar.setValue(0)
        self.status.setText(f"Something went wrong: {message}")

    def _cleanup(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self.go.setEnabled(not busy)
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
    window = MainWindow(runner)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
