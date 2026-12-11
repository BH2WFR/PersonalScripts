"""PCM formats, streaming encoding and ownership of a direct recording file."""

import os
import queue
import shutil
import stat
import struct
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import IO, BinaryIO

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QThread, Signal


DTYPES = {"s16le": "<i2", "s32le": "<i4", "f32le": "<f4", "u8": "u1"}
HIDDEN_PROCESS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class PCM:
    rate: int
    channels: int
    kind: str

    @property
    def frame_size(self) -> int:
        return self.channels * np.dtype(DTYPES[self.kind]).itemsize

    def peaks(self, data: bytes | memoryview) -> tuple[float, ...]:
        """Return normalized peaks without overflowing the most negative integer."""
        samples = np.frombuffer(data, dtype=DTYPES[self.kind]).reshape(-1, self.channels)
        center = 128 if self.kind == "u8" else 0
        scale = 1 if self.kind == "f32le" else 2 ** (samples.dtype.itemsize * 8 - 1)
        return tuple(max(abs(float(channel.min()) - center), abs(float(channel.max()) - center)) / scale
                     for channel in samples.T)


@dataclass(frozen=True)
class Settings:
    rate: int
    channels: int
    bits: int
    bitrate: int


@dataclass(frozen=True)
class Target:
    path: Path
    previous: os.stat_result | None

    @classmethod
    def inspect(cls, path: Path) -> "Target":
        try:
            info = path.lstat()
        except FileNotFoundError:
            return cls(path, None)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Choose a regular file with no other hard links.")
        return cls(path, info)

    def open(self) -> BinaryIO:
        """Only truncate the same, unmodified file that the user approved."""
        if self.previous is None:
            return self.path.open("xb")
        stream = self.path.open("r+b")
        try:
            current = os.fstat(stream.fileno())
            if not self.matches(current) or current.st_nlink != 1:
                raise OSError(f"The selected file changed. Choose it again: {self.path}")
            stream.truncate(0)
            return stream
        except BaseException:
            stream.close()
            raise

    def matches(self, current: os.stat_result) -> bool:
        old = self.previous
        return (old is not None and os.path.samestat(old, current)
                and (old.st_mtime_ns, old.st_size) == (current.st_mtime_ns, current.st_size))

    def discard(self) -> None:
        if not self.matches(self.path.lstat()):
            raise OSError(f"The recording file changed and was kept: {self.path}")
        self.path.unlink()


