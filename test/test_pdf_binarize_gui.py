"""Exercise session profiles, real PDF drafts and offscreen Qt preview orchestration.

Run with conda base: python -m unittest discover -s test -p test_pdf_binarize_gui.py.
Uses project tmp/ and generated PDFs; never opens the user's network book.
"""

from dataclasses import replace
import io
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Callable
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtTest, QtWidgets
import pymupdf
from PIL import Image, ImageDraw, features

from test_pdf_binarize import ROOT, make_source, page_image, workflow
from utils.qt_styles import text_stylesheet
from personal_pdf_tools.binarizer.app import ADMIN_DROP_HINT, BinarizeWindow
from personal_pdf_tools.binarizer.panel import SettingsPanel
from personal_pdf_tools.binarizer.preview_cache import PreviewCache, PreviewFrame, PreviewState
from personal_pdf_tools.binarizer.project import Config, DEFAULT_ID, Project, SKIP_ID
from personal_pdf_tools.binarizer.worker import Cancelled, Worker, export_project
from personal_pdf_tools.common.jobs import JobRunner
from personal_pdf_tools.common.pdf_images import inspect_images
from personal_pdf_tools.common.preview_buffer import PdfFrame, PreviewBuffer
from personal_pdf_tools.common.protocol import REPLACE_SOURCE
from personal_pdf_tools.common.range_input import PageRangeDialog
from personal_pdf_tools.common.viewer import ViewMode

ENTRY = ROOT / "tools/document-processing/pdf-binarizer.py"


def wait_for(predicate: Callable[[], bool], timeout: float = 15) -> None:
    """Pump Qt events until a test predicate is true or the deadline expires."""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("Timed out waiting for the GUI worker.")
        QtWidgets.QApplication.processEvents()
        QtTest.QTest.qWait(10)


