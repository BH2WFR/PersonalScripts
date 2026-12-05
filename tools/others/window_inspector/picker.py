"""Inspector wording for the promoted Qt Designer finder widget."""

from utils.qt_window_picker import WindowOutline as Outline, WindowPicker


class Finder(WindowPicker):
    """Use inspector-specific status text while dragging."""

    drag_hint = "Drag onto a window and release to inspect it. Press Esc to cancel."
    release_hint = "Release to inspect {label}"
