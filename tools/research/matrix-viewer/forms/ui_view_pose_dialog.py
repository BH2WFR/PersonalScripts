# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'view_pose_dialog.ui'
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
    QDialogButtonBox, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QRadioButton,
    QSizePolicy, QVBoxLayout, QWidget)

class Ui_ViewPoseDialog(object):
    def setupUi(self, ViewPoseDialog):
        if not ViewPoseDialog.objectName():
            ViewPoseDialog.setObjectName(u"ViewPoseDialog")
        self.main_layout = QVBoxLayout(ViewPoseDialog)
        self.main_layout.setObjectName(u"main_layout")
        self.position_box = QGroupBox(ViewPoseDialog)
        self.position_box.setObjectName(u"position_box")
        self.position_grid = QGridLayout(self.position_box)
        self.position_grid.setObjectName(u"position_grid")
        self.x_label = QLabel(self.position_box)
        self.x_label.setObjectName(u"x_label")

        self.position_grid.addWidget(self.x_label, 0, 1, 1, 1)

        self.y_label = QLabel(self.position_box)
        self.y_label.setObjectName(u"y_label")

        self.position_grid.addWidget(self.y_label, 0, 2, 1, 1)

        self.z_label = QLabel(self.position_box)
        self.z_label.setObjectName(u"z_label")

        self.position_grid.addWidget(self.z_label, 0, 3, 1, 1)

        self.center_label = QLabel(self.position_box)
        self.center_label.setObjectName(u"center_label")

        self.position_grid.addWidget(self.center_label, 1, 0, 1, 1)

        self.center_x = QLineEdit(self.position_box)
        self.center_x.setObjectName(u"center_x")

        self.position_grid.addWidget(self.center_x, 1, 1, 1, 1)

        self.center_y = QLineEdit(self.position_box)
        self.center_y.setObjectName(u"center_y")

        self.position_grid.addWidget(self.center_y, 1, 2, 1, 1)

        self.center_z = QLineEdit(self.position_box)
        self.center_z.setObjectName(u"center_z")

        self.position_grid.addWidget(self.center_z, 1, 3, 1, 1)

        self.zoom_label = QLabel(self.position_box)
        self.zoom_label.setObjectName(u"zoom_label")

        self.position_grid.addWidget(self.zoom_label, 2, 0, 1, 1)

        self.zoom_x = QLineEdit(self.position_box)
        self.zoom_x.setObjectName(u"zoom_x")

        self.position_grid.addWidget(self.zoom_x, 2, 1, 1, 1)

        self.zoom_y = QLineEdit(self.position_box)
        self.zoom_y.setObjectName(u"zoom_y")

        self.position_grid.addWidget(self.zoom_y, 2, 2, 1, 1)

        self.parallel = QCheckBox(self.position_box)
        self.parallel.setObjectName(u"parallel")

        self.position_grid.addWidget(self.parallel, 2, 3, 1, 1)


        self.main_layout.addWidget(self.position_box)

        self.camera_box = QGroupBox(ViewPoseDialog)
        self.camera_box.setObjectName(u"camera_box")
        self.camera_grid = QGridLayout(self.camera_box)
        self.camera_grid.setObjectName(u"camera_grid")
        self.by_angle = QRadioButton(self.camera_box)
        self.by_angle.setObjectName(u"by_angle")
        self.by_angle.setChecked(True)

        self.camera_grid.addWidget(self.by_angle, 0, 0, 1, 1)

        self.azimuth_label = QLabel(self.camera_box)
        self.azimuth_label.setObjectName(u"azimuth_label")

        self.camera_grid.addWidget(self.azimuth_label, 0, 1, 1, 1)

        self.elevation_label = QLabel(self.camera_box)
        self.elevation_label.setObjectName(u"elevation_label")

        self.camera_grid.addWidget(self.elevation_label, 0, 2, 1, 1)

        self.distance_label = QLabel(self.camera_box)
        self.distance_label.setObjectName(u"distance_label")

        self.camera_grid.addWidget(self.distance_label, 0, 3, 1, 1)

        self.azimuth = QLineEdit(self.camera_box)
        self.azimuth.setObjectName(u"azimuth")

        self.camera_grid.addWidget(self.azimuth, 1, 1, 1, 1)

        self.elevation = QLineEdit(self.camera_box)
        self.elevation.setObjectName(u"elevation")

        self.camera_grid.addWidget(self.elevation, 1, 2, 1, 1)

        self.distance = QLineEdit(self.camera_box)
        self.distance.setObjectName(u"distance")

        self.camera_grid.addWidget(self.distance, 1, 3, 1, 1)

        self.by_position = QRadioButton(self.camera_box)
        self.by_position.setObjectName(u"by_position")

        self.camera_grid.addWidget(self.by_position, 2, 0, 1, 1)

        self.eye_x_label = QLabel(self.camera_box)
        self.eye_x_label.setObjectName(u"eye_x_label")

        self.camera_grid.addWidget(self.eye_x_label, 2, 1, 1, 1)

        self.eye_y_label = QLabel(self.camera_box)
        self.eye_y_label.setObjectName(u"eye_y_label")

        self.camera_grid.addWidget(self.eye_y_label, 2, 2, 1, 1)

        self.eye_z_label = QLabel(self.camera_box)
        self.eye_z_label.setObjectName(u"eye_z_label")

        self.camera_grid.addWidget(self.eye_z_label, 2, 3, 1, 1)

        self.eye_x = QLineEdit(self.camera_box)
        self.eye_x.setObjectName(u"eye_x")

        self.camera_grid.addWidget(self.eye_x, 3, 1, 1, 1)

        self.eye_y = QLineEdit(self.camera_box)
        self.eye_y.setObjectName(u"eye_y")

        self.camera_grid.addWidget(self.eye_y, 3, 2, 1, 1)

        self.eye_z = QLineEdit(self.camera_box)
        self.eye_z.setObjectName(u"eye_z")

        self.camera_grid.addWidget(self.eye_z, 3, 3, 1, 1)

        self.roll_label = QLabel(self.camera_box)
        self.roll_label.setObjectName(u"roll_label")

        self.camera_grid.addWidget(self.roll_label, 4, 0, 1, 1)

        self.roll = QLineEdit(self.camera_box)
        self.roll.setObjectName(u"roll")

        self.camera_grid.addWidget(self.roll, 4, 1, 1, 1)


        self.main_layout.addWidget(self.camera_box)

        self.readout = QLabel(ViewPoseDialog)
        self.readout.setObjectName(u"readout")
        self.readout.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.readout.setTextFormat(Qt.PlainText)

        self.main_layout.addWidget(self.readout)

        self.hint = QLabel(ViewPoseDialog)
        self.hint.setObjectName(u"hint")
        self.hint.setWordWrap(True)

        self.main_layout.addWidget(self.hint)

        self.clipboard_row = QHBoxLayout()
        self.clipboard_row.setObjectName(u"clipboard_row")
        self.copy_button = QPushButton(ViewPoseDialog)
        self.copy_button.setObjectName(u"copy_button")

        self.clipboard_row.addWidget(self.copy_button)

        self.paste_button = QPushButton(ViewPoseDialog)
        self.paste_button.setObjectName(u"paste_button")

        self.clipboard_row.addWidget(self.paste_button)

        self.relative_button = QPushButton(ViewPoseDialog)
        self.relative_button.setObjectName(u"relative_button")

        self.clipboard_row.addWidget(self.relative_button)

        self.current_button = QPushButton(ViewPoseDialog)
        self.current_button.setObjectName(u"current_button")

        self.clipboard_row.addWidget(self.current_button)


        self.main_layout.addLayout(self.clipboard_row)

        self.buttons = QDialogButtonBox(ViewPoseDialog)
        self.buttons.setObjectName(u"buttons")
        self.buttons.setStandardButtons(QDialogButtonBox.Apply|QDialogButtonBox.Cancel|QDialogButtonBox.Ok)

        self.main_layout.addWidget(self.buttons)


        self.retranslateUi(ViewPoseDialog)

        QMetaObject.connectSlotsByName(ViewPoseDialog)
    # setupUi

    def retranslateUi(self, ViewPoseDialog):
        ViewPoseDialog.setWindowTitle(QCoreApplication.translate("ViewPoseDialog", u"View parameters", None))
        self.position_box.setTitle(QCoreApplication.translate("ViewPoseDialog", u"Position and zoom", None))
        self.x_label.setText(QCoreApplication.translate("ViewPoseDialog", u"X", None))
        self.y_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Y", None))
        self.z_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Z", None))
        self.center_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Center", None))
