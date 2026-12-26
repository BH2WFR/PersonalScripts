# Shared utilities

`utils/__init__.py` re-exports the public classes and ANSI constants used by
project scripts through `from utils import *`. Implementations belong in their
canonical modules. Import Qt controls from `utils.qt_widgets` and Qt image
helpers from `utils.qt_images`. Ordinary utility imports do not load Qt, PyMuPDF, Pillow or
application packages.

Use this index to read only the reference needed for a task. References describe
the public calls and important ownership boundaries; module docstrings and
signatures provide implementation-level detail. When editing utils, update the
corresponding `docs/*.md` in the same change to reflect the affected API, behavior
and important internal reuse boundaries. Keep this index aligned with module
ownership and public exports.

## API reference

| Topic | Public interface | Canonical modules |
| --- | --- | --- |
| [Configuration](docs/config.md) | ConfigStore (per-user settings, including under sudo), ConfigBusyError, EncryptedValue | [config.py](config.py) |
| [Environment, system and paths](docs/runtime.md) | Environment, PythonEnvironment, RuntimeKind, System, LinuxGui, DiskInfo, DiskScan, Paths (including link detection, path comparison and project dependency locations) | [environment.py](environment.py), [system.py](system.py), [paths.py](paths.py) |
| [Console and interaction](docs/terminal.md) | Console, Progress, Input, RangeParity, Menu, MenuOption, Cursor, CmdCheck, ANSI constants | [console.py](console.py), [progress.py](progress.py), [input.py](input.py), [menu.py](menu.py), [menu_option.py](menu_option.py), [cursor.py](cursor.py), [cmd_check.py](cmd_check.py), [ansi.py](ansi.py) |
| [PDF](docs/pdf.md) | Pdf, PdfBookmark, PdfPasswordRequired, PdfProtection | [pdf.py](pdf.py) |
| [LLM](docs/llm.md) | Llm, LlmSettings, LlmReasoning, LlmResponse, LlmProfile, LlmProfiles | [llm.py](llm.py); private [_llm_qt.py](_llm_qt.py) |
| [Fonts](docs/font.md) | Font, FontFace, FontStyle | [font.py](font.py) |
| [Keyboard](docs/keyboard.md) | Keyboard, WindowsScanCode, ScanCodePrefix | [keyboard.py](keyboard.py), native output via explicit [Windows](windows_input.py) and [macOS](macos_input.py) imports |
| [Windows event decoding](docs/windows_events.md) | DeviceEjectionEvent, DeviceRemovalVetoEvent, parse_device_ejection_event, parse_device_removal_veto_event (explicit import) | [windows_events.py](windows_events.py) |
| [Path and text transformations](docs/text_transforms.md) | Terminal path parsing, lexical path conversion, Unicode styles, character widths and line cleanup | [path_text.py](path_text.py), [text_transforms.py](text_transforms.py) |
| [Unicode text](docs/unicode_text.md) | UnicodeText, UnicodeCharacter, UnicodeReport, TextStatistics | [unicode_text.py](unicode_text.py) |
| [Rime text dictionaries](docs/rime.md) | Rime, RimeEntry, RimeFormat, RimeReadResult (explicit import) | [rime.py](rime.py) |
| [Tk DPI scaling](docs/tk_dpi.md) | TkDpi | [tk_dpi.py](tk_dpi.py) |
| [Tk text input](docs/tk_input.md) | TkTextInput | [tk_input.py](tk_input.py) |
| [GUI theme colors](docs/qt.md#theme-colors) | Native text and button palettes, Qt theme detection and window palette previews, live text and emphasis styles, fluorescent text highlighting, color swatches | [gui_colors.py](gui_colors.py), [qt_styles.py](qt_styles.py) |
| [Qt button icons](docs/qt.md#button-icons) | ButtonIcon | [qt_button_icons.py](qt_button_icons.py) |
| [Qt taskbar progress](docs/qt.md#taskbar-progress) | TaskbarProgress | [qt_taskbar.py](qt_taskbar.py) |
| [Qt application setup and controls](docs/qt.md) | configure_qt_application, on_layout_metrics_change, set_compact_table_rows, set_bold, monospace_ui_font, with_cjk_fallbacks, show_cursor_tooltip, show_foreground_tool, show_nonactivating_tool, NoWheelComboBox, NoWheelSpinBox, NoWheelDoubleSpinBox, install_no_wheel_controls | [qt_widgets.py](qt_widgets.py) |
| [Qt desktop sessions](docs/qt.md#desktop-sessions) | desktop_session, DesktopSession.listen | [qt_session.py](qt_session.py) |
| [Window picking and region selection](docs/window_selection.md) | WindowTarget, WindowLookup, window_lookup, WindowPicker, WindowOutline, RegionFrame (explicit imports) | [window_target.py](window_target.py), [qt_window_picker.py](qt_window_picker.py), [qt_region_frame.py](qt_region_frame.py) |
| [macOS tool windows](docs/qt.md) | order_window_front, include_in_app_expose, nonactivating_qt_session | [macos_windows.py](macos_windows.py) |
| [macOS privacy permissions](docs/macos_permissions.md) | MacAccess, has_access, require_access, request_microphone, ensure_usage_descriptions, check_automation_result | [macos_permissions.py](macos_permissions.py) |
| [Qt file-manager drops](docs/qt.md#file-manager-drops) | FileDropTarget, FileDropFilter | [qt_file_drops.py](qt_file_drops.py) |
| [Qt clipboard text and file paths](docs/qt.md#clipboard-file-paths) | original_mime_text, file_selection_urls, local_file_paths, copied_path_from_text, copied_paths_from_text, read_clipboard_path_input, read_clipboard_paths, clipboard_file_paths | [qt_clipboard.py](qt_clipboard.py) |
| [Qt images](docs/qt.md#image-operations) | qimage_from_pillow, copy_image_to_clipboard, save_png | [qt_images.py](qt_images.py) |

## Imports from category scripts

For entries directly inside `tools/<category>/`:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from utils import *  # noqa: E402
```

Adjust the parent depth for other locations; a file directly inside `tmp/`
uses `parents[1]`. Private packages follow their entry's existing loader.

CLI entries keep authored help in a top-level `HELP` string. Use
`Console.argument_parser(HELP)` for argument parsing with that exact help text;
see the [terminal reference](docs/terminal.md).

## Maintenance

Reuse existing helpers before adding new ones. Shared behavior belongs in the
module responsible for it; application models, prompts and workflows remain in
their tool packages. Keep dependencies lazy where the feature is optional and
keep utilities independent of application imports. Private helpers are internal
composition points, not APIs for scripts.

Project-wide conventions and dependency placement are in
[AGENTS.md](../AGENTS.md). Test files live in [test/](../test/); run only the
relevant tests for the changed behavior.
