"""Minimal window: one text box, a board-size slider, Go and a progress bar. Same pipeline as the CLI.

Start it with `wrf-gui` or `python -m wrf.ui`. The slider (images on the board) is the one
deliberate option, remembered in settings.json, as are the three switchable filters in the
collapsed "Filters" section (docs/DECISIONS.md). The window never shows image previews, so a
graphic image that was allowed is only ever on the board, never on screen here.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QScrollArea,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrf import about, app_icon, effort, filters, launch, paths, settings, single, ui_selftest, ui_single, version
from wrf.pipeline import run
from wrf.ui_about import AboutMixin
from wrf.ui_bar import MovingBar
from wrf.ui_logs import LogsMixin
from wrf.ui_pick import PickMixin
from wrf.ui_pureref import PureRefMixin
from wrf.ui_run import RunMixin
from wrf.ui_spin import IntBox
from wrf.ui_prefs import PrefsMixin
from wrf.ui_size import SLIDER_MAX, SizeMixin  # noqa: F401  (SLIDER_MAX re-exported: tests use ui.SLIDER_MAX)
from wrf.ui_stop import StopMixin
from wrf.ui_offline import NOT_PERFECT, OfflineMixin
from wrf.ui_suggest import SuggestMixin
from wrf.ui_update import UpdateMixin
from wrf.ui_worker import Runner, Worker, default_runner  # noqa: F401  (re-exported: the window and its tests use ui.<name>)
from wrf.ui_text import PATENT_TEXT, PATENT_TIP, FILTER_HELP, FILTER_TEXT, _STAGES, stage_percent, summary  # noqa: F401  (re-exported: the window and its tests use ui.<name>)




BAR_TEXT_WIDTH = 210  # the label right of the progress bar has this width: a long time-left text is cut (...), the bar never shrinks to nothing


class MainWindow(RunMixin, PureRefMixin, OfflineMixin, SuggestMixin, UpdateMixin, AboutMixin, LogsMixin, StopMixin, SizeMixin, PickMixin, PrefsMixin, QWidget):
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
        paths.configure(self.prefs)  # the folders and layout chosen in Preferences
        self._worker: Worker | None = None
        self.on_finished = None  # optional callback(report, error): used by the --selftest of an installed build
        self.setWindowTitle(version.title())
        self.setMinimumSize(640, 480)  # (0.26) nothing is cut off from here up: the content scrolls below this size

        self.box = QLineEdit()
        self.box.setPlaceholderText("Type a gun name, e.g. Glock 17 Gen 4")
        self.box.setMinimumWidth(120)  # the box stretches with the window (stretch 1 below); the gun name shows in full while there is room
        self.patents_box = QComboBox()  # search mode (R21), instead of the "Include patent drawings" tick
        for mode, text in zip(settings.PATENT_MODES, PATENT_TEXT):
            self.patents_box.addItem(text, mode)
        self.patents_box.setCurrentIndex(settings.PATENT_MODES.index(self.prefs.patents))
        self.patents_box.setToolTip(PATENT_TIP)
        self.patents_box.currentIndexChanged.connect(self._save_prefs)
        self.go = QPushButton("Search")  # ONE button (R11): "Search" when idle, "Cancel" while a search runs
        self.go.setDefault(True)
        self.go.setFixedWidth(84)
        self._control = None  # the runctl.RunControl of the search in progress
        self._closing = False  # the user chose "Stop the search and close": the window closes when the board is written
        self.deep_box = QCheckBox("Deeper search")  # third deliberate option (DECISIONS): slower, about 3x the searching
        self.deep_box.setChecked(self.prefs.deep)
        self.deep_box.toggled.connect(self._deep_toggled)
        self.bar = MovingBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)  # the percentage and the time left are a label to the RIGHT of the bar (0.20.5), never drawn over it
        self.bar_text = QLabel("0%")
        self.bar_text.setFixedWidth(max(BAR_TEXT_WIDTH, self.bar_text.fontMetrics().horizontalAdvance("100%  about 120–150 min left") + 10))  # fits the longest usual text
        self.bar_text.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.bar.valueChanged.connect(lambda _: self._show_eta())
        bar_row = QHBoxLayout()
        bar_row.addWidget(self.bar, 1)
        bar_row.addWidget(self.bar_text)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(settings.MIN_BOARD_SIZE, SLIDER_MAX)
        self.slider.setSingleStep(10)
        self.slider.setPageStep(10)
        self.spin = IntBox(settings.MIN_BOARD_SIZE, settings.MAX_BOARD_SIZE)  # exact number, linked to the slider (the slider stops at 300, the box goes to 1000)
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
        self.details = QTextEdit()  # rich text: the funnel's minus counts are red, the plus counts green (Z)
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
        self.logs_button = QPushButton("Logs")  # the newest run's documents, patents and failed sites (R11)
        self.logs_button.setToolTip("Open the newest run's documents, patents and list of failed sites")
        self.logs_button.clicked.connect(self._open_logs)
        row.addWidget(self.logs_button)
        self.prefs_button = QPushButton("⚙")  # Preferences (F1): one click opens Preferences directly; About is a link at the bottom of that window (R17)
        self.prefs_button.setToolTip("Preferences")
        self.prefs_button.setFixedWidth(34)
        self.prefs_button.clicked.connect(self._open_prefs)
        row.addWidget(self.prefs_button)
        self.tip_label = QLabel(about.TIP)  # always there: a short grey hint under the search box
        self.tip_label.setStyleSheet("color: #888; font-size: 11px;")
        self.notice_label = QLabel("ⓘ " + NOT_PERFECT)  # (0.28.6) one quiet line, never a popup: shown while the app is ready for a search, hidden for the whole run
        self.notice_label.setStyleSheet("color: #888; font-size: 11px;")
        self.intro_label = QLabel(self._intro_text())  # first launch only
        self.intro_label.setWordWrap(True)
        self.intro_label.setTextFormat(Qt.RichText)
        self.intro_label.setStyleSheet("color: #777; font-size: 11px;")
        self.intro_label.linkActivated.connect(lambda _: self._open_prefs())
        self._body = QWidget()  # (0.26) everything above the update bar lives in a scroll area: a small window scrolls instead of cutting off
        layout = QVBoxLayout(self._body)
        layout.addLayout(row)
        layout.addWidget(self.tip_label)
        layout.addWidget(self.notice_label)
        layout.addWidget(self.intro_label)
        self._show_intro()
        self.slider_label.setWordWrap(True)
        layout.addWidget(self.slider_label)  # (0.26) the label stands above the slider, so a narrow window keeps the slider usable
        size_row = QHBoxLayout()
        size_row.addWidget(self.patents_box)
        size_row.addWidget(self.slider, 1)
        size_row.addWidget(self.spin)
        size_row.addWidget(self.max_box)
        layout.addLayout(size_row)
        layout.addWidget(self.warn_label)
        layout.addWidget(self.filters_button)
        layout.addWidget(self.filters_box)
        layout.addLayout(bar_row)
        layout.addWidget(self.status)
        layout.addWidget(self.details_button)
        layout.addWidget(self.debug_box)
        layout.addWidget(self.details)
        layout.addStretch(1)  # spare height collects at the bottom: the status line stays right under the progress bar
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setWidget(self._body)
        self.update_bar = QPushButton("An update is available!")  # (0.26) a bar at the bottom of the window, never a popup; hidden during a run
        self.update_bar.setFlat(True)
        self.update_bar.setCursor(Qt.PointingHandCursor)
        self.update_bar.setStyleSheet("background: #1f6feb; color: white; padding: 6px; border: none;")
        self.update_bar.setVisible(False)
        self.update_bar.clicked.connect(self._update_bar_clicked)
        self._init_offline()  # (0.28.6) the offline bar exists before the layout that holds it
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.offline_bar, 0)
        outer.addWidget(self._scroll, 1)
        outer.addWidget(self.update_bar)
        self.slider.valueChanged.connect(self._slider_moved)
        self.slider.sliderReleased.connect(self._save_prefs)
        self.spin.valueChanged.connect(self._spin_changed)
        self.max_box.toggled.connect(self._max_toggled)
        self.filters_button.toggled.connect(lambda on: self._toggle_section(self.filters_box, on))
        self.details_button.toggled.connect(lambda on: self._toggle_section(self.details, on, self.debug_box))

        self.go.clicked.connect(self._go_clicked)
        self._eta = None
        self._last_ok = False
        self._eta_timer = QTimer(self)  # 'about 8-12 min left' next to the percentage, refreshed every few seconds (R31)
        self._eta_timer.setInterval(3000)
        self._eta_timer.timeout.connect(self._show_eta)
        self.box.returnPressed.connect(self.start)
        self._init_suggest()

    # -- actions -------------------------------------------------------------------
    def _toggle_section(self, widget: QWidget, on: bool, *more: QWidget) -> None:
        """Show or hide Details / Filters and fit the window height to its content: opening grows it, closing shrinks it back (the width the
        user chose stays)."""
        widget.setVisible(on)
        for extra in more:
            extra.setVisible(on)
        self._body.layout().activate()
        if self.isMaximized() or self.isFullScreen():
            return
        wanted = self._body.sizeHint().height() + (self.update_bar.sizeHint().height() if self.update_bar.isVisible() else 0)
        self.resize(self.width(), max(self.height(), wanted) if on else wanted)
    def _save_prefs(self, *_) -> None:
        self.prefs.board_size = self._count()
        self.prefs.deep = self.deep_box.isChecked()
        self.prefs.debug = self.debug_box.isChecked()
        self.prefs.patents = self.patents_box.currentData()
        self.prefs.pdf = "link" if self.pdf_box.currentIndex() == 1 else "save"
        self.prefs.allow = [n for n, c in self.filter_checks.items() if c.isChecked() == (n in filters.OPT_IN)]  # a filter: unticked = off
        try:
            settings.save(self.prefs, self._settings_path)
        except OSError:
            pass  # a read-only folder must never stop a search

    def _pick_suggestion(self, name: str) -> None:
        self.status.setTextFormat(Qt.PlainText)
        self.box.setText(name)
        if self._worker is None:
            self.start()

def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    runner: Runner = default_runner
    if "--provider" in argv and argv[argv.index("--provider") + 1] == "fixtures":
        # Developer smoke test: offline test images, no network, no CLIP.
        from wrf.providers.fixtures import FixturesProvider, fixture_scorer

        def runner(gun, progress, prefs):  # noqa: F811
            return run(gun, FixturesProvider(), score_fn=fixture_scorer(),
                       board_size=prefs.board_size, progress=progress)

    app_icon.use_own_taskbar_icon()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if app_icon.ICO.is_file():
        app.setWindowIcon(QIcon(str(app_icon.ICO)))  # every window of the app, and its taskbar button
    lock = single.InstanceLock()
    if not lock.acquire():  # one copy at a time: bring the running window to the front and leave
        ui_single.raise_running_window()
        return 0
    window = MainWindow(runner)
    listener = ui_single.Listener(window)  # noqa: F841  (kept alive until main() ends)
    window.show()
    gun, out = ui_selftest.parse(argv)
    if not gun:
        window._check_updates()  # (not in the self-test: it must not depend on the network)
    if gun:
        ui_selftest.attach(app, window, gun, out)
    code = app.exec()
    window.wait_for_worker()
    lock.release()
    return code


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    sys.exit(main())