#if QT_CONFIG(accessibility)
        self.center_x.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Center X", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(accessibility)
        self.center_y.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Center Y", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(accessibility)
        self.center_z.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Center Z", None))
#endif // QT_CONFIG(accessibility)
        self.zoom_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Zoom (\u00d7)", None))
#if QT_CONFIG(accessibility)
        self.zoom_x.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Zoom X", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(accessibility)
        self.zoom_y.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Zoom Y", None))
#endif // QT_CONFIG(accessibility)
        self.parallel.setText(QCoreApplication.translate("ViewPoseDialog", u"Orthographic projection", None))
        self.camera_box.setTitle(QCoreApplication.translate("ViewPoseDialog", u"Camera", None))
        self.by_angle.setText(QCoreApplication.translate("ViewPoseDialog", u"Angles and distance", None))
        self.azimuth_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Azimuth (\u00b0)", None))
        self.elevation_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Elevation (\u00b0)", None))
        self.distance_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Distance", None))
#if QT_CONFIG(accessibility)
        self.azimuth.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"azimuth", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(accessibility)
        self.elevation.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"elevation", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(accessibility)
        self.distance.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"distance", None))
#endif // QT_CONFIG(accessibility)
        self.by_position.setText(QCoreApplication.translate("ViewPoseDialog", u"Camera position", None))
        self.eye_x_label.setText(QCoreApplication.translate("ViewPoseDialog", u"X", None))
        self.eye_y_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Y", None))
        self.eye_z_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Z", None))
