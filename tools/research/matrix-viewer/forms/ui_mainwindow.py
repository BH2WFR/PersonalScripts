# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'mainwindow.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QScrollArea, QSizePolicy,
    QSlider, QSpacerItem, QSplitter, QToolButton,
    QVBoxLayout, QWidget)

from ..views.viewer_panel import ViewerPanel
from utils.qt_widgets import (NoWheelComboBox, NoWheelDoubleSpinBox, NoWheelSpinBox)

class Ui_ViewerWindow(object):
    def setupUi(self, ViewerWindow):
        if not ViewerWindow.objectName():
            ViewerWindow.setObjectName(u"ViewerWindow")
        ViewerWindow.resize(1400, 930)
        ViewerWindow.setMinimumSize(QSize(980, 680))
        self.central_widget = QWidget(ViewerWindow)
        self.central_widget.setObjectName(u"central_widget")
        self.window_layout = QVBoxLayout(self.central_widget)
        self.window_layout.setObjectName(u"window_layout")
        self.window_layout.setContentsMargins(6, 2, 6, 6)
        self.file_bar = QWidget(self.central_widget)
        self.file_bar.setObjectName(u"file_bar")
        self.file_actions = QHBoxLayout(self.file_bar)
        self.file_actions.setObjectName(u"file_actions")
        self.open_file_button = QPushButton(self.file_bar)
        self.open_file_button.setObjectName(u"open_file_button")

        self.file_actions.addWidget(self.open_file_button)

        self.path_label = QLineEdit(self.file_bar)
        self.path_label.setObjectName(u"path_label")
        self.path_label.setReadOnly(True)

        self.file_actions.addWidget(self.path_label)

        self.archive_label = QLabel(self.file_bar)
        self.archive_label.setObjectName(u"archive_label")

        self.file_actions.addWidget(self.archive_label)

        self.archive_key = NoWheelComboBox(self.file_bar)
        self.archive_key.setObjectName(u"archive_key")
        self.archive_key.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.archive_key.setMinimumContentsLength(12)

        self.file_actions.addWidget(self.archive_key)

        self.display_label = QLabel(self.file_bar)
        self.display_label.setObjectName(u"display_label")

        self.file_actions.addWidget(self.display_label)

        self.display_channel = NoWheelComboBox(self.file_bar)
        self.display_channel.setObjectName(u"display_channel")
        self.display_channel.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.display_channel.setMinimumContentsLength(18)

        self.file_actions.addWidget(self.display_channel)

        self.fit_views_button = QPushButton(self.file_bar)
        self.fit_views_button.setObjectName(u"fit_views_button")

        self.file_actions.addWidget(self.fit_views_button)

        self.file_actions.setStretch(1, 1)

        self.window_layout.addWidget(self.file_bar)

        self.main_split = QSplitter(self.central_widget)
        self.main_split.setObjectName(u"main_split")
        self.main_split.setOrientation(Qt.Horizontal)
        self.workspace_split = QSplitter(self.main_split)
        self.workspace_split.setObjectName(u"workspace_split")
        self.workspace_split.setOrientation(Qt.Vertical)
        self.workspace_split.setChildrenCollapsible(False)
        self.matrix_box = QGroupBox(self.workspace_split)
        self.matrix_box.setObjectName(u"matrix_box")
        self.workspace_split.addWidget(self.matrix_box)
        self.control_scroll = QScrollArea(self.workspace_split)
        self.control_scroll.setObjectName(u"control_scroll")
        self.control_scroll.setWidgetResizable(True)
        self.control_scroll.setMinimumSize(QSize(360, 0))
        self.control_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.controls = QWidget()
        self.controls.setObjectName(u"controls")
        self.viewer_controls_layout = QVBoxLayout(self.controls)
        self.viewer_controls_layout.setObjectName(u"viewer_controls_layout")
        self.alignment_box = QGroupBox(self.controls)
        self.alignment_box.setObjectName(u"alignment_box")
        self.overlay_alignment_form = QFormLayout(self.alignment_box)
        self.overlay_alignment_form.setObjectName(u"overlay_alignment_form")
        self.overlay_alignment_align_relative_to_label = QLabel(self.alignment_box)
        self.overlay_alignment_align_relative_to_label.setObjectName(u"overlay_alignment_align_relative_to_label")

        self.overlay_alignment_form.setWidget(0, QFormLayout.LabelRole, self.overlay_alignment_align_relative_to_label)

        self.reference = NoWheelComboBox(self.alignment_box)
        self.reference.setObjectName(u"reference")

        self.overlay_alignment_form.setWidget(0, QFormLayout.FieldRole, self.reference)

        self.overlay_alignment_x_alignment_label = QLabel(self.alignment_box)
        self.overlay_alignment_x_alignment_label.setObjectName(u"overlay_alignment_x_alignment_label")

        self.overlay_alignment_form.setWidget(1, QFormLayout.LabelRole, self.overlay_alignment_x_alignment_label)

        self.alignment_x = NoWheelComboBox(self.alignment_box)
        self.alignment_x.setObjectName(u"alignment_x")

        self.overlay_alignment_form.setWidget(1, QFormLayout.FieldRole, self.alignment_x)

        self.overlay_alignment_y_alignment_label = QLabel(self.alignment_box)
        self.overlay_alignment_y_alignment_label.setObjectName(u"overlay_alignment_y_alignment_label")

        self.overlay_alignment_form.setWidget(2, QFormLayout.LabelRole, self.overlay_alignment_y_alignment_label)

        self.alignment_y = NoWheelComboBox(self.alignment_box)
        self.alignment_y.setObjectName(u"alignment_y")

        self.overlay_alignment_form.setWidget(2, QFormLayout.FieldRole, self.alignment_y)

        self.overlay_alignment_z_alignment_3d_label = QLabel(self.alignment_box)
        self.overlay_alignment_z_alignment_3d_label.setObjectName(u"overlay_alignment_z_alignment_3d_label")

        self.overlay_alignment_form.setWidget(3, QFormLayout.LabelRole, self.overlay_alignment_z_alignment_3d_label)

        self.alignment_z = NoWheelComboBox(self.alignment_box)
        self.alignment_z.setObjectName(u"alignment_z")

        self.overlay_alignment_form.setWidget(3, QFormLayout.FieldRole, self.alignment_z)

        self.overlay_alignment_note = QLabel(self.alignment_box)
        self.overlay_alignment_note.setObjectName(u"overlay_alignment_note")
        self.overlay_alignment_note.setWordWrap(True)

        self.overlay_alignment_form.setWidget(4, QFormLayout.SpanningRole, self.overlay_alignment_note)


        self.viewer_controls_layout.addWidget(self.alignment_box)

        self.info = QLabel(self.controls)
        self.info.setObjectName(u"info")
        self.info.setWordWrap(True)

        self.viewer_controls_layout.addWidget(self.info)

        self.viewer_controls_axes_box = QGroupBox(self.controls)
        self.viewer_controls_axes_box.setObjectName(u"viewer_controls_axes_box")
        self.viewer_controls_form = QFormLayout(self.viewer_controls_axes_box)
        self.viewer_controls_form.setObjectName(u"viewer_controls_form")
        self.viewer_controls_view_as_label = QLabel(self.viewer_controls_axes_box)
        self.viewer_controls_view_as_label.setObjectName(u"viewer_controls_view_as_label")

        self.viewer_controls_form.setWidget(0, QFormLayout.LabelRole, self.viewer_controls_view_as_label)

        self.mode = NoWheelComboBox(self.viewer_controls_axes_box)
        self.mode.setObjectName(u"mode")

        self.viewer_controls_form.setWidget(0, QFormLayout.FieldRole, self.mode)

        self.viewer_controls_column_sample_axis_label = QLabel(self.viewer_controls_axes_box)
        self.viewer_controls_column_sample_axis_label.setObjectName(u"viewer_controls_column_sample_axis_label")

        self.viewer_controls_form.setWidget(1, QFormLayout.LabelRole, self.viewer_controls_column_sample_axis_label)

        self.x_axis = NoWheelComboBox(self.viewer_controls_axes_box)
        self.x_axis.setObjectName(u"x_axis")

        self.viewer_controls_form.setWidget(1, QFormLayout.FieldRole, self.x_axis)

        self.viewer_controls_row_axis_label = QLabel(self.viewer_controls_axes_box)
        self.viewer_controls_row_axis_label.setObjectName(u"viewer_controls_row_axis_label")

        self.viewer_controls_form.setWidget(2, QFormLayout.LabelRole, self.viewer_controls_row_axis_label)

        self.y_axis = NoWheelComboBox(self.viewer_controls_axes_box)
        self.y_axis.setObjectName(u"y_axis")

        self.viewer_controls_form.setWidget(2, QFormLayout.FieldRole, self.y_axis)

        self.viewer_controls_channel_axis_2_label = QLabel(self.viewer_controls_axes_box)
        self.viewer_controls_channel_axis_2_label.setObjectName(u"viewer_controls_channel_axis_2_label")

        self.viewer_controls_form.setWidget(3, QFormLayout.LabelRole, self.viewer_controls_channel_axis_2_label)

        self.channel_axis = NoWheelComboBox(self.viewer_controls_axes_box)
        self.channel_axis.setObjectName(u"channel_axis")

        self.viewer_controls_form.setWidget(3, QFormLayout.FieldRole, self.channel_axis)

        self.viewer_controls_channel_index_label = QLabel(self.viewer_controls_axes_box)
        self.viewer_controls_channel_index_label.setObjectName(u"viewer_controls_channel_index_label")

        self.viewer_controls_form.setWidget(4, QFormLayout.LabelRole, self.viewer_controls_channel_index_label)

        self.channel = NoWheelSpinBox(self.viewer_controls_axes_box)
        self.channel.setObjectName(u"channel")

        self.viewer_controls_form.setWidget(4, QFormLayout.FieldRole, self.channel)

        self.alpha_background_label = QLabel(self.viewer_controls_axes_box)
        self.alpha_background_label.setObjectName(u"alpha_background_label")

        self.viewer_controls_form.setWidget(5, QFormLayout.LabelRole, self.alpha_background_label)

        self.alpha_background_controls = QHBoxLayout()
        self.alpha_background_controls.setObjectName(u"alpha_background_controls")
        self.alpha_background_button = QPushButton(self.viewer_controls_axes_box)
        self.alpha_background_button.setObjectName(u"alpha_background_button")

        self.alpha_background_controls.addWidget(self.alpha_background_button)

        self.reset_alpha_background = QToolButton(self.viewer_controls_axes_box)
        self.reset_alpha_background.setObjectName(u"reset_alpha_background")

        self.alpha_background_controls.addWidget(self.reset_alpha_background)


        self.viewer_controls_form.setLayout(5, QFormLayout.FieldRole, self.alpha_background_controls)


        self.viewer_controls_layout.addWidget(self.viewer_controls_axes_box)

        self.slice_box = QGroupBox(self.controls)
        self.slice_box.setObjectName(u"slice_box")
        self.slice_form = QFormLayout(self.slice_box)
        self.slice_form.setObjectName(u"slice_form")

        self.viewer_controls_layout.addWidget(self.slice_box)

        self.model_coloring = QGroupBox(self.controls)
        self.model_coloring.setObjectName(u"model_coloring")
        self.model_coloring_form = QFormLayout(self.model_coloring)
        self.model_coloring_form.setObjectName(u"model_coloring_form")
        self.model_color_mode_label = QLabel(self.model_coloring)
        self.model_color_mode_label.setObjectName(u"model_color_mode_label")

        self.model_coloring_form.setWidget(0, QFormLayout.LabelRole, self.model_color_mode_label)

        self.model_color_mode = NoWheelComboBox(self.model_coloring)
        self.model_color_mode.setObjectName(u"model_color_mode")

        self.model_coloring_form.setWidget(0, QFormLayout.FieldRole, self.model_color_mode)

        self.color_axis_label = QLabel(self.model_coloring)
        self.color_axis_label.setObjectName(u"color_axis_label")

        self.model_coloring_form.setWidget(1, QFormLayout.LabelRole, self.color_axis_label)

        self.color_axis = NoWheelComboBox(self.model_coloring)
        self.color_axis.setObjectName(u"color_axis")

        self.model_coloring_form.setWidget(1, QFormLayout.FieldRole, self.color_axis)

        self.model_light_label = QLabel(self.model_coloring)
        self.model_light_label.setObjectName(u"model_light_label")

        self.model_coloring_form.setWidget(2, QFormLayout.LabelRole, self.model_light_label)

        self.model_light_source = NoWheelComboBox(self.model_coloring)
        self.model_light_source.setObjectName(u"model_light_source")

        self.model_coloring_form.setWidget(2, QFormLayout.FieldRole, self.model_light_source)

        self.model_shininess_label = QLabel(self.model_coloring)
        self.model_shininess_label.setObjectName(u"model_shininess_label")

        self.model_coloring_form.setWidget(3, QFormLayout.LabelRole, self.model_shininess_label)

        self.model_shininess_row = QHBoxLayout()
        self.model_shininess_row.setObjectName(u"model_shininess_row")
        self.model_shininess_slider = QSlider(self.model_coloring)
        self.model_shininess_slider.setObjectName(u"model_shininess_slider")
        self.model_shininess_slider.setOrientation(Qt.Horizontal)

        self.model_shininess_row.addWidget(self.model_shininess_slider)

        self.model_shininess = NoWheelSpinBox(self.model_coloring)
        self.model_shininess.setObjectName(u"model_shininess")

        self.model_shininess_row.addWidget(self.model_shininess)


        self.model_coloring_form.setLayout(3, QFormLayout.FieldRole, self.model_shininess_row)

        self.model_property_buttons = QHBoxLayout()
        self.model_property_buttons.setObjectName(u"model_property_buttons")
        self.model_light_button = QPushButton(self.model_coloring)
        self.model_light_button.setObjectName(u"model_light_button")
        self.model_light_button.setEnabled(False)

        self.model_property_buttons.addWidget(self.model_light_button)

        self.model_properties_button = QPushButton(self.model_coloring)
        self.model_properties_button.setObjectName(u"model_properties_button")
        self.model_properties_button.setEnabled(False)

        self.model_property_buttons.addWidget(self.model_properties_button)


        self.model_coloring_form.setLayout(4, QFormLayout.SpanningRole, self.model_property_buttons)

        self.model_edges_label = QLabel(self.model_coloring)
        self.model_edges_label.setObjectName(u"model_edges_label")

        self.model_coloring_form.setWidget(5, QFormLayout.LabelRole, self.model_edges_label)

        self.model_edges = NoWheelComboBox(self.model_coloring)
        self.model_edges.setObjectName(u"model_edges")

        self.model_coloring_form.setWidget(5, QFormLayout.FieldRole, self.model_edges)

        self.patch_row = QHBoxLayout()
        self.patch_row.setObjectName(u"patch_row")
        self.patch_enabled = QCheckBox(self.model_coloring)
        self.patch_enabled.setObjectName(u"patch_enabled")

        self.patch_row.addWidget(self.patch_enabled)

        self.patch_settings = QPushButton(self.model_coloring)
        self.patch_settings.setObjectName(u"patch_settings")

        self.patch_row.addWidget(self.patch_settings)


        self.model_coloring_form.setLayout(6, QFormLayout.SpanningRole, self.patch_row)


        self.viewer_controls_layout.addWidget(self.model_coloring)

        self.coordinate_box = QGroupBox(self.controls)
        self.coordinate_box.setObjectName(u"coordinate_box")
        self.coordinate_layout = QVBoxLayout(self.coordinate_box)
        self.coordinate_layout.setSpacing(3)
        self.coordinate_layout.setObjectName(u"coordinate_layout")
        self.coordinate_row = QHBoxLayout()
        self.coordinate_row.setSpacing(3)
        self.coordinate_row.setObjectName(u"coordinate_row")
        self.coord_x_label = QLabel(self.coordinate_box)
        self.coord_x_label.setObjectName(u"coord_x_label")

        self.coordinate_row.addWidget(self.coord_x_label)

        self.coord_x = NoWheelComboBox(self.coordinate_box)
        self.coord_x.setObjectName(u"coord_x")

        self.coordinate_row.addWidget(self.coord_x)

        self.coord_y_label = QLabel(self.coordinate_box)
        self.coord_y_label.setObjectName(u"coord_y_label")

        self.coordinate_row.addWidget(self.coord_y_label)

        self.coord_y = NoWheelComboBox(self.coordinate_box)
        self.coord_y.setObjectName(u"coord_y")

        self.coordinate_row.addWidget(self.coord_y)

        self.coord_z_label = QLabel(self.coordinate_box)
        self.coord_z_label.setObjectName(u"coord_z_label")

        self.coordinate_row.addWidget(self.coord_z_label)

        self.coord_z = NoWheelComboBox(self.coordinate_box)
        self.coord_z.setObjectName(u"coord_z")

        self.coordinate_row.addWidget(self.coord_z)

        self.viewer_controls_swap = QToolButton(self.coordinate_box)
        self.viewer_controls_swap.setObjectName(u"viewer_controls_swap")

        self.coordinate_row.addWidget(self.viewer_controls_swap)

        self.coordinate_row.setStretch(1, 1)
        self.coordinate_row.setStretch(3, 1)
        self.coordinate_row.setStretch(5, 1)

        self.coordinate_layout.addLayout(self.coordinate_row)

        self.coordinate_options_row = QHBoxLayout()
        self.coordinate_options_row.setObjectName(u"coordinate_options_row")
        self.coordinate_axis = NoWheelComboBox(self.coordinate_box)
        self.coordinate_axis.setObjectName(u"coordinate_axis")

        self.coordinate_options_row.addWidget(self.coordinate_axis)

        self.point_color_range_label = QLabel(self.coordinate_box)
        self.point_color_range_label.setObjectName(u"point_color_range_label")

        self.coordinate_options_row.addWidget(self.point_color_range_label)

        self.point_color_range = NoWheelComboBox(self.coordinate_box)
        self.point_color_range.setObjectName(u"point_color_range")

        self.coordinate_options_row.addWidget(self.point_color_range)

        self.coordinate_options_row.setStretch(0, 1)
        self.coordinate_options_row.setStretch(2, 1)

        self.coordinate_layout.addLayout(self.coordinate_options_row)


        self.viewer_controls_layout.addWidget(self.coordinate_box)

        self.crop_box = QGroupBox(self.controls)
        self.crop_box.setObjectName(u"crop_box")
        self.index_crop_form = QFormLayout(self.crop_box)
        self.index_crop_form.setObjectName(u"index_crop_form")
        self.crop_x_fields_label = QLabel(self.crop_box)
        self.crop_x_fields_label.setObjectName(u"crop_x_fields_label")

        self.index_crop_form.setWidget(0, QFormLayout.LabelRole, self.crop_x_fields_label)

        self.crop_x_fields = QHBoxLayout()
        self.crop_x_fields.setObjectName(u"crop_x_fields")
        self.crop_x_start = NoWheelSpinBox(self.crop_box)
        self.crop_x_start.setObjectName(u"crop_x_start")

        self.crop_x_fields.addWidget(self.crop_x_start)

        self.crop_x_to = QLabel(self.crop_box)
        self.crop_x_to.setObjectName(u"crop_x_to")

        self.crop_x_fields.addWidget(self.crop_x_to)

        self.crop_x_end = NoWheelSpinBox(self.crop_box)
        self.crop_x_end.setObjectName(u"crop_x_end")

        self.crop_x_fields.addWidget(self.crop_x_end)


        self.index_crop_form.setLayout(0, QFormLayout.FieldRole, self.crop_x_fields)

        self.crop_y_fields_label = QLabel(self.crop_box)
        self.crop_y_fields_label.setObjectName(u"crop_y_fields_label")

        self.index_crop_form.setWidget(1, QFormLayout.LabelRole, self.crop_y_fields_label)

        self.crop_y_fields = QHBoxLayout()
        self.crop_y_fields.setObjectName(u"crop_y_fields")
        self.crop_y_start = NoWheelSpinBox(self.crop_box)
        self.crop_y_start.setObjectName(u"crop_y_start")

        self.crop_y_fields.addWidget(self.crop_y_start)

        self.crop_y_to = QLabel(self.crop_box)
        self.crop_y_to.setObjectName(u"crop_y_to")

        self.crop_y_fields.addWidget(self.crop_y_to)

        self.crop_y_end = NoWheelSpinBox(self.crop_box)
        self.crop_y_end.setObjectName(u"crop_y_end")

        self.crop_y_fields.addWidget(self.crop_y_end)


        self.index_crop_form.setLayout(1, QFormLayout.FieldRole, self.crop_y_fields)

        self.crop_point_x_label = QLabel(self.crop_box)
        self.crop_point_x_label.setObjectName(u"crop_point_x_label")

        self.index_crop_form.setWidget(2, QFormLayout.LabelRole, self.crop_point_x_label)

        self.crop_point_x_fields = QHBoxLayout()
        self.crop_point_x_fields.setObjectName(u"crop_point_x_fields")
        self.crop_point_x_min = QLineEdit(self.crop_box)
        self.crop_point_x_min.setObjectName(u"crop_point_x_min")

        self.crop_point_x_fields.addWidget(self.crop_point_x_min)

        self.crop_point_x_max = QLineEdit(self.crop_box)
        self.crop_point_x_max.setObjectName(u"crop_point_x_max")

        self.crop_point_x_fields.addWidget(self.crop_point_x_max)


        self.index_crop_form.setLayout(2, QFormLayout.FieldRole, self.crop_point_x_fields)

        self.crop_point_y_label = QLabel(self.crop_box)
        self.crop_point_y_label.setObjectName(u"crop_point_y_label")

        self.index_crop_form.setWidget(3, QFormLayout.LabelRole, self.crop_point_y_label)

        self.crop_point_y_fields = QHBoxLayout()
        self.crop_point_y_fields.setObjectName(u"crop_point_y_fields")
        self.crop_point_y_min = QLineEdit(self.crop_box)
        self.crop_point_y_min.setObjectName(u"crop_point_y_min")

        self.crop_point_y_fields.addWidget(self.crop_point_y_min)

        self.crop_point_y_max = QLineEdit(self.crop_box)
        self.crop_point_y_max.setObjectName(u"crop_point_y_max")

        self.crop_point_y_fields.addWidget(self.crop_point_y_max)


        self.index_crop_form.setLayout(3, QFormLayout.FieldRole, self.crop_point_y_fields)

        self.crop_apply = QPushButton(self.crop_box)
        self.crop_apply.setObjectName(u"crop_apply")

        self.index_crop_form.setWidget(4, QFormLayout.LabelRole, self.crop_apply)

        self.crop_reset = QPushButton(self.crop_box)
        self.crop_reset.setObjectName(u"crop_reset")

        self.index_crop_form.setWidget(4, QFormLayout.FieldRole, self.crop_reset)

        self.crop_info = QLabel(self.crop_box)
        self.crop_info.setObjectName(u"crop_info")
        self.crop_info.setWordWrap(True)

        self.index_crop_form.setWidget(5, QFormLayout.SpanningRole, self.crop_info)


        self.viewer_controls_layout.addWidget(self.crop_box)

        self.viewer_controls_filter_box = QGroupBox(self.controls)
        self.viewer_controls_filter_box.setObjectName(u"viewer_controls_filter_box")
        self.viewer_controls_filters = QFormLayout(self.viewer_controls_filter_box)
        self.viewer_controls_filters.setObjectName(u"viewer_controls_filters")
        self.viewer_controls_bounds_row = QHBoxLayout()
        self.viewer_controls_bounds_row.setObjectName(u"viewer_controls_bounds_row")
        self.viewer_controls_minimum_inline = QLabel(self.viewer_controls_filter_box)
        self.viewer_controls_minimum_inline.setObjectName(u"viewer_controls_minimum_inline")

        self.viewer_controls_bounds_row.addWidget(self.viewer_controls_minimum_inline)

        self.filter_low = QLineEdit(self.viewer_controls_filter_box)
        self.filter_low.setObjectName(u"filter_low")

        self.viewer_controls_bounds_row.addWidget(self.filter_low)

        self.viewer_controls_maximum_inline = QLabel(self.viewer_controls_filter_box)
        self.viewer_controls_maximum_inline.setObjectName(u"viewer_controls_maximum_inline")

        self.viewer_controls_bounds_row.addWidget(self.viewer_controls_maximum_inline)

        self.filter_high = QLineEdit(self.viewer_controls_filter_box)
        self.filter_high.setObjectName(u"filter_high")

        self.viewer_controls_bounds_row.addWidget(self.filter_high)

        self.viewer_controls_bounds_row.setStretch(1, 1)
        self.viewer_controls_bounds_row.setStretch(3, 1)

        self.viewer_controls_filters.setLayout(0, QFormLayout.SpanningRole, self.viewer_controls_bounds_row)

        self.viewer_controls_outside_bounds_label = QLabel(self.viewer_controls_filter_box)
        self.viewer_controls_outside_bounds_label.setObjectName(u"viewer_controls_outside_bounds_label")

        self.viewer_controls_filters.setWidget(1, QFormLayout.LabelRole, self.viewer_controls_outside_bounds_label)

        self.filter_mode = NoWheelComboBox(self.viewer_controls_filter_box)
        self.filter_mode.setObjectName(u"filter_mode")

        self.viewer_controls_filters.setWidget(1, QFormLayout.FieldRole, self.filter_mode)

        self.viewer_controls_filter_hint = QLabel(self.viewer_controls_filter_box)
        self.viewer_controls_filter_hint.setObjectName(u"viewer_controls_filter_hint")
        self.viewer_controls_filter_hint.setWordWrap(True)

        self.viewer_controls_filters.setWidget(2, QFormLayout.SpanningRole, self.viewer_controls_filter_hint)

        self.viewer_controls_bounds_buttons = QHBoxLayout()
        self.viewer_controls_bounds_buttons.setObjectName(u"viewer_controls_bounds_buttons")
        self.viewer_controls_apply_filter = QPushButton(self.viewer_controls_filter_box)
        self.viewer_controls_apply_filter.setObjectName(u"viewer_controls_apply_filter")

        self.viewer_controls_bounds_buttons.addWidget(self.viewer_controls_apply_filter)

        self.revert_value_bounds = QPushButton(self.viewer_controls_filter_box)
        self.revert_value_bounds.setObjectName(u"revert_value_bounds")

        self.viewer_controls_bounds_buttons.addWidget(self.revert_value_bounds)


        self.viewer_controls_filters.setLayout(3, QFormLayout.SpanningRole, self.viewer_controls_bounds_buttons)


        self.viewer_controls_layout.addWidget(self.viewer_controls_filter_box)

        self.magnitude_controls = QGroupBox(self.controls)
        self.magnitude_controls.setObjectName(u"magnitude_controls")
        self.viewer_controls_magnitude = QFormLayout(self.magnitude_controls)
        self.viewer_controls_magnitude.setObjectName(u"viewer_controls_magnitude")
        self.viewer_controls_magnitude_floor_label = QLabel(self.magnitude_controls)
        self.viewer_controls_magnitude_floor_label.setObjectName(u"viewer_controls_magnitude_floor_label")

        self.viewer_controls_magnitude.setWidget(0, QFormLayout.LabelRole, self.viewer_controls_magnitude_floor_label)

        self.db_floor = NoWheelDoubleSpinBox(self.magnitude_controls)
        self.db_floor.setObjectName(u"db_floor")

        self.viewer_controls_magnitude.setWidget(0, QFormLayout.FieldRole, self.db_floor)


        self.viewer_controls_layout.addWidget(self.magnitude_controls)

        self.sampling_controls = QGroupBox(self.controls)
        self.sampling_controls.setObjectName(u"sampling_controls")
        self.viewer_controls_sampling = QFormLayout(self.sampling_controls)
        self.viewer_controls_sampling.setObjectName(u"viewer_controls_sampling")
        self.viewer_controls_maximum_grid_edge_label = QLabel(self.sampling_controls)
        self.viewer_controls_maximum_grid_edge_label.setObjectName(u"viewer_controls_maximum_grid_edge_label")

        self.viewer_controls_sampling.setWidget(0, QFormLayout.LabelRole, self.viewer_controls_maximum_grid_edge_label)

        self.grid_sampling_controls = QWidget(self.sampling_controls)
        self.grid_sampling_controls.setObjectName(u"grid_sampling_controls")
        self.viewer_controls_edge_row = QHBoxLayout(self.grid_sampling_controls)
        self.viewer_controls_edge_row.setSpacing(2)
        self.viewer_controls_edge_row.setObjectName(u"viewer_controls_edge_row")
        self.viewer_controls_edge_row.setContentsMargins(0, 0, 0, 0)
        self.max_edge = NoWheelSpinBox(self.grid_sampling_controls)
        self.max_edge.setObjectName(u"max_edge")

        self.viewer_controls_edge_row.addWidget(self.max_edge)

        self.grid_sampling_presets = QToolButton(self.grid_sampling_controls)
        self.grid_sampling_presets.setObjectName(u"grid_sampling_presets")

        self.viewer_controls_edge_row.addWidget(self.grid_sampling_presets)

        self.viewer_controls_edge_row.setStretch(0, 1)

        self.viewer_controls_sampling.setWidget(0, QFormLayout.FieldRole, self.grid_sampling_controls)

        self.viewer_controls_maximum_cloud_points_label = QLabel(self.sampling_controls)
        self.viewer_controls_maximum_cloud_points_label.setObjectName(u"viewer_controls_maximum_cloud_points_label")

        self.viewer_controls_sampling.setWidget(1, QFormLayout.LabelRole, self.viewer_controls_maximum_cloud_points_label)

        self.cloud_sampling_controls = QWidget(self.sampling_controls)
        self.cloud_sampling_controls.setObjectName(u"cloud_sampling_controls")
        self.viewer_controls_cloud_row = QHBoxLayout(self.cloud_sampling_controls)
        self.viewer_controls_cloud_row.setSpacing(2)
        self.viewer_controls_cloud_row.setObjectName(u"viewer_controls_cloud_row")
        self.viewer_controls_cloud_row.setContentsMargins(0, 0, 0, 0)
        self.max_points = NoWheelSpinBox(self.cloud_sampling_controls)
        self.max_points.setObjectName(u"max_points")

        self.viewer_controls_cloud_row.addWidget(self.max_points)

        self.cloud_sampling_presets = QToolButton(self.cloud_sampling_controls)
        self.cloud_sampling_presets.setObjectName(u"cloud_sampling_presets")

        self.viewer_controls_cloud_row.addWidget(self.cloud_sampling_presets)

        self.viewer_controls_cloud_row.setStretch(0, 1)

        self.viewer_controls_sampling.setWidget(1, QFormLayout.FieldRole, self.cloud_sampling_controls)

        self.viewer_controls_hint = QLabel(self.sampling_controls)
        self.viewer_controls_hint.setObjectName(u"viewer_controls_hint")
        self.viewer_controls_hint.setWordWrap(True)

        self.viewer_controls_sampling.setWidget(2, QFormLayout.SpanningRole, self.viewer_controls_hint)


        self.viewer_controls_layout.addWidget(self.sampling_controls)

        self.viewer_controls_layout_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.viewer_controls_layout.addItem(self.viewer_controls_layout_spacer)

        self.control_scroll.setWidget(self.controls)
        self.workspace_split.addWidget(self.control_scroll)
        self.main_split.addWidget(self.workspace_split)
        self.right_panel = ViewerPanel(self.main_split)
        self.right_panel.setObjectName(u"right_panel")
        self.main_split.addWidget(self.right_panel)

        self.window_layout.addWidget(self.main_split)

        self.window_layout.setStretch(1, 1)
        ViewerWindow.setCentralWidget(self.central_widget)
