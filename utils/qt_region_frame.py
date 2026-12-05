"""Movable solid panels and click-through hollow selection frames."""

import sys
from collections.abc import Callable

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QCloseEvent, QColor, QGuiApplication, QMouseEvent, QPainter, QPaintEvent, QRegion
from PySide6.QtWidgets import QWidget

from .qt_styles import is_dark_theme, on_theme_change
from .qt_widgets import show_nonactivating_tool

if sys.platform == "darwin":
    import AppKit  # pyright: ignore[reportMissingImports]
    import objc  # pyright: ignore[reportMissingImports]
    from ._qt_region_frame_macos import track_panel_cursor


RESIZE_MARGIN = 12
MIN_OPENING = 8


class RegionFrame(QWidget):
    """Move by a side and resize by a corner to select the hollow frame's opening."""

    selectionChanged = Signal(QRect)

    def __init__(self, *, hollow: bool = True, border_width: int = 5,
                 light_color: QColor | str = "#0000ff", dark_color: QColor | str = "#0000ff",
                 background_color: QColor | str = "#000000") -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.light_color = QColor(light_color)
        self.dark_color = QColor(dark_color)
        self.background_color = QColor(background_color)
        self.hollow = hollow
        self._border_width = max(int(hollow), border_width)
        self.opacity_percent = 100
        self._last_selection: QRect | None = None
        self.drag: tuple[QPoint, QRect, Qt.Edge] | None = None
        self._stop_cursor_tracking: Callable[[], None] | None = None
        self.setWindowTitle("Region Frame")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(100, 50)
        self.resize(420, 78)
        if sys.platform == "darwin" and QGuiApplication.platformName() == "cocoa":
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
            view = objc.objc_object(c_void_p=int(self.winId()))  # pyright: ignore[reportAttributeAccessIssue]
            panel = view.window()
            spaces = AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces  # pyright: ignore[reportAttributeAccessIssue]
            auxiliary = AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary  # pyright: ignore[reportAttributeAccessIssue]
            panel.setCollectionBehavior_(spaces | auxiliary)
            self._stop_cursor_tracking = track_panel_cursor(self, view)
        on_theme_change(self, self.update)

    @property
    def border_width(self) -> int:
        """Return this block's width for its active mode, in logical pixels."""
        return self._border_width

    def _interior(self) -> QRect:
        """Keep a visible rim and a usable opening even on a small hollow block."""
        width = self.border_width
        if self.hollow:
            width = min(max(1, width), (min(self.width(), self.height()) - MIN_OPENING) // 2)
        return self.rect().adjusted(width, width, -width, -width)

    def selection_rect(self) -> QRect:
        """Return the inner rectangle in Qt global logical coordinates, excluding the rim."""
        inner = self._interior()
        return QRect(self.mapToGlobal(inner.topLeft()), inner.size())

    def _notify_selection(self) -> None:
        rect = self.selection_rect()
        if rect != self._last_selection:
            self._last_selection = rect
            self.selectionChanged.emit(rect)

    def show_frame(self) -> None:
        """Show this panel using the platform's nonactivating window handling."""
        show_nonactivating_tool(self)

    def _update_input_region(self) -> None:
        window = self.windowHandle()
        if window is not None:
            region = QRegion(self.rect()).subtracted(QRegion(self._interior())) if self.hollow else QRegion()
            window.setMask(region)

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.DevicePixelRatioChange) and self.hollow:
            self._update_input_region()
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.DevicePixelRatioChange):
            self._notify_selection()
        return handled

    def paintEvent(self, event: QPaintEvent) -> None:
        border = QColor(self.dark_color if is_dark_theme(self) else self.light_color)
        background = QColor(self.background_color)
        alpha = round(255 * self.opacity_percent / 100)
        border.setAlpha(alpha)
        background.setAlpha(0 if self.hollow else alpha)
        inner = self._interior()
        with QPainter(self) as painter:
            # Replace the border underneath the fill so the two alpha values do not accumulate.
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(self.rect(), border)
            if not inner.isEmpty():
                painter.fillRect(inner, background)

    def edges_at(self, pos: QPoint) -> Qt.Edge:
        """Return the resize edges under a widget-local position."""
        # Keep a draggable center on small blocks and draggable sides on small frames.
        x_margin = min(RESIZE_MARGIN, self.width() // 3)
        y_margin = min(RESIZE_MARGIN, self.height() // 3)
        edges = Qt.Edge(0)
        if pos.x() < x_margin:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - x_margin:
            edges |= Qt.Edge.RightEdge
        if pos.y() < y_margin:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - y_margin:
            edges |= Qt.Edge.BottomEdge
        if self.hollow and edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge, Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            return Qt.Edge(0)  # Move from any side; only corners resize a frame.
        return edges

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        edges = self.edges_at(event.position().toPoint())
        window = self.windowHandle()
        # The Windows system move/resize loop activates even a no-focus frame.
        use_system_drag = not (self.hollow and sys.platform == "win32")
        if window and use_system_drag and (window.startSystemResize(edges) if edges else window.startSystemMove()):
            return
        self.drag = (event.globalPosition().toPoint(), self.geometry(), edges)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            origin, rect, edges = self.drag
            delta = event.globalPosition().toPoint() - origin
            new = QRect(rect)
            if not edges:
                new.translate(delta)
            if edges & Qt.Edge.LeftEdge:
                new.setLeft(min(rect.left() + delta.x(), rect.right() - self.minimumWidth() + 1))
            if edges & Qt.Edge.RightEdge:
                new.setWidth(max(self.minimumWidth(), rect.width() + delta.x()))
            if edges & Qt.Edge.TopEdge:
                new.setTop(min(rect.top() + delta.y(), rect.bottom() - self.minimumHeight() + 1))
            if edges & Qt.Edge.BottomEdge:
                new.setHeight(max(self.minimumHeight(), rect.height() + delta.y()))
            self.setGeometry(new)
            return
        if self._stop_cursor_tracking is None:
            self.setCursor(self.cursor_at(event.position().toPoint()))

    def cursor_at(self, pos: QPoint) -> Qt.CursorShape:
        """Return the pointer shape for the same hit target used to start a drag."""
        edges = self.edges_at(pos)
        left, right = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
        top, bottom = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        if edges in (left | top, right | bottom):
            return Qt.CursorShape.SizeFDiagCursor
        elif edges in (left | bottom, right | top):
            return Qt.CursorShape.SizeBDiagCursor
        elif edges & (left | right):
            return Qt.CursorShape.SizeHorCursor
        elif edges & (top | bottom):
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.OpenHandCursor if sys.platform == "darwin" else Qt.CursorShape.SizeAllCursor

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.drag = None
        super().mouseReleaseEvent(event)

    def set_hollow(self, hollow: bool, *, border_width: int | None = None) -> None:
        """Switch the input and paint regions together, optionally changing the rim."""
        self.hollow = hollow
        self.set_border_width(self._border_width if border_width is None else border_width)

    def set_border_width(self, value: int) -> None:
        """Update the rim, its hit region, and the selected opening in logical units."""
        self._border_width = max(int(self.hollow), value)
        self._update_input_region()
        self.update()
        self._notify_selection()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._stop_cursor_tracking is not None:
            self._stop_cursor_tracking()
            self._stop_cursor_tracking = None
        super().closeEvent(event)
