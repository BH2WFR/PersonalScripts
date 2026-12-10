#!/usr/bin/env python3
"""Implementation notes.

Read launcher-config.yaml from the project and its optional patch from the user
configuration directory. User script roots come from ConfigStore's launcher.yaml.
Python tools share the launcher's interpreter.
Discovery preserves context-aware ignore rules, recursive matching and argument forwarding.
"""

import sys
import os
import re
from typing import Optional

from utils import *
from launcher.execute import execute, run_sh_script, run_ps1_script
from launcher.process import split_arguments
from launcher.catalog import (
    CONFIG_FILE_NAME, ENV_INFO_FLAG, LAUNCHER_CONFIG, SCRIPT_TYPE_KEYS,
    _HighlightRule, _LauncherConfig, _detect_platform, _get_project_dir, _is_ignored,
    _load_launcher_config, _resolve_additional_directories, find_scripts,
)


HELP = f"""{FLYellow}PERSONAL SCRIPT LAUNCHER{CRst}

Discover and run tools by name or number across configured script directories,
with platform filtering. Python tools use the interpreter running this launcher.

{FLYellow}Requirements:{CRst}
  Python 3.13+, PyYAML, pathspec; the selected tool's runtime and dependencies.

{FLYellow}Usage:{CRst}
  python run-script.py [--env-info] [--list | SCRIPT [ARGS...]]
  Omit SCRIPT for interactive selection. Launcher options precede SCRIPT.
"""

if __name__ == "__main__" and sys.argv[1:] in (["--help"], ["-h"]):
    Console.print_help_and_exit(HELP)


def _script_name_matches(
    relative_path: str,
    query: str,
    config: _LauncherConfig,
) -> bool:
    """Return whether one discovered script matches a user query.

    A query containing a directory separator is matched against the complete
    relative path. A bare query is matched against the basename in any
    subdirectory. Omitting the extension matches every supported extension
    with the same stem.

    Args:
        relative_path: Script path relative to its discovery root.
        query: User-supplied script name, with or without a path or extension.
        config: Validated launcher settings, including supported extensions.

    Returns:
        ``True`` when the discovered script matches the query.
    """
    normalized_path = relative_path.replace("\\", "/").lstrip("/")
    normalized_query = query.replace("\\", "/").lstrip("/")
    while normalized_query.startswith("./"):
        normalized_query = normalized_query[2:]

    if not normalized_query:
        return False

    match_path = normalized_path if "/" in normalized_query else os.path.basename(normalized_path)
    has_supported_extension = normalized_query.lower().endswith(config.supported_extensions)
    if not has_supported_extension:
        match_path = os.path.splitext(match_path)[0]

    if _detect_platform()[0]:
        return match_path.casefold() == normalized_query.casefold()
    return match_path == normalized_query


def _collect_group_matches(
    group_selector: str,
    script_dir: str,
    scripts: list[str],
    query: str,
    config: _LauncherConfig,
    display_prefix: Optional[str] = None,
) -> list[tuple[str, str, str]]:
    """Collect matching scripts from one already-filtered discovery group.

    Args:
        group_selector: Launcher selector (for example ``"0"`` or ``"test"``).
        script_dir: Absolute discovery-root path.
        scripts: Eligible script paths relative to ``script_dir``.
        query: User-supplied path or basename query.
        config: Validated launcher settings.
        display_prefix: Optional path prefix used for Test labels.

    Returns:
        Tuples containing the group number, display label, and absolute path.
    """
    matches: list[tuple[str, str, str]] = []
    for relative_path in scripts:
        if not _script_name_matches(relative_path, query, config):
            continue
        normalized_path = relative_path.replace("\\", "/")
        label = (
            f"{display_prefix}/{normalized_path}"
            if display_prefix
            else f"@{group_selector}:{normalized_path}"
        )
        full_path = os.path.abspath(os.path.join(script_dir, relative_path))
        matches.append((group_selector, label, full_path))
    return matches


