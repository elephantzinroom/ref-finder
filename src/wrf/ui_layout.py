"""One layout rule for every window and dialog (0.28): the content is packed at the TOP, the free space is one stretch at the END, text wraps, the buttons are pinned at the BOTTOM,
and when the window is too small the content (not the buttons) scrolls. Nothing spreads out with gaps when the window is made taller, nothing is clipped when it is made smaller."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

MIN_HEIGHT = 160  # a dialog can be made this low; the content scrolls


def wrap(label: QLabel) -> QLabel:
    """A label whose text wraps to the window's width and never stretches taller than its text."""
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
    return label


def pack(dialog, body: QLayout, bottom: QLayout | None = None, *, margins: int = 12) -> QScrollArea:
    """Build `dialog`'s layout from the content `body` (a layout with all the widgets, top to bottom) and the pinned `bottom` row (the buttons, or None).
    The body goes into a scroll area (no frame, no horizontal bar) and ends in a stretch; the bottom row stays visible at any height."""
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(margins, margins, margins, margins)
    holder = QWidget()
    body.setContentsMargins(0, 0, 0, 0)
    body.addStretch(1)
    holder.setLayout(body)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(holder)
    outer.addWidget(area, 1)
    if bottom is not None:
        outer.addLayout(bottom)
    dialog.setMinimumHeight(MIN_HEIGHT)
    dialog.scroll_area = area
    return area
