"""The Logs button (R11): a small window with three bordered rows - Documents, Patents, Failed sites - that open the newest run's files.
A row is greyed out when the run has nothing for it. A mixin of MainWindow."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QPushButton, QVBoxLayout

from wrf import launch, paths, runfiles

ROWS = (("documents", "Documents"), ("patents", "Patents"), ("failed", "Failed sites"))


class LogsMixin:
    def _newest_run_dir(self):
        last = getattr(self, "_last_out_dir", None)
        return last if last is not None and runfiles.find(last, "summary") else runfiles.newest_run(paths.output_dir())

    def _open_logs(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Logs")
        files = runfiles.log_files(self._newest_run_dir())
        layout = QVBoxLayout(dialog)
        dialog.rows = {}
        for kind, title in ROWS:
            button = QPushButton(title)
            button.setEnabled(files[kind] is not None)
            button.setStyleSheet("QPushButton { border: 1px solid #888; padding: 6px 18px; text-align: left; }")
            button.clicked.connect(lambda _=False, k=kind: self._open_log(files[k], k))
            layout.addWidget(button)
            dialog.rows[kind] = button
        self._logs_dialog = dialog
        if not getattr(self, "_testing_no_exec", False):
            dialog.exec()

    def _open_log(self, path, kind: str) -> None:
        if path is None:
            return
        (launch.open_in_notepad if kind == "failed" else launch.open_file)(path)