#if QT_CONFIG(shortcut)
        self.overlay_alignment_align_relative_to_label.setBuddy(self.reference)
        self.overlay_alignment_x_alignment_label.setBuddy(self.alignment_x)
        self.overlay_alignment_y_alignment_label.setBuddy(self.alignment_y)
        self.overlay_alignment_z_alignment_3d_label.setBuddy(self.alignment_z)
        self.viewer_controls_view_as_label.setBuddy(self.mode)
        self.viewer_controls_column_sample_axis_label.setBuddy(self.x_axis)
        self.viewer_controls_row_axis_label.setBuddy(self.y_axis)
        self.viewer_controls_channel_axis_2_label.setBuddy(self.channel_axis)
        self.viewer_controls_channel_index_label.setBuddy(self.channel)
        self.alpha_background_label.setBuddy(self.alpha_background_button)
        self.model_color_mode_label.setBuddy(self.model_color_mode)
        self.color_axis_label.setBuddy(self.color_axis)
        self.model_light_label.setBuddy(self.model_light_source)
        self.model_shininess_label.setBuddy(self.model_shininess)
        self.model_edges_label.setBuddy(self.model_edges)
        self.coord_x_label.setBuddy(self.coord_x)
        self.coord_y_label.setBuddy(self.coord_y)
        self.coord_z_label.setBuddy(self.coord_z)
        self.point_color_range_label.setBuddy(self.point_color_range)
        self.viewer_controls_outside_bounds_label.setBuddy(self.filter_mode)
        self.viewer_controls_magnitude_floor_label.setBuddy(self.db_floor)
        self.viewer_controls_maximum_grid_edge_label.setBuddy(self.grid_sampling_controls)
        self.viewer_controls_maximum_cloud_points_label.setBuddy(self.max_points)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(ViewerWindow)

        QMetaObject.connectSlotsByName(ViewerWindow)
    # setupUi

    def retranslateUi(self, ViewerWindow):
        ViewerWindow.setWindowTitle(QCoreApplication.translate("ViewerWindow", u"Matrix Viewer \u2014 NPY / NPZ / MAT / CSV / TXT / Images", None))
        self.open_file_button.setText(QCoreApplication.translate("ViewerWindow", u"Open file\u2026", None))
        self.path_label.setPlaceholderText(QCoreApplication.translate("ViewerWindow", u"Drop an NPY, NPZ, MAT, CSV, TXT or image file here", None))
        self.archive_label.setText(QCoreApplication.translate("ViewerWindow", u"Array", None))
        self.display_label.setText(QCoreApplication.translate("ViewerWindow", u"Display", None))
        self.fit_views_button.setText(QCoreApplication.translate("ViewerWindow", u"Fit views", None))
        self.alignment_box.setTitle(QCoreApplication.translate("ViewerWindow", u"Overlay alignment (active channel)", None))
        self.overlay_alignment_align_relative_to_label.setText(QCoreApplication.translate("ViewerWindow", u"Align relative to", None))
