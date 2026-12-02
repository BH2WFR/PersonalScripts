"""Drag capture and non-activating four-edge window outlines."""

import sys

from PySide6.QtCore import QEvent, QObject, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPalette, QPen
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from .qt_styles import is_dark_theme, on_theme_change
from .window_target import WindowLookup, WindowTarget, window_lookup


class WindowOutline(QObject):
    """Mark a target with four nonactivating, input-transparent native edges."""

    def __init__(self, owner: QWidget, backend: WindowLookup | None = None, *,
                 light_color: str = "#ff4422", dark_color: str = "#ff4422") -> None:
        super().__init__(owner)
        self.owner = owner
        self.light_color, self.dark_color = QColor(light_color), QColor(dark_color)
        self.backend = backend
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self.edges: list[QWidget] = []
        for _ in range(4):
            edge = QWidget(owner, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                           Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                           Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
            edge.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            if sys.platform == "darwin":
                edge.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
            self.edges.append(edge)
        self._apply_colors()
        on_theme_change(owner, self._apply_colors)

    def _apply_colors(self) -> None:
        color = self.dark_color if is_dark_theme(self.owner) else self.light_color
        for edge in self.edges:
            edge.setStyleSheet(f"background: {color.name()};")

    def show(self, target: WindowTarget, duration: int = 0) -> None:
        """Mark the visible frame without stealing mouse input or keyboard focus."""
        self.timer.stop()
        try:
            (x, y, width, height), thickness = (self.backend or window_lookup()).frame(target)
            if min(width, height) <= 0:
                raise RuntimeError("The window has no visible bounds.")
            dx, dy = min(thickness, width), min(thickness, height)
            rectangles = [(x, y, width, dy), (x, y + height - dy, width, dy),
                          (x, y, dx, height), (x + width - dx, y, dx, height)]
            for edge, rect in zip(self.edges, rectangles):
                if sys.platform == "win32":
                    from ._window_target_windows import position_edge
                    if not edge.isVisible():
                        edge.resize(1, 1)
                        edge.show()
                    position_edge(int(edge.winId()), rect)
                else:
                    edge.setGeometry(*rect)
                    if not edge.isVisible():
                        from ._window_target_macos import configure_edge
                        edge.show()
                        configure_edge(int(edge.winId()))
            if duration:
                self.timer.start(duration)
        except Exception:
            self.hide()
            raise

    def hide(self) -> None:
        """Hide all edges and cancel the pending preview timeout."""
        self.timer.stop()
        for edge in self.edges:
            edge.hide()


class WindowPicker(QLabel):
    """Drag from this widget and release over an external window to emit picked."""

    drag_hint = "Drag onto a window and release to select it. Press Esc to cancel."
    release_hint = "Release to select {label}"
    picked = Signal(object)
    message = Signal(str)
    started = Signal()

    def __init__(self, parent: QWidget | None = None, *, light_color: str | None = None,
                 dark_color: str | None = None, backend: WindowLookup | None = None,
                 outline: WindowOutline | None = None) -> None:
        super().__init__(parent)
        self.backend = backend
        self.outline = outline
        self.light_color, self.dark_color = light_color, dark_color
        self.dragging = False
        self.hovered: WindowTarget | None = None
        self.setMinimumSize(24, 24)
        on_theme_change(self, self.update)

    def configure(self, backend: WindowLookup, outline: WindowOutline) -> None:
        """Bind the native window lookup and outline before dragging."""
        self.backend, self.outline = backend, outline

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = self.dark_color if is_dark_theme(self) else self.light_color
        color = QColor(ink) if ink is not None else self.palette().color(QPalette.ColorRole.WindowText)
        painter.setPen(QPen(color, 1.6))
        center = QPointF(self.width() / 2, self.height() / 2)
        for radius in (9.0, 4.5):
            painter.drawEllipse(center, radius, radius)
        painter.end()

    def cancel(self) -> None:
        """Release capture and remove any visible outline."""
        if self.dragging:
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
        self.dragging = False
        self.hovered = None
        if self.mouseGrabber() is self:
            self.releaseMouse()
        if self.outline is not None:
            self.outline.hide()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.cancel()
            self.started.emit()
            if self.outline is None:
                self.outline = WindowOutline(self.window(), self.backend)
            self.dragging = True
            app = QApplication.instance()
            assert app is not None
            app.installEventFilter(self)
            self.grabMouse(Qt.CursorShape.CrossCursor)
            self.message.emit(self.drag_hint)
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.dragging and self.outline is not None:
            try:
                target = (self.backend or window_lookup()).at_pointer()
                if target != self.hovered:
                    self.hovered = target
                    if target is None:
                        self.outline.hide()
                    else:
                        self.outline.show(target)
                        self.message.emit(self.release_hint.format(label=target.label))
            except (OSError, RuntimeError) as exc:
                self.hovered = None
                self.outline.hide()
                self.message.emit(str(exc))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.dragging and event.button() == Qt.MouseButton.LeftButton:
            try:
                target = (self.backend or window_lookup()).at_pointer()
            except (OSError, RuntimeError) as exc:
                self.message.emit(str(exc))
                target = None
            finally:
                self.cancel()
            if target is not None:
                self.picked.emit(target)
            else:
                self.message.emit("No window selected.")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if self.dragging and isinstance(event, QKeyEvent) and event.key() == Qt.Key.Key_Escape:
            if event.type() == QEvent.Type.ShortcutOverride:
                event.accept()
                return True
            if event.type() == QEvent.Type.KeyPress:
                self.cancel()
                self.message.emit("Window selection canceled.")
                return True
        return super().eventFilter(watched, event)

    def event(self, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.UngrabMouse, QEvent.Type.Hide) and self.dragging:
            self.cancel()
        return super().event(event)
