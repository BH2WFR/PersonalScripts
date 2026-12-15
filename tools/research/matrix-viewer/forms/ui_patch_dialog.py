# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'patch_dialog.ui'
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
    QFormLayout, QGroupBox, QLabel, QSizePolicy,
    QVBoxLayout, QWidget)

from utils.qt_widgets import (NoWheelComboBox, NoWheelDoubleSpinBox, NoWheelSpinBox)

class Ui_PatchDialog(object):
    def setupUi(self, PatchDialog):
        if not PatchDialog.objectName():
            PatchDialog.setObjectName(u"PatchDialog")
        self.controls = QVBoxLayout(PatchDialog)
        self.controls.setObjectName(u"controls")
        self.description = QLabel(PatchDialog)
        self.description.setObjectName(u"description")
        self.description.setWordWrap(True)

        self.controls.addWidget(self.description)

        self.neighborhood = QGroupBox(PatchDialog)
        self.neighborhood.setObjectName(u"neighborhood")
        self.neighborhood_form = QFormLayout(self.neighborhood)
        self.neighborhood_form.setObjectName(u"neighborhood_form")
        self.neighbors_label = QLabel(self.neighborhood)
        self.neighbors_label.setObjectName(u"neighbors_label")

        self.neighborhood_form.setWidget(0, QFormLayout.LabelRole, self.neighbors_label)

        self.neighbors = NoWheelSpinBox(self.neighborhood)
        self.neighbors.setObjectName(u"neighbors")

        self.neighborhood_form.setWidget(0, QFormLayout.FieldRole, self.neighbors)

        self.min_width_label = QLabel(self.neighborhood)
        self.min_width_label.setObjectName(u"min_width_label")

        self.neighborhood_form.setWidget(1, QFormLayout.LabelRole, self.min_width_label)

        self.min_width = NoWheelSpinBox(self.neighborhood)
        self.min_width.setObjectName(u"min_width")

        self.neighborhood_form.setWidget(1, QFormLayout.FieldRole, self.min_width)

        self.roughness_label = QLabel(self.neighborhood)
        self.roughness_label.setObjectName(u"roughness_label")

        self.neighborhood_form.setWidget(2, QFormLayout.LabelRole, self.roughness_label)

        self.roughness = NoWheelSpinBox(self.neighborhood)
        self.roughness.setObjectName(u"roughness")

        self.neighborhood_form.setWidget(2, QFormLayout.FieldRole, self.roughness)

        self.density_label = QLabel(self.neighborhood)
        self.density_label.setObjectName(u"density_label")

        self.neighborhood_form.setWidget(3, QFormLayout.LabelRole, self.density_label)

        self.density = NoWheelDoubleSpinBox(self.neighborhood)
        self.density.setObjectName(u"density")

        self.neighborhood_form.setWidget(3, QFormLayout.FieldRole, self.density)


        self.controls.addWidget(self.neighborhood)

        self.connectivity = QGroupBox(PatchDialog)
        self.connectivity.setObjectName(u"connectivity")
        self.connectivity_form = QFormLayout(self.connectivity)
        self.connectivity_form.setObjectName(u"connectivity_form")
        self.projection_label = QLabel(self.connectivity)
        self.projection_label.setObjectName(u"projection_label")

        self.connectivity_form.setWidget(0, QFormLayout.LabelRole, self.projection_label)

        self.projection = NoWheelComboBox(self.connectivity)
        self.projection.setObjectName(u"projection")

        self.connectivity_form.setWidget(0, QFormLayout.FieldRole, self.projection)

        self.projected_label = QLabel(self.connectivity)
        self.projected_label.setObjectName(u"projected_label")

        self.connectivity_form.setWidget(1, QFormLayout.LabelRole, self.projected_label)

        self.projected = NoWheelDoubleSpinBox(self.connectivity)
        self.projected.setObjectName(u"projected")

        self.connectivity_form.setWidget(1, QFormLayout.FieldRole, self.projected)

        self.spatial_label = QLabel(self.connectivity)
        self.spatial_label.setObjectName(u"spatial_label")

        self.connectivity_form.setWidget(2, QFormLayout.LabelRole, self.spatial_label)

        self.spatial = NoWheelDoubleSpinBox(self.connectivity)
        self.spatial.setObjectName(u"spatial")

        self.connectivity_form.setWidget(2, QFormLayout.FieldRole, self.spatial)

        self.normal_label = QLabel(self.connectivity)
        self.normal_label.setObjectName(u"normal_label")

        self.connectivity_form.setWidget(3, QFormLayout.LabelRole, self.normal_label)

        self.normal = NoWheelSpinBox(self.connectivity)
        self.normal.setObjectName(u"normal")

        self.connectivity_form.setWidget(3, QFormLayout.FieldRole, self.normal)


        self.controls.addWidget(self.connectivity)

        self.buttons = QDialogButtonBox(PatchDialog)
        self.buttons.setObjectName(u"buttons")
        self.buttons.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok|QDialogButtonBox.RestoreDefaults)

        self.controls.addWidget(self.buttons)

