"""Verify reusable PDF operations independently of the PDF GUI packages.

Run: conda run -n base python -m unittest discover -s test -p test_pdf_utils.py.
Requires PyMuPDF and PySide6 for fixed-canvas rotation; no QApplication needed.
"""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from utils import *


class PdfUtilityTests(unittest.TestCase):
    """Check pixel limits and retained PDF objects through the public Pdf API."""

    def test_numbered_document_names_preserve_complete_suffix_and_unicode(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / ("长😀" * 130 + ".pdf")
            reserved = set()
            for number in range(1, 12):
                output = Paths.document_output(source, "splitted", reserved=reserved)
                self.assertTrue(output.name.endswith("_splitted" + (f"_{number}" if number > 1 else "") + ".pdf"))
                self.assertLessEqual(len(output.name.encode("utf-16-le" if os.name == "nt" else "utf-8")),
                                     510 if os.name == "nt" else 255)
                reserved.add(output)
            original = root / "book_splitted.pdf"
            original.touch()
            self.assertEqual(Paths.document_output(original, "splitted"),
                             root / "book_splitted_2.pdf")
            self.assertEqual(Paths.fit_filename("文😀字", "_2.pdf", byte_limit=10, encoding="utf-8"), "文_2.pdf")

    def test_inherited_resources_and_independent_graft(self) -> None:
        with pymupdf.open() as target:
            with pymupdf.open() as source:
                page = source.new_page()
                parent = int(source.xref_get_key(page.xref, "Parent")[1].split()[0])
                child = Pdf.new_object(source, data=b"independent bytes")
                resources = Pdf.new_object(source, f"<< /XObject << /Original {child} 0 R >> >>")
                source.xref_set_key(parent, "Resources", f"{resources} 0 R")
                source.xref_set_key(page.xref, "Resources", "null")
                self.assertEqual(Pdf.page_resources(page), source.xref_object(resources))
                self.assertEqual(source.xref_get_key(page.xref, "Resources")[0], "null")
                source.xref_set_key(page.xref, "Resources", "<< /Local true >>")
                self.assertIn("/Local", Pdf.page_resources(page))
                copied = Pdf.graft_object(target, source, resources)
                source.update_stream(child, b"changed in source")
            child_copy = int(target.xref_get_key(copied, "XObject/Original")[1].split()[0])
            self.assertEqual(target.xref_stream(child_copy), b"independent bytes")

    def test_rotation_keeps_canvas_center_scale_metadata_and_white_edges(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=201, height=301)
            page.draw_rect((90.5, 140.5, 110.5, 160.5), color=None, fill=(1, 0, 0))
            page.draw_rect((140.5, 140.5, 160.5, 160.5), color=None, fill=(0, 0, 0))
            original = Pdf.render_page(page, dpi=72)
            original.set_origin(3, 7)
            original.set_dpi(200, 300)
            before = original.samples
            self.assertIs(Pdf.rotate_pixmap(original, 0), original)
            for angle in (0, 3, -3, 45, 90, -90, 180):
                rotated = Pdf.rotate_pixmap(original, angle)
                self.assertEqual((rotated.width, rotated.height), (201, 301))
                self.assertEqual((rotated.x, rotated.y, rotated.xres, rotated.yres), (3, 7, 200, 300))
                self.assertEqual(rotated.pixel(100, 150), (255, 0, 0))
                self.assertEqual(rotated.pixel(0, 0), (255, 255, 255))
            clockwise = Pdf.rotate_pixmap(original, 90)
            self.assertEqual(clockwise.pixel(100, 200), (0, 0, 0))
            self.assertEqual(clockwise.pixel(100, 211), (255, 255, 255))
            self.assertEqual(clockwise.pixel(100, 189), (255, 255, 255))
            self.assertEqual(Pdf.rotate_pixmap(original, -90).pixel(100, 100), (0, 0, 0))
            self.assertEqual(original.samples, before)
            for angle in (float("nan"), float("inf"), 181):
                with self.assertRaises(ValueError):
                    Pdf.rotate_pixmap(original, angle)
            for unsupported in (pymupdf.Pixmap(pymupdf.csGRAY, original), pymupdf.Pixmap(original, 1)):
                with self.assertRaises(ValueError):
                    Pdf.rotate_pixmap(unsupported, 30)

    def test_rotated_rgb_preview_respects_pixel_budget_and_annotation_switch(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=201.3, height=301.7)
            page.draw_rect((20, 20, 180, 180), fill=(.2, .4, .6))
            page.add_text_annot((50, 50), "Annotation")
            page = document.reload_page(page)
            before = page.read_contents()
            for rotation in (0, 2.5, 45, 90, -175):
                pixmap = Pdf.render_page(page, dpi=600, rotation=rotation, max_pixels=10_000)
                self.assertEqual(Pdf.render_size(page.rect, dpi=600, rotation=rotation, max_pixels=10_000),
                                 (pixmap.width, pixmap.height))
                self.assertLessEqual(pixmap.width * pixmap.height, 10_000)
                self.assertEqual(pixmap.n, 3)
                self.assertFalse(pixmap.alpha)
            self.assertNotEqual(Pdf.render_page(page).samples, Pdf.render_page(page, annotations=False).samples)
            self.assertEqual(page.read_contents(), before)
            for kwargs in ({"dpi": 0}, {"rotation": float("nan")}, {"max_pixels": 0}):
                with self.assertRaises(ValueError):
                    Pdf.render_page(page, **kwargs)

    def test_outline_roundtrip_keeps_actions_styles_and_validates_before_changes(self) -> None:
        with pymupdf.open() as document:
            for _ in range(3):
                document.new_page()
            root = Pdf.append_bookmark(document, "Root", 0)
            Pdf.append_bookmark(document, "Child", 1, root)
            uri = Pdf.append_bookmark(document, "Website", 0)
            document.xref_set_key(uri, "Dest", "null")
            document.xref_set_key(uri, "A", "<< /S /URI /URI (https://example.com) >>")
            document.xref_set_key(root, "C", "[1 0 0]")
            document.xref_set_key(root, "Count", "-1")
            original = Pdf.read_bookmarks(document)
            old_uri = document.xref_get_key(uri, "A")
            for invalid in ([replace(original[0], level=2)], [PdfBookmark("Bad", 4)],
                            [PdfBookmark("Missing original", 1, original_xref=99999)]):
                with self.assertRaises(ValueError):
                    Pdf.write_bookmarks(document, invalid)
                self.assertEqual(Pdf.read_bookmarks(document), original)
            Pdf.write_bookmarks(document, [replace(original[0], title="Renamed"), *original[1:]])
            rewritten = Pdf.read_bookmarks(document)
            self.assertEqual([entry.title for entry in rewritten], ["Renamed", "Child", "Website"])
            first_xref, uri_xref = rewritten[0].original_xref, rewritten[2].original_xref
            assert first_xref is not None and uri_xref is not None
            self.assertEqual(document.xref_get_key(first_xref, "C"), ("array", "[1 0 0]"))
            self.assertEqual(document.xref_get_key(first_xref, "Count"), ("int", "-1"))
            self.assertEqual(document.xref_get_key(uri_xref, "A"), old_uri)
            Pdf.write_bookmarks(document, [])
            self.assertEqual(Pdf.read_bookmarks(document), [])

    def test_label_edits_validate_whole_selection_before_mutating(self) -> None:
        labels = ["i", "ii", "1", "2"]
        for update in (Pdf.number_page_labels, Pdf.clear_page_labels):
            with self.assertRaises(ValueError):
                update(labels, [0, 99])
            self.assertEqual(labels, ["i", "ii", "1", "2"])
        Pdf.generate_page_labels(labels, 3, 20, [2, 2], toc_prefix="TOC-")
        self.assertEqual(labels, ["i", "TOC-1", "20", "21"])
        Pdf.number_page_labels(labels, [3, 2], -1, "A")
        self.assertEqual(labels[2:], ["A0", "A-1"])

    def test_numbered_outputs_and_staged_replacement(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp", prefix="pdf-save-test-") as directory:
            folder = Path(directory)
            output = folder / "result.pdf"
            self.assertEqual(Paths.available_path(output), output)
            output.write_bytes(b"Existing output")
            self.assertEqual(Paths.available_path(output).name, "result_1.pdf")
            (folder / "result_1.pdf").touch()
            self.assertEqual(Paths.available_path(output).name, "result_2.pdf")
            with pymupdf.open() as document:
                document.new_page()
                with self.assertRaises(FileExistsError):
                    Pdf.save_new(document, output)
                with patch.object(pymupdf.Document, "save", side_effect=OSError("Disk write failed")):
                    with self.assertRaises(OSError):
                        Pdf.save_new(document, output, overwrite=True)
                self.assertEqual(output.read_bytes(), b"Existing output")
                self.assertFalse(list(folder.glob(".pdf-save-*")))
                Pdf.save_new(document, output, overwrite=True)
            with Pdf.open_document(output, interactive=False) as (document, _):
                self.assertEqual(document.page_count, 1)
                with self.assertRaises(ValueError):
                    Pdf.save_new(document, output, overwrite=True)


if __name__ == "__main__":
    unittest.main()
