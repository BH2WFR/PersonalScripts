"""Generated PDF checks for additive OCR, geometry, isolation and cancellation."""

from contextlib import closing
from io import BytesIO
import importlib.util
import math
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, JpegImagePlugin, features
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("pdf_ocr_entry", ROOT / "tools/document-processing/pdf-ocr.py")
assert spec is not None and spec.loader is not None
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)
entry.load_app("ocr.model")
from personal_pdf_tools.ocr.model import Result, Settings, Token, adjusted_result
from personal_pdf_tools.ocr.preprocessing import preprocess
from personal_pdf_tools.ocr.tiling import tiles, recognize_tiled
from personal_pdf_tools.ocr.engine import TextLayer, recognition_image, token_points
from personal_pdf_tools.ocr.worker import Worker
from personal_pdf_tools.common.task_control import Cancelled
from utils import Pdf


RESULT = Result("测试 English 日本語 한국어", (
    Token("测试 English 日本語 한국어", ((.1, .2), (.8, .2), (.8, .3), (.1, .3)), .9),))


CAPTIONS = (
    ("子丑之", "时，木气盘", "曲未伸，子", "属水，丑属", "土，因此树", "生在水边，", "称桑柘木。"),
    ("寅卯均属", "木，而庚辛则", "属金，象征秋", "季肃杀之气，", "木受霜雪仍挺", "拔，因此称松", "柏木。"),
)


def caption_result() -> Result:
    """Reproduce two narrow image captions with indents and a short last line."""
    tokens: list[Token] = []
    for index, pair in enumerate(zip(*CAPTIONS)):
        # Slight vertical jitter can put the right line first in detection order.
        for column in (1, 0) if index % 2 == 0 else (0, 1):
            text = pair[column]
            x = (284 + 266 * column + (30 if index == 0 else 0)) / 665
            y = (264 + 19 * index + (column if index % 2 else -column)) / 463
            end, bottom = x + 15 * len(text) / 665, y + 18 / 463
            tokens.append(Token(text, ((x, y), (end, y), (end, bottom), (x, bottom)), 1.))
    return Result("\n".join(t.text for t in tokens), tuple(tokens), (1,) * len(tokens))


