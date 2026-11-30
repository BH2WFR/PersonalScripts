"""Packager worker run by the portable interpreter after dependency installation."""

from importlib.metadata import distributions
import os
from pathlib import Path
import sys
import sysconfig


def make_entry_points_portable(directory: Path) -> None:
    """Rewrite installed wheel launchers relative to the target interpreter."""
    if directory.resolve() != Path(sys.prefix).resolve():
        raise ValueError("Run this worker with the target runtime's Python.")
    from distlib.scripts import ScriptMaker  # pyright: ignore[reportMissingImports]

    windows = os.name == "nt"
    scripts = Path(sysconfig.get_path("scripts"))
    maker = ScriptMaker(None, str(scripts))
    maker.executable = r"<launcher_dir>\..\python.exe" if windows else "/usr/bin/python3"
    maker.clobber = True
    maker.variants.intersection_update({""})
    for distribution in distributions(path=[sysconfig.get_path("purelib")]):
        for entry in distribution.entry_points:
            if entry.group not in {"console_scripts", "gui_scripts"}:
                continue
            destination = scripts / (entry.name + ".exe" if windows else entry.name)
            if destination.parent != scripts or not destination.is_file():
                continue
            maker.make(f"{entry.name} = {entry.value}", options={"gui": entry.group == "gui_scripts"})
            if not windows:
                _, body = destination.read_bytes().split(b"\n", 1)
                destination.write_bytes(
                    b"#!/bin/sh\n'''exec' \"$(dirname -- \"$0\")/python3\" \"$0\" \"$@\"\n' '''\n" + body
                )


if __name__ == "__main__":
    make_entry_points_portable(Path(sys.argv[1]))
