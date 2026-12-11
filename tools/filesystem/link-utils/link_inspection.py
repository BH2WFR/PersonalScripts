"""Inspect, remove and repair filesystem links without traversing linked directories."""

import errno
import os
import stat
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from uuid import uuid4

from utils.paths import Paths


class LinkType(Enum):
    SYMLINK = auto()
    SYMLINKD = auto()
    JUNCTION = auto()
    HARDLINK = auto()


@dataclass(frozen=True, slots=True)
class LinkInfo:
    """A scan result. Target retains the spelling stored in the link."""

    path: str
    kind: LinkType
    target: str = ""
    hardlink_count: int = 0
    broken: bool = False
    needs_directory_repair: bool = False
    directory_link_to_file: bool = False
    identity: tuple[int, int] | None = None
    target_is_directory: bool = False
    # The group is shared across its members and describes the scan, not the entry's identity.
    cycle_members: tuple[str, ...] = field(default=(), compare=False, repr=False)
    target_link_identity: tuple[int, int] | None = field(default=None, compare=False)

    @property
    def link_cycle(self) -> bool:
        """Whether the recorded direct targets form a closed cycle inside the scan."""
        return bool(self.cycle_members)

    @property
    def auto_repairable(self) -> bool:
        """Whether Windows link type metadata can be corrected using the stored target."""
        return self.needs_directory_repair or self.directory_link_to_file


@dataclass(slots=True)
class ScanCounts:
    """Entries below the root, counting directory links without descending into them."""

    files: int = 0
    folders: int = 0


def _resolution_failed(exc: OSError) -> bool:
    return exc.errno == errno.ELOOP or getattr(exc, "winerror", None) == 1921  # ERROR_CANT_RESOLVE_FILENAME


def inspect_link(path: str) -> LinkInfo | None:
    """Inspect the stored target's directory entry without following a second link."""
    try:
        info = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode):
        directory_link = os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_DIRECTORY
        kind = LinkType.SYMLINKD if directory_link else LinkType.SYMLINK
    elif os.name == "nt" and info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
        kind = LinkType.JUNCTION
    elif stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
        return LinkInfo(path, LinkType.HARDLINK, hardlink_count=info.st_nlink, identity=(info.st_dev, info.st_ino))
    else:
        return None

    identity = (info.st_dev, info.st_ino)
    try:
        target = os.readlink(path)
    except OSError:
        return LinkInfo(path, kind, identity=identity)
    target_path = os.path.join(os.path.dirname(path), target)
    directory_entry = kind in (LinkType.SYMLINKD, LinkType.JUNCTION)
    if directory_entry:
        target_path = os.path.normpath(target_path)
    try:
        target_info = os.lstat(target_path)
    except (FileNotFoundError, NotADirectoryError):
        return LinkInfo(path, kind, target, broken=True, identity=identity)
    except OSError as exc:
        if _resolution_failed(exc):
            return LinkInfo(path, kind, target, broken=True, identity=identity)
        # An inaccessible target is insufficient evidence to offer deletion.
        return LinkInfo(path, kind, target, identity=identity)
    target_link = (stat.S_ISLNK(target_info.st_mode)
                   or (os.name == "nt" and target_info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT))
    target_directory = (bool(target_info.st_file_attributes & stat.FILE_ATTRIBUTE_DIRECTORY)
                        if os.name == "nt" else stat.S_ISDIR(target_info.st_mode))
    file_to_dir = os.name == "nt" and kind is LinkType.SYMLINK and target_directory
    dir_to_file = directory_entry and not target_directory and (target_link or stat.S_ISREG(target_info.st_mode))
    return LinkInfo(path, kind, target, broken=dir_to_file, needs_directory_repair=file_to_dir,
                    directory_link_to_file=dir_to_file, identity=identity, target_is_directory=target_directory,
                    target_link_identity=(target_info.st_dev, target_info.st_ino) if target_link else None)


def absolute_link_path(path: str) -> str:
    """Format an absolute path without following links or exposing Windows drive/UNC prefixes."""
    path = os.path.abspath(path)
    if os.name == "nt":
        # readlink returns the extended spelling of absolute NTFS targets.
        if path.startswith("\\\\?\\UNC\\"):
            path = "\\\\" + path[8:]
        elif path.startswith("\\\\?\\") and path[5:7] == ":\\":
            path = path[4:]
    return path


type _EntryKey = tuple[str, tuple[int, int] | None]


def _mark_cycles(links: dict[_EntryKey, LinkInfo]) -> Iterator[LinkInfo]:
    """Group closed cycles using only the recorded one-hop edges, with no filesystem I/O."""
    targets: dict[_EntryKey, _EntryKey] = {}
    for key, link in links.items():
        target_path = absolute_link_path(os.path.join(os.path.dirname(link.path), link.target))
        targets[key] = os.path.normcase(target_path), link.target_link_identity
    groups: dict[_EntryKey, tuple[str, ...]] = {}
    for key in links:
        if key not in targets:
            continue
        chain: dict[_EntryKey, int] = {}
        while key in targets:
            chain[key] = len(chain)
            key = targets.pop(key)
        if key in chain:
            members = list(chain)[chain[key]:]
            paths = tuple(links[member].path for member in members)
            groups.update(dict.fromkeys(members, paths))
    for key, link in links.items():
        if key in groups:
            yield replace(link, broken=True, cycle_members=groups[key],
                          needs_directory_repair=False, directory_link_to_file=False)
        else:
            yield link


