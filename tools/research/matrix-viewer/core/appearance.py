"""Ownership of shared view styles and the channel settings retained on switches."""

from collections.abc import Mapping
from enum import IntEnum

from .workspace import Setting


class AppearancePage(IntEnum):
    """Stable pages for dimension-specific and shared appearance settings."""

    SIGNAL = 0
    IMAGE = 1
    SURFACE = 2
    COLORS = 3
    MARKERS = 4


PROFILE_SIZE_SETTINGS: tuple[str, ...] = ("profile_point_size", "profile_line_width")
APPEARANCE_SETTINGS: dict[AppearancePage, tuple[str, ...]] = {
    AppearancePage.SIGNAL: ("curve_style", "profile_point_size", "profile_line_width", "profile_line_style",
                            "profile_dash_scale", "profile_point_shape"),
    AppearancePage.IMAGE: ("image_style", "image_point_size"),
    AppearancePage.SURFACE: (),  # SurfaceState scopes style and size by interpretation.
    AppearancePage.COLORS: ("curve_color", "colormap", "color_axis", "clip_color", "nonfinite_positive_color",
                            "nonfinite_negative_color", "nonfinite_nan_color"),
    AppearancePage.MARKERS: ("show_nonfinite", "highlight_clipped", "nonfinite_size"),
}


class ChannelAppearance:
    """One window's shared styles. Each channel retains its own values beneath active locks."""

    def __init__(self, defaults: Mapping[str, Setting]) -> None:
        self.single = True
        self.values = {name: defaults[name] for names in APPEARANCE_SETTINGS.values() for name in names}
        self.profile_sizes = {name: defaults[name] for name in PROFILE_SIZE_SETTINGS}

    def active_keys(self, checked: set[AppearancePage]) -> set[str]:
        """Select the checked style groups applicable to the current display mode."""
        pages = checked if self.single else checked - {AppearancePage.COLORS, AppearancePage.SIGNAL}
        return {name for page in pages for name in APPEARANCE_SETTINGS[page]}

    def enter_mode(self, multiple: bool, profile: Mapping[str, Setting]) -> None:
        """Initialize shared line and point sizes when entering overlay mode."""
        if multiple:
            self.profile_sizes.update({name: profile[name] for name in PROFILE_SIZE_SETTINGS})
        self.single = not multiple

    def capture(self, live: Mapping[str, Setting], checked: set[AppearancePage]) -> None:
        """Capture edits to settings shared by the currently visible channels."""
        self.values.update({key: live[key] for key in self.active_keys(checked)})
        if not self.single:
            self.profile_sizes.update({key: live[key] for key in PROFILE_SIZE_SETTINGS})

    def effective(self, local: Mapping[str, Setting], checked: set[AppearancePage]) -> dict[str, Setting]:
        """Apply shared appearance to a copy for display or for an independent window."""
        effective = dict(local)
        effective.update({key: self.values[key] for key in self.active_keys(checked)})
        if not self.single:
            effective.update(self.profile_sizes)
        return effective

    def retained(self, live: Mapping[str, Setting], local: Mapping[str, Setting],
                 defaults: Mapping[str, Setting], checked: set[AppearancePage]) -> dict[str, Setting]:
        """Save edited values while keeping each channel's original styles beneath shared ones."""
        saved = dict(live)
        keys = self.active_keys(checked)
        if not self.single:
            keys.update(PROFILE_SIZE_SETTINGS)
        saved.update({key: local.get(key, defaults[key]) for key in keys})
        return saved
