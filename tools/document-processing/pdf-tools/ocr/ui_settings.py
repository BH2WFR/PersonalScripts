# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'settings.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QFormLayout, QFrame,
    QGridLayout, QGroupBox, QHeaderView, QLabel,
    QListWidget, QListWidgetItem, QPushButton, QScrollArea,
    QSizePolicy, QSpacerItem, QTabWidget, QToolButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from utils.qt_widgets import (NoWheelComboBox, NoWheelDoubleSpinBox, NoWheelSpinBox)

class Ui_SettingsPanel(object):
    def setupUi(self, SettingsPanel):
        if not SettingsPanel.objectName():
            SettingsPanel.setObjectName(u"SettingsPanel")
        self.ocr_scroll = QScrollArea()
        self.ocr_scroll.setObjectName(u"ocr_scroll")
        self.ocr_scroll.setWidgetResizable(True)
        self.ocr_scroll.setFrameShape(QFrame.NoFrame)
        self.ocr_page = QWidget()
        self.ocr_page.setObjectName(u"ocr_page")
        self.ocr_layout = QVBoxLayout(self.ocr_page)
        self.ocr_layout.setObjectName(u"ocr_layout")
        self.ocr_form = QFormLayout()
        self.ocr_form.setObjectName(u"ocr_form")
        self.ocr_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.ocr_form.setFormAlignment(Qt.AlignTop)
        self.ocr_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.ignore_heading = QLabel(self.ocr_page)
        self.ignore_heading.setObjectName(u"ignore_heading")

        self.ocr_form.setWidget(0, QFormLayout.SpanningRole, self.ignore_heading)

        self.ignored_list = QTreeWidget(self.ocr_page)
        self.ignored_list.setObjectName(u"ignored_list")
        self.ignored_list.setMinimumSize(QSize(0, 90))
        self.ignored_list.setMaximumSize(QSize(16777215, 150))
        self.ignored_list.setRootIsDecorated(False)
        self.ignored_list.setAlternatingRowColors(True)

        self.ocr_form.setWidget(1, QFormLayout.SpanningRole, self.ignored_list)

        self.page_actions = QGridLayout()
        self.page_actions.setObjectName(u"page_actions")
        self.add_pages = QPushButton(self.ocr_page)
        self.add_pages.setObjectName(u"add_pages")

        self.page_actions.addWidget(self.add_pages, 0, 0, 1, 1)

        self.add_current = QPushButton(self.ocr_page)
        self.add_current.setObjectName(u"add_current")

        self.page_actions.addWidget(self.add_current, 0, 1, 1, 1)

        self.remove_pages = QPushButton(self.ocr_page)
        self.remove_pages.setObjectName(u"remove_pages")

        self.page_actions.addWidget(self.remove_pages, 1, 0, 1, 1)

        self.clear_pages = QPushButton(self.ocr_page)
        self.clear_pages.setObjectName(u"clear_pages")

        self.page_actions.addWidget(self.clear_pages, 1, 1, 1, 1)


        self.ocr_form.setLayout(2, QFormLayout.SpanningRole, self.page_actions)

        self.separator = QFrame(self.ocr_page)
        self.separator.setObjectName(u"separator")
        self.separator.setFrameShape(QFrame.HLine)
        self.separator.setFrameShadow(QFrame.Sunken)

        self.ocr_form.setWidget(3, QFormLayout.SpanningRole, self.separator)

        self.language_list_label = QLabel(self.ocr_page)
        self.language_list_label.setObjectName(u"language_list_label")

        self.ocr_form.setWidget(4, QFormLayout.LabelRole, self.language_list_label)

        self.language_list = QListWidget(self.ocr_page)
        self.language_list.setObjectName(u"language_list")

        self.ocr_form.setWidget(4, QFormLayout.FieldRole, self.language_list)

        self.manage_models = QPushButton(self.ocr_page)
        self.manage_models.setObjectName(u"manage_models")

        self.ocr_form.setWidget(5, QFormLayout.SpanningRole, self.manage_models)

        self.recognition_group = QGroupBox(self.ocr_page)
        self.recognition_group.setObjectName(u"recognition_group")
        self.recognition_form = QFormLayout(self.recognition_group)
        self.recognition_form.setObjectName(u"recognition_form")
        self.recognition_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.dpi_label = QLabel(self.recognition_group)
        self.dpi_label.setObjectName(u"dpi_label")

        self.recognition_form.setWidget(0, QFormLayout.LabelRole, self.dpi_label)

        self.dpi = NoWheelSpinBox(self.recognition_group)
        self.dpi.setObjectName(u"dpi")

        self.recognition_form.setWidget(0, QFormLayout.FieldRole, self.dpi)

        self.side_label = QLabel(self.recognition_group)
        self.side_label.setObjectName(u"side_label")

        self.recognition_form.setWidget(1, QFormLayout.LabelRole, self.side_label)

        self.side = NoWheelSpinBox(self.recognition_group)
        self.side.setObjectName(u"side")

        self.recognition_form.setWidget(1, QFormLayout.FieldRole, self.side)

        self.threads_label = QLabel(self.recognition_group)
        self.threads_label.setObjectName(u"threads_label")

        self.recognition_form.setWidget(2, QFormLayout.LabelRole, self.threads_label)

        self.threads = NoWheelSpinBox(self.recognition_group)
        self.threads.setObjectName(u"threads")

        self.recognition_form.setWidget(2, QFormLayout.FieldRole, self.threads)

        self.threshold_label = QLabel(self.recognition_group)
        self.threshold_label.setObjectName(u"threshold_label")

        self.recognition_form.setWidget(3, QFormLayout.LabelRole, self.threshold_label)

        self.threshold = NoWheelDoubleSpinBox(self.recognition_group)
        self.threshold.setObjectName(u"threshold")

        self.recognition_form.setWidget(3, QFormLayout.FieldRole, self.threshold)

        self.box_threshold_label = QLabel(self.recognition_group)
        self.box_threshold_label.setObjectName(u"box_threshold_label")

        self.recognition_form.setWidget(4, QFormLayout.LabelRole, self.box_threshold_label)

        self.box_threshold = NoWheelDoubleSpinBox(self.recognition_group)
        self.box_threshold.setObjectName(u"box_threshold")

        self.recognition_form.setWidget(4, QFormLayout.FieldRole, self.box_threshold)

        self.unclip_label = QLabel(self.recognition_group)
        self.unclip_label.setObjectName(u"unclip_label")

        self.recognition_form.setWidget(5, QFormLayout.LabelRole, self.unclip_label)

        self.unclip = NoWheelDoubleSpinBox(self.recognition_group)
        self.unclip.setObjectName(u"unclip")

        self.recognition_form.setWidget(5, QFormLayout.FieldRole, self.unclip)

        self.score_label = QLabel(self.recognition_group)
        self.score_label.setObjectName(u"score_label")

        self.recognition_form.setWidget(6, QFormLayout.LabelRole, self.score_label)

        self.score = NoWheelDoubleSpinBox(self.recognition_group)
        self.score.setObjectName(u"score")

        self.recognition_form.setWidget(6, QFormLayout.FieldRole, self.score)

        self.angle_label = QLabel(self.recognition_group)
        self.angle_label.setObjectName(u"angle_label")

        self.recognition_form.setWidget(7, QFormLayout.LabelRole, self.angle_label)

        self.angle = NoWheelComboBox(self.recognition_group)
        self.angle.setObjectName(u"angle")

        self.recognition_form.setWidget(7, QFormLayout.FieldRole, self.angle)


        self.ocr_form.setWidget(6, QFormLayout.SpanningRole, self.recognition_group)

        self.ocr_note = QLabel(self.ocr_page)
        self.ocr_note.setObjectName(u"ocr_note")
        self.ocr_note.setWordWrap(True)

        self.ocr_form.setWidget(7, QFormLayout.SpanningRole, self.ocr_note)


        self.ocr_layout.addLayout(self.ocr_form)

        self.ocr_stretch = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.ocr_layout.addItem(self.ocr_stretch)

        self.ocr_layout.setStretch(1, 1)
        self.ocr_scroll.setWidget(self.ocr_page)
        SettingsPanel.addTab(self.ocr_scroll, "")
        self.layout_scroll = QScrollArea()
        self.layout_scroll.setObjectName(u"layout_scroll")
        self.layout_scroll.setWidgetResizable(True)
        self.layout_scroll.setFrameShape(QFrame.NoFrame)
        self.layout_page = QWidget()
        self.layout_page.setObjectName(u"layout_page")
        self.layout_layout = QVBoxLayout(self.layout_page)
        self.layout_layout.setObjectName(u"layout_layout")
        self.tiling_group = QGroupBox(self.layout_page)
        self.tiling_group.setObjectName(u"tiling_group")
        self.tiling_group.setCheckable(True)
        self.tiling_form = QFormLayout(self.tiling_group)
        self.tiling_form.setObjectName(u"tiling_form")
        self.tiling_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.tile_size_label = QLabel(self.tiling_group)
        self.tile_size_label.setObjectName(u"tile_size_label")

        self.tiling_form.setWidget(0, QFormLayout.LabelRole, self.tile_size_label)

        self.tile_size = NoWheelSpinBox(self.tiling_group)
        self.tile_size.setObjectName(u"tile_size")

        self.tiling_form.setWidget(0, QFormLayout.FieldRole, self.tile_size)

        self.tile_overlap_label = QLabel(self.tiling_group)
        self.tile_overlap_label.setObjectName(u"tile_overlap_label")

        self.tiling_form.setWidget(1, QFormLayout.LabelRole, self.tile_overlap_label)

        self.tile_overlap = NoWheelSpinBox(self.tiling_group)
        self.tile_overlap.setObjectName(u"tile_overlap")

        self.tiling_form.setWidget(1, QFormLayout.FieldRole, self.tile_overlap)

        self.tile_note = QLabel(self.tiling_group)
        self.tile_note.setObjectName(u"tile_note")
        self.tile_note.setWordWrap(True)

        self.tiling_form.setWidget(2, QFormLayout.SpanningRole, self.tile_note)


        self.layout_layout.addWidget(self.tiling_group)

        self.anchors_group = QGroupBox(self.layout_page)
        self.anchors_group.setObjectName(u"anchors_group")
        self.anchors_form = QFormLayout(self.anchors_group)
        self.anchors_form.setObjectName(u"anchors_form")
        self.anchors_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.english_label = QLabel(self.anchors_group)
        self.english_label.setObjectName(u"english_label")

        self.anchors_form.setWidget(0, QFormLayout.LabelRole, self.english_label)

        self.english = NoWheelComboBox(self.anchors_group)
        self.english.setObjectName(u"english")

        self.anchors_form.setWidget(0, QFormLayout.FieldRole, self.english)

        self.margin_x_label = QLabel(self.anchors_group)
        self.margin_x_label.setObjectName(u"margin_x_label")

        self.anchors_form.setWidget(1, QFormLayout.LabelRole, self.margin_x_label)

        self.margin_x = NoWheelDoubleSpinBox(self.anchors_group)
        self.margin_x.setObjectName(u"margin_x")

        self.anchors_form.setWidget(1, QFormLayout.FieldRole, self.margin_x)

        self.margin_y_label = QLabel(self.anchors_group)
        self.margin_y_label.setObjectName(u"margin_y_label")

        self.anchors_form.setWidget(2, QFormLayout.LabelRole, self.margin_y_label)

        self.margin_y = NoWheelDoubleSpinBox(self.anchors_group)
        self.margin_y.setObjectName(u"margin_y")

        self.anchors_form.setWidget(2, QFormLayout.FieldRole, self.margin_y)

        self.grouping_label = QLabel(self.anchors_group)
        self.grouping_label.setObjectName(u"grouping_label")

        self.anchors_form.setWidget(3, QFormLayout.LabelRole, self.grouping_label)

        self.text_grouping = NoWheelComboBox(self.anchors_group)
        self.text_grouping.setObjectName(u"text_grouping")

        self.anchors_form.setWidget(3, QFormLayout.FieldRole, self.text_grouping)

        self.spacing_label = QLabel(self.anchors_group)
        self.spacing_label.setObjectName(u"spacing_label")

        self.anchors_form.setWidget(4, QFormLayout.LabelRole, self.spacing_label)

        self.text_spacing = NoWheelComboBox(self.anchors_group)
        self.text_spacing.setObjectName(u"text_spacing")

        self.anchors_form.setWidget(4, QFormLayout.FieldRole, self.text_spacing)

        self.height_tolerance_label = QLabel(self.anchors_group)
        self.height_tolerance_label.setObjectName(u"height_tolerance_label")

        self.anchors_form.setWidget(5, QFormLayout.LabelRole, self.height_tolerance_label)

        self.height_tolerance = NoWheelSpinBox(self.anchors_group)
        self.height_tolerance.setObjectName(u"height_tolerance")

        self.anchors_form.setWidget(5, QFormLayout.FieldRole, self.height_tolerance)

        self.grouping_toggle = QToolButton(self.anchors_group)
        self.grouping_toggle.setObjectName(u"grouping_toggle")
        self.grouping_toggle.setCheckable(True)
        self.grouping_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.grouping_toggle.setAutoRaise(True)
        self.grouping_toggle.setArrowType(Qt.RightArrow)

        self.anchors_form.setWidget(6, QFormLayout.SpanningRole, self.grouping_toggle)

        self.grouping_options = QWidget(self.anchors_group)
        self.grouping_options.setObjectName(u"grouping_options")
        self.grouping_options_form = QFormLayout(self.grouping_options)
        self.grouping_options_form.setObjectName(u"grouping_options_form")
        self.grouping_options_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.grouping_options_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.grouping_options_form.setContentsMargins(0, 0, 0, 0)
        self.grouping_note = QLabel(self.grouping_options)
        self.grouping_note.setObjectName(u"grouping_note")
        self.grouping_note.setWordWrap(True)

        self.grouping_options_form.setWidget(0, QFormLayout.SpanningRole, self.grouping_note)

        self.max_line_spacing_label = QLabel(self.grouping_options)
        self.max_line_spacing_label.setObjectName(u"max_line_spacing_label")

        self.grouping_options_form.setWidget(1, QFormLayout.LabelRole, self.max_line_spacing_label)

        self.max_line_spacing = NoWheelDoubleSpinBox(self.grouping_options)
        self.max_line_spacing.setObjectName(u"max_line_spacing")

        self.grouping_options_form.setWidget(1, QFormLayout.FieldRole, self.max_line_spacing)

        self.max_indent_label = QLabel(self.grouping_options)
        self.max_indent_label.setObjectName(u"max_indent_label")

        self.grouping_options_form.setWidget(2, QFormLayout.LabelRole, self.max_indent_label)

        self.max_indent = NoWheelDoubleSpinBox(self.grouping_options)
        self.max_indent.setObjectName(u"max_indent")

        self.grouping_options_form.setWidget(2, QFormLayout.FieldRole, self.max_indent)

        self.max_direction_difference_label = QLabel(self.grouping_options)
        self.max_direction_difference_label.setObjectName(u"max_direction_difference_label")

        self.grouping_options_form.setWidget(3, QFormLayout.LabelRole, self.max_direction_difference_label)

        self.max_direction_difference = NoWheelDoubleSpinBox(self.grouping_options)
        self.max_direction_difference.setObjectName(u"max_direction_difference")

        self.grouping_options_form.setWidget(3, QFormLayout.FieldRole, self.max_direction_difference)

        self.detect_tables = QCheckBox(self.grouping_options)
        self.detect_tables.setObjectName(u"detect_tables")

        self.grouping_options_form.setWidget(4, QFormLayout.SpanningRole, self.detect_tables)

        self.min_column_gap_label = QLabel(self.grouping_options)
        self.min_column_gap_label.setObjectName(u"min_column_gap_label")

        self.grouping_options_form.setWidget(5, QFormLayout.LabelRole, self.min_column_gap_label)

        self.min_column_gap = NoWheelDoubleSpinBox(self.grouping_options)
        self.min_column_gap.setObjectName(u"min_column_gap")

        self.grouping_options_form.setWidget(5, QFormLayout.FieldRole, self.min_column_gap)

        self.reset_grouping = QPushButton(self.grouping_options)
        self.reset_grouping.setObjectName(u"reset_grouping")

        self.grouping_options_form.setWidget(6, QFormLayout.SpanningRole, self.reset_grouping)


        self.anchors_form.setWidget(7, QFormLayout.SpanningRole, self.grouping_options)


        self.layout_layout.addWidget(self.anchors_group)

        self.deskew = QGroupBox(self.layout_page)
        self.deskew.setObjectName(u"deskew")
        self.deskew.setCheckable(True)
        self.deskew.setChecked(False)
        self.deskew_form = QFormLayout(self.deskew)
        self.deskew_form.setObjectName(u"deskew_form")
        self.deskew_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.deskew_method_label = QLabel(self.deskew)
        self.deskew_method_label.setObjectName(u"deskew_method_label")

        self.deskew_form.setWidget(0, QFormLayout.LabelRole, self.deskew_method_label)

        self.deskew_method = NoWheelComboBox(self.deskew)
        self.deskew_method.setObjectName(u"deskew_method")

        self.deskew_form.setWidget(0, QFormLayout.FieldRole, self.deskew_method)

        self.deskew_shift = QCheckBox(self.deskew)
        self.deskew_shift.setObjectName(u"deskew_shift")

        self.deskew_form.setWidget(1, QFormLayout.SpanningRole, self.deskew_shift)

        self.rebuild_note = QLabel(self.deskew)
        self.rebuild_note.setObjectName(u"rebuild_note")
        self.rebuild_note.setWordWrap(True)

        self.deskew_form.setWidget(2, QFormLayout.SpanningRole, self.rebuild_note)

        self.deskew_toggle = QToolButton(self.deskew)
        self.deskew_toggle.setObjectName(u"deskew_toggle")
        self.deskew_toggle.setCheckable(True)
        self.deskew_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.deskew_toggle.setAutoRaise(True)
        self.deskew_toggle.setArrowType(Qt.RightArrow)

        self.deskew_form.setWidget(3, QFormLayout.SpanningRole, self.deskew_toggle)

        self.deskew_options = QWidget(self.deskew)
        self.deskew_options.setObjectName(u"deskew_options")
        self.deskew_options_form = QFormLayout(self.deskew_options)
        self.deskew_options_form.setObjectName(u"deskew_options_form")
        self.deskew_options_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.deskew_options_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.deskew_options_form.setContentsMargins(0, 0, 0, 0)
        self.deskew_min_angle_label = QLabel(self.deskew_options)
        self.deskew_min_angle_label.setObjectName(u"deskew_min_angle_label")

        self.deskew_options_form.setWidget(0, QFormLayout.LabelRole, self.deskew_min_angle_label)

        self.deskew_min_angle = NoWheelDoubleSpinBox(self.deskew_options)
        self.deskew_min_angle.setObjectName(u"deskew_min_angle")

        self.deskew_options_form.setWidget(0, QFormLayout.FieldRole, self.deskew_min_angle)

        self.deskew_max_angle_label = QLabel(self.deskew_options)
        self.deskew_max_angle_label.setObjectName(u"deskew_max_angle_label")

        self.deskew_options_form.setWidget(1, QFormLayout.LabelRole, self.deskew_max_angle_label)

        self.deskew_max_angle = NoWheelDoubleSpinBox(self.deskew_options)
        self.deskew_max_angle.setObjectName(u"deskew_max_angle")

        self.deskew_options_form.setWidget(1, QFormLayout.FieldRole, self.deskew_max_angle)

        self.deskew_min_lines_label = QLabel(self.deskew_options)
        self.deskew_min_lines_label.setObjectName(u"deskew_min_lines_label")

        self.deskew_options_form.setWidget(2, QFormLayout.LabelRole, self.deskew_min_lines_label)

        self.deskew_min_lines = NoWheelSpinBox(self.deskew_options)
        self.deskew_min_lines.setObjectName(u"deskew_min_lines")

        self.deskew_options_form.setWidget(2, QFormLayout.FieldRole, self.deskew_min_lines)

        self.deskew_tolerance_label = QLabel(self.deskew_options)
        self.deskew_tolerance_label.setObjectName(u"deskew_tolerance_label")

        self.deskew_options_form.setWidget(3, QFormLayout.LabelRole, self.deskew_tolerance_label)

        self.deskew_tolerance = NoWheelDoubleSpinBox(self.deskew_options)
        self.deskew_tolerance.setObjectName(u"deskew_tolerance")

        self.deskew_options_form.setWidget(3, QFormLayout.FieldRole, self.deskew_tolerance)

        self.deskew_agreement_label = QLabel(self.deskew_options)
        self.deskew_agreement_label.setObjectName(u"deskew_agreement_label")

        self.deskew_options_form.setWidget(4, QFormLayout.LabelRole, self.deskew_agreement_label)

        self.deskew_agreement = NoWheelSpinBox(self.deskew_options)
        self.deskew_agreement.setObjectName(u"deskew_agreement")

        self.deskew_options_form.setWidget(4, QFormLayout.FieldRole, self.deskew_agreement)

        self.deskew_exclude_regions = QCheckBox(self.deskew_options)
        self.deskew_exclude_regions.setObjectName(u"deskew_exclude_regions")

        self.deskew_options_form.setWidget(5, QFormLayout.SpanningRole, self.deskew_exclude_regions)

        self.show_deskew_analysis = QCheckBox(self.deskew_options)
        self.show_deskew_analysis.setObjectName(u"show_deskew_analysis")

        self.deskew_options_form.setWidget(6, QFormLayout.SpanningRole, self.show_deskew_analysis)

        self.analysis_note = QLabel(self.deskew_options)
        self.analysis_note.setObjectName(u"analysis_note")
        self.analysis_note.setWordWrap(True)

        self.deskew_options_form.setWidget(7, QFormLayout.SpanningRole, self.analysis_note)

        self.manual_override = QCheckBox(self.deskew_options)
        self.manual_override.setObjectName(u"manual_override")

        self.deskew_options_form.setWidget(8, QFormLayout.SpanningRole, self.manual_override)

        self.manual_angle_label = QLabel(self.deskew_options)
        self.manual_angle_label.setObjectName(u"manual_angle_label")

        self.deskew_options_form.setWidget(9, QFormLayout.LabelRole, self.manual_angle_label)

        self.manual_angle = NoWheelDoubleSpinBox(self.deskew_options)
        self.manual_angle.setObjectName(u"manual_angle")

        self.deskew_options_form.setWidget(9, QFormLayout.FieldRole, self.manual_angle)

        self.manual_note = QLabel(self.deskew_options)
        self.manual_note.setObjectName(u"manual_note")
        self.manual_note.setWordWrap(True)

        self.deskew_options_form.setWidget(10, QFormLayout.SpanningRole, self.manual_note)

        self.reset_deskew = QPushButton(self.deskew_options)
        self.reset_deskew.setObjectName(u"reset_deskew")

        self.deskew_options_form.setWidget(11, QFormLayout.SpanningRole, self.reset_deskew)


        self.deskew_form.setWidget(4, QFormLayout.SpanningRole, self.deskew_options)


        self.layout_layout.addWidget(self.deskew)

        self.normalize_rotation = QPushButton(self.layout_page)
        self.normalize_rotation.setObjectName(u"normalize_rotation")

        self.layout_layout.addWidget(self.normalize_rotation)

        self.layout_stretch = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.layout_layout.addItem(self.layout_stretch)

        self.layout_scroll.setWidget(self.layout_page)
        SettingsPanel.addTab(self.layout_scroll, "")
        self.preprocess_scroll = QScrollArea()
        self.preprocess_scroll.setObjectName(u"preprocess_scroll")
        self.preprocess_scroll.setWidgetResizable(True)
        self.preprocess_scroll.setFrameShape(QFrame.NoFrame)
        self.preprocess_page = QWidget()
        self.preprocess_page.setObjectName(u"preprocess_page")
        self.preprocess_layout = QVBoxLayout(self.preprocess_page)
        self.preprocess_layout.setObjectName(u"preprocess_layout")
        self.color_group = QGroupBox(self.preprocess_page)
        self.color_group.setObjectName(u"color_group")
        self.color_form = QFormLayout(self.color_group)
        self.color_form.setObjectName(u"color_form")
        self.color_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.grayscale = QCheckBox(self.color_group)
        self.grayscale.setObjectName(u"grayscale")

        self.color_form.setWidget(0, QFormLayout.SpanningRole, self.grayscale)

        self.contrast_label = QLabel(self.color_group)
        self.contrast_label.setObjectName(u"contrast_label")

        self.color_form.setWidget(1, QFormLayout.LabelRole, self.contrast_label)

        self.contrast = NoWheelComboBox(self.color_group)
        self.contrast.setObjectName(u"contrast")

        self.color_form.setWidget(1, QFormLayout.FieldRole, self.contrast)

        self.contrast_clip_label = QLabel(self.color_group)
        self.contrast_clip_label.setObjectName(u"contrast_clip_label")

        self.color_form.setWidget(2, QFormLayout.LabelRole, self.contrast_clip_label)

        self.contrast_clip = NoWheelDoubleSpinBox(self.color_group)
        self.contrast_clip.setObjectName(u"contrast_clip")

        self.color_form.setWidget(2, QFormLayout.FieldRole, self.contrast_clip)


        self.preprocess_layout.addWidget(self.color_group)

        self.noise_group = QGroupBox(self.preprocess_page)
        self.noise_group.setObjectName(u"noise_group")
        self.noise_form = QFormLayout(self.noise_group)
        self.noise_form.setObjectName(u"noise_form")
        self.denoise_label = QLabel(self.noise_group)
        self.denoise_label.setObjectName(u"denoise_label")

        self.noise_form.setWidget(0, QFormLayout.LabelRole, self.denoise_label)

        self.denoise = NoWheelComboBox(self.noise_group)
        self.denoise.setObjectName(u"denoise")

        self.noise_form.setWidget(0, QFormLayout.FieldRole, self.denoise)


        self.preprocess_layout.addWidget(self.noise_group)

        self.preprocessing_note = QLabel(self.preprocess_page)
        self.preprocessing_note.setObjectName(u"preprocessing_note")
        self.preprocessing_note.setWordWrap(True)

        self.preprocess_layout.addWidget(self.preprocessing_note)

        self.preprocess_stretch = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.preprocess_layout.addItem(self.preprocess_stretch)

        self.preprocess_scroll.setWidget(self.preprocess_page)
        SettingsPanel.addTab(self.preprocess_scroll, "")
        self.appearance = QWidget()
        self.appearance.setObjectName(u"appearance")
        self.display = QVBoxLayout(self.appearance)
        self.display.setObjectName(u"display")
        self.color_button = QPushButton(self.appearance)
        self.color_button.setObjectName(u"color_button")

        self.display.addWidget(self.color_button)

        self.font_button = QPushButton(self.appearance)
        self.font_button.setObjectName(u"font_button")

        self.display.addWidget(self.font_button)

        self.preview_note = QLabel(self.appearance)
        self.preview_note.setObjectName(u"preview_note")
        self.preview_note.setWordWrap(True)

        self.display.addWidget(self.preview_note)

        self.preview_stretch = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.display.addItem(self.preview_stretch)

        SettingsPanel.addTab(self.appearance, "")
