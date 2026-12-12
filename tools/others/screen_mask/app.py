"""Solid blocks and hollow reading frames in a per-user desktop session."""

import hashlib
import os
import sys
import time
from functools import partial
from typing import Literal

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QCloseEvent, QColor, QContextMenuEvent, QCursor, QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QGridLayout, QLabel, QMenu, QMessageBox, QPushButton,
    QWidget, QWidgetAction,
)

from utils import ConfigStore
from utils.qt_button_icons import ButtonIcon
from utils.qt_region_frame import RegionFrame
from utils.qt_widgets import NoWheelSpinBox, configure_qt_application

ColorKey = Literal["background_color", "border_color"]
DEFAULT_COLORS: dict[ColorKey, str] = {"background_color": "#000000", "border_color": "#0000ff"}
WidthKey = Literal["border_width", "hollow_border_width"]
DEFAULT_WIDTHS: dict[WidthKey, int] = {"border_width": 2, "hollow_border_width": 5}
MAX_BORDER_WIDTH = 32
MIN_OPACITY = 31
FULL_OPACITY = 100


class Mask(RegionFrame):
    """Add mask defaults, appearance controls and session ownership to a region frame."""

    def __init__(self, session: "Session", *, hollow: bool = False) -> None:
        self.session = session
        self.colors = session.colors.copy()
        self.widths = session.widths.copy()
        border = self.colors["border_color"]
        super().__init__(hollow=hollow, border_width=self.widths["hollow_border_width" if hollow else "border_width"],
                         light_color=border, dark_color=border, background_color=self.colors["background_color"])
        self.setWindowTitle("Screen Mask")

    @property
    def _width_key(self) -> WidthKey:
        return "hollow_border_width" if self.hollow else "border_width"

    def _set_opacity(self, value: int) -> None:
        self.opacity_percent = value
        self.update()

    def _set_border_width(self, value: int) -> None:
        self.widths[self._width_key] = value
        self.set_border_width(value)

    def _add_appearance_controls(self, menu: QMenu) -> None:
        """Embed live width and opacity controls in the open menu."""
        panel = QWidget()
        layout = QGridLayout(panel)
        width = NoWheelSpinBox()
        width.setAccessibleName("Border width")
        width.setRange(int(self.hollow), MAX_BORDER_WIDTH)
        width.setSuffix(" px")
        width.setValue(self.border_width)
        width.valueChanged.connect(self._set_border_width)
        layout.addWidget(QLabel("Border width"), 0, 0)
        layout.addWidget(width, 0, 1)

        opacity = NoWheelSpinBox()
        opacity.setAccessibleName("Opacity")
        opacity.setRange(MIN_OPACITY, FULL_OPACITY)
        opacity.setSuffix("%")
        opacity.setValue(self.opacity_percent)
        opacity.valueChanged.connect(self._set_opacity)
        layout.addWidget(QLabel("Opacity"), 1, 0)
        layout.addWidget(opacity, 1, 1)
        reset = QPushButton("Reset")
        ButtonIcon.RESET.apply_to(reset)
        reset.setToolTip("Restore 100% opacity")
        reset.clicked.connect(lambda: opacity.setValue(FULL_OPACITY))
        layout.addWidget(reset, 1, 2)
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = QMenu(self)
        hollow = menu.addAction("Hollow frame")
        hollow.setCheckable(True)
        hollow.setChecked(self.hollow)
        background = menu.addAction("Background color…")
        background.setEnabled(not self.hollow)
        border = menu.addAction("Border color…")
        previous_width = self.border_width
        self._add_appearance_controls(menu)
        menu.addSeparator()
        add_solid = menu.addAction("Add solid block")
        add_hollow = menu.addAction("Add hollow frame")
        close = menu.addAction("Close this block")
        quit_all = menu.addAction("Close all and quit")
        action = menu.exec(event.globalPos())
        menu.deleteLater()
        if self.border_width != previous_width:
            try:
                self.session.store.update({self._width_key: self.border_width})
                self.session.widths[self._width_key] = self.border_width
            except (OSError, ValueError) as exc:
                self._set_border_width(previous_width)
                QMessageBox.warning(self, "Could not save border width", str(exc))
        if action == hollow:
            mode = hollow.isChecked()
            self.set_hollow(mode, border_width=self.widths["hollow_border_width" if mode else "border_width"])
        elif action == background or action == border:
            key: ColorKey = "background_color" if action == background else "border_color"
            color = QColorDialog.getColor(self.colors[key], self, action.text().rstrip("…"))
            if color.isValid():
                try:
                    self.session.store.update({key: color.name()})
                except (OSError, ValueError) as exc:
                    QMessageBox.warning(self, "Could not save color", str(exc))
                    return
                self.colors[key] = self.session.colors[key] = color
                if key == "border_color":
                    self.light_color = self.dark_color = color
                else:
                    self.background_color = color
                self.update()
        elif action in (add_solid, add_hollow):
            self.session.add_block(hollow=action == add_hollow)
        elif action == close:
            self.close()
        elif action == quit_all:
            self.session.close_all()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.session.blocks.discard(self)
        if not self.session.blocks:
            self.session.app.quit()
        super().closeEvent(event)


