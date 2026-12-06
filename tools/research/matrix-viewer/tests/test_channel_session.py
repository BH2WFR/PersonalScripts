"""Check editing focus, plotted sources and persisted view settings without Qt."""

from dataclasses import replace
from importlib import import_module
from pathlib import Path
import unittest

import numpy as np

from test_data_model import model

sessions = import_module("personal_matrix_viewer.core.channel_session")
workspace = import_module("personal_matrix_viewer.core.workspace")


class ChannelSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        matrix = model.Document(Path("a.npy"), np.arange(30).reshape(5, 6))
        signal = model.Document(Path("signal.npy"), np.arange(6))
        self.first, self.second, self.signal = [
            workspace.MatrixEntry(uid, doc, model.default_selection(doc), "blue", visible=uid == 1)
            for uid, doc in enumerate((matrix, replace(matrix, path=Path("b.npy")), signal), 1)
        ]
        self.session = sessions.ChannelSession([self.first, self.second, self.signal])
        self.session.activate(self.first)

    def test_channel_switch_restores_crop_slice_and_style(self) -> None:
        default = workspace.PlotPresentation(
            slice_direction=0, slice_index=0, slice_selected=False, slice_auto_y=True,
            slice_style="Raised curve", slice_lift=1., slice_opacity=65, slice_colors=("red", "red"),
            signal_grid=True, derivative_grid=True, image_equal_xy=None, signal_equal_xy=False,
            derivative_equal_xy=False, material_color="green", light_offset=(0., 0., 1.),
            mesh_lines=(False, False), parallel=False, axis_scale=(1., 1., 1.), equal_xy=True, z_range=None)
        cropped = model.Crop(x_start=1, x_end=4, y_start=2, y_end=4)
        bounds = model.Limits(2, 20)
        self.session.switch_presentation(self.first, default, default)
        edits = sessions.ChannelEdits({"colormap": "magma"}, cropped, self.first.selection, bounds)
        row_three = replace(default, slice_index=3, slice_selected=True)
        self.session.activate(self.second, edits=edits, invalidate_previous=True)
        self.assertEqual(self.session.switch_presentation(self.second, row_three, default), default)
        self.session.activate(self.first)
        self.assertEqual(self.session.switch_presentation(self.first, default, default), row_three)
        active = self.session.entry()
        self.assertIs(active, self.first)
        self.assertEqual((active.crop, active.limits, active.settings), (cropped, bounds, {"colormap": "magma"}))
        self.assertEqual((self.second.crop, self.second.settings), (model.Crop(), {}))
        self.assertEqual(self.first.revision, 1)

    def test_overlay_focus_and_plot_checkboxes_are_independent(self) -> None:
        self.session.multiple = True
        self.assertIsNone(self.session.set_checked(self.second, True))
        self.session.activate(self.signal)
        self.assertEqual([e.uid for e in self.session.entries if e.visible], [1, 2])
        self.assertTrue(self.session.is_overlay())
        self.assertIsNotNone(self.session.set_checked(self.signal, True))
        self.assertIs(self.session.entry(), self.signal)
        self.assertFalse(self.signal.visible)
        self.assertIs(self.session.single_target(), self.first)
        self.session.multiple = False
        self.session.show_only(self.second)
        self.assertEqual([e.uid for e in self.session.entries if e.visible], [2])
        self.assertEqual(self.session.reference_uid, 2)
        self.assertFalse(self.session.is_overlay())

    def test_closing_source_removes_all_its_channels_and_selects_neighbor(self) -> None:
        hidden = replace(self.first, uid=4, matrix_uid=1, visible=False)
        self.session.entries.insert(1, hidden)
        self.session.reference_uid = self.first.uid
        closed = self.session.close_sources({1})
        self.assertEqual([e.uid for e in self.session.entries], [2, 3])
        self.assertIs(closed.replacement, self.second)
        self.assertEqual(self.session.reference_uid, self.second.uid)
        self.assertTrue(self.second.visible)
        self.assertFalse(self.session.close_sources({1}).changed)
        self.session.activate(self.second)
        self.session.close_sources({2, 3})
        self.assertIsNone(self.session.active_uid)
        self.assertIsNone(self.session.reference_uid)

    def test_switch_commits_changed_axis_before_selecting_merged_row(self) -> None:
        doc = self.first.document
        by_column = model.default_selection(doc, model.ViewMode.SIGNAL, channel_axis=1)
        self.first.selection = by_column
        self.session.expand_channels(self.first)
        members = self.session.groups()[self.first.uid]
        self.assertEqual(len(members), doc.array.shape[1])
        self.assertEqual(len({e.uid for e in self.session.entries}), len(self.session.entries))
        clicked = members[-1]
        self.session.reference_uid = clicked.uid
        edits = sessions.ChannelEdits({"colormap": "magma"}, model.Crop(), model.default_selection(doc), None)
        resolved = self.session.activate(clicked, edits=edits, exclusive=True)
        self.assertIs(resolved, self.first)
        self.assertIs(self.session.entry(), resolved)
        self.assertEqual(self.session.groups()[self.first.uid], [resolved])
        self.assertEqual([e.uid for e in self.session.entries if e.visible], [resolved.uid])
        self.assertEqual(self.session.reference_uid, resolved.uid)
        self.assertEqual(resolved.settings["colormap"], "magma")

    def test_snapshot_ids_survive_clear_and_cannot_alias_a_late_result(self) -> None:
        session = sessions.ChannelSession()
        session.import_snapshot((self.first, self.signal))
        session.clear()
        self.assertGreater(session.new_uid(), self.signal.uid)

    def test_invalid_drafts_preserve_interpretation_and_applied_bounds(self) -> None:
        original = self.first.selection
        self.first.limits = model.Limits(-1, 1)
        self.assertFalse(self.session.save(self.first, sessions.ChannelEdits({"filter_low": "-"}, model.Crop(), None, None)))
        self.assertIs(self.first.selection, original)
        self.assertEqual(self.first.limits, model.Limits(-1, 1))
