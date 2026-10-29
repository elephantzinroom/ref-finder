"""The Preferences dialog (F1, F3) and the window's side of it (a mixin of MainWindow): where boards and the cache go, the cache limit, the board layout
direction (two picture buttons drawn in code), the one-time first-launch note and the free-space check before a run.

A deliberate exception to "no options" (docs/DECISIONS.md F1). Everything is saved in settings.json; nothing here is a credential.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from wrf import cache, config, launch, paths, settings

LAYOUTS = (("vertical", "Top to bottom"), ("horizontal", "Left to right"))
INTRO = "Boards are saved in {folder}. A 60-picture board takes about 170 MB. "


class LayoutTile(QWidget):
    """A small clickable picture of a board layout: blocks stacked (top to bottom) or side by side (left to right); the chosen one is outlined in the accent colour."""

    clicked = Signal(str)

    def __init__(self, direction: str, caption: str, parent=None):
        super().__init__(parent)
        self.direction, self.caption, self.selected = direction, caption, False
        self.setFixedSize(150, 110)
        self.setCursor(Qt.PointingHandCursor)

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.update()

    def mousePressEvent(self, event) -> None:
        self.clicked.emit(self.direction)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        accent = self.palette().highlight().color()
        p.setPen(QPen(accent if self.selected else QColor(150, 150, 150), 3 if self.selected else 1))
        p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 40) if self.selected else Qt.NoBrush)
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 6, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(accent if self.selected else QColor(120, 120, 120))
        x0, y0, w, h = 22, 14, self.width() - 44, 56
        for i in range(3):
            if self.direction == "vertical":
                p.drawRoundedRect(QRectF(x0, y0 + i * 19, w, 15), 2, 2)
            else:
                p.drawRoundedRect(QRectF(x0 + i * (w / 3), y0, w / 3 - 5, h), 2, 2)
        p.setPen(self.palette().text().color())
        p.drawText(QRectF(0, self.height() - 34, self.width(), 28), Qt.AlignCenter, self.caption)


def ask_move_default(parent, kind: str, old: Path, new: Path) -> str | None:
    """Changing a folder: "move" the existing files, "fresh" (start with an empty folder) or None (cancel)."""
    box = QMessageBox(parent)
    box.setWindowTitle("Change folder")
    box.setText(f"Move the existing files from\n{old}\nto\n{new}\n\nor start fresh in the new folder?")
    move = box.addButton("Move existing files", QMessageBox.AcceptRole)
    fresh = box.addButton("Start fresh", QMessageBox.DestructiveRole)
    box.addButton(QMessageBox.Cancel)
    box.exec()
    return "move" if box.clickedButton() is move else "fresh" if box.clickedButton() is fresh else None


class PreferencesDialog(QDialog):
    def __init__(self, prefs: settings.Settings, save: Callable[[], None], parent=None, ask_move: Callable = ask_move_default):
        super().__init__(parent)
        self.prefs, self._save, self._ask_move = prefs, save, ask_move
        self.setWindowTitle("Preferences")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        self.output_edit, self.cache_edit = QLineEdit(), QLineEdit()
        for edit in (self.output_edit, self.cache_edit):
            edit.setReadOnly(True)
        self.output_browse, self.output_open = QPushButton("Browse..."), QPushButton("Open folder")
        self.cache_browse, self.cache_clear = QPushButton("Browse..."), QPushButton("Clear cache")
        self.cache_label = QLabel()
        lay.addWidget(QLabel("Boards are saved in:"))
        lay.addLayout(self._row(self.output_edit, self.output_browse, self.output_open))
        lay.addWidget(QLabel("Picture cache folder:"))
        lay.addLayout(self._row(self.cache_edit, self.cache_browse, self.cache_clear))
        lay.addWidget(self.cache_label)
        self.limit = QDoubleSpinBox()
        self.limit.setRange(0.5, 100.0)
        self.limit.setSingleStep(0.5)
        self.limit.setSuffix(" GB")
        lim = QHBoxLayout()
        lim.addWidget(QLabel("Cache size limit:"))
        lim.addWidget(self.limit)
        lim.addStretch(1)
        lay.addLayout(lim)
        self.row_spin = QSpinBox()
        self.row_spin.setRange(3, 20)
        per = QHBoxLayout()
        per.addWidget(QLabel("Pictures per row:"))
        per.addWidget(self.row_spin)
        per.addStretch(1)
        lay.addLayout(per)
        lay.addWidget(QLabel("Board layout:"))
        self.tiles = {d: LayoutTile(d, text) for d, text in LAYOUTS}
        tiles = QHBoxLayout()
        for d, tile in self.tiles.items():
            tile.clicked.connect(self.set_layout)
            tiles.addWidget(tile)
        tiles.addStretch(1)
        lay.addLayout(tiles)
        done = QPushButton("Done")
        done.clicked.connect(self.accept)
        lay.addWidget(done, 0, Qt.AlignRight)
        self.output_browse.clicked.connect(lambda: self._browse("output"))
        self.cache_browse.clicked.connect(lambda: self._browse("cache"))
        self.output_open.clicked.connect(lambda: launch.open_folder(paths.output_dir()))
        self.cache_clear.clicked.connect(self.clear_cache)
        self.limit.valueChanged.connect(self.set_limit)
        self.row_spin.valueChanged.connect(self.set_per_row)
        self.refresh()

    @staticmethod
    def _row(*widgets) -> QHBoxLayout:
        row = QHBoxLayout()
        for i, w in enumerate(widgets):
            row.addWidget(w, 1 if i == 0 else 0)
        return row

    def refresh(self) -> None:
        self.output_edit.setText(str(paths.output_dir()))
        self.cache_edit.setText(str(paths.cache_dir()))
        self.cache_label.setText(f"Cache now: {paths.folder_size_mb(paths.cache_dir() / 'images') + paths.folder_size_mb(paths.cache_dir() / 'video'):.0f} MB")
        self.limit.blockSignals(True)
        self.limit.setValue(self.prefs.cache_limit_gb)
        self.limit.blockSignals(False)
        self.row_spin.blockSignals(True)
        self.row_spin.setValue(self.prefs.per_row)
        self.row_spin.blockSignals(False)
        for d, tile in self.tiles.items():
            tile.set_selected(d == self.prefs.layout)

    def _browse(self, kind: str) -> None:
        start = str(paths.output_dir() if kind == "output" else paths.cache_dir())
        chosen = QFileDialog.getExistingDirectory(self, "Choose a folder", start)
        if chosen:
            self.set_folder(kind, Path(chosen))

    def set_folder(self, kind: str, new: Path) -> bool:
        """Change the output or cache folder: it must be writable; existing files are moved or left behind (the user is asked). False when nothing changed."""
        old = paths.output_dir() if kind == "output" else paths.cache_dir()
        if Path(new) == old:
            return False
        if not paths.writable(Path(new)):
            QMessageBox.warning(self, "Folder", f"The program cannot write to\n{new}\nPlease choose another folder.")
            return False
        choice = self._ask_move(self, kind, old, Path(new)) if old.is_dir() and any(old.iterdir()) else "fresh"
        if choice is None:
            return False
        if choice == "move":
            paths.move_contents(old, Path(new))
        default = config.OUTPUT_DIR if kind == "output" else config.CACHE_DIR
        setattr(self.prefs, "output_dir" if kind == "output" else "cache_dir", "" if Path(new) == default else str(new))
        self._changed()
        return True

    def clear_cache(self) -> float:
        freed = cache.clear(paths.cache_dir())
        self.refresh()
        return freed

    def set_limit(self, gb: float) -> None:
        self.prefs.cache_limit_gb = gb
        self._changed()

    def set_per_row(self, n: int) -> None:
        self.prefs.per_row = n
        self._changed()

    def set_layout(self, direction: str) -> None:
        self.prefs.layout = direction
        self._changed()

    def _changed(self) -> None:
        self._save()
        paths.configure(self.prefs)
        self.refresh()


class PrefsMixin:
    """The window's gear button, the first-launch note and the free-space question before a run."""

    def _open_prefs(self) -> None:
        PreferencesDialog(self.prefs, self._save_prefs, self).exec()

    def _intro_text(self) -> str:
        return INTRO.format(folder=paths.output_dir()) + '<a href="prefs">Change this in Preferences</a>'

    def _show_intro(self) -> None:
        """The one-time note under the search box (first launch only; it goes away for good once it was shown and a search started or it was closed)."""
        self.intro_label.setVisible(not self.prefs.intro_seen)

    def _close_intro(self) -> None:
        self.prefs.intro_seen = True
        self._save_prefs()
        self._show_intro()

    def _space_ok(self) -> bool:
        """Before a run: a warning when the output drive has less free space than the board needs; False when the user chooses not to go on."""
        low = paths.low_space(paths.output_dir(), self._count())
        if not low:
            return True
        return self._ask_low_space(*low)

    def _ask_low_space(self, free_mb: float, need_mb: float) -> bool:
        """Tests replace this. True = go on anyway; False = stop (the user may then pick another folder in Preferences)."""
        box = QMessageBox(self)
        box.setWindowTitle("Not much free space")
        box.setText(f"Only {free_mb:.0f} MB are free where boards are saved; this board needs about {need_mb:.0f} MB.")
        other = box.addButton("Pick another folder", QMessageBox.AcceptRole)
        box.addButton("Go on anyway", QMessageBox.DestructiveRole)
        box.exec()
        if box.clickedButton() is other:
            self._open_prefs()
            return False
        return True
