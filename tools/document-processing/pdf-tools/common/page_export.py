"""Write one source or raster page in an isolated PDF worker."""

from collections.abc import Callable
from pathlib import Path

import pymupdf

from utils import Pdf
from .task_control import TaskControl
from .worker_io import Message, serve


def export_page(request: Message, progress: Callable[[Message], None]) -> Message:
    """Extract a one-based source page or place the supplied PNG at its displayed paper size."""
    source, output = Path(str(request["path"])), Path(str(request["output"]))
    number = request["page"]
    control = TaskControl.from_request(request, progress)
    control.checkpoint()
    with Pdf.open_document(source, password=str(request["password"]), interactive=False) as (document, _):
        if type(number) is not int or not 1 <= number <= document.page_count:
            raise ValueError("The displayed page is outside the source PDF.")
        with pymupdf.open() as result:
            if png := request.get("png"):
                size = document[number - 1].rect
                page = result.new_page(width=size.width, height=size.height)
                page.insert_image(page.rect, filename=str(png), keep_proportion=False)
            else:
                result.insert_pdf(document, from_page=number - 1, to_page=number - 1, widgets=True)
            control.save(result, output, source, overwrite=request.get("overwrite") is True)
    return {"kind": "exported", "path": str(output)}


def main() -> int:
    """Serve single-page exports over the private worker pipe."""
    return serve(export_page)
