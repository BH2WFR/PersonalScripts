"""Serial PDF worker for OCR, whole-page deskew, hidden text removal and saving."""

from collections.abc import Callable
from contextlib import ExitStack, closing, redirect_stdout
import json
from pathlib import Path
import sys
from typing import cast

import pymupdf
from utils import Pdf, Input
from ..common.pixel_transfer import preview_reply
from ..common.protocol import Json
from ..common.worker_io import run_output, save_draft
from ..common.task_control import Cancelled, TaskControl
from .backend import Recognizer
from .engine import TextLayer, recognition_image
from .model import MANUAL_ANGLE_LIMIT, Result, Settings, adjusted_result
from . import models
from .deskew import DeskewAnalysis, correction, rotation_matrix
from .page_transform import (apply_page, clear_hidden_text, has_hidden_text, normalize_page_rotation,
                             remap_rotation_destinations)


def _manual_angles(data: Json, page_count: int) -> dict[int, float]:
    """Validate transient clockwise corrections keyed by one-based physical page."""
    if not isinstance(data, dict):
        raise ValueError("Manual angles must be a page mapping.")
    angles: dict[int, float] = {}
    for key, value in data.items():
        if not key.isdecimal() or not 1 <= int(key) <= page_count:
            raise ValueError("Invalid page for manual deskew.")
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not -MANUAL_ANGLE_LIMIT <= value <= MANUAL_ANGLE_LIMIT):
            raise ValueError("Manual deskew angle is outside the allowed range.")
        angles[int(key) - 1] = float(value)
    return angles


