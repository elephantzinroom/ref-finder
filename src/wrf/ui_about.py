"""The About window (R17), ShareX style: a logo tile on the left, scrolling text on the right. A mixin of MainWindow (the gear menu opens it)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from wrf import about, launch


class Logo(QWidget):
    """A plain logo tile drawn in code (no picture file): the letters WRF on the accent colour."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(96, 96)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.palette().highlight().color())
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 14, 14)
        p.setPen(QColor("white"))
        font = QFont(self.font())
        font.setPointSize(24)
        font.setBold(True)
        p.setFont(font)
        p.drawText(self.rect(), Qt.AlignCenter, "WRF")


class AboutMixin:
    def _open_about(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("About")
        dialog.resize(640, 420)
        text = QTextBrowser()
        text.setOpenLinks(False)
        text.setHtml(about.about_html())
        text.anchorClicked.connect(lambda url: self._about_link(url.toString()))
        row = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(Logo())
        left.addStretch(1)
        row.addLayout(left)
        row.addWidget(text, 1)
        close = QPushButton("Close")
        close.clicked.connect(dialog.accept)
        notices = QPushButton("Third-party notices")
        notices.clicked.connect(lambda: self._about_link("licenses"))
        self._about_notices_button = notices
        bottom = QHBoxLayout()
        bottom.addWidget(notices)
        bottom.addStretch(1)
        bottom.addWidget(close)
        layout = QVBoxLayout(dialog)
        layout.addLayout(row, 1)
        layout.addLayout(bottom)
        self._about_dialog = dialog
        if not getattr(self, "_testing_no_exec", False):
            dialog.exec()

    def _about_link(self, target: str) -> None:
        if target == "licenses":
            launch.open_file(about.notices_file())
        else:
            launch.open_url(target)
