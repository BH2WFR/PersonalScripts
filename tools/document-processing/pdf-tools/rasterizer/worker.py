"""Preview the actual encoded page and convert the original in a separate reader."""

from contextlib import ExitStack, closing, redirect_stdout
import json
from pathlib import Path
import sys
from typing import Callable, cast

import pymupdf

from utils import Console, Pdf
from ..common.pdf_images import inspect_images
from ..common.pixel_transfer import preview_reply
from ..common.protocol import Json, MAX_PREVIEW_PIXELS, REPLACE_SOURCE, source_identity
from ..common.task_control import Cancelled, TaskControl
from ..common.worker_io import Message, run_output, save_draft
from .engine import install, render
from .project import SKIP_ID, Config, Project, flag, integer, mapping, text_value


class Worker:
    """Keep the original available for comparisons while editing private copies."""

    def __init__(self) -> None:
        self._inputs = ExitStack()
        self._document: pymupdf.Document | None = None
        self._source_key: tuple[str, int, int, str] | None = None
        self._password = ""

    def close(self) -> None:
        """Release the read-only source handle and its authentication state."""
        self._inputs.close()
        self._document = None
        self._source_key = None
        self._password = ""

    def _source(self, path: Path, password: str) -> pymupdf.Document:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size, password)
        if key != self._source_key or self._document is None:
            self.close()
            self._document, self._password = self._inputs.enter_context(
                Pdf.open_document(path, password=password, interactive=False))
            self._source_key = key
        return self._document

    def _save(self, request: dict[str, Json], send: Callable[[dict[str, Json]], None]) -> dict[str, Json]:
        """Publish only the completed draft."""
        control = TaskControl.from_request(request, send)

        def copy_pdf(job: dict[str, Json]) -> dict[str, Json]:
            if request.get("overwrite") == REPLACE_SOURCE:
                source = Path(text_value(request.get("path"), "Source PDF"))
                if source_identity(source.stat()) != request.get("source_stamp"):
                    raise ValueError("The source changed since conversion. Save to a different file.")
            return save_draft(job, control)

        return run_output(request, copy_pdf, self.close)

    def run(self, request: dict[str, Json], send: Callable[[dict[str, Json]], None]) -> dict[str, Json]:
        """Execute one request; raise errors for the protocol loop to report."""
        operation = text_value(request.get("operation"), "Operation")
        password = str(request.get("password", ""))
        if operation == "inspect":
            document = self._source(Path(text_value(request.get("path"), "PDF path")), password)
            if document.page_count == 0:
                raise ValueError("The PDF has no pages.")
            return {"kind": "opened", "page_count": document.page_count,
                    "labels": cast(list[Json], Pdf.read_page_labels(document)),
                    "bookmarks": cast(list[Json], document.get_toc()), "password": self._password}
        if operation == "save":
            return self._save(request, send)
        data = mapping(request.get("project"), "Document settings")
        if operation == "preview":
            return self._preview(data, password, request)
        if operation not in ("rasterize", "export-page"):
            raise ValueError(f"Unknown operation: {operation}")
        project = Project.from_data(data)
        output = Path(text_value(request.get("output"), "Output PDF"))
        control = TaskControl.from_request(request, send)
        one_page = operation == "export-page"
        replace_source = one_page and request.get("overwrite") == REPLACE_SOURCE
        source_stat = project.source.stat()
        if replace_source:
            self.close()
        self.convert(project, output, password, control, one_page=one_page, replace_source=replace_source,
                     overwrite=request.get("overwrite") is True)
        if not one_page:
            return {"kind": "rasterized", "path": str(output), "source_stamp": source_identity(source_stat),
                    "before_bytes": source_stat.st_size, "after_bytes": output.stat().st_size}
        return {"kind": "exported", "path": str(output), "one_page": True,
                "source_replaced": replace_source and output.resolve() == project.source.resolve(),
                "before_bytes": source_stat.st_size, "after_bytes": output.stat().st_size}


    def _preview(self, data: Message, password: str, request: Message) -> Message:
        """Transfer the full-resolution encoded image in a detached one-page PDF."""
        source = self._source(Path(text_value(data.get("pdf"), "PDF path")), password)
        index = integer(data.get("index"), "Page")
        if source.page_count != data.get("page_count") or index >= source.page_count:
            raise ValueError("The PDF page count changed. Reopen the PDF.")
        page = source[index]
        config = Config.from_values(mapping(data.get("settings"), "Settings"))
        metadata: Message = {"page": index, "page_size": [page.rect.width, page.rect.height]}
        original = [image.to_data() for image in inspect_images(page)]
        if flag(data.get("original"), "Show original"):
            metadata["images"] = list(original)
            return preview_reply(page, request, metadata, dpi=config.dpi, max_pixels=MAX_PREVIEW_PIXELS)

        with pymupdf.open() as preview:
            output = preview.new_page(width=page.rect.width, height=page.rect.height)
            raster = render(page, config, TaskControl.from_request(request).checkpoint)
            install(output, raster)
            output = preview.reload_page(output)
            image, = inspect_images(output)
            metadata.update(images=[image.to_data()], original_images=list(original),
                            details=f"{image.width} × {image.height} px · {image.dpi_x:.1f} × {image.dpi_y:.1f} DPI\n"
                                    f"{config.color.value} · {image.codec} · {Console.format_size(len(raster.stream.data))}")
            return preview_reply(output, request, metadata, dpi=config.dpi,
                                 max_pixels=MAX_PREVIEW_PIXELS, original=page)

    def convert(self, project: Project, output: Path, password: str, control: TaskControl, *,
                one_page: bool, overwrite: bool, replace_source: bool) -> None:
        """Preserve the page tree and navigation by replacing contents in a private reader."""
        control.checkpoint()

        def save(job: Message) -> Message:
            target = Path(str(job["output"]))
            with Pdf.open_document(project.source, password=password, interactive=False) as (document, _):
                if document.page_count != project.page_count:
                    raise ValueError("The PDF page count changed. Reopen the PDF.")
                if one_page:
                    index = project.current_page
                    profile = project.profiles[project.assignments[index]]
                    with pymupdf.open() as single:
                        single.insert_pdf(document, from_page=index, to_page=index, widgets=True)
                        if profile.id != SKIP_ID and not project.show_original:
                            raster = render(document[index], profile.config, control.checkpoint)
                            install(single[0], raster, keep_links=profile.config.links)
                        control.save(single, target, project.source, overwrite=job["overwrite"] is True)
                else:
                    self._process(document, project, control)
                    control.save(document, target, project.source, overwrite=job["overwrite"] is True)
            return {"kind": "exported", "path": str(target)}

        run_output({"path": str(project.source), "output": str(output),
                    "overwrite": REPLACE_SOURCE if replace_source else overwrite}, save)

    @staticmethod
    def _process(document: pymupdf.Document, project: Project, control: TaskControl) -> None:
        total = project.page_count
        control.progress({"kind": "progress", "stage": "Rasterizing pages", "done": 0, "total": total})
        for index, identity in enumerate(project.assignments):
            control.checkpoint()
            if identity != SKIP_ID:
                page = document[index]
                config = project.profiles[identity].config
                raster = render(page, config, control.checkpoint)
                install(page, raster, keep_links=config.links)
                del raster
            if identity != SKIP_ID or index + 1 == total or (index + 1) % 100 == 0:
                control.progress({"kind": "progress", "stage": f"Page {index + 1} / {total}",
                                  "done": index + 1, "total": total})


def main() -> int:
    """Serve the rasterizer editor's private requests."""
    stream = sys.stdout
    def send(message: dict[str, Json]) -> None:
        stream.write(f"{json.dumps(message, ensure_ascii=True, allow_nan=False)}\n")
        stream.flush()

    with closing(Worker()) as worker:
        for line in sys.stdin:
            try:
                request = mapping(json.loads(line), "Request")
                with redirect_stdout(sys.stderr):
                    response = worker.run(request, send)
                send(response)
            except Cancelled as exc:
                send({"kind": "cancelled", "message": str(exc)})
            except Exception as exc:
                # Task boundary: report the error and keep the worker available.
                message = str(exc)
                code = "password" if "password" in message.lower() else "error"
                send({"kind": "error", "code": code, "message": message})
    return 0
