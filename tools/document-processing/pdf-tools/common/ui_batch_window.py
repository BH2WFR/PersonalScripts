# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'batch_window.ui'
##
## Created by: Qt User Interface Compiler version 6.8.3
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QProgressBar,
    QPushButton, QSizePolicy, QSpacerItem, QToolBar,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from personal_pdf_tools.common.task_buttons import TaskControls
from utils.qt_widgets import NoWheelSpinBox

class Ui_BatchWindow(object):
    def setupUi(self, BatchWindow):
        if not BatchWindow.objectName():
            BatchWindow.setObjectName(u"BatchWindow")
        BatchWindow.resize(930, 480)
        self.mainLayout = QVBoxLayout(BatchWindow)
        self.mainLayout.setObjectName(u"mainLayout")
        self.fileActions = QHBoxLayout()
        self.fileActions.setObjectName(u"fileActions")
        self.add = QPushButton(BatchWindow)
        self.add.setObjectName(u"add")

        self.fileActions.addWidget(self.add)

        self.remove = QPushButton(BatchWindow)
        self.remove.setObjectName(u"remove")

        self.fileActions.addWidget(self.remove)

        self.remove_all = QPushButton(BatchWindow)
        self.remove_all.setObjectName(u"remove_all")

        self.fileActions.addWidget(self.remove_all)

        self.selectionSeparator = QFrame(BatchWindow)
        self.selectionSeparator.setObjectName(u"selectionSeparator")
        self.selectionSeparator.setFrameShape(QFrame.Shape.VLine)
        self.selectionSeparator.setFrameShadow(QFrame.Shadow.Sunken)

        self.fileActions.addWidget(self.selectionSeparator)

        self.select_all = QPushButton(BatchWindow)
        self.select_all.setObjectName(u"select_all")

        self.fileActions.addWidget(self.select_all)

        self.deselect_all = QPushButton(BatchWindow)
        self.deselect_all.setObjectName(u"deselect_all")

        self.fileActions.addWidget(self.deselect_all)

        self.fileSpacer = QSpacerItem(20, 10, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.fileActions.addItem(self.fileSpacer)

        self.scan = QPushButton(BatchWindow)
        self.scan.setObjectName(u"scan")

        self.fileActions.addWidget(self.scan)


        self.mainLayout.addLayout(self.fileActions)

        self.files = QTreeWidget(BatchWindow)
        self.files.setObjectName(u"files")
        self.files.setRootIsDecorated(False)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.files.setAlternatingRowColors(True)

        self.mainLayout.addWidget(self.files)

        self.toolbarRow = QHBoxLayout()
        self.toolbarRow.setObjectName(u"toolbarRow")
        self.settingsToolbar = QToolBar(BatchWindow)
        self.settingsToolbar.setObjectName(u"settingsToolbar")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.settingsToolbar.sizePolicy().hasHeightForWidth())
        self.settingsToolbar.setSizePolicy(sizePolicy)
        self.settingsPanel = QWidget(self.settingsToolbar)
        self.settingsPanel.setObjectName(u"settingsPanel")
        self.settings = QHBoxLayout(self.settingsPanel)
        self.settings.setObjectName(u"settings")
        self.settings.setContentsMargins(0, 0, 0, 0)
        self.dpiLabel = QLabel(self.settingsPanel)
        self.dpiLabel.setObjectName(u"dpiLabel")

        self.settings.addWidget(self.dpiLabel)

        self.dpi = NoWheelSpinBox(self.settingsPanel)
        self.dpi.setObjectName(u"dpi")

        self.settings.addWidget(self.dpi)

        self.qualityLabel = QLabel(self.settingsPanel)
        self.qualityLabel.setObjectName(u"qualityLabel")

        self.settings.addWidget(self.qualityLabel)

        self.quality = NoWheelSpinBox(self.settingsPanel)
        self.quality.setObjectName(u"quality")

        self.settings.addWidget(self.quality)

        self.settingsToolbar.addWidget(self.settingsPanel)

        self.toolbarRow.addWidget(self.settingsToolbar)

        self.optionsToolbar = QToolBar(BatchWindow)
        self.optionsToolbar.setObjectName(u"optionsToolbar")
        sizePolicy.setHeightForWidth(self.optionsToolbar.sizePolicy().hasHeightForWidth())
        self.optionsToolbar.setSizePolicy(sizePolicy)
        self.optionsPanel = QWidget(self.optionsToolbar)
        self.optionsPanel.setObjectName(u"optionsPanel")
        self.compressionOptions = QHBoxLayout(self.optionsPanel)
        self.compressionOptions.setObjectName(u"compressionOptions")
        self.compressionOptions.setContentsMargins(0, 0, 0, 0)
        self.jpeg_for_lossless = QCheckBox(self.optionsPanel)
        self.jpeg_for_lossless.setObjectName(u"jpeg_for_lossless")
        self.jpeg_for_lossless.setChecked(True)

        self.compressionOptions.addWidget(self.jpeg_for_lossless)

        self.compress_non_images = QCheckBox(self.optionsPanel)
        self.compress_non_images.setObjectName(u"compress_non_images")
        self.compress_non_images.setChecked(True)

        self.compressionOptions.addWidget(self.compress_non_images)

        self.deduplicate = QCheckBox(self.optionsPanel)
        self.deduplicate.setObjectName(u"deduplicate")

        self.compressionOptions.addWidget(self.deduplicate)

        self.optionsToolbar.addWidget(self.optionsPanel)

        self.toolbarRow.addWidget(self.optionsToolbar)

        self.optionsSpacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.toolbarRow.addItem(self.optionsSpacer)


        self.mainLayout.addLayout(self.toolbarRow)

        self.footer = QHBoxLayout()
        self.footer.setObjectName(u"footer")
        self.activity = QLabel(BatchWindow)
        self.activity.setObjectName(u"activity")

        self.footer.addWidget(self.activity)

        self.controls = TaskControls(BatchWindow)
        self.controls.setObjectName(u"controls")

        self.footer.addWidget(self.controls)

        self.progress = QProgressBar(BatchWindow)
        self.progress.setObjectName(u"progress")
        self.progress.setValue(0)

        self.footer.addWidget(self.progress)

        self.export_selected = QPushButton(BatchWindow)
        self.export_selected.setObjectName(u"export_selected")

        self.footer.addWidget(self.export_selected)

        self.export_all = QPushButton(BatchWindow)
        self.export_all.setObjectName(u"export_all")

        self.footer.addWidget(self.export_all)

        self.footer.setStretch(2, 1)

        self.mainLayout.addLayout(self.footer)


        self.retranslateUi(BatchWindow)

        QMetaObject.connectSlotsByName(BatchWindow)
    # setupUi

    def retranslateUi(self, BatchWindow):
        BatchWindow.setWindowTitle(QCoreApplication.translate("BatchWindow", u"PDF Compressor", None))
        self.add.setText(QCoreApplication.translate("BatchWindow", u"Add PDFs\u2026", None))
