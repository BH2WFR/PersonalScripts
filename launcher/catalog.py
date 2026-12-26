"""Shared launcher configuration, script roots and discovery rules."""

import os
import platform
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Optional, Protocol

from utils import *


CONFIG_FILE_NAME = "launcher-config.yaml"
LAUNCHER_CONFIG = "launcher.yaml"
PATCH_CONFIG_FILE_NAME = "launcher-config.patch.yaml"
ENV_INFO_FLAG = "--env-info"
SCRIPT_TYPE_KEYS = ("python", "bash", "powershell")
ARCHITECTURE_ALIASES = {
    "amd64": "x86_64",
    "x86_64": "x86_64",
    "x86": "x86",
    "i386": "x86",
    "i486": "x86",
    "i586": "x86",
    "i686": "x86",
    "arm64": "arm64",
    "aarch64": "arm64",
    "armv7": "armv7",
    "armv7l": "armv7",
}


# ============ Helpers ============

def _get_project_dir() -> str:
    """Return the project directory in source and compiled modes."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _detect_platform() -> tuple[bool, bool, bool]:
    """Return (is_windows, is_macos, is_linux)."""
    name = sys.platform
    if name == "darwin":
        return False, True, False
    if name == "linux":
        return False, False, True
    if name in ("win32", "cygwin", "msys"):
        return True, False, False
    return False, False, False


class IgnoreSpec(Protocol):
    """Structural type implemented by ``pathspec.PathSpec``."""

    def match_file(self, file: str) -> bool:
        """Return whether a normalized relative path is ignored."""
        ...


@dataclass(frozen=True)
class _ScriptTypeConfig:
    """One configured script type and its default display color."""

    extension: str
    color: str


@dataclass(frozen=True)
class _HighlightRule:
    """One compiled display-highlight rule."""

    pattern: re.Pattern[str]
    color: str


@dataclass(frozen=True)
class _LauncherConfig:
    """Validated launcher configuration loaded from YAML."""

    script_root: str
    test_enabled: bool
    test_root: Optional[str]
    test_path_prefix: Optional[str]
    requirements_file: str
    extra_env_paths: tuple[str, ...]
    excluded_paths: frozenset[str]
    script_types: dict[str, _ScriptTypeConfig]
    default_folder_color: str
    test_header_color: str
    additional_header_color: str
    script_name_rules: tuple[_HighlightRule, ...]
    folder_name_rules: tuple[_HighlightRule, ...]
    category_aliases: dict[str, list[str]]
    structural_spec: IgnoreSpec
    ignore_spec: IgnoreSpec
    availability_rules: tuple[tuple[str, IgnoreSpec], ...]
    gui_spec: IgnoreSpec
    keep_terminal_spec: IgnoreSpec
    elevation_spec: IgnoreSpec

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        """Return configured extensions in script-type order."""
        return tuple(self.script_types[key].extension for key in SCRIPT_TYPE_KEYS)


def _platform_key() -> Optional[str]:
    """Return the current platform key used by the launcher configuration."""
    is_win, is_mac, is_linux = _detect_platform()
    if is_win:
        return "windows"
    if is_mac:
        return "macos"
    if is_linux:
        return "linux"
    return None


def _architecture_key() -> str:
    """Return a stable configuration key for the current processor architecture."""
    machine = platform.machine().strip().lower().replace("-", "_")
    return ARCHITECTURE_ALIASES.get(machine, machine)


def _read_pattern_list(value: object, yaml_key: str) -> list[str]:
    """Validate and return one list of Gitignore-style patterns.

    Args:
        value: Parsed YAML value to validate.
        yaml_key: Human-readable YAML key used in error messages.

    Returns:
        The validated list of pattern strings.

    Raises:
        ValueError: If the value is not a list containing only strings.
    """
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"'{yaml_key}' must be a list of strings")
    return [item for item in value if isinstance(item, str)]


def _platform_patterns(value: object, yaml_key: str, platform_key: str | None) -> list[str]:
    """Combine shared patterns with the current platform's additions."""
    rules = _read_mapping(value, yaml_key)
    patterns = _read_pattern_list(rules.get("all-platforms"), f"{yaml_key}.all-platforms")
    if platform_key is not None:
        patterns.extend(_read_pattern_list(rules.get(platform_key), f"{yaml_key}.{platform_key}"))
    return patterns


def _read_mapping(value: object, yaml_key: str) -> dict[str, object]:
    """Validate and return a string-keyed YAML mapping."""
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"'{yaml_key}' must be a mapping")
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _read_required_string(
    mapping: dict[str, object],
    key: str,
    yaml_key: str,
) -> str:
    """Read one required, non-empty string from a YAML mapping."""
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"'{yaml_key}.{key}' must be a non-empty string")
    return value.strip()