class Worker:
    """Keep the source read-only and cache only results for the current OCR settings."""

    def __init__(self, progress: Callable[[dict[str, Json]], None] | None = None) -> None:
        self.progress = progress or (lambda message: None)
        self.inputs = ExitStack()
        self.source: pymupdf.Document | None = None
        self.identity: tuple[str, int, int, str] | None = None
        self.password = ""
        self.settings: Settings | None = None
        self.recognizer: Recognizer | None = None
        self.results: dict[int, Result] = {}
        self.has_text: bool | None = None
        self.control = TaskControl()

    def close(self) -> None:
        """Release source handles, models and cached recognition."""
        self.inputs.close()
        self.source = None
        self.identity = None
        self.results.clear()
        self.has_text = None
        self.recognizer = None
        self.settings = None

    def recognize(self, index: int) -> Result:
        """Reuse a completed page, or recognize it once with the current settings."""
        self.control.checkpoint()
        if index not in self.results:
            assert self.source is not None and self.settings is not None
            self.progress({"kind": "progress", "stage": f"Recognizing page {index + 1}..."})
            if self.recognizer is None:
                self.recognizer = Recognizer(self.settings, self.control.checkpoint)
            pixels = recognition_image(self.source[index], self.settings)
            result = self.recognizer.recognize(pixels, self.control.checkpoint)
            self.results[index] = result
        return self.results[index]

    def _rotation(self, index: int, *, existing_only: bool, allow_ocr: bool,
                  manual: float | None = None, analysis: DeskewAnalysis | None = None) -> tuple[float, pymupdf.Matrix, int]:
        """Prefer existing body lines. Preview may reuse recognition but never starts it."""
        assert self.source is not None and self.settings is not None
        page = self.source[index]
        if manual is not None:
            return -manual, rotation_matrix(page, manual, self.settings.deskew_shift), 0
        native = correction(page, None, self.settings.deskew_shift, self.control.checkpoint,
                            settings=self.settings, analysis=analysis)
        if existing_only or native[2]:
            return native
        result = self.recognize(index) if allow_ocr else self.results.get(index)
        return (correction(page, result, self.settings.deskew_shift, self.control.checkpoint,
                           settings=self.settings, analysis=analysis)
                if result is not None else native)

    def run(self, request: dict[str, Json]) -> dict[str, Json]:
        """Inspect, preview or edit the current input, or publish a completed working copy."""
        self.control = TaskControl.from_request(request, self.progress)
        self.control.checkpoint()
        operation = request["operation"]
        if str(operation).startswith("model-"):
            action = str(operation).removeprefix("model-")
            if request.get("formula_models"):
                from .local_formula import manage
                manage(action, self.control)
                return {"kind": "models", "action": action}
            if action != "list":
                model = models.catalog()[str(request["model"])]
                if action in ("download", "delete"):
                    self.recognizer = None  # Release Windows model handles first.
                if action == "download":
                    models.download(model, self.control)
                elif action == "delete":
                    models.delete(model)
                elif action == "verify":
                    models.verify(model, self.control)
                else:
                    raise ValueError(f"Unknown model action: {action}")
                # Results remain valid: downloaded files must have the same official
                # digest. Deleting a model does not erase already recognized pages.
            return cast(dict[str, Json], {"kind": "models", "action": action,
                "rows": models.inventory(), "directory": str(models.cache_directory())})
        if operation == "vision-image":
            from io import BytesIO
            from utils import Llm
            from .image_batch import image_rgb
            with BytesIO() as stream, image_rgb(Path(str(request["path"]))) as pixels:
                pixels.save(stream, format="PNG")
                image = Llm.image_content(stream.getvalue(), mime_type="image/png")
                return {"kind": "vision-image", "image": cast(dict[str, Json], image)}
        if operation == "scan" and "images" in request:
            if request.get("local_formula"):
                from .local_formula import recognizer
                from .image_batch import scan_batch
                recognize = recognizer(self.control, bool(request.get("brackets")))
                return scan_batch(cast(list[str], request["images"]), recognize, self.control)
            from .image_batch import scan_images
            settings = Settings.from_data(cast(dict, request["settings"]))
            if self.settings != settings or self.recognizer is None:
                self.recognizer = Recognizer(settings, self.control.checkpoint)
                self.settings = settings
            return scan_images(cast(list[str], request["images"]), settings, self.recognizer, self.control)
        if operation == "save":
            return save_draft(request, self.control)
        path = Path(str(request["path"]))
        password = str(request.get("password", ""))
        if operation == "preview" and request.get("input_only"):
            # Comparing with the unedited input must not switch the worker
            # away from the draft or discard recognition cached for it.
            number = int(cast(int, request["page"]))
            with Pdf.open_document(path, password=password, interactive=False) as (original, _):
                if not 1 <= number <= original.page_count:
                    raise ValueError("Page number is outside the original PDF.")
                page = original[number - 1]
                return preview_reply(page, request, {"page": number, "page_width": page.rect.width,
                                                     "page_height": page.rect.height})
        stat = path.stat()
        identity = (str(path.resolve()), stat.st_mtime_ns, stat.st_size, password)
        if self.identity != identity:
            self.close()
            self.source, self.password = self.inputs.enter_context(
                Pdf.open_document(path, password=password, interactive=False))
            self.identity = identity
        source = self.source
        assert source is not None
        if not source.page_count:
            raise ValueError("The PDF has no pages.")
        if operation == "inspect":
            self.has_text = False
            for page in source:
                self.control.checkpoint()
                if has_hidden_text(page):
                    self.has_text = True
                    break
            return cast(dict[str, Json], {"kind": "opened", "page_count": source.page_count,
                "has_text": self.has_text, "labels": Pdf.read_page_labels(source),
                "bookmarks": source.get_toc(), "password": self.password})
        policy = request.get("existing_layer")
        if policy not in (None, "keep") or (self.has_text and policy is None):
            raise ValueError("Choose how to handle the existing text layer before processing this PDF.")
        settings = Settings.from_data(cast(dict, request.get("settings", {})))
        if self.settings is None or settings.for_recognition() != self.settings.for_recognition():
            self.results.clear()
            self.recognizer = None
        self.settings = settings
        number = int(cast(int, request.get("page", 1)))
        if not 1 <= number <= source.page_count:
            raise ValueError("Page number is outside this PDF.")
        ignored = set(Input.parse_index_ranges(str(request.get("ignored", "none")) or "none", item_count=source.page_count))
        manual = _manual_angles(request.get("manual_angles", {}), source.page_count)
        if operation == "preview":
            page = source[number - 1]
            geometrical: dict[str, Json] = {}
            matrix = pymupdf.Matrix(pymupdf.Identity)
            if settings.deskew and not request.get("original") and number - 1 not in ignored:
                override = manual.get(number - 1)
                analysis = DeskewAnalysis() if settings.show_deskew_analysis and override is None else None
                angle, matrix, lines = self._rotation(number - 1, existing_only=bool(policy), allow_ocr=False,
                                                      manual=override, analysis=analysis)
                geometrical = {"angle": angle, "lines": lines, "matrix": list(matrix[:])}
                if override is not None:
                    geometrical["manual"] = override
                if analysis is not None:
                    geometrical["supporting"] = cast(Json, analysis.supporting)
                    geometrical["excluded"] = cast(Json, analysis.excluded)
                    if analysis.estimated_angle is not None:
                        geometrical["estimated_angle"] = analysis.estimated_angle
            metadata: dict[str, Json] = {"page": number, **geometrical,
                                         "page_width": page.rect.width, "page_height": page.rect.height}
            if matrix != pymupdf.Identity:
                with pymupdf.open() as preview:
                    preview.insert_pdf(source, from_page=number-1, to_page=number-1)
                    output_page = preview[0]
                    rebuilt = apply_page(output_page, matrix, settings)
                    if settings.deskew_method == "raster":
                        metadata["rebuilt"] = rebuilt
                    return preview_reply(output_page, request, metadata, original=page)
            return preview_reply(page, request, metadata)
        if operation == "scan":
            if policy:
                raise ValueError("This document uses its existing text layer. Recognition is disabled.")
            if number - 1 in ignored:
                raise ValueError("This page is ignored. Include it before running OCR.")
            result = self.recognize(number - 1)
            return {"kind": "recognized", "page": number, "result": result.to_data()}
        if operation == "export":
            action = request.get("action", "ocr")
            if action not in ("ocr", "rotate", "clear", "normalize"):
                raise ValueError("Unknown PDF editing action.")
            if policy and action == "ocr":
                raise ValueError("Clear the existing OCR layer before recognizing this PDF again.")
            output = Path(str(request["output"]))
            if output.resolve() == path.resolve() or (output.exists() and output.samefile(path)):
                raise FileExistsError("The source PDF cannot be overwritten.")
            if output.exists() and request.get("overwrite") is not True:
                raise FileExistsError(f"Output already exists: {output}")
            pages = [index for index in range(source.page_count) if action == "clear" or index not in ignored]
            if action == "normalize":
                pages = [index for index in pages if source[index].rotation]
                if not pages:
                    return {"kind": "unchanged", "message": "Included pages already have zero page rotation."}
            for done, index in enumerate(pages if action == "ocr" else (), 1):
                result = self.recognize(index)
                self.progress({"kind": "progress", "page": index + 1, "result": result.to_data(),
                               "done": done, "total": len(pages)})
            self.control.checkpoint()
            results = [self.results[index] for index in pages] if action == "ocr" else []
            layer = TextLayer(results, settings) if any(result.tokens for result in results) else None
            self.control.checkpoint()
            count = 0
            deskew = action == "rotate" or (action == "ocr" and settings.deskew)
            transforms: dict[str, Json] = {}
            rebuilt_pages = 0
            normalized: dict[int, pymupdf.Matrix] = {}
            with Pdf.open_document(path, password=self.password, interactive=False) as (document, _):
                # A changed input must never receive stale recognition coordinates.
                current = path.stat()
                if (current.st_mtime_ns, current.st_size) != (stat.st_mtime_ns, stat.st_size):
                    raise ValueError("The source PDF changed during recognition. Reopen it and retry.")
                for done, index in enumerate(pages, 1):
                    self.control.checkpoint()
                    page = document[index]
                    if action == "clear":
                        clear_hidden_text(page)
                    elif action == "normalize":
                        matrix = normalize_page_rotation(page)
                        if matrix is not None:
                            normalized[page.xref] = matrix
                    elif layer is not None:
                        count += layer.write(page, adjusted_result(self.results[index], settings), self.control.checkpoint)
                    if deskew:
                        # Estimate on the untouched input, then move scan and newly written text together.
                        angle, matrix, _ = self._rotation(index, existing_only=bool(policy), allow_ocr=True,
                                                          manual=manual.get(index))
                        if angle:
                            rebuilt_pages += int(apply_page(page, matrix, settings))
                            transforms[str(index + 1)] = list(matrix[:])
                    if action != "ocr" or deskew:
                        self.progress({"kind": "progress", "stage": f"Processed page {index+1} ({done}/{len(pages)})",
                                       "done": done, "total": len(pages)})
                remap_rotation_destinations(document, normalized, self.control.checkpoint)
                # Preserve unfiltered source images too. New content streams are
                # already compressed by Pdf.new_object when compression helps.
                self.control.save(document, output, path, compact=action == "clear" or bool(rebuilt_pages),
                                  deflate=False, overwrite=request.get("overwrite") is True)
            if "action" in request:
                self.close()  # The GUI can now release the previous working copy on Windows.
            return {"kind": "exported", "path": str(output), "count": count, "pages": len(pages),
                    "corrected": len(transforms), "transforms": transforms, "normalized": len(normalized),
                    "object_fallbacks": len(transforms) - rebuilt_pages if settings.deskew_method == "raster" else 0}
        raise ValueError(f"Unknown operation: {operation}")


def main() -> int:
    """Serve JSON lines, keeping inference diagnostics off the protocol stream."""
    stream = sys.stdout

    def send(message: dict[str, Json]) -> None:
        stream.write(json.dumps(message, ensure_ascii=True, allow_nan=False) + "\n")
        stream.flush()

    with closing(Worker(send)) as worker:
        for line in sys.stdin:
            try:
                with redirect_stdout(sys.stderr):
                    reply: dict[str, Json] = run_output(json.loads(line), worker.run, worker.close)
            except Cancelled as exc:
                reply = {"kind": "cancelled", "message": str(exc)}
            except Exception as exc:
                reply = {"kind": "error", "message": str(exc),
                         "code": "password" if "password" in str(exc).lower() else "error"}
            send(reply)
    return 0
