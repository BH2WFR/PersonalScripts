# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'cloud_outlier_dialog.ui'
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
from PySide6.QtWidgets import (QApplication, QDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSizePolicy,
    QSpacerItem, QVBoxLayout, QWidget)

from utils.qt_widgets import (NoWheelComboBox, NoWheelDoubleSpinBox, NoWheelSpinBox)

class Ui_CloudOutlierDialog(object):
    def setupUi(self, CloudOutlierDialog):
        if not CloudOutlierDialog.objectName():
            CloudOutlierDialog.setObjectName(u"CloudOutlierDialog")
        CloudOutlierDialog.resize(760, 620)
        self.vertical_layout = QVBoxLayout(CloudOutlierDialog)
        self.vertical_layout.setObjectName(u"vertical_layout")
        self.vertical_layout.setContentsMargins(6, 2, 6, 6)
        self.parameters = QFormLayout()
        self.parameters.setObjectName(u"parameters")
        self.scope_label = QLabel(CloudOutlierDialog)
        self.scope_label.setObjectName(u"scope_label")

        self.parameters.setWidget(0, QFormLayout.LabelRole, self.scope_label)

        self.scope = NoWheelComboBox(CloudOutlierDialog)
        self.scope.setObjectName(u"scope")

        self.parameters.setWidget(0, QFormLayout.FieldRole, self.scope)

        self.method_label = QLabel(CloudOutlierDialog)
        self.method_label.setObjectName(u"method_label")

        self.parameters.setWidget(1, QFormLayout.LabelRole, self.method_label)

        self.method = NoWheelComboBox(CloudOutlierDialog)
        self.method.setObjectName(u"method")

        self.parameters.setWidget(1, QFormLayout.FieldRole, self.method)

        self.neighbors_label = QLabel(CloudOutlierDialog)
        self.neighbors_label.setObjectName(u"neighbors_label")

        self.parameters.setWidget(2, QFormLayout.LabelRole, self.neighbors_label)

        self.neighbors = NoWheelSpinBox(CloudOutlierDialog)
        self.neighbors.setObjectName(u"neighbors")

        self.parameters.setWidget(2, QFormLayout.FieldRole, self.neighbors)

        self.deviation_label = QLabel(CloudOutlierDialog)
        self.deviation_label.setObjectName(u"deviation_label")

        self.parameters.setWidget(3, QFormLayout.LabelRole, self.deviation_label)

        self.deviation = NoWheelDoubleSpinBox(CloudOutlierDialog)
        self.deviation.setObjectName(u"deviation")

        self.parameters.setWidget(3, QFormLayout.FieldRole, self.deviation)

        self.radius_label = QLabel(CloudOutlierDialog)
        self.radius_label.setObjectName(u"radius_label")

        self.parameters.setWidget(4, QFormLayout.LabelRole, self.radius_label)

        self.radius = QLineEdit(CloudOutlierDialog)
        self.radius.setObjectName(u"radius")

        self.parameters.setWidget(4, QFormLayout.FieldRole, self.radius)

        self.minimum_neighbors_label = QLabel(CloudOutlierDialog)
        self.minimum_neighbors_label.setObjectName(u"minimum_neighbors_label")

        self.parameters.setWidget(5, QFormLayout.LabelRole, self.minimum_neighbors_label)

        self.minimum_neighbors = NoWheelSpinBox(CloudOutlierDialog)
        self.minimum_neighbors.setObjectName(u"minimum_neighbors")

        self.parameters.setWidget(5, QFormLayout.FieldRole, self.minimum_neighbors)


        self.vertical_layout.addLayout(self.parameters)

        self.preview_layout = QVBoxLayout()
        self.preview_layout.setObjectName(u"preview_layout")

        self.vertical_layout.addLayout(self.preview_layout)

        self.status = QLabel(CloudOutlierDialog)
        self.status.setObjectName(u"status")
        self.status.setWordWrap(True)

        self.vertical_layout.addWidget(self.status)

        self.action_layout = QHBoxLayout()
        self.action_layout.setObjectName(u"action_layout")
        self.space = QSpacerItem(1, 1, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.action_layout.addItem(self.space)

        self.preview = QPushButton(CloudOutlierDialog)
        self.preview.setObjectName(u"preview")

        self.action_layout.addWidget(self.preview)

        self.create_cloud = QPushButton(CloudOutlierDialog)
        self.create_cloud.setObjectName(u"create_cloud")

        self.action_layout.addWidget(self.create_cloud)

        self.cancel_button = QPushButton(CloudOutlierDialog)
        self.cancel_button.setObjectName(u"cancel_button")

        self.action_layout.addWidget(self.cancel_button)


        self.vertical_layout.addLayout(self.action_layout)

        self.vertical_layout.setStretch(1, 1)
#if QT_CONFIG(shortcut)
        self.scope_label.setBuddy(self.scope)
        self.method_label.setBuddy(self.method)
        self.neighbors_label.setBuddy(self.neighbors)
        self.deviation_label.setBuddy(self.deviation)
        self.radius_label.setBuddy(self.radius)
        self.minimum_neighbors_label.setBuddy(self.minimum_neighbors)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(CloudOutlierDialog)

        self.preview.setDefault(True)


        QMetaObject.connectSlotsByName(CloudOutlierDialog)
    # setupUi

    def retranslateUi(self, CloudOutlierDialog):
        CloudOutlierDialog.setWindowTitle(QCoreApplication.translate("CloudOutlierDialog", u"Remove point cloud outliers", None))
        self.scope_label.setText(QCoreApplication.translate("CloudOutlierDialog", u"Scope", None))
        self.method_label.setText(QCoreApplication.translate("CloudOutlierDialog", u"Method", None))
        self.neighbors_label.setText(QCoreApplication.translate("CloudOutlierDialog", u"Nearest neighbors", None))
        self.deviation_label.setText(QCoreApplication.translate("CloudOutlierDialog", u"Standard deviation multiplier", None))
        self.radius_label.setText(QCoreApplication.translate("CloudOutlierDialog", u"Radius (XYZ units)", None))
        self.minimum_neighbors_label.setText(QCoreApplication.translate("CloudOutlierDialog", u"Minimum neighbors", None))
        self.preview.setText(QCoreApplication.translate("CloudOutlierDialog", u"Preview outliers", None))
        self.create_cloud.setText(QCoreApplication.translate("CloudOutlierDialog", u"Create filtered cloud", None))
        self.cancel_button.setText(QCoreApplication.translate("CloudOutlierDialog", u"Cancel", None))
    # retranslateUi

