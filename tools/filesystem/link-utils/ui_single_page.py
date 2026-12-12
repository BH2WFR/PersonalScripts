# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'single_page.ui'
##
## Created by: Qt User Interface Compiler version 6.11.2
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
    QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QSizePolicy, QTableView,
    QVBoxLayout, QWidget)

from filesystem_widgets.paths import DirectoryPicker

class Ui_SinglePage(object):
    def setupUi(self, SinglePage):
        if not SinglePage.objectName():
            SinglePage.setObjectName(u"SinglePage")
        SinglePage.resize(684, 442)
        self.pageLayout = QVBoxLayout(SinglePage)
        self.pageLayout.setSpacing(5)
        self.pageLayout.setObjectName(u"pageLayout")
        self.pageLayout.setContentsMargins(6, 3, 6, 6)
        self.operationGroup = QGroupBox(SinglePage)
        self.operationGroup.setObjectName(u"operationGroup")
        self.operationLayout = QVBoxLayout(self.operationGroup)
        self.operationLayout.setSpacing(6)
        self.operationLayout.setObjectName(u"operationLayout")
        self.operationLayout.setContentsMargins(5, 3, 5, 3)
        self.form = QFormLayout()
        self.form.setObjectName(u"form")
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setHorizontalSpacing(6)
        self.form.setVerticalSpacing(6)
        self.sourceLabel = QLabel(self.operationGroup)
        self.sourceLabel.setObjectName(u"sourceLabel")

        self.form.setWidget(0, QFormLayout.ItemRole.LabelRole, self.sourceLabel)

        self.sourceRow = QHBoxLayout()
        self.sourceRow.setSpacing(5)
        self.sourceRow.setObjectName(u"sourceRow")
        self.source = QLineEdit(self.operationGroup)
        self.source.setObjectName(u"source")
        self.source.setReadOnly(True)

        self.sourceRow.addWidget(self.source)

        self.chooseFile = QPushButton(self.operationGroup)
        self.chooseFile.setObjectName(u"chooseFile")

        self.sourceRow.addWidget(self.chooseFile)

        self.chooseFolder = QPushButton(self.operationGroup)
        self.chooseFolder.setObjectName(u"chooseFolder")

        self.sourceRow.addWidget(self.chooseFolder)

        self.paste = QPushButton(self.operationGroup)
        self.paste.setObjectName(u"paste")

        self.sourceRow.addWidget(self.paste)


        self.form.setLayout(0, QFormLayout.ItemRole.FieldRole, self.sourceRow)

        self.modeLabel = QLabel(self.operationGroup)
        self.modeLabel.setObjectName(u"modeLabel")

        self.form.setWidget(1, QFormLayout.ItemRole.LabelRole, self.modeLabel)

        self.mode = QComboBox(self.operationGroup)
        self.mode.setObjectName(u"mode")

        self.form.setWidget(1, QFormLayout.ItemRole.FieldRole, self.mode)

        self.destinationLabel = QLabel(self.operationGroup)
        self.destinationLabel.setObjectName(u"destinationLabel")

        self.form.setWidget(2, QFormLayout.ItemRole.LabelRole, self.destinationLabel)

        self.destination = DirectoryPicker(self.operationGroup)
        self.destination.setObjectName(u"destination")

        self.form.setWidget(2, QFormLayout.ItemRole.FieldRole, self.destination)

        self.nameLabel = QLabel(self.operationGroup)
        self.nameLabel.setObjectName(u"nameLabel")

        self.form.setWidget(3, QFormLayout.ItemRole.LabelRole, self.nameLabel)

        self.linkName = QLineEdit(self.operationGroup)
        self.linkName.setObjectName(u"linkName")

        self.form.setWidget(3, QFormLayout.ItemRole.FieldRole, self.linkName)

        self.typeLabel = QLabel(self.operationGroup)
        self.typeLabel.setObjectName(u"typeLabel")

        self.form.setWidget(4, QFormLayout.ItemRole.LabelRole, self.typeLabel)

        self.linkType = QComboBox(self.operationGroup)
        self.linkType.setObjectName(u"linkType")

        self.form.setWidget(4, QFormLayout.ItemRole.FieldRole, self.linkType)

        self.folderTypeLabel = QLabel(self.operationGroup)
        self.folderTypeLabel.setObjectName(u"folderTypeLabel")

        self.form.setWidget(5, QFormLayout.ItemRole.LabelRole, self.folderTypeLabel)

        self.folderType = QComboBox(self.operationGroup)
        self.folderType.setObjectName(u"folderType")

        self.form.setWidget(5, QFormLayout.ItemRole.FieldRole, self.folderType)


        self.operationLayout.addLayout(self.form)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        self.actions.setObjectName(u"actions")
        self.pathModeLabel = QLabel(self.operationGroup)
        self.pathModeLabel.setObjectName(u"pathModeLabel")

        self.actions.addWidget(self.pathModeLabel)

        self.pathMode = QComboBox(self.operationGroup)
        self.pathMode.setObjectName(u"pathMode")

        self.actions.addWidget(self.pathMode)

        self.openOutput = QCheckBox(self.operationGroup)
        self.openOutput.setObjectName(u"openOutput")

        self.actions.addWidget(self.openOutput)

        self.create = QPushButton(self.operationGroup)
        self.create.setObjectName(u"create")

        self.actions.addWidget(self.create)


        self.operationLayout.addLayout(self.actions)


        self.pageLayout.addWidget(self.operationGroup)

        self.result = QLabel(SinglePage)
        self.result.setObjectName(u"result")
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.pageLayout.addWidget(self.result)

        self.creationResults = QTableView(SinglePage)
        self.creationResults.setObjectName(u"creationResults")

        self.pageLayout.addWidget(self.creationResults)

        self.pageLayout.setStretch(2, 1)

        self.retranslateUi(SinglePage)

        QMetaObject.connectSlotsByName(SinglePage)
    # setupUi

    def retranslateUi(self, SinglePage):
        self.operationGroup.setTitle(QCoreApplication.translate("SinglePage", u"Operation", None))
        self.sourceLabel.setText(QCoreApplication.translate("SinglePage", u"Link to", None))
        self.source.setPlaceholderText(QCoreApplication.translate("SinglePage", u"Choose or drop one file or folder", None))
        self.chooseFile.setText(QCoreApplication.translate("SinglePage", u"File\u2026", None))
        self.chooseFolder.setText(QCoreApplication.translate("SinglePage", u"Folder\u2026", None))
        self.paste.setText(QCoreApplication.translate("SinglePage", u"Paste path", None))
        self.modeLabel.setText(QCoreApplication.translate("SinglePage", u"Directory mode", None))
        self.destinationLabel.setText(QCoreApplication.translate("SinglePage", u"Create link in", None))
        self.nameLabel.setText(QCoreApplication.translate("SinglePage", u"Link name", None))
        self.linkName.setPlaceholderText(QCoreApplication.translate("SinglePage", u"Use source name", None))
        self.typeLabel.setText(QCoreApplication.translate("SinglePage", u"Link type", None))
        self.folderTypeLabel.setText(QCoreApplication.translate("SinglePage", u"Folder link type", None))
        self.pathModeLabel.setText(QCoreApplication.translate("SinglePage", u"Target path", None))
        self.openOutput.setText(QCoreApplication.translate("SinglePage", u"Open output folder after creation", None))
        self.create.setText(QCoreApplication.translate("SinglePage", u"Create link\u2026", None))
        self.result.setText("")
        pass
    # retranslateUi

