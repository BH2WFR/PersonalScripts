"""One bounded shared-memory slot for the serial PDF preview worker."""

from dataclasses import dataclass, replace
from multiprocessing.shared_memory import SharedMemory
from typing import cast

from PySide6 import QtCore, QtGui
from utils import Pdf

from .protocol import Json, PREVIEW_BUFFER_BYTES


@dataclass(frozen=True, slots=True)
class PdfFrame:
    """Detached page data. Raster dimensions belong to image export, independently of view zoom."""

    pdf: bytes
    points: tuple[float, float]
    pixels: tuple[int, int]
    dpi: int
    max_pixels: int
    angle: float = 0
    reference: tuple[int, int] | None = None
    original: bytes | None = None
    overlay: QtGui.QPicture | None = None

    def comparison(self) -> "PdfFrame | None":
        """Strip preview marks and corrections. An empty stream means the original did not fit."""
        if self.original == b"":
            return None
        return replace(self, pdf=self.original or self.pdf, original=None, angle=0, overlay=None)

    def width(self) -> int:
        return self.pixels[0]

    def height(self) -> int:
        return self.pixels[1]

    def size(self) -> QtCore.QSize:
        return QtCore.QSize(*self.pixels)

    def isNull(self) -> bool:
        return not self.pdf

    def toImage(self) -> QtGui.QImage:
        """Rasterize only for image actions, recognition or a failed Qt PDF render."""
        import pymupdf

        with pymupdf.open(stream=self.pdf, filetype="pdf") as document:
            pixmap = Pdf.render_page(document[0], dpi=self.dpi, max_pixels=self.max_pixels)
            if self.angle:
                pixmap = Pdf.rotate_pixmap(pixmap, self.angle)
            image = QtGui.QImage(pixmap.samples_mv, pixmap.width, pixmap.height, pixmap.stride,
                                 QtGui.QImage.Format.Format_RGB888).convertToFormat(QtGui.QImage.Format.Format_RGB32)
        if self.overlay is not None:
            with QtGui.QPainter(image) as painter:
                painter.drawPicture(0, 0, self.overlay)
        return image


type PageImage = PdfFrame | QtGui.QPixmap


class PreviewBuffer:
    """Detach a complete frame from the slot before the next worker request."""


    def __init__(self) -> None:
        self._memory: SharedMemory | None = None

    @property
    def name(self) -> str:
        """Allocate the bounded slot on first use and return its transport name."""
        if self._memory is None:
            self._memory = SharedMemory(create=True, size=PREVIEW_BUFFER_BYTES)
        return self._memory.name

    def read(self, width: int, height: int) -> QtGui.QPixmap:
        """Copy validated RGB dimensions into a detached, GUI-owned pixmap."""
        if self._memory is None or width <= 0 or height <= 0 or width * height * 3 > self._memory.size:
            raise ValueError("Invalid shared preview dimensions.")
        buffer = self._memory.buf
        if buffer is None:
            raise ValueError("Preview buffer is closed.")
        image = QtGui.QImage(buffer, width, height, width * 3, QtGui.QImage.Format.Format_RGB888)
        return QtGui.QPixmap.fromImage(image.copy())

    def read_frame(self, message: dict[str, Json]) -> PageImage:
        """Validate the lengths of both PDF streams before copying either one."""
        width, height = int(cast(int, message["width"])), int(cast(int, message["height"]))
        size = cast(int, message.get("pdf_bytes", 0))
        if not size:
            return self.read(width, height)
        if self._memory is None or (buffer := self._memory.buf) is None:
            raise ValueError("Preview buffer is closed.")
        before = cast(int, message.get("original_bytes", 0))
        if min(width, height, size) <= 0 or before < 0 or size + before > self._memory.size:
            raise ValueError("Invalid PDF preview dimensions or length.")
        x, y = cast(list[float], message["page_points"])
        return PdfFrame(bytes(buffer[:size]), (x, y), (width, height),
                        cast(int, message["dpi"]), cast(int, message["max_pixels"]),
                        cast(float, message["display_angle"]),
                        original=bytes(buffer[size:size + before]) if "original_bytes" in message else None)

    def close(self) -> None:
        """Release only this window's segment after its worker has stopped."""
        if self._memory is not None:
            self._memory.close()
            self._memory.unlink()
            self._memory = None
