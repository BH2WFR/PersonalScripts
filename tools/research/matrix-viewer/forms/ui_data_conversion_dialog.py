# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'data_conversion_dialog.ui'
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
    QDialogButtonBox, QFormLayout, QFrame, QLabel,
    QLineEdit, QSizePolicy, QSpacerItem, QVBoxLayout,
    QWidget)

from utils.qt_widgets import NoWheelComboBox

class Ui_DataConversionDialog(object):
    def setupUi(self, DataConversionDialog):
        if not DataConversionDialog.objectName():
            DataConversionDialog.setObjectName(u"DataConversionDialog")
        DataConversionDialog.resize(560, 365)
        self.form_layout = QVBoxLayout(DataConversionDialog)
        self.form_layout.setObjectName(u"form_layout")
        self.settings = QWidget(DataConversionDialog)
        self.settings.setObjectName(u"settings")
        self.settings_layout = QVBoxLayout(self.settings)
        self.settings_layout.setObjectName(u"settings_layout")
        self.settings_layout.setContentsMargins(0, 0, 0, 0)
        self.form = QFormLayout()
        self.form.setObjectName(u"form")
        self.operation_label = QLabel(self.settings)
        self.operation_label.setObjectName(u"operation_label")

        self.form.setWidget(0, QFormLayout.LabelRole, self.operation_label)

        self.operation = NoWheelComboBox(self.settings)
        self.operation.setObjectName(u"operation")

        self.form.setWidget(0, QFormLayout.FieldRole, self.operation)

        self.source_label = QLabel(self.settings)
        self.source_label.setObjectName(u"source_label")

        self.form.setWidget(1, QFormLayout.LabelRole, self.source_label)

        self.form_source = QLabel(self.settings)
        self.form_source.setObjectName(u"form_source")
        self.form_source.setTextFormat(Qt.PlainText)
        self.form_source.setWordWrap(True)

        self.form.setWidget(1, QFormLayout.FieldRole, self.form_source)

        self.range_label = QLabel(self.settings)
        self.range_label.setObjectName(u"range_label")

        self.form.setWidget(2, QFormLayout.LabelRole, self.range_label)

        self.range_selector = NoWheelComboBox(self.settings)
        self.range_selector.setObjectName(u"range_selector")

        self.form.setWidget(2, QFormLayout.FieldRole, self.range_selector)

        self.full_complex = QCheckBox(self.settings)
        self.full_complex.setObjectName(u"full_complex")

        self.form.setWidget(3, QFormLayout.SpanningRole, self.full_complex)

        self.bounds = QCheckBox(self.settings)
        self.bounds.setObjectName(u"bounds")

        self.form.setWidget(4, QFormLayout.SpanningRole, self.bounds)

        self.name_label = QLabel(self.settings)
        self.name_label.setObjectName(u"name_label")

        self.form.setWidget(5, QFormLayout.LabelRole, self.name_label)

        self.result_name = QLineEdit(self.settings)
        self.result_name.setObjectName(u"result_name")

        self.form.setWidget(5, QFormLayout.FieldRole, self.result_name)


        self.settings_layout.addLayout(self.form)

        self.separator = QFrame(self.settings)
        self.separator.setObjectName(u"separator")
        self.separator.setFrameShape(QFrame.Shape.HLine)
        self.separator.setFrameShadow(QFrame.Shadow.Sunken)

        self.settings_layout.addWidget(self.separator)

        self.panel_layout = QVBoxLayout()
        self.panel_layout.setObjectName(u"panel_layout")

        self.settings_layout.addLayout(self.panel_layout)


        self.form_layout.addWidget(self.settings)

        self.space_below_settings = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.form_layout.addItem(self.space_below_settings)

        self.buttons = QDialogButtonBox(DataConversionDialog)
        self.buttons.setObjectName(u"buttons")
        self.buttons.setStandardButtons(QDialogButtonBox.Cancel)

        self.form_layout.addWidget(self.buttons)

#if QT_CONFIG(shortcut)
        self.operation_label.setBuddy(self.operation)
        self.range_label.setBuddy(self.range_selector)
        self.name_label.setBuddy(self.result_name)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(DataConversionDialog)

        QMetaObject.connectSlotsByName(DataConversionDialog)
    # setupUi

    def retranslateUi(self, DataConversionDialog):
        DataConversionDialog.setWindowTitle(QCoreApplication.translate("DataConversionDialog", u"Data conversion", None))
        self.operation_label.setText(QCoreApplication.translate("DataConversionDialog", u"Operation", None))
        self.source_label.setText(QCoreApplication.translate("DataConversionDialog", u"Source", None))
        self.range_label.setText(QCoreApplication.translate("DataConversionDialog", u"Input range", None))
        self.full_complex.setText(QCoreApplication.translate("DataConversionDialog", u"Use full complex values", None))
#if QT_CONFIG(tooltip)
        self.full_complex.setToolTip(QCoreApplication.translate("DataConversionDialog", u"Clear to convert the active real-valued channel.", None))
#endif // QT_CONFIG(tooltip)
        self.bounds.setText(QCoreApplication.translate("DataConversionDialog", u"Apply current value bounds before conversion", None))
        self.name_label.setText(QCoreApplication.translate("DataConversionDialog", u"Result name", None))
        self.result_name.setPlaceholderText(QCoreApplication.translate("DataConversionDialog", u"Automatic: source \u00b7 channel \u00b7 operation", None))
    # retranslateUi

