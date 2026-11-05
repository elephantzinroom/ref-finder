"""The update notice of the window (0.21.1; updates.py asks, this only shows). A mixin of MainWindow. Never blocks: the question runs in a small thread; a failure says nothing."""

from __future__ import annotations

import time

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout

from wrf import launch, updates

_RUNNING: set = set()


class _Checker(QThread):
    """The update check window's question: one GET of version.json in the background (updates.check_now never raises)."""

    done = Signal(object)  # updates.Check

    def run(self) -> None:
        self.done.emit(updates.check_now())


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
        """At start, when the checkbox in Preferences is on: ask once a day at most, in the background. A new version shows as a small notice, never as a popup."""
        today = time.strftime("%Y-%m-%d")
        if not self.prefs.check_updates or getattr(self, "_testing_no_exec", False) or not updates.due_today(self.prefs.last_update_check, today):
            return
        self.prefs.last_update_check = today
        self._save_prefs()
        asker = _Asker(self.prefs.skipped_version)
        asker.found.connect(self._show_update)
        asker.finished.connect(lambda: _RUNNING.discard(asker))
        _RUNNING.add(asker)
        asker.start()

    def _show_update(self, update: updates.Update) -> None:
        """A small notice in the main window's status line (Check for updates... in About opens the table); nothing is shown over a run in progress."""
        self._update_notice = updates.message(update) + " Check for updates (in About) shows what changed."
        if not getattr(self, "_busy", False):
            self.status.setText(self._update_notice)

    # -- the window ("Check for updates..." in About and Preferences) -----------------------------------------------------------------
    def _open_update_window(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Check for updates")
        dialog.resize(640, 300)
        layout = QVBoxLayout(dialog)
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Component", "Status", "Installed", "Available"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionMode(QTableWidget.NoSelection)
        note = QLabel("Checking ...")
        note.setWordWrap(True)
        layout.addWidget(table)
        layout.addWidget(note)
        buttons = QHBoxLayout()
        download, changelog, close = QPushButton("Download page"), QPushButton("What's new"), QPushButton("Close")
        for b in (download, changelog):
            b.setEnabled(False)
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        close.clicked.connect(dialog.accept)
        state: dict = {}

        def show(check: updates.Check) -> None:
            state["check"] = check
            table.setRowCount(len(check.rows))
            for r, row in enumerate(check.rows):
                for c, text in enumerate((row.component, row.status, row.installed, row.available)):
                    item = QTableWidgetItem(text)
                    if c == 1 and row.status == updates.NEW:
                        item.setForeground(QColor("#3fb950"))
                    table.setItem(r, c, item)
            note.setText(check.whats_new if check.reached and check.whats_new else ("" if check.reached else "Nothing was sent or changed. Try again when you are online."))
            download.setEnabled(True)
            changelog.setEnabled(True)

        download.clicked.connect(lambda: launch.open_url(state["check"].download_url))
        changelog.clicked.connect(lambda: launch.open_url(state["check"].changelog_url))
        checker = _Checker()
        checker.done.connect(show)
        checker.finished.connect(lambda: _RUNNING.discard(checker))
        _RUNNING.add(checker)
        self._update_dialog, self._update_table = dialog, table
        if getattr(self, "_testing_no_exec", False):
            show(updates.compare(None))  # (the self-test never asks the network)
            return
        checker.start()
        dialog.exec()
