"""Device enumeration and live PCM sources."""

import json
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QIODevice, QObject, QProcess, Signal
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSource, QMediaDevices

from .audio import HIDDEN_PROCESS, PCM


FORMATS = {QAudioFormat.SampleFormat.Int16: "s16le", QAudioFormat.SampleFormat.Int32: "s32le",
           QAudioFormat.SampleFormat.Float: "f32le", QAudioFormat.SampleFormat.UInt8: "u8"}


@dataclass
class Source:
    name: str
    pcm: PCM
    device: QAudioDevice | None = None
    command: tuple[str, ...] = ()
    default: bool = False


def devices(system: bool) -> list[Source]:
    """Enumerate microphones or playback endpoints, retaining native channel counts."""
    if not system:
        result = []
        for dev in QMediaDevices.audioInputs():
            fmt = dev.preferredFormat()
            if fmt.sampleFormat() in FORMATS:
                result.append(Source(dev.description(), PCM(fmt.sampleRate(), fmt.channelCount(),
                                     FORMATS[fmt.sampleFormat()]), dev, default=dev.isDefault()))
        return result
    if sys.platform == "win32":
        try:
            import pyaudiowpatch as pa
        except ImportError as exc:
            raise RuntimeError("Install PyAudioWPatch in the project Python for Windows system audio.") from exc
        helper = str(Path(__file__).with_name("wasapi.py"))
        with pa.PyAudio() as api:
            try:
                default = api.get_default_wasapi_loopback()["index"]
            except (OSError, LookupError):
                default = -1
            return [Source(d["name"], PCM(int(d["defaultSampleRate"]), d["maxInputChannels"], "f32le"),
                           command=(sys.executable, "-u", helper, str(d["index"]), d["name"],
                                    str(int(d["defaultSampleRate"])), str(d["maxInputChannels"])),
                           default=d["index"] == default) for d in api.get_loopback_device_info_generator()]
    if sys.platform == "darwin":
        if int(platform.mac_ver()[0].split(".")[0]) < 13 or not shutil.which("swift"):
            raise RuntimeError("System audio requires macOS 13+ and Swift (Xcode Command Line Tools).")
        return [Source("System audio", PCM(48000, 2, "f32le"),
                       command=("swift", str(Path(__file__).with_name("system_audio.swift"))))]
    if not shutil.which("parec") or not shutil.which("pactl"):
        raise RuntimeError("Install pactl and parec and start PulseAudio or PipeWire-Pulse for system audio.")
    def pactl(*args: str) -> str:
        result = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=4)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "Cannot connect to the audio server.")
        return result.stdout.strip()

    default = pactl("get-default-sink")
    sources = []
    for sink in json.loads(pactl("--format=json", "list", "sinks")):
        _, channels, rate = sink["sample_specification"].split()
        pcm = PCM(int(rate.removesuffix("Hz")), int(channels.removesuffix("ch")), "f32le")
        monitor = sink.get("monitor_source")
        if not isinstance(monitor, str) or monitor.isdecimal():
            monitor = sink["name"] + ".monitor"
        sources.append(Source(sink["description"], pcm, command=(
            "parec", "--raw", "--format=float32le", f"--rate={pcm.rate}",
            f"--channels={pcm.channels}", f"--device={monitor}", "--latency-msec=30"),
            default=sink["name"] == default))
    return sources


class Capture(QObject):
    data = Signal(bytes)
    failed = Signal(str)

    def __init__(self, source: Source, rate: int, channels: int, bits: int) -> None:
        super().__init__()
        self.source = source
        self.pcm = source.pcm
        self.microphone: QAudioSource | None = None
        self.process: QProcess | None = None
        self.stream: QIODevice | None = None
        self.active = False
        self.tail = b""
        self.diagnostics = b""
        if source.device is not None:
            fmt = source.device.preferredFormat()
            requested = QAudioFormat(fmt)
            requested.setSampleRate(rate)
            requested.setChannelCount(channels)
            if bits > 16 and fmt.bytesPerSample() < 4:
                requested.setSampleFormat(QAudioFormat.SampleFormat.Int32)
                if not source.device.isFormatSupported(requested):
                    requested.setSampleFormat(fmt.sampleFormat())
            if not source.device.isFormatSupported(requested):
                requested.setSampleRate(fmt.sampleRate())
            if source.device.isFormatSupported(requested):
                fmt = requested
            elif fmt.channelCount() < channels:
                raise ValueError("This microphone cannot provide stereo in its current format. Select Mono.")
            self.pcm = PCM(fmt.sampleRate(), fmt.channelCount(), FORMATS[fmt.sampleFormat()])
            self.microphone = QAudioSource(source.device, fmt, self)
            self.microphone.stateChanged.connect(self._microphone_state)

    def start(self) -> None:
        self.active = True
        if self.microphone is not None:
            self.stream = self.microphone.start()
            if self.stream is None or self.microphone.error().value:
                raise OSError("Could not open the microphone. Check device access and microphone permission.")
        else:
            p = self.process = QProcess(self)
            p.finished.connect(self._process_finished)
            p.readyReadStandardError.connect(self._stderr)
            p.start(self.source.command[0], list(self.source.command[1:]))
            if not p.waitForStarted(3000):
                raise OSError(p.errorString())
            self.stream = p
        self.stream.readyRead.connect(self.drain)
        self.drain()

    def _stderr(self) -> None:
        if self.process:
            self.diagnostics = (self.diagnostics + bytes(self.process.readAllStandardError().data()))[-4096:]

    def _process_finished(self) -> None:
        if self.active:
            self.drain()
            self._stderr()
            self.failed.emit(self.diagnostics.decode(errors="replace").strip() or "Audio device disconnected.")

    def _microphone_state(self) -> None:
        if self.active and self.microphone and self.microphone.error().value:
            self.failed.emit(f"Microphone capture failed: {self.microphone.error().name}.")

    def drain(self) -> None:
        if self.active and self.stream is not None:
            chunk = self.tail + bytes(self.stream.readAll().data())
            end = len(chunk) - len(chunk) % self.pcm.frame_size
            self.tail = chunk[end:]
            if end:
                self.data.emit(chunk[:end])

    def stop(self) -> None:
        self.active = False
        if self.microphone:
            self.microphone.stop()
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(2000)
