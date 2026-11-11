"""Preferences > Advanced (0.27): use a SearXNG the user has already set up as an extra search engine.

Two windows: a warning that stays shut for 10 seconds (shown the first time only) and the Advanced page itself: what was found (Docker or Podman, a SearXNG container, the
connection), Check again / Start SearXNG (only an existing container) / Connect, the address, the "Use SearXNG in searches" box, and the JSON hint with a line to copy.
Nothing is shipped, downloaded or installed by the app, and there is no install guide here."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from wrf import searxng_check, settings
from wrf.ui_layout import pack, wrap

HINT = "More results, risk of being blocked."
WARNING = ("Advanced search adds a SearXNG that you have already set up yourself as one more search engine next to the built-in search.\n\n"
           "It brings more results, but it sends more searches from your connection, and search engines may temporarily block you for it. "
           "Only continue if you know what SearXNG is and run one yourself.")
FOOTER = "Works only with a SearXNG you have already set up. SearXNG is AGPL-3.0 software by the SearXNG project. It isn't part of this app."
JSON_HELP = "SearXNG answers, but its JSON output is off, so the app can't read the results. In its settings.yml, under search:, add this line and restart SearXNG:"
BAD_ADDRESS_NOTE = "That is not a web address the app can use. Write it like http://localhost:8888."
WAIT = 10  # seconds the warning's Continue button stays shut

_JOBS: set = set()  # a running QThread is kept referenced until it has finished: Qt aborts the whole program if one is destroyed


class _Job(QThread):
    done = Signal(object)

    def __init__(self, fn: Callable[[], object]):
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except Exception:  # a failed look is shown as "nothing found", never a traceback
            self.done.emit(None)


def _start(job: _Job, slot) -> None:
    job.done.connect(slot)
    _JOBS.add(job)
    job.finished.connect(lambda: _JOBS.discard(job))
    job.start()


class AdvancedWarning(QDialog):
    """The warning before the Advanced page: Continue opens after `seconds` seconds, Cancel at once."""

    def __init__(self, parent=None, seconds: int = WAIT):
        super().__init__(parent)
        self.setWindowTitle("Advanced")
        self.setMinimumWidth(460)
        self.left = seconds
        lay = QVBoxLayout()
        lay.addWidget(wrap(QLabel(WARNING)))
        self.cancel_button, self.continue_button = QPushButton("Cancel"), QPushButton()
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        row.addWidget(self.continue_button)
        pack(self, lay, row)
        self.cancel_button.setDefault(True)
        self.cancel_button.clicked.connect(self.reject)
        self.continue_button.clicked.connect(self.accept)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self._show_wait()
        if seconds > 0:
            self.timer.start(1000)

    def _show_wait(self) -> None:
        self.continue_button.setEnabled(self.left <= 0)
        self.continue_button.setText("Continue" if self.left <= 0 else f"Continue ({self.left})")

    def tick(self) -> None:
        self.left = max(0, self.left - 1)
        self._show_wait()
        if self.left <= 0:
            self.timer.stop()


class AdvancedDialog(QDialog):
    def __init__(self, prefs: settings.Settings, save: Callable[[], None], parent=None):
        super().__init__(parent)
        self.prefs, self._save = prefs, save
        self.status = searxng_check.Status(url=prefs.searxng_url)
        self.setWindowTitle("Advanced")
        self.setMinimumWidth(520)
        lay = QVBoxLayout()
        head = QLabel("<b>SearXNG</b>")
        lay.addWidget(head)
        hint = wrap(QLabel(HINT))  # (0.28) the one-line description of the page
        hint.setStyleSheet("color: #777;")
        lay.addWidget(hint)
        grid = QGridLayout()
        self.value_labels: dict[str, QLabel] = {}
        for i, name in enumerate(("Docker / Podman", "SearXNG container", "Connection")):
            grid.addWidget(QLabel(name + ":"), i, 0)
            self.value_labels[name] = QLabel("-")
            wrap(self.value_labels[name])
            grid.addWidget(self.value_labels[name], i, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        self.check_button, self.start_button, self.connect_button = QPushButton("Check again"), QPushButton("Start SearXNG"), QPushButton("Connect")
        buttons = QHBoxLayout()
        for b in (self.check_button, self.start_button, self.connect_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay.addLayout(buttons)
        lay.addWidget(QLabel("Address:"))
        self.url_edit = QLineEdit(prefs.searxng_url)
        self.url_edit.setPlaceholderText(searxng_check.DEFAULT_URL)
        lay.addWidget(self.url_edit)
        self.url_note = wrap(QLabel(BAD_ADDRESS_NOTE))  # shown, in red, only when the address cannot be a web address
        self.url_note.setStyleSheet("color: #e5534b;")
        self.url_note.setVisible(False)
        lay.addWidget(self.url_note)
        self.use_box = QCheckBox("Use SearXNG in searches")
        self.use_box.setChecked(prefs.searxng_on)
        lay.addWidget(self.use_box)
        self.json_help = wrap(QLabel(JSON_HELP))
        self.json_line = QLineEdit(searxng_check.JSON_LINE)
        self.json_line.setReadOnly(True)
        self.copy_button = QPushButton("Copy")
        self.json_row = QHBoxLayout()
        self.json_row.addWidget(self.json_line, 1)
        self.json_row.addWidget(self.copy_button)
        lay.addWidget(self.json_help)
        lay.addLayout(self.json_row)
        footer = wrap(QLabel(FOOTER))
        footer.setStyleSheet("color: #777; font-size: 11px;")
        lay.addWidget(footer)
        done = QPushButton("Done")
        done.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(done)
        pack(self, lay, bottom)
        self.check_button.clicked.connect(self.check_again)
        self.start_button.clicked.connect(self.start_searxng)
        self.connect_button.clicked.connect(self.connect_now)
        self.use_box.toggled.connect(self.set_use)
        self.copy_button.clicked.connect(self.copy_line)
        self.url_edit.editingFinished.connect(self._url_edited)
        self.show_status(self.status)

    # -- what the page shows -----------------------------------------------------------------------
    def show_status(self, s: searxng_check.Status) -> None:
        self.status = s
        for label, text in searxng_check.summary(s):
            self.value_labels[label].setText(text)
        self.start_button.setEnabled(bool(s.tool and s.stopped))
        ok = s.connection == searxng_check.OK
        self.use_box.setEnabled(ok or self.use_box.isChecked())
        bad = s.connection == searxng_check.BAD_ADDRESS  # the address box is red only for this: it is not a web address
        self.url_edit.setStyleSheet("border: 1px solid #e5534b;" if bad else "")
        self.url_note.setVisible(bad)
        show_json = s.connection == searxng_check.NO_JSON
        self.json_help.setVisible(show_json)
        self.json_line.setVisible(show_json)
        self.copy_button.setVisible(show_json)
        self.copy_button.setEnabled(show_json)

    def _address(self) -> str:
        return searxng_check.clean_url(self.url_edit.text()) or ""

    def _url_edited(self) -> None:
        url = self._address()
        if url:
            self.prefs.searxng_url = url
            self._save()

    # -- the buttons -------------------------------------------------------------------------------
    def check_again(self) -> None:
        """Look again (Docker / Podman, the container, the address) in the background."""
        url = self._address() or searxng_check.DEFAULT_URL
        for b in (self.check_button, self.start_button, self.connect_button):
            b.setEnabled(False)
        _start(_Job(lambda: searxng_check.check(url)), self._checked)

    def _checked(self, s) -> None:
        for b in (self.check_button, self.connect_button):
            b.setEnabled(True)
        self.show_status(s if s is not None else searxng_check.Status(url=self._address()))

    def start_searxng(self) -> None:
        """Start the existing stopped container (never creates or installs one), then look again."""
        s = self.status
        if not (s.tool and s.stopped):
            return
        tool, name = s.tool, s.stopped[0].name
        self.start_button.setEnabled(False)
        self.value_labels["SearXNG container"].setText(f"starting {name}...")
        _start(_Job(lambda: searxng_check.start_container(tool, name)), lambda _ok: QTimer.singleShot(3000, self.check_again))

    def connect_now(self) -> None:
        """Try the address; when SearXNG answers with JSON the box can be ticked."""
        url = self._address()
        if not url:
            self.show_status(searxng_check.Status(self.status.tool, self.status.containers, searxng_check.BAD_ADDRESS, self.url_edit.text()))
            return
        self.prefs.searxng_url = url
        self._save()
        self.connect_button.setEnabled(False)
        s0 = self.status
        _start(_Job(lambda: searxng_check.Status(s0.tool, s0.containers, searxng_check.probe(url), url)), self._connected)

    def _connected(self, s) -> None:
        self.connect_button.setEnabled(True)
        if s is not None:
            self.show_status(s)

    def set_use(self, on: bool) -> None:
        self.prefs.searxng_on = bool(on)
        self._save()

    def copy_line(self) -> None:
        QApplication.clipboard().setText(searxng_check.JSON_LINE)


def open_advanced(prefs: settings.Settings, save: Callable[[], None], parent=None, *, execute: bool = True, seconds: int = WAIT) -> QDialog | None:
    """The Advanced... button: the warning the first time only (Cancel stops here), then the page. `execute` False: build the window and return it (tests, screenshots)."""
    if not prefs.advanced_warned:
        warning = AdvancedWarning(parent, seconds)
        if not execute:
            return warning
        if warning.exec() != QDialog.Accepted:
            return None
        prefs.advanced_warned = True
        save()
    page = AdvancedDialog(prefs, save, parent)
    if execute:
        QTimer.singleShot(0, page.check_again)
        page.exec()
        return None
    return page
