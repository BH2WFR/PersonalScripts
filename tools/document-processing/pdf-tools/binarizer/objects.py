"""Rewrite image invocations without flattening the surrounding PDF page.

pypdf parses content syntax (including inline images); MuPDF owns all PDF objects
and rendering on the main thread. Original streams/resources are never mutated.
Each changed page/form receives private resources; skipped pages keep originals.
"""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from hashlib import sha256
import math
from typing import cast

from PIL import Image
import numpy as np
import pymupdf
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, IndirectObject, NameObject, NumberObject, PdfObject
from utils import *

from ..common.content_stream import parse_content, parse_operand, resource_entries, serialize
from . import raster, regions
from .settings import _Processing

_MAX_DEPTH = 32
_POINTS_PER_INCH = 72
_PAINT = {b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}
_STROKE = {b"S", b"s", b"B", b"B*", b"b", b"b*"}
_FILL = _PAINT - {b"S", b"s"}
_PATH = {b"m", b"l", b"c", b"v", b"y", b"h", b"re"}
_SPACES = {b"g": "/DeviceGray", b"rg": "/DeviceRGB", b"k": "/DeviceCMYK"}
type _Operands = list[PdfObject]
type _Operation = tuple[_Operands, bytes]
type _ImageKey = tuple[int, float, float, tuple[regions._Region, ...] | None]


def _numeric_operands(operands: _Operands) -> list[float]:
    """Require numeric PDF operands before converting path or matrix coordinates."""
    values: list[float] = []
    for value in operands:
        if not isinstance(value, (NumberObject, FloatObject)):
            raise ValueError("PDF path and matrix operands must be numbers.")
        values.append(float(value))
    return values


def _entry(document: pymupdf.Document, owner: int, category: str, name: str) -> str:
    """Resolve a named resource without treating a slash inside its name as a path."""
    value = resource_entries(document, owner, category).get(NameObject(f"/{name}"))
    return serialize(value) if value is not None else "null"


def _isolate_skipped(document: pymupdf.Document, skipped: set[int]) -> None:
    """Copy shared image/form resources onto skipped pages before processing.

    Fonts, links and appearance resources stay shared because they are never
    mutated. Changed pages also use copy-on-write, protecting annotation images.
    """
    if not skipped or len(skipped) == document.page_count:
        return
    shared: set[int] = set()
    for index in range(document.page_count):
        if index not in skipped:
            page = document[index]
            shared.update(item[0] for item in page.get_images(full=True))
            shared.update(item[0] for item in page.get_xobjects())
            shared.update(page.get_contents())
    copied: dict[int, int] = {}

    def clone_resources(value: str, ancestors: tuple[int, ...] = ()) -> tuple[int, bool]:
        if len(ancestors) > _MAX_DEPTH:
            raise ValueError("PDF form nesting exceeds the supported depth.")
        resource = Pdf.new_object(document, value)
        dictionary = resource_entries(document, resource, "XObject")
        changed = False
        for name, reference in list(dictionary.items()):
            if not isinstance(reference, IndirectObject):
                continue
            source = reference.idnum
            target = source
            if document.xref_get_key(source, "Subtype")[1] == "/Form":
                if source in ancestors:
                    raise ValueError("Cyclic PDF form reference.")
                own = Pdf.read_dictionary(document, source, "Resources") if document.xref_get_key(source, "Resources")[0] != "null" else value
                children, children_changed = clone_resources(own, (*ancestors, source))
                if source in shared or children_changed:
                    target = Pdf.new_object(document, document.xref_object(source), document.xref_stream(source))
                    document.xref_set_key(target, "Resources", f"{children} 0 R")
            elif source in shared:
                if source not in copied:
                    copied[source] = Pdf.new_object(document)
                    document.xref_copy(source, copied[source])
                target = copied[source]
            if target != source:
                changed = True
                dictionary[name] = IndirectObject(target, 0, reference.pdf)
        document.xref_set_key(resource, "XObject", serialize(dictionary))
        return resource, changed

    for index in sorted(skipped):
        page = document[index]
        resource, changed = clone_resources(Pdf.page_resources(page))
        if changed:
            document.xref_set_key(page.xref, "Resources", f"{resource} 0 R")
        if shared.intersection(page.get_contents()):
            page.set_contents(Pdf.new_object(document, data=page.read_contents()))


