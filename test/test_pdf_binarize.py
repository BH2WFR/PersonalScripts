"""Verify real 1-bit conversion, PDF geometry, bookmarks, and protected input.

Requirements: PyMuPDF, Pillow, numpy, tqdm.
Run: conda run -n base python -m unittest discover -s test -p test_pdf_binarize.py
"""

import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zlib

from PIL import Image, ImageDraw, features
import numpy as np
import pymupdf


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/document-processing/pdf-binarizer.py"
SPEC = importlib.util.spec_from_file_location("pdf_binarize", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
entry = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = entry
SPEC.loader.exec_module(entry)
engine_settings = entry.load_app("binarizer.settings")
objects = entry.load_app("binarizer.objects")
raster = entry.load_app("binarizer.raster")
regions = entry.load_app("binarizer.regions")
workflow = entry.load_app("binarizer.workflow")
image_stream = entry.load_app("common.image_stream")
from utils import *

def make_source(path: Path, *, password: str | None = None, aes: bool = False) -> None:
    """Create mixed-size scanned pages, a cropped rotated page, and bookmarks."""
    with pymupdf.open() as writer:
        for size in ((144, 72), (144, 96), (72, 144)):
            with Image.new("RGB", size, "white") as image, io.BytesIO() as buffer:
                draw = ImageDraw.Draw(image)
                draw.rectangle((0, 0, 35, 30), fill="black")
                draw.rectangle((36, 0, 71, 30), fill=(160, 160, 160))
                draw.rectangle((72, 0, 107, 30), fill=(210, 210, 210))
                draw.text((8, 45), "Scan test 123", fill="black")
                image.save(buffer, format="PDF", resolution=72)
                with pymupdf.open(stream=buffer.getvalue(), filetype="pdf") as reader:
                    writer.insert_pdf(reader)
        writer[1].set_cropbox(pymupdf.Rect(10, 5, 134, 91))
        writer[1].set_rotation(90)
        writer.xref_set_key(writer.page_xref(2), "UserUnit", "2")
        writer.set_metadata({"title": "Binarization test", "author": "Test suite"})
        writer.set_toc([[1, "Chapter", 1], [2, "Nested", 2], [1, "Final", 3]])
        encryption = pymupdf.PDF_ENCRYPT_NONE if password is None else (
            pymupdf.PDF_ENCRYPT_AES_256 if aes else pymupdf.PDF_ENCRYPT_RC4_128
        )
        writer.save(path, encryption=encryption, user_pw=password or "", owner_pw="test-owner")


def page_image(document: pymupdf.Document, index: int) -> Image.Image:
    """Decode the page's first embedded image independently through Pillow."""
    xref = document[index].get_images()[0][0]
    with io.BytesIO(document.extract_image(xref)["image"]) as buffer:
        with Image.open(buffer) as image:
            return image.copy()


class PdfBinarizeTests(unittest.TestCase):
    """Exercise actual rendering and encoding, plus failure and settings boundaries."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="binary-pdf-", dir=ROOT / "tmp")
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.source = self.folder / "source.pdf"
        self.output = self.folder / "output.pdf"
        make_source(self.source)

    def convert(
        self, *, threshold: int = 180, dpi: int = 72, workers: int = 2, skip_pages: str | None = "",
    ) -> None:
        """Convert the fixture using real in-memory rendering and encoding."""
        with contextlib.redirect_stdout(io.StringIO()):
            workflow._binarize_pdf(self.source, self.output, dpi, threshold, workers, skip_pages)

    def assert_no_temporary_files(self) -> None:
        """Ensure the temporary output directory has been removed."""
        self.assertEqual(list(self.folder.glob(".pdf-binary-*")), [])

    def test_real_conversion_bit_depth_pixels_geometry_bookmarks_metadata(self) -> None:
        original = self.source.read_bytes()
        self.convert(dpi=144)
        with pymupdf.open(self.output) as result:
            self.assertFalse(result.is_encrypted)
            self.assertEqual(len(result), 3)
            self.assertEqual(result.metadata["title"], "Binarization test")
            expected_sizes = ((144, 72), (86, 124), (144, 288))
            for page, size in zip(result, expected_sizes):
                self.assertAlmostEqual(float(page.rect.width), size[0])
                self.assertAlmostEqual(float(page.rect.height), size[1])
                self.assertEqual(len(page.get_images()), 1)
                image_xref = page.get_images()[0][0]
                self.assertEqual(result.xref_get_key(image_xref, "BitsPerComponent"), ("int", "1"))
                self.assertEqual(result.xref_get_key(image_xref, "ColorSpace"), ("name", "/DeviceGray"))
                self.assertIn(result.xref_get_key(image_xref, "Filter")[1],
                              ("/CCITTFaxDecode", "[/FlateDecode/CCITTFaxDecode]", "/FlateDecode"))
                self.assertEqual(set(page_image(result, page.number).convert("L").tobytes()), {0, 255})
            pixels = page_image(result, 0).convert("L")
            self.assertEqual(pixels.size, (144, 72))
            self.assertEqual([pixels.getpixel((x, 10)) for x in (10, 50, 90, 130)], [0, 0, 255, 255])
            self.assertEqual(result.get_toc(), [[1, "Chapter", 1], [2, "Nested", 2], [1, "Final", 3]])
            with pymupdf.open(self.source) as original_doc:
                self.assertEqual([item[3]["to"] for item in result.get_toc(False)],
                                 [item[3]["to"] for item in original_doc.get_toc(False)])
        self.assertEqual(self.source.read_bytes(), original)
        self.assert_no_temporary_files()

    def test_threshold_changes_gray_region_without_dithering(self) -> None:
        self.convert(threshold=128)
        with pymupdf.open(self.output) as result:
            image = page_image(result, 0).convert("L")
            self.assertEqual(image.getpixel((50, 10)), 255)

    def test_permission_only_encryption_needs_no_password(self) -> None:
        make_source(self.source, password="")
        with patch.object(Input, "input_password") as prompt:
            self.convert()
            prompt.assert_not_called()
        with pymupdf.open(self.output) as result:
            self.assertFalse(result.is_encrypted)
            self.assertEqual(len(result), 3)
            self.assertEqual(result.get_toc()[0][1], "Chapter")
        self.assert_no_temporary_files()

    def test_password_retry_and_aes(self) -> None:
        make_source(self.source, password="test-open", aes=True)
        with patch.object(Input, "input_password", side_effect=["wrong", "test-open"]) as prompt:
            self.convert()
            self.assertEqual(prompt.call_count, 2)
        self.assert_no_temporary_files()

    def test_cancel_password_leaves_no_output(self) -> None:
        make_source(self.source, password="test-open")
        with patch.object(Input, "input_password", return_value=""):
            with self.assertRaisesRegex(ValueError, "cancelled"):
                self.convert()
        self.assertFalse(self.output.exists())
        self.assert_no_temporary_files()

    def test_render_failure_or_interrupt_cleans_up(self) -> None:
        make_source(self.source, password="test-open")
        for error in (RuntimeError("render failed"), KeyboardInterrupt()):
            with self.subTest(error=type(error).__name__):
                with patch.object(Input, "input_password", return_value="test-open"):
                    with patch.object(objects, "_render_image", side_effect=error):
                        with self.assertRaises(type(error)):
                            self.convert()
                self.assertFalse(self.output.exists())
                self.assert_no_temporary_files()

    def test_existing_output_and_source_cannot_be_overwritten(self) -> None:
        self.output.write_bytes(b"existing content")
        with self.assertRaises(FileExistsError):
            self.convert()
        self.assertEqual(self.output.read_bytes(), b"existing content")
        self.output = self.source
        original = self.source.read_bytes()
        with self.assertRaises(FileExistsError):
            self.convert()
        self.assertEqual(self.source.read_bytes(), original)

    def test_invalid_settings_do_not_render(self) -> None:
        with patch.object(objects, "_render_image") as render:
            for dpi, threshold in ((0, 180), (1201, 180), (300, 0), (300, 256)):
                with self.subTest(dpi=dpi, threshold=threshold), self.assertRaises(ValueError):
                    self.convert(dpi=dpi, threshold=threshold)
            render.assert_not_called()

    def test_flate_fallback_without_libtiff_stays_one_bit(self) -> None:
        with patch.object(features, "check", return_value=False):
            self.convert()
            with Image.new("1", (17, 30), 255) as image:
                for codec in (image_stream.BitonalCodec.GROUP4, image_stream.BitonalCodec.GROUP4_FLATE):
                    with self.assertRaisesRegex(ValueError, "libtiff"):
                        image_stream.encode_bitonal(image, codec=codec)
        with Pdf.open_document(self.output, interactive=False) as (doc, _):
            for page in doc:
                image = page.get_images()[0]
                self.assertEqual((image[4], image[8]), (1, "FlateDecode"))

    @unittest.skipUnless(features.check("libtiff"), "Group 4 requires libtiff")
    def test_forced_bitonal_filters_and_automatic_size_comparison(self) -> None:
        codecs = image_stream.BitonalCodec
        encode = image_stream.encode_bitonal
        with Image.new("1", (257, 390), 255) as image:
            image.paste(0, (3, 10, 150, 310))
            with patch.object(image_stream.zlib, "compress", side_effect=AssertionError("Unexpected Flate")):
                fax = encode(image, codec=codecs.GROUP4)
            self.assertEqual(fax.filters, "/CCITTFaxDecode")
            for level in (0, 1, 6, 9):
                with self.subTest(level=level):
                    with patch.object(image_stream, "_group4_strip", side_effect=AssertionError("Unexpected fax")):
                        packed = encode(image, codec=codecs.FLATE, flate_level=level)
                    wrapped = encode(image, codec=codecs.GROUP4_FLATE, flate_level=level)
                    self.assertEqual(packed.data, zlib.compress(image.tobytes(), level))
                    self.assertEqual(wrapped.data, zlib.compress(fax.data, level))
                    selected = encode(image, flate_level=level)
                    self.assertEqual(selected, min((packed, fax, wrapped), key=lambda item: item.size))
            with patch.object(image_stream, "_group4_strip", return_value=None):
                self.assertEqual(encode(image).filters, "/FlateDecode")
                with self.assertRaisesRegex(ValueError, "strip"):
                    encode(image, codec=codecs.GROUP4)

    def test_binary_crops_share_the_profile_level_and_color_crops_keep_their_codec(self) -> None:
        processing = engine_settings._Processing(binary_codec=image_stream.BitonalCodec.FLATE, flate_level=0)
        boxes = (regions._Region((0, 0, .5, 1), mode=regions._Mode.TEXT),
                 regions._Region((.5, 0, 1, 1), mode=regions._Mode.KEEP))
        page = raster._encode_page(Image.new("L", (104, 96), 210), 72, 180, processing, boxes)
        for layer in (page.base, page.layers[0]):
            self.assertEqual(layer.stream.filters, "/FlateDecode")
            self.assertEqual(layer.stream.data, zlib.compress(zlib.decompress(layer.stream.data), 0))
        self.assertEqual(page.layers[1].stream.filters, "/DCTDecode")

    @unittest.skipUnless(features.check("libtiff"), "Group 4 requires libtiff")
    def test_group4_and_flate_preserve_odd_width_and_ink_polarity(self) -> None:
        with Image.new("1", (851, 2400), 255) as image:
            image.paste(0, (30, 50, 350, 2250))
            image.paste(1, (100, 120, 210, 2000))
            layer = regions._Layer.binary(image, (0, 0, *image.size))
            self.assertEqual(layer.stream.filters, "[/FlateDecode /CCITTFaxDecode]")
            with pymupdf.open() as doc:
                target = Pdf.new_object(doc)
                layer.install(doc, target)
                samples = pymupdf.Pixmap(doc, target).samples
                np.testing.assert_array_equal(np.frombuffer(samples, np.uint8).reshape(image.height, image.width),
                                              np.asarray(image, np.uint8) * 255)

    def test_parallel_and_serial_outputs_match(self) -> None:
        self.convert(workers=1)
        serial_path = self.output
        self.output = self.folder / "parallel.pdf"
        self.convert(workers=3)
        with pymupdf.open(serial_path) as serial, pymupdf.open(self.output) as parallel:
            self.assertEqual(len(serial), len(parallel))
            for index, (before, after) in enumerate(zip(serial, parallel)):
                self.assertEqual(before.mediabox, after.mediabox)
                self.assertEqual(page_image(serial, index).tobytes(), page_image(parallel, index).tobytes())
            self.assertEqual(parallel.get_toc()[0][1], "Chapter")
            self.assertEqual(parallel.get_toc()[1], [2, "Nested", 2])

    def test_encoder_failure_cleans_up_after_workers_stop(self) -> None:
        with patch.object(raster, "_encode_page", side_effect=OSError("encoder failed")):
            with self.assertRaisesRegex(OSError, "encoder failed"):
                self.convert(workers=2)
        self.assertFalse(self.output.exists())
        self.assert_no_temporary_files()
        self.assertFalse(any(thread.name.startswith("pdf-encode") for thread in threading.enumerate()))

    def test_write_progress_reports_activity_and_stops_on_failure(self) -> None:
        output = io.StringIO()

        def slow_write(document: pymupdf.Document, path: Path) -> None:
            path.write_bytes(b"partially written PDF")
            time.sleep(0.06)
            raise OSError("write failed")

        with pymupdf.open() as writer:
            with (
                patch.object(Pdf, "save_new", side_effect=slow_write),
                patch.object(workflow, "PROGRESS_INTERVAL_SECONDS", 0.01),
                patch.object(output, "isatty", return_value=True),
                contextlib.redirect_stdout(output),
                self.assertRaisesRegex(OSError, "write failed"),
            ):
                workflow._write_pdf_with_progress(writer, self.folder / "incomplete.pdf")
        self.assertIn("elapsed", output.getvalue())
        self.assertIn("written", output.getvalue())
        self.assertNotIn("100%", output.getvalue())
        self.assertNotIn("Final PDF written in", output.getvalue())
        self.assertFalse(any(thread.name == "pdf-write-progress" for thread in threading.enumerate()))

    def test_redirected_output_keeps_summary_without_progress_frames(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            workflow._binarize_pdf(self.source, self.output, 72, 180, 2)
        self.assertIn("Final PDF written in", output.getvalue())
        self.assertNotIn("\r", output.getvalue())
        self.assertNotIn("100%", output.getvalue())

    def test_finalization_stages_are_reported(self) -> None:
        output = io.StringIO()
        with patch.object(output, "isatty", return_value=True), contextlib.redirect_stdout(output):
            workflow._binarize_pdf(self.source, self.output, 72, 180, 2)
        for message in ("Processing pages", "Preserving document metadata and exact bookmark destinations", "Writing final PDF",
                        "Copying output:", "100%", "Cleaning up temporary files"):
            self.assertIn(message, output.getvalue())

    def test_skipped_pages_keep_original_content_and_order(self) -> None:
        self.convert(skip_pages="1,-1")
        with pymupdf.open(self.source) as source, pymupdf.open(self.output) as result:
            self.assertEqual(len(result), 3)
            for index in (0, 2):
                self.assertEqual(page_image(result, index).tobytes(), page_image(source, index).tobytes())
                self.assertEqual(result[index].read_contents(), source[index].read_contents())
                self.assertEqual(result[index].cropbox, source[index].cropbox)
                self.assertEqual(result[index].rotation, source[index].rotation)
                self.assertEqual(result[index].rect, source[index].rect)
            self.assertEqual(result[1].get_images()[0][4], 1)
            self.assertAlmostEqual(result[1].rect.width, 86)
            self.assertAlmostEqual(result[1].rect.height, 124)
            self.assertEqual(result.get_toc()[1], [2, "Nested", 2])

    def test_noncontiguous_rendered_pages_map_back_correctly(self) -> None:
        self.convert(skip_pages="2")
        with pymupdf.open(self.source) as source, pymupdf.open(self.output) as result:
            self.assertEqual(result[0].get_images()[0][4], 1)
            self.assertEqual(result[2].get_images()[0][4], 1)
            self.assertEqual(page_image(result, 1).tobytes(), page_image(source, 1).tobytes())
            self.assertEqual(result[1].rotation, 90)
            self.assertEqual(result[1].cropbox, source[1].cropbox)
            self.assertAlmostEqual(result[2].rect.width, 144)
            self.assertAlmostEqual(result[2].rect.height, 288)

    def test_all_skipped_does_not_render_or_encode(self) -> None:
        make_source(self.source, password="")
        with (
            patch.object(objects, "_render_image") as render,
            patch.object(raster, "_encode_page") as encode,
        ):
            self.convert(skip_pages="1-3")
        render.assert_not_called()
        encode.assert_not_called()
        with pymupdf.open(self.output) as result:
            self.assertFalse(result.is_encrypted)
            self.assertEqual(len(result), 3)
            self.assertEqual(page_image(result, 0).mode, "RGB")
        self.assert_no_temporary_files()

    def test_bad_skip_selection_fails_before_rendering(self) -> None:
        with patch.object(objects, "_render_image") as render:
            for selection in ("0", "4", "-4", "1-4", "bad"):
                with self.subTest(selection=selection), self.assertRaises(ValueError):
                    self.convert(skip_pages=selection)
        render.assert_not_called()
        self.assertFalse(self.output.exists())
        self.assert_no_temporary_files()

    def test_skip_prompt_retries_and_blank_keeps_covers(self) -> None:
        with patch("builtins.input", side_effect=["4", ""]) as prompt:
            self.convert(skip_pages=None)
        self.assertEqual(prompt.call_count, 2)
        with pymupdf.open(self.output) as result:
            self.assertEqual([page.get_images()[0][4] for page in result], [8, 8, 1])

    def test_skipped_links_forms_custom_metadata_and_rendered_pixels(self) -> None:
        enriched = self.folder / "enriched.pdf"
        with pymupdf.open(self.source) as document:
            for index, target in ((0, 2), (2, 0)):
                document[index].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(0, 0, 20, 20),
                                             "page": target, "to": pymupdf.Point(0, 0)})
            for index in (0, 1):
                widget = pymupdf.Widget()
                widget.field_name = f"field-{index}"
                widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
                widget.field_value = "value"
                widget.rect = pymupdf.Rect(10, 10, 40, 20)
                document[index].add_widget(widget)
            info = int(document.xref_get_key(-1, "Info")[1].split()[0])
            document.xref_set_key(info, "CustomField", "(retained)")
            document.set_xml_metadata("<metadata>retained</metadata>")
            document.save(enriched)
        self.source = enriched
        self.convert(skip_pages="1,3", dpi=144)
        with pymupdf.open(self.source) as original, pymupdf.open(self.output) as result:
            self.assertEqual(result[0].get_links()[0]["page"], 2)
            self.assertEqual(result[2].get_links()[0]["page"], 0)
            self.assertEqual(next(result[0].widgets()).field_value, "value")
            self.assertEqual(next(result[1].widgets()).field_value, "value")
            self.assertEqual(result.is_form_pdf, 2)
            info = int(result.xref_get_key(-1, "Info")[1].split()[0])
            self.assertEqual(result.xref_get_key(info, "CustomField"), ("string", "retained"))
            self.assertEqual(result.get_xml_metadata(), "<metadata>retained</metadata>")
            before = original[1].get_pixmap(dpi=144, colorspace=pymupdf.csGRAY, alpha=False)
            after = result[1].get_pixmap(dpi=144, colorspace=pymupdf.csGRAY, alpha=False)
            self.assertEqual((after.width, after.height), (before.width, before.height))
            self.assertEqual(result[1].cropbox, original[1].cropbox)
            self.assertEqual(result[1].rotation, original[1].rotation)

    def test_converted_pages_keep_native_text_and_remove_original_images(self) -> None:
        with pymupdf.open(self.source) as document:
            document[0].insert_text((10, 65), "Searchable source text")
            self.source = self.folder / "searchable.pdf"
            document.save(self.source)
        with pymupdf.open(self.source) as document:
            self.assertIn("Searchable source text", document[0].get_text())
        self.convert()
        with pymupdf.open(self.output) as result:
            self.assertIn("Searchable source text", result[0].get_text())
            image_depths = [result.xref_get_key(xref, "BitsPerComponent")[1]
                            for xref in range(1, result.xref_length())
                            if result.xref_get_key(xref, "Subtype") == ("name", "/Image")]
            self.assertEqual(image_depths, ["1", "1", "1"])

    def test_sauvola_matches_local_statistics_across_strip_boundaries(self) -> None:
        pixels = np.random.default_rng(42).integers(0, 256, (19, 23), dtype=np.uint8)
        expected = np.empty(pixels.shape, dtype=np.uint8)
        padded = np.pad(pixels.astype(np.float64), 2, mode="reflect")
        # Independent direct-neighborhood calculation, including image edges.
        for row in range(19):
            for col in range(23):
                neighborhood = padded[row:row + 5, col:col + 5]
                cutoff = neighborhood.mean() * (1 + 0.2 * (neighborhood.std() / 128 - 1))
                expected[row, col] = 255 if pixels[row, col] > cutoff else 0
        with Image.fromarray(pixels) as gray:
            for strip_rows in (1, 3, 256):
                with self.subTest(strip_rows=strip_rows), patch.object(raster, "SAUVOLA_STRIP_ROWS", strip_rows):
                    with raster._sauvola(gray, 5, 0.2) as result:
                        self.assertEqual(result.mode, "1")
                        self.assertEqual(result.convert("L").tobytes(), expected.tobytes())
        for color in (0, 255):
            with Image.new("L", (1, 1), color) as gray, raster._sauvola(gray, 31, 0.2) as result:
                self.assertEqual(result.getpixel((0, 0)), color)

    def test_sauvola_preserves_solid_rules_connectors_and_real_gaps(self) -> None:
        pixels = np.full((230, 390), 250, np.uint8)
        rng = np.random.default_rng(322)
        for x, y, width, height in ((34, 40, 110, 32), (170, 40, 110, 32), (34, 148, 246, 32),
                                    (322, 35, 32, 150)):
            pixels[y:y + height, x:x + width] = rng.normal(145, 10, (height, width)).clip(112, 178)
        pixels[55:57, :34] = 100
        pixels[157:171, 140:155] = 255
        with Image.fromarray(pixels) as source:
            for scale in (1, 2, 4):
                processing = engine_settings._Processing(mode=engine_settings._BinarizeMode.SAUVOLA,
                    supersampling=scale, levels=scale > 1, black_point=50, white_point=240, sharpen=scale == 4)
                with self.subTest(scale=scale), raster._threshold_image(source, 180, processing) as output:
                    self.assertEqual(output.mode, "1")
                    white = np.asarray(output)
                    for x, y in ((90, 55), (208, 55), (80, 163), (230, 163), (338, 84)):
                        center = white[y - 7:y + 7, x - 7:x + 7]
                        self.assertFalse(center.any(), (x, y))
                    self.assertTrue(white[40:72, 148:166].all())
                    self.assertTrue(white[159:169, 142:153].all())
                    self.assertFalse(white[55, 20])

    def test_sauvola_restores_faded_rules_by_contrast_with_the_paper(self) -> None:
        pixels = np.full((170, 240), 252, np.uint8)
        rng = np.random.default_rng(129)
        for x, tone in ((25, 185), (110, 120)):
            pixels[34:58, x:x + 70] = rng.normal(tone, 9, (24, 70)).clip(tone - 25, tone + 25)
        pixels[90:150] = 211
        pixels[108:132, 25:180] = 185
        processing = engine_settings._Processing(mode=engine_settings._BinarizeMode.SAUVOLA)
        with (Image.fromarray(pixels) as source, raster._threshold_image(source, 180, processing) as result,
              raster._sauvola(source, 31, .2) as baseline):
            white = np.asarray(result)
            self.assertFalse(white[39:53, 31:89].any())
            self.assertFalse(white[39:53, 116:174].any())
            self.assertTrue(white[34:58, 97:108].all())
            np.testing.assert_array_equal(white[90:], np.asarray(baseline)[90:])

    def test_rule_repair_leaves_lettering_shading_and_fixed_threshold_alone(self) -> None:
        with Image.new("L", (380, 330), 255) as source:
            draw = ImageDraw.Draw(source)
            draw.rectangle((20, 30, 360, 75), fill=145)
            draw.rectangle((180, 42, 190, 60), fill=40)
            draw.rectangle((20, 100, 360, 140), fill=215)
            draw.rectangle((20, 165, 360, 222), outline=105, width=3)
            draw.rectangle((20, 250, 360, 295), fill=130)
            for x in range(135, 255, 35):
                draw.rectangle((x, 265, x + 16, 270), fill=240)
            processing = engine_settings._Processing(mode=engine_settings._BinarizeMode.SAUVOLA)
            with (raster._sauvola(source, 31, .2) as baseline,
                  raster._threshold_image(source, 180, processing) as result):
                self.assertEqual(result.tobytes(), baseline.tobytes())
            draw.rectangle((20, 30, 360, 75), fill=145)
            with raster._threshold_image(source, 120, engine_settings.DEFAULT_PROCESSING) as fixed:
                self.assertEqual(fixed.getpixel((90, 55)), 255)

    def test_sharpening_is_off_by_default_and_can_retain_a_faint_stroke(self) -> None:
        with Image.new("L", (21, 21), 255) as gray:
            ImageDraw.Draw(gray).line((10, 2, 10, 18), fill=190)
            with raster._threshold_image(gray, 180, engine_settings.DEFAULT_PROCESSING) as result:
                self.assertEqual(set(result.convert("L").tobytes()), {255})
            with raster._threshold_image(gray, 180, engine_settings._Processing(sharpen=True)) as result:
                self.assertEqual(result.getpixel((10, 10)), 0)
                self.assertEqual(result.getpixel((0, 0)), 255)
            self.assertEqual(gray.getpixel((10, 10)), 190)

    def test_preview_matches_full_conversion_and_renders_only_one_page(self) -> None:
        original = self.source.read_bytes()
        for mode in engine_settings._BinarizeMode:
            for sharpen, supersampling in ((False, 1), (True, 1), (False, 2), (True, 2)):
                processing = engine_settings._Processing(mode=mode, sharpen=sharpen, supersampling=supersampling,
                                             levels=supersampling > 1, black_point=110, white_point=250)
                full = self.folder / f"full-{mode}-{sharpen}-{supersampling}.pdf"
                with contextlib.redirect_stdout(io.StringIO()):
                    workflow._binarize_pdf(self.source, full, 144, 180, 2, processing=processing)
                for page_number, index in ((2, 1), (-1, 2)):
                    preview = self.folder / f"preview-{mode}-{sharpen}-{supersampling}-{index}.pdf"
                    with (
                        self.subTest(mode=mode, sharpen=sharpen, supersampling=supersampling, page=page_number),
                        patch.object(objects, "_render_image", wraps=objects._render_image) as render,
                        contextlib.redirect_stdout(io.StringIO()),
                    ):
                        workflow._preview_pdf(self.source, preview, page_number, 144, 180, processing)
                    self.assertEqual(render.call_count, 1)
                    self.assertGreater(render.call_args.args[1], 0)
                    with pymupdf.open(preview) as result, pymupdf.open(full) as complete:
                        self.assertEqual(len(result), 1)
                        self.assertEqual(result.get_toc(), [])
                        self.assertEqual(result[0].rect, complete[index].rect)
                        self.assertEqual(result[0].get_images()[0][4], 1)
                        self.assertEqual(result[0].rotation, complete[index].rotation)
                        self.assertEqual(result[0].cropbox, complete[index].cropbox)
                        self.assertEqual(page_image(result, 0).tobytes(), page_image(complete, index).tobytes())
        self.assertEqual(self.source.read_bytes(), original)
        self.assert_no_temporary_files()

    def test_preview_password_failure_and_existing_output_protection(self) -> None:
        make_source(self.source, password="secret", aes=True)
        original = self.source.read_bytes()
        with patch.object(Input, "input_password", return_value="secret"), contextlib.redirect_stdout(io.StringIO()):
            workflow._preview_pdf(self.source, self.output, -1, 72, 180)
            for output in (self.source, self.output):
                with self.assertRaises(FileExistsError):
                    workflow._preview_pdf(self.source, output, 1, 72, 180)
            with patch.object(objects, "_render_image") as render:
                for page in (0, 4, -4):
                    with self.assertRaises(ValueError):
                        workflow._preview_pdf(self.source, self.folder / "invalid.pdf", page, 72, 180)
                render.assert_not_called()
            with patch.object(raster, "_encode_page", side_effect=RuntimeError("test failure")):
                with self.assertRaises(RuntimeError):
                    workflow._preview_pdf(self.source, self.folder / "failed.pdf", 1, 72, 180)
        self.assertFalse((self.folder / "invalid.pdf").exists())
        self.assertFalse((self.folder / "failed.pdf").exists())
        self.assertEqual(self.source.read_bytes(), original)
        self.assert_no_temporary_files()

    def test_invalid_processing_is_rejected_before_rendering(self) -> None:
        invalid = [
            engine_settings._Processing(window=30), engine_settings._Processing(window=1),
            engine_settings._Processing(k=float("nan")), engine_settings._Processing(k=0),
            engine_settings._Processing(sharpen_radius=0), engine_settings._Processing(sharpen_percent=0),
            engine_settings._Processing(black_point=-1), engine_settings._Processing(black_point=255),
            engine_settings._Processing(white_point=0), engine_settings._Processing(white_point=256),
            engine_settings._Processing(supersampling=0), engine_settings._Processing(supersampling=5),
        ]
        with patch.object(objects, "_render_image") as render:
            for processing in invalid:
                with self.subTest(processing=processing), self.assertRaises(ValueError):
                    workflow._preview_pdf(self.source, self.output, 1, 72, 180, processing)
            render.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_sauvola_serial_parallel_results_match(self) -> None:
        processing = engine_settings._Processing(mode=engine_settings._BinarizeMode.SAUVOLA, sharpen=True,
                                     levels=True, black_point=110, white_point=250, supersampling=2)
        second = self.folder / "parallel.pdf"
        with contextlib.redirect_stdout(io.StringIO()):
            workflow._binarize_pdf(self.source, self.output, 72, 180, 1, processing=processing)
            workflow._binarize_pdf(self.source, second, 72, 180, 3, processing=processing)
        with pymupdf.open(self.output) as serial, pymupdf.open(second) as parallel:
            for index in range(3):
                self.assertEqual(page_image(serial, index).tobytes(), page_image(parallel, index).tobytes())

    def test_levels_mapping_identity_disabled_and_source_preservation(self) -> None:
        with Image.frombytes("L", (256, 1), bytes(range(256))) as gray:
            original = gray.tobytes()
            for mode in engine_settings._BinarizeMode:
                with raster._threshold_image(gray, 128, engine_settings._Processing(mode=mode)) as baseline:
                    for processing in (
                        engine_settings._Processing(mode=mode, levels=True),
                        engine_settings._Processing(mode=mode, levels=False, black_point=110, white_point=250),
                    ):
                        with raster._threshold_image(gray, 128, processing) as result:
                            self.assertEqual(result.tobytes(), baseline.tobytes())
            # Linear 110..250 levels cross fixed threshold 128 at source value 180.
            with raster._threshold_image(gray, 128, engine_settings._Processing(
                levels=True, black_point=110, white_point=250,
            )) as result:
                self.assertEqual(result.convert("L").tobytes(), bytes([0] * 180 + [255] * 76))
            self.assertEqual(gray.tobytes(), original)

    def test_supersampling_votes_on_aligned_blocks_without_dithering(self) -> None:
        values = np.random.default_rng(42).integers(0, 256, (23, 73), dtype=np.uint8)
        with Image.fromarray(values) as image:
            for n in (2, 3, 4):
                config = engine_settings._Processing(supersampling=n)
                with (self.subTest(factor=n),
                      image.resize((73 * n, 23 * n), Image.Resampling.LANCZOS) as high,
                      raster._threshold_image(image, 128, config) as low):
                    votes = (np.asarray(high) >= 128).reshape(23, n, 73, n).sum(axis=(1, 3)) * 2
                    expected = np.where(votes == n * n, values >= 128, votes > n * n)
                    self.assertTrue(np.any(expected != (values >= 128)))
                    self.assertEqual(low.mode, "1")
                    np.testing.assert_array_equal(np.asarray(low), expected)

    def test_texture_smoothing_protects_paper_and_dark_lines(self) -> None:
        pixels = np.full((96, 200), 255, np.uint8)
        pixels[:, :96] = np.random.default_rng(1).integers(132, 201, (96, 96), dtype=np.uint8)
        pixels[:, 148] = 0
        config = engine_settings._Processing(smooth_texture=True)
        with Image.fromarray(pixels) as image, raster._threshold_image(image, 180, config) as result:
            white = np.asarray(result)
            self.assertLess(np.count_nonzero(white[:, :96]), np.count_nonzero(pixels[:, :96] >= 180) // 2)
            np.testing.assert_array_equal(white[:, 96:], pixels[:, 96:] >= 180)
        with (patch.object(raster, "_smooth_texture") as smooth, Image.fromarray(pixels) as image,
              raster._threshold_image(image, 180, engine_settings._Processing(
                  mode=engine_settings._BinarizeMode.SAUVOLA, smooth_texture=True))):
            smooth.assert_not_called()

    def test_lossless_comparison_only_runs_on_automatic_export(self) -> None:
        config = engine_settings._Processing(try_jbig2=True)
        with patch.object(raster.jbig2, "encode", return_value=None) as encode:
            raster._encode_page(Image.new("L", (40, 40)), 72, 180, config, optimize_crops=False)
            raster._encode_page(Image.new("L", (40, 40)), 72, 180, engine_settings._Processing(
                try_jbig2=True, binary_codec=image_stream.BitonalCodec.FLATE))
            encode.assert_not_called()
            page = raster._encode_page(Image.new("L", (40, 40)), 72, 180, config)
            encode.assert_called_once()
            self.assertIsNone(page.candidate)
            self.assertEqual(page.base.bits, 1)

    def test_supersampling_keeps_page_and_output_grid(self) -> None:
        for scale in (1, 2, 3, 4):
            with self.subTest(scale=scale):
                encoded = raster._encode_page(Image.new("L", (144, 72), 255), 72, 180,
                                           engine_settings._Processing(supersampling=scale))
                with pymupdf.open(stream=regions._assemble(encoded), filetype="pdf") as result:
                    self.assertEqual(result[0].rect, pymupdf.Rect(0, 0, 144, 72))
                    self.assertEqual(page_image(result, 0).size, (144, 72))

    def test_equal_or_reversed_levels_fail_before_rendering(self) -> None:
        with patch.object(objects, "_render_image") as render:
            for black, white in ((110, 110), (250, 110)):
                with self.subTest(black=black, white=white), self.assertRaises(ValueError):
                    workflow._preview_pdf(self.source, self.output, 1, 72, 180,
                                     engine_settings._Processing(levels=True, black_point=black, white_point=white))
            render.assert_not_called()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
