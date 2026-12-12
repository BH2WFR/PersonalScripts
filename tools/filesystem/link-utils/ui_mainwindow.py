# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'mainwindow.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QMainWindow,
    QProgressBar, QPushButton, QSizePolicy, QStatusBar,
    QTabWidget, QTableView, QVBoxLayout, QWidget)

from filesystem_widgets.paths import (DirectoryPicker, PathList)

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(850, 650)
        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        self.mainLayout = QVBoxLayout(self.centralwidget)
        self.mainLayout.setObjectName(u"mainLayout")
        self.mainLayout.setContentsMargins(5, 6, -1, -1)
        self.tabs = QTabWidget(self.centralwidget)
        self.tabs.setObjectName(u"tabs")
        self.createPage = QWidget()
        self.createPage.setObjectName(u"createPage")
        self.createLayout = QVBoxLayout(self.createPage)
        self.createLayout.setObjectName(u"createLayout")
        self.createLayout.setContentsMargins(6, 3, 6, 6)
        self.sourcesBar = QHBoxLayout()
        self.sourcesBar.setSpacing(6)
        self.sourcesBar.setObjectName(u"sourcesBar")
        self.addFolders = QPushButton(self.createPage)
        self.addFolders.setObjectName(u"addFolders")

        self.sourcesBar.addWidget(self.addFolders)

        self.addFiles = QPushButton(self.createPage)
        self.addFiles.setObjectName(u"addFiles")

        self.sourcesBar.addWidget(self.addFiles)

        self.pastePaths = QPushButton(self.createPage)
        self.pastePaths.setObjectName(u"pastePaths")

        self.sourcesBar.addWidget(self.pastePaths)

        self.enterPaths = QPushButton(self.createPage)
        self.enterPaths.setObjectName(u"enterPaths")

        self.sourcesBar.addWidget(self.enterPaths)

        self.removeSources = QPushButton(self.createPage)
        self.removeSources.setObjectName(u"removeSources")

        self.sourcesBar.addWidget(self.removeSources)

        self.deduplicateSources = QCheckBox(self.createPage)
        self.deduplicateSources.setObjectName(u"deduplicateSources")

        self.sourcesBar.addWidget(self.deduplicateSources)


        self.createLayout.addLayout(self.sourcesBar)

        self.sourcesRow = QHBoxLayout()
        self.sourcesRow.setObjectName(u"sourcesRow")
        self.folderGroup = QGroupBox(self.createPage)
        self.folderGroup.setObjectName(u"folderGroup")
        self.folderLayout = QVBoxLayout(self.folderGroup)
        self.folderLayout.setSpacing(4)
        self.folderLayout.setObjectName(u"folderLayout")
        self.folderLayout.setContentsMargins(3, 3, 3, 3)
        self.folderList = PathList(self.folderGroup)
        self.folderList.setObjectName(u"folderList")

        self.folderLayout.addWidget(self.folderList)

        self.folderTypeRow = QHBoxLayout()
        self.folderTypeRow.setObjectName(u"folderTypeRow")
        self.folderTypeLabel = QLabel(self.folderGroup)
        self.folderTypeLabel.setObjectName(u"folderTypeLabel")

        self.folderTypeRow.addWidget(self.folderTypeLabel)

        self.folderType = QComboBox(self.folderGroup)
        self.folderType.setObjectName(u"folderType")

        self.folderTypeRow.addWidget(self.folderType)


        self.folderLayout.addLayout(self.folderTypeRow)


        self.sourcesRow.addWidget(self.folderGroup)

        self.fileGroup = QGroupBox(self.createPage)
        self.fileGroup.setObjectName(u"fileGroup")
        self.fileLayout = QVBoxLayout(self.fileGroup)
        self.fileLayout.setSpacing(4)
        self.fileLayout.setObjectName(u"fileLayout")
        self.fileLayout.setContentsMargins(3, -1, 3, 3)
        self.fileList = PathList(self.fileGroup)
        self.fileList.setObjectName(u"fileList")

        self.fileLayout.addWidget(self.fileList)

        self.fileTypeRow = QHBoxLayout()
        self.fileTypeRow.setObjectName(u"fileTypeRow")
        self.fileTypeLabel = QLabel(self.fileGroup)
        self.fileTypeLabel.setObjectName(u"fileTypeLabel")

        self.fileTypeRow.addWidget(self.fileTypeLabel)

        self.fileType = QComboBox(self.fileGroup)
        self.fileType.setObjectName(u"fileType")

        self.fileTypeRow.addWidget(self.fileType)


        self.fileLayout.addLayout(self.fileTypeRow)


        self.sourcesRow.addWidget(self.fileGroup)


        self.createLayout.addLayout(self.sourcesRow)

        self.operationGroup = QGroupBox(self.createPage)
        self.operationGroup.setObjectName(u"operationGroup")
        self.operationLayout = QVBoxLayout(self.operationGroup)
        self.operationLayout.setSpacing(5)
        self.operationLayout.setObjectName(u"operationLayout")
        self.operationLayout.setContentsMargins(5, 3, 5, 3)
        self.destinationRow = QHBoxLayout()
        self.destinationRow.setObjectName(u"destinationRow")
        self.destLabel = QLabel(self.operationGroup)
        self.destLabel.setObjectName(u"destLabel")

        self.destinationRow.addWidget(self.destLabel)

        self.destination = DirectoryPicker(self.operationGroup)
        self.destination.setObjectName(u"destination")

        self.destinationRow.addWidget(self.destination)


        self.operationLayout.addLayout(self.destinationRow)

        self.createActions = QHBoxLayout()
        self.createActions.setSpacing(6)
        self.createActions.setObjectName(u"createActions")
        self.pathModeLabel = QLabel(self.operationGroup)
        self.pathModeLabel.setObjectName(u"pathModeLabel")

        self.createActions.addWidget(self.pathModeLabel)

        self.pathMode = QComboBox(self.operationGroup)
        self.pathMode.setObjectName(u"pathMode")

        self.createActions.addWidget(self.pathMode)

        self.openOutput = QCheckBox(self.operationGroup)
        self.openOutput.setObjectName(u"openOutput")

        self.createActions.addWidget(self.openOutput)

        self.create = QPushButton(self.operationGroup)
        self.create.setObjectName(u"create")

        self.createActions.addWidget(self.create)


        self.operationLayout.addLayout(self.createActions)


        self.createLayout.addWidget(self.operationGroup)

        self.creationResults = QTableView(self.createPage)
        self.creationResults.setObjectName(u"creationResults")

        self.createLayout.addWidget(self.creationResults)

        self.tabs.addTab(self.createPage, "")

        self.mainLayout.addWidget(self.tabs)

        self.progress = QProgressBar(self.centralwidget)
        self.progress.setObjectName(u"progress")
        self.progress.setValue(0)

        self.mainLayout.addWidget(self.progress)

        MainWindow.setCentralWidget(self.centralwidget)
        self.statusbar = QStatusBar(MainWindow)
        self.statusbar.setObjectName(u"statusbar")
        MainWindow.setStatusBar(self.statusbar)

        self.retranslateUi(MainWindow)

        QMetaObject.connectSlotsByName(MainWindow)
    # setupUi

    def retranslateUi(self, MainWindow):
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"Link Utilities", None))
        self.addFolders.setText(QCoreApplication.translate("MainWindow", u"Add folder\u2026", None))
        self.addFiles.setText(QCoreApplication.translate("MainWindow", u"Add files\u2026", None))
        self.pastePaths.setText(QCoreApplication.translate("MainWindow", u"Paste paths", None))
        self.enterPaths.setText(QCoreApplication.translate("MainWindow", u"Enter paths\u2026", None))
        self.removeSources.setText(QCoreApplication.translate("MainWindow", u"Remove selected", None))
