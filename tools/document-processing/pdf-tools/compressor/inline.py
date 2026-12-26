"""Locate complete inline image operators without serializing surrounding content."""

from collections import Counter
from dataclasses import dataclass
import re

import pymupdf
from pymupdf import mupdf
from pypdf.errors import PyPdfError
from pypdf.generic import DictionaryObject, NameObject, NumberObject

from ..common.content_stream import inline_object, parse_content, parse_operand, serialize
from ..common.task_control import TaskControl


_BEGIN = re.compile(rb"(?<!\S)BI(?=[\s/])")
_END = re.compile(rb"\s*EI(?=\s|$)")
_FIELDS = (("/W", "/Width"), ("/H", "/Height"), ("/BPC", "/BitsPerComponent"),
           ("/CS", "/ColorSpace"), ("/F", "/Filter"), ("/DP", "/DecodeParms"))


@dataclass(slots=True)
class Inline:
    """Location of one image in the original decoded content stream."""

    start: int
    end: int
    settings: DictionaryObject
    xref: int

    def replacement(self, doc: pymupdf.Document) -> bytes | None:
        """Keep the original abbreviated keys and filter names whenever possible."""
        data = doc.xref_stream_raw(self.xref)
        if not data or re.search(rb"EI(?=\s|$)", data):
            return None
        settings = self.settings
        for short, long in _FIELDS:
            key = NameObject(short if long not in settings else long)
            kind, text = doc.xref_get_key(self.xref, long[1:])
            if kind == "null":
                settings.pop(key, None)
            elif kind == "int":
                settings[key] = NumberObject(int(text))
            elif long == "/DecodeParms" or long == "/Filter" and key not in settings:
                settings[key] = parse_operand(text)
            elif long == "/ColorSpace" and text == "/DeviceGray":
                settings[key] = NameObject("/G")
        header = serialize(settings).encode("latin1")[2:-2]
        operator = b"BI " + header + b" ID " + data + b"\nEI"
        return operator if len(operator) < self.end - self.start else None


def _locate(doc: pymupdf.Document, data: bytes, owner: int | None) -> list[Inline]:
    """Accept only unambiguous spans corroborated by the PDF syntax parser."""
    images = []
    cursor = 0
    for operands, op in parse_content(data).operations:
        if op != b"INLINE IMAGE":
            continue
        raw = operands["data"]
        settings = operands["settings"]
        begin = _BEGIN.search(data, cursor)
        pos = data.find(raw, cursor)
        end = _END.match(data, pos + len(raw)) if pos >= 0 else None
        if (not raw or not begin or not end or pos <= begin.end() or data[pos - 3:pos - 1] != b"ID"
                or _BEGIN.search(data, begin.end(), pos)):
            raise ValueError("Ambiguous inline image")
        # A BI in a comment or string must never be treated as an operator.
        header = data[begin.end():pos - 3]
        if parse_operand("<<" + header.decode("ascii") + ">>") != settings:
            raise ValueError("Inline image dictionary does not match")
        xref = inline_object(doc, operands)
        # Bind resource names for decoding this temporary image only. The
        # original operator keeps its name and the PDF's palette stays shared.
        kind, space = doc.xref_get_key(xref, "ColorSpace")
        if kind == "name" and space not in ("/DeviceGray", "/DeviceRGB", "/DeviceCMYK"):
            if owner is None:
                raise ValueError("Shared content with local color spaces")
            native = mupdf.pdf_document_from_fz_document(doc.this)
            obj = mupdf.pdf_load_object(native, xref)
            resources = mupdf.pdf_dict_gets_inheritable(mupdf.pdf_load_object(native, owner), "Resources")
            spaces = mupdf.pdf_dict_gets(resources, "ColorSpace")
            definition = mupdf.pdf_dict_get(spaces, mupdf.pdf_dict_gets(obj, "ColorSpace"))
            if mupdf.pdf_is_null(definition):
                raise ValueError("Unknown inline image color space")
            mupdf.pdf_dict_puts(obj, "ColorSpace", definition)
        images.append(Inline(begin.start(), end.end(), settings, xref))
        cursor = end.end()
    return images


def collect_inline(doc: pymupdf.Document, forms: set[int], control: TaskControl,
                   skipped: Counter[str]) -> dict[int, list[Inline]]:
    """Visit shared page and Form streams once, leaving split operators untouched."""
    streams: dict[int, int | None] = {xref: xref for xref in forms}
    for page in doc:
        control.checkpoint()
        for xref in page.get_contents():
            streams[xref] = page.xref if xref not in streams else None
    result: dict[int, list[Inline]] = {}
    for xref, owner in streams.items():
        control.checkpoint()
        data = doc.xref_stream(xref)
        if not data or b"BI" not in data or not _BEGIN.search(data):
            continue
        try:
            if images := _locate(doc, data, owner):
                result[xref] = images
        except (PyPdfError, ValueError, TypeError, KeyError, AssertionError, IndexError, mupdf.FzErrorBase):
            skipped["Unresolved inline image stream"] += 1
    return result


def write_inline(doc: pymupdf.Document, streams: dict[int, list[Inline]],
                 changed: set[int], skipped: Counter[str]) -> int:
    """Splice only successfully resized image operators into their content streams."""
    count = 0
    for owner, images in streams.items():
        if not any(image.xref in changed for image in images):
            continue
        data = doc.xref_stream(owner)
        if not data:
            continue
        cursor = 0
        parts: list[bytes] = []
        for image in images:
            if image.xref not in changed:
                continue
            replacement = image.replacement(doc)
            if replacement is None:
                skipped["Inline data ambiguous or larger"] += 1
                continue
            parts.extend((data[cursor:image.start], replacement))
            cursor = image.end
            count += 1
        if parts:
            parts.append(data[cursor:])
            doc.update_stream(owner, b"".join(parts), compress=doc.xref_get_key(owner, "Filter")[0] != "null")
    return count
