"""Audio Recorder controls and recording lifecycle."""

import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtMultimedia import QMediaDevices

from utils import ConfigStore, Paths, System
from utils.macos_permissions import request_microphone
from utils.qt_styles import set_button_style
from utils.qt_widgets import configure_qt_application
from .audio import Encoder, HIDDEN_PROCESS, Settings, Target
from .capture import Capture, Source, devices, microphone_format
from .playback import Playback, elapsed
from .ui_recorder import Ui_Recorder

Box = QtWidgets.QMessageBox
Button = Box.StandardButton


class Recorder(QtWidgets.QWidget):
    def __init__(self, ffmpeg: str, mp3_available: bool = True) -> None:
        super().__init__()
        self.ui = u = Ui_Recorder()
        u.setupUi(self)
        set_button_style(u.save, "blue", tone="dark")
        set_button_style(u.pause, "orange", tone="light")
        set_button_style(u.stop, "red", tone="light")
        for button in (u.testInput, u.record):
            set_button_style(button, "green", tone="light")
        icons = QtWidgets.QStyle.StandardPixmap
        style = self.style()
        self._pause_icon = style.standardIcon(icons.SP_MediaPause)
        self._resume_icon = style.standardIcon(icons.SP_MediaPlay)
        self._microphone_icon = QtGui.QIcon.fromTheme(QtGui.QIcon.ThemeIcon.AudioInputMicrophone)
        self._volume_icon = style.standardIcon(icons.SP_MediaVolume)
        u.record.setIcon(QtGui.QIcon.fromTheme(QtGui.QIcon.ThemeIcon.MediaRecord))
        u.save.setIcon(QtGui.QIcon.fromTheme(QtGui.QIcon.ThemeIcon.DocumentSaveAs,
                                            style.standardIcon(icons.SP_DialogSaveButton)))
        for button, icon in ((u.stop, icons.SP_MediaStop), (u.refresh, icons.SP_BrowserReload),
                             (u.browse, icons.SP_DialogOpenButton), (u.restart, icons.SP_DialogResetButton),
                             (u.discard, icons.SP_TrashIcon)):
            button.setIcon(style.standardIcon(icon))
        self.ffmpeg = ffmpeg
        self.mp3_available = mp3_available
        self.playback = Playback(u, self)
        self.capture: Capture | None = None
        self._requesting_microphone = False
        self._on_microphone_granted: Callable[[], None] | None = None
        self.testing = False
        self.encoder: Encoder | None = None
        self.exporter: Encoder | None = None
        self.destination: Target | None = None
        self.file: Target | None = None
        self.memory: QtCore.QByteArray | None = None
        self.settings = Settings(48000, 2, 16, 192)
        self.unsaved = False
        self.paused = False
        self.frames = 0
        self.after_stop = ""
        self.after_save = ""
        self.failure = ""
        self.store = ConfigStore("audio-recorder.yaml")
        try:
            prefs = self.store.load()
        except (ValueError, OSError) as exc:
            prefs = {}
            QtCore.QTimer.singleShot(0, lambda msg=str(exc): self.report(msg))
        self.directory = Path(str(prefs.get("directory", "")))
        if not self.directory.is_absolute() or not self.directory.is_dir():
            self.directory = Path(QtCore.QStandardPaths.writableLocation(
                QtCore.QStandardPaths.StandardLocation.MusicLocation))
            if not self.directory.is_dir():
                self.directory = ConfigStore.user_home()
        u.source.addItems(["Microphone", "System audio"])
        u.storage.addItems(["Direct to file", "In memory"])
        u.format.addItems(["WAV", "MP3"] if mp3_available else ["WAV"])
        if not mp3_available:
            u.format.setToolTip("MP3 requires an FFmpeg build with the libmp3lame encoder.")
        u.format.setCurrentText(str(prefs.get("format", "MP3" if mp3_available else "WAV")))
        for bits in (16, 24, 32):
            u.depth.addItem(f"{bits}-bit", bits)
        for bitrate in (96, 128, 160, 192, 256, 320):
            u.bitrate.addItem(f"{bitrate} kbps", bitrate)
        u.bitrate.setCurrentIndex(3)
        u.source.currentIndexChanged.connect(self.refresh)
        u.refresh.clicked.connect(self._refresh_requested)
        u.device.currentIndexChanged.connect(self._device_changed)
        u.rate.currentIndexChanged.connect(self._update_channels)
        u.depth.currentIndexChanged.connect(self._update_channels)
        u.storage.currentIndexChanged.connect(self.sync)
        u.format.currentIndexChanged.connect(self._format_changed)
        u.browse.clicked.connect(self.browse)
        u.record.clicked.connect(self.record)
        u.testInput.clicked.connect(self.test_input)
        u.pause.clicked.connect(self.pause)
        u.stop.clicked.connect(self.stop)
        u.discard.clicked.connect(lambda: self.clear(False))
        u.restart.clicked.connect(lambda: self.clear(True))
        u.save.clicked.connect(self.save)
        self.media_devices = QMediaDevices(self)
        self.media_devices.audioInputsChanged.connect(partial(self._devices_changed, False))
        self.media_devices.audioOutputsChanged.connect(partial(self._devices_changed, True))
        self.clock = QtCore.QTimer(self)
        self.clock.setInterval(100)
        self.clock.timeout.connect(self._clock)
        self._format_changed()
        self.refresh()

    def report(self, message: str) -> None:
        Box.warning(self, "Audio Recorder", message)

    @property
    def direct(self) -> bool:
        return self.ui.storage.currentIndex() == 0

    def _devices_changed(self, system: bool) -> None:
        if system != (self.ui.source.currentIndex() == 1):
            return
        cap = self.capture
        if cap is None:
            if self.encoder is None:
                # A grant can itself notify QMediaDevices. Preserve the pending
                # click while its microphone is still present.
                selected = self.ui.device.currentData()
                if (self._on_microphone_granted is not None and isinstance(selected, Source)
                        and selected.device is not None
                        and any(d.id() == selected.device.id() for d in QMediaDevices.audioInputs())):
                    return
                self.refresh()
        elif cap.source.device is not None:
            if not any(d.id() == cap.source.device.id() for d in QMediaDevices.audioInputs()):
                self._failed("The selected microphone disconnected.")
        elif cap.source.command and sys.platform != "darwin":
            try:
                connected = devices(system)
            except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                self._failed(str(exc))
                return
            if not any(source.name == cap.source.name for source in connected):
                self._failed("The selected audio device disconnected.")

    def refresh(self) -> None:
        self._on_microphone_granted = None
        u = self.ui
        system_audio = u.source.currentIndex() == 1
        u.testInput.setIcon(self._volume_icon if system_audio else self._microphone_icon)
        previous = u.device.currentText()
        u.device.clear()
        try:
            sources = devices(system_audio)
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            u.status.setText(str(exc))
        else:
            default = 0
            for i, source in enumerate(sources):
                u.device.addItem(source.name, source)
                if source.default:
                    default = i
            idx = u.device.findText(previous)
            u.device.setCurrentIndex(idx if idx >= 0 else default)
            u.status.setText("Ready" if sources else "No available device. Connect one and refresh.")
        self.sync()

    def _refresh_requested(self) -> None:
        if self.ui.source.currentIndex() == 1:
            self.refresh()
        else:
            self._with_microphone_access(self.refresh)

    def _device_changed(self) -> None:
        self._on_microphone_granted = None
        source = self.ui.device.currentData()
        self.ui.channels.clear()
        if isinstance(source, Source):
            self.ui.device.setToolTip(f"Device format: {source.pcm.rate} Hz, {source.pcm.channels} channel(s)")
            self._update_channels()

    def _update_channels(self) -> None:
        u = self.ui
        source = u.device.currentData()
        if not isinstance(source, Source):
            return
        system_audio = u.source.currentIndex() == 1
        stereo = system_audio or source.pcm.channels >= 2
        if not system_audio and source.device is not None:
            stereo = microphone_format(source.device, u.rate.currentData(), 2, u.depth.currentData()) is not None
        combo = u.channels
        new_device = combo.count() == 0
        if new_device:
            combo.addItem("Mono", 1)
        index = combo.findData(2)
        if stereo and index < 0:
            combo.addItem("Stereo", 2)
        elif not stereo and index >= 0:
            combo.removeItem(index)
        if new_device and stereo and (system_audio or source.pcm.channels >= 2):
            combo.setCurrentIndex(combo.findData(2))

    def _format_changed(self) -> None:
        u = self.ui
        mp3 = u.format.currentText() == "MP3"
        rate = u.rate.currentData() or 48000
        with QtCore.QSignalBlocker(u.rate):
            u.rate.clear()
            for hz in ((32000, 44100, 48000) if mp3 else (16000, 22050, 24000, 32000, 44100, 48000, 88200, 96000)):
                u.rate.addItem(f"{hz:,} Hz", hz)
            index = u.rate.findData(rate)
            u.rate.setCurrentIndex(index if index >= 0 else u.rate.findData(48000))
        self._update_channels()
        if self.destination and self.destination.path.suffix[1:].upper() != u.format.currentText():
            self.destination = None
        self.sync()

    def sync(self) -> None:
        u = self.ui
        active = self.capture is not None
        recording = active and not self.testing
        busy = active or self.encoder is not None or self.exporter is not None
        take = self.file is not None or self.memory is not None
        u.setup.setEnabled(not busy)
        waiting = self._requesting_microphone and u.source.currentIndex() == 0
        u.refresh.setEnabled(not waiting)
        can_start = not busy and not waiting and u.device.currentIndex() >= 0
        u.testInput.setEnabled(can_start)
        u.record.setEnabled(can_start)
        u.pause.setEnabled(recording)
        u.pause.setText("Resume" if self.paused else "Pause")
        u.pause.setIcon(self._resume_icon if self.paused else self._pause_icon)
        u.stop.setEnabled(active)
        u.restart.setEnabled(recording or (take and not busy))
        u.discard.setEnabled(recording or (take and not busy))
        u.playback.setEnabled(take and not busy)
        u.browse.setVisible(self.direct)
        u.bitrate.setEnabled(self.mp3_available and (u.format.currentText() == "MP3" or not self.direct))
        u.depth.setEnabled(u.format.currentText() == "WAV" or not self.direct)
        if self.direct:
            u.destination.setText(self.destination.path.name if self.destination else "Choose a destination before recording.")
        else:
            u.destination.setText("Keep this take in memory until saved.")
        u.destination.setToolTip(str(self.destination.path) if self.direct and self.destination else "")
        title = "* Audio Recorder" if self.unsaved else "Audio Recorder"
        path = self.file.path if self.file else self.destination.path if self.direct and self.destination else None
        self.setWindowTitle(f"{title} - {path.name}" if path else title)

    def _pick(self, exporting: bool) -> Target | None:
        fmt = self.ui.format.currentText()
        suggested = self.directory / f"Recording-{datetime.now():%Y%m%d-%H%M%S}.{fmt.lower()}"
        filters = "WAV (*.wav);;MP3 (*.mp3)" if exporting and self.mp3_available else f"{fmt} (*.{fmt.lower()})"
        while True:
            name, selected = QtWidgets.QFileDialog.getSaveFileName(
                self, "Save recording" if exporting else "Recording destination", str(suggested),
                filters, f"{fmt} (*.{fmt.lower()})", QtWidgets.QFileDialog.Option.DontConfirmOverwrite)
            if not name:
                return None
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix("." + selected.split()[0].lower())
            allowed = {".mp3", ".wav"} if exporting and self.mp3_available else {"." + fmt.lower()}
            try:
                if path.suffix.lower() not in allowed:
                    raise ValueError("Choose a filename matching the output format.")
                target = Target.inspect(path)
                if target.previous is not None:
                    if exporting and self.file and self.file.path.samefile(path):
                        raise ValueError("Choose a different name for the exported copy.")
                    answer = Box.question(self, "Replace existing file?",
                                          f"Replace {path.name}? Choose No to use another name.",
                                          Button.Yes | Button.No | Button.Cancel, Button.No)
                    if answer == Button.Cancel:
                        return None
                    if answer == Button.No:
                        suggested = Paths.available_path(path, start=2)
                        continue
            except (ValueError, OSError) as exc:
                self.report(str(exc))
                continue
            self.directory = path.parent
            try:
                self.store.update({"directory": str(path.parent), "format": path.suffix[1:].upper()})
            except (OSError, ValueError) as exc:
                self.report(str(exc))
            return target

    def browse(self) -> None:
        if target := self._pick(False):
            self.destination = target
            self.sync()

    def _keep_unsaved(self, action: str) -> bool:
        if not self.unsaved:
            return True
        answer = Box.question(self, "Unsaved recording", "Save this recording first?",
                              Button.Save | Button.Discard | Button.Cancel, Button.Save)
        if answer == Button.Save:
            self.after_save = action
            self.save()
        return answer == Button.Discard

    def _with_microphone_access(self, action: Callable[[], None]) -> None:
        if sys.platform != "darwin":
            action()
            return
        if self._requesting_microphone:
            return
        self._requesting_microphone = True
        self._on_microphone_granted = action
        self.sync()

        def finished(error: str | None) -> None:
            pending, self._on_microphone_granted = self._on_microphone_granted, None
            self._requesting_microphone = False
            self.sync()
            if pending is not None:
                if error is None:
                    pending()
                else:
                    self.report(error)

        request_microphone(self, finished)

    def record(self) -> None:
        self._start_capture(testing=False)

    def test_input(self) -> None:
        """Monitor input peaks until Stop, leaving the current take available."""
        self._start_capture(testing=True)

    def _start_capture(self, *, testing: bool) -> None:
        source = self.ui.device.currentData()
        if not isinstance(source, Source) or self.capture or self.encoder or self.exporter:
            return
        if source.device is not None:
            self._with_microphone_access(partial(self._open_capture, source, testing=testing))
        else:
            self._open_capture(source, testing=testing)

    def _open_capture(self, source: Source, *, testing: bool) -> None:
        u = self.ui
        if self.capture or self.encoder or self.exporter:
            return
        if not testing:
            if self.direct and self.destination is None:
                self.browse()
                if self.destination is None:
                    return
            if not self._keep_unsaved("record"):
                return
        settings = Settings(u.rate.currentData(), u.channels.currentData(),
                            u.depth.currentData(), u.bitrate.currentData())
        try:
            cap = Capture(source, settings.rate, settings.channels, settings.bits)
        except (ValueError, OSError) as exc:
            self.report(str(exc))
            return
        self.capture = cap
        self.testing = testing
        cap.failed.connect(self._failed, QtCore.Qt.ConnectionType.QueuedConnection)
        if testing:
            self.playback.player.pause()
            self.playback.reset_levels()
            cap.data.connect(partial(self.playback.levels, cap.pcm))
            u.status.setText("Testing input level")
        else:
            self._forget()
            self.settings = settings
            cap.data.connect(self._samples)
            self.paused = False
            self.frames = 0
            self.failure = ""
            u.status.setText("Waiting for audio…")
            self.clock.start()
            self._clock()
        self.sync()
        try:
            cap.start()
        except (OSError, ValueError) as exc:
            self._failed(str(exc))

    def _samples(self, data: bytes) -> None:
        if self.capture is None or self.paused:
            return
        pcm = self.capture.pcm
        if self.encoder is None:
            self.encoder = Encoder(self.ffmpeg, self.settings, pcm, self.destination if self.direct else None)
            self.encoder.finished.connect(self._recorded)
            self.encoder.failed.connect(self._failed)
            self.encoder.start()
            self.ui.status.setText(f"Recording · Input {pcm.rate:,} Hz · {pcm.channels} channel(s)")
        try:
            self.encoder.feed(data)
        except OSError as exc:
            self._failed(str(exc))
            return
        self.frames += len(data) // pcm.frame_size
        self.playback.levels(pcm, data)

    def _clock(self) -> None:
        if self.capture and not self.testing:
            ms = self.frames * 1000 // self.capture.pcm.rate
            self.ui.time.setText(f"{elapsed(ms)}.{ms % 1000 // 100}")

    def pause(self) -> None:
        if self.capture and not self.testing:
            self.capture.drain()
            self.paused = not self.paused
            self.ui.status.setText("Paused" if self.paused else "Recording")
            self.sync()

    def _release_capture(self) -> None:
        if self.capture:
            self._clock()
            self.capture.stop()
            self.capture.deleteLater()
            self.capture = None
        self.clock.stop()
        self.paused = False

    def stop(self) -> None:
        if self.testing:
            self._release_capture()
            self.testing = False
            self.playback.reset_levels()
            self.ui.status.setText("Ready to play or save" if self.unsaved else "Ready")
            self.sync()
            return
        if self.capture:
            self.capture.drain()
        self._release_capture()
        if self.encoder:
            self.ui.status.setText("Finishing recording…")
            self.encoder.finish()
            self.sync()
        else:
            self._recorded()

    def _failed(self, message: str) -> None:
        sender = self.sender()
        if isinstance(sender, Capture) and sender is not self.capture:
            return
        if isinstance(sender, Encoder) and sender is not self.encoder:
            return
        if self.testing:
            self.stop()
            self.report(message)
            return
        if self.capture and not self.failure:
            self.failure = message
            self.stop()

    def _recorded(self) -> None:
        self._release_capture()
        job, self.encoder = self.encoder, None
        action, self.after_stop = self.after_stop, ""
        error, self.failure = self.failure, ""
        if job:
            error = job.error if error in job.error else "\n".join(filter(None, (error, job.error)))
            self.file = job.written
            if job.target is None and job.memory.size() > 44:
                self.memory = job.memory
                self.unsaved = True
            if job.written:
                self.destination = None
            job.deleteLater()
        if error or action not in {"discard", "restart"}:
            self.playback.load(self.file.path if self.file else self.memory)
        self.ui.status.setText("Recording stopped with an error." if error else
                               f"Saved to {self.file.path.name}" if self.file else
                               "Ready to play or save" if self.memory is not None else "No audio captured")
        self.sync()
        if error:
            if self.file:
                error += f"\nThe partial file was kept at {self.file.path}."
            self.report(error)
        elif action in {"discard", "restart"}:
            self._clear_take(action == "restart")
        elif action == "close":
            self.close()

    def _forget(self) -> None:
        self.playback.load(None)
        self.file = None
        self.memory = None
        self.unsaved = False

    def clear(self, restart: bool) -> None:
        target = self.file or (self.destination if self.capture and self.direct else None)
        message = "Clear this take and record again from the beginning?" if restart else "Discard this take?"
        if target:
            message += f"\nThe current recording at {target.path} will be removed."
        if Box.question(self, "Start over" if restart else "Discard recording", message,
                        Button.Yes | Button.Cancel, Button.Cancel) != Button.Yes:
            return
        if self.capture:
            self.after_stop = "restart" if restart else "discard"
            self.stop()
        elif self.encoder is None and self.exporter is None:
            self._clear_take(restart)

    def _clear_take(self, restart: bool) -> None:
        self.playback.load(None)
        if self.file:
            try:
                self.file.discard()
            except OSError as exc:
                self.playback.load(self.file.path)
                self.report(str(exc))
                return
            if restart and self.direct:
                self.destination = Target(self.file.path, None)
                self.ui.format.setCurrentText(self.file.path.suffix[1:].upper())
        self._forget()
        self.ui.time.setText("0:00.0")
        self.ui.status.setText("Ready")
        self.sync()
        if restart:
            self.record()

    def save(self) -> None:
        target = self._pick(True)
        if target is None:
            self.after_save = ""
            return
        source = self.file.path if self.file else self.memory
        if source is None:
            return
        settings = self.settings
        if target.path.suffix.lower() == ".mp3" and settings.rate not in (32000, 44100, 48000):
            settings = replace(settings, rate=48000)
        self.exporter = Encoder(self.ffmpeg, settings, source, target)
        self.exporter.finished.connect(self._saved)
        self.playback.player.stop()
        self.ui.status.setText("Saving…")
        self.sync()
        self.exporter.start()

    def _saved(self) -> None:
        job, self.exporter = self.exporter, None
        assert job is not None and job.target is not None
        action, self.after_save = self.after_save, ""
        if job.error:
            self.ui.status.setText("Save failed")
            self.report(job.error)
        else:
            self.unsaved = False
            self.ui.status.setText(f"Saved to {job.target.path.name}")
        self.sync()
        job.deleteLater()
        if not job.error:
            if action == "close":
                self.close()
            elif action == "record":
                self.record()
            else:
                try:
                    System.reveal_file(job.target.path, require_selection=True)
                except (OSError, subprocess.SubprocessError) as exc:
                    self.report(f"Recording saved to {job.target.path}.\nCould not select it in the file manager: {exc}")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self._on_microphone_granted = None
        if self.testing:
            self.stop()
        if self.capture:
            event.ignore()
            if Box.question(self, "Stop recording?", "Stop recording and close Audio Recorder?",
                            Button.Yes | Button.Cancel, Button.Cancel) == Button.Yes:
                self.after_stop = "close"
                self.stop()
        elif self.encoder or self.exporter or not self._keep_unsaved("close"):
            event.ignore()
        else:
            self.playback.load(None)
            event.accept()


def run(ffmpeg: str) -> int:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    assert isinstance(app, QtWidgets.QApplication)
    configure_qt_application(app)
    def capabilities(option: str) -> list[str]:
        result = subprocess.run([ffmpeg, "-hide_banner", option], capture_output=True, check=True,
                                timeout=10, creationflags=HIDDEN_PROCESS)
        return result.stdout.decode(errors="replace").split()

    try:
        if "fd" not in capabilities("-protocols"):
            raise ValueError("Install an FFmpeg build with the fd protocol for direct-to-file recording.")
        mp3 = "libmp3lame" in capabilities("-encoders")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        Box.critical(None, "Audio Recorder", str(exc))
        return 1
    window = Recorder(ffmpeg, mp3)
    window.show()
    return app.exec()