class ProfileTests(unittest.TestCase):
    """Verify worker snapshots and shared-profile behavior against actual PDFs."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="pdf-gui-model-", dir=ROOT / "tmp")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(patch("utils.config.ConfigStore.directory", return_value=self.folder / "user-config"))
        self.source = self.folder / "source.pdf"
        make_source(self.source)
        self.project = Project.create(self.source, 3)

    def test_image_occurrences_report_codec_effective_dpi_and_position(self) -> None:
        path = self.folder / "placements.pdf"
        with Image.new("RGB", (200, 100), "white") as image, io.BytesIO() as encoded:
            image.save(encoded, format="JPEG")
            with pymupdf.open() as document:
                page = document.new_page(width=320, height=160)
                first = pymupdf.Rect(50, 60, 150, 110)
                second = pymupdf.Rect(200, 60, 300, 110)
                xref = page.insert_image(first, stream=encoded.getvalue())
                page.insert_image(second, xref=xref)
                document.save(path)
        with pymupdf.open(path) as document:
            images = inspect_images(document[0])
        self.assertEqual(len(images), 2)
        self.assertEqual([image.codec for image in images], ["JPEG", "JPEG"])
        self.assertEqual([image.position for image in images], [(50, 60, 150, 110), (200, 60, 300, 110)])
        self.assertAlmostEqual(images[0].dpi_x, 144)
        self.assertAlmostEqual(images[0].dpi_y, 144)
        self.assertAlmostEqual(images[0].bounds[0], 50 / 320)

    def test_profile_copies_are_independent_and_bulk_apply_is_atomic(self) -> None:
        project = self.project
        self.assertEqual(project.assignments, [DEFAULT_ID] * 3)
        identity = project.add_profile("Gray illustrations", DEFAULT_ID)
        project.assign(identity, "1,-1")
        values = project.profiles[identity].config.values()
        values.update({"mode": "sauvola", "regions.clean_background": True, "regions.mode": "gray4"})
        project.profiles[identity].config = Config.from_values(values)
        self.assertFalse(project.profiles[DEFAULT_ID].config.processing.regions.clean_background)
        previous = list(project.assignments)
        with self.assertRaises(ValueError):
            project.assign(identity, "1,4")
        self.assertEqual(project.assignments, previous)
        with self.assertRaises(ValueError):
            project.remove(DEFAULT_ID, identity)
        project.remove(identity, DEFAULT_ID)
        self.assertEqual(project.assignments, [DEFAULT_ID] * 3)

    def test_worker_snapshot_roundtrip_and_bad_assignments(self) -> None:
        self.project.assign(SKIP_ID, "1,2")
        self.project.show_original = True
        self.project.auto_fit = False
        self.assertTrue(self.project.show_regions)
        self.project.show_regions = False
        self.project.current_page = 2
        identity = self.project.add_profile("Grayscale", DEFAULT_ID)
        values = self.project.profiles[identity].config.values()
        values.update({"regions.color_text_mode": "color8", "regions.color_text_contrast": 1.7,
                       "regions.color_text_whiten": True, "regions.color_text_white_point": 228,
                       "regions.whiten": True, "regions.white_point": 220})
        self.project.profiles[identity].config = Config.from_values(values)
        self.project.assign(identity, "3")
        raw = json.loads(json.dumps(self.project.to_data()))
        self.assertEqual(raw["pdf"], str(self.source))
        self.assertNotIn("password", raw)
        self.assertEqual(Project.from_data(raw), self.project)
        del raw["view"]["show_regions"]
        self.assertTrue(Project.from_data(raw).show_regions)
        raw["page_profiles"][2] = "missing"
        with self.assertRaises(ValueError):
            Project.from_data(raw)
        raw = self.project.to_data()
        raw["profiles"][0]["settings"]["dpi"] = True
        with self.assertRaises(ValueError):
            Project.from_data(raw)

    def test_shared_image_different_profiles_skip_and_native_features(self) -> None:
        source = self.folder / "shared.pdf"
        with Image.new("L", (120, 80), 150) as image, io.BytesIO() as stream:
            ImageDraw.Draw(image).text((10, 30), "Read me", fill=10)
            image.save(stream, format="PNG")
            with pymupdf.open() as document:
                first = document.new_page(width=120, height=100)
                xref = first.insert_image((0, 20, 120, 100), stream=stream.getvalue())
                first.insert_text((4, 12), "Native text", fontsize=8, color=(1, 0, 0))
                for _ in range(2):
                    page = document.new_page(width=120, height=100)
                    page.insert_image((0, 20, 120, 100), xref=xref)
                    page.insert_text((4, 12), "Native text", fontsize=8, color=(1, 0, 0))
                document[0].add_text_annot((100, 5), "Keep comment")
                document[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(0, 0, 30, 15), "page": 2})
                document.set_toc([[1, "First", 1], [2, "Last", 3]])
                document.save(source)
        project = Project.create(source, 3)
        project.assign(SKIP_ID, "1")
        project.profiles[DEFAULT_ID].config = Config(72, 100)
        identity = project.add_profile("More black", DEFAULT_ID)
        project.profiles[identity].config = Config(72, 200)
        project.assign(DEFAULT_ID, "2")
        project.assign(identity, "3")
        target = self.folder / "result.pdf"
        export_project(project, target)
        with pymupdf.open(source) as original, pymupdf.open(target) as result:
            before_toc, after_toc = original.get_toc(False), result.get_toc(False)
            for row in before_toc + after_toc:
                row[3].pop("xref", None)
            self.assertEqual(after_toc, before_toc)
            self.assertEqual(result[0].get_links()[0]["page"], 2)
            self.assertEqual(next(result[0].annots()).info["content"], "Keep comment")
            for index in range(3):
                self.assertEqual(result[index].get_text(), original[index].get_text())
            self.assertEqual(page_image(result, 0).tobytes(), page_image(original, 0).tobytes())
            self.assertNotEqual(page_image(result, 1).tobytes(), page_image(result, 2).tobytes())
            self.assertEqual(result[1].get_images()[0][4], 1)
        with self.assertRaises(FileExistsError):
            export_project(project, target)

    def test_cancel_does_not_publish_and_mismatched_count_is_rejected(self) -> None:
        target = self.folder / "result.pdf"
        marker = self.folder / "cancel"
        marker.touch()
        with self.assertRaises(Cancelled):
            export_project(self.project, target, cancel=marker)
        self.assertFalse(target.exists())
        marker.unlink()
        self.project.assign(DEFAULT_ID, "1-3")
        def cancel_after_page(message: dict[str, object]) -> None:
            if message.get("done") == 1:
                marker.touch()
        with self.assertRaises(Cancelled):
            export_project(self.project, target, cancel=marker, progress=cancel_after_page)
        self.assertFalse(target.exists())
        self.assertFalse(list(self.folder.glob(".pdf-tools-*")))
        self.project.page_count = 4
        with self.assertRaises(ValueError):
            export_project(self.project, target)
        self.assertFalse(target.exists())

    def test_pause_after_page_stop_preserves_existing_output(self) -> None:
        target = self.folder / "result.pdf"
        target.write_bytes(b"previous output")
        pause, cancel = self.folder / "pause", self.folder / "cancel"
        states: list[bool] = []

        def control(message: dict[str, object]) -> None:
            if message.get("done") == 1:
                pause.touch()
            if message.get("paused") is True:
                states.append(True)
                cancel.touch()

        with self.assertRaises(Cancelled):
            export_project(self.project, target, progress=control, pause=pause, cancel=cancel, overwrite=True)
        self.assertEqual(states, [True])
        self.assertEqual(target.read_bytes(), b"previous output")
        self.assertFalse(list(self.folder.glob(".pdf-tools-*")))

    def test_pause_before_save_resumes_and_completes(self) -> None:
        target, pause = self.folder / "result.pdf", self.folder / "pause"
        states: list[bool] = []

        def control(message: dict[str, object]) -> None:
            if message.get("stage") == "Writing PDF":
                pause.touch()
            if "paused" in message:
                states.append(bool(message["paused"]))
                if message["paused"]:
                    self.assertFalse(target.exists())
                    pause.unlink()

        export_project(self.project, target, progress=control, pause=pause)
        self.assertEqual(states, [True, False])
        with pymupdf.open(target) as result:
            self.assertEqual(result.page_count, 3)

    def test_preview_is_repeatable_and_matches_full_export(self) -> None:
        project = self.project
        project.profiles[DEFAULT_ID].config = Config(72, 180)
        project.current_page = 2
        worker = Worker()
        self.addCleanup(worker.close)
        request = {"operation": "preview", "project": project.to_data()}
        result = worker.run(request, lambda message: None)
        original = self.source.read_bytes()
        project.show_original = True
        other = worker.run({"operation": "preview", "project": project.to_data()}, lambda message: None)
        self.assertNotEqual(result["png"], other["png"])
        self.assertEqual(worker.run(request, lambda message: None), result)
        self.assertEqual(self.source.read_bytes(), original)
        project.show_original = False
        target = self.folder / "result.pdf"
        export_project(project, target)
        with pymupdf.open(target) as document:
            import base64
            with Image.open(io.BytesIO(base64.b64decode(result["png"]))) as shown:
                self.assertEqual(document[2].get_pixmap(dpi=300).samples, shown.convert("RGB").tobytes())

    def test_dpi_policy_roundtrip_and_safe_overwrite(self) -> None:
        self.assertEqual(Config.from_values({}).processing.dpi_policy.value, "cap")
        config = Config.from_values({"dpi_policy": "target"})
        self.assertEqual(Config.from_values(config.values()), config)
        target = self.folder / "existing.pdf"
        target.write_bytes(b"retain old output")
        with patch("personal_pdf_tools.binarizer.worker._publish", side_effect=OSError("Failed publish")):
            with self.assertRaises(OSError):
                export_project(self.project, target, overwrite=True)
        self.assertEqual(target.read_bytes(), b"retain old output")
        export_project(self.project, target, overwrite=True)
        with pymupdf.open(target) as result:
            self.assertEqual(result.page_count, 3)
        with self.assertRaises(FileExistsError):
            export_project(self.project, self.source, overwrite=True)

    def test_smart_crop_preview_and_exports_use_source_sharing(self) -> None:
        source = self.folder / "clipped.pdf"
        with pymupdf.open() as doc:
            shared = 0
            for i in range(3):
                page = doc.new_page(width=200, height=100)
                if i == 1:
                    page.insert_image(page.rect, xref=shared)
                else:
                    pixmap = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 200, 100), False)
                    pixmap.clear_with(80 + i)
                    shared = page.insert_image(page.rect, pixmap=pixmap)
                page.set_cropbox(pymupdf.Rect(50, 10, 150, 90))
            doc.save(source)
        project = Project.create(source, 3)
        project.profiles[DEFAULT_ID].config = Config.from_values({"dpi": 72, "smart_crop": True})
        worker = Worker()
        self.addCleanup(worker.close)
        target = self.folder / "trim.pdf"
        export_project(project, target)
        with pymupdf.open(target) as result:
            self.assertEqual(result[0].get_images()[0][0], result[1].get_images()[0][0])
            for index, expected in ((0, 200), (2, 104)):
                project.current_page = index
                reply = worker.run({"operation": "preview", "project": project.to_data()}, lambda _: None)
                width = reply["images"][0]["width"]
                self.assertAlmostEqual(width, expected, delta=2)
                self.assertEqual(width, result[index].get_images()[0][2])
                single = self.folder / f"single-{index}.pdf"
                export_project(project, single, one_page=True)
                with pymupdf.open(single) as extracted:
                    self.assertEqual(width, extracted[0].get_images()[0][2])

    def test_existing_bitonal_scans_preview_export_and_second_pass(self) -> None:
        # Produce an old-style high-DPI scan, retaining a color cover.
        old = self.folder / "book_binarized.pdf"
        self.project.assign(SKIP_ID, "1")
        codec = "group4-flate" if features.check("libtiff") else "flate"
        self.project.profiles[DEFAULT_ID].config = Config.from_values({
            "dpi": 500, "dpi_policy": "target", "binary_codec": codec,
        })
        export_project(self.project, old)
        original = old.read_bytes()
        project = Project.create(old, 3)
        project.current_page = 1
        project.profiles[DEFAULT_ID].config = Config.from_values({
            "dpi": 250, "bitonal_only": True, "ink_coverage": 50, "try_jbig2": True,
            "mode": "sauvola", "supersampling": 4, "regions.enabled": True, "vectors": True,
        })
        project = Project.from_data(json.loads(json.dumps(project.to_data())))
        self.assertFalse(project.region_boxes_active)
        worker = Worker()
        self.addCleanup(worker.close)
        reply = worker.run({"operation": "preview", "project": project.to_data()}, lambda _: None)
        self.assertEqual(reply["regions"], [])
        self.assertAlmostEqual(reply["images"][0]["dpi_x"], 250, delta=1)
        target, single = self.folder / "smaller.pdf", self.folder / "single.pdf"
        export_project(project, target)
        export_project(project, single, one_page=True)
        self.assertEqual(old.read_bytes(), original)
        with (pymupdf.open(old) as before, pymupdf.open(target) as after,
              pymupdf.open(single) as shown):
            self.assertEqual(before.get_toc(), after.get_toc())
            self.assertEqual(before[0].get_pixmap().digest, after[0].get_pixmap().digest)
            self.assertEqual(before[0].get_images()[0][2:6], after[0].get_images()[0][2:6])
            for n in (1, 2):
                self.assertEqual(before[n].rect, after[n].rect)
                self.assertEqual(before[n].rotation, after[n].rotation)
                self.assertEqual(before[n].read_contents(), after[n].read_contents())
                self.assertAlmostEqual(inspect_images(before[n])[0].dpi_x, 500, delta=1)
                self.assertAlmostEqual(inspect_images(after[n])[0].dpi_x, 250, delta=1)
                self.assertEqual(after[n].get_images()[0][4], 1)
            self.assertEqual(shown[0].get_pixmap().digest, after[1].get_pixmap().digest)
        again = Project.create(target, 3)
        again.profiles[DEFAULT_ID].config = Config.from_values({
            "dpi": 400, "dpi_policy": "target", "bitonal_only": True, "ink_coverage": 90,
        })
        last = self.folder / "again.pdf"
        export_project(again, last)
        with pymupdf.open(target) as first, pymupdf.open(last) as second:
            for n in (1, 2):
                a, b = first[n].get_images()[0], second[n].get_images()[0]
                self.assertEqual(a[2:5], b[2:5])
                self.assertEqual(pymupdf.Pixmap(first, a[0]).digest, pymupdf.Pixmap(second, b[0]).digest)
                self.assertLessEqual(len(second.xref_stream_raw(b[0])), len(first.xref_stream_raw(a[0])))

    def test_binary_compression_profile_roundtrip_preview_and_exports(self) -> None:
        self.assertEqual(Config.from_values({}).values()["binary_codec"], "smallest")
        self.assertEqual(Config.from_values({}).values()["flate_level"], 9)
        for invalid in ({"binary_codec": "jpeg"}, {"flate_level": -1}, {"flate_level": 10},
                        {"flate_level": True}, {"flate_level": 2.5}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Config.from_values(invalid)
        codecs = [("flate", "Flate")]
        if features.check("libtiff"):
            codecs.extend([("group4", "CCITT Group 4"), ("group4-flate", "CCITT Group 4 + Flate")])
        for number, (codec, _) in enumerate(codecs, 1):
            identity = self.project.add_profile(codec, DEFAULT_ID)
            self.project.profiles[identity].config = Config.from_values({"binary_codec": codec, "flate_level": 1})
            self.project.assign(identity, str(number))
        project = Project.from_data(json.loads(json.dumps(self.project.to_data())))
        self.assertEqual(project, self.project)
        worker = Worker()
        self.addCleanup(worker.close)
        target = self.folder / "all.pdf"
        export_project(project, target)
        with pymupdf.open(target) as output:
            for index, (codec, label) in enumerate(codecs):
                with self.subTest(codec=codec):
                    project.current_page = index
                    reply = worker.run({"operation": "preview", "project": project.to_data()}, lambda _: None)
                    self.assertEqual(reply["images"][0]["codec"], label)
                    self.assertEqual(inspect_images(output[index])[0].codec, label)
                    single = self.folder / f"{codec}.pdf"
                    export_project(project, single, one_page=True)
                    with pymupdf.open(single) as one:
                        self.assertEqual(inspect_images(one[0])[0].codec, label)
                        self.assertEqual(one[0].get_pixmap().digest, output[index].get_pixmap().digest)

    def test_stopped_save_and_changed_source_preserve_draft_and_destination(self) -> None:
        worker = Worker()
        self.addCleanup(worker.close)
        draft = self.folder / "draft.pdf"
        ready = worker.run({"operation": "binarize", "project": self.project.to_data(),
                            "output": str(draft)}, lambda _: None)
        finished = draft.read_bytes()
        old = self.folder / "old.pdf"
        old.write_bytes(b"existing output")
        request = {"operation": "save", "path": str(self.source), "draft": str(draft),
                   "source_stamp": ready["source_stamp"]}
        marker = self.folder / "stop"
        marker.touch()
        with self.assertRaises(Cancelled):
            worker.run({**request, "output": str(old), "overwrite": True, "cancel": str(marker)}, lambda _: None)
        self.assertEqual(old.read_bytes(), b"existing output")
        changed = self.source.read_bytes() + b"\n% changed externally\n"
        self.source.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "changed since binarization"):
            worker.run({**request, "output": str(self.source), "overwrite": REPLACE_SOURCE}, lambda _: None)
        self.assertEqual(self.source.read_bytes(), changed)
        self.assertEqual(draft.read_bytes(), finished)
        worker.run({**request, "output": str(old), "overwrite": True}, lambda _: None)
        self.assertEqual(old.read_bytes(), finished)


class GuiTests(unittest.TestCase):
    """Exercise real Qt events and one actual subprocess opening/rendering path."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.application.setStyle("Fusion")

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="pdf-gui-ui-", dir=ROOT / "tmp")
        self.notice = self.enterContext(patch("personal_pdf_tools.binarizer.app.show_pdf_output", return_value=False))
        self.summary = self.enterContext(patch.object(QtWidgets.QMessageBox, "information"))
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(patch("utils.config.ConfigStore.directory", return_value=self.folder / "user-config"))
        self.source = self.folder / "source.pdf"
        make_source(self.source)
        self.window = BinarizeWindow(ENTRY)
        self.window.project = Project.create(self.source, 3)
        self.window.toolbar.page_number.setRange(1, 3)
        self.window.labels = ["1", "2", "3"]
        self.window.navigation.load(self.window.labels, [(1, "First", 1), (2, "Last", 3)])
        self.window._load_profiles()
        self.window._load_current_page()
        self.window.show()
        self.application.processEvents()
        self.addCleanup(self.close_window)

    def close_window(self) -> None:
        self.window.preview_timer.stop()
        if self.window.runner.busy:
            wait_for(lambda: not self.window.runner.busy)
        self.window.dirty = False
        self.window.close()
        self.application.processEvents()

    def test_profile_input_dialog_ranges_and_label_tooltips(self) -> None:
        window = self.window
        with patch.object(QtWidgets.QInputDialog, "getText", return_value=("1", True)) as prompt:
            window._add_profile()
        self.assertEqual(prompt.call_args.kwargs["text"], "1")
        identity = window.project.assignments[0]
        with patch.object(PageRangeDialog, "get_text", return_value=("all|odd", True)):
            window._apply_profile_pages(identity)
        self.assertEqual(window.project.assignments, [identity, DEFAULT_ID, identity])
        item = window.profile_list.topLevelItem(2)
        self.assertEqual(item.text(1), "1,3")
        original = list(window.project.assignments)
        with patch.object(PageRangeDialog, "get_text", return_value=("2,99|odd", True)), patch.object(window, "_error") as error:
            window._apply_profile_pages(identity)
        error.assert_called_once()
        self.assertEqual(window.project.assignments, original)
        window.preview_timer.stop()
        with patch.object(QtWidgets.QMenu, "exec"):
            point = window.profile_list.visualItemRect(window.profile_list.topLevelItem(1)).center()
            QtTest.QTest.mouseClick(window.profile_list.viewport(), QtCore.Qt.MouseButton.RightButton, pos=point)
        self.assertEqual(window.project.assignments, original)
        for key in ("dpi", "dpi_policy", "threshold", "k"):
            self.assertTrue(window.settings.labels[key].toolTip())
        self.assertGreaterEqual(len(window.settings.findChildren(QtWidgets.QGroupBox)), 8)

    def test_colored_text_controls_follow_detection_and_whitening_switches(self) -> None:
        panel = self.window.settings
        panel.setCurrentWidget(panel.images_scroll)
        self.application.processEvents()
        self.assertEqual([panel.tabText(i) for i in range(panel.count())],
                         ["Text", "Special text", "Images", "Cleanup", "Output"])
        for control in (panel.regions_enlarge_editor, panel.regions_sharpen_label, panel.regions_sharpen_editor):
            self.assertTrue(control.isVisible())
            self.assertGreaterEqual(control.width(), control.minimumSizeHint().width())
        panel.setCurrentWidget(panel.special_scroll)
        self.application.processEvents()
        for control in (panel.regions_shaded_mode_editor, panel.regions_shaded_rules_editor,
                        panel.regions_shaded_fallback_editor, panel.regions_color_text_mode_editor):
            self.assertTrue(control.isVisible())
            self.assertGreaterEqual(control.width(), control.minimumSizeHint().width())
        panel.set_config(Config.from_values({"regions.color_text_enabled": True, "regions.color_text_mode": "color4",
                                             "regions.color_text_whiten": True}))
        self.assertTrue(panel.editors["regions.color_text_contrast"].isEnabled())
        self.assertTrue(panel.editors["regions.color_text_white_point"].isEnabled())
        panel.set_config(Config.from_values({"regions.enabled": True}))
        self.assertEqual(panel.regions_color_text_mode_editor.currentData(), "binary")
        self.assertFalse(panel.editors["regions.color_text_contrast"].isEnabled())
        self.assertFalse(panel.editors["regions.color_text_white_point"].isEnabled())
        self.assertFalse(panel.editors["regions.color_text_whiten"].isEnabled())
        panel.regions_enlarge_editor.setChecked(True)
        panel.regions_sharpen_editor.setValue(110)
        panel.regions_sharpen_editor.editingFinished.emit()
        self.assertTrue(panel.config.processing.regions.enlarge)
        self.assertEqual(panel.config.processing.regions.sharpen, 110)
        panel.set_config(Config.from_values({"regions.color_text_enabled": True, "regions.color_text_mode": "follow"}))
        self.assertTrue(panel.editors["regions.color_text_whiten"].isEnabled())
        panel.set_config(Config())
        self.assertFalse(panel.regions_enlarge_editor.isEnabled())
        self.assertFalse(panel.regions_sharpen_editor.isEnabled())
        self.assertFalse(panel.editors["regions.color_text_mode"].isEnabled())
        self.assertFalse(panel.editors["regions.color_text_whiten"].isEnabled())

    def test_recompress_mode_hides_irrelevant_controls_and_restores_them(self) -> None:
        panel = self.window.settings
        panel.setCurrentWidget(panel.text_scroll)
        panel.set_config(Config.from_values({"supersampling": 3, "mode": "sauvola", "regions.enabled": True}))
        self.assertFalse(panel.ink_coverage_editor.isVisible())
        self.assertTrue(panel.smart_crop_editor.isVisible())
        self.assertFalse(panel.smart_crop_editor.isChecked())
        panel.smart_crop_editor.setChecked(True)
        panel.bitonal_only_editor.setChecked(True)
        self.assertTrue(panel.smart_crop_editor.isVisible())
        self.assertTrue(panel.config.processing.smart_crop)
        self.assertTrue(panel.config.processing.bitonal_only)
        self.assertFalse(panel.supersampling_editor.isVisible())
        self.assertFalse(panel.threshold_editor.isVisible())
        self.assertTrue(panel.ink_coverage_editor.isVisible())
        self.assertEqual(panel.ink_coverage_editor.text(), "50%")
        panel.ink_coverage_editor.setValue(41)
        panel.ink_coverage_editor.editingFinished.emit()
        self.assertEqual(panel.config.processing.ink_coverage, 41)
        self.assertTrue(panel.binary_codec_editor.isEnabled())
        self.assertFalse(panel.isTabEnabled(panel.indexOf(panel.images_scroll)))
        self.assertTrue(panel.isTabEnabled(panel.indexOf(self.window.output_tab)))
        panel.bitonal_only_editor.setChecked(False)
        self.assertTrue(panel.supersampling_editor.isVisible())
        self.assertEqual(panel.supersampling_editor.value(), 3)
        self.assertTrue(panel.window_editor.isEnabled())
        self.assertTrue(panel.isTabEnabled(panel.indexOf(panel.images_scroll)))
        self.assertTrue(panel.regions_enabled_editor.isChecked())
        for key, value in (("ink_coverage", 0), ("ink_coverage", 100), ("bitonal_only", 1), ("smart_crop", 1)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                Config.from_values({key: value})

    def test_supersampling_and_export_only_codec_are_independent(self) -> None:
        with patch("personal_pdf_tools.binarizer.panel.jbig2.executable", return_value="jbig2"):
            panel = SettingsPanel()
            self.addCleanup(panel.deleteLater)
        panel.set_config(Config())
        self.assertTrue(panel.try_jbig2_editor.isEnabled())
        panel.try_jbig2_editor.setChecked(True)
        self.assertTrue(panel.config.values()["try_jbig2"])
        self.assertEqual(panel.config.preview_key(), Config())
        panel.supersampling_editor.setValue(3)
        panel.supersampling_editor.editingFinished.emit()
        panel.smooth_texture_editor.setChecked(True)
        self.assertEqual(panel.config.values()["supersampling"], 3)
        self.assertTrue(panel.config.values()["smooth_texture"])
        self.assertNotEqual(panel.config.preview_key(), Config())
        self.assertEqual(Config.from_values(panel.config.values()), panel.config)
        panel.set_config(Config.from_values({"binary_codec": "flate", "mode": "sauvola"}))
        self.assertFalse(panel.try_jbig2_editor.isEnabled())
        self.assertFalse(panel.smooth_texture_editor.isEnabled())
        with patch("personal_pdf_tools.binarizer.panel.jbig2.executable", return_value=None):
            missing = SettingsPanel()
            self.addCleanup(missing.deleteLater)
            missing.set_config(Config())
            self.assertFalse(missing.try_jbig2_editor.isEnabled())

    def test_binary_compression_controls_commit_and_remember_the_level(self) -> None:
        self.window._schedule_preview(0)
        wait_for(lambda: self.window._displayed_page == 0 and not self.window.runner.busy)
        revision = self.window._preview_revision
        state = PreviewState.from_project(self.window.project)
        panel = self.window.settings
        panel.setCurrentWidget(panel.text_scroll)
        combo, spin = panel.binary_codec_editor, panel.flate_level_editor
        self.assertEqual(combo.currentText(), "Which is smallest")
        self.assertEqual((spin.minimum(), spin.maximum(), spin.value()), (0, 9, 9))
        spin.setValue(3)
        spin.editingFinished.emit()
        for value in ("group4", "group4-flate", "flate", "smallest"):
            if value.startswith("group4") and not features.check("libtiff"):
                continue
            combo.setCurrentIndex(combo.findData(value))
            combo.activated.emit(combo.currentIndex())
            self.assertEqual(spin.isEnabled(), value != "group4")
            self.assertEqual(panel.flate_level_label.isEnabled(), spin.isEnabled())
            config = self.window.project.profiles[DEFAULT_ID].config
            self.assertEqual(config.values()["binary_codec"], value)
            self.assertEqual(config.values()["flate_level"], 3)
            self.assertEqual(PreviewState.from_project(self.window.project), state)
            self.assertEqual(self.window._preview_revision, revision)
            self.assertFalse(self.window.preview_timer.isActive())
        self.window.preview_timer.stop()
        self.window.resize(980, 700)
        self.window.splitter.setSizes([self.window.left.minimumWidth(), self.window.width()])
        self.application.processEvents()
        self.assertGreaterEqual(combo.width(), combo.minimumSizeHint().width())
        self.assertEqual(panel.text_scroll.horizontalScrollBar().maximum(), 0)
        with patch.object(features, "check", return_value=False):
            fallback = SettingsPanel()
            self.addCleanup(fallback.deleteLater)
            choices = fallback.binary_codec_editor
            for value in ("group4", "group4-flate"):
                self.assertFalse(choices.model().item(choices.findData(value)).isEnabled())

    def test_special_text_is_independent_of_images_and_global_threshold(self) -> None:
        panel = self.window.settings
        panel.set_config(Config())
        panel.regions_clean_background_editor.setChecked(True)
        self.assertEqual(panel.config.values()["mode"], "fixed")
        self.assertEqual(panel.config.values()["regions.shaded_mode"], "preserve")
        self.assertEqual(panel.config.values()["regions.shaded_fallback"], "gray4")
        self.assertTrue(panel.regions_shaded_stroke_editor.isEnabled())
        self.assertFalse(panel.regions_mode_editor.isEnabled())
        panel.regions_color_text_enabled_editor.setChecked(True)
        self.assertTrue(panel.regions_color_text_mode_editor.isEnabled())
        self.assertFalse(panel.regions_enabled_editor.isChecked())
        panel.regions_shaded_mode_editor.setCurrentIndex(panel.regions_shaded_mode_editor.findData("gray2"))
        panel.regions_shaded_mode_editor.activated.emit(panel.regions_shaded_mode_editor.currentIndex())
        self.assertFalse(panel.regions_shaded_stroke_editor.isEnabled())
        self.assertTrue(panel.regions_shaded_contrast_editor.isEnabled())
        self.assertEqual(Config.from_values(panel.config.values()), panel.config)

    def test_image_whitening_controls_apply_only_to_images(self) -> None:
        panel = self.window.settings
        panel.set_config(Config.from_values({"regions.enabled": True}))
        self.assertTrue(panel.editors["regions.whiten"].isEnabled())
        self.assertFalse(panel.editors["regions.white_point"].isEnabled())
        panel.editors["regions.whiten"].setChecked(True)
        self.assertTrue(panel.config.processing.regions.whiten)
        self.assertTrue(panel.editors["regions.white_point"].isEnabled())
        self.assertFalse(panel.config.processing.regions.color_text_whiten)
        panel.set_config(Config.from_values({"mode": "sauvola", "regions.clean_background": True,
                                            "regions.whiten": True}))
        self.assertFalse(panel.editors["regions.white_point"].isEnabled())
        panel.set_config(Config())
        self.assertFalse(panel.editors["regions.whiten"].isEnabled())

    def test_apply_all_pages_and_hide_default_profile_ranges(self) -> None:
        window = self.window
        default_item = window.profile_list.topLevelItem(0)
        self.assertEqual(default_item.text(1), "")
        self.assertIn("3 page(s)", default_item.toolTip(1))
        identity = window.project.add_profile("Special", DEFAULT_ID)
        window._load_profiles()
        window._load_current_page()
        with patch.object(PageRangeDialog, "get_text", return_value=("ALL", True)) as dialog:
            window._apply_profile_pages(identity)
        self.assertIn("all", dialog.call_args.args[2])
        self.assertEqual(window.project.assignments, [identity] * 3)
        self.assertEqual(window.profile_list.topLevelItem(0).text(1), "")
        self.assertEqual(window.profile_list.topLevelItem(2).text(1), "1-3")
        with patch.object(PageRangeDialog, "get_text", return_value=("none", True)), \
                patch.object(window, "_error") as error:
            window._apply_profile_pages(DEFAULT_ID)
        error.assert_called_once()
        self.assertEqual(window.project.assignments, [identity] * 3)

    def test_close_pdf_releases_handles_resets_and_can_reopen(self) -> None:
        window = self.window
        window.open_path(self.source)
        wait_for(lambda: not window.runner.busy and window._displayed_page is not None)
        self.assertEqual(window.windowTitle(), f"PDF Binarizer - {self.source.name}")
        window.binarize_button.click()
        wait_for(lambda: not window.runner.busy)
        draft = window.draft
        self.assertTrue(draft.is_file())
        self.assertEqual(window.windowTitle(), f"* PDF Binarizer - {self.source.name}")
        buttons = QtWidgets.QMessageBox.StandardButton
        with patch.object(QtWidgets.QMessageBox, "question", return_value=buttons.Cancel):
            window.close_pdf_button.click()
            self.assertTrue(draft.is_file())
        with patch.object(QtWidgets.QMessageBox, "question", return_value=buttons.Discard):
            window.close_pdf_button.click()
        self.assertFalse(draft.parent.exists())
        self.assertIsNone(window.draft)
        self.application.processEvents()
        self.assertTrue(window.isVisible())
        self.assertIsNone(window.project)
        self.assertEqual(window.windowTitle(), "PDF Binarizer")
        self.assertEqual(window.profile_list.topLevelItemCount(), 0)
        self.assertFalse(window.close_pdf_button.isEnabled())
        moved = self.folder / "moved.pdf"
        self.source.rename(moved)
        window.open_path(moved)
        wait_for(lambda: not window.runner.busy and window._displayed_page is not None)
        self.assertEqual(window.project.source, moved)

    def test_output_dialog_numbers_defaults_and_requires_explicit_overwrite(self) -> None:
        from personal_pdf_tools.common.file_actions import choose_pdf_output
        target = self.source.with_stem(self.source.stem + "_binarized")
        target.write_bytes(b"Existing")
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=("", "")) as dialog:
            self.assertIsNone(choose_pdf_output(self.window, self.source, "binarized"))
        self.assertEqual(Path(dialog.call_args.args[2]).name, f"{self.source.stem}_binarized_2.pdf")
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(target), "PDF")), \
                patch.object(QtWidgets.QMessageBox, "exec", return_value=0):
            self.assertIsNone(choose_pdf_output(self.window, self.source, "binarized"))
            with patch.object(QtWidgets.QMessageBox, "clickedButton",
                              new=lambda message: next(button for button in message.buttons() if button.text() == "Overwrite")):
                self.assertEqual(choose_pdf_output(self.window, self.source, "binarized"), (target, True))
        self.assertEqual(target.read_bytes(), b"Existing")
        alternate = self.folder / "另存.pdf"
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                          side_effect=[(str(target), "PDF"), (str(alternate), "PDF")]) as save, \
                patch.object(QtWidgets.QMessageBox, "exec", return_value=0), \
                patch.object(QtWidgets.QMessageBox, "clickedButton", new=lambda box: box.defaultButton()):
            self.assertEqual(choose_pdf_output(self.window, self.source, "binarized"), (alternate, False))
            self.assertEqual(Path(save.call_args.args[2]).name, f"{self.source.stem}_binarized_2.pdf")
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(self.source), "PDF")), \
                patch.object(QtWidgets.QMessageBox, "exec", return_value=0), \
                patch.object(QtWidgets.QMessageBox, "clickedButton",
                             new=lambda box: next(b for b in box.buttons() if b.text() == "Overwrite source PDF")):
            self.assertEqual(choose_pdf_output(self.window, self.source, "binarized"), (self.source, "replace-open-source"))

    def test_navigation_coalesces_and_busy_blocks_all_submissions(self) -> None:
        with patch.object(self.window.runner, "start", return_value=True) as start:
            self.window.go_page(1)
            QtTest.QTest.qWait(100)
            self.window.go_page(2)
            QtTest.QTest.qWait(200)
            self.assertEqual(start.call_count, 0)
            QtTest.QTest.qWait(150)
            self.assertEqual(start.call_count, 1)
            self.assertEqual(start.call_args.args[0]["project"]["view"]["page"], 3)
        self.window.runner.busy = True
        self.window.runner.busyChanged.emit(True)
        self.window.go_page(0)
        self.assertEqual(self.window.project.current_page, 2)
        self.assertFalse(self.window.navigation.isEnabled())
        self.assertFalse(self.window.runner.start({"operation": "inspect"}))
        self.assertIsNotNone(QtWidgets.QApplication.overrideCursor())
        self.window.runner.busy = False
        self.window.runner.busyChanged.emit(False)
        self.assertIsNone(QtWidgets.QApplication.overrideCursor())

    def test_profile_selection_assignment_navigation_and_original_warning(self) -> None:
        self.window.project.assign(SKIP_ID, "1,2")
        self.window._load_current_page()
        self.window.original.setChecked(True)
        self.window.preview_timer.stop()
        default_item = self.window.profile_list.topLevelItem(0)
        self.window.profile_list.setCurrentItem(default_item)
        self.window.preview_timer.stop()
        self.assertEqual(self.window.project.assignments[0], DEFAULT_ID)
        self.assertEqual(self.window.original.styleSheet(), text_stylesheet("orange", bold=True))
        before = list(self.window.project.assignments)
        self.window.go_page(1)
        self.window.preview_timer.stop()
        self.assertEqual(self.window.project.assignments, before)
        self.assertTrue(self.window.original.isChecked())
        self.assertEqual(self.window.profile_list.currentItem().data(0, QtCore.Qt.ItemDataRole.UserRole), SKIP_ID)
        self.assertFalse(self.window.settings.widget(0).isEnabled())
        self.window.go_page(2)
        self.window.preview_timer.stop()
        self.assertEqual(self.window.original.styleSheet(), text_stylesheet("orange", bold=True))

    def test_numeric_settings_wait_for_commit_and_sliders_wait_for_release(self) -> None:
        panel = self.window.settings
        self.window.project.assign(DEFAULT_ID, "1")
        self.window._load_current_page()
        spy = QtTest.QSignalSpy(panel.configChanged)
        spin = panel.editors["threshold"]
        spin.setValue(151)
        self.assertEqual(spy.count(), 0)
        spin.editingFinished.emit()
        self.window.preview_timer.stop()
        self.assertEqual(spy.count(), 1)
        slider = panel.sliders["threshold"]
        slider.setValue(160)
        self.assertEqual(spy.count(), 1)
        slider.sliderReleased.emit()
        self.window.preview_timer.stop()
        self.assertEqual(spy.count(), 2)

    def test_real_worker_open_preview_and_repeated_profile_render(self) -> None:
        self.window.project = None
        self.window.open_path(self.source)
        wait_for(lambda: self.window.project is not None and self.window._displayed_page == 0 and not self.window.runner.busy)
        self.assertEqual(self.window.project.assignments, [DEFAULT_ID] * 3)
        self.window.go_page(2)
        wait_for(lambda: self.window._displayed_page == 2 and not self.window.runner.busy)
        self.assertIn("Processed page 3", self.window.status.text())
        self.window.original.setChecked(True)
        wait_for(lambda: "Original page 3" in self.window.status.text() and not self.window.runner.busy)
        self.assertTrue(self.window.original.isChecked())
        output = self.folder / "gui-export.pdf"
        original = self.source.read_bytes()
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName") as save, \
                patch.object(QtWidgets.QApplication, "alert") as alert:
            self.assertFalse(self.window.export_button.isEnabled())
            self.window.original.setChecked(False)
            self.assertIn("Processed page 3", self.window.status.text())
            self.window.go_page(1)
            wait_for(lambda: self.window._displayed_page == 1 and not self.window.runner.busy)
            self.assertIn("Processed page 2", self.window.status.text())
            self.assertTrue(self.window.save_shown_page.isEnabled())
            self.assertFalse(self.window.export_button.isEnabled())
            self.assertIsNone(self.window.draft)
            self.assertFalse(self.window.dirty)
            alert.assert_not_called()
            self.summary.assert_not_called()
            self.window.binarize_button.click()
            self.assertFalse(self.window.toolbar.next.isEnabled())
            wait_for(lambda: not self.window.runner.busy)
            alert.assert_called_once_with(self.window)
            save.assert_not_called()
        self.summary.assert_called_once()
        parent, title, summary = self.summary.call_args.args
        self.assertIs(parent, self.window)
        self.assertEqual(title, "Binarization complete")
        self.assertIn("Before:", summary)
        self.assertIn("After:", summary)
        self.assertIn("Size change:", summary)
        self.assertIn(f"{(self.window.draft.stat().st_size - len(original)) / len(original):+.1%}", summary)
        self.notice.assert_not_called()
        self.assertEqual(self.source.read_bytes(), original)
        self.assertTrue(self.window.dirty)
        self.assertTrue(self.window.export_button.isEnabled())
        for destination in (output, self.folder / "second.pdf"):
            with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(destination), "")):
                self.window.export_button.click()
            wait_for(lambda: not self.window.runner.busy)
            self.assertEqual(destination.read_bytes(), self.window.draft.read_bytes())
            self.assertFalse(self.window.dirty)
        self.summary.assert_called_once()
        self.assertNotIn("Size change:", self.notice.call_args.args[2])
        with pymupdf.open(output) as result:
            self.assertEqual([page.get_images()[0][4] for page in result], [1, 1, 1])

    def test_real_worker_pause_resume_stop_and_edit_again(self) -> None:
        window = self.window
        controls = window.task_buttons
        window.preview_timer.stop()
        window._preview_requested = False
        for stop in (False, True):
            previous = window.draft
            window.binarize_button.click()
            # Request pause before pumping events / allowing the worker to start.
            controls.pause_button.click()
            pause, cancel = window.runner.pause_marker, window.runner.cancel_marker
            self.assertTrue(pause.exists())
            wait_for(lambda: window.runner.paused)
            self.assertTrue(window.runner.busy)
            self.assertIsNone(QtWidgets.QApplication.overrideCursor())
            self.assertEqual(controls.pause_button.text(), "Resume")
            self.assertTrue(controls.stop_button.isEnabled())
            self.assertFalse(window.settings.isEnabled())
            value = controls.progress_bar.value()
            QtTest.QTest.qWait(180)
            self.assertEqual(controls.progress_bar.value(), value)
            self.assertEqual(window.draft, previous)
            if stop:
                controls.stop_button.click()
            else:
                controls.pause_button.click()
            wait_for(lambda: not window.runner.busy)
            self.assertFalse(pause.exists())
            self.assertFalse(cancel.exists())
            self.assertFalse(window.runner.paused)
            self.assertIsNone(QtWidgets.QApplication.overrideCursor())
            self.assertTrue(window.settings.isEnabled())
            self.assertTrue(window.export_button.isEnabled())
            self.assertTrue(controls.pause_button.isVisible())
            self.assertFalse(controls.pause_button.isEnabled())
            self.assertTrue(window.draft.is_file())
            self.summary.assert_called_once()
            if stop:
                self.assertEqual(window.draft, previous)
                self.assertIn("cancelled", window.status.text())
                window.settings.editors["threshold"].setValue(160)
                window.settings.editors["threshold"].editingFinished.emit()
                self.assertEqual(window.project.profiles[DEFAULT_ID].config.threshold, 160)
                window.preview_timer.stop()
                window._preview_requested = False
        # Reprocess the untouched source and discard only the old temporary result.
        window.binarize_button.click()
        wait_for(lambda: not window.runner.busy)
        self.assertFalse(previous.exists())
        self.assertTrue(window.draft.is_file())

    def test_cancelled_save_dialog_preserves_pending_preview_and_draft(self) -> None:
        window = self.window
        window.binarize_button.click()
        wait_for(lambda: not window.runner.busy)
        draft = window.draft

        def cancel_dialog(*args: object, **kwargs: object) -> tuple[str, str]:
            self.assertFalse(window.preview_timer.isActive())
            QtTest.QTest.qWait(30)
            self.assertFalse(window.runner.busy)
            return "", ""

        window._schedule_preview(0)
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", side_effect=cancel_dialog) as dialog:
            window.export_button.click()
        dialog.assert_called_once()
        self.assertTrue(window.preview_timer.isActive())
        self.assertTrue(window._preview_requested)
        self.assertTrue(window.dirty)
        self.assertTrue(draft.is_file())
        window.preview_timer.stop()

    def test_project_json_is_not_a_document(self) -> None:
        path = self.folder / "old.binarize.json"
        path.write_text("{}", encoding="utf-8")
        before = self.window.project
        with patch.object(self.window.runner, "start") as start:
            self.assertFalse(self.window.file_drops.deliver([str(path)]))
            self.window.open_path(path)
            start.assert_not_called()
        self.assertIs(self.window.project, before)
        self.assertFalse(hasattr(self.window, "open_project_button"))

    def test_review_files_are_saved_with_the_draft_even_after_settings_change(self) -> None:
        window = self.window
        window.save_regions.setChecked(True)
        window.save_annotations.setChecked(True)
        window.binarize_button.click()
        wait_for(lambda: not window.runner.busy)
        output = self.folder / "review.pdf"
        sidecar = output.with_suffix(".regions.json")
        annotations = self.folder / "review_regions"
        self.assertFalse(sidecar.exists())
        self.assertFalse(annotations.exists())
        window.save_regions.setChecked(False)
        window.save_annotations.setChecked(False)
        buttons = QtWidgets.QMessageBox.StandardButton
        with patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(output), "")) as dialog:
            with patch.object(QtWidgets.QMessageBox, "question", return_value=buttons.Cancel):
                window.export_button.click()
            dialog.assert_not_called()
            with patch.object(QtWidgets.QMessageBox, "question", return_value=buttons.Save):
                window.export_button.click()
        wait_for(lambda: not window.runner.busy)
        self.assertTrue(output.is_file())
        self.assertEqual(json.loads(sidecar.read_text(encoding="utf-8"))["page_count"], 3)
        self.assertEqual(len(list(annotations.glob("*.png"))), 3)

    def test_failed_rerun_keeps_previous_draft(self) -> None:
        window = self.window
        window.binarize_button.click()
        wait_for(lambda: not window.runner.busy)
        draft = window.draft
        window.region_path.setText(str(self.folder / "missing.json"))
        window._output_changed()
        with patch.object(QtWidgets.QMessageBox, "critical") as error, patch.object(QtWidgets.QApplication, "alert") as alert:
            window.binarize_button.click()
            wait_for(lambda: not window.runner.busy)
            error.assert_called_once()
            alert.assert_not_called()
            self.summary.assert_called_once()
        self.assertTrue(draft.is_file())
        self.assertEqual(window.draft, draft)
        self.assertIsNone(window._pending_workspace)
        self.assertTrue(window.dirty)
        self.assertTrue(window.export_button.isEnabled())
        window.preview_timer.stop()

    def test_pdf_drop_on_preview_opens_through_the_window(self) -> None:
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(str(self.source))])
        entered = QtGui.QDragEnterEvent(QtCore.QPoint(20, 20), QtCore.Qt.DropAction.CopyAction, mime,
                                        QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        dropped = QtGui.QDropEvent(QtCore.QPointF(20, 20), QtCore.Qt.DropAction.CopyAction, mime,
                                   QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        with patch.object(self.window.file_drops, "open_path") as opened:
            QtWidgets.QApplication.sendEvent(self.window.viewer.viewport(), entered)
            self.assertTrue(entered.isAccepted())
            QtWidgets.QApplication.sendEvent(self.window.viewer.viewport(), dropped)
        opened.assert_called_once_with(self.source)

    def test_unc_file_drop_through_native_window_routing(self) -> None:
        # External desktop drags first reach QWindow, then a child or its parent.
        source = Path("//example.invalid/share/Chinese 书籍/file with spaces.pdf")
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(str(source))])
        point = self.window.viewer.viewport().mapTo(self.window, QtCore.QPoint(20, 20))
        with patch.object(self.window.file_drops, "open_path") as opened:
            for event in (QtGui.QDragEnterEvent(point, QtCore.Qt.DropAction.CopyAction, mime,
                             QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier),
                          QtGui.QDragMoveEvent(point, QtCore.Qt.DropAction.CopyAction, mime,
                             QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier),
                          QtGui.QDropEvent(QtCore.QPointF(point), QtCore.Qt.DropAction.CopyAction, mime,
                             QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)):
                QtWidgets.QApplication.sendEvent(self.window.windowHandle(), event)
                self.assertTrue(event.isAccepted())
        opened.assert_called_once_with(source)

    def test_compact_layout_and_page_jump_on_enter_or_focus_loss(self) -> None:
        window = self.window
        toolbar = window.toolbar
        controls = window.task_buttons
        self.assertTrue(window.left.isAncestorOf(window.open_pdf_button))
        self.assertEqual(toolbar.previous.text(), "")
        self.assertEqual(toolbar.next.text(), "")
        self.assertGreaterEqual(toolbar.next.width(), toolbar.next.sizeHint().width())
        self.assertGreaterEqual(toolbar.page_number.width(), toolbar.page_number.sizeHint().width())
        self.assertEqual(toolbar.page_total.text(), "/ 3")
        self.assertEqual(sum(action.isSeparator() for action in toolbar.actions()), 1)
        self.assertTrue(window.tool_toolbar.isAncestorOf(window.original))
        self.assertTrue(window.tool_toolbar.isAncestorOf(window.show_regions))
        self.assertGreater(window.profile_list.height(), 80)
        toolbar_bottom = toolbar.mapTo(window, toolbar.rect().bottomLeft()).y()
        self.assertLessEqual(window.viewer.mapTo(window, QtCore.QPoint()).y(), toolbar_bottom + 8)
        self.assertFalse(controls.progress_bar.isEnabled())
        self.assertTrue(controls.stop_button.isVisible())
        self.assertFalse(controls.stop_button.isEnabled())
        self.assertFalse(window.left.isAncestorOf(window.task_buttons))
        self.assertFalse(controls.pause_button.icon().isNull())
        self.assertFalse(controls.stop_button.icon().isNull())
        toolbar.page_number.setFocus()
        self.application.processEvents()
        QtTest.QTest.keyClick(toolbar.page_number, QtCore.Qt.Key.Key_A, QtCore.Qt.KeyboardModifier.ControlModifier)
        QtTest.QTest.keyClicks(toolbar.page_number, "3")
        self.assertEqual(window.project.current_page, 0)
        QtTest.QTest.keyClick(toolbar.page_number, QtCore.Qt.Key.Key_Return)
        self.assertEqual(window.project.current_page, 2)
        window.preview_timer.stop()

        QtTest.QTest.keyClick(toolbar.page_number, QtCore.Qt.Key.Key_A, QtCore.Qt.KeyboardModifier.ControlModifier)
        QtTest.QTest.keyClicks(toolbar.page_number, "1")
        window.original.setFocus()
        self.application.processEvents()
        self.assertEqual(window.project.current_page, 0)
        window.preview_timer.stop()

    def test_file_and_processing_buttons_fit_the_narrow_pane(self) -> None:
        window = self.window
        self.assertIsNone(window.left.findChild(QtWidgets.QToolBar))
        for width in (1440, 980, 1200, 980):
            window.resize(width, 680)
            window.splitter.setSizes([window.left.minimumWidth(), width])
            self.application.processEvents()
            for button in (window.open_pdf_button, window.close_pdf_button, window.binarize_button,
                           window.export_button):
                with self.subTest(button=button.text(), width=width):
                    self.assertTrue(button.isVisible())
                    self.assertGreaterEqual(button.width(), button.sizeHint().width())
                    self.assertGreaterEqual(button.height(), button.sizeHint().height())
                    self.assertTrue(button.parentWidget().rect().contains(button.geometry()))
            for button in (window.open_pdf_button, window.close_pdf_button, window.export_button):
                self.assertFalse(button.icon().isNull())
            self.assertEqual(window.binarize_button.width(), window.settings.width())
            self.assertFalse(window.left.isAncestorOf(window.export_button))

    def test_actual_profile_original_refresh_and_stale_editor_flag(self) -> None:
        window = self.window
        window.project.assign(SKIP_ID, "1")
        window._load_current_page()
        window._schedule_preview(0)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        original = window.viewer._original.toImage()
        window.profile_list.setCurrentItem(window.profile_list.topLevelItem(0))
        wait_for(lambda: "Processed page 1" in window.status.text() and not window.runner.busy)
        processed = window.viewer._original.toImage()
        self.assertNotEqual(processed, original)
        window.settings.editing = True  # Former text editor has already lost focus.
        window.viewer.setFocus()
        window.original.setChecked(True)
        wait_for(lambda: "Original page 1" in window.status.text() and not window.runner.busy)
        self.assertEqual(window.viewer._original.toImage(), original)
        window.original.setChecked(False)
        wait_for(lambda: "Processed page 1" in window.status.text() and not window.runner.busy)
        self.assertEqual(window.viewer._original.toImage(), processed)
        window.profile_list.setCurrentItem(window.profile_list.topLevelItem(1))
        wait_for(lambda: "no-processing" in window.status.text() and not window.runner.busy)
        self.assertEqual(window.viewer._original.toImage(), original)

    def test_viewer_zoom_auto_fit_and_focus_scoped_navigation(self) -> None:
        window = self.window
        pixmap = QtGui.QPixmap(900, 1200)
        pixmap.fill(QtCore.Qt.GlobalColor.white)
        window.viewer.set_pixmap(pixmap, ("book", 0))
        window.toolbar.zoom.setValue(37.5)
        window.toolbar.zoom.editingFinished.emit()
        self.assertAlmostEqual(window.viewer.transform().m11(), .375)
        self.assertEqual(window.toolbar.zoom.suffix(), " %")
        window.viewer.set_pixmap(pixmap, ("book", 1))
        self.assertEqual(window.viewer.mode, ViewMode.PAGE)
        window.toolbar.auto_fit.setChecked(False)
        window.viewer.set_zoom(75)
        window.viewer.set_pixmap(pixmap, ("book", 2))
        self.assertAlmostEqual(window.viewer.transform().m11(), .75)
        window.viewer.setFocus()
        QtTest.QTest.keyClick(window.viewer, QtCore.Qt.Key.Key_PageDown)
        self.assertEqual(window.project.current_page, 1)
        window.preview_timer.stop()
        QtTest.QTest.keyClick(window.viewer, QtCore.Qt.Key.Key_Right)
        self.assertEqual(window.project.current_page, 2)
        window.preview_timer.stop()
        self.assertEqual(window.navigation.selected_pages(), (2,))
        window.navigation.pages.setFocus()
        QtTest.QTest.keyClick(window.navigation.pages, QtCore.Qt.Key.Key_Up)
        self.assertEqual(window.project.current_page, 1)
        self.assertEqual(window.navigation.selected_pages(), (1,))
        window.preview_timer.stop()
        QtTest.QTest.keyClick(window.navigation.pages, QtCore.Qt.Key.Key_Right)
        self.assertEqual(window.project.current_page, 2)
        self.assertEqual(window.navigation.selected_pages(), (2,))
        window.preview_timer.stop()
        window.region_path.setFocus()
        QtTest.QTest.keyClick(window.region_path, QtCore.Qt.Key.Key_Left)
        self.assertEqual(window.project.current_page, 2)
        window.navigation.pages.setFocus()
        QtTest.QTest.keyClick(window.navigation.pages, QtCore.Qt.Key.Key_Left)
        wait_for(lambda: not window.runner.busy and not window.preview_timer.isActive())
        self.assertEqual(window.project.current_page, 1)
        self.assertEqual(window.navigation.selected_pages(), (1,))
        self.assertTrue(window.navigation.pages.hasFocus())
        with patch.object(window.runner, "busy", True):
            QtTest.QTest.keyClick(window.navigation.pages, QtCore.Qt.Key.Key_Right)
            self.assertEqual(window.project.current_page, 1)
            self.assertEqual(window.navigation.selected_pages(), (1,))

    def test_image_tab_tracks_view_and_profile_and_blue_outline_can_be_cleared(self) -> None:
        window = self.window
        window.navigation.setCurrentIndex(2)
        window._schedule_preview(0)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        tree = window.navigation.images
        self.assertGreater(tree.topLevelItemCount(), 0)
        self.assertIn("144.0 × 72.0 pt", window.navigation.page_size_label.text())
        self.assertIn("72 DPI", window.navigation.scan_dpi_label.text())
        self.assertIn("300 DPI", window.navigation.preview_dpi_label.text())
        processed_codec = tree.topLevelItem(0).text(1)
        processed_dpi = float(tree.topLevelItem(0).text(2))
        item = tree.topLevelItem(0)
        point = QtCore.QPoint(15, tree.visualItemRect(item).center().y())
        QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertIsNotNone(window.viewer._image_highlight)
        self.assertEqual(window.viewer._image_highlight.pen().color(), QtGui.QColor("#1677ff"))
        bounds = window.preview_cache.get(PreviewState.from_project(window.project)).images[0].bounds
        self.assertAlmostEqual(window.viewer._image_highlight.rect().x(),
                               bounds[0] * window.viewer._bounds.width(), delta=1)
        window.viewer.set_regions([(.1, .2, .3, .4)])
        QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertIsNone(window.viewer._image_highlight)
        self.assertEqual(len(window.viewer._region_items), 1)
        QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertIsNotNone(window.viewer._image_highlight)
        QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton,
                                pos=QtCore.QPoint(15, tree.viewport().height() - 5))
        self.assertIsNone(window.viewer._image_highlight)
        QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertIsNotNone(window.viewer._image_highlight)
        QtTest.QTest.keyClick(tree, QtCore.Qt.Key.Key_Escape)
        self.assertIsNone(window.viewer._image_highlight)
        window.original.setChecked(True)
        wait_for(lambda: not window._preview_requested and not window.runner.busy)
        self.assertEqual(tree.topLevelItem(0).text(1), "JPEG")
        self.assertIn("144.0 × 72.0 pt", window.navigation.page_size_label.text())
        self.assertIn("72 DPI", window.navigation.scan_dpi_label.text())
        self.assertIsNone(window.viewer._image_highlight)
        window.original.setChecked(False)
        self.assertEqual(tree.topLevelItem(0).text(1), processed_codec)
        identity = window.project.add_profile("Double internal samples", DEFAULT_ID)
        window.project.profiles[identity].config = Config.from_values({"dpi": 72, "supersampling": 2})
        window.project.assign(identity, "1")
        window._load_current_page()
        window._schedule_preview(0)
        self.assertEqual(tree.topLevelItemCount(), 0)
        self.assertEqual(window.navigation.page_size_label.text(), "Page: —")
        wait_for(lambda: not window._preview_requested and not window.runner.busy
                 and tree.topLevelItemCount() > 0)
        self.assertEqual(float(tree.topLevelItem(0).text(2)), processed_dpi)
        self.assertIn("72 DPI", window.navigation.scan_dpi_label.text())
        self.assertIn("300 DPI", window.navigation.preview_dpi_label.text())
        window.go_page(1)
        self.assertEqual(window.navigation.page_size_label.text(), "Page: —")
        wait_for(lambda: window._displayed_page == 1 and not window.runner.busy)
        self.assertNotIn("144.0 × 72.0 pt", window.navigation.page_size_label.text())
        self.assertIn("DPI", window.navigation.preview_dpi_label.text())

    def test_high_zoom_reads_enlarged_scan_pixels_and_restores_cached_view(self) -> None:
        window = self.window
        window.project.profiles[DEFAULT_ID].config = Config.from_values({
            "dpi": 442, "dpi_policy": "target", "supersampling": 2, "mode": "sauvola",
        })
        window.project.assign(DEFAULT_ID, "1")
        window._load_current_page()
        window._schedule_preview(0)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        viewer = window.viewer
        frame = window.preview_cache.get(PreviewState.from_project(window.project))
        assert frame is not None and isinstance(frame.pixmap, PdfFrame)
        self.assertTrue(viewer._item.has_pdf)
        self.assertGreater(viewer._bounds.width(), frame.pixmap.width())
        self.assertTrue(frame.pixmap.original)
        self.assertEqual(frame.size, len(frame.pixmap.pdf) + len(frame.pixmap.original or b""))

        target = self.folder / "page.pdf"
        export_project(window.project, target, one_page=True)
        with workflow.Pdf.open_document(target, interactive=False) as (document, _):
            image = pymupdf.Pixmap(document, document[0].get_images()[0][0])
            self.assertEqual(frame.pixmap.reference, (image.width, image.height))
            with pymupdf.open(stream=frame.pixmap.pdf, filetype="pdf") as snapshot:
                self.assertEqual(pymupdf.Pixmap(snapshot, snapshot[0].get_images()[0][0]).samples, image.samples)

        def text_pixels() -> set[int]:
            # Inspect the fixture's text, excluding the canvas and page boundary.
            point = QtCore.QPointF(viewer._bounds.width() * .32, viewer._bounds.height() * .72)
            viewer.centerOn(point)
            center = viewer.mapFromScene(point)
            crop = viewer.viewport().grab(QtCore.QRect(center.x() - 56, center.y() - 32, 112, 64))
            gray = crop.toImage().convertToFormat(QtGui.QImage.Format.Format_Grayscale8)
            return set(bytes(gray.constBits()))

        for zoom in (75, 100, 125, 318.33, 50, 318.33):
            window.toolbar.zoom.setValue(zoom)
            if zoom == 100:
                self.assertAlmostEqual(viewer.transform().m11() * viewer.devicePixelRatioF(), 1)
            if zoom >= 100:
                self.assertEqual(text_pixels(), {0, 255})
            else:
                self.assertGreater(len(text_pixels()), 2)
        window.original.setChecked(True)
        wait_for(lambda: not window._preview_requested and not window.runner.busy)
        self.assertGreater(len(text_pixels()), 2)
        transform = viewer.viewportTransform()
        for _ in range(4):
            QtTest.QTest.keyPress(viewer, QtCore.Qt.Key.Key_Space)
            self.assertTrue(window.original.isChecked())
            self.assertEqual(viewer._original.reference, frame.pixmap.reference)
            QtTest.QTest.keyRelease(viewer, QtCore.Qt.Key.Key_Space)
        self.assertAlmostEqual(viewer.viewportTransform().dx(), transform.dx(), delta=1)
        self.assertAlmostEqual(viewer.viewportTransform().dy(), transform.dy(), delta=1)
        window.original.setChecked(False)
        self.assertEqual(text_pixels(), {0, 255})
        window.go_page(1)
        wait_for(lambda: window._displayed_page == 1 and not window.runner.busy)
        self.assertTrue(viewer._item.has_pdf)  # Cropped, rotated page.

    def test_mixed_dpi_images_keep_their_placement_and_native_detail(self) -> None:
        """The larger placement defines 100%. The smaller one resolves at 200%."""
        source = self.folder / "mixed.pdf"
        with pymupdf.open() as document:
            page = document.new_page(width=216, height=144)
            # The higher-resolution image comes first and has more samples.
            with Image.new("1", (288, 288), 1) as stripes, io.BytesIO() as data:
                painter = ImageDraw.Draw(stripes)
                for x in range(0, 288, 2):
                    painter.line((x, 0, x, 287), fill=0)
                stripes.save(data, format="PNG")
                page.insert_image(pymupdf.Rect(144, 0, 216, 72), stream=data.getvalue())
            with Image.new("RGB", (288, 192), "red") as red, io.BytesIO() as data:
                red.save(data, format="PNG")
                page.insert_image(pymupdf.Rect(0, 0, 144, 96), stream=data.getvalue())
            page.insert_text((15, 125), "Vector text")
            workflow.Pdf.save_new(document, source)
        window = self.window
        window.project = Project.create(source, 1)
        window.project.show_original = True
        window._load_current_page()
        window._schedule_preview(0)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        viewer = window.viewer
        self.assertEqual(viewer._bounds.size(), QtCore.QSizeF(432, 288))
        self.assertTrue(viewer._item.has_pdf)
        viewer.actual_pixels()
        viewer.centerOn(144, 96)
        point = viewer.mapFromScene(144, 96)
        image = viewer.viewport().grab().toImage()
        self.assertEqual(image.pixelColor(point * image.devicePixelRatioF()), QtGui.QColor("red"))
        window.navigation.setCurrentWidget(window.navigation.image_tab)
        tree = window.navigation.images
        point = tree.visualItemRect(tree.topLevelItem(0)).center()
        def choose_zoom() -> None:
            menu = QtWidgets.QApplication.activePopupWidget()
            if isinstance(menu, QtWidgets.QMenu):
                menu.setActiveAction(menu.actions()[0])
                QtTest.QTest.keyClick(menu, QtCore.Qt.Key.Key_Return)

        QtCore.QTimer.singleShot(0, choose_zoom)
        tree.customContextMenuRequested.emit(point)
        self.assertAlmostEqual(window.toolbar.zoom.value(), 200)
        point = viewer.mapFromScene(360, 72)
        image = viewer.viewport().grab().toImage()
        middle = point * image.devicePixelRatioF()
        samples = [image.pixelColor(middle.x() + dx, middle.y()).red() for dx in range(-48, 48)]
        self.assertEqual(set(samples), {0, 255})
        self.assertTrue(all(a != b for a, b in zip(samples, samples[1:])))

    def test_original_transport_reuses_document_and_colored_boxes_are_overlay_only(self) -> None:
        window = self.window
        window.project.assign(DEFAULT_ID, "1")
        self.assertTrue(window.show_regions.isChecked())
        self.assertTrue(window.project.show_regions)
        self.assertFalse(window.project.region_boxes_active)
        region_path = self.folder / "regions.json"
        region_path.write_text(json.dumps({"version": 1, "sha256": workflow.regions._identity(self.source),
            "page_count": 3, "pages": {"1": [{"rect": [.25, .1, .75, .7], "mode": "keep"},
                                             {"rect": [.25, .8, .75, .9], "color_text": "binary"},
                                             {"rect": [.02, .1, .2, .4], "shaded_mode": "preserve", "reversed": True},
                                             {"rect": [.02, .5, .2, .9], "shaded_mode": "gray4", "uncertain": True}]}}),
                               encoding="utf-8")
        window.project.output.region_input = region_path
        self.assertTrue(window.project.region_boxes_active)
        window._load_current_page()
        window._schedule_preview(0)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        pixels = window.viewer._original.toImage()
        colors = [workflow.regions.IMAGE_OUTLINE, workflow.regions.TEXT_OUTLINE,
                  workflow.regions.SHADED_OUTLINE, workflow.regions.UNCERTAIN_OUTLINE]
        self.assertIn("1-bit", window.viewer._region_items[2].toolTip())
        self.assertIn("4-bit · Flate", window.viewer._region_items[3].toolTip())
        self.assertEqual(window.viewer._region_items[3].pen().style(), QtCore.Qt.PenStyle.DashLine)
        self.assertEqual([item.pen().color().name() for item in window.viewer._region_items], colors)
        rect = window.viewer._region_items[0].rect()
        self.assertAlmostEqual(rect.x(), window.viewer._bounds.width() * .25, delta=2)
        window.show_regions.setChecked(False)
        self.assertFalse(window.viewer._region_items)
        self.assertEqual(window.viewer._original.toImage(), pixels)
        self.assertFalse(window.runner.busy)
        window.go_page(1)
        wait_for(lambda: window._displayed_page == 1 and not window.runner.busy)
        self.assertFalse(window.show_regions.isChecked())
        with patch.object(window.runner, "start", wraps=window.runner.start) as start:
            window.go_page(0)
            window.show_regions.setChecked(True)
            self.assertEqual(window._displayed_page, 0)
            self.assertEqual([item.pen().color().name() for item in window.viewer._region_items], colors)
            self.assertEqual(window.viewer._original.toImage(), pixels)
            start.assert_not_called()
        window.show_regions.setChecked(False)
        worker = Worker()
        buffer = PreviewBuffer()
        try:
            project = window.project
            project.show_original = True
            request = {"operation": "preview", "project": project.to_data(), "pixel_buffer": buffer.name}
            with patch("personal_pdf_tools.binarizer.worker.Pdf.open_document", wraps=workflow.Pdf.open_document) as opened:
                first = worker.run(request, lambda message: None)
                copied = buffer.read_frame(first).toImage()
                project.current_page = 1
                worker.run({**request, "project": project.to_data()}, lambda message: None)
                self.assertEqual(opened.call_count, 1)
                self.assertEqual(copied.size(), pixels.size())
                self.assertNotIn("png", first)
        finally:
            worker.close()
            buffer.close()

    def test_unloaded_file_actions_remain_enabled_and_elevation_is_explained(self) -> None:
        self.window._elevated = True
        self.window._close_pdf()
        self.assertTrue(self.window.open_pdf_button.isEnabled())
        self.assertFalse(self.window.close_pdf_button.isEnabled())
        self.assertFalse(self.window.binarize_button.isEnabled())
        self.assertFalse(self.window.export_button.isEnabled())
        self.assertFalse(self.window.profile_list.isEnabled())
        self.assertEqual(self.window.windowTitle(), "PDF Binarizer")
        self.assertIn("Administrator", self.window.status.text())
        self.assertEqual(self.window.open_pdf_button.toolTip(), ADMIN_DROP_HINT)
        self.assertIn("Open PDF", ADMIN_DROP_HINT)

    def test_cache_page_turn_is_synchronous_and_new_settings_replace_previous_result(self) -> None:
        window = self.window
        window.project.profiles[DEFAULT_ID].config = Config(72, 90)
        window._load_current_page()
        window._schedule_preview(0)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        before = window.viewer._original.toImage()
        old_state = PreviewState.from_project(window.project)
        window.go_page(1)
        wait_for(lambda: window._displayed_page == 1 and not window.runner.busy)
        with patch.object(window.runner, "start", wraps=window.runner.start) as start:
            window.go_page(0)
            self.assertEqual(window._displayed_page, 0)  # No event-loop turn or timer wait.
            self.assertFalse(window.preview_timer.isActive())
            self.assertFalse(window._preview_requested)
            self.assertFalse(window.runner.busy)
            self.assertIsNone(QtWidgets.QApplication.overrideCursor())
            self.assertEqual(window.viewer._original.toImage(), before)
            start.assert_not_called()
            # Cancels an uncached page's pending timer when returning to a hit.
            window.go_page(2)
            self.assertTrue(window.preview_timer.isActive())
            window.go_page(0)
            self.assertFalse(window.preview_timer.isActive())
            start.assert_not_called()

        window._settings_changed(Config(72, 220))
        wait_for(lambda: not window._preview_requested and not window.runner.busy)
        after = window.viewer._original.toImage()
        self.assertNotEqual(after, before)
        self.assertIsNone(window.preview_cache.get(old_state))
        self.assertEqual(window.preview_cache.get(PreviewState.from_project(window.project)).pixmap.toImage(), after)
        # Page 2 still carries the old shared-profile settings; it must be rebuilt.
        window.go_page(1)
        self.assertTrue(window.preview_timer.isActive())
        self.assertEqual(window._displayed_page, 0)
        wait_for(lambda: window._displayed_page == 1 and not window.runner.busy)
        window.go_page(0)
        self.assertEqual(window._displayed_page, 0)
        self.assertEqual(window.viewer._original.toImage(), after)

    def test_short_space_press_from_original_keeps_late_result_off_screen(self) -> None:
        window = self.window
        window.original.setChecked(True)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        viewer = window.viewer
        original = viewer._original.toImage()
        viewer.setFocus()
        QtTest.QTest.keyPress(viewer, QtCore.Qt.Key.Key_Space)
        window._start_preview()
        self.assertTrue(window.runner.busy)
        QtTest.QTest.keyRelease(viewer, QtCore.Qt.Key.Key_Space)
        wait_for(lambda: not window.runner.busy and not window._preview_requested)
        self.assertTrue(window.original.isChecked())
        self.assertEqual(viewer._original.toImage(), original)
        with patch.object(window.runner, "start", wraps=window.runner.start) as start:
            QtTest.QTest.keyPress(viewer, QtCore.Qt.Key.Key_Space)
            self.assertNotEqual(viewer._original.toImage(), original)
            QtTest.QTest.keyRelease(viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(viewer._original.toImage(), original)
            start.assert_not_called()

    def test_original_turns_skip_delay_and_processed_original_caches_stay_separate(self) -> None:
        window = self.window
        window._schedule_preview(0)
        wait_for(lambda: window._displayed_page == 0 and not window.runner.busy)
        processed = window.viewer._original.toImage()
        window.original.setChecked(True)
        self.assertFalse(window.preview_timer.isActive())
        self.assertFalse(window._preview_requested)
        wait_for(lambda: not window._preview_requested and not window.runner.busy)
        original = window.viewer._original.toImage()
        self.assertNotEqual(original, processed)
        with patch.object(window.runner, "start", wraps=window.runner.start) as start:
            QtTest.QTest.keyPress(window.viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(window.viewer._original.toImage(), processed)
            self.assertTrue(window.original.isChecked())
            self.assertTrue(window.project.show_original)
            QtTest.QTest.keyRelease(window.viewer, QtCore.Qt.Key.Key_Space)
            self.assertEqual(window.viewer._original.toImage(), original)
            start.assert_not_called()
        window.go_page(1)
        self.assertEqual(window.preview_timer.interval(), 0)
        wait_for(lambda: window._displayed_page == 1 and not window.runner.busy)
        with patch.object(window.runner, "start", wraps=window.runner.start) as start:
            window.go_page(0)
            self.assertEqual(window.viewer._original.toImage(), original)
            window.original.setChecked(False)
            self.assertEqual(window.viewer._original.toImage(), processed)
            window.original.setChecked(True)
            window._settings_changed(Config(72, 120))
            self.assertEqual(window.viewer._original.toImage(), original)
            self.assertEqual(window.original.styleSheet(), text_stylesheet("orange", bold=True))
            start.assert_not_called()
        window.original.setChecked(False)
        self.assertTrue(window.preview_timer.isActive())
        wait_for(lambda: not window._preview_requested and not window.runner.busy)

    def test_ctrl_shift_selection_applies_profile_even_when_already_current(self) -> None:
        window = self.window
        window.project.assign(SKIP_ID, "3")
        window._load_current_page()
        tree = window.navigation.pages
        window.navigation.select_page(0)
        def click_page(index: int, modifier: QtCore.Qt.KeyboardModifier) -> None:
            cell = tree.model().index(index, 1)
            point = tree.visualRect(cell).intersected(tree.viewport().rect()).center()
            QtTest.QTest.mouseClick(tree.viewport(), QtCore.Qt.MouseButton.LeftButton, modifier, point)
        with patch.object(window.runner, "start", return_value=True) as start:
            click_page(2, QtCore.Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(window.navigation.selected_pages(), (0, 2))
            self.assertFalse(window.preview_timer.isActive())
            item = window.profile_list.topLevelItem(0)
            QtTest.QTest.mouseClick(window.profile_list.viewport(), QtCore.Qt.MouseButton.LeftButton,
                                   pos=window.profile_list.visualItemRect(item).center())
            window.preview_timer.stop()
            self.assertEqual(window.project.assignments, [DEFAULT_ID] * 3)
            self.assertEqual(window.navigation.selected_pages(), (0, 2))
            window._preview_requested = False
            window.navigation.select_page(0)
            click_page(2, QtCore.Qt.KeyboardModifier.ShiftModifier)
            self.assertEqual(window.navigation.selected_pages(), (0, 1, 2))
            self.assertFalse(window.preview_timer.isActive())
            window.profile_list.setCurrentItem(window.profile_list.topLevelItem(1))
            window.preview_timer.stop()
            self.assertEqual(window.project.assignments, [SKIP_ID] * 3)
            self.assertFalse(window.settings.widget(0).isEnabled())
            self.assertEqual(window.navigation.selected_pages(), (0, 1, 2))
            start.assert_not_called()
        click_page(1, QtCore.Qt.KeyboardModifier.NoModifier)
        window.preview_timer.stop()
        self.assertEqual(window.project.current_page, 1)
        self.assertEqual(window.navigation.selected_pages(), (1,))
        self.assertTrue(tree.selectionModel().isRowSelected(1, QtCore.QModelIndex()))

    def test_preview_cache_bounds_replacement_and_region_matching(self) -> None:
        pixmap = QtGui.QPixmap(10, 10)
        pixmap.fill(QtCore.Qt.GlobalColor.white)
        state = PreviewState.from_project(self.window.project)
        first = PreviewFrame(state, pixmap, ((.1, .2, .3, .4),), True)
        cache = PreviewCache(max_bytes=first.size * 3, max_pages=2)
        cache.put(first)
        cache.put(replace(first, state=replace(state, page=1)))
        self.assertIs(cache.get(state), first)  # Refresh page 1's recency.
        cache.put(replace(first, state=replace(state, page=2)))
        self.assertIsNone(cache.get(replace(state, page=1)))
        new_state = replace(state, config=Config(72, 120))
        updated = replace(first, state=new_state)
        cache.put(updated)
        self.assertIsNone(cache.get(state))
        self.assertIs(cache.get(new_state), updated)
        self.assertEqual(cache.size, first.size * 2)
        original_state = replace(state, original=True)
        cache.put(replace(first, state=original_state))
        self.assertIsNotNone(cache.get(replace(original_state, config=Config(72, 120))))
        self.assertIsNone(cache.get(replace(original_state, config=Config(72, 120), show_regions=True)))
        self.assertIsNotNone(cache.get(replace(original_state, show_regions=True)))
        self.assertIsNone(cache.get(replace(state, region_input=self.folder / "different.json")))
        cache.max_bytes = first.size * 2
        cache.put(replace(first, state=replace(state, page=2, original=True)))
        self.assertLessEqual(cache.size, cache.max_bytes)
        self.assertIsNone(cache.get(new_state))
        cache.clear()
        self.assertEqual(cache.size, 0)

    def test_opening_another_document_clears_cached_pages(self) -> None:
        window = self.window
        window.go_page(2)
        wait_for(lambda: window._displayed_page == 2 and not window.runner.busy)
        state = PreviewState.from_project(window.project)
        self.assertIsNotNone(window.preview_cache.get(state))
        another = self.folder / "another.pdf"
        make_source(another)
        window.open_path(another)
        wait_for(lambda: window.project.source == another and window._displayed_page == 0 and not window.runner.busy)
        self.assertIsNone(window.preview_cache.get(state))


if __name__ == "__main__":
    unittest.main()
