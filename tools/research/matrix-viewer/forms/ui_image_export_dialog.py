# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'image_export_dialog.ui'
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
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QDialog,
    QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QSizePolicy, QVBoxLayout, QWidget)

from utils.qt_widgets import NoWheelComboBox

class Ui_ImageExportDialog(object):
    def setupUi(self, ImageExportDialog):
        if not ImageExportDialog.objectName():
            ImageExportDialog.setObjectName(u"ImageExportDialog")
        self.main_layout = QVBoxLayout(ImageExportDialog)
        self.main_layout.setObjectName(u"main_layout")
        self.source_info = QLabel(ImageExportDialog)
        self.source_info.setObjectName(u"source_info")
        self.source_info.setWordWrap(True)
        self.source_info.setTextFormat(Qt.PlainText)

        self.main_layout.addWidget(self.source_info)

        self.settings = QFormLayout()
        self.settings.setObjectName(u"settings")
        self.data_selector_label = QLabel(ImageExportDialog)
        self.data_selector_label.setObjectName(u"data_selector_label")

        self.settings.setWidget(0, QFormLayout.LabelRole, self.data_selector_label)

        self.data_selector = NoWheelComboBox(ImageExportDialog)
        self.data_selector.setObjectName(u"data_selector")

        self.settings.setWidget(0, QFormLayout.FieldRole, self.data_selector)

        self.apply_crop = QCheckBox(ImageExportDialog)
        self.apply_crop.setObjectName(u"apply_crop")

        self.settings.setWidget(1, QFormLayout.SpanningRole, self.apply_crop)

        self.apply_bounds = QCheckBox(ImageExportDialog)
        self.apply_bounds.setObjectName(u"apply_bounds")

        self.settings.setWidget(2, QFormLayout.SpanningRole, self.apply_bounds)

        self.format_selector_label = QLabel(ImageExportDialog)
        self.format_selector_label.setObjectName(u"format_selector_label")

        self.settings.setWidget(3, QFormLayout.LabelRole, self.format_selector_label)

        self.format_selector = NoWheelComboBox(ImageExportDialog)
        self.format_selector.setObjectName(u"format_selector")

        self.settings.setWidget(3, QFormLayout.FieldRole, self.format_selector)

        self.depth_selector_label = QLabel(ImageExportDialog)
        self.depth_selector_label.setObjectName(u"depth_selector_label")

        self.settings.setWidget(4, QFormLayout.LabelRole, self.depth_selector_label)

        self.depth_selector = NoWheelComboBox(ImageExportDialog)
        self.depth_selector.setObjectName(u"depth_selector")

        self.settings.setWidget(4, QFormLayout.FieldRole, self.depth_selector)

        self.range_selector_label = QLabel(ImageExportDialog)
        self.range_selector_label.setObjectName(u"range_selector_label")

        self.settings.setWidget(5, QFormLayout.LabelRole, self.range_selector_label)

        self.range_selector = NoWheelComboBox(ImageExportDialog)
        self.range_selector.setObjectName(u"range_selector")

        self.settings.setWidget(5, QFormLayout.FieldRole, self.range_selector)

        self.lower_input_label = QLabel(ImageExportDialog)
        self.lower_input_label.setObjectName(u"lower_input_label")

        self.settings.setWidget(6, QFormLayout.LabelRole, self.lower_input_label)

        self.lower_input = QLineEdit(ImageExportDialog)
        self.lower_input.setObjectName(u"lower_input")

        self.settings.setWidget(6, QFormLayout.FieldRole, self.lower_input)

        self.upper_input_label = QLabel(ImageExportDialog)
        self.upper_input_label.setObjectName(u"upper_input_label")

        self.settings.setWidget(7, QFormLayout.LabelRole, self.upper_input_label)

        self.upper_input = QLineEdit(ImageExportDialog)
        self.upper_input.setObjectName(u"upper_input")

        self.settings.setWidget(7, QFormLayout.FieldRole, self.upper_input)


        self.main_layout.addLayout(self.settings)

        self.hint = QLabel(ImageExportDialog)
        self.hint.setObjectName(u"hint")
        self.hint.setWordWrap(True)

        self.main_layout.addWidget(self.hint)

        self.status = QLabel(ImageExportDialog)
        self.status.setObjectName(u"status")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)

        self.main_layout.addWidget(self.status)

        self.buttons = QDialogButtonBox(ImageExportDialog)
        self.buttons.setObjectName(u"buttons")
        self.buttons.setStandardButtons(QDialogButtonBox.Close|QDialogButtonBox.Save)

        self.main_layout.addWidget(self.buttons)

#if QT_CONFIG(shortcut)
        self.data_selector_label.setBuddy(self.data_selector)
        self.format_selector_label.setBuddy(self.format_selector)
        self.depth_selector_label.setBuddy(self.depth_selector)
        self.range_selector_label.setBuddy(self.range_selector)
        self.lower_input_label.setBuddy(self.lower_input)
        self.upper_input_label.setBuddy(self.upper_input)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(ImageExportDialog)

        QMetaObject.connectSlotsByName(ImageExportDialog)
    # setupUi

    def retranslateUi(self, ImageExportDialog):
        ImageExportDialog.setWindowTitle(QCoreApplication.translate("ImageExportDialog", u"Export image", None))
        self.data_selector_label.setText(QCoreApplication.translate("ImageExportDialog", u"Data", None))
        self.apply_crop.setText(QCoreApplication.translate("ImageExportDialog", u"Apply current X / Y crop", None))
        self.apply_bounds.setText(QCoreApplication.translate("ImageExportDialog", u"Apply current value bounds", None))
        self.format_selector_label.setText(QCoreApplication.translate("ImageExportDialog", u"Format", None))
        self.depth_selector_label.setText(QCoreApplication.translate("ImageExportDialog", u"Bit depth", None))
        self.range_selector_label.setText(QCoreApplication.translate("ImageExportDialog", u"Input range", None))
        self.lower_input_label.setText(QCoreApplication.translate("ImageExportDialog", u"Minimum", None))
        self.lower_input.setText(QCoreApplication.translate("ImageExportDialog", u"0", None))
        self.upper_input_label.setText(QCoreApplication.translate("ImageExportDialog", u"Maximum", None))
        self.upper_input.setText(QCoreApplication.translate("ImageExportDialog", u"1", None))
    # retranslateUi