def _resolve_config_color(color_name: str, yaml_key: str) -> str:
    """Resolve one configured color name with contextual validation errors."""
    try:
        return Console.resolve_ansi_color(color_name)
    except ValueError as exc:
        raise ValueError(f"'{yaml_key}' contains unknown color '{color_name}'") from exc


def _compile_highlight_rules(value: object, yaml_key: str) -> tuple[_HighlightRule, ...]:
    """Compile color-grouped regular expressions from launcher YAML."""
    groups = _read_mapping(value, yaml_key)
    rules: list[_HighlightRule] = []
    for color_name, pattern_value in groups.items():
        color = _resolve_config_color(color_name, yaml_key)
        for pattern_text in _read_pattern_list(pattern_value, f"{yaml_key}.{color_name}"):
            try:
                pattern = re.compile(pattern_text)
            except re.error as exc:
                raise ValueError(
                    f"'{yaml_key}.{color_name}' contains invalid regex "
                    f"'{pattern_text}': {exc}"
                ) from exc
            rules.append(_HighlightRule(pattern=pattern, color=color))
    return tuple(rules)


def _deep_merge_mappings(
    base: dict[str, object],
    override: dict[str, object],
) -> dict[str, object]:
    """Recursively merge YAML mappings, replacing lists and scalar values."""
    merged: dict[str, object] = dict(base)
    for key, override_value in override.items():
        base_value = merged.get(key)
        if isinstance(base_value, dict) and isinstance(override_value, dict):
            merged[key] = _deep_merge_mappings(
                _read_mapping(base_value, key),
                _read_mapping(override_value, key),
            )
        else:
            merged[key] = override_value
    return merged


