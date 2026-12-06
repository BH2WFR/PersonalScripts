# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'matrix_selector.ui'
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
from PySide6.QtWidgets import (QApplication, QGroupBox, QHBoxLayout, QHeaderView,
    QPushButton, QRadioButton, QSizePolicy, QSpacerItem,
    QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..views.channel_tree import ChannelTree

class Ui_MatrixSelector(object):
    def setupUi(self, MatrixSelector):
        if not MatrixSelector.objectName():
            MatrixSelector.setObjectName(u"MatrixSelector")
        self.matrix_panel_layout = QVBoxLayout(MatrixSelector)
        self.matrix_panel_layout.setObjectName(u"matrix_panel_layout")
        self.matrix_panel_bar = QHBoxLayout()
        self.matrix_panel_bar.setObjectName(u"matrix_panel_bar")
        self.add_overlay = QToolButton(MatrixSelector)
        self.add_overlay.setObjectName(u"add_overlay")

        self.matrix_panel_bar.addWidget(self.add_overlay)

        self.fourier_button = QPushButton(MatrixSelector)
        self.fourier_button.setObjectName(u"fourier_button")

        self.matrix_panel_bar.addWidget(self.fourier_button)

        self.single_matrix_mode = QRadioButton(MatrixSelector)
        self.single_matrix_mode.setObjectName(u"single_matrix_mode")

        self.matrix_panel_bar.addWidget(self.single_matrix_mode)

        self.multiple_matrix_mode = QRadioButton(MatrixSelector)
        self.multiple_matrix_mode.setObjectName(u"multiple_matrix_mode")

        self.matrix_panel_bar.addWidget(self.multiple_matrix_mode)

        self.matrix_panel_bar_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.matrix_panel_bar.addItem(self.matrix_panel_bar_spacer)


        self.matrix_panel_layout.addLayout(self.matrix_panel_bar)

        self.matrix_panel_actions = QHBoxLayout()
        self.matrix_panel_actions.setObjectName(u"matrix_panel_actions")
        self.remove_matrix = QToolButton(MatrixSelector)
        self.remove_matrix.setObjectName(u"remove_matrix")

        self.matrix_panel_actions.addWidget(self.remove_matrix)

        self.none_visible = QPushButton(MatrixSelector)
        self.none_visible.setObjectName(u"none_visible")

        self.matrix_panel_actions.addWidget(self.none_visible)


        self.matrix_panel_layout.addLayout(self.matrix_panel_actions)

        self.matrix_list = ChannelTree(MatrixSelector)
        self.matrix_list.setObjectName(u"matrix_list")
        self.matrix_list.setMinimumSize(QSize(0, 90))
        self.matrix_list.setIndentation(14)

        self.matrix_panel_layout.addWidget(self.matrix_list)


        self.retranslateUi(MatrixSelector)

        QMetaObject.connectSlotsByName(MatrixSelector)
    # setupUi

    def retranslateUi(self, MatrixSelector):
        MatrixSelector.setTitle(QCoreApplication.translate("MatrixSelector", u"Matrices / channels", None))
#if QT_CONFIG(tooltip)
        self.add_overlay.setToolTip(QCoreApplication.translate("MatrixSelector", u"Open one or more files, or choose Open and replace from the arrow menu. Files can also be dropped anywhere in the window.", None))
#endif // QT_CONFIG(tooltip)
        self.fourier_button.setText(QCoreApplication.translate("MatrixSelector", u"Transform\u2026", None))
        self.single_matrix_mode.setText(QCoreApplication.translate("MatrixSelector", u"Single matrix", None))
#if QT_CONFIG(tooltip)
        self.single_matrix_mode.setToolTip(QCoreApplication.translate("MatrixSelector", u"Click a channel or single-channel matrix to show it exclusively. Click a multichannel matrix to expand its channels.", None))
#endif // QT_CONFIG(tooltip)
        self.multiple_matrix_mode.setText(QCoreApplication.translate("MatrixSelector", u"Multiple matrices", None))
#if QT_CONFIG(tooltip)
        self.multiple_matrix_mode.setToolTip(QCoreApplication.translate("MatrixSelector", u"Use channel checkboxes to overlay compatible matrices/channels. Row clicks only choose the editing target.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.remove_matrix.setToolTip(QCoreApplication.translate("MatrixSelector", u"Close the selected matrix and its channels. The source file is unchanged.", None))
#endif // QT_CONFIG(tooltip)
        self.none_visible.setText(QCoreApplication.translate("MatrixSelector", u"Hide all", None))
#if QT_CONFIG(tooltip)
        self.matrix_list.setToolTip(QCoreApplication.translate("MatrixSelector", u"Single matrix: click a channel or single-channel matrix to show it. Multichannel matrices expand without changing visibility. Multiple matrices: click rows to edit and use checkboxes to combine channels. F2 renames the matrix.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

