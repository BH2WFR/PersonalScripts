"""Check lazy operation editors and the options submitted by the Qt dialog."""

from dataclasses import replace
import importlib
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PySide6 import QtWidgets

from test_data_model import model
from utils.qt_widgets import configure_qt_application

dialogs = importlib.import_module("personal_matrix_viewer.dialogs.data_conversion_dialog")
widgets = importlib.import_module("personal_matrix_viewer.dialogs.conversion_widgets")
conversion = importlib.import_module("personal_matrix_viewer.processing.data_conversion")


class ConversionDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        assert isinstance(app, QtWidgets.QApplication)
        cls.app = app
        configure_qt_application(app)

    def test_shortcuts_open_the_chosen_editor_and_allow_switching(self) -> None:
        doc = model.Document(Path("complex.npy"), np.array([1j, 2j]))
        phase = replace(model.default_selection(doc), component=model.Component.PHASE)
        for operation in conversion.Conversion:
            with self.subTest(operation=operation):
                selection = replace(phase, component=model.Component.REAL) if operation == conversion.Conversion.VALUE_CLIP else phase
                dialog = dialogs.DataConversionDialog(doc, selection, "complex", full_complex=True, initial_operation=operation)
                try:
                    self.assertEqual(dialog.operation.currentData(), operation)
                    self.assertEqual(dialog.full_complex.isChecked(), operation in conversion.COMPLEX_CONVERSIONS)
                    panels = dialog.findChildren(widgets.ConversionPanel)
                    self.assertEqual([type(panel) for panel in panels], [widgets.OPERATION_PANELS[operation]])
                    dialog.operation.setCurrentIndex(dialog.operation.findData(conversion.Conversion.ABSOLUTE))
                    self.assertEqual(dialog.operation.currentData(), conversion.Conversion.ABSOLUTE)
                finally:
                    dialog.close()

    def test_only_selected_operation_is_constructed_validated_and_submitted(self) -> None:
        doc = model.Document(Path("source.npy"), np.arange(12).reshape(3, 4))
        dialog = dialogs.DataConversionDialog(doc, model.default_selection(doc), "source", row=False, index=2)
        self.addCleanup(dialog.close)
        dialog.show()
        self.app.processEvents()
        self.assertEqual(len(dialog.findChildren(widgets.ConversionPanel)), 1)
        emitted = []
        dialog.generate_requested.connect(lambda options, name: emitted.append((options, name)))
        dialog.range_selector.setCurrentIndex(dialog.range_selector.findData(dialogs.TransformRange.SLICE))
        dialog.result_name.setText("my slice")

        dialog.operation.setCurrentIndex(dialog.operation.findData(conversion.Conversion.NORMALIZE))
        normalize = dialog.findChild(widgets.NormalizePanel)
        self.assertTrue(normalize.isVisible())
        self.assertFalse(normalize.lower_percentile.isVisible())
        normalize.use_percentiles.click()
        self.assertTrue(normalize.lower_percentile.isVisible())
        normalize.clip_percentiles.setChecked(False)
        normalize.output_minimum.setText("2")
        with patch.object(QtWidgets.QMessageBox, "warning") as warning:
            dialog.generate.click()
            warning.assert_called_once()
        self.assertFalse(emitted)

        for operation in conversion.Conversion:
            if operation == conversion.Conversion.UNIT_TO_PHASE:
                self.assertLess(dialog.operation.findData(operation), 0)
                continue
            if operation == conversion.Conversion.NORMALIZE:
                continue
            dialog.operation.setCurrentIndex(dialog.operation.findData(operation))
            visible = [panel for panel in dialog.findChildren(widgets.ConversionPanel) if panel.isVisible()]
            self.assertEqual([type(panel) for panel in visible], [widgets.OPERATION_PANELS[operation]])
            dialog.generate.click()
            options, name = emitted[-1]
            self.assertEqual((options.operation, options.range, options.row, options.index, name),
                             (operation, dialogs.TransformRange.SLICE, False, 2, "my slice"))

        dialog.operation.setCurrentIndex(dialog.operation.findData(conversion.Conversion.NORMALIZE))
        self.assertIs(dialog.findChild(widgets.NormalizePanel), normalize)
        self.assertEqual(normalize.output_minimum.text(), "2")
        normalize.output_maximum.setText("10")
        dialog.generate.click()
        self.assertEqual(emitted[-1][0].normalization, conversion.Normalization(2, 10, (1, 99), False))

    def test_complex_compatibility_and_per_operation_reference_settings(self) -> None:
        doc = model.Document(Path("complex.npy"), np.array([1j, 2j]))
        selection = replace(model.default_selection(doc), component=model.Component.PHASE)
        dialog = dialogs.DataConversionDialog(doc, selection, "complex")
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.operation.currentData(), conversion.Conversion.RAD2DEG)
        self.assertFalse(dialog.bounds.isEnabled())
        self.assertLess(dialog.operation.findData(conversion.Conversion.VALUE_CLIP), 0)
        dialog.full_complex.setChecked(True)
        self.assertEqual({dialog.operation.itemData(i) for i in range(dialog.operation.count())},
                         conversion.COMPLEX_CONVERSIONS)
        amplitude = dialog.findChild(widgets.AmplitudeDbPanel)
        amplitude.reference_mode.setCurrentIndex(amplitude.reference_mode.findData(conversion.DBReference.FIXED))
        amplitude.reference.setText("8")
        dialog.full_complex.setChecked(False)
        dialog.operation.setCurrentIndex(dialog.operation.findData(conversion.Conversion.POWER_DB))
        power = dialog.findChild(widgets.PowerDbPanel)
        self.assertEqual(power.reference_mode.currentData(), conversion.DBReference.PEAK)
        emitted = []
        dialog.generate_requested.connect(lambda options, name: emitted.append(options))
        dialog.full_complex.setChecked(True)
        dialog.generate.click()
        self.assertEqual((emitted[0].reference, emitted[0].full_complex), (8.0, True))

    def test_phase_input_endpoint_option(self) -> None:
        doc = model.Document(Path("mixed.npy"), np.array([0, 2*np.pi], dtype=np.float32))
        op = conversion.Conversion.PHASE_TO_UNIT
        dialog = dialogs.DataConversionDialog(doc, model.default_selection(doc), "mixed", initial_operation=op)
        self.addCleanup(dialog.close)
        options = []
        dialog.generate_requested.connect(lambda value, name: options.append(value))
        dialog.generate.click()
        field, _ = conversion.convert_values(doc.array, options[-1])
        np.testing.assert_array_equal(field, [1, 1])
        dialog.findChild(widgets.PhaseToUnitPanel).both_endpoints.click()
        dialog.generate.click()
        with self.assertRaisesRegex(ValueError, "outside"):
            conversion.convert_values(doc.array, options[-1])

    def test_inverse_phase_reads_full_complex_source_from_every_display_channel(self) -> None:
        angles = np.array([.4, 1.8, 3.5, 5.7])
        doc = model.Document(Path("unit.npy"), np.exp(1j * angles))
        operation = conversion.Conversion.UNIT_TO_PHASE
        for component in model.Component:
            with self.subTest(component=component):
                selection = replace(model.default_selection(doc), component=component)
                dialog = dialogs.DataConversionDialog(doc, selection, "unit", full_complex=False,
                                                      initial_operation=operation)
                self.addCleanup(dialog.close)
                self.assertEqual(dialog.operation.currentData(), operation)
                emitted = []
                dialog.generate_requested.connect(lambda options, name: emitted.append(options))
                dialog.generate.click()
                self.assertTrue(emitted[0].full_complex)
                result = conversion.run_conversion(doc, selection, model.Crop(), model.Limits(), emitted[0], "unit")
                np.testing.assert_allclose(result.document.array, angles)

    def test_percentile_clip_accepts_only_ordered_ranks(self) -> None:
        doc = model.Document(Path("signal.npy"), np.arange(20))
        operation = conversion.Conversion.PERCENTILE_CLIP
        dialog = dialogs.DataConversionDialog(doc, model.default_selection(doc), "signal", initial_operation=operation)
        self.addCleanup(dialog.close)
        panel = dialog.findChild(widgets.PercentileClipPanel)
        self.assertEqual(panel.percentiles(), (1, 99))
        emitted = []
        dialog.generate_requested.connect(lambda options, name: emitted.append(options))
        panel.lower_percentile.setValue(99)
        with patch.object(QtWidgets.QMessageBox, "warning") as warning:
            dialog.generate.click()
            warning.assert_called_once()
        self.assertFalse(emitted)
        panel.lower_percentile.setValue(2.5)
        dialog.generate.click()
        self.assertEqual((emitted[0].operation, emitted[0].clip_percentiles), (operation, (2.5, 99)))
