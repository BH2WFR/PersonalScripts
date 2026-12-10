"""Install per-user desktop launcher entries without shipping binary artifacts."""

from pathlib import Path
import os
import plistlib
import shlex
import subprocess
import sys
import tempfile
from typing import TYPE_CHECKING, cast
from uuid import uuid4

from launcher.process import ROOT, invoking_uid, windows_python

if TYPE_CHECKING:
    # These COM interface types are supplied only by the pywin32 stubs.
    from _win32typing import PyIPersistFile, PyIShellLink  # pyright: ignore[reportMissingModuleSource]

NAME = "PersonalScripts Launcher"
BUNDLE_ID = "org.personalscripts.launcher"


def windows_shortcut(programs: Path) -> Path:
    """Create or refresh our GUI shortcut in the user's Programs folder."""
    import pythoncom
    from win32com import storagecon
    from win32comext.shell import shell

    programs.mkdir(exist_ok=True, parents=True)
    target = programs / f"{NAME}.lnk"
    interface = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    link = cast("PyIShellLink", interface)
    file = cast("PyIPersistFile", interface.QueryInterface(pythoncom.IID_IPersistFile))
    if target.exists():
        file.Load(str(target), storagecon.STGM_READ)
        if link.GetDescription() != NAME:
            raise FileExistsError(f"A different shortcut already exists at {target}.")
    link.SetPath(str(windows_python(True)))
    link.SetArguments(subprocess.list2cmdline([str(ROOT / "run-script-gui.py")]))
    link.SetWorkingDirectory(str(ROOT))
    link.SetDescription(NAME)
    # Stage alongside the destination so the link inherits the Programs folder ACL.
    staged = programs / f".{NAME}-{uuid4().hex}.lnk"
    try:
        file.Save(str(staged), 0)
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)
    return target


def mac_shortcut(applications: Path) -> Path:
    """Publish a Finder application bundle or refresh the executable in our existing bundle."""
    applications.mkdir(exist_ok=True, parents=True)
    target = applications / f"{NAME}.app"
    entry = Path("Contents/MacOS/launcher")
    with tempfile.TemporaryDirectory(dir=applications) as directory:
        bundle = Path(directory) / target.name
        script = bundle / entry
        script.parent.mkdir(parents=True)
        script.write_text("#!/bin/bash\nexec " + shlex.join([sys.executable, str(ROOT / "run-script-gui.py")])
                          + ' "$@"\n', encoding="utf-8", newline="\n")
        script.chmod(0o755)
        info = {"CFBundleName": NAME, "CFBundleIdentifier": BUNDLE_ID, "CFBundleExecutable": "launcher",
                "CFBundlePackageType": "APPL", "CFBundleVersion": "1"}
        (bundle / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        if target.exists():
            plist = target / "Contents/Info.plist"
            if not plist.is_file() or plistlib.loads(plist.read_bytes()).get("CFBundleIdentifier") != BUNDLE_ID:
                raise FileExistsError(f"A different application already exists at {target}.")
            script.replace(target / entry)
        else:
            bundle.rename(target)
    return target


def install_shortcut() -> Path:
    """Install the GUI for the current Windows user or invoking macOS user."""
    if os.name == "nt":
        from win32comext.shell import shell, shellcon
        return windows_shortcut(Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAMS, 0, 0)))
    if sys.platform == "darwin":
        if os.geteuid() == 0:
            import pwd
            account = pwd.getpwuid(invoking_uid())
            subprocess.run(["/usr/bin/sudo", "-H", "-u", f"#{account.pw_uid}", "--",
                            sys.executable, "-m", "launcher.shortcuts"], cwd=ROOT, check=True)
            return Path(account.pw_dir) / "Applications" / f"{NAME}.app"
        return mac_shortcut(Path.home() / "Applications")
    raise OSError("Shortcut installation is available on Windows and macOS.")


if __name__ == "__main__":
    install_shortcut()
