"""Native image streams, coordinated masks and opt-in depth reduction."""

from base64 import a85encode
from importlib import import_module
from io import BytesIO
from pathlib import Path
import random
import sys
import tempfile
import unittest
import zlib

import numpy as np
from PIL import Image, features
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools/document-processing"), str(ROOT)]
from utils import Pdf

load_pdf_module = import_module("_pdf_tools").load_pdf_module
engine = load_pdf_module("compressor.engine")
encoding = load_pdf_module("compressor.encoding")
worker = load_pdf_module("compressor.worker")
samples = load_pdf_module("compressor.samples")
common = load_pdf_module("common.image_stream")


def resource(doc: pymupdf.Document, data: bytes, *, bits: int = 8, space: str = "/DeviceGray",
             codec: str = "null", params: str = "null", extra: str = "") -> int:
    """Add an exactly 258 DPI image over unchanged text and vectors."""
    page = doc.new_page(width=120, height=120)
    xref = Pdf.new_object(doc, f"<</Type/XObject/Subtype/Image/Width 129/Height 129"
                               f"/BitsPerComponent {bits}/ColorSpace {space} {extra}>>")
    common.ImageStream(data, codec, params).write(doc, xref)
    doc.xref_set_key(page.xref, "Resources", f"<</XObject <</Scan {xref} 0 R>>>>")
    page.set_contents(Pdf.new_object(doc, data=b"q 36 0 0 36 0 0 cm /Scan Do Q"))
    return xref


