# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'mainwindow.ui'
##
## Created by: Qt User Interface Compiler version 6.12.0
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
    QLabel, QLayout, QMainWindow, QPushButton,
    QSizePolicy, QSpacerItem, QSplitter, QTreeWidgetItem,
    QVBoxLayout, QWidget)

from ..common.navigation import NavigationPane
from ..common.page_toolbar import (PageToolbar, PreviewOptionsToolbar, PreviewPane)
from ..common.task_buttons import TaskControls
from ..common.viewer import PageViewer
from .panel import (ProfileTree, SettingsPanel)

class Ui_RasterizeWindow(object):
    def setupUi(self, RasterizeWindow):
        if not RasterizeWindow.objectName():
            RasterizeWindow.setObjectName(u"RasterizeWindow")
        RasterizeWindow.resize(1440, 900)
        RasterizeWindow.setMinimumSize(QSize(980, 600))
        self.splitter = QSplitter(RasterizeWindow)
        self.splitter.setObjectName(u"splitter")
        self.splitter.setOrientation(Qt.Orientation.Horizontal)
        self.left = QWidget(self.splitter)
        self.left.setObjectName(u"left")
        self.left_layout = QVBoxLayout(self.left)
        self.left_layout.setSpacing(4)
        self.left_layout.setObjectName(u"left_layout")
        self.left_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.left_layout.setContentsMargins(6, 6, 6, 6)
        self.file_actions = QHBoxLayout()
        self.file_actions.setObjectName(u"file_actions")
        self.open_pdf_button = QPushButton(self.left)
        self.open_pdf_button.setObjectName(u"open_pdf_button")

        self.file_actions.addWidget(self.open_pdf_button)

        self.close_pdf_button = QPushButton(self.left)
        self.close_pdf_button.setObjectName(u"close_pdf_button")

        self.file_actions.addWidget(self.close_pdf_button)


        self.left_layout.addLayout(self.file_actions)

        self.profiles_box = QGroupBox(self.left)
        self.profiles_box.setObjectName(u"profiles_box")
        self.profiles_layout = QVBoxLayout(self.profiles_box)
        self.profiles_layout.setSpacing(4)
        self.profiles_layout.setObjectName(u"profiles_layout")
        self.profiles_layout.setContentsMargins(6, 6, 6, 6)
        self.profile_actions = QHBoxLayout()
        self.profile_actions.setObjectName(u"profile_actions")
        self.add_profile_button = QPushButton(self.profiles_box)
        self.add_profile_button.setObjectName(u"add_profile_button")

        self.profile_actions.addWidget(self.add_profile_button)

        self.apply_profile_button = QPushButton(self.profiles_box)
        self.apply_profile_button.setObjectName(u"apply_profile_button")

        self.profile_actions.addWidget(self.apply_profile_button)

        self.profile_stretch = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.profile_actions.addItem(self.profile_stretch)


        self.profiles_layout.addLayout(self.profile_actions)

        self.profile_list = ProfileTree(self.profiles_box)
        self.profile_list.setObjectName(u"profile_list")
        self.profile_list.setRootIsDecorated(False)
        self.profile_list.setUniformRowHeights(True)

        self.profiles_layout.addWidget(self.profile_list)


        self.left_layout.addWidget(self.profiles_box)

        self.settings = SettingsPanel(self.left)
        self.settings.setObjectName(u"settings")
        self.settings.setMinimumSize(QSize(318, 0))

        self.left_layout.addWidget(self.settings)

        self.image_details = QLabel(self.left)
        self.image_details.setObjectName(u"image_details")
        self.image_details.setWordWrap(True)
        self.image_details.setTextFormat(Qt.TextFormat.PlainText)

        self.left_layout.addWidget(self.image_details)

        self.rasterize_button = QPushButton(self.left)
        self.rasterize_button.setObjectName(u"rasterize_button")

        self.left_layout.addWidget(self.rasterize_button)

        self.left_layout.setStretch(2, 1)
        self.splitter.addWidget(self.left)
        self.right_column = QWidget(self.splitter)
        self.right_column.setObjectName(u"right_column")
        self.right_layout = QVBoxLayout(self.right_column)
        self.right_layout.setObjectName(u"right_layout")
        self.right_layout.setContentsMargins(4, 6, 6, 6)
        self.preview_pane = PreviewPane(self.right_column)
        self.preview_pane.setObjectName(u"preview_pane")
        self.preview_body = QWidget(self.preview_pane)
        self.preview_body.setObjectName(u"preview_body")
        self.preview_layout = QVBoxLayout(self.preview_body)
        self.preview_layout.setSpacing(4)
        self.preview_layout.setObjectName(u"preview_layout")
        self.preview_layout.setContentsMargins(0, 0, 0, 0)
        self.content = QSplitter(self.preview_body)
        self.content.setObjectName(u"content")
        self.content.setOrientation(Qt.Orientation.Horizontal)
        self.viewer = PageViewer(self.content)
        self.viewer.setObjectName(u"viewer")
        self.content.addWidget(self.viewer)
        self.navigation = NavigationPane(self.content)
        self.navigation.setObjectName(u"navigation")
        self.content.addWidget(self.navigation)

        self.preview_layout.addWidget(self.content)

        self.footer = QHBoxLayout()
        self.footer.setObjectName(u"footer")
        self.status = QLabel(self.preview_body)
        self.status.setObjectName(u"status")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.status.sizePolicy().hasHeightForWidth())
        self.status.setSizePolicy(sizePolicy)

        self.footer.addWidget(self.status)

        self.task_buttons = TaskControls(self.preview_body)
        self.task_buttons.setObjectName(u"task_buttons")

        self.footer.addWidget(self.task_buttons)

        self.export_button = QPushButton(self.preview_body)
        self.export_button.setObjectName(u"export_button")

        self.footer.addWidget(self.export_button)

        self.footer.setStretch(0, 1)

        self.preview_layout.addLayout(self.footer)

        self.preview_layout.setStretch(0, 1)
        self.preview_pane.setCentralWidget(self.preview_body)
        self.toolbar = PageToolbar(self.preview_pane)
        self.toolbar.setObjectName(u"toolbar")
        self.toolbar.setMovable(False)
        self.preview_pane.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)
        self.tool_toolbar = PreviewOptionsToolbar(self.preview_pane)
        self.tool_toolbar.setObjectName(u"tool_toolbar")
        self.tool_toolbar.setMovable(False)
        self.preview_pane.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.tool_toolbar)

        self.right_layout.addWidget(self.preview_pane)

        self.splitter.addWidget(self.right_column)
        RasterizeWindow.setCentralWidget(self.splitter)

        self.retranslateUi(RasterizeWindow)

        QMetaObject.connectSlotsByName(RasterizeWindow)
    # setupUi

    def retranslateUi(self, RasterizeWindow):
        RasterizeWindow.setWindowTitle(QCoreApplication.translate("RasterizeWindow", u"PDF Rasterizer", None))
        self.open_pdf_button.setText(QCoreApplication.translate("RasterizeWindow", u"Open PDF", None))
        self.close_pdf_button.setText(QCoreApplication.translate("RasterizeWindow", u"Close", None))
        self.profiles_box.setTitle(QCoreApplication.translate("RasterizeWindow", u"Profiles", None))
        self.add_profile_button.setText(QCoreApplication.translate("RasterizeWindow", u"Add copy", None))
        self.apply_profile_button.setText(QCoreApplication.translate("RasterizeWindow", u"Apply to pages\u2026", None))
        ___qtreewidgetitem = self.profile_list.headerItem()
        ___qtreewidgetitem.setText(1, QCoreApplication.translate("RasterizeWindow", u"Pages", None))
        ___qtreewidgetitem.setText(0, QCoreApplication.translate("RasterizeWindow", u"Profile", None))
        self.image_details.setText(QCoreApplication.translate("RasterizeWindow", u"Open a PDF to preview image size and quality.", None))
#if QT_CONFIG(tooltip)
        self.image_details.setToolTip(QCoreApplication.translate("RasterizeWindow", u"The size is for the encoded page image, excluding PDF overhead.", None))
#endif // QT_CONFIG(tooltip)
        self.rasterize_button.setText(QCoreApplication.translate("RasterizeWindow", u"Rasterize entire PDF", None))
#if QT_CONFIG(tooltip)
        self.rasterize_button.setToolTip(QCoreApplication.translate("RasterizeWindow", u"Process the original PDF using the current page profiles. Save the result separately.", None))
#endif // QT_CONFIG(tooltip)
        self.status.setText(QCoreApplication.translate("RasterizeWindow", u"Ready. No PDF loaded.", None))
        self.export_button.setText(QCoreApplication.translate("RasterizeWindow", u"Save PDF\u2026", None))
        self.toolbar.setWindowTitle("")
        self.tool_toolbar.setWindowTitle(QCoreApplication.translate("RasterizeWindow", u"Preview options", None))
    # retranslateUi

