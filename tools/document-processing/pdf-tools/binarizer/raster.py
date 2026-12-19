"""Threshold and encode image layers without mutating PDF objects."""

from contextlib import ExitStack
from dataclasses import replace
from functools import partial
import math

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from ..common.image_stream import encode_bitonal
from . import regions, shaded
from .settings import *
from .settings import _Processing, _BinarizeMode

_MAX_ENLARGED_CROP_PIXELS = 8_000_000


def _lettering(crop: Image.Image) -> Image.Image:
    """Preserve light strokes inside dark badges as well as dark ink on paper."""
    rgb = np.asarray(crop.convert("RGB"))
    gray = np.asarray(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), dtype=np.uint8)
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    # JPEG color can bleed across a small counter. Luminance retains finer
    # detail, so only darken bright, strongly colored ink on light paper.
    local = np.asarray(cv2.GaussianBlur(gray, (0, 0), 1.5), dtype=np.int16)
    detail = gray - local
    values = gray + detail
    bright_ink = (chroma > 65) & (local >= 190) & (detail <= 0)
    values[bright_ink] -= chroma[bright_ink] // 2
    # Boost pale strokes and suppress compression noise in the surrounding fill.
    dark_fill = (local < 155) & (chroma > 35)
    values[dark_fill & (detail > 14)] += 40
    values[dark_fill & (detail <= 14) & (gray < 135)] = 0
    return Image.fromarray(values.clip(0, 255).astype(np.uint8))


