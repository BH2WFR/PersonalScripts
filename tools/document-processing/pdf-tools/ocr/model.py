"""Validated OCR settings and normalized, serializable recognition results."""

from dataclasses import asdict, dataclass, replace
import math
from typing import Any, Literal

from .models import EXTENSIONS

LANGUAGES = ("chinese", "english", "japanese", *EXTENSIONS)
LANGUAGE_LABELS = {"chinese": "Chinese", "english": "English", "japanese": "Japanese",
                   **{key: title for key, (title, _) in EXTENSIONS.items()}}
AngleMode = Literal["off", "limited", "full"]
MANUAL_ANGLE_LIMIT = 30.
RECOGNITION_MAX_PIXELS = 24_000_000


@dataclass(frozen=True)
class Settings:
    """Recognition settings; preview appearance and ignored pages are independent."""

    languages: tuple[str, ...] = ("chinese", "english")
    dpi: int = 300
    side: int = 1600
    threads: int = 4
    threshold: float = .3
    box_threshold: float = .4
    unclip: float = 1.6
    score: float = .1
    angle: AngleMode = "limited"
    tiled: bool = False
    tile_size: int = 1600
    tile_overlap: int = 20
    english_characters: bool = False
    margin_x: float = 0.
    margin_y: float = 0.
    grayscale: bool = False
    contrast: str = "off"
    contrast_clip: float = 2.
    denoise: str = "off"
    text_grouping: Literal["body", "paragraph", "line"] = "body"
    text_spacing: Literal["adaptive", "precise", "minimum"] = "minimum"
    height_tolerance: int = 20
    deskew: bool = False
    deskew_shift: bool = False
    deskew_method: Literal["matrix", "raster"] = "matrix"
    body_line_spacing: float = 3.5
    paragraph_line_spacing: float = 1.7
    body_indent: float = 3.
    paragraph_indent: float = .65
    min_column_gap: float = 4.
    max_direction_difference: float = 10.
    detect_tables: bool = True
    deskew_min_angle: float = .05
    deskew_max_angle: float = 12.
    deskew_min_lines: int = 3
    deskew_tolerance: float = .7
    deskew_agreement: int = 65
    deskew_exclude_regions: bool = True
    show_deskew_analysis: bool = False

    def __post_init__(self) -> None:
        if (not isinstance(self.languages, tuple) or not self.languages
                or any(language not in LANGUAGES for language in self.languages)
                or len(set(self.languages)) != len(self.languages)):
            raise ValueError("Select at least one supported recognition language, without duplicates.")
        object.__setattr__(self, "languages", tuple(language for language in LANGUAGES if language in self.languages))
        for name, low, high in (("dpi", 72, 600), ("side", 320, 4096), ("threads", 1, 32),
                                ("tile_size", 512, 4096), ("tile_overlap", 10, 50),
                                ("deskew_min_lines", 2, 20), ("deskew_agreement", 50, 100)):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{name} must be an integer from {low} to {high}.")
        for name, low, high in (("threshold", .01, .99), ("box_threshold", .01, .99),
                                ("unclip", 1., 3.), ("score", 0., 1.),
                                ("margin_x", -40., 50.), ("margin_y", -40., 50.), ("contrast_clip", 1., 8.),
                                ("body_line_spacing", 1., 6.), ("paragraph_line_spacing", 1., 6.),
                                ("body_indent", 0., 5.), ("paragraph_indent", 0., 5.),
                                ("min_column_gap", 1., 12.), ("max_direction_difference", 1., 30.),
                                ("deskew_min_angle", 0., 2.), ("deskew_max_angle", 1., 30.),
                                ("deskew_tolerance", .1, 3.)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"{name} must be from {low} to {high}.")
        if self.angle not in ("off", "limited", "full"):
            raise ValueError("Unknown text orientation mode.")
        if self.deskew_min_angle > self.deskew_max_angle:
            raise ValueError("Minimum skew angle cannot exceed maximum skew angle.")
        for name in ("tiled", "english_characters", "grayscale", "deskew", "deskew_shift",
                     "detect_tables", "deskew_exclude_regions", "show_deskew_analysis"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a boolean.")
        if self.contrast not in ("off", "auto", "local") or self.denoise not in ("off", "median", "bilateral"):
            raise ValueError("Unknown preprocessing mode.")
        if self.text_grouping not in ("body", "paragraph", "line") or self.text_spacing not in (
            "adaptive", "precise", "minimum"
        ):
            raise ValueError("Unknown PDF text layout mode.")
        if type(self.height_tolerance) is not int or not 0 <= self.height_tolerance <= 50:
            raise ValueError("Text height tolerance must be an integer from 0 to 50.")
        if self.deskew_method not in ("matrix", "raster"):
            raise ValueError("Unknown page deskew method.")

    def for_recognition(self) -> "Settings":
        """Exclude PDF text layout and margins from inference/cache comparisons."""
        return Settings(languages=self.languages, dpi=self.dpi, side=self.side, threads=self.threads,
                        threshold=self.threshold, box_threshold=self.box_threshold, unclip=self.unclip,
                        score=self.score, angle=self.angle, tiled=self.tiled, tile_size=self.tile_size,
                        tile_overlap=self.tile_overlap, english_characters=self.english_characters,
                        grayscale=self.grayscale, contrast=self.contrast, contrast_clip=self.contrast_clip,
                        denoise=self.denoise)

    def deskew_key(self) -> tuple:
        """Identify settings affecting the preview background and analysis geometry."""
        return (self.deskew_method, self.deskew_shift, self.deskew_min_angle,
                self.deskew_max_angle, self.deskew_min_lines, self.deskew_tolerance, self.deskew_agreement,
                self.deskew_exclude_regions, self.show_deskew_analysis)

    def to_data(self) -> dict[str, Any]:
        """Return settings suitable for preferences and the worker protocol."""
        return {**asdict(self), "languages": list(self.languages)}

    def recognition_models(self) -> tuple[str, ...]:
        """Select only the shared and extension pipelines requested by the language list."""
        extensions = tuple(key for key in EXTENSIONS if key in self.languages)
        cjk = bool({"chinese", "japanese"}.intersection(self.languages)) or not extensions
        # Preserve Korean/English's single-model behavior. Other scripts keep an
        # English pipeline when explicitly selected rather than assuming coverage.
        cjk |= "english" in self.languages and extensions != ("korean",)
        return (("cjk",) if cjk else ()) + extensions

    @classmethod
    def from_data(cls, data: dict[str, Any]) -> "Settings":
        """Validate settings, rejecting unknown keys instead of silently ignoring them."""
        values = dict(data)
        # Older builds offered a destructive conversion during deskew.
        values.pop("deskew_binary", None)
        if isinstance(values.get("angle"), bool):
            values["angle"] = "full" if values["angle"] else "off"
        legacy = values.pop("language", None)
        if "languages" not in values and legacy is not None:
            presets = {"cjk": ("chinese", "english"), "korean": ("english", "korean"), "mixed": ("chinese", "english", "japanese", "korean")}
            if not isinstance(legacy, str) or legacy not in presets:
                raise ValueError("Unknown recognition language.")
            values["languages"] = presets[legacy]
        if "languages" in values:
            if not isinstance(values["languages"], (list, tuple)):
                raise ValueError("Recognition languages must be a list.")
            values["languages"] = tuple(values["languages"])
        return cls(**values)


@dataclass(frozen=True)
class Token:
    """Recognized word/character, with TL/TR/BR/BL corners in rotated-page fractions."""

    text: str
    quad: tuple[tuple[float, float], ...]
    score: float


@dataclass(frozen=True)
class Result:
    """Text and anchors only; never retains page pixels or inference tensors."""

    text: str
    tokens: tuple[Token, ...]
    line_lengths: tuple[int, ...] = ()

    def to_data(self) -> dict[str, Any]:
        """Return a JSON-safe page result."""
        return asdict(self)

    @classmethod
    def from_data(cls, data: dict[str, Any]) -> "Result":
        """Reconstruct a result received from the local worker."""
        return cls(str(data["text"]), tuple(Token(str(t["text"]),
            tuple((float(x), float(y)) for x, y in t["quad"]), float(t["score"])) for t in data["tokens"]),
            tuple(int(length) for length in data.get("line_lengths", ())))


def adjusted_result(result: Result, settings: Settings) -> Result:
    """Expand each anchor along its own axes; percentages apply to each side.

    Positive margins enlarge anchors; negative margins shrink them. Cached OCR
    geometry stays unchanged, and the same adjustment serves previews and export.
    """
    if settings.margin_x == 0 and settings.margin_y == 0:
        return result
    tokens: list[Token] = []
    for token in result.tokens:
        p0, p1, p2, p3 = token.quad
        u = tuple((p1[i] - p0[i] + p2[i] - p3[i]) * settings.margin_x / 200 for i in range(2))
        v = tuple((p3[i] - p0[i] + p2[i] - p1[i]) * settings.margin_y / 200 for i in range(2))
        quad = tuple((p[0] + sx * u[0] + sy * v[0], p[1] + sx * u[1] + sy * v[1])
                     for p, sx, sy in ((p0, -1, -1), (p1, 1, -1), (p2, 1, 1), (p3, -1, 1)))
        tokens.append(replace(token, quad=quad))
    return replace(result, tokens=tuple(tokens))