def _load_launcher_config(project_dir: str) -> _LauncherConfig:
    """Load and validate all launcher settings from YAML.

    Args:
        project_dir: Directory containing the launcher configuration.

    Returns:
        Fully validated paths, script types, colors, regexes, and ignore rules.

    Raises:
        FileNotFoundError: If the launcher configuration does not exist.
        ImportError: If PyYAML or pathspec is unavailable.
        ValueError: If the YAML structure is invalid.
    """
    try:
        import yaml
        from pathspec import PathSpec
    except ImportError as exc:
        package_name = "PyYAML" if exc.name == "yaml" else "pathspec"
        raise ImportError(f"Missing Python dependency: {package_name}") from exc

    config_path = os.path.join(project_dir, CONFIG_FILE_NAME)
    try:
        with open(config_path, "r", encoding="utf-8") as stream:
            document = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {CONFIG_FILE_NAME}: {exc}") from exc

    root = _read_mapping(document, "root")
    patch_store = ConfigStore(PATCH_CONFIG_FILE_NAME)
    if patch_store.path.is_file():
        root = _deep_merge_mappings(root, patch_store.load())

    launcher = _read_mapping(root.get("launcher"), "launcher")
    display = _read_mapping(root.get("display"), "display")

    script_root = Paths.resolve_path(
        _read_required_string(launcher, "script-root", "launcher"), project_dir,
    )
    test_settings = _read_mapping(launcher.get("test"), "launcher.test")
    test_enabled_value = test_settings.get("enabled")
    if not isinstance(test_enabled_value, bool):
        raise ValueError("'launcher.test.enabled' must be a boolean")

    test_root: Optional[str] = None
    test_path_prefix: Optional[str] = None
    configured_test_root = test_settings.get("test-root")
    if test_enabled_value or configured_test_root is not None:
        if not isinstance(configured_test_root, str) or not configured_test_root.strip():
            raise ValueError("'launcher.test.test-root' must be a non-empty string")
        configured_test_root = configured_test_root.strip()
        test_root = Paths.resolve_path(configured_test_root, project_dir)
        if os.path.isabs(configured_test_root):
            test_path_prefix = os.path.basename(test_root)
        else:
            test_path_prefix = _normalize_relative_path(configured_test_root).rstrip("/")

    requirements_file = Paths.resolve_path(
        _read_required_string(launcher, "requirements-file", "launcher"), project_dir,
    )

    excluded_paths = frozenset(
        _normalize_relative_path(path)
        for path in _read_pattern_list(
            launcher.get("excluded-paths"),
            "launcher.excluded-paths",
        )
    )

    script_type_values = _read_mapping(
        launcher.get("script-types"),
        "launcher.script-types",
    )
    script_types: dict[str, _ScriptTypeConfig] = {}
    configured_extensions: set[str] = set()
    for script_type_key in SCRIPT_TYPE_KEYS:
        type_mapping = _read_mapping(
            script_type_values.get(script_type_key),
            f"launcher.script-types.{script_type_key}",
        )
        extension = _read_required_string(
            type_mapping,
            "extension",
            f"launcher.script-types.{script_type_key}",
        )
        if not extension.startswith(".") or "/" in extension or "\\" in extension:
            raise ValueError(
                f"'launcher.script-types.{script_type_key}.extension' "
                "must be a file extension"
            )
        if extension in configured_extensions:
            raise ValueError(f"duplicate configured script extension: {extension}")
        configured_extensions.add(extension)
        color_name = _read_required_string(
            type_mapping,
            "color",
            f"launcher.script-types.{script_type_key}",
        )
        script_types[script_type_key] = _ScriptTypeConfig(
            extension=extension,
            color=_resolve_config_color(
                color_name,
                f"launcher.script-types.{script_type_key}.color",
            ),
        )

    default_folder_color_name = _read_required_string(
        display,
        "default-folder-color",
        "display",
    )
    test_header_color_name = _read_required_string(
        display,
        "test-header-color",
        "display",
    )
    additional_header_color_name = _read_required_string(
        display,
        "additional-header-color",
        "display",
    )

    script_name_rules = _compile_highlight_rules(
        root.get("script-name-highlight-pattern"),
        "script-name-highlight-pattern",
    )
    folder_name_rules = _compile_highlight_rules(
        root.get("folder-name-highlight-pattern"),
        "folder-name-highlight-pattern",
    )

    ignore_list = _read_mapping(root.get("ignore-list"), "ignore-list")
    patterns = _read_pattern_list(
        ignore_list.get("all-platforms"),
        "ignore-list.all-platforms",
    )
    restrictions: list[tuple[str, list[str]]] = []
    platform_rules = _read_mapping(
        ignore_list.get("platform-specific"),
        "ignore-list.platform-specific",
    )
    architecture_rules = _read_mapping(
        ignore_list.get("arch-specific", {}),
        "ignore-list.arch-specific",
    )
    linux_gui_rules = _read_mapping(
        ignore_list.get("linux-gui-specific", {}),
        "ignore-list.linux-gui-specific",
    )
    gui_patterns = _read_pattern_list(
        root.get("gui-tools-list"),
        "gui-tools-list",
    )
    keep_terminal_patterns = _read_pattern_list(root.get("keep-terminal-after-exit"), "keep-terminal-after-exit")

    platform_key = _platform_key()
    elevation = root.get("elevation-needed-list")
    if isinstance(elevation, dict):
        elevation_patterns = _platform_patterns(elevation, "elevation-needed-list", platform_key)
    else:
        elevation_patterns = _read_pattern_list(elevation, "elevation-needed-list")
    if platform_key is not None:
        restrictions.append((f"Unavailable on {platform.system()}.",
            _read_pattern_list(
                platform_rules.get(platform_key),
                f"ignore-list.platform-specific.{platform_key}",
            )
        ))

        architecture_key = _architecture_key()
        architecture_platform_rules = _read_mapping(
            architecture_rules.get(architecture_key, {}),
            f"ignore-list.arch-specific.{architecture_key}",
        )
        restrictions.append((f"Unavailable on {architecture_key} {platform_key}.",
            _read_pattern_list(
                architecture_platform_rules.get(platform_key),
                f"ignore-list.arch-specific.{architecture_key}.{platform_key}",
            )
        ))

        if platform_key == "linux":
            linux_gui_key = System.get_linux_gui()
            assert linux_gui_key is not None
            desktop_patterns = _read_pattern_list(
                linux_gui_rules.get(linux_gui_key),
                f"ignore-list.linux-gui-specific.{linux_gui_key}",
            )
            if linux_gui_key == "no-gui":
                desktop_patterns.extend(gui_patterns)
            restrictions.append((f"Unavailable in a {linux_gui_key} desktop session.", desktop_patterns))

    try:
        structural_spec = PathSpec.from_lines("gitwildmatch", patterns)
        availability_rules = tuple((reason, PathSpec.from_lines("gitwildmatch", rules))
                                   for reason, rules in restrictions if rules)
        combined = patterns + [pattern for _, rules in restrictions for pattern in rules]
        ignore_spec = PathSpec.from_lines("gitwildmatch", combined)
        gui_spec = PathSpec.from_lines("gitwildmatch", gui_patterns)
        keep_terminal_spec = PathSpec.from_lines("gitwildmatch", keep_terminal_patterns)
        elevation_spec = PathSpec.from_lines("gitwildmatch", elevation_patterns)
    except Exception as exc:
        raise ValueError(f"invalid Gitignore pattern: {exc}") from exc

    configured_extra_env_paths = _platform_patterns(root.get("extra-env-paths", {}), "extra-env-paths", platform_key)
    extra_env_paths = Paths.resolve_directories(configured_extra_env_paths, project_dir)
    aliases = _read_mapping(root.get("category-aliases", {}), "category-aliases")
    category_aliases = {
        _normalize_relative_path(path): _read_pattern_list(names, f"category-aliases.{path}")
        for path, names in aliases.items()
    }

    return _LauncherConfig(
        script_root=script_root,
        test_enabled=test_enabled_value,
        test_root=test_root,
        test_path_prefix=test_path_prefix,
        requirements_file=requirements_file,
        extra_env_paths=extra_env_paths,
        excluded_paths=excluded_paths,
        script_types=script_types,
        default_folder_color=_resolve_config_color(
            default_folder_color_name,
            "display.default-folder-color",
        ),
        test_header_color=_resolve_config_color(
            test_header_color_name,
            "display.test-header-color",
        ),
        additional_header_color=_resolve_config_color(
            additional_header_color_name,
            "display.additional-header-color",
        ),
        script_name_rules=script_name_rules,
        folder_name_rules=folder_name_rules,
        category_aliases=category_aliases,
        structural_spec=structural_spec,
        availability_rules=availability_rules,
        ignore_spec=ignore_spec,
        gui_spec=gui_spec,
        keep_terminal_spec=keep_terminal_spec,
        elevation_spec=elevation_spec,
    )


