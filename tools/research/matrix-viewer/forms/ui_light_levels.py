# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'light_levels.ui'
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
    QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSizePolicy, QSlider,
    QVBoxLayout, QWidget)

from utils.qt_widgets import (NoWheelComboBox, NoWheelSpinBox)

class Ui_LightLevels(object):
    def setupUi(self, LightLevels):
        if not LightLevels.objectName():
            LightLevels.setObjectName(u"LightLevels")
        self.main_layout = QVBoxLayout(LightLevels)
        self.main_layout.setObjectName(u"main_layout")
        self.source_row = QHBoxLayout()
        self.source_row.setObjectName(u"source_row")
        self.source_label = QLabel(LightLevels)
        self.source_label.setObjectName(u"source_label")

        self.source_row.addWidget(self.source_label)

        self.source = NoWheelComboBox(LightLevels)
        self.source.setObjectName(u"source")

        self.source_row.addWidget(self.source)


        self.main_layout.addLayout(self.source_row)

        self.levels_grid = QGridLayout()
        self.levels_grid.setObjectName(u"levels_grid")
        self.diffuse_label = QLabel(LightLevels)
        self.diffuse_label.setObjectName(u"diffuse_label")

        self.levels_grid.addWidget(self.diffuse_label, 0, 0, 1, 1)

        self.diffuse_slider = QSlider(LightLevels)
        self.diffuse_slider.setObjectName(u"diffuse_slider")
        self.diffuse_slider.setOrientation(Qt.Horizontal)

        self.levels_grid.addWidget(self.diffuse_slider, 0, 1, 1, 1)

        self.diffuse = NoWheelSpinBox(LightLevels)
        self.diffuse.setObjectName(u"diffuse")

        self.levels_grid.addWidget(self.diffuse, 0, 2, 1, 1)

        self.specular_label = QLabel(LightLevels)
        self.specular_label.setObjectName(u"specular_label")

        self.levels_grid.addWidget(self.specular_label, 1, 0, 1, 1)

        self.specular_slider = QSlider(LightLevels)
        self.specular_slider.setObjectName(u"specular_slider")
        self.specular_slider.setOrientation(Qt.Horizontal)

        self.levels_grid.addWidget(self.specular_slider, 1, 1, 1, 1)

        self.specular = NoWheelSpinBox(LightLevels)
        self.specular.setObjectName(u"specular")

        self.levels_grid.addWidget(self.specular, 1, 2, 1, 1)

        self.fill_label = QLabel(LightLevels)
        self.fill_label.setObjectName(u"fill_label")

        self.levels_grid.addWidget(self.fill_label, 2, 0, 1, 1)

        self.fill_slider = QSlider(LightLevels)
        self.fill_slider.setObjectName(u"fill_slider")
        self.fill_slider.setOrientation(Qt.Horizontal)

        self.levels_grid.addWidget(self.fill_slider, 2, 1, 1, 1)

        self.fill = NoWheelSpinBox(LightLevels)
        self.fill.setObjectName(u"fill")

        self.levels_grid.addWidget(self.fill, 2, 2, 1, 1)

        self.ambient_label = QLabel(LightLevels)
        self.ambient_label.setObjectName(u"ambient_label")

        self.levels_grid.addWidget(self.ambient_label, 3, 0, 1, 1)

        self.ambient_slider = QSlider(LightLevels)
        self.ambient_slider.setObjectName(u"ambient_slider")
        self.ambient_slider.setOrientation(Qt.Horizontal)

        self.levels_grid.addWidget(self.ambient_slider, 3, 1, 1, 1)

        self.ambient = NoWheelSpinBox(LightLevels)
        self.ambient.setObjectName(u"ambient")

        self.levels_grid.addWidget(self.ambient, 3, 2, 1, 1)


        self.main_layout.addLayout(self.levels_grid)

        self.position_box = QGroupBox(LightLevels)
        self.position_box.setObjectName(u"position_box")
        self.position_grid = QGridLayout(self.position_box)
        self.position_grid.setObjectName(u"position_grid")
        self.x_label = QLabel(self.position_box)
        self.x_label.setObjectName(u"x_label")

        self.position_grid.addWidget(self.x_label, 0, 0, 1, 1)

        self.position_x = QLineEdit(self.position_box)
        self.position_x.setObjectName(u"position_x")

        self.position_grid.addWidget(self.position_x, 0, 1, 1, 1)

        self.y_label = QLabel(self.position_box)
        self.y_label.setObjectName(u"y_label")

        self.position_grid.addWidget(self.y_label, 1, 0, 1, 1)

        self.position_y = QLineEdit(self.position_box)
        self.position_y.setObjectName(u"position_y")

        self.position_grid.addWidget(self.position_y, 1, 1, 1, 1)

        self.z_label = QLabel(self.position_box)
        self.z_label.setObjectName(u"z_label")

        self.position_grid.addWidget(self.z_label, 2, 0, 1, 1)

        self.position_z = QLineEdit(self.position_box)
        self.position_z.setObjectName(u"position_z")

        self.position_grid.addWidget(self.position_z, 2, 1, 1, 1)

        self.reset_position = QPushButton(self.position_box)
        self.reset_position.setObjectName(u"reset_position")

        self.position_grid.addWidget(self.reset_position, 3, 0, 1, 2)


        self.main_layout.addWidget(self.position_box)

        self.buttons = QDialogButtonBox(LightLevels)
        self.buttons.setObjectName(u"buttons")
        self.buttons.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok|QDialogButtonBox.RestoreDefaults)

        self.main_layout.addWidget(self.buttons)

