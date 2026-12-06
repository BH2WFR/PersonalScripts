"""Regression tests for channel settings across display modes and appearance locks."""

import importlib
import unittest

from test_data_model import PACKAGE  # Initializes the viewer's private package alias.

appearance = importlib.import_module("personal_matrix_viewer.core.appearance")


class ChannelAppearanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.defaults = {key: 1 for names in appearance.APPEARANCE_SETTINGS.values() for key in names}
        self.state = appearance.ChannelAppearance(self.defaults)

    def test_unlock_restores_channel_color_and_keeps_unlocked_edits(self) -> None:
        locked = {appearance.AppearancePage.COLORS}
        local = dict(self.defaults, colormap="gray", profile_index=4)
        live = dict(local, colormap="inferno", profile_index=8)
        self.state.capture(live, locked)
        saved = self.state.retained(live, local, self.defaults, locked)
        self.assertEqual(self.state.effective(saved, locked)["colormap"], "inferno")
        self.assertEqual(self.state.effective(saved, set())["colormap"], "gray")
        self.assertEqual(saved["profile_index"], 8)
        self.assertEqual(local["profile_index"], 4)

    def test_overlay_shares_sizes_but_keeps_each_channel_style_and_color(self) -> None:
        locks = set(appearance.AppearancePage)
        first = dict(self.defaults, profile_line_width=2, profile_point_size=3,
                     profile_line_style="solid", curve_color="red")
        second = dict(first, profile_line_width=4, profile_point_size=6,
                      profile_line_style="dashed", curve_color="blue")
        self.state.enter_mode(True, first)
        live = self.state.effective(second, locks)
        self.assertEqual((live["profile_line_width"], live["profile_point_size"]), (2, 3))
        self.assertEqual((live["profile_line_style"], live["curve_color"]), ("dashed", "blue"))
        live.update(profile_line_width=5, curve_color="green")
        self.state.capture(live, locks)
        self.assertEqual(self.state.effective(first, locks)["profile_line_width"], 5)
        saved = self.state.retained(live, second, self.defaults, locks)
        self.state.enter_mode(False, {})
        self.assertEqual(self.state.effective(saved, set())["profile_line_width"], 4)
        self.assertEqual(saved["curve_color"], "green")
