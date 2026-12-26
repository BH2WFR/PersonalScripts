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
from . import jbig2, regions, shaded
from .settings import *
from .settings import _Processing, _BinarizeMode

_MAX_ENLARGED_CROP_PIXELS = 8_000_000
_RULE_PAPER_GRAY = 205
_RULE_MIN_COVERAGE = .85
_RULE_MAX_DEVIATION = 20
_RULE_MIN_CONTRAST = 40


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


def _restore_solid_rules(source: Image.Image, binary: Image.Image, window: int, scale: int) -> None:
    """Keep thick printed rules solid when a Sauvola window sees only ink.

    Find uniform interiors at the sampled resolution. Erosion separates thin
    connectors. Recover the ink at output resolution so edges and true gaps
    follow the scan even after enlargement.
    """
    min_width = max(7, window // 2)
    if min(source.size) < min_width:
        return
    pixels = np.asarray(source)
    mask = cv2.blur(pixels, (5, 5))
    # Segment at the paper boundary. Applying the ink cutoff to individual
    # pixels fragments faded bars before their mean tone can be measured.
    cv2.threshold(mask, _RULE_PAPER_GRAY, 255, cv2.THRESH_BINARY_INV, dst=mask)
    inset = min(3, min_width // 4)
    cv2.erode(mask, np.ones((2 * inset + 1,) * 2, np.uint8), dst=mask)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        short, long = sorted((width, height))
        if short + 2 * inset < min_width or long < 2 * short:
            continue
        core = mask[y:y + height, x:x + width]
        if cv2.countNonZero(core) < _RULE_MIN_COVERAGE * core.size:
            continue
        # Require paper along both long edges. A patch of continuous gray
        # inside an illustration or a shaded background is not a printed rule.
        page, row, col = (pixels, y, x) if width >= height else (pixels.T, x, y)
        before, after = row - inset - 2, row + short + inset + 1
        if before < 0 or after >= len(page):
            continue
        paper = min(page[before, col:col + long].mean(), page[after, col:col + long].mean())
        if paper < _RULE_PAPER_GRAY:
            continue
        patch = pixels[y:y + height, x:x + width]
        smooth = cv2.blur(patch, (5, 5))
        mean, deviation = cv2.meanStdDev(smooth, mask=core)
        tone = mean.item()
        if paper - tone < _RULE_MIN_CONTRAST or deviation.item() > _RULE_MAX_DEVIATION:
            continue
        # Check the entire strip for lettering. Erosion excludes reversed
        # strokes from the core, but an isolated paper gap is still valid.
        peaks = smooth.max(axis=0 if width >= height else 1)
        if (smooth.min() < tone - _RULE_MIN_CONTRAST
                or np.count_nonzero(peaks > tone + _RULE_MIN_CONTRAST) > short):
            continue
        # Include the eroded margin, but only restore pixels closer to the
        # measured ink than to paper. No dilation crosses real breaks.
        left, top = max(0, x - inset), max(0, y - inset)
        strip = pixels[top:y + height + inset, left:x + width + inset]
        if scale > 1:
            strip = cv2.resize(strip, (strip.shape[1] * scale, strip.shape[0] * scale),
                               interpolation=cv2.INTER_LINEAR)
        with Image.fromarray(strip < (tone + paper) / 2) as ink:
            binary.paste(0, (left * scale, top * scale), ink)


def _smooth_texture(gray: Image.Image, threshold: int) -> Image.Image:
    """Smooth dense midtone screens, excluding paper, ink and narrow stroke bands."""
    pixels = np.asarray(gray)
    ink = (pixels < threshold).astype(np.uint8)
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    edges = cv2.morphologyEx(ink, cv2.MORPH_GRADIENT, cross)
    # Broad concentrations of black/white transitions, not individual edges.
    window = (19, 19)
    dense = cv2.boxFilter(edges, cv2.CV_32F, window) > .43
    mask = cv2.morphologyEx(dense.astype(np.uint8), cv2.MORPH_OPEN, np.ones((15, 15), np.uint8))
    if not mask.any():
        return gray.copy()
    mask[cv2.boxFilter((pixels < 85).astype(np.uint8), cv2.CV_32F, window) > .04] = 0
    mask[cv2.boxFilter((pixels > 221).astype(np.uint8), cv2.CV_32F, window) > .08] = 0
    return Image.fromarray(np.where(mask, cv2.GaussianBlur(pixels, (5, 5), .9), pixels))


def _threshold_image(gray: Image.Image, threshold: int, processing: _Processing) -> Image.Image:
    """Vote in the output grid. Resolve 50% coverage at the native sample size."""
    with ExitStack() as stack:
        if processing.smooth_texture and processing.mode is _BinarizeMode.FIXED:
            gray = stack.enter_context(_smooth_texture(gray, threshold))
        scale = processing.supersampling
        if scale == 1:
            return _threshold_at_scale(gray, threshold, processing)
        width, height = gray.size
        coverage = np.empty((height, width), dtype=np.uint8)
        with _threshold_at_scale(gray, threshold, processing) as enlarged:
            # Convert aligned strips instead of expanding the entire bit plane to 8 bits.
            rows = max(1, 4_000_000 // (width * scale * scale))
            for y in range(0, height, rows):
                end = min(height, y + rows)
                box = (0, y * scale, enlarged.width, end * scale)
                with enlarged.crop(box) as band, band.convert("L") as samples:
                    cv2.resize(np.asarray(samples), (width, end - y), dst=coverage[y:end],
                               interpolation=cv2.INTER_AREA)
        # At the supported even factors (2 and 4), half white rounds to 128.
        white = coverage >= 128
        if scale % 2 == 0:
            ties = coverage == 128
            if ties.any():
                direct = replace(processing, supersampling=1)
                with _threshold_at_scale(gray, threshold, direct) as original:
                    np.copyto(white, np.asarray(original), where=ties)
        return Image.fromarray(white)


def _threshold_at_scale(gray: Image.Image, threshold: int, processing: _Processing) -> Image.Image:
    """Threshold an internal Lanczos grid with scaled sharpening and Sauvola windows."""
    with ExitStack() as images:
        working = gray
        if processing.levels:
            span = processing.white_point - processing.black_point
            levels_lut = [round(max(0, min(GRAY_LEVELS - 1,
                (value - processing.black_point) * (GRAY_LEVELS - 1) / span)))
                for value in range(GRAY_LEVELS)]
            working = images.enter_context(working.point(levels_lut))
        sampled = working
        scale = processing.supersampling
        if scale > 1:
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
            binary = _sauvola(working, window, processing.k)
            _restore_solid_rules(sampled, binary, processing.window, scale)
            return binary
        threshold_lut = [0 if value < threshold else 255 for value in range(GRAY_LEVELS)]
        return working.point(threshold_lut, mode="1")


def _output(layer: regions._Layer) -> str:
    """Report the filter selected by the encoder, including automatic compression."""
    codec = {"/JBIG2Decode": "JBIG2", "/FlateDecode": "Flate", "/DCTDecode": "JPEG", "/CCITTFaxDecode": "CCITT Group 4",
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


def _reduce_bitonal(samples: NDArray[np.uint8], size: tuple[int, int], coverage: int) -> Image.Image:
    """Reduce black/white samples by area and pack the result without dithering.

    The source is a borrowed MuPDF buffer. Return an independent image before
    the owning pixmap is released. A half-covered pixel counts as ink at 50%.
    """
    if samples.shape == (size[1], size[0]):
        return Image.fromarray(samples > 127)
    white = cv2.resize(samples, size, interpolation=cv2.INTER_AREA)
    limit = (255 * (100 - coverage) + 50) // 100
    return Image.fromarray(white > limit)


def _background(binary: Image.Image, processing: _Processing,
                optimize: bool) -> tuple[regions._Layer, jbig2.Candidate | None]:
    """Share the same lossless encoder selection across both processing modes."""
    encode = partial(encode_bitonal, codec=processing.binary_codec, flate_level=processing.flate_level)
    base = regions._Layer.binary(binary, (0, 0, *binary.size), encode)
    candidate = None
    if optimize and processing.try_jbig2 and processing.binary_codec is BitonalCodec.SMALLEST:
        candidate = jbig2.encode(binary, base.stream)
    return base, candidate


def _encode_page(
    rendered: Image.Image, dpi: int, threshold: int, processing: _Processing = DEFAULT_PROCESSING,
    overrides: tuple[regions._Region, ...] | None = None, *, optimize_crops: bool = True,
) -> regions._Page:
    """Threshold a rendered image and encode its layers independently.

    Takes ownership of rendered and closes it even on failure. No PyMuPDF
    objects enter worker threads.
    """
    settings = processing.regions
    with rendered, ExitStack() as images:
        if processing.bitonal_only:
            base, candidate = _background(rendered, processing, optimize_crops)
            return regions._Page(base, dpi, (), (), candidate=candidate)
        encode_binary = partial(encode_bitonal, codec=processing.binary_codec, flate_level=processing.flate_level)
        boxes = overrides if overrides is not None else regions._resolve(rendered, settings)
        output_size = rendered.size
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
                    with _enhance_crop(crop, region, 2) as prepared:
                        layer = regions._encode_crop(prepared, target, region, encode_binary,
                                                     optimize=optimize_crops)
                layers.append(layer)
                results.append(layer)
        if settings.denoise:
            binary = images.enter_context(regions._denoise(binary, dpi, settings))
        for layer in layers:
            binary.paste(1, layer.box)
        base, candidate = _background(binary, processing, optimize_crops)
        boxes = tuple(replace(region, output=_output(layer or base)) for region, layer in zip(boxes, results, strict=True))
        annotation = regions._annotation(rendered, boxes) if settings.preview_dir else None
        base_regions = tuple(i for i, layer in enumerate(results) if layer is None) if candidate else ()
        return regions._Page(base, dpi, tuple(layers), boxes, annotation, candidate, base_regions)