class Encoder(QThread):
    """Feed FFmpeg off the UI thread. Its stdout is the opened destination file."""

    failed = Signal(str)

    def __init__(self, ffmpeg: str, settings: Settings, source: PCM | Path | QByteArray,
                 target: Target | None) -> None:
        super().__init__()
        self.settings = settings
        self.source = source
        self.target = target
        self.ffmpeg = ffmpeg
        self.memory = QByteArray(bytes(44)) if target is None else QByteArray()
        self.written: Target | None = None
        self.error = ""
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=64)
        self._ending = threading.Event()
        self._failed = threading.Event()

    def feed(self, data: bytes) -> None:
        """Bound pending capture data if the encoder or disk stalls."""
        try:
            self._queue.put_nowait(data)
        except queue.Full as exc:
            raise OSError("The encoder could not keep up. Recording stopped.") from exc

    def finish(self) -> None:
        self._ending.set()

    def _arguments(self) -> list[str]:
        args = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-xerror", "-nostdin"]
        if isinstance(self.source, PCM):
            args += ["-f", self.source.kind, "-ar", str(self.source.rate), "-ac",
                     str(self.source.channels), "-probesize", "32", "-analyzeduration", "0"]
        args += ["-i", str(self.source) if isinstance(self.source, Path) else "pipe:0", "-vn"]
        mp3 = self.target is not None and self.target.path.suffix.lower() == ".mp3"
        s = self.settings
        args += ["-ar", str(s.rate), "-ac", str(s.channels)]
        if mp3:
            args += ["-c:a", "libmp3lame", "-b:a", f"{s.bitrate}k", "-f", "mp3"]
        else:
            args += ["-c:a", f"pcm_s{s.bits}le", "-f", "wav" if self.target else f"s{s.bits}le"]
            if self.target:
                args += ["-rf64", "auto"]
        return args + ["-flush_packets", "1", "fd:" if self.target else "pipe:1"]

    def _write_input(self, pipe: IO[bytes]) -> None:
        if isinstance(self.source, QByteArray):
            reader = QBuffer()
            reader.setData(self.source)
            reader.open(QIODevice.OpenModeFlag.ReadOnly)
            while not self._failed.is_set() and not reader.atEnd():
                pipe.write(reader.read(256 * 1024).data())
        elif isinstance(self.source, PCM):
            while not self._failed.is_set() and (not self._ending.is_set() or not self._queue.empty()):
                try:
                    block = self._queue.get(timeout=0.05)
                except queue.Empty:
                    continue
                pipe.write(block)

    def _finish_wave(self) -> None:
        s = self.settings
        frame = s.channels * (s.bits // 8)
        size = (self.memory.size() - 44) // frame * frame
        self.memory.truncate(size + 44)
        header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", size + 36, b"WAVE", b"fmt ",
                             16, 1, s.channels, s.rate, s.rate * frame, frame, s.bits, b"data", size)
        self.memory.replace(0, 44, header)

    def _copy_export(self, destination: BinaryIO) -> bool:
        """Copy an already encoded take without another lossy encoding pass."""
        assert self.target is not None
        suffix = self.target.path.suffix.lower()
        if isinstance(self.source, QByteArray) and suffix == ".wav":
            self._write_input(destination)
        elif isinstance(self.source, Path) and suffix == self.source.suffix.lower():
            with self.source.open("rb") as recording:
                shutil.copyfileobj(recording, destination, length=256 * 1024)
        else:
            return False
        destination.flush()
        os.fsync(destination.fileno())
        return True

    def run(self) -> None:
        destination = None
        proc = None
        readers: list[threading.Thread] = []
        diagnostics = bytearray()
        errors: list[str] = []
        try:
            if self.target:
                destination = self.target.open()
                if self._copy_export(destination):
                    return
            proc = subprocess.Popen(self._arguments(), stdin=subprocess.PIPE,
                                    stdout=destination or subprocess.PIPE, stderr=subprocess.PIPE,
                                    creationflags=HIDDEN_PROCESS)
            assert proc.stderr is not None and proc.stdin is not None
            stdin = proc.stdin

            def read_stream(pipe: BinaryIO, audio: bool) -> None:
                try:
                    while block := pipe.read1(65536):  # type: ignore[attr-defined]
                        if audio:
                            if self.memory.size() + len(block) > 0xffffffff:
                                raise OSError("In-memory WAV reached its 4 GiB size limit.")
                            self.memory.append(block)
                        else:
                            diagnostics.extend(block)
                            del diagnostics[:-8192]
                            if not self._failed.is_set():
                                self._failed.set()
                                self.failed.emit(diagnostics.decode(errors="replace").strip())
                except (OSError, MemoryError) as exc:
                    errors.append(str(exc) or "Insufficient memory for recording.")
                    proc.kill()
                finally:
                    pipe.close()

            for stream, audio in ((proc.stderr, False), (proc.stdout, True)):
                if stream is not None:
                    thread = threading.Thread(target=read_stream, args=(stream, audio))
                    thread.start()
                    readers.append(thread)

            def feed_input() -> None:
                try:
                    with stdin as pipe:
                        self._write_input(pipe)
                except (OSError, ValueError) as exc:
                    errors.append(str(exc))

            writer = threading.Thread(target=feed_input)
            writer.start()
            code = proc.wait()  # Detect a disk/encoder failure even while capture is paused.
            self._ending.set()
            writer.join()
            for thread in readers:
                thread.join()
            if code or diagnostics or errors:
                raise OSError(diagnostics.decode(errors="replace").strip() or " ".join(errors)
                              or f"FFmpeg exited with status {code}.")
            if destination:
                os.fsync(destination.fileno())
        except (OSError, ValueError, MemoryError) as exc:
            self.error = str(exc) or "Insufficient memory."
        finally:
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
            if destination is not None and self.target:
                try:
                    identity = os.fstat(destination.fileno())
                    destination.close()
                    current = self.target.path.lstat()
                    if not os.path.samestat(identity, current):
                        raise OSError("The recording destination was replaced during capture.")
                    self.written = Target(self.target.path, current)
                except OSError as exc:
                    self.error = str(exc)
                finally:
                    destination.close()
            elif self.target is None:
                self._finish_wave()
