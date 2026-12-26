"""Single-process Qt desktop sessions with local activation requests."""

import hashlib
import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .config import ConfigStore


def _session_name(prefix: str) -> str:
    """Scope local endpoint names to the invoking user and desktop session."""
    identity = str(ConfigStore.directory())
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        session_id = wintypes.DWORD()
        if not ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session_id)):
            raise ctypes.WinError()
        identity += f":{session_id.value}"
    elif sys.platform == "linux":
        display = os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY", "")
        identity += f":{os.uname().nodename}:{display}"
    digest = hashlib.sha256(identity.encode()).hexdigest()[:20]
    return f"{prefix}-{digest}"


class DesktopSession:
    """Register callbacks for additional launches while the session lock is held."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._servers: list[QLocalServer] = []

    def listen(self, callback: Callable[[], None], *, suffix: str = "") -> None:
        """Handle each connection on the GUI thread and acknowledge it after the callback."""
        endpoint = self._name + suffix
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

        def accept_launches() -> None:
            while server.hasPendingConnections():
                peer = server.nextPendingConnection()
                if peer is None:
                    break
                peer.disconnected.connect(peer.deleteLater)
                try:
                    callback()
                    peer.write(b"1")
                finally:
                    peer.disconnectFromServer()

        server.newConnection.connect(accept_launches)
        # Only the elected process may remove a stale endpoint.
        QLocalServer.removeServer(endpoint)
        if not server.listen(endpoint):
            raise OSError(server.errorString())
        self._servers.append(server)

    def _close(self) -> None:
        for server in self._servers:
            server.close()
            server.newConnection.disconnect()
        self._servers.clear()


@contextmanager
def desktop_session(prefix: str, *, suffix: str = "", foreground: bool = False,
                    lock_directory: Path | None = None) -> Iterator[DesktopSession | None]:
    """Elect the desktop owner or notify it and yield None to a subsequent launch.

    Use a distinct prefix per independent instance. Suffixes select callbacks
    within one instance. Keep this context open through the owner's event loop.
    A failed or unacknowledged handoff raises instead of opening a duplicate.
    """
    name = _session_name(prefix)
    directory = lock_directory or Path(QDir.tempPath())
    lock = QLockFile(str(directory / f"{name}.lock"))
    lock.setStaleLockTime(0)
    deadline = time.monotonic() + 5
    while not lock.tryLock(0):
        if lock.error() != QLockFile.LockError.LockFailedError:
            raise OSError(f"Cannot lock the desktop session in {directory}.")
        if foreground and sys.platform == "win32":
            import ctypes

            pid, _, _ = lock.getLockInfo()
            if 0 < pid < 0xFFFFFFFF:
                ctypes.windll.user32.AllowSetForegroundWindow(pid)
        peer = QLocalSocket()
        peer.connectToServer(name + suffix)
        if peer.waitForConnected(200):
            if not peer.bytesAvailable():
                peer.waitForReadyRead(5000)
            if peer.readAll().data() != b"1":
                raise RuntimeError("The running application did not confirm the launch request.")
            yield None
            return
        # The owner can still be constructing its window, or finishing shutdown.
        if time.monotonic() >= deadline:
            raise RuntimeError("Could not reach the running application. Close it and retry.")
        time.sleep(0.05)
    session = DesktopSession(name)
    try:
        yield session
    finally:
        session._close()
        lock.unlock()
