# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'batch_window.ui'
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
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QProgressBar, QPushButton,
    QSizePolicy, QSpacerItem, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget)

from personal_pdf_tools.common.task_buttons import TaskControls

class Ui_BatchWindow(object):
    def setupUi(self, BatchWindow):
        if not BatchWindow.objectName():
            BatchWindow.setObjectName(u"BatchWindow")
        BatchWindow.resize(930, 480)
        self.mainLayout = QVBoxLayout(BatchWindow)
        self.mainLayout.setObjectName(u"mainLayout")
        self.fileActions = QHBoxLayout()
        self.fileActions.setObjectName(u"fileActions")
        self.add = QPushButton(BatchWindow)
        self.add.setObjectName(u"add")

        self.fileActions.addWidget(self.add)

        self.remove = QPushButton(BatchWindow)
        self.remove.setObjectName(u"remove")

        self.fileActions.addWidget(self.remove)

        self.remove_all = QPushButton(BatchWindow)
        self.remove_all.setObjectName(u"remove_all")

        self.fileActions.addWidget(self.remove_all)

        self.selectionSeparator = QFrame(BatchWindow)
        self.selectionSeparator.setObjectName(u"selectionSeparator")
        self.selectionSeparator.setFrameShape(QFrame.Shape.VLine)
        self.selectionSeparator.setFrameShadow(QFrame.Shadow.Sunken)

        self.fileActions.addWidget(self.selectionSeparator)

        self.select_all = QPushButton(BatchWindow)
        self.select_all.setObjectName(u"select_all")

        self.fileActions.addWidget(self.select_all)

        self.deselect_all = QPushButton(BatchWindow)
        self.deselect_all.setObjectName(u"deselect_all")

        self.fileActions.addWidget(self.deselect_all)

        self.fileSpacer = QSpacerItem(20, 10, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.fileActions.addItem(self.fileSpacer)

        self.scan = QPushButton(BatchWindow)
        self.scan.setObjectName(u"scan")

        self.fileActions.addWidget(self.scan)


        self.mainLayout.addLayout(self.fileActions)

        self.files = QTreeWidget(BatchWindow)
        self.files.setObjectName(u"files")
        self.files.setRootIsDecorated(False)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.files.setAlternatingRowColors(True)

        self.mainLayout.addWidget(self.files)

        self.options_slot = QWidget(BatchWindow)
        self.options_slot.setObjectName(u"options_slot")

        self.mainLayout.addWidget(self.options_slot)

        self.footer = QHBoxLayout()
        self.footer.setObjectName(u"footer")
        self.activity = QLabel(BatchWindow)
        self.activity.setObjectName(u"activity")

        self.footer.addWidget(self.activity)

        self.controls = TaskControls(BatchWindow)
        self.controls.setObjectName(u"controls")

        self.footer.addWidget(self.controls)

        self.progress = QProgressBar(BatchWindow)
        self.progress.setObjectName(u"progress")
        self.progress.setValue(0)

        self.footer.addWidget(self.progress)

        self.export_selected = QPushButton(BatchWindow)
        self.export_selected.setObjectName(u"export_selected")

        self.footer.addWidget(self.export_selected)

        self.export_all = QPushButton(BatchWindow)
        self.export_all.setObjectName(u"export_all")

        self.footer.addWidget(self.export_all)

        self.footer.setStretch(2, 1)

        self.mainLayout.addLayout(self.footer)


        self.retranslateUi(BatchWindow)

        QMetaObject.connectSlotsByName(BatchWindow)
    # setupUi

    def retranslateUi(self, BatchWindow):
        BatchWindow.setWindowTitle(QCoreApplication.translate("BatchWindow", u"PDF batch", None))
        self.add.setText(QCoreApplication.translate("BatchWindow", u"Add PDFs\u2026", None))
#if QT_CONFIG(tooltip)
        self.add.setToolTip(QCoreApplication.translate("BatchWindow", u"Open one or more PDF files. You can also drop files into the list.", None))
#endif // QT_CONFIG(tooltip)
        self.remove.setText(QCoreApplication.translate("BatchWindow", u"Remove", None))
#if QT_CONFIG(tooltip)
        self.remove.setToolTip(QCoreApplication.translate("BatchWindow", u"Remove selected files from the list.", None))
#endif // QT_CONFIG(tooltip)
        self.remove_all.setText(QCoreApplication.translate("BatchWindow", u"Remove all", None))
#if QT_CONFIG(tooltip)
        self.remove_all.setToolTip(QCoreApplication.translate("BatchWindow", u"Clear the file list.", None))
#endif // QT_CONFIG(tooltip)
        self.select_all.setText(QCoreApplication.translate("BatchWindow", u"Select all", None))
        self.deselect_all.setText(QCoreApplication.translate("BatchWindow", u"Deselect all", None))
        self.scan.setText(QCoreApplication.translate("BatchWindow", u"Scan", None))
#if QT_CONFIG(tooltip)
        self.scan.setToolTip(QCoreApplication.translate("BatchWindow", u"Scan the selected files, or all files if none are selected.", None))
#endif // QT_CONFIG(tooltip)
        ___qtreewidgetitem = self.files.headerItem()
        ___qtreewidgetitem.setText(3, QCoreApplication.translate("BatchWindow", u"Status", None));
        ___qtreewidgetitem.setText(2, QCoreApplication.translate("BatchWindow", u"Output size", None));
        ___qtreewidgetitem.setText(1, QCoreApplication.translate("BatchWindow", u"Original size", None));
        ___qtreewidgetitem.setText(0, QCoreApplication.translate("BatchWindow", u"File", None));
        self.activity.setText("")
#if QT_CONFIG(tooltip)
        self.progress.setToolTip(QCoreApplication.translate("BatchWindow", u"Progress of the current PDF processing stage.", None))
#endif // QT_CONFIG(tooltip)
        self.export_selected.setText(QCoreApplication.translate("BatchWindow", u"Process selected", None))
        self.export_all.setText(QCoreApplication.translate("BatchWindow", u"Process all", None))
#if QT_CONFIG(tooltip)
        self.export_all.setToolTip(QCoreApplication.translate("BatchWindow", u"Choose a destination and process every listed PDF.", None))
#endif // QT_CONFIG(tooltip)
    # retranslateUi

