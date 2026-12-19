"""Validated per-profile settings for page rasterization."""

from dataclasses import asdict, dataclass, replace
from pathlib import Path
from uuid import uuid4
from enum import StrEnum
import re
from typing import Self, cast

from utils import Input

from ..common.image_stream import BitonalCodec, DEFAULT_FLATE_LEVEL, validate_bitonal_options
from ..common.protocol import Json

type Scalar = bool | int | float | str | None
DEFAULT_ID = "default"
SKIP_ID = "no-processing"
BUILTIN_IDS = frozenset((DEFAULT_ID, SKIP_ID))


def mapping(value: Json, label: str) -> dict[str, Json]:
    """Require a JSON object; raise ValueError with its field name otherwise."""
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object.")
    return value


def integer(value: Json, label: str, minimum: int = 0) -> int:
    """Require an integer, rejecting booleans and values below minimum."""
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}.")
    return value


def text_value(value: Json, label: str) -> str:
    """Require a nonempty string and return it stripped."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonempty string.")
    return value.strip()


def flag(value: Json, label: str) -> bool:
    """Require a JSON boolean rather than coercing strings or numbers."""
    if type(value) is not bool:
        raise ValueError(f"{label} must be true or false.")
    return value


MIN_DPI, MAX_DPI = 36, 1200
SCALES = (1, 1.5, 2, 3, 4)
SUBSAMPLING = ("4:4:4", "4:2:2", "4:2:0")


class ColorMode(StrEnum):
    RGB = "RGB"
    GRAY = "Grayscale"
    MONO = "Black and white"


class Reduction(StrEnum):
    LANCZOS = "Lanczos"
    AREA = "Area"
    BICUBIC = "Bicubic"


class Codec(StrEnum):
    JPEG = "JPEG"
    FLATE = "Flate"


@dataclass(frozen=True, slots=True)
class Config:
    """Render at dpi × scale before reducing to the original paper size."""

    dpi: int = 300
    scale: float = 2
    reduction: Reduction = Reduction.LANCZOS
    color: ColorMode = ColorMode.RGB
    background: str = "#ffffff"
    annotations: bool = True
    links: bool = False
    codec: Codec = Codec.JPEG
    quality: int = 95
    subsampling: str = SUBSAMPLING[0]
    threshold: int = 128
    binary_codec: BitonalCodec = BitonalCodec.SMALLEST
    flate_level: int = DEFAULT_FLATE_LEVEL

    def __post_init__(self) -> None:
        for value, label, low, high in ((self.dpi, "DPI", MIN_DPI, MAX_DPI),
                                        (self.quality, "JPEG quality", 1, 100),
                                        (self.threshold, "Threshold", 1, 255)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{label} must be an integer from {low} to {high}.")
        if type(self.scale) not in (int, float) or self.scale not in SCALES:
            raise ValueError("Invalid supersampling factor.")
        if not isinstance(self.background, str) or not re.fullmatch("#[0-9a-fA-F]{6}", self.background):
            raise ValueError("Background must be an RGB color in #RRGGBB format.")
        if type(self.annotations) is not bool or type(self.links) is not bool:
            raise ValueError("Annotation and link settings must be boolean.")
        if self.subsampling not in SUBSAMPLING:
            raise ValueError("Unknown JPEG subsampling.")
        if not isinstance(self.color, ColorMode) or not isinstance(self.reduction, Reduction) or not isinstance(self.codec, Codec):
            raise ValueError("Unknown color, resampling or compression method.")
        validate_bitonal_options(self.binary_codec, self.flate_level)

    def values(self) -> dict[str, Scalar]:
        """Return JSON-compatible settings."""
        return {key: value.value if isinstance(value, StrEnum) else value for key, value in asdict(self).items()}

    def preview_key(self) -> Self:
        """Link targets have no effect on the encoded page image."""
        return replace(self, links=False) if self.links else self

    @classmethod
    def from_values(cls, values: dict[str, Json]) -> Self:
        """Reject invalid enum values and unknown fields from the worker pipe."""
        options = {**cls().values(), **values}
        try:
            return cls(**{**options, "color": ColorMode(options["color"]), "codec": Codec(options["codec"]),
                          "binary_codec": BitonalCodec(options["binary_codec"]),
                          "reduction": Reduction(options["reduction"])})
        except TypeError as exc:
            raise ValueError(f"Invalid rasterizer profile: {exc}") from exc


@dataclass
class Profile:
    """Stable identity, editable label and a snapshot of processing settings."""

    id: str
    name: str
    config: Config


@dataclass
class Project:
    """Session with exactly one profile assignment per physical page."""

    source: Path
    page_count: int
    profiles: dict[str, Profile]
    assignments: list[str]
    current_page: int = 0
    show_original: bool = False
    auto_fit: bool = True

    @classmethod
    def create(cls, source: Path, page_count: int) -> Self:
        """Create a new session with the default profile on every page."""
        if page_count < 1:
            raise ValueError("The PDF has no pages.")
        config = Config()
        profiles = {key: Profile(key, key, config) for key in (DEFAULT_ID, SKIP_ID)}
        return cls(source.resolve(), page_count, profiles, [DEFAULT_ID] * page_count)

    def add_profile(self, name: str, source_id: str) -> str:
        """Add a named copy and return its ID; existing assignments do not change."""
        name = self._name(name)
        identity = uuid4().hex
        source_id = DEFAULT_ID if source_id == SKIP_ID else source_id
        self.profiles[identity] = Profile(identity, name, self.profiles[source_id].config)
        return identity

    def _name(self, name: str, current: str | None = None) -> str:
        name = text_value(name, "Profile name")
        if any(profile.id != current and profile.name.casefold() == name.casefold()
               for profile in self.profiles.values()):
            raise ValueError("A profile with that name already exists.")
        return name

    def rename(self, identity: str, name: str) -> None:
        """Rename a custom profile, preserving assignments; built-ins are fixed."""
        if identity in BUILTIN_IDS:
            raise ValueError("Built-in profiles cannot be renamed.")
        self.profiles[identity].name = self._name(name, identity)

    def remove(self, identity: str, replacement: str, indexes: tuple[int, ...]) -> None:
        """Reassign the indexed pages before removing their custom profile."""
        if identity in BUILTIN_IDS or identity == replacement or replacement not in self.profiles:
            raise ValueError("Select a custom profile and a valid replacement.")
        for index in indexes:
            self.assignments[index] = replacement
        del self.profiles[identity]

    def assign(self, identity: str, expression: str) -> tuple[int, ...]:
        """Atomically assign a profile to a validated physical-page expression."""
        if identity not in self.profiles:
            raise ValueError("Unknown profile.")
        pages = Input.parse_index_ranges(expression, item_count=self.page_count)
        if not pages:
            raise ValueError("Select at least one page: 1,2,5-10 or all; optionally append |odd or |even.")
        for index in pages:
            self.assignments[index] = identity
        return pages

    def preview_data(self) -> dict[str, Json]:
        """Send only the active settings, independent of the document length."""
        profile = self.profiles[self.assignments[self.current_page]]
        return {"pdf": str(self.source), "page_count": self.page_count, "index": self.current_page,
                "original": self.show_original or profile.id == SKIP_ID,
                "settings": cast(dict[str, Json], profile.config.values())}

    def to_data(self) -> dict[str, Json]:
        """Snapshot the session for a worker request without credentials."""
        return {
            "pdf": str(self.source), "page_count": self.page_count,
            "profiles": [{"id": profile.id, "name": profile.name,
                          "settings": cast(dict[str, Json], profile.config.values())}
                         for profile in self.profiles.values()],
            "page_profiles": cast(list[Json], list(self.assignments)),
            "view": {"page": self.current_page + 1, "show_original": self.show_original,
                     "auto_fit": self.auto_fit},
        }

    @classmethod
    def from_data(cls, data: dict[str, Json]) -> Self:
        """Validate the worker snapshot before opening the input PDF."""
        count = integer(data.get("page_count"), "Page count", 1)
        source = Path(text_value(data.get("pdf"), "PDF path"))
        rows = data.get("profiles")
        if not isinstance(rows, list):
            raise ValueError("Profiles must be a list.")
        profiles: dict[str, Profile] = {}
        names: set[str] = set()
        for row in rows:
            item = mapping(row, "Profile")
            identity = text_value(item.get("id"), "Profile ID")
            name = text_value(item.get("name"), "Profile name")
            if identity in profiles or name.casefold() in names:
                raise ValueError("Duplicate profile ID or name.")
            if identity in BUILTIN_IDS and identity != name:
                raise ValueError("Built-in profile names must remain unchanged.")
            names.add(name.casefold())
            settings = mapping(item.get("settings"), "Settings")
            profiles[identity] = Profile(identity, name, Config.from_values(settings))
        if not BUILTIN_IDS <= profiles.keys():
            raise ValueError("The default and no-processing profiles are required.")
        assignments = data.get("page_profiles")
        if (not isinstance(assignments, list) or len(assignments) != count or
                any(not isinstance(item, str) or item not in profiles for item in assignments)):
            raise ValueError("Page/profile assignments do not match the page count or profiles.")
        view = mapping(data.get("view", {}), "View")
        page = integer(view.get("page", 1), "Current page", 1)
        if page > count:
            raise ValueError("The current page is outside the PDF.")
        return cls(source, count, profiles, cast(list[str], assignments), page - 1,
                   flag(view.get("show_original", False), "Show original"),
                   flag(view.get("auto_fit", True), "Auto fit page"))
