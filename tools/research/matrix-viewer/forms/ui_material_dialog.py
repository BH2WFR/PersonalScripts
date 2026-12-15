# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'material_dialog.ui'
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
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QDialogButtonBox,
    QGridLayout, QLabel, QPushButton, QSizePolicy,
    QSlider, QWidget)

from utils.qt_widgets import NoWheelSpinBox

class Ui_MaterialDialog(object):
    def setupUi(self, MaterialDialog):
        if not MaterialDialog.objectName():
            MaterialDialog.setObjectName(u"MaterialDialog")
        self.controls = QGridLayout(MaterialDialog)
        self.controls.setObjectName(u"controls")
        self.ambient_label = QLabel(MaterialDialog)
        self.ambient_label.setObjectName(u"ambient_label")

        self.controls.addWidget(self.ambient_label, 0, 0, 1, 1)

        self.ambient_slider = QSlider(MaterialDialog)
        self.ambient_slider.setObjectName(u"ambient_slider")
        self.ambient_slider.setOrientation(Qt.Horizontal)

        self.controls.addWidget(self.ambient_slider, 0, 1, 1, 1)

        self.ambient = NoWheelSpinBox(MaterialDialog)
        self.ambient.setObjectName(u"ambient")

        self.controls.addWidget(self.ambient, 0, 2, 1, 1)

        self.diffuse_label = QLabel(MaterialDialog)
        self.diffuse_label.setObjectName(u"diffuse_label")

        self.controls.addWidget(self.diffuse_label, 1, 0, 1, 1)

        self.diffuse_slider = QSlider(MaterialDialog)
        self.diffuse_slider.setObjectName(u"diffuse_slider")
        self.diffuse_slider.setOrientation(Qt.Horizontal)

        self.controls.addWidget(self.diffuse_slider, 1, 1, 1, 1)

        self.diffuse = NoWheelSpinBox(MaterialDialog)
        self.diffuse.setObjectName(u"diffuse")

        self.controls.addWidget(self.diffuse, 1, 2, 1, 1)

        self.specular_label = QLabel(MaterialDialog)
        self.specular_label.setObjectName(u"specular_label")

        self.controls.addWidget(self.specular_label, 2, 0, 1, 1)

        self.specular_slider = QSlider(MaterialDialog)
        self.specular_slider.setObjectName(u"specular_slider")
        self.specular_slider.setOrientation(Qt.Horizontal)

        self.controls.addWidget(self.specular_slider, 2, 1, 1, 1)

        self.specular = NoWheelSpinBox(MaterialDialog)
        self.specular.setObjectName(u"specular")

        self.controls.addWidget(self.specular, 2, 2, 1, 1)

        self.shininess_label = QLabel(MaterialDialog)
        self.shininess_label.setObjectName(u"shininess_label")

        self.controls.addWidget(self.shininess_label, 3, 0, 1, 1)

        self.shininess_slider = QSlider(MaterialDialog)
        self.shininess_slider.setObjectName(u"shininess_slider")
        self.shininess_slider.setOrientation(Qt.Horizontal)

        self.controls.addWidget(self.shininess_slider, 3, 1, 1, 1)

        self.shininess = NoWheelSpinBox(MaterialDialog)
        self.shininess.setObjectName(u"shininess")

        self.controls.addWidget(self.shininess, 3, 2, 1, 1)

        self.fill_label = QLabel(MaterialDialog)
        self.fill_label.setObjectName(u"fill_label")

        self.controls.addWidget(self.fill_label, 4, 0, 1, 1)

        self.fill_slider = QSlider(MaterialDialog)
        self.fill_slider.setObjectName(u"fill_slider")
        self.fill_slider.setOrientation(Qt.Horizontal)

        self.controls.addWidget(self.fill_slider, 4, 1, 1, 1)

        self.fill = NoWheelSpinBox(MaterialDialog)
        self.fill.setObjectName(u"fill")

        self.controls.addWidget(self.fill, 4, 2, 1, 1)

        self.material_label = QLabel(MaterialDialog)
        self.material_label.setObjectName(u"material_label")

        self.controls.addWidget(self.material_label, 5, 0, 1, 1)

        self.material_color_button = QPushButton(MaterialDialog)
        self.material_color_button.setObjectName(u"material_color_button")

        self.controls.addWidget(self.material_color_button, 5, 1, 1, 1)

        self.clear_material = QPushButton(MaterialDialog)
        self.clear_material.setObjectName(u"clear_material")

        self.controls.addWidget(self.clear_material, 5, 2, 1, 1)

        self.buttons = QDialogButtonBox(MaterialDialog)
        self.buttons.setObjectName(u"buttons")
        self.buttons.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok|QDialogButtonBox.RestoreDefaults)

        self.controls.addWidget(self.buttons, 6, 0, 1, 3)

        self.controls.setColumnStretch(1, 1)