def _enhance_crop(crop: Image.Image, region: regions._Region, scale: int) -> Image.Image:
    """Enlarge soft scans and sharpen at the source stroke scale before reducing colors."""
    if region.enlarge and scale > 1:
        scale = min(scale, max(1, math.isqrt(_MAX_ENLARGED_CROP_PIXELS // (crop.width * crop.height))))
    else:
        scale = 1
    if scale > 1:
        crop = crop.resize((crop.width * scale, crop.height * scale), Image.Resampling.LANCZOS)
    if region.sharpen:
        return crop.filter(ImageFilter.UnsharpMask(radius=.85 * scale, percent=region.sharpen, threshold=5))
    return crop


def _window_mean(values: NDArray[np.float64], window: int) -> NDArray[np.float64]:
    """Return valid square-window means using a strip-local integral image."""
    integral = np.pad(values, ((1, 0), (1, 0)), mode="constant")
    np.cumsum(integral, axis=0, out=integral)
    np.cumsum(integral, axis=1, out=integral)
    return (integral[window:, window:] - integral[:-window, window:]
            - integral[window:, :-window] + integral[:-window, :-window]) / (window * window)


def _sauvola(gray: Image.Image, window: int, k: float) -> Image.Image:
    """Return a 1-bit Sauvola image, using reflected edges and bounded float strips.

    Input is an 8-bit grayscale image retained by the caller. R is fixed at 128.
    Strips include the entire neighborhood halo so boundaries introduce no seams.
    The caller owns the returned image. No images are written to disk.
    """
    values = np.asarray(gray, dtype=np.uint8)
    radius = window // 2
    padded = np.pad(values, ((radius, radius), (radius, radius)), mode="reflect")
    result = np.empty(values.shape, dtype=np.uint8)
    for start in range(0, gray.height, SAUVOLA_STRIP_ROWS):
        end = min(start + SAUVOLA_STRIP_ROWS, gray.height)
        strip = padded[start:end + window - 1].astype(np.float64)
        mean = _window_mean(strip, window)
        np.square(strip, out=strip)
        variance = np.maximum(_window_mean(strip, window) - mean * mean, 0)
        cutoff = mean * (1 + k * (np.sqrt(variance) / SAUVOLA_R - 1))
        result[start:end] = (values[start:end] > cutoff).astype(np.uint8) * 255
    with Image.fromarray(result) as binary_gray:
        return binary_gray.convert("1", dither=Image.Dither.NONE)


def _threshold_image(gray: Image.Image, threshold: int, processing: _Processing) -> Image.Image:
    """Return an owned 1-bit image after levels, upscaling and optional sharpening.

    Retains the caller's grayscale image and closes intermediates on success or
    failure. Output dimensions are multiplied by upscale. Window/radius settings
    use base rendered pixels; both scale automatically, with the window rounded
    up to odd. No dithering or temporary image files are used.
    """
    with ExitStack() as images:
        working = gray
        if processing.levels:
            span = processing.white_point - processing.black_point
            levels_lut = [round(max(0, min(GRAY_LEVELS - 1,
                (value - processing.black_point) * (GRAY_LEVELS - 1) / span)))
                for value in range(GRAY_LEVELS)]
            working = images.enter_context(working.point(levels_lut))
        scale = processing.upscale
        if scale != DEFAULT_UPSCALE:
            working = images.enter_context(working.resize(
                (working.width * scale, working.height * scale), Image.Resampling.LANCZOS,
            ))
        if processing.sharpen:
            working = images.enter_context(working.filter(ImageFilter.UnsharpMask(
                radius=processing.sharpen_radius * scale, percent=processing.sharpen_percent,
                threshold=SHARPEN_NOISE_THRESHOLD,
            )))
        if processing.mode is _BinarizeMode.SAUVOLA:
            window = processing.window * scale
            if window % 2 == 0:
                window += 1
            return _sauvola(working, window, processing.k)
        threshold_lut = [0 if value < threshold else 255 for value in range(GRAY_LEVELS)]
        return working.point(threshold_lut, mode="1")


def _output(layer: regions._Layer) -> str:
    """Report the filter selected by the encoder, including automatic compression."""
    codec = {"/FlateDecode": "Flate", "/DCTDecode": "JPEG", "/CCITTFaxDecode": "CCITT Group 4",
             "[/FlateDecode /CCITTFaxDecode]": "CCITT Group 4 + Flate"}.get(layer.stream.filters, layer.stream.filters)
    return f"{layer.bits}-bit · {codec}"


def _clean_shaded(crop: Image.Image, binary: Image.Image, target: regions._Box,
                  region: regions._Region) -> Image.Image:
    """Prepare a local one-bit replacement in text pixels, using the original tonal range."""
    assert region.shaded_mode is not None
    a, b, c, d = target
    with (crop.convert("L") as gray, gray.resize((c - a, d - b), Image.Resampling.LANCZOS) as resized,
          binary.crop(target) as original, original.convert("L") as fallback):
        values = shaded.clean(np.asarray(resized), np.asarray(fallback), binary.width / regions._ANALYSIS_WIDTH,
                              reverse=region.reversed, mode=region.shaded_mode, contrast=region.contrast,
                              stroke=region.stroke, rules=region.rules)
        return Image.fromarray(values).convert("1", dither=Image.Dither.NONE)


def _encode_page(
    rendered: Image.Image, dpi: int, threshold: int, processing: _Processing = DEFAULT_PROCESSING,
    overrides: tuple[regions._Region, ...] | None = None, *, optimize_crops: bool = True,
) -> regions._Page:
    """Threshold a rendered image and encode its layers independently.

    Takes ownership of rendered and closes it even on failure. No PyMuPDF
    objects enter worker threads.
    """
    settings = processing.regions
    encode_binary = partial(encode_bitonal, codec=processing.binary_codec, flate_level=processing.flate_level)
    with rendered, ExitStack() as images:
        boxes = overrides if overrides is not None else regions._resolve(rendered, settings)
        output_size = (rendered.width * processing.upscale, rendered.height * processing.upscale)
        gray = images.enter_context(rendered.convert("L"))
        for region in boxes:
            if region.color_text is regions._ColorTextMode.BINARY:
                box = regions._pixel_box(region.rect, rendered.size)
                with rendered.crop(box) as crop, _lettering(crop) as ink:
                    gray.paste(ink, box)
        binary = images.enter_context(_threshold_image(gray, threshold, processing))
        layers: list[regions._Layer] = []
        results: list[regions._Layer | None] = []
        for region in boxes:
            if region.color_text is regions._ColorTextMode.BINARY:
                results.append(None)
                continue
            target = regions._pixel_box(region.rect, output_size)
            with rendered.crop(regions._pixel_box(region.rect, rendered.size)) as crop:
                if region.shaded_mode and region.shaded_mode.binary:
                    with _clean_shaded(crop, binary, target, region) as cleaned:
                        # Inset text must paint above an enclosing illustration.
                        if not any(regions._intersection(layer.box, target) for layer in layers):
                            binary.paste(cleaned, target)
                            results.append(None)
                            continue
                        layer = regions._Layer.binary(cleaned, target, encode_binary)
                else:
                    with _enhance_crop(crop, region, processing.upscale) as prepared:
                        layer = regions._encode_crop(prepared, target, region, encode_binary,
                                                     optimize=optimize_crops)
                layers.append(layer)
                results.append(layer)
        if settings.denoise:
            binary = images.enter_context(regions._denoise(binary, dpi * processing.upscale, settings))
        for layer in layers:
            binary.paste(1, layer.box)
        base = regions._Layer.binary(binary, (0, 0, *output_size), encode_binary)
        boxes = tuple(replace(region, output=_output(layer or base)) for region, layer in zip(boxes, results, strict=True))
        annotation = regions._annotation(rendered, boxes) if settings.preview_dir else None
        return regions._Page(base, dpi * processing.upscale, tuple(layers), boxes, annotation)
