# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'surface_settings.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QSlider, QToolButton, QWidget)

from utils.qt_widgets import (NoWheelComboBox, NoWheelDoubleSpinBox)

class Ui_SurfaceSettings(object):
    def setupUi(self, SurfaceSettings):
        if not SurfaceSettings.objectName():
            SurfaceSettings.setObjectName(u"SurfaceSettings")
        self.surface = QFormLayout(SurfaceSettings)
        self.surface.setObjectName(u"surface")
        self.style_label = QLabel(SurfaceSettings)
        self.style_label.setObjectName(u"style_label")

        self.surface.setWidget(0, QFormLayout.LabelRole, self.style_label)

        self.surface_style = NoWheelComboBox(SurfaceSettings)
        self.surface_style.setObjectName(u"surface_style")

        self.surface.setWidget(0, QFormLayout.FieldRole, self.surface_style)

        self.point_size_2_label = QLabel(SurfaceSettings)
        self.point_size_2_label.setObjectName(u"point_size_2_label")

        self.surface.setWidget(1, QFormLayout.LabelRole, self.point_size_2_label)

        self.point_size = NoWheelDoubleSpinBox(SurfaceSettings)
        self.point_size.setObjectName(u"point_size")

        self.surface.setWidget(1, QFormLayout.FieldRole, self.point_size)

        self.auto_height = QCheckBox(SurfaceSettings)
        self.auto_height.setObjectName(u"auto_height")

        self.surface.setWidget(2, QFormLayout.SpanningRole, self.auto_height)

        self.matrix_height_multiplier_label = QLabel(SurfaceSettings)
        self.matrix_height_multiplier_label.setObjectName(u"matrix_height_multiplier_label")

        self.surface.setWidget(3, QFormLayout.LabelRole, self.matrix_height_multiplier_label)

        self.height_scale = NoWheelDoubleSpinBox(SurfaceSettings)
        self.height_scale.setObjectName(u"height_scale")

        self.surface.setWidget(3, QFormLayout.FieldRole, self.height_scale)

        self.height_slider = QSlider(SurfaceSettings)
        self.height_slider.setObjectName(u"height_slider")
        self.height_slider.setOrientation(Qt.Horizontal)

        self.surface.setWidget(4, QFormLayout.SpanningRole, self.height_slider)

        self.parallel = QCheckBox(SurfaceSettings)
        self.parallel.setObjectName(u"parallel")

        self.surface.setWidget(5, QFormLayout.SpanningRole, self.parallel)

        self.glossy_material = QCheckBox(SurfaceSettings)
        self.glossy_material.setObjectName(u"glossy_material")

        self.surface.setWidget(6, QFormLayout.LabelRole, self.glossy_material)

        self.material_controls = QHBoxLayout()
        self.material_controls.setObjectName(u"material_controls")
        self.material_color_button = QPushButton(SurfaceSettings)
        self.material_color_button.setObjectName(u"material_color_button")
        self.material_color_button.setEnabled(False)

        self.material_controls.addWidget(self.material_color_button)

        self.clear_material = QToolButton(SurfaceSettings)
        self.clear_material.setObjectName(u"clear_material")

        self.material_controls.addWidget(self.clear_material)


        self.surface.setLayout(6, QFormLayout.FieldRole, self.material_controls)

        self.glossy_color_map = QCheckBox(SurfaceSettings)
        self.glossy_color_map.setObjectName(u"glossy_color_map")

        self.surface.setWidget(7, QFormLayout.LabelRole, self.glossy_color_map)

        self.material_properties_button = QPushButton(SurfaceSettings)
        self.material_properties_button.setObjectName(u"material_properties_button")
        self.material_properties_button.setEnabled(False)

        self.surface.setWidget(7, QFormLayout.FieldRole, self.material_properties_button)

        self.light_source_label = QLabel(SurfaceSettings)
        self.light_source_label.setObjectName(u"light_source_label")

        self.surface.setWidget(8, QFormLayout.LabelRole, self.light_source_label)

        self.light_source = NoWheelComboBox(SurfaceSettings)
        self.light_source.setObjectName(u"light_source")

        self.surface.setWidget(8, QFormLayout.FieldRole, self.light_source)

        self.original_colors = QCheckBox(SurfaceSettings)
        self.original_colors.setObjectName(u"original_colors")

        self.surface.setWidget(9, QFormLayout.SpanningRole, self.original_colors)

        self.face_edges_label = QLabel(SurfaceSettings)
        self.face_edges_label.setObjectName(u"face_edges_label")

        self.surface.setWidget(10, QFormLayout.LabelRole, self.face_edges_label)

        self.face_edges = NoWheelComboBox(SurfaceSettings)
        self.face_edges.setObjectName(u"face_edges")

        self.surface.setWidget(10, QFormLayout.FieldRole, self.face_edges)

        self.mesh_lines = QCheckBox(SurfaceSettings)
        self.mesh_lines.setObjectName(u"mesh_lines")

        self.surface.setWidget(11, QFormLayout.SpanningRole, self.mesh_lines)

