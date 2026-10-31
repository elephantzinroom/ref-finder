"""The update notice of the window (0.21.1; updates.py asks, this only shows). A mixin of MainWindow. Never blocks: the question runs in a small thread; a failure says nothing."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QMessageBox

from wrf import launch, updates

_RUNNING: set = set()


class _Asker(QThread):
    found = Signal(object)  # updates.Update

    def __init__(self, skipped: str):
        super().__init__()
        self._skipped = skipped

    def run(self) -> None:
        try:
            update = updates.newer(self._skipped)
        except Exception:
            update = None
        if update is not None:
            self.found.emit(update)


class UpdateMixin:
    def _check_updates(self) -> None:
        """At start, when the checkbox in Preferences is on: ask once, in the background."""
        if not self.prefs.check_updates or getattr(self, "_testing_no_exec", False):
            return
        asker = _Asker(self.prefs.skipped_version)
        asker.found.connect(self._show_update)
        asker.finished.connect(lambda: _RUNNING.discard(asker))
        _RUNNING.add(asker)
        asker.start()

    def _show_update(self, update: updates.Update) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Update available")
        box.setText(updates.message(update))
        open_btn = box.addButton("Open download page", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        skip_btn = box.addButton("Skip this version", QMessageBox.DestructiveRole)
        self._update_box = box
        if getattr(self, "_testing_no_exec", False):
            return
        box.exec()
        if box.clickedButton() is open_btn and update.url:
            launch.open_url(update.url)
        elif box.clickedButton() is skip_btn:
            self.prefs.skipped_version = update.version
            self._save_prefs()
