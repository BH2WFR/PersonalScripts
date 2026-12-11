"""Receive file-manager selections on Qt widgets and window contents."""

from collections.abc import Callable
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .qt_clipboard import file_selection_urls, local_file_paths


class FileDropTarget(QtCore.QObject):
    """Deliver ordered native path strings once per copy drop.

    Attach to a widget (the viewport for a list or editor), or set whole_window
    to include all its child controls except separate windows and dialogs.
    accepts checks the batch on entry and drop. enabled checks dynamic state
    on every event, including hover. receive may return False to
    reject it after inspecting the files. Set all_local to reject mixed URL
    selections instead of passing their local entries. Ordinary text and
    application-specific drags keep the widget's native behavior.
    """

    def __init__(self, widget: QtWidgets.QWidget, receive: Callable[[list[str]], bool | None], *,
                 accepts: Callable[[list[str]], bool] | None = None,
                 enabled: Callable[[], bool] | None = None,
                 all_local: bool = False, whole_window: bool = False) -> None:
        super().__init__(widget)
        self.widget = widget
        self.receive = receive
        self.accepts = accepts
        self.enabled = enabled
        self.all_local = all_local
        self.whole_window = whole_window
        self._hover_mime: QtCore.QMimeData | None = None
        self._hover_paths: list[str] = []
        widget.setAcceptDrops(True)
        if whole_window:
            application = QtWidgets.QApplication.instance()
            if application is None:
                raise RuntimeError("File drops require a QApplication.")
            application.installEventFilter(self)
        else:
            widget.installEventFilter(self)

    def _enabled(self) -> bool:
        return self.widget.isEnabled() and (self.enabled is None or self.enabled())

    def _accepts(self, paths: list[str]) -> bool:
        return bool(paths) and (self.accepts is None or self.accepts(paths))

    def deliver(self, paths: list[str]) -> bool:
        """Validate and deliver an already-decoded native file selection."""
        return self._enabled() and self._accepts(paths) and self.receive(paths) is not False

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        kind = event.type()
        if kind not in (QtCore.QEvent.Type.DragEnter, QtCore.QEvent.Type.DragMove,
                        QtCore.QEvent.Type.DragLeave, QtCore.QEvent.Type.Drop):
            return False
        if self.whole_window and (not isinstance(watched, QtWidgets.QWidget) or watched.window() is not self.widget):
            return False
        if kind == QtCore.QEvent.Type.DragLeave:
            self._hover_mime = None
            self._hover_paths = []
            return False
        if not isinstance(event, QtGui.QDropEvent):
            return False
        mime = event.mimeData()
        if kind == QtCore.QEvent.Type.DragMove and self._hover_mime is mime:
            paths = self._hover_paths
        else:
            self._hover_mime = None
            self._hover_paths = []
            urls = file_selection_urls(mime)
            if not urls:
                return False
            paths = local_file_paths(urls)
            if not paths and not self.all_local:
                return False
            if (self.all_local and len(paths) != len(urls)) or not self._accepts(paths):
                paths = []
            if kind != QtCore.QEvent.Type.Drop:
                self._hover_mime, self._hover_paths = mime, paths
        if paths and event.possibleActions() & QtCore.Qt.DropAction.CopyAction and self._enabled():
            if kind != QtCore.QEvent.Type.Drop or self.receive(paths) is not False:
                event.setDropAction(QtCore.Qt.DropAction.CopyAction)
                event.accept()
                return True
        event.ignore()
        return True


class FileDropFilter(FileDropTarget):
    """Accept local files throughout a window, including child viewports.

    Args:
        window: Owning top-level tool window; dialogs are deliberately excluded.
        open_path: Callback invoked for each accepted path in drop order.
        multiple: Accept batches when every URL is a supported local file.
        open_batch: Accept a whole drop in order with one callback.
        enabled: Predicate that prevents file changes while the tool is busy.
        suffixes: Accepted lowercase filename suffixes.

    Installs an application event filter owned by window. Text-only drag/drop
    remains available to editors; file drops are validated before a child can consume them.
    """

    def __init__(self, window: QtWidgets.QWidget, open_path: Callable[[Path], None],
                 enabled: Callable[[], bool], *, suffixes: tuple[str, ...],
                 multiple: bool = False, open_batch: Callable[[list[Path]], None] | None = None) -> None:
        super().__init__(window, self._receive_files, accepts=self._accepts_files, enabled=enabled,
                         all_local=True, whole_window=True)
        self.open_path = open_path
        self.suffixes = suffixes
        self.multiple = multiple or open_batch is not None
        self.open_batch = open_batch

    def _accepts_files(self, paths: list[str]) -> bool:
        return ((self.multiple or len(paths) == 1)
                and all(Path(path).suffix.lower() in self.suffixes for path in paths))

    def _receive_files(self, paths: list[str]) -> None:
        if self.open_batch is not None:
            self.open_batch([Path(path) for path in paths])
        else:
            for path in paths:
                self.open_path(Path(path))