#if QT_CONFIG(tooltip)
        self.reference.setToolTip(QCoreApplication.translate("ViewerWindow", u"Shared reference for checked channels. Clicking matrix/channel rows does not change the reference.", None))
#endif // QT_CONFIG(tooltip)
        self.overlay_alignment_x_alignment_label.setText(QCoreApplication.translate("ViewerWindow", u"X alignment", None))
        self.overlay_alignment_y_alignment_label.setText(QCoreApplication.translate("ViewerWindow", u"Y alignment", None))
        self.overlay_alignment_z_alignment_3d_label.setText(QCoreApplication.translate("ViewerWindow", u"Z alignment (3D)", None))
#if QT_CONFIG(tooltip)
        self.alignment_z.setToolTip(QCoreApplication.translate("ViewerWindow", u"Align visible Z ranges to the reference after height scaling. Affects 3D geometry only; images, profiles and numeric exports keep source values.", None))
#endif // QT_CONFIG(tooltip)
        self.overlay_alignment_note.setText(QCoreApplication.translate("ViewerWindow", u"X/Y alignment is included in visible-matrix exports. Z alignment and height scaling affect only 3D geometry. Data and derivatives retain source values. 2D values control opacity.", None))
        self.info.setText(QCoreApplication.translate("ViewerWindow", u"No data loaded", None))
        self.viewer_controls_axes_box.setTitle(QCoreApplication.translate("ViewerWindow", u"Data interpretation", None))
        self.viewer_controls_view_as_label.setText(QCoreApplication.translate("ViewerWindow", u"View as", None))
        self.viewer_controls_column_sample_axis_label.setText(QCoreApplication.translate("ViewerWindow", u"Column / sample axis", None))
        self.viewer_controls_row_axis_label.setText(QCoreApplication.translate("ViewerWindow", u"Row axis", None))
        self.viewer_controls_channel_axis_2_label.setText(QCoreApplication.translate("ViewerWindow", u"Channel axis", None))
        self.viewer_controls_channel_index_label.setText(QCoreApplication.translate("ViewerWindow", u"Channel index", None))
        self.alpha_background_label.setText(QCoreApplication.translate("ViewerWindow", u"Alpha background", None))
        self.alpha_background_button.setText(QCoreApplication.translate("ViewerWindow", u"#FFFFFF", None))
