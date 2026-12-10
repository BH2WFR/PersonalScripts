#!/usr/bin/env python3
"""Assemble the working tree and a shared, native-platform CPython installation."""

from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from uuid import uuid4
import zipfile

from utils import *


HELP = """PROJECT RELEASE PACKAGER

Update the dependencies in deps/python in place or create a release archive
in BUILD for the current platform. The first build installs portable CPython.

Requirements:
  Python 3.13+, uv on PATH and filelock. Packaging also requires Git.
  Use Conda Python for a clean rebuild (--refresh).
  Internet access on the first build, or populated uv caches.

Usage:
  python package-project.py
  python package-project.py build-runtime [--refresh]
  python package-project.py package [--with-resources] [--refresh]

  No arguments open the menu. Both commands run without prompts.
  build-runtime     Verify or update deps/python and exit.
  package           Create the archive, reusing the runtime when possible.
  --with-resources  Include deps/tools and deps/ocr-models when present.
  --refresh         Build a fresh runtime from scratch.
  Passing packaging flags alone also selects package.
"""

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "BUILD"
RUNTIME = ROOT / "deps" / "python"
REQUIREMENTS = ROOT / "requirements.txt"
PYTHON_VERSION = "3.13"
TARGET = f"{sys.platform}-{platform.machine().lower()}"
RECEIPT = ".personalscripts-runtime"
ROOT_FILES = (
    "run-script.py", "run-script.ps1", "run-script.sh", "run-script.bat", "run-script.command",
    "run-script-gui.py", "run-script-gui.ps1", "run-script-gui.sh", "run-script-gui.bat",
    "run-script-gui.command", "launcher-config.yaml",
    "requirements.txt", "README.md", "README_zh.md", "Environmental_Variables.md", "LICENSE",
)


def interpreter(directory: Path) -> Path:
    """Return the runtime's native Python entry point."""
    return directory / ("python.exe" if os.name == "nt" else "bin/python3")


def runtime_missing() -> bool:
    """Return whether the runtime path is absent or an empty directory."""
    if Paths.is_symlink_or_junction(RUNTIME):
        return False
    return not RUNTIME.exists() or (RUNTIME.is_dir() and not any(RUNTIME.iterdir()))


@contextmanager
def staging_directory(parent: Path, prefix: str) -> Iterator[Path]:
    """Stage beside the destination so published files inherit its normal permissions."""
    stage = parent / f".{prefix}-{uuid4().hex}"
    stage.mkdir()
    try:
        yield stage
    finally:
        shutil.rmtree(stage)


def check_runtime(directory: Path) -> None:
    """Check installed dependency metadata and run the launcher with this Python."""
    python = interpreter(directory)
    subprocess.run(["uv", "pip", "check", "--python", python], check=True)
    env = dict(os.environ, PYTHONNOUSERSITE="1", PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONHOME", None)
    subprocess.run([python, ROOT / "run-script.py", "--list"], env=env, cwd=ROOT,
                   stdout=subprocess.DEVNULL, check=True)


def install_runtime_dependencies(directory: Path, signature: str) -> None:
    """Sync and validate the target, recording success only after its launchers work."""
    python = interpreter(directory)
    subprocess.run(["uv", "pip", "install", "--python", python, "--exact",
                    "--break-system-packages", "pip", "-r", REQUIREMENTS], check=True)
    subprocess.run([python, "-I", ROOT / "_portable_entry_points.py", directory], check=True)
    check_runtime(directory)
    (directory / RECEIPT).write_text(signature, encoding="utf-8")


def prepare_runtime(refresh: bool) -> None:
    """Update a managed runtime in place, or publish a new standalone installation."""
    runtime_id = f"v2 {TARGET} cpython-{PYTHON_VERSION}"
    signature = f"{runtime_id} {hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()}\n"
    marker = RUNTIME / RECEIPT
    missing = runtime_missing()
    if not missing and (Paths.is_symlink_or_junction(RUNTIME) or not marker.is_file()):
        raise ValueError(f"{RUNTIME} already exists outside this packager's management.")
    if not missing and not refresh:
        receipt = marker.read_text(encoding="utf-8")
        if not receipt.startswith(runtime_id + " ") or not interpreter(RUNTIME).is_file():
            raise ValueError("The existing runtime is incompatible or incomplete. Rebuild it with "
                             "conda run -n base python package-project.py build-runtime --refresh")
        if receipt == signature:
            check_runtime(RUNTIME)
            return
        print("Updating portable runtime dependencies in place...", flush=True)
        marker.write_text(f"{runtime_id} pending\n", encoding="utf-8")
        install_runtime_dependencies(RUNTIME, signature)
        return

    RUNTIME.parent.mkdir(exist_ok=True)
    with staging_directory(RUNTIME.parent, "runtime") as stage:
        subprocess.run(["uv", "python", "install", "--no-bin", "--no-registry",
                        "--install-dir", stage, PYTHON_VERSION], check=True)
        # uv may add a minor-version symlink or Windows junction beside the installation.
        candidates = [
            path for path in stage.glob("cpython-*")
            if not Paths.is_symlink_or_junction(path) and interpreter(path).is_file()
        ]
        if len(candidates) != 1:
            raise ValueError(f"Expected one standalone CPython installation in {stage}; found {len(candidates)}.")
        candidate = candidates[0]
        install_runtime_dependencies(candidate, signature)
        previous = stage / "previous"
        if RUNTIME.exists():
            RUNTIME.rename(previous)
        try:
            candidate.rename(RUNTIME)
            check_runtime(RUNTIME)
        except BaseException:
            if RUNTIME.exists():
                RUNTIME.rename(candidate)
            if previous.exists():
                previous.rename(RUNTIME)
            raise


def release_files(with_resources: bool) -> Iterator[Path]:
    """Select tracked project files and local runtime assets for this archive."""
    yield from (ROOT / name for name in ROOT_FILES)
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "tools", "utils", "launcher"], cwd=ROOT)
    for entry in tracked.split(b"\0"):
        if entry:
            path = ROOT / os.fsdecode(entry)
            if os.path.lexists(path):
                yield path

    directories = [RUNTIME]
    if with_resources:
        directories.extend(ROOT / "deps" / name for name in ("tools", "ocr-models"))
    for directory in directories:
        if directory.is_junction():
            raise ValueError(f"Resource directory is a junction: {directory}")
        if directory.is_dir():
            for parent, folders, files in directory.walk():
                folders[:] = sorted(name for name in folders if name != "__pycache__" and not name.startswith(".download-"))
                for name in folders:
                    path = parent / name
                    if path.is_junction():
                        raise ValueError(f"Resource directory is a junction: {path}")
                for name in sorted(files):
                    yield parent / name


