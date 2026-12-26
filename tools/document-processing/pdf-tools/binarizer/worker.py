"""Render originals from a retained reader and process isolated page or document copies."""

from contextlib import ExitStack, closing, redirect_stdout
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
from typing import Callable, cast

from PIL import Image
import pymupdf

from utils import *
from ..common.protocol import Json, MAX_PREVIEW_PIXELS, REPLACE_SOURCE, source_identity
from ..common.task_control import Cancelled, TaskControl, publish as _publish
from ..common.worker_io import run_output, save_draft
from ..common.pdf_images import inspect_images
from ..common.pixel_transfer import preview_reply
from . import objects, regions, smart_crop, workflow
from .project import Config, Project, SKIP_ID, mapping, text_value
from .settings import _Processing

DISPLAY_DPI = 300
MAX_DISPLAY_PIXELS = MAX_PREVIEW_PIXELS


def _overrides(project: Project, config: Config) -> dict[int, tuple[regions._Region, ...]]:
    if config.processing.bitonal_only:
        return {}
    settings = replace(config.processing.regions, input=project.output.region_input)
    return regions._read_config(project.output.region_input, project.source, project.page_count, settings)


def _processing(project: Project, config: Config) -> _Processing:
    return replace(config.processing, regions=replace(config.processing.regions, input=project.output.region_input))


def _preview_document(project: Project, password: str,
                      source: pymupdf.Document | None = None, *,
                      crop_candidates: frozenset[int] | None = None,
                      optimize_crops: bool = True) -> tuple[pymupdf.Document, tuple[regions._Region, ...]]:
    """Process one isolated page. Single-page saves keep full crop compression."""
    index = project.current_page
    profile = project.profiles[project.assignments[index]]
    preview = pymupdf.open()
    try:
        with ExitStack() as inputs:
            if source is None:
                source, _ = inputs.enter_context(Pdf.open_document(project.source, password=password, interactive=False))
            if source.page_count != project.page_count:
                raise ValueError("The PDF page count changed. Reopen the PDF.")
            preview.insert_pdf(source, from_page=index, to_page=index, links=False, annots=True, widgets=True)
            if profile.config.processing.smart_crop and not project.show_original and profile.id != SKIP_ID:
                if crop_candidates is None:
                    crop_candidates = smart_crop.single_use(source)
                crop_candidates = smart_crop.copied_candidates(source[index], preview[0], crop_candidates)
        boxes: tuple[regions._Region, ...] = ()
        if not project.show_original and profile.id != SKIP_ID:
            config = profile.config
            overrides = _overrides(project, config)
            with closing(objects._Engine(preview, config.dpi, config.threshold, _processing(project, config), 1,
                                         crop_candidates=crop_candidates, optimize_crops=optimize_crops)) as engine:
                boxes = engine.page(0, overrides.get(index))
        return preview, boxes
    except BaseException:
        preview.close()
        raise


def _preview(project: Project, password: str, source: pymupdf.Document, request: dict[str, Json],
             crop_candidates: frozenset[int] | None = None) -> dict[str, Json]:
    """Render originals directly; only processed results need a copied page."""
    original = project.show_original or project.assignments[project.current_page] == SKIP_ID
    boxes: tuple[regions._Region, ...] = ()
    with ExitStack() as documents:
        page = source[project.current_page]
        if not original or project.region_boxes_active:
            document, boxes = _preview_document(replace(project, show_original=False), password, source,
                                                crop_candidates=crop_candidates, optimize_crops=False)
            documents.enter_context(document)
            if not original:
                page = document[0]
        images = inspect_images(page)
        metadata: dict[str, Json] = {"page": project.current_page,
                "page_size": [page.rect.width, page.rect.height],
                "regions": [list(box.rect) for box in boxes],
                "region_styles": [[box.outline, box.description, box.uncertain] for box in boxes],
                "images": [image.to_data() for image in images],
                "regions_available": not original or project.show_regions}
        if not original and request.get("pixel_buffer"):
            metadata["original_images"] = [image.to_data() for image in inspect_images(source[project.current_page])]
        return preview_reply(page, request, metadata, dpi=DISPLAY_DPI, max_pixels=MAX_DISPLAY_PIXELS,
                             original=None if original else source[project.current_page])


