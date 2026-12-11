"""Prepare and execute link creation batches for terminal and graphical front ends."""

import os
import stat
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import Enum, IntEnum, auto

from utils.paths import Paths
from link_inspection import LinkInfo, LinkType, matches_scanned_link, replace_with_link


class CreationMode(IntEnum):
    DIRECT = 0
    FLAT = 1
    RECURSIVE = 2


class TargetPathMode(Enum):
    ABSOLUTE = auto()
    RELATIVE = auto()
    WIN_DRIVE_ROOT = auto()


TARGET_PATH_LABELS = {
    TargetPathMode.ABSOLUTE: "Absolute",
    TargetPathMode.RELATIVE: "Relative to link directory",
    TargetPathMode.WIN_DRIVE_ROOT: r"Relative to drive root (\target)",
}


class ConflictAction(Enum):
    SKIP = auto()
    SKIP_ALL = auto()
    OVERWRITE = auto()
    OVERWRITE_ALL = auto()


FILE_LINK_TYPES = (LinkType.SYMLINK, LinkType.HARDLINK)
DIRECTORY_LINK_TYPES = (LinkType.SYMLINKD, LinkType.JUNCTION) if os.name == "nt" else (LinkType.SYMLINK,)


@dataclass(slots=True)
class LinkSources:
    files: list[str] = field(default_factory=list)
    directories: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    mirror_root: str | None = None


@dataclass(frozen=True, slots=True)
class CreationResult:
    """One destination and its outcome. Skipped conflicts are reported separately."""

    path: str
    skipped: bool = False
    error: str = ""
    warning: str = ""
    source: str = ""
    relative_target: str = ""


def classify_sources(paths: Iterable[str], *, cancelled: Callable[[], bool] | None = None) -> LinkSources:
    """Group ordinary source files and directories, excluding links and special entries."""
    sources = LinkSources()
    for path in paths:
        if cancelled and cancelled():
            break
        try:
            info = os.lstat(path)
        except OSError:
            sources.skipped.append(path)
            continue
        if os.name == "nt" and info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
            sources.skipped.append(path)
        elif stat.S_ISREG(info.st_mode):
            sources.files.append(os.path.abspath(path))
        elif stat.S_ISDIR(info.st_mode):
            sources.directories.append(os.path.abspath(path))
        else:
            sources.skipped.append(path)
    return sources


def directory_sources(directory: str, mode: CreationMode, *, cancelled: Callable[[], bool] | None = None) -> LinkSources:
    """Collect a directory itself, its immediate children or its recursive mirror once."""
    root = os.path.abspath(directory)
    if mode is CreationMode.DIRECT:
        return classify_sources([root], cancelled=cancelled)
    if mode is CreationMode.FLAT:
        sources = LinkSources()
        with os.scandir(root) as entries:
            for entry in entries:
                if cancelled and cancelled():
                    break
                if entry.is_file(follow_symlinks=False):
                    sources.files.append(entry.path)
                elif entry.is_dir(follow_symlinks=False) and not entry.is_junction():
                    sources.directories.append(entry.path)
                else:
                    sources.skipped.append(entry.path)
        return sources

    sources = LinkSources(mirror_root=root)
    for parent, directories, names in Paths.walk_without_links(root):
        if cancelled and cancelled():
            break
        sources.directories.extend(os.path.join(parent, name) for name in directories)
        for name in names:
            if cancelled and cancelled():
                return sources
            path = os.path.join(parent, name)
            try:
                mode_bits = os.lstat(path).st_mode
            except OSError:
                continue
            if stat.S_ISREG(mode_bits):
                sources.files.append(path)
    return sources


def target_path_modes(file_type: LinkType | None, dir_type: LinkType | None) -> list[TargetPathMode]:
    """Return the target spellings supported by the selected link types."""
    modes = [TargetPathMode.ABSOLUTE]
    symbolic = {file_type, dir_type} & {LinkType.SYMLINK, LinkType.SYMLINKD}
    if symbolic:
        modes.append(TargetPathMode.RELATIVE)
        if os.name == "nt":
            modes.append(TargetPathMode.WIN_DRIVE_ROOT)
    return modes


def prepare_destination(path: str) -> str:
    """Create the destination directory if necessary and return its absolute path."""
    directory = os.path.abspath(os.path.expanduser(path) if os.name != "nt" else path)
    os.makedirs(directory, exist_ok=True)
    return directory


def valid_link_name(name: str) -> bool:
    """Check that a custom link name denotes a single ordinary filesystem entry."""
    return (bool(name) and name not in (".", "..") and os.path.basename(name) == name
            and "\x00" not in name and not (os.name == "nt" and os.path.isreserved(name)))


def resolve_link_target(source: str, parent: str, kind: LinkType, mode: TargetPathMode) -> tuple[str, str]:
    """Return the stored target and any fallback warning for absolute source and parent paths."""
    if kind in (LinkType.HARDLINK, LinkType.JUNCTION) or mode is TargetPathMode.ABSOLUTE:
        return source, ""
    drive, tail = os.path.splitdrive(source)
    if os.path.normcase(drive) != os.path.normcase(os.path.splitdrive(parent)[0]):
        return source, f"Relative path skipped across drives: {source}"
    if mode is TargetPathMode.RELATIVE:
        return os.path.relpath(source, parent), ""
    if os.name == "nt" and mode is TargetPathMode.WIN_DRIVE_ROOT:
        # Win32 stores the target spelling. A forward slash can leave a dangling link.
        return tail.replace("/", "\\"), ""
    return source, ""


