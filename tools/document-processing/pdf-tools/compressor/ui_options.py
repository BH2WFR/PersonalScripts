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
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLayout,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from utils.qt_widgets import (NoWheelComboBox, NoWheelSpinBox)

class Ui_CompressionOptions(object):
    def setupUi(self, CompressionOptions):
        if not CompressionOptions.objectName():
            CompressionOptions.setObjectName(u"CompressionOptions")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(CompressionOptions.sizePolicy().hasHeightForWidth())
        CompressionOptions.setSizePolicy(sizePolicy)
        self.groupRow = QHBoxLayout(CompressionOptions)
        self.groupRow.setObjectName(u"groupRow")
        self.groupRow.setContentsMargins(0, 0, 0, 0)
        self.imageGroup = QGroupBox(CompressionOptions)
        self.imageGroup.setObjectName(u"imageGroup")
        self.settings = QHBoxLayout(self.imageGroup)
        self.settings.setObjectName(u"settings")
        self.resolutionAndGray = QGridLayout()
        self.resolutionAndGray.setObjectName(u"resolutionAndGray")
        self.dpiLabel = QLabel(self.imageGroup)
        self.dpiLabel.setObjectName(u"dpiLabel")

        self.resolutionAndGray.addWidget(self.dpiLabel, 0, 0, 1, 1)

        self.dpi = NoWheelSpinBox(self.imageGroup)
        self.dpi.setObjectName(u"dpi")

        self.resolutionAndGray.addWidget(self.dpi, 0, 1, 1, 1)

        self.grayBitsLabel = QLabel(self.imageGroup)
        self.grayBitsLabel.setObjectName(u"grayBitsLabel")

        self.resolutionAndGray.addWidget(self.grayBitsLabel, 1, 0, 1, 1)

        self.gray_bits = NoWheelComboBox(self.imageGroup)
        self.gray_bits.setObjectName(u"gray_bits")

        self.resolutionAndGray.addWidget(self.gray_bits, 1, 1, 1, 1)

        self.resolutionAndGray.setColumnStretch(1, 1)

        self.settings.addLayout(self.resolutionAndGray)

        self.qualityAndColor = QGridLayout()
        self.qualityAndColor.setObjectName(u"qualityAndColor")
        self.qualityLabel = QLabel(self.imageGroup)
        self.qualityLabel.setObjectName(u"qualityLabel")

        self.qualityAndColor.addWidget(self.qualityLabel, 0, 0, 1, 1)

        self.quality = NoWheelSpinBox(self.imageGroup)
        self.quality.setObjectName(u"quality")

        self.qualityAndColor.addWidget(self.quality, 0, 1, 1, 1)

        self.colorBitsLabel = QLabel(self.imageGroup)
        self.colorBitsLabel.setObjectName(u"colorBitsLabel")

        self.qualityAndColor.addWidget(self.colorBitsLabel, 1, 0, 1, 1)

        self.color_bits = NoWheelComboBox(self.imageGroup)
        self.color_bits.setObjectName(u"color_bits")

        self.qualityAndColor.addWidget(self.color_bits, 1, 1, 1, 1)

        self.qualityAndColor.setColumnStretch(1, 1)

        self.settings.addLayout(self.qualityAndColor)

        self.settings.setStretch(0, 1)
        self.settings.setStretch(1, 1)

        self.groupRow.addWidget(self.imageGroup)

        self.optionsGroup = QGroupBox(CompressionOptions)
        self.optionsGroup.setObjectName(u"optionsGroup")
        self.optionsLayout = QVBoxLayout(self.optionsGroup)
        self.optionsLayout.setObjectName(u"optionsLayout")
        self.optionsScroll = QScrollArea(self.optionsGroup)
        self.optionsScroll.setObjectName(u"optionsScroll")
        self.optionsScroll.setFrameShape(QFrame.Shape.NoFrame)
        self.optionsScroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.optionsScroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.optionsScroll.setWidgetResizable(True)
        self.optionsPanel = QWidget()
        self.optionsPanel.setObjectName(u"optionsPanel")
        self.compressionOptions = QGridLayout(self.optionsPanel)
        self.compressionOptions.setObjectName(u"compressionOptions")
        self.compressionOptions.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.compressionOptions.setContentsMargins(0, 0, 0, 0)
        self.jpeg_for_lossless = QCheckBox(self.optionsPanel)
        self.jpeg_for_lossless.setObjectName(u"jpeg_for_lossless")
        self.jpeg_for_lossless.setChecked(True)

        self.compressionOptions.addWidget(self.jpeg_for_lossless, 0, 0, 1, 1)

        self.grayscale = QCheckBox(self.optionsPanel)
        self.grayscale.setObjectName(u"grayscale")
        self.grayscale.setChecked(False)

        self.compressionOptions.addWidget(self.grayscale, 0, 1, 1, 1)

        self.dither = QCheckBox(self.optionsPanel)
        self.dither.setObjectName(u"dither")
        self.dither.setEnabled(False)

        self.compressionOptions.addWidget(self.dither, 0, 2, 1, 1)

        self.compress_non_images = QCheckBox(self.optionsPanel)
        self.compress_non_images.setObjectName(u"compress_non_images")
        self.compress_non_images.setChecked(True)

        self.compressionOptions.addWidget(self.compress_non_images, 1, 0, 1, 1)

        self.deduplicate = QCheckBox(self.optionsPanel)
        self.deduplicate.setObjectName(u"deduplicate")

        self.compressionOptions.addWidget(self.deduplicate, 1, 1, 1, 1)

        self.compressionOptions.setColumnStretch(0, 1)
        self.compressionOptions.setColumnStretch(1, 1)
        self.compressionOptions.setColumnStretch(2, 1)
        self.optionsScroll.setWidget(self.optionsPanel)

        self.optionsLayout.addWidget(self.optionsScroll)


        self.groupRow.addWidget(self.optionsGroup)

        self.groupRow.setStretch(0, 3)
        self.groupRow.setStretch(1, 7)

        self.retranslateUi(CompressionOptions)

        QMetaObject.connectSlotsByName(CompressionOptions)
    # setupUi

    def retranslateUi(self, CompressionOptions):
        self.imageGroup.setTitle(QCoreApplication.translate("CompressionOptions", u"Image settings", None))
        self.dpiLabel.setText(QCoreApplication.translate("CompressionOptions", u"Target DPI", None))
