# Qt controls and images

[Utility index](../README.md)

Implementations: [qt_widgets.py](../qt_widgets.py) and [qt_images.py](../qt_images.py).

## API reference

| Need | Use |
| --- | --- |
| Show an interactive tool window | `show_foreground_tool(widget)` shows or restores the window and requests keyboard focus. On macOS it makes a one-time activation request 100 ms after showing the window. Capture any source window or selection before calling it. |
| Show a no-focus tool window | `show_nonactivating_tool(widget)` shows a configured tool window and preserves the typing target. It applies the native Windows nonactivation style before display and raises the panel on macOS. |
| Raise a native Cocoa window | `utils.macos_windows.order_window_front(window, activate=...)` restores a minimized NSWindow and raises it. Use `True` for interactive windows and `False` for nonactivating panels. Both Qt helpers load PyObjC on demand on Cocoa. If it is unavailable, they use Qt to raise the window. |
| Start a standalone macOS Qt overlay | Enter `utils.macos_windows.nonactivating_qt_session()` before creating QApplication and keep the context through the event loop so Qt startup also preserves the source application's focus. |
| Include a pinned window in App Exposé | On the Cocoa platform, call `utils.macos_windows.include_in_app_expose(int(widget.winId()))` on the GUI thread after setting the window flags. It preserves the window level, focus and Spaces settings. App Exposé lists windows of the selected app, so another app’s nonactivating overlays are exempt. |
| Show feedback near the mouse | `show_cursor_tooltip(text, duration_ms=..., parent=None)` displays a timed Qt tooltip at the current global cursor position and preserves keyboard focus. Import it from `utils.qt_widgets` and call it on the GUI thread. |
| Set up a PySide6 tool | `configure_qt_application(application, style="Fusion")` applies the style, CJK fallback families and wheel guards. Pass a Fusion-based proxy style when the tool supplies one. |
| Keep custom logical dimensions current | `on_layout_metrics_change(widget, refresh)` calls the no-argument callback immediately and coalesces font, style and screen changes until the widget has processed them. Use it for constraints such as a fixed number of visible rows. Let the layout and native size hints handle ordinary controls. |
| Compact a large single-line text table | Call `set_compact_table_rows(table)` once during setup. It sets a uniform default row height from the view font, grid and native header minimum, and refreshes it on layout metric changes without querying model cells. For variable-sized content such as icons, wrapped text or custom delegates, use content-based sizing. |
| Customize an editor or label font | `with_cjk_fallbacks(font) -> QFont` returns a copy with installed Chinese, Japanese and Korean fallbacks appended to the requested families. Size, weight and style hint are preserved. |
| Use a monospaced UI font | `monospace_ui_font() -> QFont` uses the configured application size on macOS and the system fixed-font size on Windows and Linux. It prefers Consolas, then the platform fixed family, Menlo and DejaVu Sans Mono, with the shared regional glyph fallbacks. |
| Qt inputs without wheel edits | Explicitly import `NoWheelComboBox`, `NoWheelSpinBox`, `NoWheelDoubleSpinBox`, `install_no_wheel_controls` from `utils.qt_widgets`; subclasses ignore wheel edits even with focus; idempotent `install_no_wheel_controls(application)` also protects native dialog editors without blocking popup-list scrolling |

## Desktop sessions

Use `with desktop_session(prefix) as owner` from [qt_session.py](../qt_session.py)
after creating the Qt application. If `owner` is `None`, the running instance
has acknowledged this launch. Exit without creating another window. Otherwise
register `owner.listen(callback)` and keep the context open through the event
loop. The callback takes no arguments and runs on the GUI thread.

The prefix identifies one instance per user and desktop session. The launcher
uses separate prefixes for standard and elevated windows and passes
`foreground=True` to let the second Windows process grant the owner permission
to take focus through [`System.allow_set_foreground_window()`](runtime.md).
The owner calls `show_foreground_tool()` to restore its window even if Windows declines the request.
Screen Mask uses one prefix and separate `suffix` values on `desktop_session()`
and `listen()` to route solid and hollow requests to the same process.