def _resolve_with_groups(
    name: str,
    script_dir: str,
    scripts: list[str],
    test_group: Optional[tuple[str, list[str]]],
    additional_groups: list[tuple[str, list[str]]],
    config: _LauncherConfig,
) -> Optional[str]:
    """Resolve a script query across discovery groups.

    Bare names match basenames recursively and extensionless names include all
    supported extensions. ``@N:`` restricts matching to one group. Multiple
    eligible matches are presented through ``Menu.select()``.

    Args:
        name: User-supplied script query, optionally prefixed with ``@N:``.
        script_dir: Configured primary discovery root.
        scripts: Eligible scripts from the primary discovery root.
        test_group: Optional Test discovery root and eligible scripts.
        additional_groups: Additional discovery roots and their eligible
            relative script paths.
        config: Validated launcher settings.

    Returns:
        The selected absolute script path, or ``None`` when nothing matches.

    Side effects:
        Prints and prompts with a numbered menu when multiple scripts match.
    """
    if os.path.isabs(name):
        if os.path.isfile(name) and name.lower().endswith(config.supported_extensions):
            return os.path.abspath(name)
        return None

    groups: list[tuple[str, str, list[str], Optional[str]]] = [
        ("0", script_dir, scripts, None)
    ]
    if test_group is not None and config.test_path_prefix is not None:
        groups.append(
            (
                "test",
                test_group[0],
                test_group[1],
                config.test_path_prefix,
            )
        )
    groups.extend(
        (str(group_index), directory, group_scripts, None)
        for group_index, (directory, group_scripts) in enumerate(additional_groups, start=1)
    )

    query = name
    prefix_match = re.match(r"^@([^:]+):(.+)$", name)
    if prefix_match:
        requested_group = prefix_match.group(1).casefold()
        query = prefix_match.group(2)
        groups = [group for group in groups if group[0] == requested_group]

    matches: list[tuple[str, str, str]] = []
    for group_selector, directory, group_scripts, display_prefix in groups:
        group_query = query
        normalized_query = query.replace("\\", "/").lstrip("/")
        if display_prefix and "/" in normalized_query:
            normalized_prefix = display_prefix.replace("\\", "/").strip("/")
            expected_prefix = f"{normalized_prefix}/"
            if not normalized_query.casefold().startswith(expected_prefix.casefold()):
                continue
            group_query = normalized_query[len(expected_prefix):]
        matches.extend(
            _collect_group_matches(
                group_selector,
                directory,
                group_scripts,
                group_query,
                config,
                display_prefix,
            )
        )

    if not matches:
        return None

    if len(matches) == 1:
        return matches[0][2]

    options = [
        MenuOption(keys=[str(index)], description=label, value=path)
        for index, (_, label, path) in enumerate(matches)
    ]
    print(f"\n{FLYellow}Warning: multiple scripts match '{CRst}{name}{FLYellow}'.{CRst}")
    selected = Menu.select(
        options,
        prompt="Select script",
        default_key="0",
        separator=False,
        key_color=FGray,
        default_desc_color=CRst,
    )
    return selected if isinstance(selected, str) else None


# ============ Display ============

def _script_color(path: str, config: _LauncherConfig) -> str:
    """Return the configured default color for one script path."""
    for script_type in config.script_types.values():
        if path.endswith(script_type.extension):
            return script_type.color
    return config.script_types["python"].color


def _highlight_text(
    text: str,
    rules: tuple[_HighlightRule, ...],
    default_color: str,
) -> str:
    """Apply ordered non-overlapping highlight rules to one text value."""
    matches: list[tuple[int, int, str]] = []
    for rule in rules:
        for match in rule.pattern.finditer(text):
            matches.append((match.start(), match.end(), rule.color))

    if not matches:
        return f"{default_color}{text}{CRst}"

    matches.sort(key=lambda item: item[0])
    parts: list[str] = []
    last_end = 0
    for start, end, color in matches:
        if start < last_end:
            continue
        if start > last_end:
            parts.append(f"{default_color}{text[last_end:start]}{CRst}")
        parts.append(f"{color}{text[start:end]}{CRst}")
        last_end = end

    if last_end < len(text):
        parts.append(f"{default_color}{text[last_end:]}{CRst}")
    return "".join(parts)