class NativeSamples(unittest.TestCase):
    def test_components_and_odd_row_padding(self) -> None:
        spaces = {"/DeviceGray": 1, "/DeviceRGB": 3, "/DeviceCMYK": 4,
                  "[/CalGray <</WhitePoint [0.95 1 1.09]>>]": 1,
                  "[/CalRGB <</WhitePoint [0.95 1 1.09]>>]": 3,
                  "[/Lab <</WhitePoint [0.95 1 1.09]>>]": 3,
                  "[/Separation /Ink /DeviceGray <</FunctionType 2/Domain[0 1]/C0[1]/C1[0]/N 1>>]": 1,
                  "DeviceN": 2}
        for space, channels in spaces.items():
            for bits in (1, 2, 4, 8, 16):
                with self.subTest(space=space, bits=bits), pymupdf.open() as doc:
                    raw = random.Random(3).randbytes((129 * bits * channels + 7) // 8 * 129)
                    definition = space
                    if space == "DeviceN":
                        function = Pdf.new_object(doc, "<</FunctionType 4/Domain[0 1 0 1]/Range[0 1]>>",
                                                  b"{ add 2 div }")
                        definition = f"[/DeviceN [/A /B] /DeviceGray {function} 0 R]"
                    xref = resource(doc, zlib.compress(raw), space=definition, bits=bits, codec="/FlateDecode")
                    before = doc.xref_get_key(xref, "ColorSpace")
                    result = engine.optimize(doc, engine.TaskControl(), 130, 50, False, jpeg_for_lossless=False)
                    self.assertEqual(result.rewritten, 1, result.details)
                    self.assertEqual(doc.xref_get_key(xref, "ColorSpace"), before)
                    self.assertEqual(doc.xref_get_key(xref, "Filter")[1], "/FlateDecode")
                    self.assertEqual(doc.xref_get_key(xref, "BitsPerComponent")[1], str(bits))
                    self.assertEqual(len(doc.xref_stream(xref) or b""), (65 * channels * bits + 7) // 8 * 65)

    def test_continuous_16_bit_sampling_preserves_low_bytes(self) -> None:
        with pymupdf.open() as doc:
            xref = resource(doc, b"\x37\xab" * 129**2, bits=16, extra="/Decode [1 0]")
            engine.optimize(doc, engine.TaskControl(), 130, 1, False)
            self.assertEqual(doc.xref_stream(xref), b"\x37\xab" * 65**2)
            self.assertEqual(doc.xref_get_key(xref, "Decode")[1], "[1 0]")

    def test_gray_and_color_depth_limits_are_independent(self) -> None:
        for dither in (False, True):
            with self.subTest(dither=dither), pymupdf.open() as doc:
                gray = resource(doc, bytes([125]) * 129**2)
                rgb = resource(doc, bytes([125]) * (129**2 * 3), space="/DeviceRGB")
                low = resource(doc, bytes([0x55]) * 33 * 129, bits=2)
                mono = resource(doc, bytes([0x55]) * 17 * 129, bits=1)
                result = engine.optimize(doc, engine.TaskControl(), 600, 30, False,
                                         depth=engine.DepthOptions(gray=2, color=4, dither=dither))
                self.assertEqual(result.rewritten, 2, result.details)
                for xref, bits in ((gray, 2), (rgb, 4), (low, 2), (mono, 1)):
                    self.assertEqual(doc.xref_get_key(xref, "Width")[1], "129")
                    self.assertEqual(doc.xref_get_key(xref, "BitsPerComponent")[1], str(bits))
                # Compare the first 128 samples per row, excluding the padding byte.
                values = np.frombuffer(doc.xref_stream(gray) or b"", np.uint8).reshape(129, 33)[:, :-1]
                self.assertEqual(len(np.unique(values)) > 1, dither)
                self.assertEqual(doc.xref_stream(mono), bytes([0x55]) * 17 * 129)
                self.assertEqual(doc.xref_stream(low), bytes([0x55]) * 33 * 129)
        with self.assertRaises(ValueError):
            engine.DepthOptions(color=3)

    def test_gray_conversion_uses_gray_limit_and_worker_preserves_raw_stream(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.pdf"
            output = source.with_name("smaller.pdf")
            with pymupdf.open() as doc:
                resource(doc, random.Random(26).randbytes(129**2 * 3), space="/DeviceRGB")
                Pdf.save_new(doc, source, compact=False, deflate=False)
            reply = worker.run(dict(path=str(source), operation="export", output=str(output), dpi=130,
                                    quality=40, deduplicate=True, grayscale=True, gray_bits=2,
                                    color_bits=4, dither=True), lambda _: None)
            self.assertEqual(reply["kind"], "exported")
            with Pdf.open_document(output, interactive=False) as (doc, _):
                image = doc[0].get_images()[0]
                self.assertEqual(image[2:6], (65, 65, 2, "DeviceGray"))
                self.assertEqual(doc.xref_get_key(image[0], "Filter")[0], "null")
                self.assertEqual(len(doc.xref_stream(image[0]) or b""), 17 * 65)

    def test_palette_and_transparent_color_keys_only_pick_existing_codes(self) -> None:
        for indexed in (True, False):
            with self.subTest(indexed=indexed), pymupdf.open() as doc:
                space = "[/Indexed /DeviceRGB 3 <FF000000FF000000FFFFFFFF>]" if indexed else "/DeviceGray"
                extra = "" if indexed else "/Mask [0 0]"
                raw = b"\x00" * (33 * 64) + b"\xff" * (33 * 65)
                xref = resource(doc, raw, bits=2, space=space, extra=extra)
                keys = ("Mask", "ColorSpace", "BitsPerComponent")
                original = [doc.xref_get_key(xref, key) for key in keys]
                result = engine.optimize(doc, engine.TaskControl(), 130, 50, False, depth=engine.DepthOptions(1, 1, True))
                self.assertEqual(result.rewritten, 1, result.details)
                self.assertEqual([doc.xref_get_key(xref, key) for key in keys], original)
                pixels = Image.frombytes("L", (65, 65), doc.xref_stream(xref) or b"", "raw", "L;2")
                self.assertEqual(set(pixels.tobytes()), {0, 255})

    def test_soft_mask_stays_at_original_precision_and_tracks_the_base(self) -> None:
        with pymupdf.open() as doc:
            mask = Pdf.new_object(doc, "<</Type/XObject/Subtype/Image/Width 129/Height 129"
                                       "/ColorSpace/DeviceGray/BitsPerComponent 8>>")
            alpha = random.Random(10).randbytes(129**2)
            doc.update_stream(mask, alpha, compress=False)
            xref = resource(doc, random.Random(3).randbytes(129**2 * 3), space="/DeviceRGB", extra=f"/SMask {mask} 0 R")
            result = engine.optimize(doc, engine.TaskControl(), 130, 50, False, depth=engine.DepthOptions(1, 4, True))
            self.assertEqual(result.rewritten, 1, result.details)
            self.assertEqual(doc.xref_get_key(xref, "BitsPerComponent")[1], "4")
            self.assertEqual(doc.xref_get_key(mask, "BitsPerComponent")[1], "8")
            expected = Image.frombytes("L", (129, 129), alpha).resize((65, 65), Image.Resampling.LANCZOS)
            self.assertEqual(doc.xref_stream(mask), expected.tobytes())

    def test_fax_polarity_and_wrappers(self) -> None:
        for k in (-1, 0, 2):
            for black in (True, False):
                with self.subTest(k=k, black=black), pymupdf.open() as doc:
                    raw = random.Random(22).randbytes(17 * 129)
                    params = f"<</Columns 129/Rows 129/K {k}/BlackIs1 {str(black).lower()}>>"
                    payload = encoding._fax(raw, (129, 129), encoding.parse_operand(params))
                    xref = resource(doc, zlib.compress(payload), bits=1,
                                    codec="[/FlateDecode /CCITTFaxDecode]", params=f"[null {params}]")
                    before = doc.xref_get_key(xref, "Filter")
                    result = engine.optimize(doc, engine.TaskControl(), 130, 10, False)
                    self.assertEqual(result.rewritten, 1, result.details)
                    self.assertEqual(doc.xref_get_key(xref, "Filter"), before)
                    after = doc.xref_get_key(xref, "DecodeParms")[1]
                    self.assertIn("/Columns 65", after)
                    self.assertIn(f"/K {k}", after)
                    self.assertIn(f"/BlackIs1 {str(black).lower()}", after)
                    expected = Image.frombytes("1", (129, 129), raw).convert("L").resize(
                        (65, 65), Image.Resampling.LANCZOS).convert("1", dither=Image.Dither.NONE)
                    actual = Image.frombytes("1", (65, 65), doc.xref_stream(xref) or b"")
                    np.testing.assert_array_equal(np.asarray(actual), np.asarray(expected))

    def test_predictors_and_filter_chains(self) -> None:
        for predictor in (2, 10, 11, 12, 13, 14, 15):
            with self.subTest(predictor=predictor), pymupdf.open() as doc:
                raw = random.Random(4).randbytes(129**2 * 3)
                predicted = samples.predict(raw, (129, 129), 8, 3, predictor)
                params = f"<</Predictor {predictor}/Columns 129/Colors 3/BitsPerComponent 8>>"
                shared = Pdf.new_object(doc, params)
                filters = "[/ASCII85Decode /FlateDecode]"
                xref = resource(doc, a85encode(zlib.compress(predicted)) + b"~>", space="/DeviceRGB",
                                codec=filters, params=f"[null {shared} 0 R]")
                self.assertEqual(doc.xref_stream(xref), raw)
                result = engine.optimize(doc, engine.TaskControl(), 130, 50, False, depth=engine.DepthOptions(color=4))
                self.assertEqual(result.rewritten, 1, result.details)
                self.assertEqual(doc.xref_get_key(shared, "Columns")[1], "129")
                self.assertIn("/BitsPerComponent 4", doc.xref_get_key(xref, "DecodeParms")[1])
                expected = samples.Layout((129, 129), 8, 3, False).resize(raw, (65, 65), 4, False)
                self.assertEqual(doc.xref_stream(xref), expected)

    @unittest.skipUnless(features.check("libtiff"), "Requires Pillow TIFF encoders")
    def test_lzw_and_run_length_with_ascii_hex_wrapper(self) -> None:
        for name, compression in (("/RunLengthDecode", "packbits"), ("/LZWDecode", "tiff_lzw")):
            with self.subTest(codec=name), pymupdf.open() as doc:
                raw = random.Random(71).randbytes(65 * 129)
                image = Image.frombytes("L", (65, 129), raw)
                encoded = encoding._strip(image, compression)
                if name == "/RunLengthDecode":
                    encoded += b"\x80"
                xref = resource(doc, encoded.hex().encode() + b">", bits=4, codec=f"[/ASCIIHexDecode {name}]")
                before = doc.xref_get_key(xref, "Filter")
                self.assertEqual(doc.xref_stream(xref), raw)
                result = engine.optimize(doc, engine.TaskControl(), 130, 60, False)
                self.assertEqual(result.rewritten, 1, result.details)
                self.assertEqual(doc.xref_get_key(xref, "Filter"), before)
                expected = samples.Layout((129, 129), 4, 1, False).resize(raw, (65, 65), 4, False)
                self.assertEqual(doc.xref_stream(xref), expected)

    @unittest.skipUnless(encoding.jbig2.executable(), "Requires jbig2enc")
    def test_standalone_jbig2_decodes_to_the_requested_black_and_white_samples(self) -> None:
        with pymupdf.open() as doc:
            original = Image.frombytes("1", (129, 129), random.Random(40).randbytes(17 * 129))
            candidate = encoding.jbig2.encode(original)
            self.assertIsNotNone(candidate)
            xref = resource(doc, candidate.stream.data, bits=1, codec="/JBIG2Decode")
            result = engine.optimize(doc, engine.TaskControl(), 130, 50, False)
            self.assertEqual(result.rewritten, 1, result.details)
            self.assertEqual(doc.xref_get_key(xref, "Filter")[1], "/JBIG2Decode")
            expected = original.convert("L").resize((65, 65), Image.Resampling.LANCZOS)
            binary = expected.convert("1", dither=Image.Dither.NONE)
            self.assertEqual(pymupdf.Pixmap(doc, xref).samples, binary.convert("L").tobytes())

    def test_shared_mask_is_preserved_and_reported(self) -> None:
        with pymupdf.open() as doc:
            mask = Pdf.new_object(doc, "<</Type/XObject/Subtype/Image/Width 129/Height 129/ImageMask true>>",
                                  random.Random(20).randbytes(17 * 129))
            refs = [resource(doc, random.Random(i).randbytes(129**2), extra=f"/Mask {mask} 0 R") for i in range(2)]
            old = [(doc.xref_object(x), doc.xref_stream_raw(x)) for x in [mask, *refs]]
            result = engine.optimize(doc, engine.TaskControl(), 130, 50, False)
            self.assertEqual(result.rewritten, 0)
            self.assertIn("Shared or multiple masks", result.details)
            self.assertEqual([(doc.xref_object(x), doc.xref_stream_raw(x)) for x in [mask, *refs]], old)

    def test_dithering_alone_never_changes_dpi_resampling(self) -> None:
        results = []
        for dither in (False, True):
            with pymupdf.open() as doc:
                data = random.Random(44).randbytes(33 * 129)
                xref = resource(doc, data, bits=2)
                engine.optimize(doc, engine.TaskControl(), 130, 50, False, depth=engine.DepthOptions(4, 2, dither))
                self.assertEqual(doc.xref_get_key(xref, "BitsPerComponent")[1], "2")
                results.append(doc.xref_stream(xref))
        self.assertEqual(*results)

    def test_inline_image_keeps_adjacent_operators_and_literals(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page()
            prefix = b"% text and paths stay byte identical\nq 36 0 0 36 0 0 cm "
            suffix = b" Q\n1 2 m 3 4 l S\n"
            encoded = zlib.compress(random.Random(8).randbytes(33 * 129))
            data = prefix + b"BI /W 129 /H 129 /CS /G /BPC 2 /F /Fl ID " + encoded + b"\nEI" + suffix
            page.set_contents(Pdf.new_object(doc, data=data))
            result = engine.optimize(doc, engine.TaskControl(), 130, 50, False)
            self.assertEqual(result.rewritten, 1, result.details)
            content = page.read_contents()
            self.assertTrue(content.startswith(prefix) and content.endswith(suffix))
            info = doc[0].get_image_info()[0]
            self.assertEqual((info["width"], info["height"], info["bpc"]), (65, 65, 2))

    def test_inline_palette_uses_local_color_space_without_replacing_the_name(self) -> None:
        with pymupdf.open() as doc:
            page = doc.new_page()
            doc.xref_set_key(page.xref, "Resources", "<</ColorSpace <</Theme [/Indexed /DeviceRGB 1 <ff000000ff00>]>>>>")
            palette = doc.xref_get_key(page.xref, "Resources")
            content = (b"q 36 0 0 36 0 0 cm BI /W 129 /H 129 /BPC 1 /CS /Theme /F /Fl ID "
                       + zlib.compress(random.Random(4).randbytes(17 * 129)) + b"\nEI Q")
            page.set_contents(Pdf.new_object(doc, data=content))
            result = engine.optimize(doc, engine.TaskControl(), 130, 50, False)
            self.assertEqual(result.rewritten, 1, result.details)
            self.assertEqual(doc.xref_get_key(page.xref, "Resources"), palette)
            self.assertIn(b"/Theme", page.read_contents())
            self.assertEqual(doc[0].get_image_info()[0]["width"], 65)

    @unittest.skipUnless(features.check("jpg_2000"), "Pillow has no JPEG 2000 encoder")
    def test_jpx_with_embedded_color_space(self) -> None:
        with pymupdf.open() as doc, BytesIO() as stream:
            image = Image.frombytes("RGB", (129, 129), random.Random(6).randbytes(129**2 * 3))
            image.save(stream, format="JPEG2000")
            xref = resource(doc, stream.getvalue(), codec="/JPXDecode", space="null")
            doc.xref_set_key(xref, "BitsPerComponent", "null")
            result = engine.optimize(doc, engine.TaskControl(), 130, 50, False)
            self.assertEqual(result.rewritten, 1, result.details)
            self.assertEqual(doc.xref_get_key(xref, "Filter")[1], "/JPXDecode")
            self.assertEqual(pymupdf.Pixmap(doc, xref).width, 65)