def _install_image(document: pymupdf.Document, target: int, encoded: regions._Page) -> None:
    """Keep a scan as a unit-square image. Only a stack of crops needs a Form."""
    if not encoded.layers:
        encoded.base.install(document, target)
        return
    with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as source:
        page = source[0]
        resource = Pdf.new_object(source, Pdf.page_resources(page))
        copied = Pdf.graft_object(document, source, resource)
        width, height = page.rect.width, page.rect.height
        document.update_object(target,
            f"<< /Type /XObject /Subtype /Form /BBox [0 0 {width} {height}] "
            f"/Group << /S /Transparency /I true /CS /DeviceRGB >> "
            f"/Matrix [{1 / width:.12g} 0 0 {1 / height:.12g} 0 0] /Resources {copied} 0 R >>")
        document.update_stream(target, page.read_contents())


def _render_image(document: pymupdf.Document, xref: int, width: float, height: float,
                  dpi: int | tuple[float, float], color: bool) -> tuple[Image.Image, Image.Image | None]:
    """Render only this image, preserving its Decode, color space and transparency.

    The image's on-page axis lengths determine base DPI. Rotation, shear and
    clipping remain in the original content stream. Returned images are owned.
    """
    with pymupdf.open() as isolated:
        dpi_x, dpi_y = (dpi, dpi) if isinstance(dpi, int) else dpi
        scale = pymupdf.Matrix(dpi_x / 72, dpi_y / 72)
        copied = Pdf.graft_object(isolated, document, xref)
        page = isolated.new_page(width=width, height=height)
        isolated.xref_set_key(page.xref, "Resources", f"<< /XObject << /Image {copied} 0 R >> >>")
        content = Pdf.new_object(isolated, data=f"{width:.12g} 0 0 {height:.12g} 0 0 cm /Image Do".encode())
        page.set_contents(content)
        pixmap = page.get_pixmap(matrix=scale, colorspace=pymupdf.csRGB if color else pymupdf.csGRAY, alpha=False)
        image = Image.frombytes("RGB" if color else "L", (pixmap.width, pixmap.height), pixmap.samples)
        mask = None
        if (any(document.xref_get_key(xref, key)[0] != "null" for key in ("SMask", "Mask"))
                or document.xref_get_key(xref, "SMaskInData")[1] not in ("null", "0")):
            image.close()
            rgba = page.get_pixmap(matrix=scale, colorspace=pymupdf.csRGB if color else pymupdf.csGRAY, alpha=True)
            image, mask = _unpremultiply(rgba)
        return image, mask


def _unpremultiply(pixmap: pymupdf.Pixmap) -> tuple[Image.Image, Image.Image]:
    """Recover straight color before thresholding and retain fractional coverage."""
    samples = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)
    alpha = samples[:, :, -1]
    colors = np.minimum(255, np.rint(samples[:, :, :-1].astype(np.float32) * 255 /
                                  np.maximum(alpha[:, :, None], 1))).astype(np.uint8)
    colors[alpha == 0] = 255
    return Image.fromarray(colors[:, :, 0] if pixmap.n == 2 else colors), Image.fromarray(alpha.copy())