class Session:
    """Own all blocks on this desktop and the defaults used for new ones."""

    def __init__(self, app: QApplication, store: ConfigStore) -> None:
        self.app = app
        self.store = store
        settings = store.load()
        self.widths = DEFAULT_WIDTHS.copy()
        for width_key in DEFAULT_WIDTHS:
            width = settings.get(width_key)
            minimum = 1 if width_key == "hollow_border_width" else 0
            if type(width) is int and minimum <= width <= MAX_BORDER_WIDTH:
                self.widths[width_key] = width
        self.colors: dict[ColorKey, QColor] = {}
        for key, fallback in DEFAULT_COLORS.items():
            value = settings.get(key, fallback)
            color = QColor(value) if isinstance(value, str) else QColor()
            self.colors[key] = color.toRgb() if color.isValid() else QColor(fallback)
            self.colors[key].setAlpha(255)
        self.blocks: set[Mask] = set()
        self.servers: dict[bool, QLocalServer] = {}

    def add_block(self, *, hollow: bool = False) -> None:
        """Open a block on the pointer's display, offset from earlier blocks."""
        block = Mask(self, hollow=hollow)
        screen = QGuiApplication.screenAt(QCursor.pos()) or self.app.primaryScreen()
        if screen and not QGuiApplication.platformName().startswith("wayland"):
            area = screen.availableGeometry()
            offset = 24 * (len(self.blocks) % 8)
            block.move(max(area.left(), min(area.right() - block.width() + 1,
                                           area.center().x() - block.width() // 2 + offset)),
                       max(area.top(), min(area.bottom() - block.height() + 1,
                                          area.center().y() - block.height() // 2 + offset)))
        self.blocks.add(block)
        block.show_frame()

    def listen(self, name: str) -> None:
        """Listen on the original solid endpoint and a separate hollow-frame endpoint."""
        for hollow in (False, True):
            endpoint = _launch_endpoint(name, hollow)
            server = QLocalServer()
            self.servers[hollow] = server
            server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
            server.newConnection.connect(partial(self.accept_launches, hollow))
            # Only the owner of the common session lock cleans up stale endpoints.
            QLocalServer.removeServer(endpoint)
            if not server.listen(endpoint):
                raise OSError(server.errorString())

    def accept_launches(self, hollow: bool) -> None:
        """Create and acknowledge one window of the requested mode per connection."""
        server = self.servers[hollow]
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            if socket is None:
                break
            self.add_block(hollow=hollow)
            socket.disconnected.connect(socket.deleteLater)
            socket.write(b"1")
            socket.disconnectFromServer()

    def close_all(self) -> None:
        """Close every block, exiting when the last one closes."""
        for block in tuple(self.blocks):
            block.close()


def _server_name() -> str:
    """Scope the local endpoint to the user's desktop session."""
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
    return f"personal-screen-mask-{digest}"


def _launch_endpoint(name: str, hollow: bool) -> str:
    return f"{name}-hollow" if hollow else name


def run(*, hollow: bool = False) -> int:
    """Elect a primary process or ask the existing one to open another block."""
    if sys.platform == "darwin" and QApplication.instance() is None:
        from utils.macos_windows import nonactivating_qt_session
        with nonactivating_qt_session():
            return _run_session(hollow)
    return _run_session(hollow)


def _run_session(hollow: bool) -> int:
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(sys.argv[:1])
    if sys.platform == "linux":
        app.setDesktopFileName("screen-mask")
    name = _server_name()
    directory = ConfigStore.directory()
    directory.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(directory / f"{name}.lock"))
    lock.setStaleLockTime(0)
    deadline = time.monotonic() + 5
    while not lock.tryLock(0):
        if lock.error() != QLockFile.LockError.LockFailedError:
            raise OSError(f"Could not lock the Screen Mask session in {directory}.")
        socket = QLocalSocket()
        socket.connectToServer(_launch_endpoint(name, hollow))
        if socket.waitForConnected(200):
            if not socket.bytesAvailable():
                socket.waitForReadyRead(5000)
            if socket.readAll().data() != b"1":
                raise RuntimeError("The running Screen Mask did not confirm the new block.")
            return 0
        if time.monotonic() >= deadline:
            raise RuntimeError("Could not reach the running Screen Mask. Close all blocks and restart it.")
        time.sleep(0.05)
    try:
        configure_qt_application(app)
        session = Session(app, ConfigStore("screen-mask.yaml"))
        try:
            session.listen(name)
            session.add_block(hollow=hollow)
            return app.exec()
        finally:
            for server in session.servers.values():
                server.close()
    finally:
        lock.unlock()