def export_project(project: Project, output: Path, password: str = "", *,
                   progress: Callable[[dict[str, Json]], None] | None = None,
                   cancel: Path | None = None, one_page: bool = False, overwrite: bool = False,
                   pause: Path | None = None, replace_source: bool = False,
                   private: bool = False) -> None:
    """Export current profiles while preserving source objects and original order.

    Args:
        project: Validated document settings; never modified during this operation.
        output: New PDF in an existing directory, distinct from the input.
        password: In-memory input password.
        progress: Optional receiver of page/save stage messages.
        cancel: Optional marker file checked at page and publication boundaries.
        pause: While this marker exists, wait at safe boundaries; cancellation
            remains responsive. Current page encoding/PDF save finishes first.
        one_page: Export only the current page, including its chosen viewing mode.
        overwrite: Explicit GUI approval to atomically replace an existing output.
        replace_source: Separate consent to replace the input itself after its readers close.
        private: Move the stage directly into a fresh, GUI-owned draft directory.

    Raises:
        ValueError: Source page count or parameters no longer match the session.
        FileExistsError: Destination is the source, an unapproved PDF already
            exists, or requested review sidecars already exist.
        Cancelled: Cancellation was requested before completion.
        OSError: Input/output access fails. A sidecar error reports an already
            published PDF explicitly, matching the terminal workflow.

    Writes a staged PDF and optional review files. Replacing the source requires separate confirmation.
    """
    if replace_source:
        output = output.resolve()
        if not output.samefile(project.source):
            raise ValueError("The selected source changed. Choose the destination again.")
    elif output.exists() and (output.samefile(project.source) or not overwrite):
        raise FileExistsError(f"Output must be a new PDF: {output}")
    source_stamp = source_identity(project.source.stat())
    review = regions._Settings(enabled=True,
        export=Paths.document_output(output, "", extension=".regions.json") if project.output.export_regions else None,
        preview_dir=Paths.document_output(output, "regions", extension="") if project.output.annotate_regions else None)
    workflow._prepare_region_files(project.source, output, project.page_count, review)
    records: dict[int, tuple[regions._Region, ...]] = {}
    annotations: dict[int, bytes] = {}
    send = progress or (lambda message: None)

    checkpoint = TaskControl(cancel, pause, send).checkpoint
    checkpoint()
    # ── stage the PDF before publishing a new destination ──
    with tempfile.TemporaryDirectory(prefix=".pdf-tools-", dir=output.parent) as directory:
        staged = Path(directory) / "result.pdf"
        if one_page:
            document, boxes = _preview_document(project, password)
            with document:
                checkpoint()
                if project.assignments[project.current_page] != SKIP_ID and not project.show_original:
                    records[project.current_page] = boxes
                    if review.preview_dir:
                        with Pdf.open_document(project.source, password=password, interactive=False) as (source, _):
                            pixmap = source[project.current_page].get_pixmap(dpi=100, alpha=False)
                            with Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples) as image:
                                annotations[project.current_page] = regions._annotation(image, boxes)
                checkpoint()
                Pdf.save_new(document, staged)
        else:
            with Pdf.open_document(project.source, password=password, interactive=False) as (document, _):
                if document.page_count != project.page_count:
                    raise ValueError("The PDF page count changed. Reopen the PDF.")
                groups = project.pages_by_profile()
                skipped = set(groups.pop(SKIP_ID, []))
                crop_candidates = None
                if any(project.profiles[key].config.processing.smart_crop for key in groups if groups[key]):
                    crop_candidates = smart_crop.single_use(document, checkpoint)
                objects._isolate_skipped(document, skipped)
                completed = len(skipped)
                send({"kind": "progress", "done": completed, "total": project.page_count, "stage": "Processing pages"})
                # Preserve profile processing order and a private cache per profile.
                for identity, profile in project.profiles.items():
                    if not (selected := groups.get(identity)):
                        continue
                    config = profile.config
                    overrides = _overrides(project, config)
                    with closing(objects._Engine(document, config.dpi, config.threshold,
                                                 _processing(project, config), project.output.workers,
                                                 crop_candidates=crop_candidates)) as engine:
                        for index in selected:
                            checkpoint()
                            original: Image.Image | None = None
                            try:
                                if review.preview_dir:
                                    pix = document[index].get_pixmap(dpi=100, alpha=False)
                                    original = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                                records[index] = engine.page(index, overrides.get(index))
                                if original is not None:
                                    annotations[index] = regions._annotation(original, records[index])
                            finally:
                                if original is not None:
                                    original.close()
                            completed += 1
                            send({"kind": "progress", "done": completed, "total": project.page_count,
                                  "stage": f"Processed page {index + 1}"})
                checkpoint()
                send({"kind": "progress", "stage": "Writing PDF", "done": project.page_count, "total": project.page_count})
                checkpoint()
                Pdf.save_new(document, staged)
        if replace_source and source_identity(output.stat()) != source_stamp:
            raise ValueError("The source changed during processing. Its replacement was cancelled.")
        _publish(staged, output, cancel, private or overwrite or replace_source, checkpoint)
    if review.export or review.preview_dir:
        workflow._publish_region_files(project.source, output, project.page_count, review, records, annotations)