#if QT_CONFIG(accessibility)
        self.eye_x.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Camera X", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(accessibility)
        self.eye_y.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Camera Y", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(accessibility)
        self.eye_z.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Camera Z", None))
#endif // QT_CONFIG(accessibility)
        self.roll_label.setText(QCoreApplication.translate("ViewPoseDialog", u"Roll (\u00b0)", None))
#if QT_CONFIG(accessibility)
        self.roll.setAccessibleName(QCoreApplication.translate("ViewPoseDialog", u"Roll", None))
#endif // QT_CONFIG(accessibility)
        self.copy_button.setText(QCoreApplication.translate("ViewPoseDialog", u"Copy view", None))
#if QT_CONFIG(tooltip)
        self.copy_button.setToolTip(QCoreApplication.translate("ViewPoseDialog", u"Copy the values in this editor as text.", None))
#endif // QT_CONFIG(tooltip)
        self.paste_button.setText(QCoreApplication.translate("ViewPoseDialog", u"Paste view", None))
#if QT_CONFIG(tooltip)
        self.paste_button.setToolTip(QCoreApplication.translate("ViewPoseDialog", u"Load the exact plot ranges or camera in displayed coordinates.", None))
#endif // QT_CONFIG(tooltip)
        self.relative_button.setText(QCoreApplication.translate("ViewPoseDialog", u"Paste relative", None))
#if QT_CONFIG(tooltip)
        self.relative_button.setToolTip(QCoreApplication.translate("ViewPoseDialog", u"Scale pan and zoom with the target data, keeping camera angles.", None))
#endif // QT_CONFIG(tooltip)
        self.current_button.setText(QCoreApplication.translate("ViewPoseDialog", u"Read current", None))
#if QT_CONFIG(tooltip)
        self.current_button.setToolTip(QCoreApplication.translate("ViewPoseDialog", u"Reload the current view and discard unapplied edits.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