Only the process holding the lock may replace a stale local socket. The lock
defaults to Qt's temporary directory. Pass an existing `lock_directory` to keep
an established lock location. Lock failures and unacknowledged requests raise
an error. Closing the context releases all listeners before unlocking.

## Taskbar progress

Call `TaskbarProgress.for_window(window)` from `utils.qt_taskbar` on the GUI thread
before showing a top-level window. Rebinding controls reuses the same instance.
Use `set_progress(done, total, paused=False)` for measured work, `set_progress()`
for an unknown total and `clear()` on every terminal path. The application owns
the unit of work, its in-window progress bar and any completion notifications.

On Windows, the helper uses `WindowSubclass` to wait for `TaskbarButtonCreated`
and sends whole percentages to `ITaskbarList3`. Explorer can recreate the button
during a job. The latest state is replayed when that happens. Other platforms
and offscreen Qt sessions skip native calls.

## Button icons

Import `ButtonIcon` from [qt_button_icons.py](../qt_button_icons.py) and bind
matching actions after form setup, e.g. `ButtonIcon.COPY.apply_to(copy_button, copy_all_button)`.
The helper uses the current Qt icon theme and falls back to the widget style
when it provides an equivalent icon. It preserves existing icons and keeps
text beside icons on labeled tool buttons. For buttons that change action,
update the icon together with the caption.

## Theme colors

Import Qt styling helpers from [qt_styles.py](../qt_styles.py). After creating
the application, `is_dark_theme(widget)` prefers the Qt system scheme and uses
its top-level window's active `QPalette.Window` background when the scheme is
unknown. Omitting the widget uses the application palette for that fallback.
For a manual preview, `set_window_theme_palette(widget, palette)` makes that window
use its explicit palette for both native and semantic colors. All controls in a window use the same mode. A view's `Base` brush only supplies
the background for tinted status cells. Scheme signals and palette changes are
coalesced until Qt has updated its palette; moving controls between windows
also refreshes their styles. The theme observer keeps its last colors on the Qt
object so callbacks retain their state when PySide recreates a Python wrapper.

| Use | API |
| --- | --- |
| Semantic widget text | `set_text_style(widget, color, bold=False)` accepts red, brown, blue, cyan, green, magenta, orange or gray. Pass `None` to restore the default. |
| Emphasized push or tool button | `set_button_style(button, color, tone="dark")` supports blue, red, green, orange, yellow and magenta. The default dark tone pairs saturated fills with white text. Use `tone="light"` for pastel fills with dark text. Both tones follow the window theme, brighten on hover and darken when checked or pressed. Light-tone buttons have a thin palette-colored outline that takes on a darker shade of the button color when checked or pressed. Keyboard focus adds a wider blue border and preserves the state-specific fill. Dark-tone buttons use navy focus borders in a light window and pale blue in a dark window or when checked or pressed. Disabled buttons use Qt's native appearance and keep their bold caption. Reserve colored fills for actions that produce or copy a result. For ordinary emphasis use `set_bold(widget)` from `utils.qt_widgets`. |
| Custom QSS | `text_stylesheet(color, bold=False)` and `button_stylesheet(color, tone="dark")` return a stylesheet for the current theme. The live setters above own the widget's local stylesheet and refresh it on light/dark transitions. |
| Model or delegate colors | `theme_text_color(color)` returns a QColor. `theme_tint(color)` provides a matching background for unselected items. Use `on_theme_change(view, bound_method)` to update stored brushes in an open view. Selected items use the native selection foreground and background. |
| User-selected document or plot color | `color_swatch_icon(color)` displays the selected QColor on a button whose caption inherits the theme. |
| Highlight a text span | `fluorescent_highlight_format()` returns a fresh `QTextCharFormat` with red text on a fluorescent yellow background in both themes. Assign it to `QTextLayout.FormatRange.format` in a delegate or apply it with `QTextCursor.mergeCharFormat()`. Item delegates skip selected and disabled items. |

