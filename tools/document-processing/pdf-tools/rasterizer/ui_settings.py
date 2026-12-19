# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'settings.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QFormLayout, QFrame,
    QGroupBox, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QSpacerItem, QTabWidget, QVBoxLayout,
    QWidget)

from utils.qt_widgets import (NoWheelComboBox, NoWheelSpinBox)

class Ui_SettingsPanel(object):
    def setupUi(self, SettingsPanel):
        if not SettingsPanel.objectName():
            SettingsPanel.setObjectName(u"SettingsPanel")
        self.render_tab = QScrollArea()
        self.render_tab.setObjectName(u"render_tab")
        self.render_tab.setFrameShape(QFrame.Shape.NoFrame)
        self.render_tab.setWidgetResizable(True)
        self.render_body = QWidget()
        self.render_body.setObjectName(u"render_body")
        self.render_layout = QVBoxLayout(self.render_body)
        self.render_layout.setSpacing(6)
        self.render_layout.setObjectName(u"render_layout")
        self.render_layout.setContentsMargins(5, 5, 5, 5)
        self.sampling_group = QGroupBox(self.render_body)
        self.sampling_group.setObjectName(u"sampling_group")
        self.sampling_form = QFormLayout(self.sampling_group)
        self.sampling_form.setObjectName(u"sampling_form")
        self.sampling_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.sampling_form.setVerticalSpacing(5)
        self.sampling_form.setHorizontalSpacing(8)
        self.dpi_label = QLabel(self.sampling_group)
        self.dpi_label.setObjectName(u"dpi_label")

        self.sampling_form.setWidget(0, QFormLayout.ItemRole.LabelRole, self.dpi_label)

        self.dpi_editor = NoWheelSpinBox(self.sampling_group)
        self.dpi_editor.setObjectName(u"dpi_editor")

        self.sampling_form.setWidget(0, QFormLayout.ItemRole.FieldRole, self.dpi_editor)

        self.scale_label = QLabel(self.sampling_group)
        self.scale_label.setObjectName(u"scale_label")

        self.sampling_form.setWidget(1, QFormLayout.ItemRole.LabelRole, self.scale_label)

        self.scale_editor = NoWheelComboBox(self.sampling_group)
        self.scale_editor.setObjectName(u"scale_editor")

        self.sampling_form.setWidget(1, QFormLayout.ItemRole.FieldRole, self.scale_editor)

        self.reduction_label = QLabel(self.sampling_group)
        self.reduction_label.setObjectName(u"reduction_label")

        self.sampling_form.setWidget(2, QFormLayout.ItemRole.LabelRole, self.reduction_label)

        self.reduction_editor = NoWheelComboBox(self.sampling_group)
        self.reduction_editor.setObjectName(u"reduction_editor")

        self.sampling_form.setWidget(2, QFormLayout.ItemRole.FieldRole, self.reduction_editor)

        self.resolution_label = QLabel(self.sampling_group)
        self.resolution_label.setObjectName(u"resolution_label")

        self.sampling_form.setWidget(3, QFormLayout.ItemRole.LabelRole, self.resolution_label)

        self.resolution_editor = QLabel(self.sampling_group)
        self.resolution_editor.setObjectName(u"resolution_editor")

        self.sampling_form.setWidget(3, QFormLayout.ItemRole.FieldRole, self.resolution_editor)


        self.render_layout.addWidget(self.sampling_group)

        self.appearance_group = QGroupBox(self.render_body)
        self.appearance_group.setObjectName(u"appearance_group")
        self.appearance_form = QFormLayout(self.appearance_group)
        self.appearance_form.setObjectName(u"appearance_form")
        self.appearance_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.appearance_form.setVerticalSpacing(5)
        self.appearance_form.setHorizontalSpacing(8)
        self.color_label = QLabel(self.appearance_group)
        self.color_label.setObjectName(u"color_label")

        self.appearance_form.setWidget(0, QFormLayout.ItemRole.LabelRole, self.color_label)

        self.color_editor = NoWheelComboBox(self.appearance_group)
        self.color_editor.setObjectName(u"color_editor")

        self.appearance_form.setWidget(0, QFormLayout.ItemRole.FieldRole, self.color_editor)

        self.background_label = QLabel(self.appearance_group)
        self.background_label.setObjectName(u"background_label")

        self.appearance_form.setWidget(1, QFormLayout.ItemRole.LabelRole, self.background_label)

        self.background_editor = QPushButton(self.appearance_group)
        self.background_editor.setObjectName(u"background_editor")

        self.appearance_form.setWidget(1, QFormLayout.ItemRole.FieldRole, self.background_editor)

        self.threshold_label = QLabel(self.appearance_group)
        self.threshold_label.setObjectName(u"threshold_label")

        self.appearance_form.setWidget(2, QFormLayout.ItemRole.LabelRole, self.threshold_label)

        self.threshold_editor = NoWheelSpinBox(self.appearance_group)
        self.threshold_editor.setObjectName(u"threshold_editor")

        self.appearance_form.setWidget(2, QFormLayout.ItemRole.FieldRole, self.threshold_editor)

        self.annotations_editor = QCheckBox(self.appearance_group)
        self.annotations_editor.setObjectName(u"annotations_editor")

        self.appearance_form.setWidget(3, QFormLayout.ItemRole.SpanningRole, self.annotations_editor)

        self.links_editor = QCheckBox(self.appearance_group)
        self.links_editor.setObjectName(u"links_editor")

        self.appearance_form.setWidget(4, QFormLayout.ItemRole.SpanningRole, self.links_editor)


        self.render_layout.addWidget(self.appearance_group)

        self.render_note = QLabel(self.render_body)
        self.render_note.setObjectName(u"render_note")
        self.render_note.setWordWrap(True)

        self.render_layout.addWidget(self.render_note)

        self.render_stretch = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.render_layout.addItem(self.render_stretch)

        self.render_tab.setWidget(self.render_body)
        SettingsPanel.addTab(self.render_tab, "")
        self.compression_tab = QScrollArea()
        self.compression_tab.setObjectName(u"compression_tab")
        self.compression_tab.setFrameShape(QFrame.Shape.NoFrame)
        self.compression_tab.setWidgetResizable(True)
        self.compression_body = QWidget()
        self.compression_body.setObjectName(u"compression_body")
        self.compression_layout = QVBoxLayout(self.compression_body)
        self.compression_layout.setSpacing(6)
        self.compression_layout.setObjectName(u"compression_layout")
        self.compression_layout.setContentsMargins(5, 5, 5, 5)
        self.continuous_group = QGroupBox(self.compression_body)
        self.continuous_group.setObjectName(u"continuous_group")
        self.continuous_form = QFormLayout(self.continuous_group)
        self.continuous_form.setObjectName(u"continuous_form")
        self.continuous_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.continuous_form.setVerticalSpacing(5)
        self.continuous_form.setHorizontalSpacing(8)
        self.codec_label = QLabel(self.continuous_group)
        self.codec_label.setObjectName(u"codec_label")

        self.continuous_form.setWidget(0, QFormLayout.ItemRole.LabelRole, self.codec_label)

        self.codec_editor = NoWheelComboBox(self.continuous_group)
        self.codec_editor.setObjectName(u"codec_editor")

        self.continuous_form.setWidget(0, QFormLayout.ItemRole.FieldRole, self.codec_editor)

        self.quality_label = QLabel(self.continuous_group)
        self.quality_label.setObjectName(u"quality_label")

        self.continuous_form.setWidget(1, QFormLayout.ItemRole.LabelRole, self.quality_label)

        self.quality_editor = NoWheelSpinBox(self.continuous_group)
        self.quality_editor.setObjectName(u"quality_editor")

        self.continuous_form.setWidget(1, QFormLayout.ItemRole.FieldRole, self.quality_editor)

        self.subsampling_label = QLabel(self.continuous_group)
        self.subsampling_label.setObjectName(u"subsampling_label")

        self.continuous_form.setWidget(2, QFormLayout.ItemRole.LabelRole, self.subsampling_label)

        self.subsampling_editor = NoWheelComboBox(self.continuous_group)
        self.subsampling_editor.setObjectName(u"subsampling_editor")

        self.continuous_form.setWidget(2, QFormLayout.ItemRole.FieldRole, self.subsampling_editor)


        self.compression_layout.addWidget(self.continuous_group)

        self.binary_group = QGroupBox(self.compression_body)
        self.binary_group.setObjectName(u"binary_group")
        self.binary_form = QFormLayout(self.binary_group)
        self.binary_form.setObjectName(u"binary_form")
        self.binary_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.binary_form.setVerticalSpacing(5)
        self.binary_form.setHorizontalSpacing(8)
        self.binary_codec_label = QLabel(self.binary_group)
        self.binary_codec_label.setObjectName(u"binary_codec_label")

        self.binary_form.setWidget(0, QFormLayout.ItemRole.LabelRole, self.binary_codec_label)

        self.binary_codec_editor = NoWheelComboBox(self.binary_group)
        self.binary_codec_editor.setObjectName(u"binary_codec_editor")

        self.binary_form.setWidget(0, QFormLayout.ItemRole.FieldRole, self.binary_codec_editor)


        self.compression_layout.addWidget(self.binary_group)

        self.lossless_group = QGroupBox(self.compression_body)
        self.lossless_group.setObjectName(u"lossless_group")
        self.lossless_form = QFormLayout(self.lossless_group)
        self.lossless_form.setObjectName(u"lossless_form")
        self.lossless_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.lossless_form.setVerticalSpacing(5)
        self.lossless_form.setHorizontalSpacing(8)
        self.flate_level_label = QLabel(self.lossless_group)
        self.flate_level_label.setObjectName(u"flate_level_label")

        self.lossless_form.setWidget(0, QFormLayout.ItemRole.LabelRole, self.flate_level_label)

        self.flate_level_editor = NoWheelSpinBox(self.lossless_group)
        self.flate_level_editor.setObjectName(u"flate_level_editor")

        self.lossless_form.setWidget(0, QFormLayout.ItemRole.FieldRole, self.flate_level_editor)


        self.compression_layout.addWidget(self.lossless_group)

        self.compression_note = QLabel(self.compression_body)
        self.compression_note.setObjectName(u"compression_note")
        self.compression_note.setWordWrap(True)

        self.compression_layout.addWidget(self.compression_note)

        self.compression_stretch = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.compression_layout.addItem(self.compression_stretch)

        self.compression_tab.setWidget(self.compression_body)
        SettingsPanel.addTab(self.compression_tab, "")
