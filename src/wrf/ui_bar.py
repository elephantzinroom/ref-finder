"""The progress bar with a light stripe that keeps sliding while a search runs, even when the percentage does not move (R11)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QProgressBar

STRIPE = 0.25  # the stripe is a quarter of the bar wide
STEP = 0.02  # fraction of the bar it moves per tick
TICK_MS = 30


class MovingBar(QProgressBar):
    def __init__(self):
        super().__init__()
        self._at = 0.0  # left edge of the stripe, 0..1 + STRIPE
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)

    def set_running(self, running: bool) -> None:
        """The stripe slides while a run is in progress; it stops (and disappears) on finish or cancel."""
        if running:
            self._timer.start()
        else:
            self._timer.stop()
            self._at = 0.0
            self.update()

    def running(self) -> bool:
        return self._timer.isActive()

    def _tick(self) -> None:
        self._at = (self._at + STEP) % (1.0 + STRIPE)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.running():
            return
        width = self.width() * max(self.value(), 0) / max(self.maximum(), 1)  # the stripe moves over the filled part only, or the whole bar at 0 %
        width = width if width > 20 else self.width()
        x = self._at * width - STRIPE * width
        painter = QPainter(self)
        painter.setClipRect(QRectF(2, 2, max(width - 4, 0), self.height() - 4))
        gradient = QLinearGradient(x, 0, x + STRIPE * width, 0)
        gradient.setColorAt(0.0, QColor(255, 255, 255, 0))
        gradient.setColorAt(0.5, QColor(255, 255, 255, 110))
        gradient.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(x, 2, STRIPE * width, self.height() - 4), gradient)
        painter.end()