#if QT_CONFIG(tooltip)
        self.deduplicateSources.setToolTip(QCoreApplication.translate("MainWindow", u"Keep the first occurrence of each path in the current lists and future additions.", None))
#endif // QT_CONFIG(tooltip)
        self.deduplicateSources.setText(QCoreApplication.translate("MainWindow", u"Deduplicate sources", None))
        self.folderGroup.setTitle(QCoreApplication.translate("MainWindow", u"Folders", None))
        self.folderTypeLabel.setText(QCoreApplication.translate("MainWindow", u"Link type", None))
        self.fileGroup.setTitle(QCoreApplication.translate("MainWindow", u"Files", None))
        self.fileTypeLabel.setText(QCoreApplication.translate("MainWindow", u"Link type", None))
        self.operationGroup.setTitle(QCoreApplication.translate("MainWindow", u"Operation", None))
        self.destLabel.setText(QCoreApplication.translate("MainWindow", u"Create links in", None))
        self.pathModeLabel.setText(QCoreApplication.translate("MainWindow", u"Target path", None))
        self.openOutput.setText(QCoreApplication.translate("MainWindow", u"Open output folder after creation", None))
        self.create.setText(QCoreApplication.translate("MainWindow", u"Create links\u2026", None))
        self.tabs.setTabText(self.tabs.indexOf(self.createPage), QCoreApplication.translate("MainWindow", u"Create Links (Multiple)", None))
    # retranslateUi