def _highlight_subdirectory(subdirectory: str, config: _LauncherConfig) -> str:
    """Color a subdirectory and its trailing separator from configured rules."""
    normalized = subdirectory.replace("\\", "/")
    normalized = f"{normalized}/"
    return _highlight_text(
        normalized,
        config.folder_name_rules,
        config.default_folder_color,
    )


def _format_script_path(
    relative_path: str,
    config: _LauncherConfig,
    display_prefix: Optional[str] = None,
) -> str:
    """Highlight a script and mark configured GUI and privileged tools relative to its discovery root.

    An optional display-only prefix labels Test paths without affecting matching.
    """
    normalized = relative_path.replace("\\", "/")
    suffix = f"{FLYellow}[GUI]{CRst}" if _is_ignored(config.gui_spec, normalized) else ""
    if _is_ignored(config.elevation_spec, normalized):
        suffix += f"{FLCyan}[SUDO]{CRst}"
    if suffix:
        suffix = f" {suffix}"
    if display_prefix:
        normalized = f"{display_prefix}/{normalized}"
    subdirectory, separator, filename = normalized.rpartition("/")
    if not separator:
        filename = normalized

    highlighted_filename = _highlight_filename(filename, config)

    if subdirectory:
        return f"{_highlight_subdirectory(subdirectory, config)}{highlighted_filename}{suffix}"
    return f"{highlighted_filename}{suffix}"


def _highlight_filename(filename: str, config: _LauncherConfig) -> str:
    """Return a filename highlighted by configured regex rules."""
    return _highlight_text(
        filename,
        config.script_name_rules,
        _script_color(filename, config),
    )


def show_scripts(
    script_dir: str,
    scripts: list[str],
    config: _LauncherConfig,
    test_group: Optional[tuple[str, list[str]]] = None,
    additional_groups: Optional[list[tuple[str, list[str]]]] = None,
) -> list[str]:
    """Print all discovery groups and return exact paths in displayed number order."""
    has_test = bool(test_group and test_group[1])
    has_additional = bool(additional_groups)
    if not scripts and not has_test and not has_additional:
        print(f"No scripts found in: `{script_dir}`")
        return []

    # Build type label
    types: list[str] = []
    available_types = {
        key: any(script.endswith(script_type.extension) for script in scripts)
        for key, script_type in config.script_types.items()
    }
    if test_group:
        for key, script_type in config.script_types.items():
            available_types[key] = available_types[key] or any(
                script.endswith(script_type.extension) for script in test_group[1]
            )
    if additional_groups:
        for _, add_scripts in additional_groups:
            for key, script_type in config.script_types.items():
                available_types[key] = available_types[key] or any(
                    script.endswith(script_type.extension) for script in add_scripts
                )
    for key in SCRIPT_TYPE_KEYS:
        if available_types[key]:
            label = "PowerShell" if key == "powershell" else key
            types.append(f"{config.script_types[key].color}{label}{CRst}")
    type_str = "/".join(types) if types else "scripts"

    Console.print_separator(width=60, color_ansi_esc=None, indent=2)

    print(f"  Available {type_str} scripts in `{FGray}{script_dir}{CRst}`:")

    test_count = len(test_group[1]) if test_group else 0
    additional_count = sum(len(g[1]) for g in additional_groups) if additional_groups else 0
    total = len(scripts) + test_count + additional_count
    max_digits = len(str(total - 1)) if total > 0 else 1

    all_scripts: list[str] = []
    cnt = 0

    root_scripts = [s for s in scripts if "/" not in s.replace("\\", "/")]
    sub_scripts = [s for s in scripts if "/" in s.replace("\\", "/")]

    # ── root scripts ──
    for rel in root_scripts:
        print(f"  {FGray}[{cnt:>{max_digits}}]{CRst}: {_format_script_path(rel, config)}")
        all_scripts.append(os.path.join(script_dir, rel))
        cnt += 1

    # ── subfolder scripts (no header) ──
    for rel in sub_scripts:
        print(f"  {FGray}[{cnt:>{max_digits}}]{CRst}: {_format_script_path(rel, config)}")
        all_scripts.append(os.path.join(script_dir, rel))
        cnt += 1

    # ── configured test scripts ──
    if test_group and config.test_path_prefix:
        print()
        print(f"  {config.test_header_color}─── Test ───{CRst}")
        for rel in test_group[1]:
            print(
                f"  {FGray}[{cnt:>{max_digits}}]{CRst}: "
                f"{_format_script_path(rel, config, config.test_path_prefix)}"
            )
            all_scripts.append(os.path.join(test_group[0], rel))
            cnt += 1

    # ── additional scripts ──
    if additional_groups:
        for group_idx, (directory, add_scripts) in enumerate(additional_groups):
            display_idx = group_idx + 1
            print()
            print(f"  {config.additional_header_color}─── Additional [{display_idx}] ───{CRst}")
            for rel in add_scripts:
                print(f"  {FGray}[{cnt:>{max_digits}}]{CRst}: {_format_script_path(rel, config)}")
                all_scripts.append(os.path.join(directory, rel))
                cnt += 1

    Console.print_separator(width=60, color_ansi_esc=None, indent=2)

    print(f"  {FLYellow}Config Path{CRst}: {FGray}{ConfigStore(LAUNCHER_CONFIG).path.as_posix()}{CRst}")

    return all_scripts