#if QT_CONFIG(shortcut)
        self.dpi_label.setBuddy(self.dpi_editor)
        self.scale_label.setBuddy(self.scale_editor)
        self.reduction_label.setBuddy(self.reduction_editor)
        self.resolution_label.setBuddy(self.resolution_editor)
        self.color_label.setBuddy(self.color_editor)
        self.background_label.setBuddy(self.background_editor)
        self.threshold_label.setBuddy(self.threshold_editor)
        self.codec_label.setBuddy(self.codec_editor)
        self.quality_label.setBuddy(self.quality_editor)
        self.subsampling_label.setBuddy(self.subsampling_editor)
        self.binary_codec_label.setBuddy(self.binary_codec_editor)
        self.flate_level_label.setBuddy(self.flate_level_editor)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(SettingsPanel)

        QMetaObject.connectSlotsByName(SettingsPanel)
    # setupUi

    def retranslateUi(self, SettingsPanel):
        self.sampling_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Resolution", None))
        self.dpi_label.setText(QCoreApplication.translate("SettingsPanel", u"Output DPI", None))
#if QT_CONFIG(tooltip)
        self.dpi_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Set the final pixel density. The PDF paper size stays the same.", None))
#endif // QT_CONFIG(tooltip)
        self.scale_label.setText(QCoreApplication.translate("SettingsPanel", u"Supersampling", None))