#if QT_CONFIG(shortcut)
        self.language_list_label.setBuddy(self.language_list)
        self.dpi_label.setBuddy(self.dpi)
        self.side_label.setBuddy(self.side)
        self.threads_label.setBuddy(self.threads)
        self.threshold_label.setBuddy(self.threshold)
        self.box_threshold_label.setBuddy(self.box_threshold)
        self.unclip_label.setBuddy(self.unclip)
        self.score_label.setBuddy(self.score)
        self.angle_label.setBuddy(self.angle)
        self.tile_size_label.setBuddy(self.tile_size)
        self.tile_overlap_label.setBuddy(self.tile_overlap)
        self.english_label.setBuddy(self.english)
        self.margin_x_label.setBuddy(self.margin_x)
        self.margin_y_label.setBuddy(self.margin_y)
        self.grouping_label.setBuddy(self.text_grouping)
        self.spacing_label.setBuddy(self.text_spacing)
        self.height_tolerance_label.setBuddy(self.height_tolerance)
        self.max_line_spacing_label.setBuddy(self.max_line_spacing)
        self.max_indent_label.setBuddy(self.max_indent)
        self.max_direction_difference_label.setBuddy(self.max_direction_difference)
        self.min_column_gap_label.setBuddy(self.min_column_gap)
        self.deskew_method_label.setBuddy(self.deskew_method)
        self.deskew_min_angle_label.setBuddy(self.deskew_min_angle)
        self.deskew_max_angle_label.setBuddy(self.deskew_max_angle)
        self.deskew_min_lines_label.setBuddy(self.deskew_min_lines)
        self.deskew_tolerance_label.setBuddy(self.deskew_tolerance)
        self.deskew_agreement_label.setBuddy(self.deskew_agreement)
        self.manual_angle_label.setBuddy(self.manual_angle)
        self.contrast_label.setBuddy(self.contrast)
        self.contrast_clip_label.setBuddy(self.contrast_clip)
        self.denoise_label.setBuddy(self.denoise)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(SettingsPanel)

        QMetaObject.connectSlotsByName(SettingsPanel)
    # setupUi

    def retranslateUi(self, SettingsPanel):
        self.ignore_heading.setText(QCoreApplication.translate("SettingsPanel", u"Ignore pages", None))
        ___qtreewidgetitem = self.ignored_list.headerItem()
        ___qtreewidgetitem.setText(1, QCoreApplication.translate("SettingsPanel", u"Title", None));
        ___qtreewidgetitem.setText(0, QCoreApplication.translate("SettingsPanel", u"Page", None));
        self.add_pages.setText(QCoreApplication.translate("SettingsPanel", u"Add pages", None))
        self.add_current.setText(QCoreApplication.translate("SettingsPanel", u"Add current", None))
        self.remove_pages.setText(QCoreApplication.translate("SettingsPanel", u"Remove", None))
        self.clear_pages.setText(QCoreApplication.translate("SettingsPanel", u"Clear", None))
        self.language_list_label.setText(QCoreApplication.translate("SettingsPanel", u"Languages", None))
        self.manage_models.setText(QCoreApplication.translate("SettingsPanel", u"Manage models...", None))
        self.recognition_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Recognition", None))
        self.dpi_label.setText(QCoreApplication.translate("SettingsPanel", u"Render DPI", None))
        self.side_label.setText(QCoreApplication.translate("SettingsPanel", u"Detector max side", None))
        self.threads_label.setText(QCoreApplication.translate("SettingsPanel", u"CPU threads", None))
        self.threshold_label.setText(QCoreApplication.translate("SettingsPanel", u"Pixel threshold", None))
        self.box_threshold_label.setText(QCoreApplication.translate("SettingsPanel", u"Box threshold", None))
        self.unclip_label.setText(QCoreApplication.translate("SettingsPanel", u"Box expansion", None))
        self.score_label.setText(QCoreApplication.translate("SettingsPanel", u"Minimum text score", None))
        self.angle_label.setText(QCoreApplication.translate("SettingsPanel", u"Text orientation", None))
        self.ocr_note.setText(QCoreApplication.translate("SettingsPanel", u"Existing text is retained. OCR adds invisible text only.\n"
"Recognition and preprocessing changes clear results. PDF text layout and preview settings reuse the current results.", None))
        SettingsPanel.setTabText(SettingsPanel.indexOf(self.ocr_scroll), QCoreApplication.translate("SettingsPanel", u"OCR", None))
        self.tiling_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Tiled recognition", None))
        self.tile_size_label.setText(QCoreApplication.translate("SettingsPanel", u"Tile side (px)", None))
        self.tile_overlap_label.setText(QCoreApplication.translate("SettingsPanel", u"Overlap (%)", None))
        self.tile_note.setText(QCoreApplication.translate("SettingsPanel", u"Useful for large pages and small text. Seam duplicates are removed; long words may need more overlap.", None))
        self.anchors_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Text anchors", None))
        self.english_label.setText(QCoreApplication.translate("SettingsPanel", u"English positions", None))
        self.margin_x_label.setText(QCoreApplication.translate("SettingsPanel", u"Horizontal margin", None))
        self.margin_y_label.setText(QCoreApplication.translate("SettingsPanel", u"Vertical margin", None))
        self.grouping_label.setText(QCoreApplication.translate("SettingsPanel", u"Connect text by", None))
        self.spacing_label.setText(QCoreApplication.translate("SettingsPanel", u"PDF text spacing", None))
        self.height_tolerance_label.setText(QCoreApplication.translate("SettingsPanel", u"Line height tolerance", None))
        self.grouping_toggle.setText(QCoreApplication.translate("SettingsPanel", u"Advanced text grouping", None))
        self.grouping_note.setText(QCoreApplication.translate("SettingsPanel", u"Spacing, indentation and column gaps use the detected line height as one unit.", None))
        self.max_line_spacing_label.setText(QCoreApplication.translate("SettingsPanel", u"Max line spacing", None))
        self.max_indent_label.setText(QCoreApplication.translate("SettingsPanel", u"Max indentation", None))
        self.max_direction_difference_label.setText(QCoreApplication.translate("SettingsPanel", u"Max direction difference", None))
        self.detect_tables.setText(QCoreApplication.translate("SettingsPanel", u"Detect tables", None))
        self.min_column_gap_label.setText(QCoreApplication.translate("SettingsPanel", u"Min column gap", None))
        self.reset_grouping.setText(QCoreApplication.translate("SettingsPanel", u"Reset grouping defaults", None))
        self.deskew.setTitle(QCoreApplication.translate("SettingsPanel", u"Deskew pages from text and borders", None))
        self.deskew_method_label.setText(QCoreApplication.translate("SettingsPanel", u"Method", None))
        self.deskew_shift.setText(QCoreApplication.translate("SettingsPanel", u"Shift content to reduce clipping", None))
        self.rebuild_note.setText(QCoreApplication.translate("SettingsPanel", u"Rebuild keeps the scan format and compression method. Unsupported pages use object rotation. This choice lasts until you close the tool.", None))
        self.deskew_toggle.setText(QCoreApplication.translate("SettingsPanel", u"Advanced deskew", None))
        self.deskew_min_angle_label.setText(QCoreApplication.translate("SettingsPanel", u"Min skew angle", None))
        self.deskew_max_angle_label.setText(QCoreApplication.translate("SettingsPanel", u"Max skew angle", None))
        self.deskew_min_lines_label.setText(QCoreApplication.translate("SettingsPanel", u"Min supporting lines", None))
        self.deskew_tolerance_label.setText(QCoreApplication.translate("SettingsPanel", u"Angle tolerance", None))
        self.deskew_agreement_label.setText(QCoreApplication.translate("SettingsPanel", u"Min agreement", None))
        self.deskew_exclude_regions.setText(QCoreApplication.translate("SettingsPanel", u"Exclude tables and figures", None))
        self.show_deskew_analysis.setText(QCoreApplication.translate("SettingsPanel", u"Show deskew analysis", None))
        self.analysis_note.setText(QCoreApplication.translate("SettingsPanel", u"Green lines mark supporting text or borders. Orange outlines mark excluded text regions.", None))
        self.manual_override.setText(QCoreApplication.translate("SettingsPanel", u"Manual angle for this page", None))
        self.manual_angle_label.setText(QCoreApplication.translate("SettingsPanel", u"Clockwise rotation", None))
        self.manual_note.setText(QCoreApplication.translate("SettingsPanel", u"Positive rotates clockwise. Negative rotates counterclockwise. Zero skips deskew on this page.", None))
        self.reset_deskew.setText(QCoreApplication.translate("SettingsPanel", u"Reset deskew defaults", None))
        self.normalize_rotation.setText(QCoreApplication.translate("SettingsPanel", u"Set PDF page rotation to 0\u00b0", None))
