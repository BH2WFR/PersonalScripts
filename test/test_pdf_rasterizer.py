"""End-to-end rasterization checks with synthetic mixed-content PDFs."""

from contextlib import closing
from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
from typing import Callable
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PIL import Image, features
from PySide6 import QtCore, QtTest, QtWidgets

ENTRY = Path(__file__).resolve().parents[1] / "tools/document-processing/pdf-rasterizer.py"
load_app = runpy.run_path(str(ENTRY))["load_app"]
engine = load_app("rasterizer.engine")
app = load_app()
worker = load_app("rasterizer.worker")
model = load_app("rasterizer.project")
from utils import Pdf, PdfPasswordRequired, PdfProtection
from utils.qt_widgets import configure_qt_application


def make_source(path: Path) -> None:
    """Share an image across four cropped pages with different display rotations."""
    with pymupdf.open() as doc, BytesIO() as data:
        with Image.new("RGB", (32, 20), "green") as image:
            image.save(data, "PNG")
        ref = 0
        for i in range(4):
            page = doc.new_page(width=215, height=310)
            page.insert_text((35, 58), "Visible type", fontsize=18)
            page.insert_text((35, 76), "Invisible OCR", render_mode=3)
            page.draw_rect((45, 80, 150, 140), fill=(1, .3, 0))
            ref = page.insert_image((55, 155, 120, 200), stream=data.getvalue(), xref=ref)
            page.insert_link({"kind": pymupdf.LINK_URI, "uri": "https://example.org",
                              "from": pymupdf.Rect(35, 40, 140, 60)})
            page.set_cropbox(pymupdf.Rect(20, 30, 207, 255))
            page.set_rotation(90 * i)
        doc.set_toc([[1, "Second", 2], [1, "Last", 4]])
        doc.set_metadata({"title": "Example"})
        Pdf.write_page_labels(doc, ["i", "ii", "1", "2"])
        Pdf.save_new(doc, path)


class RasterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("utils.config.ConfigStore.directory", return_value=self.folder / "config"))
        self.source = self.folder / "合成 source.pdf"
        make_source(self.source)
        self.project = model.Project.create(self.source, 4)
        self.profile = self.project.profiles[model.DEFAULT_ID]
        self.profile.config = model.Config(dpi=72, scale=1, codec=model.Codec.FLATE)
        self.worker = self.enterContext(closing(worker.Worker()))
        self.output = self.folder / "output.pdf"

    def convert(self, operation: str = "rasterize", **options: object) -> dict:
        return self.worker.run({"operation": operation, "output": str(self.output),
                                "project": json.loads(json.dumps(self.project.to_data())), **options}, lambda _: None)

    def test_crop_rotation_and_navigation(self) -> None:
        before = self.source.read_bytes()
        self.convert()
        self.assertEqual(before, self.source.read_bytes())
        with Pdf.open_document(self.source) as (source, _), Pdf.open_document(self.output) as (out, _):
            self.assertEqual(out.get_toc(), source.get_toc())
            self.assertEqual(Pdf.read_page_labels(out), Pdf.read_page_labels(source))
            self.assertEqual((out.metadata or {}).get("title"), "Example")
            self.assertEqual(out.page_count, source.page_count)
            for index in range(source.page_count):
                old, new = source[index], out[index]
                self.assertEqual((old.rect, old.cropbox, old.rotation), (new.rect, new.cropbox, new.rotation))
                self.assertFalse(new.get_text() or new.get_drawings() or new.get_links() or new.get_fonts())
                image, = new.get_images()
                self.assertEqual(image[2:6], (old.rect.width, old.rect.height, 8, "DeviceRGB"))
                self.assertEqual(old.get_pixmap().samples, new.get_pixmap().samples)

    def test_profiles_skip_and_real_preview(self) -> None:
        gray = self.project.add_profile("Gray", model.DEFAULT_ID)
        self.project.profiles[gray].config = model.Config(color=model.ColorMode.GRAY, dpi=144, scale=1.5)
        self.project.assign(gray, "all|even")
        self.project.assign(model.SKIP_ID, "1,-1")
        self.profile.config = replace(self.profile.config, links=True, color=model.ColorMode.MONO)
        self.project.current_page = 1
        preview = self.worker.run({"operation": "preview", "project": self.project.preview_data()}, lambda _: None)
        self.assertIn("450 × 374 px", preview["details"])
        self.assertIn("JPEG", preview["details"])
        self.convert()
        with Pdf.open_document(self.source) as (source, _), Pdf.open_document(self.output) as (doc, _):
            for index in (0, 3):
                self.assertEqual(source[index].get_text(), doc[index].get_text())
                self.assertEqual(source[index].get_pixmap().samples, doc[index].get_pixmap().samples)
                self.assertTrue(doc[index].get_links())
            self.assertEqual(doc[1].get_images()[0][2:6], (450, 374, 8, "DeviceGray"))
            self.assertEqual(doc[1].get_images()[0][8], "DCTDecode")
            self.assertEqual(doc[2].get_images()[0][4], 1)
            self.assertTrue(doc[2].get_links())
            self.assertFalse(doc[1].get_links())

    def test_annotations_forms_and_background(self) -> None:
        self.source = self.folder / "forms.pdf"
        with pymupdf.open() as doc:
            for i in range(3):
                page = doc.new_page(width=150, height=150)
                annot = page.add_rect_annot((20, 20, 60, 60))
                annot.set_colors(fill=(1, 0, 0))
                annot.update()
                widget = pymupdf.Widget()
                widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
                # PyMuPDF types these writable fields as their initial None values.
                widget.field_name = f"Name{i}"  # pyright: ignore[reportAttributeAccessIssue]
                widget.field_value = "Alice"  # pyright: ignore[reportAttributeAccessIssue]
                widget.rect = pymupdf.Rect(10, 70, 140, 120)  # pyright: ignore[reportAttributeAccessIssue]
                page.add_widget(widget)
            Pdf.save_new(doc, self.source)
        self.project = model.Project.create(self.source, 3)
        config = replace(self.profile.config, background="#0080ff")
        self.project.profiles[model.DEFAULT_ID].config = config
        plain = self.project.add_profile("No marks", model.DEFAULT_ID)
        self.project.profiles[plain].config = replace(config, annotations=False)
        self.project.assign(plain, "2")
        self.project.assign(model.SKIP_ID, "3")
        self.convert()
        with Pdf.open_document(self.output) as (out, _):
            self.assertEqual(out[0].get_pixmap().pixel(30, 30), (255, 0, 0))
            self.assertEqual(out[1].get_pixmap().pixel(30, 30), (0, 128, 255))
            self.assertFalse(out[0].annot_xrefs() or out[1].annot_xrefs())
            self.assertTrue(out[2].first_widget and out[2].first_annot)

    def test_codecs_filters_and_dimensions(self) -> None:
        with Pdf.open_document(self.source) as (doc, _):
            for scale in model.SCALES:
                for reduction in model.Reduction:
                    cfg = model.Config(dpi=108, scale=scale, reduction=reduction, quality=85)
                    raster = engine.render(doc[0], cfg, lambda: None)
                    self.assertEqual((raster.width, raster.height), (280, 338))
                    with Image.open(BytesIO(raster.stream.data)) as image:
                        self.assertEqual(image.mode, "RGB")
            for method in model.BitonalCodec:
                if method.requires_libtiff and not features.check("libtiff"):
                    continue
                cfg = replace(self.profile.config, color=model.ColorMode.MONO, binary_codec=method)
                raster = engine.render(doc[0], cfg, lambda: None)
                with pymupdf.open() as output:
                    engine.install(output.new_page(width=187, height=225), raster)
                    self.assertEqual(output[0].get_images()[0][4], 1)
                    pixels = output[0].get_pixmap()
                    self.assertEqual(pixels.pixel(1, 1), (255, 255, 255))
                    self.assertEqual(pixels.pixel(55, 150), (0, 0, 0))

    def test_preview_and_export_use_the_same_encoded_image(self) -> None:
        self.profile.config = model.Config(dpi=160, scale=1.5, subsampling="4:2:0", quality=62)
        # Force many bands, including one partial final band.
        with patch.object(engine, "BAND_PIXELS", 64_000), closing(app.PreviewBuffer()) as buffer:
            message = self.worker.run({"operation": "preview", "project": self.project.preview_data(),
                                       "pixel_buffer": buffer.name}, lambda _: None)
            frame = buffer.read_frame(message)
            self.convert()
            with pymupdf.open(stream=frame.pdf, filetype="pdf") as shown, Pdf.open_document(self.output) as (saved, _):
                actual = saved.xref_stream_raw(saved[0].get_images()[0][0])
                self.assertEqual(actual, shown.xref_stream_raw(shown[0].get_images()[0][0]))
                self.assertGreater(saved[0].get_pixmap().pixel(80, 70)[0], 248)

    def test_stop_after_first_page_keeps_previous_output(self) -> None:
        marker = self.folder / "stop"
        self.output.write_bytes(b"previous")

        def stop(message: dict) -> None:
            if message.get("done") == 1:
                marker.touch()

        with self.assertRaises(worker.Cancelled):
            self.worker.run({"operation": "rasterize", "output": str(self.output), "overwrite": True,
                             "project": self.project.to_data(), "cancel": str(marker)}, stop)
        self.assertEqual(self.output.read_bytes(), b"previous")

    def test_invalid_settings_cancel_and_conflicts(self) -> None:
        for bad in ({"dpi": True}, {"scale": 12}, {"quality": 101}, {"threshold": 0}, {"background": "red"},
                    {"links": 1}, {"color": "CMYK"}, {"binary_codec": "unknown"}, {"bogus": 1}):
            with self.assertRaises(ValueError):
                model.Config.from_values(bad)
        with self.assertRaises(ValueError):
            self.project.assign(model.SKIP_ID, "2,5")
        self.assertEqual(self.project.assignments, [model.DEFAULT_ID] * 4)
        self.output.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.convert()
        marker = self.folder / "stop"
        marker.touch()
        with self.assertRaises(worker.Cancelled):
            self.convert(cancel=str(marker), overwrite=True)
        self.assertEqual(self.output.read_bytes(), b"keep")
        self.output = self.source
        with self.assertRaises(FileExistsError):
            self.convert(overwrite=True)

    def test_single_page_and_reusable_draft(self) -> None:
        self.project.current_page = 3
        self.convert("export-page")
        with Pdf.open_document(self.output) as (single, _):
            self.assertEqual(single.page_count, 1)
            self.assertEqual(single[0].rect, pymupdf.Rect(0, 0, 225, 187))
            self.assertFalse(single[0].get_text())
        self.output = self.folder / "draft.pdf"
        result = self.convert()
        request = {"operation": "save", "draft": str(self.output), "path": str(self.source),
                   "source_stamp": result["source_stamp"]}
        for i in range(2):
            dest = self.folder / f"copy{i}.pdf"
            self.worker.run({**request, "output": str(dest)}, lambda _: None)
            self.assertEqual(dest.read_bytes(), self.output.read_bytes())
        with self.assertRaises(ValueError):
            self.worker.run({**request, "output": str(self.source), "overwrite": worker.REPLACE_SOURCE,
                             "source_stamp": "stale"}, lambda _: None)

    def test_password_retry_and_confirmed_source_replacement(self) -> None:
        protected = self.folder / "locked.pdf"
        with Pdf.open_document(self.source) as (document, _):
            Pdf.save_new(document, protected, protection=PdfProtection("owner", "read"))
        inspect = {"operation": "inspect", "path": str(protected)}
        with self.assertRaises(PdfPasswordRequired):
            self.worker.run(inspect, lambda _: None)
        opened = self.worker.run({**inspect, "password": "read"}, lambda _: None)
        self.project.source = protected
        result = self.convert(password=opened["password"])
        self.assertNotIn("password", self.project.to_data())
        self.assertNotIn("password", self.project.preview_data())
        reply = self.worker.run({"operation": "save", "draft": str(self.output), "path": str(protected),
                                 "source_stamp": result["source_stamp"], "output": str(protected),
                                 "overwrite": worker.REPLACE_SOURCE}, lambda _: None)
        self.assertTrue(reply["source_replaced"])
        with Pdf.open_document(protected, interactive=False) as (out, _):
            self.assertFalse(Pdf.is_protected(out))
            self.assertEqual(len(out[0].get_images()), 1)

    def test_gui_preview_profiles_and_save(self) -> None:
        application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        assert isinstance(application, QtWidgets.QApplication)
        configure_qt_application(application)
        errors = self.enterContext(patch.object(QtWidgets.QMessageBox, "critical"))
        self.enterContext(patch.object(QtWidgets.QMessageBox, "information"))
        self.enterContext(patch.object(app, "show_pdf_output"))
        window = app.RasterizeWindow(ENTRY)
        self.addCleanup(window.preview_buffer.close)
        self.addCleanup(window.runner.shutdown)
        window.show()

        def wait_for(predicate: Callable[[], bool]) -> None:
            deadline = time.monotonic() + 20
            while not predicate():
                if errors.called or time.monotonic() > deadline:
                    self.fail(f"{errors.call_args} / {window.status.text()}")
                QtTest.QTest.qWait(10)

        window.open_path(self.source)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        self.assertIn("JPEG", window.image_details.text())
        self.assertEqual(window.windowTitle(), f"PDF Rasterizer - {self.source.name}")
        window.viewer.setFocus()
        QtTest.QTest.keyPress(window.viewer, QtCore.Qt.Key.Key_Space)
        self.assertTrue(window.viewer._peek.isVisible())
        QtTest.QTest.keyRelease(window.viewer, QtCore.Qt.Key.Key_Space)
        self.assertFalse(window.viewer._peek.isVisible())
        with patch.object(QtWidgets.QInputDialog, "getText", return_value=("Cover", True)):
            window.add_profile_button.click()
        cover = window.project.assignments[0]
        with patch.object(app.PageRangeDialog, "get_text", return_value=("1,-1", True)):
            window._apply_profile_pages(cover)
        self.assertEqual(window._groups[cover], {1, 4})
        with patch.object(QtWidgets.QInputDialog, "getText", return_value=("Covers", True)):
            window._rename_profile(cover)
        self.assertEqual(window.navigation.page_items[3].text(2), "Covers")
        with patch.object(QtWidgets.QInputDialog, "getItem", return_value=("default", True)):
            window._delete_profile(cover)
        self.assertEqual(window.project.assignments, [model.DEFAULT_ID] * 4)
        self.assertEqual(window.profile_list.topLevelItemCount(), 2)
        window.profile_list.setCurrentItem(window.profile_list.topLevelItem(1))
        self.assertFalse(window.settings.isEnabled())
        window.go_page(1)
        window.settings.color_editor.setCurrentIndex(2)
        window.settings.dpi_editor.setValue(144)
        self.assertTrue(window.settings.binary_group.isEnabled())
        self.assertFalse(window.settings.quality_editor.isEnabled())
        wait_for(lambda: window._displayed_page == 1 and not window.runner.busy and not window._preview_requested)
        self.assertIn("450 × 374", window.image_details.text())
        window.rasterize_button.click()
        self.assertTrue(window.runner.controllable)
        wait_for(lambda: not window.runner.busy)
        self.assertTrue(window.dirty)
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(self.output), "")) as dialog:
            window.export_button.click()
            self.assertTrue(dialog.call_args.args[2].endswith("_rasterized.pdf"))
            wait_for(lambda: not window.runner.busy)
        with Pdf.open_document(self.output) as (doc, _):
            self.assertTrue(doc[0].get_text())
            self.assertEqual(doc[1].get_images()[0][4], 1)
        self.assertFalse(window.dirty)
        window.close_pdf_button.click()
        self.assertIsNone(window.project)
        window.close()
        errors.assert_not_called()
