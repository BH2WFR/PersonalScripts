# Window and screen region selection

## Pick a window on Windows or macOS

Create the Qt application with the project's usual DPI and theme setup. Call
`System.enable_dpi_awareness()` before creating any Windows widgets. A
`WindowPicker` can be placed directly in a layout or promoted from a QLabel
in Designer. The following setup assumes `panel` is the containing widget.

```python
from utils.qt_window_picker import WindowOutline, WindowPicker
from utils.window_target import WindowTarget, window_lookup

lookup = window_lookup()
outline = WindowOutline(panel, lookup, light_color="#c92e21", dark_color="#ff664f")
picker = WindowPicker(panel, backend=lookup, outline=outline,
                      light_color="#303030", dark_color="#eeeeee")

def selected(target: WindowTarget) -> None:
    print(target.pid, target.native_id, target.title)
    bounds, thickness = lookup.frame(target)
    print(bounds)

picker.picked.connect(selected)
```

Passing only the parent uses the platform backend, palette text color and a red
outline. A drag emits `started`, updates the hover outline and emits `message`
for a status label. Releasing performs a fresh hit test and emits `picked` for
a valid target. Esc, hiding the picker or losing the mouse grab cancels the
drag. Override `drag_hint` and `release_hint` (with a `{label}` field) for
tool-specific text. A Designer widget can receive its backend and an existing
outline through `configure(backend, outline)`. Use
`outline.show(target, duration=1200)` for a timed preview in milliseconds,
or omit the duration and call `hide()` when finished. All four edges ignore
input and focus. Colors follow theme changes while the controls are visible.

`utils.window_target` also works without Qt. `lookup.at_pointer()` returns an
external window or `None`. Keep the returned `WindowTarget` to follow that
window, including when its caption changes. `lookup.checked(target)` rechecks
the identity. `lookup.frame(target)` reads the current visible bounds and
suggested outline thickness. An unavailable window raises `RuntimeError` and
native calls may raise `OSError`. The rectangle contains x, y, width and height.

| Desktop | Window identity | Frame geometry |
| --- | --- | --- |
| Windows | Owner PID and top-level HWND. Physical cursor hit testing preserves owned popups and resolves hung-window ghost handles. | DWM visible bounds in physical desktop pixels, with a window-rectangle fallback. Maximized bounds are intersected with the monitor work area. The four edges are positioned inside the result with native coordinates and per-monitor thickness. |
| macOS | Owner PID and CGWindowID when available. Accessibility (AX) hit testing retains the actual AX window. WindowServer supplies a front-to-back fallback for non-AX popups and unresponsive apps. | Desktop points from AX or WindowServer. Outline panels ignore mouse input and remain visible over fullscreen windows in the current Space. |

macOS discovery and outline refresh use a passive Accessibility check. Explicit
control inspection and AX window actions can request access through the
[shared permission helpers](macos_permissions.md).

`native_id` is optional. An AX-only window retains its exact `ax_window`
reference, and its negative internal `id` is meaningful only in this process.
A process-only inspector entry uses internal ID zero. Compare targets directly
to distinguish windows with identical owners and captions. Only pass
`native_id` to an API that expects a HWND or CGWindowID, after checking it is
available. The picker itself does not request elevation or change permissions.

## Select a rectangular region

```python
from utils.qt_region_frame import RegionFrame

frame = RegionFrame(border_width=5, light_color="#294fc4", dark_color="#8aa9ff")
frame.selectionChanged.connect(lambda rect: print(rect.getRect()))
frame.show_frame()
# A capture command can read the opening at any time while the frame exists.
rect = frame.selection_rect()
```

Keep the frame alive while selecting. `show_frame()` applies the platform's
nonactivating display behavior. Drag a side to move or a corner to resize.
The opening is transparent to pointer input. `selection_rect()` returns the
opening inside the painted rim in **Qt global logical coordinates**.
`selectionChanged(QRect)` reports changes in position, size or effective rim.
The capture backend owns conversion to its coordinate system. A region spanning
displays with different scale factors needs per-display mapping.

`set_border_width(width)` updates both the painted rim and the hit region.
`set_hollow(False, border_width=...)` switches to a solid block with draggable
center and resizable edges. `background_color` configures its fill. The frame
repairs its input mask on show, resize and device-pixel-ratio changes. Windows
hollow frames use manual dragging to preserve the typing target. Cocoa panels
keep their native inactive-window cursor tracking and fullscreen/Spaces behavior.
For a standalone macOS overlay use the existing
[`nonactivating_qt_session()` setup](qt.md).

Region frames also support Linux desktops under the same compositor constraints
as Screen Mask. The mask tool owns its menus, settings, initial placement and
multi-window session. The inspector owns its process inspection and window
actions. Both tools import the shared components explicitly.
