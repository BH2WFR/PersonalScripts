"""Exercise real Windows ACLs only on temporary, empty test files and folders."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from utils import CRst, FGray, FLCyan, FLGreen, FLRed, FLYellow, Console, System

if sys.platform == "win32":
    import _winapi
    import ntsecuritycon as rights
    import win32security as security
    from tools.windows import _file_permissions as permissions


SCRIPT = Path(__file__).resolve().parents[1] / "tools/windows/file-permission-repair.py"
SPEC = spec_from_file_location("file_permission_repair", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
app = module_from_spec(SPEC)
sys.modules[SPEC.name] = app
SPEC.loader.exec_module(app)


class StartupTests(unittest.TestCase):
    def test_summary_uses_two_colored_lines(self) -> None:
        output = StringIO()
        with redirect_stdout(output):
            app._Results(unchanged=7).print_summary(0)
        self.assertEqual(output.getvalue().splitlines(), [
            f"  {FLCyan}Already granted: 7{CRst}    {FLYellow}Repair needed: 0{CRst}",
            f"  {FLGreen}SUCCEED: 0{CRst}    {FGray}SKIPPED: 0{CRst}    {FLRed}FAILED: 0{CRst}",
        ])

    def test_help_precedes_elevation_and_input(self) -> None:
        output = StringIO()
        with (patch.object(sys, "argv", [str(SCRIPT), "-h"]), redirect_stdout(output),
              patch.object(System, "restart_elevated") as elevate, self.assertRaises(SystemExit) as result):
            app.main()
        self.assertEqual(result.exception.code, 0)
        self.assertIn("FILE PERMISSION REPAIR", output.getvalue())
        for flag in ("--everyone", "--one-level", "--recursive", "--dry-run", "--yes"):
            self.assertIn(flag, output.getvalue())
        self.assertNotIn("--_caller", output.getvalue())
        elevate.assert_not_called()

    def test_invalid_cli_arguments_fail_before_elevation(self) -> None:
        for args in (
            ["a", "b"], [" "], ["--everyone"], ["--one-level"], ["-r"], ["--dry-run"], ["-y"],
            ["a", "--one-level", "--recursive"], ["--dry-run", "-y", "a"], ["a", "--ever"],
        ):
            with (self.subTest(args=args), patch.object(sys, "argv", [str(SCRIPT), *args]),
                  patch.object(System, "restart_elevated") as elevate, redirect_stderr(StringIO()),
                  self.assertRaises(SystemExit) as result):
                app.main()
            self.assertEqual(result.exception.code, 2)
            elevate.assert_not_called()

    def test_unsupported_platform_does_not_elevate(self) -> None:
        with (patch.object(sys, "platform", "linux"), patch.object(sys, "argv", [str(SCRIPT)]),
              patch.object(System, "restart_elevated") as elevate, redirect_stdout(StringIO())):
            self.assertEqual(app.main(), 1)
        elevate.assert_not_called()


@unittest.skipUnless(sys.platform == "win32", "Windows security descriptors")
class PermissionRepairTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.world = permissions.everyone()
        try:
            self.user = permissions.current_user(None)
        except PermissionError as exc:
            self.skipTest(str(exc))

    def _restrict(self, path: Path, *, deny: bool = False, allow: int = 0) -> None:
        """Keep cleanup rights, while only the elevated administrator has full access."""
        self.assertTrue(path.is_relative_to(self.root))
        acl = security.ACL()
        if deny:
            acl.AddAccessDeniedAceEx(security.ACL_REVISION, 0, rights.FILE_WRITE_DATA, self.user.sid)
        admin = security.CreateWellKnownSid(security.WinBuiltinAdministratorsSid)
        acl.AddAccessAllowedAceEx(security.ACL_REVISION, 0, rights.FILE_ALL_ACCESS, admin)
        acl.AddAccessAllowedAceEx(security.ACL_REVISION, 0, rights.FILE_GENERIC_READ | rights.DELETE |
                                  rights.WRITE_DAC | allow, self.user.sid)
        security.SetNamedSecurityInfo(
            str(path), security.SE_FILE_OBJECT,
            security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, acl, None,
        )

    @staticmethod
    def _snapshot(path: Path) -> str:
        flags = security.DACL_SECURITY_INFORMATION | security.OWNER_SECURITY_INFORMATION
        sd = security.GetNamedSecurityInfo(str(path), security.SE_FILE_OBJECT, flags)
        return security.ConvertSecurityDescriptorToStringSecurityDescriptor(sd, security.SDDL_REVISION_1, flags)

    def _invoke(
        self, *args: str, paths: Sequence[str] = (), answers: Sequence[str] = (), interactive: bool = False,
    ) -> tuple[int, str]:
        """Exercise the entry point, checking the exact arguments forwarded for elevation."""
        output = StringIO()
        with (patch.object(sys, "stdin", StringIO("\n".join(f'"{path}"' for path in paths))),
              patch.object(sys, "argv", [str(SCRIPT), *args]),
              patch.object(Console, "has_interactive_input", return_value=interactive),
              patch.object(System, "restart_elevated") as elevate, patch("builtins.input", side_effect=answers) as ask,
              redirect_stdout(output), redirect_stderr(output)):
            result = app.main()
        elevate.assert_called_once_with(entry=str(SCRIPT), args=["--_caller-pid", str(os.getpid()), *args])
        self.assertEqual(ask.call_count, len(answers), output.getvalue())
        return result, output.getvalue()

    def _interact(self, paths: list[str], answers: list[str]) -> tuple[int, str]:
        return self._invoke(paths=paths, answers=answers, interactive=True)

    def test_cli_defaults_to_current_user_and_confirms_only_the_repair(self) -> None:
        path = self.root / "one file.txt"
        path.touch()
        self._restrict(path)
        before = self._snapshot(path)
        status, output = self._invoke(str(path), answers=[""], interactive=True)
        self.assertEqual(status, 0, output)
        self.assertEqual(self._snapshot(path), before)
        status, output = self._invoke(str(path))
        self.assertNotEqual(status, 0)
        self.assertIn("--yes", output)
        self.assertEqual(self._snapshot(path), before)
        status, output = self._invoke(str(path), answers=["y"], interactive=True)
        self.assertEqual(status, 0, output)
        self.assertIsNone(permissions.inspect_target(str(path), self.user))
        self.assertIsNotNone(permissions.inspect_target(str(path), self.world))

    def test_cli_glob_applies_the_specified_depth_to_each_directory(self) -> None:
        for depth, flags in enumerate((["-y"], ["--one-level", "--yes"], ["-ry"])):
            with self.subTest(flags=flags):
                base = self.root / str(depth)
                items: list[tuple[Path, int]] = []
                for name in ("dir A", "dir B"):
                    folder = base / name
                    child = folder / "child"
                    child.mkdir(parents=True)
                    file = child / "nested"
                    file.touch()
                    items.extend(((folder, 0), (child, 1), (file, 2)))
                for path, _ in reversed(items):
                    self._restrict(path)
                status, output = self._invoke(str(base / "dir ?"), *flags)
                self.assertEqual(status, 0, output)
                self.assertIn(f"SUCCEED: {2 * (depth + 1)}", output)
                for path, level in items:
                    self.assertEqual(permissions.inspect_target(str(path), self.user) is None, level <= depth, path)

    def test_cli_dry_run_limits_preview_and_never_changes_permissions(self) -> None:
        files = [self.root / f"{i:02}.txt" for i in range(app._PREVIEW_LIMIT + 2)]
        for path in files:
            path.touch()
            self._restrict(path)
        before = [self._snapshot(path) for path in files]
        with (patch.object(permissions, "repair") as repair, patch.object(permissions, "current_user") as lookup):
            status, output = self._invoke("--everyone", str(self.root / "*.txt"), "--dry-run")
        self.assertEqual(status, 0, output)
        self.assertIn(f"Repair needed: {len(files)}", output)
        self.assertIn("... and 2 more", output)
        self.assertNotIn(str(files[-1]), output)
        repair.assert_not_called()
        lookup.assert_not_called()
        self.assertEqual([self._snapshot(path) for path in files], before)

    def test_cli_literal_brackets_take_precedence_over_pattern(self) -> None:
        literal, other = self.root / "[1].txt", self.root / "1.txt"
        for path in (literal, other):
            path.touch()
            self._restrict(path)
        status, output = self._invoke("--everyone", "-y", str(literal))
        self.assertEqual(status, 0, output)
        self.assertIsNone(permissions.inspect_target(str(literal), self.world))
        self.assertIsNotNone(permissions.inspect_target(str(other), self.world))

    def test_cli_unmatched_pattern_fails_without_prompting(self) -> None:
        status, output = self._invoke(str(self.root / "*.absent"), "-y")
        self.assertEqual(status, 1)
        self.assertIn("No accessible matches", output)

    def test_cli_yes_never_bypasses_the_system_path_confirmation(self) -> None:
        with (patch.dict(os.environ, {"SystemRoot": str(self.root)}),
              patch.object(permissions, "inspect_target") as inspect):
            status, output = self._invoke(str(self.root), "--recursive", "-y")
            self.assertNotEqual(status, 0, output)
            self.assertIn("interactive terminal", output)
            status, output = self._invoke(str(self.root), "-ry", answers=["n"], interactive=True)
            self.assertEqual(status, 0, output)
            self.assertIn("No changes made", output)
            inspect.assert_not_called()

    def test_filtered_admin_token_and_idempotent_user_grant(self) -> None:
        path = self.root / "file.txt"
        path.touch()
        self._restrict(path)
        assert self.user.token is not None
        self.assertFalse(security.GetTokenInformation(int(self.user.token), security.TokenElevation))
        before = self._snapshot(path)
        identity = permissions.inspect_target(str(path), self.user)
        assert identity is not None
        self.assertEqual(self._snapshot(path), before)
        self.assertTrue(permissions.repair(str(path), identity, self.user))
        after = self._snapshot(path)
        self.assertTrue(after.startswith(before), after)
        self.assertNotIn(";;;WD)", after)
        self.assertIsNone(permissions.inspect_target(str(path), self.user))
        self.assertFalse(permissions.repair(str(path), identity, self.user))
        self.assertEqual(self._snapshot(path), after)

    def test_caller_token_and_real_file_write(self) -> None:
        if System.is_elevated():
            with self.assertRaises(PermissionError):
                permissions.current_user(os.getpid())
            return
        caller = permissions.current_user(os.getpid())
        self.assertEqual(caller.sid, self.user.sid)
        path = self.root / "before-and-after.txt"
        path.touch()
        self._restrict(path)
        with self.assertRaises(PermissionError):
            path.write_bytes(b"denied")
        identity = permissions.inspect_target(str(path), caller)
        assert identity is not None
        self.assertTrue(permissions.repair(str(path), identity, caller))
        path.write_bytes(b"allowed")
        self.assertEqual(path.read_bytes(), b"allowed")

    def test_directory_grant_preserves_inheritable_rules_and_child_acl(self) -> None:
        folder = self.root / "folder"
        folder.mkdir()
        self._restrict(folder, allow=permissions.MODIFY)
        sd = security.GetNamedSecurityInfo(str(folder), security.SE_FILE_OBJECT, security.DACL_SECURITY_INFORMATION)
        acl = sd.GetSecurityDescriptorDacl()
        flags = security.OBJECT_INHERIT_ACE | security.CONTAINER_INHERIT_ACE | security.INHERIT_ONLY_ACE
        acl.AddAccessAllowedAceEx(security.ACL_REVISION, flags, rights.FILE_ALL_ACCESS, self.user.sid)
        acl.AddAccessAllowedAceEx(security.ACL_REVISION, flags, rights.FILE_GENERIC_READ, self.world.sid)
        security.SetNamedSecurityInfo(str(folder), security.SE_FILE_OBJECT, security.DACL_SECURITY_INFORMATION,
                                      None, None, acl, None)
        child = folder / "before"
        child.touch()
        before = self._snapshot(child)
        parent = self._snapshot(folder)
        identity = permissions.inspect_target(str(folder), self.world)
        assert identity is not None
        self.assertTrue(permissions.repair(str(folder), identity, self.world))
        self.assertTrue(self._snapshot(folder).startswith(parent))
        self.assertEqual(self._snapshot(child), before)
        later = folder / "after"
        later.touch()
        self.assertEqual(self._snapshot(later), before)
        self.assertIsNotNone(permissions.inspect_target(str(later), self.world))

    def test_everyone_is_checked_independently_of_the_user(self) -> None:
        path = self.root / "already accessible.txt"
        path.touch()
        self._restrict(path, allow=permissions.MODIFY)
        self.assertIsNone(permissions.inspect_target(str(path), self.user))
        self.assertIsNotNone(permissions.inspect_target(str(path), self.world))
        status, output = self._interact([str(path)], ["2", "Y"])
        self.assertEqual(status, 0, output)
        self.assertIn(f"{FLGreen}SUCCEED: 1{CRst}", output)
        self.assertIn(f"{FLYellow}Repair needed: 0{CRst}", output)
        self.assertIn(";;;WD)", self._snapshot(path))
        self.assertIsNone(permissions.inspect_target(str(path), self.world))
        self.assertNotIn("Directory scope", output)

    def test_all_depths_apply_once_to_the_entire_wildcard_batch(self) -> None:
        for depth in range(3):
            with self.subTest(depth=depth):
                base = self.root / str(depth)
                base.mkdir()
                files: list[tuple[Path, int]] = []
                for name in ("dir A", "dir B"):
                    folder = base / name
                    sub = folder / "child"
                    sub.mkdir(parents=True)
                    (folder / "note.txt").touch()
                    (sub / "grandchild").touch()
                    files.extend([(folder, 0), (folder / "note.txt", 1), (sub, 1), (sub / "grandchild", 2)])
                single = base / "single.txt"
                single.touch()
                files.append((single, 0))
                for path, _ in reversed(files):
                    self._restrict(path)
                before = {path: self._snapshot(path) for path, _ in files}
                status, output = self._interact(
                    [str(base / "dir ?"), str(base / "singl[e].txt"), str(single).upper()],
                    ["", str(depth + 1), "y"],
                )
                self.assertEqual(status, 0, output)
                self.assertIn(f"SUCCEED: {sum(level <= depth for _, level in files)}", output)
                for path, level in files:
                    if level <= depth:
                        self.assertIsNone(permissions.inspect_target(str(path), self.user), path)
                    else:
                        self.assertEqual(self._snapshot(path), before[path])

    def test_overlap_preserves_each_explicit_root_depth_without_duplicates(self) -> None:
        child = self.root / "child"
        child.mkdir()
        file = child / "file"
        file.touch()
        folder = child / "folder"
        folder.mkdir()
        deep = folder / "file"
        deep.touch()
        results = app._Results()
        selected, directories = app._select_paths([str(child), str(self.root), str(file)], results)
        for depth in app._Depth:
            targets = list(app._targets(selected, directories, depth, results))
            expected = [self.root, child, file]
            if depth != app._Depth.SELF:
                expected.append(folder)
            if depth == app._Depth.TREE:
                expected.append(deep)
            self.assertCountEqual(targets, [str(path) for path in expected])

    def test_cancel_and_explicit_deny_preserve_permissions(self) -> None:
        path = self.root / "sample"
        path.touch()
        self._restrict(path)
        before = self._snapshot(path)
        status, output = self._interact([str(path)], ["1", ""])
        self.assertEqual(status, 0, output)
        self.assertEqual(self._snapshot(path), before)
        self._restrict(path, deny=True)
        before = self._snapshot(path)
        status, output = self._interact([str(path)], ["1"])
        self.assertEqual(status, 1, output)
        self.assertIn(f"{FLRed}FAILED: 1{CRst}", output)
        self.assertEqual(self._snapshot(path), before)

    def test_inherited_deny_is_not_overridden_by_an_explicit_grant(self) -> None:
        # Simulate inheritance in memory, including a deny-only Administrators group.
        for recipient, denied in ((self.user, "WD"), (self.world, "BA")):
            with self.subTest(denied=denied):
                sd = security.ConvertStringSecurityDescriptorToSecurityDescriptor(
                    f"O:SYG:SYD:(D;ID;0x2;;;{denied})", security.SDDL_REVISION_1,
                )
                with self.assertRaisesRegex(PermissionError, "inherited deny"):
                    permissions._proposed_acl(sd, recipient)
                self.assertEqual(sd.GetSecurityDescriptorDacl().GetAceCount(), 1)

    def test_system_directory_warning_defaults_to_cancel_before_scanning(self) -> None:
        with (patch.dict(os.environ, {"SystemRoot": str(self.root)}),
              patch.object(permissions, "inspect_target") as inspect):
            status, output = self._interact([str(self.root)], ["1", "3", ""])
        self.assertEqual(status, 0, output)
        self.assertIn("system security", output)
        inspect.assert_not_called()

    def test_failed_token_lookup_does_not_fall_back_to_everyone(self) -> None:
        with (patch.object(permissions, "current_user", side_effect=PermissionError("No token")),
              patch.object(permissions, "everyone") as world):
            status, output = self._interact([], [""])
        self.assertEqual(status, 1, output)
        world.assert_not_called()

    def test_replaced_target_is_never_modified(self) -> None:
        path = self.root / "sample"
        path.touch()
        self._restrict(path)
        identity = permissions.inspect_target(str(path), self.user)
        assert identity is not None
        path.rename(self.root / "original")
        path.touch()
        before = self._snapshot(path)
        with self.assertRaisesRegex(OSError, "target changed"):
            permissions.repair(str(path), identity, self.user)
        self.assertEqual(self._snapshot(path), before)

    def test_links_and_unmatched_patterns_cannot_escape_the_batch(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        file = outside / "file.txt"
        file.touch()
        tree = self.root / "tree"
        tree.mkdir()
        self._restrict(tree, allow=permissions.MODIFY)
        junction = tree / "alias"
        _winapi.CreateJunction(str(outside), str(junction))
        os.link(file, tree / "hardlink")
        self._restrict(file)
        before = self._snapshot(file)
        status, output = self._interact(
            [str(tree), str(junction / "*.txt"), str(tree / "not-found*")], ["1", "3"],
        )
        self.assertEqual(status, 1, output)
        self.assertIn("No accessible matches", output)
        self.assertIn(f"{FGray}SKIPPED: 3{CRst}", output)
        self.assertEqual(self._snapshot(file), before)
