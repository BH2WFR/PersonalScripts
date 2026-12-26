"""Regression tests for independent scan layers, detection and general denoising.

Requires the ordinary pdf-binarizer dependencies. Run with:
conda run -n base python -m unittest discover -s test -p test_pdf_binarize_regions.py
Uses repository tmp/ for temporary PDFs; no source fixtures are modified.
"""

import contextlib
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import pymupdf

from test_pdf_binarize import ROOT, engine_settings, make_source, objects, raster, workflow

regions = engine_settings.regions


class ScanRegionsTests(unittest.TestCase):
    """Check actual PDF decoders and readable-text boundaries, not just sizes."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="scan-layers-", dir=ROOT / "tmp")
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.source = self.folder / "source.pdf"
        make_source(self.source)

    def config(self, pages: dict[str, object]) -> Path:
        """Write overrides bound to the test source; each test owns its folder."""
        path = self.folder / "regions.json"
        data = {"version": 1, "sha256": regions._identity(self.source), "page_count": 3, "pages": pages}
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_all_crop_modes_actual_pdf_depth_filter_and_white_hole(self) -> None:
        values = np.random.default_rng(4).integers(0, 256, (37, 53, 3), dtype=np.uint8)
        for mode in regions._Mode:
            for dither in regions._Dither:
                with self.subTest(mode=mode, dither=dither), Image.fromarray(values) as image:
                    settings = regions._Settings(enabled=True, mode=mode, dither=dither)
                    region = regions._Region((.1, .1, .9, .9), mode, dither)
                    encoded = raster._encode_page(image.copy(), 72, 180, engine_settings._Processing(regions=settings), (region,))
                    self.assertIsInstance(encoded, regions._Page)
                    self.assertEqual(len(encoded.layers), 1)
                    with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                        info = doc[0].get_images()
                        expected_bits = 1 if mode in (regions._Mode.TEXT, regions._Mode.TEXT_INVERT) else (
                            8 if mode in (regions._Mode.KEEP, regions._Mode.GRAY8, regions._Mode.COLOR8) else (2 if mode.value.endswith("2") else 4))
                        self.assertEqual(sorted(item[4] for item in info), sorted([1, expected_bits]))
                        base = next(item for item in info if item[2:5] == (*image.size, 1))
                        pix = pymupdf.Pixmap(doc, base[0])
                        binary = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
                        x0, y0, x1, y1 = regions._pixel_box(region.rect, image.size)
                        self.assertTrue((binary[y0:y1, x0:x1] == 255).all())
                        if expected_bits > 1:
                            crop = next(item for item in info if item[4] == expected_bits)
                            self.assertEqual(crop[8], "DCTDecode" if mode in (regions._Mode.KEEP, regions._Mode.GRAY8) else "FlateDecode")
                            crop_pix = pymupdf.Pixmap(doc, crop[0])
                            self.assertEqual((crop_pix.width, crop_pix.height), (x1 - x0, y1 - y0))
                            if mode in (regions._Mode.GRAY2, regions._Mode.GRAY4, regions._Mode.COLOR2, regions._Mode.COLOR4, regions._Mode.COLOR8):
                                samples = np.frombuffer(crop_pix.samples, dtype=np.uint8).reshape(-1, crop_pix.n)
                                self.assertLessEqual(len(np.unique(samples, axis=0)), 1 << expected_bits)
                        # Exercise rendered placement, not just xref metadata.
                        self.assertEqual(doc[0].get_pixmap().width, image.width)

    def test_gray8_color_conversion_and_full_gray_ramp_without_quantization(self) -> None:
        values = np.random.default_rng(9).integers(0, 256, (40, 256, 3), dtype=np.uint8)
        values[0] = np.arange(256, dtype=np.uint8)[:, None]
        with Image.fromarray(values) as image, image.convert("L") as expected:
            for codec in regions._Codec:
                for dither in regions._Dither:
                    with self.subTest(codec=codec, dither=dither):
                        region = regions._Region((0, 0, 1, 1), mode=regions._Mode.GRAY8, codec=codec, dither=dither)
                        encoded = raster._encode_page(image.copy(), 72, 180,
                            engine_settings._Processing(regions=regions._Settings(enabled=True)), (region,))
                        with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                            crop = next(item for item in doc[0].get_images() if item[4] == 8)
                            self.assertEqual(crop[5], "DeviceGray")
                            self.assertEqual(crop[8], "DCTDecode" if codec is regions._Codec.JPEG else "FlateDecode")
                            pix = pymupdf.Pixmap(doc, crop[0])
                            self.assertEqual(pix.n, 1)
                            if codec is regions._Codec.FLATE:
                                self.assertEqual(pix.samples, expected.tobytes())
                                self.assertEqual(len(set(pix.samples[:256])), 256)

    def test_uncertain_panels_use_independent_fallback_without_picture_settings(self) -> None:
        with Image.new("RGB", (60, 60), (180, 60, 30)) as image:
            panel = regions._Panel((.1, .1, .9, .9), reliable=False, reversed=False)
            for mode, bits in ((regions.shaded.Mode.GRAY2, 2), (regions.shaded.Mode.GRAY4, 4)):
                settings = regions._Settings(mode=regions._Mode.COLOR8, dither=regions._Dither.ORDERED,
                                             clean_background=True, shaded_fallback=mode, sharpen=200, enlarge=True)
                with self.subTest(mode=mode), patch.object(regions, "_text_panels", return_value=(panel,)):
                    encoded = raster._encode_page(image.copy(), 72, 180,
                        engine_settings._Processing(supersampling=2, regions=settings))
                    (box,) = encoded.regions
                    self.assertEqual(box.shaded_mode, mode)
                    self.assertEqual(box.outline, regions.UNCERTAIN_OUTLINE)
                    self.assertEqual(box.dither, regions._Dither.NONE)
                    self.assertEqual(box.output, f"{bits}-bit · Flate")
                    self.assertEqual(encoded.layers[0].width, 48)
                    with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                        crop = next(item for item in doc[0].get_images() if item[4] == bits)
                        self.assertEqual(crop[5], "DeviceGray")

    def test_gray8_region_json_roundtrips(self) -> None:
        config = self.config({"1": [{"rect": [0, 0, 1, 1], "mode": "gray8", "codec": "flate"}]})
        loaded = regions._read_config(config, self.source, 3, regions._Settings())
        exported = self.folder / "gray8.json"
        regions._write_config(exported, self.source, 3, loaded)
        self.assertEqual(regions._read_config(exported, self.source, 3, regions._Settings()), loaded)

    def test_color_text_has_its_own_palette_path_and_preserves_large_artwork(self) -> None:
        with Image.new("RGB", (1200, 1600), "white") as image:
            draw = ImageDraw.Draw(image)
            font = ImageFont.load_default(size=32)
            draw.text((70, 50), "Color heading 123", font=font, fill=(25, 100, 190))
            draw.text((70, 150), "Ordinary black text", font=font, fill="black")
            draw.rectangle((60, 250, 1140, 1560), fill=(140, 190, 80))
            draw.ellipse((200, 400, 900, 1200), fill=(200, 90, 150))
            for mode in (regions._ColorTextMode.FOLLOW, regions._ColorTextMode.COLOR4, regions._ColorTextMode.COLOR8):
                configuration = regions._Settings(enabled=True, mode=regions._Mode.GRAY4,
                    color_text_enabled=True, color_text_mode=mode, color_text_contrast=1.7, color_text_whiten=True)
                with self.subTest(mode=mode):
                    found = regions._detect(image, configuration)
                    heading = [box for box in found if box.rect[1] < .07]
                    self.assertTrue(heading)
                    self.assertTrue(all(box.white_point == 235 and box.codec is regions._Codec.FLATE for box in heading))
                    self.assertTrue(all(box.mode == (regions._Mode.GRAY4 if mode is regions._ColorTextMode.FOLLOW
                                                    else regions._Mode(mode.value)) for box in heading))
                    if mode is not regions._ColorTextMode.FOLLOW:
                        self.assertTrue(all(box.contrast == 1.7 and box.codec is regions._Codec.FLATE
                                            and box.dither is regions._Dither.NONE for box in heading))
                    self.assertFalse(any(box.rect[1] < .1 < box.rect[3] for box in found))
                    artwork = [box for box in found if box.rect[3] - box.rect[1] > .8]
                    self.assertEqual(len(artwork), 1)
                    self.assertEqual(artwork[0].mode, regions._Mode.GRAY4)
                    self.assertEqual(artwork[0].white_point, 255)

    def test_colored_heading_uses_the_sampled_one_bit_layer(self) -> None:
        with Image.new("RGB", (600, 180), "white") as image:
            ImageDraw.Draw(image).text((60, 45), "Color heading 123", font=ImageFont.load_default(size=22),
                                       fill=(165, 85, 20))
            settings = regions._Settings(enabled=True, color_text_enabled=True, mode=regions._Mode.COLOR4, enlarge=True, sharpen=110)
            encoded = raster._encode_page(image.copy(), 72, 180, engine_settings._Processing(
                supersampling=4, regions=settings, mode=engine_settings._BinarizeMode.SAUVOLA))
            self.assertTrue(encoded.regions)
            self.assertTrue(all(box.color_text is regions._ColorTextMode.BINARY
                                and box.outline == regions.TEXT_OUTLINE for box in encoded.regions))
            self.assertFalse(encoded.layers)
            with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                (info,) = doc[0].get_images()
                self.assertEqual(info[2:5], (600, 180, 1))
                pix = pymupdf.Pixmap(doc, info[0])
                self.assertEqual(set(pix.samples), {0, 255})

    def test_faint_reversed_lettering_survives_on_a_dark_badge(self) -> None:
        with Image.new("RGB", (80, 30), (142, 80, 20)) as image:
            ImageDraw.Draw(image).line((40, 6, 40, 24), fill=(181, 149, 105), width=2)
            with raster._lettering(image) as gray:
                self.assertLess(gray.getpixel((30, 14)), 80)
                self.assertGreater(gray.getpixel((40, 14)), 180)

    def test_ornament_split_leaves_body_characters_and_punctuation_together(self) -> None:
        strokes = np.zeros((50, 200), dtype=np.uint8)
        strokes[2:48, 3:52] = 1
        strokes[8:42, 60:198] = 1
        self.assertTrue(52 <= regions.chromatic._leading_symbol(strokes) < 60)
        self.assertEqual(regions.chromatic._leading_symbol(strokes[::2, ::2]), 0)

    def test_margin_rule_and_diagram_bounds(self) -> None:
        mask = np.zeros((1100, 125), dtype=np.uint8)
        mask[:40] = 1
        mask[:, 118:123] = 1
        self.assertEqual(regions.chromatic._trim_rule(mask), (118, 0, 123, 1100))
        gray = np.full((800, 1200), 255, dtype=np.uint8)
        for pos in range(100, 301, 50):
            cv2.line(gray, (100, pos), (300, pos), 90, 4)
            cv2.line(gray, (pos, 100), (pos, 300), 90, 4)
        cv2.rectangle(gray, (500, 100), (850, 450), 80, 15)
        ((x0, y0, x1, y1),) = regions._illustrations(gray, .8)
        self.assertTrue(x0 < 100 and y0 < 100 and 300 < x1 < 500 and y1 > 300)

    def test_image_enhancement_is_bounded_and_roundtrips_with_text_kind(self) -> None:
        photo = regions._Region((0, 0, 1, .5), enlarge=True, sharpen=110, codec=regions._Codec.FLATE)
        label = regions._Region((0, .5, 1, 1), color_text=regions._ColorTextMode.BINARY)
        self.assertEqual(photo.outline, regions.IMAGE_OUTLINE)
        output = self.folder / "enhanced.json"
        regions._write_config(output, self.source, 3, {0: (photo, label)})
        self.assertEqual(regions._read_config(output, self.source, 3, regions._Settings())[0], (photo, label))
        for invalid in ({"sharpen": 301}, {"sharpen": -1}, {"enlarge": 1}, {"sharpen": True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                regions._validate(regions._Settings(**invalid))
        with Image.new("RGB", (80, 60), (60, 60, 60)) as image:
            ImageDraw.Draw(image).rectangle((40, 0, 79, 30), fill=(190, 190, 190))
            with image.filter(ImageFilter.GaussianBlur(1)) as soft:
                with raster._enhance_crop(soft, photo, 1) as sharp:
                    self.assertGreater(np.asarray(sharp)[15, 41, 0], np.asarray(soft)[15, 41, 0])
                with patch.object(raster, "_MAX_ENLARGED_CROP_PIXELS", 80 * 60 * 4):
                    with raster._enhance_crop(soft, photo, 4) as limited:
                        self.assertEqual(limited.size, (160, 120))
                result = raster._encode_page(soft.copy(), 72, 180, engine_settings._Processing(supersampling=4),
                                             (photo, label))
                (layer,) = result.layers
                self.assertEqual((layer.width, layer.height), (160, 60))
                self.assertEqual(layer.box, (0, 0, 80, 30))

    def test_preview_skips_predictor_search_with_identical_decoded_pixels(self) -> None:
        samples = np.random.default_rng(2).integers(0, 256, (41, 67, 3), dtype=np.uint8)
        with Image.fromarray(samples) as image:
            for mode in (regions._Mode.GRAY2, regions._Mode.COLOR4, regions._Mode.COLOR8):
                with self.subTest(mode=mode), patch.object(regions, "_deflate", wraps=regions._deflate) as search:
                    boxes = (regions._Region((0, 0, 1, 1), mode=mode, enlarge=True, sharpen=110),)
                    settings = engine_settings._Processing(supersampling=3)
                    preview = raster._encode_page(image.copy(), 72, 180, settings, boxes, optimize_crops=False)
                    search.assert_not_called()
                    saved = raster._encode_page(image.copy(), 72, 180, settings, boxes)
                    search.assert_called_once()
                    with (pymupdf.open(stream=regions._assemble(preview), filetype="pdf") as first,
                          pymupdf.open(stream=regions._assemble(saved), filetype="pdf") as second):
                        self.assertEqual(first[0].get_pixmap().samples, second[0].get_pixmap().samples)

    def test_color_frames_do_not_protect_enclosed_body_and_pale_paper_is_ignored(self) -> None:
        with Image.new("RGB", (1200, 1600), (240, 248, 235)) as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((100, 100, 1100, 1500), outline=(45, 160, 180), width=8)
            draw.text((350, 500), "Body text", font=ImageFont.load_default(size=40), fill="black")
            found = regions._detect(image, regions._Settings(enabled=True))
            self.assertTrue(found)
            self.assertFalse(any(box.rect[0] < .5 < box.rect[2] and box.rect[1] < .5 < box.rect[3]
                                 for box in found))
            self.assertLess(sum((box.rect[2] - box.rect[0]) * (box.rect[3] - box.rect[1]) for box in found), .1)

    def test_color_text_override_and_validation(self) -> None:
        for bad in (float("nan"), .9, 4.1):
            with self.subTest(contrast=bad), self.assertRaises(ValueError):
                regions._validate(regions._Settings(color_text_contrast=bad))
        config = self.config({"1": [{"rect": [0, 0, 1, 1], "mode": "color8", "contrast": 1.2}]})
        loaded = regions._read_config(config, self.source, 3, regions._Settings(
            color_text_mode=regions._ColorTextMode.COLOR4, color_text_contrast=2))
        self.assertEqual(loaded[0][0].mode, regions._Mode.COLOR8)
        self.assertEqual(loaded[0][0].contrast, 1.2)

    def test_image_whitening_is_independent_of_colored_text_and_keeps_codec(self) -> None:
        with Image.new("RGB", (1200, 1600), "white") as image:
            draw = ImageDraw.Draw(image)
            draw.text((70, 50), "Color heading", font=ImageFont.load_default(size=32), fill=(25, 100, 190))
            draw.rectangle((60, 250, 1140, 1560), fill=(140, 190, 80))
            for text_whiten in (False, True):
                settings = regions._Settings(enabled=True, whiten=True, white_point=220,
                    color_text_enabled=True, color_text_mode=regions._ColorTextMode.FOLLOW,
                    color_text_whiten=text_whiten, color_text_white_point=240)
                found = regions._detect(image, settings)
                artwork = [region for region in found if region.rect[3] - region.rect[1] > .8]
                heading = [region for region in found if region.rect[1] < .07]
                self.assertTrue(artwork)
                self.assertTrue(heading)
                self.assertTrue(all(region.white_point == 220 and region.codec is regions._Codec.JPEG for region in artwork))
                self.assertTrue(all(region.white_point == (240 if text_whiten else 255) for region in heading))
        for value in (0, 256, True, 230.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                regions._validate(regions._Settings(white_point=value))

    def test_original_shaded_text_ignores_picture_whitening_and_jpeg(self) -> None:
        with Image.new("RGB", (60, 60), (240, 245, 238)) as image:
            ImageDraw.Draw(image).rectangle((20, 20, 40, 40), fill=(255, 220, 80))
            panel = regions._Panel((0, 0, 1, 1), reliable=False, reversed=False)
            settings = regions._Settings(clean_background=True, whiten=True, white_point=235,
                                         shaded_fallback=regions.shaded.Mode.KEEP)
            with patch.object(regions, "_text_panels", return_value=(panel,)):
                encoded = raster._encode_page(image.copy(), 72, 180, engine_settings._Processing(regions=settings))
                self.assertEqual(encoded.regions[0].white_point, 255)
                self.assertEqual(encoded.layers[0].stream.filters, "/FlateDecode")
                with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as document:
                    xref = next(item[0] for item in document[0].get_images() if item[4] == 8)
                    self.assertEqual(pymupdf.Pixmap(document, xref).samples, image.tobytes())

    def test_text_crop_whitening_survives_palette_and_pdf_decoding(self) -> None:
        values = np.full((32, 128, 3), (243, 247, 240), dtype=np.uint8)
        values[:, 40:60] = (255, 225, 80)  # bright yellow must not be erased by luminance
        values[:, 70:90] = (170, 225, 255)  # pale blue must also survive
        values[:, 100:] = np.arange(228, 256, dtype=np.uint8)[None, :, None]
        for mode in (regions._Mode.KEEP, regions._Mode.COLOR4, regions._Mode.COLOR8):
            with self.subTest(mode=mode), Image.fromarray(values) as image:
                region = regions._Region((0, 0, 1, 1), mode=mode, white_point=235, codec=regions._Codec.FLATE)
                encoded = raster._encode_page(image.copy(), 72, 180,
                    engine_settings._Processing(regions=regions._Settings(enabled=True)), (region,))
                with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as document:
                    xref = next(item[0] for item in document[0].get_images() if item[4] > 1)
                    pix = pymupdf.Pixmap(document, xref)
                    decoded = np.frombuffer(pix.samples, dtype=np.uint8).reshape(32, 128, 3)
                    self.assertTrue(np.all(decoded[values.min(axis=2) >= 235] == 255))
                    self.assertTrue(np.all(decoded[:, 40:60, 2] < 150))
                    self.assertTrue(np.all(decoded[:, 70:90, 0] < 220))
                sidecar = self.folder / f"{mode}.json"
                regions._write_config(sidecar, self.source, 3, {0: (region,)})
                self.assertEqual(regions._read_config(sidecar, self.source, 3, regions._Settings())[0], (region,))
        with Image.fromarray(values).convert("L") as gray:
            for bits in (2, 4):
                indices, _ = regions._quantize(gray, bits, False, regions._Dither.DIFFUSION, preserve_white=True)
                self.assertTrue(np.all(indices[np.asarray(gray) == 255] == (1 << bits) - 1))

    def test_packed_gray_roundtrip_odd_width_and_predictor(self) -> None:
        for bits in (2, 4):
            for width in (1, 3, 17, 53):
                levels = 1 << bits
                values = np.tile((np.arange(width) % levels) * (255 // (levels - 1)), (31, 1)).astype(np.uint8)
                with self.subTest(bits=bits, width=width), Image.fromarray(values) as image:
                    mode = regions._Mode.GRAY2 if bits == 2 else regions._Mode.GRAY4
                    encoded = raster._encode_page(image.copy(), 72, 180,
                        engine_settings._Processing(regions=regions._Settings(enabled=True)), (regions._Region((0, 0, 1, 1), mode),))
                    with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                        xref = next(item[0] for item in doc[0].get_images() if item[4] == bits)
                        pix = pymupdf.Pixmap(doc, xref)
                        self.assertEqual(pix.samples, values.tobytes())

    def test_palette_constant_color_and_lossless_keep_exact(self) -> None:
        for color in ((10, 120, 230), (133, 133, 133)):
            for mode in (regions._Mode.KEEP, regions._Mode.COLOR2, regions._Mode.COLOR4, regions._Mode.COLOR8):
                with self.subTest(color=color, mode=mode), Image.new("RGB", (19, 13), color) as image:
                    region = regions._Region((0, 0, 1, 1), mode=mode, codec=regions._Codec.FLATE)
                    encoded = raster._encode_page(image.copy(), 72, 180,
                        engine_settings._Processing(regions=regions._Settings(enabled=True)), (region,))
                    with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                        xref = next(item[0] for item in doc[0].get_images() if item[4] > 1)
                        pix = pymupdf.Pixmap(doc, xref)
                        if pix.n == 1:
                            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                        self.assertEqual(pix.samples, image.tobytes())

    def test_denoise_general_dpi_scaled_and_nearby_punctuation_preserved(self) -> None:
        with Image.new("1", (100, 100), 1) as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((30, 20, 35, 45), fill=0)
            draw.point((39, 45), fill=0)  # punctuation close to a glyph
            draw.point((80, 80), fill=0)  # isolated scan noise
            draw.line((60, 20, 60, 24), fill=0)  # narrow meaningful stroke
            original = image.tobytes()
            for scale in (1, 2, 3):
                with image.resize((100 * scale, 100 * scale), Image.Resampling.NEAREST) as scaled:
                    for enabled in (False, True):
                        settings = regions._Settings(enabled=enabled, denoise=True)
                        encoded = raster._encode_page(scaled.convert("L"), 240 * scale, 180,
                                                   engine_settings._Processing(regions=settings), () if enabled else None)
                        payload = regions._assemble(encoded)
                        with pymupdf.open(stream=payload, filetype="pdf") as doc:
                            pix = pymupdf.Pixmap(doc, doc[0].get_images()[0][0])
                            values = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
                            self.assertEqual(values[80 * scale, 80 * scale], 255)
                            self.assertEqual(values[45 * scale, 39 * scale], 0)
                            self.assertEqual(values[22 * scale, 60 * scale], 0)
            self.assertEqual(image.tobytes(), original)

    def test_denoise_keeps_dotted_line_and_does_not_touch_protected_pixels(self) -> None:
        with Image.new("L", (100, 100), 255) as image:
            draw = ImageDraw.Draw(image)
            for x in range(10, 80, 5):
                draw.point((x, 20), fill=0)
            draw.point((90, 90), fill=0)
            region = regions._Region((.8, .8, 1, 1), codec=regions._Codec.FLATE)
            encoded = raster._encode_page(image.copy(), 240, 180,
                engine_settings._Processing(regions=regions._Settings(enabled=True, denoise=True)), (region,))
            with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                base_xref = next(item[0] for item in doc[0].get_images() if item[4] == 1)
                samples = pymupdf.Pixmap(doc, base_xref).samples
                self.assertTrue(all(samples[20 * 100 + x] == 0 for x in range(10, 80, 5)))
                crop_xref = next(item[0] for item in doc[0].get_images() if item[4] == 8)
                self.assertEqual(pymupdf.Pixmap(doc, crop_xref).samples, image.crop((80, 80, 100, 100)).tobytes())

    def test_detector_rejects_gray_text_and_binary_antialiased_arrows(self) -> None:
        for kind in ("text", "arrow"):
            with Image.new("RGB", (1200, 1700), "white") as image:
                draw = ImageDraw.Draw(image)
                if kind == "text":
                    draw.rectangle((100, 300, 700, 650), fill=(215, 215, 215))
                    font = ImageFont.load_default(size=24)
                    for y in range(330, 630, 45):
                        draw.text((130, y), "Readable text should become black", font=font, fill=(90, 90, 90))
                else:
                    draw.line((100, 400, 1000, 400), fill=(80, 80, 80), width=9)
                    draw.polygon(((1000, 400), (950, 350), (950, 450)), fill=(80, 80, 80))
                    draw.ellipse((200, 600, 600, 1000), outline=(80, 80, 80), width=9)
                with image.filter(ImageFilter.GaussianBlur(.6)) as blurred, io.BytesIO() as stream:
                    blurred.save(stream, "JPEG", quality=45)
                    stream.seek(0)
                    with Image.open(stream) as scan:
                        for profile in regions._Profile:
                            with self.subTest(kind=kind, profile=profile):
                                self.assertEqual(regions._detect(scan, regions._Settings(enabled=True, profile=profile)), ())

    def test_detector_profiles_are_monotone_and_threshold_overrides_profile(self) -> None:
        with Image.new("RGB", (1200, 1700), "white") as image:
            texture = np.random.default_rng(8).integers(60, 230, (300, 400), dtype=np.uint8)
            texture = cv2.GaussianBlur(texture, (31, 31), 0)
            texture = cv2.normalize(texture, None, 70, 230, cv2.NORM_MINMAX).astype(np.uint8)
            image.paste(Image.fromarray(texture), (150, 300))
            counts = [len(regions._detect(image, regions._Settings(enabled=True, profile=profile))) for profile in regions._Profile]
            self.assertGreater(counts[-1], 0)
            self.assertEqual(counts, sorted(counts))
            a = regions._detect(image, regions._Settings(enabled=True, profile=regions._Profile.TEXT_FIRST, threshold=.6))
            b = regions._detect(image, regions._Settings(enabled=True, profile=regions._Profile.IMAGE_FIRST))
            self.assertEqual(a, b)

    def clean_page(self, image: Image.Image, k: float = .2) -> Image.Image:
        """Decode the actual one-bit base through the same pipeline as export."""
        settings = regions._Settings(clean_background=True)
        processing = engine_settings._Processing(regions=settings, mode=engine_settings._BinarizeMode.SAUVOLA, k=k)
        encoded = raster._encode_page(image.copy(), 240, 180, processing)
        with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
            xref = next(item[0] for item in doc[0].get_images() if item[2:5] == (*image.size, 1))
            pix = pymupdf.Pixmap(doc, xref)
            return Image.frombytes("L", image.size, pix.samples).convert("1", dither=Image.Dither.NONE)

    def test_black_badge_normalizes_only_its_fill_and_preserves_faint_crossbar(self) -> None:
        for fill in (0, 135):
            with self.subTest(fill=fill), Image.new("L", (1200, 900), 255) as image:
                draw = ImageDraw.Draw(image)
                draw.ellipse((320, 250, 540, 470), fill=fill)
                draw.text((375, 275), "ABC", font=ImageFont.load_default(size=30), fill=250)
                draw.line((375, 360, 475, 360), fill=185, width=4)
                draw.line((425, 315, 425, 410), fill=245, width=6)
                panels = regions._text_panels(image)
                self.assertTrue(any(p.reversed for p in panels))
                for mode in (regions.shaded.Mode.PRESERVE, regions.shaded.Mode.BLACK):
                    settings = regions._Settings(clean_background=True, shaded_mode=mode, shaded_fallback=mode)
                    encoded = raster._encode_page(image.copy(), 72, 180, engine_settings._Processing(regions=settings))
                    self.assertFalse(encoded.layers)
                    with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                        pix = pymupdf.Pixmap(doc, doc[0].get_images()[0][0])
                        samples = np.frombuffer(pix.samples, np.uint8).reshape(image.height, image.width)
                        white_ink = mode == regions.shaded.Mode.PRESERVE
                        self.assertEqual(samples[360, 390], 255 if white_ink else 0)
                        self.assertEqual(samples[385, 390], 0 if white_ink else 255)
                        self.assertEqual(samples[255, 325], 255)

    def test_independent_colored_text_detection_without_pictures(self) -> None:
        with Image.new("RGB", (600, 360), "white") as image:
            draw = ImageDraw.Draw(image)
            draw.text((25, 30), "Heading", fill=(145, 40, 80), font=ImageFont.load_default(size=20))
            draw.rectangle((30, 120, 520, 330), fill=(60, 150, 170))
            settings = regions._Settings(color_text_enabled=True, color_text_mode=regions._ColorTextMode.COLOR4)
            found = regions._resolve(image, settings)
            self.assertTrue(found)
            self.assertTrue(all(box.color_text and box.rect[3] < .3 for box in found))
            photos = regions._resolve(image, regions._Settings(enabled=True))
            self.assertTrue(photos)
            self.assertTrue(all(not box.color_text for box in photos))

    def test_caption_recovers_the_whole_printed_card_without_its_arrow(self) -> None:
        with Image.new("RGB", (1200, 900), "white") as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((100, 275, 330, 430), fill="#d6d6d6")
            draw.rectangle((100, 100, 330, 430), outline="#555555", width=2)
            draw.line((330, 360, 490, 510), fill="#555555", width=3)
            draw.text((115, 300), "Card caption", font=ImageFont.load_default(size=22), fill="#555555")
            boxes = regions._candidates(*regions._analysis(image), text_panels=True)
            self.assertTrue(any(abs(y0 - 100) < 5 and abs(y1 - 430) < 5 and abs(x1 - 330) < 5
                                for _, y0, x1, y1 in boxes))

    def test_shaded_text_resolves_overlapping_picture_and_roundtrips(self) -> None:
        settings = regions._Settings(enabled=True, clean_background=True, shaded_stroke=1, shaded_rules=False)
        card = regions._Panel((.1, .1, .5, .6), reliable=True, reversed=False)
        badge = regions._Panel((.68, .3, .8, .44), reliable=True, reversed=True)
        arrow = regions._Region((.1, .1, .56, .7))
        chart = regions._Region((.58, .1, .98, .8))
        with (Image.new("RGB", (400, 400), "white") as image,
              patch.object(regions, "_detect", return_value=(arrow, chart)),
              patch.object(regions, "_text_panels", return_value=(card, badge))):
            draw = ImageDraw.Draw(image)
            draw.rectangle((272, 120, 319, 175), fill="#888888")
            draw.line((282, 140, 310, 140), fill="white", width=3)
            encoded = raster._encode_page(image.copy(), 72, 180, engine_settings._Processing(regions=settings))
            self.assertEqual([box.rect for box in encoded.regions], [chart.rect, card.rect, badge.rect])
            self.assertEqual([layer.bits for layer in encoded.layers], [8, 1])
            self.assertEqual(encoded.regions[-1].outline, regions.SHADED_OUTLINE)
            path = self.folder / "shaded.json"
            regions._write_config(path, self.source, 3, {0: encoded.regions})
            stored = regions._read_config(path, self.source, 3, regions._Settings())[0]
            self.assertEqual(stored, encoded.regions)
            replay = raster._encode_page(image.copy(), 72, 180, overrides=stored)
            self.assertEqual(replay.layers, encoded.layers)
            self.assertEqual(replay.base, encoded.base)

    def test_grainy_title_uses_light_ink_without_turning_noise_into_rules(self) -> None:
        noise = np.random.default_rng(107).normal(132, 13, (42, 440))
        with Image.new("L", (1200, 900), 255) as image:
            image.paste(Image.fromarray(noise.clip(90, 170).astype(np.uint8)), (100, 100))
            draw = ImageDraw.Draw(image)
            draw.text((280, 105), "AB CD", fill=248, font=ImageFont.load_default(size=30))
            draw.line((115, 108, 115, 134), fill=56, width=2)
            for fallback in (regions.shaded.Mode.KEEP, regions.shaded.Mode.BLACK):
                with self.subTest(fallback=fallback):
                    settings = regions._Settings(clean_background=True, shaded_mode=regions.shaded.Mode.BLACK,
                                                 shaded_fallback=fallback)
                    boxes = regions._resolve(image, settings)
                    self.assertEqual(len(boxes), 1)
                    self.assertTrue(boxes[0].reversed)
                    self.assertFalse(boxes[0].uncertain)
                    self.assertEqual(boxes[0].shaded_mode, regions.shaded.Mode.BLACK)
            patch = np.asarray(image)[98:144, 98:542]
            for mode in (regions.shaded.Mode.PRESERVE, regions.shaded.Mode.BLACK):
                with self.subTest(mode=mode):
                    output = regions.shaded.clean(patch, np.full_like(patch, 255), 1, reverse=True,
                                                  mode=mode, contrast=1.2, stroke=0, rules=True)
                    ink = output == (255 if mode == regions.shaded.Mode.PRESERVE else 0)
                    self.assertGreater(ink[patch == 248].mean(), .98)
                    self.assertLess(ink[7:-7, 32:160].mean(), .001)
                    self.assertTrue(ink[15:30, 17:19].any(axis=1).all())
                    self.assertTrue((output[0] == 255).all())

    def test_short_reversed_labels_survive_rotation_and_connecting_lines(self) -> None:
        page = np.full((420, 1200), 255, np.uint8)
        for i, angle in enumerate((0, 22, -31, 49, 81)):
            tile = np.full((180, 200), 255, np.uint8)
            half = 62 if not angle else 38
            cv2.rectangle(tile, (100 - half, 70), (100 + half, 110), 146, -1)
            cv2.line(tile, (10, 90), (100 - half, 90), 126, 2)
            for x in (76, 106):
                cv2.rectangle(tile, (x, 79), (x + 17, 101), 251, 3)
                cv2.line(tile, (x, 90), (x + 17, 90), 251, 2)
            matrix = cv2.getRotationMatrix2D((100, 90), angle, 1)
            start = 240 * i
            page[20:200, start:start + 200] = cv2.warpAffine(tile, matrix, (200, 180), borderValue=255)
        cv2.rectangle(page, (80, 280), (155, 320), 146, -1)
        with Image.fromarray(page) as image:
            settings = regions._Settings(clean_background=True, shaded_mode=regions.shaded.Mode.BLACK,
                                         shaded_fallback=regions.shaded.Mode.KEEP)
            boxes = regions._resolve(image, settings)
            self.assertEqual(len(boxes), 5)
            for i, box in enumerate(sorted(boxes, key=lambda item: item.rect[0])):
                self.assertTrue(box.reversed)
                self.assertFalse(box.uncertain)
                self.assertEqual(box.shaded_mode, regions.shaded.Mode.BLACK)
                left, top, right, bottom = regions._pixel_box(box.rect, image.size)
                self.assertLess(abs((left + right) / 2 - (240 * i + 100)), 4)
                self.assertLess(abs((top + bottom) / 2 - 110), 4)

    def test_reversed_label_does_not_invert_paper_next_to_a_diagram(self) -> None:
        patch = np.full((130, 160), 255, np.uint8)
        cv2.fillConvexPoly(patch, np.array([[36, 5], [150, 71], [121, 121], [7, 55]], np.int32), 145)
        cv2.line(patch, (47, 41), (85, 63), 250, 5)
        cv2.circle(patch, (45, 104), 22, 110, 2)
        clean = regions.shaded.clean(patch, np.full_like(patch, 255), 2, reverse=True,
                                     mode=regions.shaded.Mode.BLACK, contrast=1.2, stroke=0, rules=True)
        self.assertEqual(clean[52, 66], 0)
        self.assertEqual(clean[82, 45], 0)
        gap = (patch == 255).astype(np.uint8)
        safe = cv2.erode(gap, np.ones((3, 3), np.uint8)) > 0
        self.assertTrue((clean[safe] == 255).all())

    def test_attached_table_header_and_gradient_body_use_separate_polarities(self) -> None:
        with Image.new("L", (1200, 900), 255) as image:
            gradient = np.tile(np.linspace(155, 254, 100, dtype=np.uint8), (500, 1))
            draw = ImageDraw.Draw(image)
            draw.rectangle((100, 100, 899, 149), fill=99)
            font = ImageFont.load_default(size=25)
            for x in range(100, 900, 200):
                image.paste(Image.fromarray(gradient), (x, 150))
                draw.text((x + 60, 110), "AB", font=font, fill=245)
                draw.line((x, 100, x, 149), fill=210, width=2)
                draw.line((x, 150, x, 649), fill=90, width=2)
                for y in range(175, 650, 100):
                    draw.text((x + 25, y), "Cell text", font=font, fill=75)
            for y in range(249, 650, 100):
                draw.line((100, y, 899, y), fill=110, width=2)
            draw.line((300, 148, 301, 148), fill=99)
            settings = regions._Settings(enabled=True, clean_background=True, shaded_mode=regions.shaded.Mode.BLACK)
            encoded = raster._encode_page(image.copy(), 240, 180, engine_settings._Processing(regions=settings))
            self.assertFalse(encoded.layers)
            heading, body = sorted(encoded.regions, key=lambda region: region.rect[1])
            self.assertTrue(heading.reversed)
            self.assertFalse(body.reversed)
            self.assertEqual(heading.rect[3], body.rect[1])
            with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                pix = pymupdf.Pixmap(doc, doc[0].get_images()[0][0])
                samples = np.frombuffer(pix.samples, np.uint8).reshape(image.height, image.width)
                original = np.asarray(image)
                self.assertGreater((samples[:150][original[:150] == 245] == 0).mean(), .95)
                self.assertGreater((samples[original == 75] == 0).mean(), .95)
                self.assertTrue((samples[110:170, 299:303] == 0).any(axis=1).all())
                self.assertTrue((samples[218:235, 310:480] == 255).all())

    def test_shaded_drawings_without_interior_letters_are_not_text(self) -> None:
        with Image.new("L", (1200, 900), 255) as image:
            draw = ImageDraw.Draw(image)
            draw.ellipse((110, 110, 165, 165), fill=205, outline=96, width=2)
            draw.polygon([(300, 250), (390, 160), (490, 205), (575, 180), (710, 250)],
                         fill=195, outline=100, width=2)
            draw.line([(310, 235), (395, 191), (490, 220), (575, 205), (680, 230)], fill=100, width=2)
            self.assertTrue(regions._candidates(*regions._analysis(image), text_panels=True))
            self.assertEqual(regions._text_panels(image), ())

    def test_illustration_frame_does_not_capture_title_or_separate_prose(self) -> None:
        settings = regions._Settings(enabled=True, clean_background=True, mode=regions._Mode.COLOR4)
        title = regions._Panel((.1, .1, .6, .17), reliable=True, reversed=True)
        frame = regions._Region((.1, .1, .6, .6), mode=regions._Mode.COLOR4)
        with (Image.new("L", (1200, 1000), 255) as image,
              patch.object(regions, "_detect", return_value=(frame,)),
              patch.object(regions, "_text_panels", return_value=(title,))):
            draw = ImageDraw.Draw(image)
            draw.rectangle((120, 100, 719, 599), outline=90, width=2)
            draw.rectangle((120, 100, 719, 169), fill=110)
            draw.ellipse((170, 225, 275, 330), fill=205, outline=90)
            draw.polygon([(145, 475), (250, 370), (405, 475)], fill=155)
            # Keep an enclosing drawing intact without separate text.
            self.assertEqual(regions._resolve(image, settings)[0], frame)
            for y in (215, 255, 295):
                draw.text((490, y), "LABEL 123", fill=95, font=ImageFont.load_default(size=24))
            sun, hill, label = regions._resolve(image, settings)
            self.assertTrue(label.reversed)
            for box in (sun, hill):
                self.assertEqual(box.mode, regions._Mode.COLOR4)
                self.assertGreater(box.rect[1], title.rect[3])
                self.assertLess(box.rect[2], 490 / image.width)

    def test_cleanup_preserves_white_counters_and_reversed_heading(self) -> None:
        with Image.new("RGB", (1200, 1700), "white") as image:
            draw = ImageDraw.Draw(image)
            draw.ellipse((10, 10, 80, 80), fill=(80, 80, 80))
            draw.ellipse((30, 30, 60, 60), fill="white")
            draw.rectangle((100, 200, 1100, 300), fill=(140, 140, 140))
            draw.text((160, 225), "READABLE TITLE 123", font=ImageFont.load_default(size=42), fill="white")
            with image.convert("L") as gray:
                with self.clean_page(image, .08) as base:
                    original = np.asarray(gray)[210:290, 120:1000]
                    result = np.asarray(base)[210:290, 120:1000]
                    self.assertTrue(result[original > 250].all())
                    self.assertFalse(result[original == 140].any())
                    self.assertEqual(base.getpixel((40, 40)), 255)
                    self.assertEqual(base.getpixel((20, 40)), 0)

    def test_mixed_table_text_both_polarities_stay_black(self) -> None:
        with Image.new("L", (800, 200), 200) as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((400, 0, 799, 199), fill=120)
            font = ImageFont.load_default(size=28)
            draw.text((60, 70), "DARK TEXT", font=font, fill=70)
            draw.text((460, 70), "LIGHT TEXT", font=font, fill=245)
            gray = np.asarray(image)
            output = regions.shaded.mixed(gray, np.full_like(gray, 255))
            self.assertTrue((output[gray == 70] == 0).all())
            self.assertTrue((output[gray == 245] == 0).all())
            self.assertEqual(int(output[150, 150]), 255)
            self.assertEqual(int(output[150, 650]), 255)

    def test_gradient_dark_text_and_vertical_reversed_text_at_two_scales(self) -> None:
        """Dark gradient ends must clear without sacrificing low-contrast glyphs."""
        with Image.new("L", (1200, 1700), 255) as image:
            gradient = np.tile(np.linspace(125, 225, 800, dtype=np.uint8), (100, 1))
            image.paste(Image.fromarray(gradient), (100, 200))
            draw = ImageDraw.Draw(image)
            font = ImageFont.load_default(size=32)
            draw.text((130, 230), "DARK TEXT IN A GRADIENT PANEL", font=font, fill=65)
            draw.rectangle((100, 400, 210, 850), fill=130)
            for y, text in ((440, "A"), (550, "B"), (660, "C")):
                draw.text((135, y), text, font=font, fill=245)
            for scale in (1, 2):
                with self.subTest(scale=scale), image.resize((1200 * scale, 1700 * scale)) as enlarged:
                    panels = regions._text_panels(enlarged)
                    self.assertTrue(any(panel.reliable and panel.reversed for panel in panels))
                    with self.clean_page(enlarged) as result:
                        values = np.asarray(result)
                        original = np.asarray(enlarged)
                        # Broad gradient ends remain white, including the dark end.
                        self.assertGreater(values[270*scale:285*scale, 120*scale:850*scale].mean(), .99)
                        area = (slice(220*scale, 270*scale), slice(120*scale, 850*scale))
                        self.assertGreater((~values[area])[original[area] <= 66].mean(), .98)
                        area = (slice(420*scale, 800*scale), slice(120*scale, 190*scale))
                        self.assertGreater(values[area][original[area] >= 244].mean(), .98)
                        self.assertLess(values[area][original[area] == 130].mean(), .01)

    def test_plain_gray_text_does_not_become_protected_panel(self) -> None:
        with Image.new("L", (1200, 1700), 255) as image:
            draw = ImageDraw.Draw(image)
            for y in range(100, 1500, 70):
                draw.text((100, y), "Ordinary gray text, not a shaded panel.",
                          font=ImageFont.load_default(size=38), fill=130)
            self.assertEqual(regions._text_panels(image), ())

    def test_uncertain_shaded_text_keeps_original_crop_and_explicit_empty_overrides(self) -> None:
        """Cleanup alone may protect uncertain lettering, but imported [] wins."""
        with Image.new("RGB", (1200, 1700), "white") as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((100, 200, 900, 400), fill=(150, 150, 150))
            font = ImageFont.load_default(size=38)
            # Equal high-contrast opposite signs close together mimic embossed text.
            for x in range(130, 800, 90):
                draw.text((x, 250), "H", font=font, fill=(60, 60, 60))
                draw.text((x + 25, 250), "H", font=font, fill=(240, 240, 240))
            panels = regions._text_panels(image)
            self.assertTrue(any(not panel.reliable for panel in panels))
            settings = regions._Settings(clean_background=True, shaded_fallback=regions.shaded.Mode.KEEP)
            processing = engine_settings._Processing(mode=engine_settings._BinarizeMode.SAUVOLA, regions=settings)
            encoded = raster._encode_page(image.copy(), 240, 180, processing)
            self.assertIsInstance(encoded, regions._Page)
            self.assertGreater(len(encoded.layers), 0)
            with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                for layer, region in zip(encoded.layers, encoded.regions):
                    self.assertEqual(region.mode, regions._Mode.KEEP)
                    xref = next(item[0] for item in doc[0].get_images() if item[2:4] == (layer.width, layer.height))
                    pix = pymupdf.Pixmap(doc, xref)
                    with image.crop(layer.box).convert("L") as crop:
                        self.assertEqual(pix.samples, crop.tobytes())
            overridden = raster._encode_page(image.copy(), 240, 180, processing, ())
            self.assertEqual(overridden.layers, ())

    def test_cleanup_does_not_restore_original_dark_ink_across_the_whole_page(self) -> None:
        """Respect incoming threshold/levels away from detected shaded panels."""
        with Image.new("L", (1200, 1700), 255) as original, Image.new("1", original.size, 1) as binary:
            ImageDraw.Draw(original).line((100, 100, 900, 100), fill=70, width=2)
            processing = engine_settings._Processing(regions=regions._Settings(clean_background=True))
            encoded = raster._encode_page(original.copy(), 240, 1, processing)
            self.assertFalse(encoded.regions)
            with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                pix = pymupdf.Pixmap(doc, doc[0].get_images()[0][0])
                result = Image.frombytes("L", original.size, pix.samples).convert("1")
                self.assertEqual(result.tobytes(), binary.tobytes())

    def test_config_precedence_empty_page_source_binding_and_invalid_bounds(self) -> None:
        path = self.config({"1": {"defaults": {"mode": "gray2", "quality": 60},
                           "regions": [{"rect": [0, 0, .5, .5], "quality": 20}]}, "2": []})
        settings = regions._Settings(enabled=True, input=path, quality=10)
        loaded = regions._read_config(path, self.source, 3, settings)
        self.assertEqual(loaded[0][0].quality, 20)
        self.assertEqual(loaded[0][0].mode, regions._Mode.GRAY2)
        self.assertEqual(loaded[1], ())
        self.assertNotIn(2, loaded)
        for change in ({"sha256": "wrong"}, {"page_count": 4},
                       {"pages": {"0": []}}, {"pages": {"1": [{"rect": [0, 0, float("nan"), 1]}]}},
                       {"pages": {"1": [{"rect": [0, 0, 1, 1], "quality": 2.5}]}},
                       {"pages": {"1": [{"rect": [0, 0, 1, 1], "mode": "bogus"}]}}):
            data = json.loads(path.read_text(encoding="utf-8"))
            data.update(change)
            invalid = self.folder / "invalid.json"
            invalid.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(change=change), self.assertRaises(ValueError):
                regions._read_config(invalid, self.source, 3, settings)

    def test_layered_preview_parallel_serial_skips_geometry_and_source_preserved(self) -> None:
        original = self.source.read_bytes()
        path = self.config({str(n): [{"rect": [.1, .1, .7, .6], "mode": "color2", "dither": "diffusion"}]
                            for n in (1, 2, 3)})
        settings = regions._Settings(input=path, denoise=True)
        processing = engine_settings._Processing(supersampling=2, regions=settings)
        outputs: list[Path] = []
        main_thread = threading.get_ident()
        assemble = regions._assemble

        def checked_assemble(encoded: regions._Page) -> bytes:
            self.assertEqual(threading.get_ident(), main_thread)
            return assemble(encoded)

        for workers in (1, 3):
            target = self.folder / f"full-{workers}.pdf"
            outputs.append(target)
            with contextlib.redirect_stdout(io.StringIO()), patch.object(regions, "_assemble", side_effect=checked_assemble):
                workflow._binarize_pdf(self.source, target, 72, 180, workers, "1", processing=processing)
        preview = self.folder / "preview.pdf"
        exported = self.folder / "resolved.json"
        annotated = self.folder / "annotations"
        with contextlib.redirect_stdout(io.StringIO()):
            workflow._preview_pdf(self.source, preview, 2, 72, 180,
                replace(processing, regions=replace(settings, export=exported, preview_dir=annotated)))
        with pymupdf.open(outputs[0]) as serial, pymupdf.open(outputs[1]) as parallel, pymupdf.open(preview) as one:
            for index in range(3):
                self.assertEqual(serial[index].get_pixmap().samples, parallel[index].get_pixmap().samples)
            self.assertEqual(one[0].get_pixmap().samples, serial[1].get_pixmap().samples)
            self.assertEqual(one[0].rect, serial[1].rect)
            self.assertEqual(serial.get_toc(), [[1, "Chapter", 1], [2, "Nested", 2], [1, "Final", 3]])
            self.assertEqual(serial[0].get_images()[0][4], 8)
        self.assertEqual(set(json.loads(exported.read_text(encoding="utf-8"))["pages"]), {"2"})
        self.assertEqual([p.name for p in annotated.iterdir()], ["page-0002.png"])
        self.assertEqual(self.source.read_bytes(), original)

    def test_invalid_sidecars_prevent_rendering_and_output_overwrite(self) -> None:
        path = self.config({})
        target = self.folder / "output.pdf"
        for settings in (regions._Settings(enabled=True, export=path),
                         regions._Settings(enabled=True, export=target),
                         regions._Settings(input=self.folder / "missing.json")):
            with patch.object(objects, "_render_image") as render, self.assertRaises((OSError, ValueError)):
                workflow._binarize_pdf(self.source, target, 72, 180, 1, processing=engine_settings._Processing(regions=settings))
            render.assert_not_called()
            self.assertFalse(target.exists())

    def test_general_denoise_and_invalid_settings(self) -> None:
        target = self.folder / "general.pdf"
        with contextlib.redirect_stdout(io.StringIO()):
            workflow._binarize_pdf(
                self.source, target, 72, 180, 1, "",
                processing=engine_settings._Processing(regions=regions._Settings(denoise=True)),
            )
        with pymupdf.open(target) as doc:
            self.assertTrue(all(len(page.get_images()) == 1 and page.get_images()[0][4] == 1 for page in doc))
        for settings in (regions._Settings(quality=0), regions._Settings(threshold=float("nan")),
                         regions._Settings(contrast=float("inf")), regions._Settings(denoise_area=float("nan")),
                         regions._Settings(denoise_distance=0), regions._Settings(shaded_stroke=3),
                         regions._Settings(shaded_threshold=0), regions._Settings(shaded_contrast=4.1),
                         regions._Settings(color_text_threshold=float("nan")),
                         regions._Settings(export=self.folder / "invalid.json")):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                engine_settings._validate_settings(72, 180, 1, engine_settings._Processing(regions=settings))

    def test_encrypted_region_export_and_layer_failure_leave_source_intact(self) -> None:
        make_source(self.source, password="test-open", aes=True)
        original = self.source.read_bytes()
        config = self.config({"2": [{"rect": [.1, .1, .8, .8]}]})
        settings = engine_settings._Processing(regions=regions._Settings(input=config))
        output = self.folder / "encrypted-result.pdf"
        with patch.object(workflow.Input, "input_password", return_value="test-open"), contextlib.redirect_stdout(io.StringIO()):
            workflow._binarize_pdf(self.source, output, 72, 180, 3, processing=settings)
        with pymupdf.open(output) as doc:
            self.assertFalse(doc.is_encrypted)
            self.assertEqual(len(doc[1].get_images()), 2)
        failed = self.folder / "failed.pdf"
        with (patch.object(workflow.Input, "input_password", return_value="test-open"),
              patch.object(regions, "_encode_crop", side_effect=RuntimeError("crop failure")),
              contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "crop failure")):
            workflow._binarize_pdf(self.source, failed, 72, 180, 3, processing=settings)
        self.assertFalse(failed.exists())
        self.assertEqual(list(self.folder.glob(".pdf-binary-*")), [])
        self.assertEqual(self.source.read_bytes(), original)

    def test_overlapping_regions_paint_in_order_and_keep_crop_resolution(self) -> None:
        with Image.new("RGB", (80, 60), (120, 60, 20)) as image:
            first = regions._Region((.1, .1, .7, .8), mode=regions._Mode.GRAY2)
            last = regions._Region((.3, .3, .9, .9), codec=regions._Codec.FLATE)
            encoded = raster._encode_page(image.copy(), 72, 180,
                engine_settings._Processing(supersampling=2, regions=regions._Settings(enabled=True)), (first, last))
            with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as doc:
                pix = doc[0].get_pixmap(dpi=72)
                self.assertEqual(pix.pixel(40, 30), (120, 60, 20))
                self.assertEqual(pix.pixel(0, 0), (0, 0, 0))
                crop = next(item for item in doc[0].get_images() if item[4] == 8)
                self.assertEqual(crop[2:4], (48, 36))

    def test_region_import_repeated_previews_and_full_export(self) -> None:
        config = self.config({"2": [{"rect": [.1, .1, .7, .6], "mode": "gray2"}]})
        preview_one = self.folder / "first.pdf"
        preview_two = self.folder / "second.pdf"
        complete = self.folder / "complete.pdf"
        for path, page in ((preview_one, 2), (preview_two, -1), (complete, None)):
            processing = engine_settings._Processing(regions=regions._Settings(
                input=config, export=path.with_suffix(".regions.json"),
                preview_dir=path.with_name(f"{path.stem}_regions"),
            ))
            with contextlib.redirect_stdout(io.StringIO()):
                if page is None:
                    workflow._binarize_pdf(self.source, path, 72, 180, 2, "1", processing=processing)
                else:
                    workflow._preview_pdf(self.source, path, page, 72, 180, processing)
        for path, pages in ((preview_one, {"2"}), (preview_two, {"3"}), (complete, {"2", "3"})):
            data = json.loads(path.with_suffix(".regions.json").read_text(encoding="utf-8"))
            self.assertEqual(set(data["pages"]), pages)
            annotations = path.with_name(f"{path.stem}_regions")
            self.assertEqual({p.name for p in annotations.iterdir()}, {f"page-{int(p):04d}.png" for p in pages})
        with pymupdf.open(preview_one) as preview, pymupdf.open(complete) as full:
            self.assertEqual(preview[0].get_pixmap().samples, full[1].get_pixmap().samples)
            self.assertEqual(full[0].get_images()[0][4], 8)
            self.assertEqual(sorted(item[4] for item in full[1].get_images()), [1, 2])

if __name__ == "__main__":
    try:
        unittest.main()
    except KeyboardInterrupt:
        workflow.Console.print_keyboard_interrupt_message_and_exit()