def scan_links(root: str, *, cancelled: Callable[[], bool] | None = None,
               counts: ScanCounts | None = None) -> Iterator[LinkInfo]:
    """Yield link records under root without following linked subdirectories."""
    linked_targets: dict[_EntryKey, LinkInfo] = {}
    for directory, folders, names in Paths.walk_without_links(root):
        if cancelled and cancelled():
            return
        if counts is not None:
            counts.folders += len(folders)
            counts.files += len(names)
        # The walker puts directory symlinks and junctions in names, too.
        for name in names:
            if cancelled and cancelled():
                return
            link = inspect_link(os.path.join(directory, name))
            if link is not None:
                if counts is not None and (link.kind in (LinkType.SYMLINKD, LinkType.JUNCTION)
                                           or (os.name != "nt" and link.target_is_directory)):
                    counts.files -= 1
                    counts.folders += 1
                if link.target_link_identity is not None:
                    linked_targets[os.path.normcase(absolute_link_path(link.path)), link.identity] = link
                else:
                    yield link
    yield from _mark_cycles(linked_targets)


def remove_broken_link(link: LinkInfo) -> None:
    """Remove a still-broken link. Raise OSError if its scan record is stale."""
    if not link.broken or not matches_scanned_link(link):
        raise OSError(f"Link is no longer the scanned broken link: {link.path}")
    _unlink_scanned_entry(link)


def matches_scanned_link(link: LinkInfo) -> bool:
    """Recheck a snapshot before mutation, protecting a cycle that was fixed since scanning."""
    current = inspect_link(link.path)
    if current == link:
        return True
    if not link.link_cycle or current is None or (current.kind, current.target, current.identity) != (
            link.kind, link.target, link.identity):
        return False
    # A different member may now lead to a healthy destination. Verify reachability
    # before modifying this entry; scanning itself only inspects the immediate target.
    try:
        os.stat(link.path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError as exc:
        return _resolution_failed(exc)
    return False


def remove_scanned_link(link: LinkInfo) -> int | None:
    """Remove the scanned directory entry after rechecking it, returning the remaining hard-link count."""
    if link.kind is LinkType.HARDLINK:
        current = os.lstat(link.path)
        if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != link.identity:
            raise OSError(f"Hard link changed since scanning: {link.path}")
        os.unlink(link.path)
        return current.st_nlink - 1
    # An earlier deletion in the batch may have removed this link's target.
    # Explicit deletion is authorized for the scanned entry and its stored target.
    current_link = inspect_link(link.path)
    if current_link is None or (current_link.identity, current_link.kind, current_link.target) != (
            link.identity, link.kind, link.target):
        raise OSError(f"Link changed since scanning: {link.path}")
    _unlink_scanned_entry(link)
    return None


def _unlink_scanned_entry(link: LinkInfo) -> None:
    if link.kind in (LinkType.SYMLINKD, LinkType.JUNCTION):
        os.rmdir(link.path)
    else:
        os.unlink(link.path)


def _remove_entry(path: str) -> None:
    if os.path.isjunction(path) or Paths.is_windows_directory_symlink(path):
        os.rmdir(path)
    else:
        os.unlink(path)


def _install_staged(staged: str, path: str) -> None:
    if os.name != "nt":
        os.replace(staged, path)
        return

    # Windows cannot replace a file-type entry with a directory-type entry in one rename.
    backup = os.path.join(os.path.dirname(path), f".link-backup-{uuid4().hex}")
    os.rename(path, backup)
    try:
        os.rename(staged, path)
    except BaseException:
        try:
            os.rename(backup, path)
        except OSError as exc:
            raise OSError(f"Could not restore {path}. Original entry saved at {backup}") from exc
        raise
    _remove_entry(backup)


def replace_with_link(path: str, create: Callable[[str], None]) -> None:
    """Create a sibling link, then install it over an existing file or link.

    The callback receives a fresh name in the destination directory, so relative
    targets retain their meaning. Real directories cannot be overwritten.
    """
    if os.path.isdir(path) and not Paths.is_symlink_or_junction(path):
        raise IsADirectoryError(f"Refuse to overwrite real directory: {path}")
    staged = os.path.join(os.path.dirname(path), f".link-stage-{uuid4().hex}")
    create(staged)
    try:
        _install_staged(staged, path)
    finally:
        if os.path.lexists(staged):
            _remove_entry(staged)


def repair_directory_link(link: LinkInfo) -> None:
    """Recreate a Windows file-type symlink to a directory with its original target."""
    if os.name != "nt" or not link.needs_directory_repair or inspect_link(link.path) != link:
        raise OSError(f"Link is not a repairable Windows directory symlink: {link.path}")
    replace_with_link(link.path, lambda staged: os.symlink(link.target, staged, target_is_directory=True))


def repair_link_type(link: LinkInfo) -> None:
    """Correct a Windows type mismatch, preserving the destination of the original link."""
    if not link.directory_link_to_file:
        repair_directory_link(link)
        return
    if os.name != "nt" or inspect_link(link.path) != link:
        raise OSError(f"Link changed since scanning: {link.path}")
    target = link.target.rstrip("/\\")
    replace_with_link(link.path, lambda staged: os.symlink(target, staged, target_is_directory=False))
