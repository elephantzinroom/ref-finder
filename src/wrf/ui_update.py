"""The update notice of the window (0.21.1; updates.py asks, this only shows). A mixin of MainWindow. Never blocks: the question runs in a small thread; a failure says nothing."""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from wrf import config, launch, updates
from wrf.ui_layout import pack, wrap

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
        if not self.prefs.check_updates or getattr(self, "_testing_no_exec", False) or not (updates.due_today(self.prefs.last_update_check, today) or os.environ.get(config.VERSION_URL_ENV)):  # (a test address from WRF_VERSION_URL is asked at every start)
            return
        self.prefs.last_update_check = today
        self._save_prefs()
        asker = _Asker(self.prefs.skipped_version)
        asker.found.connect(self._show_update)
        asker.finished.connect(lambda: _RUNNING.discard(asker))
        _RUNNING.add(asker)
        asker.start()

    def _show_update(self, update: updates.Update) -> None:
        """(0.26) A bar at the bottom of the main window: "An update is available!" (a click opens the question). No popup, and nothing over a run in progress."""
        self._update_notice = updates.message(update)
        self._pending_update = update
        self._refresh_update_bar()

    def _refresh_update_bar(self) -> None:
        bar = getattr(self, "update_bar", None)
        if bar is not None:
            bar.setVisible(getattr(self, "_pending_update", None) is not None and not getattr(self, "_busy", False))

    def _update_bar_clicked(self) -> None:
        update = getattr(self, "_pending_update", None)
        if update is not None:
            self._ask_download(update.version, update.url or "", "")

    # -- the dialogs ----------------------------------------------------------------------------------------------------------------------
    def _ask_download(self, latest: str, download_url: str, changelog_url: str) -> None:
        """"Update is available": current and latest version, a changelog link, Yes opens the download page (0.26)."""
        from wrf import config, version

        dialog = QDialog(self)
        dialog.setWindowTitle("Update is available")
        layout = QVBoxLayout()
        head = QLabel("Weapon Reference Finder update is available")
        head.setStyleSheet("font-size: 14pt;")
        head.setWordWrap(True)
        layout.addWidget(head)
        layout.addWidget(wrap(QLabel("Would you like to download it?")))
        layout.addWidget(wrap(QLabel(f"Current version: {version.version()}    Latest version: {latest}")))
        link = QLabel(f'<a href="x">View changelog</a>')
        link.setTextFormat(Qt.RichText)
        link.linkActivated.connect(lambda _: launch.open_url(changelog_url or config.CHANGELOG_URL))
        layout.addWidget(link)
        buttons = QHBoxLayout()
        yes, no = QPushButton("Yes"), QPushButton("No")
        buttons.addStretch(1)
        buttons.addWidget(yes)
        buttons.addWidget(no)
        pack(dialog, layout, buttons)
        yes.clicked.connect(lambda: (launch.open_url(download_url or config.DOWNLOAD_URL), dialog.accept()))
        no.clicked.connect(dialog.reject)
        yes.setDefault(True)
        self._update_dialog = dialog
        if not getattr(self, "_testing_no_exec", False):
            dialog.exec()

    def _open_update_window(self) -> None:
        """The manual check (Preferences): the question when a newer version exists, else one plain sentence."""
        from wrf import version

        if getattr(self, "_testing_no_exec", False):
            self._finish_manual_check(updates.compare(None, cause=updates.NOT_SET, detail="self-test"))  # (the self-test never asks the network)
            return
        checker = _Checker()
        checker.done.connect(self._finish_manual_check)
        checker.finished.connect(lambda: _RUNNING.discard(checker))
        _RUNNING.add(checker)
        checker.start()

    def _finish_manual_check(self, check: updates.Check) -> None:
        from wrf import version

        self._update_check = check
        app = check.rows[0]
        details = ""
        if not check.reached:
            text = check.problem
            details = check.detail
        elif check.new_anywhere and app.status == updates.NEW:
            self._ask_download(app.available, check.download_url, check.changelog_url)
            return
        else:
            text = f"You're using the latest version ({version.version()})."
        self._update_message = text
        if not getattr(self, "_testing_no_exec", False):
            box = QMessageBox(QMessageBox.Information, "Check for updates", text, QMessageBox.Ok, self)
            if details:
                box.setDetailedText(details)  # the "Details" line: the actual error
            box.exec()