# ============ Main ============

def main() -> int:
    Console.initialize_ansi_output()
    launcher_args = sys.argv[1:]
    probe_versions = launcher_args[:1] == [ENV_INFO_FLAG]
    if probe_versions:
        launcher_args = launcher_args[1:]
    if launcher_args[:1] in (["--help"], ["-h"]):
        print(HELP)
        return 0
    try:
        ConfigStore.initialize()
        ConfigStore(LAUNCHER_CONFIG).ensure({"additional-paths": []})
    except (OSError, ImportError, ValueError) as exc:
        print(f"{FLRed}Cannot load launcher settings:{CRst} {exc}", file=sys.stderr)
        return 2

    project_dir = _get_project_dir()
    try:
        config = _load_launcher_config(project_dir)
    except (OSError, ImportError, ValueError) as exc:
        print(f"{FLRed}Cannot load {CONFIG_FILE_NAME}:{CRst} {exc}", file=sys.stderr)
        return 1

    Environment.prepend_path(config.extra_env_paths)

    Console.print_banner("PERSONAL SCRIPT LAUNCHER")
    Environment.print_env_info(
        probe_versions=probe_versions, show_elevation=True
    )
    script_dir = config.script_root
    if not os.path.isdir(script_dir):
        print(f"{FLRed}Script directory not found:{CRst} {FGray}{script_dir}{CRst}", file=sys.stderr)
        return 1

    scripts = find_scripts(script_dir, config)

    # ── optional test script directory ────────────────────
    test_group: Optional[tuple[str, list[str]]] = None
    if config.test_enabled:
        assert config.test_root is not None
        if not os.path.isdir(config.test_root):
            print(
                f"{FLRed}Test script directory not found:{CRst} "
                f"{FGray}{config.test_root}{CRst}",
                file=sys.stderr,
            )
            return 1
        test_group = (config.test_root, find_scripts(config.test_root, config))

    # ── additional script directories ─────────────────────
    additional_groups: list[tuple[str, list[str]]] = []
    try:
        additional_directories = _resolve_additional_directories(project_dir, config)
    except (OSError, ValueError) as exc:
        print(f"{FLRed}Cannot load user launcher paths:{CRst} {exc}", file=sys.stderr)
        return 1
    for directory in additional_directories:
        scripts_found = find_scripts(directory, config)
        if scripts_found:
            additional_groups.append((directory, scripts_found))

    script_name: Optional[str] = None
    remaining_args: list[str] = []

    if launcher_args:
        script_name = launcher_args[0]
        remaining_args = launcher_args[1:]

    show_list = (
        script_name is None
        or script_name == "--list"
        or script_name.isdecimal()
    )

    if show_list:
        numbered_paths = show_scripts(
            script_dir,
            scripts,
            config,
            test_group,
            additional_groups if additional_groups else None,
        )

        if script_name == "--list":
            return 0
        if not numbered_paths and script_name is None:
            return 0

        print(f"\nAll of the python scripts support argument {FLCyan}--help{CRst} for usage details.")
        print(f"Examples:")
        print(f"    {FLYellow}5{CRst}                              select by number")
        print(f"    {FLYellow}5{CRst} {FLCyan}--help{CRst}                       number + passthrough args")
        print(f"    {FLYellow}script-name{CRst} {FLCyan}arg1 arg2{CRst}          name + passthrough args")
        print(f"    {FGray}[{FLGreen}c{FGray}]{CRst}                            Open configuration directory and exit")

        script_path: Optional[str] = None
        command_line_parts = (
            [script_name, *remaining_args]
            if script_name is not None
            else None
        )
        while True:
            noninteractive_choice = command_line_parts is not None
            if command_line_parts is not None:
                parts = command_line_parts
                command_line_parts = None
            else:
                print(f"\n({FLGreen}c{CRst}: config directory; {FLYellow}Enter{CRst}: exit)")
                print(f"{FLYellow}Enter number or script name to execute{CRst}: ", end="")
                try:
                    parts = split_arguments(input())
                except EOFError:
                    print()
                    Console.print_exit_message("Bye.")
                    return 0
                except ValueError as exc:
                    print(f"{FLRed}Invalid arguments:{CRst} {exc}", file=sys.stderr)
                    continue
                if not parts:
                    Console.print_exit_message("Bye.")
                    return 0
                if len(parts) == 1 and parts[0].casefold() == "c":
                    try:
                        System.open_with_default_app(str(ConfigStore(LAUNCHER_CONFIG).path.parent))
                    except OSError as exc:
                        print(f"{FLRed}Cannot open configuration directory:{CRst} {exc}", file=sys.stderr)
                        continue
                    return 0

            first_token = parts[0]
            remaining_args = parts[1:]

            if first_token.isdecimal():
                try:
                    script_path = numbered_paths[int(first_token)]
                except (ValueError, IndexError):
                    print(f"{FLRed}Invalid selection: {first_token}{CRst}", file=sys.stderr)
                    if noninteractive_choice:
                        return 1
                    continue
                break

            script_path = _resolve_with_groups(
                first_token,
                script_dir,
                scripts,
                test_group,
                additional_groups,
                config,
            )
            if script_path is None:
                print(f"{FLRed}Cannot find script: `{first_token}`{CRst}", file=sys.stderr)
                continue
            break

    else:
        # CLI arg provided (not --list)
        assert script_name is not None  # guaranteed by show_list logic
        script_path = _resolve_with_groups(
            script_name,
            script_dir,
            scripts,
            test_group,
            additional_groups,
            config,
        )
        if script_path is None:
            print(f"{FLRed}Cannot find script: `{script_name}`{CRst}", file=sys.stderr)
            return 1

    if os.path.abspath(script_path) == os.path.abspath(__file__):
        print(f"{FLRed}Refusing to run itself: `{script_path}`{CRst}", file=sys.stderr)
        return 1

    print(f"{FLYellow}Resolved script path:{CRst} {FLGreen}{script_path}{CRst}")

    print()
    if project_dir not in sys.path:
        sys.path.insert(0, project_dir)
    return execute(script_path, remaining_args, config)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
