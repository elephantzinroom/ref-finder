"""The progress bar with a soft light stripe that keeps sliding across the FILLED part while a search runs, even when the percentage does not move (R11, hotfix 0.20.2).

The stripe is painted by the bar itself, clipped to the filled part: never over the empty track, the percentage text or any other widget. It is a white highlight,
transparent at both ends, about 30 % of the fill wide (a few pixels at least), looping every PERIOD seconds from the left end of the fill to its right end."""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QProgressBar, QStyle, QStyleOptionProgressBar

STRIPE_SHARE = 0.30  # of the filled width
MIN_STRIPE = 6.0  # pixels: a nearly empty bar still shows a stripe (but never wider than the fill)
PERIOD = 1.4  # seconds for one pass
TICK_MS = 25
PEAK_ALPHA = 170


def fill_rect(contents: QRectF, value: int, minimum: int, maximum: int) -> QRectF:
    """The filled (coloured) part of the bar inside its contents rectangle."""
    span = max(maximum - minimum, 1)
    share = max(0.0, min(1.0, (value - minimum) / span))
    return QRectF(contents.left(), contents.top(), contents.width() * share, contents.height())


def stripe_rect(fill: QRectF, phase: float) -> QRectF | None:
    """The stripe at `phase` (0..1 = one pass) inside `fill`, or None when there is no fill. It enters at the left end of the fill and leaves at the right end;
    the part outside the fill is cut away by the clip, so the returned rectangle may reach past it (the caller clips)."""
    if fill.width() <= 0.5:
        return None
    width = min(fill.width(), max(MIN_STRIPE, STRIPE_SHARE * fill.width()))
    x = fill.left() - width + phase * (fill.width() + width)
    return QRectF(x, fill.top(), width, fill.height())


class MovingBar(QProgressBar):
    def __init__(self):
        super().__init__()
        self._started = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.update)

    def set_running(self, running: bool) -> None:
        """The stripe slides while a run is in progress; it stops (and disappears) on finish or cancel."""
        if running:
            self._started = time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()
            self.update()

    def running(self) -> bool:
        return self._timer.isActive()

    def phase(self) -> float:
        return ((time.monotonic() - self._started) % PERIOD) / PERIOD

    def paintEvent(self, event) -> None:
        if not self.running():
            super().paintEvent(event)
            return
        opt = QStyleOptionProgressBar()
        self.initStyleOption(opt)
        painter = QPainter(self)
        style = self.style()
        style.drawControl(QStyle.CE_ProgressBarGroove, opt, painter, self)
        contents = QRectF(style.subElementRect(QStyle.SE_ProgressBarContents, opt, self))
        fill = fill_rect(contents, self.value(), self.minimum(), self.maximum())
        stripe = stripe_rect(fill, self.phase())
        ratio = self.devicePixelRatioF()
        layer = QImage(int(self.width() * ratio), int(self.height() * ratio), QImage.Format_ARGB32_Premultiplied)  # the coloured fill alone, on a transparent layer ...
        layer.setDevicePixelRatio(ratio)
        layer.fill(Qt.transparent)
        top = QPainter(layer)
        style.drawControl(QStyle.CE_ProgressBarContents, opt, top, self)
        if stripe is not None:  # ... the highlight is added with "source atop": it can only land on pixels the fill itself painted (a thin bar style, a rounded end)
            top.setCompositionMode(QPainter.CompositionMode_SourceAtop)
            top.setClipRect(fill)
            gradient = QLinearGradient(stripe.left(), 0, stripe.right(), 0)
            gradient.setColorAt(0.0, QColor(255, 255, 255, 0))
            gradient.setColorAt(0.5, QColor(255, 255, 255, PEAK_ALPHA))
            gradient.setColorAt(1.0, QColor(255, 255, 255, 0))
            top.fillRect(stripe, gradient)
        top.end()
        painter.drawImage(0, 0, layer)
        style.drawControl(QStyle.CE_ProgressBarLabel, opt, painter, self)  # the percentage and the time left are drawn last, above the stripe
        painter.end()
