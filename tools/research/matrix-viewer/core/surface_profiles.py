"""Immutable 3D settings for height fields and XYZ geometry, independent of Qt and VTK."""

from dataclasses import asdict, dataclass, replace
from enum import StrEnum
import math
import re
from typing import Self

from .data_model import ViewMode
from .render_style import (MAX_HIGHLIGHT_INTENSITY, MAX_LIGHT_INTENSITY, LightLevels,
                           DEFAULT_POINT_SIZE, MAX_POINT_SIZE, MIN_POINT_SIZE, FaceEdges,
                           LightSource, MaterialProperties, SurfaceColoring, SurfaceStyle)


def _initial_offset() -> tuple[float, float, float]:
    x, y, z = 0.8, 0.25, 1.2
    scale = 0.52 / math.hypot(x, y, z)
    return x * scale, y * scale, z * scale


DEFAULT_LIGHT_OFFSET = _initial_offset()


def _choice[T: StrEnum](value: object, default: T) -> T:
    return type(default).__members__.get(value, default) if isinstance(value, str) else default


def _rgb(value: object) -> str | None:
    return value.lower() if isinstance(value, str) and re.fullmatch("#[a-fA-F0-9]{6}", value) else None


def _number(value: object, low: float, high: float, default: float) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high:
        return float(value)
    return default


@dataclass(frozen=True, slots=True)
class SurfaceProfile:
    """Rendering defaults. Light displacement is relative to the displayed scene diagonal."""

    background: str = "#ffffff"
    coloring: SurfaceColoring = SurfaceColoring.SCALAR
    light_source: LightSource = LightSource.POINT
    light_levels: LightLevels = LightLevels()
    light_offset: tuple[float, float, float] = DEFAULT_LIGHT_OFFSET
    material_color: str | None = None
    material_properties: MaterialProperties = MaterialProperties()
    face_edges: FaceEdges = FaceEdges.OFF
    lines_unlit: bool = True
    lines_glossy: bool | None = None
    parallel: bool = False
    style: SurfaceStyle = SurfaceStyle.SURFACE
    point_size: float = DEFAULT_POINT_SIZE

    def with_light(self, scene: "SurfaceProfile") -> Self:
        """Use the scene's lighting without replacing an entry's material."""
        return replace(self, light_source=scene.light_source, light_levels=scene.light_levels,
                       light_offset=scene.light_offset)

    def effective_coloring(self, *, colored: bool, overlay: bool) -> SurfaceColoring:
        """Resolve unsupported choices without overwriting the user's preferred mode."""
        if self.coloring == SurfaceColoring.ORIGINAL and not colored:
            return SurfaceColoring.GLOSSY
        if overlay and self.coloring == SurfaceColoring.SCALAR_GLOSSY:
            return SurfaceColoring.GLOSSY
        return self.coloring

    def to_settings(self) -> dict[str, object]:
        """Use stable enum names and plain YAML scalars, independent of UI labels."""
        saved = asdict(self)
        # A material belongs to an open entry and never becomes a file preference.
        del saved["material_color"], saved["material_properties"]
        return {**saved, "coloring": self.coloring.name, "light_source": self.light_source.name,
                "face_edges": self.face_edges.name, "style": self.style.name, "light_offset": list(self.light_offset)}

    def restored(self, raw: object) -> Self:
        """Retain valid edits when individual fields are missing or damaged."""
        if not isinstance(raw, dict):
            return self
        offset = raw.get("light_offset")
        position = self.light_offset
        if (isinstance(offset, list) and len(offset) == 3 and any(offset)
                and all(type(v) in (int, float) and -1e12 <= v <= 1e12 for v in offset)):
            position = float(offset[0]), float(offset[1]), float(offset[2])
        levels = self.light_levels
        gains = raw.get("light_levels")
        if isinstance(gains, dict):
            levels = LightLevels(
                diffuse=_number(gains.get("diffuse"), 0, MAX_LIGHT_INTENSITY, levels.diffuse),
                specular=_number(gains.get("specular"), 0, MAX_HIGHLIGHT_INTENSITY, levels.specular),
                fill=_number(gains.get("fill"), 0, MAX_LIGHT_INTENSITY, levels.fill),
                ambient=_number(gains.get("ambient"), 0, MAX_LIGHT_INTENSITY, levels.ambient))
        elif "light_intensity" in raw:
            # The old slider scaled everything except the ambient floor.
            gain = _number(raw["light_intensity"], 0, MAX_LIGHT_INTENSITY, 1.)
            levels = LightLevels(diffuse=gain, specular=gain, fill=gain)
        glossy_lines = raw.get("lines_glossy")
        return replace(self, background=_rgb(raw.get("background")) or self.background,
                       coloring=_choice(raw.get("coloring"), self.coloring),
                       light_source=_choice(raw.get("light_source"), self.light_source),
                       light_levels=levels,
                       light_offset=position, face_edges=_choice(raw.get("face_edges"), self.face_edges),
                       lines_unlit=raw.get("lines_unlit") is not False,
                       lines_glossy=glossy_lines if isinstance(glossy_lines, bool) else None,
                       parallel=raw.get("parallel") is True, style=_choice(raw.get("style"), self.style),
                       point_size=_number(raw.get("point_size"), MIN_POINT_SIZE, MAX_POINT_SIZE, self.point_size))


SURFACE_DEFAULTS = {
    ViewMode.MATRIX: SurfaceProfile(),
    ViewMode.POINTS: SurfaceProfile(background="#333366", coloring=SurfaceColoring.GLOSSY),
}


def load_profiles(saved: dict[str, object]) -> dict[ViewMode, SurfaceProfile]:
    """Seed both families from an explicitly customized legacy canvas color."""
    legacy = _rgb(saved.get("surface_background"))
    profiles = {}
    for mode, default in SURFACE_DEFAULTS.items():
        if legacy and legacy != "#c0c0c0":
            default = replace(default, background=legacy)
        profile = default.restored(saved.get(f"surface_{mode.value}"))
        if mode == ViewMode.MATRIX and profile.coloring == SurfaceColoring.ORIGINAL:
            profile = replace(profile, coloring=default.coloring)
        profiles[mode] = profile
    return profiles
