"""The board-size controls of the window (slider, number box, Max, Deeper search hint) and the muted / amber notice lines under the options: a mixin of MainWindow."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton

from wrf import effort, filters, notices
from wrf.ui_text import FILTER_HELP, FILTER_TEXT, PDF_TEXT, PDF_TIP

SLIDER_MAX = 300  # the slider's end; the number box goes further (up to settings.MAX_BOARD_SIZE)


class SizeMixin:
    def _count(self) -> int:
        """The exact number of pictures asked for; 0 = Max."""
        return 0 if self.max_box.isChecked() else self.spin.value()

    def _slider_moved(self, value: int) -> None:
        if self.spin.value() != value and (value < SLIDER_MAX or self.spin.value() < SLIDER_MAX):
            self.spin.blockSignals(True)
            self.spin.setValue(value)
            self.spin.blockSignals(False)
        self._show_board_size(self._count())

    def _spin_changed(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(min(value, SLIDER_MAX))
        self.slider.blockSignals(False)
        self._show_board_size(self._count())
        self._save_prefs()

    def _show_deep_hint(self) -> None:
        self.deep_box.setToolTip(
            f"About 3x the searching and more pages per site, also slow sites. Expect about "
            f"{effort.extra_minutes(self._count())} more minutes. No logins, keys or bot-check workarounds."
        )

    def _deep_toggled(self, on: bool) -> None:
        self._show_deep_hint()
        if hasattr(self, "warn_label"):
            self._show_warnings()
        self._save_prefs()

    def _max_toggled(self, on: bool) -> None:
        self.spin.setEnabled(not on)
        self.slider.setEnabled(not on)
        self._show_board_size(self._count())
        self._save_prefs()

    def _show_board_size(self, value: int) -> None:
        if hasattr(self, "deep_box"):
            self._show_deep_hint()
        if hasattr(self, "warn_label"):
            self._show_warnings()
        if value == 0:
            self.slider_label.setText("Images on the board: Max (everything that passes the filters)")
        else:
            self.slider_label.setText(f"Images on the board: {value}")

    # -- notices (W1, W2): muted text, amber for a warning, no pop-ups ----------------------------------------------
    @staticmethod
    def _muted(text: str, amber: bool = False) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: #b7791f; font-size: 11px; margin-left: 18px;" if amber else "color: #777; font-size: 11px; margin-left: 18px;")
        return label

    def _show_warnings(self) -> None:
        lines = notices.warnings(self.deep_box.isChecked(), self._count())
        self.warn_label.setText("\n".join(lines))
        self.warn_label.setVisible(bool(lines))

    def _add_filter_checks(self, box_layout) -> None:
        """One checkbox per filter (checked = filter ON) with its muted help line; the graphic one gets the amber viewer-discretion note when unticked.
        Also makes the amber warning line for Deeper search and big boards (one line each)."""
        for name, text in FILTER_TEXT.items():
            check = QCheckBox(text)
            check.setChecked((name in self.prefs.allow) if name in filters.OPT_IN else (name not in self.prefs.allow))  # an opt-in is ticked when it is ON
            check.toggled.connect(self._save_prefs)
            self.filter_checks[name] = check
            box_layout.addWidget(check)
            box_layout.addWidget(self._muted(FILTER_HELP[name]))
            if name == "graphic":
                self.graphic_note = self._muted(notices.GRAPHIC_NOTE, amber=True)
                self.graphic_note.setVisible(not check.isChecked())
                check.toggled.connect(lambda on: self.graphic_note.setVisible(not on))
                box_layout.addWidget(self.graphic_note)
            if name == "video":  # opt-in: its cost under it (always shown), and the user's own video files
                box_layout.addWidget(self._muted(notices.VIDEO_WARNING, amber=True))
                self._add_video_files(box_layout)
        row = QHBoxLayout()  # R27: what happens to the PDF manuals found on the way
        row.addWidget(QLabel("PDF manuals:"))
        self.pdf_box = QComboBox()
        for text in PDF_TEXT:
            self.pdf_box.addItem(text)
        self.pdf_box.setCurrentIndex(1 if self.prefs.pdf == "link" else 0)
        self.pdf_box.setToolTip(PDF_TIP)
        self.pdf_box.currentIndexChanged.connect(self._save_prefs)
        row.addWidget(self.pdf_box)
        row.addStretch(1)
        box_layout.addLayout(row)
        box_layout.addWidget(self._muted(PDF_TIP))
        self.warn_label = self._muted("", amber=True)
        self._show_warnings()

    def _add_video_files(self, box_layout) -> None:
        """"Add video file...": frames are taken from the user's own videos too (same checks and sorting). The list belongs to this window session."""
        self.video_files: list[str] = []
        row = QHBoxLayout()
        self.video_button = QPushButton("Add video file...")
        self.video_clear = QPushButton("Clear")
        self.video_label = self._muted("")
        self.video_button.clicked.connect(self._pick_video_files)
        self.video_clear.clicked.connect(self._clear_video_files)
        for w in (self.video_button, self.video_clear, self.video_label):
            row.addWidget(w)
        row.addStretch(1)
        box_layout.addLayout(row)
        self._show_video_files()

    def _pick_video_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Add video files", "", "Videos (*.mp4 *.mkv *.mov *.avi *.webm *.ogv *.mpg *.mpeg *.m4v);;All files (*)")
        self.video_files += [n for n in names if n not in self.video_files]
        self._show_video_files()

    def _clear_video_files(self) -> None:
        self.video_files.clear()
        self._show_video_files()

    def _show_video_files(self) -> None:
        n = len(self.video_files)
        self.video_label.setText(f"{n} video file{'s' if n != 1 else ''} added" if n else "")
        self.video_clear.setVisible(bool(n))
