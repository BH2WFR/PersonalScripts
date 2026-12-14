# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'interpretation_dialog.ui'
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
    QDialogButtonBox, QFormLayout, QGroupBox, QLabel,
    QRadioButton, QSizePolicy, QVBoxLayout, QWidget)

from utils.qt_widgets import NoWheelComboBox

class Ui_InterpretationDialog(object):
    def setupUi(self, InterpretationDialog):
        if not InterpretationDialog.objectName():
            InterpretationDialog.setObjectName(u"InterpretationDialog")
        self.dialog_layout = QVBoxLayout(InterpretationDialog)
        self.dialog_layout.setObjectName(u"dialog_layout")
        self.source = QLabel(InterpretationDialog)
        self.source.setObjectName(u"source")
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setWordWrap(True)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.dialog_layout.addWidget(self.source)

        self.choices = QGroupBox(InterpretationDialog)
        self.choices.setObjectName(u"choices")
        self.choices_layout = QVBoxLayout(self.choices)
        self.choices_layout.setObjectName(u"choices_layout")
        self.matrix = QRadioButton(self.choices)
        self.matrix.setObjectName(u"matrix")
        self.matrix.setChecked(True)

        self.choices_layout.addWidget(self.matrix)

        self.columns = QRadioButton(self.choices)
        self.columns.setObjectName(u"columns")

        self.choices_layout.addWidget(self.columns)

        self.rows = QRadioButton(self.choices)
        self.rows.setObjectName(u"rows")

        self.choices_layout.addWidget(self.rows)

        self.color_form = QFormLayout()
        self.color_form.setObjectName(u"color_form")
        self.color_label = QLabel(self.choices)
        self.color_label.setObjectName(u"color_label")

        self.color_form.setWidget(0, QFormLayout.LabelRole, self.color_label)

        self.color_range = NoWheelComboBox(self.choices)
        self.color_range.setObjectName(u"color_range")

        self.color_form.setWidget(0, QFormLayout.FieldRole, self.color_range)


        self.choices_layout.addLayout(self.color_form)

        self.note = QLabel(self.choices)
        self.note.setObjectName(u"note")
        self.note.setWordWrap(True)

        self.choices_layout.addWidget(self.note)


        self.dialog_layout.addWidget(self.choices)

        self.apply_matching = QCheckBox(InterpretationDialog)
        self.apply_matching.setObjectName(u"apply_matching")

        self.dialog_layout.addWidget(self.apply_matching)

        self.buttons = QDialogButtonBox(InterpretationDialog)
        self.buttons.setObjectName(u"buttons")
        self.buttons.setStandardButtons(QDialogButtonBox.StandardButton.Cancel|QDialogButtonBox.StandardButton.Open)

        self.dialog_layout.addWidget(self.buttons)

#if QT_CONFIG(shortcut)
        self.color_label.setBuddy(self.color_range)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(InterpretationDialog)

        QMetaObject.connectSlotsByName(InterpretationDialog)
    # setupUi

    def retranslateUi(self, InterpretationDialog):
        InterpretationDialog.setWindowTitle(QCoreApplication.translate("InterpretationDialog", u"Choose matrix interpretation", None))
        self.choices.setTitle(QCoreApplication.translate("InterpretationDialog", u"Open as", None))
        self.matrix.setText(QCoreApplication.translate("InterpretationDialog", u"2D matrix (keep all rows and columns)", None))
        self.columns.setText(QCoreApplication.translate("InterpretationDialog", u"Point cloud (XYZ columns)", None))
        self.rows.setText(QCoreApplication.translate("InterpretationDialog", u"Point cloud (XYZ rows)", None))
        self.color_label.setText(QCoreApplication.translate("InterpretationDialog", u"Color range", None))
        self.apply_matching.setText(QCoreApplication.translate("InterpretationDialog", u"Apply to matching arrays in this import", None))
#if QT_CONFIG(tooltip)
        self.apply_matching.setToolTip(QCoreApplication.translate("InterpretationDialog", u"Reuse this choice for later arrays with the same available layouts and real or complex type. Auto detects each table's color range separately.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

