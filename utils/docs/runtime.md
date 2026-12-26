# Environment, system and paths

[Utility index](../README.md)

Implementation: [environment.py](../environment.py), [system.py](../system.py), [paths.py](../paths.py).

## API reference

| Need | Use |
| --- | --- |
| Admin / root detection | `System.is_elevated() -> bool` |
| Pass on a Windows foreground request | `System.allow_set_foreground_window(pid) -> bool` lets one process request focus. The launcher calls it for the verified desktop Explorer before an unelevated launch. Qt desktop sessions use it for the running owner. Invalid IDs, other platforms and denied requests return `False` without blocking startup. |
| Launch a separate Windows task | The internal `_windows_elevation.start_elevated_executable(program, arguments, directory, *, hidden=False)` requests UAC and returns after launch. Link Utilities uses a hidden child for the selected filesystem batch while the desktop window retains its original privileges. |
| Re-execute as admin (force) | `System.restart_elevated()` — supports source and bundled apps, preserves arguments and keeps interactive Windows tools in the caller's console. |
| Legacy elevation entry | `System.try_restart_elevated()` delegates to `restart_elevated()` and returns `True` only when already elevated. |
| Check if a CLI tool is in PATH | `Environment.check_commands(*CmdCheck)` or `Environment.which(name)` |
| OS name / arch / hostname / Linux GUI | `System.get_os_name()`, `System.get_arch()`, `System.get_computer_name()`, `System.get_linux_gui() -> LinuxGui \| None` |
| Native disk inventory | `System.scan_disks() -> DiskScan`; returns `DiskInfo` trees with mounts, labels, filesystems, native IDs, platform details, and partial-query warnings. Windows uses PowerShell 7 Storage/CIM; Linux uses lsblk; macOS uses diskutil. Read-only, never mounts/elevates. Each query times out after 60 seconds. |
| Print env info (conda, python, shell) | `Environment.print_env_info(probe_versions=..., show_elevation=...)`. The launcher enables `show_elevation` to display process elevation below Arch. Disabling version probes avoids starting external tools. Conda details appear only for a Conda interpreter. |
| Desktop notification | `System.notify(title, body)` |
| Open a file in the default app | `System.open_with_default_app(path)` |
| Reveal a file in its folder | `System.reveal_file(path, *, require_selection=False)` selects the entry in Explorer or Finder. On Linux the default opens its parent. Link Utilities passes `require_selection=True` to select the entry using `dbus-send` and the desktop file manager’s `org.freedesktop.FileManager1.ShowItems` service. A missing command or unavailable service raises an error. Windows callers use a COM-initialized thread such as the Qt GUI thread. |
| Check file manager selection support | `System.can_reveal_file()` checks for Explorer, Finder’s open command, or a running or activatable FileManager1 service accessible over the Linux session bus. |
| Open a URL safely (headless-safe) | `System.open_browser_safe(url)` |
| Resolve `$VAR` / `{{placeholders}}` in paths | `Paths.resolve_vars(path, schema_dir=..., script_dir=...)` |
| Expand typed or pasted path patterns | `Paths.expand_input_patterns(paths)` yields existing literal names first, expands variables and globs, and keeps unmatched patterns for reporting. Run it in a worker for GUI inputs. Pass native file selections directly to their consumer. |
| Compare entries in a source list | `Paths.entry_comparison_keys(paths, cancelled=...)` pairs each normalized absolute path with a comparison key. On POSIX it resolves each distinct parent once per call and keeps the final name, including a symlink or hard-link name. On Windows it uses native case normalization. Run it in a worker and keep the first input spelling for display and operations. |
| Locate downloaded resource packs | `Paths.dependencies_directory() -> Path` returns `deps/` under the source project root or beside a standalone executable. Callers select the resource subdirectory and create it when writing. |
| Suggest an edited document name | `Paths.document_output(source, suffix, *, extension=None, directory=None, reserved=(), check_existing=True)` uses the source folder and extension by default. It reuses a matching operation suffix and tries the unnumbered name, then `_2`, `_3`, etc. Pass a collection of reserved batch paths. Set `check_existing=False` only when a later conflict dialog handles occupied files. |
| Fit a single filename component | `Paths.fit_filename(stem, tail, *, byte_limit=None, encoding=None)` shortens only the stem, preserving whole characters and the supplied tail. Defaults to 255 UTF-16 units on Windows and 255 filesystem-encoded bytes on POSIX. Raises if the tail alone exceeds the budget. |
| Suggest an unused filename | `Paths.available_path(path, start=1, limit=10000) -> Path`; retains a free path or tries `stem_1.ext`, `stem_2.ext`, etc.; does not reserve it, so writers must still check collisions |
| Resolve a path against an explicit base directory | `Paths.resolve_path(path, base_dir, expand_environment=True, resolve_symlinks=False) -> str`; native variable expansion preserves undefined references, False avoids re-expanding literal/template results |
| Detect a symbolic link or Windows junction | `Paths.is_symlink_or_junction(path) -> bool` checks the final path entry, including dangling links. Use the standard library predicates when the two types need different handling. |
| Distinguish Windows directory symlinks from file symlinks | `Paths.is_windows_directory_symlink(path) -> bool` reads the link's own directory attribute, even when its target is missing. |
| Traverse a tree without entering descendant links | `Paths.walk_without_links(directory, *, on_error=None)` yields `(root, dirs, files)` top-down, listing descendant symlinks and junctions in `files`. Check the supplied root separately and prune `dirs` in place to limit depth. Directory scan errors are skipped by default. The optional callback receives the `OSError` from `Path.walk` and can report it or raise to stop traversal. |
| Resolve and deduplicate existing directories | `Paths.resolve_directories(paths, base_dir, on_missing=None) -> tuple[str, ...]`; first occurrence wins, optional callback reports each distinct missing directory once |
| DPI awareness (Windows) | `System.enable_dpi_awareness()` before creating windows; requests per-monitor V2 awareness, but does not resize existing widgets. Tk tools also use [TkDpi](tk_dpi.md); Qt retains its native DPI handling. |
| Find bash / pwsh / conda | `Environment.find_bash()`, `Environment.find_pwsh()`, `Environment.find_conda()` |
| Discover a strict runtime and verify its version | `Environment.resolve_runtime(RuntimeKind, executable=..., environment=..., cwd=...) -> tuple[str, str]`; `runtime_candidates(kind, environment, cwd=...)` discovers paths without probes; relative PATH uses cwd, launch paths preserve symlinks |
| Find a program using a child environment | `Environment.which(name, environment=..., cwd=...) -> str \| None`; explicit PATH/PATHEXT search relative to cwd, absolute result preserves symlinks; no options retains native shutil.which behavior |
| Expand templates using an explicit environment | `Paths.expand_template(text, environment, placeholders)`; one pass, undefined references are errors |
| Resolve dependent child environment values | `Paths.resolve_environment(inherited, overrides, literals, placeholders)`; cycles rejected, literal inputs win, self-reference reads inherited value |
| Conda environment name | `Environment.get_conda_env() -> Optional[str]`; checks current `sys.prefix/conda-meta`, not activation variables or path keywords; frozen apps return None; base is identified by its Conda package record, other prefixes use directory names |
| Actual running or selected Python | `Environment.get_python_environment(executable=None, timeout=15) -> PythonEnvironment`; immutable executable, prefix, version, frozen status and optional Conda label. No argument describes the current process without probes; an explicit executable is inspected in an isolated subprocess and invalid results raise ValueError. Prefix, not name, is the authoritative identity. Frozen executable paths are applications, not reusable Python interpreters |
| Interactive Python selection | `Environment.select_python_environment() -> tuple[PythonEnvironment, str \| None] \| None`; shared Windows/macOS current/custom-Conda/custom-Python menu. Validates the chosen installation and interpreter, returns identity plus optional Conda executable, retries invalid choices, and returns None on exit. Internal choice enums keep both menus identical |
| Native Conda launcher | `Environment.find_conda_executable(prefix=None) -> str \| None`; current or supplied prefix locations, then `CONDA_EXE` and PATH; resolves Windows batch wrappers to `Scripts/conda.exe`, searches `bin/conda` and `condabin/conda` on macOS/Linux and checks executability; discovery never classifies the running interpreter |
| Resolve a named Conda environment's Python | `Environment.resolve_conda_python(env_name, timeout=15, conda_executable=None) -> str`; current-environment fast path, otherwise Conda JSON discovery with ambiguity/existence checks. An explicit Conda executable bypasses the fast path and queries only that installation; resolves only, does not activate |
| Prepend literal directories to this process's PATH | `Environment.prepend_path(paths)`; preserves order and the previous PATH, no expansion/deduplication, no trailing empty entry for unset/empty PATH |
| Headless detection | `System.is_headless()` |
| macOS Accessibility permission | `System.check_macos_accessibility_permission(prompt=...)` |
| macOS Screen Recording permission | `System.check_macos_screen_recording_permission(request=...)` |
| Ensure required macOS permissions | `System.ensure_macos_permissions(accessibility=..., screen_recording=..., input_monitoring=...)` checks the requested permissions and waits for approval in a console tool |
| Wait for macOS direct-capture approval | `System.wait_for_macos_screen_capture_approval(capture_probe)` |

