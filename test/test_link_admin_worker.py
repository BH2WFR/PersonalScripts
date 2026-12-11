"""Exercise the same one-shot task protocol without invoking an interactive UAC prompt."""

import multiprocessing
from multiprocessing.process import BaseProcess
from pathlib import Path
import sys
import tempfile
from time import monotonic, sleep
from typing import Any
import unittest
from unittest.mock import Mock, patch

if sys.platform == "win32":
    from multiprocessing.connection import PipeConnection as NoticePipe
else:
    from multiprocessing.connection import Connection as NoticePipe

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools/filesystem/link-utils"), str(ROOT)]

import admin_worker
from link_creation import ConflictAction
from link_inspection import LinkInfo, ScanCounts
from link_jobs import JobControl


def _gui_host(request: dict[str, Any], notices: NoticePipe) -> None:
    """Own the real task connection in a disposable process the test can terminate."""
    def launch(port: int, key: bytes, digest: str) -> None:
        notices.send((port, key, digest))

    def wait_for_overwrite(path: str) -> ConflictAction:
        notices.send(("conflict", path))
        sleep(30)
        return ConflictAction.SKIP_ALL

    job = Mock(spec=admin_worker.AdminJob)
    job.closing = False
    job.isInterruptionRequested.return_value = False
    job.choose_conflict.side_effect = wait_for_overwrite
    with notices, patch.object(admin_worker, "_launch", launch):
        admin_worker.run_admin(request, job)


def _scanning_worker(port: int, key: bytes, digest: str, notices: NoticePipe, blocked: bool) -> None:
    def scan(job: JobControl, root: str) -> tuple[list[LinkInfo], ScanCounts]:
        notices.send("scanning")
        if blocked:
            sleep(30)  # Simulate filesystem I/O that cannot reach a cancellation checkpoint.
        else:
            while not job.isInterruptionRequested():
                sleep(0.01)
            notices.send("stopped")
        return [], ScanCounts()

    with notices, patch.object(admin_worker, "scan_batch", scan):
        admin_worker._serve(port, key, digest)


class WorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.conflicts: list[str] = []
        self.stopped = False
        self.closing = False

    def isInterruptionRequested(self) -> bool:
        return self.stopped

    def advance(self, value: int, total: int) -> None:
        pass

    def choose_conflict(self, path: str) -> ConflictAction:
        self.conflicts.append(path)
        return ConflictAction.OVERWRITE

    def start_child(self, port: int, key: bytes, digest: str) -> None:
        process = multiprocessing.get_context("spawn").Process(target=admin_worker._serve, args=(port, key, digest))
        process.start()

        def close() -> None:
            process.join(5)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
            process.close()
        self.addCleanup(close)

    def test_create_conflict_scan_and_delete_in_separate_processes(self) -> None:
        source = self.root / "源 file.txt"
        source.write_text("source", encoding="utf-8")
        destination = self.root / "out"
        destination.mkdir()
        link = destination / source.name
        link.touch()
        with patch.object(admin_worker, "_launch", self.start_child):
            rows = admin_worker.run_admin({
                "action": "create", "sources": {"files": [str(source)]}, "destination": str(destination),
                "file_type": "HARDLINK", "folder_type": None, "path_mode": "ABSOLUTE", "names": {},
            }, self)
            self.assertEqual(self.conflicts, [str(link)])
            self.assertFalse(rows[0]["error"])
            self.assertTrue(link.samefile(source))
            result = admin_worker.run_admin({"action": "scan", "root": str(destination)}, self)
            record, = admin_worker.unpack_links(result["links"])
            self.assertEqual(record.path, str(link))
            self.assertEqual(result["counts"]["files"], 1)
            result = admin_worker.run_admin({"action": "delete", "links": admin_worker.pack_links([record]),
                                             "destination": "", "relative": False}, self)
            change, = admin_worker.unpack_changes(result)
            self.assertEqual(change.hardlinks_left, 1)
            self.assertFalse(link.exists())
            self.assertEqual(source.read_text(encoding="utf-8"), "source")

    def test_declining_elevation_does_not_start_a_task(self) -> None:
        error = OSError("cancelled")
        setattr(error, "winerror", 1223)
        with patch.object(admin_worker, "_launch", side_effect=error), self.assertRaisesRegex(OSError, "cancelled"):
            admin_worker.run_admin({"action": "scan", "root": str(self.root)}, self)

    def test_stop_at_conflict_preserves_completed_work_and_existing_destination(self) -> None:
        files = [self.root / name for name in ("first", "second", "third")]
        for path in files:
            path.touch()
        out = self.root / "out"
        out.mkdir()
        (out / "second").write_bytes(b"keep")

        def stop(path: str) -> ConflictAction:
            self.stopped = True
            return ConflictAction.SKIP_ALL

        with patch.object(admin_worker, "_launch", self.start_child), patch.object(self, "choose_conflict", stop):
            rows = admin_worker.run_admin({
                "action": "create", "sources": {"files": list(map(str, files))}, "destination": str(out),
                "file_type": "HARDLINK", "folder_type": None, "path_mode": "ABSOLUTE", "names": {},
            }, self)
        self.assertEqual(len(rows), 2)
        self.assertTrue((out / "first").samefile(files[0]))
        self.assertTrue(rows[1]["skipped"])
        self.assertEqual((out / "second").read_bytes(), b"keep")
        self.assertFalse((out / "third").exists())

    def start_host(self, request: dict[str, Any]) -> tuple[BaseProcess, NoticePipe, tuple[int, bytes, str]]:
        ctx = multiprocessing.get_context("spawn")
        receive, send = ctx.Pipe(duplex=False)
        self.addCleanup(receive.close)
        host = ctx.Process(target=_gui_host, args=(request, send))
        host.start()
        send.close()
        self.addCleanup(self.reap, host)
        self.assertTrue(receive.poll(8), "GUI did not start a task")
        return host, receive, receive.recv()

    @staticmethod
    def reap(process: BaseProcess) -> None:
        if process.is_alive():
            process.kill()
        process.join(5)
        process.close()

    def test_gui_killed_during_overwrite_confirmation(self) -> None:
        files = [self.root / name for name in ("completed", "conflict", "pending")]
        for source in files:
            source.touch()
        out = self.root / "out"
        out.mkdir()
        (out / "conflict").write_bytes(b"original")
        host, notices, args = self.start_host({
            "action": "create", "sources": {"files": list(map(str, files))}, "destination": str(out),
            "file_type": "HARDLINK", "folder_type": None, "path_mode": "ABSOLUTE", "names": {},
        })
        worker = multiprocessing.get_context("spawn").Process(target=admin_worker._serve, args=args)
        worker.start()
        self.addCleanup(self.reap, worker)
        self.assertTrue(notices.poll(8))
        self.assertEqual(notices.recv(), ("conflict", str(out / "conflict")))
        host.kill()
        host.join(5)
        worker.join(8)
        self.assertEqual(worker.exitcode, 0)
        self.assertTrue((out / "completed").samefile(files[0]))
        self.assertEqual((out / "conflict").read_bytes(), b"original")
        self.assertFalse((out / "pending").exists())

    def test_gui_death_stops_scans_even_when_io_is_blocked(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        for blocked in (False, True):
            with self.subTest(blocked=blocked):
                host, _, args = self.start_host({"action": "scan", "root": str(self.root)})
                receive, send = ctx.Pipe(duplex=False)
                self.addCleanup(receive.close)
                worker = ctx.Process(target=_scanning_worker, args=(*args, send, blocked))
                worker.start()
                self.addCleanup(self.reap, worker)
                send.close()
                self.assertTrue(receive.poll(8))
                self.assertEqual(receive.recv(), "scanning")
                start = monotonic()
                host.kill()
                host.join(5)
                worker.join(admin_worker._DISCONNECT_GRACE_SECONDS + 3)
                self.assertEqual(worker.exitcode, 1 if blocked else 0)
                if blocked:
                    self.assertGreaterEqual(monotonic() - start, admin_worker._DISCONNECT_GRACE_SECONDS)
                else:
                    self.assertEqual(receive.recv(), "stopped")
