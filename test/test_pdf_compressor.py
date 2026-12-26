"""Batch PDF image compression, resource equivalence and worker-backed GUI checks."""

from io import BytesIO
import os
from pathlib import Path
import random
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
import pymupdf
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools/document-processing"
sys.path[:0] = [str(TOOLS), str(ROOT)]
from _pdf_tools import load_pdf_module

load_pdf_module("compressor.app")
from personal_pdf_tools.common.task_control import TaskControl
from personal_pdf_tools.common.batch_window import Column
from personal_pdf_tools.compressor.app import Column as CompressionColumn, CompressorWindow
from personal_pdf_tools.common.batch_destinations import ConflictAction, renamed_output
from personal_pdf_tools.compressor.engine import compress_object_metadata, max_dpi, optimize
from personal_pdf_tools.compressor.worker import run
from utils import Console, Pdf
from utils.qt_styles import theme_text_color
from utils.qt_widgets import configure_qt_application


def sample(path: Path, *, masked: bool = False) -> None:
    """Build distinct image objects with the same samples at two placement sizes."""
    image = Image.frombytes("RGB", (256, 256), random.Random(12).randbytes(256 * 256 * 3))
    encoded = BytesIO()
    image.save(encoded, format="PNG")
    with pymupdf.open() as doc:
        for i, width in enumerate((144, 36)):
            page = doc.new_page()
            page.insert_text((20, 200), "Searchable OCR text", render_mode=3)
            page.draw_line((10, 180), (180, 180))
            xref = page.insert_image(pymupdf.Rect(0, 0, width, width), stream=encoded.getvalue())
            # Keep the fixture at exactly 128/512 DPI. PyMuPDF 2.1 rounds a 36 pt placement to 35.99872 pt.
            name = page.get_images()[0][7]
            placement = f"q\n{width} 0 0 {width} 0 {page.rect.height - width:g} cm\n/{name} Do\nQ\n"
            doc.update_stream(page.get_contents()[-1], placement.encode("ascii"))
            if i:
                clone = doc.get_new_xref()
                doc.update_object(clone, "<<>>")
                doc.xref_copy(xref, clone)
                resources = int(doc.xref_get_key(page.xref, "Resources")[1].split()[0])
                doc.xref_set_key(resources, f"XObject/{name}", f"{clone} 0 R")
                xref = clone
            if masked:
                mask = doc.get_new_xref()
                doc.update_object(mask, "<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
                                        "/ColorSpace /DeviceGray /BitsPerComponent 8 >>")
                doc.update_stream(mask, bytes([i * 255]))
                doc.xref_set_key(xref, "SMask", f"{mask} 0 R")
        doc.set_toc([[1, "Contents", 1]])
        doc.save(path)


class CompressorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.folder / "input.pdf"
        sample(self.source)

    def test_dpi_duplicate_policy_and_preserved_page_content(self) -> None:
        for merge in (False, True):
            with self.subTest(merge=merge), Pdf.open_document(self.source) as (doc, _):
                streams = [page.read_contents() for page in doc]
                self.assertEqual(max_dpi(doc, TaskControl()), 512)
                result = optimize(doc, TaskControl(), 72, 80, merge)
                self.assertEqual(result.merged, int(merge))
                self.assertEqual(result.rewritten, 1 if merge else 2)
                output = self.folder / f"{merge}.pdf"
                Pdf.save_new(doc, output, compact=False)
            with Pdf.open_document(output) as (doc, _):
                images = [page.get_images()[0] for page in doc]
                self.assertEqual(images[0][0] == images[1][0], merge)
                self.assertEqual([im[2] for im in images], [144, 144])
                self.assertEqual([page.read_contents() for page in doc], streams)
                self.assertEqual(doc.get_toc(), [[1, "Contents", 1]])
                self.assertTrue(all("Searchable OCR text" in page.get_text() for page in doc))

    def test_masked_images_keep_distinct_transparency(self) -> None:
        path = self.folder / "masked.pdf"
        sample(path, masked=True)
        with Pdf.open_document(path) as (doc, _):
            for page in doc:
                doc.xref_set_key(page.get_images()[0][0], "Name", "/Photo")
            before = [page.get_pixmap().samples for page in doc]
            result = optimize(doc, TaskControl(), 72, 70, True, grayscale=True)
            self.assertEqual((result.rewritten, result.merged), (0, 0))
            self.assertEqual(before, [page.get_pixmap().samples for page in doc])
            self.assertNotEqual(*before)

    def test_bitonal_and_stencil_preserve_depth_and_never_upscale(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=200)
            width, height = 319, 1800
            row = bytes([255, 0, 1, 128, 17]) * 8
            desc = f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} /BitsPerComponent 1"
            scan = Pdf.new_object(doc, desc + " /ColorSpace /DeviceGray >>")
            mask = Pdf.new_object(doc, desc + " /ImageMask true >>")
            for xref in (scan, mask):
                doc.update_stream(xref, row * height, compress=False)
            doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Scan {scan} 0 R /Mask {mask} 0 R >> >>")
            page.set_contents(Pdf.new_object(doc, data=b"q 90 0 0 180 0 0 cm /Scan Do Q q 90 0 0 180 100 0 cm /Mask Do Q"))
            self.assertEqual(optimize(doc, TaskControl(), 9600, 1, False).rewritten, 0)
            result = optimize(doc, TaskControl(), 128, 1, False, grayscale=True)
            self.assertEqual(result.rewritten, 2)
            size = (160, round(height * 160 / width))
            expected = Image.frombytes("1", (width, height), row * height).convert("L").resize(
                size, Image.Resampling.LANCZOS).convert("1", dither=Image.Dither.NONE)
            output = self.folder / "one-bit.pdf"
            Pdf.save_new(doc, output, compact=False, deflate=False)
        with Pdf.open_document(output, interactive=False) as (after, _):
            for image in after[0].get_images():
                self.assertEqual(image[2:5], (*size, 1))
                self.assertEqual(after.xref_stream_raw(image[0]), expected.tobytes())
                self.assertEqual(after.xref_get_key(image[0], "Filter")[0], "null")
                self.assertEqual(after.xref_get_key(image[0], "ImageMask")[1] == "true", image[7] == "Mask")

    def test_below_target_keeps_original_pixels_at_both_placements(self) -> None:
        # One copy is placed at 128 DPI, the other at 512 DPI. When merged,
        # the larger placement sets the required resolution for the shared image.
        for quality, expected_filter in ((50, "/DCTDecode"), (100, None)):
            with self.subTest(quality=quality), Pdf.open_document(self.source) as (doc, _):
                first = doc[0].get_images()[0][0]
                original_filter = doc.xref_get_key(first, "Filter")[1]
                original_bytes = doc.xref_stream_raw(first)
                optimize(doc, TaskControl(), 300, quality, True)
                for page in (doc[0], doc[1]):
                    xref, _, width, height, *_ = page.get_images()[0]
                    self.assertEqual((width, height), (256, 256))
                    self.assertEqual(doc.xref_get_key(xref, "Filter")[1], expected_filter or original_filter)
                if quality == 100:
                    self.assertEqual(doc.xref_stream_raw(first), original_bytes)

    def test_jpeg_quality_below_target_and_lossless_line_art(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page()
            photo = Image.frombytes("RGB", (200, 200), random.Random(8).randbytes(120_000))
            with BytesIO() as stream:
                photo.save(stream, format="JPEG", quality=95)
                jpeg = page.insert_image(pymupdf.Rect(0, 0, 144, 144), stream=stream.getvalue())
            doc.xref_set_key(jpeg, "Name", "/I91")
            art = Image.new("RGB", (256, 256), "red")
            for x in range(0, 256, 4):
                art.paste("black", (x, 0, x+1, 256))
            with BytesIO() as stream:
                art.save(stream, format="PNG")
                line_art = page.insert_image(pymupdf.Rect(0, 150, 36, 186), stream=stream.getvalue())
            before = doc.xref_stream_raw(jpeg)
            optimize(doc, TaskControl(), 300, 50, False)
            images = {im[0]: im[2:4] for im in page.get_images()}
            self.assertEqual(images[jpeg], (200, 200))  # 100 DPI before and after.
            after = doc.xref_stream_raw(jpeg)
            assert before and after
            self.assertLess(len(after), len(before))
            self.assertEqual(doc.xref_get_key(jpeg, "Name"), ("name", "/I91"))
            self.assertEqual(images[line_art], (150, 150))
            self.assertEqual(doc.xref_get_key(line_art, "Filter")[1], "/FlateDecode")

    def test_image_names_remain_distinct_and_unknown_keys_still_block_rewriting(self) -> None:
        with Pdf.open_document(self.source) as (doc, _):
            first, second = (p.get_images()[0][0] for p in doc)
            doc.xref_set_key(first, "Name", "/I1")
            doc.xref_set_key(second, "Name", "/I2")
            result = optimize(doc, TaskControl(), 72, 50, True)
            self.assertEqual((result.rewritten, result.merged), (2, 0))
            self.assertEqual([doc.xref_get_key(p.get_images()[0][0], "Name")[1] for p in doc], ["/I1", "/I2"])
            doc.xref_set_key(first, "PrivateData", "true")
            original = doc.xref_stream_raw(first)
            optimize(doc, TaskControl(), 36, 10, True)
            self.assertEqual(doc.xref_stream_raw(first), original)

    def test_grayscale_is_opt_in_and_independent_of_downsampling_and_jpeg(self) -> None:
        with Pdf.open_document(self.source) as (source, _):
            pix = pymupdf.Pixmap(source, source[0].get_images()[0][0])
            expected = Image.frombytes("RGB", (256, 256), pix.samples).convert("L").tobytes()
            contents = [page.read_contents() for page in source]
        for gray, jpeg in ((False, True), (True, False), (True, True)):
            with self.subTest(gray=gray, jpeg=jpeg):
                output = self.folder / f"gray-{gray}-{jpeg}.pdf"
                request = dict(path=str(self.source), output=str(output), operation="export", dpi=600, quality=50,
                               deduplicate=True, jpeg_for_lossless=jpeg, compress_non_images=False)
                if gray:
                    request["grayscale"] = True
                self.assertEqual(run(request, lambda _: None)["kind"], "exported")
                with Pdf.open_document(output) as (doc, _):
                    self.assertEqual([page.read_contents() for page in doc], contents)
                    first, second = (page.get_images()[0] for page in doc)
                    self.assertEqual(first[0], second[0])
                    self.assertEqual(first[2:5], (256, 256, 8))
                    self.assertEqual(first[8], "DCTDecode" if jpeg else "FlateDecode")
                    pix = pymupdf.Pixmap(doc, first[0])
                    self.assertEqual(pix.n, 1 if gray else 3)
                    if gray:
                        self.assertEqual(doc.xref_get_key(first[0], "ColorSpace")[1], "/DeviceGray")
                    if not jpeg:
                        self.assertEqual(pix.samples, expected)

    def test_grayscale_jpeg_changes_color_space_only_when_smaller(self) -> None:
        photo = Image.frombytes("RGB", (256, 256), random.Random(23).randbytes(256 * 256 * 3))
        for source_quality, target_quality, accepted in ((95, 50, True), (5, 100, False)):
            with self.subTest(accepted=accepted), pymupdf.open() as doc, BytesIO() as stream:
                photo.save(stream, format="JPEG", quality=source_quality)
                page = doc.new_page()
                xref = page.insert_image(pymupdf.Rect(0, 0, 144, 144), stream=stream.getvalue())
                doc.xref_set_key(xref, "Name", "/Photo")
                original = doc.xref_object(xref), doc.xref_stream_raw(xref)
                result = optimize(doc, TaskControl(), 350, target_quality, False, grayscale=True)
                self.assertEqual(result.rewritten, int(accepted))
                if accepted:
                    self.assertEqual(doc.xref_get_key(xref, "Name")[1], "/Photo")
                    self.assertEqual(doc.xref_get_key(xref, "ColorSpace")[1], "/DeviceGray")
                    payload = doc.xref_stream_raw(xref)
                    assert payload is not None
                    with Image.open(BytesIO(payload)) as encoded:
                        self.assertEqual(encoded.mode, "L")
                else:
                    self.assertEqual((doc.xref_object(xref), doc.xref_stream_raw(xref)), original)

    def test_non_image_option_shares_font_programs_without_merging_fonts(self) -> None:
        path, output = self.folder / "fonts.pdf", self.folder / "shared.pdf"
        with pymupdf.open() as src, pymupdf.open() as doc:
            page = src.new_page()
            page.insert_font(fontname="Embedded", fontbuffer=pymupdf.Font("helv").buffer)
            page.insert_text((36, 72), "Searchable text", fontname="Embedded")
            for _ in range(2):
                doc.insert_pdf(src)
            Pdf.save_new(doc, path, compact=False)

        def programs(document: pymupdf.Document) -> dict[int, str]:
            return {xref: document.xref_get_key(xref, "FontFile3")[1]
                    for xref in range(1, document.xref_length())
                    if document.xref_get_key(xref, "Type")[1] == "/FontDescriptor"}

        with Pdf.open_document(path) as (before, _):
            self.assertEqual(len(set(programs(before).values())), 2)
            pages = [(p.get_text(), p.get_pixmap().digest) for p in before]
        request = dict(path=str(path), output=str(output), operation="export", dpi=350, quality=50, deduplicate=False)
        self.assertEqual(run({**request, "compress_non_images": False}, lambda _: None)["kind"], "unchanged")
        self.assertFalse(output.exists())
        self.assertEqual(run(request, lambda _: None)["kind"], "exported")
        self.assertLess(output.stat().st_size, path.stat().st_size)
        with Pdf.open_document(output) as (after, _):
            refs = programs(after)
            self.assertEqual(len(refs), 2)
            self.assertEqual(len(set(refs.values())), 1)
            self.assertEqual([(p.get_text(), p.get_pixmap().digest) for p in after], pages)

    def test_font_program_identity_requires_matching_slot_dictionary_and_bytes(self) -> None:
        with pymupdf.open() as doc:
            doc.new_page()

            def program(data: bytes, length: int = 4) -> int:
                return Pdf.new_object(doc, f"<< /Length1 {length} >>", data)

            original = program(b"ABCD")
            different = program(b"ABCE")
            other_length = program(b"ABCD", 3)
            other_slot = program(b"ABCD")
            duplicate = program(b"ABCD")
            descriptors = []
            for xref in (original, different, other_length):
                descriptors.append(Pdf.new_object(doc, f"<< /Type /FontDescriptor /FontFile2 {xref} 0 R >>"))
            separate = Pdf.new_object(doc, f"<< /Type /FontDescriptor /FontFile {other_slot} 0 R >>")
            inline = Pdf.new_object(doc, f"<< /Type /Font /FontDescriptor << /FontFile2 {duplicate} 0 R >> >>")
            compress_object_metadata(doc, TaskControl())
            for owner, expected in zip(descriptors, (original, different, other_length), strict=True):
                self.assertEqual(doc.xref_get_key(owner, "FontFile2")[1], f"{expected} 0 R")
            self.assertEqual(doc.xref_get_key(separate, "FontFile")[1], f"{other_slot} 0 R")
            self.assertEqual(doc.xref_get_key(inline, "FontDescriptor/FontFile2")[1], f"{original} 0 R")

    def test_object_metadata_round_trip(self) -> None:
        packet = b"<metadata>" + b"<tag>sample</tag>" * 200 + b"</metadata>"
        with Pdf.open_document(self.source) as (doc, _):
            doc.set_xml_metadata("<metadata>catalog</metadata>")
            obj = Pdf.new_object(doc, "<< /Type /Metadata /Subtype /XML >>")
            doc.update_stream(obj, packet, compress=False)
            page = doc[0]
            doc.xref_set_key(page.xref, "Metadata", f"{obj} 0 R")
            compress_object_metadata(doc, TaskControl())
            out = self.folder / "metadata.pdf"
            Pdf.save_new(doc, out, compact=False)
        with Pdf.open_document(out) as (doc, _):
            xref = int(doc.xref_get_key(doc[0].xref, "Metadata")[1].split()[0])
            self.assertEqual(doc.xref_get_key(xref, "Filter")[1], "/FlateDecode")
            self.assertEqual(doc.xref_stream(xref), packet)
            self.assertEqual(doc.get_xml_metadata(), "<metadata>catalog</metadata>")

    def test_pixel_hash_matches_different_encodings(self) -> None:
        with Pdf.open_document(self.source) as (doc, _):
            first, second = (page.get_images()[0][0] for page in doc)
            pixels = doc.xref_stream(first)
            assert pixels is not None
            doc.update_stream(first, pixels, compress=False)
            doc.update_stream(second, zlib.compress(pixels, 1), compress=False)
            doc.xref_set_key(second, "Filter", "/FlateDecode")
            self.assertNotEqual(doc.xref_stream_raw(first), doc.xref_stream_raw(second))
            result = optimize(doc, TaskControl(), 9600, 100, True)
            self.assertEqual((result.rewritten, result.merged), (0, 1))

    def test_nested_form_resources(self) -> None:
        with Pdf.open_document(self.source) as (source, _), pymupdf.open() as nested:
            for index in range(2):
                page = nested.new_page()
                page.show_pdf_page(page.rect, source, index)
            result = optimize(nested, TaskControl(), 72, 80, True)
            self.assertEqual(result.merged, 1)
            self.assertEqual(nested[0].get_images()[0][0], nested[1].get_images()[0][0])

    def test_size_guard_and_output_collision(self) -> None:
        output = self.folder / "out.pdf"
        output.write_bytes(b"occupied")
        request = dict(operation="export", path=str(self.source), output=str(output), dpi=72, quality=80,
                       deduplicate=True)
        reply = run(request, lambda _: None)
        self.assertEqual(reply["kind"], "collision")
        self.assertEqual(output.read_bytes(), b"occupied")
        reply = run({**request, "overwrite": True}, lambda _: None)
        self.assertEqual(reply["kind"], "exported")
        self.assertEqual(Path(str(reply["output"])), output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF"))
        with self.assertRaisesRegex(ValueError, "source PDF"):
            run({**request, "overwrite": True, "output": str(self.source)}, lambda _: None)
        empty = self.folder / "text.pdf"
        with pymupdf.open() as doc:
            doc.new_page().insert_text((20, 50), "Text only")
            doc.save(empty)
        self.assertEqual(run({**request, "path": str(empty)}, lambda _: None)["kind"], "unchanged")
        self.assertIsNone(run({"operation": "scan", "path": str(empty)}, lambda _: None)["dpi"])

    def test_batch_names_and_explicit_compression_over_the_source(self) -> None:
        from personal_pdf_tools.common.batch_destinations import choose_destinations
        from personal_pdf_tools.common.worker_io import run_output
        application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        parent = QtWidgets.QWidget()
        duplicate = self.folder / "other" / self.source.name
        with patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(self.folder)), \
                patch("personal_pdf_tools.common.batch_destinations.remember_directory"):
            plan = choose_destinations(parent, [self.source, duplicate], "compressed")
        self.assertEqual([p.name for p in plan.values()], ["input_compressed.pdf", "input_compressed_2.pdf"])
        initial = self.source.stat().st_size
        reply = run_output({"operation": "export", "path": str(self.source), "output": str(self.source),
                            "overwrite": "replace-open-source", "dpi": 72, "quality": 80, "deduplicate": True},
                           lambda request: run(request, lambda _: None))
        self.assertTrue(reply["source_replaced"])
        self.assertLess(self.source.stat().st_size, initial)
        with Pdf.open_document(self.source, interactive=False) as (doc, _):
            self.assertEqual(doc.page_count, 2)

    def test_independent_compression_options(self) -> None:
        source = self.folder / "options.pdf"
        packet = b"<metadata>" + b"<tag>sample</tag>" * 300 + b"</metadata>"
        with Pdf.open_document(self.source) as (doc, _):
            page = doc[0]
            content = page.read_contents() + b"\n% padding\n" * 1000
            stream = Pdf.new_object(doc)
            doc.update_stream(stream, content, compress=False)
            page.set_contents(stream)
            metadata = Pdf.new_object(doc, "<< /Type /Metadata /Subtype /XML >>")
            doc.update_stream(metadata, packet, compress=False)
            doc.xref_set_key(page.xref, "Metadata", f"{metadata} 0 R")
            doc.save(source)
        for jpeg in (False, True):
            for non_images in (False, True):
                with self.subTest(jpeg=jpeg, non_images=non_images):
                    reply = run({"operation": "export", "path": str(source), "output": str(self.folder / f"{jpeg}-{non_images}.pdf"),
                                 "dpi": 72, "quality": 50, "deduplicate": True,
                                 "jpeg_for_lossless": jpeg, "compress_non_images": non_images}, lambda _: None)
                    self.assertEqual(reply["kind"], "exported")
                    with Pdf.open_document(Path(str(reply["output"]))) as (out, _):
                        page = out[0]
                        image = page.get_images()[0]
                        self.assertEqual(image[2:4], (144, 144))
                        self.assertEqual(image[8], "DCTDecode" if jpeg else "FlateDecode")
                        meta = int(out.xref_get_key(page.xref, "Metadata")[1].split()[0])
                        self.assertEqual(out.xref_stream(meta), packet)
                        self.assertEqual(page.read_contents(), content)
                        for obj in (meta, page.get_contents()[0]):
                            self.assertEqual(out.xref_get_key(obj, "Filter")[1], "/FlateDecode" if non_images else "null")

    def test_password_retry(self) -> None:
        locked = self.folder / "locked.pdf"
        with Pdf.open_document(self.source) as (doc, _):
            doc.save(locked, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="reader")
        req = {"operation": "scan", "path": str(locked)}
        self.assertEqual(run(req, lambda _: None)["kind"], "password")
        self.assertEqual(run({**req, "password": "wrong"}, lambda _: None)["kind"], "password")
        self.assertEqual(run({**req, "password": "reader"}, lambda _: None)["dpi"], 512)

    def test_cancel_destination_and_protect_listed_input(self) -> None:
        application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        configure_qt_application(application)
        window = CompressorWindow(TOOLS / "pdf-compressor.py")
        self.addCleanup(window.close)
        second = self.folder / "second.pdf"
        second.write_bytes(self.source.read_bytes())
        with patch("personal_pdf_tools.common.batch_window.remember_directory"):
            window.add_path(self.source)
            window.add_path(second)
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=("", "")), \
                patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=""), \
                patch.object(window.runner, "start") as start:
            window._start("export", [self.source])
            window._start("export")
            start.assert_not_called()
            self.assertTrue(all(row.text(window.status_column) == "Ready" for row in window.rows.values()))

        window.destinations = {self.source: second, second: self.folder / "result.pdf"}
        window.conflict_action = ConflictAction.REPLACE
        replace_enabled: list[bool] = []

        def skip_protected() -> None:
            box = application.activeModalWidget()
            assert isinstance(box, QtWidgets.QMessageBox)
            buttons = {button.text(): button for button in box.buttons()}
            replace_enabled.append(buttons["Overwrite"].isEnabled())
            box.checkBox().setChecked(True)
            buttons["Skip"].click()

        QtCore.QTimer.singleShot(0, skip_protected)
        self.assertFalse(window._prepare_output(self.source))
        self.assertEqual(replace_enabled, [False])
        self.assertEqual(window.conflict_action, ConflictAction.SKIP)

    def test_checks_follow_file_order_across_add_remove_and_clear(self) -> None:
        application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        configure_qt_application(application)
        window = CompressorWindow(TOOLS / "pdf-compressor.py")
        self.addCleanup(window.close)
        paths = [self.folder / f"{i}.pdf" for i in range(5)]
        for path in paths:
            path.touch()
        with patch("personal_pdf_tools.common.batch_window.remember_directory"):
            window.add_paths(paths[:4])
            with patch.object(window, "_selected", side_effect=AssertionError("Unexpected selection scan")):
                for index in (3, 1):
                    window.rows[paths[index]].setCheckState(Column.FILE, QtCore.Qt.CheckState.Checked)
            self.assertEqual(window._selected(), [paths[1], paths[3]])
            window.ui.remove.click()
            self.assertEqual(list(window.rows), [paths[0], paths[2]])
            self.assertFalse(window.ui.export_selected.isEnabled())
            window.ui.select_all.click()
            window.add_path(paths[4])
            self.assertEqual(window._selected(), [paths[0], paths[2]])
            self.assertTrue(window.ui.select_all.isEnabled())
            window.ui.deselect_all.click()
            self.assertFalse(window._selected())
            window.ui.select_all.click()
            window.ui.remove_all.click()
            self.assertFalse(window.rows)
            self.assertFalse(window._selected())
            self.assertEqual(window.ui.files.topLevelItemCount(), 0)
            window.add_path(paths[1])
            self.assertFalse(window.ui.export_selected.isEnabled())

    def test_narrow_options_scroll_horizontally_and_keep_choices(self) -> None:
        application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        assert isinstance(application, QtWidgets.QApplication)
        configure_qt_application(application)
        window = CompressorWindow(TOOLS / "pdf-compressor.py")
        self.addCleanup(window.close)
        ui = window.options
        scroll = ui.optionsScroll
        bar = scroll.horizontalScrollBar()
        window.show()
        application.processEvents()
        ui.gray_bits.setCurrentIndex(ui.gray_bits.findData(4))
        ui.dither.setChecked(True)
        ui.grayscale.setChecked(True)
        expected = window._options()
        # Exercise the settings pane independently of the file list's own minimum width.
        for narrow in (True, False, True, False):
            width = ui.optionsPanel.minimumSizeHint().width()
            scroll.setFixedWidth(width - ui.dither.sizeHint().width() // 2 if narrow else width)
            application.processEvents()
            self.assertEqual(bar.isVisible(), narrow)
            self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
            self.assertGreaterEqual(scroll.viewport().height(), ui.optionsPanel.minimumSizeHint().height())
            bar.setValue(bar.maximum())
            self.assertLess(ui.dither.mapTo(scroll.viewport(), ui.dither.rect().topRight()).x(),
                            scroll.viewport().width())
            self.assertTrue(ui.imageGroup.isVisible())
            self.assertEqual(window._options(), expected)

    def test_batch_drop_manual_scan_and_compress(self) -> None:
        application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        configure_qt_application(application)
        window = CompressorWindow(TOOLS / "pdf-compressor.py")
        self.addCleanup(window.close)
        window.show()
        self.assertEqual(window.ui.export_selected.text(), "Compress selected")
        self.assertEqual(window.ui.export_all.text(), "Compress all")
        self.assertEqual(window.ui.files.headerItem().text(window.status_column), "Status")
        second = self.folder / "second.pdf"
        second.write_bytes(self.source.read_bytes())
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(str(path)) for path in (self.source, second)])
        point = QtCore.QPoint(20, 20)
        modifiers = QtCore.Qt.KeyboardModifier.NoModifier
        mouse = QtCore.Qt.MouseButton.LeftButton
        action = QtCore.Qt.DropAction.CopyAction
        insertions = []
        window.ui.files.model().rowsInserted.connect(lambda _, first, last: insertions.append((first, last)))
        with patch("personal_pdf_tools.common.batch_window.remember_directory"):
            for event in (QtGui.QDragEnterEvent(point, action, mime, mouse, modifiers),
                          QtGui.QDropEvent(QtCore.QPointF(point), action, mime, mouse, modifiers)):
                application.sendEvent(window.ui.files.viewport(), event)
                self.assertTrue(event.isAccepted())
        self.assertEqual(insertions, [(0, 1)])
        self.assertTrue(window.options.deduplicate.isChecked())
        self.assertFalse(window.options.grayscale.isChecked())
        self.assertFalse(window._options()["grayscale"])
        self.assertTrue(window.options.jpeg_for_lossless.isChecked())
        self.assertEqual((window._options()["gray_bits"], window._options()["color_bits"]), (0, 0))
        self.assertFalse(window.options.dither.isEnabled())
        self.assertFalse(window._options()["dither"])
        for combo, field in ((window.options.gray_bits, "gray_bits"), (window.options.color_bits, "color_bits")):
            self.assertEqual([combo.itemData(i) for i in range(combo.count())], [0, 8, 4, 2, 1])
            combo.setCurrentIndex(combo.findData(4))
            self.assertTrue(window.options.dither.isEnabled())
            window.options.dither.setChecked(True)
            self.assertEqual(window._options()[field], 4)
            self.assertTrue(window._options()["dither"])
            combo.setCurrentIndex(0)
            self.assertFalse(window._options()["dither"])
        window.options.dither.setChecked(False)
        self.assertTrue(window.options.compress_non_images.isChecked())
        self.assertEqual(len(window.rows), 2)
        tree = window.ui.files
        header = tree.header()
        self.assertTrue(all(header.sectionResizeMode(i) == QtWidgets.QHeaderView.ResizeMode.Interactive
                            for i in range(header.count())))
        original_width = header.sectionSize(Column.FILE)
        edge = QtCore.QPoint(original_width - 1, header.height() // 2)
        end = edge + QtCore.QPoint(18, 0)
        QtTest.QTest.mousePress(header.viewport(), mouse, modifiers, edge)
        QtTest.QTest.mouseMove(header.viewport(), end)
        QtTest.QTest.mouseRelease(header.viewport(), mouse, modifiers, end)
        self.assertGreater(header.sectionSize(Column.FILE), original_width)
        header.resizeSection(Column.FILE, header.minimumSectionSize())
        self.assertGreater(header.sectionSize(Column.FILE), max(header.sectionSize(i) for i in range(1, header.count())))
        header.resizeSection(Column.ORIGINAL, original_width)
        self.assertGreater(header.sectionSize(Column.FILE), original_width)
        ordered = [self.source, second]
        other_widths = [header.sectionSize(i) for i in range(1, header.count())]
        starting_size = window.size()
        for width in (starting_size.width() + sum(other_widths), starting_size.width()):
            window.resize(width, starting_size.height())
            application.processEvents()
            self.assertEqual([header.sectionSize(i) for i in range(1, header.count())], other_widths)
            self.assertEqual(header.sectionSize(Column.FILE), max(header.width() - sum(other_widths), max(other_widths) + 1))
        checked = QtCore.Qt.CheckState.Checked
        unchecked = QtCore.Qt.CheckState.Unchecked
        self.assertEqual([window.rows[path].checkState(Column.FILE) for path in ordered], [unchecked, unchecked])
        window.ui.select_all.click()
        self.assertEqual(window._selected(), ordered)
        self.assertEqual([window.rows[path].checkState(Column.FILE) for path in ordered], [checked, checked])
        self.assertFalse(window.ui.select_all.isEnabled())
        window.ui.deselect_all.click()
        self.assertFalse(window._selected())
        self.assertFalse(window.ui.deselect_all.isEnabled())

        def click_checkbox(path: Path) -> None:
            rect = tree.visualItemRect(window.rows[path])
            width = tree.style().pixelMetric(QtWidgets.QStyle.PixelMetric.PM_IndicatorWidth)
            QtTest.QTest.mouseClick(tree.viewport(), mouse, modifiers, QtCore.QPoint(rect.left() + width // 2 + 2,
                                                                                     rect.center().y()))

        click_checkbox(self.source)
        click_checkbox(second)
        self.assertEqual(window._selected(), ordered)
        click_checkbox(self.source)
        self.assertEqual(window._selected(), [second])
        self.assertEqual([window.rows[path].checkState(Column.FILE) for path in ordered], [unchecked, checked])
        for keys in (modifiers, QtCore.Qt.KeyboardModifier.ControlModifier, QtCore.Qt.KeyboardModifier.ShiftModifier):
            QtTest.QTest.mouseClick(tree.viewport(), mouse, keys, tree.visualItemRect(window.rows[self.source]).center())
            self.assertEqual(window._selected(), [second])
            self.assertFalse(tree.selectedItems())
        window.ui.deselect_all.click()
        self.assertFalse(window.ui.export_selected.isEnabled())
        self.assertTrue(window.ui.export_all.isEnabled())
        ui = window.options
        self.assertIsInstance(ui.imageGroup, QtWidgets.QGroupBox)
        self.assertIsInstance(ui.optionsGroup, QtWidgets.QGroupBox)
        self.assertLess(ui.imageGroup.geometry().right(), ui.optionsGroup.geometry().left())
        self.assertEqual(ui.imageGroup.height(), ui.optionsGroup.height())
        self.assertEqual((ui.compressionOptions.rowCount(), ui.compressionOptions.columnCount()), (2, 3))
        self.assertEqual(ui.dither.y(), ui.jpeg_for_lossless.y())
        self.assertEqual(ui.grayscale.y(), ui.jpeg_for_lossless.y())
        self.assertEqual(ui.deduplicate.y(), ui.compress_non_images.y())
        self.assertGreater(ui.deduplicate.y(), ui.grayscale.y())
        for group, columns in (
            (ui.imageGroup, ((ui.dpi, ui.gray_bits), (ui.quality, ui.color_bits))),
            (ui.optionsGroup, ((ui.jpeg_for_lossless, ui.compress_non_images),
                               (ui.grayscale, ui.deduplicate), (ui.dither,))),
        ):
            for column in columns:
                for widget in column:
                    self.assertTrue(group.isAncestorOf(widget) and widget.isVisible())
                    self.assertEqual(widget.x(), column[0].x())
                    self.assertTrue(widget.parentWidget().rect().contains(widget.geometry()))
            for left, right in zip(columns, columns[1:]):
                self.assertLess(max(widget.geometry().right() for widget in left), right[0].x())
        row = window.rows[self.source]
        self.assertEqual(row.text(CompressionColumn.DPI), "Not checked")

        def wait_until_idle() -> None:
            deadline = time.monotonic() + 15
            while window.current is not None and time.monotonic() < deadline:
                QtTest.QTest.qWait(25)
            self.assertIsNone(window.current)

        alert = self.enterContext(patch.object(QtWidgets.QApplication, "alert"))
        completed = self.enterContext(patch.object(QtWidgets.QMessageBox, "information"))
        click_checkbox(self.source)
        self.assertTrue(window.ui.export_selected.isEnabled())
        window.ui.scan.click()
        wait_until_idle()
        alert.assert_called_once_with(window)
        completed.assert_called_once_with(window, "DPI scan complete", "Scanned: 1\nSkipped: 0\nFailed: 0")
        alert.reset_mock()
        completed.reset_mock()
        self.assertEqual(row.text(CompressionColumn.DPI), "512.0")
        self.assertEqual(window.rows[second].text(CompressionColumn.DPI), "Not checked")
        window.options.jpeg_for_lossless.setChecked(False)
        window.options.compress_non_images.setChecked(False)
        window.options.grayscale.click()
        stage_progress: list[tuple[int, int]] = []
        window.runner.progress.connect(lambda _: stage_progress.append((window.ui.progress.value(),
                                                                       window.ui.progress.maximum())))
        with patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(self.folder)) as choose_folder, \
                patch("personal_pdf_tools.common.batch_destinations.remember_directory"):
            window.ui.export_all.click()
        choose_folder.assert_called_once()
        self.assertFalse(window.options.jpeg_for_lossless.isEnabled())
        self.assertFalse(window.options.grayscale.isEnabled())
        self.assertFalse(window.ui.export_selected.isEnabled())
        self.assertTrue(window.ui.progress.isEnabled())
        wait_until_idle()
        alert.assert_called_once_with(window)
        completed.assert_called_once_with(window, "Compression complete", "Saved: 2\nUnchanged: 0\nSkipped: 0\nFailed: 0")
        self.assertTrue(any(0 < value <= total for value, total in stage_progress))
        self.assertTrue(any(total == 0 for _, total in stage_progress))
        self.assertFalse(window.ui.progress.isEnabled())
        for source, row in window.rows.items():
            self.assertEqual(row.text(window.status_column), "Saved", row.toolTip(window.status_column))
            self.assertEqual(row.foreground(window.status_column).color(), theme_text_color("green", window.ui.files))
            self.assertFalse(window.ui.files.isColumnHidden(Column.OUTPUT))
            original_size = source.stat().st_size
            compressed_size = Path(row.toolTip(Column.OUTPUT)).stat().st_size
            self.assertEqual(row.text(Column.ORIGINAL), Console.format_size(original_size))
            self.assertEqual(row.text(Column.OUTPUT), Console.format_size(compressed_size))
            self.assertEqual(row.text(CompressionColumn.RATIO), f"{compressed_size / original_size:.1%}")
            with Pdf.open_document(row.toolTip(Column.OUTPUT)) as (doc, _):
                self.assertNotEqual(doc[0].get_images()[0][8], "DCTDecode")
                self.assertEqual(doc[0].get_images()[0][5], "DeviceGray")

        # The entire batch is started again with both destinations occupied.
        for action in (ConflictAction.RENAME, ConflictAction.SKIP, ConflictAction.REPLACE):
            with self.subTest(action=action), \
                    patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(self.folder)), \
                    patch("personal_pdf_tools.common.batch_destinations.remember_directory"), \
                    patch("personal_pdf_tools.common.batch_window.ask_conflict", return_value=(action, True)) as ask:
                window.ui.export_all.click()
                wait_until_idle()
                ask.assert_called_once()
                if action == ConflictAction.SKIP:
                    self.assertIn("Saved: 0\nUnchanged: 0\nSkipped: 2", completed.call_args.args[2])
                for path, item in window.rows.items():
                    if action == ConflictAction.SKIP:
                        self.assertEqual(item.text(window.status_column), "Skipped")
                        self.assertEqual(item.foreground(window.status_column).color(), theme_text_color("gray", window.ui.files))
                    else:
                        label = "_2" if action == ConflictAction.RENAME else ""
                        self.assertEqual(Path(item.toolTip(Column.OUTPUT)).name, f"{path.stem}_compressed{label}.pdf")

        # Drive the single-row context action and the actual save-dialog branch.
        window.ui.deselect_all.click()
        first_row = window.rows[self.source]
        point = window.ui.files.visualItemRect(first_row).center()
        seen_actions: list[str] = []

        def choose_action(index: int) -> None:
            menu = application.activePopupWidget()
            assert isinstance(menu, QtWidgets.QMenu)
            seen_actions[:] = [action.text() for action in menu.actions()]
            menu.setActiveAction(menu.actions()[index])
            QtTest.QTest.keyClick(menu, QtCore.Qt.Key.Key_Return)

        custom = self.folder / "custom.pdf"
        custom.write_bytes(b"keep")
        manual = self.folder / "trial-72dpi.pdf"
        window.options.dpi.setValue(72)
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                          side_effect=[(str(custom), ""), (str(self.source), ""), (str(manual), "")]) as save, \
                patch("personal_pdf_tools.common.batch_destinations.dialog_directory", return_value=str(self.folder.parent)), \
                patch("personal_pdf_tools.common.batch_destinations.remember_directory"), \
                patch("personal_pdf_tools.common.batch_window.remember_directory"), \
                patch("personal_pdf_tools.common.batch_window.ask_conflict", return_value=(ConflictAction.RENAME, False)) as ask:
            QtCore.QTimer.singleShot(0, lambda: choose_action(0))
            window.ui.files.customContextMenuRequested.emit(point)
            wait_until_idle()
        self.assertEqual(seen_actions, ["Compress this", "Remove", "Remove all", "", "Open original", "Open compressed",
                                        "", "Copy original path", "Copy compressed path"])
        self.assertEqual(save.call_count, 3)
        self.assertEqual(Path(save.call_args_list[0].args[2]), self.source.with_name("input_compressed_3.pdf"))
        self.assertEqual(Path(save.call_args_list[1].args[2]), self.folder / "custom_compressed.pdf")
        self.assertTrue(ask.call_args_list[1].kwargs["original"])
        self.assertEqual(custom.read_bytes(), b"keep")
        self.assertEqual(Path(first_row.toolTip(Column.OUTPUT)), manual)
        self.assertEqual(window._selected(), [])
        click_checkbox(self.source)
        with Pdf.open_document(manual) as (doc, _):
            self.assertEqual(doc[0].get_images()[0][2:4], (144, 144))
        self.assertEqual(renamed_output(self.folder / "input_compressed.pdf", "compressed").name, "input_compressed_3.pdf")

        # Cancelling Rename preserves the prior result; the retry reads the original
        # pixels, allowing a higher-resolution output without re-adding the input.
        first_size = first_row.text(Column.OUTPUT)
        first_ratio = first_row.text(CompressionColumn.RATIO)
        retry = self.folder / "trial-96dpi.pdf"
        window.options.dpi.setValue(96)
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                          side_effect=[(str(custom), ""), ("", ""), (str(retry), "")]), \
                patch("personal_pdf_tools.common.batch_destinations.remember_directory"), \
                patch("personal_pdf_tools.common.batch_window.ask_conflict", return_value=(ConflictAction.RENAME, False)):
            window.ui.export_selected.click()
            self.assertIsNone(window.current)
            self.assertEqual(first_row.text(Column.OUTPUT), first_size)
            self.assertEqual(first_row.text(CompressionColumn.RATIO), first_ratio)
            self.assertEqual(Path(first_row.toolTip(Column.OUTPUT)), manual)
            window.ui.export_selected.click()
            wait_until_idle()
        with Pdf.open_document(retry) as (doc, _):
            self.assertEqual(doc[0].get_images()[0][2:4], (192, 192))
        self.assertEqual(list(window.rows), [self.source, second])
        self.assertEqual(window._selected(), [self.source])
        self.assertEqual(first_row.text(CompressionColumn.DPI), "512.0")
        self.assertEqual(Path(first_row.toolTip(Column.OUTPUT)), retry)

        window.ui.select_all.click()
        QtCore.QTimer.singleShot(0, lambda: choose_action(1))
        window.ui.files.customContextMenuRequested.emit(point)
        self.assertEqual(seen_actions[0], "Compress selected")
        self.assertFalse(window.rows)
        with patch("personal_pdf_tools.common.batch_window.remember_directory"):
            window.add_path(self.source)
            window.add_path(second)
        window.ui.remove_all.click()
        self.assertFalse(window.rows)
        self.assertTrue(self.source.is_file() and second.is_file())

    def test_open_actions_use_clicked_row_and_last_saved_file(self) -> None:
        application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        configure_qt_application(application)
        window = CompressorWindow(TOOLS / "pdf-compressor.py")
        self.addCleanup(window.close)
        other = self.folder / "checked.pdf"
        other.write_bytes(self.source.read_bytes())
        with patch("personal_pdf_tools.common.batch_window.remember_directory"):
            window.add_path(self.source)
            window.add_path(other)
        window.rows[other].setCheckState(Column.FILE, QtCore.Qt.CheckState.Checked)
        window.show()
        application.processEvents()
        point = window.ui.files.visualItemRect(window.rows[self.source]).center()
        states: list[bool] = []
        copy_states: list[bool] = []

        def choose(label: str) -> None:
            menu = application.activePopupWidget()
            assert isinstance(menu, QtWidgets.QMenu)
            actions = {a.text(): a for a in menu.actions()}
            states.append(actions["Open compressed"].isEnabled())
            copy_states.append(actions["Copy compressed path"].isEnabled())
            if not actions[label].isEnabled():
                menu.close()
                return
            menu.setActiveAction(actions[label])
            QtTest.QTest.keyClick(menu, QtCore.Qt.Key.Key_Return)

        with patch.object(QtGui.QDesktopServices, "openUrl", return_value=True) as opener:
            QtCore.QTimer.singleShot(0, lambda: choose("Open original"))
            window.ui.files.customContextMenuRequested.emit(point)
            opener.assert_called_with(QtCore.QUrl.fromLocalFile(str(self.source)))
            saved = self.folder / "custom-result.pdf"
            saved.write_bytes(self.source.read_bytes())
            window.rows[self.source].setToolTip(Column.OUTPUT, str(saved))
            QtCore.QTimer.singleShot(0, lambda: choose("Open compressed"))
            window.ui.files.customContextMenuRequested.emit(point)
            opener.assert_called_with(QtCore.QUrl.fromLocalFile(str(saved)))
            saved.unlink()
            QtCore.QTimer.singleShot(0, lambda: choose("Open original"))
            window.ui.files.customContextMenuRequested.emit(point)
        self.assertEqual(states, [False, True, False])
        self.assertEqual(window._selected(), [other])

        def copy(label: str) -> None:
            QtCore.QTimer.singleShot(0, lambda: choose(label))
            window.ui.files.customContextMenuRequested.emit(point)

        with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
            write = clipboard.return_value.setText
            copy("Copy original path")
            write.assert_called_with(str(other))
            copy("Copy compressed path")
            self.assertFalse(copy_states[-1])
            self.assertEqual(write.call_count, 1)
            other_output = self.folder / "另一个 result.pdf"
            other_output.write_bytes(other.read_bytes())
            window.rows[other].setToolTip(Column.OUTPUT, str(other_output))
            window.ui.select_all.click()
            copy("Copy original path")
            write.assert_called_with(f"{self.source}\n{other}")
            copy("Copy compressed path")
            write.assert_called_with(str(other_output))
            saved.write_bytes(self.source.read_bytes())
            copy("Copy compressed path")
            write.assert_called_with(f"{saved}\n{other_output}")
            window.ui.deselect_all.click()
            copy("Copy original path")
            write.assert_called_with(str(self.source))
            copy("Copy compressed path")
            write.assert_called_with(str(saved))
