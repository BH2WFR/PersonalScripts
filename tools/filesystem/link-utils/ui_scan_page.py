# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'scan_page.ui'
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
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QSizePolicy, QTableView,
    QVBoxLayout, QWidget)

from filesystem_widgets.paths import DirectoryPicker

class Ui_ScanPage(object):
    def setupUi(self, ScanPage):
        if not ScanPage.objectName():
            ScanPage.setObjectName(u"ScanPage")
        self.pageLayout = QVBoxLayout(ScanPage)
        self.pageLayout.setObjectName(u"pageLayout")
        self.scanRow = QHBoxLayout()
        self.scanRow.setObjectName(u"scanRow")
        self.rootLabel = QLabel(ScanPage)
        self.rootLabel.setObjectName(u"rootLabel")

        self.scanRow.addWidget(self.rootLabel)

        self.root = DirectoryPicker(ScanPage)
        self.root.setObjectName(u"root")

        self.scanRow.addWidget(self.root)

        self.scan = QPushButton(ScanPage)
        self.scan.setObjectName(u"scan")

        self.scanRow.addWidget(self.scan)


        self.pageLayout.addLayout(self.scanRow)

        self.filterRow = QHBoxLayout()
        self.filterRow.setObjectName(u"filterRow")
        self.filterLabel = QLabel(ScanPage)
        self.filterLabel.setObjectName(u"filterLabel")

        self.filterRow.addWidget(self.filterLabel)

        self.filter = QComboBox(ScanPage)
        self.filter.setObjectName(u"filter")

        self.filterRow.addWidget(self.filter)

        self.removeBroken = QPushButton(ScanPage)
        self.removeBroken.setObjectName(u"removeBroken")

        self.filterRow.addWidget(self.removeBroken)

        self.deleteAll = QPushButton(ScanPage)
        self.deleteAll.setObjectName(u"deleteAll")

        self.filterRow.addWidget(self.deleteAll)

        self.repair = QPushButton(ScanPage)
        self.repair.setObjectName(u"repair")

        self.filterRow.addWidget(self.repair)


        self.pageLayout.addLayout(self.filterRow)

        self.results = QTableView(ScanPage)
        self.results.setObjectName(u"results")

        self.pageLayout.addWidget(self.results)


        self.retranslateUi(ScanPage)

        QMetaObject.connectSlotsByName(ScanPage)
    # setupUi

    def retranslateUi(self, ScanPage):
        self.rootLabel.setText(QCoreApplication.translate("ScanPage", u"Scan directory", None))
        self.scan.setText(QCoreApplication.translate("ScanPage", u"Scan", None))
        self.filterLabel.setText(QCoreApplication.translate("ScanPage", u"Show", None))
        self.removeBroken.setText(QCoreApplication.translate("ScanPage", u"Delete broken links\u2026", None))
        self.deleteAll.setText(QCoreApplication.translate("ScanPage", u"Delete all links\u2026", None))
        self.repair.setText(QCoreApplication.translate("ScanPage", u"Repair link types\u2026", None))
        pass
    # retranslateUi

