"""Minimal window: one text box, Go, a progress bar. Runs the same pipeline as the CLI.

Start it with `wrf-gui` or `python -m wrf.ui`. There are no options on purpose.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wrf import launch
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

Runner = Callable[[str, Callable[[str], None]], RunReport]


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
    if report.unsafe:
        text += f" {report.unsafe} removed by the content filter."
    if report.pur_path is None:
        text += f" Board not written; see folder {report.out_dir}."
    return text


def default_runner(gun: str, progress: Callable[[str], None]) -> RunReport:
    from wrf.__main__ import make_provider

    provider, score_fn = make_provider("searxng")
    return run(gun, provider, score_fn=score_fn, progress=progress)


class Worker(QThread):
    progress = Signal(str)
    finished_ok = Signal(object)  # RunReport
    failed = Signal(str)

    def __init__(self, runner: Runner, gun: str):
        super().__init__()
        self._runner, self._gun = runner, gun

    def run(self) -> None:  # runs in the worker thread
        try:
            self.finished_ok.emit(self._runner(self._gun, self.progress.emit))
        except Exception as exc:  # shown as a plain message, never a traceback
            self.failed.emit(str(exc) or type(exc).__name__)


class MainWindow(QWidget):
    def __init__(self, runner: Runner = default_runner, open_board=launch.open_board):
        super().__init__()
        self._runner, self._open_board = runner, open_board
        self._worker: Worker | None = None
        self.setWindowTitle("Weapon Reference Finder")
        self.setMinimumWidth(520)

        self.box = QLineEdit()
        self.box.setPlaceholderText("Type a gun name, e.g. Glock 17 Gen 4")
        self.go = QPushButton("Go")
        self.go.setDefault(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.status = QLabel("Ready.")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)

        row = QHBoxLayout()
        row.addWidget(self.box, 1)
        row.addWidget(self.go)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.bar)
        layout.addWidget(self.status)

        self.go.clicked.connect(self.start)
        self.box.returnPressed.connect(self.start)

    # -- actions -------------------------------------------------------------------
    def start(self) -> None:
        gun = self.box.text().strip()
        if not gun or self._worker is not None:
            return
        self._set_busy(True)
        self.bar.setValue(0)
        self.status.setText("Starting...")
        self._worker = Worker(self._runner, gun)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._cleanup)
        self._worker.start()

    def _on_progress(self, message: str) -> None:
        percent = stage_percent(message)
        if percent is not None:
            self.bar.setValue(percent)
        self.status.setText(message[:1].upper() + message[1:] + "...")

    def _on_done(self, report: RunReport) -> None:
        self.bar.setValue(100)
        self.status.setText(summary(report))
        if report.pur_path is not None and not self._open_board(report.pur_path):
            self.status.setText(self.status.text() + f" Open it yourself: {report.pur_path}")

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


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    runner: Runner = default_runner
    if "--provider" in argv and argv[argv.index("--provider") + 1] == "fixtures":
        # Developer smoke test: offline test images, no network, no CLIP.
        from wrf.providers.fixtures import FixturesProvider, fixture_scorer

        def runner(gun, progress):  # noqa: F811
            return run(gun, FixturesProvider(), score_fn=fixture_scorer(), progress=progress)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = MainWindow(runner)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
