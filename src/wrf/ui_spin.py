"""The number boxes of the app (0.20.5): typing works like in any text field.

The old boxes applied the value after EVERY key press and then rewrote the text, so a two-digit number could not be typed. These:
* apply the number only on Enter / Tab / leaving the box (keyboardTracking off);
* accept any digits while typing (an unfinished or too-big number is "intermediate", never refused) and clamp to the allowed range when it is applied (99 -> 30);
* select the whole number when the box gets the focus;
* keep the arrows and the mouse wheel."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox


class _Common:
    def _tune(self) -> None:
        self.setKeyboardTracking(False)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)


class IntBox(_Common, QSpinBox):
    """A whole-number box: what is typed is clamped to the range when it is applied."""

    def __init__(self, low: int, high: int, value: int | None = None, parent=None):
        super().__init__(parent)
        self.setRange(low, high)
        if value is not None:
            self.setValue(value)
        self._tune()

    def _digits(self, text: str) -> str:
        return text.strip().replace(self.suffix(), "").strip()

    def validate(self, text: str, pos: int):
        digits = self._digits(text)
        if digits == "":
            return (QValidator.Intermediate, text, pos)
        if digits.isdigit() and len(digits) <= 5:
            return (QValidator.Acceptable if self.minimum() <= int(digits) <= self.maximum() else QValidator.Intermediate, text, pos)
        return (QValidator.Invalid, text, pos)

    def fixup(self, text: str) -> str:
        digits = self._digits(text)
        return str(max(self.minimum(), min(self.maximum(), int(digits)))) if digits.isdigit() else str(self.value())


class DecimalBox(_Common, QDoubleSpinBox):
    """A number box with `decimals` decimal places (0 = whole numbers): clamped to the range when it is applied."""

    def __init__(self, low: float, high: float, decimals: int = 1, parent=None):
        super().__init__(parent)
        self.setDecimals(decimals)
        self.setRange(low, high)
        self._tune()

    def _number(self, text: str) -> float | None:
        body = text.strip().replace(self.suffix(), "").strip().replace(",", ".")
        try:
            return float(body) if body not in ("", ".") else None
        except ValueError:
            return None

    def validate(self, text: str, pos: int):
        body = text.strip().replace(self.suffix(), "").strip().replace(",", ".")
        whole, dot, frac = body.partition(".")
        shape_ok = (whole.isdigit() or whole == "") and (frac == "" or frac.isdigit()) and len(whole) <= 6 and len(frac) <= self.decimals() + 1 and (dot == "" or self.decimals() > 0) and body.count(".") <= 1
        if body == "" or body == ".":
            return (QValidator.Intermediate, text, pos)
        if not shape_ok:
            return (QValidator.Invalid, text, pos)
        value = float(body)
        return (QValidator.Acceptable if self.minimum() <= round(value, self.decimals()) <= self.maximum() and len(frac) <= self.decimals() else QValidator.Intermediate, text, pos)

    def fixup(self, text: str) -> str:
        value = self._number(text)
        value = self.value() if value is None else max(self.minimum(), min(self.maximum(), round(value, self.decimals())))
        return f"{value:.{self.decimals()}f}"