def write_archive(with_resources: bool) -> Path:
    """Stream files into a temporary archive, then publish the completed archive."""
    windows = os.name == "nt"
    filename = f"PersonalScripts-{TARGET}" + (".zip" if windows else ".tar.gz")
    with staging_directory(BUILD, "archive") as stage:
        archive = stage / filename
        if windows:
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as out:
                for path in release_files(with_resources):
                    if path.is_junction():
                        raise ValueError(f"Archive entry is a junction: {path}")
                    if not path.resolve().is_relative_to(ROOT):
                        raise ValueError(f"Resource link points outside the project: {path}")
                    out.write(path, path.relative_to(ROOT))
        else:
            with tarfile.open(archive, "w:gz", compresslevel=1) as tar:
                for path in release_files(with_resources):
                    if path.is_symlink() and (path.readlink().is_absolute() or not path.resolve().is_relative_to(ROOT)):
                        raise ValueError(f"Resource link is not portable: {path}")
                    tar.add(path, arcname=path.relative_to(ROOT), recursive=False)
        destination = BUILD / filename
        archive.replace(destination)
    return destination


def main() -> int:
    """Select a release task and serialize changes to the runtime and archives."""
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("command", nargs="?", choices=("build-runtime", "package"))
    parser.add_argument("--with-resources", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    packaging_flags = args.with_resources or args.refresh
    if args.command == "build-runtime" and args.with_resources:
        parser.error("--with-resources is a packaging option; use it with package")
    Console.print_banner("PROJECT RELEASE PACKAGER")
    interactive = args.command is None and not packaging_flags
    task = args.command or "package"
    if interactive:
        task = Menu.select([
            MenuOption(["1"], "Update or create the portable Python environment", "build-runtime"),
            MenuOption(["2"], "Create a project release archive", "package"),
            MenuOption(["3"], "Rebuild Python runtime and create release archive", "rebuild-package"),
        ], prompt="Select a task (Enter to exit)")
        if task is None:
            return 0

    refresh = args.refresh or task == "rebuild-package"
    if refresh and Environment.get_conda_env() is None:
        print("A clean rebuild requires Conda Python. Start the packager with:\n"
              "  conda run --no-capture-output -n base python package-project.py", file=sys.stderr)
        return 1
    package = task != "build-runtime"
    commands = [CmdCheck("uv", hints={"any": "Install uv on the build machine."})]
    if package:
        commands.append(CmdCheck("git"))
    if not Environment.check_commands(*commands):
        return 1
    try:
        from filelock import FileLock, Timeout
    except ImportError as exc:
        print(f"Missing build dependency {exc.name}: python -m pip install filelock", file=sys.stderr)
        return 1
    with_resources = args.with_resources
    if interactive and package:
        with_resources = Menu.select([
            MenuOption(["Y"], "Include local tools and OCR models", True),
            MenuOption(["N"], "Skip optional tools and models", False),
        ], prompt="Include deps/tools and deps/ocr-models?", default_key="N") is True
    try:
        BUILD.mkdir(exist_ok=True)
        with FileLock(BUILD / "package-project.lock", timeout=0):
            if interactive and not package and runtime_missing():
                create = Menu.select([
                    MenuOption(["Y"], "Create the portable Python environment", True),
                    MenuOption(["N"], "Cancel", False),
                ], prompt="No portable Python environment found in deps/python. Create one?", default_key="N")
                if create is not True:
                    return 0
            prepare_runtime(refresh=refresh)
            if not package:
                print(f"{FLGreen}Runtime ready:{CRst} {FGray}{RUNTIME}{CRst}")
                return 0
            print(f"Writing archive for {TARGET}...", flush=True)
            destination = write_archive(with_resources)
    except Timeout:
        print("Another release build is running.", file=sys.stderr)
        return 1
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"{FLRed}Build failed:{CRst} {exc}", file=sys.stderr)
        return 1
    print(f"{FLGreen}Saved:{CRst} {destination} ({destination.stat().st_size / 1024**2:.1f} MiB)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
