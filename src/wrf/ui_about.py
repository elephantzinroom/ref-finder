"""The About window (R17), ShareX style: a logo tile on the left, scrolling text on the right. A mixin of MainWindow (the gear menu opens it)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from wrf import about, app_icon, launch


class Logo(QWidget):
    """The app's icon (app_icon.png). Without the file: a plain tile drawn in code, the letters WRF on the accent colour."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(96, 96)
        self.picture = QPixmap(str(app_icon.PNG)) if app_icon.PNG.is_file() else QPixmap()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.picture.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            scaled = self.picture.scaled(self.size() * self.devicePixelRatioF(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(self.devicePixelRatioF())
            p.drawPixmap(0, 0, scaled)
            return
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
        dialog.resize(460, 190)
        text = QLabel(about.about_html())  # (0.28.7) only the name, version, owner, e-mail, GitHub Issues and source code links right of the logo
        text.setTextFormat(Qt.RichText)
        text.setOpenExternalLinks(False)
        text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        text.linkActivated.connect(self._about_link)
        row = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(Logo())
        left.addStretch(1)
        row.addLayout(left)
        row.addWidget(text, 1)
        close = QPushButton("OK")
        close.clicked.connect(dialog.accept)
        notices = QPushButton("Third-party notices")
        notices.clicked.connect(lambda: self._about_link("licenses"))
        self._about_notices_button = notices
        licence = QPushButton("License")
        licence.clicked.connect(lambda: self._about_link("license"))
        self._about_license_button = licence
        bottom = QHBoxLayout()
        bottom.addWidget(licence)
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
        elif target == "license":
            launch.open_file(about.license_file())
        else:
            launch.open_url(target)
