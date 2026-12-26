#!/usr/bin/env python3
"""Desktop entry point for the shared PersonalScripts catalog."""

import sys

from utils import *
from launcher.process import ReloadRequest


HELP = """PERSONALSCRIPTS GUI LAUNCHER

Browse project tools by directory or category and run them with optional arguments
and standard or elevated privileges.

Requirements:
  Python 3.13+, PySide6, PyYAML, pathspec and filelock. Windows uses pywin32.
  Command-line tools and Linux elevation requests require a desktop terminal.

Usage:
  python run-script-gui.py
"""


def _show_qt_error(error: Exception) -> None:
    """Report a failed Qt import or initialization before a Qt dialog is available."""
    title = "Cannot open PersonalScripts Launcher"
    message = f"Cannot start PySide6 in {sys.executable}. Check the project requirements.\n\n{error}"
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
        else:
            from tkinter import messagebox
            messagebox.showerror(title, message)
    except Exception:
        print(message, file=sys.stderr)


def main() -> int:
    Console.initialize_ansi_output()
    parser = Console.argument_parser(HELP)
    parser.add_argument("--_reload", type=ReloadRequest.parse)
    request: ReloadRequest | None = parser.parse_args()._reload
    if request and request.elevated and sys.platform == "linux":
        # Linux opens this entry in a terminal so sudo can authenticate before Qt starts.
        System.restart_elevated()

    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        application = QApplication.instance()
        if not isinstance(application, QApplication):
            application = QApplication(sys.argv[:1])
    except Exception as exc:
        _show_qt_error(exc)
        if request:
            request.notify(False)
        return 1

    try:
        from utils.qt_session import desktop_session
        from utils.qt_widgets import configure_qt_application, show_foreground_tool

        elevated = System.is_elevated()
        if request and elevated != request.elevated:
            raise RuntimeError("The launcher did not start with the requested privileges.")
        name = "ps-launcher-admin" if elevated else "ps-launcher-user"
        with desktop_session(name, foreground=True) as session:
            if session is not None:
                configure_qt_application(application)
                from launcher.gui import Launcher

                launcher = Launcher()

                def activate() -> None:
                    show_foreground_tool(application.activeModalWidget() or launcher.window)

                session.listen(activate)
                if request:
                    # The authorization prompt can leave another application in front.
                    activate()
                else:
                    launcher.window.show()
            # A reload can also hand off to an existing window at the requested level.
            if request:
                request.notify(True)
            return application.exec() if session is not None else 0
    except Exception as exc:
        QMessageBox.critical(None, "Cannot open PersonalScripts Launcher", str(exc) or type(exc).__name__)
        if request:
            request.notify(False)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
