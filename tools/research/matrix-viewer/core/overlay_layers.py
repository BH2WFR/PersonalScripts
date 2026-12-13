"""Build aligned overlay geometry and styles from prepared channels without Qt."""

from collections.abc import Sequence

from .coordinates import AxisMap
from .data_model import ViewMode
from .render_style import (DEFAULT_DASH_SCALE, DEFAULT_LINE_WIDTH, DEFAULT_POINT_SIZE, CurveStyle,
                           ImageStyle, JumpMode, LineStyle, MaterialProperties, PointShape, SurfaceStyle)
from .value_markers import DEFAULT_MARKER_SIZE, MarkerStyle
from .workspace import (Alignment, MatrixEntry, RenderLayer, align_axis, coordinate_bounds,
                        family, height_bounds, overlay_auto_height)


def build_overlay_layers(visible: Sequence[MatrixEntry], reference: MatrixEntry) -> tuple[RenderLayer, ...]:
    """Map prepared channels with effective styles to the reference's XY and height coordinates."""
    if reference.frame is None:
        return ()
    rx, ry = coordinate_bounds(reference.frame)
    auto_height = overlay_auto_height(visible, reference)
    reference_height = auto_height if reference.settings.get("auto_height", True) else float(reference.settings.get("height_scale", 1))
    align_heights = family(reference.selection.mode) != ViewMode.SIGNAL and any(
        entry.uid != reference.uid and entry.align_z != Alignment.ORIGINAL for entry in visible)
    rz = height_bounds(reference.frame, reference_height) if align_heights else (0.0, 0.0)
    layers: list[RenderLayer] = []
    for entry in visible:
        frame = entry.frame
        assert frame is not None
        x, y = coordinate_bounds(frame)
        own_reference = entry.uid == reference.uid
        height = auto_height if entry.settings.get("auto_height", True) else float(entry.settings.get("height_scale", 1))
        z = (align_axis(height_bounds(frame, height), rz, entry.align_z)
             if align_heights and not own_reference and entry.align_z != Alignment.ORIGINAL else AxisMap())
        jump = JumpMode(int(entry.settings.get("jump_mode", JumpMode.GAPS_ONLY)))
        threshold = jump.threshold(float(entry.settings.get("jump_threshold", 1)))
        layers.append(RenderLayer(entry.uid, entry.channel_label, frame, entry.color, entry.opacity,
            align_axis(x, rx, Alignment.ORIGINAL if own_reference else entry.align_x),
            align_axis(y, ry, Alignment.ORIGINAL if own_reference else entry.align_y),
            height,
            float(entry.settings.get("point_size", DEFAULT_POINT_SIZE)), str(entry.settings.get("clip_color", "#ff0000")), threshold,
            (id(entry.document.array), entry.selection, frame.x_start, frame.y_start, frame.scalar.shape, frame.value_limits), z,
            MarkerStyle(bool(entry.settings.get("show_nonfinite", False)),
                        bool(entry.settings.get("highlight_clipped", True)),
                        str(entry.settings.get("nonfinite_positive_color", "#0000ff")),
                        str(entry.settings.get("nonfinite_negative_color", "#00ff00")),
                        str(entry.settings.get("nonfinite_nan_color", "#ff00ff")),
                        float(entry.settings.get("nonfinite_size", DEFAULT_MARKER_SIZE))),
            image_style=ImageStyle(str(entry.settings.get("image_style", ImageStyle.IMAGE))),
            image_point_size=float(entry.settings.get("image_point_size", DEFAULT_POINT_SIZE)),
            surface_style=SurfaceStyle(str(entry.settings.get("surface_style", SurfaceStyle.SURFACE))),
            material_color=entry.presentation.material_color if entry.presentation is not None else None,
            material_properties=entry.presentation.material_properties if entry.presentation else MaterialProperties(),
            profile_point_size=float(entry.settings.get("profile_point_size", DEFAULT_POINT_SIZE)),
            profile_line_width=float(entry.settings.get("profile_line_width", DEFAULT_LINE_WIDTH)),
            profile_curve_style=CurveStyle(int(entry.settings.get("curve_style", CurveStyle.LINE))),
            profile_line_style=LineStyle(int(entry.settings.get("profile_line_style", LineStyle.SOLID))),
            profile_dash_scale=float(entry.settings.get("profile_dash_scale", DEFAULT_DASH_SCALE)),
            profile_point_shape=PointShape(str(entry.settings.get("profile_point_shape", PointShape.CIRCLE)))))
    return tuple(layers)
