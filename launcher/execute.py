"""Dispatch an exact tool path in the current interpreter or a native shell."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import Console, Environment, Input, System, FLRed, CRst
from launcher.catalog import _LauncherConfig, _get_project_dir, _load_launcher_config


def run_py_script(script_path: str, args: list[str]) -> int:
    """Load the tool in the running Python environment and call its main entry."""
    abs_path = os.path.abspath(script_path)
    sys.argv = [script_path, *args]
    sys.path.insert(0, os.path.dirname(abs_path))
    module_name = "_entry_" + abs_path \
        .replace(os.sep, "_") \
        .replace(".", "_") \
        .replace("-", "_") \
        .lstrip("_")

    spec = importlib.util.spec_from_file_location(module_name, abs_path)
    if spec is None or spec.loader is None:
        print(f"{FLRed}Cannot load script: {abs_path}{CRst}", file=sys.stderr)
        return 1

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module

    try:
        spec.loader.exec_module(module)
    except Exception as e:
        print(f"{FLRed}Error loading script {abs_path}: {e}{CRst}", file=sys.stderr)
        return 1

    if not hasattr(module, "main"):
        print(f"{FLRed}Script has no main() function: {abs_path}{CRst}", file=sys.stderr)
        return 1

    try:
        return module.main()
    except SystemExit as e:
        if e.code is None:
            return 0
        if isinstance(e.code, int):
            return e.code
        return 1


def run_sh_script(script_path: str, args: list[str]) -> int:
    """Execute a .sh script via bash."""
    bash = Environment.find_bash()
    if bash is None:
        print(f"{FLRed}Cannot find bash interpreter{CRst}", file=sys.stderr)
        return 1
    result = subprocess.run([bash, script_path] + args, check=False)
    return result.returncode


def run_ps1_script(script_path: str, args: list[str]) -> int:
    """Execute a .ps1 script via PowerShell."""
    pwsh = Environment.find_pwsh()
    if pwsh is None:
        print(f"{FLRed}Cannot find PowerShell interpreter (pwsh/powershell){CRst}", file=sys.stderr)
        return 1
    result = subprocess.run(
        [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script_path] + args,
        check=False,
    )
    return result.returncode


def execute(script_path: str, args: list[str], config: _LauncherConfig) -> int:
    """Apply the configured extension mapping and preserve the tool's exit code."""
    if script_path.endswith(config.script_types["python"].extension):
        return run_py_script(script_path, args)

    if script_path.endswith(config.script_types["bash"].extension):
        return run_sh_script(script_path, args)

    if script_path.endswith(config.script_types["powershell"].extension):
        return run_ps1_script(script_path, args)

    ext = os.path.splitext(script_path)[1]
    print(f"{FLRed}Unsupported script type: `{ext}`{CRst}", file=sys.stderr)
    return 1


def _run_with_terminal_open(args: list[str]) -> int:
    """Wait in the GUI-opened terminal even if the tool exits, crashes or replaces its process."""
    try:
        with subprocess.Popen([sys.executable, __file__, *args]) as child:
            while True:
                try:
                    status = child.wait()
                    break
                except KeyboardInterrupt:
                    # The foreground tool receives Ctrl+C in the same terminal.
                    continue
    except OSError as exc:
        print(f"{FLRed}Cannot start tool:{CRst} {exc}", file=sys.stderr)
        status = 1
    if status < 0 and os.name != "nt":
        status = 128 - status
    if Console.has_interactive_input():
        try:
            Input.prompt(f"\nProcess exited with code {status}. Press Enter to close this terminal...")
        except (EOFError, KeyboardInterrupt):
            pass
    return status


if __name__ == "__main__":
    try:
        Console.initialize_ansi_output()
        if sys.argv[1:2] == ["--keep-terminal-after-exit"]:
            sys.exit(_run_with_terminal_open(sys.argv[2:]))
        if sys.argv[1:2] == ["--elevated"]:
            del sys.argv[1]
            System.restart_elevated(entry=__file__, args=sys.argv[1:])
        config = _load_launcher_config(_get_project_dir())
        Environment.prepend_path(config.extra_env_paths)
        sys.exit(execute(sys.argv[1], sys.argv[2:], config))
    except KeyboardInterrupt:
        Console.print_keyboard_interrupt_message_and_exit()
