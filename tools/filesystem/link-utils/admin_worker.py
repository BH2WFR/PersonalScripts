"""One Windows UAC request per filesystem batch. Only JSON data crosses the process boundary."""

import hashlib
import hmac
import json
import os
import secrets
import select
import socket
import subprocess
import sys
from dataclasses import asdict, fields
from multiprocessing.connection import Connection
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from time import monotonic
from typing import Any, Protocol

if __name__ == "__main__":
    # Isolated Python startup deliberately excludes the working directory.
    directory = Path(__file__).resolve().parent
    sys.path[:0] = [str(directory), str(directory.parents[2])]

from link_creation import ConflictAction, LinkSources, TargetPathMode
from link_inspection import LinkInfo, LinkType
from link_jobs import Change, JobControl, change_batch, create_batch, scan_batch


# Allow an in-flight replacement or rollback to finish after the GUI disappears.
_DISCONNECT_GRACE_SECONDS = 5


def pack_links(links: list[LinkInfo]) -> dict[str, Any]:
    """Encode a cycle's member paths once even when every member is selected."""
    groups: dict[str, tuple[str, ...]] = {}
    records = []
    attributes = [f for f in fields(LinkInfo) if f.name not in ("kind", "cycle_members")]
    for link in links:
        row = {f.name: value for f in attributes if (value := getattr(link, f.name)) != f.default}
        row["kind"] = link.kind.name
        if link.cycle_members:
            group = link.cycle_members[0]
            groups[group] = link.cycle_members
            row["group"] = group
        records.append(row)
    return {"groups": groups, "records": records}


def unpack_links(data: dict[str, Any]) -> list[LinkInfo]:
    groups = {key: tuple(paths) for key, paths in data["groups"].items()}
    links = []
    for row in data["records"]:
        values = dict(row)
        values["kind"] = LinkType[values["kind"]]
        if "group" in values:
            values["cycle_members"] = groups[values.pop("group")]
        for key in ("identity", "target_link_identity"):
            if key in values:
                values[key] = tuple(values[key])
        links.append(LinkInfo(**values))
    return links


def unpack_changes(data: dict[str, Any]) -> list[Change]:
    current = {link.path: link for link in unpack_links(data["links"])}
    return [Change(path, current.get(path), error, remaining, refreshed)
            for path, error, remaining, refreshed in data["changes"]]


def _execute(request: dict[str, Any], job: JobControl) -> Any:
    action = request["action"]
    if action == "scan":
        links, counts = scan_batch(job, request["root"])
        return {"links": pack_links(links), "counts": asdict(counts)}
    if action == "create":
        file_type, folder_type = request["file_type"], request["folder_type"]
        rows = create_batch(job, LinkSources(**request["sources"]), request["destination"],
                            LinkType[file_type] if file_type else None, LinkType[folder_type] if folder_type else None,
                            TargetPathMode[request["path_mode"]], request["names"])
        return [asdict(row) for row in rows]
    changes = change_batch(job, unpack_links(request["links"]), action, request["destination"], request["relative"])
    return {"changes": [(c.path, c.error, c.hardlinks_left, c.refreshed) for c in changes],
            "links": pack_links([c.current for c in changes if c.current is not None])}


def _send(channel: Connection, event: str, value: Any = None) -> None:
    channel.send_bytes(json.dumps([event, value], separators=(",", ":")).encode())


class _WorkerControl:
    def __init__(self, channel: Connection) -> None:
        self.channel = channel
        self.stopped = Event()
        self.disconnected = Event()
        self.finished = Event()
        self.answers: SimpleQueue[ConflictAction] = SimpleQueue()
        self.next_progress = 0.0

    def listen(self) -> None:
        """Read GUI messages even while the filesystem thread is blocked."""
        try:
            while True:
                event, value = json.loads(self.channel.recv_bytes(1024))
                if event == "answer":
                    self.answers.put(ConflictAction[value])
                elif event == "stop":
                    self.stop()
                else:
                    raise ValueError("Invalid GUI control message")
        except (EOFError, OSError, ValueError, KeyError, TypeError):
            self.disconnected.set()
            self.stop()
            if not self.finished.wait(_DISCONNECT_GRACE_SECONDS):
                # Only this single-use worker exits. The GUI owns the sole peer socket.
                os._exit(1)

    def stop(self) -> None:
        self.stopped.set()
        self.answers.put(ConflictAction.SKIP_ALL)

    def isInterruptionRequested(self) -> bool:
        return self.stopped.is_set()

    def advance(self, value: int, total: int) -> None:
        now = monotonic()
        if not self.disconnected.is_set() and (value == total or now >= self.next_progress):
            _send(self.channel, "progress", (value, total))
            self.next_progress = now + 0.1

    def choose_conflict(self, path: str) -> ConflictAction:
        if self.stopped.is_set():
            return ConflictAction.SKIP_ALL
        _send(self.channel, "conflict", path)
        answer = self.answers.get()
        return ConflictAction.SKIP_ALL if self.stopped.is_set() else answer


