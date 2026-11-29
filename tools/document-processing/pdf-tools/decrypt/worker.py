"""Inspect source protection and publish ordinary PDFs through the shared writer."""

from collections.abc import Callable
from pathlib import Path

from utils import Pdf, PdfPasswordRequired
from ..common.protocol import Json, source_identity
from ..common.task_control import TaskControl
from ..common.worker_io import serve


def run(request: dict[str, Json], progress: Callable[[dict[str, Json]], None]) -> dict[str, Json]:
    """Inspect without prompting; only export requests may return a password challenge."""
    path = Path(str(request["path"]))
    operation = request["operation"]
    if operation not in ("scan", "export"):
        raise ValueError("Unknown decryption operation.")
    control = TaskControl.from_request(request, progress)
    control.checkpoint()
    stat = path.stat()
    details: dict[str, Json] = {"size": stat.st_size, "identity": source_identity(stat)}
    try:
        with Pdf.open_document(path, password=str(request.get("password", "")), interactive=False) as (doc, password):
            protected = Pdf.is_protected(doc)
            details.update(protected=protected, opening_password=bool(password), pdfa=None)
            try:
                pdfa = Pdf.has_pdfa_identification(doc)
            except ValueError as exc:
                return {**details, "kind": "error", "message": str(exc)}
            details["pdfa"] = pdfa
            control.checkpoint()
            if operation == "scan":
                return {**details, "kind": "scanned"}
            if not protected and not pdfa:
                return {**details, "kind": "unchanged", "reason": "No changes needed"}
            output = Path(str(request["output"]))
            try:
                control.save(doc, output, path, overwrite=request.get("overwrite") is True)
            except FileExistsError:
                return {**details, "kind": "collision"}
            return {**details, "kind": "exported", "output_size": output.stat().st_size, "output": str(output)}
    except PdfPasswordRequired:
        control.checkpoint()
        return {**details, "kind": "scanned" if operation == "scan" else "password",
                "protected": True, "opening_password": True, "pdfa": None}


def main() -> int:
    """Serve requests from the decryptor window."""
    return serve(run)
