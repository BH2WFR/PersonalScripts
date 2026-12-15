"""Session-independent Matrix Viewer preferences, backed by the shared YAML store."""

from pathlib import Path
import sys
from typing import TYPE_CHECKING, TypeGuard

from PySide6 import QtCore, QtWidgets
from utils.config import ConfigStore

from ..core.cloud_sampling import AUTO_POINTS
from ..core.coordinates import Axis
from ..core.data_model import ViewMode
from ..core.grid_sampling import AUTO_EDGE
from ..core.surface_profiles import load_profiles

if TYPE_CHECKING:
    from .workspace_window import WorkspaceWindow

_SAMPLING_KEYS = {"max_edge": ("grid_sampling", AUTO_EDGE), "max_points": ("cloud_sampling", AUTO_POINTS)}
_COLOR_LOCK_KEYS: dict[Axis | None, str] = {
    None: "lock_color_range",
    **{axis: f"lock_color_range_{axis.name.lower()}" for axis in Axis},
}


class ViewerPreferences:
    """Restore the workspace before opening sources and write only changed preferences."""

    def __init__(self, window: "WorkspaceWindow", *, grid_override: int | None = None) -> None:
        self.window = window
        self.store = ConfigStore("matrix-viewer.yaml")
        saved: dict[str, object] = {}
        try:
            saved = self.store.load()
            obsolete = saved.keys() & {"multiple_matrices", "keep_view_for_same_shape",
                                       "cursor_values_expanded", "window_size", "maximized"}
            if obsolete:
                def remove_obsolete(data: dict[str, object]) -> None:
                    for key in obsolete:
                        data.pop(key, None)

                self.store.edit(remove_obsolete)
        except (OSError, ValueError) as exc:
            self._report(exc)
        directory = saved.get("open_directory")
        self.directory = directory if isinstance(directory, str) else ""
        for field in (window.max_edge, window.max_points):
            name = field.objectName()
            key, auto = _SAMPLING_KEYS[name]
            mode = saved.get(key)
            if mode not in ("auto", "all") or (field is window.max_edge and grid_override is not None):
                continue
            value = auto if mode == "auto" else 0
            window._defaults[name] = value
            with QtCore.QSignalBlocker(field):
                field.setValue(value)
        window.sampling_selected.connect(self.remember_sampling)
        window.color_range_locks = {scope: None for scope, key in _COLOR_LOCK_KEYS.items() if saved.get(key) is True}
        window.color_range_lock.setChecked(window.active_color_scope in window.color_range_locks)
        self._toggles: dict[str, QtWidgets.QAbstractButton] = {
            f"lock_appearance_{page.name.lower()}": lock for page, lock in window.appearance_locks.items()
        }
        for name, control in self._toggles.items():
            value = saved.get(name)
            if isinstance(value, bool):
                control.setChecked(value)
        background = saved.get("background")
        if isinstance(background, str) and background in ("Dark", "Light"):
            window.theme.setCurrentText(background)
        window.surface_state.defaults = load_profiles(saved)
        navigation = window.scaling.navigation
        for key, setter in (("lock_y_range", window.scaling.set_y_range_lock),
                            ("lock_z_range", window.scaling.set_z_range_lock),
                            ("endpoint_ticks", window.scaling.set_endpoint_ticks)):
            if isinstance(value := saved.get(key), bool):
                setter(value)
        if isinstance(value := saved.get("limit_panning"), bool):
            navigation.pan = value
        if isinstance(value := saved.get("limit_zoom_out"), bool):
            navigation.zoom_out = value
        self._layout_changes: dict[str, list[int]] = {}
        for key, splitter in (("main_split", window.main_split), ("sidebar_split", window.workspace_split),
                              ("matrix_split", window.vertical)):
            sizes = saved.get(key)
            if self._size_pair(sizes):
                splitter.setSizes(sizes)
                if key == "matrix_split":
                    window._matrix_split = list(sizes)
            splitter.splitterMoved.connect(lambda _pos, _index, name=key, widget=splitter:
                                           self._remember_split(name, widget))
        self._initial = self._snapshot()

    @staticmethod
    def _size_pair(value: object) -> TypeGuard[list[int]]:
        return (isinstance(value, list) and len(value) == 2
                and all(type(n) is int and 0 <= n < 16_777_216 for n in value) and any(value))

    def _remember_split(self, name: str, splitter: QtWidgets.QSplitter) -> None:
        if name != "matrix_split" or self.window._layout_mode == ViewMode.MATRIX:
            self._layout_changes[name] = splitter.sizes()

    def _report(self, error: Exception) -> None:
        message = f"Matrix Viewer preferences: {error}"
        print(message, file=sys.stderr)
        self.window.statusBar().showMessage(message, 8000)

    def _write(self, changes: dict[str, object]) -> None:
        try:
            self.store.update(changes)
        except (OSError, ValueError) as exc:
            self._report(exc)

    def open_directory(self) -> str:
        """Fall back to the current working directory if the last folder is unavailable."""
        if self.directory and Path(self.directory).is_dir():
            return self.directory
        return str(Path.cwd())

    def remember_open(self, path: Path) -> None:
        """Record an accepted file-dialog choice immediately, including multiselection."""
        self.directory = str(path.absolute().parent)
        self._write({"open_directory": self.directory})

    def remember_sampling(self, name: str, value: int) -> None:
        """Apply an explicit Auto/All selection to future entries and launches."""
        key, auto = _SAMPLING_KEYS[name]
        if value in (auto, 0):
            self.window._defaults[name] = value
            self._write({key: "auto" if value == auto else "all"})

    def _snapshot(self) -> dict[str, object]:
        window = self.window
        return {
            **{key: scope in window.color_range_locks for scope, key in _COLOR_LOCK_KEYS.items()},
            **{key: control.isChecked() for key, control in self._toggles.items()},
            "background": window.theme.currentText(),
            **{f"surface_{mode.value}": profile.to_settings()
               for mode, profile in window.surface_state.defaults.items()},
            "limit_panning": window.scaling.navigation.pan,
            "limit_zoom_out": window.scaling.navigation.zoom_out,
            "endpoint_ticks": window.scaling.endpoint_ticks,
            "lock_y_range": window.scaling.y_range_lock,
            "lock_z_range": window.surface_view.z_range_lock,
        }

    def save(self) -> None:
        """Merge changed workspace fields without overwriting a newer dialog directory."""
        changes = {key: value for key, value in self._snapshot().items() if value != self._initial[key]}
        changes.update(self._layout_changes)
        if changes:
            self._write(changes)