def _serve(port: int, key: bytes, digest: str) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=10) as peer:
        peer.sendall(key)
        peer.setblocking(True)
        with Connection(peer.dup().detach()) as channel:
            try:
                payload = channel.recv_bytes()
            except (ConnectionError, EOFError):
                return  # GUI exited before submitting the approved task.
            if not hmac.compare_digest(hashlib.sha256(payload).hexdigest(), digest):
                raise ValueError("Task differs from the approved request")
            control = _WorkerControl(channel)
            reader = Thread(target=control.listen, name="link-gui-control", daemon=True)
            reader.start()
            try:
                request = json.loads(payload)
                if control.disconnected.is_set():
                    return
                try:
                    result = _execute(request, control)
                except Exception as exc:
                    if not control.disconnected.is_set():
                        _send(channel, "error", str(exc) or type(exc).__name__)
                else:
                    if not control.disconnected.is_set():
                        _send(channel, "result", result)
            except ConnectionError:
                return  # The GUI can also disappear while a reply is being written.
            finally:
                control.finished.set()
                try:
                    peer.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass  # Already disconnected.
                reader.join()


def _launch(port: int, key: bytes, digest: str) -> None:
    from utils._windows_elevation import start_elevated_executable
    script = Path(__file__).resolve()
    args = ["-I", "-B", str(script), str(port), key.hex(), digest]
    start_elevated_executable(sys.executable, subprocess.list2cmdline(args), str(script.parent), hidden=True)


class AdminJob(JobControl, Protocol):
    closing: bool


def run_admin(request: dict[str, Any], job: AdminJob) -> Any:
    """Launch an authenticated, one-shot worker and relay progress, conflicts and cancellation."""
    if job.isInterruptionRequested():
        raise InterruptedError("Stopped before the administrator operation started.")
    payload = json.dumps(request, separators=(",", ":")).encode()
    key = secrets.token_bytes(32)
    with socket.socket() as listener:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        try:
            _launch(listener.getsockname()[1], key, hashlib.sha256(payload).hexdigest())
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1223:
                raise OSError("Administrator request cancelled. No operation was started.") from exc
            raise
        deadline = monotonic() + 30
        listener.settimeout(0.2)
        while monotonic() < deadline:
            if job.isInterruptionRequested():
                raise InterruptedError("Stopped before the administrator operation started.")
            try:
                peer, _ = listener.accept()
            except TimeoutError:
                continue
            with peer:
                peer.settimeout(2)
                with peer.makefile("rb") as handshake:
                    try:
                        if not hmac.compare_digest(handshake.read(len(key)), key):
                            continue
                    except TimeoutError:
                        continue
                peer.setblocking(True)
                channel = Connection(peer.detach())
                break
        else:
            raise OSError("The administrator process did not connect.")

    with channel:
        if job.isInterruptionRequested():
            raise InterruptedError("Stopped before the administrator operation started.")
        channel.send_bytes(payload)
        stopping = False
        try:
            while True:
                if job.closing:
                    # Leaving this context closes the GUI's endpoint even if the worker is stuck.
                    raise InterruptedError("Window closed during the administrator operation.")
                if select.select([channel.fileno()], [], [], 0.1)[0]:
                    event, value = json.loads(channel.recv_bytes())
                    if event == "result":
                        return value
                    if event == "error":
                        raise OSError(value)
                    if event == "progress":
                        job.advance(*value)
                    elif event == "conflict" and not stopping:
                        answer = job.choose_conflict(value)
                        if not job.isInterruptionRequested():
                            _send(channel, "answer", answer.name)
                if job.isInterruptionRequested() and not stopping:
                    _send(channel, "stop")
                    stopping = True
        except (EOFError, ConnectionError) as exc:
            raise OSError("The administrator process disconnected. Scan again to check completed changes.") from exc


if __name__ == "__main__":
    from utils.system import System
    if sys.platform != "win32" or not System.is_elevated():
        sys.exit(1)
    _serve(int(sys.argv[1]), bytes.fromhex(sys.argv[2]), sys.argv[3])