def _mask_form(document: pymupdf.Document, xobject: int, mask: Image.Image) -> int:
    """Apply the original alpha coverage to the complete binary/crop composition."""
    with mask:
        image = Pdf.new_object(document, f"<< /Type /XObject /Subtype /Image /Width {mask.width} "
                        f"/Height {mask.height} /ColorSpace /DeviceGray /BitsPerComponent 8 >>", mask.tobytes())
    # update_stream owns compression, so the image dictionary needs no Filter here.
    group = Pdf.new_object(document,
        f"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] "
        f"/Group << /S /Transparency /CS /DeviceGray >> "
        f"/Resources << /XObject << /Alpha {image} 0 R >> >> >>", b"/Alpha Do")
    return Pdf.new_object(document,
        f"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] "
        f"/Group << /S /Transparency /I true /CS /DeviceRGB >> "
        f"/Resources << /XObject << /Image {xobject} 0 R >> "
        f"/ExtGState << /Mask << /SMask << /S /Luminosity /G {group} 0 R >> >> >> >> >>",
        b"q /Mask gs /Image Do Q")


@dataclass(frozen=True)
class _Color:
    """Resolved color-space definition plus original values, independent of names."""

    space: str = "/DeviceGray"
    values: tuple[str, ...] = ("0",)
    pattern: str | None = None

    def commands(self, document: pymupdf.Document, resources: int, stroke: bool) -> bytes:
        """Select this exact color in a private resource dictionary."""
        if self.space in _SPACES.values():
            op = next(key for key, value in _SPACES.items() if value == self.space)
            return f"{' '.join(self.values)} ".encode() + (op.upper() if stroke else op)
        identity = sha256(repr(self).encode()).hexdigest()[:16]
        alias = f"BC{identity}"
        document.xref_set_key(resources, f"ColorSpace/{alias}", self.space)
        values = " ".join(self.values)
        if self.pattern:
            pattern = f"BP{identity}"
            document.xref_set_key(resources, f"Pattern/{pattern}", self.pattern)
            values = f"{values} /{pattern}"
        return f"/{alias} {'CS' if stroke else 'cs'} {values} {'SCN' if stroke else 'scn'}".encode()

    def white(self, document: pymupdf.Document) -> bool:
        """Test exact device white; convert other solid color spaces with MuPDF."""
        values = tuple(float(value) for value in self.values)
        if self.space in ("/DeviceGray", "/DeviceRGB"):
            return all(value == 1 for value in values)
        if self.space == "/DeviceCMYK":
            return all(value == 0 for value in values)
        with pymupdf.open() as probe:
            resources = Pdf.new_object(document, "<< /ColorSpace <<>> /Pattern <<>> >>")
            command = self.commands(document, resources, False)
            copied = Pdf.graft_object(probe, document, resources)
            page = probe.new_page(width=2, height=2)
            probe.xref_set_key(page.xref, "Resources", f"{copied} 0 R")
            page.set_contents(Pdf.new_object(probe, data=command + b" 0 0 2 2 re f"))
            return page.get_pixmap().samples == bytes([255] * 12)


@dataclass
class _State:
    ctm: pymupdf.Matrix = field(default_factory=lambda: pymupdf.Matrix(1, 1))
    fill: _Color = field(default_factory=_Color)
    stroke: _Color = field(default_factory=_Color)
    lines: tuple[tuple[bytes, bytes], ...] = ()


@dataclass
class _Job:
    """One main-thread rendering and worker encoding, followed by main-thread graft."""

    target: int
    matrix: pymupdf.Matrix
    future: Future[regions._Page]
    image: Image.Image
    mask: Image.Image | None
    key: _ImageKey


