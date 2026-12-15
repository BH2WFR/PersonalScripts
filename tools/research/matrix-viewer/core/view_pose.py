"""Portable plot framing and camera poses in displayed coordinates, without Qt or VTK."""

from dataclasses import asdict, dataclass, replace
import json
import math
from typing import Self

type Vector = tuple[float, ...]
type Bounds = tuple[tuple[float, float], ...]
type XYZ = tuple[float, float, float]

_FORMAT = "matrix-viewer/view/1"


def _finite(values: Vector) -> bool:
    return all(math.isfinite(v) for v in values)


def _vector(value: object, size: int) -> Vector:
    if not isinstance(value, list) or len(value) != size or not all(type(v) in (float, int) for v in value):
        raise ValueError("Incorrect number or type of coordinates.")
    return tuple(map(float, value))


@dataclass(frozen=True, slots=True)
class Reference:
    """Data center and full axis lengths, or one bounding diagonal for a 3D scene."""

    center: Vector
    size: Vector

    @classmethod
    def from_bounds(cls, bounds: Bounds) -> Self:
        """Use a unit span for a point with no measurable extent."""
        lengths = tuple(hi - lo for lo, hi in bounds)
        center = tuple(lo + length / 2 for (lo, _), length in zip(bounds, lengths))
        size = (math.hypot(*lengths) or 1.,) if len(bounds) == 3 else tuple(length or 1. for length in lengths)
        return cls(center, size)


@dataclass(frozen=True, slots=True)
class CameraAngles:
    """Target-to-eye azimuth from +X toward +Y, elevation above XY and roll about the backward axis."""

    azimuth: float
    elevation: float
    roll: float
    distance: float
    parallel: bool

    @classmethod
    def from_eye(cls, target: Vector, eye: XYZ, parallel: bool, *, up: XYZ | None = None,
                 roll: float = 0.) -> Self:
        """Recover orientation, including at the poles where azimuth is arbitrary."""
        x, y, z = (a - b for a, b in zip(eye, target, strict=True))
        distance = math.hypot(x, y, z)
        if not math.isfinite(distance) or distance <= 0:
            raise ValueError("Camera position must differ from its target.")
        azimuth = math.atan2(y, x) if x or y else 0.
        elevation = math.atan2(z, math.hypot(x, y))
        angles = cls(math.degrees(azimuth), math.degrees(elevation), roll, distance, parallel)
        if up is None:
            return angles
        _, right, vertical = angles._basis()
        roll = math.atan2(-math.sumprod(up, right), math.sumprod(up, vertical))
        return replace(angles, roll=math.degrees(roll))

    def _basis(self) -> tuple[XYZ, XYZ, XYZ]:
        az, el = math.radians(self.azimuth), math.radians(self.elevation)
        c, s = math.cos(az), math.sin(az)
        h, v = (0. if abs(self.elevation) == 90 else math.cos(el)), math.sin(el)
        return (h * c, h * s, v), (-s, c, 0.), (-v * c, -v * s, h)

    def vectors(self, target: Vector) -> tuple[XYZ, XYZ]:
        """Return eye position and orthogonal up direction for the renderer."""
        backward, right, vertical = self._basis()
        angle = math.radians(self.roll)
        eye = tuple(target[i] + self.distance * backward[i] for i in range(3))
        up = tuple(math.cos(angle) * vertical[i] - math.sin(angle) * right[i] for i in range(3))
        return (eye[0], eye[1], eye[2]), (up[0], up[1], up[2])


@dataclass(frozen=True, slots=True)
class ViewPose:
    """A flat viewport or a camera. Zoom is full data extent divided by visible extent."""

    reference: Reference
    center: Vector
    zoom: Vector
    camera: CameraAngles | None = None

    def __post_init__(self) -> None:
        dims, scales = (3, 1) if self.camera else (2, 2)
        ref = self.reference
        if (len(ref.center) != dims or len(self.center) != dims or len(ref.size) != scales
                or len(self.zoom) != scales or not _finite(ref.center + self.center + ref.size + self.zoom)
                or min(ref.size + self.zoom) <= 0 or not _finite(self.spans) or min(self.spans) <= 0):
            raise ValueError("Enter finite coordinates and positive zoom factors.")
        if self.camera is not None:
            cam = self.camera
            if (not _finite((cam.azimuth, cam.elevation, cam.roll, cam.distance)) or cam.distance <= 0
                    or not -90 <= cam.elevation <= 90):
                raise ValueError("Use finite angles, elevation from −90° to 90° and a positive distance.")
            eye, _ = cam.vectors(self.center)
            if not _finite(eye) or eye == self.center:
                raise ValueError("The camera position cannot be represented at this distance.")
        elif any(not _finite((lo, hi, hi - lo)) or lo >= hi for lo, hi in self.ranges()):
            raise ValueError("The visible range is too small or too large for these coordinates.")

    @property
    def spans(self) -> Vector:
        """Visible axis widths, or the vertical span at the camera's focal plane."""
        return tuple(size / zoom for size, zoom in zip(self.reference.size, self.zoom, strict=True))

    @classmethod
    def from_plot(cls, reference: Reference, ranges: Bounds) -> Self:
        """Capture actual visible bounds, including any padding and aspect correction."""
        visible = Reference.from_bounds(ranges)
        return cls(reference, visible.center, tuple(size / span for size, span in zip(reference.size, visible.size)))

    def ranges(self) -> Bounds:
        """Return exact unpadded X/Y limits for a plot."""
        return tuple((c - width / 2, c + width / 2) for c, width in zip(self.center, self.spans, strict=True))

    def transfer(self, target: Reference, *, relative: bool) -> Self:
        """Preserve world framing, or scale pan and camera distance with the new data."""
        if len(target.center) != len(self.center):
            raise ValueError("A 3D camera and a flat plot cannot exchange view parameters.")
        if not relative:
            return replace(self, reference=target, zoom=tuple(size / span for size, span in zip(target.size, self.spans)))
        factors = tuple(new / old for new, old in zip(target.size, self.reference.size, strict=True))
        center = tuple(new + (c - old) * factors[0 if self.camera else i]
                       for i, (new, c, old) in enumerate(zip(target.center, self.center, self.reference.center)))
        camera = replace(self.camera, distance=self.camera.distance * factors[0]) if self.camera else None
        return replace(self, reference=target, center=center, camera=camera)

    def text(self) -> str:
        """Serialize full-precision editable numbers without any source data or paths."""
        return json.dumps({"format": _FORMAT, **asdict(self)}, allow_nan=False, indent=2)

    @classmethod
    def parse(cls, text: str) -> Self:
        """Validate clipboard input completely before changing a view."""
        try:
            if len(text) > 16384:
                raise ValueError
            data = json.loads(text)
            if not isinstance(data, dict) or data.get("format") != _FORMAT:
                raise ValueError
            cam = data["camera"]
            if cam is not None:
                if not isinstance(cam, dict) or type(cam["parallel"]) is not bool:
                    raise ValueError
                angles = _vector([cam[k] for k in ("azimuth", "elevation", "roll", "distance")], 4)
                cam = CameraAngles(angles[0], angles[1], angles[2], angles[3], cam["parallel"])
            dims, scales = (3, 1) if cam else (2, 2)
            ref = data["reference"]
            reference = Reference(_vector(ref["center"], dims), _vector(ref["size"], scales))
            return cls(reference, _vector(data["center"], dims), _vector(data["zoom"], scales), cam)
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
            raise ValueError("Invalid view parameters. Copy a view from Matrix Viewer first.") from exc