#if QT_CONFIG(shortcut)
        self.neighbors_label.setBuddy(self.neighbors)
        self.min_width_label.setBuddy(self.min_width)
        self.roughness_label.setBuddy(self.roughness)
        self.density_label.setBuddy(self.density)
        self.projection_label.setBuddy(self.projection)
        self.projected_label.setBuddy(self.projected)
        self.spatial_label.setBuddy(self.spatial)
        self.normal_label.setBuddy(self.normal)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(PatchDialog)

        QMetaObject.connectSlotsByName(PatchDialog)
    # setupUi

    def retranslateUi(self, PatchDialog):
        PatchDialog.setWindowTitle(QCoreApplication.translate("PatchDialog", u"Surface patch settings", None))
        self.description.setText(QCoreApplication.translate("PatchDialog", u"Experimental preview for single-sided scans. Smaller edge limits preserve more gaps. Hover over a field for details.", None))
        self.neighborhood.setTitle(QCoreApplication.translate("PatchDialog", u"Local support", None))
        self.neighbors_label.setText(QCoreApplication.translate("PatchDialog", u"Neighborhood size", None))
#if QT_CONFIG(tooltip)
        self.neighbors.setToolTip(QCoreApplication.translate("PatchDialog", u"Number of samples used to fit the tangent plane, including the point itself. Larger neighborhoods suppress noise but can mix nearby surfaces.", None))
#endif // QT_CONFIG(tooltip)
        self.min_width_label.setText(QCoreApplication.translate("PatchDialog", u"Minimum spread", None))
#if QT_CONFIG(tooltip)
        self.min_width.setToolTip(QCoreApplication.translate("PatchDialog", u"Minimum ratio of the second to the largest local variance. Raise to reject narrow runs of points.", None))
#endif // QT_CONFIG(tooltip)
        self.roughness_label.setText(QCoreApplication.translate("PatchDialog", u"Maximum roughness", None))
#if QT_CONFIG(tooltip)
        self.roughness.setToolTip(QCoreApplication.translate("PatchDialog", u"Maximum ratio of normal variance to the smaller in-plane variance. Lower to reject scattered points.", None))
#endif // QT_CONFIG(tooltip)
        self.density_label.setText(QCoreApplication.translate("PatchDialog", u"Maximum local spacing", None))
#if QT_CONFIG(tooltip)
        self.density.setToolTip(QCoreApplication.translate("PatchDialog", u"Limit local spacing relative to the median of supported samples. Lower to exclude sparse patches.", None))
#endif // QT_CONFIG(tooltip)
        self.connectivity.setTitle(QCoreApplication.translate("PatchDialog", u"Connections", None))
        self.projection_label.setText(QCoreApplication.translate("PatchDialog", u"Projection plane", None))
#if QT_CONFIG(tooltip)
        self.projection.setToolTip(QCoreApplication.translate("PatchDialog", u"Choose the plane on which the sample grid is most regular. Auto uses a nearby coordinate plane or a best-fit plane.", None))
#endif // QT_CONFIG(tooltip)
        self.projected_label.setText(QCoreApplication.translate("PatchDialog", u"Projected edge limit", None))
#if QT_CONFIG(tooltip)
        self.projected.setToolTip(QCoreApplication.translate("PatchDialog", u"Maximum projected length relative to the closer sampling interval at the endpoints. Values below 2 help preserve missing samples on regular grids.", None))
#endif // QT_CONFIG(tooltip)
        self.spatial_label.setText(QCoreApplication.translate("PatchDialog", u"3D edge limit", None))
#if QT_CONFIG(tooltip)
        self.spatial.setToolTip(QCoreApplication.translate("PatchDialog", u"Maximum length relative to local 3D spacing. Lower to avoid crossing gaps. Raise for steep surfaces.", None))
#endif // QT_CONFIG(tooltip)
        self.normal_label.setText(QCoreApplication.translate("PatchDialog", u"Maximum normal component", None))
#if QT_CONFIG(tooltip)
        self.normal.setToolTip(QCoreApplication.translate("PatchDialog", u"Maximum fraction of edge length perpendicular to either local tangent plane. Lower to reject steps.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