class _Engine:
    """Own object replacement, bounded image workers and page-region bookkeeping.

    Args:
        document: Authenticated, writable in-memory source PDF; never saved in place.
        dpi: Base sampling resolution for each image's on-page dimensions.
        threshold: Fixed cutoff; unused in Sauvola mode.
        processing: Immutable image settings and the vector-color toggle.
        workers: Maximum simultaneous Pillow encoders. MuPDF stays on this thread.
        optimize_crops: Compare lossless predictors for palette and packed gray crops.

    close() must run even on cancellation to release workers and image buffers.
    """

    def __init__(self, document: pymupdf.Document, dpi: int, threshold: int,
                 processing: _Processing, workers: int, *, optimize_crops: bool = True) -> None:
        self.document, self.dpi, self.threshold, self.processing = document, dpi, threshold, processing
        self.workers = workers
        self.optimize_crops = optimize_crops
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="pdf-encode")
        self.pending: deque[_Job] = deque()
        self.cache: dict[_ImageKey, tuple[int, tuple[regions._Region, ...] | None]] = {}
        self.colors: dict[_Color, bool] = {}
        self.notices: set[str] = set()
        self.boxes: list[regions._Region] = []
        self.page_rect = pymupdf.Rect()
        self.overrides: tuple[regions._Region, ...] | None = None
        self.images = 0

    def close(self) -> None:
        """Wait for encoders and close even cancelled or failed jobs' images."""
        self.executor.shutdown(wait=True, cancel_futures=True)
        while self.pending:
            job = self.pending.popleft()
            job.image.close()
            if job.mask is not None:
                job.mask.close()

    def _mapped(self, boxes: tuple[regions._Region, ...], matrix: pymupdf.Matrix,
                inverse: bool = False) -> tuple[regions._Region, ...]:
        """Map top-left image rectangles to displayed page coordinates or back."""
        transform = pymupdf.Matrix(1, 0, 0, -1, 0, 1) * matrix
        normalized = transform * pymupdf.Matrix(1 / self.page_rect.width, 1 / self.page_rect.height)
        if inverse:
            normalized = ~normalized
        mapped: list[regions._Region] = []
        for box in boxes:
            rect = (pymupdf.Rect(box.rect) * normalized) & pymupdf.Rect(0, 0, 1, 1)
            if not rect.is_empty:
                mapped.append(replace(box, rect=(rect.x0, rect.y0, rect.x1, rect.y1)))
        return tuple(mapped)

    def _finish(self) -> None:
        """Publish one completed worker in submission order, keeping memory bounded."""
        job = self.pending.popleft()
        try:
            encoded = job.future.result()
            # The target is a freshly allocated placeholder, never a source xref.
            oc = self.document.xref_get_key(job.target, "OC")[1]
            if job.mask is None:
                _install_image(self.document, job.target, encoded)
            else:
                image = Pdf.new_object(self.document)
                _install_image(self.document, image, encoded)
                self.document.xref_copy(_mask_form(self.document, image, job.mask), job.target)
            if oc != "null":
                self.document.xref_set_key(job.target, "OC", oc)
            boxes = encoded.regions
            self.cache[job.key] = job.target, boxes
            self.boxes.extend(self._mapped(boxes, job.matrix))
        finally:
            job.image.close()
            if job.mask is not None:
                job.mask.close()

    def _image(self, xref: int, matrix: pymupdf.Matrix) -> int:
        """Render/queue an ordinary image; leave already binary stencil masks alone."""
        document = self.document
        if document.xref_get_key(xref, "ImageMask")[1] == "true":
            return xref
        width, height = math.hypot(matrix.a, matrix.b), math.hypot(matrix.c, matrix.d)
        if min(width, height) < .001 or not math.isfinite(width + height):
            return xref
        overrides = None if self.overrides is None else self._mapped(self.overrides, matrix, inverse=True)
        key = (xref, round(width, 8), round(height, 8), overrides)
        self.images += 1
        if key in self.cache:
            target, boxes = self.cache[key]
            while boxes is None:
                self._finish()
                target, boxes = self.cache[key]
            self.boxes.extend(self._mapped(boxes, matrix))
            return target
        if len(self.pending) >= self.workers:
            self._finish()
        target = Pdf.new_object(document)
        oc = document.xref_get_key(xref, "OC")[1]
        if oc != "null":
            document.xref_set_key(target, "OC", oc)
        dpi = self.dpi
        sampling: int | tuple[float, float] = dpi
        if self.processing.dpi_policy.value == "cap":
            pixels_x = int(document.xref_get_key(xref, "Width")[1])
            pixels_y = int(document.xref_get_key(xref, "Height")[1])
            sampling = min(dpi, pixels_x * 72 / width), min(dpi, pixels_y * 72 / height)
            dpi = max(1, math.floor(min(sampling) + 1e-6))
        image, mask = _render_image(document, xref, width, height, sampling, self.processing.regions.active)
        try:
            future = self.executor.submit(raster._encode_page, image, dpi, self.threshold,
                                          self.processing, overrides, optimize_crops=self.optimize_crops)
        except BaseException:
            image.close()
            if mask is not None:
                mask.close()
            raise
        self.cache[key] = target, None
        self.pending.append(_Job(target, matrix, future, image, mask, key))
        return target

    def _inline(self, inline: dict[str, object], resources: int) -> int:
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
            converted[NameObject(aliases.get(str(key), str(key)))] = (
                NameObject(values[str(value)]) if isinstance(value, NameObject) and str(value) in values else value)
        converted[NameObject("/Type")] = NameObject("/XObject")
        converted[NameObject("/Subtype")] = NameObject("/Image")
        xref = Pdf.new_object(self.document)
        self.document.update_stream(xref, cast(bytes, inline["data"]), compress=False)
        # Retain original Filter/DecodeParms rather than decoding twice.
        self.document.update_object(xref, serialize(converted))
        space = str(converted.get("/ColorSpace", ""))
        if space.startswith("/") and space not in _SPACES.values():
            definition = _entry(self.document, resources, "ColorSpace", space[1:])
            if definition != "null":
                self.document.xref_set_key(xref, "ColorSpace", definition)
        return xref

    def _color(self, state: _State, operands: _Operands, op: bytes, resources: int) -> None:
        """Track source colors without changing the original color operators."""
        color = state.stroke if op.isupper() else state.fill
        lower = op.lower()
        if lower in _SPACES:
            color = _Color(_SPACES[lower], tuple(serialize(value) for value in operands))
        elif lower == b"cs":
            name = str(operands[0])
            space = name if name in (*_SPACES.values(), "/Pattern") else _entry(
                self.document, resources, "ColorSpace", name[1:])
            color = _Color(space, ("0", "0", "0", "1") if space == "/DeviceCMYK" else
                           ("0", "0", "0") if space == "/DeviceRGB" else ("0",))
        else:
            pattern = None
            if operands and isinstance(operands[-1], NameObject):
                pattern = _entry(self.document, resources, "Pattern", str(operands[-1])[1:])
                operands = operands[:-1]
            color = replace(color, values=tuple(serialize(value) for value in operands), pattern=pattern)
        if op.isupper():
            state.stroke = color
        else:
            state.fill = color

    def _tile_color(self, color: _Color, state: _State, resources: int,
                    ancestors: tuple[int, ...]) -> _Color | None:
        """Rewrite tiling-pattern artwork recursively, retaining text in the tile."""
        if color.pattern is None:
            return None
        document = self.document
        target = int(color.pattern.split()[0]) if color.pattern.endswith(" R") else Pdf.new_object(document, color.pattern)
        if document.xref_get_key(target, "PatternType")[1] != "1":
            return None
        if target in ancestors:
            raise ValueError("Cyclic PDF pattern reference.")
        initial = replace(state)
        kind, matrix = document.xref_get_key(target, "Matrix")
        if kind != "null":
            initial.ctm = pymupdf.Matrix(*(float(value) for value in matrix.strip("[]").split())) * state.ctm
        own = Pdf.new_object(document, Pdf.read_dictionary(document, target, "Resources"))
        data = document.xref_stream(target)
        if data is None:
            raise ValueError("PDF tiling pattern has no content stream.")
        if document.xref_get_key(target, "PaintType")[1] == "2":
            # Turn an uncolored tile into a colored tile, recording its inherited
            # source color so text remains unchanged while paths can turn black.
            space = color.space
            if space.endswith(" R"):
                space = document.xref_object(int(space.split()[0]))
            definition = parse_operand(space)
            if not isinstance(definition, ArrayObject) or len(definition) < 2:
                raise ValueError("Uncolored pattern lacks its base color space.")
            base = _Color(serialize(definition[1]), color.values)
            initial.fill = initial.stroke = base
            for category in ("ColorSpace", "Pattern"):
                document.xref_set_key(own, category, Pdf.read_dictionary(document, own, category))
            data = base.commands(document, own, False) + b"\n" + base.commands(document, own, True) + b"\n" + data
        rewritten, new_resources, _ = self.rewrite(data, document.xref_object(own), initial, (*ancestors, target))
        clone = Pdf.new_object(document, document.xref_object(target), rewritten)
        document.xref_set_key(clone, "Resources", f"{new_resources} 0 R")
        document.xref_set_key(clone, "PaintType", "1")
        return _Color("/Pattern", (), f"{clone} 0 R")

    def _paint(self, state: _State, op: bytes, resources: int, patterns: dict[bool, _Color]) -> bytes:
        """Change path colors only; restore source colors before subsequent text.

        No q/Q is inserted around painting: that would undo a pending W/W* clip.
        """
        before, after = [], []
        for stroke, used, color in ((True, op in _STROKE, state.stroke), (False, op in _FILL, state.fill)):
            if not used:
                continue
            if stroke in patterns:
                before.append(patterns[stroke].commands(self.document, resources, stroke))
                after.append(color.commands(self.document, resources, stroke))
                continue
            if not self.processing.vectors:
                continue
            if color not in self.colors:
                self.colors[color] = color.white(self.document)
            before.append(f"{int(self.colors[color])} {'G' if stroke else 'g'}".encode())
            after.append(color.commands(self.document, resources, stroke))
        return b"\n".join([*before, op, *after])

    def _complex_paint(self, state: _State, resources: int, paint: bytes,
                       path: list[tuple[_Operands, bytes, pymupdf.Matrix]]) -> int:
        """Rasterize only a gradient/pattern paint, retaining the surrounding page.

        Flat paths stay vectors. Complex paint uses the requested base DPI and a
        separate alpha mask; native page text and existing clipping are untouched.
        """
        document = self.document
        commands: list[bytes] = [state.fill.commands(document, resources, False),
                                 state.stroke.commands(document, resources, True)]
        commands.extend(value for _, value in state.lines)
        for operands, op, matrix in path:
            values = _numeric_operands(operands)
            relative = matrix * ~state.ctm
            if op == b"re":
                x, y, width, height = values
                points = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
                for index, point in enumerate(points):
                    transformed = pymupdf.Point(point) * relative
                    commands.append(f"{transformed.x:.12g} {transformed.y:.12g} {'m' if index == 0 else 'l'}".encode())
                commands.append(b"h")
            else:
                transformed_values: list[str] = []
                for index in range(0, len(values), 2):
                    point = pymupdf.Point(values[index:index + 2]) * relative
                    transformed_values.extend((f"{point.x:.12g}", f"{point.y:.12g}"))
                commands.append(" ".join(transformed_values).encode() + b" " + op)
        commands.append(paint)
        width, height = self.page_rect.width, self.page_rect.height
        matrix = state.ctm * pymupdf.Matrix(1, 0, 0, -1, 0, height)
        with pymupdf.open() as isolated:
            # Exclude fonts/XObjects: rendering an individual paint never needs page text.
            limited = Pdf.new_object(document, "<<>>")
            for category in ("ColorSpace", "Pattern", "Shading"):
                document.xref_set_key(limited, category, Pdf.read_dictionary(document, resources, category))
            copied = Pdf.graft_object(isolated, document, limited)
            page = isolated.new_page(width=width, height=height)
            isolated.xref_set_key(page.xref, "Resources", f"{copied} 0 R")
            prefix = f"{' '.join(f'{value:.12g}' for value in matrix)} cm\n".encode()
            page.set_contents(Pdf.new_object(isolated, data=prefix + b"\n".join(commands)))
            color, mask = _unpremultiply(page.get_pixmap(dpi=self.dpi, alpha=True))
            # Compare all RGB components: near-white and colored paint must be black.
            with color:
                white = np.all(np.asarray(color) == 255, axis=2).astype(np.uint8) * 255
            image = Image.fromarray(white)
            try:
                binary = _Processing(binary_codec=self.processing.binary_codec, flate_level=self.processing.flate_level)
                encoded = raster._encode_page(image, self.dpi, 255, binary)
                xref = Pdf.new_object(document)
                encoded.base.install(document, xref)
                return _mask_form(document, xref, mask)
            finally:
                mask.close()

    def rewrite(self, data: bytes, resources: str, initial: _State,
                ancestors: tuple[int, ...] = ()) -> tuple[bytes, int, bool]:
        """Copy changed image/form resources for one invocation, preserving paint order."""
        if len(ancestors) > _MAX_DEPTH:
            raise ValueError("PDF form nesting exceeds the supported depth.")
        document = self.document
        resource = Pdf.new_object(document, resources)
        originals = resource_entries(document, resource, "XObject")
        for category in ("ColorSpace", "Pattern"):
            document.xref_set_key(resource, category, Pdf.read_dictionary(document, resource, category))
        state, stack = replace(initial), []
        stream = parse_content(data)
        output: list[_Operation] = []
        changed = rewrite_content = False
        used: dict[NameObject, str] = {}

        def bind_new(xref: int) -> NameObject:
            """Allocate a name without shadowing an original used later in the stream."""
            name = NameObject(f"/Binary{xref}")
            while name in originals:
                name = NameObject(name + "_")
            used[name] = f"{xref} 0 R"
            return name

        path: list[tuple[_Operands, bytes, pymupdf.Matrix]] = []
        for raw_operands, op in stream.operations:
            operands: _Operands = cast(_Operands, raw_operands)
            if op == b"q":
                stack.append(replace(state))
            elif op == b"Q":
                if not stack:
                    raise ValueError("Unbalanced PDF graphics-state stack.")
                state = stack.pop()
            elif op == b"cm":
                state.ctm = pymupdf.Matrix(*_numeric_operands(operands)) * state.ctm
            elif op in (b"w", b"J", b"j", b"M", b"d", b"i"):
                command = " ".join(serialize(value) for value in operands).encode() + b" " + op
                state.lines = tuple(item for item in state.lines if item[0] != op) + ((op, command),)
            elif op.lower() in (*_SPACES, b"cs", b"sc", b"scn"):
                self._color(state, operands, op, resource)
            elif op in (b"Do", b"INLINE IMAGE"):
                reference = None
                if op == b"INLINE IMAGE":
                    target = self._inline(cast(dict[str, object], raw_operands), resource)
                    name = None
                else:
                    name = operands[0]
                    if not isinstance(name, NameObject):
                        raise ValueError("Expected a PDF XObject name.")
                    reference = originals.get(name)
                    if not isinstance(reference, IndirectObject):
                        raise ValueError(f"Missing XObject resource: {name}")
                    target = reference.idnum
                replacement = target
                subtype = document.xref_get_key(target, "Subtype")[1]
                if subtype == "/Image":
                    replacement = self._image(target, state.ctm)
                elif subtype == "/Form":
                    if target in ancestors:
                        raise ValueError("Cyclic PDF form reference.")
                    form_state = replace(state)
                    kind, matrix = document.xref_get_key(target, "Matrix")
                    if kind != "null":
                        form_state.ctm = pymupdf.Matrix(*(float(value) for value in matrix.strip("[]").split())) * state.ctm
                    own = Pdf.read_dictionary(document, target, "Resources") if document.xref_get_key(target, "Resources")[0] != "null" else resources
                    form_data = document.xref_stream(target)
                    if form_data is None:
                        raise ValueError("PDF Form XObject has no content stream.")
                    rewritten, own_resource, form_changed = self.rewrite(
                        form_data, own, form_state, (*ancestors, target))
                    if form_changed:
                        replacement = Pdf.new_object(document, document.xref_object(target), rewritten)
                        document.xref_set_key(replacement, "Resources", f"{own_resource} 0 R")
                # Rebind the original Do name so OCR text and deskew matrices remain
                # byte-for-byte intact. A second sampling size needs its own name.
                if replacement != target:
                    changed = True
                generation = reference.generation if reference is not None and replacement == target else 0
                value = f"{replacement} {generation} R"
                if name is None or used.setdefault(name, value) != value:
                    operands = [bind_new(replacement)]
                    op = b"Do"
                    changed = rewrite_content = True
            elif ((op in _PAINT and (self.processing.vectors or state.fill.pattern or state.stroke.pattern))
                  or (self.processing.vectors and op == b"sh")):
                patterns: dict[bool, _Color] = {}
                for stroke, used_color, color in ((True, op in _STROKE, state.stroke),
                                                  (False, op in _FILL, state.fill)):
                    if used_color and color.pattern:
                        converted = self._tile_color(color, state, resource, ancestors)
                        if converted is not None:
                            patterns[stroke] = converted
                complex_paint = self.processing.vectors and (op == b"sh" or (
                    op in _FILL and state.fill.pattern is not None and False not in patterns) or (
                    op in _STROKE and state.stroke.pattern is not None and True not in patterns))
                if complex_paint:
                    paint = " ".join(serialize(value) for value in operands).encode() + b" " + op
                    replacement = self._complex_paint(state, resource, paint, path if op != b"sh" else [])
                    name = bind_new(replacement)
                    placement = pymupdf.Matrix(self.page_rect.width, 0, 0, -self.page_rect.height,
                                               0, self.page_rect.height) * ~state.ctm
                    command = (b"n " if op in _PAINT else b"") + (
                        f"q {' '.join(f'{value:.12g}' for value in placement)} cm {name} Do Q".encode())
                    output.extend(cast(list[_Operation], parse_content(command).operations))
                    self.notices.add("Complex vector fills encoded separately as 1-bit images with alpha masks.")
                else:
                    output.extend(cast(list[_Operation], parse_content(self._paint(state, op, resource, patterns)).operations))
                if op in _PAINT:
                    path.clear()
                changed = rewrite_content = True
                continue
            if op in _PATH:
                path.append((operands, op, state.ctm))
            elif op in (*_PAINT, b"n"):
                path.clear()
            output.append((operands, op))
        if not changed:
            return data, resource, False
        # Discard unused original image/form references so compression can collect them.
        xobjects = " ".join(f"{serialize(name)} {value}" for name, value in used.items())
        document.xref_set_key(resource, "XObject", f"<< {xobjects} >>")
        if rewrite_content:
            stream.operations = output
            data = stream.get_data()
        return data, resource, True

    def page(self, index: int, overrides: tuple[regions._Region, ...] | None = None) -> tuple[regions._Region, ...]:
        """Process one page in place, retaining its dictionary, geometry and features."""
        page = self.document[index]
        self.page_rect, self.overrides, self.boxes = page.rect, overrides, []
        initial = _State(ctm=pymupdf.Matrix(page.transformation_matrix) * pymupdf.Matrix(page.rotation_matrix))
        original = page.read_contents()
        data, resource, changed = self.rewrite(original, Pdf.page_resources(page), initial)
        while self.pending:
            self._finish()
        if changed:
            self.document.xref_set_key(page.xref, "Resources", f"{resource} 0 R")
            if data != original:
                page.set_contents(Pdf.new_object(self.document, data=data))
        return tuple(self.boxes)
