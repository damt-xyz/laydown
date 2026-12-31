"""
One window, however often the app is started.

The first instance listens on a local socket. A later one — "Open" in the Microsoft
Store, the Start menu again, a PDF opened with Laydown — sends what it was asked to open
and exits, and the first comes to the front with it.
"""

import getpass
import hashlib
import json
import os
import sys
from typing import List, Optional

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

_TIMEOUT_MS = 1500


def _name() -> str:
    """Private to the user, and to a portable copy with settings of its own."""
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    scope = f"{user}|{os.environ.get('LAYDOWN_SETTINGS_FILE', '')}"
    return "laydown-" + hashlib.sha256(scope.encode()).hexdigest()[:16]


def hand_over(paths: List[str], name: Optional[str] = None) -> bool:
    """Give *paths* to a running instance. False if there is none, so start normally."""
    socket = QLocalSocket()
    socket.connectToServer(name or _name())
    if not socket.waitForConnected(300):
        return False
    if sys.platform == "win32":
        try:
            # Windows lets only the program the user just started take the foreground;
            # this passes that right on, or the old window would merely flash.
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except Exception:
            pass
    message = json.dumps({"open": [os.path.abspath(p) for p in paths]}) + "\n"
    socket.write(message.encode("utf-8"))
    socket.flush()
    # Wait for the answer: an instance that is shutting down or hung must not swallow
    # the file the user asked for.
    answered = socket.waitForReadyRead(_TIMEOUT_MS) and bytes(socket.readAll()) == b"ok\n"
    socket.disconnectFromServer()
    return answered


class InstanceServer(QObject):
    """The first instance's ear."""

    activated = pyqtSignal(list)   # paths to open, possibly none

    def __init__(self, parent=None, name: Optional[str] = None):
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._on_connection)
        name = name or _name()
        if not self._server.listen(name):
            QLocalServer.removeServer(name)  # left behind by a crash, on Linux and macOS
            self._server.listen(name)

    def is_listening(self) -> bool:
        return self._server.isListening()

    def _on_connection(self) -> None:
        socket = self._server.nextPendingConnection()
        if socket is None:
            return
        socket.readyRead.connect(lambda: self._on_message(socket))
        socket.disconnected.connect(socket.deleteLater)
        if socket.bytesAvailable():
            self._on_message(socket)

    def _on_message(self, socket: QLocalSocket) -> None:
        if not socket.canReadLine():
            return
        try:
            request = json.loads(bytes(socket.readLine()).decode("utf-8"))
            paths = [p for p in request.get("open", []) if isinstance(p, str)]
        except (ValueError, AttributeError):
            return
        socket.write(b"ok\n")
        socket.flush()
        self.activated.emit(paths)

    def close(self) -> None:
        self._server.close()