#if QT_CONFIG(tooltip)
        self.normalize_rotation.setToolTip(QCoreApplication.translate("SettingsPanel", u"Keep the displayed orientation and OCR text while moving the page rotation into the content. Applies to included pages and can fix text selection in Readest.", None))
#endif // QT_CONFIG(tooltip)
        SettingsPanel.setTabText(SettingsPanel.indexOf(self.layout_scroll), QCoreApplication.translate("SettingsPanel", u"Layout", None))
        self.color_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Color and contrast", None))
        self.grayscale.setText(QCoreApplication.translate("SettingsPanel", u"Convert input to grayscale", None))
        self.contrast_label.setText(QCoreApplication.translate("SettingsPanel", u"Contrast", None))
        self.contrast_clip_label.setText(QCoreApplication.translate("SettingsPanel", u"Local contrast limit", None))
        self.noise_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Noise reduction", None))
        self.denoise_label.setText(QCoreApplication.translate("SettingsPanel", u"Filter", None))
        self.preprocessing_note.setText(QCoreApplication.translate("SettingsPanel", u"Applied only to OCR input, before splitting into tiles. Original PDF images and colored overlay backgrounds remain unchanged. All preprocessing is off by default.", None))
        SettingsPanel.setTabText(SettingsPanel.indexOf(self.preprocess_scroll), QCoreApplication.translate("SettingsPanel", u"Preprocess", None))
        self.color_button.setText("")
        self.font_button.setText("")
        self.preview_note.setText(QCoreApplication.translate("SettingsPanel", u"These settings affect colored text in the preview only. The exported text layer is always invisible.", None))
        SettingsPanel.setTabText(SettingsPanel.indexOf(self.appearance), QCoreApplication.translate("SettingsPanel", u"Preview", None))
        pass
    # retranslateUi

