"""Viewport painting for PDF pages, with a raster fallback for image-only views."""

from PySide6 import QtCore, QtGui, QtPdf, QtWidgets

from .preview_buffer import PageImage, PdfFrame


class PageItem(QtWidgets.QGraphicsItem):
    """Render the visible part of one PDF, or draw a detached raster."""

    def __init__(self) -> None:
        super().__init__()
        self.setFlag(self.GraphicsItemFlag.ItemUsesExtendedStyleOption)
        self._buffer = QtCore.QBuffer()
        self._document = QtPdf.QPdfDocument(self._buffer)
        self._frame: PdfFrame | None = None
        self._raster = QtGui.QPixmap()
        self._bounds = QtCore.QRectF()
        self._mode = QtCore.Qt.TransformationMode.SmoothTransformation
        self._last_render: tuple[QtCore.QSize, QtCore.QRect, QtGui.QImage] | None = None

    @property
    def has_pdf(self) -> bool:
        return self._document.status() == QtPdf.QPdfDocument.Status.Ready

    def boundingRect(self) -> QtCore.QRectF:
        return self._bounds

    def transformationMode(self) -> QtCore.Qt.TransformationMode:
        return self._mode

    def setTransformationMode(self, mode: QtCore.Qt.TransformationMode) -> None:
        if mode != self._mode:
            self._mode = mode
            self._last_render = None
            self.update()

    def set_frame(self, frame: PageImage) -> None:
        """Reuse the open document for overlay changes on the same page."""
        bounds = QtCore.QRectF(0, 0, frame.width(), frame.height())
        if self._bounds != bounds:
            self.prepareGeometryChange()
            self._bounds = bounds
        old = self._frame
        self._frame = frame if isinstance(frame, PdfFrame) else None
        self._raster = frame if isinstance(frame, QtGui.QPixmap) else QtGui.QPixmap()
        if old is not None and (self._frame is None or old.pdf is not self._frame.pdf):
            self._last_render = None
            self._document.close()
            self._buffer.close()
            self._buffer.setData(b"")
        if self._frame is not None and not self._buffer.isOpen():
            self._buffer.setData(self._frame.pdf)
            self._buffer.open(QtCore.QIODevice.OpenModeFlag.ReadOnly)
            self._document.load(self._buffer)
        self.update()

    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionGraphicsItem,
              widget: QtWidgets.QWidget | None = None) -> None:
        if self._frame is not None and self._raster.isNull():
            if self.has_pdf:
                painter.save()
                try:
                    drawn = self._paint_pdf(painter, option.exposedRect, self._frame.angle)
                finally:
                    painter.restore()
                if drawn:
                    if self._frame.overlay is not None:
                        painter.drawPicture(0, 0, self._frame.overlay)
                    return
            self._raster = QtGui.QPixmap.fromImage(self._frame.toImage())
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform,
                              self._mode == QtCore.Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap(0, 0, self._raster)

    def _paint_pdf(self, painter: QtGui.QPainter, exposed: QtCore.QRectF, angle: float) -> bool:
        """Map the dirty region to integer device pixels before asking PDFium for a clip."""
        bounds = self.boundingRect()
        transform = painter.deviceTransform()
        width = max(1, round(bounds.width() * transform.m11()))
        height = max(1, round(bounds.height() * transform.m22()))
        painter.fillRect(bounds, QtCore.Qt.GlobalColor.white)
        if angle:
            painter.setClipRect(bounds, QtCore.Qt.ClipOperation.IntersectClip)
            center = bounds.center()
            rotation = QtGui.QTransform().translate(center.x(), center.y()).rotate(angle)
            rotation.translate(-center.x(), -center.y())
            painter.setTransform(rotation, True)
            exposed = rotation.inverted()[0].mapRect(exposed)
        sx, sy = width / bounds.width(), height / bounds.height()
        scale = QtGui.QTransform.fromScale(sx, sy)
        clip = scale.mapRect(exposed.intersected(bounds)).toAlignedRect()
        clip = clip.intersected(QtCore.QRect(0, 0, width, height))
        if clip.isEmpty():
            return True
        size = QtCore.QSize(width, height)
        previous = self._last_render
        if previous is not None and previous[0] == size and previous[1].contains(clip):
            # A guide, crop or text overlay changed over already rendered pixels.
            _, clip, image = previous
        else:
            image = self._render_clip(size, clip)
            if image.isNull():
                return False
            self._last_render = size, clip, image
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, bool(angle))
        painter.drawImage(scale.inverted()[0].mapRect(QtCore.QRectF(clip)), image)
        return True

    def _render_clip(self, size: QtCore.QSize, clip: QtCore.QRect) -> QtGui.QImage:
        """Request just the visible physical pixels at the current page scale."""
        options = QtPdf.QPdfDocumentRenderOptions()
        flags = QtPdf.QPdfDocumentRenderOptions.RenderFlag.Annotations
        if self.transformationMode() == QtCore.Qt.TransformationMode.FastTransformation:
            flags |= QtPdf.QPdfDocumentRenderOptions.RenderFlag.ImageAliased
        options.setRenderFlags(flags)
        options.setScaledSize(size)
        # Qt PDF maps QRect.right()/bottom() to the far edge of the output.
        # Pass the exclusive endpoints so narrow repaint strips keep the page scale.
        options.setScaledClipRect(clip.adjusted(0, 0, 1, 1))
        return self._document.render(0, clip.size(), options)
