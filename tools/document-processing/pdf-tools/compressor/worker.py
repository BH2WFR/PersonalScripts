"""Measure and compress one PDF per job, with staged size comparison."""

from collections.abc import Callable
from pathlib import Path
import tempfile
from typing import cast

from utils import *
from ..common.protocol import Json
from ..common.task_control import TaskControl, publish
from ..common.worker_io import serve
from .engine import compress_object_metadata, max_dpi, optimize
from .samples import DepthOptions


def run(request: dict[str, Json], progress: Callable[[dict[str, Json]], None]) -> dict[str, Json]:
    """Publish a smaller copy to the selected path, reporting unapproved collisions."""
    control = TaskControl.from_request(request, progress)
    path = Path(str(request["path"]))
    size = path.stat().st_size
    control.checkpoint()
    try:
        with Pdf.open_document(path, password=str(request.get("password", "")), interactive=False) as (doc, _):
            if request["operation"] == "scan":
                return {"kind": "scanned", "dpi": max_dpi(doc, control), "size": size}
            if request["operation"] != "export":
                raise ValueError("Unknown compression operation.")
            output = Path(str(request["output"]))
            overwrite = request.get("overwrite") is True
            if overwrite and (output.resolve() == path.resolve() or output.exists() and output.samefile(path)):
                raise ValueError("The source PDF cannot be replaced.")
            target, quality = cast(int, request["dpi"]), cast(int, request["quality"])
            if not 1 <= target <= 9600 or not 1 <= quality <= 100:
                raise ValueError("DPI must be 1–9600 and JPEG quality must be 1–100.")
            result = optimize(doc, control, target, quality, request["deduplicate"] is True,
                              jpeg_for_lossless=request.get("jpeg_for_lossless", True) is True,
                              grayscale=request.get("grayscale") is True,
                              depth=DepthOptions(cast(int, request.get("gray_bits", 0)),
                                                 cast(int, request.get("color_bits", 0)),
                                                 request.get("dither") is True))
            compress_non_images = request.get("compress_non_images", True) is True
            skipped: dict[str, Json] = {"kind": "unchanged", "size": size, "reason": "No size reduction",
                                       "details": result.details}
            control.checkpoint()
            other_changes = compress_non_images and compress_object_metadata(doc, control)
            if not (result.rewritten or result.merged or other_changes):
                return skipped
            with tempfile.TemporaryDirectory(prefix=".pdf-compressor-", dir=output.parent) as folder:
                staged = Path(folder) / "result.pdf"
                progress({"kind": "progress", "stage": "Writing PDF…", "indeterminate": True})
                Pdf.save_new(doc, staged, compact=False, deflate=False)
                control.checkpoint()
                smaller = staged.stat().st_size
                if smaller >= size:
                    return skipped
                try:
                    publish(staged, output, control.cancel, overwrite=overwrite, checkpoint=control.checkpoint)
                except FileExistsError:
                    if overwrite:
                        raise
                    return {"kind": "collision"}
            return {"kind": "exported", "size": size, "output_size": smaller, "output": str(output),
                    "rewritten": result.rewritten, "merged": result.merged, "details": result.details}
    except PdfPasswordRequired:
        return {"kind": "password"}


def main() -> int:
    """Run the isolated PDF worker."""
    return serve(run)
