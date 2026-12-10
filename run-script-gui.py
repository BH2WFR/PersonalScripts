#!/usr/bin/env python3
"""Desktop entry point for the shared PersonalScripts catalog."""

import sys

from utils import *


HELP = """PERSONALSCRIPTS GUI LAUNCHER

Browse project tools and launch them in separate windows with optional arguments.

Requirements:
  Python 3.13+, PySide6, PyYAML, pathspec and filelock. Windows uses pywin32.
  Command-line tools require a desktop terminal.

Usage:
  python run-script-gui.py
"""


def main() -> int:
    Console.initialize_ansi_output()
    Console.argument_parser(HELP).parse_args()
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError as exc:
        message = f"Cannot load PySide6 in {sys.executable}. Install the project requirements.\n{exc}"
        if sys.stdout is None and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "PersonalScripts Launcher", 0x10)
        else:
            print(message, file=sys.stderr)
        return 1
    from utils.qt_widgets import configure_qt_application

    application = QApplication.instance()
    if not isinstance(application, QApplication):
        application = QApplication(sys.argv)
    configure_qt_application(application)
    try:
        from launcher.gui import Launcher
        launcher = Launcher()
    except Exception as exc:
        QMessageBox.critical(None, "Cannot open PersonalScripts Launcher", str(exc))
        return 1
    launcher.window.show()
    return application.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