## Ownership and invariants

The macOS permission methods delegate native checks to
[`macos_permissions`](macos_permissions.md). GUI tools use its nonblocking
checks and handle deferred user actions in the owning window.

`Environment._conda_environment_name` is the internal metadata classifier shared
by current-process identity and external Python probes. Use public environment
methods instead of duplicating classification or executable discovery.

`system.py` owns the internal `_disk_*` native queries and parsers used by disk
inspection and volume-backed synchronization. `DiskInfo`/`DiskScan` preserve
unknown metadata and partial-scan warnings. Before writing to a volume, callers
must validate scan completeness and the current mount identity.

Privileged Python entries call `System.restart_elevated()` once after argument
parsing and platform checks, before operational output. It returns only in an
elevated process. Entries with explicit arguments pass `entry=__file__, args=argv`
so a relaunch replays the same script and options. Windows prefers gsudo with
interactive input, then Windows sudo in inline mode. Settings that force a new
window or disable input are skipped. Before requesting native UAC elevation,
a warning dialog identifies `ShellExecuteExW` and recommends `scoop install gsudo`.
For console tools, UAC starts a hidden helper that attaches to the caller's console before launching
the tool. Windows may show its usual consent dialog. A console-less GUI can
relaunch directly. A console tool needs an attached console for this fallback.
The caller waits and returns the elevated tool's exit status.

Locale Launcher uses the Windows-specific `start_elevated_executable(program, arguments, directory)`
in `utils._windows_elevation` for a separate target. It selects the executable's
`runas` verb for both EXE and native COM files, takes a Windows command-line
string, and returns after launch. UAC cancellation raises `OSError`.

The PowerShell helper receives the executable and Windows argument string as
Base64-encoded UTF-8 JSON. Empty arguments, Unicode, quotes, repeated spaces,
forward slashes, trailing backslashes, and UNC paths reach the child unchanged.
Commands exceeding gsudo's wrapper length limit skip directly to the next helper.
If elevation fails at that point, the error suggests an Administrator PowerShell
window or installing gsudo with `scoop install gsudo`.
Linux and macOS re-execute through sudo. Linux passes the desktop display and
XDG data variables through sudo for per-user launcher installation.
