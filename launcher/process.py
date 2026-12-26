"""Independent tool processes and native desktop terminal selection."""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum, auto
from uuid import UUID

from utils import System

ROOT = Path(__file__).resolve().parents[1]


class LaunchMode(Enum):
    """Privilege level requested for the child process."""

    INHERIT = auto()
    ELEVATED = auto()
    UNELEVATED = auto()


@dataclass(frozen=True, slots=True)
class ReloadRequest:
    """One launcher replacement and its one-time, loopback-only startup acknowledgement."""

    elevated: bool
    port: int
    token: UUID

    @classmethod
    def parse(cls, value: str) -> ReloadRequest:
        """Read the private argument passed to the replacement launcher."""
        level, port, token = value.split(":")
        if level not in ("elevated", "unelevated") or not 1024 <= int(port) <= 65535:
            raise ValueError("Invalid launcher reload request.")
        return cls(level == "elevated", int(port), UUID(hex=token))

    def start(self) -> None:
        """Start the GUI entry directly so it can report its own initialization errors."""
        mode = LaunchMode.ELEVATED if self.elevated else LaunchMode.UNELEVATED
        value = f"{mode.name.lower()}:{self.port}:{self.token.hex}"
        _launch_python([str(ROOT / "run-script-gui.py"), "--_reload", value],
                       gui=True, mode=mode, prefer_terminal=False)

    def reply(self, ready: bool) -> bytes:
        """Identify the result of this specific reload, ignoring stale replies."""
        return self.token.bytes + (b"ready" if ready else b"failed")

    def notify(self, ready: bool) -> None:
        """Tell the original launcher whether the replacement window opened."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(self.reply(ready), ("127.0.0.1", self.port))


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
    from pywintypes import com_error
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
    shell = desktop.Document.Application
    # Explorer starts the child on our behalf. Let it pass on the user's focus
    # request, even when the child will in turn activate an existing instance.
    System.allow_set_foreground_window(pid)
    try:
        shell.ShellExecute(command[0], subprocess.list2cmdline(command[1:]), str(ROOT), "open", 1)
    except com_error as exc:
        # Use the same Windows Terminal fallback as a failed direct launch.
        raise OSError(str(exc)) from exc


def _start_windows(command: list[str], console: bool, via_explorer: bool) -> None:
    if via_explorer:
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


def _mac_desktop_command(command: list[str]) -> list[str]:
    """Let macOS initialize the user's groups, which may exceed the setgroups limit."""
    return ["/usr/bin/sudo", "-n", "-H", "-u", f"#{invoking_uid()}", "--", "/usr/bin/env",
            "-u", "SUDO_UID", "-u", "SUDO_GID", "-u", "SUDO_USER", "-u", "SUDO_COMMAND", *command]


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


def _mac_elevated_gui(command: list[str]) -> None:
    """Request authorization for a detached GUI child, keeping the invoking user's settings."""
    # Authorization alone can leave the root process outside the desktop's
    # LaunchServices session. Join it without dropping the child's root UID.
    uid = os.getuid()
    script = """on run argv
        set cmd to "cd " & quoted form of (item 1 of argv) & " && exec"
        repeat with arg in rest of argv
            set cmd to cmd & " " & quoted form of (contents of arg)
        end repeat
        do shell script cmd & " </dev/null >/dev/null 2>&1 &" with administrator privileges
    end run"""
    reply = subprocess.run(
        ["/usr/bin/osascript", "-e", script, str(ROOT), "/bin/launchctl", "asuser", str(uid),
         "/usr/bin/env", f"SUDO_UID={uid}", f"SUDO_GID={os.getgid()}", *command],
        cwd=ROOT, capture_output=True, text=True,
    )
    if reply.returncode:
        raise OSError(reply.stderr.strip() or "Administrator authorization failed.")


def launch_tool(path: Path, args: list[str], *, gui: bool, mode: LaunchMode, prefer_terminal: bool,
                keep_terminal_after_exit: bool = False) -> None:
    """Launch an exact catalog entry in its own process under the chosen identity."""
    # The child applies project PATH settings even when started through Explorer or Terminal.
    command = [str(ROOT / "launcher" / "execute.py")]
    if keep_terminal_after_exit and not gui:
        command.append("--keep-terminal-after-exit")
    # Request elevation inside the new terminal so a password prompt has a TTY.
    if mode is LaunchMode.ELEVATED and (not gui or sys.platform == "linux"):
        command.append("--elevated")
    command.extend([str(path), *args])
    _launch_python(command, gui=gui, mode=mode, prefer_terminal=prefer_terminal)


def _launch_python(args: list[str], *, gui: bool, mode: LaunchMode, prefer_terminal: bool) -> None:
    """Share interpreter selection and OS privilege changes between tools and the launcher."""
    python = str(windows_python(gui)) if os.name == "nt" else sys.executable
    elevated = System.is_elevated()
    elevate = mode is LaunchMode.ELEVATED and not elevated
    unelevated = mode is LaunchMode.UNELEVATED
    command = [python, *args]
    if os.name == "nt":
        if gui and elevate:
            from utils._windows_elevation import start_elevated_executable
            start_elevated_executable(python, subprocess.list2cmdline(command[1:]), str(ROOT))
            return
        # Keep the same launch identity if Windows Terminal needs a console fallback.
        via_explorer = elevated and unelevated
        wt = shutil.which("wt.exe") if prefer_terminal and not gui else None
        # Terminal parses semicolons as commands and reconstructs its child's command line.
        if wt and all(arg and ";" not in arg and '"' not in arg for arg in command):
            try:
                _start_windows([wt, "-w", "new", "new-tab", "-d", str(ROOT), *command], False, via_explorer)
                return
            except OSError:
                pass
        _start_windows(command, not gui, via_explorer)
        return

    if gui and elevate and sys.platform == "darwin":
        _mac_elevated_gui(command)
        return
    if not gui or elevate:
        command = _terminal_command(command, elevated and not unelevated)
        if sys.platform == "darwin":
            # Terminal opens a window asynchronously. Wait for its Apple event reply
            # so a denied automation request is reported in the launcher.
            from utils.macos_permissions import check_automation_result
            if elevated:
                command = _mac_desktop_command(command)
            reply = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            check_automation_result(reply, "Terminal")
            return
    if elevated and unelevated and sys.platform == "darwin":
        subprocess.Popen(_mac_desktop_command(command), cwd=ROOT, start_new_session=True)
    elif elevated and unelevated:
        import pwd
        account = pwd.getpwuid(invoking_uid())
        env = dict(os.environ, HOME=account.pw_dir, USER=account.pw_name, LOGNAME=account.pw_name)
        for key in ("SUDO_UID", "SUDO_GID", "SUDO_USER", "SUDO_COMMAND"):
            env.pop(key, None)
        subprocess.Popen(command, cwd=ROOT, start_new_session=True, env=env, user=account.pw_uid,
                         group=account.pw_gid, extra_groups=os.getgrouplist(account.pw_name, account.pw_gid))
    else:
        subprocess.Popen(command, cwd=ROOT, start_new_session=True)
