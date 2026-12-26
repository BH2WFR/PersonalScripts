# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'window.ui'
##
## Created by: Qt User Interface Compiler version 6.8.3
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QAction, QBrush, QColor, QConicalGradient,
    QCursor, QFont, QFontDatabase, QGradient,
    QIcon, QImage, QKeySequence, QLinearGradient,
    QPainter, QPalette, QPixmap, QRadialGradient,
    QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QPushButton,
    QSizePolicy, QSpacerItem, QTabWidget, QTableWidget,
    QTableWidgetItem, QToolBar, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget)

class Ui_LauncherWindow(object):
    def setupUi(self, LauncherWindow):
        if not LauncherWindow.objectName():
            LauncherWindow.setObjectName(u"LauncherWindow")
        LauncherWindow.resize(812, 629)
        LauncherWindow.setMinimumSize(QSize(550, 450))
        self.refresh = QAction(LauncherWindow)
        self.refresh.setObjectName(u"refresh")
        self.reload = QAction(LauncherWindow)
        self.reload.setObjectName(u"reload")
        self.installShortcut = QAction(LauncherWindow)
        self.installShortcut.setObjectName(u"installShortcut")
        self.terminal = QAction(LauncherWindow)
        self.terminal.setObjectName(u"terminal")
        self.terminal.setCheckable(True)
        self.centralwidget = QWidget(LauncherWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        self.mainLayout = QVBoxLayout(self.centralwidget)
        self.mainLayout.setObjectName(u"mainLayout")
        self.categories = QTabWidget(self.centralwidget)
        self.categories.setObjectName(u"categories")
        self.allTools = QWidget()
        self.allTools.setObjectName(u"allTools")
        self.allLayout = QVBoxLayout(self.allTools)
        self.allLayout.setObjectName(u"allLayout")
        self.toolTree = QTreeWidget(self.allTools)
        self.toolTree.setObjectName(u"toolTree")
        self.toolTree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.toolTree.setAlternatingRowColors(True)
        self.toolTree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.toolTree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.toolTree.setUniformRowHeights(True)

        self.allLayout.addWidget(self.toolTree)

        self.tools = QTableWidget(self.allTools)
        if (self.tools.columnCount() < 4):
            self.tools.setColumnCount(4)
        __qtablewidgetitem = QTableWidgetItem()
        self.tools.setHorizontalHeaderItem(0, __qtablewidgetitem)
        __qtablewidgetitem1 = QTableWidgetItem()
        self.tools.setHorizontalHeaderItem(1, __qtablewidgetitem1)
        __qtablewidgetitem2 = QTableWidgetItem()
        self.tools.setHorizontalHeaderItem(2, __qtablewidgetitem2)
        __qtablewidgetitem3 = QTableWidgetItem()
        self.tools.setHorizontalHeaderItem(3, __qtablewidgetitem3)
        self.tools.setObjectName(u"tools")
        self.tools.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tools.setAlternatingRowColors(True)
        self.tools.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tools.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tools.setShowGrid(False)
        self.tools.setWordWrap(False)
        self.tools.verticalHeader().setVisible(False)

        self.allLayout.addWidget(self.tools)

        self.categories.addTab(self.allTools, "")

        self.mainLayout.addWidget(self.categories)

        self.argumentLayout = QHBoxLayout()
        self.argumentLayout.setObjectName(u"argumentLayout")
        self.argsLabel = QLabel(self.centralwidget)
        self.argsLabel.setObjectName(u"argsLabel")

        self.argumentLayout.addWidget(self.argsLabel)

        self.arguments = QLineEdit(self.centralwidget)
        self.arguments.setObjectName(u"arguments")
        self.arguments.setClearButtonEnabled(True)

        self.argumentLayout.addWidget(self.arguments)


        self.mainLayout.addLayout(self.argumentLayout)

        self.actionsLayout = QHBoxLayout()
        self.actionsLayout.setObjectName(u"actionsLayout")
        self.exitButton = QPushButton(self.centralwidget)
        self.exitButton.setObjectName(u"exitButton")
        self.exitButton.setMinimumSize(QSize(80, 0))

        self.actionsLayout.addWidget(self.exitButton)

        self.actionsSpacer = QSpacerItem(20, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.actionsLayout.addItem(self.actionsSpacer)

        self.runAlternate = QPushButton(self.centralwidget)
        self.runAlternate.setObjectName(u"runAlternate")
        self.runAlternate.setMinimumSize(QSize(100, 0))

        self.actionsLayout.addWidget(self.runAlternate)

        self.run = QPushButton(self.centralwidget)
        self.run.setObjectName(u"run")
        self.run.setMinimumSize(QSize(100, 0))

        self.actionsLayout.addWidget(self.run)


        self.mainLayout.addLayout(self.actionsLayout)

        LauncherWindow.setCentralWidget(self.centralwidget)
        self.launcherToolbar = QToolBar(LauncherWindow)
        self.launcherToolbar.setObjectName(u"launcherToolbar")
        self.launcherToolbar.setMovable(False)
        self.launcherToolbar.setFloatable(False)
        LauncherWindow.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.launcherToolbar)
#if QT_CONFIG(shortcut)
        self.argsLabel.setBuddy(self.arguments)
#endif // QT_CONFIG(shortcut)

        self.retranslateUi(LauncherWindow)

        QMetaObject.connectSlotsByName(LauncherWindow)
    # setupUi

    def retranslateUi(self, LauncherWindow):
        LauncherWindow.setWindowTitle(QCoreApplication.translate("LauncherWindow", u"PersonalScripts Launcher", None))
        self.refresh.setText(QCoreApplication.translate("LauncherWindow", u"Refresh", None))
        self.reload.setText(QCoreApplication.translate("LauncherWindow", u"Reload Elevated", None))
        self.installShortcut.setText(QCoreApplication.translate("LauncherWindow", u"Install Shortcut", None))
        self.terminal.setText(QCoreApplication.translate("LauncherWindow", u"Prefer Windows Terminal", None))
        ___qtreewidgetitem = self.toolTree.headerItem()
        ___qtreewidgetitem.setText(2, QCoreApplication.translate("LauncherWindow", u"Elevation", None));
        ___qtreewidgetitem.setText(1, QCoreApplication.translate("LauncherWindow", u"Type", None));
        ___qtreewidgetitem.setText(0, QCoreApplication.translate("LauncherWindow", u"Tool", None));
        ___qtablewidgetitem = self.tools.horizontalHeaderItem(0)
        ___qtablewidgetitem.setText(QCoreApplication.translate("LauncherWindow", u"Category", None));
        ___qtablewidgetitem1 = self.tools.horizontalHeaderItem(1)
        ___qtablewidgetitem1.setText(QCoreApplication.translate("LauncherWindow", u"Tool", None));
        ___qtablewidgetitem2 = self.tools.horizontalHeaderItem(2)
        ___qtablewidgetitem2.setText(QCoreApplication.translate("LauncherWindow", u"Type", None));
        ___qtablewidgetitem3 = self.tools.horizontalHeaderItem(3)
        ___qtablewidgetitem3.setText(QCoreApplication.translate("LauncherWindow", u"Elevation", None));
        self.categories.setTabText(self.categories.indexOf(self.allTools), QCoreApplication.translate("LauncherWindow", u"All", None))
        self.argsLabel.setText(QCoreApplication.translate("LauncherWindow", u"Arguments", None))
        self.exitButton.setText(QCoreApplication.translate("LauncherWindow", u"Exit", None))
        self.runAlternate.setText(QCoreApplication.translate("LauncherWindow", u"Run Elevated", None))
        self.run.setText(QCoreApplication.translate("LauncherWindow", u"Run", None))
        self.launcherToolbar.setWindowTitle(QCoreApplication.translate("LauncherWindow", u"Launcher", None))
    # retranslateUi

