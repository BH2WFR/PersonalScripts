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
from unittest.mock import patch

import numpy as np
from PySide6 import QtCore, QtWidgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.multimedia.audio_recorder.audio import Encoder, PCM, Target
from tools.multimedia.audio_recorder.capture import Capture, Source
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
        self.assertIsNotNone(w.memory)
        self.report.assert_not_called()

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
        out = self.path / "retry.wav"
        with patch.object(w, "_pick", return_value=Target.inspect(out)):
            w.save()
            wait_for(lambda: not w.exporter)
        self.assertFalse(w.unsaved)
        self.assertEqual(out.read_bytes(), w.memory.data())
        with wave.open(str(out)) as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(),
                              audio.getnframes()), (1, 3, 96000, 9600))


if __name__ == "__main__":
    unittest.main()
