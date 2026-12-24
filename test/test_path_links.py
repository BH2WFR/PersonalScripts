"""Check native link classification and directory traversal."""

from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from utils import Input, Paths


ROOT = Path(__file__).resolve().parents[1]


class PathLinkTests(unittest.TestCase):
    def test_walk_reports_enumeration_errors_only_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing"
            errors: list[OSError] = []
            self.assertEqual(list(Paths.walk_without_links(missing)), [])
            self.assertEqual(list(Paths.walk_without_links(missing, on_error=errors.append)), [])
            self.assertEqual(len(errors), 1)
            self.assertEqual(Path(errors[0].filename), missing)

    @unittest.skipUnless(os.name == "posix", "POSIX directory aliases")
    def test_comparison_keys_preserve_the_selected_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            real = root / "real"
            real.mkdir()
            alias = root / "alias"
            alias.symlink_to(real, target_is_directory=True)
            target = real / "target"
            target.touch()
            (real / "link").symlink_to(target.name)
            paths = [str(alias / "link"), str(real / "link"), str(target)]
            pairs = Paths.entry_comparison_keys(paths)
            self.assertEqual([path for path, _ in pairs], paths)
            self.assertEqual(pairs[0][1], pairs[1][1])
            self.assertNotEqual(pairs[1][1], pairs[2][1])

    def test_symlink_is_reported_without_entering_its_target(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "target"
            target.mkdir()
            tree = root / "tree"
            tree.mkdir()
            link = tree / "alias"
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError as exc:
                if os.name == "nt" and exc.winerror == 1314:
                    self.skipTest("Creating a symlink requires Windows Developer Mode or elevation.")
                raise

            self.assertTrue(Paths.is_symlink_or_junction(link))
            self.assertEqual(list(Paths.walk_without_links(tree)), [(str(tree), [], ["alias"])])
            target.rmdir()
            self.assertFalse(link.exists())
            self.assertTrue(Paths.is_symlink_or_junction(link))
            if os.name == "nt":
                self.assertTrue(Paths.is_windows_directory_symlink(link))

    @unittest.skipUnless(os.name == "nt", "Windows junctions")
    def test_junction_is_reported_and_its_target_is_not_scanned(self) -> None:
        import _winapi

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "target"
            target.mkdir()
            file = target / "outside-file.txt"
            file.touch()
            os.link(file, target / "outside-hardlink.txt")
            tree = root / "tree"
            tree.mkdir()
            child = tree / "real-directory"
            child.mkdir()
            link = tree / "alias"
            _winapi.CreateJunction(str(target), str(link))
            self.assertFalse(link.is_symlink())
            self.assertTrue(Paths.is_symlink_or_junction(link))
            self.assertFalse(Paths.is_windows_directory_symlink(link))
            self.assertEqual(Input._describe_path_kind(str(link)), "junction")
            self.assertEqual(
                list(Paths.walk_without_links(tree)),
                [(str(tree), ["real-directory"], ["alias"]), (str(child), [], [])],
            )

            result = subprocess.run(
                [sys.executable, "-X", "utf8", ROOT / "tools/filesystem/link-scanner.py", tree],
                capture_output=True, encoding="utf-8", check=True,
            )
            self.assertIn(str(link), result.stdout)
            self.assertNotIn("outside-file.txt", result.stdout)
            self.assertNotIn("outside-hardlink.txt", result.stdout)

            target.rename(root / "moved")
            self.assertFalse(link.exists())
            self.assertEqual(Input._path_status(str(link), "link"), (True, True))

    @unittest.skipUnless(os.name == "nt", "Windows junctions")
    def test_privacy_cleaner_treats_junction_as_a_link(self) -> None:
        import _winapi

        spec = spec_from_file_location("windows_privacy_cleaner", ROOT / "tools/windows/privacy-cleaner.py")
        assert spec is not None and spec.loader is not None
        cleaner = module_from_spec(spec)
        spec.loader.exec_module(cleaner)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            target = directory / "target"
            target.mkdir()
            file = target / "keep.txt"
            file.touch()
            link = directory / "alias"
            _winapi.CreateJunction(str(target), str(link))
            cleaner.clear_dir(link)
            self.assertTrue(file.is_file())
            cleaner.remove_tree(link)
            self.assertFalse(link.is_junction())
            self.assertTrue(file.is_file())


if __name__ == "__main__":
    unittest.main()
