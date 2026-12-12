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
    QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QSizePolicy, QSpacerItem, QTableView,
    QVBoxLayout, QWidget)

from filesystem_widgets.paths import DirectoryPicker

class Ui_SinglePage(object):
    def setupUi(self, SinglePage):
        if not SinglePage.objectName():
            SinglePage.setObjectName(u"SinglePage")
        SinglePage.resize(548, 508)
        self.pageLayout = QVBoxLayout(SinglePage)
        self.pageLayout.setSpacing(5)
        self.pageLayout.setObjectName(u"pageLayout")
        self.pageLayout.setContentsMargins(6, 3, 6, 6)
        self.form = QFormLayout()
        self.form.setObjectName(u"form")
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.sourceLabel = QLabel(SinglePage)
        self.sourceLabel.setObjectName(u"sourceLabel")

        self.form.setWidget(0, QFormLayout.ItemRole.LabelRole, self.sourceLabel)

        self.sourceRow = QHBoxLayout()
        self.sourceRow.setObjectName(u"sourceRow")
        self.source = QLineEdit(SinglePage)
        self.source.setObjectName(u"source")
        self.source.setReadOnly(True)

        self.sourceRow.addWidget(self.source)

        self.chooseFile = QPushButton(SinglePage)
        self.chooseFile.setObjectName(u"chooseFile")

        self.sourceRow.addWidget(self.chooseFile)

        self.chooseFolder = QPushButton(SinglePage)
        self.chooseFolder.setObjectName(u"chooseFolder")

        self.sourceRow.addWidget(self.chooseFolder)

        self.paste = QPushButton(SinglePage)
        self.paste.setObjectName(u"paste")

        self.sourceRow.addWidget(self.paste)


        self.form.setLayout(0, QFormLayout.ItemRole.FieldRole, self.sourceRow)

        self.modeLabel = QLabel(SinglePage)
        self.modeLabel.setObjectName(u"modeLabel")

        self.form.setWidget(1, QFormLayout.ItemRole.LabelRole, self.modeLabel)

        self.mode = QComboBox(SinglePage)
        self.mode.setObjectName(u"mode")

        self.form.setWidget(1, QFormLayout.ItemRole.FieldRole, self.mode)

        self.destinationLabel = QLabel(SinglePage)
        self.destinationLabel.setObjectName(u"destinationLabel")

        self.form.setWidget(2, QFormLayout.ItemRole.LabelRole, self.destinationLabel)

        self.destination = DirectoryPicker(SinglePage)
        self.destination.setObjectName(u"destination")

        self.form.setWidget(2, QFormLayout.ItemRole.FieldRole, self.destination)

        self.nameLabel = QLabel(SinglePage)
        self.nameLabel.setObjectName(u"nameLabel")

        self.form.setWidget(3, QFormLayout.ItemRole.LabelRole, self.nameLabel)

        self.linkName = QLineEdit(SinglePage)
        self.linkName.setObjectName(u"linkName")

        self.form.setWidget(3, QFormLayout.ItemRole.FieldRole, self.linkName)

        self.typeLabel = QLabel(SinglePage)
        self.typeLabel.setObjectName(u"typeLabel")

        self.form.setWidget(4, QFormLayout.ItemRole.LabelRole, self.typeLabel)

        self.linkType = QComboBox(SinglePage)
        self.linkType.setObjectName(u"linkType")

        self.form.setWidget(4, QFormLayout.ItemRole.FieldRole, self.linkType)

        self.folderTypeLabel = QLabel(SinglePage)
        self.folderTypeLabel.setObjectName(u"folderTypeLabel")

        self.form.setWidget(5, QFormLayout.ItemRole.LabelRole, self.folderTypeLabel)

        self.folderType = QComboBox(SinglePage)
        self.folderType.setObjectName(u"folderType")

        self.form.setWidget(5, QFormLayout.ItemRole.FieldRole, self.folderType)


        self.pageLayout.addLayout(self.form)

        self.actions = QHBoxLayout()
        self.actions.setObjectName(u"actions")
        self.pathModeLabel = QLabel(SinglePage)
        self.pathModeLabel.setObjectName(u"pathModeLabel")

        self.actions.addWidget(self.pathModeLabel)

        self.pathMode = QComboBox(SinglePage)
        self.pathMode.setObjectName(u"pathMode")

        self.actions.addWidget(self.pathMode)

        self.openOutput = QCheckBox(SinglePage)
        self.openOutput.setObjectName(u"openOutput")

        self.actions.addWidget(self.openOutput)

        self.create = QPushButton(SinglePage)
        self.create.setObjectName(u"create")

        self.actions.addWidget(self.create)


        self.pageLayout.addLayout(self.actions)

        self.result = QLabel(SinglePage)
        self.result.setObjectName(u"result")
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.pageLayout.addWidget(self.result)

        self.creationResults = QTableView(SinglePage)
        self.creationResults.setObjectName(u"creationResults")

        self.pageLayout.addWidget(self.creationResults)

        self.bottomSpace = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.pageLayout.addItem(self.bottomSpace)


        self.retranslateUi(SinglePage)

        QMetaObject.connectSlotsByName(SinglePage)
    # setupUi

    def retranslateUi(self, SinglePage):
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

