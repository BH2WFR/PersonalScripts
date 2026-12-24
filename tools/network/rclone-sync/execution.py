"""Ordered batch execution, retry boundaries, and post-transfer actions.

Internal module; launch ../rclone-sync.py. Requirements: Python 3.13+, project
utils, and PyYAML for schema loading; rclone/native disk tools only when invoked.
"""

from __future__ import annotations

import sys
import os
import subprocess
from . import endpoints as endpoint_ops
from . import models
from . import rclone as backend
from . import schema as schema_ops
from utils import *


def _notify(title: str, body: str) -> None:
    System.notify(title, body)


def _run_task_command(
    task: schema_ops.SyncTask, cmd: list[str], rclone_exe: str, direction: str,
    *, progress: Progress | None = None,
) -> subprocess.CompletedProcess[str]:
    """Validate volume identity and file endpoints immediately before a command.

    Args:
        task: Resolved task, including its selected runtime mode.
        cmd: Transfer/check command, optionally containing --dry-run.
        rclone_exe: Executable for endpoint metadata checks.
        direction: Selected push/pull direction.
        progress: Active path-pair bar for transfer statistics.

    Returns:
        Rclone's result, or exit code 1 without execution if validation fails.

    Raises:
        backend.OperationCancelled: The user cancels validation or execution.
        OSError: Rclone cannot be started for validation or transfer.

    Side effects:
        Prints validation failures; otherwise runs the supplied command.
    """
    try:
        endpoint_ops._validate_volume_endpoints(task, direction)
        backend._validate_file_endpoints(task, rclone_exe, direction)
    except ValueError as exc:
        Progress.write(f"{FLRed}{exc}{CRst}")
        return subprocess.CompletedProcess(cmd, 1)
    return backend._run_interruptible(cmd, progress=progress)


def _run_path_batch(
    tasks: list[schema_ops.SyncTask], commands: list[list[str]], rclone_exe: str, direction: str,
    start: int = 0, precheck: bool = True, dry_run: bool = False,
) -> tuple[int, int]:
    """Run ordered pairs, stopping at the first failed command or pre-check.

    Args:
        tasks: Materialized tasks with shared action and comparison settings.
        commands: Corresponding commands; successful real bisync initialization
            loses its --resync flag in this list for subsequent re-runs.
        rclone_exe: Executable used for file guards and optional pre-checks.
        direction: Selected push/pull direction.
        start: Zero-based first pair to execute; earlier successful pairs are skipped.
        precheck: Run configured pre-checks and existing link repair on initial runs.
            Re-runs skip these, but always retain file endpoint guards.
        dry_run: Append --dry-run, without changing commands or repairing links.

    Returns:
        Exit code and first unfinished index (len(tasks) if fully successful).

    Raises:
        OperationCancelled: User cancellation; remaining pairs are not started.

    Side effects:
        Tracks path pairs and executes rclone sequentially; successful
        earlier transfers are not rolled back when a later pair fails.
    """
    with Progress("Dry run" if dry_run else "Running", "pair", len(tasks), initial=start,
                  enabled=bool(tasks and tasks[0].progress)) as progress:
        for index in range(start, len(tasks)):
            task, command = tasks[index], commands[index]
            progress.status(task.name)
            try:
                if precheck and not dry_run and task.mode in models._DIRECTIONAL_MODES and task.check_before_sync:
                    endpoint_ops._validate_volume_endpoints(task, direction)
                    progress.status(f"Checking {task.name}", force=True)
                    check_cmd = backend.to_check_command(task, rclone_exe, direction=direction)
                    with Progress.external_output():
                        result = backend._run_interruptible(check_cmd)
                    if result.returncode != 0:
                        Progress.write(f"{FLYellow}  -> Pre-sync check reported differences or an error.{CRst}")
                        if task.stop_on_check_failure:
                            Progress.write(f"{FLRed}  -> Stopped because stop-on-check-failure is enabled.{CRst}")
                            return result.returncode, index
                    progress.status(task.name, force=True)
                run_command = [*command, "--dry-run"] if dry_run else command
                result = _run_task_command(task, run_command, rclone_exe, direction, progress=progress)
            except (OSError, ValueError) as exc:
                Progress.write(f"{FLRed}Could not execute pair [{index + 1}/{len(tasks)}]: {exc}{CRst}")
                return 1, index
            if result.returncode != 0:
                Progress.write(f"{FLRed}Pair [{index + 1}/{len(tasks)}] failed; remaining pairs were not started.{CRst}")
                return result.returncode, index
            if not dry_run:
                # Initialization belongs to each pair, including pairs completed on retry.
                commands[index] = [arg for arg in command if arg != "--resync"]
                _, destination = backend.source_dest(task, direction)
                if precheck and task.mode in models._DIRECTIONAL_MODES and task.links and os.path.exists(destination):
                    try:
                        endpoint_ops._validate_volume_endpoints(task, direction)
                    except ValueError as exc:
                        Progress.write(f"{FLRed}{exc}{CRst}")
                        return 1, index
                    _fix_windows_symlinkd(destination)
            progress.update()
    return 0, len(tasks)


def _fix_windows_symlinkd(local_path: str) -> None:
    """After rclone sync with ``--links`` on Windows, convert file-type symlinks
    that point to directories into proper directory-symlinks (symlinkd).

    Leave existing directory symlinks and junctions in place.
    """
    if sys.platform != "win32":
        return
    if Paths.is_symlink_or_junction(local_path) or not os.path.isdir(local_path):
        return
    count = 0
    for root, _, files in Paths.walk_without_links(local_path):
        for name in files:
            full = os.path.join(root, name)
            try:
                if not os.path.islink(full) or Paths.is_windows_directory_symlink(full):
                    continue
                target = os.readlink(full)
                # Resolve the symlink; if it points to a directory, convert to symlinkd
                resolved = full
                try:
                    resolved = os.path.realpath(full)
                except OSError:
                    pass
                if not os.path.isdir(resolved):
                    continue
                os.unlink(full)
                os.symlink(target, full, target_is_directory=True)
                count += 1
            except OSError:
                pass
    if count:
        Progress.write(f"{FLYellow}  -> Fixed {count} broken symlinkd entries{CRst}")
