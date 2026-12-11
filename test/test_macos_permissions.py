"""Verify permission dispatch without changing the user's privacy settings."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QObject, Qt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from utils import macos_permissions as permissions
from utils.macos_permissions import MacAccess


class MacPermissionTests(unittest.TestCase):
    def test_read_only_checks_and_requests_use_distinct_native_calls(self) -> None:
        cg = Mock()
        with (patch.object(sys, "platform", "darwin"),
              patch.object(permissions, "_framework", return_value=cg)):
            for access in (MacAccess.INPUT_MONITORING, MacAccess.POST_EVENTS, MacAccess.SCREEN_RECORDING):
                preflight = getattr(cg, f"CGPreflight{access.value}Access")
                request = getattr(cg, f"CGRequest{access.value}Access")
                preflight.return_value = False
                self.assertFalse(permissions.has_access(access))
                preflight.assert_called_once()
                request.assert_not_called()
                request.return_value = False
                with self.assertRaisesRegex(PermissionError, access.pane):
                    permissions.require_access(access)
                request.assert_called_once()

    def test_microphone_completion_never_requests_again(self) -> None:
        status = Qt.PermissionStatus
        for initial, final in ((status.Granted, status.Granted), (status.Denied, status.Denied),
                               (status.Undetermined, status.Denied), (status.Undetermined, status.Granted),
                               (status.Undetermined, status.Undetermined)):
            with self.subTest(initial=initial, final=final), patch.object(QCoreApplication, "instance") as instance:
                app = instance.return_value
                app.checkPermission.side_effect = [initial, final]
                finished = Mock()
                permissions.request_microphone(QObject(), finished)
                if initial == status.Undetermined:
                    finished.assert_not_called()
                    app.requestPermission.call_args.args[2]()
                    app.requestPermission.assert_called_once()
                else:
                    app.requestPermission.assert_not_called()
                finished.assert_called_once()
                self.assertEqual(finished.call_args.args[0] is None, final == status.Granted)

    def test_automation_denial_names_the_target_and_other_errors_retain_details(self) -> None:
        for target in ("Terminal", "Finder"):
            with self.assertRaisesRegex(PermissionError, target):
                permissions.check_automation_result(subprocess.CompletedProcess([], 1, "", "denied (-1743)"), target)
        with self.assertRaisesRegex(OSError, "Window disappeared"):
            permissions.check_automation_result(subprocess.CompletedProcess([], 1, "", "Window disappeared"), "Finder")

    @unittest.skipUnless(sys.platform == "darwin", "Requires a real macOS main bundle")
    def test_relaunched_python_reads_usage_key_and_preserves_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            probe = Path(directory) / "probe.py"
            probe.write_text(
                "import sys\nfrom pathlib import Path\nfrom Foundation import NSBundle\n"
                "from utils.macos_permissions import ConfigStore, ensure_usage_descriptions\n"
                "ConfigStore.user_home = staticmethod(lambda: Path(__file__).parent)\n"
                "key = 'NSMicrophoneUsageDescription'\n"
                "ensure_usage_descriptions(__file__, name='Recorder Test', bundle_id='org.personalscripts.test', "
                "descriptions={key: 'Test microphone input.'})\n"
                "assert NSBundle.mainBundle().objectForInfoDictionaryKey_(key)\n"
                "assert sys.argv[1:] == [sys.executable, sys.prefix, 'argument with spaces']\n",
                encoding="utf-8")
            result = subprocess.run([sys.executable, str(probe), sys.executable, sys.prefix, "argument with spaces"],
                                    env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