#if QT_CONFIG(shortcut)
        self.ambient_label.setBuddy(self.ambient)
        self.diffuse_label.setBuddy(self.diffuse)
        self.specular_label.setBuddy(self.specular)
        self.shininess_label.setBuddy(self.shininess)
        self.fill_label.setBuddy(self.fill)
        self.material_label.setBuddy(self.material_color_button)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(MaterialDialog)

        QMetaObject.connectSlotsByName(MaterialDialog)
    # setupUi

    def retranslateUi(self, MaterialDialog):
        MaterialDialog.setWindowTitle(QCoreApplication.translate("MaterialDialog", u"Material properties", None))
        self.ambient_label.setText(QCoreApplication.translate("MaterialDialog", u"Ambient", None))
#if QT_CONFIG(accessibility)
        self.ambient_slider.setAccessibleName(QCoreApplication.translate("MaterialDialog", u"Ambient", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.ambient_slider.setToolTip(QCoreApplication.translate("MaterialDialog", u"Set the minimum brightness of the base color. Stronger diffuse lighting takes precedence.", None))
#endif // QT_CONFIG(tooltip)
        self.diffuse_label.setText(QCoreApplication.translate("MaterialDialog", u"Diffuse", None))
#if QT_CONFIG(accessibility)
        self.diffuse_slider.setAccessibleName(QCoreApplication.translate("MaterialDialog", u"Diffuse", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.diffuse_slider.setToolTip(QCoreApplication.translate("MaterialDialog", u"Control how strongly the base color responds to the direction of the light.", None))
#endif // QT_CONFIG(tooltip)
        self.specular_label.setText(QCoreApplication.translate("MaterialDialog", u"Specular", None))
#if QT_CONFIG(accessibility)
        self.specular_slider.setAccessibleName(QCoreApplication.translate("MaterialDialog", u"Specular", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.specular_slider.setToolTip(QCoreApplication.translate("MaterialDialog", u"Control how far highlights blend toward white. Set to zero for a matte surface.", None))
#endif // QT_CONFIG(tooltip)
        self.shininess_label.setText(QCoreApplication.translate("MaterialDialog", u"Shininess", None))
#if QT_CONFIG(accessibility)
        self.shininess_slider.setAccessibleName(QCoreApplication.translate("MaterialDialog", u"Shininess", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.shininess_slider.setToolTip(QCoreApplication.translate("MaterialDialog", u"Higher values concentrate the highlight into a smaller area.", None))
#endif // QT_CONFIG(tooltip)
        self.fill_label.setText(QCoreApplication.translate("MaterialDialog", u"Fill light", None))
#if QT_CONFIG(accessibility)
        self.fill_slider.setAccessibleName(QCoreApplication.translate("MaterialDialog", u"Fill light", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.fill_slider.setToolTip(QCoreApplication.translate("MaterialDialog", u"Lift shadows with soft light from the camera without adding a second highlight. Set to zero to use only the selected light and ambient floor.", None))
#endif // QT_CONFIG(tooltip)
        self.material_label.setText(QCoreApplication.translate("MaterialDialog", u"Material color", None))
        self.material_color_button.setText(QCoreApplication.translate("MaterialDialog", u"Auto\u2026", None))
#if QT_CONFIG(tooltip)
        self.material_color_button.setToolTip(QCoreApplication.translate("MaterialDialog", u"Choose a uniform color for this channel. Auto uses source colors when available.", None))
#endif // QT_CONFIG(tooltip)
        self.clear_material.setText(QCoreApplication.translate("MaterialDialog", u"Clear", None))
#if QT_CONFIG(tooltip)
        self.clear_material.setToolTip(QCoreApplication.translate("MaterialDialog", u"Restore the original colors or the default material.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