def _create(target: str, path: str, kind: LinkType) -> None:
    if kind is LinkType.HARDLINK:
        os.link(target, path)
    elif kind is LinkType.JUNCTION:
        if os.name != "nt":
            raise OSError("Directory junctions require Windows.")
        import _winapi
        _winapi.CreateJunction(target, path)
    else:
        os.symlink(target, path, target_is_directory=kind is LinkType.SYMLINKD)


def _same_entry(source: str, destination: str) -> bool:
    """Identify the entry itself, including alternate spellings on the mounted filesystem."""
    info = os.lstat(source)
    if not os.path.samestat(info, os.lstat(destination)):
        return False
    if info.st_nlink == 1 or stat.S_ISDIR(info.st_mode):
        return True
    parent, source_name = os.path.split(source)
    other_parent, other_name = os.path.split(destination)
    if not os.path.samefile(parent, other_parent):
        return False
    if source_name == other_name:
        return True
    # Distinct hard-link names in one directory may share an inode. Only replace
    # one if both names can be identified as separate directory entries.
    names = {source_name, other_name}
    with os.scandir(parent) as entries:
        for entry in entries:
            names.discard(entry.name)
            if not names:
                return False
    return True


def _overwrite(source: str, target: str, path: str, kind: LinkType) -> None:
    if _same_entry(source, path):
        raise OSError(f"Source and destination are the same entry: {source}")
    replace_with_link(path, lambda staged: _create(target, staged, kind))


def retarget_broken_link(link: LinkInfo, destination: str, *, relative: bool) -> None:
    """Replace a still-broken link with a link to an existing file or directory.

    A junction stays a junction for an absolute directory destination. Other
    destinations use symbolic links so that their type and spelling are supported.
    """
    if not link.broken or not matches_scanned_link(link):
        raise OSError(f"Link changed since scanning: {link.path}")
    if not destination or not os.path.isabs(destination):
        raise OSError("Choose an absolute destination path.")
    source = os.path.abspath(destination)
    mode = os.stat(source).st_mode
    if stat.S_ISDIR(mode):
        kind = DIRECTORY_LINK_TYPES[0]
        if link.kind is LinkType.JUNCTION and not relative:
            kind = LinkType.JUNCTION
    elif stat.S_ISREG(mode):
        kind = LinkType.SYMLINK
    else:
        raise OSError(f"Choose a file or directory: {source}")
    path_mode = TargetPathMode.RELATIVE if relative else TargetPathMode.ABSOLUTE
    target, warning = resolve_link_target(source, os.path.dirname(link.path), kind, path_mode)
    if warning:
        raise OSError("A relative target must be on the same drive or share as the link.")
    _overwrite(source, target, link.path, kind)


def create_links(
    sources: LinkSources, destination: str, file_type: LinkType | None,
    dir_type: LinkType | None, path_mode: TargetPathMode = TargetPathMode.ABSOLUTE,
    *, on_conflict: Callable[[str], ConflictAction] | None = None,
    link_names: Mapping[str, str] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[CreationResult]:
    """Create the prepared batch and yield per-link outcomes. Default conflicts skip.

    Recursive mirrors create real directories, including empty ones. Directory setup
    errors raise OSError. Individual link failures leave the remaining batch runnable.
    Optional link_names supplies individual destination basenames outside recursive mirrors.
    """
    if cancelled and cancelled():
        return
    root = prepare_destination(destination)
    mirror = sources.mirror_root
    if mirror is not None:
        for directory in sources.directories:
            if cancelled and cancelled():
                return
            output = os.path.join(root, os.path.relpath(directory, mirror))
            if Paths.is_symlink_or_junction(output):
                raise OSError(f"Cannot mirror a directory over a link: {output}")
            os.makedirs(output, exist_ok=True)

    remaining_conflicts = None
    groups = [(sources.files, file_type)]
    if mirror is None:
        groups.append((sources.directories, dir_type))
    for paths, kind in groups:
        if kind is None:
            continue
        for source in paths:
            if cancelled and cancelled():
                return
            name = os.path.relpath(source, mirror) if mirror is not None else os.path.basename(source)
            if mirror is None and link_names and source in link_names:
                name = link_names[source]
                if not valid_link_name(name):
                    yield CreationResult(source, error=f"Invalid link name: {name!r}", source=source)
                    continue
            path = os.path.join(root, name)
            target, warning = resolve_link_target(source, os.path.dirname(path), kind, path_mode)
            relative_target = target if not os.path.isabs(target) else ""
            try:
                if os.path.lexists(path):
                    action = remaining_conflicts
                    if action is None:
                        action = on_conflict(path) if on_conflict else ConflictAction.SKIP
                        if action in (ConflictAction.SKIP_ALL, ConflictAction.OVERWRITE_ALL):
                            remaining_conflicts = action
                    if action in (ConflictAction.SKIP, ConflictAction.SKIP_ALL):
                        yield CreationResult(path, skipped=True, warning=warning, source=source)
                        continue
                    _overwrite(source, target, path, kind)
                else:
                    _create(target, path, kind)
            except OSError as exc:
                yield CreationResult(path, error=str(exc), warning=warning, source=source, relative_target=relative_target)
            else:
                yield CreationResult(path, warning=warning, source=source, relative_target=relative_target)
