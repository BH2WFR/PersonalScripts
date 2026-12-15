"""Resolve the displayed scene, channel materials and last-used 3D defaults without Qt."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from .data_model import ViewMode
from .surface_profiles import SURFACE_DEFAULTS, SurfaceProfile
from .workspace import MatrixEntry


@dataclass(frozen=True, slots=True)
class SurfaceScene:
    """Capabilities of visible geometry. No sample buffers are retained."""

    mode: ViewMode
    overlay: bool
    eligible: bool
    colored: bool
    faces: bool
    lines: bool
    colored_lines: bool


class SurfaceState:
    """Track independent matrix and XYZ styles without learning from passive switches.

    A family shares lighting across single-channel views. Overlay lights stay
    in their scene. Materials belong exclusively to the open channel.
    """

    def __init__(self) -> None:
        self.defaults = SURFACE_DEFAULTS.copy()
        self._overlays: dict[ViewMode, SurfaceProfile] = {}
        self.scene: SurfaceScene | None = None
        self._owner: MatrixEntry | None = None

    @property
    def mode(self) -> ViewMode:
        """Return the displayed family, independently of a hidden editing row."""
        return self.scene.mode if self.scene else ViewMode.MATRIX

    def clear(self) -> None:
        """Release the displayed entry and its buffers, keeping reusable settings."""
        self.scene = None
        self._owner = None

    def bind(self, shown: MatrixEntry | None, entries: Sequence[MatrixEntry], *,
             overlay: bool) -> SurfaceProfile | None:
        """Return a profile only when the scene owner or geometry capabilities change."""
        if shown is None or shown.selection.mode not in self.defaults:
            self.clear()
            return None
        mode = shown.selection.mode
        default = self.defaults[mode]
        members = (item for item in entries if item.visible) if overlay else (shown,)
        eligible = colored = faces = lines = colored_lines = False
        for item in members:
            if mode not in item.surface_profiles:
                item.surface_profile = default
            surface = item.frame.surface if item.frame else None
            if surface is None or not surface.glossy_eligible:
                continue
            eligible = True
            colored |= surface.has_model_colors
            faces |= surface.faces.size > 0
            lines |= surface.lines is not None and surface.lines.size > 0
            colored_lines |= surface.edge_colors is not None
        scene = SurfaceScene(mode, overlay, eligible, colored, faces, lines, colored_lines)
        owner = None if overlay else shown
        if self.scene == scene and self._owner is owner:
            return None
        self.scene, self._owner = scene, owner
        profile = self._overlays.setdefault(mode, default) if overlay else shown.surface_profile.with_light(default)
        coloring = profile.effective_coloring(colored=colored, overlay=overlay)
        return replace(profile, coloring=coloring, background=default.background)

    def effective(self, entry: MatrixEntry, *, shared: bool, overlay: bool = False) -> SurfaceProfile:
        """Combine local material, optional overlay lighting and the family style lock."""
        mode = entry.selection.mode
        default = self.defaults.get(mode, self.defaults[ViewMode.MATRIX])
        local = entry.surface_profiles.get(mode, default)
        scene = self._overlays.get(mode, local) if overlay else local.with_light(default)
        style = default if shared else local
        return replace(scene, background=default.background, material_color=local.material_color,
                       material_properties=local.material_properties, style=style.style, point_size=style.point_size)

    def edit(self, update: Callable[[SurfaceProfile], SurfaceProfile], *, layer: MatrixEntry | None = None,
             remember: bool = True) -> None:
        """Apply only explicitly edited fields to the correct channel and defaults."""
        if self.scene is None:
            return
        if self.scene.overlay and layer is None:
            self._overlays[self.mode] = update(self._overlays[self.mode])
            return
        entry = layer or self._owner
        if entry is None or not entry.visible:
            return
        entry.surface_profile = update(entry.surface_profile)
        if remember and not self.scene.overlay:
            self.defaults[self.mode] = update(self.defaults[self.mode])
