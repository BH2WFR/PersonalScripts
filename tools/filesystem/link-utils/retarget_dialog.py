"""Choose a new file or folder and the path spelling of a repaired link."""

import os

from PySide6 import QtCore as C, QtWidgets as W

from link_inspection import LinkInfo, LinkType
from utils.qt_styles import set_button_style


class RetargetDialog(W.QDialog):
    """Collect a destination without modifying the link until Repair is accepted."""

    def __init__(self, link: LinkInfo, parent: W.QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Repair link")
        layout = W.QVBoxLayout(self)
        source = W.QLabel(link.path, self)
        source.setTextFormat(C.Qt.TextFormat.PlainText)
        source.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(source)
        row = W.QHBoxLayout()
        layout.addLayout(row)
        self.destination = W.QLineEdit(self)
        self.destination.setPlaceholderText("New destination")
        row.addWidget(self.destination)
        self.directory = os.path.dirname(link.path)
        icons = W.QStyle.StandardPixmap
        for label, folder in (("File…", False), ("Folder…", True)):
            button = W.QPushButton(label, self)
            button.setIcon(self.style().standardIcon(icons.SP_DirOpenIcon if folder else icons.SP_FileIcon))
            button.clicked.connect(lambda checked=False, folder=folder: self.browse(folder))
            row.addWidget(button)
        self.relative = W.QCheckBox("Store the path relative to the link", self)
        self.relative.setChecked(bool(link.target) and not os.path.isabs(link.target))
        layout.addWidget(self.relative)
        if link.kind is LinkType.JUNCTION:
            layout.addWidget(W.QLabel("A file or relative destination uses a symbolic link.", self))
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Cancel, self)
        repair = buttons.addButton("Repair", W.QDialogButtonBox.ButtonRole.AcceptRole)
        set_button_style(repair, "green", tone="light")
        repair.setDefault(True)
        repair.setEnabled(False)
        self.destination.textChanged.connect(lambda text: repair.setEnabled(bool(text)))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def browse(self, folder: bool) -> None:
        """Select an existing destination, preserving explicitly chosen symlink names."""
        options = W.QFileDialog.Option.DontResolveSymlinks
        if folder:
            path = W.QFileDialog.getExistingDirectory(self, "Choose destination folder", self.directory,
                                                      options | W.QFileDialog.Option.ShowDirsOnly)
        else:
            path, _ = W.QFileDialog.getOpenFileName(self, "Choose destination file", self.directory,
                                                    options=options)
        if path:
            self.destination.setText(os.path.normpath(path))
