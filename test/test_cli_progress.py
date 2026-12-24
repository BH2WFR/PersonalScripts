"""Exercise console redraws and representative tool loops without running system commands."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from utils import CEraseLine, CRst, Console, Environment, FLCyan, Input, Progress


def _tool(relative_path: str) -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "tools" / relative_path
    spec = importlib.util.spec_from_file_location(f"test_progress_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {spec.name: module}), patch.object(sys, "path", sys.path.copy()):
        spec.loader.exec_module(module)
    return module


class TerminalProgressTests(unittest.TestCase):
    def setUp(self) -> None:
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.terminal = self.enterContext(redirect_stderr(io.StringIO()))

    def test_redirected_or_disabled_skips_rendering_and_labels(self) -> None:
        label = Mock(side_effect=AssertionError("unexpected label formatting"))
        items = range(1000)
        self.assertEqual(list(Progress.track(iter(items), "Reading", "line", label=label)), list(items))
        with patch.object(Console, "enable_ansi_output", return_value=True):
            self.assertEqual(list(Progress.track(items, "Reading", "line", enabled=False, label=label)), list(items))
        self.assertEqual(self.terminal.getvalue(), "")
        self.assertEqual(self.output.getvalue(), "")

    def test_interrupted_batch_clears_even_with_narrower_terminal(self) -> None:
        with (patch.object(Console, "enable_ansi_output", return_value=True),
              patch("utils.progress._columns", return_value=110) as columns,
              self.assertRaises(KeyboardInterrupt), Progress("Hashing", "digest", 20, initial=5) as bar):
            bar.status("中文\nfile\r\t" + CEraseLine + "长" * 1000)
            bar.update()
            Progress.write("keep this warning")
            columns.return_value = 24
            bar.clear()
            bar.status("x" * 100)
            raise KeyboardInterrupt
        data = self.terminal.getvalue()
        self.assertIn("5/20", data)
        self.assertIn("6/20", data)
        self.assertIn("中文", data)
        self.assertNotIn("\n", data)
        self.assertNotIn("\t", data)
        self.assertNotIn(CEraseLine, data.replace("\r" + CEraseLine, ""))
        frames = [s.removeprefix(CEraseLine) for s in data.split("\r") if s]
        self.assertTrue(all(Console.display_width(s) <= 110 for s in frames))
        self.assertLessEqual(Console.display_width(frames[-2]), 24)
        self.assertTrue(data.endswith(CEraseLine + "\r"))
        self.assertEqual(self.output.getvalue(), "keep this warning\n")

    def test_status_throttling_and_streaming(self) -> None:
        source = iter(range(10_000))
        count = 0
        label = Mock(side_effect=str)
        with (patch.object(Console, "enable_ansi_output", return_value=True),
              patch("utils.progress.time.monotonic", return_value=10.0)):
            for item in Progress.track(source, "Scanning", "dir", label=label):
                self.assertEqual(item, count)
                count += 1
        self.assertEqual(count, 10_000)
        label.assert_called_once_with(0)
        self.assertNotIn("\n", self.terminal.getvalue())

    def test_command_discards_chatter_and_bounds_error_tail(self) -> None:
        command = [sys.executable, "-c", "print('working\\r' * 1000 + 'done')"]
        with Progress("Processing", "file", 2) as bar:
            self.assertEqual(bar.run(command), 0)
            self.assertEqual(self.terminal.getvalue(), "")
            command[-1] = "print('line\\n' * 1000 + 'failed'); raise SystemExit(9)"
            self.assertEqual(bar.run(command), 9)
        self.assertEqual(self.terminal.getvalue().splitlines(), ["line"] * 5 + ["failed"])
        self.assertEqual(self.output.getvalue(), "")

    def test_colored_wrapped_report_rows(self) -> None:
        self.assertEqual(Console.display_rows(f"{FLCyan}中文abc{CRst}\n\n123456", 6), 4)

    def test_event_logs_continue_after_failure_without_per_channel_lines(self) -> None:
        cleaner = _tool("windows/event-log-cleaner.py")
        channels = [f"Channel-{i}" for i in range(100)]
        success = subprocess.CompletedProcess([], 0)
        results = [success, OSError("busy"), subprocess.CompletedProcess([], 1, "", "denied")] + [success] * 97
        with patch.object(cleaner, "_run_wevtutil", side_effect=results) as run:
            summary = cleaner._clear_event_logs("unused", channels)
        self.assertEqual(run.call_count, len(channels))
        self.assertEqual((summary.total, summary.cleared), (100, 98))
        self.assertEqual([failure.detail for failure in summary.failures], ["busy", "denied"])
        self.assertEqual(self.output.getvalue() + self.terminal.getvalue(), "")

    def test_short_power_viewport_leaves_room_for_the_cursor(self) -> None:
        viewer = _tool("others/power-status-viewer.py")
        report = "\n".join([f"{FLCyan}电源{CRst} " + "a" * 21] * 200)
        frame = viewer._live_frame(report, "Exit", 24, 12)
        self.assertLess(Console.display_rows(frame, 24), 12)
        self.assertIn("--once", frame)
        self.assertEqual(viewer._live_frame("OK", "Exit", 80, 10), "OK\n\nExit")

    def test_macos_target_stream_skips_child_links_and_visits_root_last(self) -> None:
        tool = _tool("macos/quarantine-remover.py")
        with (patch.object(tool.os.path, "isdir", return_value=True),
              patch.object(tool.os.path, "islink", side_effect=lambda path: path.endswith("link")),
              patch.object(tool.os, "walk", return_value=[("root", ["folder", "link"], ["a", "b"])])):
            paths = list(tool._targets(["root"], True, []))
        self.assertEqual([Path(p).name for p in paths], ["folder", "a", "b", "root"])

    def test_rclone_transfers_only_tagged_stats_to_the_status_field(self) -> None:
        app = _tool("network/rclone-sync.py").load_app()
        task = app.schema_ops.SyncTask(mode="copy", local_path="a", remote_path="b")
        with patch.object(Console, "enable_ansi_output", return_value=True):
            command = app.backend.to_command(task, "rclone")
        self.assertIn("--stats-one-line", command)
        self.assertNotIn("--stats-one-line", app.backend.to_command(task, "rclone"))
        prefix = app.backend._STATS_PREFIX
        proc = Mock(returncode=0, stderr=io.StringIO(
            f"NOTICE: {prefix} 50%, ETA 1s\nNOTICE: dry-run file\nERROR: cannot copy\n"
        ))
        progress = Mock(spec=Progress)
        with patch.object(app.backend.subprocess, "Popen", return_value=proc):
            result = app.backend._run_interruptible(command, progress=progress)
        self.assertEqual(result.returncode, 0)
        proc.wait.assert_called_once()
        progress.status.assert_called_once_with("50%, ETA 1s")
        self.assertEqual(self.terminal.getvalue(), "NOTICE: dry-run file\nERROR: cannot copy\n")

    def test_hashes_keep_every_result_without_printing_tasks(self) -> None:
        hasher = _tool("filesystem/openssl-file-hasher.py")
        files = [hasher.FileInput(str(i), str(i), False) for i in range(12)]
        with patch.object(hasher, "_calculate_hash", side_effect=lambda _, item, alg: (item.input_path, alg)):
            results = hasher._calculate_all("unused", files, ["sha256", "sha512"])
        self.assertEqual(results, [(str(i), alg) for i in range(12) for alg in ("sha256", "sha512")])
        self.assertEqual(self.output.getvalue() + self.terminal.getvalue(), "")

    def test_downloads_keep_summary_and_failures_without_echoing_headers(self) -> None:
        tool = _tool("download/yt-dlp-m3u8-downloader.py")
        with (patch.object(sys, "argv", ["tool", "first", "second"]),
              patch.object(Environment, "check_commands", return_value=True),
              patch.object(Input, "resolve_output_path", return_value="out"),
              patch.object(Input, "read_stdin_multiline", return_value=[]),
              patch.object(Input, "prompt", side_effect=["name", "Header: private"]),
              patch.object(Progress, "run", side_effect=[0, 2]) as run):
            self.assertEqual(tool.main(), 0)
        self.assertEqual(run.call_count, 2)
        self.assertIn("Header: private", run.call_args.args[0])
        output = self.output.getvalue()
        self.assertNotIn("private", output)
        self.assertNotIn("first", output)
        self.assertIn("second", output)
        self.assertIn("Succeed: 1", output)
        self.assertIn("Failed: 1", output)


if __name__ == "__main__":
    unittest.main()
