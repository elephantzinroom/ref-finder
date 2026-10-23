"""The window's "Did you mean?" question (a mixin of MainWindow): 2-4 choices for a name that is really several guns."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


class PickMixin:
    def _ask_pick(self, choices):
        """Show the choices; returns the picked origin_pick.Choice, or None when the user cancels. Tests replace this method."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Did you mean?")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"\"{self.box.text().strip()}\" could be more than one gun. Which one?"))
        picked = []
        for choice in choices:
            button = QPushButton(choice.text())
            button.clicked.connect(lambda _=False, c=choice: (picked.append(c), dialog.accept()))
            layout.addWidget(button)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        layout.addWidget(cancel)
        dialog.exec()
        return picked[0] if picked else None

    def _resolve_name(self, gun: str) -> str | None:
        """The gun text to search for: what was typed, or the picked gun's name. None = the user cancelled."""
        from wrf import origin_pick

        choices = origin_pick.choices(gun)
        if not choices:
            return gun
        picked = self._ask_pick(choices)
        if picked is None:
            return None
        self.box.setText(picked.run_as)
        return picked.run_as
