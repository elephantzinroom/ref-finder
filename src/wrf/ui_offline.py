"""The offline bar, the offline answer and the "not perfect" notice of the main window (0.28.6). A mixin of MainWindow.

  * A slim bar at the top, "You're offline. Search will work again once you're connected.", shown while Windows reports no connection (QNetworkInformation: the system's own network
    status, no request of its own, no polling of any website); the Search button is disabled meanwhile (never the Cancel of a run that is going); it hides by itself when the connection is back.
  * A search started offline is never started: the quick check (Windows' status, then one DNS lookup of 2-3 s) answers "No internet connection" - not an error, no Details, no progress bar.
  * One quiet line while the app is ready for a search: "Results will include some errors. Please review each board." Hidden for the whole run."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from wrf import connectivity

OFFLINE_BAR = "You're offline. Search will work again once you're connected."
NOT_PERFECT = "Results will include some errors. Please review each board."
OFFLINE_HEAD = "No internet connection"
OFFLINE_LINE = "Connect to the internet and press Search again."


def offline_html() -> str:
    return f"<div style='font-size:14pt'>{OFFLINE_HEAD}</div><div>{OFFLINE_LINE}</div>"


class OfflineMixin:
    def _init_offline(self) -> None:
        self._offline = False
        self.offline_bar = QLabel(OFFLINE_BAR)
        self.offline_bar.setStyleSheet("background: #b7791f; color: white; padding: 6px;")
        self.offline_bar.setWordWrap(True)
        self.offline_bar.setVisible(False)
        self._info = None
        try:
            from PySide6.QtNetwork import QNetworkInformation

            QNetworkInformation.loadDefaultBackend()
            self._info = QNetworkInformation.instance()
            if self._info is not None:
                self._info.reachabilityChanged.connect(lambda *_: self._network_changed())
        except Exception:  # no network backend: the bar never shows, the start check still works
            self._info = None
        self._network_changed()

    def _network_changed(self) -> None:
        offline = connectivity.fake_offline()  # (dev switch WRF_FAKE_OFFLINE=1)
        if self._info is not None and not offline:
            from PySide6.QtNetwork import QNetworkInformation

            offline = self._info.reachability() == QNetworkInformation.Reachability.Disconnected
        self._offline = offline
        self.offline_bar.setVisible(offline)
        if not getattr(self, "_busy", False):
            self.go.setEnabled(not offline)  # (a run that is going keeps its Cancel; the mid-run rule stops and writes the board)

    def _online_for_start(self) -> bool:
        """The quick check before a search: Windows' status, then one short DNS lookup. False = do not start (the window says "No internet connection")."""
        try:
            connectivity.check_start()
        except connectivity.NoInternet:
            return False
        return True

    def _show_offline_answer(self) -> None:
        from PySide6.QtCore import Qt

        self.status.setTextFormat(Qt.RichText)
        self.status.setText(offline_html())
        self.status.setToolTip("")
        self._hide_run_widgets()
