"""The update notice of the window (0.21.1; updates.py asks, this only shows). A mixin of MainWindow. Never blocks: the question runs in a small thread; a failure says nothing."""

from __future__ import annotations

import time

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressDialog, QPushButton, QVBoxLayout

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


class _Downloader(QThread):
    """(2026-12-16) Install: the installer downloaded and checked in the background (updates.download_installer)."""

    progress = Signal(int, int)  # MB done, MB in all (0: unknown)
    done = Signal(object)  # the installer's Path, or the InstallFailed / Cancelled it raised

    def __init__(self, url: str, sha256: str):
        super().__init__()
        self._url, self._sha256, self.stop = url, sha256, False

    def run(self) -> None:
        import tempfile
        from pathlib import Path

        try:
            path = updates.download_installer(self._url, self._sha256, Path(tempfile.gettempdir()) / "WeaponReferenceFinder-update",
                                              progress=lambda d, t: self.progress.emit(d >> 20, t >> 20), cancelled=lambda: self.stop)
            self.done.emit(path)
        except (updates.InstallFailed, updates.Cancelled) as exc:
            self.done.emit(exc)
        except Exception as exc:  # (never a library error in the window)
            self.done.emit(updates.InstallFailed(f"Couldn't download the update ({type(exc).__name__})."))


class UpdateMixin:
    def _check_updates(self) -> None:
        """At start, when the checkbox in Preferences is on: ask in the background at every start (2026-12-16, like KeePass; it was once a day).
        A new version shows as a small notice, never as a popup."""
        today = time.strftime("%Y-%m-%d")
        if not self.prefs.check_updates or getattr(self, "_testing_no_exec", False):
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
            self._ask_download(update.version, update.url or "", "", update.installer, update.sha256)

    # -- the dialogs ----------------------------------------------------------------------------------------------------------------------
    def _ask_download(self, latest: str, download_url: str, changelog_url: str, installer: str = "", sha256: str = "") -> None:
        """"Update is available": current and latest version, a changelog link and two buttons (2026-12-16): Install (download, check, install)
        or Skip (asked again at the next start). A copy that cannot install itself (the portable zip, the source code, an unsigned notice) gets
        Download (the download page) instead of Install."""
        from wrf import config, version

        dialog = QDialog(self)
        dialog.setWindowTitle("Update is available")
        layout = QVBoxLayout()
        head = QLabel("Weapon Reference Finder update is available")
        head.setStyleSheet("font-size: 14pt;")
        head.setWordWrap(True)
        layout.addWidget(head)
        install = bool(installer and sha256 and updates.can_install())
        layout.addWidget(wrap(QLabel("Would you like to install it now?" if install else "Would you like to download it?")))
        layout.addWidget(wrap(QLabel(f"Current version: {version.version()}    Latest version: {latest}")))
        link = QLabel(f'<a href="x">View changelog</a>')
        link.setTextFormat(Qt.RichText)
        link.linkActivated.connect(lambda _: launch.open_url(changelog_url or config.CHANGELOG_URL))
        layout.addWidget(link)
        buttons = QHBoxLayout()
        yes, no = QPushButton("Install" if install else "Download"), QPushButton("Skip")
        buttons.addStretch(1)
        buttons.addWidget(yes)
        buttons.addWidget(no)
        pack(dialog, layout, buttons)
        if install:
            yes.clicked.connect(lambda: (dialog.accept(), self._install_update(installer, sha256, download_url)))
        else:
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
            self._ask_download(app.available, check.download_url, check.changelog_url, check.installer, check.sha256)
            return
        else:
            text = f"You're using the latest version ({version.version()})."
        self._update_message = text
        if not getattr(self, "_testing_no_exec", False):
            box = QMessageBox(QMessageBox.Information, "Check for updates", text, QMessageBox.Ok, self)
            if details:
                box.setDetailedText(details)  # the "Details" line: the actual error
            box.exec()

    # -- Install (2026-12-16) -----------------------------------------------------------------------------------------------------------------
    def _install_update(self, installer: str, sha256: str, download_url: str) -> None:
        """Download with a progress window (Cancel stops it), check the file, start the installer and close: the installer shows its own
        progress and starts the new version when it is done. Not during a search."""
        if getattr(self, "_busy", False):
            QMessageBox.information(self, "Install update", "Please wait until the search has finished, then install the update.")
            return
        box = QProgressDialog("Downloading the update...", "Cancel", 0, 0, self)
        box.setWindowTitle("Install update")
        box.setWindowModality(Qt.WindowModal)
        box.setMinimumDuration(0)
        worker = _Downloader(installer, sha256)

        def moved(done_mb: int, total_mb: int) -> None:
            if total_mb:
                box.setMaximum(total_mb)
                box.setValue(min(done_mb, total_mb))
                box.setLabelText(f"Downloading the update... {done_mb} of {total_mb} MB")

        def finished(result) -> None:
            box.reset()
            if isinstance(result, updates.Cancelled):
                return
            if isinstance(result, updates.InstallFailed):
                again = QMessageBox(QMessageBox.Warning, "Install update", str(result), QMessageBox.Ok, self)
                page = again.addButton("Open download page", QMessageBox.ActionRole)
                again.exec()
                if again.clickedButton() is page:
                    launch.open_url(download_url or config.DOWNLOAD_URL)
                return
            try:
                updates.start_installer(result)
            except OSError as exc:
                QMessageBox.warning(self, "Install update", f"Couldn't start the installer ({exc.strerror or type(exc).__name__}).")
                return
            self._installing_update = True
            QApplication.quit()  # the installer replaces the files once this window is gone, then starts the new version

        worker.progress.connect(moved)
        worker.done.connect(finished)
        box.canceled.connect(lambda: setattr(worker, "stop", True))
        worker.finished.connect(lambda: _RUNNING.discard(worker))
        _RUNNING.add(worker)
        self._update_download = worker
        worker.start()