#if QT_CONFIG(shortcut)
        self.style_label.setBuddy(self.surface_style)
        self.point_size_2_label.setBuddy(self.point_size)
        self.matrix_height_multiplier_label.setBuddy(self.height_scale)
        self.light_source_label.setBuddy(self.light_source)
        self.face_edges_label.setBuddy(self.face_edges)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(SurfaceSettings)

        QMetaObject.connectSlotsByName(SurfaceSettings)
    # setupUi

    def retranslateUi(self, SurfaceSettings):
        SurfaceSettings.setTitle(QCoreApplication.translate("SurfaceSettings", u"3D rendering", None))
        self.style_label.setText(QCoreApplication.translate("SurfaceSettings", u"Style", None))
        self.point_size_2_label.setText(QCoreApplication.translate("SurfaceSettings", u"Point size", None))
        self.auto_height.setText(QCoreApplication.translate("SurfaceSettings", u"Auto matrix height (continuous)", None))
#if QT_CONFIG(tooltip)
        self.auto_height.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Recalculate this matrix's height after data changes. Scaling > Apply auto scaling fits all visible matrices once instead.", None))
#endif // QT_CONFIG(tooltip)
        self.matrix_height_multiplier_label.setText(QCoreApplication.translate("SurfaceSettings", u"Matrix height multiplier", None))
#if QT_CONFIG(tooltip)
        self.height_scale.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Per-matrix height, applied before the shared X/Y/Z scene multipliers in Scaling.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.height_slider.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Logarithmic height multiplier, synchronized with the numeric value.", None))
#endif // QT_CONFIG(tooltip)
        self.parallel.setText(QCoreApplication.translate("SurfaceSettings", u"Orthographic projection", None))
        self.glossy_material.setText(QCoreApplication.translate("SurfaceSettings", u"Glossy material", None))
#if QT_CONFIG(tooltip)
        self.glossy_material.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Light the original colors or a uniform material with the selected light source.", None))
#endif // QT_CONFIG(tooltip)
        self.material_color_button.setText(QCoreApplication.translate("SurfaceSettings", u"Material color: Auto\u2026", None))
#if QT_CONFIG(tooltip)
        self.material_color_button.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Choose a uniform material color for this channel. Auto uses original point, edge and face colors, with the default material for uncolored geometry.", None))
#endif // QT_CONFIG(tooltip)
        self.clear_material.setText(QCoreApplication.translate("SurfaceSettings", u"\u00d7", None))
#if QT_CONFIG(accessibility)
        self.clear_material.setAccessibleName(QCoreApplication.translate("SurfaceSettings", u"Clear material color", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.clear_material.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Restore original colors or the default material.", None))
#endif // QT_CONFIG(tooltip)
        self.glossy_color_map.setText(QCoreApplication.translate("SurfaceSettings", u"Glossy color map", None))
#if QT_CONFIG(tooltip)
        self.glossy_color_map.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Light the selected coordinate or matrix value color map using the glossy material settings. The color bar shows the colors before lighting.", None))
#endif // QT_CONFIG(tooltip)
        self.material_properties_button.setText(QCoreApplication.translate("SurfaceSettings", u"Material properties\u2026", None))
        self.light_source_label.setText(QCoreApplication.translate("SurfaceSettings", u"Light source", None))
#if QT_CONFIG(tooltip)
        self.light_source.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Camera point light follows the view from above the camera. Parallel headlight sends parallel rays along the viewing direction, even in perspective. For a movable point light, drag the red sphere, scroll over it or Shift+scroll to change depth, and Shift+drag to orbit.", None))
#endif // QT_CONFIG(tooltip)
        self.original_colors.setText(QCoreApplication.translate("SurfaceSettings", u"Original colors (unlit)", None))
#if QT_CONFIG(tooltip)
        self.original_colors.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Show the embedded point, edge and face colors without lighting or a material override.", None))
#endif // QT_CONFIG(tooltip)
        self.face_edges_label.setText(QCoreApplication.translate("SurfaceSettings", u"Face edges", None))
        self.mesh_lines.setText(QCoreApplication.translate("SurfaceSettings", u"Show imported lines", None))
#if QT_CONFIG(tooltip)
        self.mesh_lines.setToolTip(QCoreApplication.translate("SurfaceSettings", u"Show line segments from the file independently of polygon outlines.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

