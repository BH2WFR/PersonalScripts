# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'options.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QGridLayout, QHBoxLayout,
    QLabel, QSizePolicy, QSpacerItem, QToolBar,
    QWidget)

from utils.qt_widgets import NoWheelSpinBox

class Ui_CompressionOptions(object):
    def setupUi(self, CompressionOptions):
        if not CompressionOptions.objectName():
            CompressionOptions.setObjectName(u"CompressionOptions")
        self.toolbarRow = QHBoxLayout(CompressionOptions)
        self.toolbarRow.setObjectName(u"toolbarRow")
        self.toolbarRow.setContentsMargins(0, 0, 0, 0)
        self.settingsToolbar = QToolBar(CompressionOptions)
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

        self.optionsToolbar = QToolBar(CompressionOptions)
        self.optionsToolbar.setObjectName(u"optionsToolbar")
        sizePolicy.setHeightForWidth(self.optionsToolbar.sizePolicy().hasHeightForWidth())
        self.optionsToolbar.setSizePolicy(sizePolicy)
        self.optionsPanel = QWidget(self.optionsToolbar)
        self.optionsPanel.setObjectName(u"optionsPanel")
        self.compressionOptions = QGridLayout(self.optionsPanel)
        self.compressionOptions.setObjectName(u"compressionOptions")
        self.compressionOptions.setContentsMargins(0, 0, 0, 0)
        self.jpeg_for_lossless = QCheckBox(self.optionsPanel)
        self.jpeg_for_lossless.setObjectName(u"jpeg_for_lossless")
        self.jpeg_for_lossless.setChecked(True)

        self.compressionOptions.addWidget(self.jpeg_for_lossless, 0, 0, 1, 1)

        self.grayscale = QCheckBox(self.optionsPanel)
        self.grayscale.setObjectName(u"grayscale")
        self.grayscale.setChecked(False)

        self.compressionOptions.addWidget(self.grayscale, 0, 1, 1, 1)

        self.compress_non_images = QCheckBox(self.optionsPanel)
        self.compress_non_images.setObjectName(u"compress_non_images")
        self.compress_non_images.setChecked(True)

        self.compressionOptions.addWidget(self.compress_non_images, 1, 0, 1, 1)

        self.deduplicate = QCheckBox(self.optionsPanel)
        self.deduplicate.setObjectName(u"deduplicate")

        self.compressionOptions.addWidget(self.deduplicate, 1, 1, 1, 1)

        self.optionsToolbar.addWidget(self.optionsPanel)

        self.toolbarRow.addWidget(self.optionsToolbar)

        self.optionsSpacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.toolbarRow.addItem(self.optionsSpacer)


        self.retranslateUi(CompressionOptions)

        QMetaObject.connectSlotsByName(CompressionOptions)
    # setupUi

    def retranslateUi(self, CompressionOptions):
        self.settingsToolbar.setWindowTitle(QCoreApplication.translate("CompressionOptions", u"Image settings", None))
        self.dpiLabel.setText(QCoreApplication.translate("CompressionOptions", u"Target DPI", None))
#if QT_CONFIG(tooltip)
        self.dpi.setToolTip(QCoreApplication.translate("CompressionOptions", u"Downsample higher-resolution images. Images below this DPI keep their pixel dimensions.", None))
#endif // QT_CONFIG(tooltip)
        self.qualityLabel.setText(QCoreApplication.translate("CompressionOptions", u"JPEG quality", None))
#if QT_CONFIG(tooltip)
        self.quality.setToolTip(QCoreApplication.translate("CompressionOptions", u"JPEG quality for photos and other images with many colors or gray levels. Use 100 to keep lossless images losslessly encoded.", None))
#endif // QT_CONFIG(tooltip)
        self.optionsToolbar.setWindowTitle(QCoreApplication.translate("CompressionOptions", u"Compression options", None))
        self.jpeg_for_lossless.setText(QCoreApplication.translate("CompressionOptions", u"Allow JPEG for lossless images", None))
#if QT_CONFIG(tooltip)
        self.jpeg_for_lossless.setToolTip(QCoreApplication.translate("CompressionOptions", u"Try JPEG on lossless images with many colors when it saves space. Target DPI applies with either setting.", None))
#endif // QT_CONFIG(tooltip)
        self.grayscale.setText(QCoreApplication.translate("CompressionOptions", u"Convert color images to grayscale", None))
#if QT_CONFIG(tooltip)
        self.grayscale.setToolTip(QCoreApplication.translate("CompressionOptions", u"Remove color from supported RGB images when the result is smaller. Text, vector graphics and one-bit scans keep their colors.", None))
#endif // QT_CONFIG(tooltip)
        self.compress_non_images.setText(QCoreApplication.translate("CompressionOptions", u"Compress non-image data", None))
#if QT_CONFIG(tooltip)
        self.compress_non_images.setToolTip(QCoreApplication.translate("CompressionOptions", u"Compress page content and XML metadata losslessly and share duplicate embedded font data.", None))
#endif // QT_CONFIG(tooltip)
        self.deduplicate.setText(QCoreApplication.translate("CompressionOptions", u"Merge identical images", None))
#if QT_CONFIG(tooltip)
        self.deduplicate.setToolTip(QCoreApplication.translate("CompressionOptions", u"Share matching images within each PDF while retaining their placements.", None))
#endif // QT_CONFIG(tooltip)
        pass
    # retranslateUi

