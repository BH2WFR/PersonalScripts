"""Resize PDF component samples without applying color transforms or /Decode."""

from dataclasses import dataclass

import numpy as np
from PIL import Image
from pymupdf import mupdf

from ..common.quantization import ordered_values, pack_rows


type Size = tuple[int, int]
_CHANNELS = {"DeviceGray": 1, "CalGray": 1, "DeviceRGB": 3, "CalRGB": 3, "Lab": 3,
             "DeviceCMYK": 4, "Indexed": 1, "Separation": 1}


@dataclass(frozen=True, slots=True)
class DepthOptions:
    """Optional per-component ceilings. Zero leaves the original depth intact."""

    gray: int = 0
    color: int = 0
    dither: bool = False

    def __post_init__(self) -> None:
        if any(type(value) is not int or value not in (0, 1, 2, 4, 8) for value in (self.gray, self.color)):
            raise ValueError("Choose Keep, 1, 2, 4 or 8 bits per component.")


class KeepImage(ValueError):
    """A specific reason why the original representation must be retained."""


@dataclass(frozen=True, slots=True)
class Layout:
    """The encoded sample grid, before palette lookup or color conversion."""

    size: Size
    bits: int
    channels: int
    nearest: bool
    spot: bool = False

    @classmethod
    def read(cls, obj: mupdf.PdfObj) -> "Layout":
        """Read direct or indirect color spaces, including multi-ink images."""
        get = mupdf.pdf_dict_gets
        size = (mupdf.pdf_to_int(get(obj, "Width")), mupdf.pdf_to_int(get(obj, "Height")))
        bits = mupdf.pdf_to_int(get(obj, "BitsPerComponent"))
        if mupdf.pdf_to_bool(get(obj, "ImageMask")):
            if bits not in (0, 1):
                raise KeepImage("Invalid stencil depth")
            return cls(size, 1, 1, False)
        space = get(obj, "ColorSpace")
        array = mupdf.pdf_is_array(space)
        name = mupdf.pdf_to_name(mupdf.pdf_array_get(space, 0) if array else space)
        if array and name == "ICCBased":
            channels = mupdf.pdf_to_int(get(mupdf.pdf_array_get(space, 1), "N"))
        elif array and name == "DeviceN":
            channels = mupdf.pdf_array_len(mupdf.pdf_array_get(space, 1))
        else:
            channels = _CHANNELS.get(name, 0)
        if not 1 <= channels <= 32:
            raise KeepImage("Unsupported color space")
        if bits not in (1, 2, 4, 8, 16) or name == "Indexed" and bits > 8:
            raise KeepImage("Unsupported sample depth")
        # Interpolating palette indices invents unrelated colors. Interpolating
        # color keys can turn transparent pixels opaque or vice versa.
        nearest = name == "Indexed" or mupdf.pdf_is_array(get(obj, "Mask"))
        return cls(size, bits, channels, nearest, name in ("Separation", "DeviceN"))

    def depth(self, options: DepthOptions) -> int:
        """Indexed samples and transparency keys depend on the exact code values."""
        ceiling = options.gray if self.channels == 1 and not self.spot else options.color
        return self.bits if self.nearest or not ceiling else min(self.bits, ceiling)

    def resize(self, raw: bytes, size: Size, bits: int, dither: bool) -> bytes:
        """Resample each native component and restore MSB-first row padding."""
        width, height = self.size
        count = width * self.channels
        if len(raw) != ((count * self.bits + 7) // 8) * height:
            raise KeepImage("Unexpected decoded image length")
        method = Image.Resampling.NEAREST if self.nearest else Image.Resampling.LANCZOS
        if self.bits == 1 and self.channels == 1:
            # Drop partial coverage only after filtering. Never dither text.
            image = Image.frombytes("1", self.size, raw)
            if self.nearest:
                return image.resize(size, method).tobytes()
            reduced = image.convert("L").resize(size, method)
            return reduced.convert("1", dither=Image.Dither.NONE).tobytes()
        if self.bits == 1:
            values = np.asarray(Image.frombytes("1", (count, height), raw).convert("L"))
        elif self.bits < 8:
            expanded = Image.frombytes("L", (count, height), raw, "raw", f"L;{self.bits}")
            values = np.asarray(expanded)
        else:
            values = np.frombuffer(raw, dtype=">u2" if self.bits == 16 else "u1")
        values = values.reshape(height, width, self.channels)
        if self.size != size:
            out = np.empty((size[1], size[0], self.channels), dtype=values.dtype)
            for index in range(self.channels):
                component = Image.fromarray(values[:, :, index])
                out[:, :, index] = np.asarray(component.resize(size, method))
            values = out
        if bits == 16 or bits == self.bits == 8:
            return values.tobytes()
        levels = (1 << bits) - 1
        maximum = 65535 if self.bits == 16 else 255
        if dither and bits < self.bits:
            # Use the same threshold at a given pixel in every component, so
            # neutral ramps stay neutral. Quantize in strips to bound memory.
            indices = np.empty(values.shape, dtype=np.uint8)
            thresholds = ordered_values((size[0], min(128, size[1])))[:, :, None]
            for y in range(0, size[1], 128):
                block = values[y:y + 128].astype(np.float32)
                block *= levels / maximum
                block += thresholds[:len(block)] + .5
                indices[y:y + len(block)] = block
        elif self.bits == 16:
            step = maximum // levels
            indices = ((values.astype(np.uint32) + step // 2) // step).astype(np.uint8)
        else:
            step = maximum // levels
            indices = (values.astype(np.uint16) + step // 2) // step
        if bits == 8:
            return indices.tobytes()
        return pack_rows(indices.reshape(size[1], -1).astype(np.uint8, copy=False), bits).tobytes()


def predict(raw: bytes, size: Size, bits: int, channels: int, predictor: int) -> bytes:
    """Encode packed rows with the source's TIFF or PNG predictor."""
    width, height = size
    rows = np.frombuffer(raw, dtype=np.uint8).reshape(height, -1)
    if predictor == 2:
        shifts = np.arange(bits - 1, -1, -1, dtype=np.uint8)
        if bits < 8:
            unpacked = np.unpackbits(rows, axis=1, count=width * channels * bits)
            groups = unpacked.reshape(height, width, channels, bits)
            values = np.sum(groups << shifts, axis=3, dtype=np.uint8)
        else:
            values = np.frombuffer(raw, dtype=">u2" if bits == 16 else "u1").reshape(height, width, channels)
        diff = values.copy()
        diff[:, 1:] -= values[:, :-1]
        if bits >= 8:
            return diff.tobytes()
        packed = ((diff[..., None] >> shifts) & 1).reshape(height, -1)
        return np.packbits(packed, axis=1).tobytes()
    if not 10 <= predictor <= 15:
        raise KeepImage("Unsupported predictor")
    # PNG Optimum allows any filter per row. Up works well for scanned pages.
    kind = 2 if predictor == 15 else predictor - 10
    result = np.empty((height, rows.shape[1] + 1), dtype=np.uint8)
    result[:, 0] = kind
    filtered = result[:, 1:]
    filtered[:] = rows
    step = (bits * channels + 7) // 8
    if kind == 1:
        filtered[:, step:] -= rows[:, :-step]
    elif kind == 2:
        filtered[1:] -= rows[:-1]
    elif kind in (3, 4):
        # Bound the working set for Average and Paeth to one row.
        left = np.zeros(rows.shape[1], dtype=np.int16)
        above = np.zeros_like(left)
        corner = np.zeros_like(left)
        for row, output in zip(rows, filtered, strict=True):
            left[step:] = row[:-step]
            if kind == 3:
                prediction = (left + above) // 2
            else:
                corner[step:] = above[:-step]
                pa, pb = np.abs(above - corner), np.abs(left - corner)
                pc = np.abs(left + above - 2 * corner)
                prediction = np.where((pa <= pb) & (pa <= pc), left, np.where(pb <= pc, above, corner))
            output[:] = row - prediction
            above[:] = row
    return result.tobytes()
