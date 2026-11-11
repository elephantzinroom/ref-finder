"""The Preferences dialog (F1, F3) and the window's side of it (a mixin of MainWindow): where boards and the cache go, the cache limit, the board layout
direction (two picture buttons drawn in code), the one-time first-launch note and the free-space check before a run.

A deliberate exception to "no options" (docs/DECISIONS.md F1). Everything is saved in settings.json; nothing here is a credential.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from wrf.ui_layout import pack
from wrf.ui_spin import DecimalBox, IntBox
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

    def block_rects(self) -> list[QRectF]:
        """The three blocks: one square picture; "left to right" is the same picture turned 90 degrees. Centred above the caption."""
        size, thick = 56.0, 15.0
        gap = (size - 3 * thick) / 2
        x0, y0 = (self.width() - size) / 2, (self.height() - 34 - size) / 2 + 2
        step = thick + gap
        if self.direction == "vertical":
            return [QRectF(x0, y0 + i * step, size, thick) for i in range(3)]
        return [QRectF(x0 + i * step, y0, thick, size) for i in range(3)]

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        accent = self.palette().highlight().color()
        p.setPen(QPen(accent if self.selected else QColor(150, 150, 150), 3 if self.selected else 1))
        p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 40) if self.selected else Qt.NoBrush)
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 6, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(accent if self.selected else QColor(120, 120, 120))
        for rect in self.block_rects():
            p.drawRoundedRect(rect, 2, 2)
        p.setPen(self.palette().text().color())
        p.drawText(QRectF(0, self.height() - 34, self.width(), 28), Qt.AlignCenter, self.caption)


_JOBS: set = set()


class SizeJob(QThread):
    """Measures the boards folder and the cache folder away from the window's thread (R35)."""

    done = Signal(float, int, float)

    def __init__(self, output: Path, cache: Path, parent=None):
        super().__init__(parent)
        self._output, self._cache = output, cache

    def run(self) -> None:
        out = paths.folder_size_mb(self._output)
        boards = paths.board_count(self._output)
        cache_mb = paths.folder_size_mb(self._cache / "images")
        self.done.emit(out, boards, cache_mb)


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
        lay = QVBoxLayout()
        self.output_edit, self.cache_edit = QLineEdit(), QLineEdit()
        for edit in (self.output_edit, self.cache_edit):
            edit.setReadOnly(True)
        self.output_browse, self.output_open = QPushButton("Browse..."), QPushButton("Open folder")
        self.cache_browse, self.cache_clear = QPushButton("Browse..."), QPushButton("Clear cache")
        self.cache_label = QLabel()  # "Uses 75 MB" (R35)
        self.output_label = QLabel()  # "Uses 9.3 GB (28 boards)"
        lay.addWidget(QLabel("Boards are saved in:"))
        lay.addLayout(self._row(self.output_edit, self.output_browse, self.output_open))
        lay.addWidget(self.output_label)
        lay.addWidget(QLabel("Picture cache folder:"))
        lay.addLayout(self._row(self.cache_edit, self.cache_browse, self.cache_clear))
        lay.addWidget(self.cache_label)
        self.limit = DecimalBox(0.1, 100.0, 1)  # in the unit chosen next to it (R34); stored in MB
        self.unit = QComboBox()
        self.unit.addItems(["MB", "GB"])
        lim = QHBoxLayout()
        lim.addWidget(QLabel("Cache size limit:"))
        lim.addWidget(self.limit)
        lim.addWidget(self.unit)
        lim.addStretch(1)
        lay.addLayout(lim)
        self.limit_warn = QLabel()
        self.limit_warn.setStyleSheet("color: #b7791f; font-size: 11px;")
        self.limit_warn.setVisible(False)
        lay.addWidget(self.limit_warn)
        self.update_box = QCheckBox("Check for updates when the app starts")
        self.update_box.setChecked(self.prefs.check_updates)
        self.update_box.setToolTip("Checks at startup whether a newer version exists. Nothing about you is sent.")
        self.update_box.toggled.connect(self.set_check_updates)
        lay.addWidget(self.update_box)
        self.update_now = QPushButton("Check for updates now...")
        self.update_now.clicked.connect(lambda: getattr(self.parent(), "_open_update_window", lambda: None)())  # (the window's "Check for updates" table)
        lay.addWidget(self.update_now, 0, Qt.AlignLeft)
        self.row_spin = IntBox(2, 30)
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
        self.advanced_button = QPushButton("Advanced...")  # (0.27) a SearXNG the user has set up: a warning the first time, then the page
        self.advanced_button.clicked.connect(self.open_advanced)
        hint = QLabel("More results, risk of being blocked.")
        hint.setStyleSheet("color: #777; font-size: 11px;")
        adv = QHBoxLayout()
        adv.addWidget(self.advanced_button)
        adv.addWidget(hint)
        adv.addStretch(1)
        lay.addLayout(adv)
        done = QPushButton("Done")
        done.clicked.connect(self.accept)
        self.about_link = QLabel('<a href="about">About</a>')  # plain text link, bottom-left: opens the About window (R17)
        self.about_link.linkActivated.connect(self._open_about)
        bottom = QHBoxLayout()
        bottom.addWidget(self.about_link, 0, Qt.AlignLeft)
        bottom.addStretch(1)
        bottom.addWidget(done)
        pack(self, lay, bottom)  # (0.28) content on top, Done and About pinned at the bottom, a scroll bar when the window is low
        self.output_browse.clicked.connect(lambda: self._browse("output"))
        self.cache_browse.clicked.connect(lambda: self._browse("cache"))
        self.output_open.clicked.connect(lambda: launch.open_folder(paths.output_dir()))
        self.cache_clear.clicked.connect(self._clear_clicked)  # (0.28.7) asks first
        self.limit.valueChanged.connect(self.set_limit)
        self.unit.currentTextChanged.connect(self.set_unit)
        self.row_spin.valueChanged.connect(self.set_per_row)
        self.refresh()

    def open_advanced(self) -> None:
        from wrf import ui_advanced

        ui_advanced.open_advanced(self.prefs, self._save, self, execute=not getattr(self, "_testing_no_exec", False))

    def _open_about(self, *_) -> None:
        opener = getattr(self.parent(), "_open_about", None)
        if opener is not None:
            opener()

    @staticmethod
    def _row(*widgets) -> QHBoxLayout:
        row = QHBoxLayout()
        for i, w in enumerate(widgets):
            row.addWidget(w, 1 if i == 0 else 0)
        return row

    def refresh(self) -> None:
        self.output_edit.setText(str(paths.output_dir()))
        self.cache_edit.setText(str(paths.cache_dir()))
        self._show_sizes()
        self.unit.blockSignals(True)
        self.unit.setCurrentText(self.prefs.cache_unit)
        self.unit.blockSignals(False)
        self._fit_limit()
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

    def _clear_clicked(self) -> None:
        """The Clear cache button: nothing is deleted before the user says Clear (Cancel is the default; Enter and Esc cancel); an empty cache just says so."""
        mb = cache.size_mb(Path(paths.cache_dir()) / "images")
        if mb < 0.05:
            self._tell_cache("The cache is already empty.")
            return
        if self._ask_clear(mb):
            self.clear_cache()

    CLEAR_TEXT = ("This deletes the downloaded pictures kept for faster searches (about {size}) and the list of pictures the app already rejected, so the next searches may take a little longer. "
                  "Your boards and saved images are not affected.")

    def _ask_clear(self, mb: float) -> bool:
        box = QMessageBox(QMessageBox.Question, "Clear the cache?", self.CLEAR_TEXT.format(size=paths.size_text(mb)), QMessageBox.NoButton, self)
        clear = box.addButton("Clear", QMessageBox.AcceptRole)
        cancel = box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is clear

    def _tell_cache(self, text: str) -> None:
        QMessageBox.information(self, "Clear the cache?", text)

    def clear_cache(self) -> float:
        freed = cache.clear(paths.cache_dir())
        self.refresh()
        return freed

    def _fit_limit(self) -> None:
        """The limit box shows the stored MB in the chosen unit: whole MB (100 and up) or GB in tenths."""
        per = 1024 if self.prefs.cache_unit == "GB" else 1  # 1 GB = 1024 MB: a unit switch converts the number and never changes the real limit
        self.limit.blockSignals(True)
        self.limit.setDecimals(1 if per > 1 else 0)
        self.limit.setRange(0.1 if per > 1 else settings.MIN_CACHE_MB, settings.MAX_CACHE_MB / per)
        self.limit.setSingleStep(0.5 if per > 1 else 100)
        self.limit.setValue(self.prefs.cache_limit_mb / per)
        self.limit.blockSignals(False)
        free = paths.free_mb(paths.cache_dir())  # a limit above the free space is allowed, with a warning
        too_big = free is not None and self.prefs.cache_limit_mb > free
        self.limit_warn.setText(f"The limit is larger than the free space on this drive ({paths.size_text(free)} free)." if too_big else "")
        self.limit_warn.setVisible(too_big)

    def set_limit(self, value: float) -> None:
        self.prefs.cache_limit_mb = max(settings.MIN_CACHE_MB, min(settings.MAX_CACHE_MB, int(round(value * (1024 if self.prefs.cache_unit == "GB" else 1)))))
        self._changed()

    def set_unit(self, unit: str) -> None:
        """MB or GB: the limit keeps its size, every size the app shows follows the unit."""
        self.prefs.cache_unit = unit
        self._changed()

    def _show_sizes(self) -> None:
        """"Uses 9.3 GB (28 boards)" and "Uses 75 MB", counted in a background thread: "Calculating..." until it is done, the dialog never waits."""
        self.output_label.setText("Calculating...")
        self.cache_label.setText("Calculating...")
        job = SizeJob(paths.output_dir(), paths.cache_dir())
        self._sizes = job
        job.done.connect(self._sizes_ready)
        _JOBS.add(job)  # kept referenced until it has finished: Qt aborts the program if a running QThread is destroyed
        job.finished.connect(lambda: _JOBS.discard(job))
        job.start()

    def _sizes_ready(self, output_mb: float, boards: int, cache_mb: float) -> None:
        self.output_label.setText(f"Uses {paths.size_text(output_mb)} ({boards} board{'' if boards == 1 else 's'})")
        self.cache_label.setText(f"Uses {paths.size_text(cache_mb)}")

    def set_check_updates(self, on: bool) -> None:
        self.prefs.check_updates = bool(on)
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
        box.setText(f"Only {paths.size_text(free_mb)} are free where boards are saved; this board needs about {paths.size_text(need_mb)}.")
        other = box.addButton("Pick another folder", QMessageBox.AcceptRole)
        box.addButton("Go on anyway", QMessageBox.DestructiveRole)
        box.exec()
        if box.clickedButton() is other:
            self._open_prefs()
            return False
        return True
