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


def microphone_format(device: QAudioDevice, rate: int, channels: int, bits: int) -> QAudioFormat | None:
    """Choose a supported capture format with enough channels for the requested output."""
    if device.maximumChannelCount() < channels:
        return None
    native = device.preferredFormat()
    kinds = [native.sampleFormat()]
    if bits > 16 and native.bytesPerSample() < 4:
        kinds.insert(0, QAudioFormat.SampleFormat.Int32)
    kinds.extend(kind for kind in device.supportedSampleFormats() if kind in FORMATS and kind not in kinds)
    requested = QAudioFormat(native)
    requested.setChannelCount(channels)
    for sample_rate in dict.fromkeys((rate, native.sampleRate())):
        requested.setSampleRate(sample_rate)
        for kind in kinds:
            requested.setSampleFormat(kind)
            if device.isFormatSupported(requested):
                return requested
    # A native multichannel input can be downmixed by the encoder.
    return native if native.channelCount() >= channels and device.isFormatSupported(native) else None


def _wasapi_devices(system: bool) -> list[Source]:
    import pyaudiowpatch as pa

    helper = str(Path(__file__).with_name("wasapi.py"))
    with pa.PyAudio() as api:
        try:
            default = (api.get_default_wasapi_loopback() if system else api.get_default_wasapi_device(d_in=True))
            default_index = default["index"]
        except (OSError, LookupError):
            default_index = -1
        sources = []
        for dev in api.get_device_info_generator_by_host_api(host_api_type=pa.paWASAPI):
            channels = dev["maxInputChannels"]
            if not channels or bool(dev["isLoopbackDevice"]) != system:
                continue
            rate = int(dev["defaultSampleRate"])
            if not system:
                # Test the same native PCM format the microphone worker will actually open.
                for count in dict.fromkeys((channels, min(channels, 2), 1)):
                    try:
                        api.is_format_supported(rate, input_device=dev["index"], input_channels=count,
                                                input_format=pa.paFloat32)
                    except ValueError:
                        continue
                    channels = count
                    break
                else:
                    continue
            command = (sys.executable, "-u", helper, "loopback" if system else "microphone",
                       str(dev["index"]), dev["name"], str(rate), str(channels))
            sources.append(Source(dev["name"], PCM(rate, channels, "f32le"), command=command,
                                  default=dev["index"] == default_index))
    return sources


def devices(system: bool) -> list[Source]:
    """Enumerate microphones or playback endpoints, retaining native channel counts."""
    if sys.platform == "win32":
        try:
            return _wasapi_devices(system)
        except ImportError as exc:
            raise RuntimeError("Install PyAudioWPatch in the project Python for Windows audio capture.") from exc
    if not system:
        result = []
        for dev in QMediaDevices.audioInputs():
            fmt = dev.preferredFormat()
            if fmt.sampleFormat() in FORMATS:
                result.append(Source(dev.description(), PCM(fmt.sampleRate(), fmt.channelCount(),
                                     FORMATS[fmt.sampleFormat()]), dev, default=dev.isDefault()))
        return result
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
            fmt = microphone_format(source.device, rate, channels, bits)
            if fmt is None:
                raise ValueError("This microphone cannot provide the selected channels. Refresh the device list.")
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
