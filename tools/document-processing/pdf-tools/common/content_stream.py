"""Parse PDF operands and image content without opening a second document in pypdf."""

from io import BytesIO
from typing import cast

import pymupdf
from pypdf import PdfReader
from pypdf.generic import (ArrayObject, ContentStream, DictionaryObject, IndirectObject,
                           NameObject, NumberObject, PdfObject, read_object)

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


def inline_object(document: pymupdf.Document, inline: dict[str, object]) -> int:
    """Promote an inline image to a private image object before processing."""
    aliases = {"/W": "/Width", "/H": "/Height", "/BPC": "/BitsPerComponent",
               "/CS": "/ColorSpace", "/F": "/Filter", "/DP": "/DecodeParms",
               "/D": "/Decode", "/IM": "/ImageMask", "/I": "/Interpolate"}
    values = {"/G": "/DeviceGray", "/RGB": "/DeviceRGB", "/CMYK": "/DeviceCMYK",
              "/AHx": "/ASCIIHexDecode", "/A85": "/ASCII85Decode", "/LZW": "/LZWDecode",
              "/Fl": "/FlateDecode", "/RL": "/RunLengthDecode", "/CCF": "/CCITTFaxDecode",
              "/DCT": "/DCTDecode"}
    settings = cast(DictionaryObject, inline["settings"])
    converted = DictionaryObject()
    for key, value in settings.items():
        field = NameObject(aliases.get(str(key), str(key)))
        if isinstance(value, ArrayObject) and field in ("/ColorSpace", "/Filter"):
            # /I is the inline abbreviation for Indexed inside a color-space array.
            items = ArrayObject(value)
            for i, item in enumerate(items):
                if isinstance(item, NameObject):
                    if field == "/ColorSpace" and i == 0 and item == "/I":
                        items[i] = NameObject("/Indexed")
                    elif field == "/Filter" or (i == 1 and items[0] == "/Indexed"):
                        items[i] = NameObject(values.get(str(item), str(item)))
            value = items
        elif isinstance(value, NameObject) and field in ("/ColorSpace", "/Filter"):
            value = NameObject(values.get(str(value), str(value)))
        converted[field] = value
    converted[NameObject("/Type")] = NameObject("/XObject")
    converted[NameObject("/Subtype")] = NameObject("/Image")
    xref = Pdf.new_object(document)
    document.update_stream(xref, cast(bytes, inline["data"]), compress=False)
    # Retain original Filter/DecodeParms rather than decoding twice.
    converted[NameObject("/Length")] = NumberObject(len(cast(bytes, inline["data"])))
    document.update_object(xref, serialize(converted))
    return xref
