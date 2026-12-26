"""Optional lossless generic-region compression for binary scan backgrounds."""

from dataclasses import dataclass
from functools import cache
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image
import pymupdf
from pymupdf import mupdf

from utils import Environment, Pdf
from .image_stream import ImageStream


@cache
def executable() -> str | None:
    """Look up jbig2enc on PATH without a Windows working-directory search."""
    return Environment.which("jbig2.exe" if os.name == "nt" else "jbig2", environment=os.environ)


@dataclass(frozen=True, slots=True)
class Candidate:
    """An encoder result awaiting verification on the MuPDF thread."""

    stream: ImageStream
    digest: bytes


def encode(image: Image.Image, original: ImageStream | None = None) -> Candidate | None:
    """Encode generic regions, optionally competing with a different lossless codec."""
    command = executable()
    if not command or (original is not None and original.size < 1024):
        return None
    try:
        # jbig2enc requires a filename. A private cwd also keeps argv ASCII.
        with tempfile.TemporaryDirectory(prefix="pdf-binary-") as folder:
            image.save(Path(folder) / "scan.png", compress_level=1)
            result = subprocess.run(
                [command, "-p", "-d", "scan.png"], cwd=folder, check=True, timeout=60,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except (OSError, subprocess.SubprocessError):
        return None
    stream = ImageStream(result.stdout, "/JBIG2Decode")
    if not result.stdout or (original is not None and stream.size >= original.size):
        return None
    with image.convert("L") as gray:
        return Candidate(stream, hashlib.sha256(gray.tobytes()).digest())


def matches(candidate: Candidate, width: int, height: int) -> bool:
    """Verify decoded pixels, including polarity and non-byte-aligned widths."""
    try:
        with pymupdf.open() as probe:
            target = Pdf.new_object(probe, f"<< /Type /XObject /Subtype /Image /Width {width} "
                                    f"/Height {height} /ColorSpace /DeviceGray /BitsPerComponent 1 >>")
            candidate.stream.write(probe, target)
            pixels = pymupdf.Pixmap(probe, target)
            return (pixels.width == width and pixels.height == height and pixels.n == 1
                    and hashlib.sha256(pixels.samples_mv).digest() == candidate.digest)
    except (ValueError, RuntimeError, mupdf.FzErrorBase):
        return False
