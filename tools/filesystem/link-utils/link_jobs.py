"""Filesystem batches shared by the GUI thread worker and its optional Windows process."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from link_creation import (ConflictAction, CreationResult, LinkSources, TargetPathMode,
                           create_links, retarget_broken_link)
from link_inspection import (LinkInfo, LinkType, ScanCounts, inspect_link, remove_broken_link,
                             remove_scanned_link, repair_link_type, scan_links)


class JobControl(Protocol):
    def isInterruptionRequested(self) -> bool: ...
    def advance(self, value: int, total: int) -> None: ...
    def choose_conflict(self, path: str) -> ConflictAction: ...


type LinkAction = Literal["delete", "remove_broken", "repair", "retarget"]


def scan_batch(job: JobControl, root: str) -> tuple[list[LinkInfo], ScanCounts]:
    """Scan with the executing process's permissions and report an unreadable root."""
    with os.scandir(root):
        pass  # The tree walker skips directories it cannot enumerate.
    counts = ScanCounts()
    return list(scan_links(root, counts=counts, cancelled=job.isInterruptionRequested)), counts


def create_batch(job: JobControl, sources: LinkSources, destination: str, file_type: LinkType | None,
                 folder_type: LinkType | None, path_mode: TargetPathMode, names: dict[str, str]) -> list[CreationResult]:
    """Create the requested batch and return completed rows, including on cancellation."""
    total = len(sources.files) + (len(sources.directories) if sources.mirror_root is None else 0)
    rows = []
    for result in create_links(sources, destination, file_type, folder_type, path_mode,
                               on_conflict=job.choose_conflict, link_names=names,
                               cancelled=job.isInterruptionRequested):
        rows.append(result)
        job.advance(len(rows), total)
    return rows


@dataclass(slots=True)
class Change:
    path: str
    current: LinkInfo | None
    error: str = ""
    hardlinks_left: int | None = None
    refreshed: bool = False


def change_batch(job: JobControl, links: list[LinkInfo], action: LinkAction,
                 destination: str = "", relative: bool = False) -> list[Change]:
    """Apply a confirmed operation and recheck the other members of affected cycles."""
    operations: dict[str, Callable[[LinkInfo], int | None]] = {
        "delete": remove_scanned_link, "remove_broken": remove_broken_link, "repair": repair_link_type,
        "retarget": lambda link: retarget_broken_link(link, destination, relative=relative),
    }
    operation = operations[action]
    repair = action in ("repair", "retarget")
    changes = []
    touched_cycles: dict[str, tuple[str, ...]] = {}
    completed: set[str] = set()
    for i, link in enumerate(links, 1):
        if job.isInterruptionRequested():
            break
        try:
            remaining = operation(link)
            current = inspect_link(link.path) if repair else None
            if repair and (current is None or current.broken or current.auto_repairable):
                raise OSError("The repaired link could not be verified. Scan again.")
            changes.append(Change(link.path, current, hardlinks_left=remaining))
            if link.cycle_members:
                touched_cycles[link.cycle_members[0]] = link.cycle_members
                completed.add(link.path)
        except OSError as exc:
            changes.append(Change(link.path, None, str(exc)))
        job.advance(i, len(links))
    for members in touched_cycles.values():
        for path in members:
            if path not in completed:
                changes.append(Change(path, inspect_link(path), refreshed=True))
    return changes
