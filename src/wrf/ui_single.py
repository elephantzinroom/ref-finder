"""Window side of the single-instance rule: serve a local pipe so a second launch can raise this window; and the second launch's call."""

from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from wrf import single


def raise_running_window(timeout_ms: int = 2000) -> bool:
    """Ask the window that is already running to come to the front. True when it answered."""
    sock = QLocalSocket()
    sock.connectToServer(single.PIPE_NAME)
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(b"raise")
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


def bring_to_front(window) -> None:
    window.showNormal()  # un-minimise
    window.raise_()
    window.activateWindow()


class Listener(QObject):
    """Listens for 'raise' from a second launch and brings `window` to the front."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._server = QLocalServer(self)
        QLocalServer.removeServer(single.PIPE_NAME)  # a leftover name from a crashed run
        self.listening = self._server.listen(single.PIPE_NAME)
        self._server.newConnection.connect(self._on_connection)

    def _on_connection(self) -> None:
        conn = self._server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(lambda c=conn: (c.readAll(), bring_to_front(self._window)))
            conn.disconnected.connect(conn.deleteLater)
            bring_to_front(self._window)
