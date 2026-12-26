"""Verify mixed PDF objects, shared resources and scan output without page flattening."""
import contextlib
from dataclasses import replace
import io
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, features
import pymupdf

from test_pdf_binarize import ROOT, engine_settings, entry, objects, raster, workflow
from test_rclone_integration import launcher, utility
from utils import Pdf


def image_bytes(alpha: bool = False) -> bytes:
    """Create a color scan fragment with black ink and optional transparent corners."""
    with Image.new("RGBA" if alpha else "RGB", (80, 60), (0, 0, 0, 0) if alpha else "white") as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((10, 10, 65, 45), fill=(160, 100, 100, 255) if alpha else (160, 100, 100))
        draw.text((15, 20), "SCAN", fill="black")
        with io.BytesIO() as stream:
            image.save(stream, format="PNG")
            return stream.getvalue()


class ObjectPipelineTests(unittest.TestCase):
    """Exercise persisted output, not only object dictionaries before save."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=ROOT / "tmp", prefix="object-pdf-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.source, self.target = self.folder / "source.pdf", self.folder / "result.pdf"

    def convert(self, vectors: bool = False, skip: str = "", workers: int = 2) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            workflow._binarize_pdf(self.source, self.target, 144, 180, workers, skip,
                                  processing=engine_settings._Processing(vectors=vectors))

    def make_mixed(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=240, height=240)
            image = page.insert_image((10, 90, 170, 210), stream=image_bytes())
            page.draw_rect((10, 10, 60, 45), fill=(1, 0, 0), color=(0, .5, 0))
            page.draw_rect((70, 10, 120, 45), fill=(1, 1, 1), color=(1, 1, 1))
            page.insert_text((15, 65), "Native red text", color=(1, 0, 0))
            page.insert_text((15, 120), "Hidden OCR", render_mode=3)
            page.add_text_annot((180, 60), "Retain comment")
            widget = pymupdf.Widget()
            widget.field_name, widget.field_value = "kept", "value"
            widget.field_type, widget.rect = pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(15, 215, 100, 235)
            page.add_widget(widget)
            second = document.new_page(width=240, height=240)
            second.insert_image((10, 90, 170, 210), xref=image)
            document[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(10, 10, 30, 30),
                                     "page": 1, "to": pymupdf.Point(11, 25), "zoom": 1.5})
            document[1].insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(10, 10, 30, 30),
                                     "uri": "https://example.com"})
            document.set_toc([[1, "Exact destination", 1, {"kind": 1, "page": 0,
                                "to": pymupdf.Point(23, 57), "zoom": 1.7}]])
            document.save(self.source)

    def test_native_objects_bookmark_coordinates_and_shared_skipped_image(self) -> None:
        self.make_mixed()
        original_bytes = self.source.read_bytes()
        self.convert(vectors=True, skip="2")
        with pymupdf.open(self.source) as before, pymupdf.open(self.target) as after:
            self.assertEqual(before[0].get_text(), after[0].get_text())
            for old, new in zip(before[0].get_texttrace(), after[0].get_texttrace()):
                for key in ("chars", "color", "type", "size", "font", "bbox"):
                    self.assertEqual(old[key], new[key])
            self.assertEqual(after[0].get_links()[0]["page"], 1)
            self.assertEqual(after[1].get_links()[0]["uri"], "https://example.com")
            self.assertEqual(next(after[0].annots()).info["content"], "Retain comment")
            self.assertEqual(next(after[0].widgets()).field_value, "value")
            for key in ("to", "zoom", "page", "kind"):
                self.assertEqual(before.get_toc(False)[0][3][key], after.get_toc(False)[0][3][key])
            self.assertEqual(before[1].get_pixmap().samples, after[1].get_pixmap().samples)
            self.assertEqual(after[1].get_images()[0][4], 8)
            self.assertEqual(after[0].get_images()[0][4], 1)
            pix = after[0].get_pixmap()
            self.assertEqual(pix.pixel(25, 25), (0, 0, 0))
            self.assertEqual(pix.pixel(90, 25), (255, 255, 255))
        self.assertEqual(self.source.read_bytes(), original_bytes)

    def test_dpi_policy_caps_each_axis_and_optionally_upsamples(self) -> None:
        for policy, placement, expected in (
            ("cap", (160, 120), (80, 60)),
            ("target", (160, 120), (320, 240)),
            ("cap", (20, 15), (40, 30)),
            ("target", (20, 15), (40, 30)),
            ("cap", (20, 120), (40, 60)),
        ):
            with self.subTest(policy=policy, placement=placement), pymupdf.open() as document:
                width, height = placement
                page = document.new_page(width=200, height=200)
                xref = page.insert_image((0, 0, width, height), stream=image_bytes(), keep_proportion=False)
                processing = replace(engine_settings._Processing(), dpi_policy=engine_settings._DpiPolicy(policy))
                engine = objects._Engine(document, 144, 180, processing, 1)
                try:
                    engine.page_rect = page.rect
                    target = engine._image(xref, pymupdf.Matrix(width, 0, 0, height, 0, 0))
                    engine._finish()
                    document.xref_set_key(page.xref, "Resources", f"<< /XObject << /Result {target} 0 R >> >>")
                    page.set_contents(Pdf.new_object(document, data=b"/Result Do"))
                    self.assertEqual(page.get_images()[0][2:4], expected)
                finally:
                    engine.close()

    def test_only_binary_background_is_reduced_inside_a_mixed_form(self) -> None:
        with pymupdf.open() as doc:
            scan = Pdf.new_object(doc, "<< /Subtype /Image /Type /XObject /Width 8 /Height 2 "
                                  "/ColorSpace /DeviceGray /BitsPerComponent 1 /Decode [1 0] >>", b"\x30\xf1")
            palette = Pdf.new_object(doc, "<< /Subtype /Image /Width 8 /Height 2 /BitsPerComponent 1 "
                                     "/ColorSpace [/Indexed /DeviceRGB 1 <ff000000ff00>] >>", b"\x55\x33")
            gray = Pdf.new_object(doc, "<< /Subtype /Image /Width 8 /Height 2 "
                                  "/ColorSpace /DeviceGray /BitsPerComponent 4 >>", bytes(range(8)))
            mask = Pdf.new_object(doc, "<< /Subtype /Image /Width 8 /Height 2 "
                                  "/ImageMask true /BitsPerComponent 1 >>", b"\xf0\x0f")
            form = Pdf.new_object(doc, f"<< /Subtype /Form /BBox [0 0 1 1] /Resources << /XObject << "
                                  f"/Scan {scan} 0 R /Color {palette} 0 R /Gray {gray} 0 R /Mask {mask} 0 R "
                                  ">> >> >>", b"/Scan Do /Color Do /Gray Do /Mask Do")
            page = doc.new_page(width=144, height=72)
            doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Page {form} 0 R >> >>")
            page.set_contents(Pdf.new_object(doc, data=b"q 4 0 0 1 2 2 cm /Page Do Q"))
            page.insert_text((10, 40), "OCR text", render_mode=3)
            page.draw_rect((10, 20, 90, 25), fill=(1, 0, 0))
            content = page.read_contents()
            config = engine_settings._Processing(bitonal_only=True, supersampling=4, vectors=True)
            with contextlib.closing(objects._Engine(doc, 72, 180, config, 1)) as engine:
                engine.page(0)
            self.assertEqual(doc[0].read_contents(), content)
            self.assertIn("OCR text", doc[0].get_text())
            images = {i[7]: i for i in doc[0].get_images()}
            self.assertEqual(images["Scan"][2:5], (4, 1, 1))
            self.assertEqual(pymupdf.Pixmap(doc, images["Scan"][0]).samples, b"\x00\x00\xff\xff")
            for name, source in (("Color", palette), ("Gray", gray), ("Mask", mask)):
                self.assertEqual(images[name][0], source)

    def test_bitonal_coverage_and_identity_at_native_resolution(self) -> None:
        samples = np.array([[0, 255, 255, 0], [0, 255, 255, 255]], dtype=np.uint8)
        for coverage, expected in ((25, [0, 0]), (50, [0, 255]), (51, [255, 255])):
            with (self.subTest(coverage=coverage),
                  raster._reduce_bitonal(samples, (2, 1), coverage) as reduced):
                self.assertEqual(reduced.mode, "1")
                self.assertEqual(list(reduced.convert("L").tobytes()), expected)
        with raster._reduce_bitonal(samples, (4, 2), 99) as same:
            self.assertEqual(same.convert("L").tobytes(), samples.tobytes())

    def test_vector_default_preserves_colors_and_text_only_pages_have_no_image(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=100, height=100)
            page.draw_rect((10, 10, 40, 40), fill=(1, 0, 0))
            page.insert_text((10, 65), "Text")
            document.save(self.source)
        with patch.object(objects, "_render_image") as render:
            self.convert()
        render.assert_not_called()
        with pymupdf.open(self.source) as before, pymupdf.open(self.target) as after:
            self.assertEqual(before[0].read_contents(), after[0].read_contents())
            self.assertEqual(before[0].get_pixmap().samples, after[0].get_pixmap().samples)
            self.assertEqual(after[0].get_images(), [])

    def test_nested_forms_shared_with_skipped_page_keep_placement_and_text(self) -> None:
        with pymupdf.open() as tile, pymupdf.open() as document:
            page = tile.new_page(width=100, height=100)
            page.insert_image((10, 10, 90, 70), stream=image_bytes())
            page.insert_text((10, 90), "FORM", color=(0, 0, 1))
            page.draw_line((1, 1), (99, 1), color=(1, 0, 0), width=2)
            for _ in range(2):
                page = document.new_page(width=200, height=200)
                page.show_pdf_page(pymupdf.Rect(20, 30, 180, 190), tile, 0, rotate=90)
            document.save(self.source)
        self.convert(vectors=True, skip="2")
        with pymupdf.open(self.source) as before, pymupdf.open(self.target) as after:
            self.assertEqual(before[1].get_pixmap().samples, after[1].get_pixmap().samples)
            self.assertEqual(before[0].get_text("words"), after[0].get_text("words"))
            self.assertEqual(after[0].get_images()[0][4], 1)
            self.assertEqual(before[0].get_image_info()[0]["bbox"], after[0].get_image_info()[0]["bbox"])

    def test_clip_path_survives_color_override_and_text_inherits_original_red(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=100, height=100)
            page.insert_font(fontname="helv")
            page.set_contents(Pdf.new_object(document, data=(
                b"1 0 0 rg 10 10 30 30 re W f BT /helv 10 Tf 12 20 Td (RED) Tj ET "
                b"0 0 1 rg 0 0 100 100 re f")))
            document.save(self.source)
        self.convert(vectors=True)
        with pymupdf.open(self.source) as before, pymupdf.open(self.target) as after:
            self.assertEqual(after[0].get_texttrace()[0]["color"], before[0].get_texttrace()[0]["color"])
            pix = after[0].get_pixmap()
            self.assertEqual(pix.pixel(5, 5), (255, 255, 255))
            self.assertEqual(pix.pixel(20, 80), (0, 0, 0))

    def test_transparent_image_preserves_underlying_vector(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=80, height=60)
            page.draw_rect(page.rect, color=None, fill=(0, 0, 1))
            page.insert_image(page.rect, stream=image_bytes(alpha=True))
            document.save(self.source)
        self.convert()
        with pymupdf.open(self.target) as document:
            pix = document[0].get_pixmap()
            self.assertEqual(pix.pixel(3, 3), (0, 0, 255))
            self.assertEqual(pix.pixel(30, 35), (0, 0, 0))

    def test_inline_image_is_processed_and_native_text_is_unchanged(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=100, height=100)
            page.insert_font(fontname="helv")
            page.set_contents(Pdf.new_object(document, data=(
                b"q 80 0 0 40 10 20 cm BI /W 2 /H 1 /BPC 8 /CS /G ID "
                b"\x80\xff EI Q BT /helv 10 Tf 10 80 Td (INLINE) Tj ET")))
            document.save(self.source)
        self.convert()
        with pymupdf.open(self.target) as document:
            self.assertIn("INLINE", document[0].get_text())
            self.assertEqual(document[0].get_images()[0][4], 1)
            pix = document[0].get_pixmap()
            self.assertEqual(pix.pixel(20, 60), (0, 0, 0))
            self.assertEqual(pix.pixel(80, 60), (255, 255, 255))

    def test_packed_and_alternate_colors_use_rendered_tones(self) -> None:
        # The samples are big-endian, packed MSB first. Include per-row padding.
        tint = "<</FunctionType 2 /Domain [0 1] /C0 [1] /C1 [0] /N 1>>"
        white_point = "<</WhitePoint [.95 1 1.09]>>"
        fixtures = (
            ("/DeviceGray", 1, "40", "01", ""),
            ("/DeviceGray", 2, "1b", "0011", ""),
            ("/DeviceGray", 4, "0123456789abcdef", "0000000011111111", ""),
            ("/DeviceGray", 4, "078f", "1100", "/Decode [1 0]"),
            ("/DeviceGray", 16, "0000ffff", "01", ""),
            ("/DeviceRGB", 4, "000fff", "01", ""),
            ("/DeviceRGB", 16, "000000000000ffffffffffff", "01", ""),
            ("/DeviceCMYK", 2, "0003", "10", ""),
            ("[/Indexed /DeviceRGB 3 <ffffff00000000ff000000ff>]", 2, "1b", "1010", ""),
            ("[/Indexed /Theme 1 <ff00>]", 1, "55", "10101010", ""),
            (f"[/CalGray {white_point}]", 4, "0f", "01", ""),
            (f"[/CalRGB {white_point}]", 8, "000000ffffff", "01", ""),
            (f"[/Lab {white_point}]", 8, "008080ff8080", "01", ""),
            (f"[/Separation /Ink /DeviceGray {tint}]", 4, "0f", "10", ""),
            (f"[/DeviceN [/Ink] /DeviceGray {tint}]", 4, "0f", "10", ""),
        )
        with pymupdf.open() as doc:
            for space, bits, data, expected, extra in fixtures:
                scan = Pdf.new_object(doc, f"<< /Type /XObject /Subtype /Image /ColorSpace {space} "
                                      f"/Width {len(expected)} /Height 2 /BitsPerComponent {bits} {extra} >>",
                                      bytes.fromhex(data) * 2)
                page = doc.new_page(width=96, height=16)
                doc.xref_set_key(page.xref, "Resources",
                                 f"<< /XObject << /Scan {scan} 0 R >> /ColorSpace << /Theme /DeviceGray >> >>")
                page.set_contents(Pdf.new_object(doc, data=b"96 0 0 16 0 0 cm /Scan Do"))
            with contextlib.closing(objects._Engine(doc, 144, 128, engine_settings._Processing(), 2)) as engine:
                for index in range(len(doc)):
                    engine.page(index)
            with pymupdf.open(stream=doc.tobytes(garbage=3), filetype="pdf") as result:
                for page, (space, bits, _, expected, extra) in zip(result, fixtures, strict=True):
                    with self.subTest(space=space, bits=bits, decode=extra):
                        image = page.get_images()[0]
                        self.assertEqual(image[2:6], (len(expected), 2, 1, "DeviceGray"))
                        self.assertEqual(pymupdf.Pixmap(result, image[0]).samples,
                                         bytes(int(bit) * 255 for bit in expected) * 2)

    def test_image_and_inline_palettes_follow_local_resources(self) -> None:
        with pymupdf.open() as doc:
            scan = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /ColorSpace /Theme "
                                  "/Width 8 /Height 1 /BitsPerComponent 1 >>", b"\x55")
            inline = b"BI /W 8 /H 1 /BPC 1 /CS "
            cases = (
                ("ff00", b"/Scan Do", b"\xff\x00"),
                ("00ff", b"/Scan Do", b"\x00\xff"),
                ("ff00", inline + b"/Theme ID U EI", b"\xff\x00"),
                ("00ff", inline + b"[/I /RGB 1 <ffffff000000>] /F [/AHx] ID 55> EI", b"\xff\x00"),
            )
            for palette, content, _ in cases:
                page = doc.new_page(width=96, height=16)
                doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Scan {scan} 0 R >> "
                                 f"/ColorSpace << /Theme [/Indexed /DeviceGray 1 <{palette}>] >> >>")
                page.set_contents(Pdf.new_object(doc, data=b"96 0 0 16 0 0 cm " + content))
            processing = engine_settings._Processing(supersampling=3)
            with contextlib.closing(objects._Engine(doc, 144, 128, processing, 1)) as engine:
                for index, (_, _, pair) in enumerate(cases):
                    engine.page(index)
                    image = doc[index].get_images()[0]
                    self.assertEqual(image[2:5], (8, 1, 1))
                    self.assertEqual(pymupdf.Pixmap(doc, image[0]).samples, pair * 4)
            with self.assertRaisesRegex(ValueError, "Missing image color space"):
                objects._render_image(doc, scan, 96, 16, 72, False)

    def test_indexed_stream_in_a_nested_form_overrides_page_palette(self) -> None:
        with pymupdf.open() as doc:
            lookup = Pdf.new_object(doc, data=b"\x00\x00\x00\xff\xff\xff")
            space = Pdf.new_object(doc, f"[/Indexed /DeviceRGB 1 {lookup} 0 R]")
            scan = Pdf.new_object(doc, "<< /Subtype /Image /ColorSpace /Theme /Width 8 /Height 1 "
                                  "/BitsPerComponent 1 >>", b"\x55")
            form = Pdf.new_object(doc, f"<< /Subtype /Form /BBox [0 0 1 1] /Resources << "
                                  f"/XObject << /Scan {scan} 0 R >> /ColorSpace << /Theme {space} 0 R >> >> >>",
                                  b"/Scan Do")
            page = doc.new_page(width=96, height=16)
            doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Tile {form} 0 R >> "
                             "/ColorSpace << /Theme [/Indexed /DeviceGray 1 <ff00>] >> >>")
            page.set_contents(Pdf.new_object(doc, data=b"96 0 0 16 0 0 cm /Tile Do"))
            with contextlib.closing(objects._Engine(doc, 144, 128, engine_settings._Processing(), 1)) as engine:
                engine.page(0)
            image = doc[0].get_images()[0]
            self.assertEqual(image[2:5], (8, 1, 1))
            self.assertEqual(pymupdf.Pixmap(doc, image[0]).samples, b"\x00\xff" * 4)

    def _check_embedded_color(self, doc: pymupdf.Document, scan: int, expected: bytes) -> None:
        page = doc.new_page(width=96, height=16)
        doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Scan {scan} 0 R >> >>")
        page.set_contents(Pdf.new_object(doc, data=b"96 0 0 16 0 0 cm /Scan Do"))
        with contextlib.closing(objects._Engine(doc, 72, 128, engine_settings._Processing(), 1)) as engine:
            engine.page(0)
        target = doc[0].get_images()[0][0]
        self.assertEqual(doc.xref_get_key(target, "BitsPerComponent")[1], "1")
        self.assertEqual(pymupdf.Pixmap(doc, target).samples, expected)

    @unittest.skipUnless(features.check("littlecms2"), "ICC fixture requires LittleCMS")
    def test_icc_profile_and_four_bit_components(self) -> None:
        from PIL import ImageCms

        with pymupdf.open() as doc:
            data = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
            profile = Pdf.new_object(doc, "<< /N 3 /Alternate /DeviceRGB >>", data)
            scan = Pdf.new_object(doc, f"<< /Subtype /Image /ColorSpace [/ICCBased {profile} 0 R] "
                                  "/Width 2 /Height 1 /BitsPerComponent 4 >>", b"\x00\x0f\xff")
            self._check_embedded_color(doc, scan, b"\x00\xff")

    @unittest.skipUnless(features.check("jpg_2000"), "JPX fixture requires OpenJPEG")
    def test_jpeg2000_uses_embedded_depth_and_color_space(self) -> None:
        samples = b"\x00\xff" * 64
        with (pymupdf.open() as doc, io.BytesIO() as stream,
              Image.frombytes("L", (16, 8), samples) as image):
            image.save(stream, format="JPEG2000", irreversible=False)
            scan = Pdf.new_object(doc, "<< /Subtype /Image /Width 16 /Height 8 >>")
            doc.update_stream(scan, stream.getvalue(), compress=False)
            doc.xref_set_key(scan, "Filter", "/JPXDecode")
            self._check_embedded_color(doc, scan, samples)

    def test_same_resource_at_different_scales_keeps_both_placements(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=120, height=100)
            page.insert_image(page.rect, stream=image_bytes())
            name = page.get_images()[0][7]
            page.set_contents(Pdf.new_object(document, data=(
                f"q 36 0 0 27 4 4 cm /{name} Do Q q 16 0 0 12 72 60 cm /{name} Do Q").encode()))
            page.insert_text((8, 55), "Hidden OCR", render_mode=3)
            Pdf.save_new(document, self.source)
        self.convert()
        with Pdf.open_document(self.target, interactive=False) as (out, _):
            images = out[0].get_image_info()
            self.assertEqual([(im["width"], im["height"]) for im in images], [(72, 54), (32, 24)])
            self.assertEqual([im["bbox"] for im in images], [(4, 69, 40, 96), (72, 28, 88, 40)])
            self.assertIn("Hidden OCR", out[0].get_text())

    def test_deskewed_ocr_survives_full_and_single_page_export(self) -> None:
        binary = entry.load_app("binarizer.worker")
        model = entry.load_app("ocr.model")
        ocr_worker = entry.load_app("ocr.worker")

        # Fixed recognition anchors, real deskew estimation, text layer and PDF workers.
        tokens = tuple(model.Token("Searchable 扫描文字", ((.2, y), (.8, y-.018), (.8, y+.022), (.2, y+.04)), 1.)
                       for y in np.linspace(.2, .72, 8))
        result = model.Result("\n".join(t.text for t in tokens), tokens, (1,) * len(tokens))
        with pymupdf.open() as doc, Image.new("L", (653, 653), 246) as scan, io.BytesIO() as data:
            draw = ImageDraw.Draw(scan)
            for token in tokens:
                draw.polygon([(round(x*scan.width), round(y*scan.height)) for x, y in token.quad], fill=40)
            scan.save(data, format="PNG")
            for angle in (0, 90, 180, 270):
                page = doc.new_page(width=455, height=473)
                page.set_cropbox(pymupdf.Rect(20, 30, 420, 430))
                page.insert_image(page.rect, stream=data.getvalue(), rotate=angle)
                page.set_rotation(angle)
            Pdf.save_new(doc, self.source)

        def check_page(old: pymupdf.Page, new: pymupdf.Page) -> None:
            assert old.parent is not None and new.parent is not None
            self.assertEqual((old.rotation, old.cropbox, old.mediabox), (new.rotation, new.cropbox, new.mediabox))
            self.assertEqual([old.parent.xref_stream(x) for x in old.get_contents()],
                             [new.parent.xref_stream(x) for x in new.get_contents()])
            self.assertEqual(old.get_texttrace(), new.get_texttrace())
            self.assertEqual(old.get_text(), new.get_text())
            hits = old.search_for("扫描", quads=True)
            self.assertTrue(hits)
            self.assertEqual(hits, new.search_for("扫描", quads=True))
            before, after = old.get_image_info()[0], new.get_image_info()[0]
            self.assertEqual(before["transform"], after["transform"])
            self.assertEqual(after["bpc"], 1)
            self.assertFalse(new.get_xobjects())
            masks = [np.frombuffer(p.get_pixmap(colorspace=pymupdf.csGRAY).samples, np.uint8) < 128
                     for p in (old, new)]
            self.assertLess(np.count_nonzero(masks[0] ^ masks[1]), .05 * np.count_nonzero(masks[0]))

        for method in ("matrix", "raster"):
            settings = model.Settings(deskew=True, deskew_method=method)
            with self.subTest(method=method), contextlib.closing(ocr_worker.Worker()) as worker:
                stem = method
                ocr, full, single = [self.folder / f"{stem}-{name}.pdf" for name in ("ocr", "all", "one")]
                with patch.object(ocr_worker, "Recognizer") as backend:
                    backend.return_value.recognize.return_value = result
                    reply = worker.run({"path": str(self.source), "operation": "export", "action": "ocr",
                                        "output": str(ocr), "settings": settings.to_data()})
                self.assertEqual(reply["corrected"], 4)
                self.assertEqual(reply["object_fallbacks"], 0)
                project = entry.load_app("binarizer.project").Project.create(ocr, 4)
                binary.export_project(project, full)
                binary.export_project(replace(project, current_page=1), single, one_page=True)
                with (Pdf.open_document(ocr, interactive=False) as (original, _),
                      Pdf.open_document(full, interactive=False) as (converted, _),
                      Pdf.open_document(single, interactive=False) as (one, _)):
                    self.assertEqual((len(converted), len(one)), (4, 1))
                    for index in range(len(original)):
                        check_page(original[index], converted[index])
                    check_page(original[1], one[0])

    def test_single_full_page_scan_matches_previous_render_then_threshold(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=160, height=120)
            page.insert_image(page.rect, stream=image_bytes())
            document.save(self.source)
        with contextlib.redirect_stdout(io.StringIO()):
            workflow._binarize_pdf(self.source, self.target, 144, 180, 2, "", processing=
                engine_settings._Processing(dpi_policy=engine_settings._DpiPolicy.TARGET))
        with pymupdf.open(self.source) as before, pymupdf.open(self.target) as after:
            pix = before[0].get_pixmap(dpi=144, colorspace=pymupdf.csGRAY, alpha=False)
            expected = bytes(0 if value < 180 else 255 for value in pix.samples)
            image = pymupdf.Pixmap(after, after[0].get_images()[0][0])
            self.assertEqual(image.samples, expected)

    @unittest.skipUnless(features.check("libtiff"), "Legacy fax fixture requires libtiff")
    def test_noisy_scan_prefers_flate_but_compressor_keeps_source_fax(self) -> None:
        compressor = entry.load_app("compressor.worker")

        # A dithered scan favors packed Flate over fax coding. The last byte
        # contains unused bits on every row, which must never shift the next row.
        gray = np.random.default_rng(4).choice(np.array([30, 240], np.uint8), (641, 853))
        with pymupdf.open() as doc:
            page = doc.new_page(width=500, height=400)
            pix = pymupdf.Pixmap(pymupdf.csGRAY, 853, 641, gray.tobytes(), False)
            page.insert_image(page.rect, pixmap=pix)
            page.insert_text((30, 60), "Hidden text", render_mode=3)
            page.set_rotation(90)
            Pdf.save_new(doc, self.source)
        self.convert()
        legacy = self.folder / "legacy.pdf"
        with Pdf.open_document(self.target, interactive=False) as (doc, _), io.BytesIO() as stream:
            xref = doc[0].get_images()[0][0]
            self.assertEqual(doc.xref_get_key(xref, "Filter")[1], "/FlateDecode")
            with Image.fromarray(gray).convert("1", dither=Image.Dither.NONE) as image:
                image.save(stream, format="PDF")
            with pymupdf.open(stream=stream.getvalue(), filetype="pdf") as fax:
                doc.xref_copy(Pdf.graft_object(doc, fax, fax[0].get_images()[0][0]), xref)
            Pdf.save_new(doc, legacy)
        self.assertLess(self.target.stat().st_size, legacy.stat().st_size)
        output = self.folder / "compressed.pdf"
        result = compressor.run({"operation": "export", "path": str(legacy), "output": str(output),
                                 "dpi": 72, "quality": 1, "deduplicate": True}, lambda _: None)
        self.assertEqual(result["kind"], "exported")
        self.assertEqual(result["rewritten"], 1)
        self.assertLess(output.stat().st_size, legacy.stat().st_size)
        with (Pdf.open_document(legacy, interactive=False) as (before, _),
              Pdf.open_document(output, interactive=False) as (after, _)):
            a, b = before[0], after[0]
            old, new = a.get_images()[0], b.get_images()[0]
            self.assertIn("CCITTFaxDecode", before.xref_get_key(old[0], "Filter")[1])
            self.assertEqual(after.xref_get_key(new[0], "Filter"), before.xref_get_key(old[0], "Filter"))
            self.assertEqual(new[2:5], (500, 376, 1))
            image = Image.frombytes("L", (853, 641), pymupdf.Pixmap(before, old[0]).samples)
            expected = image.resize((500, 376), Image.Resampling.LANCZOS).convert("1", dither=Image.Dither.NONE)
            self.assertEqual(pymupdf.Pixmap(after, new[0]).samples, expected.convert("L").tobytes())
            self.assertEqual(a.read_contents(), b.read_contents())
            self.assertEqual(a.get_texttrace(), b.get_texttrace())

    @unittest.skipUnless(raster.jbig2.executable(), "Requires the optional jbig2enc program")
    def test_lossless_jbig2_export_checks_odd_width_and_rejects_mismatch(self) -> None:
        config = engine_settings._Processing(try_jbig2=True)
        with Image.new("L", (853, 641), 255) as scan:
            rng = np.random.default_rng(42)
            draw = ImageDraw.Draw(scan)
            for y in range(10, 615, 23):
                text = "".join(rng.choice(list("chapter 1234567890. page code "), size=100))
                draw.text((12, y), text, fill=0, font_size=16)
            pixmap = pymupdf.Pixmap(pymupdf.csGRAY, *scan.size, scan.tobytes(), False)
            with raster._threshold_image(scan, 180, config) as binary:
                expected = binary.convert("L").tobytes()
                original = raster.encode_bitonal(binary)
                candidate = raster.jbig2.encode(binary, original)
                self.assertIsNotNone(candidate)
                self.assertLess(candidate.stream.size, original.size)
        for valid in (True, False):
            encoded = candidate if valid else replace(candidate, digest=b"mismatch")
            with (self.subTest(valid=valid), pymupdf.open() as doc,
                  patch.object(raster.jbig2, "encode", return_value=encoded)):
                page = doc.new_page(width=853, height=641)
                page.insert_image(page.rect, pixmap=pixmap)
                with contextlib.closing(objects._Engine(doc, 72, 180, config, 1)) as engine:
                    engine.page(0)
                with pymupdf.open(stream=doc.tobytes(garbage=3), filetype="pdf") as result:
                    image = result[0].get_images()[0]
                    self.assertEqual(image[2:5], (853, 641, 1))
                    self.assertEqual(result.xref_get_key(image[0], "Filter")[1] == "/JBIG2Decode", valid)
                    self.assertEqual(pymupdf.Pixmap(result, image[0]).samples, expected)

    def test_bounded_workers_release_buffers_on_cancellation(self) -> None:
        self.make_mixed()
        with pymupdf.open(self.source) as document:
            document[1].insert_image((175, 100, 230, 155), stream=image_bytes())
            unique = self.folder / "multiple.pdf"
            document.save(unique)
        self.source = unique
        images: list[Image.Image] = []
        original = objects._render_image

        def fail_after_first(document: pymupdf.Document, xref: int, width: float, height: float,
                             dpi: int | tuple[float, float], color: bool,
                             resources: int) -> tuple[Image.Image, Image.Image | None]:
            self.assertIs(threading.current_thread(), threading.main_thread())
            if images:
                raise KeyboardInterrupt()
            result = original(document, xref, width, height, dpi, color, resources)
            images.append(result[0])
            return result

        with patch.object(objects, "_render_image", side_effect=fail_after_first), self.assertRaises(KeyboardInterrupt):
            self.convert()
        self.assertFalse(self.target.exists())
        for image in images:
            with self.assertRaises(ValueError):
                image.getpixel((0, 0))
        self.assertFalse(any(thread.name.startswith("pdf-encode") for thread in threading.enumerate()))

    def test_gradient_and_pattern_are_binary_without_flattening_page_text(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=100, height=100)
            page.insert_font(fontname="helv")
            function = Pdf.new_object(document,
                "<< /FunctionType 2 /Domain [0 1] /C0 [1 0 0] /C1 [0.5 0.5 0.5] /N 1 >>")
            shading = Pdf.new_object(document, f"<< /ShadingType 2 /ColorSpace /DeviceRGB "
                f"/Coords [0 0 100 0] /Function {function} 0 R /Extend [true true] >>")
            pattern = Pdf.new_object(document,
                "<< /Type /Pattern /PatternType 1 /PaintType 1 /TilingType 1 /BBox [0 0 10 10] "
                "/XStep 10 /YStep 10 /Resources <<>> >>", b"1 0 0 rg 0 0 5 10 re f 1 g 5 0 5 10 re f")
            resource = int(document.xref_get_key(page.xref, "Resources")[1].split()[0])
            document.xref_set_key(resource, "Shading", f"<< /S {shading} 0 R >>")
            document.xref_set_key(resource, "Pattern", f"<< /P {pattern} 0 R >>")
            page.set_contents(Pdf.new_object(document, data=(
                b"q 0 50 100 50 re W n /S sh Q "
                b"/Pattern cs /P scn 0 0 100 40 re f "
                b"0 0 1 rg BT /helv 10 Tf 10 45 Td (Native) Tj ET")))
            document.save(self.source)
        self.convert(vectors=True)
        with pymupdf.open(self.target) as document:
            self.assertIn("Native", document[0].get_text())
            pix = document[0].get_pixmap()
            self.assertEqual(pix.pixel(20, 20), (0, 0, 0))
            self.assertEqual(pix.pixel(2, 80), (0, 0, 0))
            self.assertEqual(pix.pixel(7, 80), (255, 255, 255))
            self.assertEqual(pix.pixel(90, 55), (255, 255, 255))

    def test_bitonal_split_spread_reuses_pixels_across_different_deskew_transforms(self) -> None:
        # Two cropped pages display opposite halves of a scan. Their deskew
        # matrices give very slightly different axis lengths at PDF precision.
        with pymupdf.open() as doc:
            scan = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /Width 400 /Height 600 "
                                  "/ColorSpace /DeviceGray /BitsPerComponent 1 >>",
                                  (b"\x55" * 50 + b"\x00" * 50 + b"\xff" * 100) * 150)
            for i, transform in enumerate(("1 0 0 1", "0.999928355 0.011970890 -0.011970890 0.999928355",
                                           "0.5 0 0 0.5", "1.1 0 0 1.1")):
                page = doc.new_page(width=200, height=300)
                doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Scan {scan} 0 R >> >>")
                page.set_contents(Pdf.new_object(doc, data=(
                    f"q {transform} 0 0 cm 200 0 0 300 0 0 cm /Scan Do Q").encode()))
                page.set_cropbox(pymupdf.Rect(0, 150 * (i % 2), 200, 150 * (i % 2 + 1)))
                page.set_rotation(270)
            Pdf.save_new(doc, self.source)

        for dpi, expected, distinct in ((300, [(400, 600)] * 4, 1),
                                        (72, [(200, 300), (200, 300), (100, 150), (220, 330)], 3)):
            config = engine_settings._Processing(bitonal_only=True, smart_crop=True)
            output = self.folder / f"spread-{dpi}.pdf"
            with (self.subTest(dpi=dpi), contextlib.redirect_stdout(io.StringIO()),
                  patch.object(raster, "_encode_page", wraps=raster._encode_page) as encode):
                workflow._binarize_pdf(self.source, output, dpi, 180, 2, "", processing=config)
                self.assertEqual(encode.call_count, distinct)
                with (Pdf.open_document(self.source, interactive=False) as (before, _),
                      Pdf.open_document(output, interactive=False) as (after, _)):
                    images = [page.get_images()[0] for page in after]
                    self.assertEqual([item[2:4] for item in images], expected)
                    self.assertEqual(images[0][0], images[1][0])
                    self.assertEqual(len({item[0] for item in images}), distinct)
                    for a, b in zip(before, after, strict=True):
                        self.assertEqual((a.cropbox, a.rotation), (b.cropbox, b.rotation))
                        self.assertEqual(a.read_contents(), b.read_contents())
                        if dpi == 300:
                            self.assertEqual(a.get_pixmap().digest, b.get_pixmap().digest)

        with Pdf.open_document(self.source, interactive=False) as (source, _):
            config = engine_settings._Processing(smart_crop=True)
            with contextlib.closing(objects._Engine(source, 300, 180, config, 1)) as engine:
                for index in range(len(source)):
                    engine.page(index)
                self.assertEqual(engine.cropped, 0)
                self.assertEqual(len({page.get_images()[0][0] for page in source}), 1)

    def test_smart_crop_keeps_rotated_page_pixels_text_and_offset(self) -> None:
        data = np.random.default_rng(2).integers(0, 256, 8000, dtype=np.uint8).tobytes()
        config = engine_settings._Processing(bitonal_only=True, smart_crop=True)
        for rotation in (0, 90, 180, 270):
            with self.subTest(rotation=rotation), pymupdf.open() as doc:
                scan = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /Width 320 /Height 200 "
                                      "/ColorSpace /DeviceGray /BitsPerComponent 1 >>", data)
                page = doc.new_page(width=320, height=200)
                doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Scan {scan} 0 R >> >>")
                page.set_contents(Pdf.new_object(doc, data=b"q 320 0 0 200 0 0 cm /Scan Do Q"))
                page.insert_text((50, 65), "OCR words", render_mode=3)
                page.set_cropbox(pymupdf.Rect(40, 30, 240, 150))
                page.set_rotation(rotation)
                digest = page.get_pixmap().digest
                words = page.get_text("words")
                self.assertTrue(words)
                before = doc.tobytes(garbage=3, deflate=True)
                with contextlib.closing(objects._Engine(doc, 72, 180, config, 1)) as engine:
                    engine.page(0)
                    self.assertEqual(engine.cropped, 1)
                after = doc.tobytes(garbage=3, deflate=True)
                self.assertLess(len(after), len(before))
                with pymupdf.open(stream=after, filetype="pdf") as output:
                    result = output[0]
                    w, h = result.get_images()[0][2:4]
                    self.assertAlmostEqual(w, 204, delta=2)
                    self.assertAlmostEqual(h, 124, delta=2)
                    self.assertEqual(result.get_pixmap().digest, digest)
                    self.assertEqual(result.get_text("words"), words)
                    self.assertEqual(result.cropbox, page.cropbox)
                    self.assertEqual(result.rotation, rotation)

    def test_smart_crop_respects_form_bbox_clip_and_protected_colors(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page(width=320, height=200)
            pixels = np.empty((200, 320, 3), np.uint8)
            pixels[:, :160] = (210, 60, 20)
            pixels[:, 160:] = (15, 70, 210)
            pix = pymupdf.Pixmap(pymupdf.csRGB, 320, 200, pixels.tobytes(), False)
            scan = page.insert_image(page.rect, pixmap=pix)
            form = Pdf.new_object(doc, f"<< /Type /XObject /Subtype /Form /BBox [40 0 240 200] "
                                  f"/Resources << /XObject << /I {scan} 0 R >> >> >>",
                                  b"320 0 0 200 0 0 cm /I Do")
            doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /F {form} 0 R >> >>")
            page.set_contents(Pdf.new_object(doc, data=b"q 0 50 320 120 re W n /F Do Q"))
            expected = page.get_pixmap().digest
            regions = raster.regions
            config = engine_settings._Processing(smart_crop=True, regions=regions._Settings(enabled=True))
            box = regions._Region((0, 0, 1, 1), mode=regions._Mode.KEEP, codec=regions._Codec.FLATE)
            with contextlib.closing(objects._Engine(doc, 72, 180, config, 1)) as engine:
                engine.page(0, (box,))
                self.assertEqual(engine.cropped, 1)
            images = doc[0].get_images()
            self.assertTrue(any(im[5] == "DeviceRGB" for im in images))
            self.assertTrue(all(im[2] <= 206 and im[3] <= 126 for im in images))
            self.assertEqual(doc[0].get_pixmap().digest, expected)

    def test_unfiltered_noise_uses_selected_codec_instead_of_save_time_fax(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page(width=320, height=200)
            data = np.random.default_rng(2).integers(0, 256, 8000, dtype=np.uint8).tobytes()
            scan = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /Width 320 /Height 200 "
                                  "/ColorSpace /DeviceGray /BitsPerComponent 1 >>")
            doc.update_stream(scan, data, compress=False)
            doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Scan {scan} 0 R >> >>")
            page.set_contents(Pdf.new_object(doc, data=b"q 320 0 0 200 0 0 cm /Scan Do Q"))
            config = engine_settings._Processing(bitonal_only=True)
            with contextlib.closing(objects._Engine(doc, 72, 180, config, 1)) as engine:
                engine.page(0)
            Pdf.save_new(doc, self.target)
        with Pdf.open_document(self.target, interactive=False) as (result, _):
            ref = result[0].get_images()[0][0]
            self.assertEqual(result.xref_get_key(ref, "Filter")[1], "/FlateDecode")
            self.assertEqual(result.xref_stream(ref), data)
            self.assertLess(len(result.xref_stream_raw(ref)), len(data) + 100)

    def test_smart_crop_retains_smaller_original_bitonal_stream(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page(width=160, height=200)
            scan = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /Width 320 /Height 200 "
                                  "/ColorSpace /DeviceGray /BitsPerComponent 1 >>", b"\xff" * 8000)
            doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Scan {scan} 0 R >> >>")
            page.set_contents(Pdf.new_object(doc, data=b"q 320 0 0 200 0 0 cm /Scan Do Q"))
            config = engine_settings._Processing(smart_crop=True, bitonal_only=True)
            with contextlib.closing(objects._Engine(doc, 72, 180, config, 1)) as engine:
                engine.page(0)
                self.assertEqual(engine.cropped, 0)
            self.assertEqual(doc[0].get_images()[0][2:4], (320, 200))

    def test_smart_crop_skips_repeated_draws_masks_and_complex_paths(self) -> None:
        for content, alpha in ((b"/I Do /I Do", False), (b"/I Do", True),
                               (b"0 0 m 1 0 l 0 1 l h W* n /I Do", False)):
            with self.subTest(content=content), pymupdf.open() as doc:
                page = doc.new_page(width=40, height=60)
                scan = page.insert_image(page.rect, stream=image_bytes(alpha=alpha))
                doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /I {scan} 0 R >> >>")
                page.set_contents(Pdf.new_object(doc, data=b"q 80 0 0 60 0 0 cm " + content + b" Q"))
                config = engine_settings._Processing(smart_crop=True)
                with contextlib.closing(objects._Engine(doc, 72, 180, config, 1)) as engine:
                    engine.page(0)
                    self.assertEqual(engine.cropped, 0)
                self.assertEqual(doc[0].get_images()[0][2:4], (80, 60))

    def test_shared_processed_image_reuses_one_encoded_resource(self) -> None:
        self.make_mixed()
        with patch.object(objects, "_render_image", wraps=objects._render_image) as render:
            self.convert()
        self.assertEqual(render.call_count, 1)
        with pymupdf.open(self.target) as document:
            self.assertEqual(document[0].get_images()[0][0], document[1].get_images()[0][0])

    def test_pattern_images_are_processed_even_with_vector_colors_disabled(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=80, height=60)
            image = page.insert_image(page.rect, stream=image_bytes())
            pattern = Pdf.new_object(document,
                f"<< /Type /Pattern /PatternType 1 /PaintType 1 /TilingType 1 /BBox [0 0 80 60] "
                f"/XStep 80 /YStep 60 /Resources << /XObject << /I {image} 0 R >> >> >>",
                b"q 80 0 0 60 0 0 cm /I Do Q")
            document.xref_set_key(page.xref, "Resources", f"<< /Pattern << /P {pattern} 0 R >> >>")
            page.set_contents(Pdf.new_object(document, data=b"/Pattern cs /P scn 0 0 80 60 re f"))
            document.save(self.source)
        self.convert(vectors=False)
        with pymupdf.open(self.target) as document:
            self.assertEqual(document[0].get_pixmap().pixel(30, 35), (0, 0, 0))

    def test_escaped_image_resource_names_and_skipped_copy(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=80, height=60)
            image = page.insert_image(page.rect, stream=image_bytes())
            document.new_page(width=80, height=60)
            resource = Pdf.new_object(document, f"<< /XObject << /Image#2FName {image} 0 R >> >>")
            stream = Pdf.new_object(document, data=b"q 80 0 0 60 0 0 cm /Image#2FName Do Q")
            for page in document:
                document.xref_set_key(page.xref, "Resources", f"{resource} 0 R")
                page.set_contents(stream)
            document.save(self.source)
        self.convert(skip="2")
        with pymupdf.open(self.source) as before, pymupdf.open(self.target) as after:
            self.assertEqual(before[1].get_pixmap().samples, after[1].get_pixmap().samples)
            self.assertEqual(after[0].get_images()[0][4], 1)

    def test_translucent_crop_composes_once_over_colored_background(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page(width=80, height=60)
            page.draw_rect(page.rect, fill=(0, 0, 1), color=None)
            page.insert_image(page.rect, stream=image_bytes())
            resource = int(document.xref_get_key(page.xref, "Resources")[1].split()[0])
            document.xref_set_key(resource, "ExtGState", "<< /Half << /ca 0.5 >> >>")
            stream = page.get_contents()[-1]
            document.update_stream(stream, b"q /Half gs " + document.xref_stream(stream) + b" Q")
            before = page.get_pixmap().samples
            settings = engine_settings._Processing(regions=engine_settings.regions._Settings(enabled=True))
            with contextlib.closing(objects._Engine(document, 72, 180, settings, 1)) as engine:
                engine.page(0, (engine_settings.regions._Region((0, 0, 1, 1), codec=engine_settings.regions._Codec.FLATE),))
            after = document.reload_page(page).get_pixmap().samples
            self.assertLessEqual(np.abs(np.frombuffer(before, dtype=np.uint8).astype(int) -
                                       np.frombuffer(after, dtype=np.uint8).astype(int)).max(), 1)

    def test_entry_discovery(self) -> None:
        shutil.copy2(ROOT / "launcher-config.yaml", self.folder / "launcher-config.yaml")
        with patch.object(launcher.ConfigStore, "directory", return_value=self.folder / "user-config"):
            config = launcher._load_launcher_config(str(self.folder))
        with patch.object(utility.Environment, "find_bash", return_value=None), patch.object(
                utility.Environment, "find_pwsh", return_value=None):
            discovered = launcher.find_scripts(str(ROOT / "tools"), config)
        paths = [path.replace("\\", "/") for path in discovered]
        self.assertIn("document-processing/pdf-binarizer.py", paths)
        self.assertNotIn("document-processing/pdf-binarize-old.py", paths)
        self.assertIn("document-processing/pdf-bookmark-editor.py", paths)
        self.assertIn("document-processing/pdf-font-replacer.py", paths)
        self.assertIn("document-processing/pdf-page-splitter.py", paths)
        self.assertNotIn("document-processing/pdf-page-tag.py", paths)
        self.assertFalse(any(path.startswith("document-processing/pdf-tools/") for path in paths))


if __name__ == "__main__":
    unittest.main()
