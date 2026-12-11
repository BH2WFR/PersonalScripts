# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'recorder.ui'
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
from PySide6.QtWidgets import (QApplication, QComboBox, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QSizePolicy, QSlider, QVBoxLayout, QWidget)

class Ui_Recorder(object):
    def setupUi(self, Recorder):
        if not Recorder.objectName():
            Recorder.setObjectName(u"Recorder")
        self.mainLayout = QVBoxLayout(Recorder)
        self.mainLayout.setObjectName(u"mainLayout")
        self.setup = QGroupBox(Recorder)
        self.setup.setObjectName(u"setup")
        self.setupLayout = QGridLayout(self.setup)
        self.setupLayout.setObjectName(u"setupLayout")
        self.sourceLabel = QLabel(self.setup)
        self.sourceLabel.setObjectName(u"sourceLabel")

        self.setupLayout.addWidget(self.sourceLabel, 0, 0, 1, 1)

        self.source = QComboBox(self.setup)
        self.source.setObjectName(u"source")

        self.setupLayout.addWidget(self.source, 0, 1, 1, 1)

        self.deviceLabel = QLabel(self.setup)
        self.deviceLabel.setObjectName(u"deviceLabel")

        self.setupLayout.addWidget(self.deviceLabel, 0, 2, 1, 1)

        self.devices = QHBoxLayout()
        self.devices.setObjectName(u"devices")
        self.device = QComboBox(self.setup)
        self.device.setObjectName(u"device")

        self.devices.addWidget(self.device)

        self.refresh = QPushButton(self.setup)
        self.refresh.setObjectName(u"refresh")

        self.devices.addWidget(self.refresh)


        self.setupLayout.addLayout(self.devices, 0, 3, 1, 1)

        self.storageLabel = QLabel(self.setup)
        self.storageLabel.setObjectName(u"storageLabel")

        self.setupLayout.addWidget(self.storageLabel, 1, 0, 1, 1)

        self.storage = QComboBox(self.setup)
        self.storage.setObjectName(u"storage")

        self.setupLayout.addWidget(self.storage, 1, 1, 1, 1)

        self.formatLabel = QLabel(self.setup)
        self.formatLabel.setObjectName(u"formatLabel")

        self.setupLayout.addWidget(self.formatLabel, 1, 2, 1, 1)

        self.format = QComboBox(self.setup)
        self.format.setObjectName(u"format")

        self.setupLayout.addWidget(self.format, 1, 3, 1, 1)

        self.rateLabel = QLabel(self.setup)
        self.rateLabel.setObjectName(u"rateLabel")

        self.setupLayout.addWidget(self.rateLabel, 2, 0, 1, 1)

        self.rate = QComboBox(self.setup)
        self.rate.setObjectName(u"rate")

        self.setupLayout.addWidget(self.rate, 2, 1, 1, 1)

        self.channelsLabel = QLabel(self.setup)
        self.channelsLabel.setObjectName(u"channelsLabel")

        self.setupLayout.addWidget(self.channelsLabel, 2, 2, 1, 1)

        self.channels = QComboBox(self.setup)
        self.channels.setObjectName(u"channels")

        self.setupLayout.addWidget(self.channels, 2, 3, 1, 1)

        self.depthLabel = QLabel(self.setup)
        self.depthLabel.setObjectName(u"depthLabel")

        self.setupLayout.addWidget(self.depthLabel, 3, 0, 1, 1)

        self.depth = QComboBox(self.setup)
        self.depth.setObjectName(u"depth")

        self.setupLayout.addWidget(self.depth, 3, 1, 1, 1)

        self.bitrateLabel = QLabel(self.setup)
        self.bitrateLabel.setObjectName(u"bitrateLabel")

        self.setupLayout.addWidget(self.bitrateLabel, 3, 2, 1, 1)

        self.bitrate = QComboBox(self.setup)
        self.bitrate.setObjectName(u"bitrate")

        self.setupLayout.addWidget(self.bitrate, 3, 3, 1, 1)

        self.destinationLayout = QHBoxLayout()
        self.destinationLayout.setObjectName(u"destinationLayout")
        self.destination = QLabel(self.setup)
        self.destination.setObjectName(u"destination")

        self.destinationLayout.addWidget(self.destination)

        self.browse = QPushButton(self.setup)
        self.browse.setObjectName(u"browse")

        self.destinationLayout.addWidget(self.browse)


        self.setupLayout.addLayout(self.destinationLayout, 4, 0, 1, 4)


        self.mainLayout.addWidget(self.setup)

        self.statusLayout = QHBoxLayout()
        self.statusLayout.setObjectName(u"statusLayout")
        self.status = QLabel(Recorder)
        self.status.setObjectName(u"status")

        self.statusLayout.addWidget(self.status)

        self.time = QLabel(Recorder)
        self.time.setObjectName(u"time")

        self.statusLayout.addWidget(self.time)


        self.mainLayout.addLayout(self.statusLayout)

        self.meterLayout = QGridLayout()
        self.meterLayout.setObjectName(u"meterLayout")
        self.leftLabel = QLabel(Recorder)
        self.leftLabel.setObjectName(u"leftLabel")

        self.meterLayout.addWidget(self.leftLabel, 0, 0, 1, 1)

        self.left = QProgressBar(Recorder)
        self.left.setObjectName(u"left")
        self.left.setValue(0)

        self.meterLayout.addWidget(self.left, 0, 1, 1, 1)

        self.rightLabel = QLabel(Recorder)
        self.rightLabel.setObjectName(u"rightLabel")

        self.meterLayout.addWidget(self.rightLabel, 1, 0, 1, 1)

        self.right = QProgressBar(Recorder)
        self.right.setObjectName(u"right")
        self.right.setValue(0)

        self.meterLayout.addWidget(self.right, 1, 1, 1, 1)


        self.mainLayout.addLayout(self.meterLayout)

        self.recordControls = QHBoxLayout()
        self.recordControls.setObjectName(u"recordControls")
        self.testInput = QPushButton(Recorder)
        self.testInput.setObjectName(u"testInput")

        self.recordControls.addWidget(self.testInput)

        self.record = QPushButton(Recorder)
        self.record.setObjectName(u"record")

        self.recordControls.addWidget(self.record)

        self.pause = QPushButton(Recorder)
        self.pause.setObjectName(u"pause")

        self.recordControls.addWidget(self.pause)

        self.stop = QPushButton(Recorder)
        self.stop.setObjectName(u"stop")

        self.recordControls.addWidget(self.stop)

        self.restart = QPushButton(Recorder)
        self.restart.setObjectName(u"restart")

        self.recordControls.addWidget(self.restart)

        self.discard = QPushButton(Recorder)
        self.discard.setObjectName(u"discard")

        self.recordControls.addWidget(self.discard)


        self.mainLayout.addLayout(self.recordControls)

        self.playback = QGroupBox(Recorder)
        self.playback.setObjectName(u"playback")
        self.playerLayout = QVBoxLayout(self.playback)
        self.playerLayout.setObjectName(u"playerLayout")
        self.seekLayout = QHBoxLayout()
        self.seekLayout.setObjectName(u"seekLayout")
        self.play = QPushButton(self.playback)
        self.play.setObjectName(u"play")

        self.seekLayout.addWidget(self.play)

        self.seek = QSlider(self.playback)
        self.seek.setObjectName(u"seek")
        self.seek.setOrientation(Qt.Horizontal)

        self.seekLayout.addWidget(self.seek)

        self.position = QLabel(self.playback)
        self.position.setObjectName(u"position")

        self.seekLayout.addWidget(self.position)


        self.playerLayout.addLayout(self.seekLayout)

        self.volumeLayout = QHBoxLayout()
        self.volumeLayout.setObjectName(u"volumeLayout")
        self.volumeLabel = QLabel(self.playback)
        self.volumeLabel.setObjectName(u"volumeLabel")

        self.volumeLayout.addWidget(self.volumeLabel)

        self.volume = QSlider(self.playback)
        self.volume.setObjectName(u"volume")
        self.volume.setOrientation(Qt.Horizontal)

        self.volumeLayout.addWidget(self.volume)

        self.volumeText = QLabel(self.playback)
        self.volumeText.setObjectName(u"volumeText")

        self.volumeLayout.addWidget(self.volumeText)

        self.save = QPushButton(self.playback)
        self.save.setObjectName(u"save")

        self.volumeLayout.addWidget(self.save)


        self.playerLayout.addLayout(self.volumeLayout)


        self.mainLayout.addWidget(self.playback)


        self.retranslateUi(Recorder)

        QMetaObject.connectSlotsByName(Recorder)
    # setupUi

    def retranslateUi(self, Recorder):
        Recorder.setWindowTitle(QCoreApplication.translate("Recorder", u"Audio Recorder", None))
        self.setup.setTitle(QCoreApplication.translate("Recorder", u"Recording setup", None))
        self.sourceLabel.setText(QCoreApplication.translate("Recorder", u"Source", None))
        self.deviceLabel.setText(QCoreApplication.translate("Recorder", u"Device", None))
        self.refresh.setText(QCoreApplication.translate("Recorder", u"Refresh", None))
        self.storageLabel.setText(QCoreApplication.translate("Recorder", u"Storage", None))
        self.formatLabel.setText(QCoreApplication.translate("Recorder", u"Format", None))
        self.rateLabel.setText(QCoreApplication.translate("Recorder", u"Sample rate", None))
        self.channelsLabel.setText(QCoreApplication.translate("Recorder", u"Channels", None))
        self.depthLabel.setText(QCoreApplication.translate("Recorder", u"PCM depth", None))
        self.bitrateLabel.setText(QCoreApplication.translate("Recorder", u"MP3 bitrate", None))
        self.destination.setText(QCoreApplication.translate("Recorder", u"Choose a destination before recording.", None))
        self.browse.setText(QCoreApplication.translate("Recorder", u"Choose file\u2026", None))
        self.status.setText(QCoreApplication.translate("Recorder", u"Ready", None))
        self.time.setText(QCoreApplication.translate("Recorder", u"0:00.0", None))
        self.leftLabel.setText(QCoreApplication.translate("Recorder", u"L", None))
        self.left.setFormat(QCoreApplication.translate("Recorder", u"Silent", None))
        self.rightLabel.setText(QCoreApplication.translate("Recorder", u"R", None))
        self.right.setFormat(QCoreApplication.translate("Recorder", u"Silent", None))
        self.testInput.setText(QCoreApplication.translate("Recorder", u"Test", None))
#if QT_CONFIG(tooltip)
        self.testInput.setToolTip(QCoreApplication.translate("Recorder", u"Show live input levels. Click Stop to finish testing.", None))
#endif // QT_CONFIG(tooltip)
        self.record.setText(QCoreApplication.translate("Recorder", u"Record", None))
        self.pause.setText(QCoreApplication.translate("Recorder", u"Pause", None))
        self.stop.setText(QCoreApplication.translate("Recorder", u"Stop", None))
        self.restart.setText(QCoreApplication.translate("Recorder", u"Start over", None))
        self.discard.setText(QCoreApplication.translate("Recorder", u"Discard", None))
        self.playback.setTitle(QCoreApplication.translate("Recorder", u"Playback", None))
        self.play.setText(QCoreApplication.translate("Recorder", u"Play", None))
        self.position.setText(QCoreApplication.translate("Recorder", u"0:00 / 0:00", None))
        self.volumeLabel.setText(QCoreApplication.translate("Recorder", u"Volume", None))
        self.volumeText.setText(QCoreApplication.translate("Recorder", u"100%", None))
        self.save.setText(QCoreApplication.translate("Recorder", u"Save as\u2026", None))
    # retranslateUi