def _normalize_relative_path(path: str, is_dir: bool = False) -> str:
    """Normalize a relative path for Gitignore-style matching."""
    normalized = path.replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]
    if is_dir and not normalized.endswith("/"):
        normalized = f"{normalized}/"
    return normalized


def _is_ignored(ignore_spec: IgnoreSpec, relative_path: str, is_dir: bool = False) -> bool:
    """Return whether a path relative to one discovery root is ignored."""
    return ignore_spec.match_file(_normalize_relative_path(relative_path, is_dir))


@dataclass(frozen=True)
class Tool:
    """A public script and the launch attributes for this machine."""

    relative_path: str
    gui: bool
    elevated: bool
    unavailable: str
    keep_terminal_after_exit: bool = False


def discover_tools(
    script_dir: str, config: _LauncherConfig, *, include_unavailable: bool = True,
    on_error: Callable[[OSError], None] | None = None,
) -> list[Tool]:
    """List public entries with availability status and pass scan errors to on_error when supplied."""
    missing: dict[str, str] = {}
    if Environment.find_bash() is None:
        missing[config.script_types["bash"].extension] = "Bash is unavailable."
    if Environment.find_pwsh() is None:
        missing[config.script_types["powershell"].extension] = "PowerShell is unavailable."
    entries: list[Tool] = []
    directory_rules = config.structural_spec if include_unavailable else config.ignore_spec
    for root, dirs, files in os.walk(script_dir, onerror=on_error):
        def relative(name: str) -> str:
            return os.path.relpath(os.path.join(root, name), script_dir)

        dirs[:] = [name for name in dirs if not _is_ignored(directory_rules, relative(name), is_dir=True)]
        for name in files:
            if name.startswith("_") or not name.endswith(config.supported_extensions):
                continue
            path = relative(name)
            normalized = _normalize_relative_path(path)
            if normalized in config.excluded_paths or config.structural_spec.match_file(normalized):
                continue
            reason = missing.get(os.path.splitext(name)[1], "")
            if config.ignore_spec.match_file(normalized):
                reason = next((message for message, spec in config.availability_rules if spec.match_file(normalized)),
                              "Excluded by the launcher configuration.")
            if reason and not include_unavailable:
                continue
            gui = config.gui_spec.match_file(normalized)
            entries.append(Tool(path, gui, config.elevation_spec.match_file(normalized), reason,
                                not gui and config.keep_terminal_spec.match_file(normalized)))
    return sorted(entries, key=lambda tool: tool.relative_path)


def find_scripts(script_dir: str, config: _LauncherConfig) -> list[str]:
    """Return the available script paths in CLI selection order."""
    return [tool.relative_path for tool in discover_tools(script_dir, config, include_unavailable=False)]


def _resolve_additional_directories(
    project_dir: str,
    config: _LauncherConfig,
) -> list[str]:
    """Resolve and deduplicate configured additional script directories.

    Args:
        project_dir: Base directory for resolving relative entries.
        config: Validated repository launcher settings.

    Returns:
        Existing absolute directories in user configuration order.

    Side effects:
        Prints a warning for each configured path that is not a directory.
    """
    entries = ConfigStore(LAUNCHER_CONFIG).load().get("additional-paths", [])
    if not isinstance(entries, list) or not all(isinstance(entry, str) and entry.strip() for entry in entries):
        raise ValueError("launcher.yaml additional-paths must be a list of nonempty paths")

    def warn_missing(directory: str) -> None:
        """Keep the launcher's warning format while sharing directory resolution."""
        print(
            f"{FLYellow}Ignoring missing additional directory:{CRst} "
            f"{FGray}{directory}{CRst}",
            file=sys.stderr,
        )

    return list(Paths.resolve_directories(entries, project_dir, on_missing=warn_missing))
