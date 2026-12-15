# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'workspace_actions.ui'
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

class Ui_WorkspaceActions(object):
    def setupUi(self, WorkspaceActions):
        if not WorkspaceActions.objectName():
            WorkspaceActions.setObjectName(u"WorkspaceActions")
        WorkspaceActions.setMovable(False)
        WorkspaceActions.setFloatable(False)
        WorkspaceActions.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.extrema_button = QAction(WorkspaceActions)
        self.extrema_button.setObjectName(u"extrema_button")
        self.tab_actions_separator = QAction(WorkspaceActions)
        self.tab_actions_separator.setObjectName(u"tab_actions_separator")
        self.tab_actions_separator.setSeparator(True)
        self.color_lock_button = QAction(WorkspaceActions)
        self.color_lock_button.setObjectName(u"color_lock_button")
        self.color_lock_button.setCheckable(True)
        self.profile_y_lock_button = QAction(WorkspaceActions)
        self.profile_y_lock_button.setObjectName(u"profile_y_lock_button")
        self.profile_y_lock_button.setCheckable(True)
        self.profile_fit_button = QAction(WorkspaceActions)
        self.profile_fit_button.setObjectName(u"profile_fit_button")
        self.spatial_fit_button = QAction(WorkspaceActions)
        self.spatial_fit_button.setObjectName(u"spatial_fit_button")
        self.view_pose_button = QAction(WorkspaceActions)
        self.view_pose_button.setObjectName(u"view_pose_button")
        self.view_settings_button = QAction(WorkspaceActions)
        self.view_settings_button.setObjectName(u"view_settings_button")
        self.menu_separator = QAction(WorkspaceActions)
        self.menu_separator.setObjectName(u"menu_separator")
        self.menu_separator.setSeparator(True)
        self.canvas_menu = QAction(WorkspaceActions)
        self.canvas_menu.setObjectName(u"canvas_menu")

        WorkspaceActions.addAction(self.extrema_button)
        WorkspaceActions.addAction(self.tab_actions_separator)
        WorkspaceActions.addAction(self.color_lock_button)
        WorkspaceActions.addAction(self.profile_y_lock_button)
        WorkspaceActions.addAction(self.profile_fit_button)
        WorkspaceActions.addAction(self.spatial_fit_button)
        WorkspaceActions.addAction(self.view_pose_button)
        WorkspaceActions.addAction(self.view_settings_button)
        WorkspaceActions.addAction(self.menu_separator)
        WorkspaceActions.addAction(self.canvas_menu)

        self.retranslateUi(WorkspaceActions)

        QMetaObject.connectSlotsByName(WorkspaceActions)
    # setupUi

    def retranslateUi(self, WorkspaceActions):
        WorkspaceActions.setWindowTitle(QCoreApplication.translate("WorkspaceActions", u"View tools", None))
        self.extrema_button.setText(QCoreApplication.translate("WorkspaceActions", u"Calculate extrema", None))
        self.extrema_button.setIconText(QCoreApplication.translate("WorkspaceActions", u"Extrema", None))
        self.color_lock_button.setText(QCoreApplication.translate("WorkspaceActions", u"Lock color range", None))
        self.profile_y_lock_button.setText(QCoreApplication.translate("WorkspaceActions", u"Lock Y range", None))
        self.profile_y_lock_button.setIconText(QCoreApplication.translate("WorkspaceActions", u"Lock Y", None))
        self.profile_fit_button.setText(QCoreApplication.translate("WorkspaceActions", u"Fit curve", None))
        self.profile_fit_button.setIconText(QCoreApplication.translate("WorkspaceActions", u"Fit", None))
        self.spatial_fit_button.setText(QCoreApplication.translate("WorkspaceActions", u"Fit view", None))
        self.spatial_fit_button.setIconText(QCoreApplication.translate("WorkspaceActions", u"Fit", None))
        self.view_pose_button.setText(QCoreApplication.translate("WorkspaceActions", u"View parameters\u2026", None))
        self.view_pose_button.setIconText(QCoreApplication.translate("WorkspaceActions", u"View\u2026", None))
#if QT_CONFIG(tooltip)
        self.view_pose_button.setToolTip(QCoreApplication.translate("WorkspaceActions", u"Edit, copy or paste view position, zoom and camera angles.", None))
#endif // QT_CONFIG(tooltip)
        self.view_settings_button.setText(QCoreApplication.translate("WorkspaceActions", u"View settings\u2026", None))
        self.view_settings_button.setIconText(QCoreApplication.translate("WorkspaceActions", u"Settings\u2026", None))
        self.canvas_menu.setText(QCoreApplication.translate("WorkspaceActions", u"Menu", None))
#if QT_CONFIG(tooltip)
        self.canvas_menu.setToolTip(QCoreApplication.translate("WorkspaceActions", u"Open the current view's context menu", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

