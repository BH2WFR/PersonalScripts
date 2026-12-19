"""Shared PDF viewer with vector zoom, pixel inspection and hand panning."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
import math
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets
from .page_item import PageItem
from .preview_buffer import PageImage, PdfFrame
from .page_menu import DisplayedPage, show_page_menu
from .jobs import JobRunner

MIN_SCALE = .025
MAX_SCALE = 16.0
ZOOM_STEP = 1.2
DETAIL_SCALE = 1.0


@dataclass(frozen=True)
class RegionStyle:
    """Presentation of a detected rectangle, supplied by the owning editor."""

    color: str = "red"
    tooltip: str = ""
    dashed: bool = False


def install_preview_menu(widget: QtWidgets.QWidget, *, reset: Callable[[], None],
                         fit: Callable[[], None], original: Callable[[], None]) -> None:
    """Install native view actions on the widget that receives context-menu events."""
    for title, callback in (("Reset view", reset), ("Fit to window", fit), ("Original size (100%)", original)):
        widget.addAction(title, callback)
    widget.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.ActionsContextMenu)


def page_key_step(event: QtGui.QKeyEvent) -> int:
    """Return a page step for unmodified viewer/Pages navigation keys, else zero."""
    # Cocoa marks navigation keys as keypad events even on the built-in keyboard.
    if event.modifiers() not in (QtCore.Qt.KeyboardModifier.NoModifier, QtCore.Qt.KeyboardModifier.KeypadModifier):
        return 0
    if event.key() in (QtCore.Qt.Key.Key_PageUp, QtCore.Qt.Key.Key_Left, QtCore.Qt.Key.Key_Up):
        return -1
    if event.key() in (QtCore.Qt.Key.Key_PageDown, QtCore.Qt.Key.Key_Right, QtCore.Qt.Key.Key_Down):
        return 1
    return 0


def pixmap_from_png(png: bytes) -> QtGui.QPixmap:
    """Decode a worker preview, raising ValueError for invalid PNG data."""
    pixmap = QtGui.QPixmap()
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or not pixmap.loadFromData(png):
        raise ValueError("The preview worker returned an invalid image.")
    return pixmap


class ViewMode(StrEnum):
    PAGE = "page"
    WIDTH = "width"
    FREE = "free"


class PageViewer(QtWidgets.QGraphicsView):
    """Display a page image without owning a PDF document or processing settings.

    Signals:
        zoomChanged: Current image-to-view percentage after fitting or zooming.
        pageStepRequested: Previous (-1) or next (+1) page from focused page keys.
    """

    zoomChanged = QtCore.Signal(float)
    pageStepRequested = QtCore.Signal(int)
    previewRequested = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QtWidgets.QGraphicsScene(self)
        self.setScene(self._scene)
        self._item = PageItem()
        self._scene.addItem(self._item)
        self._original: PageImage = QtGui.QPixmap()
        self._peek: PageItem | None = None
        self._original_control: QtWidgets.QCheckBox | None = None
        self._invert_original = False
        self._bounds = QtCore.QRectF()
        self._mipmaps: dict[int, QtGui.QPixmap] = {}
        self._level = 0
        self._pixel_ratio = 1.0
        self._region_items: list[QtWidgets.QGraphicsRectItem] = []
        self._image_highlight: QtWidgets.QGraphicsRectItem | None = None
        self.auto_fit = True
        self.navigation_enabled = True
        self._token: object = None
        self._pdf_page: DisplayedPage | None = None
        self._source_ready: Callable[[], bool] = lambda: True
        self._release_source: Callable[[], None] = lambda: None
        self._reload_source: Callable[[Path], None] = lambda path: self.clear()
        self.mode = ViewMode.PAGE
        self.setBackgroundBrush(QtGui.QColor("#45484d"))
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setMinimumSize(180, 180)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Click the page to focus. PgUp / Left / Up: previous page. PgDn / Right / Down: next page.")

    def set_image(self, png: bytes, token: object) -> None:
        """Show encoded PNG bytes; retain zoom/position when comparing the same page."""
        self.set_pixmap(pixmap_from_png(png), token)

    def set_pixmap(self, pixmap: PageImage, token: object) -> None:
        """Fit a new page or preserve the same page's position and displayed size."""
        self._pdf_page = None
        same_page = token == self._token
        had_page = self._token is not None
        self.set_regions([])
        self.set_image_highlight(None)
        origin = self.mapToScene(0, 0)
        previous = self._bounds
        previous_ratio = self._pixel_ratio
        self._original = pixmap
        reference = pixmap.reference if isinstance(pixmap, PdfFrame) else None
        self._pixel_ratio = self.devicePixelRatioF() if reference else 1.0
        if isinstance(pixmap, PdfFrame):
            factor = self.logicalDpiX() / 72
            width, height = reference or (pixmap.points[0] * factor, pixmap.points[1] * factor)
            self._mipmaps.clear()
        else:
            width, height = pixmap.width(), pixmap.height()
            self._mipmaps = {0: pixmap}
        self._bounds = QtCore.QRectF(0, 0, width, height)
        self._level = 0
        self._item.setTransform(QtGui.QTransform.fromScale(width / pixmap.width(), height / pixmap.height())
                                if isinstance(pixmap, PdfFrame) else QtGui.QTransform())
        self._item.set_frame(pixmap)
        self._clear_peek()
        self._scene.setSceneRect(self._bounds)
        self._token = token
        if not same_page and self.auto_fit:
            self.mode = ViewMode.PAGE
        elif not same_page and had_page:
            self.mode = ViewMode.FREE
        if self.mode != ViewMode.FREE:
            self._fit()
        elif same_page:
            if previous != self._bounds and not previous.isEmpty() and not self._bounds.isEmpty():
                self.scale(previous.width() / width, previous.width() / width)
                anchor = QtCore.QPointF(origin.x() * width / previous.width(), origin.y() * height / previous.height())
                offset = self.mapToScene(0, 0) - anchor
                self.translate(offset.x(), offset.y())
        else:
            self.scale(previous_ratio / self._pixel_ratio, previous_ratio / self._pixel_ratio)
            self.centerOn(self._bounds.center())
        self._report()

    def set_pdf_page(self, pixmap: PageImage, source: Path, number: int, entry: Path, password: str,
                     *, source_number: int | None = None, token: object = None,
                     comparison: PageImage | None = None) -> None:
        """Show an optional comparison without changing the PDF or pixels used for saving."""
        self.set_pixmap(pixmap if comparison is None else comparison, (str(source), number) if token is None else token)
        self._pdf_page = DisplayedPage(source, number, number if source_number is None else source_number,
                                       entry, password, pixmap)

    def bind_source_replacement(self, runner: JobRunner, reload: Callable[[Path], None], *,
                                timer: QtCore.QTimer | None = None,
                                ready: Callable[[], bool] = lambda: True) -> None:
        """Release the host's PDF reader before a confirmed single-page overwrite."""
        self._source_ready = lambda: not runner.busy and ready() and (timer is None or not timer.isActive())
        self._release_source = runner.shutdown
        self._reload_source = reload

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        if self._pdf_page is None or self._original.isNull():
            super().contextMenuEvent(event)
            return
        event.accept()
        page = self._pdf_page
        action = show_page_menu(self, event.globalPos(), page, self._original,
                                can_replace_source=lambda: self._pdf_page is page and self._source_ready(),
                                release_source=self._release_source, reload_source=self._reload_source)
        if action is not None and self._pdf_page is page and action.isEnabled():
            action.trigger()

    def clear(self) -> None:
        """Remove the displayed page when a new document is adopted."""
        self._invert_original = False
        self._original = QtGui.QPixmap()
        self._item.set_frame(self._original)
        self._clear_peek()
        self._pixel_ratio = 1.0
        self._bounds = QtCore.QRectF()
        self._mipmaps.clear()
        self._scene.setSceneRect(QtCore.QRectF())
        self._token = None
        self._pdf_page = None
        self.set_regions([])
        self.set_image_highlight(None)

    def set_regions(self, rectangles: list[tuple[float, float, float, float]],
                    styles: tuple[RegionStyle, ...] = ()) -> None:
        """Replace normalized overlays using the host's colors, defaulting to red.

        Coordinates use the displayed page's top-left origin with x/y in [0, 1].
        Cosmetic pens retain a readable width at any zoom. Empty input hides boxes.
        """
        for item in self._region_items:
            self._scene.removeItem(item)
        self._region_items.clear()
        pens: dict[tuple[str, bool], QtGui.QPen] = {}
        for index, (x0, y0, x1, y1) in enumerate(rectangles):
            style = styles[index] if index < len(styles) else RegionStyle()
            key = (style.color, style.dashed)
            if key not in pens:
                pen = QtGui.QPen(QtGui.QColor(style.color), 1.5)
                pen.setCosmetic(True)
                if style.dashed:
                    pen.setStyle(QtCore.Qt.PenStyle.DashLine)
                pens[key] = pen
            rect = QtCore.QRectF(x0 * self._bounds.width(), y0 * self._bounds.height(),
                                (x1 - x0) * self._bounds.width(), (y1 - y0) * self._bounds.height())
            item = self._scene.addRect(rect, pens[key])
            item.setToolTip(style.tooltip)
            item.setZValue(1)
            item.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
            self._region_items.append(item)

    def set_image_highlight(self, bounds: tuple[float, float, float, float] | None) -> None:
        """Outline one displayed image in blue, independently of region boxes."""
        if self._image_highlight is not None:
            self._scene.removeItem(self._image_highlight)
            self._image_highlight = None
        if bounds is None or self._bounds.isEmpty():
            return
        x0, y0, x1, y1 = bounds
        rect = QtCore.QRectF(x0 * self._bounds.width(), y0 * self._bounds.height(),
                            (x1 - x0) * self._bounds.width(), (y1 - y0) * self._bounds.height())
        pen = QtGui.QPen(QtGui.QColor("#1677ff"), 2)
        pen.setCosmetic(True)
        self._image_highlight = self._scene.addRect(rect, pen)
        self._image_highlight.setZValue(2)
        self._image_highlight.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)

    def set_zoom(self, percent: float) -> None:
        """Apply a bounded percentage without moving the current page center."""
        if not math.isfinite(percent):
            raise ValueError("Zoom must be finite.")
        center = self.mapToScene(self.viewport().rect().center())
        factor = min(MAX_SCALE, max(MIN_SCALE, percent / 100)) / self._pixel_ratio
        self.mode = ViewMode.FREE
        self.resetTransform()
        self.scale(factor, factor)
        self.centerOn(center)
        self._report()

    def fit_page(self) -> None:
        """Fit the entire page and continue fitting on resize."""
        self.mode = ViewMode.PAGE
        self._fit()

    def fit_width(self) -> None:
        """Fit the page width and continue fitting on resize."""
        self.mode = ViewMode.WIDTH
        self._fit()

    def actual_pixels(self) -> None:
        """Restore the current page's 100% reference, preserving the center."""
        self.set_zoom(100)

    def zoom_to_image(self, bounds: tuple[float, float, float, float], page_pixels: int) -> None:
        """Center a placement at its native density within the normal zoom limits."""
        if self._bounds.isEmpty():
            return
        self.set_zoom(100 * page_pixels / (self._bounds.width() * self.devicePixelRatioF() / self._pixel_ratio))
        x0, y0, x1, y1 = bounds
        self.centerOn((x0 + x1) * .5 * self._bounds.width(), (y0 + y1) * .5 * self._bounds.height())
        self.setFocus()

    def bind_original(self, control: QtWidgets.QCheckBox, refresh: Callable[[], None]) -> None:
        """Request the current processing settings while Space overrides Show original."""
        self._original_control = control
        self.setToolTip(self.toolTip() + " Hold Space to switch between the original and the result.")
        control.toggled.connect(self._hide_peek)
        self.previewRequested.connect(refresh)

    @property
    def showing_original(self) -> bool:
        """Return the original setting for preview jobs, without editing the saved preference."""
        return self._original_control is not None and self._original_control.isChecked() != self._invert_original

    def _clear_peek(self) -> None:
        if self._peek is not None:
            self._scene.removeItem(self._peek)
            self._peek = None

    def _hide_peek(self) -> None:
        if self._peek is not None:
            self._peek.hide()
        if self._invert_original:
            self._invert_original = False
            self.previewRequested.emit()

    def _show_peek(self) -> None:
        control = self._original_control
        frame = self._original.comparison() if isinstance(self._original, PdfFrame) else None
        if control is not None and (control.isChecked() or frame is None):
            # Only the host can apply the latest settings or fetch a missing source.
            if not self._invert_original:
                self._invert_original = True
                self.previewRequested.emit()
            return
        if frame is None:
            return
        if self._peek is None:
            self._peek = PageItem()
            self._peek.set_frame(frame)
            self._peek.setTransform(self._item.transform())
            self._peek.setZValue(100)  # Cover crop guides, selection and region outlines.
            self._peek.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
            self._scene.addItem(self._peek)
        self._peek.setTransformationMode(self._item.transformationMode())
        self._peek.show()

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """Turn pages only for unmodified navigation keys focused on this viewer."""
        if (event.key() == QtCore.Qt.Key.Key_Space and event.modifiers() == QtCore.Qt.KeyboardModifier.NoModifier
                and not self._original.isNull()
                and (isinstance(self._original, PdfFrame) or self._original_control is not None)):
            if not event.isAutoRepeat():
                self._show_peek()
            event.accept()
            return
        if step := page_key_step(event):
            if self.navigation_enabled:
                self.pageStepRequested.emit(step)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QtGui.QKeyEvent) -> None:
        if event.key() == QtCore.Qt.Key.Key_Space and (self._peek is not None or self._invert_original):
            if not event.isAutoRepeat():
                self._hide_peek()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def _fit(self) -> None:
        rect = self._bounds
        if rect.isEmpty():
            return
        if self.mode == ViewMode.PAGE:
            self.fitInView(rect, QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        elif self.mode == ViewMode.WIDTH:
            factor = max(1, self.viewport().width() - 4) / rect.width()
            center = self.mapToScene(self.viewport().rect().center())
            self.resetTransform()
            self.scale(factor, factor)
            self.centerOn(rect.center().x(), center.y())
        self._report()

    def _report(self) -> None:
        scale = self.transform().m11() * self._pixel_ratio
        self._update_mipmap(scale)
        self.zoomChanged.emit(scale * 100)

    def _update_mipmap(self, scale: float) -> None:
        """Preserve thin strokes when fitting a page and pixel edges at high zoom.

        Bilinear scene scaling alone can drop thin black strokes when fitting a
        high-DPI binary scan to a small window. A small image pyramid preserves
        ink coverage while keeping the original raster available at 100%.
        """
        if self._original.isNull():
            return
        mode = QtCore.Qt.TransformationMode
        self._item.setTransformationMode(mode.FastTransformation if scale >= DETAIL_SCALE
                                         else mode.SmoothTransformation)
        if self._peek is not None:
            self._peek.setTransformationMode(self._item.transformationMode())
        if isinstance(self._original, PdfFrame):
            return
        level = min(6, max(0, math.floor(-math.log2(max(MIN_SCALE, scale)))))
        if level == self._level:
            return
        if level not in self._mipmaps:
            factor = 2 ** level
            self._mipmaps[level] = self._original.scaled(
                max(1, self._original.width() // factor), max(1, self._original.height() // factor),
                QtCore.Qt.AspectRatioMode.IgnoreAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation)
        pixmap = self._mipmaps[level]
        self._item.set_frame(pixmap)
        self._item.setTransform(QtGui.QTransform.fromScale(
            self._bounds.width() / pixmap.width(), self._bounds.height() / pixmap.height()))
        self._level = level

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        """Zoom at the cursor rather than using the wheel to turn pages."""
        if self._original.isNull():
            event.ignore()
            return
        self.mode = ViewMode.FREE
        before = self.mapToScene(event.position().toPoint())
        old_scale = self.transform().m11()
        zoom = old_scale * self._pixel_ratio * ZOOM_STEP ** (event.angleDelta().y() / 120)
        target = min(MAX_SCALE, max(MIN_SCALE, zoom)) / self._pixel_ratio
        self.scale(target / old_scale, target / old_scale)
        after = self.mapToScene(event.position().toPoint())
        offset = after - before
        self.translate(offset.x(), offset.y())
        self._report()
        event.accept()

    def event(self, event: QtCore.QEvent) -> bool:
        """Keep image zoom in physical pixels when moving between screens."""
        if event.type() in (QtCore.QEvent.Type.FocusOut, QtCore.QEvent.Type.WindowDeactivate, QtCore.QEvent.Type.Hide):
            self._hide_peek()
        result = super().event(event)
        if (event.type() == QtCore.QEvent.Type.DevicePixelRatioChange
                and isinstance(self._original, PdfFrame) and self._original.reference):
            zoom = self.transform().m11() * self._pixel_ratio
            self._pixel_ratio = self.devicePixelRatioF()
            if self.mode == ViewMode.FREE:
                self.set_zoom(zoom * 100)
            else:
                self._fit()
        return result

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """Refit automatically only while a fit mode is selected."""
        super().resizeEvent(event)
        if self.mode != ViewMode.FREE:
            self._fit()
