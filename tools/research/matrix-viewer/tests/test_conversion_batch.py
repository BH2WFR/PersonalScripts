"""Batch conversion compatibility, ownership and linked complex components."""

from dataclasses import replace
import importlib
from pathlib import Path
import unittest

import numpy as np

from test_data_model import model

batch = importlib.import_module("personal_matrix_viewer.processing.conversion_batch")
conversion = importlib.import_module("personal_matrix_viewer.processing.data_conversion")
fourier = importlib.import_module("personal_matrix_viewer.processing.fourier")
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

    def test_unit_phase_round_trip_all_branches_and_special_values(self):
        intervals = conversion.PhaseInterval
        for interval, endpoints in ((intervals.POSITIVE_LEFT, (0, np.pi)),
                                    (intervals.POSITIVE_RIGHT, (2*np.pi, np.pi)),
                                    (intervals.CENTERED_LEFT, (-np.pi, 0)),
                                    (intervals.CENTERED_RIGHT, (np.pi, 0))):
            for dtype in (np.float32, np.float64):
                angles = np.array([*endpoints, .72, np.inf, -np.inf, np.nan], dtype=dtype)
                for original in (angles, angles.reshape(2, 3)):
                    inp = source(1, original, mode=model.ViewMode.SIGNAL if original.ndim == 1 else model.ViewMode.MATRIX)
                    options = conversion.ConversionOptions(operation=conversion.Conversion.PHASE_TO_UNIT, unit_interval=interval)
                    field, = batch.run_conversions((inp,), options)
                    z = field.document.array
                    valid = np.isfinite(original)
                    np.testing.assert_allclose(abs(z[valid]), 1, rtol=1e-15)
                    np.testing.assert_array_equal(z.real[~valid], original[~valid])
                    member = replace(inp, document=field.document, selection=field.selection)
                    recovered, = batch.run_conversions((member,), replace(options, operation=conversion.Conversion.UNIT_TO_PHASE,
                                                                          unit_interval=None))
                    np.testing.assert_allclose(recovered.document.array, original, rtol=1e-7, atol=1e-15)
                    self.assertFalse(recovered.document.is_complex)
                    frame = model.prepare_frame(field.document, field.selection, model.Limits(), 2)
                    np.testing.assert_array_equal(frame.scalar, recovered.document.array)

    def test_unit_phase_rejects_outliers_and_excluded_endpoints(self):
        op = conversion.ConversionOptions(operation=conversion.Conversion.PHASE_TO_UNIT)
        for interval, excluded in zip(conversion.PhaseInterval, [2*np.pi, 0., np.pi, -np.pi], strict=True):
            with self.assertRaisesRegex(ValueError, "outside"):
                batch.run_conversions((source(1, np.array([excluded])),), replace(op, unit_interval=interval, accept_both_endpoints=False))
        with self.assertRaisesRegex(ValueError, "matrix2.*outside"):
            batch.run_conversions((source(1, np.array([.1])), source(2, np.array([-1.]))), op)
        inverse = replace(op, operation=conversion.Conversion.UNIT_TO_PHASE)
        for dtype in (np.complex64, np.complex128):
            eps = np.finfo(dtype).eps
            batch.run_conversions((source(1, np.array([1 + 4 * eps], dtype=dtype)),), inverse)
            with self.assertRaisesRegex(ValueError, "non-unit magnitude"):
                batch.run_conversions((source(1, np.array([0j, 1 + 16 * eps], dtype=dtype)),), inverse)
        sentinels = np.array([complex(0, -np.inf), complex(np.nan, np.inf), complex(np.inf, 1)])
        decoded, = batch.run_conversions((source(1, sentinels),), inverse)
        np.testing.assert_array_equal(decoded.document.array, [-np.inf, np.nan, np.inf])

    def test_wrapped_input_can_contain_both_endpoints_but_no_extra_ulp(self):
        for dtype in (np.float32, np.float64):
            for interval in conversion.PhaseInterval:
                positive = interval in (conversion.PhaseInterval.POSITIVE_LEFT, conversion.PhaseInterval.POSITIVE_RIGHT)
                lo, hi = (dtype(0), dtype(2*np.pi)) if positive else (dtype(-np.pi), dtype(np.pi))
                inside = np.nextafter(hi, lo)
                options = conversion.ConversionOptions(operation=conversion.Conversion.PHASE_TO_UNIT, unit_interval=interval)
                field, = batch.run_conversions((source(1, np.array([lo, hi, inside])),), options)
                np.testing.assert_array_equal(field.document.array[:2], [1, 1] if positive else [-1, -1])
                self.assertNotEqual(field.document.array[2].imag, 0)
                for invalid in (np.nextafter(lo, dtype(-np.inf)), np.nextafter(hi, dtype(np.inf))):
                    with self.assertRaisesRegex(ValueError, "outside"):
                        batch.run_conversions((source(1, np.array([invalid])),), options)

    def test_unit_phase_uses_only_requested_slice_and_resolves_float32_branch_cut(self):
        matrix = np.full((5, 6), 9.)
        matrix[2, 1:5] = [0., .1, .3, np.inf]
        chosen = replace(source(1, matrix), crop=model.Crop(1, 4, 1, 3), index=2)
        options = conversion.ConversionOptions(operation=conversion.Conversion.PHASE_TO_UNIT)
        with self.assertRaisesRegex(ValueError, "outside"):
            batch.run_conversions((chosen,), options)
        field, = batch.run_conversions((chosen,), replace(options, range=fourier.TransformRange.SLICE))
        self.assertEqual(field.document.array.shape, (4,))
        np.testing.assert_allclose(field.document.array[:3], np.exp(1j * matrix[2, 1:4]))
        self.assertEqual(field.document.array[-1], complex(np.inf, 0))
        inverse = replace(options, operation=conversion.Conversion.UNIT_TO_PHASE,
                          unit_interval=conversion.PhaseInterval.CENTERED_LEFT)
        near_cut = np.array([complex(-1, 1e-8), complex(-1, -1e-8)], dtype=np.complex64)
        decoded, = batch.run_conversions((source(1, near_cut),), inverse)
        np.testing.assert_allclose(decoded.document.array, [np.pi - 1e-8, -np.pi + 1e-8], atol=1e-15, rtol=0)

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