class OcrEngineTests(unittest.TestCase):
    """Use deterministic anchors rather than relying on model accuracy in unit tests."""

    def test_normalize_rotation_preserves_render_text_and_targets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, closing(Worker()) as worker:
            folder = Path(temporary)
            source, output = (folder / f"{stem}.pdf" for stem in ("source", "output"))
            with pymupdf.open() as doc:
                scan = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 12, 8), False)
                scan.clear_with(235)
                scan.set_rect(pymupdf.IRect(2, 3, 6, 7), (200, 30, 20))
                for rotation in (90, 180, 270, 90):
                    page = doc.new_page(width=420, height=290)
                    page.set_cropbox(pymupdf.Rect(23, 37, 337, 268))
                    page.insert_image(pymupdf.Rect(31, 52, 168, 127), pixmap=scan)
                    page.insert_text((38, 61), "Selectable OCR", render_mode=3)
                    page.add_text_annot((80, 150), "Keep upright")
                    page.add_highlight_annot(pymupdf.Rect(20, 24, 62, 42))
                    page.set_rotation(rotation)
                # Exercise an inherited rotation and a destination from an ignored page.
                first = doc[0]
                parent = int(doc.xref_get_key(first.xref, "Parent")[1].split()[0])
                doc.xref_set_key(parent, "Rotate", "90")
                doc.xref_set_key(first.xref, "Rotate", "null")
                doc.set_toc([[1, "Target", 1]])
                ref = doc.get_outline_xrefs()[0]
                doc.xref_set_key(ref, "A", f"<< /S /GoTo /D [{first.xref} 0 R /XYZ 150 210 1] >>")
                last = doc[3]
                last.insert_link({"kind": pymupdf.LINK_GOTO, "page": 0, "from": pymupdf.Rect(25, 40, 55, 70),
                                  "to": pymupdf.Point(50, 60)})
                Pdf.save_new(doc, source)
            request = {"operation": "export", "action": "normalize", "existing_layer": "keep",
                       "path": str(source), "output": str(output), "ignored": "4"}
            with patch("personal_pdf_tools.ocr.worker.Recognizer") as backend:
                self.assertEqual(worker.run(request)["normalized"], 3)
                backend.assert_not_called()
            with Pdf.open_document(source, interactive=False) as (before, _), Pdf.open_document(
                    output, interactive=False) as (after, _):
                self.assertEqual([p.rotation for p in after], [0, 0, 0, 90])
                for old, new in zip(before, after):
                    self.assertEqual(old.rect, new.rect)
                    self.assertEqual(old.get_pixmap(annots=False).digest, new.get_pixmap(annots=False).digest)
                    original_pixels = np.frombuffer(old.get_pixmap().samples, dtype=np.uint8)
                    rotated_pixels = np.frombuffer(new.get_pixmap().samples, dtype=np.uint8)
                    # Annotation appearance wrappers can round a few antialiased edge samples.
                    self.assertLessEqual(np.count_nonzero(original_pixels != rotated_pixels), 12)
                    self.assertEqual(old.get_text(), new.get_text())
                    self.assertEqual(before.xref_stream_raw(old.get_images()[0][0]),
                                     after.xref_stream_raw(new.get_images()[0][0]))
                self.assertEqual(before.get_toc(False)[0][3]["to"], after.get_toc(False)[0][3]["to"])
                self.assertEqual(before[3].get_links()[0]["to"], after[3].get_links()[0]["to"])
            self.assertEqual(worker.run({**request, "path": str(output), "output": str(folder / "unused.pdf")})["kind"],
                             "unchanged")

    def test_contents_column_deskews_on_ocr_and_existing_layer_save(self) -> None:
        from personal_pdf_tools.ocr.deskew import correction
        # Each four-character entry is too short for the prose estimator.
        tokens = tuple(Token("目录条目", ((.2, y), (.34, y-.004), (.34, y+.026), (.2, y+.03)), 1.)
                       for y in np.linspace(.2, .72, 12))
        result = Result("\n".join(t.text for t in tokens), tokens, (1,) * len(tokens))
        with tempfile.TemporaryDirectory() as temporary, closing(Worker()) as worker:
            folder = Path(temporary)
            source = folder / "scan.pdf"
            with pymupdf.open() as doc:
                for _ in range(2):
                    page = doc.new_page(width=400, height=400)
                    page.draw_line((40, 40), (340, 31), color=(0, 0, 0))
                Pdf.save_new(doc, source)
                # Two columns of short chart labels still supply only eleven distinct rows.
                labels = tuple(Token("节点标签", tuple((x + dx, y) for x, y in token.quad), 1.)
                               for token in tokens[:11] for dx in (0., .4))
                chart = Result("\n".join(t.text for t in labels), labels, (1,) * len(labels))
                self.assertEqual(correction(doc[0], chart, False, lambda: None)[2], 0)
            normal = folder / "recognized.pdf"
            req = {"path": str(source), "operation": "export", "action": "ocr", "ignored": "2"}
            with patch("personal_pdf_tools.ocr.worker.Recognizer") as backend:
                backend.return_value.recognize.return_value = result
                # Preview and manual rotation need no recognition. Automatic
                # deskew on an image-only page uses OCR without adding text.
                settings = Settings(deskew=True).to_data()
                worker.run({"operation": "preview", "path": str(source), "page": 1, "settings": settings})
                worker.run({**req, "action": "rotate", "manual_angles": {"1": 1.5},
                            "settings": settings, "output": str(folder / "manual.pdf")})
                backend.assert_not_called()
                rotated = folder / "rotated.pdf"
                reply = worker.run({**req, "action": "rotate", "settings": settings, "output": str(rotated)})
                backend.return_value.recognize.assert_called_once()
                self.assertEqual((reply["corrected"], reply["count"]), (1, 0))
                with Pdf.open_document(rotated, interactive=False) as (doc, _):
                    self.assertEqual(doc[0].get_text(), "")
                self.assertEqual(worker.run({**req, "output": str(normal)})["corrected"], 0)
                for action, origin in (("ocr", source), ("rotate", normal)):
                    with self.subTest(action=action):
                        draft = folder / f"{action}-draft.pdf"
                        saved = folder / f"{action}-saved.pdf"
                        calls = backend.return_value.recognize.call_count
                        reply = worker.run({**req, "path": str(origin), "action": action, "output": str(draft),
                            "existing_layer": "keep" if action == "rotate" else None,
                            "settings": Settings(deskew=True).to_data()})
                        self.assertEqual(set(reply["transforms"]), {"1"})
                        self.assertEqual(backend.return_value.recognize.call_count, calls + (action == "ocr"))
                        worker.run({"operation": "save", "path": str(origin), "draft": str(draft), "output": str(saved)})
                        self.assertEqual(saved.read_bytes(), draft.read_bytes())
                        with Pdf.open_document(saved, interactive=False) as (doc, _), Pdf.open_document(
                                origin, interactive=False) as (previous, _):
                            self.assertNotEqual(doc[0].get_pixmap().digest, previous[0].get_pixmap().digest)
                            self.assertEqual(doc[1].get_pixmap().digest, previous[1].get_pixmap().digest)
                            angle, _, lines = correction(doc[0], None, False, lambda: None)
                            self.assertEqual(lines, 12)
                            self.assertEqual(angle, 0)
                            self.assertEqual(doc[0].get_text().split(), result.text.split())

    def test_settings_validation(self) -> None:
        for name, value in (("paragraph_line_spacing", .5), ("body_indent", -1), ("min_column_gap", 13),
                            ("max_direction_difference", 31), ("detect_tables", 1), ("deskew_min_angle", -1),
                            ("deskew_max_angle", 31), ("deskew_min_lines", 1), ("deskew_tolerance", float("nan")),
                            ("deskew_agreement", 49), ("show_deskew_analysis", "yes"), ("manual_angles", {})):
            with self.subTest(name=name), self.assertRaises((TypeError, ValueError)):
                Settings.from_data({name: value})
        with self.assertRaises(ValueError):
            Settings(deskew_min_angle=2, deskew_max_angle=1)
        self.assertEqual(Settings.from_data(Settings().to_data()), Settings())
        self.assertEqual(Settings().angle, "limited")
        self.assertEqual(Settings.from_data({"angle": True}).angle, "full")
        self.assertEqual(Settings.from_data({"angle": False}).angle, "off")
        self.assertEqual(Settings().languages, ("chinese", "english"))
        self.assertEqual(Settings.from_data({"language": "cjk"}), Settings())
        self.assertEqual(Settings.from_data({"language": "mixed", "languages": ["english"]}).languages, ("english",))
        self.assertEqual(Settings(languages=("english", "korean")).recognition_models(), ("korean",))
        self.assertEqual(Settings(languages=("japanese", "korean")).recognition_models(), ("cjk", "korean"))
        for data in ({"dpi": True}, {"dpi": 0}, {"threshold": float("nan")}, {"score": 2},
                     {"language": "other"}, {"angle": 1}, {"threads": 4.5}, {"languages": []},
                     {"languages": "english"}, {"languages": ["unknown"]}, {"tile_overlap": 100},
                     {"margin_y": -50}, {"contrast": "other"}, {"tile_size": 0}):
            with self.assertRaises(ValueError):
                Settings.from_data(data)
        self.assertEqual(Result.from_data(RESULT.to_data()), RESULT)

    def test_orientation_restricts_flips_in_page_coordinates(self) -> None:
        from rapidocr import RapidOCR

        oriented_engine = entry.load_app("ocr.orientation").OrientedRapidOCR
        # Simulate a classifier that requests 180° for every eligible crop.
        # Tall boxes are rectified by RapidOCR with the positive vertical axis first.
        image = np.zeros((100, 100, 3), dtype=np.uint8)
        crop = np.arange(36, dtype=np.uint8).reshape(2, 6, 3)
        for mode, tall, skew, expected, classify in (
            ("limited", False, 0, 0, False), ("limited", False, -28, -28, False),
            ("limited", True, -11, 79, False), ("limited", True, -9, -99, True),
            ("limited", True, 9, -81, True), ("limited", True, 11, -79, False),
            ("off", True, 0, 90, False), ("full", False, 0, 180, True),
        ):
            with self.subTest(mode=mode, tall=tall, skew=skew):
                w, h = (12, 60) if tall else (60, 12)
                corners = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
                cos, sin = math.cos(math.radians(skew)), math.sin(math.radians(skew))
                boxes = np.array([corners @ [[cos, sin], [-sin, cos]] + 40], dtype=np.float32)
                with patch.object(RapidOCR, "__init__", return_value=None):
                    ocr = oriented_engine({}, mode)
                ocr.cfg = Mock()
                ocr.cfg.Cls.cls_thresh = .9
                classified = Mock(cls_res=[("180", .99)])
                with patch.object(RapidOCR, "crop_text_regions", return_value=[crop]), patch.object(
                    ocr, "cls_and_rotate", return_value=([crop[::-1, ::-1]], classified)
                ) as classifier:
                    result = ocr.crop_text_regions(image, boxes)
                self.assertEqual(classifier.called, classify)
                dx, dy = boxes[0, 1] - boxes[0, 0]
                error = (math.degrees(math.atan2(dy, dx)) - expected + 180) % 360 - 180
                self.assertAlmostEqual(error, 0, places=4)
                flipped = abs(expected - (skew + 90 * tall)) > 90
                np.testing.assert_array_equal(result[0], crop[::-1, ::-1] if flipped else crop)

    def test_preprocessing_preserves_geometry_input_and_disabled_behavior(self) -> None:
        image = np.zeros((100, 120, 3), dtype=np.uint8)
        image[:] = np.arange(120)[None, :, None] + 60
        original = image.copy()
        self.assertIs(preprocess(image, Settings()), image)
        for contrast in ("off", "auto", "local"):
            for denoise in ("off", "median", "bilateral"):
                result = preprocess(image, Settings(grayscale=True, contrast=contrast, denoise=denoise))
                self.assertEqual(result.shape, image.shape)
                self.assertEqual(result.dtype, np.uint8)
                self.assertTrue(np.array_equal(result[:, :, 0], result[:, :, 2]))
                self.assertTrue(np.array_equal(image, original))
        stretched = preprocess(image, Settings(grayscale=True, contrast="auto"))
        self.assertEqual((stretched.min(), stretched.max()), (0, 255))

    def test_anchor_margins_do_not_change_raw_coordinates_or_inference_key(self) -> None:
        settings = Settings(margin_x=10, margin_y=-20)
        adjusted = adjusted_result(RESULT, settings)
        self.assertEqual(settings.for_recognition(), Settings())
        self.assertEqual(RESULT.tokens[0].quad[0], (.1, .2))
        np.testing.assert_allclose(adjusted.tokens[0].quad, ((.03, .22), (.87, .22), (.87, .28), (.03, .28)))
        self.assertEqual(adjusted.text, RESULT.text)

    def test_tiled_coordinates_and_seam_deduplication(self) -> None:
        width, height = 1300, 900
        settings = Settings(tiled=True, tile_size=512, tile_overlap=20)
        windows = list(tiles(width, height, settings.tile_size, settings.tile_overlap))
        positions = [(100, 100), (460, 200), (490, 200), (850, 250), (1100, 400), (850, 700), (480, 650)]
        calls = iter(windows)

        def recognize(pixels: np.ndarray, checkpoint: object) -> Result:
            tile = next(calls)
            x0, y0, x1, y1 = tile.rect
            tokens = tuple(Token(f"word{index}", tuple(((x - x0 + dx) / (x1 - x0), (y - y0 + dy) / (y1 - y0))
                for dx, dy in ((-15, -10), (15, -10), (15, 10), (-15, 10))), .9)
                for index, (x, y) in enumerate(positions) if x0 + 15 <= x < x1 - 15 and y0 + 10 <= y < y1 - 10)
            return Result("\n".join(token.text for token in tokens), tokens, (1,) * len(tokens))

        result = recognize_tiled(np.zeros((height, width, 3), dtype=np.uint8), settings, recognize, lambda: None)
        self.assertEqual(len(result.tokens), len(positions))
        self.assertEqual({token.text for token in result.tokens}, {f"word{i}" for i in range(len(positions))})
        for token in result.tokens:
            x, y = positions[int(token.text[4:])]
            np.testing.assert_allclose(np.mean(token.quad, axis=0), (x / width, y / height))
        self.assertEqual(sum(result.line_lengths), len(result.tokens))
        self.assertIn("word1 word2", result.text)
        for index in range(len(positions)):
            self.assertEqual(result.text.count(f"word{index}"), 1)

    def test_hidden_layer_rotated_cropped_and_highlightable(self) -> None:
        layer = TextLayer([RESULT])
        self.assertLess(len(layer.buffer), 100_000)
        for rotation in (0, 90, 180, 270):
            with self.subTest(rotation=rotation), pymupdf.open() as doc:
                page = doc.new_page(width=600, height=800)
                page.set_cropbox(pymupdf.Rect(40, 50, 560, 750))
                page.set_rotation(rotation)
                before = page.get_pixmap().samples
                layer.write(page, RESULT)
                data = doc.tobytes()
                with pymupdf.open(stream=data, filetype="pdf") as reopened:
                    actual = reopened[0]
                    self.assertEqual(actual.get_pixmap().samples, before)
                    self.assertIn(RESULT.text, actual.get_text())
                    points = token_points(actual, RESULT.tokens[0])
                    bounds = pymupdf.Quad(points[0], points[1], points[3], points[2]).rect
                    text_bounds = pymupdf.Rect(actual.get_text("dict")["blocks"][0]["bbox"])
                    for a, b in zip(text_bounds, bounds):
                        self.assertAlmostEqual(a, b, delta=.3)
                    quads = actual.search_for("한국어", quads=True)
                    self.assertTrue(quads)
                    actual.add_highlight_annot(quads)
                    self.assertNotEqual(actual.get_pixmap().samples, before)

    def test_body_reading_order_columns_headings_and_paragraph_indents(self) -> None:
        layout = entry.load_app("ocr.text_layout")
        # OCR returns the two columns interleaved by y. The heading spans both.
        rows = (("Heading", .1, .05, .9, .08), ("Left one", .1, .18, .45, .03),
                ("Right one", .55, .18, .9, .03), ("Left two", .1, .22, .45, .03),
                ("Right two", .55, .22, .9, .03), ("New paragraph", .16, .27, .45, .03),
                ("Another heading", .1, .35, .9, .08))
        tokens = tuple(Token(text, ((x, y), (end, y), (end, y + h), (x, y + h)), 1.)
                       for text, x, y, end, h in rows)
        result = Result("\n".join(t.text for t in tokens), tokens, (1,) * len(tokens))

        def blocks(settings: Settings, page: Result = result) -> list[list[str]]:
            lines = layout.page_lines(page, 1000, 1000, lambda: None)
            return [[line.text for line in group] for group in layout.text_blocks(lines, settings)]

        expected = [["Heading"], ["Left one", "Left two", "New paragraph"],
                    ["Right one", "Right two"], ["Another heading"]]
        self.assertEqual(blocks(Settings()), expected)
        self.assertEqual(blocks(Settings(), replace(result, line_lengths=())), expected)
        paragraphs = blocks(Settings(text_grouping="paragraph"))
        self.assertEqual(paragraphs, [["Heading"], ["Left one", "Left two"], ["New paragraph"],
                                      ["Right one", "Right two"], ["Another heading"]])
        self.assertEqual(len(blocks(Settings(text_grouping="line"))), len(rows))
        self.assertEqual(blocks(Settings(text_grouping="paragraph", paragraph_indent=2.5)), expected)
        self.assertEqual(blocks(Settings(body_indent=1)), paragraphs)
        self.assertEqual(len(blocks(Settings(body_line_spacing=1.2))), len(rows))

        # Short table cells correspond across each row. OCR can detect the
        # right cell first or include extra text in a right-aligned cell.
        cells = (("A", .12, .41, .21), ("1", .66, .41, .72),
                 ("extra 2", .55, .458, .72), ("B", .12, .46, .23),
                 ("3", .67, .508, .72), ("C", .12, .51, .20))
        tokens = tuple(Token(t, ((x, y), (end, y), (end, y + .03), (x, y + .03)), 1.)
                       for t, x, y, end in cells)
        table = Result("\n".join(t.text for t in tokens), tokens, (1,) * len(tokens))
        self.assertEqual(blocks(Settings(), table), [["A", "1"], ["B", "extra 2"], ["C", "3"]])
        self.assertEqual(blocks(Settings(detect_tables=False), table), [["A", "B", "C"], ["1"], ["extra 2"], ["3"]])

        # A bottom-to-top axis label can sort between two cells at detection time.
        axis = Token("数量", ((.48, .46), (.48, .35), (.51, .35), (.51, .46)), 1.)
        mixed = (*tokens[:3], axis, *tokens[3:])
        result = Result("\n".join(t.text for t in mixed), mixed, (1,) * len(mixed))
        self.assertEqual(blocks(Settings(), result), [["A", "1"], ["B", "extra 2"], ["数量"], ["C", "3"]])

    def test_short_image_captions_read_down_each_column(self) -> None:
        layout = entry.load_app("ocr.text_layout")
        result = caption_result()
        for mode in ("body", "paragraph", "line"):
            settings = Settings.from_data({"text_grouping": mode})
            for scale in (.5, 1., 3.):
                with self.subTest(mode=mode, scale=scale):
                    lines = layout.page_lines(result, 665 * scale, 463 * scale, lambda: None)
                    blocks = layout.text_blocks(lines, settings)
                    expected = ([(t.text,) for t in result.tokens] if mode == "line" else list(CAPTIONS))
                    self.assertEqual([tuple(line.text for line in group) for group in blocks], expected)
        lines = layout.page_lines(result, 665, 463, lambda: None)
        rows = layout.text_blocks(lines, Settings(min_column_gap=12))
        self.assertEqual(tuple(line.text for line in rows[0]), (CAPTIONS[0][0], CAPTIONS[1][0]))

    def test_direction_tolerance_separates_tilted_lines(self) -> None:
        layout = entry.load_app("ocr.text_layout")
        a = Token("First", ((.1, .1), (.6, .1), (.6, .14), (.1, .14)), 1.)
        b = Token("Second", ((.1, .16), (.6, .21), (.6, .25), (.1, .2)), 1.)
        for tolerance, count in ((4., 2), (7., 1)):
            lines = layout.page_lines(Result("First\nSecond", (a, b), (1, 1)), 500, 500, lambda: None)
            self.assertEqual(len(layout.text_blocks(lines, Settings(max_direction_difference=tolerance))), count)

    def test_table_rows_keep_numeric_values_labels_and_close_text_together(self) -> None:
        layout = entry.load_app("ocr.text_layout")
        labels = ("Apple", "Orange", "Cherry")
        regions = ("North", "South", "West")
        values = ("1,300", "2,400", "5,700")
        for step, fields in (
            (.04, ((.60, .72, values),)),
            (.04, ((.60, .65, ("玄武", "白虎", "青龙")),)),
            (.04, ((.30, .42, regions),)),
            (.08, ((.60, .72, regions),)),
            (.04, ((.60, .72, regions), (.78, .90, values))),
        ):
            with self.subTest(fields=fields, step=step):
                columns = ((.1, .22, labels), *fields)
                tokens: list[Token] = []
                for i in range(len(labels)):
                    y = .1 + i * step
                    for a, b, column in columns:
                        tokens.append(Token(column[i], ((a, y), (b, y), (b, y + .03), (a, y + .03)), 1.))
                result = Result("\n".join(t.text for t in tokens), tuple(tokens), (1,) * len(tokens))
                lines = layout.page_lines(result, 1000, 1000, lambda: None)
                groups = layout.text_blocks(lines, Settings())
                rows = list(zip(*(column for _, _, column in columns)))
                self.assertEqual([tuple(line.text for line in group) for group in groups], rows)

    def test_vertical_label_does_not_interrupt_horizontal_body(self) -> None:
        layout = entry.load_app("ocr.text_layout")
        one = Token("第一行", ((.1, .1), (.6, .1), (.6, .14), (.1, .14)), 1.)
        two = Token("第二行", ((.1, .16), (.6, .16), (.6, .20), (.1, .20)), 1.)
        for quad in (((.45, .15), (.45, .35), (.42, .35), (.42, .15)),
                     ((.42, .35), (.42, .15), (.45, .15), (.45, .35))):
            axis = Token("平均温度", quad, 1.)
            result = Result("第一行\n平均温度\n第二行", (one, axis, two), (1, 1, 1))
            for mode in ("body", "paragraph"):
                settings = Settings.from_data({"text_grouping": mode})
                lines = layout.page_lines(result, 1000, 1000, lambda: None)
                groups = layout.text_blocks(lines, settings)
                self.assertEqual([[l.text for l in b] for b in groups], [["第一行", "第二行"], ["平均温度"]])
                with pymupdf.open() as doc:
                    page = doc.new_page(width=1000, height=1000)
                    TextLayer([result], settings).write(page, result)
                    quads = page.search_for(axis.text, quads=True)
                    self.assertEqual(len(quads), 1)
                    hit = quads[0]
                    self.assertAlmostEqual(hit.ur.y - hit.ul.y, 1000 * (quad[1][1] - quad[0][1]), delta=.1)
                    self.assertAlmostEqual(hit.rect.x0, 420, delta=.1)
                    self.assertAlmostEqual(hit.rect.x1, 450, delta=.1)

    def test_existing_text_masked_without_losing_image_text(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=200)
            page.insert_text((20, 40), "Native text", fontsize=16)
            page.draw_rect((20, 90, 100, 120), fill=(0, 0, 0), color=None)
            for rotation in (0, 90, 180, 270):
                page.set_rotation(rotation)
                image = recognition_image(page, Settings(dpi=72))
                rect = pymupdf.Rect(20, 90, 100, 120) * page.rotation_matrix
                mask = image.copy()
                mask[int(rect.y0)-1:int(rect.y1)+1, int(rect.x0)-1:int(rect.x1)+1] = 255
                self.assertTrue(np.all(mask == 255))
                self.assertLess(image.min(), 10)

    def test_worker_reuse_ignored_preservation_and_settings_invalidation(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as temporary:
            folder = Path(temporary)
            source, output = folder / "source.pdf", folder / "output.pdf"
            with pymupdf.open() as doc:
                for index in range(3):
                    page = doc.new_page(width=300, height=400)
                    page.insert_text((30, 35), f"Keep {index}")
                doc[0].insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(20, 20, 50, 50), "uri": "https://example.com"})
                doc[0].add_text_annot((150, 150), "Keep annotation")
                doc.set_toc([[1, "One", 1], [1, "Three", 3]])
                Pdf.write_page_labels(doc, ["i", "ii", "1"])
                Pdf.save_new(doc, source)
            with patch("personal_pdf_tools.ocr.worker.Recognizer") as backend, closing(Worker()) as worker:
                backend.return_value.recognize.return_value = RESULT
                request = {"path": str(source), "settings": Settings().to_data()}
                worker.run({**request, "operation": "scan", "page": 1})
                worker.run({**request, "operation": "export", "ignored": "2", "output": str(output)})
                self.assertEqual(backend.return_value.recognize.call_count, 2)
                worker.run({**request, "operation": "scan", "page": 1,
                            "settings": Settings(margin_x=10).to_data()})
                self.assertEqual(backend.return_value.recognize.call_count, 2)
                with Pdf.open_document(source, interactive=False) as (original, _), Pdf.open_document(output, interactive=False) as (result, _):
                    self.assertEqual(result.get_toc(), original.get_toc())
                    self.assertEqual(Pdf.read_page_labels(result), ["i", "ii", "1"])
                    self.assertEqual(result[0].get_links()[0]["uri"], "https://example.com")
                    self.assertEqual(next(result[0].annots()).info["content"], "Keep annotation")
                    self.assertEqual(result[1].get_text(), original[1].get_text())
                    for index in range(3):
                        self.assertEqual(result[index].get_pixmap().samples, original[index].get_pixmap().samples)
                    self.assertIn(RESULT.text, result[2].get_text())
                with self.assertRaises(FileExistsError):
                    worker.run({**request, "operation": "export", "output": str(source), "overwrite": True})
                worker.run({**request, "operation": "scan", "settings": Settings(score=.2).to_data()})
                self.assertEqual(backend.return_value.recognize.call_count, 3)

    def test_cancellation_retains_completed_pages_and_never_publishes(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as temporary:
            folder = Path(temporary)
            source, output, cancel = folder / "source.pdf", folder / "output.pdf", folder / "cancel"
            with pymupdf.open() as doc:
                doc.new_page()
                doc.new_page()
                Pdf.save_new(doc, source)

            def progress(message: dict) -> None:
                if message.get("done") == 1:
                    cancel.touch()

            with patch("personal_pdf_tools.ocr.worker.Recognizer") as backend, closing(Worker(progress)) as worker:
                backend.return_value.recognize.return_value = RESULT
                with self.assertRaises(Cancelled):
                    worker.run({"operation": "export", "path": str(source), "output": str(output), "cancel": str(cancel)})
                self.assertEqual(set(worker.results), {0})
                self.assertFalse(output.exists())

    def test_clear_preserves_visible_glyph_advances_in_nested_form(self) -> None:
        from personal_pdf_tools.ocr.page_transform import clear_hidden_text, has_hidden_text
        with pymupdf.open() as form, pymupdf.open() as doc:
            page = form.new_page(width=300, height=160)
            page.insert_font(fontname="helv")
            page.set_contents(Pdf.new_object(form, data=(
                b"BT /helv 18 Tf 1 0 0 1 10 100 Tm (before) Tj 3 Tr (OCR) Tj "
                b"0 Tr (after) Tj ET")))
            page.insert_text((10, 100), "transparent", fill_opacity=0)
            for _ in range(2):
                target = doc.new_page(width=300, height=160)
                target.show_pdf_page(target.rect, form, 0)
            target = doc[0]
            self.assertTrue(has_hidden_text(target))
            digest = target.get_pixmap().digest
            before = target.search_for("after")[0]
            clear_hidden_text(target)
            self.assertFalse(has_hidden_text(target))
            self.assertTrue(has_hidden_text(doc[1]))
            self.assertNotIn("OCR", target.get_text())
            self.assertNotIn("transparent", target.get_text())
            self.assertIn("before", target.get_text())
            np.testing.assert_allclose(list(target.search_for("after")[0]), list(before), atol=.001)
            self.assertEqual(digest, target.get_pixmap().digest)

    def test_deskew_keeps_text_inside_page_rules_and_empty_callout_frames(self) -> None:
        deskew = entry.load_app("ocr.deskew")
        with pymupdf.open() as doc:
            page = doc.new_page(width=600, height=840)
            # The side and bottom rules form one component around both paragraphs.
            page.draw_polyline([(550, 80), (560, 770), (80, 780)], width=2)
            page.draw_rect((74, 670, 540, 750), width=2)
            page.draw_line((75, 753), (544, 753), width=5)
            for y in (105, 125, 696, 716):
                origin = pymupdf.Point(95, y)
                page.insert_text(origin, "A long line of body text inside the page border.", fontsize=13,
                                 morph=(origin, pymupdf.Matrix(.7)), render_mode=3)
            # A real grid and a filled illustration remain ineligible even when
            # their labels are long and aligned enough to outvote the prose.
            page.draw_rect((75, 185, 530, 380))
            page.draw_line((300, 185), (300, 380))
            page.draw_rect((75, 400, 530, 610), fill=(.8, .8, .8))
            for y in (220, 240, 260, 450, 470, 490):
                page.insert_text((95, y), "A long horizontal label inside the chart.", fontsize=13, render_mode=3)
            angle, _, count = deskew.correction(page, None, False, lambda: None)
            self.assertEqual(count, 4)
            self.assertAlmostEqual(angle, -.7, places=2)
            analysis = deskew.DeskewAnalysis()
            deskew.correction(page, None, False, lambda: None, analysis=analysis)
            self.assertEqual((len(analysis.supporting), len(analysis.excluded)), (4, 2))
            deskew.correction(page, None, False, lambda: None, analysis=analysis,
                              settings=Settings(deskew_exclude_regions=False, deskew_tolerance=.8))
            self.assertEqual((len(analysis.supporting), len(analysis.excluded)), (10, 0))

    def test_automatic_deskew_limits_and_weighted_agreement(self) -> None:
        deskew = entry.load_app("ocr.deskew")
        with pymupdf.open() as doc:
            page = doc.new_page(width=500, height=350)
            for i, angle in enumerate((1.5, 1.5, 1.5, 2.5)):
                origin = pymupdf.Point(30, 50 + 24 * i)
                page.insert_text(origin, "Repeated body line with enough text", fontsize=14,
                                 morph=(origin, pymupdf.Matrix(-angle)), render_mode=3)
            for limits, expected, count in (({}, 1.5, 3), ({"deskew_min_lines": 4}, 0., 0),
                    ({"deskew_min_angle": 2}, 0., 3), ({"deskew_max_angle": 1}, 0., 0),
                    ({"deskew_agreement": 90}, 0., 0), ({"deskew_tolerance": 1.1}, 1.5, 4)):
                with self.subTest(limits=limits):
                    angle, _, lines = deskew.correction(page, None, False, lambda: None,
                                                        settings=Settings.from_data(limits))
                    self.assertAlmostEqual(angle, expected, places=2)
                    self.assertEqual(lines, count)

    def test_ink_refines_quantized_boxes_and_balances_opposite_tilts(self) -> None:
        deskew = entry.load_app("ocr.deskew")
        for tilt in (0., .23, -.23):
            with self.subTest(tilt=tilt), pymupdf.open() as doc:
                page = doc.new_page(width=600, height=500)
                tokens = []
                for j in range(6):
                    y = 40 + 56 * j
                    angle = tilt + (.12 if j < 3 else -.12)
                    for x in range(60, 540, 16):
                        top = y + math.tan(math.radians(angle)) * (x - 300)
                        page.draw_rect((x, top, x + 11, top + 12), color=None, fill=(0, 0, 0))
                    # The detector rounded the line ends to the same height.
                    tokens.append(Token("Aligned text", ((.1, (y-2)/500), (.9, (y-2)/500),
                                     (.9, (y+14)/500), (.1, (y+14)/500)), 1.))
                result = Result("\n".join(t.text for t in tokens), tuple(tokens), (1,)*len(tokens))
                angle, _, count = deskew.correction(page, result, False, lambda: None)
                self.assertEqual(count, 6)
                self.assertAlmostEqual(angle, tilt, delta=.04)

    def test_caption_angles_require_separate_upper_and_lower_rules_to_override(self) -> None:
        deskew = entry.load_app("ocr.deskew")
        with pymupdf.open() as doc:
            page = doc.new_page(width=600, height=840)
            for y in (530, 548, 566, 584, 602):
                point = pymupdf.Point(355, y)
                page.insert_text(point, "Narrow caption in the margin", fontsize=12,
                                 morph=(point, pymupdf.Matrix(-.45)), render_mode=3)
            page.draw_line((40, 70), (560, 70), width=2)
            angle, _, count = deskew.correction(page, None, False, lambda: None)
            self.assertEqual(count, 5)
            self.assertAlmostEqual(angle, .45, places=2)
            page.draw_line((40, 790), (560, 790), width=2)
            angle, _, count = deskew.correction(page, None, False, lambda: None)
            self.assertEqual((angle, count), (0., 5))

    def test_opposing_borders_need_text_to_confirm_the_net_direction(self) -> None:
        deskew = entry.load_app("ocr.deskew")
        # A bowed page has a rising header and a falling footer. Their
        # average must not introduce a tilt into horizontal body text.
        for text_angle, expected in ((0., 0.), (-.15, 0.), (.23, .1)):
            with self.subTest(text_angle=text_angle), pymupdf.open() as doc:
                page = doc.new_page(width=600, height=840)
                for y, slope in ((60, -.12), (780, .32)):
                    page.draw_line((40, y), (560, y + 520 * math.tan(math.radians(slope))), width=2)
                for y in (130, 150, 170):
                    point = pymupdf.Point(75, y)
                    page.insert_text(point, "Three lines of supporting body text near the top.", fontsize=12,
                                     morph=(point, pymupdf.Matrix(-text_angle)), render_mode=3)
                angle, _, count = deskew.correction(page, None, False, lambda: None)
                self.assertEqual(count, 3)
                self.assertAlmostEqual(angle, expected, delta=.035)

    def test_distributed_text_checks_bent_borders_without_overriding_consistent_ones(self) -> None:
        deskew = entry.load_app("ocr.deskew")
        for bottom, expected in ((.04, -.15), (-.22, -.23)):
            with self.subTest(bottom=bottom), pymupdf.open() as doc:
                page = doc.new_page(width=600, height=840)
                for y, slope in ((60, -.34), (780, bottom)):
                    page.draw_line((40, y), (560, y + 520 * math.tan(math.radians(slope))), width=2)
                for y in (140, 160, 550, 570):
                    point = pymupdf.Point(75, y)
                    page.insert_text(point, "Two widely separated groups of supporting text.", fontsize=12,
                                     morph=(point, pymupdf.Matrix(.23)), render_mode=3)
                angle, _, count = deskew.correction(page, None, False, lambda: None)
                self.assertEqual(count, 4)
                self.assertAlmostEqual(angle, expected, delta=.03)

    def test_sparse_scan_requires_distinct_well_distributed_borders(self) -> None:
        deskew = entry.load_app("ocr.deskew")
        for shape, expected, votes in (("header", -.31, 3), ("panels", .38, 12), ("box", 0., 0),
                                       ("one column", 0., 0), ("conflict", 0., 0), ("local", 0., 0)):
            with self.subTest(shape=shape), pymupdf.open() as doc:
                original = doc.new_page(width=600, height=840)
                if shape in ("header", "box", "local"):
                    ys = {"header": (60, 95, 775), "box": (60, 775), "local": (60, 95, 130)}[shape]
                    for y in ys:
                        original.draw_line((50, y), (550, y + 500 * math.tan(math.radians(-.31))), width=2)
                else:
                    for x in ((65,) if shape == "one column" else (65, 345)):
                        tilt = -.38 if x == 345 and shape == "conflict" else .38
                        for y in (90, 235, 275, 420, 460, 605):
                            original.draw_line((x, y), (x + 185, y + 185 * math.tan(math.radians(tilt))), width=2)
                pixels = original.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
                page = doc.new_page(width=600, height=840)
                page.insert_image(page.rect, pixmap=pixels)
                # A native probe with no text must still allow the worker to run OCR.
                self.assertEqual(deskew.correction(page, None, False, lambda: None)[2], 0)
                page.insert_text((110, 130), "A single label", render_mode=3)
                analysis = deskew.DeskewAnalysis()
                angle, _, count = deskew.correction(page, None, False, lambda: None, analysis=analysis)
                self.assertEqual(count, votes)
                self.assertEqual(len(analysis.supporting), votes)
                self.assertAlmostEqual(angle, expected, delta=.04)
                if votes:
                    self.assertTrue(all(0 <= x <= 600 and 0 <= y <= 840 for x, y, _, _ in analysis.supporting))
                    for limits in (Settings(deskew_min_lines=votes + 1), Settings(deskew_min_angle=.5)):
                        self.assertEqual(deskew.correction(page, None, False, lambda: None, settings=limits)[0], 0.)

    def test_adjusted_text_advance_preserves_both_scan_endpoints(self) -> None:
        tokens = tuple(Token(text, ((x, .2), (x+.05, .2), (x+.05, .3), (x, .3)), 1.)
                       for text, x in zip("甲乙丙3", (.1, .26, .39, .75)))
        result = Result("甲乙丙3", tokens, (4,))
        for mode in ("adaptive", "precise"):
            with self.subTest(mode=mode), pymupdf.open() as doc:
                page = doc.new_page(width=600, height=420)
                TextLayer([result], Settings(text_spacing=mode)).write(page, result)
                self.assertIn(b"]TJ", page.read_contents())
                rect = page.get_texttrace()[0]["bbox"]
                self.assertAlmostEqual(rect[0], 60, delta=.01)
                self.assertAlmostEqual(rect[2], 480, delta=.01)

    def test_rebuild_keeps_bit_depth_filter_chain_and_shared_overlay(self) -> None:
        codec = entry.load_app("common.image_stream")
        transform = entry.load_app("ocr.page_transform")
        deskew = entry.load_app("ocr.deskew")
        for compression in codec.BitonalCodec:
            if compression.requires_libtiff and not features.check("libtiff"):
                continue
            with self.subTest(compression=compression), pymupdf.open() as doc:
                with Image.new("1", (801, 600), 255) as scan:
                    scan.paste(0, (100, 115, 410, 130))
                    encoded = codec.encode_bitonal(scan, codec=compression)
                ref = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /ColorSpace /DeviceGray "
                                     "/BitsPerComponent 1 /Width 801 /Height 600 >>")
                encoded.write(doc, ref)
                patch_ref = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /ColorSpace /DeviceGray "
                                           "/BitsPerComponent 2 /Width 32 /Height 16 >>", bytes([85]) * 128)
                form = Pdf.new_object(doc, f"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] "
                                      f"/Resources << /XObject << /Scan {ref} 0 R /Detail {patch_ref} 0 R >> >> >>",
                                      b"/Scan Do q .1 0 0 .12 .2 .3 cm /Detail Do Q")
                for _ in range(2):
                    page = doc.new_page(width=400, height=300)
                    doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Page {form} 0 R >> >>")
                    page.set_contents(Pdf.new_object(doc, data=b"q 400 0 0 300 0 0 cm /Page Do Q"))
                page = doc[0]
                original = doc[1].get_pixmap().digest
                matrix = deskew.rotation_matrix(page, 3, False)
                self.assertTrue(transform.apply_page(page, matrix, Settings(deskew_method="raster")))
                after, detail = page.get_images()
                self.assertEqual(after[2:6], (801, 600, 1, "DeviceGray"))
                for key in ("Filter", "DecodeParms"):
                    self.assertEqual(doc.xref_get_key(after[0], key), doc.xref_get_key(ref, key))
                self.assertNotEqual(doc.xref_stream_raw(after[0]), encoded.data)
                self.assertEqual(detail[0], patch_ref)
                self.assertEqual(doc[1].get_pixmap().digest, original)
                self.assertEqual(doc.xref_stream_raw(ref), encoded.data)
                self.assertLess(abs(page.get_image_info()[0]["transform"][1]), .001)
                self.assertGreater(abs(page.get_image_info()[1]["transform"][1]), .1)
                center = pymupdf.Point(80, 61) * matrix
                self.assertLess(page.get_pixmap().pixel(round(center.x), round(center.y))[0], 30)

    def test_rebuild_jpeg_keeps_quantization_and_raw_image_stays_unfiltered(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, closing(Worker()) as worker:
            source = Path(temporary) / "scans.pdf"
            output = Path(temporary) / "rotated.pdf"
            with pymupdf.open() as doc, Image.new("RGB", (400, 300), "white") as im, BytesIO() as data:
                im.paste((180, 30, 25), (70, 80, 260, 125))
                im.save(data, "JPEG", quality=73, subsampling=1)
                jpeg = data.getvalue()
                page = doc.new_page(width=400, height=300)
                page.insert_image(page.rect, stream=jpeg)
                raw = Pdf.new_object(doc, "<< /Type /XObject /Subtype /Image /ColorSpace /DeviceRGB "
                                     "/BitsPerComponent 8 /Width 400 /Height 300 >>")
                doc.update_stream(raw, im.tobytes(), compress=False)
                page = doc.new_page(width=400, height=300)
                page.insert_image(page.rect, xref=raw)
                page = doc.new_page(width=400, height=300)
                page.insert_image(pymupdf.Rect(45, 30, 245, 180), xref=raw)
                Pdf.save_new(doc, source, deflate=False)
            request = dict(operation="export", action="rotate", path=str(source), output=str(output),
                           settings=Settings(deskew=True, deskew_method="raster").to_data(),
                           manual_angles={"1": 3., "2": -3., "3": 1.})
            report = worker.run(request)
            self.assertEqual((report["corrected"], report["object_fallbacks"]), (3, 1))
            with Pdf.open_document(output, interactive=False) as (doc, _):
                self.assertEqual([doc[i].get_images()[0][8] for i in range(3)], ["DCTDecode", "", ""])
                raw = doc.xref_stream_raw(doc[0].get_images()[0][0])
                assert raw is not None
                with JpegImagePlugin.JpegImageFile(BytesIO(jpeg)) as before, JpegImagePlugin.JpegImageFile(BytesIO(raw)) as after:
                    self.assertEqual(before.quantization, after.quantization)
                    self.assertEqual(before.layer, after.layer)
                    self.assertNotEqual(before.tobytes(), after.tobytes())

    def test_deskew_rotates_text_and_color_scan_together(self) -> None:
        from personal_pdf_tools.ocr.deskew import correction
        from personal_pdf_tools.ocr.page_transform import apply_page
        for method, binary in (("matrix", False), ("raster", False), ("raster", True)):
            with self.subTest(method=method, binary=binary), pymupdf.open() as doc:
                page = doc.new_page(width=300, height=200)
                bg = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 200), False)
                bg.clear_with(255)
                bg.set_rect(pymupdf.IRect(15, 10, 40, 25), (220, 30, 40))
                page.insert_image(page.rect, pixmap=bg)
                for index in range(5):
                    point = pymupdf.Point(30, 55 + index * 20)
                    page.insert_text(point, f"Body line {index} with aligned text", render_mode=3,
                                     morph=(point, pymupdf.Matrix(-2)))
                original_image = page.get_images()[0][0]
                original_text = page.get_text()
                angle, matrix, lines = correction(page, None, True, lambda: None)
                self.assertAlmostEqual(angle, 2, places=2)
                self.assertEqual(lines, 5)
                settings = Settings.from_data(dict(deskew=True, deskew_method=method, deskew_binary=binary))
                self.assertEqual(apply_page(page, matrix, settings), method == "raster")
                self.assertEqual(page.get_text(), original_text)
                residual, _, _ = correction(page, None, False, lambda: None)
                self.assertEqual(residual, 0)
                image = page.get_images()[0]
                if method == "matrix":
                    self.assertEqual(image[0], original_image)
                else:
                    self.assertEqual(image[4], 8)  # Even a legacy binarize setting must retain color.
                pixel = page.get_pixmap().pixel(26, 21)
                self.assertGreater(pixel[0], pixel[1])


if __name__ == "__main__":
    unittest.main()
