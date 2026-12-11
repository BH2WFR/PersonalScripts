"""Exercise recording lifecycles with deterministic stereo PCM and the real encoder."""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import numpy as np
from PySide6 import QtCore, QtWidgets
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.multimedia.audio_recorder.audio import Encoder, PCM, Target
from tools.multimedia.audio_recorder import wasapi
from tools.multimedia.audio_recorder.capture import Capture, Source, microphone_format
from tools.multimedia.audio_recorder.capture import devices as audio_devices
from tools.multimedia.audio_recorder.window import Box, Button, Recorder
from utils.qt_widgets import configure_qt_application


FFMPEG = shutil.which("ffmpeg")
SOURCE = Source("Test stereo output", PCM(48000, 2, "s16le"))
BLOCK = np.tile(np.array([8192, -16384], dtype="<i2"), (4800, 1)).tobytes()


def wait_for(predicate: Callable[[], object], timeout: float = 8) -> None:
    end = time.monotonic() + timeout
    while not predicate():
        QtCore.QCoreApplication.processEvents()
        if time.monotonic() > end:
            raise AssertionError("Timed out waiting for audio operation")
        time.sleep(.005)


@unittest.skipUnless(FFMPEG, "FFmpeg required")
class RecorderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with patch.dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen")):
            cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        assert isinstance(cls.app, QtWidgets.QApplication)
        configure_qt_application(cls.app)

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.enterContext(patch("tools.multimedia.audio_recorder.window.devices", return_value=[SOURCE]))
        self.enterContext(patch("tools.multimedia.audio_recorder.window.ConfigStore.load",
                                return_value={"format": "WAV"}))
        self.enterContext(patch.object(Capture, "start", lambda cap: setattr(cap, "active", True)))
        self.enterContext(patch.object(Box, "question", return_value=Button.Yes))
        self.window = Recorder(str(FFMPEG))
        self.reveal = self.enterContext(patch("tools.multimedia.audio_recorder.window.System.reveal_file"))
        self.report = self.enterContext(patch.object(self.window, "report"))
        self.addCleanup(self._close)

    def _close(self) -> None:
        w = self.window
        if w.capture:
            w.stop()
        wait_for(lambda: not w.encoder and not w.exporter)
        w.unsaved = False
        w.close()
        w.deleteLater()
        self.app.processEvents()

    def test_pause_restart_save_and_stereo(self) -> None:
        w = self.window
        w.ui.storage.setCurrentIndex(1)
        w.ui.rate.setCurrentIndex(w.ui.rate.findData(44100))
        w.ui.record.click()
        assert w.capture is not None
        w.capture.data.emit(BLOCK)
        w.ui.pause.click()
        w.capture.data.emit(BLOCK)
        self.assertEqual(w.frames, 4800)
        w.ui.pause.click()
        w.capture.data.emit(BLOCK)
        w.ui.restart.click()
        wait_for(lambda: w.capture and w.frames == 0)
        for _ in range(5):
            w.capture.data.emit(BLOCK)
        w.ui.stop.click()
        wait_for(lambda: not w.encoder)
        self.assertTrue(w.unsaved)
        self.assertEqual(list(self.path.iterdir()), [])
        assert w.memory is not None
        with wave.open(io.BytesIO(w.memory.data())) as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getnframes()),
                             (44100, 2, 22050))
            pcm = np.frombuffer(audio.readframes(22050), dtype="<i2").reshape(-1, 2)
            np.testing.assert_allclose(pcm[100:-100], np.tile([8192, -16384], (21850, 1)), atol=2)
        wait_for(lambda: w.playback.player.duration() > 0)
        self.assertAlmostEqual(w.playback.player.duration(), 500, delta=2)
        out = self.path / "memory.mp3"
        with patch.object(w, "_pick", return_value=Target.inspect(out)):
            w.ui.save.click()
            wait_for(lambda: not w.exporter)
        self.assertFalse(w.unsaved)
        self.assertTrue(out.stat().st_size > 1000)
        self.reveal.assert_called_once_with(out, require_selection=True)
        self.assertIsNotNone(w.memory)
        self.report.assert_not_called()

    def test_wasapi_microphone_preserves_time_and_pitch(self) -> None:
        native_rate = 44100
        read_frames = native_rate // 50
        time_axis = np.arange(native_rate) / native_rate
        frequencies = (440, 880)
        original = np.column_stack([.25 * np.sin(2 * np.pi * f * time_axis) for f in frequencies])
        chunks = [chunk.astype("<f4").tobytes() for chunk in np.split(original, 50)]
        device = dict(name="Input", index=7, hostApi=1, maxInputChannels=2,
                      defaultSampleRate=native_rate, isLoopbackDevice=False)
        pa = MagicMock()
        api = pa.PyAudio.return_value.__enter__.return_value
        api.get_default_wasapi_device.return_value = device
        api.get_device_info_generator_by_host_api.return_value = [device]
        api.get_device_info_by_index.return_value = device
        api.get_host_api_info_by_type.return_value = {"index": 1}
        stream = api.open.return_value.__enter__.return_value
        stream.read.side_effect = [*chunks, OSError("End of test input")]
        wire = io.BytesIO()
        with patch.dict(sys.modules, pyaudiowpatch=pa), patch.object(sys, "platform", "win32"):
            mic, = audio_devices(False)
            self.assertEqual(mic.pcm, PCM(native_rate, 2, "f32le"))
            self.assertTrue(mic.default)
            mode, index, name, rate, channels = mic.command[-5:]
            with patch.object(sys, "stdout", Mock(buffer=wire)), self.assertRaisesRegex(OSError, "End of test"):
                wasapi.capture(int(index), name, int(rate), int(channels), loopback=mode == "loopback")
        options = api.open.call_args.kwargs
        self.assertGreaterEqual(options["frames_per_buffer"], native_rate // 10)
        self.assertEqual((options["rate"], options["channels"], options["format"]), (native_rate, 2, pa.paFloat32))
        stream.read.assert_called_with(read_frames, exception_on_overflow=True)
        self.assertEqual(wire.getvalue(), original.astype("<f4").tobytes())

        w = self.window
        with patch("tools.multimedia.audio_recorder.window.devices", return_value=[mic]):
            w.refresh()
        w.ui.storage.setCurrentIndex(1)
        w.record()
        assert w.capture is not None
        w.capture.data.emit(wire.getvalue())
        w.stop()
        wait_for(lambda: not w.encoder)
        assert w.memory is not None
        with wave.open(io.BytesIO(w.memory.data())) as wav:
            self.assertEqual((wav.getframerate(), wav.getnframes(), wav.getnchannels()), (48000, 48000, 2))
            samples = np.frombuffer(wav.readframes(48000), "<i2").reshape(-1, 2) / 32768.
        target_time = np.arange(48000) / 48000
        for channel, hz in enumerate(frequencies):
            expected = .25 * np.sin(2 * np.pi * hz * target_time)
            np.testing.assert_allclose(samples[100:-100, channel], expected[100:-100], atol=.0001)

    def test_microphone_channel_capabilities_and_system_default(self) -> None:
        w = self.window
        u = w.ui
        native = QAudioFormat()
        native.setSampleRate(44100)
        native.setChannelCount(1)
        native.setSampleFormat(QAudioFormat.SampleFormat.Float)
        device = Mock(spec=QAudioDevice)
        device.preferredFormat.return_value = native
        device.maximumChannelCount.return_value = 2
        device.supportedSampleFormats.return_value = [native.sampleFormat(), QAudioFormat.SampleFormat.Int16]

        def supported(fmt: QAudioFormat) -> bool:
            return fmt.channelCount() == 1 or (fmt.sampleRate() == 96000 and
                                               fmt.sampleFormat() == QAudioFormat.SampleFormat.Int16)

        device.isFormatSupported.side_effect = supported
        mic = Source("Microphone", PCM(44100, 1, "f32le"), device)
        output = Source("Output", PCM(48000, 1, "f32le"))
        with patch("tools.multimedia.audio_recorder.window.devices",
                   side_effect=lambda system: [output if system else mic]):
            w.refresh()
            self.assertEqual([u.channels.itemText(i) for i in range(u.channels.count())], ["Mono"])
            with self.assertRaises(ValueError):
                Capture(mic, 48000, 2, 16)
            u.rate.setCurrentIndex(u.rate.findData(96000))
            self.assertGreaterEqual(u.channels.findData(2), 0)
            fmt = microphone_format(device, 96000, 2, 16)
            assert fmt is not None
            self.assertEqual(fmt.sampleFormat(), QAudioFormat.SampleFormat.Int16)
            u.channels.setCurrentIndex(u.channels.findData(2))
            u.rate.setCurrentIndex(u.rate.findData(48000))
            self.assertEqual((u.channels.count(), u.channels.currentData()), (1, 1))
            u.source.setCurrentIndex(1)
            self.assertEqual(u.channels.currentData(), 2)
            u.channels.setCurrentIndex(u.channels.findData(1))
            u.depth.setCurrentIndex(u.depth.findData(24))
            self.assertEqual(u.channels.currentData(), 1)
            u.source.setCurrentIndex(0)
            self.assertEqual((u.channels.count(), u.channels.currentData()), (1, 1))
            u.source.setCurrentIndex(1)
            self.assertEqual(u.channels.currentData(), 2)

    def test_input_meter_never_records_or_opens_a_destination(self) -> None:
        w = self.window
        with patch.object(w, "_pick") as pick, patch.object(Encoder, "start") as encode:
            w.ui.testInput.click()
            cap = w.capture
            assert cap is not None
            w.record()
            self.assertIs(w.capture, cap)
            self.assertFalse(w.ui.record.isEnabled())
            self.assertFalse(w.ui.pause.isEnabled())
            self.assertFalse(w.ui.discard.isEnabled())
            self.assertTrue(w.ui.stop.isEnabled())
            cap.data.emit(BLOCK)
            self.assertEqual(w.playback.peaks, (.25, .5))
            self.assertEqual(w.frames, 0)
            self.assertIsNone(w.encoder)
            self.assertIsNone(w.memory)
            w.ui.stop.click()
            self.assertFalse(cap.active)
            self.assertTrue(w.ui.record.isEnabled())
            self.assertFalse(w.ui.save.isEnabled())
            pick.assert_not_called()
            encode.assert_not_called()

    def test_permission_reply_cannot_start_a_switched_source(self) -> None:
        w = self.window
        w.ui.storage.setCurrentIndex(1)
        mic = Source("Built-in microphone", PCM(48000, 1, "f32le"), QAudioDevice())
        with (patch.object(sys, "platform", "darwin"),
              patch("tools.multimedia.audio_recorder.window.devices",
                    side_effect=lambda system: [SOURCE if system else mic]),
              patch("tools.multimedia.audio_recorder.window.request_microphone") as request,
              patch.object(w, "_open_capture", wraps=w._open_capture) as start):
            w.refresh()
            for button in (w.ui.testInput, w.ui.record):
                for switch_back in (False, True):
                    button.click()
                    callback = request.call_args.args[1]
                    self.assertFalse(w.ui.record.isEnabled())
                    w.test_input()
                    request.assert_called_once()
                    w.ui.source.setCurrentIndex(1)
                    if switch_back:
                        w.ui.source.setCurrentIndex(0)
                    callback(None)
                    start.assert_not_called()
                    self.assertIsNone(w.capture)
                    self.assertIsNone(w.encoder)
                    self.assertTrue(w.ui.testInput.isEnabled())
                    w.ui.source.setCurrentIndex(0)
                    request.reset_mock()
            w.ui.source.setCurrentIndex(1)
            w.ui.testInput.click()
            start.assert_called_once_with(SOURCE, testing=True)
            self.assertTrue(w.testing)

    def test_microphone_reply_runs_only_the_authorized_action(self) -> None:
        w = self.window
        mic = Source("Built-in microphone", PCM(48000, 1, "f32le"), QAudioDevice())
        with (patch.object(sys, "platform", "darwin"),
              patch("tools.multimedia.audio_recorder.window.devices", return_value=[mic]),
              patch("tools.multimedia.audio_recorder.window.request_microphone") as request,
              patch.object(w, "_open_capture") as start):
            w.refresh()
            w.ui.testInput.click()
            request.call_args.args[1]("Permission denied")
            self.report.assert_called_once_with("Permission denied")
            request.assert_called_once()
            start.assert_not_called()
            w.ui.testInput.click()
            request.call_args.args[1](None)
            start.assert_called_once_with(mic, testing=True)
            w.ui.record.click()
            request.call_args.args[1](None)
            self.assertEqual(start.call_args.kwargs, {"testing": False})
            w.ui.testInput.click()
            w.close()
            request.call_args.args[1](None)
            self.assertEqual(start.call_count, 2)

    def test_permission_during_device_notification(self) -> None:
        w = self.window
        device = QAudioDevice()
        mic = Source("Built-in microphone", PCM(48000, 1, "f32le"), device)
        with (patch.object(sys, "platform", "darwin"),
              patch("tools.multimedia.audio_recorder.window.devices", return_value=[mic]),
              patch("tools.multimedia.audio_recorder.window.QMediaDevices.audioInputs") as inputs,
              patch("tools.multimedia.audio_recorder.window.request_microphone") as request,
              patch.object(w, "_open_capture") as start):
            w.refresh()
            for connected in (False, True):
                w.ui.testInput.click()
                inputs.return_value = [device] if connected else []
                w.media_devices.audioInputsChanged.emit()
                request.call_args.args[1](None)
                self.assertEqual(start.called, connected)

    def test_switch_after_device_start_failure_stays_idle(self) -> None:
        w = self.window
        w.ui.storage.setCurrentIndex(1)
        with patch.object(Capture, "start", side_effect=OSError("Could not open microphone")) as start:
            for button in (w.ui.testInput, w.ui.record):
                button.click()
                self.report.assert_called_with("Could not open microphone")
                w.ui.source.setCurrentIndex(1)
                QtCore.QCoreApplication.processEvents()
                start.assert_called_once()
                self.assertIsNone(w.capture)
                self.assertIsNone(w.encoder)
                w.ui.source.setCurrentIndex(0)
                start.reset_mock()

    def test_input_test_preserves_unsaved_take_after_device_error(self) -> None:
        w = self.window
        w.ui.storage.setCurrentIndex(1)
        w.ui.record.click()
        cap = w.capture
        assert cap is not None
        cap.data.emit(BLOCK)
        w.ui.pause.click()
        self.assertFalse(w.ui.testInput.isEnabled())
        w.test_input()
        self.assertIs(w.capture, cap)
        self.assertTrue(w.paused)
        w.ui.stop.click()
        self.assertFalse(w.ui.testInput.isEnabled())
        wait_for(lambda: w.encoder is None)
        take, buffer, duration = w.memory, w.playback.buffer, w.ui.time.text()
        assert take is not None
        w.ui.testInput.click()
        monitor = w.capture
        assert monitor is not None
        monitor.data.emit(BLOCK)
        monitor.failed.emit("Device disconnected")
        wait_for(lambda: w.capture is None)
        self.report.assert_called_once_with("Device disconnected")
        self.assertIs(w.memory, take)
        self.assertIs(w.playback.buffer, buffer)
        self.assertEqual(w.ui.time.text(), duration)
        self.assertTrue(w.unsaved)
        self.assertTrue(w.ui.play.isEnabled())
        self.assertTrue(w.ui.save.isEnabled())

    def test_direct_writes_before_stop_and_discard(self) -> None:
        w = self.window
        for suffix in ("wav", "mp3"):
            with self.subTest(suffix=suffix):
                path = self.path / f"direct.{suffix}"
                w.ui.format.setCurrentText(suffix.upper())
                w.destination = Target.inspect(path)
                w.ui.record.click()
                assert w.capture is not None
                for _ in range(25):
                    w.capture.data.emit(BLOCK)
                wait_for(lambda: path.exists() and path.stat().st_size > 1000)
                w.ui.pause.click()
                w.ui.restart.click()
                wait_for(lambda: w.capture and w.frames == 0)
                w.capture.data.emit(BLOCK)
                w.ui.stop.click()
                wait_for(lambda: not w.encoder)
                self.assertIsNotNone(w.file)
                if suffix == "wav":
                    with wave.open(str(path)) as audio:
                        self.assertEqual(audio.getnframes(), 4800)
                else:
                    pcm = subprocess.check_output([str(FFMPEG), "-v", "error", "-i", str(path),
                                                   "-f", "s16le", "pipe:1"])
                    self.assertEqual(len(pcm), len(BLOCK))
                w.ui.discard.click()
                self.assertFalse(path.exists())
        self.report.assert_not_called()

    def test_writer_fails_while_paused(self) -> None:
        w = self.window
        path = self.path / "partial.wav"
        w.destination = Target.inspect(path)
        # The child waits for input, writes a prefix, then reports an output failure.
        script = ("import sys,time;sys.stdin.buffer.read(1);sys.stdout.buffer.write(b'partial');"
                  "sys.stdout.flush();time.sleep(.05);print('No space left on device',file=sys.stderr,"
                  "flush=True);sys.stdin.buffer.read();sys.exit(1)")
        with patch.object(Encoder, "_arguments", return_value=[sys.executable, "-c", script]):
            w.record()
            assert w.capture is not None
            w.capture.data.emit(BLOCK)
            w.pause()
            wait_for(lambda: w.capture is None and w.encoder is None)
        self.assertEqual(path.read_bytes(), b"partial")
        self.assertIn("No space left", self.report.call_args.args[0])
        self.assertTrue(w.ui.record.isEnabled())

    def test_replaced_destination_is_preserved(self) -> None:
        path = self.path / "changed.wav"
        path.write_bytes(b"approved")
        old = Target.inspect(path)
        replacement = self.path / "other"
        replacement.write_bytes(b"new file")
        os.replace(replacement, path)
        with self.assertRaises(OSError):
            old.open()
        with self.assertRaises(OSError):
            old.discard()
        self.assertEqual(path.read_bytes(), b"new file")

    def test_failed_memory_export_can_retry_24_bit_wav(self) -> None:
        w = self.window
        w.ui.storage.setCurrentIndex(1)
        w.ui.depth.setCurrentIndex(w.ui.depth.findData(24))
        w.ui.channels.setCurrentIndex(w.ui.channels.findData(1))
        w.ui.rate.setCurrentIndex(w.ui.rate.findData(96000))
        w.record()
        assert w.capture is not None
        w.capture.data.emit(BLOCK)
        w.stop()
        wait_for(lambda: not w.encoder)
        assert w.memory is not None
        target = Target.inspect(self.path / "memory.wav")
        target.path.write_bytes(b"another take")
        with patch.object(w, "_pick", return_value=target):
            w.save()
            wait_for(lambda: not w.exporter)
        self.assertTrue(w.unsaved)
        self.assertEqual(target.path.read_bytes(), b"another take")
        self.reveal.assert_not_called()
        out = self.path / "retry.wav"
        self.reveal.side_effect = OSError("File manager unavailable")
        with patch.object(w, "_pick", return_value=Target.inspect(out)):
            w.save()
            wait_for(lambda: not w.exporter)
        self.assertFalse(w.unsaved)
        self.assertEqual(out.read_bytes(), w.memory.data())
        self.reveal.assert_called_once_with(out, require_selection=True)
        self.assertIn("Recording saved", self.report.call_args.args[0])
        with wave.open(str(out)) as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(),
                              audio.getnframes()), (1, 3, 96000, 9600))


if __name__ == "__main__":
    unittest.main()