#if QT_CONFIG(tooltip)
        self.alpha_background_button.setToolTip(QCoreApplication.translate("ViewerWindow", u"Composite over this color before converting to grayscale. This changes the grayscale values used by plots and processing.", None))
#endif // QT_CONFIG(tooltip)
        self.reset_alpha_background.setText(QCoreApplication.translate("ViewerWindow", u"Reset", None))
#if QT_CONFIG(tooltip)
        self.reset_alpha_background.setToolTip(QCoreApplication.translate("ViewerWindow", u"Restore the white background.", None))
#endif // QT_CONFIG(tooltip)
        self.slice_box.setTitle(QCoreApplication.translate("ViewerWindow", u"Other-axis slices", None))
        self.model_coloring.setTitle(QCoreApplication.translate("ViewerWindow", u"3D color and lighting", None))
        self.model_color_mode_label.setText(QCoreApplication.translate("ViewerWindow", u"Color mode", None))
        self.color_axis_label.setText(QCoreApplication.translate("ViewerWindow", u"Color by which coordinate", None))
#if QT_CONFIG(tooltip)
        self.color_axis.setToolTip(QCoreApplication.translate("ViewerWindow", u"Use the selected coordinate for colors. Value bounds still apply to Z. Each axis remembers its own color range.", None))
