"""The dropdown under the search box (R19), from suggest.py: the app's own lists, instant, no internet. A mixin of MainWindow.

Enter searches exactly what is typed. A suggestion is used only when it is clicked, or arrowed to and then Enter; it fills the box with the gun's full
name and that exact gun is searched without the "Did you mean?" question."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QListWidget, QListWidgetItem

from wrf import suggest

ROLE = Qt.UserRole
SUGGEST_DELAY_MS = 150


class _KeyFilter(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.KeyPress:
            return self.window._suggest_key(event.key())
        if event.type() == QEvent.FocusOut:
            self.window._suggest_hide()
        return False


class SuggestMixin:
    def _init_suggest(self) -> None:
        self.suggest_list = QListWidget(self)
        self.suggest_list.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint)
        self.suggest_list.setFocusPolicy(Qt.NoFocus)
        self.suggest_list.setAttribute(Qt.WA_ShowWithoutActivating)
        self.suggest_list.setUniformItemSizes(True)
        self.suggest_list.itemClicked.connect(lambda item: self._suggest_pick(item.data(ROLE)))
        self._suggest_armed = False  # a line was arrowed to: Enter uses it
        self._picked: str | None = None  # the full name a suggestion put into the box
        self._key_filter = _KeyFilter(self)
        self.box.installEventFilter(self._key_filter)
        self._suggest_timer = QTimer(self)  # (0.28) typing fast asks for the list once, 150 ms after the last key
        self._suggest_timer.setSingleShot(True)
        self._suggest_timer.setInterval(SUGGEST_DELAY_MS)
        self._suggest_timer.timeout.connect(self._suggest_update)
        self.box.textEdited.connect(lambda _t: self._suggest_timer.start())
        self._suggest_warming = True
        suggest.warm()  # the gun table and the lists load in the background while the window opens

    def _suggest_update(self, text: str = "") -> None:
        if not suggest.READY.is_set() and getattr(self, "_suggest_warming", False):  # (0.28) the lists are still loading in the background: ask again in a moment, never block the window
            self._suggest_timer.start()
            return
        text = self.box.text()
        self._suggest_armed = False
        self._picked = None
        if not text.strip() or self._worker is not None:
            self._suggest_hide()
            return
        lines = suggest.suggestions(text)
        self.suggest_list.clear()
        if not lines:
            item = QListWidgetItem(suggest.NOT_IN_LIST)
            item.setFlags(Qt.NoItemFlags)
            self.suggest_list.addItem(item)
        for line in lines:
            item = QListWidgetItem(line.text)
            item.setData(ROLE, line)
            self.suggest_list.addItem(item)
        rows = self.suggest_list.count()
        from PySide6.QtGui import QFontMetrics

        fm = QFontMetrics(self.suggest_list.font())
        longest = max((fm.horizontalAdvance(self.suggest_list.item(i).text()) for i in range(rows)), default=0) + 28
        width = min(max(self.box.width(), longest), max(self.box.width(), self.width() - 16))  # (0.26) as wide as the longest line, at most the window
        self.suggest_list.setFixedSize(width, min(rows, 10) * (self.suggest_list.sizeHintForRow(0) + 2) + 6)
        self.suggest_list.move(self.box.mapToGlobal(self.box.rect().bottomLeft()))
        if self.isVisible():
            self.suggest_list.show()

    def _suggest_hide(self) -> None:
        self._suggest_armed = False
        self.suggest_list.hide()

    def _suggest_key(self, key: int) -> bool:
        """Arrow keys move through the lines, Enter takes the arrowed one, Escape closes. True = the key was used here."""
        if not self.suggest_list.isVisible():
            return False
        rows = [i for i in range(self.suggest_list.count()) if self.suggest_list.item(i).flags() & Qt.ItemIsSelectable]
        if key in (Qt.Key_Down, Qt.Key_Up) and rows:
            now = self.suggest_list.currentRow()
            if not self._suggest_armed:
                target = rows[0] if key == Qt.Key_Down else rows[-1]
            else:
                at = rows.index(now) if now in rows else -1
                target = rows[(at + (1 if key == Qt.Key_Down else -1)) % len(rows)]
            self._suggest_armed = True
            self.suggest_list.setCurrentRow(target)
            return True
        if key in (Qt.Key_Return, Qt.Key_Enter) and self._suggest_armed:
            item = self.suggest_list.currentItem()
            if item is not None and item.data(ROLE) is not None:
                self._suggest_pick(item.data(ROLE))
                return True
        if key == Qt.Key_Escape:
            self._suggest_hide()
            return True
        return False

    def _suggest_pick(self, line: suggest.Suggestion) -> None:
        """A line was clicked (or arrowed to + Enter): its full name goes into the box and that exact gun is what the search uses."""
        self.box.setText(line.run_as)
        self._picked = line.run_as
        self._suggest_hide()
        self.box.setFocus()