#if QT_CONFIG(tooltip)
        self.dpi.setToolTip(QCoreApplication.translate("CompressionOptions", u"Downsample higher-resolution images. Images below this DPI keep their pixel dimensions.", None))
#endif // QT_CONFIG(tooltip)
        self.grayBitsLabel.setText(QCoreApplication.translate("CompressionOptions", u"Gray depth", None))
#if QT_CONFIG(tooltip)
        self.gray_bits.setToolTip(QCoreApplication.translate("CompressionOptions", u"Maximum bits per gray sample, including images converted to grayscale. Keep preserves the original depth.", None))
#endif // QT_CONFIG(tooltip)
        self.qualityLabel.setText(QCoreApplication.translate("CompressionOptions", u"JPEG quality", None))
#if QT_CONFIG(tooltip)
        self.quality.setToolTip(QCoreApplication.translate("CompressionOptions", u"JPEG quality for photos and other images with many colors or gray levels. Use 100 to keep lossless images losslessly encoded.", None))
#endif // QT_CONFIG(tooltip)
        self.colorBitsLabel.setText(QCoreApplication.translate("CompressionOptions", u"Color depth", None))
#if QT_CONFIG(tooltip)
        self.color_bits.setToolTip(QCoreApplication.translate("CompressionOptions", u"Maximum bits per color channel. For example, 4 bits per RGB channel gives 12 bits per pixel. Keep preserves the original depth.", None))
#endif // QT_CONFIG(tooltip)
        self.optionsGroup.setTitle(QCoreApplication.translate("CompressionOptions", u"Compression options", None))
        self.jpeg_for_lossless.setText(QCoreApplication.translate("CompressionOptions", u"Allow JPEG for lossless images", None))
#if QT_CONFIG(tooltip)
        self.jpeg_for_lossless.setToolTip(QCoreApplication.translate("CompressionOptions", u"Try JPEG on lossless images with many colors when it saves space. Target DPI applies with either setting.", None))
#endif // QT_CONFIG(tooltip)
        self.grayscale.setText(QCoreApplication.translate("CompressionOptions", u"Convert color images to grayscale", None))
#if QT_CONFIG(tooltip)
        self.grayscale.setToolTip(QCoreApplication.translate("CompressionOptions", u"Remove color from supported RGB images when the result is smaller. Text, vector graphics and one-bit scans keep their colors.", None))
#endif // QT_CONFIG(tooltip)
        self.dither.setText(QCoreApplication.translate("CompressionOptions", u"Dither when reducing bit depth", None))
#if QT_CONFIG(tooltip)
        self.dither.setToolTip(QCoreApplication.translate("CompressionOptions", u"Use ordered dithering for smoother gradients. It can add grain and increase file size. DPI changes alone do not use dithering.", None))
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