#endif // QT_CONFIG(tooltip)
        self.model_light_label.setText(QCoreApplication.translate("ViewerWindow", u"Light source", None))
#if QT_CONFIG(tooltip)
        self.model_light_source.setToolTip(QCoreApplication.translate("ViewerWindow", u"Switch the scene light. Open Light properties to adjust intensity and position.", None))
#endif // QT_CONFIG(tooltip)
        self.model_shininess_label.setText(QCoreApplication.translate("ViewerWindow", u"Shininess", None))
#if QT_CONFIG(accessibility)
        self.model_shininess_slider.setAccessibleName(QCoreApplication.translate("ViewerWindow", u"Shininess", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.model_shininess_slider.setToolTip(QCoreApplication.translate("ViewerWindow", u"Higher values concentrate the selected material's highlight into a smaller area.", None))
#endif // QT_CONFIG(tooltip)
        self.model_light_button.setText(QCoreApplication.translate("ViewerWindow", u"Light properties\u2026", None))
#if QT_CONFIG(tooltip)
        self.model_light_button.setToolTip(QCoreApplication.translate("ViewerWindow", u"Adjust the light source, intensity and position for the scene.", None))
#endif // QT_CONFIG(tooltip)
        self.model_properties_button.setText(QCoreApplication.translate("ViewerWindow", u"Material properties\u2026", None))
#if QT_CONFIG(tooltip)
        self.model_properties_button.setToolTip(QCoreApplication.translate("ViewerWindow", u"Adjust the selected channel's color and reflection for this session.", None))
#endif // QT_CONFIG(tooltip)
        self.model_edges_label.setText(QCoreApplication.translate("ViewerWindow", u"Face edges", None))
#if QT_CONFIG(tooltip)
        self.model_edges.setToolTip(QCoreApplication.translate("ViewerWindow", u"Outline polygons in black or the inverse of the local color in any coloring mode.", None))
#endif // QT_CONFIG(tooltip)
        self.patch_enabled.setText(QCoreApplication.translate("ViewerWindow", u"Surface patches", None))
#if QT_CONFIG(tooltip)
        self.patch_enabled.setToolTip(QCoreApplication.translate("ViewerWindow", u"Experimental preview for single-sided scans. Use all valid points up to the limit, regardless of point budget. Unconnected points remain visible. Data exports stay unchanged.", None))
#endif // QT_CONFIG(tooltip)
        self.patch_settings.setText(QCoreApplication.translate("ViewerWindow", u"Patch settings\u2026", None))
#if QT_CONFIG(tooltip)
        self.patch_settings.setToolTip(QCoreApplication.translate("ViewerWindow", u"Adjust neighborhood, projection and gap limits for this window.", None))
#endif // QT_CONFIG(tooltip)
        self.coordinate_box.setTitle(QCoreApplication.translate("ViewerWindow", u"Coordinate layout", None))
        self.coord_x_label.setText(QCoreApplication.translate("ViewerWindow", u"X", None))
        self.coord_y_label.setText(QCoreApplication.translate("ViewerWindow", u"Y", None))
        self.coord_z_label.setText(QCoreApplication.translate("ViewerWindow", u"Z", None))
        self.viewer_controls_swap.setText(QCoreApplication.translate("ViewerWindow", u"X \u2194 Y", None))
#if QT_CONFIG(accessibility)
        self.viewer_controls_swap.setAccessibleName(QCoreApplication.translate("ViewerWindow", u"Swap X / Y", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.viewer_controls_swap.setToolTip(QCoreApplication.translate("ViewerWindow", u"Swap X and Y coordinates", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(accessibility)
        self.coordinate_axis.setAccessibleName(QCoreApplication.translate("ViewerWindow", u"Coordinates stored in", None))
#endif // QT_CONFIG(accessibility)
#if QT_CONFIG(tooltip)
        self.coordinate_axis.setToolTip(QCoreApplication.translate("ViewerWindow", u"Columns store one point per row. Rows store one point per column.", None))
#endif // QT_CONFIG(tooltip)
        self.point_color_range_label.setText(QCoreApplication.translate("ViewerWindow", u"RGB", None))
        self.crop_box.setTitle(QCoreApplication.translate("ViewerWindow", u"Crop by source index (inclusive)", None))
        self.crop_x_fields_label.setText(QCoreApplication.translate("ViewerWindow", u"X range", None))
        self.crop_x_to.setText(QCoreApplication.translate("ViewerWindow", u"to", None))
        self.crop_y_fields_label.setText(QCoreApplication.translate("ViewerWindow", u"Y range", None))
        self.crop_y_to.setText(QCoreApplication.translate("ViewerWindow", u"to", None))
        self.crop_point_x_label.setText(QCoreApplication.translate("ViewerWindow", u"X coordinate", None))
        self.crop_point_x_min.setPlaceholderText(QCoreApplication.translate("ViewerWindow", u"Minimum", None))
        self.crop_point_x_max.setPlaceholderText(QCoreApplication.translate("ViewerWindow", u"Maximum", None))
        self.crop_point_y_label.setText(QCoreApplication.translate("ViewerWindow", u"Y coordinate", None))
        self.crop_point_y_min.setPlaceholderText(QCoreApplication.translate("ViewerWindow", u"Minimum", None))
        self.crop_point_y_max.setPlaceholderText(QCoreApplication.translate("ViewerWindow", u"Maximum", None))
        self.crop_apply.setText(QCoreApplication.translate("ViewerWindow", u"Apply crop", None))
        self.crop_reset.setText(QCoreApplication.translate("ViewerWindow", u"Restore full range", None))
        self.crop_info.setText(QCoreApplication.translate("ViewerWindow", u"X: columns / samples; Y: rows. Source indices are retained.", None))
        self.viewer_controls_filter_box.setTitle(QCoreApplication.translate("ViewerWindow", u"Crop by value bounds", None))
#if QT_CONFIG(tooltip)
        self.viewer_controls_filter_box.setToolTip(QCoreApplication.translate("ViewerWindow", u"Minimum and maximum are inclusive. Empty fields leave the corresponding bound open.", None))
#endif // QT_CONFIG(tooltip)
        self.viewer_controls_minimum_inline.setText(QCoreApplication.translate("ViewerWindow", u"Minimum", None))
        self.filter_low.setPlaceholderText(QCoreApplication.translate("ViewerWindow", u"No lower bound", None))
        self.viewer_controls_maximum_inline.setText(QCoreApplication.translate("ViewerWindow", u"Maximum", None))
        self.filter_high.setPlaceholderText(QCoreApplication.translate("ViewerWindow", u"No upper bound", None))
        self.viewer_controls_outside_bounds_label.setText(QCoreApplication.translate("ViewerWindow", u"Outside bounds", None))
        self.viewer_controls_filter_hint.setText(QCoreApplication.translate("ViewerWindow", u"Clamp retains boundary values. Highlighting is optional; nonfinite and clipped samples stay excluded from derivatives.", None))
        self.viewer_controls_apply_filter.setText(QCoreApplication.translate("ViewerWindow", u"Apply", None))
        self.revert_value_bounds.setText(QCoreApplication.translate("ViewerWindow", u"Revert", None))
#if QT_CONFIG(tooltip)
        self.revert_value_bounds.setToolTip(QCoreApplication.translate("ViewerWindow", u"Clear minimum and maximum and restore values within the current X/Y crop.", None))
#endif // QT_CONFIG(tooltip)
        self.magnitude_controls.setTitle(QCoreApplication.translate("ViewerWindow", u"Magnitude (dB)", None))
        self.viewer_controls_magnitude_floor_label.setText(QCoreApplication.translate("ViewerWindow", u"Magnitude floor", None))
#if QT_CONFIG(tooltip)
        self.db_floor.setToolTip(QCoreApplication.translate("ViewerWindow", u"Magnitude relative to the selected region's peak (0 dB). Source complex values are unchanged.", None))
#endif // QT_CONFIG(tooltip)
        self.sampling_controls.setTitle(QCoreApplication.translate("ViewerWindow", u"Display sampling", None))
        self.viewer_controls_maximum_grid_edge_label.setText(QCoreApplication.translate("ViewerWindow", u"Maximum grid edge", None))
#if QT_CONFIG(tooltip)
        self.max_edge.setToolTip(QCoreApplication.translate("ViewerWindow", u"Auto adjusts the grid to the visible region. Enter a fixed edge length or use 0 for all samples.\n"
"Image pixels, slices and numerical exports retain full resolution.", None))
#endif // QT_CONFIG(tooltip)
        self.grid_sampling_presets.setText(QCoreApplication.translate("ViewerWindow", u"Presets", None))
        self.viewer_controls_maximum_cloud_points_label.setText(QCoreApplication.translate("ViewerWindow", u"Maximum cloud points", None))
#if QT_CONFIG(tooltip)
        self.max_points.setToolTip(QCoreApplication.translate("ViewerWindow", u"Auto samples the visible cloud as you zoom. Enter a point limit or use 0 for all points.", None))
#endif // QT_CONFIG(tooltip)
        self.cloud_sampling_presets.setText(QCoreApplication.translate("ViewerWindow", u"Presets", None))
        self.viewer_controls_hint.setText(QCoreApplication.translate("ViewerWindow", u"Auto refines 2D points and 3D grids as you zoom. Use 0 for all samples.", None))
    # retranslateUi

