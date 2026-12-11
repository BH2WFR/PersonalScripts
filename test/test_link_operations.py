"""Exercise the shared CLI/GUI link operations on real filesystem entries."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/filesystem/link-utils"))
from link_creation import (
    DIRECTORY_LINK_TYPES, ConflictAction, CreationMode, TargetPathMode, classify_sources,
    create_links, directory_sources, resolve_link_target, retarget_broken_link, target_path_modes,
)
from link_inspection import (LinkType, ScanCounts, inspect_link, remove_broken_link,
                             remove_scanned_link, repair_directory_link, scan_links)


class LinkOperationTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "sources"
        self.source.mkdir()
        self.output = self.root / "output"

    def make_symlink(self, path: Path, target: str, *, directory: bool = False) -> None:
        try:
            os.symlink(target, path, target_is_directory=directory)
        except OSError as exc:
            if os.name == "nt" and exc.winerror == 1314:
                self.skipTest("Creating symbolic links requires Developer Mode or elevation.")
            raise

    def test_recursive_relative_paths_empty_directories_and_skipped_links(self) -> None:
        nested = self.source / "nested"
        nested.mkdir()
        (nested / "empty").mkdir()
        original = nested / "sample.txt"
        original.write_text("example", encoding="utf-8")
        self.make_symlink(self.source / "alias", str(nested), directory=True)
        sources = directory_sources(str(self.source), CreationMode.RECURSIVE)
        result, = create_links(sources, str(self.output), LinkType.SYMLINK, None, TargetPathMode.RELATIVE)
        self.assertFalse(result.error)
        link = self.output / "nested/sample.txt"
        self.assertEqual(os.readlink(link), os.path.relpath(original, link.parent))
        self.assertEqual(link.read_text(encoding="utf-8"), "example")
        self.assertTrue((self.output / "nested/empty").is_dir())
        self.assertFalse(os.path.lexists(self.output / "alias"))

    def test_flat_conflicts_and_hard_links(self) -> None:
        self.output.mkdir()
        for name in ("a", "b"):
            (self.source / name).touch()
            (self.output / name).write_bytes(b"old")
        (self.source / "folder").mkdir()
        (self.source / "folder/leave-alone").touch()
        sources = directory_sources(str(self.source), CreationMode.FLAT)
        calls = []

        def overwrite(path: str) -> ConflictAction:
            calls.append(path)
            return ConflictAction.OVERWRITE_ALL

        kind = LinkType.JUNCTION if os.name == "nt" else DIRECTORY_LINK_TYPES[0]
        results = list(create_links(sources, str(self.output), LinkType.HARDLINK, kind, on_conflict=overwrite))
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(results), 3)
        self.assertFalse(any(item.error or item.skipped for item in results))
        self.assertTrue((self.source / "a").samefile(self.output / "a"))
        links = {Path(item.path).name: item for item in scan_links(str(self.output))}
        self.assertEqual(set(links), {"a", "b", "folder"})
        self.assertEqual(links["a"].hardlink_count, 2)
        self.assertEqual(links["folder"].kind, kind)
        with patch("builtins.input", side_effect=AssertionError("Unexpected prompt")):
            self.assertTrue(all(r.skipped for r in create_links(sources, str(self.output), LinkType.HARDLINK, kind)))

    def test_overwrite_failure_preserves_existing_file(self) -> None:
        original = self.source / "a"
        original.touch()
        sources = classify_sources([str(original)])
        self.output.mkdir()
        existing = self.output / "a"
        existing.write_bytes(b"keep")
        original.unlink()
        result, = create_links(sources, str(self.output), LinkType.HARDLINK, None,
                               on_conflict=lambda _: ConflictAction.OVERWRITE)
        self.assertTrue(result.error)
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_case_alias_cannot_overwrite_source(self) -> None:
        source = self.source / "sample.txt"
        source.write_bytes(b"keep")
        alias = self.source / "SAMPLE.txt"
        if not alias.exists():
            self.skipTest("Requires a case-insensitive directory")
        for extra_name in (False, True):
            if extra_name:
                (self.source / "another-name").hardlink_to(source)
            result, = create_links(classify_sources([str(source)]), str(self.source), LinkType.SYMLINK, None,
                                   link_names={str(source): alias.name}, on_conflict=lambda _: ConflictAction.OVERWRITE)
            self.assertIn("same entry", result.error)
            self.assertFalse(source.is_symlink())
            self.assertEqual(source.read_bytes(), b"keep")

    def test_overwrite_distinct_hardlink_name_with_symlink(self) -> None:
        source = self.source / "original"
        source.write_bytes(b"keep")
        alias = self.source / "other"
        alias.hardlink_to(source)
        # Check that the test environment permits symbolic links.
        self.make_symlink(self.source / "existing-link", source.name)
        result, = create_links(classify_sources([str(source)]), str(self.source), LinkType.SYMLINK, None,
                               link_names={str(source): alias.name}, on_conflict=lambda _: ConflictAction.OVERWRITE)
        self.assertFalse(result.error)
        self.assertTrue(alias.is_symlink())
        self.assertEqual(source.read_bytes(), b"keep")

    def test_broken_removal_rechecks_target(self) -> None:
        path = self.source / "alias"
        self.make_symlink(path, "missing")
        info, = scan_links(str(self.source))
        self.assertTrue(info.broken)
        (self.source / "missing").touch()
        with self.assertRaises(OSError):
            remove_broken_link(info)
        self.assertTrue(path.is_symlink())
        (self.source / "missing").unlink()
        remove_broken_link(info)
        self.assertFalse(os.path.lexists(path))

    def test_context_delete_refuses_a_replacement_file(self) -> None:
        path = self.source / "alias"
        target = self.source / "target"
        target.touch()
        self.make_symlink(path, target.name)
        info, = scan_links(str(self.source))
        path.unlink()
        path.write_bytes(b"replacement")
        with self.assertRaises(OSError):
            remove_scanned_link(info)
        self.assertEqual(path.read_bytes(), b"replacement")

    def test_manual_repair_preserves_original_on_invalid_target_or_stale_record(self) -> None:
        alias = self.source / "alias"
        self.make_symlink(alias, "missing")
        original, = scan_links(str(self.source))
        with self.assertRaises(OSError):
            retarget_broken_link(original, str(self.source / "absent"), relative=True)
        self.assertEqual(os.readlink(alias), "missing")
        (self.source / "missing").write_bytes(b"restored")
        with self.assertRaises(OSError):
            retarget_broken_link(original, str(self.root), relative=False)
        self.assertEqual(alias.read_bytes(), b"restored")

    def test_scan_counts_directory_link_once_without_visiting_its_target(self) -> None:
        folder = self.source / "folder"
        folder.mkdir()
        (folder / "file").touch()
        self.make_symlink(self.source / "alias", folder.name, directory=True)
        counts = ScanCounts()
        result, = scan_links(str(self.source), counts=counts)
        self.assertEqual(result.target, folder.name)
        self.assertEqual(counts, ScanCounts(files=1, folders=2))

    def test_cycles_use_only_immediate_targets_read_inside_the_scan(self) -> None:
        nested = self.source / "nested"
        nested.mkdir()
        outside = self.root / "outside"
        self.make_symlink(outside, "outside")
        for name, target in (("self", "self"), ("a", "nested/b"), ("nested/b", "../c"),
                             ("c", "a"), ("feeder", "c"), ("leaves-scan", "../outside"),
                             ("dangling", "missing"), ("to-dangling", "dangling")):
            self.make_symlink(self.source / name, target)
        with patch("link_inspection.os.readlink", wraps=os.readlink) as reads:
            results = {Path(link.path).name: link for link in scan_links(str(self.source))}
        paths_read = [Path(call.args[0]) for call in reads.call_args_list]
        self.assertCountEqual(paths_read, [Path(link.path) for link in results.values()])
        self.assertEqual({name for name, link in results.items() if link.link_cycle}, {"self", "a", "b", "c"})
        self.assertEqual({name for name, link in results.items() if link.broken}, {"self", "a", "b", "c", "dangling"})
        self.assertFalse(any(link.auto_repairable for link in results.values()))

        # A separate repair can make every member healthy after the scan.
        (self.source / "c").unlink()
        (self.source / "c").touch()
        with self.assertRaises(OSError):
            remove_broken_link(results["a"])
        self.assertTrue((self.source / "a").is_symlink())

    @unittest.skipUnless(os.name == "nt", "Windows symlink types")
    def test_directory_repair_preserves_relative_target_and_rolls_back(self) -> None:
        path = self.source / "alias"
        self.make_symlink(path, "folder")
        (self.source / "folder").mkdir()
        info, = scan_links(str(self.source))
        self.assertTrue(info.needs_directory_repair)
        rename = os.rename

        def fail_install(src: str, dst: str) -> None:
            if Path(src).name.startswith(".link-stage-"):
                raise PermissionError("simulated install failure")
            rename(src, dst)

        with patch("link_inspection.os.rename", side_effect=fail_install):
            with self.assertRaises(PermissionError):
                repair_directory_link(info)
        self.assertEqual(inspect_link(str(path)), info)
        self.assertEqual({entry.name for entry in self.source.iterdir()}, {"folder", "alias"})
        repair_directory_link(info)
        fixed = inspect_link(str(path))
        assert fixed is not None
        self.assertEqual(fixed.kind, LinkType.SYMLINKD)
        self.assertEqual(os.readlink(path), "folder")
        self.assertFalse(fixed.needs_directory_repair)

    @unittest.skipUnless(os.name == "nt", "Windows drive-relative target forms")
    def test_drive_root_mode_and_cross_drive_fallback(self) -> None:
        root_mode = TargetPathMode.WIN_DRIVE_ROOT
        for file_type in (None, LinkType.SYMLINK, LinkType.HARDLINK):
            for folder_type in (None, LinkType.SYMLINKD, LinkType.JUNCTION):
                expected = file_type is LinkType.SYMLINK or folder_type is LinkType.SYMLINKD
                modes = target_path_modes(file_type, folder_type)
                self.assertEqual(root_mode in modes, expected)
                self.assertEqual(TargetPathMode.RELATIVE in modes, expected)
        source = "D:/sources/target"
        for kind in (LinkType.SYMLINK, LinkType.SYMLINKD):
            self.assertEqual(resolve_link_target(source, r"D:\out", kind, root_mode),
                             (r"\sources\target", ""))
            for mode in (root_mode, TargetPathMode.RELATIVE):
                target, warning = resolve_link_target(source, r"C:\out", kind, mode)
                self.assertEqual(target, source)
                self.assertTrue(warning)