#if QT_CONFIG(tooltip)
        self.scale_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Render at a higher resolution before reducing to the output DPI. Choose 1\u00d7 to disable.", None))
#endif // QT_CONFIG(tooltip)
        self.reduction_label.setText(QCoreApplication.translate("SettingsPanel", u"Downsampling", None))
#if QT_CONFIG(tooltip)
        self.reduction_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Lanczos retains fine edges. Area averages samples. Bicubic gives a smoother result.", None))
#endif // QT_CONFIG(tooltip)
        self.resolution_label.setText(QCoreApplication.translate("SettingsPanel", u"Render DPI", None))
#if QT_CONFIG(tooltip)
        self.resolution_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Intermediate resolution before downsampling.", None))
#endif // QT_CONFIG(tooltip)
        self.appearance_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Page content", None))
        self.color_label.setText(QCoreApplication.translate("SettingsPanel", u"Color mode", None))
#if QT_CONFIG(tooltip)
        self.color_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Convert the entire page to RGB, 8-bit grayscale or 1-bit black and white.", None))
#endif // QT_CONFIG(tooltip)
        self.background_label.setText(QCoreApplication.translate("SettingsPanel", u"Background", None))
#if QT_CONFIG(tooltip)
        self.background_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Fill transparent areas before converting colors. Opaque white artwork keeps its own color.", None))