#if QT_CONFIG(tooltip)
        self.add.setToolTip(QCoreApplication.translate("BatchWindow", u"Open one or more PDF files. You can also drop files into the list.", None))
#endif // QT_CONFIG(tooltip)
        self.remove.setText(QCoreApplication.translate("BatchWindow", u"Remove", None))
#if QT_CONFIG(tooltip)
        self.remove.setToolTip(QCoreApplication.translate("BatchWindow", u"Remove selected files from the list.", None))
#endif // QT_CONFIG(tooltip)
        self.remove_all.setText(QCoreApplication.translate("BatchWindow", u"Remove all", None))
#if QT_CONFIG(tooltip)
        self.remove_all.setToolTip(QCoreApplication.translate("BatchWindow", u"Clear the file list.", None))
#endif // QT_CONFIG(tooltip)
        self.select_all.setText(QCoreApplication.translate("BatchWindow", u"Select all", None))
        self.deselect_all.setText(QCoreApplication.translate("BatchWindow", u"Deselect all", None))
        self.scan.setText(QCoreApplication.translate("BatchWindow", u"Detect max DPI", None))
#if QT_CONFIG(tooltip)
        self.scan.setToolTip(QCoreApplication.translate("BatchWindow", u"Scan the selected files, or all files if none are selected.", None))
