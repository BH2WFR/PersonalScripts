# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'background_controls.ui'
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
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QSpacerItem, QToolButton, QWidget)

from utils.qt_widgets import NoWheelComboBox

class Ui_BackgroundControls(object):
    def setupUi(self, BackgroundControls):
        if not BackgroundControls.objectName():
            BackgroundControls.setObjectName(u"BackgroundControls")
        self.background = QHBoxLayout(BackgroundControls)
        self.background.setObjectName(u"background")
        self.plot_background_label = QLabel(BackgroundControls)
        self.plot_background_label.setObjectName(u"plot_background_label")

        self.background.addWidget(self.plot_background_label)

        self.theme = NoWheelComboBox(BackgroundControls)
        self.theme.setObjectName(u"theme")

        self.background.addWidget(self.theme)

        self.surface_background_label = QLabel(BackgroundControls)
        self.surface_background_label.setObjectName(u"surface_background_label")

        self.background.addWidget(self.surface_background_label)

        self.surface_background_button = QPushButton(BackgroundControls)
        self.surface_background_button.setObjectName(u"surface_background_button")

        self.background.addWidget(self.surface_background_button)

        self.reset_surface_background = QToolButton(BackgroundControls)
        self.reset_surface_background.setObjectName(u"reset_surface_background")

        self.background.addWidget(self.reset_surface_background)

        self.background_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.background.addItem(self.background_spacer)

#if QT_CONFIG(shortcut)
        self.surface_background_label.setBuddy(self.surface_background_button)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(BackgroundControls)

        QMetaObject.connectSlotsByName(BackgroundControls)
    # setupUi

    def retranslateUi(self, BackgroundControls):
        self.plot_background_label.setText(QCoreApplication.translate("BackgroundControls", u"1D / 2D background", None))
        self.surface_background_label.setText(QCoreApplication.translate("BackgroundControls", u"3D background", None))
#if QT_CONFIG(tooltip)
        self.surface_background_button.setToolTip(QCoreApplication.translate("BackgroundControls", u"Matrix surfaces and 3D geometry remember separate backgrounds.", None))
#endif // QT_CONFIG(tooltip)
        self.surface_background_button.setText(QCoreApplication.translate("BackgroundControls", u"#FFFFFF", None))
#if QT_CONFIG(tooltip)
        self.reset_surface_background.setToolTip(QCoreApplication.translate("BackgroundControls", u"Restore white for matrix surfaces or deep blue for point clouds and models.", None))
#endif // QT_CONFIG(tooltip)
        self.reset_surface_background.setText(QCoreApplication.translate("BackgroundControls", u"Reset", None))
        pass
    # retranslateUi

