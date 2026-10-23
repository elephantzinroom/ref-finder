"""The board-size controls of the window (slider, number box, Max, Deeper search hint): a mixin of MainWindow."""

from __future__ import annotations

from wrf import effort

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
        self._save_prefs()

    def _max_toggled(self, on: bool) -> None:
        self.spin.setEnabled(not on)
        self.slider.setEnabled(not on)
        self._show_board_size(self._count())
        self._save_prefs()

    def _show_board_size(self, value: int) -> None:
        if hasattr(self, "deep_box"):
            self._show_deep_hint()
        if value == 0:
            self.slider_label.setText("Images on the board: Max (everything that passes the filters)")
        else:
            self.slider_label.setText(f"Images on the board: {value}")
