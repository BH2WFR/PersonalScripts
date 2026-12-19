"""Image-only recognition input and additive, invisible PDF text anchors."""

from collections.abc import Callable, Iterable
from typing import cast
import uuid

import numpy as np
import pymupdf
from utils import Pdf
from .model import RECOGNITION_MAX_PIXELS, Result, Settings, Token
from .preprocessing import preprocess
from .anchor_font import build_anchor_font, supplementary_unicode_map
from .text_layout import TextLine, page_lines, text_blocks


def pdf_to_display(page: pymupdf.Page) -> pymupdf.Matrix:
    """Include the inherited CropBox, UserUnit and rotation in the native page transform."""
    from pymupdf import mupdf
    ctm = mupdf.FzMatrix()
    mupdf.pdf_page_transform(mupdf.pdf_page_from_fz_page(page.this), mupdf.FzRect(0), ctm)
    return pymupdf.Matrix(ctm.a, ctm.b, ctm.c, ctm.d, ctm.e, ctm.f)


def recognition_image(page: pymupdf.Page, settings: Settings) -> np.ndarray:
    """Render RGB without annotations, masking existing native/OCR text to avoid duplicates."""
    pixmap = Pdf.render_page(page, dpi=settings.dpi, max_pixels=RECOGNITION_MAX_PIXELS, annotations=False)
    pixels = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3).copy()
    pixels = preprocess(pixels, settings)
    scale = pymupdf.Matrix(pixmap.width / page.rect.width, pixmap.height / page.rect.height)
    content = cast(dict, page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES))
    for block in content["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                if not span["text"].strip():
                    continue
                rect = pymupdf.Rect(span["bbox"]) * page.rotation_matrix * scale
                x0, y0 = max(0, int(rect.x0) - 1), max(0, int(rect.y0) - 1)
                x1, y1 = min(pixmap.width, int(rect.x1) + 2), min(pixmap.height, int(rect.y1) + 2)
                pixels[y0:y1, x0:x1] = 255
    return pixels


def token_points(page: pymupdf.Page, token: Token) -> list[pymupdf.Point]:
    """Map rendered-page fractions back to unrotated PDF crop coordinates."""
    return [pymupdf.Point(x * page.rect.width, y * page.rect.height) * page.derotation_matrix
            for x, y in token.quad]


def _number(value: float) -> str:
    """Format a PDF real without an exponent or redundant decimal places."""
    return f"{value:.5f}".rstrip("0").rstrip(".") or "0"


class TextLayer:
    """Write continuous OCR lines in reading order using a shared invisible font."""

    def __init__(self, results: Iterable[Result], settings: Settings = Settings()) -> None:
        self.settings = settings
        characters = {ord(" ")}
        for result in results:
            characters.update(map(ord, result.text))
            for token in result.tokens:
                characters.update(map(ord, token.text))
        self.buffer = build_anchor_font(characters)
        self.font = pymupdf.Font(fontbuffer=self.buffer)
        self.name = f"OCR{uuid.uuid4().hex[:12]}"
        glyphs = {char: self.font.has_glyph(char) for char in characters}
        self.unicode_map = supplementary_unicode_map(glyphs)
        # Two-byte Identity-H codes in PDF literal strings. Escape delimiters and
        # carriage returns (unescaped CR is normalized to LF by the PDF parser).
        escapes = str.maketrans({"\\": "\\\\", "(": "\\(", ")": "\\)", "\r": "\\r"})
        self.codes = {char: gid.to_bytes(2, "big").decode("latin-1").translate(escapes)
                      for char, gid in glyphs.items()}

    def _literal(self, text: str) -> str:
        return "(" + "".join(self.codes[ord(char)] for char in text) + ")"

    def _show_line(self, line: TextLine, advance: float) -> tuple[str, float]:
        """Return the text operator and its actual advance including all TJ shifts."""
        text = line.text
        if self.settings.text_spacing == "minimum" or len(line.tokens) == 1:
            return self._literal(text) + "Tj", advance
        tolerance = .15 if self.settings.text_spacing == "adaptive" else .001
        parts: list[str] = []
        start = cursor = total_shift = 0
        pen = 0.
        for token, offset in zip(line.tokens, line.offsets):
            index = text.find(token.text, cursor)
            if index < 0:
                return self._literal(text) + "Tj", advance
            pen += self.font.text_length(text[cursor:index], fontsize=1)
            # Large forward TJ jumps cause PDFium to fabricate spaces on copy.
            # Approach a distant anchor over several glyphs while keeping the OCR string intact.
            shift = round((pen - offset * advance) * 1000)
            if abs(shift) > tolerance * 1000:
                shift = max(-50, shift)
                if start < index:
                    parts.append(self._literal(text[start:index]))
                parts.append(str(shift))
                start = index
                total_shift += shift
                pen -= shift / 1000
            pen += self.font.text_length(token.text, fontsize=1)
            cursor = index + len(token.text)
        actual = advance - total_shift / 1000
        if not parts or actual <= 0:
            return self._literal(text) + "Tj", advance
        parts.append(self._literal(text[start:]))
        return "[" + " ".join(parts) + "]TJ", actual

    def write(self, page: pymupdf.Page, result: Result,
              checkpoint: Callable[[], None] = lambda: None) -> int:
        """Append one compressed stream per page and return the number of placed anchors."""
        lines = page_lines(result, page.rect.width, page.rect.height, checkpoint)
        blocks = text_blocks(lines, self.settings)
        if not blocks:
            return 0

        # MuPDF's native page transform includes CropBox, UserUnit and intrinsic rotation.
        # Its inverse maps the actual rendered OCR coordinates directly into PDF user space.
        to_pdf = ~pdf_to_display(page)
        unit = abs(pymupdf.Point(to_pdf.a, to_pdf.b))
        height = self.font.ascender - self.font.descender
        commands = ["q"]
        count = 0
        for block in blocks:
            size = block[0].height * unit / height
            commands.append(f"BT /{self.name} {_number(size)} Tf 3 Tr")
            previous_axes = ""
            previous_origin = pymupdf.Point()
            leading = ""
            for line in block:
                checkpoint()
                advance = self.font.text_length(line.text, fontsize=1)
                if advance <= 0:
                    continue
                show, advance = self._show_line(line, advance)
                baseline = line.start + line.down * (self.font.ascender / height)
                origin = pymupdf.Point(*baseline) * to_pdf
                # Transform vectors without applying the crop translation.
                x, y = line.across / (advance * size)
                u, v = -line.down / (height * size)
                a, b = x * to_pdf.a + y * to_pdf.c, x * to_pdf.b + y * to_pdf.d
                c, d = u * to_pdf.a + v * to_pdf.c, u * to_pdf.b + v * to_pdf.d
                axes = " ".join(_number(n) for n in (a, b, c, d))
                if axes == previous_axes:
                    dx, dy = origin - previous_origin
                    det = a * d - b * c
                    tx = _number((d * dx - c * dy) / det)
                    ty = _number((a * dy - b * dx) / det)
                    if tx in ("0", "-0") and ty == leading:
                        move = "T*"
                    else:
                        move = f"{tx} {ty} TD"
                        leading = ty
                else:
                    move = f"{axes} {_number(origin.x)} {_number(origin.y)} Tm"
                commands.append(move + " " + show)
                previous_axes, previous_origin = axes, origin
                count += len(line.tokens)
            commands.append("ET")
        if count:
            commands.append("Q")
            page.wrap_contents()
            document = page.parent
            assert document is not None
            first_new = document.xref_length()
            font_ref = page.insert_font(fontname=self.name, fontbuffer=self.buffer)
            if self.unicode_map is not None:
                cmap_ref = int(document.xref_get_key(font_ref, "ToUnicode")[1].split()[0])
                if document.xref_stream(cmap_ref) != self.unicode_map:
                    document.update_stream(cmap_ref, self.unicode_map)
            # Compress the shared font and ToUnicode once. Document-wide
            # deflation would also change the codec of raw scan images.
            for ref in range(first_new, document.xref_length()):
                if document.xref_is_stream(ref) and document.xref_get_key(ref, "Filter")[0] == "null":
                    if data := document.xref_stream(ref):
                        document.update_stream(ref, data)
            ref = Pdf.new_object(document, data="\n".join(commands).encode("latin-1"))
            contents = " ".join(f"{xref} 0 R" for xref in [*page.get_contents(), ref])
            document.xref_set_key(page.xref, "Contents", f"[{contents}]")
        return count