def _save_review_files(draft: Path, output: Path) -> None:
    """Copy the optional files produced alongside the private result, never overwriting."""
    config = Paths.document_output(draft, "", extension=".regions.json", check_existing=False)
    if config.is_file():
        _publish(config, Paths.document_output(output, "", extension=".regions.json"), None)
    annotations = Paths.document_output(draft, "regions", extension="", check_existing=False)
    if annotations.is_dir():
        target = Paths.document_output(output, "regions", extension="")
        target.mkdir()
        for image in annotations.glob("page-*.png"):
            _publish(image, target / image.name, None)


class Worker:
    """Serial dispatcher owning one read-only document; the GUI caches previews."""

    def __init__(self) -> None:
        self._inputs = ExitStack()
        self._document: pymupdf.Document | None = None
        self._crop_candidates: frozenset[int] | None = None
        self._source_key: tuple[str, int, int, str] | None = None
        self._password = ""

    def close(self) -> None:
        """Release the read-only source handle and its authentication state."""
        self._inputs.close()
        self._document = None
        self._crop_candidates = None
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
        """Publish only the completed draft and its matching review files."""
        control = TaskControl.from_request(request, send)
        draft = Path(text_value(request.get("draft"), "Binarized PDF"))
        output = Path(text_value(request.get("output"), "Output PDF"))

        def copy_pdf(job: dict[str, Json]) -> dict[str, Json]:
            if request.get("overwrite") == REPLACE_SOURCE:
                source = Path(text_value(request.get("path"), "Source PDF"))
                if source_identity(source.stat()) != request.get("source_stamp"):
                    raise ValueError("The source changed since binarization. Save to a different file.")
            return save_draft(job, control)

        reply = run_output(request, copy_pdf, self.close)
        try:
            _save_review_files(draft, output)
        except (OSError, ValueError) as exc:
            reply["review_error"] = str(exc)
        return reply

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
        project = Project.from_data(mapping(request.get("project"), "Document settings"))
        if operation == "preview":
            document = self._source(project.source, password)
            if document.page_count != project.page_count:
                raise ValueError("The PDF page count changed. Reopen the PDF.")
            profile = project.profiles[project.assignments[project.current_page]]
            if (self._crop_candidates is None and profile.config.processing.smart_crop
                    and (not project.show_original or project.region_boxes_active) and profile.id != SKIP_ID):
                self._crop_candidates = smart_crop.single_use(document)
            return _preview(project, password, document, request, self._crop_candidates)
        if operation not in ("binarize", "export-page"):
            raise ValueError(f"Unknown operation: {operation}")
        output = Path(text_value(request.get("output"), "Output PDF"))
        control = TaskControl.from_request(request, send)
        one_page = operation == "export-page"
        replace_source = one_page and request.get("overwrite") == REPLACE_SOURCE
        source_stat = project.source.stat()
        if replace_source:
            self.close()
        export_project(project, output, password, progress=send, replace_source=replace_source,
                       cancel=control.cancel, one_page=one_page, pause=control.pause,
                       overwrite=request.get("overwrite") is True, private=not one_page)
        if not one_page:
            return {"kind": "binarized", "path": str(output), "source_stamp": source_identity(source_stat),
                    "before_bytes": source_stat.st_size, "after_bytes": output.stat().st_size}
        return {"kind": "exported", "path": str(output), "one_page": True,
                "source_replaced": replace_source and output.resolve() == project.source.resolve(),
                "before_bytes": source_stat.st_size, "after_bytes": output.stat().st_size}


def main() -> int:
    """Serve JSON-line requests until stdin closes; no Qt application or prompts."""
    stream = sys.stdout
    def send(message: dict[str, Json]) -> None:
        stream.write(f"{json.dumps(message, ensure_ascii=True, allow_nan=False)}\n")
        stream.flush()

    Image.init()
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
