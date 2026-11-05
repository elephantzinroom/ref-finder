"""The Logs button (R11): a small window with three bordered buttons - Documents, Patents, Failed sites - that open the newest run's files.
The buttons are centred, equally wide and evenly spaced, the window fits them with a small margin. An enabled button lights up on hover and keyboard focus
(slightly lighter, the border in the app's accent colour) and is a little darker when pressed; a disabled one (nothing for that run) stays grey, with a tooltip
saying why. A mixin of MainWindow."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QDialog, QLayout, QPushButton, QVBoxLayout

from wrf import debug_zip, launch, paths, runfiles

ROWS = (("documents", "Documents"), ("patents", "Patents"), ("failed", "Failed sites"))
WHY = {"documents": "No documents in this run", "patents": "No patents in this run", "failed": "No failed sites in this run"}
BUTTON_WIDTH = 190
MARGIN = 18
SPACING = 10


def style_sheet(palette: QPalette) -> str:
    """The look of the three buttons from the palette: the accent colour is the window's own highlight colour (the progress fill, the Filters / Details labels); Qt's Highlight is the selection colour and can be a different red."""
    accent = palette.color(getattr(QPalette, "Accent", QPalette.Highlight))  # the system accent (Qt 6.6+): the colour of the progress fill and the Filters / Details labels
    base = palette.color(QPalette.Button)
    text = palette.color(QPalette.ButtonText)
    grey = palette.color(QPalette.Disabled, QPalette.ButtonText)
    return (
        f"QPushButton {{ border: 1px solid #888888; border-radius: 3px; padding: 8px 12px; text-align: center; background-color: {base.name()}; color: {text.name()}; }}"
        f"QPushButton:enabled:hover, QPushButton:enabled:focus {{ background-color: {base.lighter(112).name()}; border: 1px solid {accent.name()}; }}"
        f"QPushButton:enabled:pressed {{ background-color: {base.darker(112).name()}; border: 1px solid {accent.name()}; }}"
        f"QPushButton:disabled {{ color: {grey.name()}; background-color: {base.name()}; border: 1px solid {QColor(grey).name()}; }}"
    )


class LogsMixin:
    def _newest_run_dir(self):
        last = getattr(self, "_last_out_dir", None)
        return last if last is not None and runfiles.find(last, "summary") else runfiles.newest_run(paths.output_dir())

    def _open_logs(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Logs")
        files = runfiles.log_files(self._newest_run_dir())
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        layout.setSpacing(SPACING)
        layout.setSizeConstraint(QLayout.SetFixedSize)  # the window is exactly as big as its three buttons plus the margin
        dialog.setStyleSheet(style_sheet(dialog.palette()))
        dialog.rows = {}
        for kind, title in ROWS:
            button = QPushButton(title)
            button.setFixedWidth(BUTTON_WIDTH)
            enabled = files[kind] is not None
            button.setEnabled(enabled)
            button.setToolTip("" if enabled else WHY[kind])
            button.clicked.connect(lambda _=False, k=kind: self._open_log(files[k], k))
            layout.addWidget(button)  # (a layout centres a fixed-width widget in a window that is only as wide as the widget plus the margin)
            dialog.rows[kind] = button
        save = QPushButton("Save debug files")  # H4: one click, one zip of the five debug files
        save.setFixedWidth(BUTTON_WIDTH)
        have = bool(debug_zip.files_of(self._newest_run_dir()) or debug_zip.crash_files())
        save.setEnabled(have)
        save.setToolTip("Zips this run's summary, debug log, failed-sites list, debug.csv and sources.csv into Documents\\WeaponReferenceFinder" if have else "No run to save yet")
        save.clicked.connect(lambda _=False: self._save_debug_files())
        layout.addWidget(save)
        dialog.save_button = save
        self._logs_dialog = dialog
        if not getattr(self, "_testing_no_exec", False):
            dialog.exec()

    def _save_debug_files(self) -> None:
        """Zip the newest run's five debug files; the status line says where the zip is (nothing is opened)."""
        try:
            target = debug_zip.make(self._newest_run_dir())
        except OSError as exc:
            self.status.setText(f"Could not save the debug files: {exc}")
            return
        self.status.setText(f"Saved the debug files: {target}" if target else "No run to save yet.")

    def _open_log(self, path, kind: str) -> None:
        if path is None:
            return
        (launch.open_in_notepad if kind == "failed" else launch.open_file)(path)