Native tools can import [gui_colors.py](../gui_colors.py) without loading Qt.
`text_hex(color, dark=...)` and `button_fills(color, dark=..., tone="dark")` share the Qt color
choices. Windows Tk tools can call `windows_apps_use_dark_theme()`; Cocoa views
use their effective appearance. Each toolkit owns its rendering and theme updates.

Run `conda run -n base python test/qt-style-preview.py` from the repository root
to compare the text colors, fluorescent highlight, both button tones and inherited or monospaced
fonts. The preview starts in the system theme. Use its switch to compare modes
in place and compare accent styles with the Default and Bold button samples.

## Clipboard file paths

Import `read_clipboard_paths()` from [qt_clipboard.py](../qt_clipboard.py) and
call it on the Qt GUI thread to get the original text and extracted paths together.
When only file objects are available, the source text contains the native Finder
filename list or fully encoded file URL strings from Qt, one per line. `clipboard_file_paths()` returns
only the paths. Both helpers read copied files and folders in clipboard
order. Windows Explorer file selections use Qt's local file URLs and produce
native backslashes, including UNC prefixes. On macOS, PyObjC enables direct
access to Finder's filename list or its per-item property lists. Qt local file
URLs also work without PyObjC. When a file selection yields no local paths,
the reader tries the accompanying plain text (for example, Explorer's **Copy as path**).
Each nonblank line must contain an absolute path or a `file://` URL, optionally
quoted. Native file selections take precedence. For tools that accept relative paths
and wildcards, `read_clipboard_path_input(allow_relative=True)` returns the source
text, decoded paths and a `from_text` flag. Expand patterns only when that flag is
true. Use `copied_paths_from_text(text, allow_relative=True)` for manual entry
with the same multiline rules. Both decode paths without filesystem access.
Pass `preserve_text_separators=True`
to `read_clipboard_paths()` to retain the slash spelling of path text after removing
paired quotes and decoding file URLs. An empty list means no usable paths.
Pass `parse_text_paths=False` to extract native file selections while preserving
ordinary clipboard text, including quoted paths and file URLs, as the source.

Linux file managers can supply a standard `text/uri-list`, a GNOME
`x-special/gnome-copied-files` payload, or older Nautilus text starting with
`x-special/nautilus-clipboard`. The standard list wins when both are present.
KDE file managers can also supply `application/x-kde4-urilist` as a fallback.
KDE cut flags and the GNOME `copy` or `cut` line are metadata. Only local file URLs contribute
paths. Reading the list leaves the clipboard and files untouched.

For verbatim text inspection, `original_mime_text(mime)` returns plain text or
`None` for missing data or formats without explicit plain text (including
file-only selections). Empty strings and whitespace are preserved. On the Windows
Qt platform it reads external clipboard Unicode text directly to preserve CRLF.
Drag data and application-owned MIME data use the supplied Qt payload.

## File-manager drops

Attach `FileDropTarget(widget, receive)` from [qt_file_drops.py](../qt_file_drops.py)
to a control or a scroll area's viewport. Use `whole_window=True` on a top-level
window to include its child controls and exclude separate dialogs. The callback
receives one ordered list of native file and folder paths per drop. It may
return `False` to reject the result. Use `accepts=predicate` for type and count checks
and `enabled=predicate` for busy-state checks during hover and drop. Use `all_local=True` to require
every URL in a batch to represent a local file.

Drop callbacks receive the selected paths in order, including repeats. Link Utilities
appends them directly by default. Its optional **Deduplicate sources** setting uses
the [path comparison helper](runtime.md#api-reference) for existing and incoming rows.

For windows that open files by extension, `FileDropFilter(window, open_path,
enabled, suffixes=...)` applies the same routing across children, checks the
entire selection and passes `Path` objects to the opener. Use `multiple=True`
for one call per file or `open_batch=callback` to import the selection at once.

Explorer, Finder and Linux file managers share the clipboard's
`file_selection_urls(mime)` and `local_file_paths(urls)` decoding, including
GNOME, Nautilus and KDE payloads. Drops read the event's MIME data directly
and negotiate a copy action. Ordinary text editing and internal item drags
continue through the widget's own handlers. On Windows, windows that opt in
to the elevated Explorer bridge in [qt_windows_drops.py](../qt_windows_drops.py)
dispatch native shell drops to the registered target under the pointer.

## Image operations

Import these functions explicitly from `utils.qt_images`.

| Need | Use |
| --- | --- |
| Convert Pillow pixels for Qt | `qimage_from_pillow(image)` accepts RGB and RGBA, preserves alpha and returns a detached QImage. The caller chooses frame, orientation and color conversion before calling. |
| Copy an image | `copy_image_to_clipboard(image)` copies a QImage to the system clipboard on the GUI thread. |
| Save a PNG | `save_png(image, path)` accepts a QImage and a string or Path destination. It commits the encoded PNG atomically and raises `OSError` on failure, preserving an existing file. |

The calling tool chooses the image or crop, prompts for a path, remembers the
directory and presents errors. Formula typesetting belongs to the formula preview.

## GUI conventions

Simple GUI tools may use Tkinter; reserve PySide6 for complex interfaces.
The following conventions apply only to PySide6 tools.

Call `configure_qt_application(application)` before creating any widgets, including
when reusing an application. Controls and dialogs inherit the application font.
For bold labels, derive a QFont from the widget and use `setBold(True)` to retain
the family list. Use `monospace_ui_font()` for fixed-width controls. Both
font roles use `with_cjk_fallbacks` to select the regional fallback order.

Traditional Chinese, Japanese and Korean Qt locales prioritize their regional
fallback families. Other locales prioritize simplified Chinese. Shared ideographs
use the first font in the list that contains the glyph.
Windows candidates include Microsoft YaHei UI, Microsoft JhengHei UI, Microsoft
JhengHei, Yu Gothic UI and Malgun Gothic. macOS candidates include PingFang SC,
PingFang TC/HK, Hiragino Sans and Apple SD Gothic Neo.
All platforms also check installed Noto and Source Han families. Monospaced UI
fonts prefer available Sarasa Mono and Noto Sans Mono CJK faces.

Both helpers enable Qt font merging for characters outside those families.
On Windows and macOS, Qt can omit an installed font for a rare script. For
example, the macOS fallback list can miss an installed font containing Tangut.
The helper asks Qt to lay out sample text to identify native emoji, symbol and
script faces, then adds other installed families. Rare-script fallback uses
glyph coverage regardless of the family's name. On macOS it skips the LastResort
placeholder font when building this list. Linux continues to use Qt's native fallback.
For large font collections the helper uses the project's `fonttools` package
to discard redundant character maps. The result is cached for the installed
family list. Display requires a font containing the glyph. PDF document font
selection and embedded web content have their own rendering paths.

On the Windows and Cocoa backends, application setup disables informational messages from
`qt.text.font.db` for the process. Qt emits these when it tries a candidate
font that lacks OpenType support for the requested script. Font matching and
warning-level diagnostics continue normally.

Use `NoWheelSpinBox`, `NoWheelDoubleSpinBox` and `NoWheelComboBox` for form
controls. Application setup calls `install_no_wheel_controls(application)`,
which also covers Qt-generated dialog editors. In a scrollable container,
rolling over a closed combo box or any spin box should scroll the container
and preserve the control's value, even when the control has focus. Keyboard
and button input still work, and an open combo-box list scrolls normally.
Import these APIs explicitly from `utils.qt_widgets`; keep the ordinary utils
facade Qt-free. Checks: `test/test_qt_widgets.py`.

Use Qt 6's native high-DPI support and logical widget coordinates. Do not multiply
ordinary widget dimensions by the device pixel ratio. Custom raster buffers and
cached previews must track the current window's device pixel ratio and refresh
when it changes. Check startup and moves between differently scaled monitors;
fonts, controls and images must remain readable without clipping or state loss.
See https://doc.qt.io/qt-6/highdpi.html.
