"""Batch conversion compatibility, ownership and linked complex components."""

from dataclasses import replace
import importlib
from pathlib import Path
import unittest

import numpy as np

from test_data_model import model

batch = importlib.import_module("personal_matrix_viewer.conversion_batch")
conversion = importlib.import_module("personal_matrix_viewer.data_conversion")
fourier = importlib.import_module("personal_matrix_viewer.fourier")
C = model.Component


def source(uid, values, component=C.REAL, mode=None):
    doc = model.Document(Path(f"matrix{uid}.npy"), values)
    sel = replace(model.default_selection(doc, mode), component=component)
    return batch.ConversionSource(uid, doc.path.name, component.value if doc.is_complex else "Value",
                                  doc, sel, model.Crop(), model.Limits(), None, True, None)


class ConversionBatchTests(unittest.TestCase):
    def setUp(self):
        self.scale = conversion.ConversionOptions(operation=conversion.Conversion.AFFINE, gain=2, offset=1)

    def test_independent_real_results_different_shapes_types_and_crops(self):
        a = replace(source(1, np.arange(25, dtype=np.int16).reshape(5, 5)), crop=model.Crop(2, 3, 0, 2))
        b = replace(source(2, np.arange(42, dtype=np.float32).reshape(6, 7)), crop=model.Crop(0, 1, 4, 5))
        results = batch.run_conversions((a, b), replace(self.scale, range=fourier.TransformRange.CROP), "Scaled")
        for src, result, expected in zip((a, b), results, (a.document.array[:3, 2:4], b.document.array[4:6, :2]), strict=True):
            np.testing.assert_array_equal(result.document.array, 2 * expected + 1)
            self.assertFalse(np.shares_memory(src.document.array, result.document.array))
            self.assertIn(src.matrix, result.name)
        with self.assertRaisesRegex(ValueError, "matrix2"):
            batch.run_conversions((a, replace(b, limits=model.Limits(100, 101, model.FilterMode.HIDE))),
                                  replace(self.scale, apply_bounds=True))

    def test_mixed_modes_categories_and_component_families(self):
        real = source(1, np.ones((4, 6)))
        z = np.ones((4, 6), dtype=complex)
        complex_real = source(2, z, C.REAL)
        for other in (source(3, np.ones(24)), complex_real, replace(real, document=replace(real.document, is_image=True))):
            with self.assertRaisesRegex(ValueError, "same opening mode"):
                batch.validate_sources((real, other))
        for uid in (2, 3):
            with self.assertRaisesRegex(ValueError, "Cartesian and polar"):
                batch.validate_sources((complex_real, source(uid, z, C.PHASE)))
        with self.assertRaisesRegex(ValueError, "derived"):
            batch.validate_sources((source(2, z, C.MAGNITUDE_DB),))

    def test_image_batch_uses_each_selected_channel(self):
        pixels = np.arange(60, dtype=np.uint8).reshape(4, 5, 3)
        channels = (model.ImageMember.RED, model.ImageMember.GREEN, model.ImageMember.BLUE)
        image = model.ImageSource(pixels, channels, model.ImageMetadata("PNG", "RGB", "8-bit", False))
        original = model.Document(Path("image.png"), pixels, keys=image.keys, is_image=True, image_source=image)
        red = model.select_image_member(original, "R")
        selected = replace(source(1, pixels[:, :, 0]), document=red, matrix="image.png", image_key="R", channel="R")
        green = replace(selected, image_key="G", channel="G")
        for index, result in enumerate(batch.run_conversions((selected, green), self.scale)):
            np.testing.assert_array_equal(result.document.array, pixels[:, :, index] * 2 + 1)
            self.assertFalse(result.document.is_image)
            self.assertFalse(np.shares_memory(result.document.array, pixels))

    def test_percentile_clip_per_source_and_linked_component(self):
        options = conversion.ConversionOptions(operation=conversion.Conversion.PERCENTILE_CLIP, clip_percentiles=(25, 75))
        values = np.array([0., 10., 20., 30., 100.])
        first, second = batch.run_conversions((source(1, values), source(2, values + 1000)), options)
        expected = np.array([10., 10., 20., 30., 30.])
        np.testing.assert_array_equal(first.document.array, expected)
        np.testing.assert_array_equal(second.document.array, expected + 1000)
        z = values + 1j * np.arange(5)
        linked, = batch.run_conversions((source(3, z, C.REAL),), options)
        np.testing.assert_array_equal(linked.document.array, expected + 1j * z.imag)

    def test_cartesian_group_and_untouched_component(self):
        z = np.array([1+2j, 3-4j, 4j])
        original = z.copy()
        real, imag = source(1, z, C.REAL), source(1, z, C.IMAGINARY)
        for members, expected in (((real,), 2*z.real+1 + 1j*z.imag),
                                  ((imag,), z.real + 1j*(2*z.imag+1)),
                                  ((imag, real), 2*z + (1+1j))):
            result, = batch.run_conversions(members, self.scale)
            np.testing.assert_array_equal(result.document.array, expected)
            self.assertFalse(np.shares_memory(result.document.array, z))
            for component, calculated in ((C.MAGNITUDE, np.abs(expected)), (C.PHASE, np.angle(expected))):
                frame = model.prepare_frame(result.document, replace(result.selection, component=component), model.Limits(), 2)
                np.testing.assert_allclose(frame.scalar, calculated)
        np.testing.assert_array_equal(z, original)
        second = source(2, z.copy(), C.IMAGINARY)
        self.assertEqual(len(batch.run_conversions((real, imag, second), self.scale)), 2)
        full = replace(self.scale, full_complex=True)
        for result in batch.run_conversions((real, second), full):
            np.testing.assert_array_equal(result.document.array, 2 * z + 1)
            self.assertFalse(np.shares_memory(result.document.array, z))
        with self.assertRaisesRegex(ValueError, "one row per source"):
            batch.run_conversions((real, imag), full)

    def test_wrapped_complex_phase_retains_exact_samples_and_selected_branch(self):
        z = np.array([2+0j, -2+0j, -3j, 4j])
        member = source(1, z, C.PHASE)
        options = conversion.ConversionOptions(operation=conversion.Conversion.PHASE_WRAP,
                                              phase_interval=conversion.PhaseInterval.POSITIVE_RIGHT)
        result, = batch.run_conversions((member,), options)
        np.testing.assert_array_equal(result.document.array, z)
        self.assertFalse(np.shares_memory(result.document.array, z))
        frame = model.prepare_frame(result.document, result.selection, model.Limits(), 2)
        np.testing.assert_allclose(frame.scalar, [2*np.pi, np.pi, 1.5*np.pi, .5*np.pi])
        with self.assertRaisesRegex(ValueError, "complex phase"):
            batch.run_conversions((member,), replace(options, operation=conversion.Conversion.VALUE_CLIP))

    def test_polar_reconstruction_slice_and_phase_units(self):
        z = (np.arange(30.).reshape(5, 6) + 1) * np.exp(0.5j)
        mag = replace(source(1, z, C.MAGNITUDE), crop=model.Crop(1, 4, 1, 3), index=2)
        phase = replace(source(1, z, C.PHASE), crop=mag.crop, index=2)
        options = replace(self.scale, range=fourier.TransformRange.SLICE)
        raw = z[2, 1:5]
        pair, = batch.run_conversions((mag, phase), options)
        np.testing.assert_allclose(pair.document.array, (2*np.abs(raw)+1) * np.exp(1j*(2*np.angle(raw)+1)))
        angle, = batch.run_conversions((phase,), replace(options, operation=conversion.Conversion.RAD2DEG))
        np.testing.assert_allclose(angle.document.array, raw)
        with self.assertRaisesRegex(ValueError, "same source axes, crop and slice"):
            batch.run_conversions((mag, replace(phase, index=3)), options)
        with self.assertRaisesRegex(ValueError, "negative"):
            batch.run_conversions((mag,), replace(options, gain=-1, offset=0))
