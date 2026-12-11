"""Native playback, seeking and peak metering for disk and in-memory takes."""

import math
import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QFile, QIODevice, QObject, QTimer, QUrl
from PySide6.QtMultimedia import QAudioBuffer, QAudioBufferOutput, QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QStyle

from .audio import PCM
from .capture import FORMATS
from .ui_recorder import Ui_Recorder


def elapsed(ms: int) -> str:
    minutes, seconds = divmod(ms // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


class Playback(QObject):
    def __init__(self, ui: Ui_Recorder, parent: QObject) -> None:
        super().__init__(parent)
        self.ui = ui
        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.buffer_output = QAudioBufferOutput(self)
        self.player.setAudioOutput(self.output)
        self.player.setAudioBufferOutput(self.buffer_output)
        self.buffer_output.audioBufferReceived.connect(self._audio)
        self.buffer: QIODevice | None = None
        self.peaks = (0., 0.)
        self.clips = [0., 0.]
        self.stereo = True
        self.timer = QTimer(self)
        self.timer.setInterval(75)
        self.timer.timeout.connect(self._paint)
        self.timer.start()
        ui.volume.setRange(0, 100)
        ui.volume.valueChanged.connect(self._volume)
        ui.volume.setValue(100)
        self._play_icon = ui.play.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay)
        self._pause_icon = ui.play.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause)
        ui.play.setIcon(self._play_icon)
        ui.play.clicked.connect(self.toggle)
        ui.seek.sliderMoved.connect(self.player.setPosition)
        self.player.positionChanged.connect(self._position)
        self.player.durationChanged.connect(self._duration)
        self.player.playbackStateChanged.connect(self._state)
        self.player.errorOccurred.connect(lambda: ui.status.setText(self.player.errorString()))
        self._paint()

    def reset_levels(self) -> None:
        """Clear held peaks and full-scale indicators when switching inputs."""
        self.peaks = (0., 0.)
        self.clips = [0., 0.]
        self._paint()

    def levels(self, pcm: PCM, data: bytes | memoryview, gain: float = 1.) -> None:
        if not data:
            return
        peaks = pcm.peaks(data)
        self.stereo = len(peaks) > 1
        values = (peaks[0] * gain, peaks[1] * gain if self.stereo else 0.)
        self.peaks = (max(self.peaks[0], values[0]), max(self.peaks[1], values[1]))
        for i, value in enumerate(values):
            if value >= 0.9999:
                self.clips[i] = time.monotonic() + 1.

    def _paint(self) -> None:
        for i, (bar, value) in enumerate(zip((self.ui.left, self.ui.right), self.peaks)):
            db = 20 * math.log10(value) if value > 0 else -math.inf
            bar.setValue(round(max(0., min(100., (db + 60) * 100 / 60))))
            label = "Full scale" if self.clips[i] > time.monotonic() else (
                f"{db:.1f} dBFS" if value > 0 else "Silent")
            bar.setFormat(label if i == 0 or self.stereo else "—")
        self.ui.leftLabel.setText("L" if self.stereo else "Mono")
        self.peaks = (0., 0.)

    def _audio(self, buffer: QAudioBuffer) -> None:
        if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            return
        fmt = buffer.format()
        if buffer.isValid() and buffer.frameCount() and fmt.sampleFormat() in FORMATS:
            data = memoryview(buffer.constData()).cast("B")[:buffer.byteCount()]
            self.levels(PCM(fmt.sampleRate(), fmt.channelCount(), FORMATS[fmt.sampleFormat()]),
                        data, self.output.volume())

    def _volume(self, value: int) -> None:
        self.output.setVolume(value / 100)
        self.ui.volumeText.setText(f"{value}%")

    def _position(self, ms: int) -> None:
        if not self.ui.seek.isSliderDown():
            self.ui.seek.setValue(ms)
        self.ui.position.setText(f"{elapsed(ms)} / {elapsed(self.player.duration())}")

    def _duration(self, ms: int) -> None:
        self.ui.seek.setRange(0, ms)
        self._position(self.player.position())

    def _state(self) -> None:
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.ui.play.setText("Pause" if playing else "Play")
        self.ui.play.setIcon(self._pause_icon if playing else self._play_icon)

    def toggle(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def load(self, take: Path | QByteArray | None) -> None:
        self.player.stop()
        self.player.setSource(QUrl())
        if self.buffer is not None:
            self.buffer.close()
            self.buffer.deleteLater()
            self.buffer = None
        if isinstance(take, Path):
            file = QFile(str(take), self)
            if not file.open(QIODevice.OpenModeFlag.ReadOnly):
                self.ui.status.setText(file.errorString())
                file.deleteLater()
                return
            self.buffer = file
            self.player.setSourceDevice(file, QUrl.fromLocalFile(str(take)))
        elif isinstance(take, QByteArray):
            self.buffer = QBuffer(self)
            self.buffer.setData(take)
            self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            self.player.setSourceDevice(self.buffer, QUrl("memory.wav"))