#endif // QT_CONFIG(tooltip)
        self.background_editor.setText(QCoreApplication.translate("SettingsPanel", u"Choose\u2026", None))
        self.threshold_label.setText(QCoreApplication.translate("SettingsPanel", u"Threshold", None))
#if QT_CONFIG(tooltip)
        self.threshold_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Pixels below this intensity become black. Increase to darken faint strokes.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.annotations_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Paint visible annotations and form appearances into the page image.", None))
#endif // QT_CONFIG(tooltip)
        self.annotations_editor.setText(QCoreApplication.translate("SettingsPanel", u"Include visible annotations", None))
#if QT_CONFIG(tooltip)
        self.links_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Retain link actions on processed pages. Skipped pages always keep their links.", None))
#endif // QT_CONFIG(tooltip)
        self.links_editor.setText(QCoreApplication.translate("SettingsPanel", u"Keep clickable links", None))
        self.render_note.setText(QCoreApplication.translate("SettingsPanel", u"Processed pages lose selectable text and editable forms. Use no-processing to keep a page unchanged.", None))
        SettingsPanel.setTabText(SettingsPanel.indexOf(self.render_tab), QCoreApplication.translate("SettingsPanel", u"Rendering", None))
        self.continuous_group.setTitle(QCoreApplication.translate("SettingsPanel", u"RGB and grayscale", None))
        self.codec_label.setText(QCoreApplication.translate("SettingsPanel", u"Compression", None))
#if QT_CONFIG(tooltip)
        self.codec_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"JPEG is lossy. Flate preserves the exact rendered pixels.", None))
#endif // QT_CONFIG(tooltip)
        self.quality_label.setText(QCoreApplication.translate("SettingsPanel", u"JPEG quality", None))
#if QT_CONFIG(tooltip)
        self.quality_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Higher quality keeps more detail and usually increases file size.", None))
#endif // QT_CONFIG(tooltip)
        self.subsampling_label.setText(QCoreApplication.translate("SettingsPanel", u"Color sampling", None))
#if QT_CONFIG(tooltip)
        self.subsampling_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"4:4:4 retains full color detail. 4:2:2 and 4:2:0 reduce color resolution.", None))
#endif // QT_CONFIG(tooltip)
        self.binary_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Black and white", None))
        self.binary_codec_label.setText(QCoreApplication.translate("SettingsPanel", u"Compression", None))
#if QT_CONFIG(tooltip)
        self.binary_codec_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"Automatic compares available lossless encodings and keeps the smallest for each page.", None))
#endif // QT_CONFIG(tooltip)
        self.lossless_group.setTitle(QCoreApplication.translate("SettingsPanel", u"Flate", None))
        self.flate_level_label.setText(QCoreApplication.translate("SettingsPanel", u"Compression level", None))
#if QT_CONFIG(tooltip)
        self.flate_level_editor.setToolTip(QCoreApplication.translate("SettingsPanel", u"0 stores uncompressed data. 1 favors speed and 9 favors smaller files.", None))
#endif // QT_CONFIG(tooltip)
        self.compression_note.setText(QCoreApplication.translate("SettingsPanel", u"Compression follows the color mode on the Rendering tab. Image sizes in the preview exclude PDF overhead.", None))
        SettingsPanel.setTabText(SettingsPanel.indexOf(self.compression_tab), QCoreApplication.translate("SettingsPanel", u"Compression", None))
        pass
    # retranslateUi

