"""The window's "Did you mean?" question and the two "no search" answers (a mixin of MainWindow): choices for a name that is really several guns, a name that is no gun, a search that is not supported."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from wrf.ui_layout import pack, wrap
from wrf import precheck


class PickMixin:
    def _ask_pick(self, choices):
        """Show the choices; returns the picked origin_pick.Choice, or None when the user cancels. Tests replace this method."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Did you mean?")
        layout = QVBoxLayout()
        layout.addWidget(wrap(QLabel(f"\"{self.box.text().strip()}\" could be more than one gun. Which one?")))
        picked = []
        for choice in choices:
            button = QPushButton(choice.text())
            button.clicked.connect(lambda _=False, c=choice: (picked.append(c), dialog.accept()))
            layout.addWidget(button)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(cancel)
        pack(dialog, layout, bottom)
        dialog.exec()
        return picked[0] if picked else None

    def _resolve_name(self, gun: str) -> str | None:
        """The gun text to search for: what was typed, or the picked gun's name. None = the user cancelled."""
        from wrf import origin_pick

        if getattr(self, "_picked", None) == gun:  # chosen from the dropdown: that exact gun, no question
            return gun
        choices = origin_pick.choices(gun)
        if not choices:
            return gun
        picked = self._ask_pick(choices)
        if picked is None:
            return None
        self.box.setText(picked.run_as)
        return picked.run_as

    def _hide_run_widgets(self) -> None:
        """(0.28) A refused name shows only the sentence: no empty Details area, no debug checkbox, no 0 % bar (the next search shows them again)."""
        self.details_button.setChecked(False)
        for w in (self.details_button, self.details, self.debug_box, self.bar, self.bar_text):  # (bar_text: the "0 %" beside the bar)
            w.setVisible(False)

    def _show_run_widgets(self) -> None:
        self.details_button.setVisible(True)
        self.bar.setVisible(True)
        self.bar_text.setVisible(True)

    def _on_blocked(self, name: str) -> None:  # a search that is never made: one calm sentence, no spelling hint, no suggestions
        self.bar.setValue(0)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setText(precheck.MESSAGE)
        self._hide_run_widgets()
        if self.on_finished:
            self.on_finished(None, f"not supported: {name}")

    def _on_no_patents(self, name: str) -> None:  # "Patents only" and the app's list has none for this gun: said at once, nothing was searched
        from wrf import pipeline_patents

        self.bar.setValue(0)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setText(pipeline_patents.NO_PATENTS.format(gun=name))
        self._hide_run_widgets()
        if self.on_finished:
            self.on_finished(None, f"no patents: {name}")

    def _on_not_a_gun(self, name: str, close: list) -> None:
        """The pre-check found no gun: the message, and the close names as links that fill the box and start the search."""
        from html import escape

        self.bar.setValue(0)
        links = ", ".join(f'<a href="{escape(n, quote=True)}">{escape(n)}</a>' for n in close)
        self.status.setTextFormat(Qt.RichText)
        self.status.setText(escape(precheck.no_match_text(name)) + (f" Did you mean: {links}?" if close else ""))
        self._hide_run_widgets()
        self.status.setOpenExternalLinks(False)
        if not getattr(self, "_links_connected", False):
            self.status.linkActivated.connect(self._pick_suggestion)
            self._links_connected = True
        if self.on_finished:
            self.on_finished(None, f"not a gun: {name}")
