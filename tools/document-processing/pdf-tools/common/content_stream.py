"""Parse PDF operands and image content without opening a second document in pypdf."""

from io import BytesIO

import pymupdf
from pypdf import PdfReader
from pypdf.generic import ContentStream, DictionaryObject, IndirectObject, PdfObject, read_object

from utils import Pdf


class _SyntaxReader(PdfReader):
    """Supply the owner required for indirect references. MuPDF resolves them."""

    def __init__(self) -> None:
        self.strict = True

    def get_object(self, indirect_reference: int | IndirectObject) -> PdfObject:
        """Reject resolution through the syntax-only reader."""
        raise ValueError("Resolve PDF references through the owning MuPDF document.")


_READER = _SyntaxReader()


def parse_operand(value: str) -> PdfObject:
    """Parse a single object while retaining indirect references."""
    return read_object(BytesIO(value.encode("utf-8")), _READER)


def resource_entries(document: pymupdf.Document, owner: int, category: str) -> DictionaryObject:
    """Read literal resource names, including escaped slashes and spaces."""
    value = parse_operand(Pdf.read_dictionary(document, owner, category))
    if not isinstance(value, DictionaryObject):
        raise ValueError(f"Invalid PDF resource dictionary: {category}")
    return value


def parse_content(data: bytes) -> ContentStream:
    """Keep text as raw bytes and let pypdf locate inline image boundaries."""
    stream = ContentStream(None, None, forced_encoding="bytes")
    stream.set_data(data)
    return stream


def serialize(value: PdfObject) -> str:
    """Encode one parsed PDF operand without interpreting text character codes."""
    with BytesIO() as stream:
        value.write_to_stream(stream)
        return stream.getvalue().decode("latin1")