#endif // QT_CONFIG(tooltip)
        ___qtreewidgetitem = self.files.headerItem()
        ___qtreewidgetitem.setText(5, QCoreApplication.translate("BatchWindow", u"Status", None));
        ___qtreewidgetitem.setText(4, QCoreApplication.translate("BatchWindow", u"Max DPI", None));
        ___qtreewidgetitem.setText(3, QCoreApplication.translate("BatchWindow", u"Compression ratio", None));
        ___qtreewidgetitem.setText(2, QCoreApplication.translate("BatchWindow", u"Compressed size", None));
        ___qtreewidgetitem.setText(1, QCoreApplication.translate("BatchWindow", u"Original size", None));
        ___qtreewidgetitem.setText(0, QCoreApplication.translate("BatchWindow", u"File", None));
#if QT_CONFIG(tooltip)
        ___qtreewidgetitem.setToolTip(3, QCoreApplication.translate("BatchWindow", u"Compressed size divided by original size, as a percentage.", None));
#endif // QT_CONFIG(tooltip)
        self.settingsToolbar.setWindowTitle(QCoreApplication.translate("BatchWindow", u"Image settings", None))
        self.dpiLabel.setText(QCoreApplication.translate("BatchWindow", u"Target DPI", None))
#if QT_CONFIG(tooltip)
        self.dpi.setToolTip(QCoreApplication.translate("BatchWindow", u"Downsample higher-resolution images. Images below this DPI keep their pixel dimensions.", None))
#endif // QT_CONFIG(tooltip)
        self.qualityLabel.setText(QCoreApplication.translate("BatchWindow", u"JPEG quality", None))
#if QT_CONFIG(tooltip)
        self.quality.setToolTip(QCoreApplication.translate("BatchWindow", u"JPEG quality for photos and other images with many colors or gray levels. Use 100 to keep lossless images losslessly encoded.", None))
#endif // QT_CONFIG(tooltip)
        self.optionsToolbar.setWindowTitle(QCoreApplication.translate("BatchWindow", u"Compression options", None))
        self.jpeg_for_lossless.setText(QCoreApplication.translate("BatchWindow", u"Allow JPEG for lossless images", None))
#if QT_CONFIG(tooltip)
        self.jpeg_for_lossless.setToolTip(QCoreApplication.translate("BatchWindow", u"Try JPEG on lossless images with many colors when it saves space. Target DPI applies with either setting.", None))
#endif // QT_CONFIG(tooltip)
        self.compress_non_images.setText(QCoreApplication.translate("BatchWindow", u"Compress non-image data", None))
#if QT_CONFIG(tooltip)
        self.compress_non_images.setToolTip(QCoreApplication.translate("BatchWindow", u"Losslessly compress eligible PDF streams, including page content and object-level XML metadata.", None))
#endif // QT_CONFIG(tooltip)
        self.deduplicate.setText(QCoreApplication.translate("BatchWindow", u"Merge identical images", None))
#if QT_CONFIG(tooltip)
        self.deduplicate.setToolTip(QCoreApplication.translate("BatchWindow", u"Share matching images within each PDF while retaining their placements.", None))
#endif // QT_CONFIG(tooltip)
        self.activity.setText("")
#if QT_CONFIG(tooltip)
        self.progress.setToolTip(QCoreApplication.translate("BatchWindow", u"Progress of the current PDF processing stage.", None))
#endif // QT_CONFIG(tooltip)
        self.export_selected.setText(QCoreApplication.translate("BatchWindow", u"Compress selected", None))
        self.export_all.setText(QCoreApplication.translate("BatchWindow", u"Compress all", None))
#if QT_CONFIG(tooltip)
        self.export_all.setToolTip(QCoreApplication.translate("BatchWindow", u"Choose a destination and compress every listed PDF.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

