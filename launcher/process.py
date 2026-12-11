"""Independent tool processes and native desktop terminal selection."""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from utils import System

ROOT = Path(__file__).resolve().parents[1]


def split_arguments(text: str) -> list[str]:
    """Parse an argument field using the native quoting convention, without a shell."""
    if os.name != "nt":
        return shlex.split(text)
    import ctypes
    from ctypes import wintypes

    argc = ctypes.c_int()
    parse = ctypes.windll.shell32.CommandLineToArgvW
    parse.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int))
    parse.restype = ctypes.POINTER(wintypes.LPWSTR)
    result = parse("launcher " + text, ctypes.byref(argc))
    if not result:
        raise ctypes.WinError()
    try:
        return result[1:argc.value]
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = (ctypes.c_void_p,)
        free.restype = ctypes.c_void_p
        free(result)


def windows_python(gui: bool) -> Path:
    """Select the console or windowed interpreter from the active runtime."""
    path = Path(sys.executable).with_name("pythonw.exe" if gui else "python.exe")
    if not path.is_file():
        raise FileNotFoundError(f"Python executable not found: {path}")
    return path


def _desktop_shell_execute(command: list[str]) -> None:
    """Ask the non-elevated desktop Explorer process to start a tool."""
    import win32api
    import win32con
    import win32process
    import win32security
    from win32com.client.dynamic import Dispatch

    # SWC_DESKTOP and SWFO_NEEDDISPATCH select the desktop even with all folders closed.
    desktop = Dispatch("Shell.Application").Windows().FindWindowSW(0, 0, 8, 0, 1)
    if desktop is None:
        raise OSError("No desktop Explorer session was found.")
    _, pid = win32process.GetWindowThreadProcessId(desktop.HWND)
    process = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    try:
        token = win32security.OpenProcessToken(process, win32con.TOKEN_QUERY)
        try:
            if win32security.GetTokenInformation(token, win32security.TokenElevation):
                raise OSError("The desktop Explorer session is elevated.")
        finally:
            win32api.CloseHandle(token)
    finally:
        win32api.CloseHandle(process)
    desktop.Document.Application.ShellExecute(command[0], subprocess.list2cmdline(command[1:]), str(ROOT), "open", 1)


def _start_windows(command: list[str], console: bool, unelevated: bool) -> None:
    if unelevated and System.is_elevated():
        _desktop_shell_execute(command)
    else:
        subprocess.Popen(command, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE if console else 0)


def invoking_uid() -> int:
    """Identify the original non-root desktop user for a launch from sudo."""
    uid = os.environ.get("SUDO_UID")
    if uid and uid.isdecimal() and int(uid) > 0:
        return int(uid)
    if sys.platform == "darwin":
        owner = os.stat("/dev/console").st_uid
        if owner > 0:
            return owner
    raise OSError("Cannot identify the original desktop user for an unelevated launch.")


def _terminal_command(command: list[str], elevated: bool) -> list[str]:
    if sys.platform == "darwin":
        # Terminal belongs to the desktop session, even if the GUI was run with sudo.
        if elevated:
            command = ["/usr/bin/sudo", "--", *command]
        script = ('on run argv\n'
                  'tell application "Terminal"\nactivate\ndo script (item 1 of argv)\nend tell\nend run')
        line = f"cd {shlex.quote(str(ROOT))} && exec {shlex.join(command)}"
        return ["/usr/bin/osascript", "-e", script, line]
    for program, flag in (("xterm", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"),
                          ("x-terminal-emulator", "-e"), ("xfce4-terminal", "-x")):
        executable = shutil.which(program)
        if executable:
            if elevated and program != "xterm":
                command = ["sudo", "--", *command]
            return [executable, flag, *command]
    raise FileNotFoundError("No supported desktop terminal was found.")


def launch_tool(path: Path, args: list[str], *, gui: bool, unelevated: bool, prefer_terminal: bool,
                keep_terminal_after_exit: bool = False) -> None:
    """Launch an exact catalog entry in its own process under the chosen identity."""
    python = str(windows_python(gui)) if os.name == "nt" else sys.executable
    # The child applies project PATH settings even when started through Explorer or Terminal.
    command = [python, str(ROOT / "launcher" / "execute.py")]
    if keep_terminal_after_exit and not gui:
        command.append("--keep-terminal-after-exit")
    command.extend([str(path), *args])
    if os.name == "nt":
        wt = shutil.which("wt.exe") if prefer_terminal and not gui else None
        # Terminal parses semicolons as commands and reconstructs its child's command line.
        if wt and all(arg and ";" not in arg and '"' not in arg for arg in command):
            try:
                _start_windows([wt, "-w", "new", "new-tab", "-d", str(ROOT), *command], False, unelevated)
                return
            except OSError:
                pass
        _start_windows(command, not gui, unelevated)
        return

    elevated = os.geteuid() == 0
    if not gui:
        command = _terminal_command(command, elevated and not unelevated)
        if sys.platform == "darwin":
            # Terminal opens a window asynchronously. Wait for its Apple event reply
            # so a denied automation request is reported in the launcher.
            from utils.macos_permissions import check_automation_result
            if elevated:
                command = ["/usr/bin/sudo", "-H", "-u", f"#{invoking_uid()}", "--", *command]
            reply = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            check_automation_result(reply, "Terminal")
            return
    if elevated and unelevated:
        import pwd
        account = pwd.getpwuid(invoking_uid())
        env = dict(os.environ, HOME=account.pw_dir, USER=account.pw_name, LOGNAME=account.pw_name)
        for key in ("SUDO_UID", "SUDO_GID", "SUDO_USER", "SUDO_COMMAND"):
            env.pop(key, None)
        subprocess.Popen(command, cwd=ROOT, start_new_session=True, env=env, user=account.pw_uid,
                         group=account.pw_gid, extra_groups=os.getgrouplist(account.pw_name, account.pw_gid))
    else:
        subprocess.Popen(command, cwd=ROOT, start_new_session=True)
