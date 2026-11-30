# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'curve_actions.ui'
##
## Created by: Qt User Interface Compiler version 6.8.3
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QAction, QBrush, QColor, QConicalGradient,
    QCursor, QFont, QFontDatabase, QGradient,
    QIcon, QImage, QKeySequence, QLinearGradient,
    QPainter, QPalette, QPixmap, QRadialGradient,
    QTransform)
from PySide6.QtWidgets import (QApplication, QSizePolicy, QToolBar, QWidget)

class Ui_CurveActions(object):
    def setupUi(self, CurveActions):
        if not CurveActions.objectName():
            CurveActions.setObjectName(u"CurveActions")
        CurveActions.setMovable(False)
        CurveActions.setFloatable(False)
        CurveActions.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.extrema_button = QAction(CurveActions)
        self.extrema_button.setObjectName(u"extrema_button")
        self.actions_separator = QAction(CurveActions)
        self.actions_separator.setObjectName(u"actions_separator")
        self.actions_separator.setSeparator(True)
        self.y_lock_button = QAction(CurveActions)
        self.y_lock_button.setObjectName(u"y_lock_button")
        self.y_lock_button.setCheckable(True)
        self.fit = QAction(CurveActions)
        self.fit.setObjectName(u"fit")
        self.settings_button = QAction(CurveActions)
        self.settings_button.setObjectName(u"settings_button")
        self.menu_separator = QAction(CurveActions)
        self.menu_separator.setObjectName(u"menu_separator")
        self.menu_separator.setSeparator(True)
        self.canvas_menu = QAction(CurveActions)
        self.canvas_menu.setObjectName(u"canvas_menu")

        CurveActions.addAction(self.extrema_button)
        CurveActions.addAction(self.actions_separator)
        CurveActions.addAction(self.y_lock_button)
        CurveActions.addAction(self.fit)
        CurveActions.addAction(self.settings_button)
        CurveActions.addAction(self.menu_separator)
        CurveActions.addAction(self.canvas_menu)

        self.retranslateUi(CurveActions)

        QMetaObject.connectSlotsByName(CurveActions)
    # setupUi

    def retranslateUi(self, CurveActions):
        CurveActions.setWindowTitle(QCoreApplication.translate("CurveActions", u"Curve tools", None))
        self.extrema_button.setText(QCoreApplication.translate("CurveActions", u"Calculate extrema", None))
        self.extrema_button.setIconText(QCoreApplication.translate("CurveActions", u"Extrema", None))
        self.y_lock_button.setText(QCoreApplication.translate("CurveActions", u"Lock Y range", None))
        self.y_lock_button.setIconText(QCoreApplication.translate("CurveActions", u"Lock Y", None))
        self.fit.setText(QCoreApplication.translate("CurveActions", u"Fit curve", None))
        self.fit.setIconText(QCoreApplication.translate("CurveActions", u"Fit", None))
        self.settings_button.setText(QCoreApplication.translate("CurveActions", u"View settings\u2026", None))
        self.settings_button.setIconText(QCoreApplication.translate("CurveActions", u"Settings\u2026", None))
        self.canvas_menu.setText(QCoreApplication.translate("CurveActions", u"Menu", None))
#if QT_CONFIG(tooltip)
        self.canvas_menu.setToolTip(QCoreApplication.translate("CurveActions", u"Open the current view's context menu", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

