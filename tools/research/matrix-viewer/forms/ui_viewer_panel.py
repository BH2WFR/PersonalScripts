# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'viewer_panel.ui'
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
    QSizePolicy, QSlider, QSplitter, QStackedWidget,
    QTabWidget, QVBoxLayout, QWidget)

from ..views.image_view import ImageView
from ..views.overlay_profile import OverlayProfile
from ..views.profile_view import ProfileView
from ..views.qt_widgets import OptionalIndexSpinBox
from ..views.raw_view import RawDataView
from ..views.surface_view import SurfaceView
from utils.qt_widgets import NoWheelComboBox

class Ui_ViewerPanel(object):
    def setupUi(self, ViewerPanel):
        if not ViewerPanel.objectName():
            ViewerPanel.setObjectName(u"ViewerPanel")
        self.right_layout = QVBoxLayout(ViewerPanel)
        self.right_layout.setObjectName(u"right_layout")
        self.right_layout.setContentsMargins(2, 0, 0, 0)
        self.vertical = QSplitter(ViewerPanel)
        self.vertical.setObjectName(u"vertical")
        self.vertical.setOrientation(Qt.Vertical)
        self.vertical.setChildrenCollapsible(False)
        self.tabs = QTabWidget(self.vertical)
        self.tabs.setObjectName(u"tabs")
        self.primary_view = QStackedWidget()
        self.primary_view.setObjectName(u"primary_view")
        self.image_view = ImageView()
        self.image_view.setObjectName(u"image_view")
        self.primary_view.addWidget(self.image_view)
        self.tabs.addTab(self.primary_view, "")
        self.secondary_view = QStackedWidget()
        self.secondary_view.setObjectName(u"secondary_view")
        self.surface_view = SurfaceView()
        self.surface_view.setObjectName(u"surface_view")
        self.secondary_view.addWidget(self.surface_view)
        self.tabs.addTab(self.secondary_view, "")
        self.raw_view = RawDataView()
        self.raw_view.setObjectName(u"raw_view")
        self.tabs.addTab(self.raw_view, "")
        self.vertical.addWidget(self.tabs)
        self.profile_area = QWidget(self.vertical)
        self.profile_area.setObjectName(u"profile_area")
        self.profile_layout = QVBoxLayout(self.profile_area)
        self.profile_layout.setObjectName(u"profile_layout")
        self.profile_layout.setContentsMargins(0, 2, 0, 0)
        self.profile_controls = QWidget(self.profile_area)
        self.profile_controls.setObjectName(u"profile_controls")
        self.profile_selector_layout = QVBoxLayout(self.profile_controls)
        self.profile_selector_layout.setObjectName(u"profile_selector_layout")
        self.profile_selector_layout.setContentsMargins(0, 0, 0, 0)
        self.profile_selector_selector = QHBoxLayout()
        self.profile_selector_selector.setObjectName(u"profile_selector_selector")
        self.profile_selector_profile_inline = QLabel(self.profile_controls)
        self.profile_selector_profile_inline.setObjectName(u"profile_selector_profile_inline")

        self.profile_selector_selector.addWidget(self.profile_selector_profile_inline)

        self.profile_direction = NoWheelComboBox(self.profile_controls)
        self.profile_direction.addItem("")
        self.profile_direction.addItem("")
        self.profile_direction.setObjectName(u"profile_direction")

        self.profile_selector_selector.addWidget(self.profile_direction)

        self.profile_index = OptionalIndexSpinBox(self.profile_controls)
        self.profile_index.setObjectName(u"profile_index")

        self.profile_selector_selector.addWidget(self.profile_index)

        self.profile_slider = QSlider(self.profile_controls)
        self.profile_slider.setObjectName(u"profile_slider")
        self.profile_slider.setOrientation(Qt.Horizontal)

        self.profile_selector_selector.addWidget(self.profile_slider)

        self.profile_toggle = QPushButton(self.profile_controls)
        self.profile_toggle.setObjectName(u"profile_toggle")

        self.profile_selector_selector.addWidget(self.profile_toggle)

        self.profile_selector_selector.setStretch(3, 1)

        self.profile_selector_layout.addLayout(self.profile_selector_selector)


        self.profile_layout.addWidget(self.profile_controls)

        self.profile_view = ProfileView(self.profile_area)
        self.profile_view.setObjectName(u"profile_view")

        self.profile_layout.addWidget(self.profile_view)

        self.overlay_profile = OverlayProfile(self.profile_area)
        self.overlay_profile.setObjectName(u"overlay_profile")

        self.profile_layout.addWidget(self.overlay_profile)

        self.vertical.addWidget(self.profile_area)

        self.right_layout.addWidget(self.vertical)

        self.hint = QLabel(ViewerPanel)
        self.hint.setObjectName(u"hint")
        self.hint.setWordWrap(True)

        self.right_layout.addWidget(self.hint)


        self.retranslateUi(ViewerPanel)

        QMetaObject.connectSlotsByName(ViewerPanel)
    # setupUi

    def retranslateUi(self, ViewerPanel):
        self.tabs.setTabText(self.tabs.indexOf(self.primary_view), QCoreApplication.translate("ViewerPanel", u"2D image", None))
        self.tabs.setTabText(self.tabs.indexOf(self.secondary_view), QCoreApplication.translate("ViewerPanel", u"3D View", None))
        self.tabs.setTabText(self.tabs.indexOf(self.raw_view), QCoreApplication.translate("ViewerPanel", u"Raw data", None))
        self.profile_selector_profile_inline.setText(QCoreApplication.translate("ViewerPanel", u"Profile", None))
        self.profile_direction.setItemText(0, QCoreApplication.translate("ViewerPanel", u"Row", None))
        self.profile_direction.setItemText(1, QCoreApplication.translate("ViewerPanel", u"Column", None))

        self.profile_toggle.setText(QCoreApplication.translate("ViewerPanel", u"Select current", None))
        pass
    # retranslateUi

