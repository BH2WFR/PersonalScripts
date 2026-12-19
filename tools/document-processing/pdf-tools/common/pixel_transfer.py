"""Worker-side preview publishing without importing the Qt GUI framework."""

import base64
from multiprocessing.shared_memory import SharedMemory

import pymupdf
from pymupdf.mupdf import FzErrorBase
from utils import Pdf

from .protocol import Json, PREVIEW_BUFFER_BYTES


def _snapshot(page: pymupdf.Page) -> bytes:
    """Isolate the edited page, including its fonts and native image streams."""
    number = page.number
    if number is None or page.parent is None:
        return b""
    try:
        with pymupdf.open() as single:
            single.insert_pdf(page.parent, from_page=number, to_page=number,
                              links=False, annots=True, widgets=True)
            data = single.tobytes()
            return data if len(data) <= PREVIEW_BUFFER_BYTES else b""
    except (RuntimeError, ValueError, FzErrorBase):
        # A page with damaged resources may still render directly in MuPDF.
        return b""


def preview_reply(page: pymupdf.Page, request: dict[str, Json], metadata: dict[str, Json], *,
                  dpi: int = 200, max_pixels: int = 12_000_000, angle: float = 0,
                  original: pymupdf.Page | None = None) -> dict[str, Json]:
    """Publish one page and, for content edits, its unmodified comparison page.

    The shared slot holds PDF streams or a bounded RGB fallback, never both.
    Headless callers still receive a PNG.
    """
    response: dict[str, Json] = {**metadata, "kind": "preview", "revision": request.get("revision")}
    name = request.get("pixel_buffer")
    snapshot = _snapshot(page) if name else b""
    before = b""
    if snapshot:
        if original is not None:
            before = _snapshot(original)
            if len(before) + len(snapshot) > PREVIEW_BUFFER_BYTES:
                before = b""
            response["original_bytes"] = len(before)
        width, height = Pdf.render_size(page.rect, dpi=dpi, max_pixels=max_pixels)
        response.update(pdf_bytes=len(snapshot), dpi=dpi, max_pixels=max_pixels, display_angle=angle,
                        page_points=[page.rect.width, page.rect.height], width=width, height=height)
        data = memoryview(snapshot)
    else:
        pixmap = Pdf.render_page(page, dpi=dpi, max_pixels=min(max_pixels, PREVIEW_BUFFER_BYTES // 3))
        if angle:
            pixmap = Pdf.rotate_pixmap(pixmap, angle)
        response.update(width=pixmap.width, height=pixmap.height)
        if not name:
            response["png"] = base64.b64encode(pixmap.tobytes("png")).decode("ascii")
            return response
        data = pixmap.samples_mv

    if not isinstance(name, str):
        raise ValueError("Preview buffer must be a shared-memory name.")
    memory = SharedMemory(name=name, track=False)
    try:
        if len(data) + len(before) > memory.size:
            raise ValueError("Preview buffer is too small.")
        buffer = memory.buf
        if buffer is None:
            raise ValueError("Preview buffer is closed.")
        buffer[:len(data)] = data
        if before:
            buffer[len(data):len(data) + len(before)] = before
    finally:
        memory.close()
    response["pixel_buffer"] = name
    return response