#if QT_CONFIG(shortcut)
        self.source_label.setBuddy(self.source)
        self.diffuse_label.setBuddy(self.diffuse)
        self.specular_label.setBuddy(self.specular)
        self.fill_label.setBuddy(self.fill)
        self.ambient_label.setBuddy(self.ambient)
        self.x_label.setBuddy(self.position_x)
        self.y_label.setBuddy(self.position_y)
        self.z_label.setBuddy(self.position_z)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(LightLevels)

        QMetaObject.connectSlotsByName(LightLevels)
    # setupUi

    def retranslateUi(self, LightLevels):
        LightLevels.setWindowTitle(QCoreApplication.translate("LightLevels", u"Light properties", None))
        self.source_label.setText(QCoreApplication.translate("LightLevels", u"Light source", None))
#if QT_CONFIG(tooltip)
        self.source.setToolTip(QCoreApplication.translate("LightLevels", u"The camera point light follows the view from above. The parallel headlight shines along the viewing direction. Drag the movable light or scroll inside its outline to change depth.", None))
#endif // QT_CONFIG(tooltip)
        self.diffuse_label.setText(QCoreApplication.translate("LightLevels", u"Diffuse light", None))
#if QT_CONFIG(accessibility)
        self.diffuse_slider.setAccessibleName(QCoreApplication.translate("LightLevels", u"Diffuse light", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.diffuse_slider.setToolTip(QCoreApplication.translate("LightLevels", u"Scale direct diffuse light without changing the fill, highlights or shadow floor.", None))
#endif // QT_CONFIG(tooltip)
        self.specular_label.setText(QCoreApplication.translate("LightLevels", u"Specular highlights", None))
#if QT_CONFIG(accessibility)
        self.specular_slider.setAccessibleName(QCoreApplication.translate("LightLevels", u"Specular highlights", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.specular_slider.setToolTip(QCoreApplication.translate("LightLevels", u"Brighten reflections without raising the base brightness. The material controls reflectivity and highlight width.", None))
#endif // QT_CONFIG(tooltip)
        self.fill_label.setText(QCoreApplication.translate("LightLevels", u"Fill light", None))
#if QT_CONFIG(accessibility)
        self.fill_slider.setAccessibleName(QCoreApplication.translate("LightLevels", u"Fill light", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.fill_slider.setToolTip(QCoreApplication.translate("LightLevels", u"Scale the soft fill that brightens weakly lit areas without adding highlights.", None))
#endif // QT_CONFIG(tooltip)
        self.ambient_label.setText(QCoreApplication.translate("LightLevels", u"Ambient light", None))
#if QT_CONFIG(accessibility)
        self.ambient_slider.setAccessibleName(QCoreApplication.translate("LightLevels", u"Ambient light", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.ambient_slider.setToolTip(QCoreApplication.translate("LightLevels", u"Scale the minimum brightness in shadows. Stronger diffuse lighting takes precedence.", None))
#endif // QT_CONFIG(tooltip)
        self.position_box.setTitle(QCoreApplication.translate("LightLevels", u"Light position in displayed coordinates", None))
        self.x_label.setText(QCoreApplication.translate("LightLevels", u"X", None))
        self.y_label.setText(QCoreApplication.translate("LightLevels", u"Y", None))
        self.z_label.setText(QCoreApplication.translate("LightLevels", u"Z", None))
        self.reset_position.setText(QCoreApplication.translate("LightLevels", u"Reset light position", None))
    # retranslateUi

